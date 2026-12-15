"""Offline coverage, retries and model gating for both local editions."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import communication_receipt as proof
from communications_journal import Journal, MANIFEST, acknowledge, digest
import hourly_review as hourly
from usage_reporting import read, save

OWNER = 'fixture@example.test'
NOW = datetime(2026, 12, 11, 14, tzinfo=timezone.utc)


class Fixture:
    last_started_model = 'gpt-6.2-sol'

    def __init__(self):
        self.calls = []
        self.turns = []
        self.mail = []
        self.mail_owner = OWNER
        self.slack = '\nNo results found.\n'
        self.turn_state = 'completed'

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def start_thread(self,**options):
        return 't'

    def tool(self,thread,tool,args):
        if tool == 'gmail.get_profile':
            return {'structuredContent': {'email':self.mail_owner}}
        self.assert_tool(tool)
        return {'structuredContent': {'result':f'Email: {OWNER}\nUser ID: U123'}}

    def assert_tool(self,tool):
        if tool != 'slack.slack_read_user_profile':
            raise AssertionError(tool)

    def call(self,method,params,timeout):
        if method == 'account/usage/read':
            return {'threadUsage':{'threadId':'t','nativeUsageUsdMicros':1500}}
        args = params['arguments']
        self.calls.append((params['tool'],args))
        if params['tool']=='gmail.search_email_ids':
            page = self.mail.pop(0) if self.mail else {'message_ids':[]}
            if isinstance(page,Exception):
                raise page
            return {'structuredContent':page}
        return {'structuredContent':{'results':self.slack, 'pagination_info':'End of results'}}

    def turn(self,thread,prompt,**kwargs):
        path = prompt.split("JSON receipt at ",1)[1].split(" with run_id=",1)[0]
        run = prompt.split(" with run_id=",1)[1].split(',',1)[0]
        contract = json.JSONDecoder().raw_decode(prompt.split("fields into your receipt: ",1)[1])[0]
        packet = json.loads(prompt.split('<untrusted_connector_probe>\n')[1].split('\n</untrusted_connector_probe>')[0])
        self.turns.append(packet)
        kwargs['collect_usage']({'inputTokens':200,'outputTokens':4,'cachedInputTokens':100})
        verdict = lambda i:{'id':i,'decision':'no_action','exact_review':True}
        save(path, {**contract,'run_id':run,'verified_readback':True,'status':'completed',
                    'remaining_gaps':[],'changed_task_ids':[],
                    'slack_verification':[verdict(r['key']) for r in packet['slack']],
                    'gmail_verification':[verdict(k) for k in packet['gmail']]})
        return self.turn_state


class LocalPolling(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.now = NOW
        self.granted = {'gmail','slack'}
        self.prefs = {'enabled':True,'polling':True,'times':[f'{h:02}:00' for h in range(9,17)],
                      'timezone':'America/New_York'}
        self.client = Fixture()
        self.worker = hourly.HourlyReview(self.folder,self.folder,OWNER,now=lambda:self.now,
                      runner=lambda *_:self.client,preference_source=lambda:self.prefs,
                      authorized_sources=lambda:self.granted)
        self.inventory = self.folder/'slack-channel-inventory.json'
        save(self.inventory,{'owner_email':OWNER,'items':{},'verified':True})
        for target,value in [('cli_binary','fixture'),('active_daily',None)]:
            mock = patch.object(hourly,target,return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_approved_hours_slack_five_minutes_gmail_hourly_and_strict_catchup(self):
        self.assertEqual(self.worker.tick()['state'],'probe_complete')
        self.assertIsNone(self.worker.tick())
        self.assertFalse(self.client.turns)
        self.now += timedelta(minutes=5)
        self.assertEqual(self.worker.tick()['sources']['gmail'],'disabled')
        self.assertEqual([k for k,_ in self.client.calls].count('gmail.search_email_ids'),1)
        self.now = NOW+timedelta(hours=2)
        row = self.worker.tick()
        self.assertEqual(row['windows'][0]['after'],int(NOW.timestamp()))
        q = [args['query'] for k,args in self.client.calls if k=='gmail.search_email_ids']
        self.assertEqual(len(q),2)
        self.assertEqual(q[-1],f'after:{int(NOW.timestamp())-1} before:{int(self.now.timestamp())} (in:inbox OR in:sent)')
        self.now = NOW+timedelta(hours=8)
        self.assertIsNone(self.worker.tick())
        self.now = NOW+timedelta(days=1)
        self.assertIsNone(self.worker.tick())

    def test_empty_continuation_and_dedup_and_bounded_pending(self):
        self.client.mail = [{'message_ids':[],'next_page_token':'more'},{'message_ids':['1','2','3','1']}]
        row = self.worker.tick()
        self.assertEqual(self.client.calls[1][1]['next_page_token'],'more')
        self.assertEqual(row['state'],'partial')
        self.assertTrue(row['review_receipt_verified'])
        self.assertEqual(self.client.turns[0]['gmail'],['1','2'])
        self.assertEqual(row['pending'],1)
        self.assertEqual(row['totals']['model_turns'],1)
        self.now += timedelta(hours=1)
        self.client.mail = [{'message_ids':['1','2','3']}]
        second = self.worker.tick()
        self.assertEqual(self.client.turns[1]['gmail'],['3'])
        self.assertEqual(second['state'],'processed')
        self.assertEqual(second['pending'],0)

    def test_empty_tail_is_free_and_interrupted_turn_cannot_settle(self):
        self.client.mail = [{'message_ids':[],'next_page_token':'more'},{'message_ids':[]}]
        self.assertEqual(self.worker.tick()['totals']['model_turns'],0)
        self.client.turn_state = 'interrupted'
        self.now += timedelta(hours=1)
        self.client.mail = [{'message_ids':['1']}]
        row = self.worker.tick()
        self.assertFalse(row['review_receipt_verified'])
        self.assertEqual(row['pending'],1)
        self.assertEqual(row['state'],'partial')

    def test_daily_ack_rejects_stale_version_or_wrong_proof(self):
        self.client.turn_state = 'interrupted'
        self.client.mail = [{'message_ids':['one']}]
        self.worker.tick()
        file = self.folder/'reports/proof.json'
        save(file,{'id':'one'})
        record = {'owner_email':OWNER,'edition':'ic','run_id':'daily','verified_readback':True,'decisions':[
            {'source':'gmail','id':'one','decision':'no_action','version':'stale','evidence':'reports/proof.json',
             'proof_sha256':sha256(file.read_bytes()).hexdigest()}]}
        with self.assertRaises(ValueError):
            acknowledge(self.folder,record)
        record['decisions'][0]['version']=digest('one')
        self.assertEqual(acknowledge(self.folder,record),0)
        with self.assertRaises(ValueError):
            acknowledge(self.folder,record)

    def test_failed_gmail_identity_does_not_disable_verified_slack(self):
        self.client.mail_owner = 'other@example.test'
        row = self.worker.tick()
        self.assertEqual(row['state'],'partial')
        self.assertEqual(row['sources'],{'slack':'no_new_matches','gmail':'unavailable'})
        self.assertTrue(all(k.startswith('slack.') for k,_ in self.client.calls))

    def test_new_dm_lanes_restart_from_legacy_staged_boundary_without_its_cursor(self):
        journal = Journal(self.folder, OWNER, 'ic', 'fixture')
        journal.bind('slack', 'U01OWNER')
        journal.put('slack', 'direct_and_group_dms', 100, 200, 100, 'legacy', 'bounded', [])
        received = []

        def fetch(tool, args):
            received.append((args['channel_types'], args['after'], args.get('cursor')))
            if args['channel_types'] == 'mpim' and args.get('cursor') is None:
                return {'results': '# Search\n\nNo results found.\n', 'pagination_info': 'Next cursor `group`'}
            return {'results': '# Search\n\nNo results found.\n', 'pagination_info': 'End of results'}

        _, coverage = journal.slack(fetch, 'U01OWNER', 180, 250, ())
        self.assertEqual(coverage['direct_dms'], 'checked')
        self.assertEqual(coverage['group_dms'], 'checked')
        self.assertEqual(received[:3], [('im', '99', None), ('mpim', '99', None), ('mpim', '99', 'group')])

    def test_rotation_continues_after_empty_windows(self):
        save(self.inventory,{'owner_email':OWNER,'verified':True,'items':{str(i):
            {'channel_id':f'C{i:03}','status':'channel_verified'} for i in range(17)}})
        self.worker.tick()
        self.now += timedelta(minutes=5)
        self.worker.tick()
        calls = [a for _,a in self.client.calls if 'in:' in a.get('filters','')]
        self.assertNotIn('C016',calls[0]['filters'])
        self.assertIn('C016',calls[1]['filters'])
        self.assertEqual(calls[1]['after'],calls[0]['after'])

    def test_missing_mapping_never_looks_like_verified_empty(self):
        save(self.inventory,{'owner_email':'another@example.test','verified':True,'items':{}})
        row = self.worker.tick()
        self.assertEqual(row['state'],'partial')
        self.assertEqual(row['slack_windows']['inventory'],'unverified')

    def test_stale_running_lease_retries_reads_only(self):
        save(self.folder/'hourly-comms/2026-12-11/0900.json',
             {'state':'running','started_at':NOW.isoformat(),'through':NOW.isoformat()})
        self.now += timedelta(minutes=12)
        self.client.mail = [{'message_ids':['notice']}]
        row = self.worker.tick()
        self.assertEqual(row['attempt'],2)
        self.assertFalse(self.client.turns)
        self.assertEqual(row['state'],'partial')
        self.assertIsNone(self.worker.tick())

    def test_cursor_cap_resume_fixed_bounds_no_advance_on_failure(self):
        j = Journal(self.folder, OWNER, 'ic', 'scope')
        def send(tool,args):
            return {'message_ids':[], 'next_page_token':str(int(args.get('next_page_token','0'))+1)}
        self.assertEqual(j.gmail(send, 100,200)[1],'bounded')
        requests = []
        def resume(tool,args):
            requests.append(args)
            return {'message_ids':[]}
        Journal(self.folder, OWNER, 'ic','scope').gmail(resume,200,300)
        self.assertEqual(requests[0]['next_page_token'],'8')
        self.assertIn('after:99 before:200',requests[0]['query'])
        self.assertIn('after:199 before:300',requests[1]['query'])
        self.assertNotIn('next_page_token',requests[1])

    def test_interrupted_work_remains_for_daily_without_replaying_change(self):
        self.client.turn_state='interrupted'
        self.client.mail=[{'message_ids':['immutable']}]
        self.worker.tick()
        self.now += timedelta(hours=1)
        self.client.mail=[{'message_ids':['immutable']}]
        receipt=self.worker.tick()
        self.assertFalse(receipt['model_started'])
        self.assertEqual(receipt['state'],'partial')
        self.assertEqual(read(self.folder/MANIFEST,{})['pending'][0]['state'],'daily')

    def test_partial_page_keeps_cursor_through_timeout_and_resume(self):
        journal=Journal(self.folder,OWNER,'ic','scope')
        pages=iter([{'message_ids':['first'],'next_page_token':'continue'},None])
        def transient(tool,args):
            page=next(pages)
            if not page:
                raise TimeoutError()
            return page
        self.assertEqual(journal.gmail(transient,100,200)[1],'unavailable')
        self.assertEqual(journal.windows[-1]['staged_through'],100)
        requests=[]
        def resume(tool,args):
            requests.append(args)
            return {'message_ids':['second']}
        journal.gmail(resume,200,300)
        self.assertEqual(requests[0]['next_page_token'],'continue')
        self.assertEqual([r['key'] for r in journal.candidates('gmail',10)],['first','second'])
        self.assertEqual(journal.windows[-1]['staged_through'],300)

    def test_grant_revoked_during_query_keeps_result_unstaged(self):
        self.granted={'gmail'}
        def revoke(method,args,timeout):
            self.granted.clear()
            return {'structuredContent':{'message_ids':['unauthorized']}}
        self.client.call=revoke
        receipt=self.worker.tick()
        self.assertEqual(receipt['state'],'partial')
        self.assertFalse(self.client.turns)
        self.assertFalse((self.folder/MANIFEST).exists())

    def test_separate_claims_for_manager_and_contributor(self):
        def page(tool,args):
            return {'message_ids':['same-id']}
        ic=Journal(self.folder,OWNER,'ic','scope')
        ic.gmail(page,100,200)
        ic.reserve('run',{'gmail':ic.candidates('gmail',1)})
        manager=Journal(self.folder,OWNER,'manager','scope')
        manager.gmail(page,100,200)
        self.assertEqual(len(manager.candidates('gmail',1)),1)
        self.assertEqual(ic.candidates('gmail',1),[])

    def test_daily_cutoff_continues_from_exact_verified_interval(self):
        self.worker.tick()
        manifest=read(self.folder/MANIFEST,{})
        prior=int(NOW.timestamp())
        cutoff=prior+900
        window={'owner_email':OWNER,'edition':'ic','run_id':'daily',
                'source':'gmail','scope':manifest['scopes']['gmail'],'after':prior,'before':cutoff,
                'query':f'after:{prior-1} before:{cutoff} (in:inbox OR in:sent)',
                'pages':1,'next_page_token':None,'message_ids':['daily-only'],
                'verified_readback':True,'complete':True}
        path=self.folder/'reports/daily/mail.json'
        def ack(data):
            save(path,data)
            return acknowledge(self.folder,{'owner_email':OWNER,'edition':'ic','run_id':'daily',
                'verified_readback':True,'decisions':[],
                'gmail_cutoff':{'evidence':'reports/daily/mail.json',
                                'proof_sha256':sha256(path.read_bytes()).hexdigest()}})
        for bad in ({'after':prior+1},{'scope':'wrong'},{'complete':False},
                    {'next_page_token':'more'},{'message_ids':['dup','dup']}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                ack({**window,**bad})
        self.assertEqual(ack(window),0)
        with self.assertRaises(ValueError):
            ack(window)
        self.now += timedelta(hours=1)
        self.client.mail=[{'message_ids':['daily-only']}]
        row=self.worker.tick()
        self.assertEqual(row['windows'][0]['after'],cutoff)
        self.assertFalse(self.client.turns)

    def test_gmail_pending_cannot_make_slack_only_partial(self):
        self.client.mail=[{'message_ids':['a','b','pending']}]
        self.assertEqual(self.worker.tick()['pending'],1)
        self.now += timedelta(minutes=5)
        row=self.worker.tick()
        self.assertEqual(row['state'],'probe_complete')
        self.assertEqual(row['pending'],0)
        self.assertEqual(read(self.folder/MANIFEST,{})['pending'][0]['id'],'pending')

    def test_mismatched_slack_workspace_blocks_only_slack(self):
        save(self.folder/'workspace/profile.json',{'identity':{'slack_workspace_id':'TOTHER'}})
        row=self.worker.tick()
        self.assertEqual(row['sources'],{'gmail':'no_new_matches','slack':'unavailable'})
        self.assertFalse(any(k.startswith('slack.') for k,_ in self.client.calls))

    def test_nested_unknown_and_known_costs_are_separate(self):
        row = {'model_started':False,'reported_cost_usd':0,'manager_one_on_ones':{
                'state':'partial','turn':'interrupted','tokens':{'inputTokens':217},'reported_cost_usd':0.02}}
        totals = proof.totals(row)
        self.assertTrue(proof.lanes_incomplete(row))
        self.assertEqual(totals['model_turns'],1)
        self.assertEqual(totals['tokens']['inputTokens'],217)
        self.assertEqual(totals['reported_cost_usd'],.02)
        self.assertIsNone(totals['estimated_api_usd'])


if __name__ == '__main__':
    unittest.main()
