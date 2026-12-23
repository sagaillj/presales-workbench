"""Exercise explicit dispatch using only a temporary ledger and a fake runner."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import delegation_queue as queue
from delegation_dispatch import Dispatcher, ready_batch


class ImmediateDispatch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = datetime.now(timezone.utc)
        self.calls = []

    def enqueue(self, ident, *, immediate=True, **extra):
        packet = {'task_id': ident, 'title': ident, 'prompt': 'Prepare notes', **extra}
        with patch.object(queue, 'clock', return_value=self.now.isoformat()):
            return queue.enqueue(self.folder, packet, dispatch_now=immediate)

    def claim(self, ids):
        self.calls.append(ids)
        for ident in ids:
            queue.transition(self.folder, ident, 'claim', run='sample')

    def test_offline_click_survives_restart_and_leaves_legacy_work_alone(self):
        offline = Dispatcher(self.folder, queue)
        self.enqueue('legacy', immediate=False)
        self.enqueue('click', approval={'type': 'slack_outreach', 'message': 'private text'})
        self.enqueue('click', approval={'type': 'slack_outreach', 'message': 'different text'})
        self.assertFalse(offline.dispatch_due(now=self.now))
        self.assertEqual(offline.request_now(), 'runner_unavailable')
        saved = queue.entries(self.folder)['items']['click']
        self.assertEqual(saved['approval']['message'], 'private text')
        activity = queue.dashboard(self.folder, {})['activity']
        self.assertEqual(next(r for r in activity if r['task_id']=='click')['action_label'], 'Send Slack draft')
        self.assertNotIn('private text', str(activity))
        for ready in (False, True):
            view = ready_batch(offline._items(), runner_ready=ready, now=self.now)
            self.assertEqual([row['task_id'] for row in view['items']], ['click'])
        worker = Dispatcher(self.folder, queue, self.claim)
        self.assertTrue(worker.dispatch_due(now=self.now))
        self.assertFalse(worker.dispatch_due(now=self.now))
        self.assertEqual(self.calls, [('click',)])
        self.assertNotIn('dispatch_now', queue.entries(self.folder)['items']['legacy'])

    def test_starting_and_claimed_states_hold_off_a_second_launch(self):
        self.enqueue('one')
        def run(ids):
            status = worker.status(worker._items())
            self.assertEqual(status['starting_ids'], list(ids))
            self.assertTrue(status['running'])
            self.assertEqual(worker.request_now(), 'busy')
            self.claim(ids)
        worker = Dispatcher(self.folder, queue, run)
        self.assertTrue(worker.dispatch_due(now=self.now))
        self.enqueue('two')
        self.assertEqual(worker.request_now(), 'busy')
        self.assertFalse(worker.dispatch_due(now=self.now))
        self.assertFalse(ready_batch(worker._items())['items'])
        self.assertEqual(worker.status(worker._items())['starting_ids'], [])
        queue.transition(self.folder, 'one', 'block', run='sample', reason='Fixture stopped')
        self.assertTrue(worker.dispatch_due(now=self.now))
        self.assertEqual(self.calls, [('one',), ('two',)])

    def test_overdue_claim_keeps_outcome_visible_and_does_not_replay(self):
        self.enqueue('held')
        with patch.object(queue, 'clock', return_value=(self.now-timedelta(days=2)).isoformat()):
            self.claim(['held'])
        self.enqueue('next')
        worker = Dispatcher(self.folder, queue, self.claim)
        status = worker.status(worker._items())
        self.assertTrue(status['running'] and status['review_required'])
        self.assertEqual(worker.request_now(), 'busy')
        self.assertFalse(worker.dispatch_due(now=self.now))
        self.assertTrue(queue.dashboard(self.folder, {})['activity'][0]['review_required'])
        self.assertEqual(self.calls, [['held']])

    def test_another_click_cannot_replay_an_unconfirmed_launch(self):
        self.enqueue('uncertain')
        worker = Dispatcher(self.folder, queue, lambda ids: self.calls.append(ids))
        self.assertTrue(worker.dispatch_due(now=self.now))
        self.assertFalse(worker.dispatch_due(now=self.now))
        self.enqueue('fresh')
        self.assertTrue(worker.dispatch_due(now=self.now))
        self.assertEqual(self.calls, [('uncertain',), ('fresh',)])
        self.assertCountEqual(worker.status(worker._items())['failed_ids'], ['uncertain', 'fresh'])
