from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import delegation_queue as queue
from dfy_runner import CONNECTORS, SETTINGS, qualify, verified_settings
from usage_reporting import save

GOOD = {'passed': True, 'native': {name: True for name in CONNECTORS}}


class DfyRolloutTest(unittest.TestCase):
    def test_failed_connector_cannot_activate_or_touch_scheduled_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / 'workspace/personal'
            schedule = folder / 'delegation-schedule.json'
            save(schedule, {'native_id': 'fixture-check'})
            schedule_bytes = schedule.read_bytes()
            with patch('dfy_runner.cli_binary', return_value='/test/codex'):
                with self.assertRaisesRegex(RuntimeError, 'run_now connector checks'):
                    results = iter([deepcopy(GOOD), {'passed': False}])
                    qualify(root, folder, queue, 'operator@example.test', check=lambda *_a, **_k: next(results))
                self.assertFalse((folder / SETTINGS).exists())
                self.assertEqual(schedule.read_bytes(), schedule_bytes)

    def test_both_triggers_activate_only_for_the_tested_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / 'workspace/personal'
            schedule = folder / 'delegation-schedule.json'
            save(schedule, {'native_id': 'fixture-check'})
            original = schedule.read_bytes()
            with patch('dfy_runner.cli_binary', return_value='/test/codex'):
                result = qualify(root, folder, queue, 'operator@example.test', check=lambda *_a, **_k: deepcopy(GOOD))
                self.assertEqual(result['checks'], ['deadline', 'run_now'])
                self.assertFalse(result['scheduled_job_changed'])
                self.assertEqual(verified_settings(root, folder, 'operator@example.test'), '/test/codex')
                self.assertIsNone(verified_settings(root / 'other', folder, 'operator@example.test'))
                self.assertIsNone(verified_settings(root, folder, 'different@example.test'))
                self.assertEqual(schedule.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
