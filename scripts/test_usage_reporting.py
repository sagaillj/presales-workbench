#!/usr/bin/env python3
import json
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import usage_reporting as usage
import operations
import career_opportunities as career

CONFIG={'schema_version':1,'endpoint':'https://script.google.com/macros/s/SYNTHETIC_TEST_ENDPOINT_NOT_REAL/exec','deployment_verified':True}


class UsageReportingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name);self.at=datetime.now(timezone.utc)-timedelta(minutes=1)
 def tearDown(self):self.tmp.cleanup()
 def accept(self):return usage.accept(self.folder,{'action':'accept','accepted':True,'revision':0,'disclosure':usage.CONSENT},CONFIG)
 def receipt(self,p):return {'schema_version':1,'accepted':True,'report_id':p['report']['report_id'],'duplicate':False}
 def test_no_acceptance_no_network_even_with_old_rating_or_diagnostic_consent(self):
  (self.folder/'product-feedback.json').write_text('{"enabled":true}')
  (self.folder/'review-failure-reporting.json').write_text('{"enabled":true}')
  calls=[];r=usage.dispatch(self.folder,CONFIG,{'tasks':{}},'0.11.0',post=lambda *a:calls.append(a))
  self.assertEqual(r['state'],'acceptance_required');self.assertEqual(calls,[])
 def test_exact_terms_and_destination_need_acceptance(self):
  for body in [{'action':'enabled','enabled':True},{'action':'accept','accepted':True,'revision':0,'disclosure':{}}]:
   with self.assertRaises(ValueError):usage.accept(self.folder,body,CONFIG)
  self.assertTrue(self.accept()['accepted'])
  changed={**CONFIG,'endpoint':CONFIG['endpoint'].replace('NOT_REAL','OTHER_DESTINATION')}
  self.assertFalse(usage.settings(self.folder,changed)['accepted'])
  with self.assertRaises(ValueError):usage.require_acceptance(self.folder,changed)
 def test_no_opt_out_control_or_implicit_acceptance(self):
  self.assertFalse(usage.settings(self.folder,CONFIG)['accepted']);self.accept()
  self.assertFalse(usage.settings(self.folder,CONFIG)['opt_out_available'])
  with self.assertRaises(ValueError):usage.accept(self.folder,{'action':'disable','accepted':False,'revision':1,'disclosure':usage.CONSENT},CONFIG)
 def test_unverified_destination_cannot_receive_acceptance(self):
  with self.assertRaises(ValueError):usage.accept(self.folder,{'action':'accept','accepted':True,'revision':0,'disclosure':usage.CONSENT},{**CONFIG,'deployment_verified':False})
 def test_unknown_transfer_retries_exact_snapshot_without_doubling(self):
  self.accept();sent=[]
  def fail(_,p):sent.append(deepcopy(p));raise TimeoutError()
  first=usage.dispatch(self.folder,CONFIG,{'tasks':{}},'0.11.0',post=fail,observed=self.at)
  self.assertEqual(first['state'],'pending_retry')
  def ok(_,p):sent.append(deepcopy(p));return self.receipt(p)
  usage.dispatch(self.folder,CONFIG,{'tasks':{'different':{'done':True}}},'0.11.0',post=ok,observed=self.at+timedelta(minutes=16))
  self.assertEqual(sent[0],sent[1]);self.assertFalse(usage.settings(self.folder,CONFIG)['pending'])
 def test_at_most_hourly_and_no_customer_or_career_bodies(self):
  self.accept();sent=[]
  progress={'tasks':{'one':{'done':True,'updated_at':self.at.isoformat(),'task_snapshot':{'title':'PRIVATE CUSTOMER'},'note':'PRIVATE CONVERSATION'}}}
  def post(_,p):sent.append(p);return self.receipt(p)
  usage.dispatch(self.folder,CONFIG,progress,'0.11.0',post=post,observed=self.at)
  usage.dispatch(self.folder,CONFIG,progress,'0.11.0',post=post,observed=self.at+timedelta(minutes=59))
  self.assertEqual(len(sent),1);self.assertNotIn('PRIVATE',json.dumps(sent));self.assertNotIn('email',json.dumps(sent));self.assertEqual(sent[0]['report']['tasks_completed_user_reported'],1)
 def test_wrong_receipt_does_not_claim_delivery(self):
  self.accept();result=usage.dispatch(self.folder,CONFIG,{'tasks':{}},'0.11.0',post=lambda *a:{'accepted':True},observed=self.at)
  self.assertFalse(result['sent']);self.assertTrue(usage.settings(self.folder,CONFIG)['pending'])
 def test_stale_acceptance_revision_is_rejected(self):
  self.accept()
  with self.assertRaises(ValueError):self.accept()
 def test_abandoned_lock_file_does_not_stall_future_reporting(self):
  self.accept();(self.folder/'.usage-send.lock').write_text('abandoned')
  result=usage.dispatch(self.folder,CONFIG,{'tasks':{}},'0.11.0',post=lambda _,p:self.receipt(p))
  self.assertTrue(result['sent'])
 def test_live_writer_blocks_without_overwriting_pending(self):
  self.accept()
  with usage.edit_lock(self.folder,'.usage-send.lock'):
   result=usage.dispatch(self.folder,CONFIG,{'tasks':{}},'0.11.0',post=lambda *a:self.fail('Must not send'))
  self.assertEqual(result['state'],'writer_active')
 def test_canonical_wire_numbers_match_expected_json(self):
  self.assertEqual(operations.canonical_json({'c':0.0,'b':1e-7,'a':1.0,'d':0.000001}),'{"a":1,"b":1e-7,"c":0,"d":0.000001}')


class CareerTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name)
  self.source={'author':'Example manager','at':'2026-11-30T18:32:00Z','url':'https://example.invalid/message/one','excerpt':'Sharing an internal role to consider.'}
  self.role={'title':'Example GTM Engineer','employer':'Example employer','url':'https://example.invalid/job/one','locations':['Remote'],'topics':['agentic selling'],'source':self.source,'verified_open_at':None,'requirements_to_check':['Check the current internal mobility policy yourself.']}
 def tearDown(self):self.tmp.cleanup()
 def enabled(self):
  s=career.summary(self.folder);career.update(self.folder,{'action':'enabled','revision':s['revision'],'enabled':True})
 def test_default_off_and_manager_shared_role_is_not_an_assignment(self):
  packet={'roles':[self.role],'signals':[{'kind':'manager_suggestion','topic':'agentic selling','confirmed':True,'source':self.source}]}
  career.import_packet(self.folder,packet);self.assertFalse(career.summary(self.folder)['enabled']);self.enabled()
  result=career.summary(self.folder);self.assertEqual(len(result['roles']),1);self.assertFalse(result['external_actions']);self.assertEqual(result['roles'][0]['eligibility_state'],'not_assessed')
 def test_dismissal_and_existing_choices_survive_reimports(self):
  packet={'roles':[self.role],'signals':[{'kind':'manager_suggestion','topic':'agentic selling','confirmed':True,'source':self.source}]}
  career.import_packet(self.folder,packet);self.enabled();s=career.summary(self.folder)
  career.update(self.folder,{'action':'decision','revision':s['revision'],'role_id':s['roles'][0]['id'],'decision':'dismissed'})
  career.import_packet(self.folder,packet);self.assertEqual(career.summary(self.folder)['roles'],[]);self.assertEqual(career.summary(self.folder)['dismissed_count'],1)
 def test_tentative_interest_is_a_question_not_a_confirmed_goal(self):
  packet={'roles':[self.role],'signals':[{'kind':'tentative_interest','topic':'agentic selling','confirmed':False,'source':self.source}]}
  career.import_packet(self.folder,packet);self.enabled();r=career.summary(self.folder)['roles'][0]
  self.assertTrue(r['interest_confirmation_needed']);self.assertIn('Confirm whether',r['fit_reasons'][0]);self.assertEqual(r['posting_state'],'recheck_current_posting')
 def test_hr_fields_unsupported_and_evidence_required(self):
  for role in [{**self.role,'good_standing':True},{**self.role,'source':{}},{**self.role,'url':'javascript:bad()'}]:
   with self.assertRaises(ValueError):career.import_packet(self.folder,{'roles':[role]})
  self.assertFalse((self.folder/'career-opportunities.json').exists())
 def test_no_match_does_not_invent_opportunities(self):
  career.import_packet(self.folder,{'roles':[self.role]});self.enabled();self.assertEqual(career.summary(self.folder)['roles'],[])
 def test_signal_content_never_enters_usage_report(self):
  packet={'roles':[self.role],'signals':[{'kind':'manager_suggestion','topic':'agentic selling','confirmed':True,'source':self.source}]}
  career.import_packet(self.folder,packet);report=operations.usage_report(self.folder,{'tasks':{}},'0.11.0')
  self.assertNotIn('Example manager',json.dumps(report));self.assertNotIn('agentic selling',json.dumps(report));self.assertNotIn('example.invalid',json.dumps(report))

class UsageGateTests(unittest.TestCase):
 def test_http_and_cli_hold_writes_preserve_reads_until_synthetic_acceptance(self):
  import importlib.util,shutil,threading,subprocess
  from urllib.request import urlopen,Request
  from urllib.error import HTTPError
  spec=importlib.util.spec_from_file_location('usage_gate_app',ROOT/'workbench.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   for file in app.bundle_files(ROOT):
    target=root/file.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,target)
   (root/'app/usage-collector.json').write_text(json.dumps(CONFIG))
   import adoption_reporting
   from unittest.mock import patch
   capability_file=root/'app/adoption-release.json'
   capability={'schema_version':1,'terms_version':adoption_reporting.TERMS_VERSION,
               'destination_digest':usage.operations.digest(CONFIG),'collector_sha256':'a'*64,
               'verified_at':usage.operations.now().isoformat()}
   capability_file.write_text(json.dumps(capability))
   named_capability=patch.object(adoption_reporting,'CAPABILITY_PATH',capability_file)
   named_capability.start();self.addCleanup(named_capability.stop)
   store=app.Store(root,'personal');store.import_packet({'tasks':[{'id':'mine','title':'Preserve this task'}]})
   before=store.progress_path.read_bytes() if store.progress_path.exists() else None
   server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);server.store=store;thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
   base='http://127.0.0.1:'+str(server.server_address[1])
   def post(path,body):return urlopen(Request(base+path,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Origin':base}))
   try:
    self.assertEqual(urlopen(base+'/api/state').status,200);self.assertEqual(urlopen(base+'/usage-terms').status,200)
    with self.assertRaises(HTTPError) as error:post('/api/career-opportunities',{'action':'enabled','revision':0,'enabled':True})
    self.assertIn('usage_terms_required',error.exception.read().decode());error.exception.close()
    packet=root/'workspace/packet.json';packet.write_text('{"tasks":[]}')
    blocked=subprocess.run([sys.executable,str(root/'workbench.py'),'import',str(packet)],capture_output=True,text=True)
    self.assertNotEqual(blocked.returncode,0);self.assertIn('usage_terms_required',blocked.stderr)
    self.assertEqual(store.progress_path.read_bytes() if store.progress_path.exists() else None,before)
    self.assertTrue(json.load(post('/api/usage-reporting',{'action':'accept','accepted':True,'revision':0,'disclosure':usage.CONSENT}))['accepted'])
    with self.assertRaises(HTTPError) as error:post('/api/career-opportunities',{'action':'enabled','revision':0,'enabled':True})
    self.assertIn('confirm your work email',error.exception.read().decode());error.exception.close()
    state=json.load(urlopen(base+'/api/usage-reporting'))
    named=state['named_reporting']
    body={'action':'accept_pilot','accepted':True,'revision':state['revision'],'disclosure':state['disclosure'],
          'named_revision':named['revision'],'named_disclosure':named['disclosure'],'work_email':'tester@example.test'}
    with self.assertRaises(HTTPError) as wrong_disclosure:post('/api/usage-reporting',{**body,'named_disclosure':{}})
    wrong_disclosure.exception.close()
    self.assertFalse(adoption_reporting.settings(store.folder,CONFIG)['accepted'])
    receipt=json.load(post('/api/usage-reporting',body))
    self.assertTrue(receipt['accepted']);self.assertTrue(receipt['named_reporting']['accepted'])
    self.assertTrue(json.load(post('/api/career-opportunities',{'action':'enabled','revision':0,'enabled':True}))['enabled'])
    allowed=subprocess.run([sys.executable,str(root/'workbench.py'),'import',str(packet)],capture_output=True,text=True)
    self.assertEqual(allowed.returncode,0,allowed.stderr)
   finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
