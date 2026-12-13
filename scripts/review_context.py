"""Print a private navigation index for one review without replaying its source material."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import review_budget


def recent_receipts(folder, run):
    """Bound the search. Absence from the index says nothing about actual coverage."""
    paths = []
    root = folder / 'review-executions'
    for directory in (root / 'pending', root / 'processed'):
        if root.is_symlink() or directory.is_symlink():
            continue
        for path in directory.glob('*.json'):
            if re.fullmatch(r'[0-9a-f]{64}\.json', path.name) and not path.is_symlink() and path.is_file():
                paths.append((path.stat().st_mtime_ns, path))
    found = []
    for _, path in sorted(paths, reverse=True)[:32]:
        if path.stat().st_size > 1_000_000:
            continue
        try:
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict) or data.get('schema_version') != 1:
                continue
            if not all(isinstance(data.get(key), dict) and data[key].get('run_id') == run
                       for key in ('run', 'review')):
                continue
            if hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() == path.stem:
                found.append(path.relative_to(folder).as_posix())
        except (ValueError, OSError, RecursionError):
            continue
        if len(found) == 3:
            break
    return found


def context(folder, run, now=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,140}', run):
        raise ValueError('Use the saved review ID')
    folder = Path(folder).resolve()
    result = {'run': run, 'state': 'unavailable', 'source_coverage': 'unknown',
              'next': 'Check ownership, authorization and original source receipts. Keep prior cursors.'}
    path = folder / 'review-trace.sqlite3'
    if path.is_symlink() or not path.is_file():
        return result
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.5)) as db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN')
            if db.execute('SELECT 1 FROM runs WHERE id=?', (run,)).fetchone() is None:
                return result
            trace = review_budget.trace(db, run, time.time() if now is None else now, folder=folder)
        lanes = {}
        for row in trace['reads']:
            if row['lane'] not in review_budget.LANES:
                return result
            lane = lanes.setdefault(row['lane'], {'reads': 0, 'open': 0, 'issues': 0})
            lane['reads'] += 1
            lane['last_ticket'] = row['id']
            if row['finished'] is None:
                lane['open'] += 1
            if row['state'] != 'completed':
                lane['issues'] += 1
                lane['last_issue_ticket'] = row['id']
        if trace['state'] not in (*review_budget.STATES, 'running', 'deadline_expired', 'usage_lease_expired'):
            return result
        if trace['state'] != 'running':
            result['next'] = 'Do not resume reads. Reconcile the original run and saved receipts under the closeout rules.'
        result.update(state=trace['state'], deadline_epoch=trace['deadline_epoch'], lanes=lanes,
                      trace=path.name, recent_receipts=recent_receipts(folder, run))
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        pass
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(context(ROOT / 'workspace' / 'personal', args.run), separators=(',', ':')))
    except ValueError as error:
        parser.error(str(error))
