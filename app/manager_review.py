"""Checked local manager review receipts and their two UI projections."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from manager_continuity import clip, lock, moment, obj, read, rows, source
from tempfile import NamedTemporaryFile
from pathlib import Path

ASKS = {'coverage', 'escalation', 'approval', 'alignment', 'resources'}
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


def deal_url(url, definition):
    link = source(url, ('hubspot.com',))
    match = DEAL.fullmatch(urlsplit(link).path) if link else None
    if not (match and match.group(2)==definition.get('deal_id') and match.group(1)==definition.get('portal_id')):
        return None
    return link


def receipt_version(row):
    fields = ('target_email','member','deal_id','request_url','action_kind','action','change_url','change')
    return hashlib.sha256(json.dumps({k:row.get(k) for k in fields},sort_keys=True).encode()).hexdigest()[:20]


def queue(scope, packet, reviews=None, *, preview=False, at=None):
    now = clock(at)
    if not scope or not safe_packet(packet,scope,now):
        return {'state':'unavailable','cards':[],'review_enabled':False}
    intervention = obj(packet.get('interventions'))
    checked = moment(intervention.get('checked_at'))
    fresh = checked and timedelta(0)<=now-checked<=MAX_AGE
    state = intervention.get('coverage') if fresh else 'stale' if checked else 'unavailable'
    state = state if state in {'verified','partial','stale','unavailable'} else 'unavailable'
    members = {row['id']:row['name'] for row in scope['members']}
    saved = obj(reviews) if obj(reviews).get('owner_email')==scope['email'] and not preview else {}
    captured = {}
    for item in rows(intervention.get('items')):
        member = item.get('member')
        deal = item.get('deal_id')
        seen = moment(item.get('checked_at'))
        ask = moment(item.get('request_at'))
        changed = moment(item.get('changed_at'))
        event = moment(item.get('due_at'))
        if (member not in members or not isinstance(deal,str) or not deal.isdigit() or
                item.get('target_email')!=scope['email'] or item.get('action_kind') not in ASKS or
                item.get('verified') is not True or not readable(item,preview) or
                not seen or not changed or not ask or not ask<=seen<=now or not changed<=seen or
                now-seen>MAX_AGE):
            continue
        fingerprint = receipt_version(item)
        row = {**item,'fingerprint':fingerprint,'observed':seen,'changed':changed,'due':event}
        captured.setdefault(deal,[]).append(row)
    cards = []
    for deal,candidates in captured.items():
        # A later confirmed resolution wins even if the file arrives out of order.
        newest=max(row['observed'] for row in candidates)
        latest=[row for row in candidates if row['observed']==newest]
        if any(row.get('status') in {'resolved','withdrawn','reassigned','closed','superseded'} for row in latest):
            continue
        if len({row['fingerprint'] for row in latest})!=1:
            continue
        item=latest[0]
        if (item.get('status')!='pending' or item.get('deal_open') is not True or
                item.get('request_delivered') is not True or item.get('current_owner_verified') is not True or
                item.get('action_expired') is True):
            continue
        ask_url=source(item.get('request_url'))
        change_url=source(item.get('change_url'))
        deal_link=deal_url(item.get('deal_url'),item)
        action,change,label=(clip(item.get(k)) for k in ('action','change','deal_name'))
        if not all((ask_url,change_url,deal_link,action,change,label)):
            continue
        review=obj(obj(saved.get('deals')).get(deal))
        reviewed_at=moment(review.get('reviewed_at')) or moment(item.get('manager_last_review_at'))
        if reviewed_at and reviewed_at>now:
            reviewed_at=None
        same=review.get('fingerprint')==item['fingerprint'] or reviewed_at is not None and item['changed']<=reviewed_at
        cards.append({'id':deal,'member':item['member'],'name':label,'se':members[item['member']],
                      'action':action,'change':change,'changed_at':item['changed'].isoformat(),'url':deal_link,
                      'request_url':ask_url,'change_url':change_url,'fingerprint':item['fingerprint'],
                      'reviewed':same,'reviewed_at':reviewed_at.isoformat() if reviewed_at else None,
                      'due_at':item['due'].isoformat() if item['due'] else None})
    cards.sort(key=lambda row:(row['reviewed'],row['due_at'] is None,row['due_at'] or '',row['name']))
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
        if previous.get('fingerprint')!=fingerprint:
            deals[deal]={'fingerprint':fingerprint,'reviewed_at':now.isoformat()}
            path.parent.mkdir(parents=True,exist_ok=True)
            with NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as pending:
                json.dump({'owner_email':scope['email'],'deals':deals},pending)
            Path(pending.name).replace(path)
    return queue(scope,packet,{'owner_email':scope['email'],'deals':deals},at=now)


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
                or batch.get('coverage') not in {'verified','partial'} or not readable(batch,preview)):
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
        if not entry or not readable(entry,preview):
            continue
        inventory,seen={},set()
        conflict=False
        for call in rows(entry.get('calls')):
            key=call.get('call_id')
            occurs=moment(call.get('occurred_at'))
            if (not isinstance(key,str) or not IDENTIFIER.fullmatch(key) or not occurs or
                    not lower<=occurs.astimezone(local).date().isoformat()<upper or not readable(call,preview) or
                    call.get('member')!=member['id'] or call.get('customer_call') is not True or
                    not source(call.get('call_url'),('hubspot.com','gong.io','zoom.us','google.com'))):
                continue
            if key in seen:
                conflict=True
                continue
            seen.add(key)
            inventory[key]=call
        if conflict:
            continue
        considered=sum(item.get('disposition') in {'reviewed','no_highlight'} for item in inventory.values())
        highlights=[]
        for card in rows(entry.get('highlights')):
            call=inventory.get(card.get('call_id'),{})
            if (call.get('disposition')!='reviewed' or card.get('kind') not in STYLES
                    or card.get('verified') is not True or not readable(card,preview)):
                continue
            label,point,goal=(clip(card.get(k)) for k in ('title','point','goal'))
            if not label or not point:
                continue
            moments=[]
            for anchor in rows(card.get('moments'))[:3]:
                seconds=anchor.get('offset_seconds')
                native=source(anchor.get('source_url'),('gong.io','zoom.us','google.com','hubspot.com','wisprflow.ai'))
                summary=clip(anchor.get('summary'),240)
                if (type(seconds) is int and 0<=seconds<=86400 and
                        (type(call.get('duration_seconds')) is not int or seconds<call['duration_seconds']) and
                        native and summary and anchor.get('call_id')==card['call_id']
                        and anchor.get('speaker_verified') is True and readable(anchor,preview)):
                    moments.append({'offset_seconds':seconds,'source_url':native,'summary':summary,
                                    'provider':'Gong' if anchor.get('provider')=='Gong' and source(native,('gong.io',)) else None})
            if moments:
                highlights.append({'title':label,'point':point,'goal':goal,'kind':card['kind'],
                                   'call_url':source(call['call_url']),'moments':moments,'call_id':card['call_id']})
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
                            and expected==len(inventory)==len(rows(entry.get('calls'))))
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
