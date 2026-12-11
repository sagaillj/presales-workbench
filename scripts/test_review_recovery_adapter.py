from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import sys
if (Path(__file__).resolve().parents[1]/"app").is_dir():sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from unittest.mock import patch

import review_recovery_adapter as adapter
from review_recovery import (empty_registry, load_registry, record_attempt, save_registry)


def origin(outcomes=None, **updates):
    return {'run_id': 'private-run-name', 'status': 'completed_partial',
        'finished_at': '2020-01-01T01:00:00Z',
        'stage_outcomes': outcomes or {'slack': {'state': 'partial',
            'reason': 'PRIVATE CUSTOMER TEXT https://private.example token=secret'}}, **updates}


def run(**updates):
    return {'run_id': 'private-run-name', 'status': 'completed_partial',
        'started_at': '2020-01-01T00:00:00Z',
        'finished_at': '2020-01-01T01:00:00Z', **updates}


def repair(number=1, outcomes=None, **updates):
    return {'attempt_id': 'actual-repair-' + str(number), 'owning_run_id': 'private-run-name',
        'started_at': f'2020-01-01T0{number + 1}:00:00Z',
        'completed_at': f'2020-01-01T0{number + 1}:10:00Z',
        'stage_outcomes': outcomes or {'slack': {'state': 'partial'}}, **updates}


class SavedReviewAdapterTests(unittest.TestCase):
    def test_malformed_or_active_saved_repair_is_diagnostic_not_a_new_attempt(self):
        for malformed in ([repair(state='active'), repair(state={'invalid': True}), None],
                          {'unexpected': 'container'}):
            with self.subTest(malformed=malformed), tempfile.TemporaryDirectory() as folder:
                review = origin(repair_attempts=malformed)
                before = deepcopy(review)
                status = adapter.sync_saved_review(folder, review, run(), '0.9.0')
                self.assertEqual(status['recorded_stage_attempts'], 1)  # Actual origin only.
                self.assertGreater(sum(status['ignored_receipts'].values()), 0)
                self.assertEqual(review, before)
                again = adapter.sync_saved_review(folder, review, run(), '0.9.0')
                self.assertEqual(again['recorded_stage_attempts'], 0)

    def test_only_actual_terminal_stalled_stage_is_execution_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            review=origin({'slack':{'state':'stalled'}});marker=run(status='stalled')
            result=adapter.sync_saved_review(folder,review,marker,'0.9.0')
            self.assertEqual(result['recorded_stage_attempts'],1)
            self.assertEqual(result['incidents'][0]['classification'],'execution_failure')
            registry=load_registry(Path(folder)/adapter.REGISTRY_FILENAME)
            self.assertEqual(next(iter(registry['incidents'].values()))['category'],'ui_stall')
            before=(Path(folder)/adapter.REGISTRY_FILENAME).read_bytes()
            marker['is_poll']=True
            self.assertEqual(adapter.sync_saved_review(folder,review,marker,'0.9.0')['recorded_stage_attempts'],0)
            self.assertEqual((Path(folder)/adapter.REGISTRY_FILENAME).read_bytes(),before)

    def test_actual_partial_origin_once_not_poll_or_status_update(self):
        with tempfile.TemporaryDirectory() as folder:
            review, marker = origin(), run()
            original_review, original_marker = deepcopy(review), deepcopy(marker)
            status = adapter.sync_saved_review(folder, review, marker, '0.5.1')
            self.assertEqual(status['recorded_stage_attempts'], 1)
            self.assertEqual(status['incidents'][0]['count'], 1)
            self.assertEqual(status['incidents'][0]['classification'], 'source_visibility_limit')
            self.assertEqual(status['incidents'][0]['read_plan']['repair_depth'], 'substantial_first_pass')
            before = (Path(folder) / adapter.REGISTRY_FILENAME).read_bytes()
            again = adapter.sync_saved_review(folder, review, marker, '0.5.1')
            self.assertEqual(again['recorded_stage_attempts'], 0)
            self.assertEqual(again['registry_revision'], status['registry_revision'])
            self.assertEqual(before, (Path(folder) / adapter.REGISTRY_FILENAME).read_bytes())
            with patch.object(adapter, 'save_registry') as writer:
                adapter.sync_saved_review(folder, review, marker, '0.5.1')
                writer.assert_not_called()
            review['updated_at'] = '2020-01-01T05:00:00Z'
            review['stage_outcomes']['slack']['reason'] = 'DIFFERENT PRIVATE TEXT'
            unchanged = adapter.sync_saved_review(folder, review, marker, '0.5.1')
            self.assertEqual(unchanged['recorded_stage_attempts'], 0)
            self.assertEqual(unchanged['changed_saved_attempts'], 0)
            self.assertEqual(original_marker, marker)
            self.assertEqual(original_review['stage_outcomes']['slack']['state'], 'partial')
            text = json.dumps(unchanged) + (Path(folder) / adapter.REGISTRY_FILENAME).read_text()
            for secret in ['PRIVATE', 'private.example', 'private-run-name', 'token=secret']:
                self.assertNotIn(secret, text)

    def test_running_missing_clocks_naive_clocks_and_polls_do_not_record_or_seal(self):
        cases = [run(status='running'), run(finished_at=None),
            run(started_at='2020-01-01T00:00:00'), run(kind='poll'),
            run(run_id='another-owner'), run(finished_at='2999-01-01T00:00:00Z')]
        for marker in cases:
            with self.subTest(marker=marker), tempfile.TemporaryDirectory() as folder:
                status = adapter.sync_saved_review(folder, origin(), marker)
                self.assertEqual(status['recorded_stage_attempts'], 0)
                state = load_registry(Path(folder) / adapter.REGISTRY_FILENAME)
                self.assertEqual(state['attempts'], [])
                self.assertEqual(state['ingested_attempts'], {})

    def test_actual_complete_attempt_sealed_then_edited_failure_never_invented(self):
        with tempfile.TemporaryDirectory() as folder:
            review = origin({'slack': {'state': 'complete', 'verified': True}})
            first = adapter.sync_saved_review(folder, review, run(status='completed'))
            self.assertEqual(first['incidents'], [])
            registry = load_registry(Path(folder) / adapter.REGISTRY_FILENAME)
            self.assertEqual(len(registry['ingested_attempts']), 1)
            review['stage_outcomes']['slack']['state'] = 'failed'
            edited = adapter.sync_saved_review(folder, review, run(status='completed_partial'))
            self.assertEqual(edited['recorded_stage_attempts'], 0)
            self.assertEqual(edited['changed_saved_attempts'], 1)
            self.assertEqual(edited['incidents'], [])

    def test_real_repairs_escalate_at_second_not_third_and_missing_start_is_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = repair(1)
            del bad['started_at']
            review = origin(repair_attempts=[bad, repair(2), repair(3)])
            status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            self.assertEqual(status['recorded_stage_attempts'], 3)
            self.assertEqual(status['incidents'][0]['count'], 3)
            self.assertEqual(status['incidents'][0]['severity'], 'escalated')
            self.assertEqual(status['queued_reports'], 2)
            self.assertEqual(status['ignored_receipts']['missing_or_invalid_actual_clocks'], 1)
            self.assertEqual(status['incidents'][0]['read_plan']['repair_depth'], 'deep_second_pass')
            repeated = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            self.assertEqual(repeated['recorded_stage_attempts'], 0)
            self.assertEqual(repeated['incidents'][0]['count'], 3)

    def test_partial_does_not_parse_error_text_and_explicit_category_requires_enum(self):
        with tempfile.TemporaryDirectory() as folder:
            review = origin({'email': {'state': 'partial', 'reason': 'AUTH ERROR login failed'},
                'slack': {'state': 'failed', 'recovery_category': 'ui_stall'},
                'calendar': {'state': 'error', 'recovery_category': {'inject': 'private'}},
                'call_logging': 'partial'})
            status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            categories = {x['stage']: x['category'] for x in status['incidents']}
            self.assertEqual(categories, {'email': 'source_visibility_limit',
                'slack': 'ui_stall', 'calendar': 'unknown_failure'})
            self.assertNotIn('AUTH ERROR', json.dumps(status))

    def test_success_needs_existing_incident_aware_verification_and_actual_file_proof(self):
        with tempfile.TemporaryDirectory() as folder:
            proof = Path(folder) / 'native-private-proof.json'
            proof.write_text('{"actual":"private verified readback"}')
            digest = hashlib.sha256(proof.read_bytes()).hexdigest()
            good = {'state': 'complete', 'verified': True,
                'verified_at': '2020-01-01T03:05:00Z',
                'evidence': [{'path': str(proof), 'sha256': digest}]}
            review = origin(repair_attempts=[repair(2, {'slack': good})])
            status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            self.assertEqual(status['recorded_stage_attempts'], 2)
            self.assertEqual(status['incidents'][0]['state'], 'resolved')
            self.assertFalse(status['source_coverage_complete'])
            state = load_registry(Path(folder) / adapter.REGISTRY_FILENAME)
            self.assertEqual(state['attempts'][-1]['outcome'], 'recovered')
            self.assertEqual(state['attempts'][-1]['progress']['slack']['state'], 'complete')
            self.assertNotIn(str(proof), json.dumps(state))
        for update in [{'verified_at': None}, {'verified_at': '2020-01-01T04:00:00Z'},
                       {'verified_at': '2020-01-01T03:05:00'}, {'evidence': '/missing/file'},
                       {'verified': False}, {'evidence': [{'path': str(proof), 'sha256': '0' * 64}]}]:
            with self.subTest(update=update), tempfile.TemporaryDirectory() as folder:
                bad = {**good, **update}
                review = origin(repair_attempts=[repair(2, {'slack': bad})])
                status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
                self.assertEqual(status['incidents'][0]['state'], 'open')
                self.assertEqual(status['incidents'][0]['count'], 1)

    def test_readback_receipt_can_verify_recovery_but_updated_at_or_bare_hash_cannot(self):
        with tempfile.TemporaryDirectory() as folder:
            good = {'state': 'complete', 'verified': True, 'verified_at': '2020-01-01T03:05:00Z',
                'readback_receipt': {'verified': True, 'verified_at': '2020-01-01T03:05:01Z',
                    'sha256': 'a' * 64}}
            review = origin(repair_attempts=[repair(2, {'slack': good})])
            status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            self.assertEqual(status['incidents'][0]['state'], 'resolved')
        with tempfile.TemporaryDirectory() as folder:
            bad = {'state': 'complete', 'verified': True,
                'updated_at': '2020-01-01T03:05:00Z', 'verification_digest': 'a' * 64}
            review = origin(repair_attempts=[repair(2, {'slack': bad})])
            status = adapter.sync_saved_review(folder, review, run(), '0.5.1')
            self.assertEqual(status['incidents'][0]['state'], 'open')

    def test_complete_healthy_stages_never_create_historical_failures_or_erase_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            review = origin({'slack': {'state': 'partial'},
                'email': {'state': 'complete', 'verified': True}})
            review['repair_attempts'] = [repair(2, {'slack': {'state': 'partial'}})]
            status = adapter.sync_saved_review(folder, review, run())
            self.assertEqual([x['stage'] for x in status['incidents']], ['slack'])
            state = load_registry(Path(folder) / adapter.REGISTRY_FILENAME)
            progress = next(iter(state['progress_by_run'].values()))
            self.assertEqual(progress['email']['state'], 'complete')

    def test_aliases_do_not_let_narrow_call_save_completion_erase_partial_source_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            review = origin({'call_logging': {'state': 'complete', 'verified': True}})
            review['source_coverage'] = {'wispr': {'state': 'partial'}, 'slack': 'partial'}
            status = adapter.sync_saved_review(folder, review, run())
            self.assertEqual([(x['stage'], x['count']) for x in status['incidents']], [('calls', 1)])

    def test_schema_unknown_version_and_tampered_storage_fail_without_leaking(self):
        with tempfile.TemporaryDirectory() as folder:
            status = adapter.sync_saved_review(folder, origin(), run(), 'private-company-version')
            self.assertEqual(status['incidents'][0]['version'], 'unknown')
            path = Path(folder) / adapter.REGISTRY_FILENAME
            value = json.loads(path.read_text())
            value['private_error'] = 'SECRET'
            path.write_text(json.dumps(value))
            rejected = adapter.sync_saved_review(folder, origin(), run())
            self.assertEqual(rejected['state'], 'invalid_registry')
            self.assertNotIn('SECRET', json.dumps(rejected))
            self.assertIn('SECRET', path.read_text())  # Never reset/overwrite it.

    def test_cas_retry_reloads_merges_and_never_overwrites_other_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            original_save = adapter.save_registry
            calls = []

            def save(path, state, *, expected_revision):
                calls.append(expected_revision)
                if len(calls) == 1:
                    other = record_attempt(load_registry(path), {
                        'attempt_id': 'b' * 32, 'run_id': 'c' * 32, 'version': '0.5.1',
                        'stage': 'calendar', 'category': 'native_read_failure',
                        'started_at': '2020-01-01T00:00:00Z',
                        'completed_at': '2020-01-01T00:30:00Z', 'outcome': 'failed'})
                    save_registry(path, other, expected_revision=expected_revision)
                    raise ValueError('Concurrent writer')
                return original_save(path, state, expected_revision=expected_revision)

            with patch.object(adapter, 'save_registry', side_effect=save):
                status = adapter.sync_saved_review(folder, origin(), run(), '0.5.1')
            self.assertEqual(status['state'], 'ready')
            self.assertEqual(calls, [0, 1])
            self.assertEqual({x['stage'] for x in status['incidents']}, {'slack', 'calendar'})
            registry = load_registry(Path(folder) / adapter.REGISTRY_FILENAME)
            self.assertEqual(len(registry['attempts']), 2)
            self.assertEqual(len(registry['ingested_attempts']), 1)

    def test_lock_contention_is_bounded_and_never_force_breaks_writer_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder) / (adapter.REGISTRY_FILENAME + '.lock')
            lock.write_text('another writer')
            with patch.object(adapter, 'save_registry', side_effect=FileExistsError) as writer:
                status = adapter.sync_saved_review(folder, origin(), run())
            self.assertEqual(writer.call_count, 3)
            self.assertEqual(status['state'], 'writer_contention')
            self.assertEqual(lock.read_text(), 'another writer')


if __name__ == '__main__':
    unittest.main()
