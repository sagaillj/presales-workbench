"""Private, durable out-of-office plans with provider-specific readback and retry."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import re
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from ooo_browser_handoff import browser_options, browser_prompt
from usage_reporting import edit_lock, read, save

FILE = 'out-of-office.json'
LOCK = '.out-of-office.lock'
TARGETS = ('primary', 'shared', 'slack', 'gmail')
CALENDARS = ('primary', 'shared')
CALENDAR_TYPES = ('Vacation', 'Sabbatical', 'Out of office')
ERRORS = {'blocked', 'failed', 'needs_attention'}
BROWSER_ACTIVE = {'queued','running'}
BROWSER_LEASE = timedelta(minutes=8)
LABELS = {'primary': 'primary work calendar', 'shared': 'shared vacation calendar',
          'slack': 'Slack status', 'gmail': 'Gmail vacation responder'}
UNAVAILABLE = {'primary': 'Calendar access is read-only here. The private hold has not been created.',
               'shared': 'Calendar access is read-only here. The shared entry has not been created.',
               'slack': 'Slack status updates are unavailable in this Workbench connection.',
               'gmail': 'The Gmail connection cannot change vacation responder settings.'}


class ProviderBlocked(Exception):
    """An expected capability, permission, or safe verification blocker."""


def clock(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('Expected a time zone on the saved timestamp.')
    return stamp.astimezone(timezone.utc)


def current(observed):
    return (observed if observed is not None else datetime.now(timezone.utc)).astimezone(timezone.utc)


def digest(*values):
    return sha256('\0'.join(values).encode()).hexdigest()


def text(value, maximum, field, *, required=False):
    if not isinstance(value,str) or len(value)>maximum or '\x00' in value:
        raise ValueError(f'Enter a valid {field} ({maximum} characters or fewer).')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Enter a {field}.')
    return value


def day(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
        raise ValueError('Choose a valid start and end date.')
    return date.fromisoformat(value)


def instant(day_value, clock_value, zone):
    wall = datetime.combine(day_value,clock_value)
    valid = set()
    for fold in (0,1):
        candidate = wall.replace(tzinfo=zone,fold=fold).astimezone(timezone.utc)
        if candidate.astimezone(zone).replace(tzinfo=None)==wall:
            valid.add(candidate)
    if len(valid)!=1:
        raise ValueError('One of those times overlaps a daylight saving change. Pick a different time.')
    return valid.pop()


def wall_time(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d\d:\d\d',value):
        raise ValueError('Choose both a start and an end time.')
    return time.fromisoformat(value)


def milliseconds(stamp):
    return str(int(stamp.timestamp()*1000))


def availability(adapter):
    caps = adapter.capabilities() if adapter is not None else {}
    result = {}
    for target in TARGETS:
        details = caps.get(target,False)
        if isinstance(details,dict):
            available = details.get('available') is True
            message = details.get('detail')
        else:
            available = details is True
            message = None
        result[target] = {'available':available,'detail':message or ('Connected' if available else UNAVAILABLE[target])}
    return result


def link(url):
    if not isinstance(url,str):
        return None
    try:
        parsed = urlsplit(url)
        calendar = parsed.hostname=='calendar.google.com' or (
            parsed.hostname=='www.google.com' and parsed.path=='/calendar/event')
        if parsed.scheme=='https' and calendar and not (parsed.username or parsed.password):
            return url
    except ValueError:
        pass
    return None


def event_fields(event, zone, *, normalize_ooo=False):
    def endpoint(key):
        item = event.get(key)
        if isinstance(item,dict):
            return item.get('date'),item.get('dateTime')
        value = event.get(key+'_date')
        if not value and isinstance(item,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',item):
            value = item
        return value,item
    start_date,start_time = endpoint('start')
    end_date,end_time = endpoint('end')
    if start_date and end_date:
        s,e = day(start_date),day(end_date)
        return True,instant(s,time.min,zone),instant(e,time.min,zone)
    start,end = clock(start_time),clock(end_time)
    event_type = event.get('eventType') or event.get('event_type')
    midnight_ooo = (normalize_ooo and event_type=='outOfOffice'
                    and start.astimezone(zone).time()==end.astimezone(zone).time()==time.min)
    return midnight_ooo,start,end


def calendar_ref(target, plan, event):
    return {'calendar_id':plan['calendar_ids'][target], 'event_id':event['id'], 'etag':event.get('etag'),
            'title':event.get('summary') or event.get('display_title'), 'event_type':event.get('eventType') or event.get('event_type') or 'default',
            'link':link(event.get('htmlLink') or event.get('display_url') or event.get('url'))}


def title_of(event):
    return (event.get('summary') or event.get('display_title') or '').strip()


def cal_ids(config):
    return {'primary':'primary','shared':config.get('shared_calendar_id')}


def shared_title(config, title):
    return '/'.join((title,config['name'],config['segment'],config['team']))


def step(status, detail, **fields):
    return {'status':status,'detail':detail,**fields}


def initial_steps(plan):
    queue_details = {'primary':'Private hold queued.','shared':'Shared calendar entry queued.',
                     'slack':'Slack status queued.','gmail':'Vacation responder queued.'}
    return {target:step('pending',detail) if plan['destinations'][target] else step('skipped','Destination is off.')
            for target,detail in queue_details.items()}


def plan_from(config, body, at, *, replay=False):
    zone = ZoneInfo(config['timezone'])
    first,last = day(body.get('start_date')),day(body.get('end_date'))
    if not replay and first<at.astimezone(zone).date():
        raise ValueError('Choose a start date today or later.')
    if last<first:
        raise ValueError('End date must be on or after the start date.')
    all_day = body.get('all_day')
    if type(all_day) is not bool:
        raise ValueError('Choose an all-day or timed window.')
    start_wall = time.min if all_day else wall_time(body.get('start_time'))
    end_wall = time.min if all_day else wall_time(body.get('end_time'))
    start = instant(first,start_wall,zone)
    end = instant(last+timedelta(days=1) if all_day else last,end_wall,zone)
    if start>=end or (end<=at and not replay):
        raise ValueError('Choose a window with a future end, after its start.')
    destinations = {'primary':body.get('calendar_primary',True),'shared':body.get('calendar_shared',True),
                    'slack':body.get('slack_enabled',True),'gmail':body.get('gmail_enabled',False)}
    if any(type(enabled) is not bool for enabled in destinations.values()):
        raise ValueError('Choose which destinations to update.')
    if not any(destinations.values()):
        raise ValueError('Choose at least one destination.')
    if destinations['shared'] and not config.get('shared_calendar_id'):
        raise ValueError('The destination vacation calendar has not been verified.')
    special = body.get('special') or 'Vacation'
    if special is True:
        special = 'Sabbatical'
    if special not in CALENDAR_TYPES:
        raise ValueError('Choose a supported calendar entry type.')
    default_title = 'Sabbatical' if special=='Sabbatical' else 'Out of office'
    legacy_title = 'special' in body or 'title' not in body
    title_value = (body.get('title') or default_title) if legacy_title else body['title']
    title = text(title_value,120,'event title',required=True)
    if any(char in title for char in '/\n\r'):
        raise ValueError('The title cannot contain slashes or line breaks.')
    contact = text(body.get('contact') or config['manager'],120,'backup contact')
    slack_text = text(body.get('slack_text',''),100,'Slack status',required=destinations['slack'])
    gmail = destinations['gmail']
    gmail_subject = text(body.get('gmail_subject',''),200,'Gmail subject',required=gmail)
    gmail_message = text(body.get('gmail_message',''),3000,'Gmail message',required=gmail)
    audience = body.get('gmail_audience','internal')
    if audience=='organization':
        audience='internal'
    if audience not in ('internal','contacts','everyone'):
        raise ValueError('Choose a Gmail audience.')
    last_mail = (end-timedelta(microseconds=1)).astimezone(zone).date()
    shared_type = title
    if legacy_title and title=='Out of office':
        shared_type = 'Sabbatical' if special=='Sabbatical' else 'PTO'
    return {'timezone':zone.key,'title':title,'special':special,'start_date':first.isoformat(),'end_date':last.isoformat(),
            'start_time':None if all_day else start_wall.isoformat(timespec='minutes'),
            'end_time':None if all_day else end_wall.isoformat(timespec='minutes'),
            'all_day':all_day,'starts_at':start.isoformat(),'ends_at':end.isoformat(),'contact':contact,
            'slack_text':slack_text,'gmail_enabled':gmail,'gmail_subject':gmail_subject,'gmail_message':gmail_message,
            'gmail_audience':audience,'gmail_dates':{'first_day':first.isoformat(),'last_day':last_mail.isoformat()} if gmail else None,
            'calendar_ids':cal_ids(config),'calendar_titles':{'primary':title,'shared':shared_title(config,shared_type)},
            'destinations':destinations}


def google_event(entry, target):
    zone = ZoneInfo(entry['timezone'])
    start,end = clock(entry['starts_at']).astimezone(zone),clock(entry['ends_at']).astimezone(zone)
    def value(at):
        # Google requires a timed outOfOffice event. Represent an all-day
        # selection as local midnight to local midnight on the primary calendar.
        return {'date':at.date().isoformat()} if entry['all_day'] and target=='shared' else {'dateTime':at.isoformat(),'timeZone':zone.key}
    prior = entry.get('calendar_before_edit',{}).get(target)
    event = {'id':prior['ref']['event_id'] if prior else digest('workbench-ooo',entry['id'],target), 'summary':entry['calendar_titles'][target],
             'start':value(start), 'end':value(end), 'transparency':'opaque' if target=='primary' else 'transparent'}
    if target=='primary':
        event.update(eventType='outOfOffice',visibility='private',outOfOfficeProperties={
            'autoDeclineMode':'declineAllConflictingInvitations'})
    return event


def gmail_settings(entry):
    return {'enableAutoReply':True,'responseSubject':entry['gmail_subject'],'responseBodyPlainText':entry['gmail_message'],
            'restrictToDomain':entry['gmail_audience']=='internal','restrictToContacts':entry['gmail_audience']=='contacts',
            'startTime':milliseconds(clock(entry['starts_at'])),'endTime':milliseconds(clock(entry['ends_at']))}


def slack_settings(entry):
    return {'status_text':entry['slack_text'],'status_emoji':':palm_tree:',
            'status_expiration':int(clock(entry['ends_at']).timestamp())}


def verified_google(entry, target, event, expected, *, version=False):
    if not isinstance(event,dict) or event.get('status')=='cancelled' or event.get('id')!=expected.get('event_id',expected.get('id')):
        return False
    if title_of(event)!=expected.get('title',expected.get('summary')):
        return False
    try:
        same = event_fields(event,ZoneInfo(entry['timezone']),normalize_ooo=entry['all_day'] and target=='primary') == (
            entry['all_day'],clock(entry['starts_at']),clock(entry['ends_at']))
    except (ValueError,TypeError,AttributeError):
        return False
    if not same:
        return False
    event_type = event.get('eventType') or event.get('event_type') or 'default'
    if event_type!=(expected.get('event_type') if version else expected.get('eventType','default')):
        return False
    if version:
        return bool(expected.get('etag') and expected['etag']==event.get('etag'))
    if not event.get('etag'):
        return False
    if target=='primary':
        properties = event.get('outOfOfficeProperties') or event.get('out_of_office_properties') or {}
        mode = properties.get('autoDeclineMode') or properties.get('auto_decline_mode')
        if (event.get('visibility')!='private' or event.get('transparency')!='opaque'
                or mode!='declineAllConflictingInvitations'):
            return False
    return True


def field_matches(actual, intended):
    return isinstance(actual,dict) and all(actual.get(key)==value for key,value in intended.items())


def gmail_matches(actual, intended):
    if not isinstance(actual,dict):
        return False
    normalized = {**actual}
    for key in ('startTime','endTime'):
        if isinstance(normalized.get(key),int):
            normalized[key] = str(normalized[key])
    for key in ('restrictToDomain','restrictToContacts'):
        normalized.setdefault(key,False)
    return field_matches(normalized,intended)


def can_delete(entry, caps):
    if (entry.get('browser_job') or entry.get('browser_verified') or entry.get('calendar_before_edit')
            or entry.get('slack_before_edit') or entry.get('gmail_before_edit')):
        return False
    if entry.get('deleted') or entry.get('deleting'):
        return False
    if entry['source']=='imported':
        return (bool(entry.get('refs')) and all(ref.get('etag') and caps[target]['available']
                    for target,ref in entry['refs'].items()))
    return True


def locked_destinations(entry):
    return [target for target in TARGETS if target in entry.get('refs',{}) or target in entry.get('ownership',{})
            or target in entry.get('browser_verified',{}) or target in entry.get('calendar_before_edit',{})
            or entry['steps'][target]['status'] in {'saved','active','imported'}]


def can_edit(entry, at):
    if (entry.get('deleted') or entry.get('deleting') or clock(entry['ends_at'])<=at
            or entry.get('browser_job',{}).get('state') in BROWSER_ACTIVE):
        return False
    if entry.get('calendar_before_edit') or entry.get('slack_before_edit') or entry.get('gmail_before_edit'):
        return False
    if any(entry.get('attempted',{}).get(target) for target in TARGETS
           if entry['steps'][target]['status'] in ERRORS):
        return False
    if entry.get('browser_job',{}).get('state')=='finished' and any(
        entry['steps'][target]['status'] in ERRORS for target in entry['browser_job']['targets']
    ):
        return False
    if entry.get('refs',{}).get('primary',{}).get('event_type') not in {None,'outOfOffice'}:
        return False
    return all(entry.get('refs',{}).get(target,{}).get('etag')
               for target in locked_destinations(entry) if target in CALENDARS)


def public(data, config, caps, at):
    entries = []
    for entry in data['entries'].values():
        if entry.get('deleted'):
            continue
        row = {key:value for key,value in entry.items() if key not in {
            'refs','ownership','calendar_ids','idempotency_key','fingerprint','attempted','browser_job','browser_verified',
            'calendar_before_edit','slack_before_edit','gmail_before_edit','edit_key'}}
        row['is_past'] = clock(entry['ends_at'])<=at
        row['steps'] = dict(entry['steps'])
        if entry['steps']['gmail']['status']=='saved' and not entry.get('deleting'):
            gmail_link = entry['steps']['gmail'].get('link')
            if at<clock(entry['starts_at']):
                row['steps']['gmail'] = step('scheduled','Dates and audience verified in Gmail.',link=gmail_link)
            elif row['is_past']:
                row['steps']['gmail'] = step('ended','The verified Gmail responder window ended.')
            else:
                row['steps']['gmail'] = step('active','The verified Gmail responder window is in effect.',link=gmail_link)
        row['can_delete'] = can_delete(entry,caps)
        row['can_edit'] = can_edit(entry,at)
        row['edit_locked_destinations'] = locked_destinations(entry)
        row['can_retry'] = entry['source']=='workbench' and any(item['status'] in ERRORS for item in entry['steps'].values()) or bool(entry.get('deleting'))
        row['browser_targets'],row['browser_note'] = browser_options(entry,caps,is_past=row['is_past'])
        job = entry.get('browser_job',{})
        if job.get('state') in BROWSER_ACTIVE:
            row['browser_state'] = job['state']
            row['can_retry'] = False
            row['browser_targets'] = []
            for target in job['targets']:
                detail = ('Waiting for Codex Computer Use.' if job['state']=='queued'
                          else 'Codex is checking and updating this destination in the browser.')
                row['steps'][target] = step('browser_'+job['state'],detail)
        elif job:
            row['browser_note'] = ('To change or remove a browser update, check it in Google Calendar or Gmail.'
                                   if entry.get('browser_verified') else
                                   'Check the provider before removing this plan. The browser result is unconfirmed.')
        row['delete_hold_names'] = [entry['refs'].get(target,{}).get('title') or entry['calendar_titles'][target]
                                    for target in CALENDARS if entry['steps'][target]['status']!='removed'
                                    and (target in entry['refs'] or entry['attempted'].get(target))]
        entries.append(row)
    entries.sort(key=lambda row:clock(row['starts_at']))
    return {**{name:config[name] for name in ('timezone','manager','shared_calendar','name','segment','team')},
            'manager_slack_id':config.get('manager_slack_id'),
            'shared_calendar_configured':bool(config.get('shared_calendar_id')),
            'today':at.astimezone(ZoneInfo(config['timezone'])).date().isoformat(),
            'entries':entries,'integrations':caps}


def load(folder):
    return read(Path(folder)/FILE,{'entries':{}})


def state(folder, config, adapter=None, *, observed=None):
    return public(load(folder),config,availability(adapter),current(observed))


def browser_handoff(folder, config, body, adapter=None, *, observed=None):
    folder,at = Path(folder),current(observed)
    with edit_lock(folder,LOCK,wait=True):
        ident = body.get('id')
        entry = load(folder)['entries'].get(ident) if isinstance(ident,str) else None
        if not entry or type(body.get('revision')) is not int or entry['revision']!=body['revision']:
            raise ValueError('This entry changed. Reload the details and try again.')
        if entry.get('browser_job',{}).get('state') in BROWSER_ACTIVE:
            raise ValueError('Wait for the current browser update to finish.')
        targets,note = browser_options(entry,availability(adapter),is_past=clock(entry['ends_at'])<=at)
        if not targets:
            raise ValueError(note or 'There are no destinations to finish in the browser.')
        return {'id':ident,'revision':entry['revision'],'targets':targets,'prompt':browser_prompt(entry,config,targets)}


def settle(entry, target, caps, adapter, persist, at):
    before = entry['steps'][target]['status']
    if before in {'skipped','saved','imported','removed','ended'}:
        return
    if not caps[target]['available']:
        entry['steps'][target] = step('blocked',caps[target]['detail'])
        return
    if target=='slack' and at<clock(entry['starts_at']) and not entry.get('slack_before_edit'):
        entry['steps'][target] = step('scheduled','Slack status activates at the start while Workbench is running.')
        return
    try:
        if target in CALENDARS:
            write_calendar(entry,target,adapter,persist,at)
        elif target=='slack':
            write_slack(entry,adapter,persist,at)
        else:
            write_gmail(entry,adapter,persist)
    except ProviderBlocked as exc:
        entry['steps'][target] = step('needs_attention',str(exc))
    except Exception:
        entry['steps'][target] = step('failed',f'Could not verify {LABELS[target]}. Retry checks the provider before making changes.')


def write_calendar(entry,target,adapter,persist,at=None):
    request = google_event(entry,target)
    calendar_id = entry['calendar_ids'][target]
    event = adapter.read_calendar(calendar_id,request['id'])
    prior = entry.get('calendar_before_edit',{}).get(target)
    if prior and not verified_google(entry,target,event,request):
        if not verified_google(prior,target,event,prior['ref'],version=True):
            raise ProviderBlocked(f'The existing {LABELS[target]} event changed. Review it in Google Calendar.')
        if not callable(getattr(adapter,'update_calendar',None)):
            raise ProviderBlocked(f'The {LABELS[target]} connection cannot update the existing event.')
        persist()
        adapter.update_calendar(calendar_id,request,prior['ref']['etag'])
        event = adapter.read_calendar(calendar_id,request['id'])
    elif not event:
        entry['attempted'][target] = True
        persist()  # Record exactly what will be attempted before calling the provider.
        adapter.create_calendar(calendar_id,request)
        event = adapter.read_calendar(calendar_id,request['id'])
    if not verified_google(entry,target,event,request):
        raise ProviderBlocked(f'The {LABELS[target]} record did not match the requested settings.')
    ref = calendar_ref(target,entry,event)
    entry['refs'][target] = ref
    entry.get('calendar_before_edit',{}).pop(target,None)
    entry['steps'][target] = step('saved','Saved and verified in Google Calendar.',link=ref['link'])
    if target=='primary':
        entry['primary_verified_at'] = current(at).isoformat()


def write_slack(entry,adapter,persist,at):
    payload = slack_settings(entry)
    if at>=clock(entry['ends_at']):
        # Slack also applies the stored expiration natively. Clear only an exact
        # currently matching, Workbench-owned status if the provider still returns it.
        if 'slack' in entry['ownership'] or entry['attempted'].get('slack'):
            clear_slack(entry,adapter)
        entry['steps']['slack'] = step('ended','Slack status window ended.')
        return
    actual = adapter.read_slack()
    prior = entry.get('slack_before_edit')
    if prior:
        future = at<clock(entry['starts_at'])
        blank = {'status_text':'','status_emoji':'','status_expiration':0}
        safe = field_matches(actual,prior) or field_matches(actual,payload) or (
            field_matches(actual,blank) and (prior['status_expiration']<=int(at.timestamp()) or future))
        if not safe:
            raise ProviderBlocked('The prior Slack status or its expiration could not be matched. Check the current status before retrying.')
        intended = blank if future else payload
        if not field_matches(actual,intended):
            updated = adapter.set_slack(intended)
            if not field_matches(updated,intended) and not field_matches(adapter.read_slack(),intended):
                raise ProviderBlocked('Slack did not confirm the updated status.')
        entry.pop('slack_before_edit',None)
        if future:
            entry['ownership'].pop('slack',None)
            entry['attempted'].pop('slack',None)
            entry['steps']['slack'] = step('scheduled','Slack status activates at the start while Workbench is running.')
        else:
            entry['ownership']['slack'] = payload
            entry['attempted']['slack'] = True
            entry['steps']['slack'] = step('active','Updated status verified with Slack expiration.')
        return
    if field_matches(actual,payload):
        if entry['attempted'].get('slack'):
            entry['ownership']['slack'] = payload
        entry['steps']['slack'] = step('active','Status verified with Slack expiration.')
        return
    if entry['ownership'].get('slack'):
        entry['steps']['slack'] = step('ended','Your Slack status changed after Workbench set it.')
        return
    if entry['attempted'].get('slack'):
        raise ProviderBlocked('A Slack update was already attempted and its expiration could not be verified. Check the live status in Slack.')
    entry['attempted']['slack'] = True
    persist()
    updated = adapter.set_slack(payload)
    if not field_matches(updated,payload) and not field_matches(adapter.read_slack(),payload):
        raise ProviderBlocked('Slack accepted an update but returned a different status or expiration.')
    entry['ownership']['slack'] = payload
    entry['steps']['slack'] = step('active','Status verified with Slack expiration.')


def write_gmail(entry,adapter,persist):
    payload = gmail_settings(entry)
    actual = adapter.read_gmail()
    if gmail_matches(actual,payload):
        if entry['attempted'].get('gmail'):
            entry['ownership']['gmail'] = payload
        entry['steps']['gmail'] = step('saved','Vacation responder dates and audience verified in Gmail.')
        entry.pop('gmail_before_edit',None)
        return
    prior = entry.get('gmail_before_edit')
    replacing = bool(prior and gmail_matches(actual,prior['settings']))
    if not isinstance(actual,dict) or (actual.get('enableAutoReply') is not False and not replacing):
        raise ProviderBlocked('Gmail has another responder enabled, or its settings could not be verified.')
    entry['attempted']['gmail'] = True
    persist()
    adapter.set_gmail(payload)
    if not gmail_matches(adapter.read_gmail(),payload):
        raise ProviderBlocked('Gmail returned different dates, text or audience after the update.')
    entry['ownership']['gmail'] = payload
    entry.pop('gmail_before_edit',None)
    entry['steps']['gmail'] = step('saved','Vacation responder dates and audience verified in Gmail.')


def clear_slack(entry,adapter):
    intended = entry['ownership'].get('slack') or (slack_settings(entry) if entry['attempted'].get('slack') else None)
    if not intended:
        return
    actual = adapter.read_slack()
    if not isinstance(actual,dict) or not set(intended).issubset(actual):
        raise ProviderBlocked('Slack did not expose the exact status and expiration. No status was cleared.')
    if not field_matches(actual,intended):
        return
    if not entry['ownership'].get('slack'):
        raise ProviderBlocked('Workbench could not verify ownership of this Slack status. Clear it in Slack if needed.')
    blank = {'status_text':'','status_emoji':'','status_expiration':0}
    result = adapter.set_slack(blank)
    if not field_matches(result,blank) and not field_matches(adapter.read_slack(),blank):
        raise ProviderBlocked('Slack has not confirmed that the Workbench status was cleared.')


def delete_step(entry,target,caps,adapter,persist):
    status = entry['steps'][target]['status']
    if status=='removed':
        return
    if target in CALENDARS:
        ref = entry.get('refs',{}).get(target)
        if not ref and not entry['attempted'].get(target):
            entry['steps'][target] = step('removed','No calendar entry was created by Workbench.')
            return
        if not caps[target]['available']:
            entry['steps'][target] = step('blocked',caps[target]['detail'])
            return
        if not ref:
            request = google_event(entry,target)
            candidate = adapter.read_calendar(entry['calendar_ids'][target],request['id'])
            if not candidate:
                entry['steps'][target] = step('removed','No matching calendar entry remains.')
                return
            if not verified_google(entry,target,candidate,request):
                raise ProviderBlocked('The uncertain calendar write no longer matches the original request.')
            ref = calendar_ref(target,entry,candidate)
            entry['refs'][target] = ref
            persist()
        actual = adapter.read_calendar(ref['calendar_id'],ref['event_id'])
        if not actual or actual.get('status')=='cancelled':
            entry['steps'][target] = step('removed','Calendar entry is no longer present.')
            return
        if not verified_google(entry,target,actual,ref,version=True):
            raise ProviderBlocked('This calendar entry changed since verification. Review it in Google Calendar before removing it.')
        adapter.delete_calendar(ref['calendar_id'],ref['event_id'],ref['etag'])
        remaining = adapter.read_calendar(ref['calendar_id'],ref['event_id'])
        if remaining and remaining.get('status')!='cancelled':
            raise ProviderBlocked('Google Calendar still returns the entry after deletion.')
        entry['steps'][target] = step('removed','Calendar entry removed and verified.')
        return
    if entry['source']!='workbench' or not entry['attempted'].get(target):
        entry['steps'][target] = step('removed','Workbench schedule removed.')
        return
    if not caps[target]['available']:
        entry['steps'][target] = step('blocked',caps[target]['detail'])
        return
    if target=='slack':
        clear_slack(entry,adapter)
    else:
        intended = entry['ownership'].get('gmail') or gmail_settings(entry)
        current_settings = adapter.read_gmail()
        if not isinstance(current_settings,dict) or type(current_settings.get('enableAutoReply')) is not bool:
            raise ProviderBlocked('Gmail did not expose the current vacation responder settings.')
        if gmail_matches(current_settings,intended):
            adapter.set_gmail({'enableAutoReply':False})
            after = adapter.read_gmail()
            if not isinstance(after,dict) or after.get('enableAutoReply') is not False:
                raise ProviderBlocked('Gmail did not verify that the responder was disabled.')
    entry['steps'][target] = step('removed','Workbench update cleared. Later edits were preserved.')


def settle_delete(entry,caps,adapter,persist):
    for target in TARGETS:
        try:
            delete_step(entry,target,caps,adapter,persist)
        except ProviderBlocked as exc:
            entry['steps'][target] = step('needs_attention',str(exc),link=entry.get('refs',{}).get(target,{}).get('link'))
        except Exception:
            entry['steps'][target] = step('failed',f'Could not verify removal of {LABELS[target]}. Retry checks the provider first.')
        persist()
    entry['deleted'] = all(item['status']=='removed' for item in entry['steps'].values())


def edit_plan(entry,config,body,at):
    if not can_edit(entry,at):
        raise ValueError('Verify the unfinished destinations before editing this entry.')
    allow_existing_start = body.get('start_date')==entry['start_date']
    plan = plan_from(config,body,at,replay=allow_existing_start)
    if clock(plan['ends_at'])<=at:
        raise ValueError('Choose an end date and time in the future.')
    if plan['title']==entry['title']:
        plan['calendar_titles'] = dict(entry['calendar_titles'])
    locked = locked_destinations(entry)
    if any(not plan['destinations'][target] for target in locked):
        raise ValueError('Leave previously saved destinations selected when editing this entry.')
    changed = initial_steps(plan)
    timing = ('starts_at','ends_at','all_day')
    attributes = {'primary':timing,'shared':timing,'slack':(*timing,'slack_text'),
                  'gmail':(*timing,'gmail_subject','gmail_message','gmail_audience')}
    for target,keys in attributes.items():
        old_step = entry['steps'][target]
        enabled = plan['destinations'][target]
        same = enabled==(old_step['status']!='skipped') and all(
            clock(plan[key])==clock(entry[key]) if key in {'starts_at','ends_at'} else plan[key]==entry[key] for key in keys)
        if target in CALENDARS:
            same = same and plan['calendar_titles'][target]==entry['calendar_titles'][target]
        if same:
            changed[target] = old_step
            continue
        if target in entry['refs']:
            entry.setdefault('calendar_before_edit',{})[target] = {
                **{key:entry[key] for key in ('starts_at','ends_at','all_day','timezone')},
                'ref':entry['refs'][target],
            }
        if target=='slack' and old_step['status']=='active':
            if 'slack' not in entry['ownership']:
                raise ValueError('Workbench could not verify ownership of the current Slack status.')
            entry['slack_before_edit'] = entry['ownership']['slack']
        if target=='gmail' and old_step['status']=='saved':
            entry['gmail_before_edit'] = {'settings':gmail_settings(entry),
                                         'dates':entry['gmail_dates'],'audience':entry['gmail_audience'],
                                         'subject':entry['gmail_subject'],'message':entry['gmail_message']}
        entry.get('browser_verified',{}).pop(target,None)
        entry['attempted'].pop(target,None)
    entry.update(**plan,steps=changed,source='workbench',edit_key=body['idempotency_key'])
    entry.pop('browser_job',None)


def validate_overlap(entries,plan,except_id=None):
    for other in entries.values():
        if other['id']==except_id or other.get('deleted'):
            continue
        for window in [other,*other.get('calendar_before_edit',{}).values()]:
            if (clock(window['starts_at'])<clock(plan['ends_at'])
                    and clock(window['ends_at'])>clock(plan['starts_at'])):
                raise ValueError('That window overlaps a saved out-of-office plan. Use the existing entry or choose different dates.')


def update(folder, config, body, adapter=None, *, observed=None, queue_browser=False):
    folder,at,caps = Path(folder),current(observed),availability(adapter)
    with edit_lock(folder,LOCK,wait=True):
        data = load(folder)
        def persist():
            save(folder/FILE,data)
        action = body.get('action') if isinstance(body,dict) else None
        if action=='save':
            key = body.get('idempotency_key')
            if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,100}',key):
                raise ValueError('A unique save request is required.')
            ident = digest('workbench-ooo',config['email'],key)[:32]
            new = plan_from(config,body,at,replay=ident in data['entries'])
            if ident in data['entries']:
                entry = data['entries'][ident]
                previous = {'destinations':{'primary':True,'shared':True,'slack':True,'gmail':entry.get('gmail_enabled',False)},**entry}
                if any(previous.get(k)!=v for k,v in new.items()):
                    raise ValueError('This save request was already used for a different plan.')
                return public(data,config,caps,at)
            validate_overlap(data['entries'],new)
            entry = {**new,'id':ident,'revision':1,'source':'workbench','steps':initial_steps(new),
                     'refs':{},'ownership':{},'attempted':{}}
            data['entries'][ident] = entry
            persist()
        elif action in {'edit','retry','delete'}:
            ident = body.get('id')
            entry = data['entries'].get(ident) if isinstance(ident,str) else None
            if not entry or entry.get('deleted'):
                raise ValueError('This out-of-office entry is unavailable.')
            if action=='edit' and body.get('idempotency_key') and entry.get('edit_key')==body['idempotency_key']:
                return public(data,config,caps,at)
            if type(body.get('revision')) is not int or body['revision']!=entry['revision']:
                raise ValueError('This entry changed. Reload the details and try again.')
            if entry.get('browser_job',{}).get('state') in BROWSER_ACTIVE:
                raise ValueError('Wait for the current browser update to finish.')
            if action=='edit':
                key = body.get('idempotency_key')
                if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,100}',key):
                    raise ValueError('A unique edit request is required.')
                edit_plan(entry,config,body,at)
                validate_overlap(data['entries'],entry,except_id=ident)
            elif action=='delete':
                if body.get('confirmed') is not True or not can_delete(entry,caps):
                    raise ValueError('Confirm removal with verified calendar permissions first.')
                if entry['source']=='imported':
                    # Check every imported record up front before making any change.
                    for target,ref in entry['refs'].items():
                        try:
                            actual = adapter.read_calendar(ref['calendar_id'],ref['event_id'])
                        except Exception as exc:
                            raise ValueError('Could not reverify the imported holds in Google Calendar.') from exc
                        if not verified_google(entry,target,actual,ref,version=True):
                            raise ValueError('An imported event changed since its last verification. Review it in Google Calendar.')
                entry['deleting'] = True
            elif entry['source']=='imported' and not entry.get('deleting'):
                raise ValueError('Imported entries have no Workbench integrations to retry.')
            entry['revision'] += 1
            persist()
        else:
            raise ValueError('Unknown out-of-office action.')
        if entry.get('deleting'):
            settle_delete(entry,caps,adapter,persist)
        else:
            for target in TARGETS:
                settle(entry,target,caps,adapter,persist,at)
                persist()
            if queue_browser:
                targets,_ = browser_options(entry,caps,is_past=clock(entry['ends_at'])<=at)
                if targets:
                    entry['browser_job'] = {'id':uuid4().hex,'state':'queued','targets':targets}
        persist()
        return public(data,config,caps,at)


def claim_browser_job(folder, *, observed=None):
    """Claim one durable job. An interrupted submission needs explicit reconciliation."""
    at = current(observed)
    with edit_lock(folder,LOCK,wait=True):
        data = load(folder)
        queued = None
        changed = False
        active = False
        for entry in data['entries'].values():
            job = entry.get('browser_job',{})
            if job.get('state')=='running':
                if clock(job['deadline'])>at:
                    active = True
                    continue
                write_browser_outcomes(entry,job,{},'The browser session ended before readback. Retry checks for the prior update first.')
                changed = True
            if job.get('state')!='queued' or entry.get('deleted'):
                continue
            if clock(entry['ends_at'])<=at:
                write_browser_outcomes(entry,job,{},'This out-of-office window ended before the browser update could run.')
                changed = True
            elif queued is None:
                queued = entry
        if queued and not active:
            queued['browser_job'].update(state='running',deadline=(at+BROWSER_LEASE).isoformat())
            save(Path(folder)/FILE,data)
            return queued
        if changed:
            save(Path(folder)/FILE,data)
        return None


def write_browser_outcomes(entry, job, verified, issue):
    for target in job['targets']:
        receipt = verified.get(target)
        if receipt:
            entry.setdefault('browser_verified',{})[target] = receipt
            if target in CALENDARS and receipt.get('ref'):
                entry['refs'][target] = receipt['ref']
                entry.get('calendar_before_edit',{}).pop(target,None)
            if target=='gmail':
                entry.pop('gmail_before_edit',None)
            entry['steps'][target] = step('saved',receipt['detail'],link=receipt['link'])
            if target=='primary' and receipt.get('ref'):
                entry['primary_verified_at'] = current(None).isoformat()
        else:
            entry['steps'][target] = step('needs_attention',issue)
    job['state'] = 'finished'


def finish_browser_job(folder, ident, job_id, verified, issue):
    with edit_lock(folder,LOCK,wait=True):
        data = load(folder)
        entry = data['entries'].get(ident)
        job = entry.get('browser_job',{}) if entry else {}
        if job.get('id')!=job_id or job.get('state')!='running':
            return
        write_browser_outcomes(entry,job,verified,issue)
        save(Path(folder)/FILE,data)


def browser_activity(folder, *, observed=None):
    at = current(observed)
    for entry in load(folder)['entries'].values():
        job = entry.get('browser_job',{})
        if job.get('state') == 'running' and clock(job['deadline']) > at:
            started = clock(job['deadline']) - BROWSER_LEASE
            return {'active':True,'kind':'Out of office','started_at':started.isoformat(),
                    'updates':['Verifying out-of-office settings']}
    return None


def tick(folder, config, adapter=None, *, observed=None):
    """Advance only due Slack boundaries. Never make repeated provider retries on a poll."""
    folder,at,caps = Path(folder),current(observed),availability(adapter)
    if not (folder/FILE).exists():
        return
    with edit_lock(folder,LOCK):
        data = load(folder)
        for entry in data['entries'].values():
            if entry['source']!='workbench' or entry.get('deleted') or entry.get('deleting'):
                continue
            status = entry['steps']['slack']['status']
            due = (status in {'pending','scheduled'} and at>=clock(entry['starts_at'])
                   or status=='active' and at>=clock(entry['ends_at']))
            if not due:
                continue
            def persist():
                save(folder/FILE,data)
            settle(entry,'slack',caps,adapter,persist,at)
            entry['revision'] += 1
            persist()


def import_calendar(folder, config, primary_events, shared_events, *, observed=None, shared_complete=True):
    """Ingest only exact calendar records; never schedule integration writes."""
    folder,zone = Path(folder),ZoneInfo(config['timezone'])
    imported = []
    shared = list(shared_events)
    with edit_lock(folder,LOCK,wait=True):
        data = load(folder)
        for primary in primary_events:
            title = title_of(primary)
            event_type = primary.get('event_type') or primary.get('eventType')
            if primary.get('status')!='confirmed' or not primary.get('id') or not title:
                continue
            if event_type!='outOfOffice':
                organizer = primary.get('organizer') or {}
                owned = organizer.get('is_self') is True or organizer.get('email')==config['email']
                if title.casefold()!='sabbatical' or not owned:
                    continue
            try:
                all_day,start,end = event_fields(primary,zone,normalize_ooo=True)
            except (ValueError,TypeError,AttributeError):
                continue
            if start>=end:
                continue
            if any(row['source']=='workbench' and (row.get('refs',{}).get('primary',{}).get('event_id')==primary['id']
                    or digest('workbench-ooo',row['id'],'primary')==primary['id']) for row in data['entries'].values()):
                continue
            current_start,current_end = start.astimezone(zone),end.astimezone(zone)
            ident = digest('imported-ooo',config['email'],primary['id'])[:32]
            old = data['entries'].get(ident)
            if old and (old.get('deleted') or old.get('deleting')):
                continue
            if old and old.get('refs',{}).get('shared') and not shared_complete:
                # An incomplete shared read does not supersede a verified pairing.
                continue
            entry = {'id':ident,'revision':old['revision']+1 if old else 1,'source':'imported',
                     'timezone':zone.key,'title':title,'special':'Sabbatical' if title.casefold()=='sabbatical' else 'Out of office',
                     'start_date':current_start.date().isoformat(),'end_date':(current_end.date()-timedelta(days=1) if all_day else current_end.date()).isoformat(),
                     'start_time':None if all_day else current_start.strftime('%H:%M'),'end_time':None if all_day else current_end.strftime('%H:%M'),
                     'all_day':all_day,'starts_at':start.isoformat(),'ends_at':end.isoformat(),'contact':'','slack_text':'',
                     'gmail_enabled':False,'gmail_dates':None,'gmail_subject':'','gmail_message':'','gmail_audience':'internal',
                     'calendar_ids':cal_ids(config),'calendar_titles':{'primary':title,'shared':shared_title(config,title)},
                     'refs':{},'ownership':{},'attempted':{}}
            primary_ref = calendar_ref('primary',entry,primary)
            entry['refs']['primary'] = primary_ref
            entry['steps'] = {'primary':step('imported','Verified on primary calendar.',link=primary_ref['link']),
                              'shared':step('skipped','No exact shared-calendar match.') if shared_complete else
                                       step('needs_attention','The shared vacation calendar could not be fully checked.'),
                              'slack':step('skipped','Import leaves Slack unchanged.'),
                              'gmail':step('skipped','Import leaves Gmail unchanged.')}
            candidates = []
            primary_purpose = re.sub(r'[^a-z0-9]','',title.lower())
            first_name = re.sub(r'[^a-z0-9]','',config['name'].split()[0].lower())
            pto_title = shared_title(config,'PTO') if primary_purpose in {
                'ooo','outofoffice',first_name+'ooo',first_name+'outofoffice','ooo'+first_name,'pto','vacation'} else None
            if entry['calendar_ids']['shared']:
                for event in shared:
                    if event.get('status')!='confirmed' or not event.get('id') or title_of(event) not in {entry['calendar_titles']['shared'],pto_title}:
                        continue
                    try:
                        if event_fields(event,zone)==(all_day,start,end):
                            candidates.append(event)
                    except (TypeError,ValueError,AttributeError):
                        continue
            if len(candidates)==1:
                ref = calendar_ref('shared',entry,candidates[0])
                entry['calendar_titles']['shared'] = ref['title']
                entry['refs']['shared'] = ref
                entry['steps']['shared'] = step('imported','Verified match on vacation calendar.',link=ref['link'])
            elif candidates:
                entry['steps']['shared'] = step('needs_attention','More than one shared-calendar entry matches.')
            if old and {k:v for k,v in old.items() if k!='revision'}=={k:v for k,v in entry.items() if k!='revision'}:
                continue
            data['entries'][ident] = entry
            imported.append(ident)
        if imported:
            save(folder/FILE,data)
    return imported
