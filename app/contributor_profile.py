"""Local contributor history and weekly evidence projection."""
from datetime import date, datetime, timedelta, timezone
import json
import copy
import hashlib
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from manager_continuity import clip, lock, moment, obj, read, rows, source
from manager_review import coaching, deal_url, readable, safe_packet
from one_on_one_actions import display as action_status
from usage_reporting import edit_lock

PHASES = {'Weekly portfolio', '1:1 prep'}
STATUSES = {'Active', 'Tracking'}
PACKET_LIMIT = 8_000_000
EVIDENCE_GROUPS = {'goals','priorities','watchpoints','feedback'}
INITIAL_LANES = ('hex_scorecard', 'hex_capacity', 'one_on_ones', 'pipeline', 'call_highlights', 'goals')


def now_at(at=None):
    return at or datetime.now(timezone.utc)


def local_day(value, zone):
    return value.astimezone(ZoneInfo(zone)).date()


def week_of(day):
    return day-timedelta(days=day.weekday())


def initial_checks(scope, packet, at=None):
    """Plan the missing baseline lanes for every current direct report."""
    now=now_at(at)
    people=obj(packet.get('people')) if safe_packet(packet,scope,now) else {}
    checks=[]
    for member in scope['members']:
        baseline=obj(obj(people.get(member['id'])).get('initial_review'))
        pending=[lane for lane in INITIAL_LANES
                 if obj(baseline.get(lane)).get('state') not in ('verified','unavailable')]
        if pending:
            checks.append({'member':member['id'],'lanes':pending})
    return checks


def plan(scope, packet, forthcoming, at=None, zone='America/New_York'):
    """Admit a single completed review per report and intended week."""
    now=now_at(at)
    today=local_day(now,zone)
    tomorrow=today+timedelta(days=1)
    people=obj(packet.get('people')) if safe_packet(packet,scope,now) else {}
    jobs=[]
    for member in scope['members']:
        ident=member['id']
        meeting=min((row for row in rows(forthcoming)
                     if row.get('member')==ident and row.get('verified') is True and row.get('status')=='confirmed'
                     and source(row.get('source_url'),('google.com',)) and moment(row.get('starts_at'))
                     and clip(row.get('id'),200) and local_day(moment(row['starts_at']),zone)==tomorrow),
                    key=lambda row:row['starts_at'],default=None)
        if not meeting and today.weekday()>4:
            continue
        end=tomorrow if meeting else today
        week=week_of(end).isoformat()
        checkpoint=obj(obj(obj(people.get(ident)).get('weeks')).get(week))
        # A portfolio check satisfies the pipeline lane. It never substitutes
        # for the day-before recording lane on an actual 1:1 week.
        recovery=obj(checkpoint.get('recovery'))
        def due(lane):
            retry=moment(obj(recovery.get(lane)).get('retry_after'))
            return checkpoint.get(lane)!='verified' and (not retry or retry<=now)
        pipeline=due('pipeline')
        calls=bool((meeting or checkpoint.get('calls')=='partial') and due('calls'))
        if pipeline or calls:
            jobs.append({'member':ident,'week':week,'phase':'1:1 prep' if meeting else 'Weekly portfolio',
                         'meeting':meeting['id'] if meeting else None,'pipeline':pipeline,'calls':calls,
                         'start':(end-timedelta(days=7)).isoformat(),'end':end.isoformat(),
                         'checked_through':now.isoformat(),
                         'pending_ids':{key:obj(recovery.get(key)).get('pending_ids',[])
                                        for key in ('calls','pipeline') if checkpoint.get(key)=='partial'}})
    return jobs


def evidence(values, now, preview):
    items=[]
    for row in rows(values):
        checked=moment(row.get('observed_at'))
        text=clip(row.get('text'))
        link=source(row.get('source_url'))
        if (row.get('verified') is True and readable(row,preview) and checked
                and checked<=now and text and link):
            items.append({'text':text,'source_url':link,'observed_at':checked.isoformat()})
    return sorted(items,key=lambda row:row['observed_at'],reverse=True)[:8]


def meetings(values, now, preview, *, progress=None, observer=None):
    result={}
    for row in rows(values):
        ident=clip(row.get('id'),200)
        begins=moment(row.get('starts_at'))
        ends=moment(row.get('ends_at'))
        seen=moment(row.get('observed_at'))
        location=source(row.get('source_url'),('google.com',))
        if (not ident or not begins or not ends or not seen or not location or row.get('verified') is not True
                or not readable(row,preview) or row.get('status')!='confirmed' or not begins<ends<=seen<=now):
            continue
        previous=result.get(ident)
        if previous and previous['seen']>=seen:
            continue
        summary=obj(row.get('summary'))
        summary_link=source(summary.get('source_url'))
        proof=[]
        if summary.get('local_source')=='wispr':
            for item in rows(summary.get('proof'))[:4]:
                cue=clip(item.get('offset'),12)
                name=clip(item.get('speaker'),100)
                excerpt=clip(item.get('text'),380)
                if cue and name and excerpt:
                    proof.append({'offset':cue,'speaker':name,'text':excerpt})
        summary_text=(clip(summary.get('text'),780) if summary.get('verified') is True
                      and (summary_link or proof) and readable(summary,preview) else '')
        result[ident]={'id':ident,'at':begins.isoformat(),'seen':seen,'source_url':location,
                       'summary':summary_text,'summary_url':summary_link if summary_text else None,
                       'summary_proof':proof if summary_text else [],
                       'actions':action_status(summary.get('actions'),progress,observer=observer,preview=preview,at=now) if summary_text else [],
                       'commitments':evidence(summary.get('commitments'),now,preview) if summary_text else []}
    return [{key:value for key,value in item.items() if key!='seen'}
            for item in sorted(result.values(),key=lambda row:row['at'],reverse=True)[:70]]


def shared_profile(scope, member, packet, reviews, *, at=None, progress=None, observer=None):
    """Return only evidence explicitly shared with the contributor."""
    now=now_at(at)
    person=next((row for row in scope['members'] if row['id']==member),None) if scope else None
    if not person:
        return None
    data=obj(obj(packet.get('people')).get(member)) if safe_packet(packet,scope,now) else {}
    notes=[]
    for row in rows(data.get('meetings')):
        summary=obj(row.get('summary'))
        if not readable(row,True) or not readable(summary,True):
            continue
        actions=[]
        for action in rows(summary.get('actions')):
            if not readable(action,True):
                continue
            completion=obj(action.get('completion'))
            actions.append(action if readable(completion,True) else {**action,'completion':None})
        notes.append({**row,'summary':{**summary,'actions':actions}})
    history=meetings(notes,now,True,progress=progress,observer=observer)
    highlights=obj(coaching(scope,reviews,preview=True,at=now)['people'].get(member))
    team_name, separator, _=scope.get('team','').partition('’s direct reports')
    manager=scope.get('name') or (team_name if separator else None)
    return {'name':person['name'],'manager':manager,
            'history':[{key:row[key] for key in ('at','summary','source_url','summary_url')}
                       for row in history if row['summary']],
            'commitments':[row for meeting in history for row in [*meeting['actions'],*meeting['commitments']]],
            'goals':evidence(data.get('goals'),now,True),
            'highlights':highlights.get('highlights',[])}


def workspace_identity(folder, identity):
    """Public fields for the verified local account, using its own directory row."""
    if identity.get('verified') is not True:
        return {}
    email = clip(identity.get('email'), 180).casefold()
    directory = obj(read(Path(folder)/'workbench-usage-directory.json', max_size=PACKET_LIMIT).get('people'))
    person = obj(directory.get(email))
    slack_id = clip(identity.get('slack_id') or person.get('slack_id'), 32)
    if not email or person.get('email') != email or person.get('slack_id') != slack_id or not person.get('verified_at'):
        person = {}
    photo = clip(identity.get('avatar_url') or person.get('avatar_url'), 350)
    if not (re.fullmatch(r'https://ca\.slack-edge\.com/[A-Z0-9]+-' + re.escape(slack_id) + r'-[0-9a-f]+-(?:72|192|512)', photo)
            or re.fullmatch(r'https://avatars\.slack-edge\.com/\d{4}-\d\d-\d\d/[\w.-]+', photo)):
        photo = None
    manager = obj(person.get('manager'))
    fields={'avatar_url':photo,'title':clip(identity.get('title'),120),
            'manager':clip(manager.get('name'),120) if manager.get('verified_at') else None}
    return {key:value for key,value in fields.items() if value}


def own_shared_profile(folder, identity, *, at=None):
    """Read a locally supplied, verified shared packet for the signed-in identity."""
    email=clip(identity.get('email'),180).casefold()
    if identity.get('verified') is not True or not email:
        return None
    packet=read(folder/'shared-coaching-profile.json',max_size=PACKET_LIMIT)
    manager=clip(packet.get('owner_email'),180).casefold()
    member=clip(packet.get('member'),120)
    name=clip(identity.get('display_name') or identity.get('name'),120)
    header=workspace_identity(folder,identity)
    if packet.get('contributor_email')!=email or not manager or manager==email or not member:
        return {**header,'name':name or None,'history':[],'commitments':[],'goals':[],'highlights':[]}
    scope={'email':manager,'name':clip(packet.get('manager_name'),120),
           'members':[{'id':member,'name':name or clip(packet.get('contributor_name'),120)}]}
    profile=shared_profile(scope,member,packet,packet,at=at)
    return {**header,**profile,'manager':profile.get('manager') or header.get('manager')}


def own_profile_metrics(snapshot, capacity=None):
    """Project the individual's own saved Hex evidence into the shared profile format."""
    history=obj(obj(snapshot.get('scorecard_history')).get('months'))
    current=obj(obj(snapshot.get('metrics')).get('revenue'))
    if current.get('month'):
        history={**history,current['month']:current}
    scores=[]
    for period, row in sorted(history.items(),reverse=True):
        if not isinstance(row,dict) or not re.fullmatch(r'\d{4}-\d{2}',period):
            continue
        link=source(row.get('source'),('hex.tech','hex.site'))
        if link:
            scores.append({'period':period,'source_url':link,'mrr_actual':row.get('actual_display') or row.get('actual'),
                           'currency':row.get('currency'),'led':row.get('led_wins'),'assisted':row.get('assisted_wins')})
    cap=obj(capacity)
    return {'scorecards':scores,'capacity':cap or None,'capacity_history':[]}


def pipeline(values, now, preview):
    records=[]
    for row in rows(values):
        at=moment(row.get('checked_at'))
        if not at or at>now or row.get('verified') is not True or not readable(row,preview):
            continue
        unique={}
        for deal in rows(row.get('deals')):
            ident=deal.get('deal_id')
            url=deal_url(deal.get('deal_url'),deal)
            title=clip(deal.get('name'),180)
            if (not ident or not title or not url or deal.get('status') not in STATUSES
                    or deal.get('owner_verified') is not True or deal.get('open') is not True):
                continue
            try: end=date.fromisoformat(str(deal.get('close_date'))).isoformat()
            except ValueError: end=None
            unique[ident]={'id':ident,'name':title,'status':deal['status'],'close_date':end,'url':url,
                           'stage_id':clip(deal.get('stage_id'),80),
                           'events':evidence(deal.get('events'),at,preview)[:3]}
        total=row.get('expected_count')
        current=len(unique)
        complete=(row.get('inventory_complete') is True and type(total) is int and total==current)
        records.append((at,unique,complete))
    if not records:
        return {'state':'unavailable','deals':[],'observed_at':None,'baseline_at':None}
    records.sort(key=lambda item:item[0],reverse=True)
    checked,latest,complete=records[0]
    prior=next((item for item in records[1:] if item[0]<checked-timedelta(days=1)),None)
    deals=[]
    for ident,row in latest.items():
        earlier=prior[1].get(ident) if prior else None
        delta=[]
        if earlier:
            if earlier['status']!=row['status']:
                delta.append(f"{earlier['status']} → {row['status']}")
            if row['stage_id'] and earlier['stage_id'] and row['stage_id']!=earlier['stage_id']:
                delta.append('Deal stage changed')
            if row['close_date'] and earlier['close_date']!=row['close_date']:
                delta.append(f"Expected close moved to {row['close_date']}")
        elif prior and prior[2]:
            delta.append('New to the Active or Tracking list')
        changes=[event for event in row['events'] if not prior or moment(event['observed_at'])>prior[0]]
        display={key:value for key,value in row.items() if key!='stage_id'}
        deals.append({**display,'delta':delta,'events':changes})
    deals.sort(key=lambda row:(row['status']!='Active',not bool(row['delta'] or row['events']),row['name'].casefold()))
    coverage='stale' if now-checked>timedelta(days=8) else 'verified' if complete else 'partial'
    removed=([{'id':ident,'name':row['name'],'url':row['url'],'change':'Removed from Active or Tracking'}
              for ident,row in prior[1].items() if ident not in latest] if complete and prior and prior[2] else [])
    return {'state':coverage,'observed_at':checked.isoformat(),'exits':removed,
            'baseline_at':prior[0].isoformat() if prior else None,'deals':deals}


def activity(data, now, preview):
    row=obj(data)
    start,end=moment(row.get('start')),moment(row.get('end'))
    numbers=(row.get('manager_messages'),row.get('contributor_messages'))
    link=source(row.get('source_url'),('slack.com',))
    if (not start or not end or not start<end<=now or not link or not readable(row,preview)
            or row.get('verified') is not True or row.get('complete') is not True
            or not all(type(number) is int and 0<=number<=100_000 for number in numbers)):
        return None
    return {'start':start.isoformat(),'end':end.isoformat(),'source_url':link,
            'manager_messages':numbers[0],'contributor_messages':numbers[1]}


def snapshot(scope, member, packet, scorecards, capacity, review, *, preview=False, at=None, backlog=None, capacity_history=(), resources=None, progress=None, observer=None):
    now=now_at(at)
    valid={row['id']:row for row in scope['members']} if scope else {}
    if member not in valid:
        return None
    person=obj(obj(packet.get('people')).get(member)) if safe_packet(packet,scope,now) else {}
    source_rows=[]
    for period,report in sorted(scorecards.items(),reverse=True):
        item=next((row for row in report.get('metrics',[]) if row['member']==member),None)
        if item:
            source_rows.append({**item,'period':period,'observed_at':report['observed_at'],'source_url':report['source_url']})
    cap=obj(capacity)
    cap_row=obj(cap.get('members')).get(member)
    time_series={}
    for item in sorted((row for row in capacity_history if row),key=lambda row:row['observed_on'],reverse=True):
        row=obj(item.get('members')).get(member)
        if row and 'capacity_t30' in row:
            time_series.setdefault(item['observed_on'][:7],{**row,'observed_on':item['observed_on'],
                                                           'source_url':item['source_url']})
    return {'person':{k:v for k,v in valid[member].items() if k!='work_email'},
            'manager':scope.get('name') or scope.get('team','').split('’s direct reports')[0],
            'preview':preview,'resources':resources or {},'pipeline':pipeline(person.get('pipeline_reviews'),now,preview),
            'history':meetings(person.get('meetings'),now,preview,progress=progress,observer=observer),
            'evidence':{key:evidence(person.get(key),now,preview) for key in EVIDENCE_GROUPS},
            'metrics':{'scorecards':source_rows,
                       'capacity':{**cap_row,'observed_on':cap['observed_on'],
                                   'source_url':cap['source_url']} if cap_row else None,
                       'capacity_history':list(time_series.values()),
                       'messages':activity(person.get('message_activity'),now,preview)},
            'needs_help':[row for row in review['queue']['cards'] if row['member']==member],
            'help_coverage':review['queue']['state'],
            'highlights':obj(review['coaching']['people'].get(member)),
            'highlight_history':[entry for entry in (backlog or []) if entry.get('highlights')]}


def _encode(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True, allow_nan=False).encode()


def _segment(path, member, owner, *, deals=None, reference=None):
    """Immutable private inventory, shared by unchanged weeks for one report."""
    if deals is not None:
        body = _encode({'member':member,'owner_email':owner,'deals':deals})
        reference = hashlib.sha256(body).hexdigest()
        if len(body)>PACKET_LIMIT:
            raise ValueError('A single contributor inventory exceeds the local size limit.')
    if not isinstance(reference,str) or not re.fullmatch('[0-9a-f]{64}',reference):
        raise ValueError('Invalid contributor inventory reference.')
    folder = path.parent / 'contributor-inventories'
    target = folder / (reference + '.json')
    if folder.is_symlink() or target.is_symlink():
        raise ValueError('Use the local contributor inventory directory.')
    if deals is not None and not target.exists():
        folder.mkdir(exist_ok=True, mode=0o700)
        with NamedTemporaryFile(dir=folder,delete=False) as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name,target)
    if not target.is_file() or target.stat().st_size>PACKET_LIMIT:
        raise ValueError('A saved contributor inventory is unavailable.')
    raw=target.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=reference:
        raise ValueError('A saved contributor inventory changed.')
    data=json.loads(raw)
    if (not isinstance(data,dict) or data.get('member')!=member or data.get('owner_email')!=owner
            or not isinstance(data.get('deals'),list)):
        raise ValueError('Contributor inventory belongs to a different report.')
    return reference,data['deals']


def load_profiles(path, scope, *, history=True, member=None, _migrating=False):
    """An absent file is the only valid empty starting state for a writer."""
    path=Path(path)
    if path.is_symlink():
        raise ValueError('Use the local contributor history.')
    try:
        size=path.stat().st_size
    except FileNotFoundError:
        return {}
    if size>(128_000_000 if _migrating else PACKET_LIMIT):
        raise ValueError('Contributor history exceeds the limit. Preserve it and migrate before retrying.')
    doc=json.loads(path.read_bytes())
    if (not isinstance(doc,dict) or not safe_packet(doc,scope,datetime.max.replace(tzinfo=timezone.utc))
            or not isinstance(doc.get('people'),dict)):
        raise ValueError('Contributor history is invalid or belongs to another manager.')
    segments={}
    for key, person in doc['people'].items():
        if not isinstance(person,dict):
            raise ValueError('Invalid contributor history.')
        for group in ('meetings','pipeline_reviews',*EVIDENCE_GROUPS):
            if group in person and (not isinstance(person[group],list)
                                   or any(not isinstance(item,dict) for item in person[group])):
                raise ValueError('Malformed contributor history.')
        if history and (member is None or member==key):
            for receipt in person.get('pipeline_reviews',[]):
                if 'deals_ref' in receipt:
                    if 'deals' in receipt:
                        raise ValueError('Ambiguous contributor inventory.')
                    reference=receipt.pop('deals_ref')
                    if not isinstance(reference,str):
                        raise ValueError('Invalid contributor inventory.')
                    if (key,reference) not in segments:
                        _,segments[key,reference]=_segment(path,key,scope['email'],reference=reference)
                    receipt['deals']=segments[key,reference]
    return doc


def migrate_profiles(path, scope):
    """Explicitly migrate oversized legacy history, keeping an exact recovery copy."""
    path=Path(path)
    with lock,edit_lock(path.parent,'.contributor-profiles.lock',wait=True):
        original=load_profiles(path,scope,_migrating=True)
        if not original or not safe_packet(original,scope,now_at()):
            raise ValueError('A verified contributor history is required.')
        raw=path.read_bytes()
        recovery=path.with_name(path.name+'.'+hashlib.sha256(raw).hexdigest()+'.backup')
        if not recovery.exists():
            with recovery.open('xb') as copy_file:
                copy_file.write(raw)
                copy_file.flush()
                os.fsync(copy_file.fileno())
        if recovery.is_symlink() or recovery.read_bytes()!=raw or path.read_bytes()!=raw:
            raise ValueError('Contributor recovery copy could not be verified.')
        _store_profiles(path,original)
        return recovery


def _store_profiles(path, result):
    # Keep the current inventory inline for the assistant. Move older snapshots
    # out of the hot file, deduplicating by manager, report and content.
    saved=copy.deepcopy(result)
    references={}
    for member, person in saved['people'].items():
        for row in person.get('pipeline_reviews',[])[1:]:
            if row.get('deals'):
                values=row.pop('deals')
                key=(member,id(values))
                if key not in references:
                    references[key],_=_segment(path,member,result['owner_email'],deals=values)
                row['deals_ref']=references[key]
    body=_encode(saved)
    if len(body)>PACKET_LIMIT:
        raise ValueError('Contributor history too large. Existing file preserved.')
    with NamedTemporaryFile(dir=path.parent,delete=False) as interim:
        interim.write(body)
        interim.flush()
        os.fsync(interim.fileno())
    staged=Path(interim.name)
    try:
        if staged.read_bytes()!=body:
            raise ValueError('Contributor history could not be verified.')
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def manager_actions(scope, incoming, stored, *, at=None):
    """Only an accepted, current, completed meeting can create a follow-up."""
    from one_on_one_actions import accepted
    now=now_at(at)
    actions=[]
    reconcile=[]
    for member, update in incoming['people'].items():
        current={row.get('id'):row for row in rows(stored['people'][member].get('meetings'))}
        for proposed in rows(obj(update).get('meetings')):
            row=current.get(proposed.get('id'))
            if not row or row.get('observed_at')!=proposed.get('observed_at'):
                continue
            if row.get('status') in {'cancelled','canceled','deleted','declined'}:
                reconcile.append({'member':member,'meeting_id':row['id'],'reason':'Check any existing commitments against cancellation.'})
                continue
            if row!=proposed:
                continue
            verified=meetings([row],now,False)
            if not verified or not verified[0]['summary']:
                continue
            summary=obj(row.get('summary'))
            for action in rows(summary.get('actions')):
                ready=accepted(action,now)
                if (not ready or ready['assignee_email']!=scope['email']
                        or action.get('member',member)!=member
                        or obj(action.get('completion')).get('verified') is True):
                    continue
                if summary.get('local_source')=='wispr':
                    if not any(cue['speaker']==ready['speaker'] and cue['offset']==ready['offset']
                               and ready['quote'] in cue['text'] for cue in verified[0]['summary_proof']):
                        continue
                elif (ready['url']!=verified[0]['summary_url']
                      or ready['speaker'].casefold() not in {str(scope.get('name') or '').casefold(),scope['email']}
                      and action.get('speaker_verified') is not True):
                    continue
                actions.append({**action,'member':member})
    return actions,reconcile


def merge_packet(path, scope, incoming, *, at=None):
    """Merge source receipts by occurrence or checked time without erasing older history."""
    now=now_at(at)
    if not scope or not safe_packet(incoming,scope,now):
        raise ValueError('Use a verified packet for this local manager.')
    current_members={row['id'] for row in scope['members']}
    updates=obj(incoming.get('people'))
    if not updates or set(updates)-current_members:
        raise ValueError('Use only current verified direct-report IDs.')
    merged_groups={'meetings':('id',70),'pipeline_reviews':('checked_at',16),
                   **{key:('source_url',24) for key in EVIDENCE_GROUPS}}
    with lock, edit_lock(Path(path).parent, '.contributor-profiles.lock', wait=True):
        old=load_profiles(path,scope,history=False)
        if old and not safe_packet(old,scope,now):
            raise ValueError('The saved manager receipt is inconsistent with the current clock.')
        people=obj(old.get('people')) if old.get('owner_email')==scope['email'] else {}
        for ident,value in updates.items():
            prior=obj(people.get(ident))
            for receipt in rows(prior.get('pipeline_reviews')):
                if 'deals_ref' in receipt:
                    _segment(path,ident,scope['email'],reference=receipt['deals_ref'])
            if not isinstance(value,dict) or any('deals_ref' in row for row in rows(value.get('pipeline_reviews'))):
                raise ValueError('Import full local contributor receipts only.')
            update=value
            for key,(id_field,limit) in merged_groups.items():
                indexed={}
                for row in rows(prior.get(key))+rows(update.get(key)):
                    version=moment(row.get('observed_at') or row.get('checked_at'))
                    item=clip(row.get(id_field),700)
                    if (not item or not version or version>now or row.get('verified') is not True
                            or key=='meetings' and not source(row.get('source_url'),('google.com',))):
                        continue
                    previous=indexed.get(item)
                    if not previous or version>=previous[0]:
                        if key=='meetings' and previous:
                            old_summary=obj(previous[1].get('summary'))
                            new_summary=obj(row.get('summary'))
                            if old_summary.get('verified') is True and new_summary.get('verified') is not True:
                                row={**row,'summary':old_summary}
                        indexed[item]=(version,row)
                    elif key=='meetings' and obj(row.get('summary')).get('verified') is True:
                        if obj(previous[1].get('summary')).get('verified') is not True:
                            indexed[item]=(previous[0],{**previous[1],'summary':row['summary']})
                prior[key]=[row for _,row in sorted(indexed.values(),key=lambda x:x[0],reverse=True)[:limit]]
            day=obj(update.get('message_activity'))
            previous_day=obj(prior.get('message_activity'))
            if activity(day,now,False) and (not moment(previous_day.get('end')) or moment(day['end'])>=moment(previous_day['end'])):
                prior['message_activity']=day
            saved_weeks=obj(prior.get('weeks'))
            for week,row in obj(update.get('weeks')).items():
                if not isinstance(row,dict):
                    continue
                before=obj(saved_weeks.get(week))
                states={}
                recovery={}
                for lane in ('pipeline','calls'):
                    values={before.get(lane),row.get(lane)}
                    if 'verified' in values:
                        states[lane]='verified'
                    elif 'partial' in values:
                        states[lane]='partial'
                        prior_attempt=obj(obj(before.get('recovery')).get(lane))
                        if row.get(lane)=='partial':
                            count=min(5,prior_attempt.get('attempts',0)+1)
                            pending=obj(row.get('pending_ids')).get(lane,[])
                            recovery[lane]={'attempts':count,'retry_after':(now+timedelta(minutes=5*2**(count-1))).isoformat(),
                                            'pending_ids':[item for item in pending if isinstance(item,str) and len(item)<=180][:800]}
                        elif prior_attempt:
                            recovery[lane]=prior_attempt
                if recovery:
                    states['recovery']=recovery
                if states:
                    saved_weeks[week]=states
            prior['weeks']=dict(sorted(saved_weeks.items(),reverse=True)[:16])
            baseline=obj(prior.get('initial_review'))
            for lane, row in obj(update.get('initial_review')).items():
                if lane not in INITIAL_LANES or not isinstance(row,dict):
                    continue
                checked=moment(row.get('checked_at'))
                state=row.get('state')
                link=source(row.get('source_url'),('hex.tech','hex.site','hubspot.com','google.com','slack.com',
                                                  'gong.io','zoom.us','wisprflow.ai'))
                reason=clip(row.get('reason'),350)
                if (not checked or checked>now or state not in ('verified','partial','unavailable')
                        or state=='verified' and not link or state!='verified' and not reason):
                    continue
                previous=moment(obj(baseline.get(lane)).get('checked_at'))
                if not previous or checked>previous:
                    baseline[lane]={'state':state,'checked_at':checked.isoformat(),
                                    **({'source_url':link} if link else {}),**({'reason':reason} if reason else {})}
            if baseline:
                prior['initial_review']=baseline
            people[ident]=prior
        result={**old,'owner_email':scope['email'],'verified':True,'observed_at':now.isoformat(),'people':people}
        path.parent.mkdir(parents=True,exist_ok=True)
        _store_profiles(path,result)
    return result
