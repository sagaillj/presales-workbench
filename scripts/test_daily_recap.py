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
from daily_recap import latest_execution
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


if __name__ == '__main__':
    unittest.main()
