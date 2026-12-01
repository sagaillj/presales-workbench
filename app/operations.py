"""Local, content-free operation events and explicit aggregate usage exports.

No provider access, background worker, sending, billing inference or task writes.
SQLite transactions make retries idempotent and reject changed receipt identities.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import uuid
from decimal import Decimal
from contextlib import contextmanager
from functools import wraps
from zoneinfo import ZoneInfo

WORKFLOWS = {'slack_review', 'onboarding'}
PHASES = {'review', 'discovery', 'read', 'reconcile', 'final_delta', 'setup', 'orientation', 'import'}
STATES = {'started', 'heartbeat', 'completed', 'partial', 'failed', 'blocked'}
GATES = {'source_coverage', 'final_delta', 'unread_preserved', 'completed_work_preserved', 'latest_replies_checked'}
METRICS = {'input_tokens', 'output_tokens', 'tool_calls', 'pages_read', 'codex_credits', 'billed_usd', 'human_interventions', 'maintenance_minutes'}
COUNTERS = {'input_tokens', 'output_tokens', 'tool_calls', 'pages_read', 'human_interventions'}
HASH = re.compile(r'[a-f0-9]{64}')


def digest(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def canonical_json(value):
    """Stable JSON for this bounded schema, matching the receiver's JSON numbers."""
    if value is None or type(value) in {str, bool, int}:
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError('Nonfinite JSON number')
        if value == 0:
            return '0'
        if 1e-6 <= abs(value) < 1e21:
            result = format(Decimal(str(value)), 'f')
            return result.rstrip('0').rstrip('.') if '.' in result else result
        return re.sub(r'e([+-])0+(\d+)$', r'e\1\2', str(value))
    if isinstance(value, list):
        return '['+','.join(canonical_json(v) for v in value)+']'
    if isinstance(value, dict):
        return '{'+','.join(canonical_json(k)+':'+canonical_json(value[k]) for k in sorted(value))+'}'
    raise ValueError('Unsupported canonical JSON value')


def clock(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('Operation clocks require a time zone')
    return result.astimezone(timezone.utc)


def now():
    return datetime.now(timezone.utc)


def number(value, integer=False):
    return value is None or (type(value) in ({int} if integer else {int, float}) and math.isfinite(value) and 0 <= value <= 10**12)


@contextmanager
def connect(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/'operations.sqlite3'
    if folder.is_symlink() or path.is_symlink():
        raise ValueError('Operation storage cannot be a symlink')
    db = sqlite3.connect(path, timeout=5)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, attempt TEXT, at TEXT, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)')
            yield db
    finally:
        db.close()


def validate(event, observed=None):
    fields = {'schema_version', 'event_id', 'run_id', 'attempt_id', 'workflow', 'phase', 'state', 'at', 'version', 'metrics', 'gates', 'evidence_kind'}
    if not isinstance(event, dict) or set(event) != fields or event['schema_version'] != 1:
        raise ValueError('Use the exact content-free operation event schema')
    if any(not isinstance(event[k], str) or not HASH.fullmatch(event[k]) for k in ['event_id', 'run_id', 'attempt_id']):
        raise ValueError('Operation identities must be opaque SHA256 values')
    if event['workflow'] not in WORKFLOWS or event['phase'] not in PHASES or event['state'] not in STATES:
        raise ValueError('Unknown operation workflow, phase or state')
    if event['evidence_kind'] not in {'runtime', 'saved_receipt'}:
        raise ValueError('Identify runtime or saved-receipt evidence')
    if not isinstance(event['version'], str) or not re.fullmatch(r'(?:unknown|\d{1,8}\.\d{1,8}\.\d{1,8})', event['version']):
        raise ValueError('Use a numeric release or unknown')
    if clock(event['at']) > (observed or now()) + timedelta(seconds=5):
        raise ValueError('Future operation clocks are invalid')
    for key, allowed in [('metrics', METRICS), ('gates', GATES)]:
        if not isinstance(event[key], dict) or set(event[key]) - allowed:
            raise ValueError('Unknown operation field; source content is forbidden')
    if any(not number(v, k in COUNTERS) for k, v in event['metrics'].items()):
        raise ValueError('Usage must be finite nonnegative observed numbers or null')
    if any(v is not None and type(v) is not bool for v in event['gates'].values()):
        raise ValueError('Quality gates must be true, false or unknown')
    if event['state'] in {'started', 'heartbeat'} and event['metrics']:
        raise ValueError('Record nonoverlapping usage once on a terminal attempt')
    return event


def event(run, attempt, workflow, phase, state, at, version='unknown', metrics=None, gates=None, evidence_kind='runtime'):
    # Caller identities may be private. Only hashes enter the database.
    result = dict(schema_version=1, run_id=digest(run), attempt_id=digest(attempt), workflow=workflow,
                  phase=phase, state=state, at=clock(at).isoformat(), version=version,
                  metrics=metrics or {}, gates=gates or {}, evidence_kind=evidence_kind)
    result['event_id'] = digest([result['attempt_id'], state, result['at']])
    return validate(result)


def record_many(folder, events):
    for row in events:
        validate(row)
    with connect(folder) as db:
        for row in events:
            raw = json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)
            old = db.execute('SELECT payload FROM events WHERE id=?', (row['event_id'],)).fetchone()
            if old:
                if old[0] != raw:
                    raise ValueError('An existing operation receipt changed; history preserved')
                continue
            previous = [json.loads(r[0]) for r in db.execute('SELECT payload FROM events WHERE attempt=? ORDER BY at,rowid', (row['attempt_id'],))]
            if previous:
                if any(any(p[k] != row[k] for k in ['run_id', 'workflow', 'phase', 'version', 'evidence_kind']) for p in previous):
                    raise ValueError('Attempt identity changed')
                if any(p['state'] not in {'started', 'heartbeat'} for p in previous) or clock(row['at']) < clock(previous[-1]['at']):
                    raise ValueError('A terminal or newer attempt cannot be replayed')
            elif row['state'] == 'heartbeat':
                raise ValueError('Heartbeat needs a recorded start')
            db.execute('INSERT INTO events VALUES (?,?,?,?)', (row['event_id'], row['attempt_id'], row['at'], raw))


def rows(folder):
    if not (Path(folder)/'operations.sqlite3').exists():
        return []
    with connect(folder) as db:
        result = [json.loads(r[0]) for r in db.execute('SELECT payload FROM events ORDER BY at,rowid')]
    for row in result:
        validate(row)
    return result


def health(folder, observed=None):
    observed = observed or now()
    attempts = {}
    all_rows = rows(folder)
    for row in all_rows:
        key = row['attempt_id']
        attempts.setdefault(key, {'started_at': row['at']})
        attempts[key].update(row)
    for row in attempts.values():
        age = max(0, (observed-clock(row['at'])).total_seconds())
        row['seconds_since_event'] = round(age)
        row['elapsed_seconds'] = round(max(0, (clock(row['at'])-clock(row['started_at'])).total_seconds()), 2) if row['state'] not in {'started', 'heartbeat'} else None
        row['attention'] = 'heartbeat_overdue' if row['state'] in {'started', 'heartbeat'} and age > 900 else 'needs_attention' if row['state'] in {'failed', 'partial', 'blocked'} else 'none'
        row['coverage_verified'] = row['workflow'] == 'slack_review' and row['phase'] == 'review' and row['state'] == 'completed' and all(row['gates'].get(k) is True for k in GATES)
    recent = sorted(attempts.values(), key=lambda r: r['at'], reverse=True)
    return {'schema_version': 1, 'observed_at': observed.isoformat(), 'recorded_events': len(all_rows),
            'logging_warning': (Path(folder)/'operations-warning.json').exists(),
            'attempts': recent[:100], 'total_attempts': len(recent),
            'attention_count': sum(r['attention'] != 'none' for r in recent),
            'monitoring': 'Checked on page refresh and existing reviews; no background watchdog or new schedule.',
            'heartbeat_note': 'Overdue means no recent saved heartbeat, not a proven failed execution.',
            'history_limit': 100, 'external_transmission': False}


def sync_candidates(folder, candidates):
    """Use the recovery adapter's validated actual clocks and owner binding."""
    additions = []
    for candidate in candidates:
        row = candidate['outcomes'].get('slack')
        if not row:
            continue
        state = row.get('state', row.get('status'))
        mapped = 'failed' if state in {'failed', 'error', 'stalled'} else 'completed' if state in {'complete', 'completed', 'success', 'succeeded', 'verified_complete', 'verified_bounded', 'recovered'} else 'partial'
        attempt = [candidate['id'], 'slack']
        additions += [event(candidate['run_id'], attempt, 'slack_review', 'review', 'started', candidate['started_at'], candidate['version'], evidence_kind='saved_receipt'),
                      event(candidate['run_id'], attempt, 'slack_review', 'review', mapped, candidate['completed_at'], candidate['version'], evidence_kind='saved_receipt')]
    if additions:
        record_many(folder, additions)


def best_effort_record(folder, additions):
    """Observability must not turn a successful source/task save into a failure."""
    try:
        record_many(folder, additions)
        return True
    except (OSError, ValueError, sqlite3.Error):
        # No source errors/bodies in diagnostics. Remains visible on the next read.
        record_warning(folder)
        return False


def record_warning(folder):
    try:
        (Path(folder)/'operations-warning.json').write_text(json.dumps({'state': 'logging_unavailable', 'observed_at': now().isoformat()}))
    except OSError:
        pass


def instrument(workflow, phase):
    def decorate(function):
        @wraps(function)
        def run(store, *args, **kwargs):
            if store.mode != 'personal':
                return function(store, *args, **kwargs)
            ident = str(uuid.uuid4())
            version_path = store.root/'VERSION'
            version = version_path.read_text().strip() if version_path.exists() else 'unknown'
            start = now().isoformat()
            best_effort_record(store.folder, [event(ident, ident, workflow, phase, 'started', start, version)])
            try:
                result = function(store, *args, **kwargs)
            except BaseException:
                best_effort_record(store.folder, [event(ident, ident, workflow, phase, 'failed', now().isoformat(), version)])
                raise
            best_effort_record(store.folder, [event(ident, ident, workflow, phase, 'completed', now().isoformat(), version)])
            return result
        return run
    return decorate


def usage_report(folder, progress, version, zone='UTC', observed=None):
    from time_savings import savings_summary
    observed = observed or now()
    local = observed.astimezone(ZoneInfo(zone))
    monday = local.date()-timedelta(days=local.weekday())
    start = datetime.combine(monday, datetime.min.time(), ZoneInfo(zone)).astimezone(timezone.utc)
    end = datetime.combine(monday+timedelta(days=7), datetime.min.time(), ZoneInfo(zone)).astimezone(timezone.utc)
    with connect(folder) as db:
        db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('installation', str(uuid.uuid4())))
        installation = db.execute('SELECT value FROM meta WHERE key=?', ('installation',)).fetchone()[0]
    selected = [r for r in rows(folder) if start <= clock(r['at']) <= observed and clock(r['at']) < end and r['state'] not in {'started', 'heartbeat'}]
    # A new attempt is a real operation, never a task completion or a person.
    metrics = {}
    for key in METRICS:
        known = [r['metrics'].get(key) for r in selected if r['metrics'].get(key) is not None]
        metrics[key] = {'known_total': sum(known) if known else None, 'observed_attempts': len(known), 'eligible_attempts': len(selected)}
    eligible_progress = {key: row for key, row in progress.get('tasks', {}).items()
        if isinstance(row, dict) and row.get('completion_kind') not in {'orientation', 'accept_recommendation'}
        and row.get('task_snapshot', {}).get('completion_kind') not in {'orientation', 'accept_recommendation'}}
    savings = savings_summary({'tasks': eligible_progress}, observed, zone)['week']
    tasks = []
    for row in progress.get('tasks', {}).values():
        if not isinstance(row, dict) or not row.get('done') or row.get('completion_kind') in {'orientation', 'accept_recommendation'} or row.get('task_snapshot', {}).get('completion_kind') in {'orientation', 'accept_recommendation'}:
            continue
        try:
            if start <= clock(row['updated_at']) <= observed and clock(row['updated_at']) < end:
                tasks.append(row)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    report = {'schema_version': 1, 'kind': 'workbench_aggregate_usage', 'installation': digest(installation),
              'week': monday.isoformat(), 'timezone': zone, 'observed_at': observed.isoformat(), 'version': version,
              'tasks_completed_user_reported': len(tasks), 'hours_saved_estimated_low': savings['hours_low'],
              'hours_saved_estimated_high': savings['hours_high'], 'hours_saved_measured': None,
              'operations': len(selected), 'failed_operations': sum(r['state'] == 'failed' for r in selected),
              'partial_operations': sum(r['state'] in {'partial', 'blocked'} for r in selected),
              'metrics': metrics, 'measurement_basis': 'local_observations_and_user_reported_completions_v1'}
    report['report_id'] = digest(report)
    return report
