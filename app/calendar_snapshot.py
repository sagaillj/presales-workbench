"""Read the current local calendar cache without changing invites or saved progress."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import json
import sqlite3

ET = ZoneInfo('America/New_York')
DEFAULT_DB = Path.home() / 'Library/Application Support/Wispr Flow/flow.sqlite'


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def zoom_url(*values):
    for value in values:
        if not isinstance(value, str):
            continue
        try:
            url = urlsplit(value)
        except ValueError:
            continue
        host = url.hostname or ''
        if (url.scheme == 'https' and not url.username and (host == 'zoom.us' or host.endswith('.zoom.us'))
                and re.match(r'^/(?:j/\d+|my/[\w.%-]+|wc/join/\d+)(?:/|$)',url.path)):
            return value
    return None


def one_on_one_profile(title, participants, owner, profiles):
    if not owner or not profiles or not re.search(r'\b1\s*(?::|[-–/]|on)\s*1\b|\bone[ -]on[ -]one\b',title or '',re.I):
        return None
    try:
        people = json.loads(participants or '[]')
    except (TypeError,ValueError):
        return None
    emails = {str(person.get('email') or '').casefold() for person in people if isinstance(person,dict)} if isinstance(people,list) else set()
    emails.discard('')
    if owner not in emails or len(emails)!=2:
        return None
    return profiles.get(next(iter(emails-{owner})))


def refresh_calendar(snapshot, review=None, now=None, db=None, *, owner=None, profiles=None, portal=None, zone=ET, existing_only=False):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(zone).date()
    start = datetime.combine(today, datetime.min.time(), zone)
    end = start + timedelta(days=28)
    result = deepcopy(snapshot)
    # Preserve known invitations on cache outages, including their original clocks.
    merged = {e['id']: e for e in result.get('schedule', []) if e.get('at') and start <= stamp(e['at']) < end}
    metadata = {event.get('id'):event for event in (review or {}).get('events', []) if isinstance(event,dict)}
    checked = now.isoformat()
    status = {'checked_at': checked, 'state': 'partial', 'basis': 'Local calendar cache; full Google Calendar coverage unverified.'}
    try:
        with closing(sqlite3.connect(Path(db or DEFAULT_DB).resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as conn:
            conn.row_factory = sqlite3.Row
            names = {column[1] for column in conn.execute('PRAGMA table_info(CalendarEvents)')}
            fields = ['externalId','title','startAtUtc','endAtUtc','syncedAt','selfResponseStatus','status']
            fields.extend(key for key in ('conferenceUrl','alternateConferenceUrl','participants') if key in names)
            rows = [dict(r) for r in conn.execute('SELECT '+','.join(fields)+' FROM CalendarEvents WHERE startAtUtc>=? AND startAtUtc<? ORDER BY startAtUtc', (int(start.timestamp()*1000), int(end.timestamp()*1000)))]
        status['source_updated'] = max((r['syncedAt'] or '' for r in rows), default=None)
        for row in rows:
            key = 'calendar:' + row['externalId']
            if existing_only and key not in merged:
                continue
            old = merged.get(key, {})
            if old.get('source_updated') and row['syncedAt'] and stamp(old['source_updated']) > stamp(row['syncedAt']):
                continue
            if (row['status'] or '').lower() in ('cancelled', 'canceled', 'deleted') or row['selfResponseStatus'] == 'declined':
                merged.pop(key, None)
                continue
            merged[key] = {**old, 'id': key, 'title': row['title'], 'at': datetime.fromtimestamp(row['startAtUtc']/1000, timezone.utc).isoformat(), 'end_at': datetime.fromtimestamp(row['endAtUtc']/1000, timezone.utc).isoformat() if row['endAtUtc'] else None, 'rsvp': row['selfResponseStatus'], 'source_updated': row['syncedAt'], 'source_kind': 'local_calendar_cache', 'basis': 'Cached invitation; attendance unverified'}
            item = merged[key]
            if 'conferenceUrl' in row or 'alternateConferenceUrl' in row:
                item['conference_url'] = zoom_url(row.get('conferenceUrl'),row.get('alternateConferenceUrl'))
            if 'participants' in row:
                item['profile_url'] = one_on_one_profile(row['title'],row['participants'],owner,profiles)
        # Absence in a partial cache cannot erase a separately verified invite.
        status['state'] = 'partial' if status['source_updated'] else 'unavailable'
    except (OSError, sqlite3.Error, ValueError) as error:
        status.update(state='unavailable', error='Calendar cache unavailable. Showing last known invitations.')
    for event in merged.values():
        saved = metadata.get(event['id'].removeprefix('calendar:'), {})
        if (str(portal or '').isdigit() and str(saved.get('deal_id') or '').isdigit()
                and saved.get('verified_at') and saved.get('source_url') and saved.get('at')
                and saved.get('status') not in {'cancelled','canceled','deleted'}
                and stamp(saved['at']) == stamp(event['at'])):
            event['deal_url'] = f'https://app.hubspot.com/contacts/{portal}/record/0-3/{saved["deal_id"]}'
    result['schedule'] = sorted(merged.values(), key=lambda e: stamp(e['at']))
    result['schedule_window'] = {'from': today.isoformat(), 'through': (today+timedelta(days=27)).isoformat(), 'basis': status['basis']}
    result['calendar_refresh'] = status
    return result
