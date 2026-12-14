"""Private, silent signal review. No new source reads, schedules or outbound path."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs

import adoption_reporting
import deal_dossiers
import hex_reconciliation
import team_patterns
import technical_win
import usage_reporting
import usage_signals
import workbench_edition
from usage_reporting import read, save, edit_lock

MODES = ('off','silent','preview')
PERIODS = ('month','quarter','year','previous-month','previous-quarter','previous-year')
FILE = 'signal-pilot.json'
LOCK = '.signal-pilot.lock'
ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError, OverflowError)


def require(ok):
    if not ok:
        raise ValueError('Check the verified personal edition and current pilot settings.')


def context(root, role, now):
    base = Path(root)/'workspace'
    folder = base/'personal'
    require(not any(p.is_symlink() for p in (base,base/'profile.json',folder,folder/FILE,folder/LOCK)))
    profile = read(base/'profile.json',{})
    identity = profile.get('identity') or {}
    email = identity.get('email','').strip().casefold()
    require('@' in email and identity.get('verified') is True and profile.get('mode','personal')=='personal')
    edition = workbench_edition.public(profile.get('edition'),email,now=now)['edition']
    require(edition in ('ic','manager') and (role is None or role==edition))
    config = read(Path(root)/'app/usage-collector.json',{})
    if usage_reporting.configured(config):
        usage_reporting.require_acceptance(folder,config,named=True)
        require(adoption_reporting.settings(folder,config).get('work_email')==email)
    crm = profile.get('hubspot') or {}
    binding = sha256(repr((email,edition,crm.get('portal_id'),crm.get('owner_id'))).encode()).hexdigest()[:24]
    settings = read(folder/FILE,{})
    # Do not inherit a previous person's choice or enable collection after a scope change.
    schedule = profile.get('schedules') or {}
    auth = schedule.get('authorization') or {}
    eligible = (not settings and not (folder/FILE).exists() and schedule.get('enabled') is True
                and schedule.get('recurring_requested') is True and schedule.get('state')=='verified'
                and auth.get('owner')==email and auth.get('state')=='chat_authorization_recorded'
                and profile.get('preferences',{}).get('modules',{}).get('daily_closeout',True) is True)
    default = 'silent' if eligible else 'off'
    state = settings.get(binding,dict(binding=binding,mode=default,revision=0,enabled_at=None))
    require(state['binding']==binding and state['mode'] in MODES and type(state['revision']) is int
            and state['revision']>=0)
    at = state['enabled_at']
    require(at is None or (state['mode']!='off' and isinstance(at,str)
                           and datetime.fromisoformat(at)<=now))
    return profile,dict(binding=binding,revision=state['revision'],mode=state['mode'],activity=bool(at)),at


def update(root,role,body,*,now=None):
    now = now or datetime.now(timezone.utc)
    folder = Path(root)/'workspace/personal'
    context(root,role,now)
    with edit_lock(folder,LOCK,wait=True):
        profile,state,at = context(root,role,now)
        require(type(body['revision']) is int and all(body[k]==state[k] for k in ('revision','binding')))
        if set(body)=={'binding','revision','seconds'}:
            require(at)
            return usage_signals.activity(root,profile,{'seconds':body['seconds']},enabled_at=at,now=now)
        require(set(body)=={'binding','revision','mode','activity'} and body['mode'] in MODES
                and type(body['activity']) is bool and (not body['activity'] or body['mode']!='off'))
        if body['activity']:
            usage_signals._scope(root,profile,now)
        require(read(folder.parent/'profile.json',{})==profile)
        settings = read(folder/FILE,{})
        settings[state['binding']] = dict(binding=state['binding'],revision=state['revision']+1,mode=body['mode'],
                                         enabled_at=(at or now.isoformat()) if body['activity'] else None)
        save(folder/FILE,settings)
        return context(root,role,now)[1]


def capture(root,packet,*,now=None):
    now = now or datetime.now(timezone.utc)
    context(root,None,now)
    with edit_lock(Path(root)/'workspace/personal',LOCK,wait=True):
        profile,state,at = context(root,None,now)
        require(state['mode']!='off' and type(packet) is dict and packet)
        require(profile.get('preferences',{}).get('modules',{}).get('daily_closeout',True) is True)
        lanes = {'credit':hex_reconciliation,'technical':technical_win}
        if profile['edition']['edition']=='manager':
            lanes['patterns'] = team_patterns
        if at:
            lanes['workdays'] = usage_signals
        require(set(packet)<=set(lanes))
        result = {}
        for name,delta in packet.items():
            try:
                extra = {'enabled_at':at} if name=='workdays' else {}
                result[name] = lanes[name].capture(root,profile,delta,now=now,**extra)
            except ERRORS:
                result[name] = {'state':'partial','accepted':False}
            else:
                # A private retrospective must never invalidate a successful lane.
                try:
                    import weekly_review
                    weekly_review.capture(root,profile,name,delta,result[name],now=now)
                except ERRORS + (IndexError,):
                    continue
        return result


def inline(root,profile,deals,*,now):
    if not (Path(root)/'workspace/personal'/FILE).is_file():
        return {}
    current,controls,enabled_at = context(root,None,now)
    if current!=profile or controls['mode']!='preview':
        return {}
    checks = technical_win.summaries(root,profile,deals,now=now)
    require(context(root,None,now)==(current,controls,enabled_at))
    return {'preview':True,'technical':checks}


def report_member(root,profile,member):
    from leadership_pilot import Leadership
    team = Leadership(root,allow_sample=False).scope()
    require(team and team['email']==profile['identity']['email'].casefold())
    match, = [r for r in team['members'] if r['id']==member]
    require(match.get('work_email') and match.get('hubspot_owner_id'))
    return match


def view(root,role,query,*,now=None):
    now = now or datetime.now(timezone.utc)
    args = parse_qs(query,keep_blank_values=True)
    require(role in ('ic','manager') and args.get('mode')==['personal']
            and all(len(v)==1 and v[0] for v in args.values()))
    page = args['view'][0]
    keys = {'mode','view'}
    period = args.get('period',['month'])[0]
    require(period in PERIODS)
    if page in ('patterns','coaching'):
        require(role=='manager')
        if 'period' in args:
            keys.add('period')
    if page=='coaching' or (page=='pipeline' and role=='manager'):
        keys.add('member')
    require(set(args)==keys)
    profile,state,at = context(root,role,now)
    if page=='settings':
        return state
    require(state['mode']=='preview')
    if page=='usage':
        usage = usage_signals.summary(root,profile,enabled_at=at,now=now)
        require(context(root,role,now)==(profile,state,at))
        return {**state,'usage':usage}
    member = args.get('member',[None])[0]
    if member:
        person = report_member(root,profile,member)
    if page=='credit':
        data = hex_reconciliation.summary(root,profile,now=now)
    elif page in ('patterns','coaching'):
        data = team_patterns.summary(root,profile,period=period,now=now)
        if member:
            data['items'] = [r for r in data['items'] if r['scope']=='individual' and r['member']==member]
            data.pop('rollup',None)
        else:
            data['items'] = [r for r in data['items'] if r['scope']=='team']
    elif page=='pipeline':
        deals = deal_dossiers.summary(root,profile,now=now)['deals']
        email = person['work_email'] if member else profile['identity']['email']
        owner = person['hubspot_owner_id'] if member else profile['hubspot']['owner_id']
        deals = [d for d in deals if d['owner_email']==email.casefold() and d['se_owner_id']==str(owner)]
        data = list(technical_win.summaries(root,profile,deals,now=now).values())
    else:
        raise ValueError('Invalid view.')
    require(context(root,role,now)[:2]==(profile,state))
    return {**state,page:data}


def leadership(root,period,*,now=None):
    """Explicit local review. No identities, free text, source identifiers or small cohorts."""
    now = now or datetime.now(timezone.utc)
    profile,state,at = context(root,'manager',now)
    require(state['mode']=='preview' and period in PERIODS)
    data = team_patterns.summary(root,profile,period=period,now=now)
    groups = {}
    if data['state']=='verified':
        for item in data['items']:
            if item['scope']=='team' and item['member_count']>=3:
                key = (item['category'],item['kind'])
                groups[key] = groups.get(key,0)+1
    require(context(root,'manager',now)==(profile,state,at))
    return dict(period=period,state=data['state'],local_only=True,
                groups=[dict(category=c,kind=k,themes=n) for (c,k),n in sorted(groups.items())])
