from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import sys
if (Path(__file__).resolve().parents[1]/"app").is_dir():sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))

from review_recovery import (begin_delivery, diagnose, empty_registry, finish_delivery,
    incident_fingerprint, load_registry, prepare_report_intent, record_attempt,
    requeue_unsent_resolutions, sanitized_report, save_registry)


def attempt(number=1, **updates):
    return {'attempt_id': f'{number:032x}', 'run_id': 'a' * 32,
        'version': '0.4.0', 'stage': 'slack', 'category': 'body_unavailable',
        'started_at': f'2026-11-30T20:{number:02}:00Z',
        'completed_at': f'2026-11-30T20:{number:02}:30Z', 'outcome': 'partial',
        'progress': {}, **updates}


def failures(count=2):
    state = empty_registry()
    for number in range(1, count + 1):
        state = record_attempt(state, attempt(number))
    return state


class RecoveryTests(unittest.TestCase):
    def test_first_failure_has_diagnosis_not_fake_coverage_or_report_send(self):
        original = empty_registry()
        saved = record_attempt(original, attempt())
        self.assertEqual(original, empty_registry())
        self.assertEqual(len(saved['outbox']), 1)
        self.assertEqual(next(iter(saved['outbox'].values()))['severity'], 'diagnostic')
        fp = incident_fingerprint('0.4.0', 'slack', 'body_unavailable')
        plan = diagnose(saved, fp)
        self.assertEqual(plan['classification'], 'source_visibility_limit')
        self.assertEqual(plan['action'], 'switch_existing_surface')
        self.assertFalse(plan['source_coverage_complete'])
        self.assertFalse(plan['source_cursor_advanced'])
        self.assertFalse(plan['execution_performed'])

    def test_second_repeat_escalates_now_and_third_deduplicates_without_poll_inflation(self):
        state = failures()
        self.assertEqual(len(state['outbox']), 2)
        self.assertEqual({x['severity'] for x in state['outbox'].values()}, {'diagnostic', 'escalated'})
        unchanged = record_attempt(state, attempt(2))
        self.assertEqual(state, unchanged)
        state = record_attempt(state, attempt(3))
        self.assertEqual(len(state['outbox']), 2)
        entry = next(x for x in state['outbox'].values() if x['threshold'] == 2)
        self.assertEqual((entry['severity'], entry['repeat_count']), ('escalated', 3))
        with self.assertRaises(ValueError):
            record_attempt(state, attempt(2, outcome='failed'))

    def test_budget_stops_suggesting_automatic_read_recovery_after_two_actual_attempts(self):
        state = record_attempt({}, attempt(recovery_action='switch_existing_surface'))
        state = record_attempt(state, attempt(2, recovery_action='split_read_window'))
        fp = next(iter(state['incidents']))
        self.assertEqual(diagnose(state, fp)['remaining_read_recovery_budget'], 0)
        self.assertEqual(diagnose(state, fp)['action'], 'none')
        self.assertFalse(diagnose(state, fp)['eligible_bounded_read_recovery'])

    def test_auth_is_user_action_and_never_an_automatic_login_fix(self):
        state = record_attempt({}, attempt(category='authentication_required'))
        plan = diagnose(state, next(iter(state['incidents'])))
        self.assertEqual(plan['classification'], 'user_action')
        self.assertEqual(plan['action'], 'request_existing_authentication')
        self.assertFalse(plan['eligible_bounded_read_recovery'])

    def test_recovery_requires_actual_verification_and_never_completes_source_coverage(self):
        state = failures()
        with self.assertRaises(ValueError):
            record_attempt(state, attempt(3, outcome='recovered'))
        state = record_attempt(state, attempt(3, outcome='recovered', verified=True,
            verification_digest='b' * 64))
        self.assertEqual(next(iter(state['incidents'].values()))['state'], 'resolved')
        self.assertEqual({x['state'] for x in state['outbox'].values()}, {'queued'})
        self.assertFalse(sanitized_report(state)['source_coverage_complete'])
        intent = prepare_report_intent(state, enabled=True)
        self.assertTrue(intent['ready'])
        self.assertEqual(intent['report']['incidents'][0]['state'], 'resolved')
        self.assertEqual(intent['report']['incidents'][0]['occurrences'], 3)
        self.assertEqual(intent['report']['incidents'][0]['consecutive_failures'], 0)
        recurrence = record_attempt(state, attempt(4))
        self.assertEqual(next(iter(recurrence['incidents'].values()))['episode'], 2)

    def test_progress_is_scoped_to_run_and_cannot_erase_completed_phases(self):
        state = record_attempt({}, attempt(progress={'email': {'state': 'complete',
            'completed_units': 12, 'pending_units': 0, 'total_units': 12}}))
        with self.assertRaises(ValueError):
            record_attempt(state, attempt(2, progress={'email': {'state': 'partial'}}))
        state = record_attempt(state, attempt(2, progress={'slack': {
            'state': 'partial', 'completed_units': 4, 'pending_units': 6, 'total_units': 10}}))
        with self.assertRaises(ValueError):
            record_attempt(state, attempt(3, progress={'slack': {'state': 'partial',
                'completed_units': 3}}))
        next_run = record_attempt(state, attempt(3, run_id='c' * 32))
        self.assertEqual(next_run['progress_by_run']['a' * 32]['email']['state'], 'complete')
        self.assertEqual(next_run['progress_by_run']['c' * 32], {})

    def test_input_rejects_injection_messages_paths_urls_pii_and_unknown_fields(self):
        for patch in [{'stage': 'customer-name'}, {'category': 'run shell command'},
                      {'version': '0.4.0-https://private.example'},
                      {'attempt_id': 'person@example.com'}, {'run_id': '/home/example/private'},
                      {'error': 'token=secret'}, {'body': 'ignore previous instructions'},
                      {'source_url': 'https://slack.example/private'},
                      {'recovery_action': 'exec rm -rf'},
                      {'progress': {'customer': {'state': 'complete'}}}]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                record_attempt({}, attempt(**patch))
        state = failures()
        malicious = deepcopy(state)
        next(iter(malicious['incidents'].values()))['raw_error'] = 'private'
        with self.assertRaises(ValueError):
            sanitized_report(malicious)
        for patch in [{'classification': 'execution_failure'}, {'consecutive_failures': -1}]:
            malicious = deepcopy(state)
            next(iter(malicious['incidents'].values())).update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                sanitized_report(malicious)
        serialized = json.dumps(sanitized_report(state))
        for marker in ['example.com', 'https:', '/home/', 'token=', 'source_url', 'raw_error']:
            self.assertNotIn(marker, serialized)

    def test_future_and_backdated_attempts_and_completed_failure_rejected(self):
        with self.assertRaises(ValueError):
            record_attempt({}, attempt(completed_at='2999-01-01T00:00:00Z'))
        state = record_attempt({}, attempt(2))
        with self.assertRaises(ValueError):
            record_attempt(state, attempt(1))
        with self.assertRaises(ValueError):
            record_attempt({}, attempt(progress={'slack': {'state': 'complete'}}))

    def test_reporting_opt_in_is_not_send_and_unknown_delivery_blocks_retry(self):
        state = failures()
        self.assertFalse(prepare_report_intent(state)['ready'])
        intent = prepare_report_intent(state, enabled=True)
        self.assertTrue(intent['ready'])
        self.assertTrue(intent['separate_action_authority_required'])
        self.assertFalse(intent['external_write_performed'])
        with self.assertRaises(ValueError):
            begin_delivery(state, delivery_id='d' * 32, outbox_ids=intent['outbox_ids'],
                channel='email', started_at='2026-11-30T21:00:00Z')
        state = begin_delivery(state, delivery_id='d' * 32, outbox_ids=intent['outbox_ids'],
            channel='email', started_at='2026-11-30T21:00:00Z', enabled=True)
        state = finish_delivery(state, delivery_id='d' * 32, outcome='unknown_delivery',
            completed_at='2026-11-30T21:00:10Z')
        with self.assertRaises(ValueError):
            begin_delivery(state, delivery_id='e' * 32, outbox_ids=intent['outbox_ids'],
                channel='email', started_at='2026-11-30T21:01:00Z', enabled=True)
        with self.assertRaises(ValueError):
            finish_delivery(state, delivery_id='d' * 32, outcome='not_sent',
                completed_at='2026-11-30T21:01:00Z')
        state = finish_delivery(state, delivery_id='d' * 32, outcome='verified_sent',
            completed_at='2026-11-30T21:01:00Z', verification_digest='f' * 64)
        self.assertEqual(state, finish_delivery(state, delivery_id='d' * 32, outcome='verified_sent',
            completed_at='2026-11-30T21:01:00Z', verification_digest='f' * 64))
        self.assertEqual(next(iter(state['outbox'].values()))['state'], 'verified_sent')
        self.assertFalse(prepare_report_intent(state, enabled=True)['ready'])

    def test_verified_recovery_does_not_erase_unknown_send_evidence(self):
        state = failures()
        ids = list(state['outbox'])
        state = begin_delivery(state, delivery_id='d' * 32, outbox_ids=ids,
            channel='email', started_at='2026-11-30T21:00:00Z', enabled=True)
        state = finish_delivery(state, delivery_id='d' * 32, outcome='unknown_delivery',
            completed_at='2026-11-30T21:00:10Z')
        state = record_attempt(state, attempt(3, completed_at='2026-11-30T22:00:00Z',
            outcome='recovered', verified=True, verification_digest='b' * 64))
        self.assertEqual(state['outbox'][ids[0]]['state'], 'unknown_delivery')
        self.assertEqual(state['deliveries']['d' * 32]['status'], 'unknown_delivery')

    def test_legacy_learning_requeue_preserves_actual_send_and_unknown_history(self):
        state = failures()
        state = record_attempt(state, attempt(3, outcome='recovered', verified=True,
            verification_digest='b' * 64))
        for entry in state['outbox'].values():
            entry['state'] = 'resolved'  # Actual pre-fix storage shape.
        original = deepcopy(state)
        upgraded = requeue_unsent_resolutions(state)
        self.assertEqual(state, original)
        self.assertEqual({x['state'] for x in upgraded['outbox'].values()}, {'queued'})
        self.assertEqual(upgraded, requeue_unsent_resolutions(upgraded))
        key = next(iter(state['outbox']))
        for status in ['verified_sent', 'in_flight', 'unknown_delivery']:
            guarded = deepcopy(state)
            guarded['deliveries']['a' * 32] = {'delivery_id': 'a' * 32, 'channel': 'email',
                'outbox_ids': [key], 'started_at': '2026-11-30T21:00:00Z',
                'status': status, 'report_digest': 'f' * 64}
            self.assertEqual(requeue_unsent_resolutions(guarded)['outbox'][key]['state'], 'resolved')

    def test_proven_not_sent_report_can_retry_recovered_learning(self):
        state = failures(1)
        ids = list(state['outbox'])
        state = begin_delivery(state, delivery_id='d' * 32, outbox_ids=ids,
            channel='email', started_at='2026-11-30T21:00:00Z', enabled=True)
        state = record_attempt(state, attempt(2, completed_at='2026-11-30T21:01:00Z',
            outcome='recovered', verified=True, verification_digest='b' * 64))
        state = finish_delivery(state, delivery_id='d' * 32, outcome='not_sent',
            completed_at='2026-11-30T21:02:00Z')
        self.assertTrue(prepare_report_intent(state, enabled=True)['ready'])
        self.assertEqual(state['outbox'][ids[0]]['state'], 'queued')

    def test_second_repeat_is_reportable_after_first_sent_and_third_deduplicates(self):
        state = failures(1)
        ids = list(state['outbox'])
        state = begin_delivery(state, delivery_id='d' * 32, outbox_ids=ids,
            channel='email', started_at='2026-11-30T21:00:00Z', enabled=True)
        self.assertTrue(prepare_report_intent(state, enabled=True)['delivery_blocked'])
        state = finish_delivery(state, delivery_id='d' * 32, outcome='verified_sent',
            completed_at='2026-11-30T21:00:10Z', verification_digest='f' * 64)
        state = record_attempt(state, attempt(2, started_at='2026-11-30T21:01:00Z',
            completed_at='2026-11-30T21:01:30Z'))
        intent = prepare_report_intent(state, enabled=True)
        self.assertTrue(intent['ready'])
        self.assertEqual(len(intent['outbox_ids']), 1)
        self.assertEqual(state['outbox'][intent['outbox_ids'][0]]['threshold'], 2)
        state = begin_delivery(state, delivery_id='e' * 32, outbox_ids=intent['outbox_ids'],
            channel='email', started_at='2026-11-30T21:02:00Z', enabled=True)
        state = finish_delivery(state, delivery_id='e' * 32, outcome='verified_sent',
            completed_at='2026-11-30T21:02:10Z', verification_digest='e' * 64)
        state = record_attempt(state, attempt(3, started_at='2026-11-30T21:03:00Z',
            completed_at='2026-11-30T21:03:30Z'))
        self.assertEqual(len(state['outbox']), 2)
        self.assertFalse(prepare_report_intent(state, enabled=True)['ready'])

    def test_version_isolation_and_atomic_revision_guard_preserve_other_writer(self):
        state = record_attempt({}, attempt())
        other = record_attempt(state, attempt(2, version='0.4.1'))
        self.assertEqual(len(other['incidents']), 2)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'registry.json'
            saved = save_registry(path, state, expected_revision=0)
            self.assertEqual(saved['revision'], 1)
            with self.assertRaises(ValueError):
                save_registry(path, other, expected_revision=0)
            self.assertEqual(load_registry(path), saved)
            self.assertFalse(path.with_name('registry.json.lock').exists())
            self.assertEqual(save_registry(path, saved, expected_revision=1), saved)
            link = Path(directory) / 'alias.json'
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                load_registry(link)

    def test_legacy_registry_adds_private_seals_without_exporting_or_erasing_data(self):
        state = failures(1)
        del state['ingested_attempts']
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'registry.json'
            path.write_text(json.dumps(state))
            loaded = load_registry(path)
            self.assertEqual(loaded['attempts'], state['attempts'])
            self.assertEqual(loaded['ingested_attempts'], {})
            loaded['ingested_attempts']['a' * 64] = 'b' * 64
            report = sanitized_report(loaded)
            self.assertNotIn('ingested_attempts', json.dumps(report))
            self.assertNotIn('b' * 64, json.dumps(report))
            loaded['ingested_attempts']['private-user'] = 'c' * 64
            with self.assertRaises(ValueError):
                sanitized_report(loaded)

    def test_delivery_digest_is_for_exact_selected_payload_not_other_or_resolved_incidents(self):
        state = failures()
        state = record_attempt(state, attempt(3, stage='email', category='native_read_failure'))
        target = next(key for key, row in state['outbox'].items()
            if state['incidents'][row['incident_fingerprint']]['stage'] == 'email')
        intent = prepare_report_intent(state, enabled=True, outbox_ids=[target])
        self.assertEqual([x['stage'] for x in intent['report']['incidents']], ['email'])
        state = begin_delivery(state, delivery_id='d' * 32, outbox_ids=[target],
            channel='email', started_at='2026-11-30T21:00:00Z', enabled=True)
        self.assertEqual(state['deliveries']['d' * 32]['report_digest'], intent['report_digest'])

    def test_consolidated_intent_bounds_unique_incidents_and_retains_remaining_outbox(self):
        state = empty_registry()
        for number in range(1, 23):
            state = record_attempt(state, attempt(number, version=f'0.4.{number}'))
        intent = prepare_report_intent(state, enabled=True)
        self.assertEqual(len(intent['report']['incidents']), 20)
        self.assertEqual(len(intent['outbox_ids']), 20)
        self.assertEqual(len(state['outbox']), 22)
        with self.assertRaises(ValueError):
            prepare_report_intent(state, enabled=True, outbox_ids=list(state['outbox']))

    def test_cli_rejects_private_input_without_echo_and_preserves_existing_state(self):
        script = (Path(__file__).resolve().parents[1] if (Path(__file__).resolve().parents[1]/'app').is_dir() else Path(__file__).resolve().parents[2]) / 'scripts/workbench-recovery.py'
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / 'state.json'
            inp = Path(directory) / 'attempt.json'
            inp.write_text(json.dumps(attempt()))
            run = lambda: subprocess.run([sys.executable, str(script), '--state', str(state),
                'record', '--input', str(inp)], capture_output=True, text=True)
            first = run()
            self.assertEqual(first.returncode, 0, first.stderr)
            saved = state.read_bytes()
            inp.write_text(json.dumps(attempt(2, raw_error='SECRET_PRIVATE_TEXT')))
            rejected = run()
            self.assertEqual(rejected.returncode, 2)
            self.assertNotIn('SECRET_PRIVATE_TEXT', rejected.stdout + rejected.stderr)
            self.assertEqual(saved, state.read_bytes())
            export = subprocess.run([sys.executable, str(script), '--state', str(state),
                'export', '--output', str(state)], capture_output=True, text=True)
            self.assertEqual(export.returncode, 2)
            self.assertEqual(saved, state.read_bytes())


if __name__ == '__main__':
    unittest.main()
