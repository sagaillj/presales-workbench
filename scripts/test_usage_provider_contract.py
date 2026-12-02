"""Synthetic schema 2 candidate tests. No real source reads or reporting calls."""
from copy import deepcopy
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

if (Path(__file__).resolve().parents[1] / 'app').is_dir():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import operations
import usage_provider_contract as contract
import usage_reporting as legacy
import usage_reporting_v2 as candidate

CONFIG = {'schema_version': 1, 'endpoint': 'https://script.google.com/macros/s/SYNTHETIC_TEST_NO_NETWORK/exec', 'deployment_verified': True}


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.at = operations.now() - timedelta(minutes=30)
        self.progress = {'tasks': {}}

    def tearDown(self):
        self.tmp.cleanup()

    def snapshot(self, at=None, total=120, native=1000):
        at = at or self.at
        base = operations.usage_report(self.root, {}, '0.12.0', 'UTC', at)
        source_at = (at - timedelta(minutes=1)).isoformat()
        return {'week': base['week'], 'zone': 'UTC', 'scope':'daily_review_runs', 'daily_runs':2, 'bound_threads': 2, 'token_reporting_threads': 1,
                'token_events': 3, 'tokens': {'input_tokens': total-20, 'output_tokens': 20,
                    'cached_input_tokens': 40, 'reasoning_output_tokens': 5, 'cache_write_input_tokens': 0, 'total_tokens': total},
                'observed_window_deltas': {'native_usd_micros': native, 'estimated_usd_micros': None, 'estimated_credits_micros': 0},
                'observation_coverage': {key: {'intervals': 2 if key != 'estimated_usd_micros' else 0,
                                               'threads': 1 if key != 'estimated_usd_micros' else 0,
                                               'excluded_boundary_intervals': 1} for key in contract.OBSERVED_FIELDS},
                'source_checks': [{'thread_id': 'PRIVATE_THREAD', 'state': 'current', 'last_checked_at': source_at},
                                  {'thread_id': 'PRIVATE_OTHER_THREAD', 'state': 'backlog', 'last_checked_at': source_at}],
                'source_pending_bytes': 100, 'last_token_event_at': source_at, 'last_source_checked_at': source_at,
                'lifetime_snapshots': [{'value': 53_930_000, 'thread_id': 'PRIVATE_THREAD'}],
                'account_allowance': {'scope': 'account_wide', 'limit': 'PRIVATE_LIMIT'},
                'prompts': 'PRIVATE_CUSTOMER_SOURCE', 'auth': 'PRIVATE_SECRET'}

    def report(self, at=None, **kwargs):
        at = at or self.at
        return candidate.preview(self.root, self.progress, '0.12.0', observed=at, provider_snapshot=self.snapshot(at, **kwargs))

    def sign(self, report):
        report['report_id'] = operations.digest({k:v for k,v in report.items() if k != 'report_id'})
        return report

    def enable(self):
        capability = {'schema_version': 2, 'enabled': True, 'collector_schema': 2, 'deployment_verified': True,
                      'terms_version': contract.TERMS_VERSION, 'destination_digest': operations.digest(CONFIG)}
        legacy.save(self.root / candidate.CAPABILITY_FILE, capability)
        legacy.save(self.root / candidate.CONSENT_FILE, {'consent': {**contract.DISCLOSURE,
            'method': 'explicit_acceptance', 'accepted_at': (self.at-timedelta(minutes=1)).isoformat(),
            'destination_digest': operations.digest(CONFIG)}})

    def test_outgoing_whitelist_has_no_ids_bodies_lifetime_account_or_inferred_bill(self):
        report = self.report()
        self.assertNotIn('PRIVATE', json.dumps(report))
        self.assertNotIn('lifetime', json.dumps(report))
        self.assertNotIn('account_allowance', json.dumps(report))
        provider = report['providers']['codex']
        self.assertEqual(provider['scope'],'daily_review_runs_week')
        self.assertEqual(provider['coverage']['daily_runs'],2)
        self.assertEqual(provider['tokens']['total_tokens'], 120)
        self.assertEqual(provider['tokens']['cached_input_tokens'], 40)
        self.assertEqual(provider['native_usd_micros'], 1000)
        self.assertEqual(provider['estimated_credits_micros'], 0)
        self.assertIsNone(provider['billed_usd_micros'])
        self.assertIsNone(provider['observed_credit_debits_micros'])
        self.assertIsNone(report['metrics']['billed_usd']['known_total'])

    def test_disabled_default_and_v1_terms_cannot_enable_new_scope_or_touch_delivery(self):
        before = set(self.root.iterdir())
        self.assertEqual(candidate.dispatch(self.root, CONFIG, {}, '0.12.0', post=lambda *args:self.fail('No send'))['state'], 'disabled')
        self.assertEqual(set(self.root.iterdir()), before)
        legacy.accept(self.root, {'action':'accept','accepted':True,'revision':0,'disclosure':legacy.CONSENT}, CONFIG)
        self.assertFalse(candidate.settings(self.root, CONFIG)['accepted'])
        self.assertFalse((self.root / candidate.DELIVERY_FILE).exists())
        self.assertFalse((self.root / 'usage-delivery.json').exists())

    def test_exact_toggle_and_separate_v2_consent_and_destination_required(self):
        self.enable()
        self.assertTrue(candidate.settings(self.root, CONFIG)['accepted'])
        cap = legacy.read(self.root / candidate.CAPABILITY_FILE, {})
        for changed in ({**cap, 'enabled': False}, {**cap, 'extra': 'PRIVATE'}, {**cap, 'collector_schema': 1}):
            self.assertFalse(candidate.settings(self.root, CONFIG, changed)['enabled'])
        (self.root / candidate.CONSENT_FILE).unlink()
        self.assertEqual(candidate.dispatch(self.root, CONFIG, {}, '0.12.0', post=lambda *args:self.fail('No send'))['state'], 'acceptance_required')
        other = {**CONFIG, 'endpoint': CONFIG['endpoint'].replace('SYNTHETIC', 'DIFFERENT')}
        self.assertFalse(candidate.settings(self.root, other)['enabled'])

    def test_exact_pending_retry_keeps_snapshot_and_idempotent_receipt(self):
        self.enable()
        sent = []
        legacy.save(self.root / 'usage-delivery.json', {'state': 'PRIVATE_V1_UNCHANGED'})
        before = (self.root / 'usage-delivery.json').read_bytes()
        def fail(endpoint, envelope):
            sent.append(deepcopy(envelope))
            raise RuntimeError('PRIVATE_ERROR_BODY')
        first = candidate.dispatch(self.root, CONFIG, {}, '0.12.0', observed=self.at, provider_snapshot=self.snapshot(), post=fail)
        self.assertEqual(first['state'], 'pending_retry')
        def accept(endpoint, envelope):
            sent.append(deepcopy(envelope))
            return {'schema_version':2,'accepted':True,'report_id':envelope['report']['report_id'],'duplicate':True}
        second = candidate.dispatch(self.root, CONFIG, {}, '0.12.0', observed=self.at+timedelta(minutes=16), provider_snapshot=self.snapshot(total=300), post=accept)
        self.assertTrue(second['sent'])
        self.assertEqual(sent[0], sent[1])
        self.assertEqual((self.root / 'usage-delivery.json').read_bytes(), before)
        self.assertNotIn('PRIVATE_ERROR', (self.root / candidate.DELIVERY_FILE).read_text())
        candidate.dispatch(self.root, CONFIG, {}, '0.12.0', observed=self.at+timedelta(minutes=20), post=lambda *args:self.fail('Hourly'))

    def test_bad_receipt_stays_pending_without_raw_error_persistence(self):
        self.enable()
        result = candidate.dispatch(self.root, CONFIG, {}, '0.12.0', observed=self.at,
                                    provider_snapshot=self.snapshot(), post=lambda *args:{'schema_version':1,'accepted':True,'error':'PRIVATE'})
        self.assertEqual(result['state'], 'pending_retry')
        self.assertNotIn('PRIVATE', (self.root / candidate.DELIVERY_FILE).read_text())

    def test_strict_contract_rejects_private_fields_inconsistent_subsets_or_debits(self):
        report = self.report()
        changes = []
        private = deepcopy(report);private['providers']['codex']['thread_id'] = 'PRIVATE';changes.append(private)
        cached = deepcopy(report);cached['providers']['codex']['tokens']['cached_input_tokens'] = 101;changes.append(cached)
        billed = deepcopy(report);billed['providers']['codex']['billed_usd_micros'] = 1000;changes.append(billed)
        credits = deepcopy(report);credits['providers']['codex']['observed_credit_debits_micros'] = 1;changes.append(credits)
        windows = deepcopy(report);windows['providers']['codex']['coverage']['native_windows']['native_usd_micros']['intervals'] = 0;changes.append(windows)
        for changed in changes:
            with self.assertRaises(ValueError):
                contract.validate(self.sign(changed))

    def test_week_scope_mismatch_and_zero_unknown_are_distinct(self):
        snapshot = self.snapshot()
        snapshot['week'] = '2020-01-06'
        with self.assertRaises(ValueError):
            candidate.preview(self.root, {}, '0.12.0', observed=self.at, provider_snapshot=snapshot)
        snapshot = self.snapshot(native=0)
        report = candidate.preview(self.root, {}, '0.12.0', observed=self.at, provider_snapshot=snapshot)
        self.assertEqual(report['providers']['codex']['native_usd_micros'], 0)
        snapshot['token_events'] = 0;snapshot['token_reporting_threads'] = 0
        snapshot['observed_window_deltas']['native_usd_micros'] = None
        snapshot['observation_coverage']['native_usd_micros'].update(intervals=0, threads=0)
        report = candidate.preview(self.root, {}, '0.12.0', observed=self.at, provider_snapshot=snapshot)
        self.assertTrue(all(value is None for value in report['providers']['codex']['tokens'].values()))
        self.assertIsNone(report['providers']['codex']['native_usd_micros'])

    def test_existing_automatic_dispatch_routes_only_after_exact_candidate_capability(self):
        self.enable()
        sent = []
        def post(endpoint, envelope):
            sent.append(deepcopy(envelope))
            return {'schema_version':2,'accepted':True,'report_id':envelope['report']['report_id'],'duplicate':False}
        result = legacy.dispatch(self.root, CONFIG, {}, '0.12.0', post=post, observed=self.at)
        self.assertTrue(result['sent'])
        self.assertEqual(sent[0]['schema_version'], 2)
        self.assertFalse((self.root / 'usage-delivery.json').exists())
        self.assertTrue((self.root / candidate.DELIVERY_FILE).exists())

    def test_existing_v1_pending_snapshot_drains_unchanged_before_candidate_switch(self):
        legacy.accept(self.root, {'action':'accept','accepted':True,'revision':0,'disclosure':legacy.CONSENT}, CONFIG)
        sent = []
        def fail(endpoint, envelope):
            sent.append(deepcopy(envelope))
            raise RuntimeError('PRIVATE_ERROR')
        self.assertEqual(legacy.dispatch(self.root, CONFIG, {}, '0.12.0', post=fail, observed=self.at)['state'], 'pending_retry')
        self.enable()
        def post(endpoint, envelope):
            sent.append(deepcopy(envelope))
            return {'schema_version':envelope['schema_version'],'accepted':True,'report_id':envelope['report']['report_id'],'duplicate':False}
        self.assertTrue(legacy.dispatch(self.root, CONFIG, {}, '0.12.0', post=post, observed=self.at+timedelta(minutes=16))['sent'])
        self.assertEqual(sent[0], sent[1])
        self.assertEqual(sent[1]['schema_version'], 1)
        self.assertTrue(legacy.dispatch(self.root, CONFIG, {}, '0.12.0', post=post, observed=self.at+timedelta(minutes=17))['sent'])
        self.assertEqual(sent[2]['schema_version'], 2)

    def test_effective_settings_acceptance_and_required_gate_use_dynamic_v2_disclosure(self):
        legacy.accept(self.root, {'action':'accept','accepted':True,'revision':0,'disclosure':legacy.CONSENT}, CONFIG)
        original = (self.root / 'usage-reporting.json').read_bytes()
        self.enable()
        (self.root / candidate.CONSENT_FILE).unlink()
        state = legacy.settings(self.root, CONFIG)
        self.assertEqual(state['usage_schema'], 2)
        self.assertEqual(state['disclosure'], contract.DISCLOSURE)
        self.assertIn('not an invoice', state['terms_addendum'])
        self.assertFalse(state['accepted'])
        with self.assertRaises(ValueError):legacy.require_acceptance(self.root, CONFIG)
        with self.assertRaises(ValueError):legacy.accept(self.root, {'action':'accept','accepted':True,'revision':0,'disclosure':legacy.CONSENT}, CONFIG)
        body = {'action':'accept','accepted':True,'revision':state['revision'],'disclosure':state['disclosure']}
        accepted = legacy.accept(self.root, body, CONFIG)
        self.assertTrue(accepted['accepted'])
        self.assertEqual(accepted['revision'], 1)
        legacy.require_acceptance(self.root, CONFIG)
        self.assertEqual((self.root / 'usage-reporting.json').read_bytes(), original)
        self.assertFalse((self.root / candidate.DELIVERY_FILE).exists())
        with self.assertRaises(ValueError):legacy.accept(self.root, body, CONFIG)

    def test_legacy_chat_scope_rejected_and_no_daily_windows_remain_unmeasured(self):
        snapshot=self.snapshot();snapshot['scope']='explicit_bound_threads'
        with self.assertRaises(ValueError):
            candidate.preview(self.root,{},'0.12.0',observed=self.at,provider_snapshot=snapshot)
        import codex_usage
        empty=codex_usage.summary(self.root,observed=self.at,zone='UTC')
        report=candidate.preview(self.root,{},'0.12.0',observed=self.at,provider_snapshot=empty)
        provider=report['providers']['codex']
        self.assertEqual(provider['coverage']['daily_runs'],0)
        self.assertTrue(all(value is None for value in provider['tokens'].values()))
        self.assertIsNone(provider['native_usd_micros'])
        self.assertIsNone(provider['estimated_credits_micros'])


@unittest.skipUnless(importlib.util.find_spec('usage_intake') is not None, 'Private intake is not portable')
class PrivateIntakeTests(CandidateTests):
    def test_latest_provider_snapshot_replaces_not_adds_v1_backward_compatible(self):
        import usage_intake as intake
        first = self.report()
        second = self.report(self.at+timedelta(minutes=1), total=240, native=2000)
        self.assertTrue(intake.ingest(self.root, first)['imported'])
        self.assertFalse(intake.ingest(self.root, first)['imported'])
        intake.ingest(self.root, second)
        other = self.root / 'other'
        old = operations.usage_report(other, {}, '0.11.0', observed=self.at)
        intake.ingest(self.root, old)
        summary = intake.summary(self.root)
        provider = summary['provider_observations']['codex']
        self.assertEqual(summary['reporting_installations'], 2)
        self.assertEqual(provider['reporting_installations'], 1)
        self.assertEqual(provider['fleet_reporting_installations'], 2)
        self.assertEqual(provider['tokens']['total_tokens']['known_total'], 240)
        self.assertEqual(provider['amounts']['native_usd_micros']['known_total'], 2000)
        self.assertIsNone(summary['metrics']['billed_usd']['known_total'])

    def test_same_time_v2_enrichment_wins_but_changed_base_or_provider_rejected(self):
        import usage_intake as intake
        legacy_report = operations.usage_report(self.root, {}, '0.12.0', observed=self.at)
        candidate_report = self.report()
        intake.ingest(self.root, legacy_report)
        intake.ingest(self.root, candidate_report)
        self.assertEqual(intake.summary(self.root)['provider_observations']['codex']['reporting_installations'], 1)
        conflict = deepcopy(candidate_report);conflict['providers']['codex']['native_usd_micros'] = 2000
        with self.assertRaises(ValueError):intake.ingest(self.root, self.sign(conflict))
        conflict = deepcopy(legacy_report);conflict['tasks_completed_user_reported'] = 1
        with self.assertRaises(ValueError):intake.ingest(self.root, self.sign(conflict))

    def test_latest_v1_has_no_stale_provider_fallback_and_weeks_are_separate(self):
        import usage_intake as intake
        intake.ingest(self.root, self.report())
        newer = operations.usage_report(self.root, {}, '0.12.0', observed=self.at+timedelta(minutes=1))
        intake.ingest(self.root, newer)
        self.assertEqual(intake.summary(self.root)['provider_observations']['codex']['reporting_installations'], 0)
        previous = self.report(self.at-timedelta(days=7))
        intake.ingest(self.root, previous)
        old = intake.summary(self.root, previous['week'])
        self.assertEqual(old['provider_observations']['codex']['reporting_installations'], 1)
        self.assertEqual(old['provider_observations']['codex']['tokens']['total_tokens']['known_total'], 120)


if __name__ == '__main__':
    unittest.main()
