"""Read-only revenue snapshots scoped to an approved Workbench viewer and contributor."""
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from threading import Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from manager_continuity import moment
from manager_policy import crm_matches, source_enabled, team_access
from manager_sources import crm_filter, native, signed_in
from manager_team_review import owner_id
from pipeline_activity import OWNER, STATUS, associated
from usage_reporting import edit_lock, read, save

FILE = 'hubspot-won-revenue.json'
TTL = timedelta(minutes=30)
QUEUE = deque()
PENDING = set()
WORKER = None
LOCK = Lock()
ROLES = {'solutions_architect_owner': 'sa worked', 'presales_se_expert_owner_53': 'se expert worked'}


def authority(profile, pilot=None, member=''):
    identity, crm = profile.get('identity') or {}, profile.get('hubspot') or {}
    viewer = str(identity.get('email') or '').casefold()
    owner = str(crm.get('owner_id') or '')
    if (identity.get('verified') is not True or '@' not in viewer or str(crm.get('portal_id')) != '53'
            or not owner.isdecimal()):
        return None
    if member:
        scope = pilot.scope()
        access = team_access(profile, scope)
        if 'crm' not in access.get('allowed', []):
            return None
        target = next((row for row in scope['members'] if row['id'] == member), None)
        if not target or not target.get('work_email'):
            return None
        target = {key:target[key] for key in ('id','name','work_email','hubspot_owner_id') if key in target}
        revision = access['revision']
    else:
        if not source_enabled(profile, 'crm', recurring=False):
            return None
        target = {'id': 'self', 'hubspot_owner_id': owner, 'work_email': viewer}
        revision = None
    zone = (profile.get('organization') or {}).get('timezone') or 'America/New_York'
    try:
        ZoneInfo(zone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return None
    return {'viewer':viewer, 'owner':owner, 'portal':'53', 'target':target, 'zone':zone, 'revision':revision,
            'assignment':crm.get('se_owner_property') or OWNER, 'status':crm.get('se_status_property') or STATUS}


def binding(access):
    return hashlib.sha256(json.dumps(access,sort_keys=True).encode()).hexdigest()


def search(call, clock, owner, zone, roles, status):
    start = clock.astimezone(zone).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    end = (start.replace(day=28)+timedelta(days=4)).replace(day=1)
    filters = [crm_filter('hs_is_closed_won','EQ','true'),
               crm_filter('closedate','GTE',str(int(start.timestamp()*1000))),
               crm_filter('closedate','LT',str(int(end.timestamp()*1000)))]
    args = {'objectType':'DEAL','query':None,'limit':100,
            'sorts':[{'propertyName':'hs_object_id','direction':'ASCENDING'}],
            'properties':[*roles,status,'hs_is_closed_won','closedate','dealname','presales_worked_53',
                          'deal_currency_code','commissionable_mrr_for_sales'],
            'filterGroups':[{'associatedWith':[],'filters':[*filters,crm_filter(field,'EQ',owner)]} for field in roles]}
    seen, total = {}, None
    for _ in range(8):
        data = call('hubspot.search_crm_objects',{**args,'offset':len(seen) or None})
        page, expected = data.get('results'), data.get('total')
        if not isinstance(page,list) or type(expected) is not int or total not in (None,expected):
            break
        total = expected
        for row in page:
            ident = str(row.get('id') or '')
            p = row.get('properties') or {}
            closed = moment(p.get('closedate'))
            if (not ident.isdecimal() or ident in seen or not closed or not start <= closed < end
                    or str(p.get('hs_is_closed_won')).lower()!='true'
                    or all(str(p.get(field))!=owner for field in roles)):
                raise ValueError('HubSpot won inventory changed during the read.')
            seen[ident] = p
        if len(seen)==total:
            return start.strftime('%Y-%m'),seen
        if not page or len(seen)>total:
            break
    raise ValueError('HubSpot won inventory was incomplete.')


def typed_call(call, deal, owner, clock):
    data = call('hubspot.search_crm_objects', {
        'objectType':'CALL','query':None,'offset':None,'limit':1,'sorts':[],
        'properties':['hs_activity_type','hs_call_status','hubspot_owner_id','hs_timestamp'],
        'filterGroups':[{'associatedWith':associated(deal),'filters':[
            crm_filter('hubspot_owner_id','EQ',owner),crm_filter('hs_call_status','EQ','COMPLETED'),
            crm_filter('hs_activity_type','HAS_PROPERTY',None),
            crm_filter('hs_timestamp','LTE',str(int(clock.timestamp()*1000)))]}]})
    page, total = data.get('results'), data.get('total')
    if not isinstance(page,list) or type(total) is not int or len(page)!=min(1,total):
        raise ValueError('Logged work could not be fully checked.')
    if not page:
        return False
    row = page[0]
    p = row.get('properties') or {}
    at = moment(p.get('hs_timestamp'))
    if (not str(row.get('id','')).isdecimal() or str(p.get('hubspot_owner_id'))!=owner or not at or at>clock
            or p.get('hs_call_status')!='COMPLETED' or not str(p.get('hs_activity_type') or '').strip()):
        raise ValueError('HubSpot returned an unverified activity.')
    return True


def collect(call, access, clock):
    if not crm_matches(call('hubspot.get_user_details',{'include':['USER_INFORMATION']}),
                       access['viewer'],access['portal'],access['owner']):
        raise ValueError('The signed-in HubSpot account did not match Workbench.')
    target = access['target']
    owner = access['owner'] if target['id']=='self' else owner_id(call,target)
    if not owner:
        raise ValueError('The teammate’s HubSpot owner could not be verified.')
    roles = {**ROLES,access['assignment']:'se worked'}
    zone = ZoneInfo(access['zone'])
    period, inventory = search(call,clock,owner,zone,roles,access['status'])
    deals = []
    for ident,p in inventory.items():
        if str(p.get(access['status']) or '').casefold()=='rejected':
            continue
        worked = {tag.strip().casefold() for tag in str(p.get('presales_worked_53') or '').split(';')}
        if not any(label in worked and str(p.get(field))==owner for field,label in roles.items()):
            if not typed_call(call,ident,owner,clock):
                continue
        amount = None
        if p.get('deal_currency_code')=='USD':
            try:
                net = Decimal(p['commissionable_mrr_for_sales']).quantize(Decimal('0.01'))
                if net.is_finite():
                    amount = float(net)
            except (KeyError,TypeError,ValueError,InvalidOperation):
                pass
        deals.append({'id':ident,'name':str(p.get('dealname') or 'Deal '+ident)[:180],
                      'close_date':moment(p['closedate']).astimezone(zone).date().isoformat(),'mrr':amount})
    return {'month':period,'currency':'USD','as_of':clock.isoformat(),'deals':deals,
            'actual':round(sum(row['mrr'] for row in deals),2) if all(row['mrr'] is not None for row in deals) else None}


def project(root, folder, access, check):
    """Serve the last verified result immediately and queue one bounded refresh."""
    global WORKER
    if not access:
        return {}
    key = binding(access)
    now = datetime.now(timezone.utc)
    existing = read(folder/FILE,{}).get(key,{})
    if not isinstance(existing,dict):
        existing = {}
    month = now.astimezone(ZoneInfo(access['zone'])).strftime('%Y-%m')
    last = moment(existing.get('attempted_at'))
    if not last or now-last>=TTL:
        with LOCK:
            job = (str(folder),key)
            if job not in PENDING:
                PENDING.add(job)
                QUEUE.append((job,root,folder,access,check))
                if WORKER is None:
                    WORKER = Thread(target=_drain,daemon=True,name='workbench-hubspot-revenue')
                    WORKER.start()
    months = existing.get('months',{})
    return {'months':months,'current_month':month,
            'state':'verified' if month in months else 'checking' if not last or now-last>=TTL else existing.get('state','unavailable')}


def _drain():
    global WORKER
    while True:
        with LOCK:
            if not QUEUE:
                WORKER = None
                return
            job,root,folder,access,check = QUEUE.popleft()
        try:
            _refresh(root,folder,access,check)
        except (FileExistsError,OSError,RuntimeError,TypeError,ValueError):
            pass
        finally:
            with LOCK:
                PENDING.discard(job)


def _refresh(root, folder, access, check, *, connect=signed_in):
    clock = datetime.now(timezone.utc)
    key = binding(access)
    if check()!=access:
        return
    row = None
    try:
        with connect(root) as (client,thread):
            deadline = monotonic()+25
            row = collect(lambda tool,args: native(client,thread,tool,args,deadline),access,clock)
    except (OSError,RuntimeError,TypeError,ValueError):
        pass
    if check()!=access:
        return
    with edit_lock(folder,'.hubspot-won-revenue.lock'):
        data = read(folder/FILE,{})
        previous = data.get(key,{})
        if (moment(previous.get('attempted_at')) or datetime.min.replace(tzinfo=timezone.utc))>clock:
            return
        months = previous.get('months',{})
        if row:
            months = {**months,row['month']:row}
        data[key] = {'attempted_at':clock.isoformat(),'state':'verified' if row else 'unavailable',
                     'months':dict(sorted(months.items())[-12:])}
        save(folder/FILE,data)
