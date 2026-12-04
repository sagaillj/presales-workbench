"""Hanna regression: preferences are not executions, stale jobs and safe upgrades."""
from pathlib import Path
from datetime import timedelta
from copy import deepcopy
import json,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import feature_execution as execution, automation_preferences as features, operations

class FeatureExecutionTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.folder=Path(self.temp.name);(self.folder/'proof.json').write_text('{"synthetic":true}')
 def tearDown(self):self.temp.cleanup()
 def receipt(self,**kw):
  at=operations.now();return dict(feature_id='call_logging',run_id='synthetic-regression',feature_revision=0,started_at=(at-timedelta(seconds=1)).isoformat(),finished_at=at.isoformat(),state='completed',checked=2,saved=1,reason='none',evidence_path='proof.json',**kw)
 def test_new_preferences_on_without_sending_booking_or_permission_grants(self):
  profile={'permissions':{'log_calls':False},'custom':'preserved'};before=deepcopy(profile);state=features.state(profile)
  for k in ['call_logging','private_deal_channels','browser_cleanup','weekly_qci_reviews']:self.assertTrue(state['features'][k])
  for k in ['internal_outbound_communications','customer_outbound_communications','demo_prep_booking','tech_win_reconciliation','se_assignment']:self.assertFalse(state['features'][k])
  self.assertEqual(profile,before)
 def test_old_saved_off_and_custom_preferences_survive_new_defaults(self):
  profile={'preferences':{'automatic_features':{'revision':9,'features':{'call_logging':False,'weekly_qci_reviews':True,'private_deal_channels':False}},'custom_flow':['my steps']}}
  saved=features.update(profile,{'action':'set','revision':9,'changes':{'prepared_replies':True}})
  self.assertFalse(features.state(saved)['features']['call_logging']);self.assertFalse(features.state(saved)['features']['private_deal_channels']);self.assertEqual(saved['preferences']['custom_flow'],['my steps'])
 def test_on_with_no_receipt_is_unknown_not_completed(self):
  result=execution.status(self.folder,features.state({}));self.assertTrue(all(r['state']=='not_run' and r['saved'] is None for r in result['rows']));self.assertFalse((self.folder/'feature-execution.json').exists())
 def test_exact_native_receipt_is_idempotent_and_revision_change_stales_it(self):
  body=self.receipt();self.assertFalse(execution.record(self.folder,body)['duplicate']);self.assertTrue(execution.record(self.folder,body)['duplicate'])
  state=features.state({});result=execution.status(self.folder,state)['rows'][0];self.assertEqual(result['state'],'completed');self.assertEqual(result['saved'],1)
  state['revision']=1;self.assertEqual(execution.status(self.folder,state)['rows'][0]['state'],'settings_changed')
  with self.assertRaises(ValueError):execution.record(self.folder,{**body,'saved':2})
 def test_blocked_authority_is_visible_without_faking_saves(self):
  body=self.receipt();body.update(state='approval_required',checked=0,saved=0,reason='write_approval');execution.record(self.folder,body)
  self.assertEqual(execution.status(self.folder,features.state({}))['rows'][0]['reason'],'write_approval')
 def test_future_clocks_missing_evidence_and_fake_completion_are_rejected(self):
  body=self.receipt()
  for changes in [{'finished_at':(operations.now()+timedelta(days=1)).isoformat()},{'evidence_path':'../../outside.md'},{'saved':0},{'checked':True},{'saved':3},{'state':'no_matches','saved':1}]:
   with self.assertRaises(ValueError):execution.record(self.folder,{**body,**changes})
 def test_malformed_history_is_visible_and_does_not_break_settings(self):
  (self.folder/'feature-execution.json').write_text('{"schema_version":1,"receipts":[{}]}')
  result=execution.status(self.folder,features.state({}));self.assertIsNotNone(result['load_error']);self.assertEqual(result['rows'][0]['state'],'not_run')
 def test_weekly_qci_and_old_job_contract_are_present(self):
  root=Path(__file__).resolve().parents[1]
  for name in ['docs/DAILY-CLOSEOUT.md','automations/daily-closeout.md','AGENTS.md']:
   self.assertIn('FEATURE-EXECUTION.md',(root/name).read_text())
  text=' '.join((root/'docs/FEATURE-EXECUTION.md').read_text().split());self.assertIn("if this week's packet is missing",text);self.assertIn('no_matches',text);self.assertIn('retaining its custom instructions/model/time/scope',text)

if __name__=='__main__':unittest.main()
