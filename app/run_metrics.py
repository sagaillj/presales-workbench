"""Read-only, receipt-based local review timing. No provider calls or automatic exports."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from math import ceil, isfinite
from pathlib import Path
from statistics import median
import json
import sqlite3
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from communication_receipt import lanes_incomplete, totals
from review_recovery_adapter import verified_daily_runs

WINDOW_WEEKS = 6
LIMIT = 3600
CATEGORIES = ('daily', 'hourly')
STATES = ('completed', 'quiet', 'partial', 'failed', 'blocked', 'cancelled', 'expired',
          'interrupted', 'unverified', 'active', 'skipped')
UTC = timezone.utc


def _at(value):
    try:
        if type(value) in (float, int):
            return datetime.fromtimestamp(value, UTC)
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.astimezone(UTC) if stamp.tzinfo else None
    except (AttributeError, OverflowError, OSError, TypeError, ValueError):
        return None


def _json(path):
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= 2_000_000:
        value = json.loads(path.read_text())
        if isinstance(value, dict):
            return value
    raise ValueError('Review receipt unavailable')


def _db(path):
    if path.is_symlink():
        raise ValueError('Out-of-scope metrics')
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=.5)
    db.row_factory = sqlite3.Row
    db.execute('BEGIN')
    return closing(db)


def _meter(folder, start, now):
    path = folder/'codex-usage.sqlite3'
    if not path.is_file():
        return {}
    with _db(path) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'daily_runs' not in tables:
            return {}
        runs = {item['run_id']:dict(item) for item in db.execute(
            'SELECT * FROM daily_runs WHERE julianday(start_at)>=julianday(?)', (start.isoformat(),))}
        if 'daily_native_deltas' in tables:
            for item in db.execute("""SELECT * FROM daily_native_deltas
                   WHERE field='native_usd_micros' AND julianday(start_at)>=julianday(?)""",
                   (start.isoformat(),)):
                run = runs.get(item['run_id'])
                if not run or run['thread_id'] != item['thread_id']:
                    continue
                a, b = _at(item['start_at']), _at(item['at'])
                entered = _at(run['start_at'])
                left = _at(run.get('finished_at') or run['expires_at'])
                if (a and b and entered and left and entered <= a <= b <= min(left, now)
                        and type(item['value']) is int and item['value'] >= 0):
                    run['usd'] = run.get('usd', 0) + item['value']/1e6
        return runs


def _traces(folder, start):
    path = folder/'review-trace.sqlite3'
    if not path.is_file():
        return {}
    with _db(path) as db:
        return {row['id']:dict(state=row['state'], start_at=row['started'], finished_at=row['finished'])
                for row in db.execute('SELECT * FROM runs WHERE started>=?', (start.timestamp(),))}


def _manual(folder, warnings):
    base = folder/'manual-run-timing'
    paths = [] if base.is_symlink() else list(base.glob('*.json'))
    latest = folder/'manual-review-latest.json'
    if latest.is_file():
        paths.append(latest)
    result = {}
    for path in paths:
        try:
            row = _json(path)
        except (ValueError, OSError, RecursionError):
            warnings.add('Some manual observations could not be checked.')
            continue
        key = row.get('run_id')
        if not isinstance(key, str) or not key.startswith('manual-'):
            continue
        if not isinstance(row.get('state'), str):
            warnings.add('Some manual observations could not be checked.')
            continue
        result[key] = dict(row, start_at=row.get('started_at'))
    return result


def _daily(folder, start, now, warnings):
    def read(reader):
        try:
            return reader()
        except (sqlite3.Error, ValueError, KeyError, OSError, TypeError, RecursionError):
            warnings.add('Some daily observations could not be checked.')
            return {}
    meter = read(lambda: _meter(folder, start, now))
    traces = read(lambda: _traces(folder, start))
    receipts = read(lambda: verified_daily_runs(folder, now, include_evidence=True))
    manual = read(lambda: _manual(folder, warnings))
    for key in set(meter) | set(traces) | set(receipts) | set(manual):
        records = [src[key] for src in (manual, meter, traces, receipts) if key in src]
        starts = [_at(r['start_at']) for r in records]
        # An expired metering lease marks lost coverage. The actual worker may
        # have recorded a different finish, including a one-hour timeout.
        ends = [_at(r['finished_at']) for r in records if r.get('finished_at') is not None
                and not (r is meter.get(key) and r.get('state') == 'expired')]
        if None in starts or None in ends:
            warnings.add('Some daily clocks could not be verified.')
            continue
        entered, finished = min(starts), max(ends, default=None)
        if entered < start or entered > now:
            continue
        if (finished and finished > now) or any(not _at(r['finished_at']) or _at(r['finished_at']) < _at(r['start_at'])
                                                 for r in records if r.get('finished_at') is not None):
            warnings.add('Some daily clocks could not be verified.')
            continue
        states = {r.get('state') for r in records}
        reading = meter.get(key, {})
        expiry = _at(reading.get('expires_at'))
        expired = (reading.get('state') == 'active' and expiry and expiry <= now)
        # A metering finish alone never establishes completed business work.
        if states & {'timed_out', 'expired'} or expired:
            state = 'expired'
        elif states & {'failed','blocked','cancelled','interrupted','partial'}:
            state = next(s for s in ('failed','blocked','cancelled','interrupted','partial') if s in states)
        elif states & {'active','running','starting'}:
            state = 'active' if not ends else 'unverified'
        elif states == {'completed'} and receipts.get(key, {}).get('verified'):
            state = 'completed'
        else:
            state = 'unverified'
        if state == 'active' and (now-entered).total_seconds() >= LIMIT:
            state = 'expired'
        yield _row(entered, finished, state, reading.get('usd'), now,
                   manual=key.startswith('manual-'), retry=manual.get(key,{}).get('recovery') is True)


def _row(entered, finished, state, usd, now, *, manual=False, retry=False):
    if state == 'active':
        finished = now
    seconds = round((finished-entered).total_seconds(), 3) if finished else None
    return {'start': entered, 'state': state, 'seconds': seconds, 'usd': usd,
            'retry': retry, 'manual': manual}


def _hourly_attempt(row, now):
    began, end = _at(row.get('started_at')), _at(row.get('finished_at'))
    if not began or began > now or (row.get('finished_at') is not None and
                                   (not end or not began <= end <= now)):
        raise ValueError('Bad hourly clock')
    raw = row.get('state')
    if raw == 'running' and not end:
        state = 'expired' if (now-began).total_seconds() >= LIMIT else 'active'
    elif raw in ('failed','partial','blocked','cancelled','interrupted','skipped','expired'):
        state = raw
    elif not end or row.get('gap') or row.get('pending') or lanes_incomplete(
            {k:row.get(k) for k in ('calendar','booking_options','manager_one_on_ones','call_review')}):
        state = 'unverified'
    elif ('unavailable' in (row.get('sources') or {}).values() or
            any(w.get('state')!='checked' for w in row.get('windows',[])) or
            any(v!='checked' for v in (row.get('slack_windows') or {}).values())):
        state = 'partial'
    elif raw == 'processed' and row.get('review_receipt_verified') is True:
        state = 'completed'
    elif (raw == 'probe_complete' and row.get('model_started') is False and
          'changed' not in (row.get('sources') or {}).values() and
          ('no_new_matches' in (row.get('sources') or {}).values()
           or any((row.get(k) or {}).get('identity_verified') is True
                  for k in ('calendar','manager_one_on_ones')))):
        state = 'quiet'
    else:
        state = 'unverified'
    costs = row.get('totals') or totals(row)
    usd = costs.get('reported_cost_usd')
    if (type(usd) not in (int,float) or not 0 <= usd <= 1e9 or not isfinite(usd) or
            not costs.get('model_turns') and row.get('model_started') is not False or
            costs.get('unknown_cost_turns')):
        usd = None
    return _row(began, end, state, usd, now, retry=bool(row.get('prior_attempt')))


def _hourly(folder, first, last, now, warnings):
    roots = [folder]
    if folder.name == 'personal' and folder.parent.name == 'workspace':
        roots.append(folder.parent)
    seen = set()
    for offset in range((last-first).days+1):
        day = (first+timedelta(days=offset)).isoformat()
        for base in roots:
            location = base/'hourly-comms'/day
            if location.is_symlink() or location.parent.is_symlink():
                continue
            for path in sorted(location.glob('*.json')):
                if (day, path.name) in seen:
                    continue
                seen.add((day,path.name))
                try:
                    row = _json(path)
                    for _ in range(2):  # one slot and its one permitted retry
                        if not row:
                            break
                        yield _hourly_attempt(row, now)
                        row = row.get('prior_attempt')
                except (ValueError, TypeError, OSError, KeyError, AttributeError, RecursionError):
                    warnings.add('Some hourly receipts could not be verified.')


def _stats(rows):
    counts = Counter(row['state'] for row in rows)
    terminal = [r for r in rows if r['state'] not in ('active', 'skipped')]
    times = sorted(r['seconds'] for r in terminal if r['seconds'] is not None)
    verified = counts['completed']+counts['quiet']
    completed_times = [r['seconds'] for r in terminal
                       if r['state'] in ('completed','quiet') and r['seconds'] is not None]
    observed = [r['usd'] for r in terminal if r['usd'] is not None]
    return {'counts':{state:counts[state] for state in STATES},
            'ended':len(terminal), 'verified':verified, 'timed':len(times),
            'retries':sum(row['retry'] for row in rows),
            'completion_pct':round(100*verified/len(terminal), 2) if terminal else None,
            'mean_s':round(sum(times)/len(times),3) if times else None,
            'min_s':min(times, default=None), 'max_s':max(times, default=None),
            'p50_s':round(median(times),3) if times else None,
            'p95_s':times[ceil(.95*len(times))-1] if times else None,
            'verified_mean_s':round(sum(completed_times)/len(completed_times),3) if completed_times else None,
            'observed_usd':round(sum(observed),7) if observed else None,
            'unknown_costs':len(terminal)-len(observed),
            'observed_usd_per_finish':round(sum(observed)/verified, 7) if observed and verified else None}


def _expected(profile, lane, rows, first, now, tz):
    """Compare only past, verified schedule windows. A missing receipt isn't a failed run."""
    schedule = profile.get('schedules', {})
    since = _at(schedule.get('updated_at'))
    if (not since or schedule.get('state') != 'verified' or schedule.get('enabled') is not True
            or schedule.get('timezone_verified') is not True or schedule.get('recurring_requested') is not True):
        return None
    if lane == 'hourly':
        from orientation import local_polling
        local = local_polling(profile)
        if not local.get('enabled'):
            return None
        times, weekdays = local['times'], True
    else:
        if not any(job.get('kind') == 'daily' and (job.get('readback') or {}).get('status')=='ACTIVE'
                   for job in schedule.get('jobs',[]) if isinstance(job,dict)):
            return None
        config = schedule['daily']
        times, weekdays = [config['local_time']], config.get('weekdays_only', True)
    starts = {r['start'].astimezone(tz).date() if lane=='daily'
              else r['start'].astimezone(tz).replace(minute=0, second=0, microsecond=0)
              for r in rows if not r['manual']}
    windows = []
    for offset in range((now.astimezone(tz).date()-first).days+1):
        current = first+timedelta(days=offset)
        if weekdays and current.weekday()>=5:
            continue
        for value in times:
            hour, minute = map(int, value.split(':'))
            slot = datetime(current.year, current.month, current.day, hour, minute, tzinfo=tz)
            if since <= slot and slot + timedelta(hours=1) <= now:
                windows.append(current if lane=='daily' else slot)
    return {'scheduled':len(windows), 'without_start':sum(w not in starts for w in windows)}


def dashboard(folder, *, now=None):
    """Project six weeks from the installation's own receipts, no model or refresh."""
    folder = Path(folder)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    warnings = set()
    profile = {}
    if folder.is_symlink():
        raise ValueError('Unsupported metrics folder')
    try:
        profile = _json(folder.parent/'profile.json')
        schedule = profile.get('schedules',{})
        name = (schedule['timezone'] if schedule.get('timezone_verified') is True else
                profile.get('organization',{}).get('timezone') or 'UTC')
        tz = ZoneInfo(name)
    except (KeyError, ZoneInfoNotFoundError, OSError, ValueError, AttributeError, TypeError):
        name, tz = 'UTC', UTC
        warnings.add('Local time zone unavailable. Using UTC.')
    today = now.astimezone(tz).date()
    first = today-timedelta(days=today.weekday(),weeks=WINDOW_WEEKS-1)
    start = datetime.combine(first, datetime.min.time(), tz)
    result = {'zone':name, 'as_of':now.isoformat(), 'through':today.isoformat(), 'lanes':{}}
    for lane, rows in (('daily', _daily(folder,start,now,warnings)),
                       ('hourly',_hourly(folder,first,today,now,warnings))):
        by_week = defaultdict(list)
        latest = sorted((r for r in rows if start<=r['start']<=now), key=lambda r:r['start'], reverse=True)
        for row in latest:
            day = row['start'].astimezone(tz).date()
            by_week[day-timedelta(days=day.weekday())].append(row)
        weeks = [first+timedelta(weeks=n) for n in range(WINDOW_WEEKS)]
        try:
            expected = _expected(profile,lane,latest,first,now,tz)
        except (TypeError, KeyError, ValueError, AttributeError):
            expected = None
        result['lanes'][lane] = {
            'summary':_stats(latest),
            'weekly':[{'week':w.isoformat(), **_stats(by_week[w])} for w in weeks],
            'schedule':expected,
            'runs':[{**r,'start':r['start'].astimezone(tz).isoformat()} for r in latest]}
    result['warnings'] = sorted(warnings)
    return result


def snapshot(data):
    """Explicit, aggregate-only local export. No person, source, run or installation identifiers."""
    if data['warnings']:
        raise ValueError('Resolve local measurement warnings before exporting trends')
    return {'format':'workbench-timing-1', 'through':data['through'],
            **{lane:{k:data['lanes'][lane][k] for k in ('summary','weekly')} for lane in CATEGORIES}}
