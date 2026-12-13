"""Private, content-free timings and admission limits for daily review reads."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time

TARGET, RUN_LIMIT, LANE_LIMIT, READ_LIMIT = 600, 3600, 900, 300
CLOSEOUT_RESERVE = 180
NORMAL_INTAKE = 27 * 60
FINAL_LANES = {'final-slack','final-gmail','closeout'}
REASONS = ('sign_in','permission','throttled','timeout','transient','unverified','unsafe')
RETRYABLE = {'throttled','timeout','transient'}
MAX_RETRIES = 2
LANES = ('slack', 'gmail', 'calendar', 'drive', 'hubspot', 'wispr', 'hex',
         'assignments', 'calls', 'final-slack', 'final-gmail', 'closeout')
ROUTES = ('connector', 'local', 'computer', 'reused')
STATES = ('completed', 'partial', 'blocked', 'failed', 'timed_out')


def database(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'review-trace.sqlite3', isolation_level='IMMEDIATE', timeout=4)
    db.row_factory = sqlite3.Row
    db.executescript("""
      CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started REAL, finished REAL, state TEXT);
      CREATE TABLE IF NOT EXISTS reads (id INTEGER PRIMARY KEY, run TEXT, lane TEXT, route TEXT,
        kind TEXT, started REAL, deadline REAL, finished REAL, state TEXT);
      CREATE INDEX IF NOT EXISTS reads_run_lane ON reads(run, lane);
      CREATE TABLE IF NOT EXISTS issues (ticket INTEGER PRIMARY KEY, reason TEXT, next_at REAL);
      CREATE TABLE IF NOT EXISTS retries (ticket INTEGER PRIMARY KEY, original INTEGER UNIQUE);
    """)
    return db


def _unresolved(db, run):
    # Only the leaf of each chain determines whether its exact read recovered.
    return db.execute("""SELECT 1 FROM reads WHERE run=? AND
        (finished IS NULL OR state!='completed') AND NOT EXISTS
        (SELECT 1 FROM retries WHERE original=reads.id) LIMIT 1""", (run,)).fetchone() is not None


def expire_reads(db, run, at):
    db.execute("""INSERT OR IGNORE INTO issues SELECT id, 'timeout', deadline
                  FROM reads WHERE run=? AND finished IS NULL AND deadline<=?""", (run, at))
    db.execute("""UPDATE reads SET finished=deadline,state='timed_out'
                  WHERE run=? AND finished IS NULL AND deadline<=?""", (run, at))


def repair_depth(db, ticket):
    depth = 0
    while ticket is not None and depth <= MAX_RETRIES:
        row = db.execute('SELECT original FROM retries WHERE ticket=?', (ticket,)).fetchone()
        if not row:
            break
        depth += 1
        ticket = row[0]
    return depth


def unresolved(folder, run):
    """Do not let unrelated successful reads hide an outstanding gap on closeout."""
    path = Path(folder).resolve() / 'review-trace.sqlite3'
    if not path.is_file():
        return False  # Legacy runs have separate reconciliation evidence.
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
            row = db.execute('SELECT state FROM runs WHERE id=?', (run,)).fetchone()
            return bool(row and (row[0] not in ('running','completed') or _unresolved(db, run)))
    except sqlite3.Error:
        return True


def receipt(folder, action, run, *, lane=None, route=None, kind=None, ticket=None, state=None,
            retry_of=None, reason=None, retry_after=0, now=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,140}', run):
        raise ValueError('Use the saved review run ID')
    at = time.time() if now is None else now
    with closing(database(folder)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if action == 'start':
            db.execute("INSERT OR IGNORE INTO runs VALUES (?, ?, NULL, 'running')", (run, at))
        saved = db.execute('SELECT * FROM runs WHERE id=?', (run,)).fetchone()
        if saved is None:
            raise ValueError('Start the review trace first')
        started, deadline = saved['started'], saved['started'] + RUN_LIMIT
        if action in ('open','audit') and saved['state']=='running':
            expire_reads(db, run, at)
        if action == 'audit' and saved['state']=='running' and at>=deadline:
            db.execute("UPDATE runs SET state='timed_out',finished=? WHERE id=?", (deadline, run))
        if action == 'open':
            if lane not in LANES or route not in ROUTES or kind not in ('search', 'page', 'read', 'reconcile'):
                raise ValueError('Use a supported lane, route and read type')
            anchor = db.execute('SELECT MIN(started) FROM reads WHERE run=? AND lane=?', (run, lane)).fetchone()[0]
            cutoff = deadline if lane in FINAL_LANES else deadline-CLOSEOUT_RESERVE
            if lane not in FINAL_LANES and retry_of is None:
                cutoff = min(cutoff, started+NORMAL_INTAKE)
            expiry = expired_usage_at(folder, run, started, at)
            if at < started or expiry is not None:
                return {'admitted':False,'reason':'inactive_run','deadline_epoch':deadline}
            expires = min(at + READ_LIMIT, cutoff, (at if anchor is None else anchor) + LANE_LIMIT)
            if saved['state'] != 'running' or expires <= at:
                return {'admitted': False, 'reason': 'deadline_or_terminal', 'deadline_epoch': deadline}
            if retry_of is not None:
                issue = db.execute('SELECT reason,next_at FROM issues WHERE ticket=?', (retry_of,)).fetchone()
                valid = db.execute("""SELECT 1 FROM reads WHERE run=? AND id=? AND lane=? AND kind=? AND route=?
                  AND finished<=? AND state!='completed' AND NOT EXISTS
                  (SELECT 1 FROM retries WHERE original=reads.id)""",
                  (run, retry_of, lane, kind, route, at)).fetchone()
                if not valid or repair_depth(db,retry_of)>=MAX_RETRIES:
                    raise ValueError('Only retry the latest unresolved ticket, twice at most')
                if not issue:
                    return {'admitted':False,'reason':'unverified','deadline_epoch':deadline}
                if issue['reason'] not in RETRYABLE:
                    return {'admitted':False,'reason':issue['reason'],'deadline_epoch':deadline}
                if issue and issue['next_at']>at:
                    return {'admitted':False,'reason':'cooldown','retry_after':issue['next_at']-at,
                            'deadline_epoch':expires}
            key = db.execute("INSERT INTO reads VALUES (NULL, ?, ?, ?, ?, ?, ?, NULL, 'running')",
                             (run, lane, route, kind, at, expires)).lastrowid
            if retry_of is not None:
                db.execute('INSERT INTO retries VALUES (?,?)', (key, retry_of))
            return {'admitted': True, 'ticket': key, 'timeout_ms': int((expires-at)*1000),
                    'deadline_epoch': expires}
        if action == 'finish':
            if state not in STATES or (state=='completed' and reason is not None):
                raise ValueError('Use an observed terminal read state')
            row = db.execute('SELECT * FROM reads WHERE run=? AND id=?', (run, ticket)).fetchone()
            if row is None:
                raise ValueError('Read ticket does not belong to this review')
            if at<row['started'] or reason is not None and reason not in REASONS:
                raise ValueError('Invalid read clock or reason')
            if type(retry_after) not in (int,float) or not 0<=retry_after<=86400:
                raise ValueError('Invalid retry delay')
            actual = 'timed_out' if at >= row['deadline'] else state
            if row['finished'] is None and actual!='completed':
                if not reason:
                    reason = {'timed_out':'timeout','failed':'transient','partial':'unverified'}.get(actual)
                if reason:
                    db.execute('INSERT OR IGNORE INTO issues VALUES(?,?,?)',(ticket,reason,at+retry_after))
            db.execute('UPDATE reads SET state=?, finished=? WHERE id=? AND finished IS NULL',
                       (actual, at, ticket))
            return dict(db.execute('SELECT * FROM reads WHERE id=?', (ticket,)).fetchone())
        if action == 'close' and saved['state'] == 'running':
            if state not in STATES:
                raise ValueError('Use an observed review outcome')
            if at >= deadline:
                state = 'timed_out'
                at = deadline
            elif state == 'completed' and _unresolved(db, run):
                state = 'partial'
            db.execute("""UPDATE reads
                       SET finished=MIN(deadline, ?),
                           state=CASE WHEN deadline<=? THEN 'timed_out' ELSE 'partial' END
                       WHERE run=? AND finished IS NULL""", (at, at, run))
            db.execute('UPDATE runs SET state=?, finished=? WHERE id=?', (state, at, run))
        return trace(db, run, at, folder=folder)


def expired_usage_at(folder, run, started, observed):
    path = Path(folder).resolve() / 'codex-usage.sqlite3'
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
            row = db.execute("SELECT finished_at FROM daily_runs WHERE run_id=? AND state='expired'", (run,)).fetchone()
            if row and row[0]:
                stamp = datetime.fromisoformat(row[0].replace('Z', '+00:00'))
                if stamp.tzinfo and started <= stamp.timestamp() <= observed:
                    return stamp.timestamp()
            # The collector may not have persisted the expiry yet. Use the
            # same strict cutoff as the daily heartbeat, without mutating usage.
            row = db.execute("SELECT expires_at FROM daily_runs WHERE run_id=? AND state='active'", (run,)).fetchone()
            if row and row[0]:
                stamp = datetime.fromisoformat(row[0].replace('Z', '+00:00'))
                if stamp.tzinfo and started <= stamp.timestamp() < observed:
                    return stamp.timestamp()
    except (sqlite3.Error, ValueError, TypeError, AttributeError, OverflowError, OSError):
        pass  # Unavailable telemetry is not evidence that this trace stopped.
    return None


def trace(db, run, at, *, folder=None):
    saved = dict(db.execute('SELECT * FROM runs WHERE id=?', (run,)).fetchone())
    rows = [dict(row) for row in db.execute('SELECT * FROM reads WHERE run=? ORDER BY id', (run,))]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='issues' AND type='table'").fetchone():
        meta = db.execute('''SELECT t.id, i.reason, i.next_at, prev.original, child.ticket
            FROM reads t LEFT JOIN issues i ON t.id=i.ticket
            LEFT JOIN retries prev ON prev.ticket=t.id
            LEFT JOIN retries child ON child.original=t.id WHERE t.run=?''', (run,))
        links = {r[0]:r for r in meta}
        for row in rows:
            _,reason,next_at,original,child = links[row['id']]
            row.update(reason=reason, next_at=next_at, retry_of=original, retried_by=child)
    expiry = expired_usage_at(folder,run,saved['started'],at) if folder and saved['state']=='running' else None
    end = (expiry if expiry is not None else at) if saved['finished'] is None else saved['finished']
    elapsed = max(0, int(end - saved['started']))
    last = saved['started']
    longest_gap = 0
    for row in rows:
        observed_end = (end if expiry is not None else at) if row['finished'] is None else row['finished']
        row['elapsed_seconds'] = max(0, round(observed_end - row['started'], 2))
        if row['finished'] is None:
            if observed_end >= row['deadline']:
                row['state'] = 'timed_out'
            elif expiry is not None:
                row['state'] = 'interrupted'
        if row['started'] <= end:
            longest_gap = max(longest_gap, row['started']-last)
            last = max(last, min(end, row['finished'] if row['finished'] is not None else row['deadline']))
    state = 'deadline_expired' if saved['state'] == 'running' and elapsed >= RUN_LIMIT else saved['state']
    if expiry is not None:
        state = 'usage_lease_expired'
    return {'run': run, 'state': state, 'started_at': datetime.fromtimestamp(saved['started'], timezone.utc).isoformat(),
            'elapsed_seconds': elapsed, 'target_seconds': TARGET, 'deadline_epoch': saved['started'] + RUN_LIMIT,
            'longest_gap_seconds': max(0, int(max(longest_gap, end-last))), 'reads': rows}


def latest(folder, now=None):
    path = Path(folder).resolve() / 'review-trace.sqlite3'
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.5)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT id FROM runs ORDER BY started DESC LIMIT 1').fetchone()
        return trace(db, row['id'], time.time() if now is None else now, folder=path.parent) if row else None


def main(folder):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'open', 'finish', 'status', 'close', 'audit'))
    parser.add_argument('--run', required=True)
    parser.add_argument('--lane', choices=LANES)
    parser.add_argument('--route', choices=ROUTES)
    parser.add_argument('--kind', choices=('search', 'page', 'read', 'reconcile'))
    parser.add_argument('--ticket', type=int)
    parser.add_argument('--retry-of', type=int)
    parser.add_argument('--reason', choices=REASONS)
    parser.add_argument('--retry-after', type=float, default=0)
    parser.add_argument('--state', choices=STATES)
    args = vars(parser.parse_args())
    result = receipt(folder, **args)
    if args['action']=='audit':
        from review_audit import plan
        result=plan(result,time.time())
    print(json.dumps(result, separators=(',', ':')))


if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1] / "workspace" / "personal")
