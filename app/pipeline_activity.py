"""Permission-scoped CRM activity for the shared Pipeline renderer."""
from datetime import datetime, timezone
import re
from time import monotonic
from urllib.parse import urlencode, urlsplit

from manager_continuity import moment
from profile_visuals import logos
from manager_policy import crm_matches, source_enabled, team_access
from manager_sources import crm_filter, native, signed_in
from usage_reporting import edit_lock, read, save

FILE = 'pipeline-crm-activity.json'
OWNER = 'solutions_engineer_owner'
STATUS = 'solutions_engineer_status_53'
STATUSES = {'Active', 'Tracking'}
ADDRESS = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
DOMAIN = re.compile(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+')


def authorize(profile, pilot, member):
    identity = profile.get('identity') or {}
    crm = profile.get('hubspot') or {}
    email = str(identity.get('email') or '').casefold()
    portal, owner = str(crm.get('portal_id')), str(crm.get('owner_id'))
    if identity.get('verified') is not True or '@' not in email or not portal.isdigit() or not owner.isdigit():
        return None
    target = owner
    if member:
        scope = pilot.scope()
        if not scope or 'crm' not in team_access(profile, scope).get('allowed', []):
            return None
        reports = [row for row in scope['members'] if row['id'] == member]
        if len(reports) != 1 or not str(reports[0].get('hubspot_owner_id','')).isdigit():
            return None
        target = str(reports[0]['hubspot_owner_id'])
    elif not source_enabled(profile, 'crm', recurring=False):
        return None
    assigned, status = crm.get('se_owner_property') or OWNER, crm.get('se_status_property') or STATUS
    if any(not isinstance(key,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,99}',key) for key in (assigned,status)):
        return None
    return email,portal,owner,target,assigned,status,member,not member and source_enabled(profile,'email',recurring=False)


def cache_key(access, deal):
    email,portal,_,target,_,_,member,_ = access
    return f'{email}:{portal}:{target}:{member}:{deal}'


def enrich(pipeline,folder,access,member=''):
    if not access or not isinstance(pipeline,dict):
        return pipeline
    items = read(folder/FILE,{})
    portal=access[1]
    def project(deal):
        if deal.get('url') != f'https://app.hubspot.com/contacts/{portal}/record/0-3/{deal["id"]}':
            return deal
        deal = {**deal,**logos(folder,access,deal)}
        cached = items.get(cache_key(access,deal['id']))
        if not cached:
            return deal
        return {**deal,**{name:cached[name] for name in ('timeline_emails','call_timeline') if name in cached}}
    return {**pipeline,'email_access':member,'deals':[project(deal) for deal in pipeline.get('deals',[])]}


def domain(value):
    try:
        host = (urlsplit(value if '://' in value else '//'+value).hostname or '').removeprefix('www.')
    except (TypeError, ValueError):
        return ''
    return host if DOMAIN.fullmatch(host) else ''


def subject(value):
    return ' '.join(re.sub(r'^(?:(?:re|fw|fwd)\s*:\s*)+', '', str(value or ''), flags=re.I).casefold().split())


def addresses(*values):
    return set(ADDRESS.findall(' '.join(map(str, values)).casefold()))


def on_domain(values, host):
    return any(address.endswith('@'+host) or address.split('@')[-1].endswith('.'+host) for address in values)


def reconcile(crm, gmail, *, through, company_domain, company_name='', linked_messages=(), distinct_deal=False, staff_domain='hubspot.com'):
    """Project only IDs, timestamps, sender direction, and provider after matching."""
    crm_emails = []
    for row in crm:
        p = row.get('properties') or {}
        at = moment(p.get('hs_timestamp'))
        kind = p.get('hs_email_direction')
        direction = 'inbound' if kind == 'INCOMING_EMAIL' else 'outbound' if kind == 'EMAIL' else None
        if not (str(row.get('id', '')).isdigit() and at and at <= through and direction
                and (direction == 'inbound' or p.get('hs_email_status') in ('SENT', None, ''))):
            continue
        senders = addresses(p.get('hs_email_from_email'))
        recipients = addresses(p.get('hs_email_to_email'), p.get('hs_email_cc_email'))
        customer = on_domain(senders if direction == 'inbound' else recipients, company_domain) if company_domain else False
        crm_emails.append(({'id': str(row['id']), 'at': at.isoformat(), 'direction': direction,
                            'provider': 'hubspot', 'customer': customer}, at, subject(p.get('hs_email_subject')), senders, recipients))

    crm_subjects = {title for _, _, title, senders, recipients in crm_emails
                    if title and company_domain and on_domain(senders | recipients, company_domain)}
    linked = set(linked_messages)
    company_tokens = ' '.join(re.findall(r'\w+', company_name.casefold()))
    gmail_matches, allowed_threads = [], set()
    for row in gmail:
        ident, thread_id = str(row.get('id') or ''), row.get('thread_id')
        at, title = moment(row.get('email_ts')), subject(row.get('subject') or row.get('display_title'))
        senders, recipients = addresses(row.get('from_')), addresses(row.get('to'), row.get('cc'))
        if not (company_domain and re.fullmatch(r'[0-9a-f]{8,32}', ident) and at and at <= through):
            continue
        if on_domain(senders, company_domain) and on_domain(recipients, staff_domain):
            direction = 'inbound'
        elif on_domain(senders, staff_domain) and on_domain(recipients, company_domain):
            direction = 'outbound'
        else:
            continue
        if re.match(r'^(?:updated |canceled |cancelled )?invitation:', title):
            continue
        key = thread_id or ident
        if (ident in linked or key in linked or title in crm_subjects or
                (distinct_deal and company_tokens and f' {company_tokens} ' in ' '+' '.join(re.findall(r'\w+', title))+' ')):
            allowed_threads.add(key)
        gmail_matches.append((key, {'id': ident, 'at': at.isoformat(), 'direction': direction,
                                     'provider': 'gmail', 'customer': True}, at, title, senders, recipients))

    crm_by_subject = {}
    for entry in crm_emails:
        crm_by_subject.setdefault(entry[2], []).append(entry)
    added, matched = [], set()
    for key, record, at, title, senders, recipients in gmail_matches:
        if key not in allowed_threads:
            continue
        candidates = [entry for entry in crm_by_subject.get(title, ()) if title
                      and entry[0]['direction'] == record['direction'] and senders & entry[3]
                      and recipients & entry[4] and abs((at-entry[1]).total_seconds()) <= 60]
        if len(candidates) == 1 and candidates[0][0]['id'] not in matched:
            hit = candidates[0][0]
            hit['gmail_id'] = record['id']
            hit['customer'] = True
            matched.add(hit['id'])
        else:
            added.append(record)
    return sorted([entry[0] for entry in crm_emails]+added, key=lambda row: row['at'])


def gmail_search(call,host,clock):
    query=(f'{{from:{host} to:{host} cc:{host}}} -in:spam -in:trash -in:drafts '
           f'before:{int(clock.timestamp())+1}')
    seen, result, token=set(),{},None
    for _ in range(24):
        page=call('gmail.search_emails',{'query':query,'max_results':75,
                   **({'next_page_token':token} if token else {})})
        if not isinstance(page.get('emails'),list):
            break
        for row in page['emails']:
            if row.get('id'):result[row['id']]=row
        token=page.get('next_page_token')
        if not token:return list(result.values())
        if token in seen:break
        seen.add(token)
    raise ValueError('Gmail email pages did not reconcile.')


def associated(ident):
    return [{'objectType':'DEAL','objectIds':[ident],'objectIdValues':[],'operator':'EQUAL'}]


def activities(call,deals,kind,properties,clock):
    result=[]
    total=None
    for _ in range(24):
        data=call('hubspot.search_crm_objects',{
            'objectType':kind,'limit':75,'offset':len(result) or None,'query':None,'properties':properties,
            'sorts':[{'propertyName':'hs_timestamp','direction':'DESCENDING'}],
            'filterGroups':[{'associatedWith':associated(deals),'filters':[
                crm_filter('hs_timestamp','LTE',str(int(clock.timestamp()*1000)))]}],
        })
        page, count = data.get('results'),data.get('total')
        if not isinstance(page,list) or type(count) is not int or total not in (None,count):
            break
        total=count
        result.extend(page)
        if len(result)==total==len({row.get('id') for row in result}):
            return result
        if not page or len(result)>=total:
            break
    raise ValueError(f'HubSpot {kind.lower()} history could not be fully checked.')


def email_rows(rows, url, clock):
    output=[]
    for row in rows:
        p=row.get('properties') or {}
        stamp=moment(p.get('hs_timestamp'))
        ident=str(row.get('id') or '')
        kind=p.get('hs_email_direction')
        if not (ident.isdigit() and stamp and stamp<=clock):
            continue
        if kind=='INCOMING_EMAIL':
            direction='inbound'
        elif kind=='EMAIL' and p.get('hs_email_status') in ('SENT','',None):
            direction='outbound'
        else:
            continue
        output.append({'id':ident,'at':stamp.isoformat(),'direction':direction,'provider':'hubspot',
                       'customer':False,'url':f'{url}?engagement={ident}&type=EMAIL'})
    return output


def call_rows(rows,url,owner,clock):
    output=[]
    for row in rows:
        p=row.get('properties') or {}
        stamp=moment(p.get('hs_timestamp'))
        ident=str(row.get('id') or '')
        if not (ident.isdigit() and stamp and stamp<=clock and str(p.get('hubspot_owner_id'))==owner
                and p.get('hs_call_status')=='COMPLETED'):
            continue
        label=re.sub(r'[_-]+',' ',str(p.get('hs_activity_type') or '')).strip()
        kind=label.casefold()
        group='partner' if 'partner' in kind else 'internal' if kind.startswith('internal') else 'external' if kind.startswith(('external','discovery','solution considerations','business considerations')) else 'unclassified'
        output.append({'id':ident,'at':stamp.isoformat(),'group':group,'label':label[:100],
                       'provider':'HubSpot','url':f'{url}?engagement={ident}&type=CALL'})
    return output


def refresh(root,folder,access,ident,guard,pipeline):
    email,portal,owner,target,assigned,status,member,use_gmail=access
    url=f'https://app.hubspot.com/contacts/{portal}/record/0-3/{ident}'
    clock=datetime.now(timezone.utc)
    with edit_lock(folder,f'.pipeline-activity-{target}-{ident}.lock'):
        with signed_in(root) as (client,thread):
            deadline=monotonic()+60
            def call(tool,args):
                return native(client,thread,tool,args,deadline)
            if not crm_matches(call('hubspot.get_user_details',{'include':['USER_INFORMATION']}),email,portal,owner):
                raise ValueError('Work HubSpot identity could not be verified.')
            found=call('hubspot.get_crm_objects',{'objectType':'DEAL','objectIds':[int(ident)],
                        'properties':[assigned,status,'hs_is_closed']}).get('objects') or []
            p=found[0].get('properties') or {} if len(found)==1 and str(found[0].get('id'))==ident else {}
            if str(p.get(assigned))!=target or p.get(status) not in STATUSES or str(p.get('hs_is_closed')).lower()!='false':
                raise ValueError('The live deal is no longer on this assigned Pipeline.')
            fields=['hs_timestamp','hs_email_direction','hs_email_status']
            if use_gmail:
                fields+=['hs_email_subject','hs_email_from_email','hs_email_to_email','hs_email_cc_email']
            records=activities(call,ident,'EMAIL',fields,clock)
            emails=email_rows(records,url,clock)
            gmail_checked=False
            if use_gmail:
                deal=next(row for row in pipeline['deals'] if row['id']==ident)
                host=domain(deal.get('company_website') or '')
                company=deal.get('company_name') or ''
                if not host:
                    companies=call('hubspot.search_crm_objects',{'objectType':'COMPANY','query':None,'offset':None,
                                   'limit':2,'sorts':[],'properties':['domain','name'],
                                   'filterGroups':[{'associatedWith':associated(ident),'filters':[]}]})
                    rows=companies.get('results') or []
                    if companies.get('total')==1 and len(rows)==1:
                        properties=rows[0].get('properties') or {}
                        host=domain(properties.get('domain') or '')
                        company=properties.get('name') or company
                try:
                    # A manager never enters this lane, even when their own Gmail is connected.
                    gmail_user=call('gmail.get_profile',{})
                    if host and str(gmail_user.get('email') or '').casefold()==email:
                        gmail=gmail_search(call,host,clock)
                        distinct=sum(domain(row.get('company_website') or '')==host for row in pipeline['deals'])==1
                        emails=reconcile(records,gmail,through=clock,company_domain=host,company_name=company,
                                         distinct_deal=distinct,staff_domain=email.split('@')[-1])
                        for entry in emails:
                            key=entry['id']
                            entry['url']=(f'https://mail.google.com/mail/u/?{urlencode({"authuser":email})}#all/{key}'
                                          if entry['provider']=='gmail' else f'{url}?engagement={key}&type=EMAIL')
                        gmail_checked=True
                except ValueError:
                    pass
            output={'observed_at':clock.isoformat(),'timeline_emails':emails}
            try:
                calls=activities(call,ident,'CALL',['hs_timestamp','hubspot_owner_id','hs_call_status','hs_activity_type'],clock)
                output['call_timeline']=call_rows(calls,url,target,clock)
            except ValueError:
                pass
            if not guard():
                raise ValueError('Team or source access changed during the refresh.')
        with edit_lock(folder,'.pipeline-crm-activity.lock',wait=True):
            records=read(folder/FILE,{})
            key=cache_key(access,ident)
            if use_gmail and not gmail_checked:
                emails.extend(row for row in records.get(key,{}).get('timeline_emails',[]) if row.get('provider')=='gmail')
            records[key]={**records.get(key,{}),**output}
            save(folder/FILE,records)
        message=f'Refreshed · {len(emails)} emails' if gmail_checked else f'HubSpot checked · {len(emails)} emails'
        if use_gmail and not gmail_checked:message+=' · Gmail unavailable'
        return {**output,'state':'verified','message':message}
