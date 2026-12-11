"""Project source-backed internal introductions and mutual calendar options."""
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from usage_reporting import edit_lock, read, save

FILE = 'internal-introductions.json'
BOOKINGS = 'internal-introduction-bookings.json'
SLACK_RECEIPTS = 'internal-introduction-slack.json'
DURATION = timedelta(minutes=30)
FRESH = timedelta(hours=24)
WORK_EMAIL = re.compile(r'[a-z0-9][a-z0-9._+-]*@[a-z0-9.-]+\.[a-z]{2,}')
SLACK_ID = re.compile(r'[TE][A-Z0-9]{6,}')


def organizer_email(profile):
    identity = profile.get('identity') or {}
    email = str(identity.get('email') or '').strip().lower()
    if identity.get('verified') is not True or not WORK_EMAIL.fullmatch(email):
        raise ValueError('Verify your Workbench work email before preparing an introduction.')
    return email


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Use a timezone-aware calendar time.')
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.utcoffset() is None:
        raise ValueError('Use a timezone-aware calendar time.')
    return stamp.astimezone(timezone.utc)


def short_text(value, label, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError(f'Provide {label}.')
    return value.strip()


def busy_windows(value):
    if not isinstance(value, list) or len(value) > 300:
        raise ValueError('Both calendars need exact busy-window coverage.')
    windows = []
    for block in value:
        start, end = timestamp(block['start']), timestamp(block['end'])
        if start >= end:
            raise ValueError('A calendar block has an invalid time range.')
        windows.append((start, end))
    return sorted(windows)


def normalized_availability(data, attendee, organizer):
    if not attendee or data.get('organizer') != organizer or data.get('attendee') != attendee:
        raise ValueError('Calendar coverage is for a different attendee.')
    start, end, checked = (timestamp(data.get(key)) for key in ('start', 'end', 'checked_at'))
    if not start < end <= start + timedelta(days=12):
        raise ValueError('Calendar coverage must use a bounded window of up to 12 days.')
    if checked > datetime.now(timezone.utc) + timedelta(minutes=1):
        raise ValueError('Calendar check time is in the future.')
    events = data.get('organizer_events', [])
    if not isinstance(events, list) or len(events) > 150:
        raise ValueError('Use the organizer’s bounded calendar view.')
    named = []
    for event in events:
        a, b = timestamp(event['start']), timestamp(event['end'])
        if a < b and a < end and b > start:
            named.append({'start': a.isoformat(), 'end': b.isoformat(),
                          'title': short_text(event['title'], 'the organizer event title', 125)})
    return {
        'organizer': organizer, 'attendee': attendee, 'checked_at': checked.isoformat(),
        'start': start.isoformat(), 'end': end.isoformat(),
        **{key: [{'start': a.isoformat(), 'end': b.isoformat()} for a, b in busy_windows(data.get(key))]
           for key in ('organizer_busy', 'attendee_busy')},
        'organizer_events': named,
    }


def capture(folder, value, profile, now=None):
    organizer = organizer_email(profile)
    zone = ZoneInfo((profile.get('organization') or {}).get('timezone') or 'UTC').key
    now = now or datetime.now(timezone.utc)
    name = short_text(value.get('name'), 'the attendee name', 120)
    email = value.get('email')
    if email:
        email = short_text(email, 'the attendee work email', 180).lower()
        if not WORK_EMAIL.fullmatch(email) or email == organizer or email.split('@', 1)[1] != organizer.split('@', 1)[1]:
            raise ValueError('Verify a distinct internal attendee work address.')
    identity = short_text(value.get('identity_source'), 'identity evidence', 450) if email else ''
    supplied = value.get('source') or {}
    source = {key: short_text(supplied.get(key), 'source ' + key, limit)
              for key, limit in (('id', 250), ('speaker', 150), ('quote', 1000))}
    source['at'] = timestamp(supplied.get('at')).isoformat()
    if supplied.get('meeting_label'):
        source['meeting_label'] = short_text(supplied['meeting_label'], 'the source meeting label', 180)
    if supplied.get('url'):
        url = short_text(supplied['url'], 'the source URL', 1200)
        if not url.startswith('https://'):
            raise ValueError('Use the original secure source link.')
        source['url'] = url
    status = value.get('status', 'open')
    if status not in {'open', 'already_scheduled', 'withdrawn'}:
        raise ValueError('Choose a verified request status.')
    availability = normalized_availability(value['availability'], email, organizer) if value.get('availability') else None
    outreach = value.get('outreach')
    if outreach:
        if not email or outreach.get('email') != email or not SLACK_ID.fullmatch(str(outreach.get('workspace', ''))):
            raise ValueError('Match the Slack profile to the exact corporate calendar attendee.')
        profile = outreach.get('slack_profile')
        outreach = {'email': email, 'workspace': outreach['workspace'],
                    'verified_by': short_text(outreach.get('verified_by'), 'the exact Slack identity evidence', 450),
                    'body': short_text(outreach.get('body'), 'the Slack introduction draft', 1000)}
        if profile is not None:
            if (not isinstance(profile, dict) or profile.get('team_id') != outreach['workspace']
                    or not re.fullmatch(r'U[A-Z0-9]{6,}', str(profile.get('member_id', '')))):
                raise ValueError('Use the verified Slack workspace and member ID.')
            outreach['slack_profile'] = {'team_id': outreach['workspace'], 'member_id': profile['member_id']}
    blocker = value.get('availability_blocker')
    if blocker:
        blocker = short_text(blocker, 'the availability blocker', 500)
    with edit_lock(folder, '.internal-introductions.lock'):
        path = Path(folder) / FILE
        ledger = read(path, {'items': {}})
        items = ledger['items']
        previous = next((row for row in items.values()
                         if row['source']['id'] == source['id'] and
                         (row['name'].casefold() == name.casefold() or (email and row.get('email') == email))), None)
        ident = previous['id'] if previous else 'intro:' + sha256(
            (source['id'] + '\0' + name.casefold()).encode()).hexdigest()[:20]
        record = {'id': ident, 'name': name, 'email': email, 'identity_source': identity,
                  'source': source, 'status': status, 'availability': availability,
                  'organizer': organizer, 'timezone': zone,
                  'availability_blocker': blocker,
                  'created_at': previous['created_at'] if previous else now.isoformat()}
        if outreach or (previous and previous.get('email') == email and previous.get('outreach')):
            existing_profile = (previous or {}).get('outreach', {}).get('slack_profile')
            if (outreach and previous and previous.get('email') == email and existing_profile
                    and existing_profile.get('team_id') == outreach['workspace']):
                outreach.setdefault('slack_profile', existing_profile)
            record['outreach'] = outreach or previous['outreach']
        if record != previous:
            items[ident] = record
            save(path, ledger)
        return record


def adjacent(start, end, organizer):
    before = max((b for a, b in organizer if b <= start), default=None)
    after = min((a for a, b in organizer if a >= end), default=None)
    if before and start - before > timedelta(minutes=60):
        before = None
    if after and after - end > timedelta(minutes=60):
        after = None
    gap = min((d for d in (start - before if before else None, after - end if after else None)
               if d is not None), default=timedelta(hours=2))
    return before, after, gap


def offered_slots(availability, now, zone):
    if not availability:
        return []
    checked = timestamp(availability['checked_at'])
    if not checked <= now < checked + FRESH:
        return []
    left, right = timestamp(availability['start']), timestamp(availability['end'])
    organizer = busy_windows(availability['organizer_busy'])
    attendee = busy_windows(availability['attendee_busy'])
    occupied = organizer + attendee
    candidates = []
    date = max(left, now).astimezone(zone).date()
    last = right.astimezone(zone).date()
    while date <= last:
        start = datetime.combine(date, time(9), zone)
        close = datetime.combine(date, time(17), zone)
        while date.weekday() < 5 and start + DURATION <= close:
            end = start + DURATION
            if start >= max(now + timedelta(minutes=75), left) and end <= right and not any(
                    start < busy_end and end > busy_start for busy_start, busy_end in occupied):
                before, after, gap = adjacent(start, end, organizer)
                candidates.append((gap > timedelta(minutes=15), date, gap, start, end, before, after))
            start += timedelta(minutes=15)
        date += timedelta(days=1)
    candidates.sort()
    selected = []
    for option in candidates:
        _, date, _, start, end, _, _ = option
        if any(start < row[4] and end > row[3] for row in selected):
            continue
        if any(row[1] == date for row in selected) and any(
                row[1] != date and row[0] == option[0] and all(row[1] != item[1] for item in selected)
                for row in candidates):
            continue
        selected.append(option)
        if len(selected) == 3:
            break
    result = []
    for isolated, _, _, start, end, before, after in selected:
        events = availability.get('organizer_events', [])
        near = {key: next((event['title'] for event in events if timestamp(event[clock]) == edge), None)
                for key, clock, edge in (('before_title', 'end', before), ('after_title', 'start', after))}
        result.append({'value': start.isoformat(), 'start': start.isoformat(), 'end': end.isoformat(),
                       'adjacent': not isolated,
                       'before': before.astimezone(zone).isoformat() if before else None,
                       'after': after.astimezone(zone).isoformat() if after else None, **near})
    return result


def meeting_task(record, now, crops=None):
    name = record['name']
    source = record['source']
    availability = record.get('availability')
    outreach = record.get('outreach')
    zone = ZoneInfo(record['timezone'])
    options = offered_slots(availability, now, zone)
    matches = (crops or {}).get(record.get('email'), {})
    for option in options:
        crop = matches.get(option['start'])
        filename = crop.get('filename') if isinstance(crop, dict) else crop
        if valid_crop_name(filename):
            option['calendar_crop'] = '/intro-calendar-crop/' + filename
            if isinstance(crop, dict):
                keys = ('width', 'height', 'start_x', 'start_y', 'slot_height', 'divider')
                if all(type(crop.get(key)) is int and 0 < crop[key] < 5000 for key in keys):
                    option['calendar_crop_frame'] = {key: crop[key] for key in keys}

    reason = record.get('availability_blocker') or (
        'Verify the internal calendar address.' if not record.get('email') else
        'Look up fresh availability on both calendars.' if not options else None)
    return {
        'id': record['id'], 'type': 'internal_introduction', 'lane': 'internal', 'deal_key': 'internal', 'owner': 'You',
        'title': f'Book time with {name}', 'label': f'Book a 30-minute introduction with {name}',
        'short_action': f'Choose a 30-minute time for an introduction with {name}.',
        'why': source.get('meeting_label') or 'Source conversation',
        'source_meeting_label': source.get('meeting_label'),
        'source_url': source.get('url'), 'link': source.get('url'), 'source_author': source['speaker'],
        'source_at': source['at'], 'source_excerpt': source['quote'], 'created_at': record['created_at'],
        'trigger_type': 'explicit_internal_meeting_request', 'priority': 24, 'effort_minutes': 5,
        'done_when': ('The Slack introduction and selected calendar invitation are verified.'
                      if outreach else 'The selected invitation is verified on the calendar.'),
        'delegation_form': {
            'action': 'calendar_invite', 'attendee': name, 'email': record.get('email'),
            'title': f'Coffee chat with {name}', 'blocker': reason if not options else None,
            'outreach': outreach, 'organizer': record['organizer'], 'timezone': zone.key,
            'revision': sha256(json.dumps([record['id'], record['organizer'], zone.key, record.get('email'), availability, outreach,
                                           [slot['value'] for slot in options]],
                                         sort_keys=True).encode()).hexdigest()[:20],
            'fields': [{'key': 'slot', 'type': 'choice', 'label': 'Choose a time you’re both available', 'required': True,
                        'options': options},
                       *([{'key': 'slack', 'type': 'text', 'label': 'Slack message',
                           'required': True, 'max_length': 1000, 'value': outreach['body']}] if outreach else [])],
        },
    }


def refresh_availability(folder, ident, revision, availability, profile):
    now = datetime.now(timezone.utc)
    organizer = organizer_email(profile)
    with edit_lock(folder, '.internal-introductions.lock'):
        path = Path(folder) / FILE
        ledger = read(path, {'items': {}})
        item = ledger['items'].get(ident)
        if not item or item.get('status') != 'open' or item.get('organizer') != organizer:
            raise ValueError('This introduction is no longer open.')
        current = meeting_task(item, now)['delegation_form']
        if current['revision'] != revision:
            raise ValueError('This card changed while checking. Refresh it again.')
        verified = normalized_availability(availability, item.get('email'), organizer)
        previous = item.get('availability') or {}
        if previous and timestamp(previous['checked_at']) > timestamp(verified['checked_at']):
            raise ValueError('A newer calendar check is already saved.')
        item['availability'] = verified
        item['availability_blocker'] = None
        crops = read(Path(folder) / 'intro-calendar-crops/index.json', {})
        form = meeting_task(item, now, crops)['delegation_form']
        save(path, ledger)
        return form


def valid_crop_name(name):
    return isinstance(name, str) and re.fullmatch(r'[a-z0-9-]{6,60}\.jpg', name)


def crop_asset(folder, name):
    if not valid_crop_name(name):
        return None
    path = Path(folder) / 'intro-calendar-crops' / name
    return path if not path.parent.is_symlink() and path.is_file() and not path.is_symlink() and path.stat().st_size <= 750_000 else None


def project(folder, state, now=None):
    now = now or datetime.now(timezone.utc)
    identity = (state.get('profile') or {}).get('identity') or {}
    if identity.get('verified') is not True:
        return state
    items = read(Path(folder) / FILE, {'items': {}})['items'].values()
    crops = read(Path(folder) / 'intro-calendar-crops/index.json', {})
    plan = state['morning_plan']['internal']
    known = {item.get('task_id') or item.get('id') for item in plan}
    progress = state.get('progress', {}).get('tasks', {})
    for row in items:
        ident = row['id']
        disposition = progress.get(ident, {})
        if (row['status'] != 'open' or row.get('organizer') != str(identity.get('email', '')).lower()
                or disposition.get('done') or disposition.get('archived') or ident in known):
            continue
        card = meeting_task(row, now, crops)
        state.setdefault('tasks', []).append(card)
        plan.append({**card, 'task_id': ident})
        known.add(ident)
    return state


def same_invitation(first, second):
    return ({key: value for key, value in first.items() if key != 'approved_at'} ==
            {key: value for key, value in second.items() if key != 'approved_at'})


def booking_verified(folder, ident, approval):
    saved = read(Path(folder) / BOOKINGS, {}).get(ident, {})
    if saved.get('status') != 'verified' or not same_invitation(saved['approval'], approval):
        return False
    if approval.get('slack'):
        sent = read(Path(folder) / SLACK_RECEIPTS, {}).get(ident, {})
        return sent.get('status') == 'verified' and sent.get('message') == approval['slack']
    return True


def record_intro_slack(folder, task_id, run, action, evidence=None):
    row = read(Path(folder) / 'do-for-me-batch.json', {}).get('items', {}).get(task_id, {})
    approval = row.get('approval') or {}
    message = approval.get('slack')
    if row.get('run') != run or row.get('status') != 'running' or approval.get('type') != 'calendar_invite' or not message:
        raise ValueError('Claim the selected Slack-and-calendar task first.')
    path = Path(folder) / SLACK_RECEIPTS
    with edit_lock(folder, '.introduction-slack.lock'):
        ledger = read(path, {})
        current = ledger.get(task_id)
        if action == 'slack-intent':
            if current:
                return {'can_submit': False, 'record': current}
            current = {'message': message, 'run': run, 'status': 'intent', 'at': datetime.now(timezone.utc).isoformat()}
            ledger[task_id] = current
            save(path, ledger)
            return {'can_submit': True, 'record': current}
        if action != 'slack-verify' or not current or current.get('message') != message or not isinstance(evidence, dict):
            raise ValueError('Read back the exact recorded Slack message before booking.')
        if (evidence.get('sender_email') != approval['organizer'] or evidence.get('recipient_email') != message['email']
                or evidence.get('workspace') != message['workspace'] or evidence.get('body') != message['body']
                or timestamp(evidence.get('sent_at')) < timestamp(current['at'])):
            raise ValueError('The saved Slack message does not match the approved message.')
        url = urlsplit(evidence.get('url', ''))
        if (url.scheme != 'https' or not (url.hostname or '').endswith('.slack.com')
                or not re.fullmatch(r'/archives/D[A-Z0-9]+/p\d+', url.path)):
            raise ValueError('Use the native Slack DM message permalink.')
        current.update(status='verified', url=evidence['url'], verified_at=datetime.now(timezone.utc).isoformat())
        save(path, ledger)
        return current


def record_booking(folder, task_id, run, action, evidence=None):
    row = read(Path(folder) / 'do-for-me-batch.json', {}).get('items', {}).get(task_id, {})
    approval = row.get('approval') or {}
    if row.get('run') != run or row.get('status') != 'running' or approval.get('type') != 'calendar_invite':
        raise ValueError('Claim the exact calendar task before recording its outcome.')
    if approval.get('slack'):
        sent = read(Path(folder) / SLACK_RECEIPTS, {}).get(task_id, {})
        if sent.get('status') != 'verified' or sent.get('message') != approval['slack']:
            raise ValueError('Verify the exact Slack DM before creating the calendar invitation.')
    path = Path(folder) / BOOKINGS
    with edit_lock(folder, '.introduction-booking.lock'):
        ledger = read(path, {})
        current = ledger.get(task_id)
        if action == 'intent':
            if current:
                return {'can_submit': False, 'record': current}
            record = {'approval': approval, 'run': run, 'status': 'intent',
                      'at': datetime.now(timezone.utc).isoformat()}
            ledger[task_id] = record
            save(path, ledger)
            return {'can_submit': True, 'record': record}
        if action != 'verify' or not current or not same_invitation(current['approval'], approval):
            raise ValueError('Read back the exact recorded invitation before completing the task.')
        if (not isinstance(evidence, dict) or evidence.get('organizer') != approval['organizer']
                or evidence.get('attendees') != [approval['email']]
                or evidence.get('title') != approval['title']
                or evidence.get('note', '') != approval['note']
                or timestamp(evidence.get('start')) != timestamp(approval['start'])
                or timestamp(evidence.get('end')) != timestamp(approval['end'])):
            raise ValueError('The saved event does not match the selected invitation.')
        event_id = short_text(evidence.get('event_id'), 'the native calendar event ID', 250)
        event_url = short_text(evidence.get('url'), 'the native calendar event link', 1000)
        parsed = urlsplit(event_url)
        if parsed.scheme != 'https' or parsed.hostname != 'calendar.google.com':
            raise ValueError('Use the verified native Google Calendar event link.')
        current.update(status='verified', event_id=event_id, url=event_url,
                       verified_at=datetime.now(timezone.utc).isoformat())
        save(path, ledger)
        return current
