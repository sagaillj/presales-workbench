"""Owner-only preparation from existing Calendar deltas and attributed work evidence."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit
from hourly_qci import SENSITIVE
from zoneinfo import ZoneInfo

import automation_preferences
import recommendation_checks as advice
from manager_continuity import clip, obj, rows
from manager_policy import source_enabled
from usage_reporting import edit_lock, read, save
from workbench_edition import public

FILE = 'private-manager-brief.json'
# A bare 1/1 or 1-1 can be a calendar date. Require an explicit meeting marker.
MEETING = re.compile(r'(?<!\w)(?:1\s*(?::|[- ]?on[- ]?)\s*1|one[- ]on[- ]one|1[- ]?to[- ]?1)(?!\w)', re.I)
TOPICS = {'project', 'rep_process', 'manager_process', 'friction'}


def stamp(value):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return d if d.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def address(value):
    return clip(value,254).casefold()


def context(profile, now):
    who = obj(profile.get('identity'))
    owner = address(who.get('email'))
    org = obj(profile.get('organization'))
    reporting = obj(org.get('manager'))
    manager = address(reporting.get('email'))
    verified = stamp(reporting.get('verified_at'))
    schedule = obj(profile.get('schedules'))
    prefs = obj(profile.get('preferences'))
    if (who.get('verified') is not True or not owner or '@' not in owner or '@' not in manager
            or owner == manager or profile.get('mode','personal') != 'personal'
            or not verified or not timedelta(0) <= now-verified <= timedelta(days=90)
            or public(profile.get('edition'), owner, now=now)['edition'] != 'ic'
            or schedule.get('enabled') is not True or schedule.get('state') != 'verified'
            or schedule.get('recurring_requested') is not True
            or not source_enabled(profile,'calendar')
            or not automation_preferences.state(profile)['features'].get('meeting_preparation')
            or obj(prefs.get('modules')).get('daily_closeout',True) is not True):
        return None
    if obj(schedule.get('authorization')).get('owner',owner)!=owner:
        return None
    return owner, manager, schedule.get('timezone') or org.get('timezone')


def exact_meeting(event, owner, manager):
    title = clip(event.get('summary') or event.get('title') or event.get('display_title'),200)
    if (event.get('status') != 'confirmed' or not MEETING.search(title)
            or event.get('event_type',event.get('eventType','default')) != 'default'
            or event.get('attendeesOmitted') or event.get('attendees_omitted')
            or event.get('end_time_unspecified') or event.get('endTimeUnspecified')):
        return False
    guests = set()
    organizer = address(obj(event.get('organizer')).get('email'))
    if organizer and organizer not in (owner,manager):
        return False
    attendees = event.get('attendees')
    if not isinstance(attendees,list):
        return False
    for guest in attendees:
        if not isinstance(guest,dict) or guest.get('additionalGuests') or guest.get('additional_guests'):
            return False
        if guest.get('resource') is True or guest.get('is_resource') is True:
            continue
        email = address(guest.get('email'))
        response = guest.get('response_status',guest.get('responseStatus'))
        if email in guests or (response != 'accepted' and not (email == organizer and response is None)):
            return False
        guests.add(email)
    if organizer:
        guests.add(organizer)
    return guests == {owner,manager} and event.get('my_response_status') in (None,'accepted')


def load(folder, binding):
    record = obj(read(Path(folder)/FILE,{}))
    if (record.get('owner_email'),record.get('manager_email')) != binding[:2]:
        return {'owner_email':binding[0], 'manager_email':binding[1]}
    return record


def observe(folder, email, events, now, zone):
    """Store clocks only. Explicit cancellations and changes supersede earlier observations."""
    folder = Path(folder)
    binding = context(read(folder.parent/'profile.json',{}),now)
    if not binding or binding[0] != address(email) or not binding[2]:
        return 0
    changes = {}
    for event in rows(events):
        ident = clip(event.get('id'),256)
        if not ident or event.get('calendar_id','primary') not in ('primary',binding[0]):
            continue
        start, end = [stamp(obj(event.get(k)).get('dateTime') or event.get(k)) for k in ('start','end')]
        valid = bool(start and end and start < end and now < end <= now+timedelta(days=8)
                     and end-start <= timedelta(hours=3) and exact_meeting(event,*binding[:2]))
        # Native duplicate identities are ambiguous. Suppress until the next exact read.
        if ident in changes:
            valid = False
        sequence = event.get('sequence')
        if type(sequence) is not int or sequence < 0:
            sequence = None
        changes[ident] = {'checked_at':now.isoformat(), 'sequence':sequence,
                          'start':start.isoformat() if valid else '', 'end':end.isoformat() if valid else ''}
    if not changes:
        return 0
    with edit_lock(folder,'.private-brief.lock'):
        record = load(folder,binding)
        meetings = obj(record.get('meetings'))
        kept = {}
        for key, old in meetings.items():
            expires = stamp(obj(old).get('end') or obj(old).get('inactive_until'))
            if expires and expires>now:
                kept[key]=old
        for ident, item in changes.items():
            prior = obj(kept.get(ident))
            if stamp(prior.get('checked_at')) and stamp(prior['checked_at']) > now:
                continue
            if type(prior.get('sequence')) is int and type(item['sequence']) is int and prior['sequence'] > item['sequence']:
                continue
            if item['start']:
                if prior.get('inactive_until'):
                    # A delayed confirmation must not undo a known cancellation.
                    if type(prior.get('sequence')) is int and (
                            item['sequence'] is None or item['sequence']<=prior['sequence']):
                        continue
                    if stamp(prior['checked_at'])==now:
                        continue
                kept[ident] = item
            elif prior:
                # Briefly remember only previously matched 1:1s, never unrelated events.
                item['inactive_until'] = prior.get('end') or prior['inactive_until']
                if item['sequence'] is None:
                    item['sequence'] = prior.get('sequence')
                kept[ident] = item
        if kept != meetings:
            save(folder/FILE,{**record,'meetings':kept})
    return sum(bool(item.get('start')) for item in kept.values())


def allowed_link(profile, url):
    if not isinstance(url,str) or len(url)>1024 or '\\' in url or any(ch.isspace() for ch in url):
        return False
    try:
        u = urlsplit(url)
        if u.scheme!='https' or u.port not in (None,443) or '@' in u.netloc or not u.path.strip('/'):
            return False
        params = parse_qs(u.query,keep_blank_values=True)
        if SENSITIVE.search(unquote(url)):
            return False
        if 'thread_ts' in params and (len(params['thread_ts'])!=1 or not re.fullmatch(
                r'\d+\.\d+',params['thread_ts'][0])):
            return False
    except ValueError:
        return False
    host = u.hostname or ''
    features = automation_preferences.state(profile)['features']
    if host=='mail.google.com':
        return features.get('email_action_capture') and source_enabled(profile,'email')
    if host.endswith('.slack.com'):
        return features.get('slack_action_capture') and source_enabled(profile,'slack')
    if host=='calendar.google.com':
        return source_enabled(profile,'calendar')
    return False


def capture(folder, profile, packet, now):
    binding = context(profile,now)
    if (not binding or packet.get('owner_email')!=binding[0] or packet.get('manager_email')!=binding[1]):
        raise ValueError('Confirm the current IC, reporting relationship and Calendar scope.')
    updates = packet.get('observations')
    if not isinstance(updates,list) or not 1<=len(updates)<=32:
        raise ValueError('Supply only changed weekly topics.')
    with edit_lock(folder,'.private-brief.lock'):
        record = load(folder,binding)
        notes = obj(record.get('observations'))
        current = {k:v for k,v in notes.items() if stamp(obj(v).get('at')) and now-stamp(v['at'])<=timedelta(days=7)}
        for item in updates:
            row = obj(item)
            when = stamp(row.get('at'))
            kind = row.get('kind')
            key = clip(row.get('id'),120)
            topic = clip(row.get('topic'),80)
            url = row.get('source_url')
            if (not key or not topic or kind not in TOPICS or not when or not timedelta(0)<=now-when<=timedelta(days=7)
                    or row.get('verified') is not True or row.get('status') not in ('open','resolved')
                    or not allowed_link(profile,url)):
                raise ValueError('Each topic needs current, attributed, approved source evidence.')
            if key in current and stamp(current[key]['at'])>when:
                continue
            if (row['status']=='resolved' or advice.disputed(row)
                    or (current.get(key,{}).get('status')=='resolved' and when==stamp(current[key]['at']))):
                current[key]={'at':row['at'],'status':'resolved'}
                continue
            summary, ask = clip(row.get('impact'),280), clip(row.get('ask'),220)
            if not summary or not ask or summary.casefold()==ask.casefold():
                raise ValueError('Describe the observed effect and a specific discussion question.')
            current[key]={'topic':topic,'at':row['at'],'status':'open','kind':kind,'source_url':url,
                          'impact':summary,'ask':ask}
        if current!=notes:
            save(folder/FILE,{**record,'observations':current})
        return len(updates)


def conversation(link):
    url = urlsplit(link)
    host = url.hostname
    path = url.path.rstrip('/')
    query = parse_qs(url.query)
    if host.endswith('.slack.com') and 'thread_ts' in query:
        # Collapse a reply permalink to the parent's channel and timestamp.
        parent = query['thread_ts'][0].replace('.','')
        path = path.rsplit('/',1)[0]+'/p'+parent
    elif host=='mail.google.com' and '/' in url.fragment:
        path = url.fragment.rsplit('/',1)[-1]
    elif host=='calendar.google.com' and 'eid' in query:
        path = query['eid'][0]
    return host,path


def themes(notes,profile,now):
    zone = ZoneInfo(obj(profile.get('schedules')).get('timezone') or obj(profile.get('organization')).get('timezone'))
    groups = {}
    for row in notes.values():
        when = stamp(obj(row).get('at'))
        if (when and timedelta(0)<=now-when<=timedelta(days=7) and row.get('status')=='open'
                and advice.specific(row.get('ask')) and row.get('kind') in TOPICS and allowed_link(profile,row.get('source_url'))):
            groups.setdefault((row['kind'],row['topic']),[]).append(row)
    output = []
    for (kind,_), group in groups.items():
        group.sort(key=lambda r: stamp(r['at']),reverse=True)
        recent = group[0]
        links = [recent['source_url']]
        first = conversation(links[0])
        day = stamp(recent['at']).astimezone(zone).date()
        trend = kind.endswith('_process')
        for event in group[1:]:
            if trend and stamp(event['at']).astimezone(zone).date()==day:
                continue
            if conversation(event['source_url'])!=first:
                links.append(event['source_url'])
                break
        if trend and len(links)<2:
            continue
        output.append({'kind':kind,'impact':recent['impact'],'ask':recent['ask'],
                       'links':links,'at':recent['at']})
    return sorted(output,key=lambda r:stamp(r['at']),reverse=True)[:3]


def summary(root,profile,deals,initiatives,*,now=None):
    now=now or datetime.now(timezone.utc)
    binding = context(profile,now)
    if not binding or not binding[2]:
        return {}
    zone = ZoneInfo(binding[2])
    today = now.astimezone(zone).date()
    record = load(Path(root)/'workspace/personal',binding)
    meetings = []
    for event in obj(record.get('meetings')).values():
        at,end,seen = (stamp(obj(event).get(k)) for k in ('start','end','checked_at'))
        if (at and end and seen and at.astimezone(zone).date()==today and at<end and now<end
                and timedelta(0)<=now-seen<=timedelta(hours=36)):
            meetings.append((at,end))
    if not meetings:
        return {}
    start,end = min(meetings)
    talking = []
    for item in rows(deals):
        changed = stamp(item.get('changed_at'))
        if (item.get('owner_email')!=binding[0] or not changed or
                not timedelta(0)<=now-changed<=timedelta(days=7) or not item.get('change')
                or advice.disputed(item) or not advice.specific(item.get('ask'))):
            continue
        talking.append({k:item.get(k,'') for k in ('deal_id','name','source_url','change','blocker','ask','changed_at')})
    talking.sort(key=lambda x:(bool(x['blocker']),stamp(x['changed_at'])),reverse=True)
    topics = themes(obj(record.get('observations')),profile,now)
    projects = [x for x in rows(initiatives) if x.get('scope')=='expanded' and x.get('outcome')
                and str(today-timedelta(days=6))<=x.get('date','')<=str(today)]
    if not (talking or topics or projects):
        return {}
    return {'starts':start.isoformat(),'ends':end.isoformat(),'time':start.astimezone(zone).strftime('%I:%M %p').lstrip('0'),
            'deals':talking[:5],'topics':topics,'projects':projects[:2]}
