from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import manager_team_review as team
from manager_continuity import read


SCOPE = {'email': 'manager@example.com', 'members': [
    {'id': f'person-{n}', 'name': f'Report {n}', 'work_email': f'person-{n}@example.com'}
    for n in range(9)]}
INITIAL = [{'member': member['id'], 'lanes': ['pipeline', 'hex_capacity']}
           for member in SCOPE['members']]


class ManagerTeamReviewTest(unittest.TestCase):
    def test_one_hex_group_and_disjoint_crm_batches(self):
        work = team.lanes(SCOPE, INITIAL, [])
        self.assertEqual(len(work['hubspot']), 3)
        members = [row['id'] for row in SCOPE['members']]
        self.assertEqual(sorted(member for group in work['hubspot'] for member in group), members)
        self.assertEqual(work['hex']['member_ids'], members)
        self.assertEqual(team.lanes(SCOPE, [], []), {'hubspot': [], 'hex': None})
        weekly = [{'member': 'person-3', 'pipeline': True, 'week': '2026-01-05'}]
        self.assertEqual(team.lanes(SCOPE, [], weekly)['hubspot'], [['person-3']])

    def test_paging_uses_source_offset_and_rejects_duplicates(self):
        args_seen = []
        owner = '8'

        def call(_, params):
            args_seen.append(params.copy())
            current = params['offset']
            return {'total': 2, 'offset': 25, 'results': [
                {'id': '2' if current else '1', 'properties': {
                    team.OWNER: owner, team.STATUS: 'Tracking', 'hs_is_closed': 'false', 'dealname': 'Example'}}]}

        result, complete = team.search_open(call, {owner}, team.OWNER, team.STATUS)
        self.assertTrue(complete)
        self.assertEqual(set(result), {'1', '2'})
        self.assertEqual([args['offset'] for args in args_seen], [None, 25])

        def duplicate(name, params):
            return call(name, {**params, 'offset': None})

        self.assertFalse(team.search_open(duplicate, {owner}, team.OWNER, team.STATUS)[1])

    def test_parallel_reads_keep_good_shards_and_do_not_replace_failed_history(self):
        barrier = Barrier(3, timeout=3)

        class Client:
            def call(self, _, params, **kwargs):
                tool, request = params['tool'], params['arguments']
                if tool == 'hubspot.get_user_details':
                    return {'structuredContent': {'accountId': 31, 'userInformation': {'email': SCOPE['email']}}}
                if tool == 'hubspot.search_owners':
                    name = request['searchQuery'].split('@')[0]
                    index = int(name.split('-')[1])
                    return {'structuredContent': {'owners': [
                        {'ownerId': 100 + index, 'name': f'Report {index}', 'email': request['searchQuery'], 'isActive': True}]}}
                owners = request['filterGroups'][0]['filters'][0]['values']
                if '100' in owners:
                    return {'isError': True}
                return {'structuredContent': {'results': [], 'total': 0}}

        @contextmanager
        def connection(_):
            barrier.wait()
            yield Client(), 'thread'

        jobs = team.lanes(SCOPE, INITIAL, [])['hubspot']
        results = team.collect(None, SCOPE, jobs, {'portal_id': 31}, connect=connection)
        self.assertEqual(sum(row['state'] == 'verified' for row in results.values()), 6)
        self.assertEqual(results['person-0']['state'], 'partial')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'people.json'
            pilot = SimpleNamespace(scope=lambda: SCOPE, profile_path=lambda: path)
            start = datetime.now(timezone.utc).isoformat()
            self.assertFalse(path.exists())
            team.merge_packet(path, SCOPE, {'verified': True, 'owner_email': SCOPE['email'],
                'observed_at': start, 'people': {'person-0': {'goals': [{
                    'text': 'Private goal', 'verified': True, 'source_url': 'https://docs.google.com/document/d/a',
                    'observed_at': start}]}}})
            receipts = team.record(pilot, SCOPE, results, INITIAL, [])
            people = read(path)['people']
            self.assertEqual(receipts['person-1']['open_deals'], 0)
            self.assertEqual(people['person-1']['initial_review']['pipeline']['state'], 'verified')
            self.assertEqual(people['person-0']['pipeline_reviews'], [])
            self.assertEqual(people['person-0']['goals'][0]['text'], 'Private goal')
            pilot.scope = lambda: {**SCOPE, 'members': []}
            with self.assertRaises(ValueError):
                team.record(pilot, SCOPE, results, INITIAL, [])


if __name__ == '__main__':
    unittest.main()
