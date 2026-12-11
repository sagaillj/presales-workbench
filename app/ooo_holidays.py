"""Public holidays and confirmed work-calendar closures for the OOO picker."""
from datetime import date, datetime, time, timedelta
from pathlib import Path
import re
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from dfy_runner import profile_matches
from ooo_connections import provider_payload


FEEDS = {'US':'en.usa#holiday@group.v.calendar.google.com',
         'CA':'en.canadian#holiday@group.v.calendar.google.com'}
NATIONAL_CANADA = {'christmas day',"new year's day",'canada day','labour day','good friday'}
CLOSURE = re.compile(r'(?:company|hubspot|office|statutory|public|federal) (?:holiday|closure)|'
                     r'^(?:holiday[: -]|christmas day$|boxing day$|new year.s day$)',re.I)
_cache = {}
_lock = Lock()


def region(settings):
    explicit = settings.get('holiday_country')
    if explicit:
        return explicit.upper() if isinstance(explicit,str) else ''
    try:
        # Country-level fallback only. A time zone cannot identify a province.
        for row in Path('/usr/share/zoneinfo/zone.tab').read_text().splitlines():
            columns = row.split('\t')
            if len(columns)>=3 and not row.startswith('#') and columns[2]==settings['timezone']:
                return columns[0]
    except OSError:
        pass
    return ''


def collect(rows,first,end,result,*,country='',province='',work=False):
    for event in rows:
        if event.get('status')!='confirmed':
            continue
        title = str(event.get('summary') or '').strip()[:100]
        if not title:
            continue
        description = str(event.get('description') or '').split('\n',1)[0].casefold()
        if work:
            if not CLOSURE.search(title):
                continue
        elif description!='public holiday':
            if not description.startswith('public holiday in '):
                continue
            if province and not re.search(r'(?<!\w)'+re.escape(province.casefold())+r'(?!\w)',description):
                continue
            if not province and (country!='CA' or title.casefold().split(' (regional holiday)')[0] not in NATIONAL_CANADA):
                continue
        try:
            start = max(first,date.fromisoformat(event.get('start_date') or ''))
            until = min(end,date.fromisoformat(event.get('end_date') or ''))
        except (TypeError,ValueError):
            continue
        title = re.sub(r' \(regional holiday\)$','',title,flags=re.I)
        for offset in range((until-start).days):
            result.setdefault((start+timedelta(days=offset)).isoformat(),set()).add(title)


def snapshot(settings, adapter, month):
    if not isinstance(month,str) or not re.fullmatch(r'\d{4}-\d{2}',month):
        raise ValueError('Choose a calendar month.')
    first = date.fromisoformat(month+'-01')
    end = (first+timedelta(days=32)).replace(day=1)
    zone = ZoneInfo(settings['timezone'])
    now = datetime.now(zone).date()
    if abs((first-now).days)>750:
        return {'holidays':{}}
    country = region(settings)
    province = settings.get('holiday_province') or ''
    feed = FEEDS.get(country)
    key = (settings['email'],country,province,month)
    with _lock:
        if key in _cache and monotonic()-_cache[key][0]<1800:
            return _cache[key][1]
    values = {}
    args = {'time_min':datetime.combine(first,time.min,zone).isoformat(),
            'time_max':datetime.combine(end,time.min,zone).isoformat(),
            'timezone_str':zone.key,'max_results':120}
    checked = False
    try:
        with adapter._thread() as (client,thread):
            if not profile_matches(client.tool(thread,'google_calendar.get_profile',{}),settings['email']):
                return {'holidays':{}}
            for calendar in ([feed,'primary'] if feed else ['primary']):
                query = {'query':'holiday'} if calendar=='primary' else {}
                try:
                    body = provider_payload(client.tool(thread,'google_calendar.search_events',{**args,**query,'calendar_id':calendar}))
                except (RuntimeError,ValueError,TimeoutError):
                    continue
                if isinstance(body.get('events'),list):
                    checked = True
                    collect(body['events'],first,end,values,country=country,province=province,work=calendar=='primary')
    except (OSError,RuntimeError,ValueError,TimeoutError):
        pass
    result = {'holidays':{key:sorted(names) for key,names in values.items()}}
    if checked:
        with _lock:
            if len(_cache)>=36:
                _cache.pop(next(iter(_cache)))
            _cache[key] = monotonic(),result
    return result
