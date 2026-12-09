"""Single-installation worker for already-queued Workbench work."""
from datetime import datetime, timezone
from pathlib import Path
from subprocess import SubprocessError
from time import monotonic
from uuid import uuid4

import delegation_preflight as preflight
import delegation_queue as queue
import delegation_slack
import task_freshness
from usage_reporting import edit_lock, save


OWNER_LOCK = '.delegation-worker.lock'
INPUTS = (queue.FILE, 'progress.json', task_freshness.FILE, delegation_slack.FILE)
RUN_TIMEOUT_SECONDS = 90


def claim_batch(folder, run, now):
    with edit_lock(folder, queue.EDIT_LOCK, wait=True):
        ledger = queue.entries(folder)
        ids = preflight.plan(folder, now=now, ledger=ledger)['ready']
        if ids:
            for ident in ids:
                ledger['items'][ident].update(status='running', run=run, started_at=now.isoformat(),
                                             worker_claim=True)
            save(folder / queue.FILE, ledger)
        return ids


def reconcile(folder, *, run=None):
    """Close claims only over exact saved proof. Keep uncertain outcomes out of retry."""
    rows = queue.entries(folder)['items']
    verified, unknown = 0, []
    for ident, row in rows.items():
        if (row['status'] != 'running' or not row.get('worker_claim')
                or (run is not None and row.get('run') != run)):
            continue
        try:
            queue.transition(folder, ident, 'finish', run=row['run'])
            verified += 1
        except (ValueError, FileExistsError):
            unknown.append((ident, row['run']))
    if unknown:
        with edit_lock(folder, queue.EDIT_LOCK, wait=True):
            ledger = queue.entries(folder)
            changed = False
            for ident, expected_run in unknown:
                row = ledger['items'].get(ident, {})
                if row.get('status') == 'running' and row.get('run') == expected_run and not row.get('worker_outcome_unknown'):
                    row['worker_outcome_unknown'] = True
                    changed = True
            if changed:
                save(folder / queue.FILE, ledger)
    return verified


def tick(folder, runner=None, *, now=None):
    """Reserve once before launch. The runner must enforce its timeout and save native proof."""
    folder = Path(folder)
    now = now or datetime.now(timezone.utc)
    if runner is None:
        planned = preflight.plan(folder, now=now)
        return {'state': 'runner_unavailable' if planned['ready'] else 'idle', 'launches': 0, **planned}

    invoked = False
    try:
        with edit_lock(folder, OWNER_LOCK):
            recovered = reconcile(folder)
            run = f'queue-{uuid4().hex}'
            ids = claim_batch(folder, run, now)
            if not ids:
                return {'state': 'idle', 'launches': 0, 'reconciled': recovered, **preflight.plan(folder, now=now)}
            started = monotonic()
            invoked = True
            try:
                runner(folder, tuple(ids), run, RUN_TIMEOUT_SECONDS)
            except (OSError, SubprocessError, ValueError, RuntimeError):
                # Process exit, timeout or malformed output provides no external outcome evidence.
                pass
            verified = reconcile(folder, run=run)
            return {'state': 'verified' if verified == len(ids) else 'outcome_unverified',
                    'launches': 1, 'run': run, 'task_ids': ids, 'verified': verified,
                    'reconciled': recovered, 'elapsed_ms': round((monotonic() - started) * 1000)}
    except FileExistsError:
        if invoked:
            raise
        return {'state': 'busy', 'launches': 0}


def signature(folder):
    result = []
    for name in INPUTS:
        try:
            stat = (folder / name).stat()
            result.append((stat.st_ino, stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            result.append(None)
    return tuple(result)


def watch(folder, runner, *, stop, on_tick, idle_seconds=2):
    """Watch only the local queue while this owning application process is awake."""
    if runner is None:
        raise ValueError('Verify the same-workspace runner before enabling dispatch.')
    folder = Path(folder)
    previous, wake = None, None
    while not stop.is_set():
        current = signature(folder)
        now = datetime.now(timezone.utc)
        if current != previous or (wake and now >= wake):
            result = tick(folder, runner, now=now)
            on_tick(result)
            # A write arriving during dispatch remains visible on the next iteration.
            if result['state'] == 'busy':
                previous = None
            else:
                previous = current
            wake = task_freshness.stamp(result.get('wake_at'))
        stop.wait(idle_seconds)
