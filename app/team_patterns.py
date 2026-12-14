"""Local manager-only pattern pilot. No source calls, employee scoring or outbound writes."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import automation_preferences
from crm_delta import ident, terminal
from deal_signals import current, fingerprint, instant, text
from leadership_pilot import Leadership
from manager_continuity import obj
from manager_policy import source_enabled, team_access, crm_matches
from usage_reporting import edit_lock, read, save
from recommendation_checks import disputed, specific
from deal_dossiers import _scope as deal_scope

DAY = timedelta(days=1)
KINDS = ('strength','friction','stop')
CATEGORIES = ('product','pricing','process','rep','se','enablement')
FIELDS = ('won','lost','closed','loss_rate','accepted','accepted_then_lost','accepted_then_won','unknown_technical')
SLACK = re.compile(r'https://[a-z0-9-]+\.slack\.com/archives/(C[A-Z0-9]+)/p(\d{10,18})(?:\?thread_ts=(\d+\.\d+)(?:&cid=\1)?)?')
GONG = re.compile(r'https://app\.gong\.io/call\?id=([a-zA-Z0-9_-]{1,100})')


def require(ok):
    if not ok:
        raise ValueError('Verify manager scope, coverage, ownership and independent source evidence.')


def batch(items, limit):
    require(isinstance(items,list) and len(items)<=limit and all(isinstance(x,dict) for x in items))
    return items


def display_names(members):
    """Use only current roster names. Never substitute IDs or addresses."""
    names = {}
    for key,member in members.items():
        name = ' '.join(member['name'].split())
        if '@' in name or not name or not name[0].isalpha():
            continue
        names[key] = name
    firsts = Counter(name.split()[0].casefold() for name in names.values())
    labels = {}
    for key,name in names.items():
        first,*rest = name.split()
        if firsts[first.casefold()]==1:
            labels[key] = first
        elif rest:
            labels[key] = f'{first} {rest[-1][0]}.'
    initials = Counter(label.casefold() for label in labels.values())
    full = Counter(name.casefold() for name in names.values())
    return {key:label if initials[label.casefold()]==1 else names[key]
            for key,label in labels.items() if full[names[key].casefold()]==1}


def context(root, profile, now):
    root = Path(root).resolve()
    require(profile.get('mode','personal')=='personal')
    scope = deal_scope(root,profile,now)
    require(scope['role']=='manager')
    roster = Leadership(root,allow_sample=False).scope()
    access = team_access(profile,roster)
    require('crm' in access.get('allowed',[]) and roster['email']==scope['email'])
    email = roster['email']
    schedule = obj(profile.get('schedules'))
    prefs = obj(profile.get('preferences'))
    modules = obj(prefs.get('modules'))
    features = automation_preferences.state(profile)['features']
    require(modules.get('daily_closeout',True) is True)
    name = (schedule.get('timezone') if schedule.get('timezone_verified') is True else
            obj(profile.get('organization')).get('timezone'))
    require(isinstance(name,str) and name)
    zone = ZoneInfo(name)
    portal = str(access['crm']['portal_id'])
    members = {m['id']:m for m in roster['members']}
    raw = read(root/'workspace/leadership/roster.json',{})
    require(members and len(members)==len(raw['members']))
    ids = []
    for key,m in sorted(members.items()):
        owner = m.get('hubspot_owner_id')
        require(ident(owner) and m.get('work_email') and owner!=str(access['crm'].get('owner_id')))
        ids.append([key,owner,m['work_email']])
    require(len({i[1] for i in ids})==len(ids))
    # A refreshed roster timestamp alone must not invalidate a year of evidence.
    allowed = {'crm'}
    if 'slack' in access['allowed'] and features.get('slack_action_capture') is True and source_enabled(profile,'slack'):
        allowed.add('slack')
    if source_enabled(profile,'meeting_notes'):
        allowed.add('meeting_notes')
    grants = {k:profile['read_requests'][k] for k in sorted(allowed)}
    coaching = modules.get('weekly_qci',True) is True and features.get('weekly_qci_reviews') is True
    scorecard = modules.get('scorecard',True) is True and features.get('scorecard_reconciliation') is True
    binding = fingerprint(['receipts-v2',email,portal,scope['owner'],scope['assigned'],ids,str(zone),
                           access.get('workspace'),grants,coaching,scorecard])
    folder = root/'workspace/leadership/team-patterns'
    path = folder/(binding+'.json')
    require(path.resolve()==path and not (folder/'.capture.lock').is_symlink())
    return dict(owner=email,portal=portal,members=members,labels=display_names(members),zone=zone,path=path,binding=binding,owner_id=scope['owner'],
                workspace=access.get('workspace'),allowed=allowed,coaching=coaching,scorecard=scorecard)


def window(period, today):
    """Inclusive calendar dates in the verified manager time zone."""
    if period in ('month','quarter','year','previous-month','previous-quarter','previous-year'):
        months = {'month':1,'quarter':3,'year':12}[period.split('-')[-1]]
        base = today.year*12 + (today.month-1)//months*months
        if period.startswith('previous-'):
            base -= months
    elif re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',period):
        base,months = int(period[:4])*12 + int(period[-2:])-1,1
    elif re.fullmatch(r'20\d\d-Q[1-4]',period):
        base,months = int(period[:4])*12 + (int(period[-1])-1)*3,3
    else:
        require(re.fullmatch(r'20\d\d',period))
        base,months = int(period)*12,12
    start = date(base//12,base%12+1,1)
    require(start<=today)
    end = date((base+months)//12,(base+months)%12+1,1)-DAY
    return start,min(today,end)


def complete(row):
    return (terminal(row) and row.get('coverage','verified')=='verified' and row.get('complete',True) is True
            and not any(row.get(k) for k in ('truncated','partial','delayed','next','superseded','revoked',
                                              'isTruncated','is_truncated','nextPageToken','next_cursor',
                                              'nextCursor','after','more')))


def decision(tech, url, close):
    """Only explicit CRM records of the buyer's decision can resolve a closed technical outcome."""
    at = instant(tech.get('at'))
    state = tech.get('state')
    require(complete(tech) and at and at<=close and tech.get('source_url')==url
            and tech.get('decision_by')=='buyer' and tech.get('decision_basis')=='recorded_buyer_decision'
            and tech.get('latest_context_checked') is True and state in ('accepted','declined'))
    result = dict(state=state,at=at.isoformat(),verified=True,buyer_verified=True,source_url=url,
                  decision_by='buyer',decision_basis='recorded_buyer_decision',latest_context_checked=True)
    if state=='declined':
        require(tech.get('decline_explicit') is True and tech.get('acceptance_explicit',False) is False
                and tech.get('all_required_criteria_accepted',False) is False and not tech.get('criteria'))
        return dict(**result,decline_explicit=True)
    require(tech.get('acceptance_explicit') is True and tech.get('decline_explicit',False) is False
            and tech.get('all_required_criteria_accepted') is True)
    rows = batch(tech.get('criteria'),30)
    require(rows and type(tech.get('required_count')) is int and len(rows)==tech['required_count'])
    seen, criteria = set(), []
    for row in rows:
        key, when = row.get('id'),instant(row.get('at'))
        require(isinstance(key,str) and re.fullmatch('[a-z0-9][a-z0-9_.-]{0,79}',key) and key not in seen
                and row.get('verified') is True and row.get('required_by_buyer') is True
                and row.get('state')=='accepted' and row.get('buyer_confirmed') is True
                and row.get('acceptance_explicit') is True and row.get('decision_by')=='buyer'
                and row.get('decision_basis')=='recorded_buyer_decision' and row.get('source_url')==url
                and when and when<=at)
        seen.add(key)
        criteria.append(dict(id=key,at=when.isoformat(),verified=True,required_by_buyer=True,
                             state='accepted',buyer_confirmed=True,acceptance_explicit=True,
                             decision_by='buyer',decision_basis='recorded_buyer_decision',source_url=url))
    return dict(**result,acceptance_explicit=True,all_required_criteria_accepted=True,
                required_count=len(criteria),criteria=criteria)


def deal_row(row, ctx, checked):
    key, status = row['deal_id'], row['outcome']
    member = row['member']
    require(isinstance(key,str) and ident(key) and member in ctx['members']
            and str(row['se_owner_id'])==ctx['members'][member]['hubspot_owner_id']
            and row.get('verified') is True and status in ('won','lost','open','withdrawn'))
    url = f"https://app.hubspot.com/contacts/{ctx['portal']}/record/0-3/{key}"
    require(row.get('source_url')==url)
    item = dict(deal_id=key,member=member,outcome=status,source_url=url,verified=True,se_owner_id=str(row['se_owner_id']))
    if status in ('won','lost'):
        close = instant(row.get('closed_at'))
        require(close and close<=checked)
        item['closed_at'] = close.isoformat()
        tech = obj(row.get('technical'))
        if tech.get('verified') is True and tech.get('buyer_verified') is True:
            require(ctx['scorecard'])
            item['technical'] = decision(tech,url,close)
    return item


def proof(row, deal, theme, ctx):
    """Canonical identity prevents copied messages and multiple timestamps counting twice."""
    url = row.get('source_url')
    require(isinstance(url,str) and len(url)<=600)
    if url==deal['source_url']:
        require(theme['category'] not in ('se','rep'))
        return 'crm:'+deal['deal_id']
    slack = SLACK.fullmatch(url)
    if slack:
        require('slack' in ctx['allowed'] and row.get('workspace')==ctx['workspace']
                and row.get('public_channel') is True and (row.get('thread_root') is True or slack.group(3)))
        return 'slack:'+slack.group(1)+':'+(slack.group(3) or slack.group(2)).replace('.','')
    gong = GONG.fullmatch(url)
    require(gong and 'meeting_notes' in ctx['allowed'] and row.get('speaker_verified') is True
            and row.get('customer_call') is True and type(row.get('offset_seconds')) is int
            and 0<=row['offset_seconds']<=86400)
    return 'call:'+gong.group(1)


# Reject explicit employment judgments. Technical performance and process feedback
# stay eligible. This only catches clear wording, not the meaning of arbitrary prose.
JUDGMENT = re.compile(
    r'\b(?:performance improvement plan|put .{1,40} on (?:a )?pip|'
    r'(?:bottom|top|poor|worst|best|low|high)[ -]perform(?:er|ing (?:rep|se|employee))s?|'
    r'(?:fire|demote|discipline|rank|terminate) (?:the |this |that )?(?:rep|se|employee|team member)s?|'
    r'(?:is|are|seems?|looks?) (?:an? )?(?:lazy(?! load)|incompetent|unmotivated|unfit|careless)|'
    r'(?:lazy|incompetent|unmotivated|careless) (?:rep|se|teammate|employee)s?)\b',re.I)


def position(row, category, kind, member, observation):
    stance = row.get('position','support')
    require(stance in ('support','counterexample','contradicts_action','resolved'))
    # Owning the opportunity alone does not make the SE the speaker.
    if (not complete(row) or row.get('attributed') is not True
            or row.get('stale') or row.get('resolved') or row.get('personnel_judgment')
            or JUDGMENT.search(observation)
            or category in ('se','rep') and row.get('actor_role',category)!=category
            or category=='se' and row.get('actor_member',member)!=member):
        return 'resolved'
    if row.get('contradicted') or kind=='stop' and row.get('required_step'):
        return 'contradicts_action'
    return stance


def theme_row(theme, prior, deals, ctx, checked, *, restore=False):
    key = theme['id']
    require(isinstance(key,str) and re.fullmatch('[a-z0-9][a-z0-9_-]{0,79}',key))
    if (theme.get('withdrawn') is True or theme.get('retracted') is True
            or theme.get('status') in ('withdrawn','retracted')):
        require(theme.get('verified') is True)
        return {'id':key,'withdrawn':True}
    if prior.get('withdrawn') and theme.get('latest_context_checked') is not True:
        return prior
    category,kind,scope = theme['category'],theme['kind'],theme['scope']
    member = theme.get('member')
    require(category in CATEGORIES and kind in KINDS and scope in ('team','individual')
            and (category!='se' or ctx['coaching'])
            and (scope=='team' and member is None or scope=='individual' and member in ctx['members']
                 and category=='se' and ctx['coaching']))
    contract = dict(id=key,scope=scope,member=member,kind=kind,category=category)
    if prior and not prior.get('withdrawn'):
        require(all(prior.get(k)==v for k,v in contract.items()))
    title,action = text(theme.get('title'),100),text(theme.get('action'),280)
    require(title and action and title!=action)
    # Keep an earlier observation from being recycled to support a different claim.
    if prior.get('examples'):
        require(title==prior['title'])
    # Unrelated CRM receipts must not keep an old recommendation alive.
    reviewed = prior.get('reviewed_at')
    if restore:
        reviewed = theme.get('reviewed_at',checked.isoformat())
    elif theme.get('latest_context_checked') is True:
        reviewed = checked.isoformat()
    hold = prior.get('hold',False) and theme.get('latest_context_checked') is not True
    if not complete(theme) or disputed(theme) or theme.get('stale') or theme.get('personnel_judgment'):
        hold = True
    examples = dict(prior.get('examples',{}))
    seen = set()
    for row in batch(theme['examples'],50000 if restore else 100):
        ident = row['deal_id']
        require(row.get('verified') is True and ident not in seen)
        seen.add(ident)
        if row.get('withdrawn') is True or row.get('retracted') is True:
            examples.pop(ident,None)
            continue
        deal = deals[ident]
        at = instant(row.get('at'))
        observation = text(row.get('observation'),280)
        require(at and at<=checked and observation and row.get('member')==deal['member']
                and (not member or row['member']==member) and deal['outcome']!='withdrawn'
                and row.get('private',False) is False)
        native = proof(row,deal,contract,ctx)
        stance = position(row,category,kind,deal['member'],observation)
        previous = examples.get(ident)
        if previous and row.get('corrected') is not True:
            earlier = instant(previous['at'])
            if at<earlier or (at==earlier and previous.get('position','support')!='support' and stance=='support'):
                continue
        if stance=='resolved':
            # Keep only the correction clock so an older replay cannot revive the claim.
            examples[ident] = dict(deal_id=ident,at=at.isoformat(),position=stance)
            continue
        if stance=='support' and not restore:
            reviewed = checked.isoformat()
        if kind=='stop' and stance=='support':
            require(row.get('rework_verified') is True)
        barrier = stance=='support' and row.get('customer_barrier') is True
        if barrier:
            require(kind=='friction' and not native.startswith('slack:') and row.get('buyer_verified') is True)
        item = dict(member=row['member'],source_url=row['source_url'],position=stance)
        if 'criterion_id' in row:
            require(isinstance(row['criterion_id'],str) and re.fullmatch('[a-z0-9][a-z0-9_.-]{0,79}',row['criterion_id']))
            item['criterion_id'] = row['criterion_id']
        if native.startswith('call:'):
            item.update(offset_seconds=row['offset_seconds'],customer_call=True,speaker_verified=True)
        if native.startswith('slack:'):
            item.update(workspace=ctx['workspace'],public_channel=True,thread_root=row.get('thread_root') is True)
        if kind=='stop' and stance=='support':
            item['rework_verified']=True
        if barrier:
            item.update(buyer_verified=True,debrief_verified=row.get('debrief_verified') is True)
        item.update(deal_id=ident,at=at.isoformat(),observation=observation,verified=True,
                    attributed=True,customer_barrier=barrier,native=native)
        examples[ident]=item
    return dict(**contract,title=title,action=action,examples=examples,reviewed_at=reviewed,hold=hold)


def closed_days(deals, zone):
    days = defaultdict(list)
    for row in deals.values():
        if row['outcome'] in ('won','lost'):
            day = instant(row['closed_at']).astimezone(zone).date()
            days[day].append(row['deal_id'])
    return days


def dates(start, end):
    for n in range((end-start).days+1):
        yield start+DAY*n


def inventory(receipt, data, ctx, checked):
    # The denominator requires a positive, complete roster-wide CRM readback.
    start, end = date.fromisoformat(receipt['start']),date.fromisoformat(receipt['end'])
    require(ctx['scorecard'] and complete(receipt) and receipt.get('complete') is True
            and start<=end<=checked.astimezone(ctx['zone']).date()
            and (end-start).days<=365 and sorted(receipt['members'])==sorted(ctx['members']))
    closed = closed_days(data['deals'],ctx['zone'])
    by_day = {str(day):sorted(closed[day]) for day in dates(start,end)}
    ids = receipt['closed_ids']
    expected = receipt.get('expected_count')
    total = receipt.get('total',expected)
    require(type(expected) is int and type(total) is int and expected==total
            and isinstance(ids,list) and all(isinstance(k,str) and ident(k) for k in ids)
            and len(ids)==len(set(ids))==expected
            and sorted(ids)==sorted(key for values in by_day.values() for key in values))
    for day,values in by_day.items():
        data['days'][day] = fingerprint(values)
    if end==checked.astimezone(ctx['zone']).date():
        data['provisional'] = str(end)


def capture(root,profile,packet,*,now=None):
    """Atomically merge an approved delta, with no source text in the response."""
    now = now or datetime.now(timezone.utc)
    ctx = context(root,profile,now)
    checked = instant(packet.get('checked_at'))
    require(packet.get('owner_email')==ctx['owner'] and str(packet.get('portal_id'))==ctx['portal']
            and packet.get('role')=='manager' and crm_matches(obj(packet.get('crm_account')),ctx['owner'],ctx['portal'],ctx['owner_id'])
            and checked and current(checked,now,DAY) and packet.get('coverage') in ('verified','partial'))
    if packet['coverage']=='verified':
        require(complete(packet))
        if 'total' in packet:
            require(type(packet['total']) is int and packet['total']==obj(packet.get('inventory')).get('expected_count'))
    else:
        require('inventory' not in packet)
    path = ctx['path']
    with edit_lock(path.parent,'.capture.lock',wait=True):
        data = read(path,dict(binding=ctx['binding'],deals={},themes={},days={}))
        require(data['binding']==ctx['binding'])
        digest = fingerprint(packet)
        if data.get('digest')==digest:
            return {'changed':0}
        if data.get('checked_at'):
            require(instant(data['checked_at'])<checked)
            for old_theme in data['themes'].values():
                if not old_theme.get('withdrawn'):
                    old_theme.setdefault('reviewed_at',data['checked_at'])
        # A noon snapshot proves the current day only up to that instant. A later
        # read must certify the rest before it counts as a full historical day.
        provisional = data.pop('provisional',None)
        if provisional:
            data['days'].pop(provisional,None)
        seen = set()
        changed = 0
        for row in batch(packet.get('deals',[]),2500):
            updated = deal_row(row,ctx,checked)
            key = updated['deal_id']
            require(key not in seen)
            seen.add(key)
            old = data['deals'].get(key)
            if old!=updated:
                changed += 1
                if old and (old['member']!=updated['member'] or updated['outcome']=='withdrawn'):
                    for theme in data['themes'].values():
                        theme.get('examples',{}).pop(key,None)
                data['deals'][key]=updated
        seen.clear()
        for theme in batch(packet.get('themes',[]),100):
            key = theme['id']
            require(key not in seen)
            seen.add(key)
            prior = data['themes'].get(key,{})
            updated = theme_row(theme,prior,data['deals'],ctx,checked)
            if prior!=updated:
                changed += 1
                data['themes'][key]=updated
        if packet['coverage']=='partial':
            # A missing page cannot certify a period or a stale earlier denominator.
            data['days']={}
        elif 'inventory' in packet:
            inventory(packet['inventory'],data,ctx,checked)
        else:
            data['days'].pop(str(checked.astimezone(ctx['zone']).date()),None)
        require(context(root,profile,now)['binding']==ctx['binding'])
        data.update(checked_at=checked.isoformat(),coverage=packet['coverage'],digest=digest)
        save(path,data)
        return {'changed':changed}


def card(theme, deals, ctx, start, end, verified, checked, now, *, _conflicts=None):
    if theme.get('withdrawn') or theme.get('hold') or not current(theme.get('reviewed_at',checked),now,7*DAY):
        return None
    active = [r for r in theme['examples'].values() if r.get('position')!='resolved']
    valid = theme_row({**theme,'examples':active},{},deals,ctx,checked,restore=True)
    rows = [r for r in valid['examples'].values() if r['position']!='resolved']
    if valid['hold'] or not specific(valid['action']) or JUDGMENT.search(valid['title']+' '+valid['action']):
        return None
    conflicts = [r for r in rows if r['position']=='contradicts_action']
    if conflicts:
        # Never show a conflicting action. For private evaluation only, check
        # whether it would otherwise clear the exact same evidence threshold.
        if _conflicts is None or not verified or valid['scope']!='team':
            return None
        rows = [r for r in rows if r['position']!='contradicts_action']
    evidence, exceptions, seen, members, observations = [], [], set(), set(), set()
    barriers = debriefs = 0
    # One call cannot count on both sides, even if it appears under multiple deals.
    rows.sort(key=lambda r:instant(r['at']),reverse=True)
    rows.sort(key=lambda r:r['position']!='counterexample')
    for row in rows:
        deal = deals[row['deal_id']]
        observed = day = instant(row['at']).astimezone(ctx['zone']).date()
        close = instant(deal.get('closed_at'))
        # A later buyer decision can settle this exact issue, never unrelated objections.
        if valid['kind']=='friction' and row.get('criterion_id') and row['position']=='support':
            accepted = obj(deal.get('technical')).get('criteria',[])
            if any(c['id']==row['criterion_id'] and instant(c['at'])>=instant(row['at']) for c in accepted):
                continue
        # Customer-reported loss barriers follow the close cohort. Other evidence follows observation time.
        debrief = False
        if row['customer_barrier']:
            if not close or deal['outcome']!='lost':
                continue
            debrief = instant(row['at'])>close
            if debrief and not row['debrief_verified']:
                continue
            day = close.astimezone(ctx['zone']).date()
        words = tuple(re.findall(r'\w+',row['observation'].casefold()))
        if not start<=day<=end or row['native'] in seen or words in observations or len(words)<2:
            continue
        seen.add(row['native'])
        observations.add(words)
        source = {k:row[k] for k in ('at','source_url','observation','offset_seconds') if k in row}
        source.update(deal_url=deal['source_url'],se_name=ctx['labels'].get(row['member'],''),
                      at_local=str(observed),buyer_verified=row['customer_barrier'],
                      counterexample=row['position']=='counterexample',debrief=debrief)
        if row['position']=='counterexample':
            source['observation'] = 'Exception — '+source['observation']
            exceptions.append(source)
            continue
        if debrief:
            source['observation'] = 'Verified post-close debrief — '+source['observation']
            debriefs += 1
        members.add(row['member'])
        evidence.append(source)
        barriers += int(row['customer_barrier'])
    if len(evidence)<3 or valid['scope']=='team' and len(members)<2:
        return None
    result = {k:valid[k] for k in ('id','scope','member','kind','title','action','category')}
    if conflicts:
        for row in conflicts:
            words = tuple(re.findall(r'\w+',row['observation'].casefold()))
            day = instant(row['at']).astimezone(ctx['zone']).date()
            if start<=day<=end and row['native'] not in seen and words not in observations and len(words)>=2:
                _conflicts.append(dict(**result,count=len(evidence),member_count=len(members),
                                       exception_count=len(exceptions)))
                break
        return None
    person = valid['member']
    detail = f"{len(evidence)} independent examples on {len(evidence)} deals."
    if exceptions:
        detail += (" One counterexample limits where this applies." if len(exceptions)==1 else
                   f" {len(exceptions)} counterexamples limit where this applies.")
    if debriefs:
        detail += f" Includes {debriefs} verified post-close buyer debrief" + ("." if debriefs==1 else "s.")
    if verified and barriers>=3:
        detail += f" Buyers identified this barrier on {barriers} closed-lost deals. Other factors may also apply."
    return dict(**result,count=len(evidence),member_count=len(members),detail=detail,
                member_name=ctx['labels'].get(person,''),exception_count=len(exceptions),debrief_count=debriefs,
                evidence=evidence[:4]+exceptions[:1] if exceptions else evidence[:5],lost_with_issue=barriers if verified and barriers>=3 else None)


def summary(root,profile,*,period='month',now=None,_conflicts=None):
    """Project only the signed-in manager's local review, never a team member's private profile."""
    now = now or datetime.now(timezone.utc)
    blank = dict.fromkeys(FIELDS)
    unavailable = {'state':'unavailable','items':[],'rollup':blank}
    try:
        ctx = context(root,profile,now)
        data = read(ctx['path'],{})
        checked = instant(data.get('checked_at'))
        if data.get('binding')!=ctx['binding'] or not current(checked,now,7*DAY):
            return unavailable
        start,end = window(period,now.astimezone(ctx['zone']).date())
        deals = {}
        for key,row in data['deals'].items():
            valid = deal_row(row,ctx,checked)
            require(valid['deal_id']==key)
            deals[key]=valid
        days = closed_days(deals,ctx['zone'])
        sound = data['coverage']=='verified'
        today = now.astimezone(ctx['zone']).date()
        verified = sound and all(
            (d == today or str(d) != data.get('provisional'))
            and data['days'].get(str(d))==fingerprint(sorted(days[d]))
            for d in dates(start,end))
        counts = blank
        if verified:
            cohort=[deals[key] for d in dates(start,end) for key in days[d]]
            lost=sum(d['outcome']=='lost' for d in cohort)
            accepted=[d for d in cohort if obj(d.get('technical')).get('state')=='accepted']
            despite=sum(d['outcome']=='lost' for d in accepted)
            counts=dict(closed=len(cohort),won=len(cohort)-lost,lost=lost,
                        loss_rate=lost/len(cohort) if cohort else None,accepted=len(accepted),
                        accepted_then_lost=despite,accepted_then_won=len(accepted)-despite,
                        unknown_technical=sum('technical' not in d for d in cohort))
        items=[]
        if sound:
            for theme in data['themes'].values():
                result=card(theme,deals,ctx,start,end,verified,checked,now,_conflicts=_conflicts)
                if result:
                    items.append(result)
        items.sort(key=lambda c:(-c['count'],c['id']))
        return dict(state='verified' if verified else 'partial',period=period,start=str(start),end=str(end),
                    as_of=checked.isoformat(),rollup=counts,items=items)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,OSError):
        return unavailable
