"""Exercise batch claims, verified outcomes, returned cards and exact Slack drafts."""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from delegation_queue import RULE, entries, schedule, transition
from delegation_slack import record
from delegation_worker import tick
spec = importlib.util.spec_from_file_location('delegation_workbench', ROOT / 'workbench.py')
workbench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workbench)


class Delegation(unittest.TestCase):
    def test_claims_blockers_and_exact_send_readback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('examples', 'app'):
                shutil.copytree(ROOT / name, root / name)
            shutil.copyfile(ROOT / 'profile.example.json', root / 'profile.example.json')
            store = workbench.Store(root, 'personal')
            profile = workbench.read_json(store.profile_path, store.profile)
            profile['identity'] = {'email': 'operator@example.test'}
            workbench.atomic_json(store.profile_path, profile)
            state = workbench.read_json(store.state_path)
            general = {'id': 'draft-plan', 'task_id': 'draft-plan', 'title': 'Draft plan', 'lane': 'internal'}
            row = {'id': 'touch', 'task_id': 'touch', 'title': 'Check in with Rep', 'external_view': 'first-touchpoints'}
            state['tasks'].extend([general, row])
            state['morning_plan']['priorities'].append(row)
            state['morning_plan']['internal'].append(general)
            dm = {'verified': True, 'recipient_name': 'Rep', 'slack_team_id': 'T1234567',
                  'slack_channel_id': 'D1234567', 'web_url': 'https://app.slack.com/client/T1234567/D1234567'}
            state['communications'] = {'items': [{'id': 'reply', 'task_id': 'touch',
                'recipient_name': 'Rep', 'delivery': dm, 'channel': 'Slack'}]}
            workbench.atomic_json(store.state_path, state)
            store.delegate({'action': 'queue', 'task_id': 'draft-plan', 'context': 'Use the current brief'})
            self.assertNotIn('draft-plan', [item.get('task_id') for item in store.state()['morning_plan']['internal']])
            claim = transition(store.folder, 'draft-plan', 'claim', run='first')
            self.assertEqual(claim['context'], 'Use the current brief')
            with self.assertRaises(ValueError):
                transition(store.folder, 'draft-plan', 'claim', run='second')
            with self.assertRaises(ValueError):
                transition(store.folder, 'draft-plan', 'finish', run='first')
            transition(store.folder, 'draft-plan', 'block', run='first', reason='Source unavailable')
            state = store.state()
            card = next(item for item in state['morning_plan']['internal'] if item.get('task_id') == 'draft-plan')
            self.assertEqual(card['delegation_issue']['reason'], 'Source unavailable')

            store.delegate({'action': 'queue', 'task_id': 'touch', 'slack_text': 'Exact edited draft'})
            transition(store.folder, 'touch', 'claim', run='slack-run')
            completion = {'task_id': 'touch', 'done': True, 'delegation_run': 'slack-run',
                          'handoff_result': {'summary': 'Verified message delivery.'}}
            with self.assertRaises(ValueError):
                store.progress(completion)
            target = {'team': 'T1234567', 'conversation': 'D1234567'}
            self.assertTrue(record(store.folder, 'touch', 'slack-run', 'slack-intent', target)['can_submit'])
            self.assertFalse(record(store.folder, 'touch', 'slack-run', 'slack-intent', target)['can_submit'])
            evidence = {'url': 'https://example.slack.com/archives/D1234567/p1234567890123456',
                        'sender': 'operator@example.test', 'message': 'Different text',
                        'sent_at': datetime.now(timezone.utc).isoformat()}
            with self.assertRaises(ValueError):
                record(store.folder, 'touch', 'slack-run', 'slack-verify', evidence)
            evidence['message'] = 'Exact edited draft'
            record(store.folder, 'touch', 'slack-run', 'slack-verify', evidence)
            self.assertEqual(store.progress(completion)['tasks']['touch']['provenance'], 'verified_delegation')
            self.assertEqual(transition(store.folder, 'touch', 'finish', run='slack-run')['status'], 'complete')
            self.assertNotIn('prompt', entries(store.folder)['items']['touch'])
            self.assertEqual([item['task_id'] for item in store.state()['delegation_queue']['items']], ['draft-plan'])

            # A deliberate retry enters through the same UI and still uses its verified progress write.
            store.delegate({'action': 'queue', 'task_id': 'draft-plan'})
            self.assertTrue(entries(store.folder)['items']['draft-plan']['wake_immediately'])
            def runner(folder, ids, run, timeout):
                self.assertEqual(ids, ('draft-plan',))
                store.progress({'task_id': ids[0], 'done': True, 'delegation_run': run,
                                'handoff_result': {'summary': 'Verified synthetic result.'}})
            outcome = tick(store.folder, runner)
            self.assertEqual(outcome['verified'], 1)
            self.assertEqual(store.state()['progress']['tasks']['draft-plan']['delegation_run'], outcome['run'])
            self.assertEqual(store.state()['delegation_queue']['items'], [])


    def test_verified_schedule_uses_two_hour_slots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / 'install/workspace/personal'
            job = root / 'automations/test-job/automation.toml'
            job.parent.mkdir(parents=True)
            folder.mkdir(parents=True)
            (folder / 'delegation-schedule.json').write_text(json.dumps({'native_id': 'test-job', 'timezone': 'America/New_York'}))
            job.write_text('status = "ACTIVE"\nrrule = "' + RULE + ';BYSECOND=0"\ncwds = [' + json.dumps(str(root / 'install')) + ']\n')
            current = datetime.fromisoformat('2026-12-11T17:45:00-05:00')
            self.assertEqual(schedule(folder, current, root / 'automations')['next_at'], '2026-12-14T09:30:00-05:00')


if __name__ == '__main__':
    unittest.main()
