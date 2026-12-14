"""Local, owner-only coverage suggestions. No source reads, writes or routing."""
from datetime import timedelta, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import automation_preferences
import ooo
from manager_policy import source_enabled
from usage_reporting import edit_lock, read, save

FILE = 'coverage-events.json'
MAX_AGE = timedelta(days=7)


def _clock(value):
    try:
        return ooo.clock(value)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _account(profile):
    identity = profile.get('identity') or {}
    schedule = profile.get('schedules') or {}
    owner = str(identity.get('email') or '').strip().casefold()
    if (profile.get('mode') != 'demo' and identity.get('verified') is True
            and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', owner)
            and source_enabled(profile, 'calendar') and source_enabled(profile, 'crm')
            and schedule.get('recurring_requested') is True and schedule.get('enabled') is True
            and schedule.get('state') == 'verified' and schedule.get('authorization', {}).get('owner') == owner
            and automation_preferences.state(profile)['features']['deal_context_research'] is True
            and profile.get('preferences', {}).get('modules', {}).get('deal_followthrough', True) is True):
        return owner


def _folder(personal, owner):
    return Path(personal)/'out-of-office-accounts'/ooo.digest(owner)


def _sabbatical(row):
    return str(row.get('summary') or row.get('display_title')).strip().casefold() == 'sabbatical'


def _window(row, owner, zone, now):
    if (row.get('status') != 'confirmed' or row.get('end_time_unspecified') or row.get('endTimeUnspecified')
            or row.get('my_response_status') == 'declined'
            or row.get('calendar_id', 'primary') not in ('primary', owner)):
        return None
    org = row.get('organizer') or {}
    if not isinstance(org, dict) or any(
            isinstance(guest, dict) and (guest.get('self') or guest.get('is_self') or guest.get('email') == owner)
            and (guest.get('responseStatus') or guest.get('response_status')) == 'declined'
            for guest in (row.get('attendees') or [])):
        return None
    own = org.get('is_self', org.get('self'))
    email = str(org.get('email') or '').casefold()
    if own is False or (email and email != owner):
        return None
    if (row.get('event_type') or row.get('eventType')) != 'outOfOffice':
        if not (own is True or email == owner) or not _sabbatical(row):
            return None
    try:
        _, start, end = ooo.event_fields(row, zone)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None
    if start < end and end > now:
        return {'starts_at': start.isoformat(), 'ends_at': end.isoformat()}


def _planner(folder):
    windows, excluded = {}, set()
    for row in ooo.load(folder)['entries'].values():
        ref = row.get('refs', {}).get('primary', {})
        event_id = ref.get('event_id')
        if not event_id or ref.get('calendar_id') != 'primary':
            continue
        key = ooo.digest(event_id)
        if row.get('deleted') or row.get('deleting') or 'primary' in row.get('calendar_before_edit', {}):
            excluded.add(key)
        elif (row.get('source') == 'workbench' and ref.get('event_type') == 'outOfOffice'
              and row['steps']['primary']['status'] == 'saved' and row.get('primary_verified_at')):
            windows[key] = {k: row[k] for k in ('starts_at', 'ends_at')}
            windows[key]['observed'] = row['primary_verified_at']
    return windows, excluded


def _latest(planner, observed):
    # A verified planner edit may supersede a cached range even if the old
    # range is subsequently searched and found empty.
    latest = planner.copy()
    for key, row in observed.items():
        prior = _clock(latest.get(key, {}).get('observed'))
        stamp = _clock(row.get('observed'))
        if stamp and (not prior or stamp >= prior):
            latest[key] = row
    return latest


def observe(folder, owner, events, now, zone, *, complete=False, start=None, end=None):
    """Reuse primary-calendar records after account verification. Never store event content."""
    profile = read(Path(folder).parent/'profile.json', {})
    if not owner or owner != _account(profile) or not isinstance(events, list):
        return 0
    account = _folder(folder, owner)
    if not (account/FILE).exists() and not (account/ooo.FILE).exists() and not any(
        isinstance(e, dict) and (e.get('event_type') == 'outOfOffice' or
            e.get('eventType') == 'outOfOffice' or _sabbatical(e))
        for e in events
    ):
        return 0
    now = now.astimezone(timezone.utc)
    local = ZoneInfo(zone)
    with edit_lock(account, '.coverage.lock', wait=True):
        old = read(account/FILE, {})
        if old and old.get('owner_email') != owner:
            return 0
        saved = old.get('events', {})
        current = {k: row for k, row in saved.items() if isinstance(row, dict)
                   and (stamp := _clock(row.get('observed'))) and stamp >= now-MAX_AGE}
        planner, _ = _planner(account)
        seen = set()
        updates = {}
        for event in events:
            ident = event.get('id') if isinstance(event, dict) else None
            if not isinstance(ident, str) or not ident.strip() or len(ident) > 300:
                complete = False
                continue
            key = ooo.digest(ident)
            window = _window(event, owner, local, now)
            if key in seen:
                window = None  # conflicting identities are never a recommendation
                complete = False
            seen.add(key)
            if window or key in current or key in planner or key in updates:
                updates[key] = window
        if complete and start and end and start < end:
            # A fresh complete range can withdraw a moved/cancelled entry. An
            # incomplete page or ordinary delta can only update IDs it contains.
            for key, entry in _latest(planner, current).items():
                left, right = _clock(entry.get('starts_at')), _clock(entry.get('ends_at'))
                if key not in seen and left and right and left < end and right > start:
                    updates[key] = None
        for key, window in updates.items():
            last = _clock(current.get(key, {}).get('observed'))
            if not last or now >= last:
                current[key] = {'observed': now.isoformat(), **(window or {})}
        if current != saved and profile == read(Path(folder).parent/'profile.json', {}):
            save(account/FILE, {'owner_email': owner, 'events': current})
        return len(updates)


def _windows(account, owner, now):
    active, excluded = _planner(account)
    ledger = read(account/FILE, {})
    if ledger.get('owner_email') == owner:
        active = _latest(active, ledger['events'])
    for key, event in active.items():
        start, end, stamp = map(_clock, (event.get('starts_at'), event.get('ends_at'), event.get('observed')))
        if (key not in excluded and start and end and stamp and now-MAX_AGE <= stamp <= now
                and start < end and end > now):
            yield start, end


def _backup(row, owner, now):
    if not isinstance(row, dict):
        return ''
    stamp = _clock(row.get('checked_at'))
    name, email = row.get('name'), row.get('email')
    if (stamp and now-timedelta(hours=4) <= stamp <= now and isinstance(name, str)
            and 0 < len(name.strip()) <= 120 and isinstance(email, str)
            and email.casefold() != owner and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email)
            and all(row.get(k) is True for k in ('available','verified','eligible'))
            and ooo.link(row.get('source_url'))):
        return ' '.join(name.split())
    return ''


def _items(deals, windows, owner, now, zone, *, prepare):
    for deal in deals:
        checked = _clock(deal.get('checked_at'))
        if (deal.get('owner_email') != owner or not checked
                or not now-timedelta(hours=48) <= checked <= now):
            continue
        for task in deal.get('commitments', []):
            if (task.get('owner_email') != owner or task.get('verified') is not True
                    or task.get('kind') not in ('meeting','deadline') or not task.get('summary')
                    or task.get('covered') or task.get('cancelled') or task.get('completed')):
                continue
            at = _clock(task.get('at'))
            stop = _clock(task.get('end'))
            if not at or (task.get('end') and (not stop or stop <= at)):
                continue
            if task['kind'] == 'deadline':
                stop = None
            if (stop or at) <= now:
                continue
            if not any(at < right and (stop > left if stop else at >= left) for left, right in windows):
                continue
            when = at.astimezone(zone).strftime('%b %d, %I:%M %p %Z')
            risk = ('Meeting' if task['kind']=='meeting' else 'Due') + ' · ' + task['summary']
            backup = _backup(task.get('backup'), owner, now)
            ask = (f'Could you confirm whether {backup} can cover this?' if backup else
                   'Could you help arrange coverage or a temporary reassignment?')
            work = deal.get('se_work') or ''
            next_step = deal['next_step']
            draft = '\n'.join(filter(None, (
                f"My time off overlaps a commitment for {deal['name']} on {when}. {ask}",
                risk, f"Work so far · {work}" if work else '', f"Next step · {next_step}" if next_step else '',
                deal['source_url']))) if prepare else ''
            yield {'id': ooo.digest(owner, deal['portal_id'], deal['deal_id'], task['id'])[:24],
                   'deal_id': deal['deal_id'], 'deal_name': deal['name'], 'deal_url': deal['source_url'],
                   'start': at.isoformat(), 'end': stop.isoformat() if stop else '',
                   'when': when, 'risk': risk, 'contribution': work, 'next_step': next_step,
                   'backup': backup, 'draft': draft, 'source_url': task['source_url']}


def summary(root, profile, *, now=None, deals=None):
    """Join existing, current owner-verified deal commitments with confirmed absences."""
    now = ooo.current(now)
    try:
        owner = _account(profile)
        if owner:
            windows = list(_windows(_folder(Path(root)/'workspace/personal', owner), owner, now))
            if windows:
                # The private review may have already authorized and read these rows.
                if deals is None:
                    import deal_dossiers
                    deals = deal_dossiers.summary(root, profile, now=now)
                if isinstance(deals, dict):
                    deals = deals['deals']
                zone = ZoneInfo(profile.get('organization', {}).get('timezone') or
                                profile.get('schedules', {}).get('timezone') or 'UTC')
                prepare = automation_preferences.state(profile)['features']['prepared_replies'] is True
                rows = {row['id']:row for row in _items(deals, windows, owner, now, zone, prepare=prepare)}
                return {'items': sorted(rows.values(), key=lambda row: row['start'])}
    except (OSError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
        pass  # A malformed or absent private cache must never break the rest of the review.
    return {'items': []}
