import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import demo_preparation as demo

NOW = datetime(2026, 12, 2, 16, tzinfo=timezone.utc)


def request():
    return {'id': 'call-123-next-demo', 'deal_id': '123', 'deal_name': 'Example customer',
            'deal_url': 'https://example.test/deals/123', 'intent_verified': True, 'prep_confirmation': 'explicit_rep_agreement',
            'user_responsible': True, 'due_at': '2026-12-03T15:00:00-05:00',
            'source': {'url': 'https://example.test/calls/123', 'author': 'Sales rep',
                       'at': '2026-12-02T10:00:00-05:00',
                       'excerpt': 'We agreed a customer demo tomorrow. Please prepare the sales handoff story.'}}


class DemoPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.signal = request()

    def tearDown(self):
        self.tmp.cleanup()

    def packet(self, signals=None, **state):
        return demo.snapshot(self.folder, {'demo_requests': signals if signals is not None else [self.signal], **state}, now=NOW)

    def test_explicit_future_call_request_creates_one_stable_card_and_no_write(self):
        first = self.packet();second = self.packet()
        self.assertEqual(len(first['cards']), 1)
        self.assertEqual(first['cards'][0]['id'], second['cards'][0]['id'])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(first['cards'][0]['source']['excerpt'], self.signal['source']['excerpt'])

    def test_logged_demo_type_or_mention_alone_is_not_a_future_assignment(self):
        state = {'calls': [{'call_id': '123', 'title': 'Demo', 'type': 'Presales Led Demo',
                            'notes': 'A demo might help eventually.'}]}
        self.assertEqual(self.packet([], **state)['cards'], [])

    def test_nested_call_request_works(self):
        self.assertEqual(len(self.packet([], calls=[{'call_id': '123', 'demo_request': self.signal}])['cards']), 1)

    def test_scope_and_source_are_required(self):
        for changes in [{'intent_verified': False}, {'user_responsible': False}, {'deal_id': ''},
                        {'deal_url': 'javascript:bad'}, {'source': {'at': '2026-12-02'}},
                        {'due_at': '2026-12-01T15:00:00Z'}, {'due_at': '2026-12-03T10:00:00'},
                        {'status': 'cancelled'}]:
            with self.subTest(changes=changes):
                self.assertEqual(self.packet([{**self.signal, **changes}])['cards'], [])

    def test_undated_request_needs_explicit_future_evidence(self):
        self.signal.pop('due_at')
        self.assertEqual(self.packet()['cards'], [])
        self.signal['future_demo_verified'] = True
        self.assertEqual(len(self.packet()['cards']), 1)

    def test_future_dated_observation_is_rejected(self):
        self.signal['source']['at'] = '2026-12-04T10:00:00Z'
        self.assertEqual(self.packet()['cards'], [])

    def event(self):
        return {'id': 'calendar-1', 'kind': 'customer', 'demo_verified': True,
                'user_joining_verified': True, 'prep_confirmation': 'rep_prep_completed', 'deal_id': '123',
                'deal_url': self.signal['deal_url'], 'title': 'Example customer demo',
                'at': '2026-12-03T15:00:00-05:00', 'verified_at': '2026-12-02T15:00:00Z',
                'source_url': 'https://example.test/calendar/1'}

    def test_invitation_alone_offers_a_rep_checkin(self):
        event = {**self.event(), 'prep_confirmation': None, 'rep_name': 'Example Rep'}
        packet = self.packet([], demo_calendar={'events': [event]})
        self.assertEqual(packet['cards'], [])
        self.assertEqual(packet['checkins'][0]['rep_name'], 'Example Rep')

    def test_verified_calendar_event_creates_prep(self):
        self.assertEqual(len(self.packet([], demo_calendar={'events': [self.event()]})['cards']), 1)

    def test_latest_cancellation_wins_and_reschedule_keeps_id(self):
        event = self.event();cancelled = {**event, 'status': 'cancelled', 'verified_at': '2026-12-02T15:30:00Z'}
        self.assertEqual(self.packet([], demo_calendar={'events': [cancelled, event]})['cards'], [])
        before = self.packet([], demo_calendar={'events': [event]})['cards'][0]['id']
        event['at'] = '2026-12-04T15:00:00-05:00'
        self.assertEqual(self.packet([], demo_calendar={'events': [event]})['cards'][0]['id'], before)

    def test_backup_or_internal_meeting_does_not_invent_another_build(self):
        for field in [{'coverage_role': 'backup'}, {'kind': 'internal_prep'}, {'user_joining_verified': False}]:
            self.assertEqual(self.packet([], demo_calendar={'events': [{**self.event(), **field}]})['cards'], [])

    def test_completion_survives_and_generating_instructions_is_not_completion(self):
        packet = self.packet();ident = packet['cards'][0]['id']
        self.assertEqual(demo.handoff(packet, ident)['card_id'], ident)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.packet(progress={'tasks': {ident: {'done': True}}})['cards'], [])
        self.signal['parent_task_id'] = 'existing-demo'
        self.assertEqual(self.packet(progress={'tasks': {'existing-demo': {'done': True}}})['cards'], [])

    def test_undated_note_enriches_one_scheduled_occurrence(self):
        self.signal.pop('due_at');self.signal.update(future_demo_verified=True, summary='Show service handoff', flow=['Service outcome', 'Service record'])
        packet = self.packet(demo_calendar={'events': [self.event()]})
        self.assertEqual(len(packet['cards']), 1)
        self.assertEqual(packet['cards'][0]['flow'], self.signal['flow'])
        self.assertEqual(len(packet['cards'][0]['supporting_sources']), 1)

    def test_saving_flow_roundtrips_and_rejects_stale_revision(self):
        body = {'action': 'preferences', 'revision': 0, 'flow': ['Outcome', 'Customer proof'], 'notes': 'Keep it short.'}
        saved = demo.update_preferences(self.folder, body)
        self.assertEqual(saved['revision'], 1)
        self.assertEqual(self.packet()['cards'][0]['flow'], body['flow'])
        with self.assertRaises(demo.Conflict):demo.update_preferences(self.folder, body)
        self.assertEqual(demo.preferences(self.folder)['notes'], 'Keep it short.')

    def test_preferences_are_not_permission_fields(self):
        body = {'action': 'preferences', 'revision': 0, 'flow': ['Outcome'], 'notes': '', 'write_authorized': True}
        with self.assertRaises(ValueError):demo.update_preferences(self.folder, body)
        for steps in [[], ['x'] * 13, ['x' * 301]]:
            with self.assertRaises(ValueError):demo.flow(steps)

    def test_profile_flow_and_module_opt_out_survive(self):
        profile = {'preferences': {'demo_flow': 'My opening\nMy proof', 'demo_preferences': 'Brief', 'modules': ['demo_prep']}}
        self.assertEqual(self.packet(profile=profile)['cards'][0]['flow'], ['My opening', 'My proof'])
        profile['preferences']['modules'] = ['call_hygiene']
        self.assertEqual(self.packet(profile=profile)['cards'], [])
        profile['preferences']['modules'] = {'demo_prep': False, 'call_hygiene': True}
        self.assertEqual(self.packet(profile=profile)['cards'], [])
        profile['preferences']['modules']['demo_prep'] = True
        self.assertEqual(len(self.packet(profile=profile)['cards']), 1)

    def test_deal_agenda_wins_over_saved_default_and_stale_request_fails(self):
        demo.update_preferences(self.folder, {'action': 'preferences', 'revision': 0, 'flow': ['Default changed'], 'notes': ''})
        self.signal['flow'] = ['Customer agenda']
        packet = self.packet();self.assertEqual(packet['cards'][0]['flow'], ['Customer agenda'])
        with self.assertRaises(LookupError):demo.handoff(self.packet([]), packet['cards'][0]['id'])

    def test_repeated_calls_about_one_undated_demo_are_consolidated(self):
        self.signal.pop('due_at');self.signal['future_demo_verified'] = True
        newer = copy.deepcopy(self.signal);newer['id'] = 'newer-call';newer['source']['at'] = '2026-12-02T15:30:00Z'
        self.assertEqual(len(self.packet([self.signal, newer])['cards']), 1)

    def test_dated_note_and_calendar_share_one_card_and_existing_task(self):
        self.signal['parent_task_id'] = 'existing-prep-task'
        packet = self.packet(demo_calendar={'events': [self.event()]})
        self.assertEqual(len(packet['cards']), 1)
        self.assertEqual(packet['cards'][0]['parent_task_id'], 'existing-prep-task')
        self.assertEqual(len(packet['cards'][0]['supporting_sources']), 1)

    def test_completed_occurrence_is_not_reopened_by_calendar_refresh(self):
        self.signal.update(event_id='calendar-1', status='completed')
        self.assertEqual(self.packet(demo_calendar={'events': [self.event()]})['cards'], [])

    def test_explicit_agenda_survives_newer_invitation_metadata(self):
        self.signal.update(event_id='calendar-1', flow=['Customer-specific agenda'])
        packet = self.packet(demo_calendar={'events': [self.event()]})
        self.assertEqual(len(packet['cards']), 1)
        self.assertEqual(packet['cards'][0]['flow'], ['Customer-specific agenda'])

    def test_portal_generation_is_not_readiness(self):
        (self.folder / 'demo-portals.json').write_text(json.dumps({'items': [{'deal_id': '123', 'status': 'in_progress', 'portal_id': '456', 'observed_at': '2026-12-02T15:00:00Z'}]}))
        packet = self.packet();self.assertFalse(packet['cards'][0]['portal']['readiness_verified'])
        prompt = demo.handoff(packet, packet['cards'][0]['id'])['prompt']
        self.assertIn('456', prompt)
        self.assertIn('in_progress', prompt)
        self.assertIn('Customer agenda' if self.signal.get('flow') else demo.DEFAULT_FLOW[0], prompt)


if __name__ == '__main__':unittest.main()
