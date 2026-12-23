"""Deadline and one-shot dispatch for the saved DFY queue."""
from datetime import datetime, timedelta, timezone
from threading import Event, Thread

from usage_reporting import edit_lock, save

BATCH_WINDOW = timedelta(minutes=30)
QUEUE_LOCK = '.do-for-me-edit.lock'
RUN_LOCK = '.do-for-me-dispatch.lock'


def batch_window(items, *, now=None, runner_ready=False):
    now = now or datetime.now(timezone.utc)
    queued = []
    manual = []
    for row in items:
        if row['status'] != 'queued':
            continue
        try:
            at = datetime.fromisoformat(row['queued_at'])
        except (KeyError, TypeError, ValueError):
            continue
        if at.tzinfo is None or at > now:
            continue
        queued.append((at, row['task_id']))
        if row.get('dispatch_now'):
            manual.append((at,row['task_id']))
    if not queued:
        return {'ready': runner_ready, 'next_at': None, 'task_ids': []}
    deadline = min(manual)[0] if manual else min(at for at, _ in queued) + BATCH_WINDOW
    return {'ready': runner_ready, 'next_at': deadline.isoformat(),
            'task_ids': [ident for _, ident in sorted(manual or queued)[:8]]}


def ready_batch(items, *, only=None, runner_ready=False, now=None):
    """A scheduled check must not widen an immediate click into a legacy launch."""
    queued = [row for row in items if row['status'] == 'queued']
    if only:
        # The verified coordinator owns this exact snapshot, including any reservations.
        return {'items': [row for row in queued if row['task_id'] in only]}
    if any(row['status'] == 'running' or row.get('reserved_run') for row in items):
        return {'items': []}
    now = now or datetime.now(timezone.utc)
    plan = batch_window(queued, now=now, runner_ready=runner_ready)
    if not plan['next_at']:
        return {'items': []}
    if runner_ready and datetime.fromisoformat(plan['next_at']) > now:
        return {'items': [], 'coalescing_until': plan['next_at']}
    return {'items': [row for row in queued if row['task_id'] in plan['task_ids']]}


def _attempts(items, ids):
    # A fresh user retry can arrive while an earlier launch is finishing.
    # Suppress only the exact queue entries already handed to the runner.
    return tuple(sorted((row['task_id'], row['queued_at']) for row in items
                        if row['status'] == 'queued' and row['task_id'] in ids))


class Dispatcher:
    """The host supplies an authenticated runner that claims and settles exact IDs."""

    def __init__(self, folder, queue, runner=None):
        self.folder = folder
        self.queue = queue
        self.runner = runner
        self.changed = Event()
        self.stopped = Event()
        self.failed_batch = ()
        self.failed = False
        self.active_since = None
        self.active_ids = ()

    def _eligible(self, items):
        # A second click must never revive an earlier, unconfirmed launch.
        held = set(self.failed_batch)
        return [row for row in items if (row['task_id'], row['queued_at']) not in held]

    def status(self, items):
        result = batch_window(self._eligible(items), runner_ready=self.runner is not None)
        result['failed_ids'] = [row['task_id'] for row in items if row['status'] == 'queued'
                                and (row['task_id'], row['queued_at']) in self.failed_batch
                                and row['task_id'] not in self.active_ids]
        result['failed'] = bool(result['failed_ids']) or (self.failed and self.active_since is None)
        claims = [row for row in items if row['status'] == 'running']
        result['running'] = self.active_since is not None or bool(claims)
        result['review_required'] = any(row.get('return_pending') for row in claims)
        result['starting_ids'] = [row['task_id'] for row in items
                                  if row['status'] == 'queued' and row['task_id'] in self.active_ids]
        return result

    def start(self):
        if self.runner is not None:
            Thread(target=self._watch, name='workbench-dfy', daemon=True).start()

    def notify(self):
        self.changed.set()

    def request_now(self):
        if self.runner is None:
            return 'runner_unavailable'
        with edit_lock(self.folder, QUEUE_LOCK, wait=True):
            ledger = self.queue.entries(self.folder)
            items = self._items()
            if self.active_since is not None or any(row['status'] == 'running' for row in items):
                return 'busy'
            ids = [row['task_id'] for row in items if row['status']=='queued']
            if not ids:
                return 'empty'
            for ident in ids:
                ledger['items'][ident]['dispatch_now'] = True
            save(self.folder / self.queue.FILE, ledger)
        self.failed_batch = ()
        self.failed = False
        self.notify()
        return 'requested'

    def _items(self):
        progress = self.queue.read(self.folder / 'progress.json', {})
        return self.queue.public(self.folder, progress)['items']

    def dispatch_due(self, *, now=None):
        if self.runner is None:
            return False
        now = now or datetime.now(timezone.utc)
        try:
            with edit_lock(self.folder, RUN_LOCK):
                items = self._items()
                plan = batch_window(self._eligible(items), now=now, runner_ready=True)
                deadline = plan['next_at']
                ids = tuple(plan['task_ids'])
                attempts = _attempts(items, ids)
                if (any(row['status'] == 'running' for row in items) or not deadline
                        or datetime.fromisoformat(deadline) > now):
                    return False
                self.failed = False
                self.active_ids = ids
                self.active_since = now.isoformat()
                try:
                    self.runner(ids)
                finally:
                    self.active_since = None
                    self.active_ids = ()
                    pending = {(row['task_id'], row['queued_at']) for row in self._items()
                               if row['status'] == 'queued'}
                    self.failed_batch = tuple(sorted((set(self.failed_batch) | set(attempts)) & pending))
                return True
        except FileExistsError:
            return False

    def _watch(self):
        while not self.stopped.is_set():
            self.changed.clear()
            try:
                self.dispatch_due()
                items = self._items()
                plan = self.status(items)
                delay = None
                if plan['next_at']:
                    delay = max(1, (datetime.fromisoformat(plan['next_at']) -
                                    datetime.now(timezone.utc)).total_seconds())
                    # Native reviews can settle a claim outside this app process.
                    if any(row['status'] == 'running' for row in items):
                        delay = max(delay, 15)
            except (OSError, RuntimeError, ValueError):
                self.failed = True
                delay = None
            self.changed.wait(delay)

    def stop(self):
        self.stopped.set()
        self.changed.set()
