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

    def status(self, items):
        result = batch_window(items, runner_ready=self.runner is not None)
        same_attempt = bool(self.failed_batch) and self.failed_batch == _attempts(items, result['task_ids'])
        result['failed'] = (same_attempt or self.failed) and self.active_since is None
        result['running'] = self.active_since is not None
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
            ids = [row['task_id'] for row in self._items() if row['status']=='queued']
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
                plan = batch_window(items, now=now, runner_ready=True)
                deadline = plan['next_at']
                ids = tuple(plan['task_ids'])
                attempts = _attempts(items, ids)
                if (any(row['status'] == 'running' for row in items) or not deadline
                        or datetime.fromisoformat(deadline) > now or attempts == self.failed_batch):
                    return False
                self.failed_batch = attempts
                self.failed = False
                self.active_since = now.isoformat()
                try:
                    self.runner(ids)
                finally:
                    self.active_since = None
                if attempts != _attempts(self._items(), ids):
                    self.failed_batch = ()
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
                if plan['next_at'] and _attempts(items, plan['task_ids']) != self.failed_batch:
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
