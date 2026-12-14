"""Private retrospective, based only on decisions already made by the signal pilot.

The maintainer can review their own local examples without a collector. Another
installation samples only while separately enrolled and opted in. No network on
view, vote, rating or capture. No source text, identifiers or links in the pool.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import secrets

import signal_examples
import signal_pilot
from manager_policy import source_enabled, team_access
from deal_signals import current
import automation_preferences
from usage_reporting import configured, edit_lock, read, save

ACCESS = 'weekly-review-access.json'
LOCK = '.weekly-review.lock'
KEY = re.compile(r'[A-Za-z0-9_-]{32,128}')
IDENTIFIER = re.compile(r'[0-9a-f]{32}')
VERSION = re.compile(r'[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}')
VOTES = ('yes', 'no', 'unsure')
RATINGS = {'show': ('helpful', 'noise', 'wrong', 'unknown'), 'quiet': ('quiet', 'miss', 'unknown')}
DISCLOSURE = (
    'Share up to five structured examples per week with the Workbench maintainer for product review. '
    'The private Google Form receives your role, week, app version, a random reference, and decision '
    'facts such as buyer criteria counts, credit matches and team themes. No names, links, quotes, '
    'deal IDs or private notes. A small group may still be recognizable. Optional. Turning this off '
    'stops future sends. An in-flight send may finish. Submitted records remain until the maintainer removes them.'
)
ERRORS = signal_pilot.ERRORS + (IndexError,)


def require(ok):
    if not ok:
        raise ValueError('Refresh the weekly review and check the verified profile.')


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def clock():
    return datetime.now(timezone.utc)


def week_of(day):
    return (day - timedelta(days=day.weekday())).isoformat()


def valid_row(row, week):
    return (type(row) is dict and set(row) == {'id', 'role', 'week', 'version', 'facts'}
            and row['week'] == week and row['role'] in ('ic', 'manager')
            and isinstance(row['version'], str) and VERSION.fullmatch(row['version'])
            and isinstance(row['id'], str) and IDENTIFIER.fullmatch(row['id'])
            and signal_examples.validate(row['facts'], row['role']))


def read_local(path, default):
    require(not path.is_symlink() and (not path.exists() or path.stat().st_size <= 4_000_000))
    return read(path, default)


def manager_grant(root, profile, now):
    from leadership_pilot import Leadership
    roster = Leadership(root, allow_sample=False).scope()
    access = team_access(profile, roster)
    if 'crm' not in access.get('allowed', []) or not current(roster['observed_at'],now,timedelta(days=14)):
        return None
    # Keep an unchanged roster valid across a routine timestamp refresh.
    members = sorted((m['id'],m.get('work_email'),m.get('hubspot_owner_id'),m.get('slack_id'))
                     for m in roster['members'])
    return [access['allowed'],access.get('workspace'),members,profile['leadership'].get('hex_revision')]


class Scope:
    def __init__(self, root, role, now):
        self.root = Path(root)
        self.folder = self.root / 'workspace/personal'
        self.profile, pilot, _ = signal_pilot.context(self.root, role, now)
        self.binding = pilot['binding']
        self.role = self.profile['edition']['edition']
        self.email = self.profile['identity']['email'].strip().casefold()
        contact = read(self.root/'app/product-contact.json', {})
        self.reviewer = self.email == contact.get('feedback_email', '').strip().casefold()
        config = read(self.root/'app/usage-collector.json', {})
        self.endpoint = config['endpoint'] if configured(config) else None
        self.destination = digest([self.endpoint, contact.get('feedback_email')])
        self.key = None
        grant = None
        access = read_local(self.folder/ACCESS, {})
        if (self.endpoint and type(access) is dict and access.get('schema') == 1
                and access.get('binding') == self.binding and access.get('destination') == self.destination
                and isinstance(access.get('grant'), str) and IDENTIFIER.fullmatch(access['grant'])
                and access.get('access') == ('pull' if self.reviewer else 'submit')
                and isinstance(access.get('key'), str) and KEY.fullmatch(access['key'])):
            self.key = access['key']
            grant = access['grant']
        self.channel = digest([self.destination, self.key, grant])
        # Changing grants, sources or the disclosure invalidates an old opt-in.
        grants = {k: (source_enabled(self.profile,k), self.profile.get('read_requests',{}).get(k))
                  for k in ('crm','hex','email','meeting_notes','slack')}
        team = manager_grant(self.root,self.profile,now) if self.role=='manager' else None
        self.grants = digest([self.binding, grants, team, self.profile.get('hubspot',{}).get('se_owner_property'),
                              self.profile.get('preferences',{}).get('modules',{}),
                              automation_preferences.state(self.profile)['features']])
        self.consent = digest([self.grants, self.channel, DISCLOSURE, pilot['revision']])
        schedule = self.profile.get('schedules', {})
        auth = schedule.get('authorization') or {}
        self.active = (pilot['mode'] != 'off' and schedule.get('enabled') is True
                       and schedule.get('recurring_requested') is True and schedule.get('state') == 'verified'
                       and auth.get('state') == 'chat_authorization_recorded' and auth.get('owner') == self.email
                       and self.profile.get('preferences', {}).get('modules', {}).get('daily_closeout', True) is True)
        zone = (schedule.get('timezone') if schedule.get('timezone_verified') is True else
                self.profile.get('organization', {}).get('timezone'))
        require(isinstance(zone, str) and zone.strip())
        self.day = now.astimezone(ZoneInfo(zone)).date()
        # Friday through Thursday review the same Monday-based sample.
        self.due = week_of(self.day - timedelta(days=4))
        self.week = week_of(self.day)
        self.path = self.folder / ('weekly-review-' + self.binding + '.json')
        self.now = now

    def enroll(self, key, access):
        require(self.endpoint and self.active and KEY.fullmatch(key))
        require(access == ('pull' if self.reviewer else 'submit'))
        path = self.folder/ACCESS
        # Never silently replace an existing grant or put credentials in a web response.
        self.current()
        with open(path, 'x', encoding='utf-8', opener=private_opener) as entry:
            json.dump(dict(schema=1, access=access, key=key, binding=self.binding,
                           grant=secrets.token_hex(16), destination=self.destination), entry)

    def current(self):
        other = Scope(self.root, self.role, self.now)
        require(self.profile == other.profile and self.consent == other.consent
                and self.active == other.active and self.reviewer == other.reviewer)


def private_opener(path, flags):
    import os
    return os.open(path, flags, 0o600)


@contextmanager
def locked(scope):
    require(not (scope.folder/LOCK).is_symlink())
    with edit_lock(scope.folder, LOCK, wait=True):
        scope.current()
        data = read_local(scope.path, None)
        if data is None and not scope.path.exists():
            data = dict(schema=1, binding=scope.binding, salt=secrets.token_hex(32),
                        revision=0, weeks={}, sharing={})
        require(data['schema'] == 1 and data['binding'] == scope.binding
                and type(data['revision']) is int and type(data['weeks']) is dict)
        yield data


def persist(scope, data):
    scope.current()
    require(not scope.path.is_symlink())
    data['revision'] += 1
    save(scope.path, data)


def sharing(scope, data):
    record = data['sharing']
    return bool(scope.active and not scope.reviewer and scope.key and
                record.get('consent') == scope.consent and record.get('enabled') is True)


def settings(scope, data):
    if not scope.active or scope.reviewer or not scope.key:
        return {}
    enabled = sharing(scope, data)
    week = data['weeks'].get(scope.due, {})
    status = 'ready'
    if enabled and week.get('source') == data['sharing']['session']:
        status = 'sent' if week.get('sent') else 'pending' if week.get('batch') else 'ready'
    return dict(binding=scope.binding, revision=data['revision'], consent=scope.consent,
                disclosure=DISCLOSURE, enabled=enabled, state=status)


def buckets(rows, salt):
    # Bounded stable sample within each role, signal and outcome. Rechecking
    # an unchanged case never gives it a second chance in the same week.
    groups = {}
    for row in rows:
        outcome = signal_examples.describe(row['facts'])['decision']
        key = (outcome, row['role'], row['facts']['lane'])
        groups.setdefault(key, {})[row['id']] = row
    return [r for group in groups.values() for r in
            sorted(group.values(), key=lambda x: digest([salt, x['id']]))[:5]]


def select(rows, salt, pinned=(), preferred=()):
    """Prefer three surfaced decisions, two quiet ones and varied roles/lenses."""
    chosen = list(pinned)
    remaining = [row for row in rows if row not in chosen]
    target = ['show','quiet','show','quiet','show']
    for row in chosen:
        decision = signal_examples.describe(row['facts'])['decision']
        if decision in target:
            target.remove(decision)
    for desired in target:
        if not remaining or len(chosen)>=5:
            break
        def priority(row):
            decision = signal_examples.describe(row['facts'])['decision']
            return (decision != desired,
                    sum(r['role'] == row['role'] for r in chosen),
                    sum(r['facts']['lane'] == row['facts']['lane'] for r in chosen),
                    row['id'] not in preferred,
                    digest([salt, row['id']]))
        best = min(remaining, key=priority)
        remaining.remove(best)
        chosen.append(best)
    # Hide the order of the quotas in the blind review.
    return [*pinned, *sorted(chosen[len(pinned):], key=lambda row: digest([row['id'], salt]))]


def capture(root, profile, lane, delta, result, *, now):
    if lane not in ('technical', 'credit', 'patterns'):
        return
    root = Path(root)
    from manager_insights_sheet import capture as capture_sheet
    capture_sheet(root, profile, lane, delta, result, now=now)
    contact = read(root/'app/product-contact.json', {})
    if (not (root/'workspace/personal'/ACCESS).exists() and
            profile['identity']['email'].casefold() != contact.get('feedback_email', '').casefold()):
        return
    scope = Scope(root, None, now)
    if not scope.active or scope.profile != profile:
        return
    version = (root/'VERSION').read_text().strip()
    with locked(scope) as data:
        if not scope.reviewer and not sharing(scope, data):
            return
        week = data['weeks'].setdefault(scope.week, {})
        if week.get('votes') or week.get('batch'):
            return
        salt = data['salt']
        source = scope.grants if scope.reviewer else data['sharing']['session']
        prev = week.get('local', []) if week.get('source') == source else []
        def observed():
            since = None if scope.reviewer else datetime.fromisoformat(data['sharing']['at'])
            for identity, facts in signal_examples.examples(root, profile, lane, delta, result, now=now, since=since):
                require(facts['lane'] == lane)
                opaque = digest([salt, source, scope.week, identity, facts])[:32]
                row = dict(id=opaque, role=scope.role, week=scope.week, version=version, facts=facts)
                require(valid_row(row, scope.week))
                yield row
        pool = buckets([*prev, *observed()], salt)
        if pool and pool != prev:
            week.update(source=source, local=pool)
            persist(scope, data)


def sample(scope, data, week, monday):
    local = week.get('local', []) if week.get('source') == scope.grants else []
    remote = (week.get('team', []) if scope.key and week.get('channel') == scope.channel else [])
    rows = {r['id']:r for r in [*remote, *local] if valid_row(r, monday)}
    # Only voted cases are pinned. Late team deliveries may fill the other slots.
    votes = week.get('votes',{})
    pinned = [rows[i] for i in votes if i in rows]
    # A withdrawn case cannot create an extra review slot.
    remaining = max(0,5-len(votes))
    return select(rows.values(), data['salt'], pinned, {row['id'] for row in remote})[:len(pinned)+remaining]


def card(scope, data):
    if not scope.reviewer or not scope.active:
        return {}
    week = data['weeks'].get(scope.due, {})
    chosen = sample(scope, data, week, scope.due)
    if not chosen:
        return {}
    results = []
    pending = None
    for row in chosen:
        detail = signal_examples.describe(row['facts'])
        ident = row['id']
        vote = week.get('votes', {}).get(ident)
        rating = week.get('ratings', {}).get(ident)
        require(vote is None or vote in VOTES)
        common = dict(role=row['role'], category=detail['category'], vote=vote)
        if rating:
            require(vote and rating in RATINGS[detail['decision']])
            results.append(dict(**common, rating=rating, decision=detail['decision'], version=row['version']))
        elif pending is None:
            pending = dict(**common, id=ident, version=row['version'], facts=detail['facts'],
                           evidence=detail['evidence'], origin='local' if row in week.get('local',[]) else 'team')
            if vote:
                pending.update(decision=detail['decision'], proposal=detail['proposal'])
    return dict(binding=scope.binding, revision=data['revision'], week=scope.due, total=len(chosen),
                reviewed=len(results), case=pending, results=results, sync_issue=bool(
                    scope.key and (week.get('sync_issue') or week.get('channel') != scope.channel)))


def view(root, role, page, *, now=None):
    require(role in ('ic','manager') and page in ('card','settings'))
    scope = Scope(root, role, now or clock())
    if not scope.active or (page == 'card' and not scope.reviewer) or (page == 'settings' and not scope.key):
        return {}
    with locked(scope) as data:
        result = (card if page == 'card' else settings)(scope, data)
        scope.current()
        return result


def update(root, role, body, *, now=None):
    require(role in ('ic','manager') and type(body) is dict)
    scope = Scope(root, role, now or clock())
    with locked(scope) as data:
        require(scope.active and body['binding'] == scope.binding and type(body['revision']) is int
                and body['revision'] == data['revision'])
        action = body['action']
        if action == 'sharing':
            require(set(body) == {'action','binding','revision','enabled','consent'} and
                    type(body['enabled']) is bool and body['consent'] == scope.consent and settings(scope, data))
            require(body['enabled'] != sharing(scope, data))
            data['sharing'] = dict(enabled=body['enabled'], consent=scope.consent,
                                   session=secrets.token_hex(16), at=scope.now.isoformat())
            persist(scope, data)
            return settings(scope, data)
        require(action in ('vote','rate') and body['week'] == scope.due and scope.reviewer)
        item = card(scope, data).get('case')
        require(item and item['id'] == body['id'])
        week = data['weeks'][scope.due]
        keys = {'action','binding','revision','week','id'}
        if action == 'vote':
            require(set(body) == keys|{'vote'} and item['vote'] is None and body['vote'] in VOTES)
            week.setdefault('votes', {})[body['id']] = body['vote']
        else:
            require(set(body) == keys|{'rating'} and item['vote'] and body['rating'] in RATINGS[item['decision']])
            week.setdefault('ratings', {})[body['id']] = body['rating']
        persist(scope, data)
        return card(scope, data)
