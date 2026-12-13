"""Read-only Work connector reads for verified 1:1s due today or tomorrow."""
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
from threading import Lock, Event
from adaptive_reads import Capacity, bounded
from manager_policy import crm_matches, slack_matches
import hashlib
from time import monotonic
from zoneinfo import ZoneInfo

from dfy_runner import AppServer, cli_binary, profile_matches
import manager_continuity as continuity

_cache = {}
_inflight = {}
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
        expected=set(keys[index:index+10])
        ids=[event.get('id') for event in actual]
        if len(actual)!=len(expected) or set(ids)!=expected:
            complete=False
        for event in actual:
            if event.get('error') or event.get('id') not in expected or ids.count(event.get('id'))!=1:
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
                               'calendar_revision':event.get('sequence'),'calendar_updated_at':event.get('updated'),
                               'ends_at':ends.isoformat() if ends else None,'source_url':link,'checked_at':now.isoformat(),'visibility':'shared',
                               'verified':True,'status':'confirmed'})
    return output,complete


def item(text,url,now,**fields):
    return {'text':text,'source_url':url,'observed_at':now.isoformat(),'visibility':'shared',**fields}


def crm_filter(name, operator, value):
    return {'propertyName':name,'operator':operator,'value':value,'highValue':None,'values':[]}


def deals(call, member, floor, now, portal, *, config=None,saved=None):
    from manager_team_review import OWNER,STATUS,owner_id
    config=config or {}
    owner_field=config.get('se_owner_property') or OWNER
    status_field=config.get('se_status_property') or STATUS
    owner=owner_id(call,member)
    if not owner:
        return {},'owner_unverified',set()
    result={'worth_discussing':[]}
    ids=set()
    observed=True
    # Hourly membership excludes other open statuses. Keep checking those and
    # recently closed deals even when the Active/Tracking snapshot is current.
    saved=saved or {}
    checked=continuity.moment(saved.get('checked_at'))
    reusable=(checked and timedelta(0)<=now-checked<timedelta(hours=1)
              and saved.get('owner_id')==owner and saved.get('verified') is True
              and saved.get('inventory_complete') is True
              and saved.get('expected_count')==len(continuity.rows(saved.get('deals')))
              and all(row.get('portal_id')==portal and row.get('owner_verified') is True
                      for row in continuity.rows(saved.get('deals'))))
    for key,closed in [('current_deals',False),('recent_closed',True)]:
        filters=[crm_filter(owner_field,'EQ',owner),
                 crm_filter('hs_is_closed','EQ',str(closed).lower())]
        if not closed and reusable:
            filters.append({**crm_filter(status_field,'NOT_IN',None),'values':['Active','Tracking']})
        if closed:
            filters.append(crm_filter('closedate','GTE',str(int(floor.timestamp()*1000))))
        response=call('hubspot.search_crm_objects',{
            'objectType':'DEAL','query':None,'offset':None,'limit':8,
            'sorts':[{'propertyName':'closedate' if closed else 'hs_lastmodifieddate',
                      'direction':'DESCENDING'}],
            'filterGroups':[{'associatedWith':[],'filters':filters}],
            'properties':['dealname','closedate','hs_is_closed','hs_is_closed_won',
                          owner_field,status_field,'hs_lastmodifieddate']})
        observed=(observed and isinstance(response.get('results'),list)
                  and len(response['results'])==response.get('total',len(response['results']))
                  and not response.get('hasMore') and not response.get('has_more'))
        result[key]=[]
        if reusable and not closed:
            for row in saved['deals']:
                if continuity.source(row.get('deal_url'),('hubspot.com',)):
                    ids.add(row['deal_id'])
                    result[key].append(item(f"{row['name']} · {row['status']}",row['deal_url'],checked))
        for deal in continuity.rows(response.get('results')):
            props=continuity.obj(deal.get('properties'))
            deal_id=str(deal.get('id',''))
            title=continuity.clip(props.get('dealname'),180)
            if (not deal_id.isdigit() or str(props.get(owner_field))!=owner or not title
                    or props.get('hs_is_closed') not in (closed,str(closed).lower())):
                observed=False
                continue
            close=continuity.moment(props.get('closedate'))
            if closed and (not close or not floor<=close<=now):
                continue
            suffix=('Closed won' if props.get('hs_is_closed_won')=='true' else 'Closed lost') if closed else ''
            status=continuity.clip(props.get(status_field),40)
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
    """Only one in-flight read per verified policy, roster and evidence revision."""
    if not scope or config.get('email')!=scope['email'] or preview:
        return {}
    policy=config.get('policy') or {}
    current=config.get('valid_scope')
    if not current or 'calendar' not in policy.get('allowed',()) or not current():
        return {}
    now=observed or datetime.now(timezone.utc)
    zone=ZoneInfo(config['timezone'])
    today=now.astimezone(zone).date()
    revision=hashlib.sha256(json.dumps([packet,scope,config.get('inventories')],sort_keys=True).encode()).hexdigest()
    key=(str(Path(root).resolve()),scope['email'],policy['revision'],revision,today,zone.key)
    with _lock:
        if key in _cache and monotonic()-_cache[key][0]<TTL:
            return _cache[key][1]
        pending=_inflight.get(key)
        if not pending:
            _inflight[key]=Event()
    if pending:
        pending.wait(BUDGET)
        with _lock:
            cached=_cache.get(key)
        return cached[1] if cached and current() else {}
    try:
        result=_read_prep(root,scope,config,packet,now,zone,connect)
        if not current():
            return {}
        return remember(key,result)
    finally:
        with _lock:
            _inflight.pop(key).set()


def _read_prep(root,scope,config,packet,now,zone,connect):
    start=datetime.combine(now.astimezone(zone).date(),time.min,zone)
    result={'calendar_state':'unavailable','absence_state':'unavailable','meetings':[],'people':{},'absences':[]}
    manager_name=scope.get('manager',{}).get('name') or scope.get('name','')
    if not manager_name:
        return result
    deadline=monotonic()+BUDGET
    valid=config['valid_scope']
    policy=config['policy']
    health=Capacity(Path(root)/'workspace/personal' if root else None,scope['email'],
                    portal=policy.get('crm',{}).get('portal_id'),workspace=policy.get('workspace'))
    if not health.width('google_calendar'):
        return result
    try:
        with connect(root) as (client,thread):
            client=health.bound(client,deadline-6,valid)
            def call(name,args):
                return native(client,thread,name,args,deadline-6) if valid() else {}
            profile = call('google_calendar.get_profile',{})
            if not profile_matches({'structuredContent':profile},config['email']):
                return result
            all_meetings,complete=calendar_matches(call,scope,start,start+timedelta(days=2),manager_name,now,preview=False)
            all_meetings=[row for row in all_meetings
                          if (continuity.moment(row.get('ends_at')) or continuity.moment(row['starts_at']))>now]
            result.update(meetings=all_meetings,calendar_state='verified' if complete else 'partial')
            if config.get('absence_reader'):
                result['absences'],checked=config['absence_reader'](call,start,start+timedelta(days=10))
                result['absence_state']='verified' if checked else 'partial'
            if not all_meetings:
                return result
            history,_=calendar_matches(call,scope,start-timedelta(days=28),now,manager_name,now,preview=False)
    except (RuntimeError,TimeoutError,ValueError,OSError,KeyError,TypeError):
        result['calendar_state']='partial' if result['meetings'] else 'unavailable'
        return result

    due={row['member'] for row in all_meetings}
    sources=[provider for key,provider in [('crm','hubspot'),('slack','slack')] if key in policy['allowed']]
    def width():
        if not valid():
            return 0
        # An unavailable provider must not prevent independent authorized reads.
        capacities=[health.width(source) for source in sources]
        return min((n for n in capacities if n),default=0 if sources else 1)

    def prepare(member):
        brief={}
        coverage={'crm':'unavailable','slack':'unavailable'}
        ids=set()
        last=max((row for row in history if row['member']==member['id']),key=lambda row:row['starts_at'],default=None)
        last_at=continuity.moment(last['starts_at']) if last else None
        if last_at:
            displayed=last_at.astimezone(zone).strftime('%b %d, %Y')
            brief['last_discussion']=[item(f'Previous 1:1 on {displayed} · calendar record',last['source_url'],now)]
        floor=start-timedelta(days=14)
        if continuity.owned(packet,scope,now):
            saved=continuity.obj(continuity.obj(packet.get('people')).get(member['id']))
            topics=saved.get('opportunity_searches')
        else:
            topics=[]
        if not {'crm','slack'}.intersection(policy['allowed']) or not valid() or monotonic()>=deadline-1:
            return {**brief,'coverage':coverage}
        readers=max(1,width())
        limit=min(deadline-1,monotonic()+max(2, BUDGET/max(2,(len(due)+readers-1)//readers)))
        with connect(root) as (client,thread):
            client=health.bound(client,limit,valid)
            def call(name,args):
                return native(client,thread,name,args,limit) if valid() else {}
            if 'crm' in policy['allowed']:
                crm=call('hubspot.get_user_details',{'include':['USER_INFORMATION']})
                portal=str(policy['crm']['portal_id'])
                if crm_matches(crm,scope['email'],portal,policy['crm'].get('owner_id')):
                    crm_rows,coverage['crm'],ids=deals(call,member,floor,now,portal,
                            config=policy['crm'],saved=config.get('inventories',{}).get(member['id']))
                    brief.update(crm_rows)
            if 'slack' in policy['allowed']:
                account=call('slack.slack_read_user_profile',{'response_format':'detailed'})
                if slack_matches(account,scope['email'],policy['workspace'],policy.get('slack_id')):
                    coverage.update(decorate(call,member,max(last_at or floor,floor),last_at,brief,ids,
                                             config.get('public_deal_channels',{}),now,topics))
        return {**brief,'coverage':coverage}

    people=[member for member in scope['members'] if member['id'] in due]
    for member,task in bounded(people,prepare,width,3,deadline-1):
        try:
            result['people'][member['id']]=task.result() if task else {'coverage':{
                'crm':'unavailable','slack':'unavailable'}}
        except (RuntimeError,TimeoutError,ValueError,OSError,KeyError,TypeError):
            result['people'][member['id']]={'coverage':{'crm':'partial','slack':'unavailable'}}
    return result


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


def team_week(root,scope,prefs,selected,packet,zone,*,valid_scope=None):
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
    if valid_scope and valid_scope() and isinstance(shared,str) and shared:
        try:
            with signed_in(root) as (client,thread):
                deadline=monotonic()+10
                call=lambda tool,args:native(client,thread,tool,args,deadline) if valid_scope() else {}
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
