import hashlib,io,json,sys,tempfile,unittest,zipfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import automatic_updates as auto
import product_feedback as feedback
import workbench_updates as updates
import local_changes
from runtime_lock import exclusive
SOURCE=Path(__file__).resolve().parents[1]

def manifest(root,version):
 files={str(p.relative_to(root)):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in root.rglob('*') if p.is_file() and p.name!='BUNDLE-MANIFEST.json' and 'workspace' not in p.relative_to(root).parts}
 (root/'BUNDLE-MANIFEST.json').write_text(json.dumps({'release':version,'files':files}))

class AutomaticUpdateTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'existing';self.root.mkdir();self.folder=self.root/'workspace/personal';self.folder.mkdir(parents=True)
  (self.root/'VERSION').write_text('1.0.0');(self.root/'workbench.py').write_text('old header\nkeep\nfooter\n');manifest(self.root,'1.0.0')
  self.progress=self.folder/'progress.json';self.progress.write_text('{"tasks":{"mine":{"done":true}}}')
  self.calls=[];self.hits=0;self.latest='1.1.0'
  new=Path(self.tmp.name)/'new';(new/'scripts').mkdir(parents=True);(new/'app').mkdir()
  for name in ['scripts/upgrade_existing.py','app/local_changes.py']:(new/name).write_bytes((SOURCE/name).read_bytes())
  logo=new/'app/branding/hex-icon.png';logo.parent.mkdir();logo.write_bytes((SOURCE/'app/branding/hex-icon.png').read_bytes())
  (new/'VERSION').write_text(self.latest);(new/'workbench.py').write_text('new header\nkeep\nfooter\n');manifest(new,self.latest)
  data=io.BytesIO()
  with zipfile.ZipFile(data,'w') as z:
   for p in new.rglob('*'):
    if p.is_file():z.write(p,'presales-workbench-starter/'+str(p.relative_to(new)))
  self.archive=data.getvalue();self.sha=hashlib.sha256(self.archive).hexdigest()
 def metadata(self,req):
  self.hits+=1;tag='v'+self.latest
  return {'id':123,'tag_name':tag,'html_url':'https://github.com/'+feedback.REPOSITORY+'/releases/tag/'+tag,'assets':[{'name':name,'browser_download_url':'https://github.com/'+feedback.REPOSITORY+'/releases/download/'+tag+'/'+name} for name in [auto.ARCHIVE,auto.CHECKSUM]]}
 def download(self,url,limit):
  self.calls.append(url)
  return (self.sha+'  '+auto.ARCHIVE+'\n').encode() if url.endswith('.sha256') else self.archive
 def run_daily(self,**kwargs):return auto.daily(self.root,self.folder,fetch=self.metadata,fetch_bytes=self.download,**kwargs)
 def discover(self,now=None):
  return updates.poll_release(self.root,self.folder,now=now,probe=lambda etag:(self.latest,'tag'),fetch=self.metadata)
 def stage(self,fetch_bytes=None):
  return updates.stage_discovered(self.root,self.folder,stage=lambda root,row:auto.stage(root,row,fetch_bytes or self.download))
 def launch(self,**options):
  result=feedback.release_status(installed='1.0.0',fetch=self.metadata)
  with patch.object(auto.feedback,'release_status',return_value={**result,**options}),patch.object(auto,'download',side_effect=self.download):
   return auto.install_on_launch(self.root,self.folder)
 def opt_in(self):
  self.assertEqual(self.discover(),'checked')
  self.assertEqual(self.stage(),'staged')
  updates.update(self.folder,{'action':'install_at_launch','enabled':True})
 def test_monitor_stages_once_at_five_minutes_and_waits_by_default(self):
  at=datetime.now(timezone.utc)
  self.latest='1.0.0'
  self.assertEqual(self.discover(at),'checked')
  self.assertEqual(self.stage(),'inactive')
  self.latest='1.1.0'
  self.assertEqual(self.discover(at+timedelta(minutes=4)),'cached')
  self.assertEqual(self.discover(at+timedelta(minutes=5)),'checked')
  self.assertEqual(self.stage(),'staged')
  self.assertEqual(self.discover(at+timedelta(minutes=10)),'checked')
  self.assertEqual(self.stage(),'held')
  self.assertEqual(self.hits,1)
  self.assertFalse(self.launch())
  self.assertEqual(len(self.calls),2)
  self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_withdrawn_hint_refreshes_earlier_availability(self):
  at=datetime.now(timezone.utc)
  self.assertEqual(self.discover(at),'checked')
  self.latest='1.0.0'
  self.assertEqual(self.discover(at+timedelta(minutes=5)),'checked')
  self.assertEqual(self.stage(),'inactive')
  self.assertFalse(self.calls)
 def test_manually_upgraded_workspace_invalidates_cached_release(self):
  self.opt_in()
  (self.root/'VERSION').write_text('1.2.0')
  self.assertFalse(self.run_daily(install_now=True)['available'])
  self.assertFalse(self.launch())
  self.assertEqual((self.root/'VERSION').read_text(),'1.2.0')
 def test_cancelled_release_stays_cancelled_for_monitor_daily_and_launch(self):
  self.opt_in()
  updates.update(self.folder,{'action':'cancel'})
  self.assertEqual(self.stage(),'held')
  self.assertIsNone(self.run_daily()['approval'])
  self.assertFalse(self.launch())
  self.assertEqual(len(self.calls),2)
 def test_monitor_does_not_upgrade_a_manual_approval_to_automatic(self):
  self.discover()
  updates.update(self.folder,{'action':'approve','version':self.latest})
  self.assertEqual(self.stage(),'held')
  self.assertFalse(self.calls)
  self.assertFalse(self.run_daily()['approval'].get('automatic'))
 def test_opted_in_clean_launch_preserves_workspace_and_rechecks_checksum(self):
  before=self.progress.read_bytes()
  self.opt_in()
  self.assertTrue(self.launch())
  self.assertEqual(len(self.calls),3)
  self.assertTrue(self.calls[-1].endswith(auto.CHECKSUM))
  self.assertEqual((self.root/'VERSION').read_text(),self.latest)
  self.assertEqual(self.progress.read_bytes(),before)
  self.assertFalse(self.launch())
 def test_launch_holds_active_review_server_and_background_work(self):
  self.opt_in()
  with patch('manual_review.active_daily',return_value='running'):
   self.assertFalse(self.launch())
  with patch('live_activity.status',return_value={'active':True}):
   self.assertFalse(self.launch())
  with exclusive(self.root/'workspace/.app-runtime.lock'),self.assertRaisesRegex(ValueError,'still running'):
   self.launch()
  self.assertEqual(len(self.calls),2)
  self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_launch_rechecks_work_and_terms_after_network(self):
  self.opt_in()
  with patch('live_activity.status',side_effect=[{'active':False},{'active':True}]):
   self.assertFalse(self.launch())
  with patch('usage_reporting.configured',return_value=True),patch('usage_reporting.require_acceptance',side_effect=[None,ValueError('revoked')]):
   with self.assertRaisesRegex(ValueError,'revoked'):self.launch()
  self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_launch_rejects_changed_checksum_identity_and_withdrawn_release(self):
  self.opt_in()
  self.assertFalse(self.launch(release_id=124))
  self.assertFalse(self.launch(available=False))
  self.assertEqual(len(self.calls),2)
  self.sha='0'*64
  self.assertFalse(self.launch())
  self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_monitor_checksum_failure_stops_repeated_archive_downloads(self):
  self.sha='0'*64
  self.discover()
  for _ in range(2):self.assertEqual(self.stage(),'held')
  self.assertEqual(len(self.calls),2)
  self.assertEqual(feedback.read(self.folder/updates.FILE,{})['approval']['status'],'blocked')
 def test_monitor_rechecks_terms_and_preserves_cancellation_during_download(self):
  self.discover()
  with patch('usage_reporting.configured',return_value=True),patch('usage_reporting.require_acceptance',side_effect=[None,ValueError('revoked')]):
   with self.assertRaisesRegex(ValueError,'revoked'):self.stage()
  self.assertFalse(feedback.read(self.folder/updates.FILE,{})['approval'].get('download_verified'))
  def cancel(*_):updates.update(self.folder,{'action':'cancel'})
  self.assertEqual(updates.stage_discovered(self.root,self.folder,stage=cancel),'held')
  self.assertIsNone(feedback.read(self.folder/updates.FILE,{})['approval'])
 def test_daily_opt_out_mid_download_prevents_installer(self):
  def disable(url,limit):
   if url.endswith(auto.ARCHIVE):updates.update(self.folder,{'action':'auto_install_enabled','enabled':False})
   return self.download(url,limit)
  result=auto.daily(self.root,self.folder,fetch=self.metadata,fetch_bytes=disable,install_now=True)
  self.assertIsNone(result['approval'])
  self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_required_usage_terms_hold_updates_then_adopt_accepted_automatic_policy(self):
  import usage_reporting as usage
  config={'schema_version':1,'endpoint':'https://script.google.com/macros/s/SYNTHETIC_TEST_ENDPOINT_NOT_REAL/exec','deployment_verified':True}
  (self.root/'app').mkdir();(self.root/'app/usage-collector.json').write_text(json.dumps(config))
  before=self.progress.read_bytes();updates.update(self.folder,{'action':'auto_install_enabled','enabled':False})
  held=self.run_daily();self.assertEqual(held['status'],'usage_terms_required');self.assertEqual(self.hits,0);self.assertFalse(self.calls)
  usage.accept(self.folder,{'action':'accept','accepted':True,'revision':0,'disclosure':usage.CONSENT},config)
  held=self.run_daily();self.assertEqual(held['status'],'usage_terms_required');self.assertEqual(self.hits,0)
  import adoption_reporting
  with patch.object(adoption_reporting,'capability',return_value={'synthetic':True}):
   adoption_reporting.accept(self.folder,{'action':'accept','accepted':True,'revision':0,
                              'disclosure':adoption_reporting.DISCLOSURE,'work_email':'tester@example.test'},config)
   result=self.run_daily()
  self.assertTrue(result['auto_install_enabled']);self.assertTrue(result['approval']['automatic']);self.assertEqual(self.progress.read_bytes(),before)
 def test_default_downloads_once_and_queues_exact_version(self):
  result=self.run_daily();self.assertTrue(result['auto_install_enabled']);self.assertTrue(result['approval']['download_verified']);self.assertTrue(result['approval']['automatic']);self.assertIn('--install-staged',result['workflow_action'])
  self.run_daily();self.assertEqual(len(self.calls),2);self.assertEqual(self.hits,1);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_later_opt_out_keeps_settings_status_without_downloading(self):
  updates.update(self.folder,{'action':'auto_install_enabled','enabled':False});result=self.run_daily();self.assertTrue(result['available']);self.assertIsNone(result['approval']);self.assertFalse(self.calls)
  updates.update(self.folder,{'action':'approve','version':self.latest});self.assertTrue(self.run_daily()['approval']['download_verified'])
 def test_existing_disabled_checks_and_generic_opt_out_are_honored(self):
  updates.update(self.folder,{'action':'daily_enabled','enabled':False});self.run_daily();self.assertEqual(self.hits,0)
  updates.update(self.folder,{'action':'daily_enabled','enabled':True});(self.root/'workspace/profile.json').write_text(json.dumps({'preferences':{'automatic_features':{'features':{'workbench_update_checks':False}}}}));self.run_daily();self.assertEqual(self.hits,0)
 def test_current_version_does_nothing(self):
  self.latest='1.0.0';result=self.run_daily();self.assertFalse(result['available']);self.assertFalse(self.calls);self.assertIsNone(result['approval'])
 def test_checksum_failure_blocks_without_changing_app(self):
  self.sha='0'*64;result=self.run_daily(install_now=True);self.assertEqual(result['approval']['status'],'blocked');self.assertIn('checksum',result['approval']['detail']);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_running_app_stops_installation(self):
  with exclusive(self.root/'workspace/.app-runtime.lock'):result=self.run_daily(install_now=True)
  self.assertEqual(result['approval']['status'],'blocked');self.assertIn('still running',result['approval']['detail']);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_launch_install_restores_missing_hex_icon_without_touching_personal_logos(self):
  stock=self.root/'app/branding/hex-icon.png';stock.parent.mkdir(parents=True)
  original=(SOURCE/'app/branding/hex-icon.png').read_bytes()
  stock.write_bytes(original);manifest(self.root,'1.0.0');stock.unlink()
  private=self.folder/'deal-logos/1234.png';private.parent.mkdir();private.write_bytes(b'local only')
  self.opt_in()
  self.assertTrue(self.launch())
  self.assertEqual(stock.read_bytes(),original)
  self.assertEqual(private.read_bytes(),b'local only')
 def test_real_install_preserves_progress_and_reapplies_local_edit(self):
  before=self.progress.read_bytes();local_changes.capture(self.root);(self.root/'workbench.py').write_text('old header\nkeep\nmy local footer\n')
  result=self.run_daily(install_now=True);self.assertEqual(result['approval']['status'],'installed',result);self.assertEqual((self.root/'VERSION').read_text(),self.latest);self.assertEqual(self.progress.read_bytes(),before);self.assertEqual((self.root/'workbench.py').read_text(),'new header\nkeep\nmy local footer\n');self.assertTrue(result['installation']['restart_required']);self.assertFalse(result['available'])
 def test_overlapping_edits_stop_and_unmanaged_install_is_never_replaced(self):
  local_changes.capture(self.root);(self.root/'workbench.py').write_text('my own header\nkeep\nfooter\n');result=self.run_daily(install_now=True);self.assertEqual(result['approval']['status'],'blocked');self.assertIn('LOCAL-CHANGES.md',result['approval']['detail']);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
  (self.root/'BUNDLE-MANIFEST.json').unlink();result=self.run_daily(install_now=True);self.assertIn('managed standalone',result['approval']['detail'])
 def test_opt_out_cancels_pending_automatic_update(self):
  self.run_daily();updates.update(self.folder,{'action':'auto_install_enabled','enabled':False});self.assertIsNone(self.run_daily()['approval']);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_active_local_preview_never_downloads_or_installs_an_older_public_base(self):
  data=self.root/'data';data.mkdir();marker=data/'workbench-local-preview.json';marker.write_text(json.dumps({'active':True,'reason':'Local review before publication','provenance':{'source':'current user request'}}))
  before=self.progress.read_bytes();result=self.run_daily(install_now=True)
  self.assertEqual(result['update_hold']['state'],'local_preview_review');self.assertIsNone(result['approval']);self.assertFalse(self.calls);self.assertNotIn('workflow_action',result)
  self.assertEqual(self.progress.read_bytes(),before);self.assertEqual((self.root/'VERSION').read_text(),'1.0.0')
 def test_unsafe_zip_is_rejected_even_with_matching_checksum(self):
  data=io.BytesIO()
  with zipfile.ZipFile(data,'w') as z:z.writestr('presales-workbench-starter/../../escape','unsafe')
  with self.assertRaisesRegex(ValueError,'Unsafe'):auto.verify(data.getvalue(),self.latest,hashlib.sha256(data.getvalue()).hexdigest())

if __name__=='__main__':unittest.main()
