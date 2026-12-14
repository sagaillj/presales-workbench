"""Private checks for missing deal rows in approved, complete Hex detail reports."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import automation_preferences
import deal_dossiers as dossiers
from deal_signals import current, fingerprint, instant, text
from crm_delta import ident, terminal
from manager_continuity import obj
from manager_policy import crm_matches, source_enabled, team_access
from usage_reporting import edit_lock, read, save

FILE = 'hex-reconciliation.json'
FRESH = timedelta(hours=48)
INCOMPLETE = ('partial', 'unavailable', 'delayed')
HEX = re.compile(r'https://(?:[a-z0-9-]+\.)*hex\.(?:tech|site)/[a-zA-Z0-9_./~-]{1,480}')
GAP = 'Waiting for current, complete HubSpot and Hex deal detail for the same owner and month.'


def _require(value):
    if not value:
        raise ValueError('Check current HubSpot and Hex permissions, scope and receipt clocks.')


def _scope(root, profile, now):
    # Same verified login, recurring CRM grant, portal, edition and roster as prep.
    _require(profile.get('mode', 'personal') == 'personal')
    scope = dossiers._scope(root, profile, now)
    modules = profile.get('preferences', {}).get('modules', {})
    _require(source_enabled(profile, 'hex')
             and automation_preferences.state(profile)['features']['scorecard_reconciliation'] is True
             and all(modules.get(key, True) is True for key in ('daily_closeout', 'scorecard')))
    members = {'self': (scope['owner'], 'You')}
    revision = None
    if scope['role'] == 'manager':
        from leadership_pilot import Leadership
        roster = Leadership(root, allow_sample=False).scope()
        access = team_access(profile, roster)
        _require('hex' in access.get('allowed', []) and 'crm' in access['allowed'])
        scope['team_revision'] = access['revision']
        revision = profile.get('leadership', {}).get('hex_revision')
        members = {row['id']: (row['hubspot_owner_id'], row['name']) for row in roster['members']
                   if row.get('id') != 'self' and row.get('hubspot_owner_id') in scope['emails']
                   and row.get('work_email') == scope['emails'][row['hubspot_owner_id']]}
    scope['members'] = members
    scope['revision'] = revision
    scope['credit_binding'] = fingerprint([scope['binding'], members, profile['read_requests']['hex'],
                                           revision, scope.get('team_revision')])
    return scope


def _complete(row):
    return (terminal(row) and row.get('complete',True) is True and row.get('verified',True) is True
            and not any(row.get(k) for k in ('truncated','partial','delayed','next','superseded',
                'revoked','nextPageToken','next_page','filtered_sample','sampled','contradicted',
                'conflicting_evidence','scope_changed','source_unavailable')))


def _report(scope, report, checked):
    _require(_complete(report))
    """Absence is meaningful only inside one explicitly complete detail export."""
    member = report['member']
    owner, subject = scope['members'][member]
    period = report['period']
    zone = ZoneInfo(report['timezone'])
    _require(re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', period)
             and report['subject_email'] == scope['emails'][owner]
             and str(report['se_owner_id']) == owner and report['coverage'] == 'verified')
    detail = report['hex']
    ids = detail['deal_ids']
    outcomes = detail['outcomes']
    url = detail['source_url']
    observed = instant(detail['observed_at'])
    through = instant(detail['credit_ready_through'])
    _require(detail['verified'] is True and detail['complete'] is True and _complete(detail)
             and detail.get('coverage', 'verified') == 'verified' and detail.get('total', len(ids)) == len(ids)
             and str(detail.get('se_owner_id', owner)) == owner
             and detail.get('member', member) == member
             and detail.get('timezone', report['timezone']) == report['timezone']
             and detail['account_email'] == scope['email'] and str(detail['portal_id']) == scope['portal']
             and detail['subject_email'] == report['subject_email'] and detail['period'] == period
             and (not scope['revision'] or detail.get('source_revision') == scope['revision'])
             and HEX.fullmatch(url) and '..' not in url
             and current(observed, checked, FRESH) and through and through <= observed
             and isinstance(outcomes, list) and set(outcomes) and set(outcomes) <= {'won', 'lost'}
             and isinstance(ids, list) and len(ids) <= 10000 and all(ident(key) for key in ids)
             and type(detail['expected_count']) is int and len(ids) == detail['expected_count'])
    credited = set(map(str, ids))
    _require(len(credited) == len(ids))
    return owner, subject, zone, credited, observed, through


def _compare(scope, packet, checked, *, compared=None):
    """Optionally project eligible rows in memory for the pilot. Never persist matched rows."""
    coverage = packet.get('coverage')
    if coverage in INCOMPLETE:
        return ('unavailable' if coverage == 'unavailable' else 'partial'), 0, []
    _require(coverage == 'verified' and _complete(packet) and crm_matches(obj(packet.get('crm_account')), scope['email'],
                                                    scope['portal'], scope['owner']))
    reports = packet['reports']
    _require(isinstance(reports, list) and 0 < len(reports) <= 128)
    seen, periods, items = set(), set(), []
    state, count = 'verified', 0
    for report in reports:
        key = (report['member'], report['period'])
        _require(key not in periods)
        periods.add(key)
        if report.get('coverage') in INCOMPLETE:
            state = 'partial'
            continue
        owner, subject, zone, credited, observed, through = _report(scope, report, checked)
        deals = report['deals']
        _require(isinstance(deals, list) and len(deals) + len(seen) <= 5000)
        for row in deals:
            key = str(row['deal_id'])
            url = dossiers._url(scope, key)
            at = instant(row['checked_at'])
            _require(ident(row['deal_id']) and key not in seen and str(row['se_owner_id']) == owner
                     and row.get('member', report['member']) == report['member']
                     and str(row.get('portal_id', scope['portal'])) == scope['portal']
                     and row['verified'] is True and row['source_url'] == url and current(at, checked, FRESH)
                     and row['outcome'] in ('open', 'won', 'lost'))
            seen.add(key)
            if row['outcome'] == 'open' or row.get('eligible') is False:
                continue
            if (not _complete(row) or row.get('subject_email', report['subject_email']) != report['subject_email']
                    or row.get('closed', True) is not True
                    or any(row.get('closed_'+outcome, row['outcome']==outcome) is not (row['outcome']==outcome)
                           for outcome in ('won','lost'))):
                # One disputed CRM candidate does not erase other verified comparisons.
                state = 'partial'
                continue
            _require(row['eligible'] is True and not any(row.get(k) for k in
                     ('open', 'reopened', 'archived', 'superseded', 'withdrawn')))
            closed, changed = instant(row['closed_at']), instant(row['changed_at'])
            _require(closed and changed and max(closed, changed) <= at
                     and closed.astimezone(zone).strftime('%Y-%m') == report['period'])
            # Backdating a close must not bypass the latest CRM edit or Hex posting delay.
            if row['outcome'] not in report['hex']['outcomes'] or max(closed, changed) > through:
                state = 'partial'
                continue
            count += 1
            if key not in credited or compared is not None:
                item = dict(deal_id=key, deal_name=text(row.get('name'), 160) or f'Deal {key}',
                            deal_url=url, hex_url=report['hex']['source_url'], period=report['period'],
                            member=report['member'], subject=subject, outcome=row['outcome'],
                            closed_at=closed.isoformat(), through=through.isoformat(),
                            crm_at=at.isoformat(), hex_at=observed.isoformat())
                if key not in credited:
                    items.append(item)
                if compared is not None:
                    compared.append(item)
    return state, count, items


def _store(path):
    _require(path.resolve() == path)
    if not path.exists():
        return {}
    data = read(path, {})
    _require(isinstance(data, dict) and data.pop('digest', None) == fingerprint(data)
             and data.get('schema') == 1)
    return data


def _current_rows(root, scope, items, now):
    """A newer local open assignment supersedes an earlier closed receipt."""
    if not items:
        return []
    at, assigned = dossiers._inventory(root/'workspace/personal', scope, now)
    reopened = {key: at for key in assigned}
    if scope['role'] == 'manager':
        team = read(root/'workspace/leadership/hourly-team-pipeline.json', {})
        if team.get('owner_email') == scope['email'] and team.get('revision') == scope['team_revision']:
            for member, inv in team['inventories'].items():
                at = instant(inv.get('checked_at'))
                if member in scope['members'] and inv.get('verified') is True and current(at, now, FRESH):
                    for row in inv['deals']:
                        if row.get('open') is True and str(row.get('portal_id')) == scope['portal']:
                            key = str(row['deal_id'])
                            reopened[key] = max(at, reopened.get(key, at))
    output = []
    for item in items:
        key = item['deal_id']
        _require(ident(key) and item['deal_url'] == dossiers._url(scope, key)
                 and HEX.fullmatch(item['hex_url']) and '..' not in item['hex_url']
                 and scope['members'][item['member']][1] == item['subject'])
        at = instant(item['crm_at'])
        if (current(at, now, FRESH) and current(item['hex_at'], now, FRESH)
                and (key not in reopened or reopened[key] < at)):
            output.append(item)
    return output


def _visible(root, scope, items, now):
    return [{**item, 'reason': 'Closed in HubSpot. Deal ID absent from the eligible Hex rows.',
             'action': 'Check the SE assignment and Hex filters before requesting a correction.'}
            for item in _current_rows(root, scope, items, now)]


def capture(root, profile, packet, *, now=None):
    """Replace the current comparison set, preserving no CRM payloads or Hex inventories."""
    root, now = Path(root).resolve(), now or datetime.now(timezone.utc)
    path = root/'workspace/personal'/FILE
    scope = _scope(root, profile, now)
    checked = instant(obj(packet).get('checked_at'))
    _require(current(checked, now, FRESH) and packet.get('role') == scope['role']
             and packet.get('owner_email') == scope['email'] and str(packet.get('portal_id')) == scope['portal'])
    _require(path.resolve() == path and not (path.parent/'.hex-reconciliation.lock').is_symlink())
    with edit_lock(path.parent, '.hex-reconciliation.lock', wait=True):
        prior = _store(path)
        if prior:
            _require(prior['operator'] == fingerprint([scope['email'], scope['portal']])
                     and checked >= instant(prior['checked_at']))
        try:
            state, count, items = _compare(scope, packet, checked)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError, OSError):
            # A newer incomplete read must retire any stale positive, even when malformed.
            state, count, items = 'partial', 0, []
        if prior and checked > instant(prior['checked_at']):
            # A newer envelope cannot revive a retired gap by recycling old source clocks.
            existing = {row['deal_id']: {k:v for k,v in row.items() if k not in ('reason','action')}
                        for row in prior['items']}
            eligible = [item for item in items if existing.get(item['deal_id']) == item
                        or min(instant(item['crm_at']), instant(item['hex_at'])) > instant(prior['checked_at'])]
            if len(eligible) < len(items):
                state, items = 'partial', eligible
        visible = _visible(root, scope, items, now)
        if len(visible) < len(items):
            state, items = 'partial', visible
        data = dict(schema=1, operator=fingerprint([scope['email'], scope['portal']]),
                    binding=scope['credit_binding'], checked_at=checked.isoformat(),
                    state=state, checked=count, items=items)
        if prior and checked == instant(prior['checked_at']) and prior != data:
            data.update(state='partial', checked=0, items=[])
        _require(scope == _scope(root, profile, now))
        if prior != data:
            save(path, {**data, 'digest': fingerprint(data)})
        return dict(state=data['state'], checked=data['checked'], flagged=len(data['items']))


def summary(root, profile, *, now=None):
    root, now = Path(root).resolve(), now or datetime.now(timezone.utc)
    path = root/'workspace/personal'/FILE
    empty = dict(state='unavailable', items=[])
    if not path.is_file():
        return empty
    try:
        scope = _scope(root, profile, now)
        data = _store(path)
        _require(data['binding'] == scope['credit_binding'] and current(data['checked_at'], now, FRESH))
        items = _visible(root, scope, data['items'], now)
        state = data['state'] if len(items) == len(data['items']) else 'partial'
        return dict(state=state, items=items, gap=GAP if state != 'verified' else None)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, OSError):
        return empty
