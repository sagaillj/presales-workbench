#!/usr/bin/env python3
"""Real storage, import, permission and candidate-grading regressions."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import operations as ops
import review_evals
spec=importlib.util.spec_from_file_location('operation_starter',ROOT/'workbench.py')
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)/'events'
        self.start=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
        self.end=(datetime.now(timezone.utc)-timedelta(minutes=30)).isoformat()
    def tearDown(self):self.tmp.cleanup()
    def receipt(self,state='started',at=None,**kw):
        return ops.event('run','attempt','slack_review','read',state,at or self.start,'0.10.0',**kw)
    def test_retry_is_quiet_changed_receipt_rejected(self):
        row=self.receipt();ops.record_many(self.folder,[row]);ops.record_many(self.folder,[row])
        self.assertEqual(ops.health(self.folder)['recorded_events'],1)
        changed={**row,'phase':'final_delta'}
        with self.assertRaises(ValueError):ops.record_many(self.folder,[changed])
        self.assertEqual(ops.rows(self.folder),[row])
    def test_terminal_not_replayed_and_partial_kept(self):
        ops.record_many(self.folder,[self.receipt(),self.receipt('partial',self.end)])
        with self.assertRaises(ValueError):ops.record_many(self.folder,[self.receipt('completed',datetime.now(timezone.utc).isoformat())])
        self.assertEqual(ops.health(self.folder)['attempts'][0]['state'],'partial')
    def test_batch_rolls_back_on_conflict(self):
        row=self.receipt();ops.record_many(self.folder,[row])
        other=ops.event('different','different','onboarding','setup','started',self.start)
        with self.assertRaises(ValueError):ops.record_many(self.folder,[other,{**row,'phase':'final_delta'}])
        self.assertEqual(ops.rows(self.folder),[row])
    def test_concurrent_writers_and_polls(self):
        ops.record_many(self.folder,[])
        def write(i):ops.record_many(self.folder,[ops.event(str(i),str(i),'slack_review','read','started',self.start)])
        with ThreadPoolExecutor(max_workers=5) as pool:list(pool.map(write,range(15)))
        before=(self.folder/'operations.sqlite3').read_bytes()
        for _ in range(3):self.assertEqual(ops.health(self.folder)['total_attempts'],15)
        self.assertEqual((self.folder/'operations.sqlite3').read_bytes(),before)
    def test_overdue_heartbeat_does_not_invent_failure(self):
        ops.record_many(self.folder,[self.receipt()]);row=ops.health(self.folder)['attempts'][0]
        self.assertEqual(row['attention'],'heartbeat_overdue');self.assertEqual(row['state'],'started')
    def test_quality_gates_do_not_turn_unknown_into_coverage(self):
        a=ops.event('r','a','slack_review','review','completed',self.end)
        ops.record_many(self.folder,[a]);self.assertFalse(ops.health(self.folder)['attempts'][0]['coverage_verified'])
        b=ops.event('r2','a2','slack_review','review','completed',self.end,gates={g:True for g in ops.GATES})
        ops.record_many(self.folder,[b]);self.assertEqual(sum(r['coverage_verified'] for r in ops.health(self.folder)['attempts']),1)
    def test_content_nan_negative_counter_and_future_rejected(self):
        for row in [{**self.receipt(),'source_body':'private'},self.receipt(metrics={})]:
            if 'source_body' in row:
                with self.assertRaises(ValueError):ops.record_many(self.folder,[row])
        for metrics in [{'input_tokens':-1},{'input_tokens':True},{'billed_usd':float('nan')},{'raw_error':1}]:
            with self.assertRaises(ValueError):self.receipt('failed',self.end,metrics=metrics)
        with self.assertRaises(ValueError):self.receipt(at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    def test_same_clock_preserves_insertion_order(self):
        ops.record_many(self.folder,[self.receipt(),self.receipt('completed',self.start)])
        self.assertEqual(ops.health(self.folder)['attempts'][0]['state'],'completed')
    def test_unknown_billing_is_null_not_token_estimate(self):
        ops.record_many(self.folder,[self.receipt(),self.receipt('completed',self.end,metrics={'input_tokens':500})])
        report=ops.usage_report(self.folder,{'tasks':{}},'0.10.0')
        self.assertIsNone(report['metrics']['codex_credits']['known_total'])
        self.assertIsNone(report['metrics']['billed_usd']['known_total'])
        self.assertEqual(report['metrics']['input_tokens']['known_total'],500)
    def test_tasks_exclude_orientation_recommendations_reopen_and_future(self):
        stamp=datetime.now(timezone.utc).isoformat()
        progress={'tasks':{k:{'done':True,'updated_at':stamp,**v} for k,v in {
            'real':{},'guide':{'task_snapshot':{'completion_kind':'orientation'}},
            'idea':{'completion_kind':'accept_recommendation'},'reopened':{'done':False},
            'future':{'updated_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()}}.items()}}
        self.assertEqual(ops.usage_report(self.folder,progress,'0.10.0')['tasks_completed_user_reported'],1)
    def test_candidate_missing_or_wrong_critical_decision_fails(self):
        suite=review_evals.load_suite(ROOT/'app/operation-eval-cases.json')
        reference={'cases':[{'id':c['id'],'decision':c['expected']} for c in suite['cases']]}
        result=review_evals.evaluate(suite,reference,candidate_label='harness_reference')
        self.assertEqual(result['passed'],18)
        bad=deepcopy(reference);bad['cases'][0]['decision']={'create_reply_task':True}
        result=review_evals.evaluate(suite,bad,candidate_label='harness_mutation')
        self.assertFalse(result['promotion_allowed']);self.assertEqual(result['critical_failures'],1)
        self.assertEqual(review_evals.evaluate(suite,{'cases':[]},candidate_label='empty')['passed'],0)
        self.assertNotIn('expected',json.dumps(result))


class IntegratedStarterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/'starter'
        shutil.copytree(ROOT,self.root,ignore=shutil.ignore_patterns('workspace','__pycache__'))
        self.store=app.Store(self.root,'personal')
    def tearDown(self):self.tmp.cleanup()
    def test_real_setup_failure_and_success_do_not_change_grants_or_progress(self):
        before=self.store.progress_path.read_bytes()
        with self.assertRaises(ValueError):self.store.setup({'action':'preferences','permissions':{'send_messages':True}})
        self.store.setup({'action':'cadence_preferences','recurring_requested':False})
        h=ops.health(self.store.folder)
        self.assertEqual({r['state'] for r in h['attempts']},{'failed','completed'})
        self.assertEqual(before,self.store.progress_path.read_bytes())
        self.assertTrue(all(v is False for v in app.read_json(self.store.profile_path)['permissions'].values()))
        self.assertNotIn('send_messages',json.dumps(ops.rows(self.store.folder)))
    def test_logging_failure_cannot_break_successful_setup(self):
        (self.store.folder/'operations.sqlite3').write_text('not a sqlite database')
        result=self.store.setup({'action':'cadence_preferences','recurring_requested':False})
        self.assertTrue(result['saved']);self.assertTrue((self.store.folder/'operations-warning.json').exists())
    def test_saved_actual_slack_receipt_records_once_with_original_clocks(self):
        packet={'review_execution':{'schema_version':1,'version':'0.10.0','run':{'run_id':'synthetic-run','status':'completed_partial','started_at':'2020-01-01T00:00:00Z','finished_at':'2020-01-01T01:00:00Z'},'review':{'run_id':'synthetic-run','status':'completed_partial','stage_outcomes':{'slack':{'state':'partial'}}}}}
        before=self.store.progress_path.read_bytes();self.store.import_packet(packet)
        for _ in range(3):self.store.state()
        self.assertEqual(len(ops.rows(self.store.folder)),2)
        self.assertEqual(ops.health(self.store.folder)['attempts'][0]['at'],'2020-01-01T01:00:00+00:00')
        self.assertEqual(before,self.store.progress_path.read_bytes())
    def test_http_mode_isolation_and_personal_usage_tab(self):
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);server.store=self.store
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base='http://127.0.0.1:'+str(server.server_address[1])
        try:
            with urllib.request.urlopen(base+'/api/operations') as response:data=json.load(response)
            self.assertFalse(data['maintainer'])
            with urllib.request.urlopen(base+'/') as response:page=response.read()
            self.assertIn(b'id="settings-tab-diagnostics"',page);self.assertNotIn(b'id="tab-operations"',page)
            self.assertTrue(b'data-personal-usage' in page)
            self.assertFalse(b'/api/workbench-usage' in page or b'manager-preview-switch' in page)
            for route in ['/api/maintainer-usage','/workspace/personal/operations.sqlite3']:
                with self.assertRaises(urllib.error.HTTPError) as ctx:urllib.request.urlopen(base+route)
                self.assertEqual(ctx.exception.code,404);ctx.exception.close()
            with self.assertRaises(urllib.error.HTTPError) as ctx:urllib.request.urlopen(base+'/api/operations/report?mode=demo')
            self.assertEqual(ctx.exception.code,400);ctx.exception.close()
            with urllib.request.urlopen(base+'/operations.js') as response:self.assertIn(b'ILLUSTRATIVE DATA',response.read())
        finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
