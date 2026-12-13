"""Synthetic concurrency, authority, cooldown and retry boundaries. No source access."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from adaptive_reads import Capacity, Deferred, bounded, pressure
import deal_assignment_fast as intake
import hourly_review as hourly
import manager_team_review as team
from usage_reporting import save

OWNER = 'operator@example.test'
WHEN = datetime(2026,12,14,15,tzinfo=timezone.utc)


class AdaptiveReadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root/'workspace/personal'
        self.now = WHEN.timestamp()
        self.health = self.budget()

    def budget(self, owner=OWNER, portal='31', **extra):
        return Capacity(self.folder,owner,portal=portal,clock=lambda:self.now,**extra)

    def test_retry_floor_is_account_scoped_and_contains_no_source_data(self):
        raw = Mock()
        raw.call.return_value = {'isError':True,'status':429,'headers':{'Retry-After':'420'},
                                 'text':'sensitive message text'}
        request = {'tool':'hubspot.search_crm_objects','arguments':{'query':'customer name'}}
        reader = self.health.bound(raw,monotonic()+10,lambda:True)
        with self.assertRaises(Deferred):
            reader.call('mcpServer/tool/call',request,timeout=6)
        with self.assertRaises(Deferred):
            reader.call('mcpServer/tool/call',request,timeout=6)
        raw.call.assert_called_once()
        self.assertEqual(self.budget().cooldown('hubspot'),420)
        self.assertEqual(self.budget().width('slack'),3)
        self.assertEqual(self.budget('other@example.test').width('hubspot'),3)
        self.assertEqual(self.budget(portal=77).width('hubspot'),3)
        values = list((self.folder/'adaptive-reads').glob('*.json'))
        self.assertEqual(len(values),1)
        self.assertEqual(set(json.loads(values[0].read_text())),{'width','at','until','failures','ok'})
        self.now += 419
        self.assertEqual(self.budget().width('hubspot'),0)
        self.now += 1
        self.assertEqual(self.budget().width('hubspot'),1)

    def test_admission_recovers_gradually_and_does_not_require_persistent_writes(self):
        self.health.observe('hubspot','fast')
        self.assertFalse(self.folder.exists())
        self.health.observe('hubspot','slow')
        self.assertEqual(self.health.width('hubspot'),2)
        self.health.observe('hubspot','slow')
        self.assertEqual(self.health.width('hubspot'),1)
        for _ in range(4):
            self.health.observe('hubspot','fast',began=self.now-1)
        self.assertEqual(self.health.width('hubspot'),1,'Ignore concurrent pre-pressure successes')
        for width in (1,1,1,2,2,2,2,3):
            self.health.observe('hubspot','fast')
            self.assertEqual(self.budget().width('hubspot'),width)
        self.health.observe('hubspot','timeout')
        self.assertEqual(self.health.width('hubspot'),0)
        self.now += 2000
        self.assertEqual(self.budget().width('hubspot'),3)

    def test_no_pressure_from_source_text_and_no_diagnostic_writes_in_preview(self):
        self.assertIsNone(pressure({'structuredContent':{'status':429,'retry_after':120},
                                    'content':[{'text':'HTTP 429 Retry-After: 10'}]}, self.now))
        until = format_datetime(WHEN+timedelta(minutes=6))
        self.assertEqual(pressure({'isError':True,'structuredContent':{
            'statusCode':503,'headers':{'retry-after':until}}},self.now),360)
        self.assertEqual(pressure({'status':429,'retry_after':'NaN'},self.now),0)
        self.budget(preview=True).observe('hubspot','timeout')
        self.assertFalse(self.folder.exists())

    def test_unverified_authority_and_expired_reads_never_launch(self):
        tool = Mock()
        for deadline,allowed in ((monotonic()-1,True),(monotonic()+10,False)):
            reader = self.health.bound(tool,deadline,lambda:allowed)
            with self.assertRaises(Deferred):
                reader.tool('t','gmail.get_profile',{})
        tool.tool.assert_not_called()
        changed = [True]
        def revoke(*args):
            changed[0] = False
            return {'structuredContent':{'email':OWNER}}
        tool.tool.side_effect = revoke
        reader = self.health.bound(tool,monotonic()+10,lambda:changed[0])
        with self.assertRaises(Deferred):
            reader.tool('t','gmail.get_profile',{})
        self.assertFalse(self.folder.exists())

    def test_queue_stops_at_pressure_and_preserves_unstarted_jobs(self):
        calls = []
        barrier = threading.Barrier(3,timeout=2)
        def run(n):
            calls.append(n)
            barrier.wait()
            self.health.observe('hubspot','throttled',90)
            return n
        tasks = list(bounded(range(17),run,lambda:self.health.width('hubspot'),3,monotonic()+5))
        self.assertEqual(sorted(calls),[0,1,2])
        self.assertEqual(sorted(task.result() for _,task in tasks if task),[0,1,2])
        self.assertEqual([n for n,task in tasks if task is None],list(range(3,17)))
        expired = list(bounded(range(5),run,lambda:3,3,monotonic()-1))
        self.assertEqual(expired,[(i,None) for i in range(5)])

    def test_manager_pressure_cannot_be_reported_as_verified_zero(self):
        members = [{'id':str(n),'name':str(n),'work_email':str(n)+'@example.test'} for n in range(4)]
        scope = {'email':OWNER, 'members':members}
        cfg = {'portal_id':31}
        groups = [[row['id']] for row in members]
        opened = []
        @contextmanager
        def connection(root):
            opened.append(1)
            raw = Mock()
            raw.call.return_value = {'isError':True,'code':429,'retry_after':600}
            yield raw,'test'
        for _ in range(2):
            result = team.collect(self.root,scope,groups,cfg,connect=connection)
            self.assertEqual(set(result),{row['id'] for row in members})
            self.assertTrue(all(row['state']=='partial' and 'pipeline' not in row for row in result.values()))
        self.assertIn(len(opened),(1,2,3))

    def test_cooling_calendar_does_not_suppress_gmail(self):
        raw = Mock()
        raw.tool.return_value={'structuredContent':{'email':OWNER}}
        raw.call.return_value={'structuredContent':{'message_ids':[]}}
        @contextmanager
        def runner(*_):
            yield raw
        worker = hourly.HourlyReview(self.root,self.folder,OWNER,runner=runner,now=lambda:WHEN,
                       preference_source=lambda:{'enabled':True,'timezone':'UTC','times':['15:00']},
                       authorized_sources=lambda:{'gmail','calendar'})
        Capacity(self.folder,OWNER).observe('google_calendar','throttled',600)
        with patch.object(hourly,'cli_binary',return_value='offline'):
            row = worker.tick()
        self.assertEqual(row['state'],'partial')
        self.assertEqual(row['sources']['gmail'],'no_new_matches')
        self.assertFalse(row['concurrent_calendar'])
        self.assertGreaterEqual(row['elapsed_seconds'],0)
        raw.turn.assert_not_called()

    def test_staged_page_survives_throttle_without_model_or_retry_storm(self):
        raw = Mock()
        raw.tool.return_value={'structuredContent':{'email':OWNER}}
        raw.call.side_effect=[{'structuredContent':{'message_ids':['item'],'next_page_token':'cursor'}},
                              {'isError':True,'status':429,'retry_after':400}]
        @contextmanager
        def runner(*_):
            yield raw
        worker = hourly.HourlyReview(self.root,self.folder,OWNER,runner=runner,now=lambda:WHEN,
                       preference_source=lambda:{'enabled':True,'timezone':'UTC','times':['15:00']},
                       authorized_sources=lambda:{'gmail'})
        with patch.object(hourly,'cli_binary',return_value='offline'):
            row = worker.tick()
        self.assertEqual(row['state'],'partial')
        self.assertEqual(row['pending'],1)
        self.assertFalse(hourly.retryable(row,WHEN+timedelta(minutes=3)))
        self.assertTrue(hourly.retryable(row,WHEN+timedelta(minutes=8)))
        raw.turn.assert_not_called()
        self.assertEqual(raw.call.call_count,2)

    def test_intake_respects_model_cooldown_and_durable_queue(self):
        settings = {'portal':31,'email':OWNER,'owner':'201','owner_property':'se','status_property':'status'}
        previous = intake.reconcile({}, {}, settings,WHEN-timedelta(hours=1))
        save(self.folder/intake.LEDGER,previous)
        Capacity(self.folder,OWNER,portal=31).observe('assignment','timeout')
        work=Mock()
        @contextmanager
        def client(*_):
            yield Mock()
        prefs = lambda:{'enabled':True,'timezone':'UTC','times':['15:00']}
        watcher = intake.Watcher(self.root,self.folder,prefs,client=client,work=work,clock=lambda:WHEN)
        with patch.object(intake,'policy',return_value=settings), patch.object(intake,'cli_binary',return_value='offline'), \
             patch.object(intake,'active_daily',return_value=None), patch.object(intake,'roster',return_value={
                 '517':{'dealname':'Fictional','status':'Tracking'}}):
            data=watcher.tick()
        work.assert_not_called()
        self.assertEqual(data['items']['517']['state'],'pending')
        self.assertNotIn('attempt_at',data['items']['517'])
        attempt=json.loads((self.folder/intake.ATTEMPT).read_text())
        self.assertEqual(attempt['state'],'partial')
        self.assertEqual(attempt['initial_workers'],0)
        self.assertGreaterEqual(attempt['elapsed_seconds'],0)

    def test_prompt_prefix_preserves_policy_and_compact_attempt(self):
        first,second=[hourly.prompt(run,WHEN,WHEN,{}, {},run+'.json',contract={'attempt':run})
                      for run in ('attempt-a','attempt-b')]
        self.assertEqual(first.split('attempt-a')[0],second.split('attempt-b')[0])
        self.assertIn('preserve Slack unread state',first.split('attempt-a')[0])
        self.assertIn('No sends',first.split('attempt-a')[0])
        self.assertIn('exact_review',first.split('attempt-a')[0])


if __name__ == '__main__':
    unittest.main()
