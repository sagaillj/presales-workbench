from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import manager_insights_sheet as sheet
from usage_reporting import save

TODAY = datetime(2026, 12, 14, 18, tzinfo=timezone.utc)
SHEET = 'syntheticSpreadsheetId_1234567890'
URL = f'https://docs.google.com/spreadsheets/d/{SHEET}/edit'

class ManagerSheetTest(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.folder=self.root/'workspace/personal'
        self.folder.mkdir(parents=True)
        self.email='sample-manager@hubspot.com'
        self.profile={'mode':'personal','identity':{'email':self.email,'verified':True},
                      'edition':{'email':self.email,'verified':True,'edition':'manager',
                                 'observed_at':TODAY.isoformat(),'source_url':'https://app.slack.com/team/U01234ABC'}}
        save(self.folder.parent/'profile.json',self.profile)

    def configure(self,*,now=TODAY, tab='Manager Test'):
        return sheet.configure(self.root,{'action':'enable','revision':sheet.view(self.root,now=now)['revision'],
                               'url':URL,'tab':tab,'accepted':True},now=now)

    def receipt(self):
        return {'state':'completed','run_id':'synthetic-run','start_at':TODAY.isoformat(),
                'finished_at':(TODAY+timedelta(minutes=2)).isoformat()}

    def add(self, **lanes):
        facts = {key: {'lane': lane, 'seen_at': TODAY.isoformat(),
                       'count': 3 if lane == 'technical' else 1}
                 for key, lane in lanes.items()}
        facts['earlier'] = {'lane': 'technical', 'count': 10,
                            'seen_at': (TODAY-timedelta(minutes=1)).isoformat()}
        save(self.folder/sheet.OBSERVATIONS, {'revision':1,'days':{'2026-12-14':facts}})

    def test_sharing_requires_verified_manager_and_opt_in(self):
        transport=mock.Mock()
        self.assertEqual(sheet.sync(self.root,self.receipt(),now=TODAY,publish=transport),{'state':'off'})
        with self.assertRaises(ValueError):
            sheet.configure(self.root,{'action':'enable','revision':0,'url':URL,
                                       'tab':'Manager Test','accepted':False},now=TODAY)
        self.profile['edition']['edition']='ic'
        save(self.folder.parent/'profile.json',self.profile)
        with self.assertRaises(ValueError):
            self.configure()
        transport.assert_not_called()

    def test_synthetic_daily_counts_and_retry_use_the_same_values(self):
        self.configure()
        self.add(one='technical',another='credit',third='patterns')
        transport=mock.Mock(side_effect=[TimeoutError(),None])
        now=TODAY+timedelta(minutes=3)
        self.assertEqual(sheet.sync(self.root,self.receipt(),now=now,publish=transport)['state'],'needs_attention')
        self.add(one='technical',another='credit',third='patterns',fourth='credit')
        self.assertEqual(sheet.sync(self.root,self.receipt(),now=now,publish=transport)['state'],'saved')
        first,second=[call.args for call in transport.call_args_list]
        self.assertEqual(first[3:5],second[3:5])
        self.assertEqual(first[3],8)
        self.assertEqual(first[4][2:],('Complete',3,1,1))
        self.assertEqual(sheet.view(self.root,now=now)['last']['counts'],[3,1,1])

    def test_pause_revokes_pending_write(self):
        self.configure()
        self.add(one='technical')
        now=TODAY+timedelta(minutes=3)
        def attempt(root,email,config,row,values,current):
            self.assertTrue(current())
            sheet.configure(root,{'action':'pause','revision':1},now=now)
            self.assertFalse(current())
            raise ValueError('Sharing paused')
        sheet.sync(self.root,self.receipt(),now=now,publish=attempt)
        transport=mock.Mock()
        self.assertEqual(sheet.sync(self.root,self.receipt(),now=now,publish=transport),{'state':'off'})
        transport.assert_not_called()

    def test_no_unverified_or_backfilled_runs_are_shared(self):
        self.configure()
        self.add(one='technical')
        transport=mock.Mock()
        now=TODAY+timedelta(minutes=3)
        for run in ({}, {**self.receipt(),'state':'failed'},
                    {**self.receipt(),'finished_at':(TODAY-timedelta(minutes=1)).isoformat()}):
            self.assertEqual(sheet.sync(self.root,run,now=now,publish=transport)['state'],'no_new_signals')
        transport.assert_not_called()

if __name__ == '__main__':
    main()
