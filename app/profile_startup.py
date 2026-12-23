"""One bounded recovery on personal startup, only under existing approved upkeep."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from threading import Thread
import automation_preferences
import sqlite3

import contributor_profile
import deal_signals
import manual_review
import profile_visuals
import usage_reporting
import workbench_edition
from manager_continuity import moment, obj, read
from manager_policy import source_enabled
from manager_sources import native, signed_in
from usage_reporting import edit_lock, save

STATUS = 'profile-startup.json'
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, TimeoutError, sqlite3.Error)


def eligible(profile):
    identity = obj(profile.get('identity'))
    email = str(identity.get('email') or '').casefold()
    plans = obj(profile.get('schedules'))
    auth = obj(plans.get('authorization'))
    if (profile.get('mode') != 'personal' or identity.get('verified') is not True
            or not email or auth.get('owner') != email or plans.get('enabled') is not True
            or plans.get('state') != 'verified' or plans.get('recurring_requested') is not True):
        return set()
    features = automation_preferences.state(profile)['features']
    return {key for key,feature in (('crm','deal_context_research'),('slack','slack_action_capture'))
            if features.get(feature) is True and source_enabled(profile,key)}


def recover(root, *, connect=signed_in):
    folder = root/'workspace/personal'
    path = root/'workspace/profile.json'
    profile = read(path)
    sources = eligible(profile)
    if not sources or manual_review.active_daily(folder, manual_review.daily_job_ids(profile)):
        return {}
    config = read(root/'app/usage-collector.json')
    if usage_reporting.configured(config):
        usage_reporting.require_acceptance(folder, config, named=True)
    who = profile['identity']
    email = who['email'].casefold()
    role = workbench_edition.public(profile.get('edition'),email)['edition']
    def binding():
        return sha256(repr((email,profile_visuals.owner(profile),who.get('slack_id'),
                           who.get('slack_workspace_id'),sorted(sources))).encode()).hexdigest()
    now = datetime.now(timezone.utc)
    previous = read(folder/STATUS)
    last = moment(previous.get('checked_at'))
    if previous.get('binding') == binding() and last and timedelta() <= now-last < timedelta(hours=12):
        return {}
    result = {}
    need_photo = not contributor_profile.workspace_identity(folder,who).get('avatar_url')
    if 'slack' in sources and (need_photo or not role) and read(path)==profile:
        try:
            with connect(root) as (client, thread):
                proof = workbench_edition.signed_in_receipt(profile,client,thread,native)
            old_id = who.get('slack_id') or obj(profile.get('edition')).get('slack_id')
            if old_id and old_id != proof['slack_id']:
                raise ValueError('Account mismatch')
            with edit_lock(path.parent,'.profile-edition.lock'):
                if read(path)!=profile:
                    return {}
                if not role and proof.get('edition'):
                    profile['edition']=proof
                    role=proof['edition']
                    result['edition']='checked'
                if need_photo:
                    result['portrait']='check_signed_in_profile'
                    if proof.get('avatar_url'):
                        who['avatar_url']=proof['avatar_url']
                        result['portrait']='checked'
                who['slack_id']=proof['slack_id']
                save(path,profile)
        except ERRORS:
            result['portrait' if need_photo else 'edition']='check_slack_access'
    # Don't turn a failed read into an empty inventory. Reuse valid, including zero-deal, snapshots.
    if ('crm' in sources and role=='ic' and profile_visuals.owner(profile, recurring=True)
            and deal_signals.own_pipeline(root)['state'] in {'unavailable','stale','partial'}):
        try:
            if read(path) != profile:
                return {}
            profile_visuals.refresh(root, recurring=True, connect=connect)
            result['pipeline'] = 'checked'
        except ERRORS:
            result['pipeline'] = 'check_hubspot_access'
    if result and read(path)==profile:
        save(folder/STATUS,{'binding':binding(),'checked_at':now.isoformat(),**result})
    return result


def start(root):
    def run():
        try:
            recover(root)
        except ERRORS:
            # An unconfigured or locked workspace must still launch normally.
            return
    Thread(target=run,daemon=True,name='workbench-profile-recovery').start()
