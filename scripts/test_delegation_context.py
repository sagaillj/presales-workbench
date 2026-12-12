"""Exercise scoped DFY runner commands and receipts with a disposable queue only."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import do_for_me as cli
import dfy_runner
import delegation_queue as queue

RUN = 'dfy-03eae1b51dac40f39a334e7c0fca8726'
TASK = 'task-12345678-2026-12-01-follow-up-0'
REASON = 'No verified Slack workspace available.'
ROW = {
    'task_id': TASK, 'status': 'queued', 'title': 'Follow up with Sam',
    'queued_at': '2026-12-01T14:00:00+00:00', 'prompt': 'Verify the current request.',
    'context': 'Review the latest customer notes and send the approved Slack message if still current.',
    'return_card': {'lane': 'external', 'title': 'Follow up with Sam',
                    'short_action': 'Confirm timing with Sam.', 'why': 'The demo is tomorrow.',
                    'url': 'https://example.invalid/demo'},
    'approval': {'type': 'slack_outreach', 'target': {'team': 'T0000000', 'conversation': 'D0000000'},
                 'sender': 'test@example.invalid', 'task_ids': [TASK],
                 'message': 'Hi Sam, are we still on for the demo at 9am tomorrow?'},
}


class DelegationContext(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.folder = root / 'workspace/personal'
        override = patch.object(cli, 'ROOT', root)
        override.start()
        self.addCleanup(override.stop)
        self.seed(ROW)

    def seed(self, *rows):
        queue.save(self.folder / queue.FILE, {'version': 1, 'items': {r['task_id']: r for r in rows}})

    def invoke(self, action, *args):
        output = StringIO()
        with patch.object(sys, 'argv', ['do_for_me.py', action, *args]), redirect_stdout(output):
            cli.main()
        return json.loads(output.getvalue())

    def task(self, action, *args, run=RUN):
        return self.invoke(action, '--task', TASK, '--run', run, *args)

    def test_empty_dispatch_does_not_start_a_model_or_check_accounts(self):
        runner = dfy_runner.Runner(Path('/workbench'), self.folder, queue, 'test@example.invalid',
                                   'scripts/do_for_me.py', 'automations/do-for-me.md')
        with patch.object(dfy_runner, 'verified_settings') as settings:
            runner([])
        settings.assert_not_called()
        self.assertFalse((self.folder / dfy_runner.LATEST).exists())

    def test_scoped_command_round_trips_once_and_skips_stale_or_unrelated(self):
        ids = (TASK, "a 'quoted' café", '--other-id', 'finished')
        self.seed(ROW, *({**ROW, 'task_id': key} for key in (*ids[1:3], 'unrelated')),
                  {**ROW, 'task_id': 'finished', 'status': 'complete'})
        runner = dfy_runner.Runner(Path('/workbench'), self.folder, queue, 'test@example.invalid',
                                   'scripts/do_for_me.py', 'automations/do-for-me.md')
        prompt = runner.prompt(RUN, ids)
        self.assertEqual(prompt.count(RUN), 1)
        self.assertEqual(prompt.count(TASK), 1)
        command, = [line for line in prompt.splitlines() if line.startswith('python3 ')]
        argv = shlex.split(command)
        self.assertEqual(argv[:3], ['python3', 'scripts/do_for_me.py', 'ready'])
        self.assertEqual(argv[3:], ['--only=' + key for key in ids])
        ready = self.invoke(*argv[2:])
        self.assertEqual([r['task_id'] for r in ready['items']], list(ids[:3]))
        self.assertNotIn('unrelated', json.dumps(ready['parallel']))
        self.assertIn('unrelated', [r['task_id'] for r in self.invoke('ready')['items']])
        with self.assertRaises(ValueError):
            runner.prompt(RUN, ())

    def test_block_receipt_only_projects_terminal_fields_and_preserves_record(self):
        claim = self.task('claim')
        self.assertEqual(claim['approval'], ROW['approval'])
        self.assertEqual(claim['prompt'], ROW['prompt'])
        with self.assertRaises(ValueError):
            self.task('block', '--reason', REASON, '--receipt', run='wrong')
        receipt = self.task('block', '--reason', REASON, '--receipt')
        row = queue.entries(self.folder)['items'][TASK]
        self.assertEqual(receipt, {'task_id': TASK, 'run': RUN, 'status': 'blocked',
                                   'finished_at': row['finished_at'], 'reason': REASON})
        for key in ('approval', 'prompt', 'context', 'return_card'):
            self.assertEqual(row[key], ROW[key])

    def test_default_terminal_output_preserves_legacy_result(self):
        self.task('claim')
        out = self.task('block', '--reason', REASON)
        row = queue.entries(self.folder)['items'][TASK]
        self.assertEqual(out, {key: value for key, value in row.items() if key != 'prompt'})

    def test_receipt_does_not_bypass_native_readback(self):
        self.task('claim')
        queue.save(self.folder / 'progress.json', {'tasks': {TASK: {'done': True, 'provenance': 'verified_test'}}})
        with self.assertRaisesRegex(ValueError, 'Slack'):
            self.task('finish', '--receipt')
        self.assertEqual(queue.entries(self.folder)['items'][TASK]['status'], 'running')

    def test_finish_requires_progress_for_every_original_task(self):
        row = {k: v for k, v in ROW.items() if k != 'approval'}
        row['return_card'] = {'task_ids': ['first', 'second']}
        self.seed(row)
        self.task('claim')
        progress = {'first': {'done': True, 'provenance': 'verified_test'}}
        queue.save(self.folder / 'progress.json', {'tasks': progress})
        with self.assertRaises(ValueError):
            self.task('finish', '--receipt')
        progress['second'] = progress['first']
        queue.save(self.folder / 'progress.json', {'tasks': progress})
        receipt = self.task('finish', '--receipt')
        row = queue.entries(self.folder)['items'][TASK]
        self.assertEqual(receipt, {'task_id': TASK, 'run': RUN, 'status': 'complete',
                                   'finished_at': row['finished_at'], 'reason': None})

    def test_receipt_invalid_before_nonterminal_actions(self):
        for action in ('claim', 'ready', 'slack-intent', 'calendar-verify'):
            with self.subTest(action=action), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                self.task(action, '--receipt')
        self.assertEqual(queue.entries(self.folder)['items'][TASK], ROW)


if __name__ == '__main__':
    unittest.main()
