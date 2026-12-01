"""Synthetic saved UI witnesses, never private Slack messages or read changes."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
if (Path(__file__).resolve().parents[1] / 'app').is_dir():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import slack_unread_state as guard

NOW = datetime(2026, 12, 1, 20, tzinfo=timezone.utc)


class SlackUnreadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.counter = 0

    def proof(self, text, **excerpts):
        self.counter += 1
        path = Path(self.temp.name) / f'synthetic-ui-{self.counter}.txt'
        path.write_text(text)
        return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), **excerpts}

    def snapshot(self, state='unread', boundary='100.1', second=0, thread=None, extra=''):
        if state != 'unread':
            boundary = None
        identity = 'Workspace W_TEST User U_TEST Conversation D_TEST' + (f' Thread {thread}' if thread else '')
        observed = f'Current state: {state}'
        marker = f'First unread message: {boundary}' if boundary else ''
        proof = self.proof('\n'.join([identity, observed, marker, extra]), identity_excerpt=identity, state_excerpt=observed,
                           **({'boundary_excerpt': marker} if boundary else {}))
        return {'workspace_id': 'W_TEST', 'user_id': 'U_TEST', 'conversation_id': 'D_TEST',
                'thread_root_id': thread, 'state': state, 'first_unread_id': boundary,
                'observed_at': f'2026-12-01T10:00:{second:02d}Z', 'evidence': proof}

    def opening(self, before, consumed, **changes):
        receipt = {'action': 'open_thread' if before['thread_root_id'] else 'open_conversation',
                   'before_digest': guard.digest(before), 'consumed_digest': guard.digest(consumed),
                   'observed_at': '2026-12-01T10:00:01Z', 'uninterrupted': True, 'human_activity': 'none_observed',
                   'evidence': self.proof('D_TEST: actual synthetic opening\nUninterrupted agent action; no human input observed',
                       action_excerpt='actual synthetic opening', continuity_excerpt='Uninterrupted agent action; no human input observed')}
        receipt.update(changes)
        return receipt

    def restoration(self, before, consumed, after, **changes):
        target = before['first_unread_id']
        receipt = {'action': 'mark_unread_from_original_boundary', 'target_first_unread_id': target,
                   'consumed_digest': guard.digest(consumed), 'after_digest': guard.digest(after),
                   'observed_at': '2026-12-01T10:00:03Z', 'uninterrupted': True, 'human_activity': 'none_observed',
                   'evidence': self.proof(f'D_TEST: Mark unread from {target}\nUninterrupted agent action; no human input observed',
                       action_excerpt=f'Mark unread from {target}', continuity_excerpt='Uninterrupted agent action; no human input observed')}
        receipt.update(changes)
        return receipt

    def test_search_reads_preserve_exact_original_boundary_even_with_new_arrivals(self):
        before = self.snapshot(); after = self.snapshot(second=4, extra='A newly arrived message 102.0 is also unread')
        saved = deepcopy(before)
        result = guard.preservation_status(before, after, NOW)
        self.assertTrue(result['preserved']); self.assertEqual(before, saved)
        self.assertFalse(result['transport_performed']); self.assertFalse(result['task_completion_inferred'])

    def test_read_conversation_stays_read_and_cannot_be_marked_unread(self):
        before = self.snapshot('read'); after = self.snapshot('read', second=2)
        self.assertTrue(guard.preservation_status(before, after, NOW)['preserved'])
        unread = self.snapshot(second=4)
        self.assertEqual(guard.preservation_status(before, unread, NOW)['status'], 'not_preserved')
        self.assertEqual(guard.restoration_preflight(before, after, {}, NOW)['status'], 'blocked')

    def test_unknown_prior_state_or_exact_boundary_never_claims_preserved(self):
        for before in [self.snapshot('unknown'), self.snapshot(boundary=None)]:
            after = self.snapshot(second=4)
            self.assertEqual(guard.preservation_status(before, after, NOW)['status'], 'unverified')
            self.assertEqual(guard.restoration_preflight(before, self.snapshot('read', second=2), {}, NOW)['status'], 'blocked')

    def test_actual_agent_consumption_then_original_boundary_restoration_verifies(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot(second=4)
        opened = self.opening(before, consumed)
        plan = guard.restoration_preflight(before, consumed, opened, NOW)
        self.assertEqual((plan['status'], plan['restoration_target_first_unread_id']), ('restore_original_boundary', '100.1'))
        self.assertFalse(plan['preserved'])
        self.assertTrue(guard.verify_restoration(before, consumed, after, opened, self.restoration(before, consumed, after), NOW)['preserved'])

    def test_newest_message_mark_unread_is_not_original_unread_boundary(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot(boundary='999.0', second=4)
        self.assertFalse(guard.preservation_status(before, after, NOW)['preserved'])
        result = guard.verify_restoration(before, consumed, after, self.opening(before, consumed), self.restoration(before, consumed, after, target_first_unread_id='999.0'), NOW)
        self.assertEqual(result['status'], 'blocked')
        result = guard.verify_restoration(before, consumed, after, self.opening(before, consumed), self.restoration(before, consumed, after), NOW)
        self.assertFalse(result['preserved'])

    def test_concurrent_human_change_unknown_or_interrupted_interaction_blocks_restore(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot(second=4)
        for changes in [{'human_activity': 'observed'}, {'human_activity': 'unknown'}, {'uninterrupted': False}]:
            self.assertEqual(guard.restoration_preflight(before, consumed, self.opening(before, consumed, **changes), NOW)['status'], 'blocked')
            result = guard.verify_restoration(before, consumed, after, self.opening(before, consumed), self.restoration(before, consumed, after, **changes), NOW)
            self.assertEqual(result['status'], 'blocked'); self.assertFalse(result['preserved'])

    def test_mark_unread_click_without_successful_native_readback_stays_not_preserved(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot('read', second=4)
        result = guard.verify_restoration(before, consumed, after, self.opening(before, consumed), self.restoration(before, consumed, after), NOW)
        self.assertFalse(result['preserved'])

    def test_action_excerpt_must_bind_original_target_not_only_context_elsewhere(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot(second=4)
        restored = self.restoration(before, consumed, after)
        restored['evidence'] = self.proof('D_TEST original boundary 100.1\nMark unread from 999.0\nUninterrupted action',
            action_excerpt='Mark unread from 999.0', continuity_excerpt='Uninterrupted action')
        with self.assertRaises(ValueError): guard.verify_restoration(before, consumed, after, self.opening(before, consumed), restored, NOW)

    def test_tampered_ui_artifact_or_absent_boundary_is_rejected(self):
        before = self.snapshot(); after = self.snapshot(second=2)
        Path(before['evidence']['path']).write_text('changed evidence')
        with self.assertRaises(ValueError): guard.preservation_status(before, after, NOW)
        before = self.snapshot(); before['first_unread_id'] = 'missing-message'
        with self.assertRaises(ValueError): guard.preservation_status(before, after, NOW)

    def test_wrong_conversation_or_thread_scope_cannot_reuse_prior_unread_state(self):
        before = self.snapshot(); after = self.snapshot(second=4, thread='thread1')
        with self.assertRaises(ValueError): guard.preservation_status(before, after, NOW)
        thread_before = self.snapshot(thread='thread1'); consumed = self.snapshot('read', second=2, thread='thread1')
        receipt = self.opening(thread_before, consumed, action='open_conversation')
        with self.assertRaises(ValueError): guard.restoration_preflight(thread_before, consumed, receipt, NOW)

    def test_stale_nonsequential_or_future_observation_cannot_restore(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=35)
        self.assertEqual(guard.restoration_preflight(before, consumed, self.opening(before, consumed), NOW)['status'], 'blocked')
        consumed = self.snapshot('read', second=2); after = self.snapshot(second=40)
        self.assertEqual(guard.verify_restoration(before, consumed, after, self.opening(before, consumed), self.restoration(before, consumed, after), NOW)['status'], 'blocked')
        after['observed_at'] = '2027-01-01T00:00:00Z'
        with self.assertRaises(ValueError): guard.preservation_status(before, after, NOW)

    def test_opening_receipt_and_result_are_bound_to_exact_snapshots(self):
        before = self.snapshot(); consumed = self.snapshot('read', second=2); after = self.snapshot(second=4)
        opened = self.opening(before, consumed, consumed_digest='a' * 64)
        with self.assertRaises(ValueError): guard.restoration_preflight(before, consumed, opened, NOW)
        restored = self.restoration(before, consumed, after, after_digest='a' * 64)
        with self.assertRaises(ValueError): guard.verify_restoration(before, consumed, after, self.opening(before, consumed), restored, NOW)


if __name__ == '__main__': unittest.main()
