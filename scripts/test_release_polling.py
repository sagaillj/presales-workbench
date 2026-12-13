"""Offline integration gates for both editions, concurrency and update checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
from threading import Barrier
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import workbench
import delegation_queue as queue
import dfy_runner
import orientation
import hourly_calendar_cards
import review_budget
import workbench_updates as updates
from usage_reporting import save


class ReleasePolling(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / 'workspace/personal'
        self.folder.mkdir(parents=True)
        self.at = datetime.now(timezone.utc)
        self.stamp = self.at.isoformat()

    def test_saved_preferences_are_not_grants(self):
        address = 'review@example.test'
        zone = 'America/New_York'
        rule = 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;BYHOUR=17;BYMINUTE=30'
        job = {'kind':'daily','native_id':'daily-test','provider':'codex','rrule':rule,
               'readback':{'native_id':'daily-test','rrule':rule,'timezone':zone,'status':'ACTIVE',
                           'checked_at':self.stamp,'reference':'verified job'}}
        receipt = {'schema_version':1, 'authorization_reference':'Approve local checks and daily review',
                   'authorized_at':self.stamp,'timezone':zone,'jobs':[job], 'timezone_evidence':{
                       'observed_at':self.stamp, 'quote':zone,
                       'source_url':'https://calendar.google.com/calendar/u/0/r/settings'}}
        for role in ['ic','manager']:
            profile = {'identity':{'verified':True,'email':address}, 'edition':{
                'email':address,'verified':True,'edition':role,'observed_at':self.stamp,
                'source_url':'https://app.slack.com/team/U0123456789'}}
            proposed = orientation.propose_cadence(profile, {'light_enabled':True, 'timezone':zone,
                'recurring_requested':True,'local_polling':True}, self.stamp)
            self.assertFalse(orientation.local_polling(proposed)['enabled'])
            with self.assertRaises(ValueError):
                orientation.record_schedule(proposed, receipt, self.stamp)
            current = orientation.record_schedule(proposed, dict(receipt,local_polling=True), self.stamp)
            self.assertTrue(orientation.local_polling(current)['enabled'])
            self.assertEqual(orientation.local_polling(current)['times'][7], '16:00')
            current['schedules']['previous_jobs'] = [{'native_id':'existing','kind':'light'}]
            self.assertFalse(orientation.local_polling(current)['enabled'])
            current['schedules']['previous_jobs'] = []
            current['schedules']['authorization']['owner'] = 'other@example.test'
            self.assertFalse(orientation.local_polling(current)['enabled'])
            current['schedules']['authorization']['owner'] = address
            orientation.propose_cadence(current, {'light_enabled':False}, self.stamp)
            self.assertFalse(orientation.local_polling(current)['enabled'])

    def test_release_hint_quiet_checks_and_backoff(self):
        (self.root/'VERSION').write_text('0.17.2')
        save(self.root/'BUNDLE-MANIFEST.json', {})
        base = 'https://github.com/'+updates.feedback.REPOSITORY+'/releases/'
        files = ['presales-workbench-starter-latest.zip','presales-workbench-starter-latest.sha256']
        fetch = Mock(return_value={'tag_name':'v0.17.4','html_url':base+'tag/v0.17.4',
            'assets':[{'name':f,'browser_download_url':base+'download/v0.17.4/'+f} for f in files]})
        probe = Mock(side_effect=[('0.17.2','a'),(None,'a'),('0.17.4','b'),(None,'b'),OSError()])
        def poll(minutes):
            return updates.poll_release(self.root,self.folder,probe=probe,fetch=fetch,
                                        now=self.at+timedelta(minutes=minutes))
        self.assertEqual(poll(0),'checked')
        self.assertEqual(poll(4),'cached')
        self.assertEqual(poll(5),'checked')
        self.assertEqual(probe.call_args.args,('a',))
        fetch.assert_not_called()
        self.assertEqual(poll(10),'checked')
        self.assertEqual(poll(15),'checked')
        fetch.assert_called_once()
        self.assertNotIn('approval',json.loads((self.folder/updates.FILE).read_text()))
        self.assertEqual(poll(20),'retry')
        self.assertEqual(poll(26),'cached')
        save(self.folder/updates.FILE, {'daily_enabled':False})
        self.assertEqual(poll(62),'disabled')
        save(self.folder/updates.FILE, {'daily_enabled':True})
        (self.root/'.git').mkdir()
        self.assertEqual(poll(62),'disabled')

    def test_calendar_cannot_report_quiet_on_conflicting_accounts(self):
        owner = 'review@example.test'
        response = {'structuredContent':{'email':owner},
                    'content':[{'type':'text','text':json.dumps({'email':'other@example.test'})}]}
        self.assertFalse(dfy_runner.profile_matches(response,owner))
        self.assertFalse(dfy_runner.profile_matches({'structuredContent':{}},''))
        client = Mock()
        client.tool.return_value = response
        with patch.object(hourly_calendar_cards,'nearby_occurrence_ids',return_value=['pending']):
            with self.assertRaisesRegex(ValueError,'Calendar account'):
                hourly_calendar_cards.refresh_occurrences(self.folder,client,'fixture',owner,self.at,dict)
        client.call.assert_not_called()

    def test_expired_turn_ignores_queue_flood(self):
        client = dfy_runner.AppServer('unused',self.root)
        client.inbox.put({'method':'heartbeat'})
        with self.assertRaises(TimeoutError):
            client._next(0)

    def test_failed_read_requires_exact_retry(self):
        for repair in [True,False]:
            def trace(action, at, **kwargs):
                return review_budget.receipt(self.folder,action,str(repair),now=at,**kwargs)
            info = dict(lane='calendar',kind='page',route='connector')
            trace('start',1)
            ticket = trace('open',2,**info)['ticket']
            trace('finish',3,ticket=ticket,state='failed',reason='transient')
            other = trace('open',4,**info,retry_of=ticket if repair else None)['ticket']
            trace('finish',5,ticket=other,state='completed')
            if repair:
                with self.assertRaises(ValueError):
                    trace('open',6,**info,retry_of=ticket)
            self.assertEqual(review_budget.unresolved(self.folder,str(repair)),not repair)
            self.assertEqual(trace('close',7,state='completed')['state'], 'completed' if repair else 'partial')

    def test_two_stores_merge_concurrent_imports(self):
        shutil.copytree(ROOT/'examples',self.root/'examples')
        shutil.copy(ROOT/'profile.example.json',self.root)
        stores = [workbench.Store(self.root,'personal') for _ in range(2)]
        barrier = Barrier(2)
        def ingest(n):
            barrier.wait(timeout=3)
            stores[n].import_packet({'tasks':[{'id':'task-'+str(n),'title':'Review'}]})
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(ingest,range(2)))
        saved = json.loads(stores[0].state_path.read_text())
        self.assertTrue({'task-0','task-1'} <= {row['id'] for row in saved['tasks']})

    def test_concurrent_reservations_never_steal_active_work(self):
        row = dict(task_id='x',prompt='Review',queued_at=self.stamp,status='queued')
        save(self.folder/queue.FILE,{'version':1,'items':{'x':row}})
        barrier = Barrier(2)
        def reserve(run):
            barrier.wait(timeout=3)
            return queue.reserve(self.folder,['x'],run,self.at)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve,['one','two']))
        self.assertEqual(sum(map(len,results)),1)
        winner = 'one' if results[0] else 'two'
        self.assertEqual(queue.transition(self.folder,'x','claim',run=winner)['status'],'running')
