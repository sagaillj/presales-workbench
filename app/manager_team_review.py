"""Bounded, read-only pipeline intake for the current manager's due reports."""
from adaptive_reads import Capacity, bounded
from pathlib import Path
from datetime import datetime, timezone, timedelta
from time import monotonic

from contributor_profile import merge_packet
from profile_visuals import display_fields
from manager_policy import team_access, crm_matches
from usage_reporting import read, save, edit_lock
from manager_continuity import clip, moment, obj, rows
from manager_sources import crm_filter, native, normalized, signed_in

MAX_WORKERS = 3
SOURCE_SECONDS = 85
PAGE_SIZE = 100
MAX_PAGES = 8
OWNER = 'solutions_engineer_owner'
STATUS = 'solutions_engineer_status_53'
STATUSES = ('Active', 'Tracking')


def lanes(scope, initial, weekly, *, hex_current=False, hex_changed=False):
    """Re-use the installed cadence and keep Hex to one scoped team read."""
    baseline = {row['member']: set(row['lanes']) for row in initial}
    due = {row['member'] for row in weekly if row['pipeline']}
    reports = scope['members']
    crm = [row['id'] for row in reports if row['id'] in due
           or 'pipeline' in baseline.get(row['id'], ())]
    hex_due = hex_changed or (not hex_current and (due or any(
        needed & {'hex_scorecard', 'hex_capacity'} for needed in baseline.values())))
    hex_members = [row['id'] for row in reports if row.get('work_email')] if hex_due else []
    count = min(MAX_WORKERS, len(crm))
    return {'hubspot': [crm[index::count] for index in range(count)],
            'hex': {'member_ids': hex_members} if hex_members else None}


def owner_id(call, member):
    email = member.get('work_email')
    if not email or not member.get('name'):
        return None
    data = call('hubspot.search_owners', {'searchQuery': email, 'ownerIds': None,
                                         'limit': 4, 'offset': None})
    candidates=rows(data.get('owners'))
    if len(candidates)>=4 or data.get('total',len(candidates))!=len(candidates):
        return None
    matches = [row for row in candidates if row.get('isActive') is True
               and normalized(row.get('name')) == normalized(member['name'])
               and (str(row.get('email')).casefold() == email.casefold()
                    or not row.get('email') and member.get('hubspot_owner_id') == str(row.get('ownerId')))]
    if (len(matches) == 1 and str(matches[0].get('ownerId', '')).isdigit()
            and not any(row is not matches[0] and row.get('isActive') is True and
                        (str(row.get('email','')).casefold()==email.casefold()
                         or str(row.get('ownerId'))==str(matches[0]['ownerId'])) for row in candidates)
            and member.get('hubspot_owner_id', str(matches[0]['ownerId'])) == str(matches[0]['ownerId'])
            and not data.get('hasMore') and not data.get('has_more')):
        return str(matches[0]['ownerId'])
    return None


def search_open(call, owners, owner_property, status_property):
    """Keep the full, narrow membership read so moves and closures are visible."""
    filters = [
        {**crm_filter(owner_property, 'IN', None), 'values': list(owners)},
        {**crm_filter(status_property, 'IN', None), 'values': list(STATUSES)},
        crm_filter('hs_is_closed', 'EQ', 'false'),
    ]
    args = {'objectType': 'DEAL', 'query': None, 'offset': None, 'limit': PAGE_SIZE,
            'filterGroups': [{'associatedWith': [], 'filters': filters}],
            'sorts': [{'propertyName': 'hs_object_id', 'direction': 'ASCENDING'}],
            'properties': ['dealname', 'closedate', 'dealstage', 'amount', 'deal_currency_code', 'createdate', owner_property, status_property, 'hs_is_closed']}
    found = {}
    total = None
    offsets = set()
    for _ in range(MAX_PAGES):
        result = call('hubspot.search_crm_objects', args.copy())
        page = result.get('results')
        reported = result.get('total')
        if (not isinstance(page, list) or type(reported) is not int
                or reported < 0 or total is not None and total != reported):
            break
        total = reported
        for row in page:
            props = obj(obj(row).get('properties'))
            ident = str(obj(row).get('id', ''))
            if (not ident.isascii() or not ident.isdigit() or obj(row).get('archived') or obj(row).get('objectType','DEAL')!='DEAL' or ident in found or str(props.get('hs_object_id',ident))!=ident
                    or str(props.get(owner_property)) not in owners
                    or props.get(status_property) not in STATUSES or props.get('hs_is_closed') not in (False, 'false')
                    or not clip(props.get('dealname'), 180)):
                return found, False
            found[ident] = props
        if len(found) == total:
            return found, (result.get('offset') in (None,0,args['offset']) and not (
                result.get('hasMore') or result.get('has_more') or obj(result.get('paging')).get('next')))
        if not page or len(found) > total or result.get('hasMore') is False or result.get('has_more') is False:
            break
        next_offset = result.get('offset')
        if type(next_offset) is not int or next_offset <= (args['offset'] or 0) or next_offset in offsets:
            break
        offsets.add(next_offset)
        args['offset'] = next_offset
    return found, False


def collect_shard(root, email, config, members, observed, deadline, connect, guard, health):
    receipts = {member['id']: {'state': 'partial', 'reason': 'HubSpot connection unavailable.'}
                for member in members}
    if monotonic()>=deadline or not guard() or not health.width('hubspot'):
        return receipts
    try:
        with connect(root) as (client, thread):
            client = health.bound(client,deadline,guard)
            def call(tool, args):
                return native(client, thread, tool, args, deadline) if guard() else {}

            identity = call('hubspot.get_user_details', {'include': ['USER_INFORMATION']})
            portal = str(identity.get('accountId', ''))
            expected_portal = str(config.get('portal_id') or '')
            if not crm_matches(identity,email,expected_portal,config.get('owner_id')):
                return {key: {'state': 'partial', 'reason': 'HubSpot account or portal was unverified.'}
                        for key in receipts}
            owners = {}
            for member in members:
                owner = owner_id(call, member)
                if owner:
                    owners.setdefault(owner, []).append(member['id'])
                receipts[member['id']]['reason'] = 'HubSpot owner match was unverified.'
            matched = {owner: ids[0] for owner, ids in owners.items() if len(ids) == 1}
            if not matched:
                return receipts
            owner_property = config.get('se_owner_property') or OWNER
            status_property = config.get('se_status_property') or STATUS
            deals, complete = search_open(call, matched, owner_property, status_property)
            for owner, member in matched.items():
                if not complete:
                    receipts[member]['reason'] = 'HubSpot pagination or deal ownership was incomplete.'
                    continue
                current = []
                for ident, props in deals.items():
                    if str(props[owner_property]) != owner:
                        continue
                    close = moment(props.get('closedate'))
                    current.append({**display_fields(props),'portal_id': portal, 'deal_id': ident, 'name': clip(props['dealname'], 180),
                                    'status': props[status_property], 'open': True, 'owner_verified': True,
                                    'close_date': close.date().isoformat() if close else None,
                                    'stage_id': clip(props.get('dealstage'), 80),
                                    'deal_url': f'https://app.hubspot.com/contacts/{portal}/record/0-3/{ident}'})
                current.sort(key=lambda row:row['deal_id'])
                receipts[member] = {'state': 'verified', 'portal_id': portal,'owner_id':owner,
                                    'pipeline': {'checked_at': observed.isoformat(), 'verified': True, 'owner_id':owner,
                                                 'inventory_complete': True, 'expected_count': len(current),
                                                 'deals': current}}
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError, KeyError):
        pass
    return receipts


def collect(root, scope, groups, config, *, connect=signed_in, previous=None, guard=lambda:True, budget=SOURCE_SECONDS):
    """Independent connector sessions are read-only and make no model turns."""
    started = monotonic()
    observed = datetime.now(timezone.utc)
    by_id = {row['id']: row for row in scope['members']}
    results = {}
    requested=[member for group in groups for member in group]
    if len(requested)!=len(set(requested)) or set(requested)-set(by_id):
        raise ValueError('Use disjoint groups of current reports.')
    emails=[str(row.get('work_email','')).casefold() for row in scope['members']]
    for member in requested:
        email=str(by_id[member].get('work_email','')).casefold()
        if not email or emails.count(email)!=1:
            results[member]={'state':'partial','reason':'Missing or ambiguous direct-report email.'}
    groups=[[member for member in group if member not in results] for group in groups]
    health = Capacity(Path(root)/'workspace/personal' if root else None,scope['email'],
                      portal=config.get('portal_id'))
    deadline = started + budget
    def scan(group):
        return collect_shard(root, scope['email'], config, [by_id[name] for name in group],
                             observed, deadline, connect, guard, health)
    def width():
        return health.width('hubspot') if guard() else 0
    for group, task in bounded(filter(None,groups),scan,width,MAX_WORKERS,deadline):
        if task:
            results.update(task.result())
        else:
            for member in group:
                results[member]={'state':'partial','reason':'Source paused or read window ended.'}
    portals = {row['portal_id'] for row in results.values() if row['state'] == 'verified'}
    if len(portals) > 1:
        return {key: {'state': 'partial', 'reason': 'HubSpot connector returned conflicting portals.'}
                for key in results}
    reconcile(root,scope,results,config,previous or {},connect,deadline,guard,health)
    return results


def record(pilot, scope, results, initial, weekly):
    """Commit complete inventories. A blocked batch cannot erase saved deals."""
    latest = pilot.scope()
    if latest != scope:
        raise ValueError('The verified manager roster changed during intake.')
    baseline = {row['member'] for row in initial if 'pipeline' in row['lanes']}
    weeks = {row['member']: row['week'] for row in weekly if row['pipeline']}
    updates = {}
    for member, result in results.items():
        if result['state'] != 'verified':
            if member in weeks:
                updates[member]={'weeks':{weeks[member]:{'pipeline':'partial',
                    'pending_ids':{'pipeline':result.get('pending_ids',[])}}}}
            continue
        pipeline = result['pipeline']
        data = {'pipeline_reviews': [pipeline]}
        if member in baseline:
            data['initial_review'] = {'pipeline': {
                'state': 'verified', 'checked_at': pipeline['checked_at'],
                'source_url': f"https://app.hubspot.com/contacts/{result['portal_id']}/objects/0-3/views/all",
            }}
        # The coordinator seals the weekly lane only after it has reconciled
        # material deltas and verified any intervention evidence.
        updates[member] = data
    if updates:
        merge_packet(pilot.profile_path(), scope, {'owner_email': scope['email'], 'verified': True,
                     'observed_at': datetime.now(timezone.utc).isoformat(), 'people': updates})
    return {member: {key: value for key, value in result.items() if key != 'pipeline'}
            | {'open_deals': result['pipeline']['expected_count'], 'week': weeks.get(member)}
            if result['state'] == 'verified' else result for member, result in results.items()}


def reconcile(root, scope, results, config, previous, connect, deadline, guard, health):
    """Validate membership once across all concurrent readers. Recheck exceptions only."""
    owners, deals, exits = {}, {}, {}
    for member, result in results.items():
        if result['state']!='verified':
            continue
        owners.setdefault(result['owner_id'], set()).add(member)
        current={row['deal_id'] for row in result['pipeline']['deals']}
        for key in current:
            deals.setdefault(key,set()).add(member)
        for row in previous.get(member,{}).get('deals',[]):
            if row.get('portal_id')==result['portal_id'] and row['deal_id'] not in current:
                exits.setdefault(row['deal_id'],set()).add(member)
    for members in owners.values():
        if len(members)>1:
            for member in members:
                results[member]={'state':'partial','reason':'Owner maps to multiple reports.'}
    conflicts={key:group for key,group in deals.items() if len(group)>1}
    targets=sorted(set(conflicts)|set(exits))
    if not targets:
        return
    owner_field=config.get('se_owner_property') or OWNER
    status_field=config.get('se_status_property') or STATUS
    verified={}
    try:
        if monotonic()<deadline and guard() and health.width('hubspot'):
            with connect(root) as (client,thread):
                client = health.bound(client,deadline,guard)
                def call(name,args):
                    return native(client,thread,name,args,deadline) if guard() else {}
                identity=call('hubspot.get_user_details',{'include':['USER_INFORMATION']})
                if not crm_matches(identity,scope['email'],config['portal_id'],config.get('owner_id')):
                    raise ValueError('The HubSpot portal changed.')
                for start in range(0,len(targets),PAGE_SIZE):
                    batch=targets[start:start+PAGE_SIZE]
                    if monotonic()>=deadline:
                        break
                    response=call('hubspot.search_crm_objects',{
                        'objectType':'DEAL','query':None,'offset':None,'limit':PAGE_SIZE,'sorts':[],
                        'filterGroups':[{'associatedWith':[],'filters':[
                            {**crm_filter('hs_object_id','IN',None),'values':batch}]}],
                        'properties':[owner_field,status_field,'hs_is_closed','dealstage','closedate','dealname']})
                    found=rows(response.get('results'))
                    ids=[str(row.get('id')) for row in found]
                    if (len(ids)!=len(set(ids)) or set(ids)-set(batch) or type(response.get('total')) is not int
                            or response['total']!=len(ids) or response.get('hasMore') or response.get('has_more')
                            or response.get('offset') or obj(response.get('paging')).get('next')):
                        continue
                    for ident,row in zip(ids,found):
                        props=obj(row.get('properties'))
                        if str(props.get('hs_object_id',ident))!=ident:
                            continue
                        owner=str(props.get(owner_field,''))
                        closed=props.get('hs_is_closed')
                        if closed in ('true',True):
                            verified[ident]=(None,'closed')
                        elif closed in ('false',False) and owner.isdigit() and props.get(status_field):
                            verified[ident]=(owner,'reassigned') if props[status_field] in STATUSES else (None,'status_changed')
    except (OSError,RuntimeError,ValueError,TypeError,KeyError):
        pass
    pending={}
    for ident in targets:
        owner,reason=verified.get(ident,(None,None))
        if owner in owners and not owners[owner].issubset(deals.get(ident,set())):
            # A transfer into another member's inventory after that member's
            # page was read invalidates the destination snapshot as well.
            for target in owners[owner]:
                pending.setdefault(target,[]).append(ident)
        group=exits.get(ident,set())|deals.get(ident,set())
        for member in group:
            result=results[member]
            if result['state']!='verified':
                continue
            present=member in deals.get(ident,set())
            if not reason or (not present and owner==result['owner_id']):
                pending.setdefault(member,[]).append(ident)
            elif owner!=result['owner_id']:
                pipeline=result['pipeline']
                pipeline['deals']=[item for item in pipeline['deals'] if item['deal_id']!=ident]
                pipeline['expected_count']=len(pipeline['deals'])
                if member in exits.get(ident,set()):
                    pipeline.setdefault('exits',[]).append({'deal_id':ident,'reason':reason})
    for member,ids in pending.items():
        results[member]={'state':'partial','reason':'Missing or conflicting deal ownership.','pending_ids':ids}


def latest_inventories(packet):
    return {member: row for member, person in packet.get('people',{}).items()
            if (row:=next((item for item in rows(person.get('pipeline_reviews'))
                           if item.get('verified') is True and item.get('inventory_complete') is True
                           and isinstance(item.get('deals'),list)),None))}


def hex_freshness(pilot, scope, profile, now=None):
    """One verified weekly export covers all reports, until its source revision changes."""
    now=now or datetime.now(timezone.utc)
    score=read(pilot.folder/'hex.json',{})
    capacity=read(pilot.folder/'hex-capacity.json',{})
    expected=profile.get('leadership',{}).get('hex_revision')
    changed=bool(expected and any(item.get('source_revision')!=expected for item in (score,capacity)))
    checked=moment(score.get('observed_at'))
    ids={row['id'] for row in scope['members'] if row.get('work_email')}
    cap=pilot.capacity(scope,capacity)
    current=bool(checked and now-timedelta(days=7)<checked<=now and cap
                 and cap['observed_on']>=(now-timedelta(days=6)).date().isoformat()
                 and ids<=set(cap['members']) and ids<={row['member'] for row in pilot.metrics(scope,score)['metrics']}
                 and score.get('verified') is True and not changed)
    return {'hex_current':current, 'hex_changed':changed}


def hourly(root, scope, *, connect=signed_in, authorized=lambda:True):
    """Refresh the approved thin membership snapshot without sealing weekly work."""
    from leadership_pilot import Leadership
    from orientation import local_polling
    from manager_policy import source_enabled
    pilot=Leadership(root,allow_sample=False)
    profile_path=pilot.root/'workspace/profile.json'
    path=pilot.folder/'hourly-team-pipeline.json'
    empty={'state':'disabled','members':0,'changes':[],'owner_ids':[],'deal_ids':[],'portal_id':None,'gaps':[]}
    profile=read(profile_path,{})
    permissions=team_access(profile,scope)
    if (not authorized() or not local_polling(profile).get('enabled') or 'crm' not in permissions.get('allowed',[])
            or not source_enabled(profile,'crm') or pilot.scope()!=scope):
        return empty
    def current():
        return authorized() and read(profile_path,{})==profile and pilot.scope()==scope
    roster=scope['members']
    groups=lanes(scope,[{'member':row['id'],'lanes':['pipeline']} for row in roster],[])['hubspot']
    prior=read(path,{})
    if prior and prior.get('owner_email')!=scope['email']:
        return {**empty,'state':'partial','gaps':['Previous inventory belongs to another owner.']}
    previous=(prior.get('inventories',{}) if prior.get('revision')==permissions['revision'] else {})
    results=collect(root,scope,groups,permissions['crm'],connect=connect,previous=previous,guard=current,budget=28)
    saved=dict(previous)
    changes=[]
    gaps=[]
    owners=[]
    for member,result in results.items():
        if result['state']!='verified':
            gaps.append(member)
            continue
        owners.append(result['owner_id'])
        saved[member]=result['pipeline']
        old={row['deal_id']:row for row in previous.get(member,{}).get('deals',[])}
        if member in previous:
            for row in result['pipeline']['deals']:
                ident=row['deal_id']
                if row!=old.get(ident):
                    changes.append({'member':member,'deal_id':ident,'change':'updated' if ident in old else 'added'})
            changes.extend({'member':member,'deal_id':row['deal_id'],'change':row['reason']}
                           for row in result['pipeline'].get('exits',[]))
    with edit_lock(pilot.folder,'.hourly-team-pipeline.lock',wait=True):
        if not current() or read(path,{})!=prior:
            return {**empty,'state':'partial','gaps':['The manager scope or stored inventory changed.']}
        if owners:
            if changes:
                # Membership changes are evidence, not acknowledgment. Retain
                # them independently of subsequent quiet slot summaries.
                checked=datetime.now(timezone.utc)
                receipt=pilot.folder/'team-changes'/checked.strftime('%Y-%m-%d')/checked.strftime('%H%M%S-%f.json')
                save(receipt,{'owner_email':scope['email'],'revision':permissions['revision'],
                              'portal_id':str(permissions['crm']['portal_id']),
                              'observed_at':checked.isoformat(),'changes':changes})
            save(path,{'owner_email':scope['email'],'revision':permissions['revision'],
                       'inventories':saved,'changes':changes,'gaps':gaps})
    return {'state':'partial' if gaps else 'checked','members':len(owners),'owner_ids':owners,
            'deal_ids':sorted({row['deal_id'] for result in results.values() if result['state']=='verified'
                                for row in result['pipeline']['deals']}),
            'portal_id':str(permissions['crm']['portal_id']),'changes':changes,'gaps':gaps}
