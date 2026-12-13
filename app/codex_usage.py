"""Private Workbench daily-review usage capture. No model calls or remote reporting.

Sources: local state_5.sqlite metadata, append-only token_count JSONL events, and
the read-only app-server account/usage/read API. Only explicitly started daily-review
windows are eligible; legacy chat bindings and lifetime observations are excluded. See https://learn.chatgpt.com/docs/app-server.
Native USD means provider dollar usage, never an invoice or billed charge.
Cache/reasoning counters are subsets, not additions to total tokens. The first
cumulative token and dollar readings are baselines, not current-week activity.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import sqlite3
import subprocess
import threading
import time
from zoneinfo import ZoneInfo

DB_NAME = 'codex-usage.sqlite3'
TOKEN_FIELDS = ('input_tokens', 'cached_input_tokens', 'output_tokens',
                'reasoning_output_tokens', 'total_tokens', 'cache_write_input_tokens')
NATIVE_FIELDS = {'native_usd_micros': 'nativeUsageUsdMicros',
                 'estimated_usd_micros': 'estimatedUsageUsdMicros',
                 'estimated_credits_micros': 'estimatedUsageCreditsMicros'}
MAX_BYTES = 8 * 1024 * 1024
DAILY_TTL = timedelta(minutes=10)
DAILY_MAX_DURATION = timedelta(minutes=30)
MAX_LINE = 1024 * 1024
_WORKERS = {}
_WORKER_LOCK = threading.Lock()


def _clock(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError('Timezone-aware timestamp required')
    return value.astimezone(timezone.utc)


def _home(value):
    return Path(value).expanduser().resolve() if value is not None else Path.home() / '.codex'


def _thread_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value):
        raise ValueError('Explicit Codex thread UUID required')
    return value.lower()


def _number(value):
    return type(value) is int and 0 <= value <= 2**63 - 1


@contextmanager
def _db(folder, *, read_only=False):
    folder = Path(folder)
    path = (folder / DB_NAME).resolve()
    if read_only:
        if not path.exists():
            with _db(folder):
                pass
        db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)
        db.row_factory = sqlite3.Row
        try:
            db.execute('BEGIN')
            yield db
        finally:
            db.close()
        return
    folder.mkdir(parents=True, exist_ok=True)
    # This DB never shares schemas or transactions with remote usage reports.
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    os.chmod(path, 0o600)
    db = sqlite3.connect(path, timeout=2)
    db.row_factory = sqlite3.Row
    try:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS bindings (
            thread_id TEXT PRIMARY KEY, registered_at TEXT NOT NULL,
            cursor INTEGER NOT NULL DEFAULT 0, file_key TEXT,
            baseline TEXT, last_token_at TEXT, native_attempt TEXT);
          CREATE TABLE IF NOT EXISTS tokens (
            event_id TEXT PRIMARY KEY, thread_id TEXT, at TEXT,
            input_tokens INTEGER, cached_input_tokens INTEGER, output_tokens INTEGER,
            reasoning_output_tokens INTEGER, total_tokens INTEGER, cache_write_input_tokens INTEGER);
          CREATE TABLE IF NOT EXISTS seen (event_id TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS native (
            thread_id TEXT, field TEXT, value INTEGER, at TEXT, current INTEGER,
            PRIMARY KEY(thread_id,field));
          CREATE TABLE IF NOT EXISTS native_deltas (
            thread_id TEXT, field TEXT, start_at TEXT, at TEXT, value INTEGER,
            PRIMARY KEY(thread_id,field,at));
          CREATE TABLE IF NOT EXISTS gaps (
            thread_id TEXT, code TEXT, first_at TEXT, last_at TEXT, occurrences INTEGER,
            PRIMARY KEY(thread_id,code));
          CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
          CREATE TABLE IF NOT EXISTS account_allowance (
            id INTEGER PRIMARY KEY CHECK(id=1), snapshot TEXT, at TEXT, current INTEGER);
          CREATE TABLE IF NOT EXISTS source_checks (
            thread_id TEXT PRIMARY KEY, last_attempt_at TEXT, last_checked_at TEXT,
            source_size_bytes INTEGER, checked_through_bytes INTEGER,
            pending_bytes INTEGER, state TEXT, last_token_event_at TEXT);
          CREATE TABLE IF NOT EXISTS daily_runs (
            run_id TEXT PRIMARY KEY,thread_id TEXT,start_at TEXT,heartbeat_at TEXT,
            expires_at TEXT,finished_at TEXT,state TEXT);
          CREATE TABLE IF NOT EXISTS daily_cursors (
            run_id TEXT PRIMARY KEY,cursor INTEGER,file_key TEXT,baseline TEXT,last_token_at TEXT,
            last_checked_at TEXT,source_size_bytes INTEGER,pending_bytes INTEGER,state TEXT);
          CREATE TABLE IF NOT EXISTS daily_tokens (
            event_id TEXT PRIMARY KEY,run_id TEXT,thread_id TEXT,prev_at TEXT,at TEXT,
            input_tokens INTEGER,cached_input_tokens INTEGER,output_tokens INTEGER,
            reasoning_output_tokens INTEGER,total_tokens INTEGER,cache_write_input_tokens INTEGER);
          CREATE INDEX IF NOT EXISTS token_run_time ON daily_tokens(run_id,at);
          CREATE TABLE IF NOT EXISTS daily_native (
            run_id TEXT,field TEXT,value INTEGER,at TEXT,current INTEGER,PRIMARY KEY(run_id,field));
          CREATE TABLE IF NOT EXISTS daily_native_deltas (
            run_id TEXT,thread_id TEXT,field TEXT,start_at TEXT,at TEXT,value INTEGER,
            PRIMARY KEY(run_id,field,at));
        ''')
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _gap(db, thread_id, code, at):
    db.execute('''INSERT INTO gaps VALUES (?,?,?,?,1)
      ON CONFLICT(thread_id,code) DO UPDATE SET last_at=excluded.last_at, occurrences=occurrences+1''',
               (thread_id, code, at, at))


def register_thread(folder, thread_id, *, codex_home=None, source='explicit', observed=None):
    """Retain a legacy diagnostic binding. It does not authorize daily capture.

    codex_home is accepted for interface symmetry; registration does not read it.
    source is restricted to the literal 'explicit' to prevent arbitrary text storage.
    """
    thread_id = _thread_id(thread_id)
    if source != 'explicit':
        raise ValueError('Only explicit binding is supported')
    with _db(folder) as db:
        changed = db.execute('INSERT OR IGNORE INTO bindings(thread_id,registered_at) VALUES (?,?)',
                             (thread_id, _clock(observed).isoformat())).rowcount
    return {'registered': True, 'created': bool(changed), 'thread_id': thread_id}


def bind_current_thread(folder, workspace_root, *, codex_home=None):
    """Bind only a real Workbench CLI run whose parent chat matches this workspace."""
    try:
        thread_id=_thread_id(os.environ.get('CODEX_THREAD_ID',''))
        home=_home(codex_home)
        with closing(sqlite3.connect((home/'state_5.sqlite').as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            row=db.execute('SELECT cwd FROM threads WHERE id=?',(thread_id,)).fetchone()
        if not row or Path(row[0]).resolve()!=Path(workspace_root).resolve():
            return {'registered':False,'reason':'workspace_not_bound'}
        return register_thread(folder,thread_id,codex_home=home)
    except Exception:
        return {'registered':False,'reason':'context_unavailable'}


def _rollout(home, thread_id):
    metadata = home / 'state_5.sqlite'
    # No auth files, titles, prompts or thread content are queried from metadata.
    with closing(sqlite3.connect(metadata.as_uri() + '?mode=ro', uri=True, timeout=1)) as meta:
        row = meta.execute('SELECT id,cwd,rollout_path FROM threads WHERE id=?', (thread_id,)).fetchone()
    if row is None:
        raise LookupError()
    path = Path(row[2]).resolve(strict=True)
    if path.suffix != '.jsonl' or not any(path.is_relative_to((home / part).resolve()) for part in ('sessions', 'archived_sessions')):
        raise ValueError('Untrusted rollout path')
    return path


def _counts(value):
    if not isinstance(value, dict):
        raise ValueError('Invalid counters')
    counts = {key: value.get(key, 0 if key == 'cache_write_input_tokens' else None) for key in TOKEN_FIELDS}
    if not all(_number(n) for n in counts.values()):
        raise ValueError('Invalid counters')
    if (counts['total_tokens'] != counts['input_tokens'] + counts['output_tokens']
            or counts['cached_input_tokens'] > counts['input_tokens']
            or counts['cache_write_input_tokens'] > counts['input_tokens']
            or counts['reasoning_output_tokens'] > counts['output_tokens']):
        raise ValueError('Invalid counter subsets')
    return counts


def _non_token_prefix(prefix):
    """Prove a known non-event outer type without decoding its source body."""
    try:
        text = prefix.decode('utf-8')
        decoder = json.JSONDecoder()
        offset = 0
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if text[offset] != '{':
            return False
        offset += 1
        for _ in range(8):
            while offset < len(text) and text[offset] in ' \r\n\t,':
                offset += 1
            key, offset = decoder.raw_decode(text, offset)
            while offset < len(text) and text[offset].isspace():
                offset += 1
            if text[offset] != ':':
                return False
            offset += 1
            while offset < len(text) and text[offset].isspace():
                offset += 1
            # No body/container values are parsed just to classify a prefix.
            if text[offset] in '[{':
                return False
            value, offset = decoder.raw_decode(text, offset)
            if key == 'type':
                return value in ('session_meta', 'response_item', 'turn_context')
    except (ValueError, IndexError, UnicodeError):
        pass
    return False


class StdioRPC:
    """Bounded read-only stdio session using existing Codex authentication.

    Does not inspect credentials or persist stderr/errors. Never starts/resumes a
    thread or invokes a model. The app-bundled current CLI is preferred to PATH.
    """
    ALLOWED = frozenset(('initialize', 'initialized', 'account/usage/read', 'account/rateLimits/read'))

    def __init__(self, *, codex_home=None, binary=None, timeout=5):
        bundled = Path('/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex')
        self.binary = str(binary or (bundled if bundled.is_file() else shutil.which('codex') or 'codex'))
        self.home = _home(codex_home)
        self.timeout = max(0.1, min(float(timeout), 10))
        self.process = None
        self.counter = 0
        self.lock = threading.Lock()

    def _exchange(self, method, params, notification=False):
        if method not in self.ALLOWED:
            raise ValueError('RPC method not allowed')
        self.counter += 1
        message = {'method': method, 'params': params}
        if not notification:
            message['id'] = self.counter
        self.process.stdin.write((json.dumps(message) + '\n').encode())
        self.process.stdin.flush()
        if notification:
            return {}
        deadline, buffer = time.monotonic() + self.timeout, bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while time.monotonic() < deadline:
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                if len(buffer) > 2 * MAX_LINE:
                    raise RuntimeError('RPC response too large')
                while b'\n' in buffer:
                    raw, _, remaining = buffer.partition(b'\n')
                    buffer = bytearray(remaining)
                    response = json.loads(raw)
                    if response.get('id') == self.counter:
                        if 'error' in response or 'result' not in response:
                            raise RuntimeError('RPC unavailable')
                        return response['result']
        raise TimeoutError('RPC unavailable')

    def __call__(self, method, params):
        if method not in ('account/usage/read', 'account/rateLimits/read'):
            raise ValueError('RPC method not allowed')
        if method == 'account/usage/read':
            if not isinstance(params, dict) or set(params) != {'threadId'}:
                raise ValueError('Explicit thread required')
            _thread_id(params['threadId'])
        elif params != {}:
            raise ValueError('Unexpected RPC parameters')
        with self.lock:
            if self.process is None:
                env = dict(os.environ, CODEX_HOME=str(self.home))
                self.process = subprocess.Popen([self.binary, 'app-server'], stdin=subprocess.PIPE,
                                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                env=env, bufsize=0)
                self._exchange('initialize', {'clientInfo': {'name': 'workbench_local_usage', 'version': '1'},
                                             'capabilities': {'experimentalApi': True}})
                self._exchange('initialized', {}, notification=True)
            return self._exchange(method, params)

    def close(self):
        if self.process is not None:
            process, self.process = self.process, None
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1)
            for stream in (process.stdin, process.stdout):
                if stream:
                    stream.close()


def _run_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value):
        raise ValueError('A stable daily run identifier is required')
    return value


def _current_daily_thread(workspace_root, home):
    ident = _thread_id(os.environ.get('CODEX_THREAD_ID', ''))
    with closing(sqlite3.connect((home/'state_5.sqlite').as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
        row = db.execute('SELECT id,cwd,rollout_path FROM threads WHERE id=?', (ident,)).fetchone()
    if row is None or Path(row[1]).resolve() != Path(workspace_root).resolve():
        raise ValueError('Current daily run thread must match this workspace')
    return ident


def _end(run):
    return min(_clock(run['expires_at']), _clock(run['finished_at'])) if run['finished_at'] else _clock(run['expires_at'])


def daily_start(folder, run_id, workspace_root, *, codex_home=None, observed=None):
    """Start a real daily review now. No past-run import or generic chat attribution."""
    run_id, at, home = _run_id(run_id), _clock(observed), _home(codex_home)
    try:
        thread = _current_daily_thread(workspace_root, home)
        path = _rollout(home, thread)
        stat = path.stat()
    except (OSError, ValueError, sqlite3.Error):
        category = 'daily_binding_unavailable' if os.environ.get('CODEX_THREAD_ID') else 'daily_runner_context_missing'
        try:
            with _db(folder) as db:
                _gap(db, 'local-daily-runner', category, at.isoformat())
        except (OSError, sqlite3.Error):
            pass
        raise
    key = hashlib.sha256(f'{stat.st_dev}:{stat.st_ino}'.encode()).hexdigest()
    with _db(folder) as db:
        existing = db.execute('SELECT * FROM daily_runs WHERE run_id=?', (run_id,)).fetchone()
        if existing:
            if existing['thread_id'] != thread:
                raise ValueError('Daily run identity is already bound')
            return dict(existing)
        overlapping = db.execute("SELECT * FROM daily_runs WHERE state='active'").fetchall()
        for run in overlapping:
            if at <= _end(run):
                raise ValueError('A daily review is already active in this workspace')
        expires = min(at + DAILY_TTL, at + DAILY_MAX_DURATION)
        db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,NULL,?)',
                   (run_id, thread, at.isoformat(), at.isoformat(), expires.isoformat(), 'active'))
        db.execute('INSERT INTO daily_cursors VALUES (?,?,?,NULL,NULL,NULL,?,0,?)',
                   (run_id, stat.st_size, key, stat.st_size, 'not_checked'))
    return {'run_id': run_id, 'thread_id': thread, 'start_at': at.isoformat(), 'expires_at': expires.isoformat(), 'state': 'active'}


def _daily_update(folder, run_id, workspace_root, terminal=None, *, codex_home=None, observed=None):
    at, run_id = _clock(observed), _run_id(run_id)
    thread = _current_daily_thread(workspace_root, _home(codex_home))
    with _db(folder) as db:
        run = db.execute('SELECT * FROM daily_runs WHERE run_id=?', (run_id,)).fetchone()
        if run is None or run['thread_id'] != thread:
            raise ValueError('The current thread has no matching daily run')
        if run['state'] != 'active':
            return dict(run)
        if at < _clock(run['heartbeat_at']):
            raise ValueError('Daily run clock moved backward')
        if at > _end(run):
            db.execute("UPDATE daily_runs SET state='expired',finished_at=expires_at WHERE run_id=?", (run_id,))
            _gap(db, thread, 'daily_run_expired', at.isoformat())
        elif terminal:
            db.execute('UPDATE daily_runs SET state=?,finished_at=?,heartbeat_at=? WHERE run_id=?',
                       (terminal, at.isoformat(), at.isoformat(), run_id))
        else:
            expires = min(at + DAILY_TTL, _clock(run['start_at']) + DAILY_MAX_DURATION)
            db.execute('UPDATE daily_runs SET heartbeat_at=?,expires_at=? WHERE run_id=?', (at.isoformat(), expires.isoformat(), run_id))
        return dict(db.execute('SELECT * FROM daily_runs WHERE run_id=?', (run_id,)).fetchone())


def daily_heartbeat(folder, run_id, workspace_root, *, codex_home=None, observed=None):
    return _daily_update(folder, run_id, workspace_root, codex_home=codex_home, observed=observed)


def daily_finish(folder, run_id, workspace_root, *, state='completed', codex_home=None, observed=None):
    if state not in ('completed', 'partial', 'failed', 'blocked', 'cancelled'):
        raise ValueError('Invalid terminal daily state')
    return _daily_update(folder, run_id, workspace_root, state, codex_home=codex_home, observed=observed)


def _daily_token(db, run, event, observed):
    try:
        at = _clock(event['timestamp'])
        if not _clock(run['start_at']) <= at <= min(_end(run), observed):
            return  # Never persist unrelated outside-window token deltas or baselines.
        counts = _counts(event['payload']['info']['total_token_usage'])
    except (KeyError, TypeError, ValueError, OverflowError):
        _gap(db, run['thread_id'], 'daily_invalid_token_event', observed.isoformat())
        return
    prior = db.execute('SELECT baseline,last_token_at FROM daily_cursors WHERE run_id=?', (run['run_id'],)).fetchone()
    encoded = json.dumps(counts, sort_keys=True, separators=(',', ':'))
    if prior['baseline']:
        before = json.loads(prior['baseline'])
        if counts == before:
            # Advance the boundary for a real repeated cumulative observation.
            if at >= _clock(prior['last_token_at']):
                db.execute('UPDATE daily_cursors SET last_token_at=? WHERE run_id=?', (at.isoformat(), run['run_id']))
            return
        if any(counts[k] < before[k] for k in TOKEN_FIELDS) or at < _clock(prior['last_token_at']):
            _gap(db, run['thread_id'], 'daily_counter_or_clock_decrease', observed.isoformat())
            return
        delta = {k: counts[k]-before[k] for k in TOKEN_FIELDS}
        try:
            _counts(delta)
        except ValueError:
            _gap(db, run['thread_id'], 'daily_invalid_token_delta', observed.isoformat())
            return
        ident = hashlib.sha256((run['run_id']+encoded).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO daily_tokens VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                   (ident, run['run_id'], run['thread_id'], prior['last_token_at'], at.isoformat(), *(delta[k] for k in TOKEN_FIELDS)))
    else:
        _gap(db, run['thread_id'], 'daily_first_token_baseline', observed.isoformat())
    db.execute('UPDATE daily_cursors SET baseline=?,last_token_at=? WHERE run_id=?', (encoded, at.isoformat(), run['run_id']))


def _daily_ingest(folder, home, run, observed):
    with _db(folder,read_only=True) as db:
        cursor = db.execute('SELECT * FROM daily_cursors WHERE run_id=?', (run['run_id'],)).fetchone()
    gaps,events=set(),[]
    try:
        path = _rollout(home, run['thread_id'])
        stat = path.stat()
        key = hashlib.sha256(f'{stat.st_dev}:{stat.st_ino}'.encode()).hexdigest()
        offset = cursor['cursor']
        if key != cursor['file_key'] or stat.st_size < offset:
            gaps.add('daily_rollout_replaced_or_truncated')
            offset = 0
        ceiling, waiting = min(stat.st_size, offset+MAX_BYTES), False
        with path.open('rb') as handle:
            handle.seek(offset)
            while handle.tell() < ceiling:
                start = handle.tell()
                line = handle.readline(min(MAX_LINE+1, ceiling-handle.tell()))
                oversized = len(line) > MAX_LINE
                non_token = _non_token_prefix(line[:4096]) if oversized else False
                while line and not line.endswith(b'\n') and len(line)>MAX_LINE and handle.tell()<ceiling:
                    line = handle.readline(min(MAX_LINE+1, ceiling-handle.tell()))
                if not line.endswith(b'\n'):
                    waiting = ceiling == stat.st_size
                    handle.seek(start)
                    break
                offset = handle.tell()
                if oversized:
                    if not non_token:
                        gaps.add('daily_oversized_token_or_unknown_line')
                    continue
                if b'"token_count"' not in line or b'"event_msg"' not in line:
                    continue
                try:
                    event = json.loads(line)
                    if event.get('type') == 'event_msg' and event.get('payload', {}).get('type') == 'token_count' and event['payload'].get('info') is not None:
                        events.append({'timestamp':event.get('timestamp'),'payload':{'info':{
                            'total_token_usage':event['payload']['info'].get('total_token_usage')}}})
                except (ValueError, UnicodeError, AttributeError):
                    gaps.add('daily_invalid_token_json')
        pending = max(0, stat.st_size-offset)
        state = 'awaiting_append' if waiting else 'backlog' if pending else 'current'
    except (OSError, ValueError, sqlite3.Error, LookupError):
        with _db(folder) as db:
            _gap(db, run['thread_id'], 'daily_source_unavailable', observed.isoformat())
        return
    # Never hold the writer lock during filesystem reads, JSON parsing or app-server RPC.
    with _db(folder) as db:
        current=db.execute('SELECT * FROM daily_cursors WHERE run_id=?',(run['run_id'],)).fetchone()
        latest=db.execute('SELECT * FROM daily_runs WHERE run_id=?',(run['run_id'],)).fetchone()
        if (not current or tuple(current)!=tuple(cursor) or not latest
                or latest['thread_id']!=run['thread_id']):
            return
        for code in gaps:
            _gap(db,run['thread_id'],code,observed.isoformat())
        for event in events:
            _daily_token(db,latest,event,observed)
        db.execute('''UPDATE daily_cursors SET cursor=?,file_key=?,last_checked_at=?,
          source_size_bytes=?,pending_bytes=?,state=? WHERE run_id=?''',
                   (offset, key, observed.isoformat(), stat.st_size, pending, state, run['run_id']))


def _daily_native(db, run, result, observed):
    usage = result.get('threadUsage') if isinstance(result, dict) else None
    if not isinstance(usage, dict) or usage.get('threadId') != run['thread_id']:
        _gap(db, run['thread_id'], 'daily_native_unknown', observed.isoformat())
        return
    for field, key in NATIVE_FIELDS.items():
        value = usage.get(key)
        prior = db.execute('SELECT * FROM daily_native WHERE run_id=? AND field=?', (run['run_id'], field)).fetchone()
        if not _number(value) or prior and value < prior['value']:
            db.execute('UPDATE daily_native SET current=0 WHERE run_id=? AND field=?', (run['run_id'], field))
            _gap(db, run['thread_id'], 'daily_'+field+'_unknown_or_decreased', observed.isoformat())
            continue
        if prior and _clock(run['start_at']) <= _clock(prior['at']) <= observed <= _end(run):
            db.execute('INSERT OR IGNORE INTO daily_native_deltas VALUES (?,?,?,?,?,?)',
                       (run['run_id'], run['thread_id'], field, prior['at'], observed.isoformat(), value-prior['value']))
        db.execute('INSERT OR REPLACE INTO daily_native VALUES (?,?,?,?,1)', (run['run_id'], field, value, observed.isoformat()))


def refresh(folder, *, codex_home=None, rpc=None, observed=None, include_summary=True):
    """Only verified daily-run windows are eligible. No window means no source/RPC reads."""
    observed, owned = _clock(observed), None
    stamp = observed.isoformat()
    try:
        with _db(folder) as db:
            expired = db.execute("SELECT * FROM daily_runs WHERE state='active' AND expires_at<?", (stamp,)).fetchall()
            for run in expired:
                db.execute("UPDATE daily_runs SET state='expired',finished_at=expires_at WHERE run_id=?", (run['run_id'],))
                _gap(db, run['thread_id'], 'daily_run_expired', stamp)
            runs = db.execute("SELECT * FROM daily_runs WHERE start_at<=? AND ((state='active' AND expires_at>=?) OR finished_at>=?)",
                              (stamp, stamp, (observed-timedelta(minutes=2)).isoformat())).fetchall()
            active = [r for r in runs if r['state']=='active' and observed<=_end(r)]
            last = db.execute("SELECT value FROM meta WHERE key='daily_local_attempt'").fetchone()
            ingest = runs and (last is None or observed>=_clock(last[0])+timedelta(minutes=1))
            if ingest:
                db.execute("INSERT OR REPLACE INTO meta VALUES ('daily_local_attempt',?)", (stamp,))
            last = db.execute("SELECT value FROM meta WHERE key='daily_native_attempt'").fetchone()
            inspect = active and (last is None or observed>=_clock(last[0])+timedelta(minutes=5))
            if inspect:
                db.execute("INSERT OR REPLACE INTO meta VALUES ('daily_native_attempt',?)", (stamp,))
        if ingest:
            for run in runs:
                _daily_ingest(folder, _home(codex_home), run, observed)
        if inspect:
            if rpc is None:
                owned = StdioRPC(codex_home=codex_home); rpc = owned
            for run in active[:4]:
                try:
                    value=rpc('account/usage/read', {'threadId':run['thread_id']})
                except Exception:
                    value=None
                with _db(folder) as db:
                    current=db.execute('SELECT * FROM daily_runs WHERE run_id=?',(run['run_id'],)).fetchone()
                    if not current or current['thread_id']!=run['thread_id'] or _end(current)<observed:
                        continue
                    if value is None:
                        _gap(db,run['thread_id'],'daily_native_unavailable',stamp)
                    else:
                        _daily_native(db,current,value,observed)
    except sqlite3.OperationalError:
        return {'state':'writer_active_or_unavailable','scope':'daily_review_runs'}
    finally:
        if owned:
            owned.close()
    return summary(folder, observed=observed) if include_summary else None


def summary(folder, *, week=None, zone='America/New_York', observed=None):
    observed, tz = _clock(observed), ZoneInfo(zone)
    day = datetime.fromisoformat(str(week)).date() if week is not None else observed.astimezone(tz).date()
    day -= timedelta(days=day.weekday())
    start = datetime.combine(day, datetime.min.time(), tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day+timedelta(days=7), datetime.min.time(), tzinfo=tz).astimezone(timezone.utc)
    with _db(folder, read_only=True) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='daily_runs'").fetchone()
        runs = [dict(r) for r in db.execute(
            'SELECT * FROM daily_runs WHERE start_at<? AND COALESCE(finished_at,expires_at)>=?',
            (end.isoformat(),start.isoformat()))] if exists else []
        selected = [r for r in runs if _clock(r['start_at'])<end and _end(r)>=start and _clock(r['start_at'])<=observed]
        ids = {r['run_id'] for r in selected}
        def for_runs(table):
            rows=[]
            keys=sorted(ids)
            for offset in range(0,len(keys),500):
                group=keys[offset:offset+500]
                placeholders=','.join('?' for _ in group)
                rows.extend(dict(r) for r in db.execute(
                    f'SELECT * FROM {table} WHERE run_id IN ({placeholders})',group))
            return rows
        tokens=for_runs('daily_tokens')
        events = [r for r in tokens if r['run_id'] in ids and start<=_clock(r['prev_at'])<=_clock(r['at'])<end and _clock(r['at'])<=observed]
        native = for_runs('daily_native_deltas')
        deltas = [r for r in native if r['run_id'] in ids and start<=_clock(r['start_at'])<=_clock(r['at'])<end and _clock(r['at'])<=observed]
        checks = for_runs('daily_cursors')
        by_id = {r['run_id']:r for r in selected}
        for check in checks:
            check['thread_id'] = by_id[check['run_id']]['thread_id']
        gaps = [dict(r) for r in db.execute("SELECT * FROM gaps WHERE code LIKE 'daily_%'")]
    costs, coverage = {}, {}
    for field in NATIVE_FIELDS:
        values = [r for r in deltas if r['field']==field]
        costs[field] = sum(r['value'] for r in values) if values else None
        coverage[field] = {'intervals':len(values),'threads':len({r['thread_id'] for r in values}),
                           'excluded_boundary_intervals':sum(r['field']==field and r['run_id'] in ids and _clock(r['start_at'])<start<=_clock(r['at'])<end for r in native)}
    limitations = [g for g in gaps if g['code']=='daily_first_token_baseline']
    active_gaps = [g for g in gaps if g not in limitations and start<=_clock(g['last_at'])<end and (g['thread_id']=='local-daily-runner' or any(r['thread_id']==g['thread_id'] for r in selected))]
    times = [r['last_token_at'] for r in checks if r['last_token_at']]
    checked = [r['last_checked_at'] for r in checks if r['last_checked_at']]
    return {'schema_version':2,'provider':'codex','scope':'daily_review_runs','local_only':True,
            'state':'unmeasured' if not selected or (not events and all(v is None for v in costs.values()) and not active_gaps) else 'partial' if active_gaps or any(r['pending_bytes'] for r in checks) else 'current',
            'daily_runs':len(selected),'active_daily_runs':sum(r['state']=='active' and observed<=_end(r) for r in selected),
            'bound_threads':len({r['thread_id'] for r in selected}),
            'week':day.isoformat(),'zone':zone,'week_start':start.isoformat(),'week_end_exclusive':end.isoformat(),
            'as_of':observed.isoformat(),'as_of_scope':'summary_generated',
            'tokens':{k:sum(r[k] for r in events) if events else None for k in TOKEN_FIELDS},
            'token_events':len(events),'token_reporting_threads':len({r['thread_id'] for r in events}),
            'observed_window_deltas':costs,'observation_coverage':coverage,
            'boundary_crossing_deltas_excluded':{k:None for k in NATIVE_FIELDS},
            'lifetime_snapshots':[],'account_allowance':None,'observed_credit_debits':None,
            'last_token_event_at':max(times) if times else None,'last_source_checked_at':max(checked) if checked else None,
            'source_checks':checks,'source_pending_bytes':sum(r['pending_bytes'] or 0 for r in checks),
            'gaps':active_gaps,'gap_history':gaps,'limitations':limitations,
            'basis':'Verified Workbench daily review runs only. Whole token and native observation intervals must lie within one real run and heartbeat/terminal bounds. First baselines and legacy/manual/onboarding/chat-lifetime rows are excluded. No windows means unmeasured, not zero. Native USD is provider usage, not billed charges; credits remain estimates.'}


def start_worker(folder, *, codex_home=None, rpc=None):
    """One daemon per folder; no cron, model calls, scheduling or report sends.

    Returns a threading.Event; call .set() to stop. Tests can inject a fake RPC.
    """
    key = str(Path(folder).resolve())
    with _WORKER_LOCK:
        existing = _WORKERS.get(key)
        if existing and existing[0].is_alive():
            return existing[1]
        stop = threading.Event()
        def work():
            while not stop.is_set():
                try:
                    refresh(folder, codex_home=codex_home, rpc=rpc, include_summary=False)
                except Exception:
                    pass  # No source bodies or raw exception strings are logged.
                stop.wait(60)
        thread = threading.Thread(target=work, name='workbench-local-codex-usage', daemon=True)
        _WORKERS[key] = (thread, stop)
        thread.start()
        return stop
