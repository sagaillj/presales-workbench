"""Local HTTP and offline exchange across separate synthetic installations."""
from contextlib import redirect_stdout
from datetime import timedelta
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import runpy
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'app'),str(ROOT),str(ROOT/'scripts')]
import adoption_reporting
import operations_cli
import test_weekly_review as fixtures
import usage_reporting as usage
import weekly_review as review
import weekly_sync as sync
import workbench

SUBMIT = 's'*40
PULL = 'r'*40


class WeeklySync(unittest.TestCase):
    def device(self, access=None, *, enable=False):
        t = fixtures.WeeklyReview()
        self.addCleanup(t.doCleanups)
        t.source = t.fixture(fixtures.credit.CreditTest)
        t.prepare(t.source, reviewer=access!='submit')
        if access:
            t.configure().enroll(PULL if access=='pull' else SUBMIT,access)
            if os.name != 'nt':
                self.assertEqual((t.folder/review.ACCESS).stat().st_mode & 0o777,0o600)
        if enable:
            t.update(t.body(t.view('settings'),enabled=True),at=t.now)
        return t

    def send(self,t,post,minutes=0):
        return sync.sync(t.root,now=t.due+timedelta(minutes=minutes),post=post)['state']

    def example(self,t,i):
        return dict(id=f'{i:032x}',role='manager',week=t.scope.week,version='0.17.10',
                    facts=dict(lane='patterns',kind='friction',category='pricing',support=3,
                               exception=False,conflict=True))

    def test_explicit_enrollment_and_consent_no_backfill(self):
        post = Mock()
        for device in [self.device(),self.device('submit')]:
            device.capture('credit',device.source.packet)
            self.assertEqual(self.send(device,post),'off')
        device.update(device.body(device.view('settings'),enabled=True),at=device.now+timedelta(seconds=1))
        device.now += timedelta(seconds=2)
        device.capture('credit',device.source.packet)
        self.assertEqual(self.send(device,post),'empty')
        post.assert_not_called()

    def test_retry_stable_batch_then_private_read_including_quiet_manager(self):
        t = self.device('submit',enable=True)
        t.capture('credit',t.source.packet)
        requests = []
        def submit(endpoint,packet):
            requests.append(json.loads(json.dumps(packet)))
            if len(requests)==1:
                raise TimeoutError('uncertain')
            ids = [r['id'] for r in packet['examples']]
            return dict(ok=True,schema=1,ids=[] if len(requests)==2 else ids)
        self.assertEqual(self.send(t,submit),'unavailable')
        self.assertEqual(self.send(t,submit,2),'waiting')
        self.assertEqual(self.send(t,submit,15),'unavailable')
        self.assertEqual(self.send(t,submit,30),'sent')
        self.assertEqual(self.send(t,submit,60),'complete')
        self.assertEqual(requests,3*[requests[0]])
        packet = requests[0]
        self.assertEqual(set(packet),{'key','action','route','schema','examples'})
        self.assertEqual((packet['route'],packet['action'],packet['key']),('signal_review','submit',SUBMIT))
        self.assertEqual(t.view('settings')['state'],'sent')
        self.assertFalse(t.view())
        for token in [t.owner,'deal_id','source_url','binding','name','notes','http','member','installation']:
            self.assertNotIn(token,json.dumps(packet))
        reviewer = self.device('pull')
        first = self.example(reviewer,1)
        post = Mock(side_effect=[dict(ok=True,schema=1,examples=[first],next=first['id']),
                                 dict(ok=True,schema=1,examples=packet['examples'],next=None)])
        self.assertEqual(self.send(reviewer,post),'updated')
        self.assertEqual(self.send(reviewer,post,30),'current')
        self.assertEqual([c.args[1]['cursor'] for c in post.call_args_list],[None,first['id']])
        for c in post.call_args_list:
            self.assertEqual(c.args[0],fixtures.CONFIG['endpoint'])
            self.assertEqual(c.args[1]['key'],PULL)
            self.assertEqual(c.args[1]['action'],'pull')
        card = reviewer.view()
        self.assertEqual(card['total'],2)
        for i in range(2):
            self.assertEqual(card['case']['origin'],'team')
            self.assertNotIn('proposal',card['case'])
            card = reviewer.update(reviewer.body(card,vote='no'))
            rating = 'quiet' if card['case']['role']=='manager' else 'wrong'
            card = reviewer.update(reviewer.body(card,rating=rating))
        self.assertEqual(self.send(reviewer,post,60),'complete')
        self.assertEqual(post.call_count,2)
        self.assertEqual({r['rating'] for r in card['results']},{'quiet','wrong'})
        cli = runpy.run_path(str(ROOT/'scripts/weekly_review.py'))
        totals = cli['counts'](review.Scope(reviewer.root,None,reviewer.due))
        self.assertEqual(len(totals['rated_examples']),2)
        self.assertNotIn(first['id'],json.dumps(totals))
        for device,key in [(t,SUBMIT),(reviewer,PULL)]:
            for path in device.folder.glob('backend-metrics*'):
                for word in [key,packet['examples'][0]['id'],'pricing','friction']:
                    self.assertNotIn(word.encode(),path.read_bytes())

    def test_early_local_vote_preserved_when_team_examples_arrive(self):
        t = self.device('pull')
        t.capture('credit',t.source.packet)
        card = t.view()
        self.assertTrue(card['sync_issue'])
        voted = t.update(t.body(card,vote='yes'))
        rated = t.update(t.body(voted,rating='helpful'))
        self.assertIsNone(rated['case'])
        first = self.example(t,1)
        post = Mock(return_value=dict(ok=True,schema=1,examples=[first],next=None))
        self.assertEqual(self.send(t,post),'updated')
        after = t.view()
        self.assertFalse(after['sync_issue'])
        self.assertEqual(after['results'],rated['results'])
        self.assertEqual(after['case']['origin'],'team')
        self.assertEqual(after['total'],2)
        voted = t.update(t.body(after,vote='unsure'))
        rows = [self.example(t,i) for i in range(1,25)]
        post.return_value = dict(ok=True,schema=1,examples=rows,next=None)
        self.assertEqual(self.send(t,post,1440),'updated')
        after = t.view()
        self.assertEqual(after['total'],5)
        self.assertEqual(after['case'],voted['case'])
        self.assertEqual(after['reviewed'],1)

    def test_invalid_page_drops_whole_response_and_preserves_local(self):
        t = self.device('pull')
        t.capture('credit',t.source.packet)
        first = self.example(t,1)
        other = self.example(t,2)
        for i,bad in enumerate([first,dict(other,notes='extra'),dict(other,week='2020-02-01'),
                                dict(other,role='ic'),dict(other,facts=dict(other['facts'],support=True))]):
            post = Mock(side_effect=[dict(ok=True,schema=1,examples=[first],next=first['id']),
                                     dict(ok=True,schema=1,examples=[bad],next=None)])
            self.assertEqual(self.send(t,post,minutes=i*15),'unavailable')
            card = t.view()
            self.assertTrue(card['sync_issue'])
            self.assertEqual((card['total'],card['case']['origin']),(1,'local'))
            self.assertNotIn(first['id'],t.scope.path.read_text())
        pages = []
        for i in range(5):
            row = self.example(t,i+1)
            pages.append(dict(ok=True,schema=1,examples=[row],next=row['id']))
        self.assertEqual(self.send(t,Mock(side_effect=pages),90),'unavailable')

    def test_withdrawal_revoked_grant_and_damaged_batch_pause_delivery(self):
        for case in ('withdraw','grant','corrupt','destination'):
            t = self.device('submit',enable=True)
            t.capture('credit',t.source.packet)
            post = Mock(side_effect=TimeoutError())
            self.assertEqual(self.send(t,post),'unavailable')
            if case=='withdraw':
                off=t.update(t.body(t.view('settings'),enabled=False))
                self.assertEqual(self.send(t,post,20),'off')
                t.update(t.body(off,enabled=True))
            elif case=='grant':
                t.source.profile['read_requests']['crm']['requested'] = False
                usage.save(t.root/'workspace/profile.json',t.source.profile)
            elif case=='corrupt':
                data = usage.read(t.scope.path,{})
                data['weeks'][t.scope.week]['batch'][0]['facts']['notes']='private'
                usage.save(t.scope.path,data)
            else:
                t.save_contact('changed@example.test')
            self.assertIn(self.send(t,post,30),['empty','off','unavailable'])
            self.assertEqual(post.call_count,1)

    def test_redirect_never_replays_key(self):
        handler = sync.ReceiptRedirect()
        req = Request(fixtures.CONFIG['endpoint'],data=b'private')
        good='https://script.googleusercontent.com/macros/echo?token=example'
        for code,url in [(307,good),(308,good),(302,'https://script.google.com/macros/s/test/exec'),
                         (303,'https://script.googleusercontent.com@other.invalid'),(302,'http://script.googleusercontent.com/')]:
            with self.assertRaises(ValueError):
                handler.redirect_request(req,None,code,None,None,url)
        receipt=handler.redirect_request(req,None,302,None,None,good)
        self.assertEqual(receipt.get_method(),'GET')
        self.assertIsNone(receipt.data)

    def test_hook_separate_and_optional_at_closeout(self):
        for mode in (None,'submit'):
            t = self.device(mode)
            stream=io.StringIO()
            with patch.object(sys,'argv',['ops','usage-send']), redirect_stdout(stream), \
                    patch.object(usage,'dispatch',return_value={'state':'verified'}) as report, \
                    patch.object(adoption_reporting,'dispatch',return_value={'state':'verified'}), \
                    patch.object(sync,'sync',side_effect=RuntimeError('private')) as exchange:
                operations_cli.main(t.folder,'unused')
            out=json.loads(stream.getvalue())
            self.assertEqual(out['state'],'verified')
            self.assertEqual(exchange.call_count,int(bool(mode)))
            self.assertNotIn('weekly_review',str(report.call_args))
            self.assertNotIn('private',stream.getvalue())
            if mode:
                exchange.assert_called_once_with(t.root)
                self.assertEqual(out['weekly_review']['state'],'unavailable')

    def test_loopback_only_blind_review_and_stale_submission(self):
        t = self.device()
        t.capture('credit',t.source.packet)
        server=ThreadingHTTPServer(('127.0.0.1',0),workbench.Handler)
        server.store=SimpleNamespace(mode='personal',root=t.root,folder=t.folder,lock=threading.RLock())
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(server.shutdown)
        def http(status,body=None,role='ic',suffix='',**headers):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=4)
            headers['X-Workbench-View']=role
            path='/api/weekly-review?mode=personal'
            try:
                if body is None:
                    conn.request('GET',path+'&view=card'+suffix,headers=headers)
                else:
                    headers.setdefault('Origin','http://127.0.0.1:'+str(server.server_port))
                    conn.request('POST',path+suffix,json.dumps(body),headers=headers)
                with conn.getresponse() as response:
                    self.assertEqual(response.status,status)
                    self.assertEqual(response.getheader('Cache-Control'),'no-store')
                    return json.loads(response.read())
            finally:
                conn.close()
        with patch.object(review,'clock',return_value=t.due):
            http(403,role='manager')
            http(403,Host='outside.invalid')
            http(403,suffix='&view=settings')
            http(403,**{'Sec-Fetch-Site':'cross-site'})
            card=http(200)
            vote=t.body(card,vote='yes')
            self.assertNotIn('decision',card['case'])
            http(403,vote,Origin='http://outside.invalid')
            http(403,vote,suffix='&mode=personal')
            http(409,dict(vote,extra='text'))
            active=http(200,vote)
            self.assertEqual(active['case']['decision'],'show')
            http(409,vote)
            self.assertEqual(http(200,t.body(active,rating='helpful'))['reviewed'],1)
            server.store.mode='demo'
            http(403)
            http(403,vote)


if __name__ == '__main__':
    unittest.main()
