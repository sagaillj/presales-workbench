import importlib.util,json,tempfile,unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
from datetime import datetime,timezone,timedelta
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import workbench_updates as updates

class UpdateQueueTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.now=datetime(2026,11,18,20,tzinfo=timezone.utc);self.hits=0
 def fetch(self,req):
  self.hits+=1;self.assertEqual(req.full_url,'https://api.github.com/repos/sagaillj/presales-workbench/releases/latest')
  tag='v9.1.0';return {'id':123,'tag_name':tag,'html_url':'https://github.com/sagaillj/presales-workbench/releases/tag/'+tag,'assets':[{'name':n,'browser_download_url':'https://github.com/sagaillj/presales-workbench/releases/download/'+tag+'/'+n} for n in ['presales-workbench-starter-latest.zip','presales-workbench-starter-latest.sha256']]}
 def check(self,**kw):return updates.state(self.root,now=self.now,fetch=self.fetch,installed='0.5.1',**kw)
 def action(self,**body):return updates.update(self.root,body,now=self.now,fetch=self.fetch,installed='0.5.1')
 def test_manual_check_returns_same_install_context_as_footer_refresh(self):
  spec=importlib.util.spec_from_file_location('portable_update_routes',Path(__file__).resolve().parents[1]/'workbench.py')
  app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
  store=SimpleNamespace(root=self.root,mode='personal',folder=self.root/'workspace'/'personal')
  store.folder.mkdir(parents=True)
  (self.root/'VERSION').write_text('0.5.1')
  (self.root/'BUNDLE-MANIFEST.json').write_text('{}')
  handler=app.Handler.__new__(app.Handler)
  handler.server=SimpleNamespace(server_address=('127.0.0.1',8771),store=store)
  handler.path='/api/workbench-update?mode=personal'
  handler.selected_store=lambda:store
  handler.send=lambda status,value:(status,value)
  def post(**action):
   raw=json.dumps(action).encode()
   handler.rfile=BytesIO(raw);handler.headers={'Content-Length':str(len(raw))}
   status,result=handler.do_POST()
   self.assertEqual(status,200,result)
   return result
  release_status=updates.feedback.release_status
  with patch.object(app,'ROOT',self.root), patch.object(updates.feedback,'release_status',side_effect=lambda installed,fetch:release_status(installed,self.fetch)):
   checked=post(action='check')
   self.assertTrue(checked['available'])
   self.assertTrue(checked['managed_install'])
   self.assertEqual(checked['installed'],'0.5.1')
   self.assertEqual(handler.do_GET(),(200,checked))
   self.assertTrue(post(action='install_at_launch',enabled=False)['managed_install'])
   (store.folder.parent/'workbench-local-preview.json').write_text('{"active":true}')
   self.assertTrue(post(action='check')['update_hold'])
   (self.root/'.git').mkdir()
   self.assertFalse(post(action='check')['managed_install'])
 def test_daily_cache_and_opt_out(self):
  self.assertTrue(self.check()['available']);self.check();self.assertEqual(self.hits,1)
  self.now+=timedelta(days=1);self.check();self.assertEqual(self.hits,2)
  self.action(action='daily_enabled',enabled=False);self.now+=timedelta(days=1);self.check();self.assertEqual(self.hits,2)
  self.check(force=True);self.assertEqual(self.hits,3)
 def test_only_exact_fresh_available_release_can_be_approved(self):
  with self.assertRaises(ValueError):self.action(action='approve',version='9.1.0')
  self.check()
  with self.assertRaises(ValueError):self.action(action='approve',version='10.0.0')
  self.now+=timedelta(days=1)
  with self.assertRaises(ValueError):self.action(action='approve',version='9.1.0')
 def test_approval_is_idempotent_version_pinned_and_cancellable(self):
  self.check();one=self.action(action='approve',version='9.1.0');two=self.action(action='approve',version='9.1.0');self.assertEqual(one['approval'],two['approval']);self.assertEqual(one['approval']['release_id'],123);self.assertEqual(one['approval']['status'],'queued');self.assertIsNone(self.action(action='cancel')['approval'])
  history=json.loads((self.root/updates.FILE).read_text())['history'];self.assertEqual(len(history),1)
 def test_failure_does_not_authorize_or_erase_existing_approval(self):
  self.check();self.action(action='approve',version='9.1.0')
  result=updates.state(self.root,now=self.now,force=True,installed='0.5.1',fetch=lambda req: (_ for _ in ()).throw(OSError('offline')))
  self.assertEqual(result['status'],'unavailable');self.assertEqual(result['approval']['version'],'9.1.0');self.assertEqual(result['approval']['status'],'queued')
 def test_outcomes_require_the_approved_version_and_keep_personal_files(self):
  progress=self.root/'progress.json';progress.write_text('{"tasks":{"human":{"done":true}}}');before=progress.read_bytes()
  self.check();self.action(action='approve',version='9.1.0')
  with self.assertRaises(ValueError):updates.finish(self.root,'9.2.0','installed','wrong')
  result=updates.finish(self.root,'9.1.0','blocked','Local app edits need review',now=self.now);self.assertEqual(result['approval']['status'],'blocked');self.assertEqual(progress.read_bytes(),before)
  result=updates.finish(self.root,'9.1.0','installed','Version and first-test checks passed',now=self.now);self.assertFalse(result['available']);self.assertEqual(result['installed'],'9.1.0')

 def test_explicit_policy_migrates_legacy_false_once_and_retains_prior_bytes(self):
  settings=self.root/updates.FILE;settings.write_text(json.dumps({'daily_enabled':True,'auto_install_enabled':False,'history':[{'status':'cancelled'}]}));before=settings.read_bytes()
  self.assertFalse(self.check()['auto_install_enabled']);before=settings.read_bytes()
  result=updates.adopt_automatic_policy(self.root,authority='accepted_terms',terms_version='example-terms',now=self.now)
  self.assertTrue(result['auto_install_enabled']);self.assertFalse(result['requires_manual_approval'])
  backups=list((self.root/'update-policy-backups').glob('*.json'));self.assertEqual(len(backups),1)
  self.assertEqual(backups[0].read_bytes(),before)
  self.assertFalse(json.loads(backups[0].read_bytes())['auto_install_enabled'])
  self.assertEqual(json.loads(backups[0].read_bytes())['history'],[{'status':'cancelled'}])
  self.action(action='auto_install_enabled',enabled=False)
  result=updates.adopt_automatic_policy(self.root,authority='accepted_terms',terms_version='example-terms',now=self.now)
  self.assertFalse(result['auto_install_enabled'])
  self.assertTrue(updates.adopt_automatic_policy(self.root,authority='current_user_instruction',now=self.now)['auto_install_enabled'])
 def test_automatic_queue_pins_fresh_release_without_a_manual_request(self):
  self.check();result=updates.queue_automatic(self.root,now=self.now)
  self.assertEqual(result['approval']['version'],'9.1.0');self.assertEqual(result['approval']['release_id'],123);self.assertTrue(result['approval']['automatic'])
  self.assertFalse(result['requires_manual_approval'])
  self.assertEqual(updates.queue_automatic(self.root,now=self.now)['approval'],result['approval'])
 def test_local_review_hold_preserves_version_and_records_diagnostics_only(self):
  folder=self.root/'data/deal-workbench';folder.mkdir(parents=True)
  marker=folder.parent/'workbench-local-preview.json';marker.write_text(json.dumps({'active':True,'reason':'Requested review before team publication','provenance':{'source':'current user instruction'}}))
  updates.state(folder,now=self.now,fetch=self.fetch,installed='0.5.1')
  result=updates.queue_automatic(folder,now=self.now)
  self.assertEqual(result['update_hold']['state'],'local_preview_review');self.assertIsNone(result['approval']);self.assertEqual(result['installed'],'0.5.1')
  self.assertTrue(json.loads((folder/updates.FILE).read_text())['maintenance_hold']['source_digest'])
  self.assertEqual(sorted(p.name for p in folder.iterdir()),[updates.FILE])
  marker.write_text('{broken')
  self.assertEqual(updates.state(folder,now=self.now,fetch=self.fetch,installed='0.5.1')['update_hold']['state'],'local_preview_invalid')
  marker.write_text(json.dumps({'active':False}))
  result=updates.queue_automatic(folder,now=self.now);self.assertIsNone(result['update_hold']);self.assertTrue(result['approval']['automatic'])
  saved=json.loads((folder/updates.FILE).read_text());self.assertEqual(saved['maintenance_hold_history'][0]['reason'],'Requested review before team publication')

if __name__=='__main__':unittest.main()
