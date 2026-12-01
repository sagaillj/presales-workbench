"""Real import pipeline tests use only synthetic private local review receipts."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('recovery_import_hook_subject',ROOT/'workbench.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)

class RecoveryImportHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        for file in app.bundle_files(ROOT):
            dest=self.root/file.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,dest)
        self.store=app.Store(self.root,'personal')
    def receipt(self,state='partial',category='body_unavailable'):
        return {'schema_version':1,'version':'0.9.0','review':{'run_id':'synthetic-import-run','stage_outcomes':{'slack':{'state':state,'recovery_category':category}}},'run':{'run_id':'synthetic-import-run','status':'completed_partial','started_at':'2026-11-30T20:00:00Z','finished_at':'2026-11-30T20:01:00Z'}}
    def test_terminal_import_automatically_ingests_once_without_progress_or_view_contamination(self):
        self.store.import_packet({'tasks':[{'id':'actual-example-task','title':'Synthetic owned task'}]});self.store.progress({'task_id':'actual-example-task','done':True})
        progress=self.store.progress_path.read_bytes();receipt=self.receipt()
        result=self.store.import_packet({'review_execution':receipt})
        self.assertEqual(result['review_recovery']['recorded_stage_attempts'],1)
        registry=self.store.folder/'review-recovery.json';before=registry.read_bytes();stamp=registry.stat().st_mtime_ns
        for _ in range(3):self.store.state();self.store.sync_review_recovery()
        self.store.import_packet({'review_execution':deepcopy(receipt)})
        self.assertEqual(registry.read_bytes(),before);self.assertEqual(registry.stat().st_mtime_ns,stamp)
        self.assertEqual(self.store.progress_path.read_bytes(),progress)
        state=json.loads(self.store.state_path.read_text());self.assertNotIn('review_execution',state)
        self.assertEqual(len(json.loads(before)['attempts']),1)
    def test_saved_pending_receipt_is_recovered_on_reopen_and_poll_does_not_become_attempt(self):
        receipt=self.receipt();self.store._queue_review_execution(receipt)
        self.assertFalse((self.store.folder/'review-recovery.json').exists())
        reopened=app.Store(self.root,'personal');result=reopened.state()['review_recovery']
        self.assertEqual(result['recorded_stage_attempts'],1)
        self.assertEqual(result['pending_saved_receipts'],0)
        registry=reopened.folder/'review-recovery.json';before=registry.read_bytes()
        for _ in range(3):reopened.state()
        self.assertEqual(registry.read_bytes(),before)
    def test_active_polling_missing_clocks_and_elapsed_time_do_not_invent_failures(self):
        for mutation in ['active','poll','missing']:
            receipt=self.receipt('stalled','ui_stall')
            if mutation=='active':receipt['run']['status']='running'
            if mutation=='poll':receipt['run']['is_poll']=True
            if mutation=='missing':receipt['run'].pop('finished_at')
            self.store.import_packet({'review_execution':receipt})
        registry=self.store.folder/'review-recovery.json'
        if registry.exists():self.assertEqual(json.loads(registry.read_text())['attempts'],[])
    def test_terminal_stalled_receipt_maps_to_execution_failure_with_actual_clocks(self):
        receipt=self.receipt('stalled');receipt['review']['stage_outcomes']['slack'].pop('recovery_category');receipt['run']['status']='stalled'
        self.store.import_packet({'review_execution':receipt})
        row=app.failure_reporting.settings(self.store.folder,{})['recovery_checks'][0]
        self.assertEqual((row['classification'],row['category']),('execution_failure','ui_stall'))
    def test_imported_repair_with_verified_local_evidence_resolves_without_full_coverage_claim(self):
        receipt=self.receipt();self.store.import_packet({'review_execution':receipt})
        evidence=self.store.folder/'verified-repair.txt';evidence.write_text('Synthetic actual readback fixture')
        receipt['review']['repair_attempts']=[{'attempt_id':'synthetic-repair','owning_run_id':'synthetic-import-run','status':'completed','started_at':'2026-11-30T20:02:00Z','completed_at':'2026-11-30T20:03:00Z','stage_outcomes':{'slack':{'state':'verified_complete','recovery_category':'body_unavailable','verified':True,'verified_at':'2026-11-30T20:02:30Z','evidence':'verified-repair.txt'}}}]
        result=self.store.import_packet({'review_execution':receipt});row=app.failure_reporting.settings(self.store.folder,{})['recovery_checks'][0]
        self.assertEqual(row['state'],'resolved');self.assertTrue(row['repair_verified'])
        self.assertFalse(result['review_recovery']['source_coverage_complete']);self.assertFalse(result['review_recovery']['review_complete'])
    def test_invalid_packet_does_not_enqueue_or_change_state(self):
        before=self.store.state_path.read_bytes()
        with self.assertRaises(ValueError):self.store.import_packet({'tasks':'invalid','review_execution':self.receipt()})
        self.assertEqual(self.store.state_path.read_bytes(),before)
        self.assertFalse((self.store.folder/'review-executions/pending').exists())
    def test_contended_import_retains_receipt_and_next_read_drains_once(self):
        lock=self.store.folder/'.review-recovery-ingestion.lock';lock.write_text('synthetic active writer')
        result=self.store.import_packet({'review_execution':self.receipt()})
        self.assertEqual(result['review_recovery']['state'],'writer_contention')
        self.assertFalse((self.store.folder/'review-recovery.json').exists())
        self.assertEqual(len(list((self.store.folder/'review-executions/pending').glob('*.json'))),1)
        lock.unlink();result=self.store.state()['review_recovery']
        self.assertEqual(result['recorded_stage_attempts'],1)
        self.assertEqual(len(list((self.store.folder/'review-executions/pending').glob('*.json'))),0)

    def test_pending_symlink_is_never_read_or_ingested(self):
        folder=self.store.folder/'review-executions/pending';folder.mkdir(parents=True)
        target=self.root/'synthetic-private.json';target.write_text('{"secret":"SYNTHETIC"}')
        link=folder/('f'*64+'.json');link.symlink_to(target)
        reader=app.read_json
        def guarded(path,*args,**kwargs):
            self.assertNotEqual(Path(path),link,'Do not follow an untrusted pending receipt symlink')
            return reader(path,*args,**kwargs)
        with patch.object(app,'read_json',side_effect=guarded):result=self.store.sync_review_recovery()
        self.assertEqual(result['state'],'pending_saved_receipts')
        self.assertTrue(link.is_symlink());self.assertFalse((self.store.folder/'review-recovery.json').exists())

    def test_no_receipt_or_demo_never_creates_a_failure_from_empty_view(self):
        self.store.state();self.assertFalse((self.store.folder/'review-recovery.json').exists())
        demo=app.Store(self.root,'demo');demo.state();self.assertFalse((demo.folder/'review-recovery.json').exists())

if __name__=='__main__':unittest.main(verbosity=2)
