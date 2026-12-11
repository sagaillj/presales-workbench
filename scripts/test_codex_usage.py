"""Synthetic daily-review capture tests. No real metadata, source or RPC calls."""
from contextlib import closing,contextmanager,redirect_stdout
from datetime import datetime,timedelta,timezone
import io,json,os,sqlite3,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
if (Path(__file__).resolve().parents[1]/'app').is_dir():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import codex_usage as usage
ONE='00000000-0000-0000-0000-000000000001'
TWO='00000000-0000-0000-0000-000000000002'
AT=datetime(2026,12,1,18,tzinfo=timezone.utc)
@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db,db:yield db

def counts(i=100,o=20,c=40,r=5):
    return dict(input_tokens=i,output_tokens=o,cached_input_tokens=c,reasoning_output_tokens=r,total_tokens=i+o)
def event(at,c):
    return json.dumps({'timestamp':at.isoformat(),'type':'event_msg','payload':{'type':'token_count','info':{'total_token_usage':c}}}).encode()+b'\n'
def native(thread=ONE,value=50_000_000):
    return {'threadUsage':{'threadId':thread,'nativeUsageUsdMicros':value,'estimatedUsageUsdMicros':None,'estimatedUsageCreditsMicros':0}}

class DailyUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.home=self.root/'codex';self.folder=self.root/'private';self.workspace=self.root/'workspace'
        self.home.mkdir();self.workspace.mkdir();(self.home/'sessions').mkdir()
        self.path=self.home/'sessions/one.jsonl';self.path.touch()
        with database(self.home/'state_5.sqlite') as db:
            db.execute('CREATE TABLE threads(id TEXT PRIMARY KEY,cwd TEXT,rollout_path TEXT,title TEXT)')
            db.execute('INSERT INTO threads VALUES(?,?,?,?)',(ONE,str(self.workspace),str(self.path),'PRIVATE_TITLE'))
            db.execute('INSERT INTO threads VALUES(?,?,?,?)',(TWO,str(self.workspace),str(self.path),'PRIVATE_OTHER'))
        self.env=patch.dict(os.environ,{'CODEX_THREAD_ID':ONE});self.env.start();self.calls=[]
    def tearDown(self):self.env.stop();self.tmp.cleanup()
    def start(self,run='daily-1',at=AT):
        return usage.daily_start(self.folder,run,self.workspace,codex_home=self.home,observed=at)
    def write(self,*rows):
        with self.path.open('ab') as f:
            for at,c in rows:f.write(event(at,c))
    def rpc(self,method,params):
        self.assertEqual(method,'account/usage/read');self.calls.append((method,params));return native(params['threadId'])
    def refresh(self,at=AT,rpc=None):
        return usage.refresh(self.folder,codex_home=self.home,observed=at,rpc=rpc or self.rpc)
    def finish(self,at,run='daily-1'):
        return usage.daily_finish(self.folder,run,self.workspace,codex_home=self.home,observed=at)
    def heartbeat(self,at,run='daily-1'):
        return usage.daily_heartbeat(self.folder,run,self.workspace,codex_home=self.home,observed=at)
    def summary(self,at=AT+timedelta(minutes=8),**kw):return usage.summary(self.folder,observed=at,**kw)

    def test_daily_window_is_exclusive_across_threads_in_this_workspace(self):
        self.start('scheduled')
        with patch.dict(os.environ,{'CODEX_THREAD_ID':TWO}):
            with self.assertRaisesRegex(ValueError,'already active in this workspace'):
                self.start('manual',AT+timedelta(seconds=10))

    def test_no_daily_window_means_unknown_and_no_source_or_native_reads(self):
        usage.register_thread(self.folder,ONE,observed=AT)
        self.write((AT,counts()),(AT+timedelta(minutes=1),counts(200,40,80,10)))
        with patch.object(usage,'_rollout',side_effect=AssertionError('No source read')):
            result=self.refresh(AT+timedelta(minutes=2),rpc=lambda *a:self.fail('No RPC'))
        self.assertEqual(result['scope'],'daily_review_runs');self.assertEqual(result['daily_runs'],0)
        self.assertEqual(result['state'],'unmeasured');self.assertTrue(all(v is None for v in result['tokens'].values()))
        self.assertIsNone(result['observed_window_deltas']['native_usd_micros'])
        self.assertEqual(result['lifetime_snapshots'],[]);self.assertIsNone(result['account_allowance'])

    def test_legacy_rows_remain_private_and_never_enter_daily_totals(self):
        usage.register_thread(self.folder,ONE,observed=AT)
        with usage._db(self.folder) as db:
            db.execute('INSERT INTO tokens VALUES(?,?,?,?,?,?,?,?,?)',('old',ONE,AT.isoformat(),999999,1,1,0,1000000,0))
            db.execute('INSERT INTO native VALUES(?,?,?,?,?)',(ONE,'native_usd_micros',53_930_000,AT.isoformat(),1))
        result=self.refresh(rpc=lambda *a:self.fail('No RPC'))
        self.assertIsNone(result['tokens']['total_tokens']);self.assertEqual(result['daily_runs'],0)
        with database(self.folder/usage.DB_NAME) as db:self.assertEqual(db.execute('SELECT count(*) FROM tokens').fetchone()[0],1)

    def test_whole_token_intervals_inside_daily_run_only_and_first_baseline_excluded(self):
        self.write((AT-timedelta(minutes=2),counts(1000,200,400,50)))
        self.start()
        self.write((AT-timedelta(minutes=1),counts(5000,1000,2000,50)),
                   (AT+timedelta(minutes=1),counts()),(AT+timedelta(minutes=2),counts(200,40,80,10)))
        result=self.refresh(AT+timedelta(minutes=3))
        self.assertEqual(result['tokens']['total_tokens'],120);self.assertEqual(result['tokens']['cached_input_tokens'],40)
        self.assertEqual(result['daily_runs'],1);self.assertEqual(result['token_events'],1)
        with database(self.folder/usage.DB_NAME) as db:
            row=db.execute('SELECT prev_at,at FROM daily_tokens').fetchone()
            self.assertEqual(row,((AT+timedelta(minutes=1)).isoformat(),(AT+timedelta(minutes=2)).isoformat()))
            self.assertEqual(db.execute('SELECT count(*) FROM tokens').fetchone()[0],0)
        self.finish(AT+timedelta(minutes=4))
        self.write((AT+timedelta(minutes=5),counts(9000,1800,3600,100)))
        result=self.refresh(AT+timedelta(minutes=5))
        self.assertEqual(result['tokens']['total_tokens'],120)
        with database(self.folder/usage.DB_NAME) as db:self.assertEqual(db.execute('SELECT count(*) FROM daily_tokens').fetchone()[0],1)

    def test_native_both_readings_same_daily_run_lifetime_never_counts(self):
        self.start();first=self.refresh(AT,rpc=lambda *a:native(value=53_930_000))
        self.assertIsNone(first['observed_window_deltas']['native_usd_micros'])
        second=self.refresh(AT+timedelta(minutes=5),rpc=lambda *a:native(value=54_429_850))
        self.assertEqual(second['observed_window_deltas']['native_usd_micros'],499850)
        self.assertEqual(second['observed_window_deltas']['estimated_credits_micros'],0)
        self.assertIsNone(second['observed_credit_debits'])
        self.finish(AT+timedelta(minutes=6))
        later=self.refresh(AT+timedelta(minutes=7),rpc=lambda *a:self.fail('No terminal native reads'))
        self.assertEqual(later['observed_window_deltas']['native_usd_micros'],499850)

    def test_expiry_stops_later_manual_tokens_and_native_reads(self):
        self.start();self.write((AT+timedelta(minutes=1),counts()),(AT+timedelta(minutes=9),counts(200,40,80,10)),
                               (AT+timedelta(minutes=11),counts(9000,1800,3600,100)))
        result=self.refresh(AT+timedelta(minutes=11),rpc=lambda *a:self.fail('Expired native'))
        self.assertEqual(result['tokens']['total_tokens'],120);self.assertEqual(result['active_daily_runs'],0)
        self.assertIn('daily_run_expired',{g['code'] for g in result['gaps']})
        before=self.path.stat().st_size
        with patch.object(usage,'_rollout',side_effect=AssertionError('No later manual read')):
            self.refresh(AT+timedelta(minutes=20),rpc=lambda *a:self.fail('No RPC'))
        late=self.heartbeat(AT+timedelta(minutes=20));self.assertEqual(late['state'],'expired')
        self.assertEqual(self.path.stat().st_size,before)

    def test_real_heartbeat_extends_window_but_hard_limit_remains(self):
        with patch.object(usage,'DAILY_MAX_DURATION',timedelta(minutes=15)):
            self.start();self.assertEqual(self.heartbeat(AT+timedelta(minutes=9))['expires_at'],(AT+timedelta(minutes=15)).isoformat())
            self.assertEqual(self.heartbeat(AT+timedelta(minutes=14))['expires_at'],(AT+timedelta(minutes=15)).isoformat())
            self.assertEqual(self.heartbeat(AT+timedelta(minutes=16))['state'],'expired')

    def test_overlapping_runs_rejected_new_run_has_own_baselines(self):
        self.start()
        with self.assertRaises(ValueError):self.start('daily-2',AT+timedelta(minutes=1))
        self.refresh(AT,rpc=lambda *a:native(value=100))
        self.finish(AT+timedelta(minutes=2));self.start('daily-2',AT+timedelta(minutes=3))
        result=self.refresh(AT+timedelta(minutes=5),rpc=lambda *a:native(value=9000))
        self.assertEqual(result['daily_runs'],2)
        self.assertIsNone(result['observed_window_deltas']['native_usd_micros'])
        self.assertEqual(self.start('daily-2',AT+timedelta(minutes=6))['start_at'],(AT+timedelta(minutes=3)).isoformat())

    def test_exact_workspace_current_thread_required_no_onboarding_or_cwd_discovery(self):
        with self.assertRaises(ValueError):usage.daily_start(self.folder,'bad',self.root/'other',codex_home=self.home,observed=AT)
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(ValueError):self.start()
        self.start();self.assertEqual(self.summary()['bound_threads'],1)
        usage.register_thread(self.folder,TWO,observed=AT)
        self.assertEqual(self.summary()['bound_threads'],1)

    def test_repeated_cumulative_and_partial_append_do_not_double_count(self):
        self.start();self.write((AT+timedelta(minutes=1),counts()),(AT+timedelta(minutes=2),counts(200,40,80,10)),
                               (AT+timedelta(minutes=3),counts(200,40,80,10)))
        tail=event(AT+timedelta(minutes=4),counts(300,60,120,15))
        with self.path.open('ab') as f:f.write(tail[:-1])
        self.assertEqual(self.refresh(AT+timedelta(minutes=5))['tokens']['total_tokens'],120)
        with self.path.open('ab') as f:f.write(b'\n')
        result=self.refresh(AT+timedelta(minutes=6));self.assertEqual(result['tokens']['total_tokens'],240)
        self.assertEqual(result['token_events'],2)

    def test_invalid_reset_cache_subset_and_raw_errors_are_private_gaps(self):
        self.start();self.write((AT+timedelta(minutes=1),counts()),(AT+timedelta(minutes=2),counts(200,40,80,10)),
                               (AT+timedelta(minutes=3),counts(20,4,8,1)),(AT+timedelta(minutes=4),counts(300,60,999,15)))
        with self.path.open('ab') as f:f.write(json.dumps({'type':'response_item','payload':{'body':'PRIVATE_BODY'}}).encode()+b'\n')
        def fail(*a):raise RuntimeError('PRIVATE_RAW_ERROR')
        result=self.refresh(AT+timedelta(minutes=5),rpc=fail)
        self.assertEqual(result['tokens']['total_tokens'],120)
        self.assertIn('daily_counter_or_clock_decrease',{g['code'] for g in result['gaps']})
        self.assertNotIn(b'PRIVATE',(self.folder/usage.DB_NAME).read_bytes())

    def test_event_interval_crossing_week_boundary_is_excluded(self):
        start=datetime(2026,11,30,4,55,tzinfo=timezone.utc);self.start(at=start)
        self.write((start+timedelta(minutes=1),counts()),(start+timedelta(minutes=2),counts(200,40,80,10)),
                   (start+timedelta(minutes=6),counts(300,60,120,15)),(start+timedelta(minutes=7),counts(400,80,160,20)))
        self.refresh(start+timedelta(minutes=8))
        current=usage.summary(self.folder,observed=start+timedelta(minutes=8),zone='America/New_York')
        previous=usage.summary(self.folder,week='2026-11-29',observed=start+timedelta(minutes=8),zone='America/New_York')
        self.assertEqual(current['tokens']['total_tokens'],120);self.assertEqual(previous['tokens']['total_tokens'],120)

    def test_native_zero_unknown_and_reset_preserve_previous_daily_reading(self):
        self.start();self.refresh(AT,rpc=lambda *a:native(value=0))
        result=self.refresh(AT+timedelta(minutes=5),rpc=lambda *a:native(value=0))
        self.assertEqual(result['observed_window_deltas']['native_usd_micros'],0)
        self.heartbeat(AT+timedelta(minutes=9));result=self.refresh(AT+timedelta(minutes=10),rpc=lambda *a:native(value=None))
        self.assertEqual(result['observed_window_deltas']['native_usd_micros'],0)
        self.assertIn('daily_native_usd_micros_unknown_or_decreased',{g['code'] for g in result['gaps']})

    def test_transport_rejects_model_methods_and_unknown_parameters(self):
        with patch.object(usage.subprocess,'Popen',side_effect=AssertionError('No process')):
            rpc=usage.StdioRPC(codex_home=self.home)
            for method in ('turn/start','thread/start','process/spawn','initialize'):
                with self.assertRaises(ValueError):rpc(method,{})
            with self.assertRaises(ValueError):rpc('account/usage/read',{'threadId':ONE,'prompt':'forbidden'})

    def test_concurrent_daily_refresh_and_native_throttle_do_not_duplicate(self):
        self.start();self.write((AT+timedelta(minutes=1),counts()),(AT+timedelta(minutes=2),counts(200,40,80,10)))
        workers=[threading.Thread(target=lambda:self.refresh(AT+timedelta(minutes=3))) for _ in range(3)]
        for worker in workers:worker.start()
        for worker in workers:worker.join()
        self.assertEqual(self.summary()['tokens']['total_tokens'],120)
        self.assertEqual(len(self.calls),1)
        self.refresh(AT+timedelta(minutes=4));self.assertEqual(len(self.calls),1)
        self.refresh(AT+timedelta(minutes=8));self.assertEqual(len(self.calls),2)

    def test_cli_daily_commands_use_current_clocks_and_generic_start_never_binds(self):
        import operations_cli
        default=self.root/'data/deal-workbench'
        for command,target in [('daily-start','daily_start'),('daily-heartbeat','daily_heartbeat'),('daily-finish','daily_finish')]:
            argv=['workbench_ops.py','--folder',str(default),command,'--run','daily-test']
            if command=='daily-finish':argv+=['--state','completed']
            with patch.object(sys,'argv',argv),patch.object(usage,target,return_value={'state':'synthetic'}) as called,patch.object(usage,'refresh',return_value={}),redirect_stdout(io.StringIO()):
                operations_cli.main(default,self.root/'unused-suite.json')
            self.assertNotIn('observed',called.call_args.kwargs)
            self.assertEqual(called.call_args.args[:3],(default,'daily-test',self.root.resolve()))
        text=Path(operations_cli.__file__).read_text()
        self.assertNotIn('bind_current_thread(',text)
        self.assertNotIn("add_argument('--at'",text)

    def test_cli_terminal_record_survives_observation_failure_without_private_error_text(self):
        import operations_cli
        default=self.root/'data/deal-workbench'
        for state in ['completed','partial','failed','blocked','cancelled']:
            argv=['workbench_ops.py','--folder',str(default),'daily-finish','--run','daily-test','--state',state]
            output=io.StringIO()
            with patch.object(sys,'argv',argv),patch.object(usage,'daily_finish',return_value={'state':state}) as finish,patch.object(usage,'refresh',side_effect=OSError('PRIVATE_SOURCE_BODY PRIVATE_CREDENTIAL')),redirect_stdout(output):
                operations_cli.main(default,self.root/'unused-suite.json')
            self.assertEqual(finish.call_args.kwargs['state'],state)
            self.assertEqual(json.loads(output.getvalue())['usage_observation_state'],'unavailable')
            self.assertNotIn('PRIVATE',output.getvalue())

if __name__=='__main__':unittest.main()
