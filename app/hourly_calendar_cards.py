"""Refresh verified calendar-linked card data without a model turn."""
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dfy_runner import profile_matches
from usage_reporting import edit_lock, read, save
import workbench_intros

FILE = 'hourly-calendar-occurrences.json'
INACTIVE = {'cancelled', 'canceled', 'deleted', 'declined'}
MAX_GUESTS = 8
PREP_KINDS = {'meeting_prep', 'one_on_one_prep', 'demo_prep', 'demo_build', 'meeting_attendance'}


def clock(value):
    try:
        return workbench_intros.timestamp(value)
    except (ValueError, TypeError, OverflowError):
        return None


def remember(folder, events, now):
    """An absent event proves nothing. Persist only explicit native observations."""
    observed = now.isoformat()
    updates = {}
    duplicates = set()
    for event in events:
        if not isinstance(event, dict):
            continue
        ident = event.get('id')
        start, end = clock(event.get('start')), clock(event.get('end'))
        status = event.get('status')
        rsvp = event.get('my_response_status')
        if not rsvp:
            rsvp = next((attendee.get('response_status') for attendee in (event.get('attendees') or [])
                         if isinstance(attendee, dict) and attendee.get('is_self') is True), None)
        if not isinstance(ident, str) or not ident or len(ident) > 250:
            continue
        if ident in updates:
            duplicates.add(ident)
        if status not in INACTIVE and (not start or not end or start >= end or event.get('end_time_unspecified')):
            continue
        updates[ident] = {'observed_at': observed, 'at': start.isoformat() if start else None,
                          'end_at': end.isoformat() if end else None, 'status': status,
                          'rsvp': rsvp}
    for ident in duplicates:
        updates.pop(ident, None)
    if not updates:
        return 0
    path = Path(folder) / FILE
    with edit_lock(folder, '.hourly-calendar-occurrences.lock'):
        saved = read(path, {})
        linked = tracked_occurrence_ids(folder)
        current = {ident: row for ident, row in saved.items()
                   if isinstance(row, dict) and ((ident in linked) or
                       ((checked := clock(row.get('observed_at'))) and checked >= now - timedelta(days=8)))}
        for ident, row in updates.items():
            prior = clock(current.get(ident, {}).get('observed_at'))
            if prior is None or prior <= now:
                current[ident] = row
        save(path, current)
    return len(updates)


def merge_occurrences(folder, events, now=None):
    """Apply newer clocks for exact IDs without refreshing older prep/role proof."""
    now = now or datetime.now(timezone.utc)
    saved = read(Path(folder) / FILE, {})
    merged = []
    for event in events:
        update = saved.get(event.get('id'), {})
        observed = clock(update.get('observed_at'))
        original = clock(event.get('verified_at'))
        if original and observed and original < observed <= now:
            event = {**event, **{key: update[key] for key in ('at', 'end_at', 'status', 'rsvp') if update.get(key)}}
        merged.append(event)
    return merged


def retirement_reason(task, observed, now):
    """An invite's end only settles work whose purpose was that occurrence."""
    kind = task.get('calendar_task_kind') or task.get('type')
    if kind not in PREP_KINDS or len(task.get('task_ids') or []) > 1:
        return None
    ident = task.get('calendar_event_id') or task.get('event_id')
    row = observed.get(ident, {}) if isinstance(ident, str) else {}
    checked = clock(row.get('observed_at'))
    if not checked or checked > now:
        return None
    if row.get('status') in INACTIVE or row.get('rsvp') == 'declined':
        return 'The exact Calendar invitation was canceled or declined.'
    end = clock(row.get('end_at'))
    if end and end <= now:
        return 'The exact Calendar invitation has ended. Workbench retained the task history.'
    return None


def connector_calendar(client, thread, tool, args, unpack):
    return unpack(client.call('mcpServer/tool/call', {
        'threadId': thread, 'server': 'codex_apps', 'tool': 'google_calendar.' + tool,
        'arguments': args,
    }, timeout=15))


def prep_occurrences(folder):
    rows = [row for name in ('calendar-prep-review.json', 'demo-prep-review.json')
            for row in read(Path(folder) / name, {}).get('events', [])]
    rows += read(Path(folder) / 'manager-continuity.json', {}).get('meetings', [])
    return rows


def open_calendar_tasks(folder):
    folder = Path(folder)
    plan = read(folder / 'morning-plan.json', {})
    progress = read(folder / 'progress.json', {}).get('tasks', {})
    rows = list(read(folder / 'internal-work.json', {}).get('items', []))
    rows.extend(row for lane in ('priorities', 'deal_work', 'internal') for row in plan.get(lane, []))
    for row in rows:
        kind = row.get('calendar_task_kind') or row.get('type')
        if kind not in PREP_KINDS or len(row.get('task_ids') or []) > 1:
            continue
        item = progress.get(row.get('task_id') or row.get('id'), {})
        ident = row.get('calendar_event_id') or row.get('event_id')
        if isinstance(ident, str) and ident and not any(item.get(key) for key in ('done', 'archived', 'deleted')):
            yield ident, row


def tracked_occurrence_ids(folder):
    linked = {str(row['id']) for row in prep_occurrences(folder) if isinstance(row, dict) and row.get('id')}
    linked.update(ident for ident, _ in open_calendar_tasks(folder))
    linked.update(str(row['event_id']) for row in read(Path(folder) / 'demo-preparation-signals.json', {}).get('items', [])
                  if isinstance(row, dict) and row.get('event_id'))
    return linked


def nearby_occurrence_ids(folder, now):
    lower, upper = now - timedelta(hours=26), now + timedelta(hours=3)
    rows = prep_occurrences(folder)
    recent = [row['id'] for row in rows if isinstance(row, dict)
              and isinstance(row.get('id'), str) and row['id'] and row.get('status') not in INACTIVE
              and clock(row.get('verified_at') or row.get('checked_at'))
              and (start := clock(row.get('at') or row.get('starts_at'))) and lower <= start < upper]
    saved = read(Path(folder) / FILE, {})
    direct = []
    for ident, row in open_calendar_tasks(folder):
        prior = saved.get(ident, {})
        due = clock(row.get('due_at') or row.get('due'))
        observed, end = clock(prior.get('observed_at')), clock(prior.get('end_at'))
        closed = prior.get('status') in INACTIVE or prior.get('rsvp') == 'declined'
        ended_and_rechecked = observed and end and end <= observed <= now
        if (due is None or due < upper) and not closed and not ended_and_rechecked:
            direct.append(ident)
    return list(dict.fromkeys(direct + recent))


def reconcile_occurrences(folder, client, thread, events, now, unpack):
    """An exact bounded retry can find a meeting moved outside the list window."""
    seen = {event.get('id') for event in events if isinstance(event, dict)}
    missing = [ident for ident in nearby_occurrence_ids(folder, now) if ident not in seen]
    verified = list(events)
    for ident in missing[:3]:
        try:
            result = connector_calendar(client, thread, 'read_event', {
                'calendar_id': 'primary', 'event_id': ident,
            }, unpack)
        except (OSError, RuntimeError, TimeoutError, ValueError, KeyError, TypeError):
            continue
        event = result.get('event', result)
        if isinstance(event, dict) and event.get('id') == ident:
            verified.append(event)
    return remember(folder, verified, now)


def refresh_occurrences(folder, client, thread, email, now, unpack):
    """When call logging is off, still check nearby saved prep occurrences."""
    lower, upper = now - timedelta(hours=26), now + timedelta(hours=3)
    folder = Path(folder)
    if not nearby_occurrence_ids(folder, now) or not profile_matches(client.tool(thread, 'google_calendar.get_profile', {}), email):
        return False
    response = connector_calendar(client, thread, 'search_events', {
        'calendar_id': 'primary', 'time_min': lower.isoformat(), 'time_max': upper.isoformat(),
        'timezone_str': 'America/New_York', 'max_results': 100,
    }, unpack)
    if isinstance(response.get('events'), list):
        reconcile_occurrences(folder, client, thread, response['events'], now, unpack)
    return True


def refresh_bookings(folder, client, thread, email, now, unpack, *, calendar_verified=False):
    """Batch free/busy for open, unclaimed booking cards with stale options."""
    folder = Path(folder)
    path = folder / workbench_intros.FILE
    progress = read(folder / 'progress.json', {}).get('tasks', {})
    queued = read(folder / 'do-for-me-batch.json', {}).get('items', {})
    booked = read(folder / workbench_intros.BOOKINGS, {})
    pending = {}
    for ident, row in read(path, {}).get('items', {}).items():
        guest = row.get('email')
        checked = clock((row.get('availability') or {}).get('checked_at'))
        if (row.get('status') == 'open' and isinstance(guest, str)
                and workbench_intros.WORK_EMAIL.fullmatch(guest) and guest != email
                and not any(progress.get(ident, {}).get(key) for key in ('done', 'archived', 'deleted'))
                and queued.get(ident, {}).get('status') not in {'queued', 'running'}
                and not booked.get(ident)
                and (checked is None or checked <= now - timedelta(minutes=55))):
            pending[ident] = row
    guests = list(dict.fromkeys(row['email'] for row in pending.values()))[:MAX_GUESTS]
    if not guests:
        return {'state': 'unchanged', 'updated': 0}
    if not calendar_verified and not profile_matches(client.tool(thread, 'google_calendar.get_profile', {}), email):
        return {'state': 'partial', 'updated': 0, 'reason': 'Calendar identity unavailable'}
    local = now.astimezone(ZoneInfo('America/New_York'))
    left = datetime.combine(local.date(), time.min, local.tzinfo)
    right = left + timedelta(days=10)
    response = connector_calendar(client, thread, 'get_availability', {
        'calendar_ids': ['primary', *guests], 'time_min': left.isoformat(),
        'time_max': right.isoformat(), 'response_timezone_str': 'UTC',
    }, unpack)
    calendars = response.get('calendars')
    if not isinstance(calendars, list):
        return {'state': 'partial', 'updated': 0, 'reason': 'Free/busy unavailable'}
    busy = {}
    seen = set()
    for row in calendars:
        if not isinstance(row, dict):
            continue
        ident = row.get('calendar_id')
        ident = email if ident == 'primary' else ident
        if ident not in (email, *guests):
            continue
        if ident in seen:
            busy.pop(ident, None)
            continue
        seen.add(ident)
        if row.get('errors'):
            continue
        try:
            workbench_intros.busy_windows(row.get('busy'))
        except (KeyError, TypeError, ValueError):
            continue
        busy[ident] = row['busy']
    if email not in busy:
        return {'state': 'partial', 'updated': 0, 'reason': 'Organizer free/busy unavailable'}
    organizer_windows = set(workbench_intros.busy_windows(busy[email]))
    updated = 0
    with edit_lock(folder, '.internal-introductions.lock'):
        ledger = read(path, {'items': {}})
        queued = read(folder / 'do-for-me-batch.json', {}).get('items', {})
        progress = read(folder / 'progress.json', {}).get('tasks', {})
        booked = read(folder / workbench_intros.BOOKINGS, {})
        for ident, row in pending.items():
            current = ledger['items'].get(ident)
            guest = row['email']
            if (current != row or guest not in busy or booked.get(ident)
                    or queued.get(ident, {}).get('status') in {'queued', 'running'}
                    or any(progress.get(ident, {}).get(key) for key in ('done', 'archived', 'deleted'))):
                continue
            named = (row.get('availability') or {}).get('organizer_events', [])
            # Free/busy contains no event titles. Retain labels only for unchanged busy blocks.
            named = [event for event in named if isinstance(event, dict)
                     and (clock(event.get('start')), clock(event.get('end'))) in organizer_windows]
            current['availability'] = {'organizer': email, 'attendee': guest, 'checked_at': now.isoformat(),
                                       'start': left.isoformat(), 'end': right.isoformat(),
                                       'organizer_busy': busy[email], 'attendee_busy': busy[guest],
                                       'organizer_events': named}
            current['availability_blocker'] = None
            updated += 1
        if updated:
            save(path, ledger)
    return {'state': 'checked' if updated == len(pending) else 'partial',
            'updated': updated, 'pending': len(pending) - updated}
