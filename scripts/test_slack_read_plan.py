"""Regression fixtures contain synthetic IDs, not exported private Slack bodies."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
if (Path(__file__).resolve().parents[1]/"app").is_dir():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import slack_read_plan
from slack_read_plan import *

class SlackReadPlanTests(unittest.TestCase):
    def config(self):
        return dict(run_id='test-run',workspace_id='W_TEST',user_id='U_TEST',lane='dm',timezone='America/New_York',query_base='is:dm',window_start='2026-11-18T00:00:00-05:00',window_end='2026-11-30T20:00:00-05:00')
    def plan(self):
        p=new_plan(self.config());return p,next(iter(p['shards']))
    def message(self,n,**kw):
        return dict(id=str(n),conversation_id='D_TEST',source_at='2026-11-30T12:00:00-05:00',author='Example colleague',body='Please check the remaining technical question '+str(n),source_url='https://work.slack.com/archives/D_TEST/p'+str(n),body_complete=True,semantic_reviewed=True,attachments_complete=True,attachment_fingerprint='no-attachments-observed',thread_fingerprint='no-replies-observed',thread_required=False,**kw)
    def receipt(self,p,ident,rows,page=1,total=None,pages=1,observed='2026-11-30T20:01:00-05:00'):
        s=p['shards'][ident]
        return dict(generation=s['generation'],query=s['query'],workspace_id='W_TEST',user_id='U_TEST',identity_verified=True,query_verified=True,known_positive_reference='Known positive from same visible query',observed_at=observed,page=page,pages_total=pages,results_total=len(rows) if total is None else total,messages=rows,source_artifacts=[{'path':'fixture-only.txt','sha256':'a'*64}],**({'conversation_filter':{'modifier':'in','value':s['conversation_id'],'verified':True}} if s.get('conversation_id') else {}))
    def close(self,p,ident):
        s=p['shards'][ident];keys=sorted({k for r in s['pages'].values() for k in r['message_keys']});r=self.receipt(p,ident,[])
        r.update(message_keys=keys,content_fingerprints={k:s['messages'][k]['content_fingerprint'] for k in keys},results_total=len(keys),pages_total=len(s['pages']),page_numbers=list(range(1,len(s['pages'])+1)),stable_result_observations=[len(keys)]*2,observed_at='2026-11-30T20:02:00-05:00')
        return close_inventory(p,ident,r)
    def test_nov30_47page_323placeholder_incident_splits_and_preserves_work(self):
        p,ident=self.plan();number=0
        for page in range(1,41):
            count=18 if page<=33 else 17
            rows=[]
            for _ in range(count):
                number+=1;m=self.message(number)
                if number<=323:m.update(body='Unknown user: .',author='Unknown user')
                rows.append(m)
            p=record_page(p,ident,self.receipt(p,ident,rows,page,total=983 if page==1 else 985,pages=47))
        s=shard_status(p,ident)
        self.assertEqual(number,713);self.assertEqual(s['placeholder_count'],323)
        self.assertEqual(s['missing_pages'],list(range(41,48)))
        self.assertEqual(s['action'],'split_date_window');self.assertFalse(s['ready'])
        split=split_window(p,ident);self.assertEqual(len(split['shards'][ident]['children']),2)
        self.assertEqual(split['shards'][ident]['pages'],p['shards'][ident]['pages'])
        self.assertEqual(p['shards'][ident]['children'],[])
        self.assertFalse(status(split,'2026-11-30T20:03:00-05:00')['source_cursors_advanced'])
    def test_normal_complete_requires_closing_requery_and_independent_fresh_delta(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1),self.message(2)]));self.assertFalse(shard_status(p,i)['ready'])
        p=self.close(p,i);self.assertTrue(shard_status(p,i)['ready'])
        self.assertFalse(status(p,'2026-11-30T20:03:00-05:00')['ready_for_existing_coverage_guards'])
        p=final_delta(p,'2026-11-30T20:02:00-05:00');f=p['current_final_id']
        p=record_page(p,f,self.receipt(p,f,[],observed='2026-11-30T20:02:00-05:00'))
        p=self.close(p,f)
        self.assertTrue(status(p,'2026-11-30T20:03:00-05:00')['ready_for_existing_coverage_guards'])
        self.assertFalse(status(p,'2026-11-30T20:08:00-05:00')['ready_for_existing_coverage_guards'])
        self.assertFalse(status(p,'2026-11-30T20:03:00-05:00')['source_coverage_complete'])
    def test_synthetic_103_to105_count_can_settle_only_with_exact_closing_union(self):
        p,i=self.plan()
        p=record_page(p,i,self.receipt(p,i,[self.message(n) for n in range(1,54)],1,103,2))
        p=record_page(p,i,self.receipt(p,i,[self.message(n) for n in range(54,106)],2,105,2))
        self.assertIn('result_or_page_denominator_changed',shard_status(p,i)['reasons'])
        p=self.close(p,i);self.assertTrue(shard_status(p,i)['ready'])
        bad=deepcopy(p['shards'][i]['closing_inventory']);bad['message_keys'].pop()
        with self.assertRaises(ValueError):close_inventory(p,i,bad)
    def test_observed_header_shape_with_99_synthetic_rows_remains_partial(self):
        c=self.config();c['window_start']='2026-11-30T00:00:00-05:00';p=new_plan(c);i=next(iter(p['shards']))
        n=0
        for page,header in enumerate([103,105,105,104,102],1):
            count=20 if page<5 else 19
            p=record_page(p,i,self.receipt(p,i,[self.message(k) for k in range(n+1,n+count+1)],page,header,5));n+=count
        result=shard_status(p,i)
        self.assertEqual(result['unique_results'],99)
        self.assertFalse(result['ready'])
        self.assertIn('unique_result_count_mismatch',result['reasons'])
        self.assertEqual(result['action'],'change_UI_surface_or_verified_conversation_partition')

    def test_duplicate_pages_and_unread_threads_never_complete(self):
        p,i=self.plan();m=self.message(1);m.update(thread_required=True,thread_complete=False)
        for page in [1,2]:p=record_page(p,i,self.receipt(p,i,[m],page,2,2))
        s=shard_status(p,i);self.assertIn('duplicate_results_across_pages',s['reasons']);self.assertEqual(len(s['pending_message_keys']),1)
        with self.assertRaises(ValueError):self.close(p,i)
    def test_empty_placeholder_and_missing_attachment_proof_cannot_attest_semantic_review(self):
        for value in ['', '.', '...', 'Unknown user: .', 'unknown user: …']:
            m=self.message(1);m['body']=value
            self.assertFalse(message_receipt(m,'2026-11-30T20:00:00-05:00')['reviewed'])
        m=self.message(1);m.pop('attachment_fingerprint');self.assertFalse(message_receipt(m,'2026-11-30T20:00:00-05:00')['reviewed'])
    def test_exact_permalink_recovery_preserves_inventory_and_old_placeholder(self):
        p,i=self.plan();m=self.message(1);m['body']='Unknown user: .'
        p=record_page(p,i,self.receipt(p,i,[m]));r=self.receipt(p,i,[]);r['message']=self.message(1)
        p=recover_message(p,i,r);self.assertEqual(len(p['shards'][i]['pages']),1)
        self.assertTrue(p['shards'][i]['messages']['D_TEST/1']['reviewed'])
        self.assertTrue(p['shards'][i]['message_history']['D_TEST/1'][0]['placeholder'])
        p=self.close(p,i);self.assertTrue(shard_status(p,i)['ready'])
    def test_same_progress_retries_stop_even_with_new_observation_clocks(self):
        p,i=self.plan();r=self.receipt(p,i,[self.message(1)],total=2,pages=2)
        p=record_page(p,i,r)
        for _ in range(2):p=record_page(p,i,r)
        self.assertEqual(shard_status(p,i)['action'],'split_date_window')
        with self.assertRaisesRegex(ValueError,'No-progress'):record_page(p,i,r)
    def test_counter_churn_without_new_rows_is_not_progress(self):
        p,i=self.plan();r=self.receipt(p,i,[self.message(1)],total=160,pages=8)
        p=record_page(p,i,r)
        for count in [158,155]:
            r['results_total']=count;p=record_page(p,i,r)
        self.assertEqual(p['shards'][i]['stalls'],2)
        r['results_total']=159
        with self.assertRaisesRegex(ValueError,'No-progress'):record_page(p,i,r)

    def test_date_children_cannot_discard_unresolved_parent_message(self):
        p,ident=self.plan()
        row=self.message(1)
        row.update(thread_required=True,thread_complete=False)
        p=record_page(p,ident,self.receipt(p,ident,[row]))
        p=split_window(p,ident)
        for child in p['shards'][ident]['children']:
            p=record_page(p,child,self.receipt(p,child,[]))
            p=self.close(p,child)
        status=shard_status(p,ident)
        self.assertFalse(status['ready'])
        self.assertEqual(status['pending_message_keys'],['D_TEST/1'])

    def test_split_limits_and_restart_budget_do_not_loop(self):
        c=self.config();c['window_start']='2026-11-30T00:00:00-05:00';p=new_plan(c);i=next(iter(p['shards']))
        with self.assertRaises(ValueError):split_window(p,i)
        p=restart_inventory(p,i);p=restart_inventory(p,i)
        with self.assertRaisesRegex(ValueError,'budget'):restart_inventory(p,i)
    def test_stale_receipt_cannot_replace_current_page(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1)]))
        old=self.receipt(p,i,[],observed='2026-11-30T20:00:00-05:00')
        p=record_page(p,i,old);self.assertEqual(p['shards'][i]['pages']['1']['message_keys'],['D_TEST/1'])
    def test_changed_content_invalidates_prior_completion_and_keeps_history(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1)]));p=self.close(p,i)
        m=self.message(1);m.update(body='Changed substantive question',semantic_reviewed=False)
        p=record_page(p,i,self.receipt(p,i,[m],observed='2026-11-30T20:03:00-05:00'))
        self.assertFalse(shard_status(p,i)['ready']);self.assertEqual(len(p['shards'][i]['message_history']['D_TEST/1']),1)
    def test_identity_generation_and_artifact_proof_are_required(self):
        p,i=self.plan()
        for key,value in [('user_id','U_OTHER'),('generation',99),('source_artifacts',[])]:
            r=self.receipt(p,i,[self.message(1)]);r[key]=value
            with self.assertRaises(ValueError):record_page(p,i,r)
    def test_observed_threepage_row_count_mismatch_needs_surface_or_partition(self):
        c=self.config();c['window_start']='2026-11-25T00:00:00-05:00';c['window_end']='2026-11-26T00:00:00-05:00'
        p=new_plan(c);i=next(iter(p['shards']));n=0
        for page,count,total in [(1,15,54),(2,9,48),(3,4,46)]:
            rows=[self.message(k) for k in range(n+1,n+count+1)];n+=count
            p=record_page(p,i,self.receipt(p,i,rows,page,total,3))
        result=shard_status(p,i)
        self.assertEqual(result['unique_results'],28)
        self.assertEqual(result['expected_results_observed'],[46,48,54])
        self.assertEqual(result['action'],'change_UI_surface_or_verified_conversation_partition')
        self.assertFalse(result['ready'])
    def test_conversation_subset_preserves_parent_gap_and_extends_without_replaying_child(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1)],total=3))
        r=self.receipt(p,i,[]);r.update(inventory_complete=False,partitions=[{'conversation_id':'D_TEST','query':'in:verified-example on:2026-11-30','query_verified':True,'conversation_filter':{'modifier':'in','value':'D_TEST','verified':True}}])
        p=partition_conversations(p,i,r);child=p['shards'][i]['children'][0]
        p=record_page(p,child,self.receipt(p,child,[self.message(1)]));p=self.close(p,child)
        self.assertTrue(shard_status(p,child)['ready']);self.assertFalse(shard_status(p,i)['ready'])
        self.assertTrue(shard_status(p,i)['parent_counter_gap_preserved'])
        before=deepcopy(p['shards'][child]);r['inventory_complete']=True
        p=partition_conversations(p,i,r);self.assertEqual(p['shards'][child],before)
        self.assertFalse(shard_status(p,i)['ready'])
        s=p['shards'][child];keys=['D_TEST/1'];closing=deepcopy(r)
        closing.update(message_keys=keys,content_fingerprints={k:s['messages'][k]['content_fingerprint'] for k in keys},results_total=1,pages_total=1,page_numbers=[1],stable_result_observations=[1,1],observed_at='2026-11-30T20:03:00-05:00')
        p=close_inventory(p,i,closing);self.assertTrue(shard_status(p,i)['ready'])
        self.assertEqual(shard_status(p,i)['historical_counter_observations'],[3])

    def test_unknown_counts_preserve_partial_evidence_without_inventing_zero(self):
        p,i=self.plan();r=self.receipt(p,i,[self.message(1)])
        r.update(results_total=None,pages_total=None)
        p=record_page(p,i,r);result=shard_status(p,i)
        self.assertIn('denominator_unknown',result['reasons'])
        self.assertEqual(result['unique_results'],1)
        self.assertEqual(result['expected_results_observed'],[None])
        self.assertFalse(result['ready'])

    def test_group_filter_drift_cannot_prove_empty_conversation(self):
        missing=self.config();missing['query_base']='in:group-label'
        with self.assertRaisesRegex(ValueError,'verified conversation ID'):new_plan(missing)
        config=self.config();config.update(query_base='in:verified-group',conversation_id='C_GROUP')
        p=new_plan(config);i=next(iter(p['shards']));r=self.receipt(p,i,[])
        for binding in [None,{'modifier':'in','value':'D_FIRST_PERSON','verified':True},
                        {'modifier':'in','value':'C_GROUP','verified':False}]:
            bad=deepcopy(r);bad['conversation_filter']=binding
            with self.assertRaisesRegex(ValueError,'bound conversation'):record_page(p,i,bad)
        p=record_page(p,i,r);p=self.close(p,i)
        self.assertTrue(shard_status(p,i)['ready'])
        closing=deepcopy(p['shards'][i]['closing_inventory']);closing.pop('conversation_filter')
        with self.assertRaisesRegex(ValueError,'bound conversation'):close_inventory(p,i,closing)

    def test_partition_requires_actual_filter_binding_before_child_creation(self):
        p,i=self.plan();r=self.receipt(p,i,[])
        r.update(inventory_complete=False,partitions=[{'conversation_id':'C_GROUP','query':'in:group on:2026-11-30','query_verified':True}])
        before=deepcopy(p)
        with self.assertRaisesRegex(ValueError,'bound conversation'):partition_conversations(p,i,r)
        self.assertEqual(p,before)

    def test_daily_query_uses_observed_working_on_filter_and_DST_is_not_split(self):
        c=self.config();c.update(window_start='2026-11-01T00:00:00-04:00',window_end='2026-11-02T00:00:00-05:00')
        p=new_plan(c);i=next(iter(p['shards']))
        self.assertEqual(p['shards'][i]['query'],'is:dm on:2026-11-01')
        with self.assertRaises(ValueError):split_window(p,i)
    def test_identical_current_body_and_thread_reuse_review_after_inventory_restart(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1)],total=2,pages=2))
        p=restart_inventory(p,i);m=self.message(1);m['semantic_reviewed']=False
        p=record_page(p,i,self.receipt(p,i,[m],total=2,pages=2))
        self.assertTrue(p['shards'][i]['messages']['D_TEST/1']['reused_semantic_review'])
        m['thread_required']=True;m['thread_complete']=False
        p=record_page(p,i,self.receipt(p,i,[m],total=2,pages=2))
        self.assertFalse(p['shards'][i]['messages']['D_TEST/1']['reviewed'])
    def test_cli_checks_artifact_hash_and_revision_and_preserves_plan_on_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);plan=root/'test.slack-plan.json';inp=root/'input.json'
            module=Path(slack_read_plan.__file__).parent
            code='import sys;sys.path.insert(0,'+repr(str(module))+');from slack_read_plan_cli import main;from pathlib import Path;main(Path('+repr(str(root))+'))'
            def run(command,**kwargs):
                args=[sys.executable,'-c',code,command,'--plan',str(plan)]
                for key,value in kwargs.items():args+=['--'+key.replace('_','-'),str(value)]
                return subprocess.run(args,capture_output=True,text=True)
            inp.write_text(json.dumps(self.config()));self.assertEqual(run('init',input=inp).returncode,0)
            state=json.loads(plan.read_text());i=next(iter(state['shards']));r=self.receipt(state,i,[self.message(1)])
            evidence=root/'page.txt';evidence.write_text('Synthetic saved UI evidence')
            r['source_artifacts']=[{'path':str(evidence),'sha256':hashlib.sha256(evidence.read_bytes()).hexdigest()}]
            inp.write_text(json.dumps(r));self.assertEqual(run('page',input=inp,shard=i,expected_revision=0).returncode,0)
            before=plan.read_bytes();evidence.write_text('changed artifact')
            self.assertNotEqual(run('page',input=inp,shard=i,expected_revision=1).returncode,0)
            self.assertEqual(plan.read_bytes(),before)
            self.assertNotEqual(run('restart',shard=i,expected_revision=0).returncode,0)
            self.assertEqual(plan.read_bytes(),before)

    def test_closing_content_versions_and_settled_counts_required(self):
        p,i=self.plan();p=record_page(p,i,self.receipt(p,i,[self.message(1)]));q=self.close(p,i)
        for key,value in [('content_fingerprints',{'D_TEST/1':'different'}),('stable_result_observations',[1,2]),('page_numbers',[])]:
            r=deepcopy(q['shards'][i]['closing_inventory']);r[key]=value
            with self.assertRaises(ValueError):close_inventory(p,i,r)

if __name__=='__main__':unittest.main(verbosity=2)
