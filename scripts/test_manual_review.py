"""Verify manual launch, real-run semantics, and duplicate protection without live tools."""
from datetime import timedelta
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

STARTER = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STARTER/'app'))
import codex_usage
import manual_review as review
from usage_reporting import read, save


def portable_handler():
    spec = importlib.util.spec_from_file_location('manual_review_portable',STARTER/'workbench.py')
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    return app


class ManualReviewTests(unittest.TestCase):
    def test_open_review_visible_before_source_trace(self):
        manual={'state':'active','active':True,'started_at':'2026-12-11T02:39:57Z'}
        idle={'active':False,'kind':None,'started_at':None,'updates':[]}
        active=review.live_status(idle,manual)
        self.assertTrue(active['active'])
        self.assertEqual(active['kind'],'Daily Review')
        self.assertEqual(active['started_at'],manual['started_at'])
        traced={**active,'updates':['Checking Slack']}
        self.assertEqual(review.live_status(traced,manual)['updates'],['Checking Slack'])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for file in ('ops.py','runbook.md'):
            (self.root/file).touch()
        self.folder = self.root/'workspace'
        self.email = 'se@example.test'
        self.service = review.ManualReview(self.root,self.folder,self.email,'ops.py','runbook.md')
        mock = patch.object(review,'cli_binary',return_value='/test/codex')
        mock.start()
        self.addCleanup(mock.stop)

    def test_launch_is_queued_once_and_already_running_blocks_retry(self):
        with patch.object(review.subprocess,'Popen') as spawn:
            self.assertEqual(self.service.request()['state'],'starting')
            pending = read(self.service.path,{})
            self.assertEqual(self.service.status()['state'],'starting')
            self.assertEqual(self.service.request()['state'],'active')
            spawn.assert_called_once()
            self.assertIn(pending['run_id'],spawn.call_args.args[0])
            self.assertTrue(spawn.call_args.kwargs['start_new_session'])
        pending['started_at'] = (review.now()-timedelta(minutes=2)).isoformat()
        save(self.service.path,pending)
        self.assertEqual(self.service.status()['state'],'interrupted')

    def test_scheduled_or_native_bound_review_prevents_launch(self):
        with codex_usage._db(self.folder) as db:
            now=review.now()
            end=(now+timedelta(minutes=10)).isoformat()
            at=now.isoformat()
            db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',('scheduled','thread',at,at,end,None,'active'))
        with patch.object(review.subprocess,'Popen') as spawn:
            self.assertEqual(self.service.request()['state'],'active')
            self.assertEqual(self.service.status()['state'],'active')
        spawn.assert_not_called()

    def test_only_the_verified_identity_can_run_and_saved_receipt_sets_outcome(self):
        with patch.object(review.subprocess,'Popen'):
            self.service.request()
        run = read(self.service.path,{})['run_id']
        with patch.object(review,'AppServer') as implementation:
            client = implementation.return_value.__enter__.return_value
            client.tool.return_value = {'structuredContent':{'email':'other@example.test'}}
            self.service.run(run)
            client.turn.assert_not_called()
            self.assertEqual(self.service.status()['state'],'blocked')
        with patch.object(review.subprocess,'Popen'):
            self.service.request()
        run = read(self.service.path,{})['run_id']
        with patch.object(review,'AppServer') as implementation, patch.object(self.service,'_saved_outcome',return_value='completed'):
            client = implementation.return_value.__enter__.return_value
            client.start_thread.return_value='synthetic-thread'
            client.tool.return_value = {'structuredContent':{'email':self.email}}
            client.turn.return_value='completed'
            self.service.run(run)
            client.start_thread.assert_called_once_with(persistent=True)
            self.assertIn(f'daily-start --run {run}',client.turn.call_args.args[1])
            self.assertEqual(self.service.status()['state'],'completed')

    def test_completed_codex_turn_alone_cannot_claim_a_completed_review(self):
        self.assertIsNone(self.service._observed_outcome('unrecorded','thread','completed'))
        with codex_usage._db(self.folder) as db:
            at=review.now().isoformat()
            db.execute('INSERT INTO daily_runs VALUES (?,?,?,?,?,?,?)',('metered','thread',at,at,at,at,'completed'))
        self.assertEqual(self.service._observed_outcome('metered','thread','completed'),'partial')

    def test_saved_manual_review_needs_the_same_actual_run_and_finish(self):
        at = review.now()-timedelta(minutes=1)
        day = at.astimezone(ZoneInfo('America/New_York')).date().isoformat()
        folder = self.folder/'daily-reviews'
        packet = {'run_id':'manual-fixture','finished_at':at.isoformat(),'status':'completed_partial'}
        save(folder/(day+'.json'),packet)
        save(folder/(day+'.run.json'),{**packet,'status':'finished_partial'})
        self.assertEqual(self.service._saved_outcome('manual-fixture'),'partial')
        self.assertIsNone(self.service._saved_outcome('other-run'))
        save(folder/(day+'.run.json'),{**packet,'finished_at':review.now().isoformat()})
        self.assertIsNone(self.service._saved_outcome('manual-fixture'))

    def test_http_launcher_requires_exact_local_origin_and_starts_only_once(self):
        app = portable_handler()
        # The actual browser endpoint uses this fictional installation. No
        # credentials or approved connector from the maintainer workspace enter it.
        state_path = self.root/'examples'
        state_path.mkdir()
        app.atomic_json(state_path/'empty-state.json',app.read_json(STARTER/'examples/empty-state.json'))
        app.atomic_json(state_path/'demo-state.json',app.read_json(STARTER/'examples/demo-state.json'))
        app.atomic_json(self.root/'profile.example.json',app.read_json(STARTER/'profile.example.json'))
        profile = app.read_json(self.root/'profile.example.json')
        profile['identity'] = {'email':self.email,'verified':True}
        app.atomic_json(self.root/'workspace/profile.json',profile)
        (self.root/'scripts').mkdir()
        (self.root/'automations').mkdir()
        (self.root/'scripts/workbench_ops.py').touch()
        (self.root/'automations/daily-closeout.md').touch()
        server = ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        server.store = app.Store(self.root,'personal')
        worker = Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'

        def request(path, body=None, **headers):
            data = None if body is None else json.dumps(body).encode()
            req = Request(base+path,data=data,headers={'Content-Type':'application/json',**headers})
            try:
                response = urlopen(req,timeout=3)
            except HTTPError as error:
                response = error
            with response:
                return response.status,json.load(response)

        command = {'action':'run_now'}
        with patch.object(review.subprocess,'Popen') as spawn:
            self.assertEqual(request('/api/manual-review')[1]['state'],'idle')
            self.assertEqual(request('/api/manual-review',command)[0],403)
            self.assertEqual(request('/api/manual-review',command,Origin='https://example.test')[0],403)
            self.assertEqual(request('/api/manual-review',command,Origin=base,Host='example.test')[0],403)
            self.assertEqual(request('/api/manual-review?mode=demo',command,Origin=base)[0],403)
            self.assertEqual(request('/api/manual-review',{'action':'run_now','script':'other.py'},Origin=base)[0],400)
            self.assertEqual(request('/api/manual-review',command,Origin=base)[0],202)
            self.assertEqual(request('/api/manual-review',command,Origin=base)[1]['state'],'active')
            activity = request('/api/live-activity')[1]
            self.assertEqual(activity['manual_review']['state'],'starting')
            self.assertTrue(activity['active'])
            self.assertEqual(activity['kind'],'Daily Review')
            spawn.assert_called_once()


if __name__=='__main__':
    unittest.main()
