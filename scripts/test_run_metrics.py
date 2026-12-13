"""Exercise private review timing from synthetic execution receipts."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import codex_usage
import review_budget
import review_recovery_adapter as adapter
import run_metrics as metrics
from usage_reporting import save


class TimingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'workspace/personal'
        self.folder.mkdir(parents=True)
        self.today = datetime(2026,12,10,23,0,tzinfo=timezone.utc)
        self.start = self.today-timedelta(hours=4)
        self.profile = {'identity':{'email':'sensitive@example.test'},'organization':{'timezone':'UTC'}}
        save(self.folder.parent/'profile.json', self.profile)

    def seal(self, key, seconds, *, status='completed', stage='completed', verified=True, start=None, **extra):
        start = start or self.start
        run = {'run_id':key,'status':status,'started_at':start.isoformat(),
               'finished_at':(start+timedelta(seconds=seconds)).isoformat()}
        review = {'run_id':key, 'workflow':'daily', 'stage_outcomes':{
            'slack':{'state':stage,'verified':verified}},'detail':'private source note',**extra}
        payload = {'schema_version':1, 'version':'0.17.5', 'run':run,'review':review}
        adapter.sync_saved_review(self.folder,review,run,'0.17.5')
        stamp = hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        path = self.folder/'review-executions'/'processed'/(stamp+'.json')
        save(path,payload)
        return path

    def meter(self, key, seconds, state='completed', micros=None):
        begin = self.start
        finish = begin+timedelta(seconds=seconds)
        with codex_usage._db(self.folder) as db:
            db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',
                       (key,'thread',begin.isoformat(),begin.isoformat(),finish.isoformat(),
                        finish.isoformat() if state!='active' else None,state))
            if micros is not None:
                db.execute('INSERT INTO daily_native_deltas VALUES (?,?,?,?,?,?)',
                    (key,'thread','native_usd_micros',begin.isoformat(),finish.isoformat(),micros))

    def dash(self):
        return metrics.dashboard(self.folder,now=self.today)

    def test_measurement_has_no_side_effects_no_empty_success(self):
        self.assertEqual(list(self.folder.iterdir()),[])
        data=self.dash()
        for lane in data['lanes'].values():
            self.assertIsNone(lane['summary']['completion_pct'])
            self.assertIsNone(lane['summary']['observed_usd_per_finish'])
            self.assertIsNone(lane['schedule'])
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_verified_partial_and_unverified_runs_join_once_with_failed_cost(self):
        key='manual-daily-private'
        self.seal(key,120)
        self.meter(key,120,micros=300000)
        closure=(self.start+timedelta(seconds=120)).isoformat()
        copy={'run_id':key,'state':'completed','started_at':self.start.isoformat(),'finished_at':closure}
        save(self.folder/'manual-run-timing'/(key+'.json'),copy)
        save(self.folder/'manual-review-latest.json',copy)
        self.meter('bad',60,'failed',micros=100000)
        self.meter('observer-only',180)
        self.seal('contradiction',240,stage='partial')
        self.seal('incomplete',300,status='partial',stage='partial')
        data=self.dash()
        summary=data['lanes']['daily']['summary']
        self.assertEqual(summary['ended'],5)
        self.assertEqual(summary['verified'],1)
        self.assertEqual(summary['completion_pct'],20)
        self.assertEqual(summary['counts']['unverified'],2)
        self.assertEqual(summary['counts']['partial'],1)
        self.assertEqual(summary['unknown_costs'],3)
        self.assertEqual(summary['observed_usd_per_finish'],0.4)
        self.assertEqual([summary[k] for k in ('min_s','mean_s','p50_s','p95_s','max_s')],[60,180,180,300,300])
        self.assertEqual(summary['verified_mean_s'],120)
        packet=json.dumps(metrics.snapshot(data))
        for secret in ('private','sensitive','@','thread','run_id','started_at','start_at','slack','runs"'):
            self.assertNotIn(secret,packet)
        self.assertNotIn('private',json.dumps(data))

    def test_nearest_rank_tail_and_unmeasured_cost(self):
        for seconds in range(1,21):
            self.seal(str(seconds),seconds)
        s=self.dash()['lanes']['daily']['summary']
        self.assertEqual(s['p95_s'],19)
        self.assertEqual(s['p50_s'],10.5)
        self.assertEqual(s['unknown_costs'],20)
        self.assertIsNone(s['observed_usd_per_finish'])

    def test_partial_extra_coverage_and_unresolved_gaps_block_verification(self):
        self.seal('coverage',60,source_coverage={'unsupported_source':{'state':'partial'}})
        self.seal('gap',50,remaining_gaps=['waiting'])
        self.seal('blocked',55,source_coverage_complete=False)
        s=self.dash()['lanes']['daily']['summary']
        self.assertEqual(s['counts']['unverified'],3)
        self.assertEqual(s['verified'],0)
        self.assertTrue(all(v['state']=='completed' for v in adapter.verified_daily_runs(self.folder,self.today).values()))

    def test_timer_keeps_live_failed_unbound_and_expiry_separate(self):
        self.meter('expired',600,'active')
        self.meter('force-expired',600,'expired')
        save(self.folder/'manual-run-timing'/'manual-aborted.json',dict(
            run_id='manual-aborted', started_at=self.start.isoformat(),state='failed',
            finished_at=(self.start+timedelta(seconds=19)).isoformat()))
        with closing(review_budget.database(self.folder)) as db, db:
            db.execute("INSERT INTO runs VALUES('slow',?,NULL,'running')",(self.start.timestamp(),))
            db.execute("INSERT INTO runs VALUES('live',?,NULL,'running')",(self.today.timestamp()-24,))
        data=self.dash()['lanes']['daily']
        self.assertEqual(data['summary']['counts']['expired'],3)
        self.assertEqual(data['summary']['counts']['active'],1)
        self.assertEqual(data['runs'][0]['seconds'],24)
        self.assertEqual(data['summary']['mean_s'],19)
        self.assertEqual(data['summary']['ended'],4)
        self.assertEqual(data['summary']['timed'],1)

    def test_edited_receipt_and_failed_trace_cannot_claim_completion(self):
        path=self.seal('tampered',300)
        data=json.loads(path.read_text())
        data['review']['detail']='changed'
        save(path,data)
        self.meter('tampered',300)
        self.seal('gap',360)
        with closing(review_budget.database(self.folder)) as db, db:
            db.execute("INSERT INTO runs VALUES('gap',?,?,'partial')",
                       (self.start.timestamp(),self.start.timestamp()+360))
        s=self.dash()['lanes']['daily']['summary']
        self.assertEqual(s['verified'],0)
        self.assertEqual(s['counts']['partial'],1)
        self.assertEqual(s['counts']['unverified'],1)

    def test_real_timeout_finish_wins_over_lease_and_malformed_manual_history(self):
        key='manual-daily-expired'
        self.meter(key,600,'expired')
        archive=self.folder/'manual-run-timing'
        save(archive/(key+'.json'),dict(run_id=key,state='expired',started_at=self.start.isoformat(),
             finished_at=(self.start+timedelta(hours=1)).isoformat()))
        save(archive/'another.json',dict(run_id='manual-daily-other',state=[]))
        (archive/'broken.json').write_text('{')
        data=self.dash()
        s=data['lanes']['daily']['summary']
        self.assertTrue(data['warnings'])
        self.assertEqual(s['ended'],1)
        self.assertEqual(s['counts']['expired'],1)
        self.assertEqual(s['mean_s'],3600)

    def test_hourly_retries_count_once_and_slack_ticks_do_not_inflate(self):
        def clock(seconds):
            return (self.start+timedelta(seconds=seconds)).isoformat()
        day=self.start.date().isoformat()
        failed=dict(state='partial',started_at=clock(0),finished_at=clock(60),
                    model_started=True,reported_cost_usd=0.2)
        good=dict(state='processed',started_at=clock(70),finished_at=clock(100),
                  review_receipt_verified=True,model_started=True,reported_cost_usd=0.12,
                  prior_attempt=failed)
        quiet=dict(state='probe_complete',started_at=clock(210),finished_at=clock(215),
                   model_started=False,sources={'gmail':'no_new_matches'})
        save(self.folder/'hourly-comms'/day/'0900.json',good)
        save(self.folder.parent/'hourly-comms'/day/'0900.json',quiet)
        save(self.folder/'hourly-comms'/day/'1000.json',quiet)
        save(self.folder/'slack-polls'/day/'0905.json',quiet)
        save(self.folder/'hourly-comms'/day/'1200.json',dict(quiet,pending=1))
        s=self.dash()['lanes']['hourly']['summary']
        self.assertEqual(s['counts']['quiet'],1)
        self.assertEqual(s['retries'],1)
        self.assertEqual(s['verified'],2)
        self.assertEqual(s['ended'],4)
        self.assertEqual(s['observed_usd_per_finish'],0.16)

    def test_week_boundaries_coverage_and_bad_receipts(self):
        zone='America/New_York'
        self.profile['schedules']={'enabled':True,'recurring_requested':True,'timezone_verified':True,
           'state':'verified','timezone':zone,'daily':{'local_time':'16:30','weekdays_only':True},
           'jobs':[{'kind':'daily','readback':{'status':'ACTIVE'}}],
           'updated_at':'2026-12-09T04:00:00Z'}
        save(self.folder.parent/'profile.json',self.profile)
        self.seal('prior-week',75,start=datetime(2026,12,7,3,tzinfo=timezone.utc))
        self.seal('manual-only',50)
        data=self.dash()['lanes']['daily']
        self.assertEqual(data['weekly'][-2]['verified'],1)
        self.assertEqual(data['weekly'][-1]['verified'],1)
        self.assertEqual(data['schedule'],{'scheduled':2,'without_start':2})
        path=self.folder/'hourly-comms'/'2026-12-10'/'1400.json'
        save(path,{'started_at':'bad','state':'processed'})
        broken=self.dash()
        self.assertTrue(broken['warnings'])
        with self.assertRaises(ValueError):
            metrics.snapshot(broken)
