"""Synthetic IC and manager calendars with local assignment and handoff receipts."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import deal_dossiers as dd
import hourly_calendar_cards as hourly
import ooo
import ooo_coverage as coverage
from test_out_of_office import CONFIG, Fake
from usage_reporting import save


OWNER = CONFIG['email']
ZONE = CONFIG['timezone']
LINK = 'https://calendar.google.com/calendar/event?eid=abc123'


class CoverageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.setup_root(Path(tmp.name))
        self.now = datetime.now(timezone.utc)
        stamp = self.now.isoformat()
        self.profile = {
            'identity': {'verified':True,'email':OWNER},
            'edition': {'verified':True,'edition':'ic','email':OWNER,'observed_at':stamp,
                        'source_url':'https://app.slack.com/team/U00000001'},
            'organization': {'timezone':ZONE},
            'hubspot': {'portal_id':'32','owner_id':'10','se_owner_property':'owner'},
            'read_requests': {k:{'requested':True,'status':'verified','requested_at':stamp} for k in ('crm','calendar')},
            'schedules': {'enabled':True,'recurring_requested':True,'state':'verified',
                          'authorization':{'owner':OWNER,'state':'chat_authorization_recorded',
                                           'source_requests':{'crm':stamp,'calendar':stamp}}}}
        self.deal = dict(deal_id='123',se_owner_id='10',verified=True,checked_at=stamp,changed_at=stamp,
                         name='Example',next_step='Test the mapping',se_work='Built a pilot')
        self.at = self.now + timedelta(days=1)
        backup = dict(name='Pat',email='pat@example.test',source_url=LINK,eligible=True,available=True,
                      verified=True,checked_at=stamp)
        self.task = dict(owner_email=OWNER,verified=True,kind='meeting',summary='Pilot demo',id='task',
                         at=self.at.isoformat(),source_url=LINK,backup=backup)
        self.event = dict(id='secret-event',event_type='outOfOffice',summary='Sensitive details',status='confirmed',
                          start=self.at.isoformat(),end=(self.at+timedelta(hours=1)).isoformat())
        self.publish(self.task)

    def setup_root(self, root):
        self.root = root
        self.personal = self.root/'workspace/personal'
        self.account = self.personal/'out-of-office-accounts'/ooo.digest(OWNER)

    def publish(self,*tasks,report=False):
        save(self.root/'workspace/profile.json', self.profile)
        scope = dd.signals.authority(self.root,self.now)
        stamp = self.now.isoformat()
        deals = [dict(self.deal,commitments=list(tasks))]
        if report:
            deals.append(dict(self.deal,deal_id='456',se_owner_id='11',commitments=[
                dict(self.task,owner_email='report@example.test')]))
        save(self.personal/dd.signals.FILE,dict(state='checked',checked_at=stamp,binding=scope['binding'],
             assigned={d['deal_id']:[d['se_owner_id'],stamp] for d in deals}))
        dd.update(self.root,dict(role=scope['role'],owner_email=OWNER,portal_id='32',deals=deals),now=self.now)

    def observe(self,*events,delta=0,**options):
        return coverage.observe(self.personal,OWNER,list(events),self.now+timedelta(seconds=delta),ZONE,**options)

    def items(self,delta=0):
        return coverage.summary(self.root,self.profile,now=self.now+timedelta(seconds=delta))['items']

    def test_booking_and_removal_reconcile_even_if_calendar_cache_lags(self):
        provider = Fake()
        date = self.at.astimezone(ZoneInfo(ZONE)).date().isoformat()
        body = dict(action='save',idempotency_key='test-coverage-review',start_date=date,end_date=date,
                    all_day=True,calendar_shared=False,slack_enabled=False)
        row, = ooo.update(self.account,CONFIG,body,provider,observed=self.now)['entries']
        item, = self.items()
        self.assertEqual(item['backup'],'Pat')
        self.assertIn('Built a pilot',item['draft'])
        self.assertIn('Test the mapping',item['draft'])
        self.assertEqual(len(provider.writes),1)
        self.observe(*provider.events.values())
        ooo.update(self.account,CONFIG,dict(action='delete',id=row['id'],revision=row['revision'],confirmed=True),
                   provider,observed=self.now+timedelta(seconds=2))
        self.assertEqual(self.items(3),[])

    def test_explicit_calendar_edits_cancellation_and_late_replay(self):
        self.observe(self.event)
        cache = (self.account/coverage.FILE).read_text()
        for private in ('secret-event','Sensitive details','Example'):
            self.assertNotIn(private,cache)
        self.assertEqual(len(self.items()),1)
        self.observe(delta=1)
        self.assertEqual(len(self.items(1)),1)
        self.observe(dict(self.event,start=(self.at+timedelta(minutes=3)).isoformat()),delta=2)
        self.assertEqual(self.items(2),[])
        self.observe(self.event,delta=3)
        self.assertEqual(len(self.items(3)),1)
        self.observe(dict(id=self.event['id'],status='cancelled'),delta=5)
        self.observe(self.event,delta=4)
        self.assertEqual(self.items(5),[])
        self.observe(self.event,delta=6)
        self.observe(complete=True,start=self.now,end=self.at+timedelta(days=1),delta=7)
        self.assertEqual(self.items(7),[])

    def test_no_cross_owner_or_unverified_holds_or_stale_backup(self):
        for override in [dict(calendar_id='shared'),dict(organizer={'email':'other@example.test'}),
                         dict(event_type='default',summary='PTO'),dict(status='tentative'),
                         dict(my_response_status='declined'),dict(end_time_unspecified=True)]:
            self.observe(dict(self.event,**override))
            self.assertEqual(self.items(),[])
        self.observe(self.event,dict(self.event,id='duplicate-overlap'))
        item, = self.items(delta=5*3600)
        self.assertFalse(item['backup'])
        self.assertNotIn('Pat',item['draft'])
        self.profile['read_requests']['calendar']['requested'] = False
        save(self.root/'workspace/profile.json',self.profile)
        self.assertEqual(self.items(),[])
        self.assertEqual(self.observe(self.event),0)

    def test_manager_only_sees_own_obligations(self):
        self.setup_root(self.root/'manager')
        self.profile['edition']['edition']='manager'
        self.profile['leadership']={'source_reads_enabled':True}
        save(self.root/'workspace/leadership/roster.json', dict(manager_email=OWNER,verified=True,
             observed_at=self.now.isoformat(),source_url=self.profile['edition']['source_url'],
             members=[dict(id='one',manager_email=OWNER,relationship='direct_report',name='Fictional SE',
                           work_email='report@example.test',slack_id='U123456789',
                           hubspot_owner_verified=True,hubspot_owner_id='11')]))
        self.publish(self.task,report=True)
        self.assertEqual(len(dd.summary(self.root,self.profile,now=self.now)['deals']),2)
        self.observe(self.event)
        self.assertEqual([i['deal_id'] for i in self.items()],['123'])

    def test_interval_intersection_and_half_open_boundaries(self):
        before = (self.at-timedelta(minutes=15)).isoformat()
        self.publish(self.task,dict(self.task,id='overlap',at=before,end=(self.at+timedelta(minutes=15)).isoformat()),
                     dict(self.task,id='early',at=before,end=self.event['start']),
                     dict(self.task,id='exact-end',kind='deadline',at=self.event['end']))
        self.observe(self.event)
        self.assertEqual([item['start'] for item in self.items()],[before,self.task['at']])

    def test_planner_edit_and_uncertain_booking(self):
        date = self.at.astimezone(ZoneInfo(ZONE)).date()
        provider = Fake()
        provider.create_uncertain = True
        body = dict(action='save',idempotency_key='test-coverage-uncertain',
                    start_date=date.isoformat(),end_date=date.isoformat(),
                    all_day=True,calendar_shared=False,slack_enabled=False)
        def update(action, row, seconds, **extra):
            return ooo.update(self.account,CONFIG,dict(body,action=action,id=row['id'],revision=row['revision'],
                               **extra),provider,observed=self.now+timedelta(seconds=seconds))['entries'][0]
        first, = ooo.update(self.account,CONFIG,body,provider,observed=self.now)['entries']
        self.assertEqual(self.items(),[])
        verified = update('retry',first,1)
        self.assertEqual(len(self.items(1)),1)
        self.observe(*provider.events.values(),delta=2)
        later = (date+timedelta(days=2)).isoformat()
        update('edit',verified,3,idempotency_key='test-coverage-edited',start_date=later,end_date=later)
        self.assertEqual(self.items(3),[])

    def test_no_draft_or_observations_after_opt_out(self):
        features = {'prepared_replies':False}
        self.profile['preferences'] = {'automatic_features':{'features':features}}
        self.publish(self.task)
        self.observe(self.event)
        self.assertEqual(self.items()[0]['draft'],'')
        features['deal_context_research'] = False
        save(self.root/'workspace/profile.json',self.profile)
        self.assertEqual(self.items(),[])
        self.assertEqual(self.observe(self.event),0)

    def test_terminal_hourly_range_removes_only_missing_in_range(self):
        self.observe(self.event)
        for complete, end in ((False, self.at+timedelta(hours=2)), (True,self.at)):
            hourly.observe_calendar(self.personal,OWNER,[],self.now,ZONE,complete=complete,start=self.now,end=end)
            self.assertEqual(len(self.items()),1)
        hourly.observe_calendar(self.personal,OWNER,[],self.now,ZONE,complete=True,start=self.now,
                               end=self.at+timedelta(hours=2))
        self.assertEqual(self.items(),[])

    def test_private_review_reuses_verified_deals_once(self):
        self.observe(self.event)
        saved = dd.summary(self.root,self.profile,now=self.now)
        expected = self.items()
        with patch.object(dd,'summary',side_effect=AssertionError('duplicate read')):
            for rows in (saved,saved['deals']):
                result = coverage.summary(self.root,self.profile,now=self.now,deals=rows)
                self.assertEqual(result['items'],expected)
            self.assertEqual(coverage.summary(self.root,self.profile,now=self.now,deals=[]),{'items':[]})

    def test_all_day_dst_honors_local_midnight(self):
        local = ZoneInfo(ZONE)
        event = dict(self.event,start={'date':'2027-03-14'},end={'date':'2027-03-15'})
        window = coverage._window(event,OWNER,local,datetime(2027,3,1,tzinfo=timezone.utc))
        self.assertEqual(ooo.clock(window['ends_at'])-ooo.clock(window['starts_at']),timedelta(hours=23))

    def test_daily_primary_receipt_reaches_private_work_view(self):
        import private_brief
        import private_review
        receipt = dict(owner_email=OWNER,checked_at=self.now.isoformat(),calendar_id='primary',
                       calendar_verified=True,events=[self.event])
        self.assertEqual(private_brief.ingest(self.root,receipt,now=self.now)['coverage'],1)
        view = private_review.view(self.root,'ic','work',now=self.now)
        self.assertEqual(view['coverage'][0]['deal_name'],'Example')
        self.assertIsNone(private_review.view(self.root,'manager','work',now=self.now))
        with self.assertRaises(ValueError):
            private_brief.ingest(self.root,dict(receipt,calendar_id='team'),now=self.now)

    def test_optional_observers_fail_in_isolation(self):
        with patch.dict(sys.modules,{'one_on_one':None}):
            result = hourly.observe_calendar(self.personal,OWNER,[self.event],self.now,ZONE)
            self.assertEqual(result,{'one_on_one':None,'coverage':1})
            self.assertEqual(len(self.items()),1)


if __name__ == '__main__':
    unittest.main()
