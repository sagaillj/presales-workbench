from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from workbench import Store, atomic_json
from daily_recap import dated_history, execution_history, latest, latest_execution, project_evidence
from adoption_reporting import _daily_runs


class DailyRecapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        shutil.copytree(ROOT/'examples',root/'examples')
        shutil.copy(ROOT/'profile.example.json',root/'profile.example.json')
        self.store = Store(root)
        self.finished = datetime.now(timezone.utc) - timedelta(days=1)
        self.started = self.finished - timedelta(minutes=4)
        self.zone = ZoneInfo('America/New_York')

    def proof(self, run_id='daily', kind='calls', ids=('100','101'), **fields):
        record = {'run_id':run_id, 'kind':kind, 'ids':list(ids), 'verified':True, 'actor':'workbench',
                  'state':'verified', 'verified_at':self.finished.isoformat(), **fields}
        raw = json.dumps(record, sort_keys=True).encode()
        name = 'recap-evidence/' + hashlib.sha256(raw).hexdigest() + '.json'
        path = self.store.folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
        return name

    def claim(self, **fields):
        return {'kind':'calls', 'title':'Logged 999 calls', 'detail':'Fictional result',
                'actor':'workbench', 'verified':True, 'count':999, 'receipt':self.proof(), **fields}

    def save_review(self, run_id, *, workflow='daily', status='completed_partial', offset=0, cards=(),
                    logged=None, stage=None, **fields):
        shifted = timedelta(minutes=offset)
        review = {'run_id':run_id,'workflow':workflow,'recap':list(cards),
                  'stage_outcomes':{'slack':{'state':'partial','recovery_category':'body_unavailable'}}, **fields}
        if logged is not None:
            review['calls_logged'] = logged
        if stage is not None:
            review['stage_outcomes']['calls'] = stage
        return self.store.import_packet({'review_execution':{
            'schema_version':1, 'version':'0.15.1', 'review':review,
            'run':{'run_id':run_id,'status':status,
                   'started_at':(self.started+shifted).isoformat().replace('+00:00','Z'),
                   'finished_at':(self.finished+shifted).isoformat().replace('+00:00','Z')},
        }})

    def test_recap_uses_verified_daily_receipts_and_batch_outcomes(self):
        def card(kind, title, verified=True):
            return {'kind':kind,'title':title,'detail':'Fictional result','actor':'workbench',
                    'verified':verified,'ids':['100','101'],'receipt':self.proof('daily',kind)}

        folder = self.store.folder
        self.assertIsNone(latest_execution(folder,self.zone.key))
        self.save_review('daily',logged=['100','101'],stage={'state':'completed','verified':True},
                         cards=[card('calls','Logged calls'),
                                       card('feedback','Submitted roadblock'),
                                       card('deal','Unverified edit',False)])
        self.save_review('manual',workflow='manual',offset=1,cards=[card('tasks','Manual review')])
        self.save_review('running',status='running',offset=2,cards=[card('tasks','Still running')])
        self.save_review('failed',status='failed',offset=3,cards=[card('tasks','Failed review')])
        progress = {}
        batch = {}
        for ident, status, result in [
            ('Verified task','complete',True), ('User checkbox','complete',False),
            ('Queued task','queued',False), ('Blocked task','blocked',False),
        ]:
            progress[ident] = {'done':True}
            if result:
                progress[ident]['provenance'] = 'verified_delegation'
            batch[ident] = {'task_id':ident,'title':ident,'status':status,'run':'test-dfy',
                            'finished_at':self.finished.isoformat()}
        atomic_json(folder/'progress.json',{'tasks':progress})
        atomic_json(folder/'do-for-me-batch.json',{'items':batch})
        recap = latest_execution(folder,self.zone.key)
        self.assertEqual(recap['date'],self.started.astimezone(self.zone).date().isoformat())
        self.assertTrue(recap['partial'])
        self.assertEqual([item['kind'] for item in recap['cards']],['calls','feedback','dfy'])
        self.assertEqual(recap['cards'][-1]['detail'],'Verified task')

    def test_channel_lookup_limit_stays_in_source_notes(self):
        from daily_recap import report_for
        review = {'run_id': 'test-run', 'stage_outcomes': {
            'slack': {'state': 'blocked', 'error_code': 'channel_not_found',
                      'reason': 'Current lookup could not resolve the saved channel.'}}}
        report = report_for(self.started.date(), review, 'completed_partial', self.finished, [])
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['attention'], [])
        self.assertEqual(len(report['coverage_limits']), 1)

    def test_confirmed_unsaved_call_flags_required_work(self):
        from daily_recap import report_for
        stage = {'state': 'partial', 'required_work_unfinished': True,
                 'evidence': ['held-call-receipt.json'], 'reason': 'Confirmed held call not logged.'}
        review = {'run_id': 'test-required-work', 'stage_outcomes': {'calls': stage}}
        args = (self.started.date(), review, 'completed_partial', self.finished, [])
        self.assertTrue(report_for(*args)['required_work_pending'])
        stage.pop('evidence')
        self.assertFalse(report_for(*args)['required_work_pending'])

    def test_unbound_daily_receipt_counts_once_without_counting_manual_or_poll(self):
        self.save_review('actual-daily')
        self.save_review('actual-daily')
        self.save_review('manual',workflow='manual')
        self.save_review('poll',status='running')
        runs = _daily_runs(self.store.folder,datetime.now(timezone.utc))
        self.assertEqual(set(runs),{'actual-daily'})
        self.assertEqual(runs['actual-daily']['state'],'partial')

    def test_dated_review_uses_only_matching_supplement_and_verified_fallback(self):
        folder=self.store.folder
        date=self.started.date().isoformat()
        review=folder/f'{date}.json'
        supplemental=folder/f'{date}.recap.json'
        atomic_json(review,{'status':'completed','coverage_state':'partial','run_id':'daily-fixture',
                            'started_at':self.started.isoformat(), 'finished_at':self.finished.isoformat(),
                            'calls_logged':['100','101','101'],
                            'stage_outcomes':{'calls':{'state':'completed','verified':True,
                                                       'receipt':self.proof('daily-fixture')}}})
        card={'kind':'feedback','title':'Submitted product feedback','detail':'Fictional result',
              'actor':'workbench','verified':True,'ids':['one'],'receipt':self.proof('daily-fixture','feedback',['one'])}
        atomic_json(supplemental,{'date':date,'run_id':'different-run','recap':[card]})
        self.assertEqual(latest(folder)['cards'][0]['title'],'Logged 2 calls')
        atomic_json(supplemental,{'date':date,'run_id':'daily-fixture','recap':[card]})
        self.assertEqual(latest(folder)['cards'][0]['title'],card['title'])
        self.assertTrue(latest(folder)['partial'])

    def test_direct_retry_only_for_current_review_with_unfinished_reads(self):
        self.save_review('older',status='failed')
        self.save_review('newer',status='failed',offset=1)
        health=dict(state='partial',run='newer',actions=[],lanes=[dict(lane='slack',retryable=True,tickets=['r1'])])
        with patch('review_audit.health',return_value=health):
            newest,older=execution_history(self.store.folder,self.zone.key)
            self.assertTrue(newest['can_retry_reads'])
            self.assertNotIn('can_retry_reads',older)
            health['lanes'][0]['retryable']=False
            self.assertNotIn('can_retry_reads',execution_history(self.store.folder,self.zone.key)[0])

    def test_history_groups_repairs_and_keeps_failure_visible(self):
        card={'kind':'calls','title':'Logged two calls','detail':'Fictional readback',
              'actor':'workbench','verified':True,'receipt':self.proof(),'count':2,'label':'Calls logged'}
        self.save_review('daily',offset=0,cards=[card],logged=['100','101'],stage={'state':'completed','verified':True})
        self.save_review('daily',status='completed',offset=1)
        self.save_review('failed',status='failed',offset=2)
        runs=execution_history(self.store.folder,self.zone.key)
        self.assertEqual([run['run_id'] for run in runs],['failed','daily'])
        self.assertEqual(runs[0]['status'],'attention')
        self.assertNotIn('repair_prompt',runs[0])
        self.assertNotIn('can_retry_reads',runs[0])
        self.assertEqual(runs[1]['estimated_minutes'],20)
        self.assertEqual(runs[1]['cards'][0]['count'],2)

    def test_marker_only_failure_displays_user_actions_and_repair_logs(self):
        day=self.started.astimezone(self.zone).date().isoformat()
        marker={'status':'blocked','run_id':'daily-blocked','finished_at':self.finished.isoformat(),
                'stage_outcomes':{'calls':{'state':'blocked','reason':'Missing attachment'}},
                'pending_work':[{'action':'Attach the approved summary','requires_user':True},
                                {'reason':'Agent-only follow-up'}],
                'repair_attempts':[{'completed_at':self.finished.isoformat(),
                                    'stage_outcomes':{'calls':{'state':'failed','reason':'Readback unavailable'}}}]}
        atomic_json(self.store.folder/(day+'.run.json'),marker)
        run,=dated_history(self.store.folder)
        self.assertEqual(run['manual'],['Attach the approved summary'])
        self.assertEqual(run['logs'][1]['detail'],'Readback unavailable')
        self.assertEqual(run['attention'][0]['detail'],'Missing attachment')

    def test_matching_supplement_counts_only_verified_unique_actions_and_source_limits(self):
        day=self.started.astimezone(self.zone).date().isoformat()
        review={'run_id':'recap-fixture','status':'completed','coverage_state':'partial',
                'started_at':self.started.isoformat(),'finished_at':self.finished.isoformat(),'retained_residuals':[
                    {'kind':'documented_coverage_limitation','reason':'The private calendar cannot verify the prep hold.'},
                    {'kind':'external_outcome','reason':'Customer acceptance is still pending.'}]}
        folder=self.store.folder
        atomic_json(folder/(day+'.json'),review)
        packet={'run_id':'different-run','date':day,'tasks_added':{'verified':True,'receipt':self.proof('recap-fixture','tasks_added',['one','two']),'items':[
            {'id':'one','title':'First task'},{'id':'one','title':'Duplicate'},{'id':'two','title':'Second task'}]}}
        atomic_json(folder/(day+'.recap.json'),packet)
        run,=dated_history(folder)
        self.assertIsNone(run['tasks_added'])
        packet['run_id']='recap-fixture'
        atomic_json(folder/(day+'.recap.json'),packet)
        run,=dated_history(folder)
        self.assertEqual(run['tasks_added'],2)
        self.assertEqual(run['new_task_titles'],['First task','Second task'])
        self.assertEqual(run['coverage_limits'],['The private calendar cannot verify the prep hold.'])


    def test_unsupported_claim_is_history_only(self):
        self.save_review('daily', cards=[self.claim(receipt='missing-file.json', count=3)],
                         stage={'state':'failed','verified':False})
        run, = execution_history(self.store.folder, self.zone.key)
        self.assertFalse(run['cards'])
        self.assertIsNone(run['estimated_minutes'])
        self.assertEqual(run['historical'][0]['title'], 'Logged 999 calls')
        self.assertEqual(run['status'], 'partial')

    def test_proof_must_match_saved_bytes_run_stage_actor_ids_and_clocks(self):
        receipt = self.proof()
        directory = self.store.folder
        invalid = [
            'missing-file.json', '../' + receipt, 'recap-evidence/' + '0'*64 + '.json',
            self.proof('unrelated-run'), self.proof(kind='email'), self.proof(ids=['404']),
            self.proof(actor='user'), self.proof(verified=False), self.proof(state='failed'),
            self.proof(ids=['00100']), self.proof(verified_at=self.finished.replace(tzinfo=None).isoformat()),
            self.proof(verified_at=(self.started-timedelta(seconds=1)).isoformat()),
            self.proof(verified_at=(self.finished+timedelta(seconds=1)).isoformat())]
        for reference in invalid:
            with self.subTest(reference=reference):
                review = {'run_id':'daily','calls_logged':['100','101'],'recap':[self.claim(receipt=reference)],
                          'stage_outcomes':{'calls':{'state':'completed','verified':True}}}
                cards, _, _ = project_evidence(directory,review,'completed',self.started,self.finished,set())
                self.assertEqual(cards,[])
        self.save_review('daily', cards=[self.claim()], logged=['100','101'],
                         stage={'state':'completed','verified':True})
        self.assertEqual(latest_execution(directory,self.zone.key)['estimated_minutes'],20)
        (directory/receipt).write_bytes(b'{}')
        run, = execution_history(directory,self.zone.key)
        self.assertFalse(run['cards'])
        self.assertIsNone(run['estimated_minutes'])

    def test_partial_success_uses_only_unique_supported_calls_across_cards_and_runs(self):
        self.save_review('daily', cards=[self.claim(), self.claim(), self.claim(receipt=self.proof(ids=['101','102']))],
                         logged=['100','100','101','103'],stage={'state':'partial','verified':True})
        self.save_review('retry', offset=1, cards=[self.claim(receipt=self.proof('retry',ids=['101','102']))],
                         logged=['101','102'], stage={'state':'completed','verified':True})
        new, old = execution_history(self.store.folder,self.zone.key)
        self.assertEqual(old['status'],'partial')
        self.assertEqual([row['title'] for row in old['cards']],['Logged 2 calls'])
        self.assertEqual(old['estimated_minutes'],20)
        self.assertEqual(new['cards'][0]['count'],1)
        self.assertEqual(new['estimated_minutes'],10)
        self.assertNotIn('999', str(old['cards']))

    def test_failed_or_unverified_retry_does_not_resurrect_old_success(self):
        for index, (outcome, stage) in enumerate([
            ('failed',None), ('completed_partial',{'state':'failed','verified':True}),
            ('completed_partial',{'state':'completed','verified':False}),
            ('completed_partial',{'state':'partial','verified':False}),
        ]):
            ident='daily-'+str(index)
            self.save_review(ident,cards=[self.claim(receipt=self.proof(ident))],
                             logged=['100','101'],stage={'state':'completed','verified':True})
            self.save_review(ident,offset=1,status=outcome,stage=stage)
        runs = execution_history(self.store.folder,self.zone.key)
        self.assertEqual(len(runs),4)
        self.assertTrue(all(not run['cards'] and run['estimated_minutes'] is None for run in runs))

    def test_contradictory_repair_with_newer_failure_blocks_earlier_readback(self):
        verified_at=(self.finished-timedelta(minutes=1)).isoformat()
        repair={'attempt_id':'repair-1', 'owning_run_id':'daily', 'started_at':verified_at,
                'completed_at':self.finished.isoformat(),
                'stage_outcomes':{'calls':{'state':'failed','verified':False}}}
        self.save_review('daily', cards=[self.claim(receipt=self.proof(verified_at=verified_at))],
                         logged=['100','101'], stage={'state':'completed','verified':True},
                         repair_attempts=[repair])
        run, = execution_history(self.store.folder,self.zone.key)
        self.assertEqual(run['cards'],[])
        self.assertIsNone(run['estimated_minutes'])
        self.assertEqual(run['logs'][-1]['state'],'failed')

    def test_dated_failure_marker_supersedes_previous_success(self):
        day=self.started.date().isoformat()
        base={'run_id':'daily','started_at':self.started.isoformat(),'finished_at':self.finished.isoformat(),
              'status':'completed','stage_outcomes':{'calls':{'state':'completed','verified':True}},
              'calls_logged':['100','101'],'recap':[self.claim()]}
        atomic_json(self.store.folder/(day+'.json'),base)
        self.assertEqual(latest(self.store.folder)['estimated_minutes'],20)
        atomic_json(self.store.folder/(day+'.run.json'),{**base,'status':'failed',
                    'finished_at':(self.finished+timedelta(seconds=1)).isoformat()})
        run, = dated_history(self.store.folder)
        self.assertEqual(run['status'],'attention')
        self.assertFalse(run['cards'])
        self.assertIsNone(run['estimated_minutes'])

    def test_combined_manager_and_personal_history_share_call_deduplication(self):
        self.save_review('daily', cards=[self.claim()], logged=['100','101'],
                         stage={'state':'completed','verified':True})
        folder=self.store.folder / 'manager'
        owner='manager@example.test'
        day=self.started.date().isoformat()
        reference=self.proof('manager',ids=['101','102'],owner_email=owner)
        (folder / 'recap-evidence').mkdir(parents=True)
        shutil.copyfile(self.store.folder / reference, folder / reference)
        finish=(self.finished+timedelta(seconds=2)).isoformat()
        base={'run_id':'manager','started_at':self.started.isoformat(),'finished_at':finish,
              'owner_email':owner,'status':'completed','stage_outcomes':{'calls':{'state':'completed','verified':True}},
              'calls_logged':['101','102'],'recap':[self.claim(receipt=reference)]}
        atomic_json(folder/(day+'.json'),base)
        atomic_json(folder/(day+'.run.json'),{key:base[key] for key in
                    ['run_id','owner_email','status','finished_at']})
        def combined(email):
            return execution_history(self.store.folder,self.zone.key,manager_folder=folder,owner=email)
        self.assertEqual(len(combined('other@example.test')),1)
        latest_run, first=combined(owner)
        self.assertEqual(first['estimated_minutes'],20)
        self.assertEqual(latest_run['estimated_minutes'],10)
        atomic_json(folder/(day+'.run.json'),{**base,'status':'failed'})
        failed, first=combined(owner)
        self.assertFalse(failed['cards'])
        self.assertEqual(failed['status'],'attention')

    def test_non_call_evidence_cannot_be_repurposed_for_other_work(self):
        valid=self.proof(kind='feedback',ids=['fb-10'])
        self.save_review('daily',cards=[self.claim(kind='feedback',ids=['fb-10'],receipt=valid,title='Feedback'),
                                        self.claim(kind='feedback',ids=['fb-20'],receipt=valid),
                                        self.claim(kind='deal',ids=['fb-10'],receipt=valid)],
                         tasks_added={'verified':True,'receipt':valid,'items':[{'id':'fb-10','title':'Follow up'}]})
        run, = execution_history(self.store.folder,self.zone.key)
        self.assertEqual([row['kind'] for row in run['cards']],['feedback'])
        self.assertEqual(run['cards'][0]['count'],1)
        self.assertIsNone(run['tasks_added'])


if __name__ == '__main__':
    unittest.main()
