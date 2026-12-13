"""Clock-controlled recovery, source isolation and timeout tests using fictional receipts."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import dfy_runner
import daily_recap
import manual_review
import review_audit as audit
import review_budget as budget
from review_reads import SlackPages, classify
from usage_reporting import read


class AuditTest(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'workspace/personal'
        self.start=1_800_000_000
        self.at(0,'start')

    def at(self,offset,op,**values):
        return budget.receipt(self.path,op,'run01',now=self.start+offset,**values)

    def admit(self,offset,lane='slack',route='connector',**kw):
        return self.at(offset,'open',lane=lane,route=route,kind='page',**kw)

    def test_stalled_read_expires_login_does_not_retry_healthy_lane_preserved(self):
        stale=self.admit(10)['ticket']
        login=self.admit(35,'gmail')['ticket']
        self.at(42,'finish',ticket=login,state='blocked',reason='sign_in')
        healthy=self.admit(550,'calendar')['ticket']
        current=audit.inspect_run(self.path,'run01',self.start+600)
        self.assertTrue(current['auditing'])
        self.assertEqual(current['open'],1)
        self.assertEqual(current['actions'],[dict(source='Gmail',remedy='Sign back in')])
        self.assertEqual([q['ticket'] for q in current['retry']],[stale])
        self.assertFalse(self.admit(601,'gmail',retry_of=login)['admitted'])
        self.assertTrue((self.path/'review-audits/run01.json').exists())
        self.at(602,'finish',ticket=healthy,state='completed')
        self.assertEqual(self.at(610,'close',state='completed')['state'],'partial')

    def test_stale_scope_route_and_throttle(self):
        original=self.admit(5)['ticket']
        self.at(20,'finish',ticket=original,state='failed',reason='throttled',retry_after=35)
        with self.assertRaises(ValueError):
            self.admit(23,route='local',retry_of=original)
        self.assertEqual(self.admit(28,retry_of=original)['reason'],'cooldown')
        retry=self.admit(55,retry_of=original)['ticket']
        self.at(56,'finish',ticket=retry,state='failed',reason='transient')
        next_try=self.admit(59,retry_of=retry)['ticket']
        self.at(61,'finish',ticket=next_try,state='completed')
        self.assertFalse(budget.unresolved(self.path,'run01'))
        self.assertEqual(self.at(63,'close',state='completed')['state'],'completed')
        self.assertEqual(audit.health(self.path,self.start+65)['lanes'][0]['recovered'],1)

    def test_multiple_failures_stop_and_cost_no_more_turns(self):
        prev=None
        for i in (2,5,9):
            prev=self.admit(i,retry_of=prev)['ticket']
            self.at(i+1,'finish',ticket=prev,state='failed',reason='transient')
        with self.assertRaises(ValueError):
            self.admit(14,retry_of=prev)
        self.assertFalse(audit.inspect_run(self.path,'run01',self.start+600)['retry'])

    def test_only_matching_recap_gets_actionable_gap(self):
        for lane,reason in [('slack','permission'),('gmail','transient')]:
            ticket=self.admit(2,lane)['ticket']
            self.at(3,'finish',ticket=ticket,state='failed',reason=reason)
        self.at(5,'close',state='partial')
        reports=[{'run_id':key,'manual':[]} for key in ('another','run01')]
        with patch.object(daily_recap,'reports_for',return_value=reports):
            actual=daily_recap.execution_history(self.path,'UTC')
        self.assertEqual(actual[0]['manual'],[])
        self.assertEqual(actual[1]['manual'],['Check access for Slack.'])

    def test_mixed_lane_does_not_replay(self):
        for i,delay in enumerate([0,90]):
            ticket=self.admit(i+1)['ticket']
            self.at(4+i,'finish',ticket=ticket,state='failed',reason='throttled',retry_after=delay)
        self.at(10,'close',state='partial')
        self.assertFalse(audit.health(self.path,self.start+15)['lanes'][0]['retryable'])
        self.assertTrue(audit.health(self.path,self.start+120)['lanes'][0]['retryable'])

    def test_hour_limit_and_closure_reserve(self):
        self.assertFalse(self.admit(1620)['admitted'])
        self.assertTrue(self.admit(1800,'final-gmail')['admitted'])
        self.assertFalse(self.admit(3600,'final-slack')['admitted'])
        final=audit.inspect_run(self.path,'run01',self.start+3700)
        self.assertEqual((final['state'],final['elapsed_seconds']),('timed_out',3600))
        self.assertEqual(self.at(3800,'close',state='completed')['state'],'timed_out')

    def test_independent_local_watchdog(self):
        self.admit(1)
        clock=[self.start]
        def tick(seconds):
            clock[0]+=seconds
        audit.watch(self.path,'run01',clock=lambda:clock[0],sleep=tick)
        self.assertEqual(clock[0],self.start+3600)
        self.assertEqual(read(self.path/'review-audits/run01.json',{})['state'],'timed_out')

    def test_source_read_retries_exact_page_and_never_writes(self):
        fetch=Mock(side_effect=[TimeoutError(),{'statusCode':503},{'structuredContent':{'ok':True}}])
        delay=Mock()
        with patch('review_budget.time.time',return_value=self.start+22):
            pages=SlackPages(self.path,'run01',90,fetch,clock=lambda:0,wait=delay)
            self.assertTrue(pages('slack_read_channel',{'cursor':'same'})['structuredContent']['ok'])
            self.assertEqual(delay.call_count,2)
            self.assertEqual([call.args[1]['cursor'] for call in fetch.call_args_list],['same']*3)
            with self.assertRaises(ValueError):
                pages('slack_send_message',{})
        self.assertEqual(fetch.call_count,3)
        self.assertFalse(budget.unresolved(self.path,'run01'))

    def test_account_and_timeout_limits(self):
        for code in [401,403,429]:
            fetch=Mock(return_value={'statusCode':code,'retry_after':90})
            with patch('review_budget.time.time',return_value=self.start+20):
                pages=SlackPages(self.path,'run01',60,fetch,clock=lambda:0)
                for _ in range(2):
                    with self.assertRaises(ValueError):
                        pages('slack_read_thread',{})
                fetch.assert_called_once()
        self.assertTrue(budget.unresolved(self.path,'run01'))

    def test_read_envelope_and_server_wait(self):
        self.assertEqual(classify({}),('unverified',0))
        self.assertEqual(classify({'structuredContent':{'ok':False}}),('unverified',0))
        self.assertEqual(classify({'content':[{'text':'{"error":"missing_scope"}'}]}),('permission',0))
        self.assertEqual(classify({'status':'503','headers':{'Retry-After':'120'}}),('throttled',120))
        self.assertEqual(classify({'structuredContent':{'messages':'error invalid_auth'}}),(None,0))

    def test_steer_uses_exact_existing_turn_then_processes_completion(self):
        client=dfy_runner.AppServer('unused',self.path)
        client._send=Mock()
        client._next=Mock(return_value={'method':'turn/completed',
            'params':{'threadId':'t','turn':{'id':'candidate','status':'completed'}}})
        self.assertEqual(client._wait_turn('t','candidate',1e20,None,None,
                         lambda m:'inspect at '+str(m),[(0,10)]),'completed')
        message=client._send.call_args.args[0]
        self.assertEqual(message['method'],'turn/steer')
        self.assertEqual(message['params']['expectedTurnId'],'candidate')
        self.assertEqual(message['params']['threadId'],'t')

    def test_manual_recovery_requires_exact_latest_tickets(self):
        service=manual_review.ManualReview(self.path.parent.parent,self.path,'se@example.test','x','y')
        prior=self.admit(1)['ticket']
        self.at(4,'finish',state='failed',ticket=prior,reason='transient')
        self.at(5,'close',state='partial')
        with patch.object(service,'availability',return_value=''),patch.object(manual_review.subprocess,'Popen'),patch(
                'review_audit.time.time',return_value=self.start+10):
            with self.assertRaises(ValueError):
                service.request(recover='wrong-run')
            self.assertEqual(service.request(recover='run01')['state'],'starting')
        local=json.loads(service.path.read_text())
        self.assertEqual(local['retry_scope']['lanes'],{'slack':[prior]})
        timing=json.loads((self.path/'manual-run-timing'/(local['run_id']+'.json')).read_text())
        self.assertNotIn('retry_scope',timing)
        self.assertTrue(timing['recovery'])

    def test_unsubstantiated_closed_read_cannot_be_retried(self):
        ticket=self.admit(1)['ticket']
        self.at(3,'finish',ticket=ticket,state='blocked')
        self.assertFalse(self.admit(8,retry_of=ticket)['admitted'])
