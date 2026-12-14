"""Private, incremental prep notes from existing verified reads. No connector calls."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

import deal_signals as signals
import recommendation_checks as advice
from crm_delta import ident
from manager_continuity import obj
from manager_policy import source_enabled
from usage_reporting import configured, edit_lock, read, require_acceptance, save

FILE = 'deal-dossiers.json'
FRESH = timedelta(hours=48)
PROOF_AGE = timedelta(days=90)
SIZES = {'small-business', 'mid-market', 'enterprise'}
ARTIFACT = re.compile(
    r'https://(?:docs\.google\.com/(?:presentation|document|spreadsheets)/d/|drive\.google\.com/file/d/)'
    r'[a-zA-Z0-9_-]{6,200}(?:/(?:edit|view|preview))?(?:#(?:slide=id\.|heading=h\.)[a-zA-Z0-9_-]+)?')
CALENDAR = re.compile(r'https://calendar\.google\.com/calendar/(?:u/\d+/)?(?:event\?eid=|r/eventedit/)[a-zA-Z0-9_=.%+-]{4,500}')
EMAIL = re.compile(r'[a-z0-9_.+-]+@[a-z0-9.-]+\.[a-z]{2,}')


def _url(scope, key):
    return f"https://app.hubspot.com/contacts/{scope['portal']}/record/0-3/{key}"


def _require(value):
    if not value:
        raise ValueError('Check owner, inventory, evidence and source clocks before updating deal context.')


def _scope(root, profile, now):
    folder = root/'workspace/personal'
    _require(profile and profile.get('mode') != 'demo' and profile == read(root/'workspace/profile.json', {}))
    scope = signals.authority(root, now)
    _require(scope)
    config = read(root/'app/usage-collector.json', {})
    if configured(config):
        require_acceptance(folder, config, named=True)
    owners = {scope['owner']: scope['email']}
    if scope['role'] == 'manager':
        from leadership_pilot import Leadership
        team = Leadership(root, allow_sample=False).scope()
        _require(team and team['email'] == scope['email'])
        for member in team['members']:
            key = str(member.get('hubspot_owner_id'))
            if key in scope['owners'] and member.get('work_email'):
                _require(key not in owners)
                owners[key] = member['work_email'].casefold()
    scope['emails'] = owners
    scope['calendar'] = source_enabled(profile, 'calendar')
    scope['proof'] = profile.get('preferences', {}).get('modules', {}).get('demo_prep',True) is True
    return scope


def _inventory(folder, scope, now):
    """A newer complete assignment read supersedes cached notes, even on transfers."""
    scan = read(folder/signals.FILE, {})
    checked = signals.instant(scan.get('checked_at'))
    assigned = {}
    if scan.get('binding') == scope['binding'] and signals.current(checked, now, FRESH):
        if scan.get('state') == 'checked':
            assigned = obj(scan.get('assigned'))
        else:
            checked = signals.instant(scan.get('attempted_at')) or checked
    else:
        checked = None
    if scope['role'] == 'ic':
        fast = read(folder/'fast-deal-intake.json', {})
        at = signals.instant(fast.get('checked_at'))
        if (fast.get('binding') == [int(scope['portal']), scope['owner'], scope['email']]
                and signals.current(at, now, FRESH) and (not checked or at > checked)):
            if fast.get('membership_verified') is not True:
                return at, {}
            checked = at
            assigned = {k:[scope['owner'], v.get('modified')] for k,v in obj(fast.get('members')).items()
                        if obj(v).get('eligible') is True}
    return checked, assigned


def _details(row):
    return {k:signals.text(row.get(k), 100).casefold() for k in ('segment','size_band','need')}


def _match_key(row):
    segment, size, need = row['segment'], row['size_band'], row['need']
    if (size in SIZES and len(segment) >= 3 and segment not in
            {'general','other','unknown','unspecified','none','n/a','various','mixed'}
            and len(set(re.findall(r'[a-z0-9]{3,}',need))) >= 2
            and need not in {'unknown need','general demo','product demo','technical issue','demo prep',
                             'data migration','api integration','custom demo','general integration'}):
        return segment, size, need


def _active(event, deal, scope, now):
    if (any(event.get(k) for k in ('covered','cancelled','canceled','completed','declined','deleted'))
            or event.get('status','confirmed') not in ('confirmed','open','scheduled')):
        return False
    # A fresh CRM scan cannot confirm a Calendar event that changed separately.
    return (event.get('source_url') == deal['source_url'] or
            (scope['calendar'] and signals.current(deal['checked_at'],now,FRESH)))


def _commitment(row, deal, scope, now):
    _require(row.get('verified') is True and row.get('owner_email') == deal['owner_email']
             and row.get('kind') in ('meeting','deadline') and signals.instant(row.get('at')))
    link = row.get('source_url')
    _require(link == deal['source_url'] or scope['calendar'] and CALENDAR.fullmatch(str(link)))
    result = {key:row[key] for key in ('kind','at','source_url','verified','owner_email')}
    result.update(id=signals.text(row.get('id'),160), summary=signals.text(row.get('summary')))
    _require(result['id'] and result['summary'])
    if row.get('end'):
        _require(signals.instant(row['end']) and signals.instant(row['end']) > signals.instant(row['at']))
        result['end'] = row['end']
    other = obj(row.get('backup'))
    if (scope['calendar'] and not advice.disputed(other)
            and not any(other.get(k) for k in ('out_of_office','overlap','busy','conflict'))
            and all(other.get(k) is True for k in ('verified','available','eligible'))
            and signals.current(other.get('checked_at'),now,timedelta(hours=4))
            and CALENDAR.fullmatch(str(other.get('source_url')))
            and EMAIL.fullmatch(str(other.get('email'))) and other['email'] != deal['owner_email']
            and other['email'].split('@')[1] == deal['owner_email'].split('@')[1]
            and signals.text(other.get('name'),100)):
        result['backup'] = {k:other[k] for k in ('name','email','checked_at','source_url','verified','available','eligible')}
    return result


def _open(row, scope, inventory, now, *, restore=False):
    key, owner = str(row['deal_id']), str(row['se_owner_id'])
    checked, assigned = inventory
    _require(ident(key) and owner in scope['emails'] and obj(row).get('verified') is True)
    observed = signals.instant(row['checked_at'])
    changed = signals.instant(row['changed_at'])
    assigned_to, modified = assigned.get(key, (None,None))
    revision = signals.instant(modified)
    _require(assigned_to == owner and revision and changed and observed and changed <= observed <= now
             and revision <= observed and revision <= checked and row.get('open',True) is True
             and row.get('status','open') == 'open' and not row.get('closed_won') and not row.get('closed_lost'))
    if restore:
        _require(signals.instant(row['version']) == revision)
    else:
        _require(signals.current(observed, now, FRESH))
    item = {k:signals.text(row.get(k), 320) for k in ('name','change','blocker','ask','next_step','se_work')}
    _require(item['name'] and item['next_step'])
    item['advice_pending'] = advice.disputed(row)
    item['demo_declined'] = bool(row.get('demo_declined') or row.get('demo_needed') is False
                                or row.get('demo_completed') or row.get('technical_accepted'))
    item['blocker_resolved'] = bool(row.get('blocker_resolved'))
    if not advice.specific(item['ask']):
        item['ask'] = ''
    item.update(_details(row))
    item.update(deal_id=key, portal_id=scope['portal'], owner_email=scope['emails'][owner], se_owner_id=owner,
                source_url=_url(scope,key), checked_at=observed.isoformat(), changed_at=changed.isoformat(),
                version=revision.isoformat(), verified=True)
    _require(row.get('owner_email',item['owner_email']) == item['owner_email']
             and row.get('portal_id',scope['portal']) == scope['portal']
             and row.get('source_url',item['source_url']) == item['source_url'])
    events = row.get('commitments', [])
    _require(isinstance(events,list) and len(events) <= 24)
    item['commitments'] = [_commitment(c, item, scope, now) for c in events
                           if _active(c,item,scope,now)]
    _require(len({c['id'] for c in item['commitments']}) == len(item['commitments']))
    if restore:
        item['checked_at'] = max(observed,checked).isoformat()
    return item


def _win(row, scope, now):
    key = str(row['deal_id'])
    proof = ('verified','closed_won','reuse_approved','customer_validated','access_verified')
    _require(scope['proof'] and ident(key) and all(row.get(k) is True for k in proof)
             and row.get('source_url') == _url(scope,key) and str(row.get('portal_id',scope['portal'])) == scope['portal']
             and row.get('status','closed_won') == 'closed_won' and not row.get('open') and not row.get('closed_lost')
             and ARTIFACT.fullmatch(str(row.get('artifact_url')))
             and signals.current(row.get('won_at'),now,PROOF_AGE)
             and signals.current(row.get('checked_at'),now,timedelta(days=14))
             and signals.instant(row['won_at']) <= signals.instant(row['checked_at']))
    item = {k:row[k] for k in (*proof,'artifact_url','source_url','won_at','checked_at')}
    item.update(_details(row),deal_id=key,title=signals.text(row.get('title'),120),
                lesson=signals.text(row.get('lesson'),300))
    _require(_match_key(item) and item['title'] and len(item['lesson']) >= 24)
    if row.get('buyer_feedback_verified') is True and row.get('buyer_response') in ('liked','disliked'):
        item.update(buyer_response=row['buyer_response'],buyer_feedback_verified=True)
    return item


def _store(path, scope):
    binding = {k:scope[k] for k in ('email','owner','portal','role')}
    saved = read(path,{'binding':binding, 'deals':{}, 'wins':{}})
    _require(saved['binding'] == binding and all(isinstance(saved[k],dict) for k in ('deals','wins')))
    return saved


def update(root, packet, *, now=None):
    """Merge only changed deals and newly confirmed reusable proof, atomically."""
    root, now = Path(root), now or datetime.now(timezone.utc)
    folder = root/'workspace/personal'
    profile = read(root/'workspace/profile.json',{})
    scope = _scope(root,profile,now)
    _require(packet.get('owner_email') == scope['email'] and str(packet.get('portal_id')) == scope['portal']
             and packet.get('role') == scope['role'])
    path = folder/FILE
    with edit_lock(folder,'.deal-dossiers.lock'):
        data = _store(path,scope)
        inventory = _inventory(folder,scope,now)
        changed, seen = 0, set()
        for group in ('deals','wins'):
            items = packet.get(group,[])
            _require(isinstance(items,list) and len(items) <= 60)
            for row in items:
                key = str(row['deal_id'])
                _require(ident(key) and key not in seen)
                seen.add(key)
                old = data[group].get(key)
                if row.get('withdrawn') is True:
                    _require(old and row.get('verified') is True and signals.current(row.get('checked_at'),now,FRESH)
                             and signals.instant(row['checked_at']) >= signals.instant(old['checked_at']))
                    item = dict(deal_id=key,withdrawn=True,checked_at=row['checked_at'])
                else:
                    item = _open(row,scope,inventory,now) if group=='deals' else _win(row,scope,now)
                    if old:
                        delta = signals.instant(item['checked_at']) - signals.instant(old['checked_at'])
                        _require(delta > timedelta(0) or delta == timedelta(0) and not old.get('withdrawn'))
                if old != item:
                    data[group][key] = item
                    changed += 1
        _require(seen)
        if changed:
            _require(_scope(root,profile,now) == scope)
            save(path,data)
    return {'checked':len(seen),'changed':changed}


def summary(root, profile, *, now=None):
    """Read-only projection. Never return the example library, raw CRM or unknown ownership."""
    root, now = Path(root), now or datetime.now(timezone.utc)
    folder = root/'workspace/personal'
    path = folder/FILE
    empty = {'deals':[]}
    if not path.is_file():
        return empty
    try:
        scope = _scope(root,profile,now)
        inventory = _inventory(folder,scope,now)
        data = _store(path,scope)
        best = {}
        for row in data['wins'].values():
            try:
                win = _win(row,scope,now)
                if win['deal_id'] in inventory[1]:
                    continue
                match = _match_key(win)
                if match not in best or signals.instant(win['won_at']) > signals.instant(best[match]['won_at']):
                    best[match] = win
            except (AttributeError,KeyError,TypeError,ValueError):
                continue
        result = []
        for row in data['deals'].values():
            try:
                item = _open(row,scope,inventory,now,restore=True)
            except (AttributeError,KeyError,TypeError,ValueError):
                continue
            # A new assignment scan confirms ownership. Advice still has its original evidence clock.
            stale = not signals.current(row.get('checked_at'),now,FRESH)
            hold = item.pop('advice_pending',False) or stale
            resolved = item.pop('blocker_resolved',False)
            if hold or resolved:
                item['blocker'] = item['ask'] = ''
            if hold or resolved or not advice.specific(item['next_step']):
                item['next_step'] = ''
            declined = item.pop('demo_declined',False)
            win = None if hold or declined or resolved else best.get(_match_key(item))
            item['precedent'] = ({k:win.get(k) for k in ('title','lesson','artifact_url','source_url','won_at','buyer_response')}
                                 if win else None)
            result.append(item)
        return {'deals':result}
    except (OSError,ValueError,TypeError,AttributeError,KeyError,RuntimeError):
        return empty
