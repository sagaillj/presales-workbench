"""Read the local runtime markers without refreshing usage or creating events."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

from codex_usage import DB_NAME, DAILY_TTL

LABELS = {'review': 'Reviewing work', 'discovery': 'Finding conversations',
          'read': 'Checking Slack', 'reconcile': 'Reconciling actions',
          'final_delta': 'Checking the final Slack window', 'setup': 'Setting up Workbench',
          'orientation': 'Checking setup', 'import': 'Saving review results'}


def rows(path, query, params):
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro',
                                     uri=True, timeout=.2)) as db:
            return db.execute(query, params).fetchall()
    except sqlite3.Error:
        return []


def status(folder, now=None, *, dfy_started_at=None):
    now = now or datetime.now(timezone.utc)
    point = now.isoformat()
    active = rows(folder / DB_NAME,
                  "SELECT 1 FROM daily_runs WHERE state='active' AND start_at<=? AND expires_at>? LIMIT 1",
                  (point, point))
    updates = ['Daily review in progress'] if active else []
    operations = rows(folder / 'operations.sqlite3', """
        SELECT latest.payload FROM events AS latest
        WHERE latest.at >= ? AND latest.at <= ?
        AND NOT EXISTS (SELECT 1 FROM events AS later WHERE later.attempt=latest.attempt
                        AND later.at<=? AND (later.at>latest.at OR
                            (later.at=latest.at AND later.rowid>latest.rowid)))
        ORDER BY latest.at DESC LIMIT 15
    """, ((now - DAILY_TTL).isoformat(), point, point))
    for (raw,) in operations:
        try:
            event = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if event.get('state') in {'started', 'heartbeat'} and event.get('phase') in LABELS:
            label = LABELS[event['phase']]
            if label not in updates:
                updates.append(label)
    if dfy_started_at:
        updates.append('DFY job running')
    return {'active': bool(updates), 'updates': updates[:4],
            **({'kind': 'Do for me check','started_at': dfy_started_at} if dfy_started_at else {})}
