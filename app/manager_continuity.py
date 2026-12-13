"""Project verified manager evidence into a small private continuity view."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

GROUPS = {'last_discussion':'Last 1:1', 'since_last':'Since the last 1:1',
          'worth_discussing':'Worth discussing', 'follow_ups':'Commitments',
          'qci_goals':'Goals and QCI', 'current_deals':'Current deals',
          'recent_closed':'Recently closed', 'deal_slack':'Deal Slack',
          'positive_feedback':'Positive feedback', 'opportunities':'Opportunities'}
LINKS = {'qci':'QCI', 'hex':'Hex', 'competencies':'SE competencies'}
HOSTS = ('slack.com','hubspot.com','google.com','gong.io','wisprflow.ai','hex.tech','hex.site')
KINDS = {'birthday':'Birthday', 'anniversary':'Work anniversary'}
KINDS_OPPORTUNITY = {'role', 'volunteer', 'hand_raise'}
lock = Lock()


def obj(value):
    return value if isinstance(value,dict) else {}


def rows(value):
    return [row for row in value if isinstance(row,dict)] if isinstance(value,list) else []


def read(path, *, max_size=1_000_000):
    try:
        if path.stat().st_size <= max_size:
            return obj(json.loads(path.read_text()))
    except (OSError, ValueError):
        pass
    return {}


def clip(text, limit=540):
    return ' '.join(text.split())[:limit] if isinstance(text,str) else ''


def source(text, hosts=HOSTS):
    try:
        url = urlsplit(clip(text,2048))
        if (url.scheme=='https' and url.hostname and not url.username and not url.password
                and any(url.hostname==h or url.hostname.endswith('.'+h) for h in hosts)):
            return url.geturl()
    except ValueError:
        pass
    return None


def moment(value):
    try:
        result = datetime.fromisoformat(value)
        return result if result.tzinfo else None
    except (TypeError,ValueError):
        return None


def owned(packet, scope, now):
    observed = moment(packet.get('observed_at'))
    return (packet.get('owner_email')==scope['email'] and packet.get('verified') is True
            and observed is not None and timedelta(0)<=now-observed<=timedelta(days=45))


def report_ids(scope):
    return {member['id'] for member in scope['members']}


def source_section(rows_in, key, now, topics, show_private):
    items = []
    seen = set()
    for row in rows(rows_in):
        stamp = moment(row.get('observed_at'))
        if not stamp or stamp>now or (not show_private and row.get('visibility')!='shared'):
            continue
        max_age = 120 if key=='qci_goals' else 45 if key=='last_discussion' else 21
        if now-stamp>timedelta(days=max_age):
            continue
        link = source(row.get('source_url'))
        text = clip(row.get('text'))
        why = ''
        if key=='opportunities':
            deadline = moment(row.get('expires_at'))
            matching = row.get('matches_explicit_interest')
            if (row.get('kind') not in KINDS_OPPORTUNITY or not deadline or deadline<=now
                    or not isinstance(matching,str) or matching.casefold() not in topics
                    or not source(link,('slack.com',))):
                continue
            why = clip(row.get('why'),160)
            if not why:
                continue
        identity = (link,text)
        if link and text and identity not in seen:
            seen.add(identity)
            items.append({'text':text, 'source_url':link,
                          'source_label':clip(row.get('source_label'),100),'why':why})
        if len(items)==5:
            break
    return items


def day_minus(day, count, holidays):
    while count:
        day -= timedelta(days=1)
        if day.weekday()<5 and day.isoformat() not in holidays:
            count -= 1
    return day


def markers(scope, packet, first, last, now, show_private):
    if not owned(packet,scope,now):
        return []
    members = report_ids(scope)
    result = {}
    for row in rows(packet.get('milestones')):
        member,kind= row.get('member'),row.get('kind')
        link = source(row.get('source_url'))
        if (member not in members or kind not in KINDS or not link
                or row.get('verified') is not True
                or (not show_private and row.get('visibility')!='shared')
                or (kind=='birthday' and row.get('share_on_team_calendar') is not True)):
            continue
        month, day = row.get('month'),row.get('day')
        if type(month) is not int or type(day) is not int:
            continue
        for year in range(first.year,last.year+1):
            try:
                when = date(year,month,day)
            except ValueError:
                continue
            if first<=when<=last:
                result[(member,kind,when)] = {'member':member,'kind':kind,'label':KINDS[kind],
                                             'day':when.isoformat(),'source_url':link}
    return sorted(result.values(),key=lambda row:(row['day'],row['member'],row['kind']))


def links(path, scope, hex_link=None):
    existing = read(path)
    saved = obj(existing.get('people')) if existing.get('owner_email')==scope['email'] else {}
    output = {}
    for person in {'all',*report_ids(scope)}:
        values = obj(saved.get(person))
        resolved = {key:source(values.get(key)) for key in LINKS}
        if person=='all' and not resolved['hex']:
            resolved['hex'] = source(hex_link,('hex.tech','hex.site'))
        output[person] = {key:url for key,url in resolved.items() if url}
    return output


def save_links(path, scope, body):
    person = clip(body.get('person'),120)
    content = body.get('links')
    if person not in {'all',*report_ids(scope)} or not isinstance(content,dict) or set(content)-LINKS.keys():
        raise ValueError('Choose a direct report or team and provide resource links.')
    values = {}
    for key,text in content.items():
        if not isinstance(text,str):
            raise ValueError('Use a supported work URL.')
        if text.strip():
            values[key] = source(text)
            if not values[key]:
                raise ValueError('Use a supported work URL.')
    with lock:
        packet = read(path)
        people = obj(packet.get('people')) if packet.get('owner_email')==scope['email'] else {}
        people[person] = values
        path.parent.mkdir(parents=True,exist_ok=True)
        with NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as pending:
            json.dump({'owner_email':scope['email'],'people':people},pending,indent=2)
        Path(pending.name).replace(path)
    return values


def snapshot(scope, packet, links_file, *, live=None, hex_link=None, show_private=False,
             observed=None, zone='America/New_York', absences=(), calendar_folder=None):
    if not scope:
        return {'cards':[],'reminders':[],'suggestions':[],'links':{},'coverage':{},'editable':False}
    now = observed or datetime.now(timezone.utc)
    today=now.astimezone(ZoneInfo(zone)).date()
    packet = packet if owned(packet,scope,now) else {}
    live = obj(live)
    members = {row['id']:row for row in scope['members']}
    resources = links(links_file,scope,hex_link)
    context = obj(packet.get('people'))
    saved_absences = [row for row in rows(packet.get('absences'))
                      if (show_private or row.get('visibility')=='shared')
                      and source(row.get('source_url'),('google.com',))]
    absences = [*absences,*rows(live.get('absences')),*saved_absences]
    meeting_rows = [*rows(live.get('meetings')),*rows(packet.get('meetings'))]
    live_covered = live.get('calendar_state')=='verified'
    if live_covered:
        meeting_rows = rows(live.get('meetings'))
    if calendar_folder and meeting_rows:
        from hourly_calendar_cards import merge_occurrences
        events = [{**row,'id':row.get('id'), 'at':row.get('starts_at'), 'end_at':row.get('ends_at'),
                   'verified_at':row.get('checked_at'), 'status':row.get('status')} for row in meeting_rows]
        events = merge_occurrences(calendar_folder, events, now)
        meeting_rows = [{**row, 'starts_at':event['at'], 'ends_at':event['end_at'],
                         'status':'declined' if event.get('rsvp')=='declined' else event['status']}
                        for row,event in zip(meeting_rows,events)]
    cards = {}
    for meeting in meeting_rows:
        member, meeting_id = meeting.get('member'),clip(meeting.get('id'),180)
        begins = moment(meeting.get('starts_at'))
        ends = moment(meeting.get('ends_at')) or begins
        meeting_url = source(meeting.get('source_url'),('google.com',))
        checked = moment(meeting.get('checked_at'))
        if (not meeting_id or meeting_id in cards or member not in members or not begins or not meeting_url
                or ends<=now or not checked or not timedelta(0)<=now-checked<=timedelta(hours=24)
                or meeting.get('verified') is not True or meeting.get('status')!='confirmed'
                or not show_private and meeting.get('visibility')!='shared'
                or not today<=begins.astimezone(ZoneInfo(zone)).date()<=today+timedelta(days=1)):
            continue
        person = obj(context.get(member))
        raw_topics = person.get('interest_topics')
        topics = {clip(topic,120).casefold() for topic in raw_topics if isinstance(topic,str)} if isinstance(raw_topics,list) else set()
        current = obj(obj(live.get('people')).get(member))
        sections = {}
        for key in GROUPS:
            candidates = rows(current.get(key)) + rows(person.get(key))
            entries = source_section(candidates,key,now,topics,show_private)
            if entries:
                sections[key] = entries
        cards[meeting_id] = {'id':meeting_id,'member':member,'name':members[member]['name'],
                             'starts_at':begins.isoformat(),'source_url':meeting_url,'sections':sections,
                             'links':{**resources['all'],**resources[member]},
                             'coverage':obj(current.get('coverage'))}
    raw_holidays = packet.get('observed_holidays')
    holidays = {value for value in raw_holidays if isinstance(value,str)} if isinstance(raw_holidays,list) else set()
    due = markers(scope,packet,today,today+timedelta(days=12),now,show_private)
    seen_absences = set()
    for row in absences:
        try:
            first=date.fromisoformat(row['start_day'])
            member=row['member']
        except (TypeError, ValueError,KeyError):
            continue
        key = (member,first)
        if member in members and first>=today and key not in seen_absences and row.get('verified') is True:
            seen_absences.add(key)
            due.append({'kind':'ooo','label':'Out of office','member':member,'day':first.isoformat(),
                        'source_url':source(row.get('source_url'),('google.com',))})
    reminders = []
    for row in due:
        start = date.fromisoformat(row['day'])
        remind = day_minus(start,3,holidays)
        if remind<=today<=start:
            reminders.append({**row,'name':members[row['member']]['name'],'remind_on':remind.isoformat()})
    prepared_around = {row['member'] for row in cards.values()}
    suggestions = []
    for member,person in context.items():
        if member not in members or member in prepared_around:
            continue
        person = obj(person)
        raw = person.get('interest_topics')
        topics = {clip(term,120).casefold() for term in raw if isinstance(term,str)} if isinstance(raw,list) else set()
        for row in source_section(person.get('opportunities'),'opportunities',now,topics,show_private):
            suggestions.append({**row,'member':member,'name':members[member]['name']})
    return {'cards':sorted(cards.values(),key=lambda row:row['starts_at']),
            'suggestions':suggestions[:6],
            'reminders':sorted(reminders,key=lambda row:(row['day'],row['name'])),
            'links':resources,'coverage':{'calendar':live.get('calendar_state','saved' if cards else 'unavailable'),
                                         'absences':live.get('absence_state','unavailable')},
            'editable':show_private, 'timezone':zone}
