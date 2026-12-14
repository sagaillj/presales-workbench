"""Synthetic, local-only exercise of owner adoption and review trends."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app'))
import usage_signals as signals
from usage_reporting import read, save

UTC = timezone.utc
OWNER = 'ic@example.test'
ZONE = 'America/New_York'
STAMP = '2026-10-25T04:00:00Z'
START = datetime(2026, 11, 16, 17, tzinfo=UTC)
NOW = START + timedelta(weeks=4)


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/'workspace/personal'
        self.folder.mkdir(parents=True)
        self.profile = {
            'mode':'personal', 'identity':{'verified':True, 'email':OWNER},
            'edition':{'verified':True, 'email':OWNER, 'edition':'ic',
                       'source_url':'https://app.slack.com/team/U00000001', 'observed_at':STAMP},
            'schedules':{'state':'verified', 'enabled':True, 'recurring_requested':True,
                         'timezone':ZONE, 'timezone_verified':True,
                         'authorization':{'state':'chat_authorization_recorded', 'owner':OWNER,
                                          'source_requests':{'calendar':STAMP}}},
            'read_requests':{'calendar':{'status':'verified','requested':True,'requested_at':STAMP}}}
        self.refresh()

    def refresh(self):
        save(self.folder.parent/'profile.json', self.profile)

    def view(self, enabled=STAMP, now=NOW):
        return signals.summary(self.root, self.profile, enabled_at=enabled, now=now)

    def pulse(self, stamp, seconds=60, enabled=STAMP, **extra):
        return signals.activity(self.root, self.profile, {'seconds':seconds, **extra},
                                enabled_at=enabled, now=stamp)

    def calendar(self, **extra):
        days = [{'date':(START+timedelta(weeks=w,days=d)).date().isoformat(),
                 'complete':True, 'status':'working'} for w in range(4) for d in range(5)]
        return {'owner_email':OWNER, 'calendar_verified':True, 'calendar_id':'primary',
                'checked_at':(NOW-timedelta(hours=1)).isoformat(), 'timezone':ZONE, 'days':days, **extra}

    def capture(self, packet):
        return signals.capture(self.root, self.profile, packet, enabled_at=STAMP, now=NOW)

    def hourly(self, stamp, success):
        receipt = {'state':'processed' if success else 'failed', 'started_at':stamp.isoformat(),
                   'finished_at':(stamp+timedelta(seconds=25)).isoformat(),
                   'review_receipt_verified':success, 'detail':'sensitive excerpt'}
        save(self.folder/'hourly-comms'/stamp.date().isoformat()/'13.json',receipt)

    def test_review_trends_work_without_activity_opt_in(self):
        blank = self.view(None)
        self.assertEqual(blank['state'],'ready')
        self.assertEqual(len(blank['weeks']),6)
        self.assertFalse(any(self.folder.iterdir()))
        self.assertTrue(all(v is None for v in blank['trend'].values()))
        self.hourly(NOW-timedelta(days=12),True)
        self.hourly(NOW-timedelta(days=6),True)
        self.hourly(NOW-timedelta(days=5),False)
        save(self.folder/'manual-run-timing'/'run.json', {
            'run_id':'manual-private', 'state':'failed', 'started_at':(NOW-timedelta(minutes=2)).isoformat(),
            'finished_at':NOW.isoformat()})
        data = self.view(None)
        self.assertEqual(data['weeks'][-2]['hourly'],
                         {'ended':2,'verified':1,'completion_pct':50,'verified_mean_s':25})
        self.assertEqual(data['trend']['hourly_runs_pct'],100)
        self.assertEqual(data['trend']['hourly_completion_pp'],-50)
        self.assertEqual(data['weeks'][-1]['daily']['ended'],1)
        self.assertEqual(data['days'],[])
        for token in ('private', 'sensitive', OWNER, 'started_at', 'run_id'):
            self.assertNotIn(token,json.dumps(data))
        self.hourly(NOW,True)  # future finish must suppress a trend
        result = self.view()
        self.assertEqual(result['state'],'partial')
        self.assertIsNone(result['trend']['hourly_runs_pct'])

    def test_opt_in_binding_and_strict_payload(self):
        for bad in (True, -1, '3', 1.1, 61, None):
            with self.assertRaises(ValueError):
                self.pulse(NOW,bad)
        for bad in (None, '2026-11-15', (NOW+timedelta(days=1)).isoformat()):
            with self.assertRaises(ValueError):
                self.pulse(NOW,enabled=bad)
        with self.assertRaises(ValueError):
            self.pulse(NOW,key='secret')
        self.assertFalse(any(self.folder.iterdir()))
        self.pulse(NOW)
        self.assertFalse(self.view(None)['days'])
        self.assertFalse(self.view(NOW.isoformat())['days'])
        self.profile['edition']['edition']='manager'
        self.assertEqual(self.view()['state'],'unavailable')  # stale profile
        self.refresh()
        self.assertFalse(self.view()['days'])
        self.pulse(NOW)
        self.assertEqual(self.view()['days'][0]['minutes'],1)
        self.profile['identity']['verified']=False
        self.refresh()
        with self.assertRaises(ValueError):
            self.pulse(NOW)
        self.assertEqual(self.view()['state'],'unavailable')

    def test_reverified_owner_and_new_activation_never_inherit_activity(self):
        self.pulse(START)
        self.assertEqual(self.view()['weeks'][1]['active_days'],1)
        self.assertFalse(self.view(enabled=(START+timedelta(weeks=1)).isoformat())['days'])
        self.profile['identity']['email']='other@example.test'
        self.profile['edition']['email']='other@example.test'
        self.refresh()
        self.assertEqual(self.view()['days'],[])
        with self.assertRaises(ValueError):
            self.capture(self.calendar(owner_email='other@example.test'))

    def test_calendar_coverage_stays_separate_from_valid_activity(self):
        self.pulse(START)
        self.capture(self.calendar())
        path = next(self.folder.glob('signal-workdays-*.json'))
        save(path, {'days': {'2026-11-17': {'status':'working'}}})
        result = self.view()
        self.assertEqual(result['state'],'partial')
        self.assertEqual(result['days'][0]['minutes'],1)
        self.assertEqual(result['decline']['state'],'insufficient')
        with self.assertRaises(ValueError):
            self.capture(self.calendar())
        self.profile['schedules']['authorization']['authorized_at']=NOW.isoformat()
        self.refresh()
        with self.assertRaises(ValueError):
            self.capture(self.calendar())

    def test_symlink_and_future_measurement_cannot_supply_evidence(self):
        self.pulse(NOW)
        self.assertFalse(self.view(now=NOW-timedelta(hours=1))['days'])
        path = next(self.folder.glob('signal-activity-*.json'))
        real = self.root/'different.json'
        path.rename(real)
        try:
            path.symlink_to(real)
        except OSError:
            self.skipTest('Symlink unavailable in this environment.')
        self.assertFalse(self.view()['days'])
        with self.assertRaises(ValueError):
            self.pulse(NOW+timedelta(minutes=1))
        self.assertEqual(read(real,{})['last'],NOW.isoformat())

    def test_session_idle_gap_and_overlapping_tabs(self):
        self.pulse(START,0)
        self.pulse(START+timedelta(seconds=60))
        self.pulse(START+timedelta(seconds=90))
        self.assertFalse(self.pulse(START+timedelta(seconds=80))['recorded'])
        self.pulse(START+timedelta(seconds=1890),0)
        self.assertEqual(self.view()['days'],[{'date':'2026-11-16','minutes':1.5,'sessions':2}])
        saved = read(next(self.folder.glob('signal-activity-*.json')), {})
        self.assertEqual(set(saved),{'last','days'})
        self.assertNotIn(OWNER,json.dumps(saved))
        self.assertEqual(self.view()['decline']['state'],'insufficient')

    def test_local_midnight_and_repeated_fall_hour(self):
        self.pulse(datetime(2026,11,1,6,0,30,tzinfo=UTC))
        self.pulse(datetime(2026,11,2,5,0,30,tzinfo=UTC))
        data = self.view(now=datetime(2026,11,2,6,tzinfo=UTC))
        self.assertEqual(data['days'],[{'date':'2026-11-01','minutes':1.5,'sessions':2},
                                       {'date':'2026-11-02','minutes':.5,'sessions':0}])

    def test_calendar_owner_scope_recency_and_minimization(self):
        for params in ({'owner_email':'someone@example.test'},{'calendar_verified':False},
                       {'calendar_id':'secondary'}, {'timezone':'UTC'}, {'title':'secret'},
                       {'checked_at':(NOW-timedelta(hours=25)).isoformat()},
                       {'checked_at':(NOW+timedelta(seconds=1)).isoformat()}):
            with self.assertRaises(ValueError):
                self.capture(self.calendar(**params))
        day = self.calendar()['days'][0]
        for rows in ([day,day],[dict(day, title='private')],[dict(day, date='2026-12-14')],
                     [dict(day,status='uncertain')],[dict(day, complete=1)]):
            with self.assertRaises(ValueError):
                self.capture(self.calendar(days=rows))
        self.assertFalse(any(self.folder.iterdir()))
        self.assertEqual(self.capture(self.calendar())['changed'],20)
        self.assertEqual(self.capture(self.calendar())['changed'],0)
        self.assertEqual(self.view()['decline']['state'],'insufficient')
        self.assertEqual(self.view()['weeks'][-2]['workdays'],5)
        path = next(self.folder.glob('signal-workdays-*.json'))
        self.assertNotIn(OWNER,path.read_text())
        self.profile['read_requests']['calendar']['requested_at']=NOW.isoformat()
        self.refresh()
        self.assertIsNone(self.view()['weeks'][-2]['workdays'])
        with self.assertRaises(ValueError):
            self.capture(self.calendar())

    def test_decline_requires_sustained_comparable_weeks(self):
        for week, count in enumerate((5,5,2,2)):
            for day in range(count):
                self.pulse(START+timedelta(weeks=week,days=day))
        self.assertEqual(self.view()['decline']['state'],'insufficient')
        calendar = self.calendar()
        self.capture(calendar)
        self.assertEqual(self.view()['decline']['state'],'review')
        self.assertEqual(self.view()['trend']['minutes_pct'],0)
        for i in (13,18):
            calendar['days'][i]['status']='away'
            calendar['days'][i+1]['status']='off'
        calendar['checked_at']=NOW.isoformat()
        self.capture(calendar)
        data = self.view()
        self.assertEqual(data['decline']['state'],'steady')
        self.assertEqual(data['weeks'][-2]['ooo_days'],1)
        self.assertEqual(data['weeks'][-2]['workdays'],3)
        self.assertEqual(data['weeks'][-2]['active_workdays'],2)
        calendar['days'][0]['complete']=False
        self.capture(calendar)
        self.assertEqual(self.view()['decline']['state'],'insufficient')
        self.capture(self.calendar())  # older receipts cannot overwrite incomplete evidence
        self.assertEqual(self.view()['decline']['state'],'insufficient')

    def test_missing_activity_and_broken_store_cannot_trigger_decline(self):
        self.capture(self.calendar())
        self.hourly(NOW-timedelta(days=2),True)
        for day in (0,1,2,3,4,7,8,9,10,11,14):
            self.pulse(START+timedelta(days=day))
        self.assertEqual(self.view()['decline']['state'],'insufficient')
        path=next(self.folder.glob('signal-activity-*.json'))
        path.write_text('broken')
        degraded=self.view()
        self.assertEqual(degraded['state'],'partial')
        self.assertEqual(degraded['weeks'][-2]['hourly']['verified'],1)
        self.assertEqual(degraded['decline']['state'],'insufficient')
        with self.assertRaises(ValueError):
            self.pulse(NOW)
        self.assertEqual(path.read_text(),'broken')


if __name__ == '__main__':
    unittest.main()
