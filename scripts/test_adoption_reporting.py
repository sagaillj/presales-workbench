"""Named reporting cannot inherit anonymous consent or leak free-form data."""
import json, sys, tempfile, unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import adoption_reporting as adoption
import operations as ops
import usage_reporting as usage
import codex_usage
CONFIG={'schema_version':1,'endpoint':'https://script.google.com/macros/s/SYNTHETIC_ADOPTION_TEST_ONLY/exec','deployment_verified':True}

class AdoptionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.folder=Path(self.tmp.name)/'client';self.folder.mkdir()
  self.at=ops.now()-timedelta(minutes=1)
  self.cap=patch.object(adoption,'capability',lambda config:{'test':True} if config==CONFIG else {});self.cap.start();self.addCleanup(self.cap.stop)
 def accept(self,address='person@example.test'):
  return adoption.accept(self.folder,{'action':'accept','revision':0,'accepted':True,'work_email':address,'disclosure':adoption.DISCLOSURE},CONFIG)
 def preview(self,at=None):return adoption.preview(self.folder,{'tasks':{}},'0.12.3',observed=at,config=CONFIG)
 def sign(self,r):r['report_id']=ops.digest({k:v for k,v in r.items() if k!='report_id'});return r
 def test_old_usage_consent_never_becomes_named_consent(self):
  usage.save(self.folder/'usage-provider-reporting.json',{'revision':1,'consent':{'terms_version':'2026-12-01.2'}})
  calls=[];result=adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=lambda *x:calls.append(x))
  self.assertEqual(result['state'],'acceptance_required');self.assertFalse(calls);self.assertFalse((self.folder/adoption.CONSENT_FILE).exists())
 def test_explicit_exact_acknowledgement_and_email_are_required(self):
  for address in ['bad','x@example.test\nBcc: other@example.test','a'*255+'@example.test']:
   with self.assertRaises(ValueError):self.accept(address)
  body={'action':'accept','revision':0,'accepted':False,'work_email':'person@example.test','disclosure':adoption.DISCLOSURE}
  with self.assertRaises(ValueError):adoption.accept(self.folder,body,CONFIG)
  self.assertTrue(self.accept('Person@Example.test')['accepted'])
  with self.assertRaises(ValueError):self.accept()
  self.assertEqual(adoption.settings(self.folder,CONFIG)['work_email'],'person@example.test')
 def test_no_verified_capability_means_no_acceptance_or_send(self):
  with patch.object(adoption,'capability',lambda c:{}):
   with self.assertRaises(ValueError):self.accept()
   self.assertFalse(adoption.dispatch(self.folder,CONFIG,{},'0.12.3')['sent'])
 def test_actual_start_and_no_runs_remain_distinct(self):
  self.accept();adoption.observe_start(self.folder,self.at);r=self.preview()
  self.assertEqual(r['first_app_seen_at'],self.at.isoformat());self.assertEqual(sum(r['runs'].values()),0);self.assertIsNone(r['last_daily_run_at']);self.assertIsNone(r['usage']['providers']['codex']['tokens']['total_tokens'])
 def test_run_counts_use_real_saved_daily_windows_and_expiry(self):
  self.accept()
  with codex_usage._db(self.folder) as db:
   for ident,state in [('one','completed'),('two','active')]:db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',(ident,'private-thread-not-shared',self.at.isoformat(),self.at.isoformat(),(self.at+timedelta(seconds=5)).isoformat(),self.at.isoformat() if state=='completed' else None,state))
  r=self.preview();self.assertEqual(r['runs']['completed'],1);self.assertEqual(r['runs']['expired'],1);self.assertNotIn('private-thread-not-shared',json.dumps(r));self.assertEqual(r['last_daily_run_at'],self.at.isoformat())
 def test_exact_schema_rejects_content_and_bad_clocks(self):
  self.accept();r=self.preview()
  for change in [{'transcript':'secret'},{'work_email':'bad'},{'last_daily_run_at':(ops.now()+timedelta(days=1)).isoformat()},{'runs':{**r['runs'],'failed':True}},{'errors':[{'workflow':'slack_review','phase':'read','state':'failed','count':1,'raw_error':'secret'}]}]:
   with self.assertRaises((ValueError,TypeError)):adoption.validate(self.sign({**r,**change}))
 def test_detail_requires_its_own_acceptance_and_existing_queue_still_retries(self):
  self.accept()
  body={'action':'accept_details','revision':1,'accepted':True,'work_email':'person@example.test',
        'disclosure':adoption.DETAIL_DISCLOSURE}
  with self.assertRaises(ValueError):adoption.accept(self.folder,body,CONFIG)
  with patch.object(adoption,'capability',return_value={'detail_terms_version':adoption.DETAIL_TERMS_VERSION}):
   self.assertEqual(self.preview()['schema_version'],1)
   at=(ops.now()+timedelta(days=1)).replace(hour=13)
   with patch.object(ops,'now',return_value=at):
    self.assertTrue(adoption.accept(self.folder,body,CONFIG)['details_accepted'])
   later=at+timedelta(minutes=4);before=at-timedelta(minutes=1);start=at+timedelta(minutes=1)
   with codex_usage._db(self.folder) as db:
    for key,when in [('old',before),('new',start)]:
     db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',
      (key,'private-thread',when.isoformat(),when.isoformat(),later.isoformat(),later.isoformat(),'partial'))
   with patch.object(ops,'now',return_value=later):
    ops.record_many(self.folder,[ops.event('private-thread','old','slack_review','read','partial',before.isoformat()),
     ops.event('private-thread','new','slack_review','final_delta','blocked',later.isoformat(),gates={'final_delta':False,'source_coverage':None})])
    payloads=[]
    def failed(_,envelope):payloads.append(deepcopy(envelope));raise TimeoutError()
    self.assertEqual(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=failed,observed=later)['state'],'pending_retry')
   report=payloads[0]['report'];self.assertEqual(report['schema_version'],2)
   self.assertEqual(report['runs']['partial'],2)
   self.assertEqual(report['detail']['runs'],[{'start_at':start.isoformat(),'finished_at':later.isoformat(),'state':'partial'}])
   self.assertEqual(report['detail']['issues'][0]['gates'],{'final_delta':False})
   self.assertEqual(len(report['detail']['issues']),1)
   self.assertNotIn('private-thread',json.dumps(report))
   with self.assertRaises(ValueError):
    tampered=deepcopy(report);tampered['detail']['issues'][0]['raw_error']='private error';adoption.validate(self.sign(tampered))
   def recovered(_,envelope):
    payloads.append(deepcopy(envelope))
    return {'schema_version':1,'report_id':report['report_id'],'accepted':True,'duplicate':False}
   retry=later+timedelta(minutes=16)
   with patch.object(ops,'now',return_value=retry):
    self.assertTrue(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=recovered,observed=retry)['sent'])
   self.assertEqual(payloads[0],payloads[1])
 def test_pending_retry_reuses_exact_payload_then_waits_for_next_run(self):
  self.accept();payloads=[]
  def fail(url,body):payloads.append(deepcopy(body));raise TimeoutError('must not be retained')
  result=adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=fail);self.assertEqual(result['state'],'pending_retry')
  saved=usage.read(self.folder/adoption.DELIVERY_FILE,{})
  def accepted(url,body):payloads.append(deepcopy(body));return {'schema_version':1,'accepted':True,'report_id':body['report']['report_id'],'duplicate':True}
  later=ops.clock(saved['retry_after'])+timedelta(seconds=1)
  with patch.object(ops,'now',lambda:later):result=adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=accepted,observed=later)
  self.assertTrue(result['sent']);self.assertEqual(payloads[0],payloads[1]);self.assertNotIn('must not be retained', (self.folder/adoption.DELIVERY_FILE).read_text())
  self.assertEqual(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=accepted)['state'],'waiting_for_daily_run')
 def test_pending_initial_snapshot_catches_up_new_terminal_run_without_resending_a_poll(self):
  self.accept();calls=[]
  def fail(*args):raise TimeoutError()
  a=adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=fail)
  with codex_usage._db(self.folder) as db:
   db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',('actual-terminal','not-shared',self.at.isoformat(),self.at.isoformat(),self.at.isoformat(),self.at.isoformat(),'completed'))
  def ok(_,body):
   calls.append(deepcopy(body));return {'schema_version':1,'accepted':True,'report_id':body['report']['report_id'],'duplicate':False}
  later=ops.clock(usage.read(self.folder/adoption.DELIVERY_FILE,{})['retry_after'])+timedelta(seconds=1)
  with patch.object(ops,'now',lambda:later):
   self.assertTrue(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=ok,observed=later)['sent'])
   self.assertTrue(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=ok,observed=later)['sent'])
   self.assertFalse(adoption.dispatch(self.folder,CONFIG,{},'0.12.3',post=ok,observed=later)['sent'])
  self.assertEqual(calls[0]['report']['runs']['completed'],0);self.assertEqual(calls[1]['report']['runs']['completed'],1)

 def test_destination_change_and_identity_change_cannot_reuse_ack(self):
  self.accept();self.assertFalse(adoption.settings(self.folder,{**CONFIG,'endpoint':CONFIG['endpoint']+'2'})['accepted'])
  with self.assertRaises(ValueError):adoption.accept(self.folder,{'action':'accept','revision':1,'accepted':True,'work_email':'other@example.test','disclosure':adoption.DISCLOSURE},CONFIG)

if __name__=='__main__':unittest.main()
