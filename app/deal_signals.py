"""Local opportunity suggestions. CRM discovery alone can never create a card."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from time import monotonic
from uuid import uuid4

import automation_preferences
from adaptive_reads import Capacity
from crm_delta import ident, terminal
from manager_continuity import obj, source
from manager_policy import crm_matches, source_enabled, team_access
from manager_sources import crm_filter, native, signed_in
from recommendation_checks import current_evidence, disputed
from profile_visuals import display_fields, saved as saved_profile_pipeline
from usage_reporting import configured, edit_lock, read, require_acceptance, save
from workbench_edition import public as edition

FILE = 'deal-signals.json'
MAX_PAGES, PAGE, SHORTLIST, VISIBLE = 24, 100, 6, 3
EVIDENCE_VERSION = 3
TECHNICAL = re.compile(
    r'\b(?:migrat\w*|sync\w*|integrat\w*|apis?|sandbox|(?:ex|im)port(?:s|ed|ing|er)?|workflow\w*|'
    r'security|sso|saml|scim|oauth|audit|data (?:model|mapping|residency)|prototype|'
    r'architecture|permissions?|custom objects?|data transfer|implementation)\b', re.I)
UNRESOLVED = re.compile(
    r'\b(?:require\w*|must|need\w*|cannot|blocked|blocking|unproven|unresolved|'
    r'unverified|fail\w*|risk|pending|missing|validate|confirm|test|prove|demonstrate)\b', re.I)
CLOSED = re.compile(
    r'\b(?:solved|resolved|approved|passed|accepted|cancelled|canceled|completed|waived|declined|'
    r'no longer|no (?:open |remaining )?(?:technical )?(?:blockers?|issues?|need|gaps?)|'
    r'not (?:needed|required|blocked|a blocker)|out of scope|(?:do|does)n[’\']t need|'
    r'(?:do|does|will) not (?:need|require)|(?:needs?|requires?) no|'
    r'no (?:\w+ ){1,5}(?:needed|required|requested|necessary))\b', re.I)
NOT_DONE = re.compile(r"\b(?:not|never|\w+n['’]t) (?:yet )?(?:approved|resolved|passed|accepted|completed)\b",re.I)
UNCERTAIN = re.compile(
    r'\b(?:might|may(?! \d)|could(?! (?:you|the se)\b)|possibly|perhaps|hypothetical\w*|speculat\w*|potentially|'
    r'optional|nice[- ]to[- ]have|if needed|someday|eventually)\b', re.I)
DEFERRED = re.compile(
    r'\b(?:post[- ]?(?:sale|purchase|signature|close)|after (?:the )?(?:purchase|signing|signature|close)|'
    r'not until|on hold|deferred|no action (?:needed|required))\b', re.I)
COVERED = re.compile(
    r'\b(?:(?<!no )(?:se|solutions? engineer|technical support) '
    r'(?:(?:is|has|was|already|been) )*(?:assigned|engaged|involved|covering|supporting|handling)|'
    r'no (?:additional )?(?:se|solutions? engineer|technical) (?:help|support|involvement) (?:needed|required))\b', re.I)
OTHER_OWNER = re.compile(
    r'\b(?:vendor|partner|rep|ae|customer|buyer) (?:owns|is handling|will handle|is responsible for)\b', re.I)
ON_TRACK = re.compile(
    r'\b(?:(?:forecast|close(?: date)?|commit) (?:is |remains )?(?:on track|unchanged|unaffected|safe|not at risk)|'
    r'no (?:forecast|close) risk|'
    r'no (?:impact (?:on|to)|risk to) (?:the )?(?:forecast|close|commit))\b', re.I)
DEPENDENCY = re.compile(
    r'\b(?:must|require[ds]?|needs?|needed|cannot|blocked|blocking|failed|failing|unresolved|'
    r'unverified|unproven|missing|pending|before (?:signing|close|purchase))\b', re.I)
CHASE = re.compile(
    r'\b(?:chase|follow[\s-]?up|poke|nudge|ping|check in|circle back|'
    r'no (?:reply|response)|waiting (?:on|for)|awaiting (?:a )?(?:reply|response)|'
    r'email (?:the |our )?(?:rep|ae|buyer)|reach out)\b', re.I)
MIGRATION = re.compile(r'\b(?:migrat\w*|data transfer)\b', re.I)
PROOF = re.compile(r'\b(?:proof|sample|trial|test(?:s|ing)?|prototype|pilot|sandbox|validat(?:e|ion)|prove|demonstrate)\b', re.I)
ACTION = re.compile(r'^(?:test|verify|compare|design|map|trace|model|isolate|reproduce|build|validate|prototype|'
                    r'demonstrate|reconcile|measure|simulate|inspect|check|confirm|review|document)\b', re.I)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def instant(value):
    # Connector times may be epoch milliseconds or ISO 8601.
    try:
        if str(value).isdigit() and len(str(value)) == 13:
            return datetime.fromtimestamp(int(value)/1000, timezone.utc)
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return stamp if stamp.tzinfo else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def current(value, now, limit):
    at = instant(value)
    return bool(at and timedelta(0) <= now-at <= limit)


def text(value, size=240):
    if not isinstance(value, str):
        return ''
    value = ' '.join(value.split())
    return value if len(value) <= size else ''


def field(value):
    return isinstance(value, str) and re.fullmatch(r'[a-zA-Z][a-zA-Z_0-9]{0,99}', value)


def pod_scope(request, email, manager, portal, now):
    """A pod is a separate verified subset of CRM access, never the whole portal."""
    pod = obj(request.get('pod_review'))
    owners = pod.get('sales_owner_ids')
    if (pod.get('enabled') is True and pod.get('verified') is True
            and text(pod.get('authorization_reference'), 500) and manager and '@' in manager
            and pod.get('owner_email') == email and pod.get('manager_email') == manager
            and str(pod.get('portal_id')) == portal
            and current(pod.get('observed_at'), now, timedelta(days=14))
            and source(pod.get('source_url'), ('hubspot.com','google.com','slack.com'))
            and isinstance(owners,list) and 0 < len(owners) <= 100
            and all(ident(key) for key in owners) and len(set(map(str,owners))) == len(owners)
            and field(pod.get('amount_property'))
            and re.fullmatch('[A-Z]{3}', str(pod.get('currency','')))):
        return {'sales': sorted(map(str, owners)), 'amount': pod['amount_property'], 'currency': pod['currency']}
    return None


def authority(root, now):
    profile = read(root/'workspace/profile.json', {})
    identity = obj(profile.get('identity'))
    email = text(identity.get('email')).casefold()
    crm = obj(profile.get('hubspot'))
    portal, owner = str(crm.get('portal_id')), str(crm.get('owner_id'))
    role = edition(profile.get('edition'), email, now=now)['edition']
    schedule = obj(profile.get('schedules'))
    request = obj(profile.get('read_requests',{}).get('crm'))
    if (profile.get('mode','personal') != 'personal' or identity.get('verified') is not True
            or '@' not in email or not ident(portal) or not ident(owner)
            or role not in ('ic','manager') or not field(crm.get('se_owner_property'))
            or not source_enabled(profile, 'crm') or schedule.get('recurring_requested') is not True
            or schedule.get('enabled') is not True or schedule.get('state') != 'verified'
            or schedule.get('authorization',{}).get('owner') != email
            or profile.get('preferences',{}).get('modules',{}).get('deal_followthrough',True) is not True
            or automation_preferences.state(profile)['features']['deal_context_research'] is not True):
        return None
    owners = [owner]
    roster = None
    manager = text(obj(obj(profile.get('organization')).get('manager')).get('email')).casefold()
    if role == 'manager':
        from leadership_pilot import Leadership
        roster = Leadership(root, allow_sample=False).scope()
        if ('crm' not in team_access(profile, roster).get('allowed', [])
                or not current(roster.get('observed_at'), now, timedelta(days=14))):
            return None
        manager = email
        owners += [str(row['hubspot_owner_id']) for row in roster['members']
                   if row.get('work_email') and ident(row.get('hubspot_owner_id'))]
        if len(owners) != len(set(owners)):
            return None
    pod = pod_scope(request, email, manager, portal, now)
    props = ['hs_next_step','description']
    notes = crm.get('se_notes_property')
    status = crm.get('se_status_property')
    if field(notes):
        props.append(notes)
    forecast = crm.get('forecast_property') or 'hs_manual_forecast_category'
    if not field(forecast):
        return None
    config = dict(email=email,role=role,portal=portal,owner=owner,owners=sorted(set(owners)),
                  assigned=crm['se_owner_property'],pod=pod,fields=props,forecast=forecast,
                  status=status if field(status) else None)
    config['binding'] = fingerprint([config,request,roster,schedule.get('authorization'),manager,crm])
    return config


def query(scope, ids=None):
    """Apply owner filters server-side as well as checking every result locally."""
    assigned, pod = scope['assigned'], scope['pod']
    props = ['hs_object_id','hs_is_closed','dealname','hubspot_owner_id','closedate',
             'hs_lastmodifieddate', 'dealstage', 'amount', 'deal_currency_code', 'createdate', assigned, scope['forecast'], *scope['fields']]
    if scope['status']:
        props.append(scope['status'])
    def one_of(key, values):
        return {**crm_filter(key, 'IN', None), 'values':values}
    common = [crm_filter('hs_is_closed','EQ','false')]
    if ids:
        common.append(one_of('hs_object_id', ids))
    groups = [[one_of(assigned, scope['owners'])]]
    if pod:
        props.extend([pod['amount'],'deal_currency_code'])
        groups.append([one_of('hubspot_owner_id', pod['sales']),
                       crm_filter(assigned, 'NOT_HAS_PROPERTY', None),
                       crm_filter(pod['amount'], 'GT','2000'),
                       crm_filter('deal_currency_code','EQ',pod['currency'])])
    return {'objectType':'DEAL', 'limit':PAGE, 'query':None, 'offset':None,
            'sorts':[{'propertyName':'hs_object_id','direction':'ASCENDING'}],
            'properties':list(dict.fromkeys(props)),
            'filterGroups':[{'associatedWith':[], 'filters':common+group} for group in groups]}


def membership(props, scope):
    assigned = props.get(scope['assigned'])
    if str(assigned) in scope['owners']:
        return 'assigned'
    pod = scope['pod']
    if (pod and assigned in (None, '') and str(props.get('hubspot_owner_id')) in pod['sales']
            and props.get('deal_currency_code') == pod['currency']):
        try:
            amount = Decimal(str(props.get(pod['amount'])))
            if amount.is_finite() and amount > 2000:
                return 'uncovered'
        except InvalidOperation:
            pass
    raise ValueError('Deal owner, currency or threshold did not match the verified scope.')


def inventory(call, scope, ids=None):
    args = query(scope,ids)
    count, seen = None, set()
    for _ in range(MAX_PAGES if not ids else 1):
        result = call('hubspot.search_crm_objects',args.copy())
        page, total = result.get('results'), result.get('total')
        if (not isinstance(page,list) or len(page)>PAGE or type(total) is not int or total < 0
                or count is not None and count != total or total > PAGE*MAX_PAGES):
            break
        count = total
        for row in page:
            key = str(obj(row).get('id',''))
            props = obj(obj(row).get('properties'))
            if (not ident(key) or key in seen or ids and key not in ids or row.get('archived')
                    or str(props.get('hs_object_id',key)) != key or row.get('objectType','DEAL') != 'DEAL'
                    or str(props.get('hs_is_closed')).lower() != 'false'):
                raise ValueError('Inconsistent CRM inventory.')
            seen.add(key)
            yield key, membership(props,scope), props
        if len(seen) == count and terminal(result,args['offset']):
            return
        following = result.get('offset')
        if (not page or len(seen)>=count or result.get('hasMore') is False or result.get('has_more') is False
                or type(following) is not int or following <= (args['offset'] or 0)):
            break
        args['offset'] = following
    raise ValueError('Incomplete CRM inventory. Keep this lane partial.')


def pipeline_deal(key, props, scope, status):
    """Keep the minimum display fields from the verified owner roster."""
    name = text(props.get('dealname'),180)
    if not name:
        return None
    close = instant(props.get('closedate'))
    if close:
        close_date = close.date().isoformat()
    else:
        try:
            close_date = date.fromisoformat(str(props.get('closedate'))).isoformat()
        except ValueError:
            close_date = None
    return {**display_fields(props),'deal_id':key,'portal_id':scope['portal'],'owner_verified':True,'open':True,
            'name':name,'status':status.title(),'close_date':close_date,
            'stage_id':text(props.get('dealstage'),80),
            'deal_url':f"https://app.hubspot.com/contacts/{scope['portal']}/record/0-3/{key}"}


def own_pipeline(root, *, now=None):
    """Read the owner's saved open pipeline, with no connector work during rendering."""
    from contributor_profile import pipeline
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    baseline = saved_profile_pipeline(root,now)
    try:
        scope = authority(root,now)
        if scope and scope['role']=='ic':
            scan = read(root/'workspace/personal'/FILE,{})
            if scan.get('binding') == scope['binding']:
                receipt = obj(scan.get('own_pipeline'))
                if receipt.get('checked_at') == scan.get('checked_at'):
                    output = pipeline([receipt,baseline],now,False)
                    if scan.get('state')!='checked' and output['state']=='verified' and instant(output['observed_at'])==instant(receipt.get('checked_at')):
                        output['state']='stale'
                    return output
    except (OSError,ValueError,AttributeError,KeyError,TypeError):
        pass
    return pipeline([baseline],now,False)


def topics(value):
    """Compare explicit technical subjects, allowing inflections and common aliases."""
    kinds = set()
    for match in TECHNICAL.finditer(value.casefold()):
        token = match.group()
        if token.startswith(('migrat','import','export')) or token == 'data transfer':
            kinds.add('migration')
        elif token in ('sso','saml','oauth'):
            kinds.add('authentication')
        elif token.startswith(('sync','integrat')):
            kinds.add('integration')
        else:
            kinds.add(token.removesuffix('s'))
    return kinds


def closed(value):
    # "Not yet resolved" and "hasn't passed" are evidence against completion.
    return CLOSED.search(NOT_DONE.sub('unresolved',value))


def dependency(value):
    return DEPENDENCY.search(value) or NOT_DONE.search(value)


def relevant(value):
    return (TECHNICAL.search(value) and (UNRESOLVED.search(value) or NOT_DONE.search(value)) and not closed(value)
            and not any(test.search(value) for test in (CHASE, UNCERTAIN, DEFERRED, OTHER_OWNER)))


def evidence(props, fields):
    """Reconcile the whole available text before applying the four-excerpt limit."""
    excerpts, settled = {}, set()
    covered = on_track = False
    reopened_after_clear = None
    for prop in fields:
        value = props.get(prop)
        if not isinstance(value,str):
            continue
        body = re.sub('<[^>]{1,300}>', ' ', value)
        previous, resolved, last_close = set(), set(), {}
        lines = re.split(r'[;\n\r]+|(?<=[.?!])\s+|,\s+(?:but|however)\s+', body, flags=re.I)
        active = []
        cleared = False
        for index, line in enumerate(lines):
            sentence = text(line, 500)
            covered |= bool(COVERED.search(sentence))
            on_track |= bool(ON_TRACK.search(sentence))
            subjects = topics(sentence)
            if closed(sentence) or DEFERRED.search(sentence) or OTHER_OWNER.search(sentence):
                if re.search(r'\bno (?:open |remaining )?technical (?:blockers?|issues?|gaps?)\b',sentence,re.I):
                    # A later explicit new requirement in this same note can reopen a specific issue.
                    active.clear()
                    cleared=True
                    reopened_after_clear=set()
                    continue
                if not subjects and re.match(r'^(?:(?:the|this) )?(?:test|issue|proof|pilot|blocker|no longer|resolved)\b',
                                             sentence, re.I):
                    subjects = previous
                resolved.update(subjects)
                last_close.update(dict.fromkeys(subjects,index))
            elif relevant(sentence):
                if re.search(r'\b(?:reopened|again|new|now|still)\b',sentence,re.I):
                    resolved.difference_update(subjects)
                    if cleared:
                        reopened_after_clear.add(sentence)
                active.append((index,sentence,subjects))
            previous = subjects
        settled.update(resolved)
        for index, sentence, subjects in active:
            if all(last_close.get(key,-1) < index for key in subjects):
                excerpts[sentence] = subjects
    return [s for s,keys in excerpts.items() if not keys & settled
            and (reopened_after_clear is None or s in reopened_after_clear)][:4], covered, on_track


def candidate(key, relation, props, scope, now):
    if text(props.get(scope['status'])).casefold() in ('completed','rejected','under escalation review'):
        return None
    modified = instant(props.get('hs_lastmodifieddate'))
    name = text(props.get('dealname'), 180)
    if not name or not modified or not timedelta(0) <= now-modified <= timedelta(days=14):
        return None
    excerpts, covered, on_track = evidence(props, scope['fields'])
    active = text(props.get(scope['status'])).casefold() in ('assigned','engaged','in progress','active')
    if not excerpts or relation == 'uncovered' and (covered or active):
        return None
    flags = []
    committed = text(props.get(scope['forecast'])).casefold() in ('commit','committed')
    close = instant(props.get('closedate'))
    if not close and re.fullmatch(r'\d{4}-\d\d-\d\d', str(props.get('closedate'))):
        close = instant(props['closedate']+'T00:00:00+00:00')
    if (not on_track and any(dependency(s) for s in excerpts)
            and (committed or close and 0 <= (close.date()-now.date()).days <= 14)):
        flags.append('forecast')
    if relation == 'uncovered':
        flags.append('uncovered')
    if any(MIGRATION.search(s) and PROOF.search(s) for s in excerpts):
        flags.append('migration')
    if not flags:
        return None
    version = fingerprint([EVIDENCE_VERSION,scope['binding'],key,props,flags])
    return {'id':key,'name':name,'flags':flags,'version':version,'policy':EVIDENCE_VERSION,
            'modified':modified.isoformat(),
            'url':f"https://app.hubspot.com/contacts/{scope['portal']}/record/0-3/{key}",
            'forecast':('Commit' if committed else close.date().isoformat()) if 'forecast' in flags else None,
            'proof':excerpts}


def verified_card(record, decision, scope, scanned, now):
    flags = record['flags']
    if (decision.get('verified_readback') is not True or decision.get('latest_context_checked') is not True
            or decision.get('version') != record['version']
            or not current(decision.get('checked_at'), now, timedelta(minutes=30))
            or instant(decision['checked_at']) < scanned):
        raise ValueError('The exact deal and latest context need current verification.')
    if decision.get('decision') == 'no_action':
        return None
    if (disputed(decision) or not current_evidence(decision,instant(decision['checked_at']))
            or decision.get('owner_email',scope['email'])!=scope['email']
            or str(decision.get('portal_id',scope['portal']))!=scope['portal']
            or str(decision.get('deal_id',record['id']))!=record['id']):
        raise ValueError('Recheck the current deal, operator and contrary evidence.')
    quote = text(decision.get('quote'),500)
    change, blocker, move = [text(decision.get(k)) for k in ('change','blocker','action')]
    support = topics(quote)
    tools = {'sandbox','prototype'} - support
    proposed = [topics(blocker),topics(move) - tools]
    if (decision.get('decision') != 'actionable' or decision.get('technical_gap_open') is not True
            or decision.get('can_help_now') is not True or quote not in record['proof']
            or not all((change,blocker,move)) or not ACTION.search(move)
            or not any(proposed) or any(keys and not keys & support for keys in proposed)
            or closed(change) and topics(change) & support
            or CHASE.search(' '.join([change,blocker,move]))
            or any(test.search(blocker) for test in (UNCERTAIN, DEFERRED, OTHER_OWNER))
            or re.search(r'\b(?:using|with|against) (?:the )?(?:real|live|production|customer) (?:data|records?)\b',move,re.I)
            or re.fullmatch(r'\w+(?: (?:the )?(?:status|deal|it|this|next steps|updates?))?[.!]?',move,re.I)
            or closed(blocker) or len({s.casefold() for s in (change,blocker,move)}) != 3):
        raise ValueError('Require exact current evidence, a technical blocker and a specific intervention.')
    tags = []
    if 'uncovered' in flags:
        if decision.get('coverage_gap_verified') is not True or COVERED.search(change+' '+blocker):
            raise ValueError('A missing SE field alone does not establish a coverage gap.')
        tags.append('SE help needed')
    if ('forecast' in flags and decision.get('forecast_conflict_verified') is True
            and dependency(quote) and not ON_TRACK.search(change+' '+blocker)):
        tags.append('Forecast risk')
    if ('migration' in flags and MIGRATION.search(quote) and PROOF.search(quote)
            and decision.get('safe_sample_feasible') is True and decision.get('migration_fit_verified') is True):
        tags.append('Build Before You Buy')
    if not tags:
        raise ValueError('No verified reason to surface this opportunity.')
    return {'id':record['id'],'name':record['name'],'url':record['url'],'tags':tags,
            'change':change,'blocker':blocker,'action':move,'quote':quote,
            'forecast':record['forecast'] if 'Forecast risk' in tags else None,
            'revision':fingerprint([scope['binding'],record['id'],tags,quote,record['forecast']])}


def shortlist(scan, scope):
    pending = [row for row in scan['records'].values() if 'decision' not in row]
    pending.sort(key=lambda r:(len(r['flags']),'forecast' in r['flags'],r['modified']),reverse=True)
    return {'state':'checked','scan_id':scan['scan_id'],'checked_at':scan['checked_at'],
            'pod':bool(scope['pod']),'examined':scan['examined'],'pending':len(pending),
            'candidates':[{k:r[k] for k in ('id','version','flags','forecast','url')}
                          for r in pending[:SHORTLIST]]}


def decide(scan, packet, records, scope, now):
    if (not current(scan.get('checked_at'), now, timedelta(minutes=60))
            or packet.get('scan_id') != scan.get('scan_id') or scan.get('state') != 'checked'
            or packet.get('owner_email') != scope['email'] or packet.get('role') != scope['role']
            or str(packet.get('portal_id')) != scope['portal']):
        raise ValueError('Review belongs to another scan or operator.')
    rows = packet['decisions']
    required = {r['id'] for r in shortlist(scan,scope)['candidates']}
    ids = {d.get('id') for d in rows}
    if not ids <= required or len(ids) != len(rows) or ids != set(records):
        raise ValueError('Unexpected, duplicate or missing deal.')
    for item in rows:
        row = scan['records'][item['id']]
        if records[item['id']] != row:
            raise ValueError('The source changed. Recalculate before showing a recommendation.')
        card = verified_card(row,item,scope,instant(scan['checked_at']),now)
        row.update(decision=item['decision'],reviewed_at=now.isoformat(),card=card)
    return {'state':'checked','reviewed':len(ids),'pending':sum('decision' not in r for r in scan['records'].values()),
            'visible':min(VISIBLE,sum(bool(row.get('card')) for row in scan['records'].values()))}


def execute(root, packet=None, *, connect=signed_in, now=None):
    """Read one bounded inventory or verify a short list. Never write outside Workbench."""
    root = Path(root)
    folder = root/'workspace/personal'
    clock = lambda: now or datetime.now(timezone.utc)
    at = clock()
    config = read(root/'app/usage-collector.json', {})
    if configured(config):
        require_acceptance(folder,config,named=True)
    scope = authority(root,at)
    if not scope:
        return {'state':'disabled','candidates':[]}
    deadline = monotonic() + (30 if packet is not None else 75)
    path = folder/FILE
    with edit_lock(folder, '.deal-signals.lock'):
        prior = read(path,{})
        if prior.get('binding') != scope['binding']:
            prior = {}
        ids = None
        if packet is not None:
            decisions = packet.get('decisions')
            if (not isinstance(decisions,list) or not 1 <= len(decisions) <= SHORTLIST
                    or packet.get('owner_email') != scope['email'] or packet.get('role') != scope['role']
                    or str(packet.get('portal_id')) != scope['portal']
                    or not current(prior.get('checked_at'),at,timedelta(minutes=60))
                    or prior.get('state') != 'checked'
                    or packet.get('scan_id') != prior.get('scan_id') or not prior.get('scan_id')):
                raise ValueError('Use the active deal shortlist.')
            ids = [obj(d).get('id') for d in decisions]
            allowed = {r['id'] for r in shortlist(prior,scope)['candidates']}
            if not all(ident(key) and key in allowed for key in ids) or len(set(ids)) != len(ids):
                raise ValueError('Use distinct current candidates only.')
        def guard():
            if monotonic() > deadline or authority(root,clock()) != scope:
                raise ValueError('Review scope or time limit changed.')
            return True
        try:
            capacity = Capacity(folder,scope['email'],portal=scope['portal'])
            if not capacity.width('hubspot'):
                raise ValueError('HubSpot is cooling down.')
            with connect(root) as (raw_client,thread):
                client = capacity.bound(raw_client,deadline,guard)
                def call(name,args):
                    return native(client,thread,name,args,deadline)
                profile = call('hubspot.get_user_details', {'include':['USER_INFORMATION']})
                if not crm_matches(profile,scope['email'],scope['portal'],scope['owner']):
                    raise ValueError('Verify the current CRM account and owner.')
                records, assigned, count = {}, {}, 0
                portfolio = []
                portfolio_count = 0
                own_status = scope['status'] and scope['role']=='ic' and not ids
                for key,relation,props in inventory(call,scope,ids):
                    count += 1
                    # Local join for private deal prep. Never return the inventory to a model.
                    modified = instant(props.get('hs_lastmodifieddate'))
                    if (not ids and relation == 'assigned' and modified and modified <= clock()
                            and text(props.get(scope['status'])).casefold() not in
                            ('completed','rejected','under escalation review')):
                        assigned[key] = [str(props[scope['assigned']]), modified.isoformat()]
                    if own_status and str(props.get(scope['assigned'])) == scope['owner']:
                        status = text(props.get(scope['status'])).casefold()
                        if status in ('active','tracking'):
                            portfolio_count += 1
                            deal = pipeline_deal(key,props,scope,status)
                            if deal:
                                portfolio.append(deal)
                    row = candidate(key,relation,props,scope,at)
                    if row:
                        records[key] = row
            guard()
            if packet is not None:
                result = decide(prior,packet,records,scope,clock())
                snapshot = prior
            else:
                for key,row in records.items():
                    previous = prior.get('records',{}).get(key,{})
                    if (prior.get('state') == 'checked' and previous.get('version') == row['version']
                            and previous.get('decision')
                            and current(previous.get('reviewed_at'), at, timedelta(hours=24))):
                        records[key] = previous
                snapshot = {'state':'checked','binding':scope['binding'],'scan_id':uuid4().hex,
                            'checked_at':clock().isoformat(),'records':records,'examined':count,'assigned':assigned}
                if own_status:
                    snapshot['own_pipeline'] = {'checked_at':snapshot['checked_at'],'verified':True,
                                                'expected_count':portfolio_count,'inventory_complete':True,
                                                'deals':portfolio}
                result = shortlist(snapshot,scope)
            guard()
            save(path,snapshot)
            return result
        except (KeyError,TypeError,AttributeError,ValueError,OSError,RuntimeError):
            # Retain previously observed history, hide all unconfirmed cards on interrupted refresh.
            save(path,{**prior,'state':'partial','attempted_at':clock().isoformat()})
            raise


def public(root, *, now=None):
    """Called during ordinary state reads. No connectors, model turns or writes."""
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    path = root/'workspace/personal'/FILE
    if not path.is_file():
        return None
    try:
        scope = authority(root,now)
        if not scope:
            return None
        scan = read(path,{})
        if (scan.get('binding') != scope['binding'] or scan.get('state') != 'checked'
                or not current(scan.get('checked_at'), now, timedelta(hours=24))):
            return None
        cards = []
        for row in scan['records'].values():
            card = row.get('card')
            if (row.get('policy') != EVIDENCE_VERSION or row.get('decision') != 'actionable' or not card
                    or not current(row.get('reviewed_at'),now,timedelta(hours=24))
                    or not current(row.get('modified'),now,timedelta(days=14))
                    or not ident(card['id']) or card['id']!=row['id']
                    or card['url'] != f"https://app.hubspot.com/contacts/{scope['portal']}/record/0-3/{card['id']}"):
                continue
            cards.append({**card,'reviewed_at':row['reviewed_at']})
        cards.sort(key=lambda c:('Forecast risk' in c['tags'],len(c['tags']),c['reviewed_at']), reverse=True)
        return {'items':cards[:VISIBLE]} if cards else None
    except (OSError,ValueError,AttributeError,KeyError,TypeError):
        return None
