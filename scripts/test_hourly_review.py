from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

from hourly_review import HourlyReview, api_estimate, probe, slot_at
from usage_reporting import save


class WorkbenchHourlyTest(unittest.TestCase):
    preferences = {'enabled': True, 'timezone': 'America/New_York', 'times': ['09:00', '16:00']}
    friday = datetime(2026, 12, 11, 14, 4, tzinfo=timezone.utc)

    def test_schedule_and_boundaries(self):
        self.assertEqual(slot_at(self.friday, self.preferences).strftime('%H:%M'), '09:00')
        self.assertIsNone(slot_at(self.friday.replace(minute=15), self.preferences))
        self.assertIsNone(slot_at(self.friday.replace(day=12), self.preferences))
        self.assertIsNone(slot_at(self.friday, {**self.preferences, 'enabled': False}))

    def test_api_estimate_counts_cached_tokens_as_part_of_input(self):
        counters = {'inputTokens': 1_000_000, 'cachedInputTokens': 900_000, 'outputTokens': 10_000}
        self.assertEqual(api_estimate('gpt-6.2-sol', counters), .39)
        self.assertIsNone(api_estimate('unknown-model', counters))

    def test_empty_and_unavailable_sources_distinguished(self):
        class Connector:
            def call(self, _, params, **kwargs):
                if params['tool'].startswith('slack.'):
                    return {'isError': True}
                return {'structuredContent': {'message_ids': [], 'next_page_token': None}}
        self.assertEqual(probe(Connector(), 'fixture', self.friday, self.friday),
                         {'slack': 'unavailable', 'gmail': 'no_new_matches'})

    def test_paid_step_skipped_for_empty_slot_and_not_repeated(self):
        class Connector:
            def __init__(self, *args): pass
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def start_thread(self, **kwargs): return 'fixture'
            def tool(self, *args): return {'structuredContent': {'email': 'qa@example.test'}}
            def turn(self, *args, **kwargs): raise AssertionError('Empty delta invoked the model')
            def call(self, _, params, **kwargs):
                if params['tool'].startswith('slack.'):
                    return {'structuredContent': {'results': '# Search\n\nNo results found.\n',
                                                  'pagination_info': 'End of results'}}
                return {'structuredContent': {'message_ids': []}}
        with TemporaryDirectory() as temp, patch('hourly_review.active_daily', return_value=None), \
                patch('hourly_review.cli_binary', return_value='fixture'):
            root = Path(temp)
            save(root/'operating-preferences.json', {'daytime_communications_review': self.preferences})
            worker = HourlyReview(root, root, 'qa@example.test', now=lambda: self.friday, runner=Connector)
            self.assertEqual(worker.tick()['tokens'], 0)
            self.assertIsNone(worker.tick())

    def test_completed_turn_requires_matching_receipt_and_keeps_usage(self):
        class Connector:
            def __init__(self, *args): pass
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def start_thread(self, **kwargs): return 'fixture'
            def tool(self, *args): return {'structuredContent': {'email': 'qa@example.test'}}
            def call(self, _, params, **kwargs):
                if 'tool' not in params:
                    return {'threadUsage': {'threadId': 'fixture', 'nativeUsageUsdMicros': 12}}
                if params['tool'].startswith('slack.'):
                    return {'structuredContent': {'results': '# Search\n\nOne result'}}
                return {'structuredContent': {'message_ids': ['fixture-mail']}}
            def turn(self, thread, text, **kwargs):
                kwargs['collect_usage']({'inputTokens': 125, 'outputTokens': 15})
                return 'completed'
        with TemporaryDirectory() as temp, patch('hourly_review.cli_binary', return_value='fixture'):
            folder = Path(temp)
            worker = HourlyReview(folder, folder, 'qa@example.test', runner=Connector)
            result = worker.run('exact-run', self.friday, self.friday)
            self.assertEqual(result['state'], 'partial')
            self.assertEqual(result['tokens']['inputTokens'], 125)
            self.assertEqual(result['reported_cost_usd'], .000012)
            path = folder/'daytime-reviews/2026-12-11/0904.json'
            save(path, {'run_id': 'older-run'})
            self.assertEqual(worker.run('exact-run', self.friday, self.friday)['state'], 'partial')
            save(path, {'run_id': 'exact-run'})
            # Even a matching run ID cannot substitute for a current attempt,
            # exact candidate dispositions, authorized scope and verified readback.
            self.assertEqual(worker.run('exact-run', self.friday, self.friday)['state'], 'partial')


if __name__ == '__main__':
    unittest.main()
