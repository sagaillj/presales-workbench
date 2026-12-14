"""Checked local manager review receipts and their two UI projections."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from urllib.parse import parse_qs, unquote, urlsplit
from zoneinfo import ZoneInfo

from hourly_qci import SENSITIVE
from manager_continuity import HOSTS, clip, lock, moment, obj, read, rows, source
from tempfile import NamedTemporaryFile
from pathlib import Path

ASKS = {'coverage', 'escalation', 'approval', 'alignment', 'resources'}
TERMINAL = ('resolved','withdrawn','reassigned','closed','superseded')
STYLES = ('strong_example', 'growth_opportunity')
MAX_AGE = timedelta(days=7)
DEAL = re.compile(r'/contacts/(\d+)/record/0-3/(\d+)/?$')
IDENTIFIER = re.compile(r'[a-zA-Z0-9:_-]{1,140}')


def clock(value):
    return value or datetime.now(timezone.utc)


def window(at, zone):
    """Weekly portfolio window; day-before prep can use a per-report end."""
    today = at.astimezone(ZoneInfo(zone)).date()
    end = today - timedelta(days=today.weekday())
    return {'start':(end-timedelta(days=7)).isoformat(), 'end':end.isoformat(),
            'next':(end+timedelta(days=7)).isoformat()}


def readable(row, preview):
    return not preview or row.get('visibility') == 'shared'


def safe_packet(packet, scope, at):
    observed = moment(packet.get('observed_at'))
    return (packet.get('owner_email') == scope['email'] and packet.get('verified') is True
            and observed is not None and observed <= at)


def evidence_link(value, hosts):
    """Cite a specific native item, never a provider home page or a channel alone."""
    link = source(value, hosts)
    if not link or link != value or SENSITIVE.search(unquote(link)) or re.search(r'[\s\\]',link):
        return None
    parsed=urlsplit(link)
    path=parsed.path.strip('/')
    if not path:
        return None
    if parsed.hostname.endswith('.slack.com') or parsed.hostname=='slack.com':
        if not re.fullmatch(r'archives/[A-Za-z0-9]+/p[0-9]+|client/[^/]+/[^/]+/.+',path):
            return None
    if parsed.hostname in ('google.com','www.google.com'):
        return None
    return link


def deal_url(url, definition):
    link = evidence_link(url, ('hubspot.com',))
    match = DEAL.fullmatch(urlsplit(link).path) if link else None
    if not (match and match.group(2)==definition.get('deal_id') and match.group(1)==definition.get('portal_id')):
        return None
    return link


def receipt_version(row, *, legacy=False):
    fields = ('target_email','member','deal_id','request_url','action_kind','action','change_url','change')
    version = {k:row.get(k) for k in fields}
    if not legacy:
        version['portal_id'] = row.get('portal_id')
        for key in ('changed_at','request_at','due_at'):
            stamp=moment(row.get(key))
            version[key]=stamp.astimezone(timezone.utc).isoformat() if stamp else None
    return hashlib.sha256(json.dumps(version,sort_keys=True).encode()).hexdigest()[:20]


def _decision(item, members, seen):
    member = item.get('member')
    ask, changed = moment(item.get('request_at')), moment(item.get('changed_at'))
    if (item.get('status')!='pending' or item.get('verified') is not True
            or not isinstance(member,str) or member not in members
            or not isinstance(item.get('action_kind'),str) or item['action_kind'] not in ASKS
            or not ask or ask>seen or not changed or changed>seen
            or item.get('deal_open') is not True or item.get('request_delivered') is not True
            or item.get('current_owner_verified') is not True or item.get('action_expired',False) is not False):
        return None
    report=members[member]
    if ('se_owner_id' in item and report.get('hubspot_owner_id') is not None
            and str(item['se_owner_id'])!=str(report['hubspot_owner_id'])):
        return None
    ask_url=evidence_link(item.get('request_url'),HOSTS)
    change_url=evidence_link(item.get('change_url'),HOSTS)
    deal_link=deal_url(item.get('deal_url'),item)
    action,change,label=(clip(item.get(k)) for k in ('action','change','deal_name'))
    if not all((ask_url,change_url,deal_link,action,change,label)):
        return None
    for link in (ask_url,change_url):
        parsed=urlsplit(link)
        if DEAL.fullmatch(parsed.path):
            if not deal_url(link,item):
                return None
            if link==ask_url and not (parsed.query or parsed.fragment):
                return None
    due=moment(item.get('due_at'))
    return {'id':item['deal_id'],'member':member,'name':label,'se':report['name'],
            'action':action,'change':change,'changed_at':changed.isoformat(),'url':deal_link,
            'request_url':ask_url,'change_url':change_url,'fingerprint':receipt_version(item),
            'due_at':due.isoformat() if due else None}


def queue(scope, packet, reviews=None, *, preview=False, at=None):
    now = clock(at)
    if not scope or not safe_packet(packet,scope,now):
        return {'state':'unavailable','cards':[],'review_enabled':False}
    intervention = obj(packet.get('interventions'))
    checked = moment(intervention.get('checked_at'))
    observed = moment(packet.get('observed_at'))
    state = intervention.get('coverage')
    if state not in ('verified','partial','stale') or not checked or checked>now:
        state='unavailable'
    elif now-min(observed,checked)>MAX_AGE:
        state='stale'
    if state in ('stale','unavailable'):
        return {'state':state,'cards':[],'review_enabled':False}
    members = {row['id']:row for row in scope['members']}
    saved = obj(reviews) if obj(reviews).get('owner_email')==scope['email'] and not preview else {}
    captured,ended = {},{}
    items=rows(intervention.get('items'))
    if not isinstance(intervention.get('items'),list) or len(items)!=len(intervention['items']):
        state='partial'
    for item in items:
        deal=item.get('deal_id')
        seen=moment(item.get('checked_at'))
        own=item.get('target_email')==scope['email']
        portal=item.get('portal_id')
        if (not isinstance(deal,str) or not deal.isdigit() or not isinstance(portal,str)
                or not portal.isdigit() or not seen or seen>now):
            if own:
                state='partial'
            continue
        # A transfer may have lost the original SE or change text. Only the
        # same sourced request can cancel an ask, except for a closed deal.
        request=(portal,deal,clip(item.get('request_url'),2048))
        terminal=item.get('status') in TERMINAL
        transferred=(not own and item.get('current_owner_verified') is True
                     and '@' in clip(item.get('target_email')))
        if item.get('verified') is True and (terminal or transferred):
            if item.get('status')=='closed':
                request=(portal,deal,None)
            if request[-1]!='':
                ended[request]=max(seen,ended.get(request,seen))
            elif own:
                state='partial'
                captured.setdefault(deal,[]).append((seen,item,request))
            continue
        if own:
            captured.setdefault(deal,[]).append((seen,item,request))
    cards = []
    for deal,observations in captured.items():
        candidates=[(at,row) for at,row,key in observations
                    if all(k not in ended or ended[k]<at for k in (key,(*key[:2],None)))]
        if not candidates:
            continue
        newest=max(seen for seen,_ in candidates)
        latest=[row for seen,row in candidates if seen==newest]
        if not all(readable(row,preview) for row in latest):
            continue
        if all(row.get('verified') is True and row.get('action_expired') is True for row in latest):
            continue
        if now-newest>MAX_AGE or newest>observed:
            state='partial'
            continue
        current=[_decision(row,members,newest) for row in latest]
        card=current[0]
        if not card or any(row!=card for row in current[1:]):
            state='partial'
            continue
        item=latest[0]
        if item.get('due_at') and not card['due_at']:
            state='partial'
        review=obj(obj(saved.get('deals')).get(deal))
        clocks={moment(row.get('manager_last_review_at')) for row in latest}
        reviewed_at=moment(review.get('reviewed_at')) if review else clocks.pop() if len(clocks)==1 else None
        if reviewed_at and reviewed_at>now:
            reviewed_at=None
        # A later read of the same evidence does not reopen it. A revised ask
        # logged against a past date does, even when the prior review was later.
        same=bool(reviewed_at and max(moment(item['request_at']),moment(item['changed_at']))<=reviewed_at
                  and (not review or review.get('fingerprint') in
                       (card['fingerprint'],receipt_version(item,legacy=True))))
        card.update(reviewed=same,reviewed_at=reviewed_at.isoformat() if reviewed_at else None)
        cards.append(card)
    cards.sort(key=lambda row:(row['reviewed'],row['due_at'] is None,moment(row['due_at']) or now,row['name']))
    return {'state':state,'cards':cards,'review_enabled':not preview}


def mark_reviewed(path, scope, packet, request, *, at=None):
    now = clock(at)
    deal, fingerprint = request.get('deal'),request.get('fingerprint')
    if not scope or not isinstance(deal,str) or not isinstance(fingerprint,str):
        raise ValueError('Select a current deal intervention.')
    with lock:
        current=read(path)
        cards = queue(scope,packet,current,at=now)['cards']
        if not any(row['id']==deal and row['fingerprint']==fingerprint for row in cards):
            raise ValueError('The intervention changed. Reload to review the latest request.')
        deals=obj(current.get('deals')) if current.get('owner_email')==scope['email'] else {}
        previous = obj(deals.get(deal))
        if previous.get('fingerprint')!=fingerprint or not any(
                row['id']==deal and row['reviewed'] for row in cards):
            deals[deal]={'fingerprint':fingerprint,'reviewed_at':now.isoformat()}
            path.parent.mkdir(parents=True,exist_ok=True)
            with NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as pending:
                json.dump({'owner_email':scope['email'],'deals':deals},pending)
            Path(pending.name).replace(path)
    return queue(scope,packet,{'owner_email':scope['email'],'deals':deals},at=now)


def _recording_matches(call_url, proof_url):
    # A transcript may be hosted elsewhere. Reject contradictory native IDs
    # when both links identify a Gong call.
    def gong_id(url):
        parsed=urlsplit(url)
        if parsed.hostname.endswith('.gong.io') and parsed.path.rstrip('/')=='/call':
            return parse_qs(parsed.query).get('id')
    a,b=gong_id(call_url),gong_id(proof_url)
    return not (a and b) or a==b


def coaching(scope, packet, *, preview=False, at=None, zone='America/New_York', period_end=None):
    now=clock(at)
    dates=window(now,zone)
    result={**dates,'state':'unavailable','people':{}}
    if not scope or not safe_packet(packet,scope,now):
        return result
    local=ZoneInfo(zone)
    today=now.astimezone(local).date()
    candidates=[]
    for batch in rows(packet.get('coaching_reviews')):
        try:
            lower,upper=map(date.fromisoformat,(batch.get('start'),batch.get('end')))
        except (ValueError,TypeError):
            continue
        checked=moment(batch.get('checked_at'))
        days=(upper-lower).days
        if (days not in (7,14) or batch.get('published_from')!=upper.isoformat()
                or upper>today or (period_end and upper.isoformat()!=period_end)
                or (not period_end and today-upper>timedelta(days=20))
                or not checked or not lower<=checked.astimezone(local).date() or checked>now
                or batch.get('coverage') not in ('verified','partial','unavailable') or not readable(batch,preview)):
            continue
        candidates.append((upper,checked,batch,lower,days))
    if not candidates:
        return result
    candidates.sort(key=lambda row:(row[0],row[1]),reverse=True)
    newest=candidates[0]
    result.update(start=newest[3].isoformat(),end=newest[0].isoformat())
    for member in scope['members']:
        match=next(((upper,checked,batch,lower,days) for upper,checked,batch,lower,days in candidates
                    if member['id'] in obj(batch.get('people'))),None)
        if not match:
            continue
        upper_date,checked,batch,lower_date,days=match
        upper,lower=upper_date.isoformat(),lower_date.isoformat()
        entry=obj(obj(batch.get('people')).get(member['id']))
        if batch['coverage']=='unavailable' or not entry or not readable(entry,preview):
            continue
        inventory,conflicts={},set()
        calls=rows(entry.get('calls'))
        for call in calls:
            key=call.get('call_id')
            occurs=moment(call.get('occurred_at'))
            if (not isinstance(key,str) or not IDENTIFIER.fullmatch(key) or not occurs or
                    not lower<=occurs.astimezone(local).date().isoformat()<upper or occurs>checked or
                    not readable(call,preview) or call.get('member')!=member['id'] or
                    call.get('participation_verified',True) is not True or call.get('customer_call') is not True or
                    not evidence_link(call.get('call_url'),('hubspot.com','gong.io','zoom.us','google.com'))):
                continue
            if key in inventory and inventory[key]!=call:
                conflicts.add(key)
            inventory[key]=call
        for key in conflicts:
            del inventory[key]
        considered=sum(item.get('disposition') in ('reviewed','no_highlight') for item in inventory.values())
        highlights=[]
        anchors,disputed={},set()
        for card in rows(entry.get('highlights')):
            call=inventory.get(clip(card.get('call_id')),{})
            if (call.get('disposition')!='reviewed' or card.get('kind') not in STYLES
                    or card.get('scope','call')!='call'
                    or card.get('member',member['id'])!=member['id'] or card.get('call_id')!=call.get('call_id')
                    or card.get('verified') is not True or not readable(card,preview)):
                continue
            label,point,goal=(clip(card.get(k)) for k in ('title','point','goal'))
            if not label or not point:
                continue
            moments=[]
            for anchor in rows(card.get('moments')):
                seconds=anchor.get('offset_seconds')
                native=evidence_link(anchor.get('source_url'),('gong.io','zoom.us','google.com','hubspot.com','wisprflow.ai'))
                summary=clip(anchor.get('summary'),240)
                duration=call.get('duration_seconds')
                if (type(seconds) is int and 0<=seconds<=86400
                        and (duration is None or type(duration) is int and seconds<duration)
                        and seconds<=(checked-moment(call['occurred_at'])).total_seconds()
                        and native and _recording_matches(call['call_url'],native) and summary
                        and anchor.get('call_id')==card['call_id'] and anchor.get('member',member['id'])==member['id']
                        and anchor.get('speaker_verified') is True and readable(anchor,preview)):
                    key=(card['call_id'],seconds)
                    if key in anchors:
                        if anchors[key]!=card['kind']:
                            disputed.add(key)
                        continue
                    anchors[key]=card['kind']
                    moments.append({'offset_seconds':seconds,'source_url':native,'summary':summary,
                                    'provider':'Gong' if anchor.get('provider')=='Gong' and source(native,('gong.io',)) else None})
            if moments:
                highlights.append({'title':label,'point':point,'goal':goal,'kind':card['kind'],
                                   'call_url':call['call_url'],'moments':moments,'call_id':card['call_id']})
        # Repeating an excerpt does not create evidence. A disputed label only
        # invalidates that excerpt, keeping unrelated moments on the same call.
        for card in highlights:
            card['moments']=[m for m in card['moments']
                             if (card['call_id'],m['offset_seconds']) not in disputed][:3]
        highlights=[card for card in highlights if card['moments']]
        selected=[]
        used=set()
        for kind in STYLES:
            match=next((c for c in highlights if c['kind']==kind and c['call_id'] not in used),None)
            if match:
                selected.append(match)
                used.add(match['call_id'])
        max_calls=2 if days==14 else 3
        for match in highlights:
            if len(selected)>=max_calls:
                break
            if match['call_id'] not in used:
                used.add(match['call_id'])
                selected.append(match)
        if days==7:
            # Keep the three best moments total, giving distinct calls a slot first.
            spare=3-len(selected)
            for card in selected:
                take=1+min(spare,len(card['moments'])-1)
                spare-=take-1
                card['moments']=card['moments'][:take]
        expected=entry.get('expected_count')
        inventory_complete=(entry.get('inventory_complete') is True and type(expected) is int
                            and isinstance(entry.get('calls'),list)
                            and expected==len(inventory)==len(entry['calls']))
        result['people'][member['id']]={'name':member['name'],'calls_found':len(inventory),
            'calls_reviewed':considered,'inventory_complete':inventory_complete,'highlights':selected,
            'start':lower,'end':upper,'coverage':batch['coverage']}
    if result['people']:
        full=(len(result['people'])==len(scope['members'])
              and all(row['coverage']=='verified' and row['inventory_complete'] and row['calls_found']==row['calls_reviewed']
                      for row in result['people'].values()))
        result['state']='verified' if full else 'partial'
    return result


def highlight_history(scope, packet, member, *, preview=False, zone='America/New_York'):
    if not scope:
        return []
    ends=sorted({row['end'] for row in rows(packet.get('coaching_reviews')) if isinstance(row.get('end'),str)},reverse=True)
    results=[]
    for end in ends[:52]:
        group=coaching(scope,packet,preview=preview,zone=zone,period_end=end)['people'].get(member)
        if group and group['highlights']:
            results.append(group)
        if len(results)==8:
            break
    return results
