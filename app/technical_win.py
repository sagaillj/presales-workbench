"""Private technical acceptance by exact assigned deal and verified CRM revision."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import urlsplit

import automation_preferences
import deal_dossiers
import recommendation_checks as advice
from deal_signals import instant, current, text, fingerprint
from crm_delta import terminal
from hourly_qci import source
from manager_policy import source_enabled
from usage_reporting import edit_lock, read, save

def store_path(folder,profile):
    hub = profile['hubspot']
    identity = [profile['identity']['email'].casefold(),profile['edition']['edition'],
                str(hub['portal_id']),str(hub['owner_id']),hub['se_owner_property']]
    return folder/('technical-criteria-'+fingerprint(identity)[:24]+'.json')


STATES = ('blocked','open','demonstrated','accepted')
FRESH = timedelta(hours=48)
KEY = re.compile(r'[a-z0-9][a-z0-9_.-]{0,79}')


def require(valid):
    if not valid:
        raise ValueError('Verify current assignment, criteria, buyer evidence and clocks.')


def proof_link(row, deal, profile):
    link = row.get('source_url')
    if link == deal['source_url']:
        return link
    kind = source(link)
    features = automation_preferences.state(profile)['features']
    require(kind in ('email','slack','meeting_notes') and source_enabled(profile,kind))
    parts=urlsplit(link)
    if kind=='email':
        require(features.get('email_action_capture') is True and parts.path.startswith('/mail/')
                and not parts.query and re.fullmatch(
            r'(?:[^/]+/)+[a-zA-Z0-9:_-]{6,}',parts.fragment))
    elif kind=='slack':
        require(features.get('slack_action_capture') is True and not parts.query and not parts.fragment
                and re.fullmatch(
            r'/archives/[A-Z0-9]+/p[0-9]{6,}',parts.path))
        workspace = profile['identity'].get('slack_workspace_id')
        require(workspace and row.get('workspace')==workspace)
    else:
        require(re.fullmatch(r'https://app\.gong\.io/call\?id=[a-zA-Z0-9_-]{1,100}',link))
    return link


def normalize(row, deal, profile, now):
    require(profile.get('preferences',{}).get('modules',{}).get('daily_closeout',True) is True)
    checked = instant(row.get('checked_at'))
    require(current(checked,now,FRESH) and instant(deal['version'])<=checked
            and str(row.get('se_owner_id'))==deal['se_owner_id']
            and instant(row.get('crm_modified_at'))==instant(deal['version']))
    header = dict(deal_id=deal['deal_id'],se_owner_id=deal['se_owner_id'],
                  crm_modified_at=deal['version'],checked_at=checked.isoformat())
    if row.get('coverage')=='partial':
        return {**header,'coverage':'partial','criteria':[]}
    require(row.get('coverage')=='verified' and row.get('latest_context_checked') is True)
    if advice.disputed(row):
        return {**header,'coverage':'partial','criteria':[]}
    incoming = row.get('criteria')
    require(type(incoming) is list and 0<len(incoming)<=30 and terminal(row)
            and type(row.get('required_count')) is int and row['required_count']==len(incoming)
            and not any(row.get(k) for k in ('truncated','partial','superseded','next')))
    items, keys, labels = [],set(),set()
    for item in incoming:
        state, key = item.get('state'), item.get('id')
        label = text(item.get('requirement'),180)
        at = instant(item.get('at'))
        require(item.get('verified') is True and item.get('required_by_buyer') is True
                and state in STATES and type(key) is str and KEY.fullmatch(key) and key not in keys
                and label and label.casefold() not in labels and at and at<=checked)
        link = proof_link(item,deal,profile)
        action = text(item.get('next_test'),240)
        proof = text(item.get('evidence'),260)
        require(proof)
        if advice.disputed(item) or item.get('decline_explicit') or item.get('decision_conflict'):
            return {**header,'coverage':'partial','criteria':[]}
        if not advice.specific(action):
            action=''
        buyer = item.get('buyer_confirmed') is True
        # Building, demonstrating and internal agreement cannot establish acceptance.
        require(buyer==(state=='accepted') and (buyer or not item.get('acceptance_explicit')))
        if buyer:
            if re.search(r'\b(?:not (?:yet )?(?:accepted|approved|validated|confirmed)|'
                         r'(?:approval|acceptance|validation) (?:is )?(?:pending|withdrawn|revoked)|'
                         r'(?:buyer|customer) (?:declined|rejected|withdrew))\b',proof,re.I):
                return {**header,'coverage':'partial','criteria':[]}
            require(item.get('decision_by')=='buyer' and item.get('acceptance_explicit') is True
                    and item.get('decision_basis') in ('direct_reply','held_call','recorded_buyer_decision'))
            basis = 'recorded_buyer_decision' if link==deal['source_url'] else {
                'email':'direct_reply','meeting_notes':'held_call'}.get(source(link))
            require(basis and item['decision_basis']==basis)
        items.append(dict(id=key, requirement=label, state=state, at=at.isoformat(),
                          next_test='' if buyer else action, source_url=link, evidence=proof,
                          verified=True,required_by_buyer=True,buyer_confirmed=buyer,
                          workspace=item.get('workspace') if source(link)=='slack' else None,
                          decision_by='buyer' if buyer else None,
                          acceptance_explicit=buyer,decision_basis=item.get('decision_basis') if buyer else None))
        keys.add(key)
        labels.add(label.casefold())
    items.sort(key=lambda x:(STATES.index(x['state']),x['id']))
    return {**header,'coverage':'verified','latest_context_checked':True,'required_count':len(items),'criteria':items}


def capture(root,profile,packet,*,now=None):
    """Replace the current checklist for a changed deal only. Keep others untouched."""
    root=Path(root)
    now=now or datetime.now(timezone.utc)
    scope=deal_dossiers._scope(root,profile,now)
    require(type(packet) is dict and terminal(packet) and not any(packet.get(k) for k in ('truncated','has_more','partial')))
    fields={'owner_email':scope['email'],'portal_id':scope['portal'],'role':scope['role']}
    incoming=packet.get('deals')
    require(all(packet.get(k)==v for k,v in fields.items()) and type(incoming) is list
            and 0<len(incoming)<=60)
    folder=root/'workspace/personal'
    path=store_path(folder,profile)
    require(not path.is_symlink() and not (folder/'.technical-criteria.lock').is_symlink())
    with edit_lock(folder,'.technical-criteria.lock',wait=True):
        active={d['deal_id']:d for d in deal_dossiers.summary(root,profile,now=now)['deals']}
        state=read(path,{**fields,'deals':{}})
        if path.is_file():
            require(state.pop('integrity',None)==fingerprint(state))
        require(all(state.get(k)==v for k,v in fields.items()) and isinstance(state['deals'],dict))
        changed=0
        seen=set()
        for row in incoming:
            key=str(row.get('deal_id'))
            require(key in active and key not in seen)
            seen.add(key)
            result=normalize(row,active[key],profile,now)
            prior=state['deals'].get(key)
            if result==prior:
                continue
            if prior:
                require(instant(result['checked_at'])>instant(prior['checked_at']))
                if (prior.get('coverage')=='verified' and prior.get('se_owner_id')==result['se_owner_id']):
                    stamps={x['id']:instant(x['at']) for x in prior['criteria']}
                    require(all(item['id'] not in stamps or instant(item['at'])>=stamps[item['id']]
                                for item in result['criteria']))
            state['deals'][key]=result
            changed+=1
        if changed:
            require(scope==deal_dossiers._scope(root,profile,now))
            save(path,{**state,'integrity':fingerprint(state)})
    return dict(checked=len(seen),changed=changed)


def summaries(root,profile,deals,*,now):
    """Project only already revalidated dossiers, never the full evidence inventory."""
    path=store_path(Path(root)/'workspace/personal',profile)
    if not path.is_file() or path.is_symlink():
        return {}
    data=read(path,{})
    if (data.pop('integrity',None)!=fingerprint(data) or data.get('owner_email')!=profile['identity']['email'].casefold()
            or data.get('portal_id')!=str(profile['hubspot']['portal_id'])
            or data.get('role')!=profile['edition']['edition']):
        return {}
    results={}
    for deal in deals:
        row=data['deals'].get(deal['deal_id'])
        if not isinstance(row,dict) or row.get('coverage')!='verified':
            continue
        try:
            verified=normalize(row,deal,profile,now)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
        checks=verified['criteria']
        results[deal['source_url']]=dict(
            checked_at=verified['checked_at'],name=deal['name'],url=deal['source_url'],
            total=len(checks),accepted=sum(i['state']=='accepted' for i in checks),
            criteria=[{k:item[k] for k in ('requirement','state','next_test','source_url','at','evidence')}
                      for item in checks])
    return results
