"""Synthetic coverage of the preflight, one-owner dispatch and recovery contract."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from subprocess import TimeoutExpired
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import delegation_queue as queue
import delegation_preflight as preflight
import delegation_worker as worker
from usage_reporting import read, save
from review_run_index import write_index


class Worker(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.now = datetime.now(timezone.utc)
        self.calls = []

    def put(self, ident='item', *, when=None, immediate=True, original=None, added_at=None):
        packet = {'task_id': ident, 'title': 'Synthetic task', 'prompt': 'Compare counts.',
                  'return_card': {'task_ids': original or [ident], 'added_at': added_at}}
        with patch.object(queue, 'clock', return_value=(when or self.now).isoformat()):
            return queue.enqueue(self.folder, packet, wake_immediately=immediate)

    def complete(self, folder, ids, run, timeout):
        self.calls.append((ids, run))
        self.assertEqual(timeout, worker.RUN_TIMEOUT_SECONDS)
        tasks = read(folder / 'progress.json', {}).get('tasks', {})
        for ident in ids:
            row = queue.entries(folder)['items'][ident]
            self.assertEqual((row['status'], row['run']), ('running', run))
            for key in queue.original_tasks(row):
                tasks[key] = {'done': True, 'provenance': 'verified_fixture', 'delegation_run': run}
        save(folder / 'progress.json', {'tasks': tasks})

    def test_empty_one_duplicate_restart_and_reopened_task(self):
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.put()
        self.put()
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['state'], 'verified')
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn('prompt', queue.entries(self.folder)['items']['item'])
        save(self.folder / 'progress.json', {'tasks': {'item': {'done': False}}})
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.put()  # A new explicit user request after reopening can run.
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['verified'], 1)
        self.assertNotEqual(self.calls[0][1], self.calls[1][1])

    def test_burst_keeps_first_deadline_and_survives_sleep(self):
        self.put('first', immediate=False)
        last = self.now + timedelta(minutes=29)
        self.put('last', when=last, immediate=False)
        self.assertEqual(worker.tick(self.folder, self.complete, now=last)['launches'], 0)
        self.assertEqual(preflight.plan(self.folder, now=last)['wake_at'],
                         (self.now + timedelta(minutes=30)).isoformat())
        after_sleep = self.now + timedelta(hours=3)
        self.assertEqual(worker.tick(self.folder, self.complete, now=after_sleep)['verified'], 2)
        self.assertEqual(len(self.calls), 1)

    def test_overlap_holds_second_group_and_other_watcher(self):
        self.put('a', original=['shared', 'a'])
        self.put('b', original=['shared', 'b'])
        planned = preflight.plan(self.folder, now=self.now)
        self.assertEqual(planned['ready'], ['a'])
        self.assertEqual(planned['held'], {'b': 'overlapping_task'})

        def competing(folder, ids, run, timeout):
            self.assertEqual(worker.tick(folder, self.complete, now=self.now)['state'], 'busy')
            self.complete(folder, ids, run, timeout)

        self.assertEqual(worker.tick(self.folder, competing, now=self.now)['verified'], 1)
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.assertEqual(len(self.calls), 1)

    def test_unchanged_existing_progress_and_receipts_have_no_dispatch(self):
        self.put('done')
        self.put('deleted')
        self.put('old', added_at=(self.now - timedelta(days=2)).isoformat())
        self.put('slack')
        self.put('missing')
        save(self.folder / 'progress.json', {'tasks': {'done': {'done': True}, 'deleted': {'deleted_at': 'known'}}})
        save(self.folder / 'delegation-slack.json', {'slack': {'status': 'intent'}})
        save(self.folder / 'task-freshness.json', {'items': {'missing': {'decision': 'source_unavailable'}}})
        result = worker.tick(self.folder, self.complete, now=self.now)
        self.assertEqual(result['launches'], 0)
        self.assertEqual(result['held'], {'done': 'progress_changed', 'deleted': 'progress_changed',
            'old': 'freshness_review_required', 'missing': 'freshness_review_required',
            'slack': 'native_receipt_requires_reconciliation'})
        self.assertEqual(set(queue.entries(self.folder)['items']), {'done', 'deleted', 'old', 'missing', 'slack'})

    def test_missing_runtime_changes_nothing_then_recovers(self):
        self.put()
        path = self.folder / queue.FILE
        original = path.read_bytes()
        self.assertEqual(worker.tick(self.folder, now=self.now)['state'], 'runner_unavailable')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['verified'], 1)

    def test_timeout_yields_visible_unknown_then_exact_receipt_reconciles(self):
        self.put()

        def timeout(folder, ids, run, seconds):
            self.calls.append((ids, run))
            raise TimeoutExpired('synthetic-runner', seconds)

        result = worker.tick(self.folder, timeout, now=self.now)
        self.assertEqual(result['state'], 'outcome_unverified')
        self.assertTrue(queue.public(self.folder, {}, now=self.now)['items'][0]['return_pending'])
        self.put()
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.assertEqual(len(self.calls), 1)
        self.complete(self.folder, result['task_ids'], result['run'], worker.RUN_TIMEOUT_SECONDS)
        result = worker.tick(self.folder, self.complete, now=self.now)
        self.assertEqual((result['launches'], result['reconciled']), (0, 1))

    def test_interruption_after_claim_does_not_relaunch(self):
        self.put()
        worker.claim_batch(self.folder, 'interrupted', self.now)
        save(self.folder / 'progress.json', {'tasks': {'item': {
            'done': True, 'provenance': 'verified_fixture', 'delegation_run': 'unrelated'}}})
        self.assertEqual(worker.tick(self.folder, self.complete, now=self.now)['launches'], 0)
        self.assertEqual(queue.entries(self.folder)['items']['item']['status'], 'running')

    def test_watcher_observes_local_change_without_waiting_for_full_review(self):
        stop = Event()
        initial, done = Event(), Event()

        def observed(result):
            initial.set()
            if result.get('verified'):
                done.set()

        thread = Thread(target=worker.watch, args=(self.folder, self.complete),
                        kwargs={'stop': stop, 'on_tick': observed, 'idle_seconds': 0.01}, daemon=True)
        thread.start()
        try:
            self.assertTrue(initial.wait(3))
            self.put()
            self.assertTrue(done.wait(3))
            self.assertEqual(len(self.calls), 1)
        finally:
            stop.set()
            thread.join(timeout=3)

    def test_run_index_points_to_existing_private_evidence(self):
        imported = Path('imports/synthetic.json')
        save(self.folder / imported, {'review_execution': {
            'review': {'run_id': 'review-fixture'}, 'run': {'run_id': 'review-fixture'}}})
        for path in ('evidence.json', 'gap.json', 'cursor.json'):
            save(self.folder / path, {'private': 'fixture body'})
        result = write_index(self.folder, [Path('evidence.json')], [Path('gap.json')],
                             [Path('cursor.json')], imported, 'Retry the unanswered source window.')
        self.assertEqual(result['run_id'], 'review-fixture')
        self.assertEqual(result['cursors'], ['cursor.json'])
        self.assertNotIn('fixture body', (self.folder / 'review-run-index.json').read_text())
        with self.assertRaises(ValueError):
            write_index(self.folder, [Path('../outside.json')], [], [], imported, 'Retry.')


if __name__ == '__main__':
    unittest.main()
