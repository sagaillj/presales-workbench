"""Owner-local pilot trends. No reporting payloads, background jobs or provider reads."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import json

from manager_continuity import obj
from manager_policy import source_enabled
import run_metrics
from usage_reporting import edit_lock, read, save
import workbench_edition

UTC = timezone.utc
DAY = timedelta(days=1)
WEEK = timedelta(days=7)
LOCK = '.usage-signals.lock'
STATUSES = ('working', 'away', 'off', 'unknown')


def _time(value):
    stamp = run_metrics._at(value) if isinstance(value, str) else value
    if not isinstance(stamp, datetime) or stamp.tzinfo is None:
        raise ValueError('Use an offset-aware timestamp.')
    return stamp.astimezone(UTC)


def _scope(root, profile, now):
    base = Path(root) / 'workspace'
    folder = base / 'personal'
    path = base / 'profile.json'
    identity = obj(profile.get('identity'))
    owner = str(identity.get('email', '')).strip().casefold()
    role = workbench_edition.public(profile.get('edition'), owner, now=now)['edition']
    if (any(p.is_symlink() for p in (base, path, folder, folder/LOCK))
            or profile.get('mode', 'personal') != 'personal' or identity.get('verified') is not True
            or not role or '@' not in owner or read(path, {}) != profile):
        raise ValueError('Verify the current owner and edition.')
    schedule = obj(profile.get('schedules'))
    name = (schedule.get('timezone') if schedule.get('timezone_verified') is True else
            obj(profile.get('organization')).get('timezone'))
    if not isinstance(name, str) or not name:
        raise ValueError('Confirm the local time zone.')
    return folder, owner, role, ZoneInfo(name)


def _calendar(profile, owner):
    schedule = obj(profile.get('schedules'))
    auth = obj(schedule.get('authorization'))
    return (schedule.get('state') == 'verified' and schedule.get('enabled') is True
            and schedule.get('timezone_verified') is True and schedule.get('recurring_requested') is True
            and auth.get('owner') == owner
            and source_enabled(profile, 'calendar'))


def _path(scope, enabled, now, profile=None):
    folder, owner, role, zone = scope
    if enabled > now:
        raise ValueError('Confirm current local usage opt-in.')
    key = [owner, role, zone.key, enabled.isoformat()]
    kind = 'activity'
    if profile is not None:
        if not _calendar(profile, owner):
            raise ValueError('Verify approved primary Calendar coverage.')
        key += [profile['read_requests']['calendar'], profile['schedules']['authorization']]
        kind = 'workdays'
    digest = sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:32]
    return folder / f'signal-{kind}-{digest}.json'


def _load(path):
    if path.is_symlink() or (path.exists() and path.stat().st_size > 64000):
        raise ValueError('Verify local signal storage.')
    data = read(path, {'days': {}})
    days = obj(data).get('days')
    if not isinstance(days, dict) or len(days) > 42:
        raise ValueError('Verify saved observations.')
    if path.name.startswith('signal-activity-'):
        if days:
            _time(data.get('last'))
        for row in days.values():
            if (set(obj(row)) != {'seconds','sessions'} or
                    any(type(row[k]) is not int or not 0 <= row[k] <= bound
                        for k,bound in (('seconds',90000),('sessions',51)))):
                raise ValueError('Verify the recorded activity counters.')
    else:
        for row in days.values():
            if set(obj(row)) != {'status','observed'} or row['status'] not in STATUSES:
                raise ValueError('Verify saved workday observations.')
            _time(row['observed'])
    return data


def _save(path, data, first, profile):
    data['days'] = {k:v for k,v in data['days'].items() if k >= first.isoformat()}
    if path.is_symlink() or read(path.parent.parent/'profile.json', {}) != profile:
        raise ValueError('Local scope changed.')
    save(path, data)


def _first(today):
    return today - timedelta(days=today.weekday(), weeks=run_metrics.WINDOW_WEEKS-1)


def activity(root, profile, packet, *, enabled_at=None, now=None):
    """The local pilot handler supplies an independent opt-in time, never a client choice."""
    now, enabled = _time(now or datetime.now(UTC)), _time(enabled_at)
    scope = _scope(root, profile, now)
    folder, _, _, zone = scope
    path = _path(scope, enabled, now)
    seconds = obj(packet).get('seconds')
    if type(seconds) is not int or set(packet) != {'seconds'} or not 0 <= seconds <= 60:
        raise ValueError('Supply only a bounded active interval.')
    # The server clock bounds every observation and merges overlapping tab pulses.
    with edit_lock(folder, LOCK, wait=True):
        data = _load(path)
        previous = _time(data['last']) if 'last' in data else None
        if previous and previous >= now:
            return {'recorded': False}
        begin = max(now - timedelta(seconds=seconds), enabled, previous or enabled)
        session = previous is None or begin - previous >= timedelta(minutes=30)
        cursor = begin
        while True:
            day = cursor.astimezone(zone).date()
            end = min(datetime.combine(day + DAY, time.min, zone).astimezone(UTC), now)
            row = data['days'].setdefault(day.isoformat(), {'seconds': 0, 'sessions': 0})
            row['seconds'] += round((end-cursor).total_seconds())
            row['sessions'] += int(session)
            if end >= now:
                break
            session = False
            cursor = end
        data['last'] = now.isoformat()
        _save(path, data, _first(now.astimezone(zone).date()), profile)
    return {'recorded': True}


def capture(root, profile, packet, *, enabled_at=None, now=None):
    """Store working-day classifications only from the already approved Calendar read."""
    now, enabled = _time(now or datetime.now(UTC)), _time(enabled_at)
    scope = _scope(root, profile, now)
    folder, owner, _, zone = scope
    path = _path(scope, enabled, now, profile)
    checked = _time(obj(packet).get('checked_at'))
    days = packet.get('days')
    grant = profile['schedules']['authorization'].get('authorized_at')
    if (set(packet) != {'owner_email','calendar_verified','calendar_id','checked_at','timezone','days'}
            or packet['owner_email'] != owner or packet['calendar_verified'] is not True
            or packet['calendar_id'] not in ('primary', owner) or packet['timezone'] != zone.key
            or not enabled <= checked <= now or now-checked > DAY or (grant and checked < _time(grant))
            or not isinstance(days, list) or not 1 <= len(days) <= 42):
        raise ValueError('Verify owner, scope, time and primary Calendar.')
    first = _first(now.astimezone(zone).date())
    batch = {}
    for row in days:
        key = obj(row).get('date')
        if not isinstance(key, str):
            raise ValueError('Use a local work date.')
        day = date.fromisoformat(key)
        if (key != day.isoformat() or key in batch or set(row) != {'date','complete','status'}
                or row['status'] not in STATUSES or type(row['complete']) is not bool
                or day < first or day >= checked.astimezone(zone).date()
                or datetime.combine(day, time.min, zone).astimezone(UTC) < enabled):
            raise ValueError('Use each full elapsed local date once within the measured window.')
        batch[key] = row['status'] if row['complete'] else 'unknown'
    with edit_lock(folder, LOCK, wait=True):
        saved = _load(path)
        changed = 0
        for key, status in batch.items():
            prior = saved['days'].get(key)
            if prior:
                observed = _time(prior['observed'])
                if checked < observed:
                    continue
                if checked == observed and prior['status'] != status:
                    status = 'unknown'
            changed += int(not prior or prior['status'] != status)
            saved['days'][key] = {'status': status, 'observed': checked.isoformat()}
        _save(path, saved, first, profile)
    return {'checked': len(batch), 'changed': changed}


def _percent(old, new):
    return round((new-old)*100/old, 1) if old and new is not None else None


def _trend(weeks, reliable):
    a,b = weeks[-3:-1]
    result = {}
    for lane in ('daily','hourly'):
        x,y = a[lane],b[lane]
        valid = reliable and x['ended'] and y['ended']
        result[lane+'_runs_pct'] = _percent(x['ended'], y['ended']) if valid else None
        result[lane+'_completion_pp'] = (round(y['completion_pct']-x['completion_pct'],2)
                                         if valid else None)
    for name in ('sessions','minutes'):
        # Do not classify an absent observation as a measured fall to zero.
        result[name+'_pct'] = (_percent(a[name],b[name]) if
                               a['full'] and b['full'] and b['active_days'] else None)
    return result


def _decline(weeks):
    # At least two comparable weeks on both sides. No use of the current week.
    windows = weeks[-5:-1]
    if any(not w['full'] or (w['workdays'] or 0) < 3 for w in windows):
        return {'state':'insufficient','reason':'Need four complete weeks with verified workdays.'}
    before, after = windows[:2], windows[2:]
    active = sum(w['active_workdays'] or 0 for w in before)
    if active < 6 or not all(w['active_workdays'] for w in windows):
        return {'state':'insufficient','reason':'Too few observations to compare use reliably.'}
    base = active/sum(w['workdays'] for w in before)
    if all(w['active_workdays']/w['workdays'] <= base/2 for w in after):
        return {'state':'review','reason':'Fewer observed active workdays for two weeks. Check coverage and usefulness.'}
    return {'state':'steady','reason':'No sustained drop in observed use on verified workdays.'}


def _project(root, profile, enabled_at, now):
    scope = _scope(root, profile, now)
    folder, owner, _, zone = scope
    today = now.astimezone(zone).date()
    metrics = run_metrics.dashboard(folder, now=now)
    if metrics['zone'] != zone.key:
        raise ValueError('Review time zone changed.')
    warnings = list(metrics['warnings'])
    activity_days, calendar = {}, {}
    enabled = None
    if enabled_at is not None:
        try:
            enabled = _time(enabled_at)
            activity_data = _load(_path(scope, enabled, now))
            if activity_data.get('last') and not enabled <= _time(activity_data['last']) <= now:
                raise ValueError('Verify the local activity clock.')
            activity_days = activity_data['days']
            if _calendar(profile,owner):
                calendar = _load(_path(scope, enabled, now, profile))['days']
        except (OSError, OverflowError, RecursionError, TypeError, ValueError):
            warnings.append('Local activity or workday measurements unavailable.')
    weeks, days = [], []
    for i in range(run_metrics.WINDOW_WEEKS):
        start = _first(today)+i*WEEK
        week = {'week':start.isoformat(),'full':False}
        for lane in ('daily','hourly'):
            values = metrics['lanes'][lane]['weekly'][i]
            if values['week'] != week['week']:
                raise ValueError('Review weeks changed.')
            week[lane] = {k:values[k] for k in ('ended','verified','completion_pct','verified_mean_s')}
        observed, working, away, missing = [], [], [], False
        for j in range(7):
            day = start+j*DAY
            if day > today:
                break
            key = day.isoformat()
            value = activity_days.get(key)
            if value is not None:
                observed.append(key)
                days.append({'date':key,'minutes':round(value['seconds']/60,2),'sessions':value['sessions']})
            if day.weekday() >= 5:
                continue
            record = calendar.get(key)
            if not record or _time(record['observed']) > now or record['status'] not in STATUSES[:-1]:
                missing = True
            elif record['status']=='working':
                working.append(key)
            elif record['status']=='away':
                away.append(key)
        week.update(
            full=bool(enabled and enabled <= datetime.combine(start,time.min,zone) and start+WEEK <= today),
            active_days=len(observed) if observed else None,
            sessions=sum(activity_days[d]['sessions'] for d in observed) if observed else None,
            minutes=round(sum(activity_days[d]['seconds'] for d in observed)/60,2) if observed else None,
            workdays=None if missing else len(working),
            ooo_days=None if missing else len(away),
            active_workdays=len(set(working) & set(observed)) if not missing and observed else None)
        weeks.append(week)
    if read(folder.parent/'profile.json', {}) != profile:
        raise ValueError('Local scope changed.')
    return {'state':'partial' if warnings else 'ready', 'zone':zone.key, 'activity_enabled':bool(enabled),
            'weeks':weeks, 'days':days, 'trend':_trend(weeks, not metrics['warnings']),
            'decline':_decline(weeks), 'warnings':warnings}


def summary(root, profile, *, enabled_at=None, now=None):
    """Six local weeks. Only aggregate statistics leave this module."""
    try:
        return _project(root, profile, enabled_at, _time(now or datetime.now(UTC)))
    except (AttributeError, KeyError, OSError, OverflowError, RecursionError, TypeError, ValueError, ZoneInfoNotFoundError):
        return {'state':'unavailable', 'weeks':[], 'days':[], 'trend':{},
                'decline':{'state':'insufficient','reason':'Check the local measurement scope.'},
                'warnings':['Local trends unavailable. Existing review history is unchanged.']}
