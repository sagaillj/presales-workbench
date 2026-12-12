from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sys
from pathlib import Path as _AppPath
sys.path.insert(0, str(_AppPath(__file__).resolve().parents[1] / 'app'))

import deal_assignment_fast as intake
from usage_reporting import save


class FastDealIntakeTest(unittest.TestCase):
    now = datetime(2026, 12, 14, 15, tzinfo=timezone.utc)
    settings = {'email': 'se@example.test', 'portal': 53, 'owner': '101', 'status_property': 'status'}
    old = {'dealname': 'Historical deal', 'status': 'Tracking'}
    new = {'dealname': 'New deal', 'status': 'Under Review'}

    def test_baseline_and_duplicate_assignment(self):
        first = intake.reconcile({}, {'1000': self.old}, self.settings, self.now)
        self.assertEqual(first['items'], {})
        new_rows = {'1000': self.old, '1001': self.new, '1002': {**self.new, 'status': 'Completed'}}
        observed = intake.reconcile(first, new_rows, self.settings, self.now+timedelta(minutes=5))
        self.assertEqual(list(observed['items']), ['1001'])
        observed['items']['1001']['state'] = 'started'
        later = intake.reconcile(observed, new_rows, self.settings, self.now+timedelta(minutes=10))
        self.assertEqual(later['items']['1001']['state'], 'started')
        with self.assertRaises(ValueError):
            intake.reconcile(first, new_rows, {**self.settings, 'owner': '999'}, self.now)

    def test_withdrawn_assignment_and_partial_project_as_expected(self):
        first = intake.reconcile({}, {'1000': self.old}, self.settings, self.now)
        second = intake.reconcile(first, {'1000': self.old, '1001': self.new}, self.settings, self.now)
        self.assertEqual(intake.reconcile(second, {}, self.settings, self.now)['items']['1001']['state'], 'withdrawn')
        second['items']['1001'].update(state='partial', result={'gap': 'Calendar access unavailable.'})
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save(folder/intake.LEDGER, second)
            state = {'morning_plan': {}, 'progress': {'tasks': {}}}
            intake.project(folder, state)
            card = state['morning_plan']['first_touchpoints'][0]
            self.assertIn('Calendar access unavailable', card['why'])
            self.assertIn('spinning up', state['communications']['items'][0]['body'])
            state = {'morning_plan': {}, 'progress': {'tasks': {card['id']: {'done': True}}}}
            intake.project(folder, state)
            self.assertEqual(state['morning_plan'], {})

    def test_foreign_slack_channel_and_missing_result_do_not_confirm(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'outcome.json'
            self.assertEqual(intake.save_job_result(path, '1001')['state'], 'partial')
            save(path, {'deal_id': '1001', 'state': 'prepared', 'channel_url': 'https://evil.test/archives/C01HELLO',
                        'channel_id': 'C01HELLO', 'slack_team_id': 'E01HELLO'})
            self.assertNotIn('channel_url', intake.save_job_result(path, '1001'))

    def test_five_minute_worker_claims_one_exact_new_assignment(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            settings = {**self.settings, 'owner_property': 'se', 'status_property': 'status'}
            current = {'1000': self.old}
            now = [self.now]
            jobs = []

            class Connector:
                def __init__(self, *args):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *_):
                    pass

                def start_thread(self, **kwargs):
                    return 'canary'

            def work(root, folder, client, ident, entry, settings):
                jobs.append(ident)
                claimed = intake.read(folder/intake.LEDGER, {})['items'][ident]
                self.assertEqual(claimed['state'], 'started')
                return {'state': 'prepared', 'welcome_draft': 'Hey team, looking forward to working together.'}

            def preferences():
                return {'enabled': True, 'timezone': 'America/New_York', 'times': ['10:00'],
                        'slack_five_minute': {'enabled': True}}

            watcher = intake.Watcher(folder, folder, preferences, client=Connector, work=work, clock=lambda: now[0])
            with patch.object(intake, 'policy', return_value=settings), patch.object(intake, 'cli_binary', return_value='codex'), patch.object(intake, 'active_daily', return_value=None), patch.object(intake, 'roster', side_effect=lambda *_: current.copy()):
                self.assertEqual(watcher.tick()['items'], {})
                current.update({'1001': self.new})
                now[0] += timedelta(minutes=5)
                self.assertEqual(watcher.tick()['items']['1001']['state'], 'prepared')
                self.assertIsNone(watcher.tick())
                self.assertEqual(jobs, ['1001'])

    def test_rfp_and_six_distinct_questions_link_only_verified_workbooks(self):
        source = 'https://docs.google.com/spreadsheets/d/fictional-id/edit'
        verified = {'worksheet_url': source, 'worksheet_verified': True}
        self.assertEqual(intake.requirements_review({'requirements': {**verified, 'formal_rfp': True}})['url'], source)
        self.assertIsNone(intake.requirements_review({'requirements': {**verified, 'question_ids': ['a']*6}}))
        sixth = {'question_ids': list('abcdef')}
        self.assertEqual(intake.requirements_review({'requirements': {**verified, **sixth}})['label'], 'Requirements first pass')
        self.assertIsNone(intake.requirements_review({'requirements': {**sixth, 'worksheet_url': source}})['url'])

    def test_long_email_exchange_and_historical_reference(self):
        emails = [f'msg-{i}' for i in range(10)]
        self.assertIsNone(intake.requirements_review({'requirements': {'substantive_email_ids': [emails[0]]*10}}))
        self.assertEqual(intake.requirements_review({'requirements': {'substantive_email_ids': emails}})['label'],
                         'Email thread summary')
        precedent = {'url': 'https://work.slack.com/archives/C01A/p1797024896211689',
                     'name': 'Former Author', 'summary': 'The same setting was tested.'}
        result = intake.precedent_reference({'precedent': precedent})
        self.assertNotIn(precedent['name'], result['summary'])
        result = intake.precedent_reference({'precedent': {**precedent, 'current_employee_verified': True}})
        self.assertIn(precedent['name'], result['summary'])


if __name__ == '__main__':
    unittest.main()
