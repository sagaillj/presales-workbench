from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
if (Path(__file__).resolve().parents[1]/'app').is_dir():sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import failure_reporting as subject
import review_recovery as recovery

class FailureReportingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.folder=Path(self.tmp.name)
        self.config={'schema_version':1,'endpoint':'https://script.google.com/macros/s/'+'A'*24+'/exec','recipient_binding':'fixed_workbench_maintainer','deployment_verified':True}
        self.state=recovery.record_attempt({},dict(attempt_id='a'*32,run_id='b'*32,version='0.8.3',stage='slack',category='ui_stall',started_at='2026-11-30T20:00:00Z',completed_at='2026-11-30T20:00:30Z',outcome='partial',progress={}))
        recovery.save_registry(self.folder/'review-recovery.json',self.state,expected_revision=0)
    def enable(self):
        return subject.update_settings(self.folder,{'action':'set','enabled':True,'revision':0,'consent':dict(subject.CONSENT)},self.config)
    def accepted(self,url,payload):
        self.assertEqual(url,self.config['endpoint']);self.assertEqual(set(payload),{'schema_version','delivery_id','report'})
        self.assertNotIn('customer',json.dumps(payload));self.assertEqual(payload['report']['incidents'][0]['stage'],'slack')
        return {'schema_version':1,'state':'accepted','delivery_id':payload['delivery_id'],'recipient_binding':'fixed_workbench_maintainer','mail_accepted':True}
    def test_default_off_status_and_settings_never_send_or_grant_source_access(self):
        self.assertFalse(subject.settings(self.folder,self.config)['enabled'])
        self.assertEqual(subject.dispatch(self.folder,self.config,fetch=lambda *_:self.fail('No send')),{'state':'off','external_write_performed':False})
        saved=self.enable();self.assertTrue(saved['enabled']);self.assertFalse(saved['transmission_on_save'])
        self.assertEqual(saved['consent']['recipient_binding'],'fixed_workbench_maintainer')
        self.assertEqual(recovery.load_registry(self.folder/'review-recovery.json')['deliveries'],{})
    def test_exact_destination_consent_and_revision_required(self):
        for consent in [None,{},dict(subject.CONSENT,recipient_binding='customer')]:
            with self.assertRaises(ValueError):subject.update_settings(self.folder,{'action':'set','enabled':True,'revision':0,'consent':consent},self.config)
        self.enable()
        with self.assertRaises(ValueError):subject.update_settings(self.folder,{'action':'set','enabled':False,'revision':0,'consent':None},self.config)
        self.assertTrue(subject.settings(self.folder,self.config)['enabled'])
    def test_recovery_checks_are_safe_classified_readonly_suggestions(self):
        state=recovery.load_registry(self.folder/'review-recovery.json')
        added=recovery.record_attempt(state,dict(attempt_id='c'*32,run_id='b'*32,version='0.8.3',stage='slack',category='body_unavailable',started_at='2026-11-30T20:01:00Z',completed_at='2026-11-30T20:01:30Z',outcome='partial',progress={}))
        recovery.save_registry(self.folder/'review-recovery.json',added,expected_revision=state['revision'])
        before=(self.folder/'review-recovery.json').read_bytes()
        checks=subject.settings(self.folder,self.config)['recovery_checks']
        self.assertEqual({r['classification'] for r in checks},{'execution_failure','source_visibility_limit'})
        self.assertEqual({r['repair_depth'] for r in checks},{'substantial_first_pass'})
        self.assertTrue(all(r['suggestion_only'] and not r['repair_verified'] for r in checks))
        self.assertTrue(all(r['recorded_attempts']==1 for r in checks))
        self.assertEqual((self.folder/'review-recovery.json').read_bytes(),before)
        serialized=json.dumps(checks)
        for field in ['fingerprint','reason','source_url','verification_digest','http','@']:
            self.assertNotIn(field,serialized)
    def test_second_check_is_deep_and_recovered_requires_actual_saved_proof(self):
        state=recovery.load_registry(self.folder/'review-recovery.json')
        extra=dict(attempt_id='d'*32,run_id='b'*32,version='0.8.3',stage='slack',category='ui_stall',started_at='2026-11-30T20:01:00Z',completed_at='2026-11-30T20:01:30Z',outcome='partial',progress={})
        state=recovery.save_registry(self.folder/'review-recovery.json',recovery.record_attempt(state,extra),expected_revision=state['revision'])
        row=subject.settings(self.folder,self.config)['recovery_checks'][0]
        self.assertEqual((row['repeat_count'],row['repair_depth'],row['repair_verified']),(2,'deep_second_pass',False))
        extra.update(attempt_id='e'*32,started_at='2026-11-30T20:02:00Z',completed_at='2026-11-30T20:02:30Z',outcome='recovered',verified=True,verification_digest='f'*64)
        state=recovery.save_registry(self.folder/'review-recovery.json',recovery.record_attempt(state,extra),expected_revision=state['revision'])
        row=subject.settings(self.folder,self.config)['recovery_checks'][0]
        self.assertEqual((row['state'],row['repair_depth'],row['repair_verified'],row['suggestion_only']),('resolved','none',True,False))

    def test_missing_unverified_or_arbitrary_endpoint_queues_without_fetch(self):
        self.enable()
        for endpoint,verified in [(None,True),('https://private.invalid',True),(self.config['endpoint'],False)]:
            c=dict(self.config,endpoint=endpoint,deployment_verified=verified)
            self.assertEqual(subject.dispatch(self.folder,c,fetch=lambda *_:self.fail('No transport'))['state'],'queued_no_relay')
    def test_injected_accepted_adapter_persists_intent_then_ack_without_claiming_inbox(self):
        self.enable()
        def fetch(url,payload):
            saved=recovery.load_registry(self.folder/'review-recovery.json')
            self.assertEqual(saved['deliveries'][payload['delivery_id']]['status'],'in_flight')
            self.assertEqual({r['state'] for r in saved['outbox'].values()},{'sending'})
            self.assertEqual(saved['deliveries'][payload['delivery_id']]['report_digest'],hashlib.sha256(json.dumps(payload['report'],sort_keys=True,separators=(',',':')).encode()).hexdigest())
            return self.accepted(url,payload)
        r=subject.dispatch(self.folder,self.config,fetch=fetch);self.assertTrue(r['provider_acceptance_verified']);self.assertFalse(r['recipient_inbox_delivery_verified'])
        self.assertEqual({r['state'] for r in recovery.load_registry(self.folder/'review-recovery.json')['outbox'].values()},{'verified_sent'})
    def test_unknown_network_outcome_blocks_retry_without_recording_raw_errors(self):
        self.enable();calls=[]
        def fetch(*_):calls.append(1);raise RuntimeError('CUSTOMER private body and TOKEN')
        r=subject.dispatch(self.folder,self.config,fetch=fetch);self.assertEqual(r['state'],'unknown_delivery');self.assertIsNone(r['external_write_performed'])
        subject.dispatch(self.folder,self.config,fetch=fetch);self.assertEqual(len(calls),1)
        self.assertNotIn('CUSTOMER',(self.folder/'review-recovery.json').read_text())
    def test_unmatched_receipt_is_unknown_but_proven_rate_limit_stays_queued(self):
        self.enable()
        def limited(_,p):return {'schema_version':1,'state':'rate_limited','delivery_id':p['delivery_id'],'recipient_binding':'fixed_workbench_maintainer','mail_accepted':False}
        self.assertEqual(subject.dispatch(self.folder,self.config,fetch=limited)['state'],'rate_limited')
        self.assertEqual({r['state'] for r in recovery.load_registry(self.folder/'review-recovery.json')['outbox'].values()},{'queued'})
        self.assertEqual(subject.dispatch(self.folder,self.config,fetch=lambda *_:{'ok':True})['state'],'unknown_delivery')
    def test_disabling_reporting_retains_local_queue_without_transmission(self):
        self.enable();subject.update_settings(self.folder,{'action':'set','enabled':False,'revision':1,'consent':None},self.config)
        self.assertEqual(subject.dispatch(self.folder,self.config,fetch=lambda *_:self.fail('No send'))['state'],'off')
        self.assertEqual(len(recovery.load_registry(self.folder/'review-recovery.json')['outbox']),1)

if __name__=='__main__':unittest.main(verbosity=2)
