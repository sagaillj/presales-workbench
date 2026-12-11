"""Project verified 1:1 commitments onto the ordinary, owner-local task flow."""
import hashlib
import re
from datetime import datetime, timezone

from manager_continuity import clip, moment, obj, rows, source

TASK_ID = re.compile(r'[A-Za-z0-9:_-]{1,150}')
EMAIL = re.compile(r'[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
CRM_DEAL = re.compile(r'/contacts/\d+/record/0-3/\d+')
DATE_CUE = re.compile(r'(?:\d{1,2}:)?\d{1,2}:\d{2}')


def accepted(row, now):
    title=clip(row.get('title'),200)
    assignee=clip(row.get('assignee_email'),180).casefold()
    ident=clip(row.get('source_id'),240)
    quote=clip(row.get('excerpt'),700)
    speaker=clip(row.get('speaker'),120)
    cue=clip(row.get('offset'),12)
    at=moment(row.get('observed_at'))
    link=source(row.get('source_url'))
    if (row.get('verified') is not True or not EMAIL.fullmatch(assignee) or not ident
            or not title or not quote or not speaker or not link or not at or at>now
            or not DATE_CUE.fullmatch(cue)):
        return None
    existing=clip(row.get('task_id'),150)
    identity='one-on-one:'+hashlib.sha256(f'{ident}\n{assignee}'.encode()).hexdigest()[:20]
    if existing and not TASK_ID.fullmatch(existing):
        return None
    deal=source(row.get('deal_url'),('hubspot.com',))
    lane='customer' if row.get('work_scope')=='customer' and deal and CRM_DEAL.search(deal) else 'internal'
    return {'id':existing or identity,'key':identity,'title':title,'assignee_email':assignee,
            'owner_name':clip(row.get('owner_name'),120) or speaker,'speaker':speaker,'offset':cue,
            'url':link,'quote':quote,'at':at.isoformat(),'deal':deal if lane=='customer' else None,
            'lane':lane,'existing':bool(existing),'context':clip(row.get('context'),700)}


def display(values, progress=None, *, observer=None, preview=False, at=None):
    now=at or datetime.now(timezone.utc)
    items=[]
    for raw in rows(values):
        row=accepted(raw,now)
        if not row or (preview and raw.get('visibility')!='shared'):
            continue
        saved=(obj(obj(progress).get('tasks')).get(row['id'],{})
               if observer and row['assignee_email']==observer else {})
        saved=obj(saved)
        proof=obj(raw.get('completion'))
        link=source(proof.get('source_url'))
        state='Open' if observer==row['assignee_email'] else 'Owner status unavailable'
        if proof.get('verified') is True and link:
            state='Done'
        if saved.get('done') is True:
            state='Done'
        elif state!='Done' and saved.get('archived') is True:
            state='Archived'
        label_time=moment(proof.get('at')) if state=='Done' else None
        items.append({'id':row['id'],'text':row['title'],'owner':row['owner_name'],
                      'status':state,'source_url':row['url'],'completion_url':link if state=='Done' else None,
                      'checked_at':label_time.isoformat() if label_time else None})
    return items


def import_rows(packet, identity, catalog, *, at=None):
    """Accepted commitments apply only to the verified workspace owner."""
    now=at or datetime.now(timezone.utc)
    owner=clip(identity.get('email'),180).casefold()
    if identity.get('verified') is not True or packet.get('owner_email')!=owner or not EMAIL.fullmatch(owner):
        raise ValueError('Use the verified assignee’s own local Workbench.')
    incoming=rows(packet.get('commitments'))
    if packet.get('verified') is not True or not incoming:
        raise ValueError('Provide a verified 1:1 commitment receipt.')
    output={}
    for raw in incoming:
        row=accepted(raw,now)
        if not row or row['assignee_email']!=owner:
            raise ValueError('Each task must be supported and addressed to this Workbench owner.')
        if row['existing']:
            if row['id'] not in catalog:
                raise ValueError('An existing task reference did not match this workspace.')
            continue
        if row['id'] in catalog:
            continue
        summary={'id':row['id'],'task_id':row['id'],'title':row['title'],'label':row['title'],
                 'owner':row['owner_name'],'owner_email':owner,'status':'open','type':'one_on_one_commitment',
                 'lane':row['lane'],'work_scope':row['lane'],'action':row['title'],
                 'short_action':row['title'],'why':row['context'] or 'Accepted during the 1:1.',
                 'source_url':row['url'],'source_at':row['at'],'source_excerpt':row['quote'],
                 'source_author':row['speaker'],'source_timestamp':row['offset'],'link':row['url'],
                 'done_when':'The agreed outcome is complete or the commitment is explicitly released.',
                 'priority':3}
        if row['deal']:
            summary['deal_url']=row['deal']
            summary['deal_id']=CRM_DEAL.search(row['deal'])[0].rsplit('/',1)[1]
        member=clip(raw.get('member'),120)
        if TASK_ID.fullmatch(member):
            summary['coaching_member']=member
        output[row['id']]=summary
    return list(output.values())
