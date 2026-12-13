"""Read-only, scoped activity index. Discovery never attests a business outcome."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from adaptive_reads import Capacity
from manager_policy import crm_matches, source_enabled, team_access
from manager_sources import crm_filter, native, signed_in
from orientation import local_polling
from usage_reporting import edit_lock, read, save
from workbench_edition import public

KINDS = ('CALL', 'MEETING', 'NOTE')
RETRY = timedelta(minutes=2)
MAX_ATTEMPTS = 2


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def ident(value):
    return type(value) in (str,int) and bool(re.fullmatch(r'[1-9][0-9]{0,31}',str(value)))


def terminal(result, current=None):
    # Some responses echo the current offset even at the verified total.
    return (result.get('offset') in (None,0,current)
            and not (result.get('hasMore') or result.get('has_more')
                     or result.get('next_page_token') or result.get('paging')))


def page_changes(call, kind, deals, left, right):
    """Page a fixed modified-time window. Preserve occurrence time separately."""
    if not deals or kind not in KINDS or not all(ident(value) for value in deals):
        raise ValueError('An approved nonempty list of exact deal IDs is required.')
    args = {'objectType': kind, 'query': None, 'offset': None, 'limit': 100,
            'properties': ['hs_lastmodifieddate', 'hs_timestamp'],
            'sorts': [{'propertyName':'hs_object_id', 'direction':'ASCENDING'}],
            'filterGroups': [{'associatedWith': [{'objectType':'DEAL','operator':'IN',
                             'objectIds':list(deals), 'objectIdValues':[]}],
                              'filters':[crm_filter('hs_lastmodifieddate', op, str(int(at.timestamp()*1000)))
                                         for op, at in [('GTE',left),('LT',right)]]}]}
    found, total = {}, None
    for _ in range(5):
        result = call('hubspot.search_crm_objects', dict(args))
        page, count = result.get('results'), result.get('total')
        if (type(count) is not int or count < 0 or not isinstance(page,list)
                or total is not None and total!=count):
            break
        total=count
        for item in page:
            if not isinstance(item,dict) or not isinstance(item.get('properties'),dict):
                return found,False
            key = str(item.get('id',''))
            props = item['properties']
            version = props.get('hs_lastmodifieddate') or item.get('updatedAt')
            if (not ident(key) or key in found or not version or str(props.get('hs_object_id',key))!=key
                    or item.get('objectType',kind)!=kind):
                return found,False
            try:
                when = (datetime.fromtimestamp(int(version)/1000,timezone.utc) if str(version).isdigit()
                        else datetime.fromisoformat(str(version).replace('Z','+00:00')))
                if not when.tzinfo or not left<=when<right:
                    return found,False
            except (ValueError,TypeError,OverflowError,OSError):
                return found,False
            found[key]={'modified_at':when.astimezone(timezone.utc).isoformat(),'occurred_at':props.get('hs_timestamp')}
        offset=result.get('offset')
        if len(found)==total:
            return found,terminal(result,args['offset'])
        if (not page or type(offset) is not int or offset<=(args['offset'] or 0)
                or len(found)>total or result.get('hasMore') is False or result.get('has_more') is False):
            break
        args['offset']=offset
    return found,False


def related(call, kind, key, group):
    """Narrow a changed multi-deal result to its actual in-scope associations."""
    if len(group)==1:
        return group  # The original query already filtered on exactly this ID.
    result=call('hubspot.search_crm_objects',{
        'objectType':'DEAL','query':None,'offset':None,'limit':100,'properties':['hs_object_id'],'sorts':[],
        'filterGroups':[{'associatedWith':[{'objectType':kind,'operator':'EQUAL',
                                           'objectIds':[key],'objectIdValues':[]}],
                         'filters':[{**crm_filter('hs_object_id','IN',None),'values':group}]}]})
    rows=result.get('results')
    if (not isinstance(rows,list) or not rows or type(result.get('total')) is not int
            or len(rows)!=result['total'] or not terminal(result)):
        return []
    ids={str(row.get('id')) for row in rows if isinstance(row,dict) and isinstance(row.get('properties'),dict)
         and str(row['properties'].get('hs_object_id'))==str(row.get('id'))}
    return sorted(ids) if len(ids)==len(rows) and ids.issubset(group) else []


def scan(folder, binding, ids, now, call, authorized):
    """Only advance complete partitions. Retain partial discoveries across retries."""
    scope=digest(binding)
    location=Path(folder)/'crm-activity'/scope
    pending,gaps=[],[]
    if not isinstance(ids,(list,tuple)) or not all(ident(v) for v in ids) or not authorized():
        raise ValueError('Unverified deal inventory')
    deals=sorted(set(str(v) for v in ids))
    if len(deals)!=len(ids):
        raise ValueError('Duplicate deal identity')
    for pos in range(0,len(deals),75):
        group=deals[pos:pos+75]
        partition=digest(group)
        for kind in KINDS:
            target=location/(kind+'-'+partition+'.json')
            saved=read(target,{})
            cutoff=datetime.fromisoformat(saved['through']) if saved.get('through') else None
            if cutoff==now:
                continue
            if cutoff and cutoff>now or not authorized():
                raise ValueError('Activity scope changed or clock regressed')
            left=cutoff-timedelta(minutes=15) if cutoff else now-timedelta(hours=72)
            # One wider check per workday for delayed indexing and association changes.
            broad=saved.get('reconciled_day')!=now.date().isoformat()
            if broad:
                left=min(left,now-timedelta(hours=72))
            if saved.get('pending_from'):
                left=min(left,datetime.fromisoformat(saved['pending_from']))
            rows,complete=page_changes(call,kind,group,left,now)
            versions=saved.get('versions',{})
            # Remember the exact revisions reconciled during a partial broad pass.
            # A short connector deadline must not starve the tail on retry.
            today=now.date().isoformat()
            verified=set(saved.get('verified',[])) if saved.get('pass_day')==today else set()
            changes={}
            for key,item in rows.items():
                prior=versions.get(key)
                if ((not broad or key in verified) and isinstance(prior,dict)
                        and all(prior.get(name)==value for name,value in item.items())):
                    continue
                linked=related(call,kind,key,group)
                if not linked:
                    complete=False
                    continue
                verified.add(key)
                revision={**item,'deal_ids':linked}
                if revision!=prior:
                    changes[key]=revision
            if not authorized():
                raise ValueError('Approval changed during activity read')
            if changes:
                body={'kind':kind,'scope':scope,'group':partition,'changes':changes}
                token=digest(body)
                path=location/'changes'/(token+'.json')
                if not path.exists():
                    save(path,body)
                if read(path,{})!=body:
                    raise ValueError('Activity receipt verification failed')
                pending.append(token)
                versions.update(changes)
            if complete:
                saved.update(through=now.isoformat(),reconciled_day=now.date().isoformat())
                for key in ('pending_from','pass_day','verified'):
                    saved.pop(key,None)
                # Immutable change receipts retain history outside the overlap window.
                versions={key:item for key,item in versions.items()
                          if datetime.fromisoformat(item['modified_at']) >= now-timedelta(hours=72)}
            else:
                saved.update(pending_from=left.isoformat(),pass_day=today,verified=sorted(verified))
                gaps.append({'kind':kind,'group':partition,'from':left.isoformat()})
            save(target,{**saved,'versions':versions})
    return {'scope':scope,'state':'partial' if gaps else 'checked','gaps':gaps,'change_files':pending}


def activity_scope(root,folder,profile):
    """Shared current read authority for local discovery and its daily consumer."""
    schedule=local_polling(profile)
    if (profile.get('mode','personal')!='personal' or not schedule['enabled']
            or not source_enabled(profile,'crm')):
        return None
    email=profile['identity']['email'].casefold()
    role=public(profile.get('edition'),email).get('edition')
    crm=profile.get('hubspot') or {}
    portal,owner=str(crm.get('portal_id') or ''),str(crm.get('owner_id') or '')
    if not ident(portal) or (role=='ic' or owner) and not ident(owner):
        return None
    if role=='manager':
        from leadership_pilot import Leadership
        scope=Leadership(root,allow_sample=False).scope()
        if 'crm' not in team_access(profile,scope).get('allowed',[]):
            return None
    elif role=='ic':
        from deal_assignment_fast import policy
        if not policy(folder,profile):
            return None
        scope=owner
    else:
        return None
    binding=digest([role,email,crm,profile['schedules']['authorization'],profile['read_requests']['crm'],
                    scope,schedule['timezone']])
    return {'role':role,'email':email,'portal':portal,'owner':owner,'scope':scope,'binding':binding,
            'schedule':schedule}


def save_slot(path,receipt):
    save(path,{**receipt,'digest':digest(receipt)})


def poll(root,folder,profile,now,authorized,connect=signed_in):
    access=activity_scope(root,folder,profile) if authorized() else None
    if not access:
        return {'state':'disabled'}
    schedule=access['schedule']
    end=now.astimezone(ZoneInfo(schedule['timezone']))
    start=end.replace(minute=0,second=0,microsecond=0)
    if start.weekday()>=5 or start.strftime('%H:%M') not in schedule['times']:
        return {'state':'disabled'}
    role,scope,binding=access['role'],access['scope'],access['binding']
    with edit_lock(folder,'.crm-poll.lock'):
        slot=Path(folder)/'crm-polls'/end.strftime('%Y-%m-%d')/end.strftime('%H00.json')
        prior=read(slot,{})
        if prior.get('binding')!=binding:
            prior={}
        if prior and prior.pop('digest',None)!=digest(prior):
            raise ValueError('Invalid activity receipt')
        attempts=prior.get('attempts',0)
        if prior.get('state')=='checked' or attempts>=MAX_ATTEMPTS:
            return None
        if prior.get('retry_after') and datetime.fromisoformat(prior['retry_after'])>end:
            return prior
        # Use one fixed upper bound across retries and skip completed partitions.
        through=datetime.fromisoformat(prior['through']) if prior else end
        receipt={'state':'partial','binding':binding,'attempts':attempts+1,'through':through.isoformat(),
                 'checked_at':end.isoformat(),'model_turns':0,'gap':'CRM inventory or activity incomplete.'}
        if attempts+1<MAX_ATTEMPTS:
            receipt['retry_after']=(end+RETRY).isoformat()
        receipt['change_files']=prior.get('change_files',[])
        save_slot(slot,receipt)

        health=Capacity(folder,access['email'],portal=access['portal'])
        def retry_window():
            delay=health.cooldown('hubspot')
            if delay and receipt.get('retry_after'):
                receipt['retry_after']=(end+max(RETRY,timedelta(seconds=delay))).isoformat()

        def partial(reason):
            receipt['gap']=reason
            retry_window()
            save_slot(slot,receipt)
            return receipt

        if not health.width('hubspot'):
            return partial('HubSpot read cooldown. Reconcile the pending window.')
        if role=='manager':
            from manager_team_review import hourly
            from leadership_pilot import Leadership
            pilot=Leadership(root,allow_sample=False)
            active=lambda: authorized() and pilot.scope()==scope
            inventory=hourly(root,scope,connect=connect,authorized=active)
            if inventory.get('state')!='checked' or str(inventory.get('portal_id'))!=access['portal']:
                return partial('Team membership is incomplete. Reconcile the pending window.')
            ids=inventory['deal_ids']
        else:
            from deal_assignment_fast import verified_ids
            ids,stamp=verified_ids(folder,profile)
            if ids is None or not stamp or not start<=datetime.fromisoformat(stamp)<=end:
                return partial('Awaiting this hour’s verified assignments.')
            active=lambda: authorized() and verified_ids(folder,profile)==(ids,stamp)

        deadline=monotonic()+75
        with connect(root) as (client,thread):
            client=health.bound(client,deadline,active)
            def call(name,args):
                if monotonic()>=deadline or not active():
                    return {}
                return native(client,thread,name,args,deadline)
            actor=call('hubspot.get_user_details',{'include':['USER_INFORMATION']})
            if not crm_matches(actor,access['email'],access['portal'],access['owner']):
                return partial('Verify active CRM account.')
            result=scan(folder,binding,ids,through,call,active)
        if not active():
            raise ValueError('CRM scope changed')
        receipt.update(result)
        retry_window()
        receipt['change_files']=sorted(set(prior.get('change_files',[]))|set(result['change_files']))
        if result['state']=='checked':
            receipt.pop('retry_after',None)
            receipt.pop('gap',None)
        save_slot(slot,receipt)
        return receipt


def current_deals(folder,profile,access):
    if access['role']=='ic':
        from deal_assignment_fast import verified_ids
        deals,_=verified_ids(folder,profile)
    else:
        saved=read(folder.parent/'leadership/hourly-team-pipeline.json',{})
        scope=access['scope']
        members={row['id'] for row in scope['members']}
        if (saved.get('owner_email')!=access['email'] or saved.get('gaps')!=[]
                or saved.get('revision')!=team_access(profile,scope).get('revision')
                or set(saved['inventories'])!=members):
            raise ValueError('Team scope changed')
        deals=[]
        for item in saved['inventories'].values():
            if (item.get('inventory_complete') is not True or item.get('verified') is not True
                    or item['expected_count']!=len(item['deals'])):
                raise ValueError('Team inventory incomplete')
            for row in item['deals']:
                if (row['portal_id']!=access['portal'] or row['open'] is not True
                        or row['owner_verified'] is not True):
                    raise ValueError('Unverified deal')
                deals.append(row['deal_id'])
    if (not isinstance(deals,list) or any(not ident(key) for key in deals)
            or len(set(map(str,deals)))!=len(deals)):
        raise ValueError('Inventory unavailable')
    return set(map(str,deals))


def slot_ids(folder,receipt,binding,deals):
    """Return IDs only, from hash-verified receipts under the currently approved scope."""
    scope=digest(binding)
    tokens=receipt['change_files']
    if (receipt.get('scope')!=scope or not isinstance(tokens,list) or len(tokens)>64
            or receipt.get('state') not in ('checked','partial')):
        raise ValueError('Invalid discovery slot')
    for token in tokens:
        if not isinstance(token,str) or not re.fullmatch('[0-9a-f]{64}',token):
            raise ValueError('Invalid change reference')
        body=read(folder/'crm-activity'/scope/'changes'/(token+'.json'),{})
        if digest(body)!=token or body.get('scope')!=scope or body.get('kind') not in KINDS:
            raise ValueError('Invalid discovery digest')
        for activity,item in body['changes'].items():
            linked=item['deal_ids']
            if not ident(activity) or not isinstance(linked,list) or not linked or len(linked)>75:
                raise ValueError('Invalid association')
            for deal in linked:
                if deal not in deals:
                    raise ValueError('Deal no longer in scope')
                yield body['kind'],activity,deal


def daily_changes(root,day,now=None):
    """Local discovery hints only. Missing coverage still requires authoritative reads."""
    root=Path(root)
    folder=root/'workspace/personal'
    path=folder.parent/'profile.json'
    empty={'state':'unavailable','ids':[],'missing':[],'partial':[],'truncated':False}
    invalid=(ValueError,TypeError,KeyError,OSError,AttributeError,OverflowError)
    try:
        profile=read(path,{})
        access=activity_scope(root,folder,profile)
        if not access:
            return empty
        zone=ZoneInfo(access['schedule']['timezone'])
        local=(now or datetime.now(timezone.utc)).astimezone(zone)
        times=[t for t in access['schedule']['times'] if day.weekday()<5 and
               (day<local.date() or day==local.date() and t<=local.strftime('%H:%M'))]
        if not times:
            return {**empty,'state':'no_windows'}
        deals=current_deals(folder,profile,access)
        hints,missing,partial=set(),[],[]
        truncated=False
        for clock in reversed(times):
            try:
                slot=folder/'crm-polls'/day.isoformat()/(clock.replace(':','')+'.json')
                receipt=read(slot,{})
                if receipt.get('binding')!=access['binding']:
                    missing.append(clock)
                    continue
                if receipt.pop('digest',None)!=digest(receipt):
                    raise ValueError('Damaged slot')
                stamp=datetime.fromisoformat(receipt['through'])
                if (not stamp.tzinfo or stamp>local or stamp.astimezone(zone).date()!=day
                        or stamp.astimezone(zone).strftime('%H:00')!=clock):
                    raise ValueError('Wrong window')
                selected=set()
                for hint in slot_ids(folder,receipt,access['binding'],deals):
                    if hint not in hints and hint not in selected:
                        if len(hints)+len(selected)>=100:
                            truncated=True
                            break
                        selected.add(hint)
                hints.update(selected)
                if receipt['state']!='checked' or receipt.get('gaps')!=[]:
                    partial.append(clock)
            except invalid:
                partial.append(clock)
        if (read(path,{})!=profile or activity_scope(root,folder,profile)!=access
                or current_deals(folder,profile,access)!=deals):
            return empty
        return {'state':'partial' if missing or partial or truncated else 'indexed','ids':sorted(hints),
                'missing':sorted(missing),'partial':sorted(partial),'truncated':truncated}
    except invalid:
        return empty
