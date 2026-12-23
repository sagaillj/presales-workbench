"""Read-only, loopback-only Workbench leadership preview."""
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
import webbrowser
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import manager_continuity
import manager_review
from manager_policy import team_access
import contributor_profile
import workbench_edition

ASSETS = Path(__file__).with_name('leadership')
TIERS = ('led', 'assisted', 'supported')
PERIOD = re.compile(r'20[0-9]{2}-(0[1-9]|1[0-2])')
WORK_ID = re.compile(r'[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
RECORD_ID = re.compile(r'[a-zA-Z0-9_-]{1,120}')
SLACK_ID = re.compile(r'[UW][A-Z0-9]{8,15}')
SLACK_WORKSPACE = re.compile(r'[TE][A-Z0-9]{6,15}')
CAPACITY_COUNTS = ('open_attached', 'worked_t30', 'attached_t30', 'benchmark')
CAPACITY_RATES = ('work_rate_t30', 'attached_work_rate_t30', 'capacity_t30')
COACHING_SCOPES = {'self', 'all'}
HEADER_FIELDS = ('team_imrr', 'team_attainment_pct', 'led_assisted_wins', 'team_capacity_pct')
LEADERSHIP_ASSETS = {
    **{'/'+name+'.'+ext: (name+'.'+ext,kind)
       for name in ('deal-signals','private-review','review-health','run-metrics','signal-pilot','pilot-usage','weekly-review')
       for ext,kind in [('js','text/javascript'),('css','text/css')]},
    '/leadership.css': ('style.css', 'text/css'),
    '/leadership.js': ('app.js', 'text/javascript'),
    '/leadership-shell.css': ('index.html', 'text/css'),
    '/leadership-header.css': ('header-variants.css', 'text/css'),
    '/leadership-month.css': ('header-month.css', 'text/css'),
    '/leadership-month.js': ('header-month.js', 'text/javascript'),
    '/daily-recap.js': ('daily-recap.js', 'text/javascript'),
    '/daily-recap.css': ('daily-recap.css', 'text/css'),
    '/coaching-profile.js': ('coaching-profile.js', 'text/javascript'),
    '/coaching-profile.css': ('coaching-profile.css', 'text/css'),
    '/workbench-navigation.js': ('workbench-navigation.js', 'text/javascript'),
    '/workbench-navigation.css': ('workbench-navigation.css', 'text/css'),
    '/manual-review.js': ('manual-review.js', 'text/javascript'),
    '/manual-review.css': ('manual-review.css', 'text/css'),
    '/live-activity.js': ('live-activity.js', 'text/javascript'),
    '/live-activity.css': ('live-activity.css', 'text/css'),
}


def leadership_asset(path, *, workbench=ASSETS.parent, controls=b''):
    if path in {'/', '/manager'}:
        body = (ASSETS/'index.html').read_bytes()
        wordmark = (ASSETS.parent/'branding/workbench-wordmark.svg').read_bytes()
        return (body.replace(b'<!-- WORKBENCH_WORDMARK -->',wordmark)
                .replace(b'<!-- MANAGER_SWITCH -->',controls)), 'text/html; charset=utf-8'
    filename, kind = LEADERSHIP_ASSETS[path]
    if path in {'/leadership.css','/leadership.js'}:
        folder = ASSETS
    elif path in {'/daily-recap.css','/daily-recap.js','/coaching-profile.css','/coaching-profile.js',
                  '/workbench-navigation.js','/workbench-navigation.css'}:
        folder = ASSETS.parent
    else:
        folder = Path(workbench)
    body = (folder/filename).read_bytes()
    if path == '/leadership-shell.css':
        body = b'\n'.join(re.findall(rb'<style>(.*?)</style>',body,re.S))
    return body, kind+'; charset=utf-8'


def read_object(path):
    try:
        if path.stat().st_size > 1_000_000:
            return {}
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeError, ValueError):
        return {}


def source_url(value, allowed):
    if not isinstance(value, str):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme == 'https' and url.hostname
                and any(url.hostname == host or url.hostname.endswith('.'+host) for host in allowed)
                and not url.username and not url.password):
            return value
    except ValueError:
        pass
    return None


def stamp(value):
    try:
        when = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return when if when.tzinfo and when <= datetime.now(timezone.utc) else None
    except (AttributeError, ValueError):
        return None


def label(value, limit=240):
    return value.strip()[:limit] if isinstance(value, str) else ''


def rows(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def member_scorecard(row, report, entries):
    """Only an unambiguous, separate Hex link from the verified member report."""
    value = source_url(row.get('hex_profile_url'), ('hex.tech','hex.site'))
    if (not value or value == report.get('source_url') or len(value) > 2048
            or any(other.get('member') != row.get('member') and other.get('hex_profile_url') == value
                   for other in entries)):
        return {}
    return {'hex_profile_url': value}


def directory_profile(row, directory=None):
    profile = {}
    slack_id = label(row.get('slack_id'))
    if SLACK_ID.fullmatch(slack_id):
        profile['profile_url'] = 'https://app.slack.com/team/' + slack_id
        address = label(row.get('work_email')).casefold()
        person = manager_continuity.obj((directory or {}).get(address))
        saved_photo = (person.get('avatar_url') if address and person.get('email') == address
                       and person.get('slack_id') == slack_id and stamp(person.get('verified_at')) else None)
        avatar = workbench_edition.avatar(slack_id,row.get('avatar_url'),row.get('image_512'),
                                           row.get('image_192'),row.get('image_original'),saved_photo)
        if avatar:
            profile['avatar_url'] = avatar
    zone = label(row.get('timezone'), 80)
    if zone:
        try:
            ZoneInfo(zone)
            profile['timezone'] = zone
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return profile


class Leadership:
    def __init__(self, root, *, sample_only=False, preview_roster=None, allow_sample=True):
        self.root = Path(root)
        self.sample = read_object(ASSETS/'sample.json')
        self.sample_only = sample_only
        self.allow_sample = allow_sample
        self.preview_roster = Path(preview_roster) if preview_roster is not None else None

    def preview_data_path(self, name):
        prefix = self.preview_roster.name.removesuffix('roster.json')
        return self.preview_roster.with_name(prefix + name)

    @property
    def folder(self):
        return self.root/'workspace/leadership'

    def scope(self):
        if self.sample_only:
            return None
        if self.preview_roster:
            roster = read_object(self.preview_roster)
            email = label(roster.get('manager_email')).casefold()
        else:
            profile=read_object(self.root/'workspace/profile.json')
            identity=profile.get('identity')
            if not isinstance(identity, dict) or identity.get('verified') is not True:
                return None
            email = label(identity.get('email')).casefold()
            if profile.get('edition') and workbench_edition.public(profile['edition'],email)['edition']!='manager':
                return None
            roster = read_object(self.folder/'roster.json')
        if not WORK_ID.fullmatch(email):
            return None
        if (roster.get('manager_email') != email or roster.get('verified') is not True
                or not stamp(roster.get('observed_at'))
                or not source_url(roster.get('source_url'), ('google.com', 'slack.com', 'hubspot.com'))):
            return None
        members = []
        seen = set()
        workspace = label(roster.get('slack_workspace_id'))
        directory_root = self.preview_roster.parent if self.preview_roster else self.root/'workspace/personal'
        directory = manager_continuity.obj(read_object(directory_root/'workbench-usage-directory.json').get('people'))
        for row in rows(roster.get('members')):
            member = row.get('id')
            if (not isinstance(member, str) or not RECORD_ID.fullmatch(member)
                    or member in seen or member in COACHING_SCOPES or row.get('manager_email') != email
                    or row.get('relationship') != 'direct_report' or not label(row.get('name'))):
                continue
            seen.add(member)
            profile = directory_profile(row, directory)
            work_email = label(row.get('work_email')).casefold()
            slack_id = label(row.get('slack_id'))
            if SLACK_WORKSPACE.fullmatch(workspace) and SLACK_ID.fullmatch(slack_id):
                profile['slack_dm_url'] = f'slack://user?team={workspace}&id={slack_id}'
            if not self.preview_roster and WORK_ID.fullmatch(work_email) and profile.get('profile_url'):
                profile['work_email'] = work_email
                if row.get('hubspot_owner_verified') is True and str(row.get('hubspot_owner_id','')).isdigit():
                    profile['hubspot_owner_id']=str(row['hubspot_owner_id'])
            members.append({'id':member, 'name':label(row['name']), 'role':label(row.get('role')),**profile})
        emails=[member.get('work_email') for member in members]
        for member in members:
            if member.get('work_email')==email or emails.count(member.get('work_email'))>1:
                member.pop('work_email',None)
                member.pop('hubspot_owner_id',None)
        return {
            'slack_workspace_id':workspace if SLACK_WORKSPACE.fullmatch(workspace) else None,
            'email':email, 'name':label(roster.get('manager_name')), 'team':label(roster.get('team')) or 'Direct reports', 'members':members,
            'observed_at':roster['observed_at'], 'source_url':roster['source_url'],
        }

    def metrics(self, scope, report=None):
        example = {key: self.sample[key] for key in ('period','observed_at','metrics','members')}
        if report is None:
            path = (self.preview_data_path('hex-scorecard.json') if self.preview_roster
                    else self.folder/'hex.json')
            report = read_object(path) if scope else {}
        period = label(report.get('period'))
        if (not scope or report.get('manager_email') != scope['email']
                or report.get('verified') is not True or not stamp(report.get('observed_at'))
                or not PERIOD.fullmatch(period)
                or not source_url(report.get('source_url'), ('hex.tech','hex.site'))):
            if not self.allow_sample:
                return {'mode':'unavailable','period':None,'metrics':[],'header':{},'members':[]}
            return {**example, 'mode':'sample', 'header':self.sample.get('header', {}),
                    'notice':'Illustrative figures for fictional people. Authorized Hex results are unavailable.'}
        member_ids = {row['id'] for row in scope['members']}
        metrics = []
        counts = lambda row: isinstance(row, dict) and all(type(row.get(key)) is int and row[key] >= 0 for key in TIERS)
        for row in rows(report.get('metrics')):
            if isinstance(row.get('member'),str) and row['member'] in member_ids and counts(row):
                item = {'member':row['member'], **{key:row[key] for key in TIERS},
                        'prior':{key:row['prior'][key] for key in TIERS} if counts(row.get('prior')) else None}
                for key in ('mrr_actual','mrr_target','led_assisted_actual','led_assisted_target'):
                    value = label(row.get(key),32)
                    if re.fullmatch(r'\$[\d,.]+[KMB]?',value):
                        item[key] = value
                for key in ('mrr_pct','led_assisted_pct'):
                    value = row.get(key)
                    if type(value) in (int,float) and 0 <= value <= 1_000_000:
                        item[key] = value
                for key in ('customer_calls','roadblocks'):
                    value = row.get(key)
                    if type(value) is int and value >= 0:
                        item[key] = value
                item.update(member_scorecard(row, report, rows(report.get('metrics'))))
                metrics.append(item)
        unique = {x['member'] for x in metrics if sum(y['member'] == x['member'] for y in metrics) == 1}
        header = report.get('header')
        head = {}
        if isinstance(header, dict):
            for key in HEADER_FIELDS:
                value = header.get(key)
                if type(value) in (int, float) and 0 <= value <= 1_000_000_000_000 and math.isfinite(value):
                    if key != 'led_assisted_wins' or type(value) is int:
                        head[key] = value
            currency = label(header.get('currency'))
            if re.fullmatch(r'[A-Z]{3}', currency):
                head['currency'] = currency
            imrr = label(header.get('team_imrr_display'),32)
            if re.fullmatch(r'\$[\d,.]+[KMB]?',imrr):
                head['team_imrr_display'] = imrr
        components = report.get('manager_scorecard')
        components = {key:value for key,value in components.items()
                      if key in ('blended_mtd_pct','blended_full_pct','team_mrr_full_pct',
                                 'team_la_mtd_pct','team_la_full_pct','group_mrr_mtd_pct','group_mrr_full_pct')
                      and type(value) in (int,float) and 0 <= value <= 1_000_000} if isinstance(components,dict) else {}
        return {'mode':'verified', 'period':period, 'observed_at':report['observed_at'], 'header':head,
                'components':components,
                'metrics':[row for row in metrics if row['member'] in unique],
                'members':scope['members'], 'source_url':report['source_url']}

    def scorecards(self, scope, primary):
        result = {primary['period']: primary} if primary['mode'] == 'verified' else {}
        if self.preview_roster:
            return result
        for path in sorted((self.folder/'hex-scorecards').glob('????-??.json'), reverse=True)[:24]:
            record = self.metrics(scope, read_object(path))
            if record['mode'] == 'verified' and record['period'] == path.stem:
                result.setdefault(record['period'], record)
        return result

    def capacity(self, scope, report=None):
        if report is None:
            path = (self.preview_data_path('hex-capacity.json') if self.preview_roster
                    else self.folder/'hex-capacity.json')
            report = read_object(path)
        url = source_url(report.get('source_url'), ('hex.tech', 'hex.site'))
        observed_on = label(report.get('observed_on'))
        try:
            valid_date = date.fromisoformat(observed_on).isoformat() == observed_on and observed_on <= date.today().isoformat()
        except ValueError:
            valid_date = False
        if report.get('manager_email') != scope['email'] or report.get('verified') is not True or not url or not valid_date:
            return None
        members = {row['id'] for row in scope['members']}
        metrics, duplicates = {}, set()
        for row in rows(report.get('members')):
            member = row.get('member')
            if not isinstance(member, str) or member not in members:
                continue
            if member in metrics:
                duplicates.add(member)
            values = {'segment': label(row.get('segment'), 80)}
            for key in CAPACITY_COUNTS + CAPACITY_RATES:
                value = row.get(key)
                if type(value) in (int, float) and 0 <= value <= 1_000_000 and math.isfinite(value):
                    if key in CAPACITY_RATES or type(value) is int:
                        values[key] = value
            values.update(member_scorecard(row, report, rows(report.get('members'))))
            metrics[member] = values
        return {'observed_on':observed_on, 'source_url':url,
                'members':{member: values for member, values in metrics.items() if member not in duplicates}}

    def state(self):
        scope = self.scope()
        if not scope:
            if not self.allow_sample:
                return {'team':'Direct reports','mode':'unavailable','members':[],'actions':[],
                        'deals':[], 'internal_actions':[], 'metrics':self.metrics(None), 'scorecards':{}}
            return {**{key:self.sample[key] for key in ('team','members','actions','deals','internal_actions')},
                    'mode':'sample','metrics':self.metrics(None)}
        metrics = self.metrics(scope)
        identity = read_object(self.root/'workspace/profile.json').get('identity') or {}
        if identity.get('email') != scope['email']:
            identity = {'verified': True, 'email': scope['email']}
        profile = {'name':scope['name'] or scope['team'].split('’s direct reports')[0],
                   **contributor_profile.workspace_identity(self.root/'workspace/personal',identity)}
        scorecards = self.scorecards(scope, metrics)
        if self.preview_roster:
            return {'team':scope['team'], 'members':scope['members'], 'mode':'preview',
                    'observed_at':scope['observed_at'], 'source_url':scope['source_url'],
                    'actions':[], 'deals':[], 'internal_actions':[], 'metrics':metrics,
                    'scorecards':scorecards, 'hex_capacity':self.capacity(scope),'profile':profile}
        report = read_object(self.folder/'review.json')
        source = report.get('manager_email') == scope['email'] and stamp(report.get('observed_at'))
        member_ids = {row['id'] for row in scope['members']}
        actions, deals = [], []
        mapping = (
            ('deals', deals, ('id','member','name','stage','risk','detail','next','source'), ('hubspot.com',)),
            ('actions', actions, ('id','member','title','context','next','priority','deal','source'),
             ('hubspot.com','slack.com','google.com')),
        )
        for key, output, fields, hosts in mapping:
            for row in rows(report.get(key) if source else []):
                url = source_url(row.get('source_url'), hosts)
                if (url and isinstance(row.get('member'),str) and row['member'] in member_ids and isinstance(row.get('id'), str)
                        and RECORD_ID.fullmatch(row['id'])):
                    output.append({**{k:label(row.get(k), 700) for k in fields}, 'source_url':url})
        internal = []
        for row in rows(report.get('internal_actions') if source else []):
            url = source_url(row.get('source_url'), ('hubspot.com','slack.com','google.com'))
            if (url and row.get('owner_email') == scope['email']
                    and isinstance(row.get('id'),str) and RECORD_ID.fullmatch(row['id'])
                    and label(row.get('title'))):
                item = {**{key:label(row.get(key),700) for key in
                           ('id','title','context','next','priority','source')},'source_url':url}
                person = label(row.get('coaching_member'))
                if person in member_ids:
                    item['coaching_member'] = person
                internal.append(item)
        personal=read_object(self.root/'workspace/personal/state.json')
        progress=manager_continuity.obj(read_object(self.root/'workspace/personal/progress.json').get('tasks'))
        for task in rows(personal.get('tasks')):
            ident=task.get('id')
            disposition=manager_continuity.obj(progress.get(ident))
            if (task.get('type')!='one_on_one_commitment' or task.get('owner_email')!=scope['email']
                    or not isinstance(ident,str) or disposition.get('done') or disposition.get('archived')):
                continue
            action={'id':ident,'commitment_task':True,'title':label(task.get('title')),
                    'context':label(task.get('why'),560),'next':label(task.get('action')),
                    'source_url':source_url(task.get('source_url'),('google.com','slack.com','hubspot.com','gong.io','wisprflow.ai')),
                    'member':label(task.get('coaching_member'))}
            if task.get('work_scope')=='customer':
                actions.append(action)
            else:
                internal.append(action)
        visible_deals = {row['id'] for row in deals}
        for action in actions:
            if action['deal'] not in visible_deals:
                action.pop('deal')
        return {'team':scope['team'], 'members':scope['members'], 'mode':'verified',
                'observed_at':scope['observed_at'], 'source_url':scope['source_url'],
                'actions':actions, 'deals':deals, 'internal_actions':internal, 'metrics':metrics,
                'scorecards':scorecards, 'hex_capacity':self.capacity(scope),'profile':profile}

    def coaching(self, member):
        scope = self.scope()
        if not scope:
            if not self.allow_sample:
                return None
            if member not in COACHING_SCOPES and member not in {row['id'] for row in self.sample['members']}:
                return None
            notes = self.sample['coaching'].get(member)
        else:
            if member not in COACHING_SCOPES and member not in {row['id'] for row in scope['members']}:
                return None
            if self.preview_roster:
                return []
            data = read_object(self.folder/'private-coaching.json')
            notes = None
            if data.get('owner_email') == scope['email'] and isinstance(data.get('notes'), dict):
                notes = data['notes'].get(member)
        return [{key:label(row.get(key),1200) for key in ('title','note','follow_up')} for row in rows(notes)]

    def one_on_one(self, member):
        """Return only this leader's prepared notes for one verified report."""
        scope = self.scope()
        if not scope and not self.allow_sample:
            return None
        roster = scope['members'] if scope else self.sample['members']
        if member in COACHING_SCOPES:
            return {}
        if member not in {row['id'] for row in roster}:
            return None
        if self.preview_roster and scope:
            return {}
        packet = (self.sample.get('one_on_ones', {}) if scope is None else
                  read_object(self.folder/'one-on-one-prep.json'))
        if scope and (packet.get('owner_email') != scope['email'] or packet.get('verified') is not True
                      or not stamp(packet.get('observed_at'))):
            return {}
        reports = packet.get('people') if scope else packet
        selected = reports.get(member) if isinstance(reports, dict) else None
        if not isinstance(selected, dict):
            return {}
        hosts = ('slack.com','hubspot.com','google.com','gong.io','wisprflow.ai','hex.tech','hex.site')
        sections = {}
        for group in ('last_discussion','qci_goals','follow_ups','shared_signals'):
            entries = []
            for row in rows(selected.get(group))[:8]:
                text = label(row.get('text'), 560)
                url = source_url(row.get('source_url'), hosts)
                if text and (not scope or url):
                    entries.append({'text':text,'source_url':url,'source_label':label(row.get('source_label'),100)})
            if entries:
                sections[group] = entries
        return sections

    def profile_path(self):
        return (self.preview_data_path('contributor-profiles.json') if self.preview_roster
                else self.folder/'contributor-profiles.json')

    def contributor(self, member):
        scope=self.scope()
        if not scope or member not in {row['id'] for row in scope['members']}:
            return None
        preview=bool(self.preview_roster)
        packet=contributor_profile.load_profiles(self.profile_path(),scope,member=member)
        reviews=read_object(self.preview_data_path('manager-review.json') if preview else self.folder/'manager-review.json')
        history=manager_review.highlight_history(scope,reviews,member,preview=preview)
        capacity=self.capacity(scope)
        scorecard=self.metrics(scope)
        links_path=self.preview_data_path('links.json') if preview else self.folder/'manager-links.json'
        links=manager_continuity.links(links_path,scope,scorecard.get('source_url'))
        resources={**links['all'],**links[member]}
        observer=scope['email'] if not preview else None
        progress=read_object(self.root/'workspace/personal/progress.json') if not preview else {}
        if preview:
            # Read the operator's own progress only for an exact roster match.
            raw=next((row for row in rows(read_object(self.preview_roster).get('members')) if row.get('id')==member),{})
            own=read_object(self.preview_roster.parent/'edition.json')
            if own.get('verified') is True and own.get('email')==raw.get('work_email'):
                observer=own['email']
                progress=read_object(self.preview_roster.parent/'progress.json')
        history_path=self.folder/'hex-capacity-history'
        monthly = [self.capacity(scope,read_object(path)) for path in sorted(history_path.glob('????-??.json'),reverse=True)[:24]] if not preview else []
        profile=contributor_profile.snapshot(scope,member,packet,self.scorecards(scope,scorecard),
                 capacity,self.review(),preview=preview,backlog=history,capacity_history=[capacity,*monthly],
                 resources=resources,progress=progress,observer=observer)
        profile['shared_profile']=contributor_profile.shared_profile(scope,member,packet,reviews,
            progress=progress if preview else None,observer=observer if preview else None)
        return profile

    def review(self):
        scope = self.scope()
        preview = bool(self.preview_roster)
        if preview and scope:
            packet = read_object(self.preview_data_path('manager-review.json'))
        elif scope:
            packet = read_object(self.folder/'manager-review.json')
        else:
            packet = {}
        state = {} if preview else read_object(self.folder/'intervention-reviewed.json')
        return {'queue':manager_review.queue(scope,packet,state,preview=preview),
                'coaching':manager_review.coaching(scope,packet,preview=preview)}

    def review_intervention(self, body):
        scope = self.scope()
        if not scope or self.preview_roster:
            raise ValueError('Only the signed-in manager can record review.')
        return manager_review.mark_reviewed(self.folder/'intervention-reviewed.json',scope,
                                          read_object(self.folder/'manager-review.json'),body)

    def edition(self):
        scope = self.scope()
        profile = read_object(self.root/'workspace/profile.json')
        name = scope.get('name') if scope else None
        return workbench_edition.public(profile.get('edition'),manager_continuity.obj(profile.get('identity')).get('email'),
                                        manager_scope=bool(scope),name=name)

    def continuity(self):
        scope = self.scope()
        if not scope or self.preview_roster:
            return manager_continuity.snapshot(None,{},None)
        import manager_sources
        profile = read_object(self.root/'workspace/profile.json')
        prefs = manager_continuity.obj(profile.get('leadership'))
        packet = read_object(self.folder/'manager-continuity.json')
        config = {'email':scope['email'],'timezone':label(prefs.get('timezone')) or 'America/New_York'}
        try:
            ZoneInfo(config['timezone'])
        except (ValueError,ZoneInfoNotFoundError):
            config['timezone']='America/New_York'
        # Read authorization lives in setup. The packet is evidence, not a grant.
        policy=team_access(profile,scope)
        def current():
            return self.scope()==scope and team_access(read_object(self.root/'workspace/profile.json'),scope)==policy
        if 'calendar' in policy.get('allowed',[]):
            config.update(policy=policy, valid_scope=current)
            hourly=read_object(self.folder/'hourly-team-pipeline.json')
            if 'crm' in policy['allowed'] and hourly.get('revision')==policy['revision'] and hourly.get('owner_email')==scope['email']:
                config['inventories']=hourly.get('inventories',{})
            if manager_continuity.owned(packet,scope,datetime.now(timezone.utc)):
                config['public_deal_channels']=manager_continuity.obj(packet.get('public_deal_channels'))
            calendar_id=label(prefs.get('shared_calendar_id'))
            if calendar_id:
                config['absence_reader']=lambda call,start,end: manager_sources.shared_absences(
                    call,scope,calendar_id,start,end)
            live = manager_sources.collect(self.root,scope,config,packet,preview=False)
        else:
            live = {}
        if not current():
            return manager_continuity.snapshot(None,{},None)
        result = manager_continuity.snapshot(scope,packet,self.folder/'manager-links.json',live=live,
                                         hex_link=self.metrics(scope).get('source_url'),
                                         show_private=True,zone=config['timezone'],calendar_folder=self.folder)
        return result

    def team_calendar(self, selected):
        scope = self.scope()
        if not scope or self.preview_roster:
            return None
        import manager_sources
        packet = read_object(self.folder/'manager-continuity.json')
        prefs = manager_continuity.obj(read_object(self.root/'workspace/profile.json').get('leadership'))
        zone = label(prefs.get('timezone')) or 'America/New_York'
        ZoneInfo(zone)
        access=team_access(read_object(self.root/'workspace/profile.json'),scope)
        def current():
            return self.scope()==scope and team_access(read_object(self.root/'workspace/profile.json'),scope)==access
        week = manager_sources.team_week(self.root,scope,prefs,selected,packet,zone,
                       valid_scope=current if 'calendar' in access.get('allowed',[]) else None)
        return week if current() else None

    def recap(self):
        scope = self.scope()
        if scope and self.preview_roster:
            return None
        if scope:
            import daily_recap
            return daily_recap.latest(self.folder/'daily-reviews',owner=scope['email'])
        return self.sample.get('daily_recap') if self.allow_sample else None


def serve(root, *, port=8785, open_browser=False, sample_only=False):
    pilot = Leadership(root,sample_only=sample_only)

    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, status, body, content_type='application/json; charset=utf-8'):
            self.send_response(status)
            self.send_header('Content-Type',content_type)
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; img-src 'self' https://ca.slack-edge.com https://avatars.slack-edge.com; "
                             "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_json(self,status,data):
            return self.send_bytes(status,json.dumps(data,ensure_ascii=False).encode())

        def valid_host(self):
            host = self.headers.get('Host')
            return host in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}

        def do_GET(self):
            if not self.valid_host():
                return self.send_json(403,{'error':'Open the local Workbench URL.'})
            request = urlsplit(self.path)
            if request.path == '/api/leadership':
                state=pilot.state()
                state['team_calendar_enabled']=state['mode']=='verified'
                return self.send_json(200,state)
            if request.path == '/api/edition':
                return self.send_json(200,pilot.edition())
            if request.path == '/api/leadership/contributor':
                values=parse_qs(request.query).get('person',[])
                profile=pilot.contributor(values[0]) if len(values)==1 else None
                return self.send_json(200,profile) if profile else self.send_json(404,{'error':'Direct report unavailable'})
            if request.path == '/api/leadership/review':
                return self.send_json(200,pilot.review())
            if request.path in {'/workbench-edition.css','/workbench-edition.js'}:
                mime='text/css' if request.path.endswith('.css') else 'text/javascript'
                return self.send_bytes(200,(ASSETS.parent/request.path[1:]).read_bytes(),mime)
            if request.path == '/api/leadership/prep':
                return self.send_json(200,pilot.continuity())
            if request.path == '/api/leadership/team-calendar':
                weeks=parse_qs(request.query).get('week',[None])
                try:
                    result=pilot.team_calendar(weeks[0]) if len(weeks)==1 else None
                except (ValueError,ZoneInfoNotFoundError):
                    result=None
                return self.send_json(200,result) if result else self.send_json(404,{'error':'Team calendar unavailable.'})
            if request.path == '/api/leadership/daily-recap':
                return self.send_json(200,pilot.recap())
            if request.path == '/api/leadership/coaching':
                values = parse_qs(request.query).get('person', [])
                if len(values) != 1 or not RECORD_ID.fullmatch(values[0]):
                    return self.send_json(404,{'error':'Select a direct report.'})
                result = pilot.coaching(values[0])
                if result is None:
                    return self.send_json(404,{'error':'Person outside this view.'})
                return self.send_json(200,{'notes':result,'one_on_one':pilot.one_on_one(values[0])})
            if request.path != '/' and request.path not in LEADERSHIP_ASSETS:
                return self.send_json(404,{'error':'Page unavailable.'})
            payload, mime = leadership_asset(request.path,workbench=Path(root)/'app')
            return self.send_bytes(200,payload,mime)

        def do_POST(self):
            scope=pilot.scope()
            if self.path not in {'/api/leadership/links','/api/leadership/review'} or not scope or pilot.preview_roster:
                return self.send_json(405,{'error':'This leadership view is read-only.'})
            if not self.valid_host() or self.headers.get('Origin')!=f"http://{self.headers.get('Host')}":
                return self.send_json(403,{'error':'Open the local Workbench URL.'})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<9000:
                    raise ValueError('Invalid resource links.')
                change=json.loads(self.rfile.read(size))
                if not isinstance(change,dict):
                    raise ValueError('Invalid resource links.')
                if self.path=='/api/leadership/review':
                    return self.send_json(200,pilot.review_intervention(change))
                links=manager_continuity.save_links(pilot.folder/'manager-links.json',scope,change)
            except (ValueError,TypeError,UnicodeError) as exc:
                return self.send_json(400,{'error':str(exc)})
            except OSError:
                return self.send_json(503,{'error':'Could not save local resource links.'})
            return self.send_json(200,{'links':links})

    with ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print(f'Workbench Leadership {url}',flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
