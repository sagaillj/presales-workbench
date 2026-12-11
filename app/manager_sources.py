"""Read-only Work connector reads for verified 1:1s due today or tomorrow."""
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from dfy_runner import AppServer, cli_binary, profile_matches
import manager_continuity as continuity

_cache = {}
_lock = Lock()
TTL = 300
BUDGET = 28
PRAISE = re.compile(r'\b(thank(?:s| you)|shout.?out|kudos|great (?:job|work)|nice work|appreciate)\b',re.I)
SIGNAL = re.compile(r'\b(block(?:ed|er)|risk|escalat\w*|customer|decision|confirmed|next step|need help)\b',re.I)


def payload(reply):
    data = reply.get('structuredContent')
    if isinstance(data,dict):
        return data
    for part in reply.get('content',[]):
        if part.get('type')=='text':
            try:
                return continuity.obj(json.loads(part.get('text','')))
            except (TypeError,ValueError):
                continue
    return {}


@contextmanager
def signed_in(root):
    binary = cli_binary()
    if not binary:
        raise RuntimeError('Work Codex is unavailable.')
    with AppServer(binary,root) as client:
        yield client,client.start_thread(canary=True)


def native(client, thread, provider, args, deadline):
    remaining=deadline-monotonic()
    if remaining<=.2:
        return {}
    try:
        reply = client.call('mcpServer/tool/call',{'threadId':thread,'server':'codex_apps',
                           'tool':provider,'arguments':args},timeout=min(6,remaining))
        return payload(reply) if not reply.get('isError') else {}
    except (RuntimeError,TimeoutError,ValueError,OSError):
        return {}


def calendar_events(call, email, start, end):
    args = {'calendar_id':email,'time_min':start.isoformat(),'time_max':end.isoformat(),
            'timezone_str':start.tzinfo.key,'max_results':200}
    rows = []
    for _ in range(3):
        result = call('google_calendar.search_events',args)
        if not isinstance(result.get('events'),list):
            return rows,False
        rows.extend(continuity.rows(result['events']))
        cursor = result.get('next_page_token')
        if not cursor:
            return rows,True
        if cursor==args.get('next_page_token'):
            break
        args['next_page_token']=cursor
    return rows,False


def normalized(value):
    return ' '.join(re.findall(r'\w+',continuity.clip(value).casefold()))


def matching_title(value, manager, member):
    title = continuity.clip(value)
    explicit = re.search(r'\b(?:one[ -]on[ -]one|1\s*[:/–-]\s*1)\b',title,re.I)
    if explicit:
        title = title[:explicit.start()] + title[explicit.end():]
        title = re.sub(r'\b(?:weekly|biweekly|monthly)\b','',title,flags=re.I)
    pieces = [normalized(part) for part in re.split(r'[/|<>&↔–]|\s+and\s+',title,flags=re.I) if normalized(part)]
    leader,report = map(normalized,(manager,member))
    if not leader or not report:
        return False
    if len(pieces)==1 and explicit:
        return pieces[0].removeprefix('with ') in {report,report.split()[0]}
    return (len(pieces)==2
            and ((pieces[0] in {leader,leader.split()[0]} and pieces[1] in {report,report.split()[0]})
                 or (pieces[1] in {leader,leader.split()[0]} and pieces[0] in {report,report.split()[0]})))


def calendar_matches(call, scope, begin, end, manager_name, now, *, preview):
    events,complete = calendar_events(call,scope['email'],begin,end)
    by_event = {}
    for item in events:
        if item.get('status')!='confirmed' or item.get('start_date') or not item.get('id'):
            continue
        title = item.get('summary') or item.get('display_title')
        explicit = re.search(r'\b(?:one[ -]on[ -]one|1\s*[:/–-]\s*1)\b',continuity.clip(title),re.I)
        # Calendar nicknames are common. Explicit 1:1s still require exactly
        # the verified manager and direct report on the full event readback.
        candidates = [member for member in scope['members'] if member.get('work_email')
                      and (explicit or matching_title(title,manager_name,member['name']))]
        if candidates:
            by_event[item['id']] = candidates
    output = []
    keys = list(by_event)
    if len(keys)>40:
        keys,complete = keys[-40:],False
    for index in range(0,len(keys),10):
        response = call('google_calendar.batch_read_event',
                        {'calendar_id':scope['email'],'event_ids':keys[index:index+10]})
        actual=continuity.rows(response.get('responses'))
        if len(actual)!=len(keys[index:index+10]):
            complete=False
        for event in actual:
            if event.get('error'):
                complete=False
                continue
            starts = continuity.moment(event.get('start'))
            ends = continuity.moment(event.get('end'))
            link = continuity.source(event.get('url') or event.get('display_url'),('google.com',))
            if (not starts or not begin<=starts<end or not link or event.get('status')!='confirmed'
                    or preview and event.get('visibility') in {'private','confidential'}):
                continue
            candidates = by_event.get(event.get('id'),[])
            people = {p['email'].casefold() for p in continuity.rows(event.get('attendees'))
                      if isinstance(p.get('email'),str) and not p.get('resource')
                      and p.get('response_status')!='declined'}
            matches=[member for member in candidates if people=={scope['email'],member['work_email']}]
            if len(matches)==1:
                output.append({'id':event['id'],'member':matches[0]['id'],'starts_at':starts.isoformat(),
                               'ends_at':ends.isoformat() if ends else None,'source_url':link,'checked_at':now.isoformat(),'visibility':'shared',
                               'verified':True,'status':'confirmed'})
    return output,complete


def item(text,url,now,**fields):
    return {'text':text,'source_url':url,'observed_at':now.isoformat(),'visibility':'shared',**fields}


def crm_filter(name, operator, value):
    return {'propertyName':name,'operator':operator,'value':value,'highValue':None,'values':[]}


def deals(call, member, floor, now, portal):
    identity=call('hubspot.search_owners',{'searchQuery':member['work_email'],'ownerIds':None,
                                             'limit':4,'offset':None})
    matches=[row for row in continuity.rows(identity.get('owners')) if row.get('isActive') is True
             and normalized(row.get('name'))==normalized(member['name'])]
    if len(matches)!=1 or not str(matches[0].get('ownerId','')).isdigit():
        return {},'owner_unverified',set()
    owner=str(matches[0]['ownerId'])
    result={'worth_discussing':[]}
    ids=set()
    observed=True
    for key,closed in [('current_deals',False),('recent_closed',True)]:
        filters=[crm_filter('solutions_engineer_owner','EQ',owner),
                 crm_filter('hs_is_closed','EQ',str(closed).lower())]
        if closed:
            filters.append(crm_filter('closedate','GTE',str(int(floor.timestamp()*1000))))
        response=call('hubspot.search_crm_objects',{
            'objectType':'DEAL','query':None,'offset':None,'limit':8,
            'sorts':[{'propertyName':'closedate' if closed else 'hs_lastmodifieddate',
                      'direction':'DESCENDING'}],
            'filterGroups':[{'associatedWith':[],'filters':filters}],
            'properties':['dealname','closedate','hs_is_closed','hs_is_closed_won',
                          'solutions_engineer_owner','solutions_engineer_status_53','hs_lastmodifieddate']})
        observed=observed and isinstance(response.get('results'),list)
        result[key]=[]
        for deal in continuity.rows(response.get('results')):
            props=continuity.obj(deal.get('properties'))
            deal_id=str(deal.get('id',''))
            title=continuity.clip(props.get('dealname'),180)
            if not deal_id.isdigit() or props.get('solutions_engineer_owner')!=owner or not title:
                continue
            close=continuity.moment(props.get('closedate'))
            if closed and (not close or not floor<=close<=now):
                continue
            suffix=('Closed won' if props.get('hs_is_closed_won')=='true' else 'Closed lost') if closed else ''
            status=continuity.clip(props.get('solutions_engineer_status_53'),40)
            detail=' · '.join(value for value in (title,suffix,close.date().isoformat() if closed else status) if value)
            ids.add(deal_id)
            url=f'https://app.hubspot.com/contacts/{portal}/record/0-3/{deal_id}'
            result[key].append(item(detail,url,now))
            if not closed and status=='Under Review' and close and now<=close<=now+timedelta(days=7):
                result['worth_discussing'].append(item(
                    f'{title} · SE status is Under Review with a CRM close date of {close.date().isoformat()}. Confirm coverage.',url,now))
    return result,'recent_deals_checked' if observed else 'partial',ids


def slack_hits(call, filters, keywords=()):
    data=call('slack.slack_search_public',{'filters':filters,'keywords':list(keywords),'limit':10,
            'include_context':False,'response_format':'detailed','sort':'timestamp','sort_dir':'desc'})
    if not isinstance(data.get('results'),str):
        return None
    matches=[]
    for block in re.split(r'(?m)^### Result \d+ of \d+\s*$',data['results'])[1:]:
        link=re.search(r'(?m)^Permalink: \[link\]\(([^)]+)\)',block)
        stamp=re.search(r'(?m)^Message_ts: (\d+\.\d+)',block)
        text=' '.join(re.findall(r'(?m)^>\s*(.+)$',block))
        if link and stamp and text and continuity.source(link[1],('slack.com',)):
            matches.append((text,link[1],datetime.fromtimestamp(float(stamp[1]),timezone.utc)))
    return matches


def decorate(call, member, floor, last, result, ids, mapping, now, topics):
    since=floor.date().isoformat()
    slack_id=member.get('profile_url','').rsplit('/',1)[-1]
    coverage={}
    if re.fullmatch(r'[UW][A-Z0-9]{8,15}',slack_id):
        # Search is read-only and preserves Slack unread boundaries.
        hits=slack_hits(call,f'mentions:<@{slack_id}> after:{since}')
        coverage['praise']='public_search' if hits is not None else 'unavailable'
        mention=re.compile(fr'<@{slack_id}(?:\|[^>]+)?>')
        result['positive_feedback']=[item(text,url,when) for text,url,when in hits or []
                                    if mention.search(text) and PRAISE.search(text)]
    channel_ids=[mapping.get(deal_id) for deal_id in sorted(ids)]
    channel_ids=[cid for cid in channel_ids if isinstance(cid,str) and re.fullmatch(r'C[A-Z0-9]{8,15}',cid)]
    if channel_ids:
        filter_string=' '.join(f'in:<#{cid}>' for cid in channel_ids[:5])
        hits=slack_hits(call,f'{filter_string} after:{since}')
        coverage['slack']='mapped_public_search' if hits is not None else 'unavailable'
        result['deal_slack']=[item(text,url,when) for text,url,when in hits or [] if SIGNAL.search(text)]
        result['since_last']=[row for row in result['deal_slack'] if last and continuity.moment(row['observed_at'])>last]
    opportunities=[]
    for setting in continuity.rows(topics)[:2]:
        kind=setting.get('kind')
        topic=continuity.clip(setting.get('topic'),72)
        channel=setting.get('channel')
        if (not topic or '"' in topic or kind not in continuity.KINDS_OPPORTUNITY
                or not isinstance(channel,str) or not re.fullmatch(r'C[A-Z0-9]{8,15}',channel)):
            continue
        hits=slack_hits(call,f'in:<#{channel}> after:{(now-timedelta(days=10)).date().isoformat()}',[f'"{topic}"'])
        for text,url,when in hits or []:
            if topic.casefold() not in text.casefold() or not re.search(r'\b(apply|volunteer|sign up|hand.rais|submit|hiring)\b',text,re.I):
                continue
            deadline=re.search(r'\b(?:by|deadline:?|closes?)\s+(20\d\d-\d\d-\d\d)\b',text,re.I)
            expiry = continuity.moment((deadline[1] if deadline else '')+'T23:59:59+00:00')
            if expiry and expiry>now:
                opportunities.append(item(text,url,when,kind=kind,expires_at=expiry.isoformat(),
                                          matches_explicit_interest=topic,why=f'Matches the saved interest in {topic}.'))
    result['opportunities']=opportunities
    return coverage


def collect(root, scope, config, packet, *, preview, observed=None, connect=signed_in):
    if not scope or not config.get('email'):
        return {}
    now=observed or datetime.now(timezone.utc)
    zone=ZoneInfo(config.get('timezone') or 'America/New_York')
    today=now.astimezone(zone).date()
    key=(str(Path(root).resolve()),scope['email'],scope.get('observed_at'),today,preview,config['email'],packet.get('observed_at'))
    with _lock:
        if key in _cache and monotonic()-_cache[key][0]<TTL:
            return _cache[key][1]
    start=datetime.combine(today,time.min,zone)
    result={'calendar_state':'unavailable','absence_state':'unavailable','meetings':[],'people':{},'absences':[]}
    manager_name=scope.get('manager',{}).get('name') or scope.get('name','')
    if not manager_name:
        return result
    deadline=monotonic()+BUDGET
    try:
        with connect(root) as (client,thread):
            call=lambda name,args:native(client,thread,name,args,deadline)
            profile = call('google_calendar.get_profile',{})
            if not profile_matches({'structuredContent':profile},config['email']):
                return result
            all_meetings,complete=calendar_matches(call,scope,start,start+timedelta(days=2),manager_name,now,preview=preview)
            all_meetings=[row for row in all_meetings
                          if (continuity.moment(row.get('ends_at')) or continuity.moment(row['starts_at']))>now]
            result.update(meetings=all_meetings,calendar_state='verified' if complete else 'partial')
            if config.get('absence_reader'):
                result['absences'],checked=config['absence_reader'](call,start,start+timedelta(days=10))
                result['absence_state']='verified' if checked else 'partial'
            if not all_meetings:
                return remember(key,result)
            history,_=calendar_matches(call,scope,start-timedelta(days=28),now,manager_name,now,preview=preview)
            crm=call('hubspot.get_user_details',{'include':['USER_INFORMATION']})
            portal=crm.get('accountId')
            confirmed=(str(portal).isdigit() and continuity.obj(crm.get('userInformation')).get('email')==config['email'])
            for member in scope['members']:
                member_history=[row for row in history if row['member']==member['id']]
                if not any(row['member']==member['id'] for row in all_meetings):
                    continue
                brief={}
                last=max(member_history,key=lambda row:row['starts_at'],default=None)
                last_at=continuity.moment(last['starts_at']) if last else None
                if last_at:
                    displayed=last_at.astimezone(zone).strftime('%b %d, %Y')
                    brief['last_discussion']=[item(f'Previous 1:1 on {displayed} · calendar record',last['source_url'],now)]
                start_scan=start-timedelta(days=14)
                coverage={'crm':'unavailable'}
                ids=set()
                if confirmed:
                    crm_rows,coverage['crm'],ids=deals(call,member,start_scan,now,portal)
                    brief.update(crm_rows)
                if continuity.owned(packet,scope,now):
                    saved=continuity.obj(continuity.obj(packet.get('people')).get(member['id']))
                    topics=saved.get('opportunity_searches') if not preview else []
                else:
                    topics=[]
                coverage.update(decorate(call,member,max(last_at or start_scan,start_scan),last_at,brief,ids,
                                         config.get('public_deal_channels',{}),now,topics))
                result['people'][member['id']]={**brief,'coverage':coverage}
    except (RuntimeError,TimeoutError,ValueError,OSError):
        result['calendar_state']='partial' if result['meetings'] else 'unavailable'
    return remember(key,result)


def remember(key,result):
    with _lock:
        for old,(when,_) in list(_cache.items()):
            if monotonic()-when>=TTL:
                _cache.pop(old,None)
        _cache[key]=(monotonic(),result)
    return result


def shared_absences(call,scope,calendar_id,start,end):
    events,checked=calendar_events(call,calendar_id,start,end)
    names={}
    for member in scope['members']:
        names.setdefault(normalized(member['name']),[]).append(member['id'])
    output=[]
    labels={'ooo','out of office','pto','vacation','sabbatical','leave','parental leave'}
    for event in events:
        title=continuity.clip(event.get('summary') or event.get('display_title'))
        fields=[normalized(part) for part in title.split('/')]
        if len(fields)<3 or event.get('status')!='confirmed':
            continue
        person=fields[1] if fields[0] in labels else fields[0] if fields[1] in labels else ''
        if not person and len(fields)==4 and fields[-1].startswith('team '):
            person=fields[1]
        members=names.get(person,[])
        if len(members)!=1:
            continue
        starts=continuity.moment(event.get('start'))
        ends=continuity.moment(event.get('end'))
        all_day=bool(event.get('start_date'))
        try:
            start_day=datetime.fromisoformat(event['start_date']).date() if all_day else starts.astimezone(start.tzinfo).date()
            end_day=(datetime.fromisoformat(event['end_date']).date()-timedelta(days=1) if all_day else
                     (ends.astimezone(start.tzinfo)-timedelta(microseconds=1)).date())
        except (KeyError,ValueError,TypeError,AttributeError):
            continue
        if end_day<start_day:
            continue
        output.append({'member':members[0],'start_day':start_day.isoformat(),'end_day':end_day.isoformat(),
                       'all_day':all_day,'verified':True,'source_url':event.get('url') or event.get('display_url')})
    return output,checked


def team_week(root,scope,prefs,selected,packet,zone):
    now=datetime.now(timezone.utc)
    local=ZoneInfo(zone)
    today=now.astimezone(local).date()
    target=datetime.fromisoformat(selected).date() if selected else today
    first=target-timedelta(days=target.weekday())
    last=first+timedelta(days=6)
    if not today-timedelta(weeks=13)<=first<=today+timedelta(weeks=53):
        raise ValueError('Choose a week within the available calendar window.')
    rows=[]
    checked=False
    shared=prefs.get('shared_calendar_id')
    if prefs.get('source_reads_enabled') is True and isinstance(shared,str) and shared:
        try:
            with signed_in(root) as (client,thread):
                deadline=monotonic()+10
                call=lambda tool,args:native(client,thread,tool,args,deadline)
                profile=call('google_calendar.get_profile',{})
                if profile_matches({'structuredContent':profile},scope['email']):
                    rows,checked=shared_absences(call,scope,shared,datetime.combine(first,time.min,local),
                                                  datetime.combine(last+timedelta(days=1),time.min,local))
        except (OSError,RuntimeError,TimeoutError,ValueError):
            pass
    if not checked and continuity.owned(packet,scope,now):
        rows.extend(row for row in continuity.rows(packet.get('absences'))
                    if row.get('verified') is True and continuity.source(row.get('source_url'),('google.com',)))
    ids=continuity.report_ids(scope)
    rows=[{**row,'member_id':row['member']} for row in rows if row.get('member') in ids
          and isinstance(row.get('start_day'),str) and isinstance(row.get('end_day'),str)
          and row['start_day']<=last.isoformat() and row['end_day']>=first.isoformat()]
    overlaps=[]
    for offset in range(5):
        day=(first+timedelta(days=offset)).isoformat()
        count=len({row['member_id'] for row in rows if row.get('all_day') and row['start_day']<=day<=row['end_day']})
        if count>=2:
            overlaps.append({'count':count,'day':day})
    return {'team':scope['team'],'today':today.isoformat(),'week_start':first.isoformat(),'week_end':last.isoformat(),
            'timezone':zone,'members':scope['members'],'absences':rows,'overlaps':overlaps,
            'milestones':continuity.markers(scope,packet,first,last,now,True),
            'coverage':{'state':'partial' if checked or rows else 'unavailable',
                        'checked_at':now.isoformat() if checked else None,
                        'detail':'Shared vacation calendar checked.' if checked else 'Live vacation calendar unavailable.'}}
