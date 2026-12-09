"""Compute a bounded batch from saved Workbench decisions, without touching sources."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import delegation_queue as queue
import delegation_slack
import task_freshness
from usage_reporting import read


COALESCE = timedelta(minutes=30)
BATCH_LIMIT = 8


def task_keys(row):
    return {row['task_id'], *queue.original_tasks(row)}


def plan(folder, *, now=None, ledger=None):
    """Return exact eligible IDs, wake time and hold reasons. Does not write files."""
    now = now or datetime.now(timezone.utc)
    folder = Path(folder)
    rows = (ledger if ledger is not None else queue.entries(folder))['items']
    progress = read(folder / 'progress.json', {}).get('tasks', {})
    freshness = read(folder / task_freshness.FILE, {}).get('items', {})
    intents = read(folder / delegation_slack.FILE, {})
    occupied = {key for row in rows.values() if row['status'] in {'running', 'blocked'}
                or row['task_id'] in intents for key in task_keys(row)}
    eligible, held = [], {}
    queued = sorted((row for row in rows.values() if row['status'] == 'queued'),
                    key=lambda row: (task_freshness.stamp(row.get('queued_at')) or now, row['task_id']))

    for row in queued:
        ident = row['task_id']
        keys = task_keys(row)
        at = task_freshness.stamp(row.get('queued_at'))
        reviews = [freshness.get(key, {}) for key in keys]
        if ident in intents:
            held[ident] = 'native_receipt_requires_reconciliation'
        elif keys & occupied:
            held[ident] = 'overlapping_task'
        elif any(any(progress.get(key, {}).get(flag) for flag in ('done', 'archived', 'deleted', 'deleted_at'))
                 for key in keys):
            held[ident] = 'progress_changed'
        elif any(review.get('decision') in {'obsolete', 'source_unavailable'} for review in reviews):
            held[ident] = 'freshness_review_required'
        elif not at or at > now or not row.get('prompt'):
            held[ident] = 'invalid_queue_record'
        elif any(needs_recheck(row, key, freshness.get(key, {}), at, now) for key in keys):
            held[ident] = 'freshness_review_required'
        else:
            eligible.append((ident, at, row.get('wake_immediately') is True))
            occupied.update(keys)

    wake = None
    if eligible:
        wake = min(at if immediate else at + COALESCE for _, at, immediate in eligible)
    return {'ready': [ident for ident, _, _ in eligible[:BATCH_LIMIT]] if wake and wake <= now else [],
            'wake_at': wake.isoformat() if wake else None, 'held': held}


def needs_recheck(row, key, review, queued_at, now):
    card = row.get('return_card') or {}
    # A group's creation date describes the group, not each of its members.
    if key == row['task_id'] or len(queue.original_tasks(row)) == 1:
        created = task_freshness.stamp(card.get('created_at')) or task_freshness.stamp(card.get('added_at'))
    else:
        created = None
    checked = task_freshness.stamp(review.get('checked_at')) if review.get('decision') == 'current' else None
    baseline = max((value for value in (created or queued_at, checked) if value and value <= now), default=None)
    return baseline is None or now - baseline >= task_freshness.MAX_AGE
