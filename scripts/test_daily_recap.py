from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from workbench import Store, atomic_json
from daily_recap import dated_history, execution_history, latest, latest_execution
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

    def save_review(self, run_id, *, workflow='daily', status='completed_partial', offset=0, cards=()):
        shifted = timedelta(minutes=offset)
        return self.store.import_packet({'review_execution':{
            'schema_version':1, 'version':'0.15.1',
            'review':{'run_id':run_id,'workflow':workflow,'recap':list(cards),
                      'stage_outcomes':{'slack':{'state':'partial','recovery_category':'body_unavailable'}}},
            'run':{'run_id':run_id,'status':status,
                   'started_at':(self.started+shifted).isoformat().replace('+00:00','Z'),
                   'finished_at':(self.finished+shifted).isoformat().replace('+00:00','Z')},
        }})

    def test_recap_uses_verified_daily_receipts_and_batch_outcomes(self):
        def card(kind, title, verified=True):
            return {'kind':kind,'title':title,'detail':'Fictional result','actor':'workbench',
                    'verified':verified,'receipt':'fixture/native-readback.json'}

        folder = self.store.folder
        self.assertIsNone(latest_execution(folder,self.zone.key))
        self.save_review('daily',cards=[card('calls','Logged calls'),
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
        date='2026-12-10'
        review=folder/f'{date}.json'
        supplemental=folder/f'{date}.recap.json'
        atomic_json(review,{'status':'completed','coverage_state':'partial','run_id':'daily-fixture',
                            'finished_at':'2026-12-10T23:00:00Z','calls_logged':['100','101','101'],
                            'stage_outcomes':{'calls':{'state':'completed','verified':True}}})
        card={'kind':'feedback','title':'Submitted product feedback','detail':'Fictional result',
              'actor':'workbench','verified':True,'receipt':'fixture/readback.json'}
        atomic_json(supplemental,{'date':date,'run_id':'different-run','recap':[card]})
        self.assertEqual(latest(folder)['cards'][0]['title'],'Logged 2 calls')
        atomic_json(supplemental,{'date':date,'run_id':'daily-fixture','recap':[card]})
        self.assertEqual(latest(folder)['cards'][0]['title'],card['title'])
        self.assertTrue(latest(folder)['partial'])

    def test_history_groups_repairs_and_keeps_failure_visible(self):
        card={'kind':'calls','title':'Logged two calls','detail':'Fictional readback',
              'actor':'workbench','verified':True,'receipt':'fixture/native.json','count':2,'label':'Calls logged'}
        self.save_review('daily',offset=0,cards=[card])
        self.save_review('daily',status='completed',offset=1)
        self.save_review('failed',status='failed',offset=2)
        runs=execution_history(self.store.folder,self.zone.key)
        self.assertEqual([run['run_id'] for run in runs],['failed','daily'])
        self.assertEqual(runs[0]['status'],'attention')
        self.assertIn('including the reason and whether user action is required',runs[0]['repair_prompt'])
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
                'finished_at':self.finished.isoformat(),'retained_residuals':[
                    {'kind':'documented_coverage_limitation','reason':'The private calendar cannot verify the prep hold.'},
                    {'kind':'external_outcome','reason':'Customer acceptance is still pending.'}]}
        folder=self.store.folder
        atomic_json(folder/(day+'.json'),review)
        packet={'run_id':'different-run','date':day,'tasks_added':{'verified':True,'receipt':'local-proof.json','items':[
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


if __name__ == '__main__':
    unittest.main()
