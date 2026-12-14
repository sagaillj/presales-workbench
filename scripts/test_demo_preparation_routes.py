"""Exercise the actual portable server in an isolated fictional workspace."""
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
spec = importlib.util.spec_from_file_location('demo_build_portable', ROOT / 'workbench.py')
workbench = importlib.util.module_from_spec(spec);spec.loader.exec_module(workbench)


class PortableDemoRoutes(unittest.TestCase):
    def test_assets_cards_and_preferences_use_real_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'starter'
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('.git', 'workspace', '__pycache__', '*.pyc'))
            store = workbench.Store(root, 'demo')
            state = json.loads(store.state_path.read_text());now = datetime.now(timezone.utc)
            state['demo_requests'] = [{'id': 'call-123-next-demo', 'deal_id': '123', 'deal_name': 'Fictional customer',
                'deal_url': 'https://example.test/deals/123', 'intent_verified': True, 'user_responsible': True, 'prep_confirmation': 'explicit_rep_agreement',
                'due_at': (now + timedelta(days=1)).isoformat(),
                'source': {'author': 'Fictional rep', 'at': (now - timedelta(minutes=1)).isoformat(),
                           'url': 'https://example.test/call/123', 'excerpt': 'Prepare the agreed demo.'}}]
            workbench.atomic_json(store.state_path, state)
            http = ThreadingHTTPServer(('127.0.0.1', 0), workbench.Handler);http.store = store
            thread = threading.Thread(target=http.serve_forever, daemon=True);thread.start()
            base = 'http://127.0.0.1:' + str(http.server_port)
            def request(route, body=None):
                req = Request(base + route, data=json.dumps(body).encode() if body else None,
                              headers={'Content-Type': 'application/json'})
                with urlopen(req) as response:
                    return json.load(response)
            try:
                for name in ('demo-preparation.js', 'demo-preparation.css'):
                    with urlopen(base + '/' + name) as response:
                        self.assertEqual(response.headers['Cache-Control'], 'no-store')
                        self.assertEqual(response.read(), (ROOT / 'app' / name).read_bytes())
                with urlopen(base + '/api/demo-preparation') as response:packet = json.load(response)
                self.assertEqual(len(packet['cards']), 1)
                with urlopen(base + '/api/demo-preparation?id=' + packet['cards'][0]['id']) as response:
                    self.assertEqual(json.load(response), packet['cards'][0])
                body = {'action': 'preferences', 'revision': 0, 'flow': ['New opening', 'Customer proof'], 'notes': 'Brief'}
                with urlopen(Request(base + '/api/demo-preparation', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})) as response:
                    self.assertEqual(json.load(response)['revision'], 1)
                with urlopen(base + '/api/demo-preparation') as response:
                    self.assertEqual(json.load(response)['cards'][0]['flow'], body['flow'])
                self.assertEqual(json.loads(store.progress_path.read_text())['tasks'], {})

                ident = packet['cards'][0]['id']
                edited = ['Edited agenda opening', 'Customer proof']
                with self.assertRaises(HTTPError) as rejected:
                    request('/api/demo-preparation', {'action': 'handoff', 'id': ident, 'flow': edited})
                rejected.exception.close()
                self.assertEqual(rejected.exception.code, 400)
                self.assertEqual(request('/api/demo-preparation')['cards'][0]['flow'], body['flow'])
                request('/api/demo-preparation', {'action': 'agenda', 'id': ident, 'revision': 0, 'flow': edited})
                self.assertEqual(request('/api/demo-preparation')['cards'][0]['flow'], edited)

                projected = request('/api/state')
                priorities = projected['morning_plan']['priorities']
                self.assertEqual([item['task_id'] for item in priorities if item.get('demo_build')], [ident])
                previous = next(item['task_id'] for item in priorities if item['task_id'] != ident and not item.get('waiting'))
                order = request('/api/card-order', {'lane': 'external', 'ids': [ident, previous], 'revision': 0})
                self.assertEqual(order['lanes']['external']['ids'][0], ident)
                self.assertTrue(request('/api/progress', {'task_id': ident, 'done': True})['tasks'][ident]['done'])
                self.assertEqual(request('/api/demo-preparation')['cards'], [])
                request('/api/progress', {'task_id': ident, 'done': False})
                self.assertEqual(request('/api/demo-preparation')['cards'][0]['flow'], edited)
            finally:
                http.shutdown();http.server_close();thread.join()


    def test_one_click_dispatches_only_the_selected_demo_and_rejects_old_clicks(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(workbench, 'verified_settings', return_value='fixture'):
            root = Path(tmp)
            for name in ('examples', 'app'):
                shutil.copytree(ROOT / name, root / name)
            shutil.copyfile(ROOT / 'profile.example.json', root / 'profile.example.json')
            workbench.atomic_json(root / 'app/usage-collector.json', {})
            store = workbench.Store(root, 'personal')
            email = 'operator@example.test'
            profile = {**store.profile, 'identity': {'email': email, 'verified': True}}
            workbench.atomic_json(store.profile_path, profile)
            state = workbench.read_json(store.state_path)
            now = datetime.now(timezone.utc)
            state['demo_requests'] = [{
                'id': 'request-1', 'deal_id': '123', 'deal_name': 'Example customer',
                'deal_url': 'https://example.test/deals/123', 'intent_verified': True,
                'user_responsible': True, 'prep_confirmation': 'explicit_rep_agreement',
                'due_at': (now + timedelta(days=1)).isoformat(),
                'source': {'author': 'Example rep', 'at': (now - timedelta(minutes=1)).isoformat(),
                           'url': 'https://example.test/call/123', 'excerpt': 'Prepare the agreed demo.'}}]
            workbench.atomic_json(store.state_path, state)
            launches = []
            launched = threading.Event()
            def run(ids):
                launches.append(ids)
                launched.set()
            run.email = email
            http = ThreadingHTTPServer(('127.0.0.1', 0), workbench.Handler)
            http.store = store
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            base = 'http://127.0.0.1:' + str(http.server_port)
            def post(body):
                req = Request(base + '/api/do-for-me?mode=personal', data=json.dumps(body).encode(),
                              headers={'Content-Type': 'application/json', 'Origin': base})
                with urlopen(req, timeout=5) as response:
                    return json.load(response)
            def current():
                with urlopen(base + '/api/state?mode=personal', timeout=5) as response:
                    rows = json.load(response)['morning_plan']['priorities']
                    return next(row['demo_build'] for row in rows if row.get('demo_build'))
            def reject(body, status):
                with self.assertRaises(HTTPError) as rejected:
                    post(body)
                rejected.exception.close()
                self.assertEqual(rejected.exception.code, status)
            try:
                card = current()
                ident = card['id']
                body = {'action': 'queue', 'task_id': ident, 'flow': ['My edited agenda'],
                        'agenda_revision': card['agenda_revision'], 'build_revision': card['build_revision'],
                        'build_attempt': card['build_attempt'], 'context': 'Demo only'}
                reject(body, 400)  # No immediate runner. Never fall through to a delayed build.
                store.dfy.runner = run
                store.dfy.start()
                reject({**body, 'slack_text': 'unrelated message'}, 400)
                state['demo_requests'][0]['summary'] = 'Revised demo scope'
                workbench.atomic_json(store.state_path, state)
                reject(body, 409)
                body['build_revision'] = current()['build_revision']
                self.assertEqual(launches, [])
                workbench.demo_preparation.handle_action(store.folder, state, {
                    'action': 'agenda', 'id': ident, 'revision': 0, 'flow': body['flow']})
                reject({**body, 'flow': ['Older edits']}, 409)
                self.assertEqual(post(body), {'status': 'queued'})
                self.assertTrue(launched.wait(3))
                self.assertEqual(post(body), {'status': 'queued'})
                queue = workbench.delegation_queue
                claim = queue.transition(store.folder, ident, 'claim', run='test-run')
                self.assertEqual(post(body), {'status': 'running'})
                self.assertEqual(launches, [(ident,)])
                self.assertTrue(claim['dispatch_now'])
                self.assertEqual(claim['context'], 'Demo only')
                self.assertNotIn('approval', claim)
                for phrase in ('My edited agenda', 'DDG', 'submit once', 'No sends', 'Revised demo scope'):
                    self.assertIn(phrase, claim['prompt'])
                queue.transition(store.folder, ident, 'block', run='test-run', reason='Authorization required')
                reject(body, 409)
                self.assertNotEqual(current()['build_attempt'], body['build_attempt'])
                self.assertEqual(queue.entries(store.folder)['items'][ident]['status'], 'blocked')
                self.assertEqual(workbench.read_json(store.progress_path)['tasks'], {})
                # Fresh retry, then the source cancels before the runner claims.
                launched.clear()
                fresh = current()
                body.update(build_attempt=fresh['build_attempt'], agenda_revision=fresh['agenda_revision'])
                self.assertEqual(post(body), {'status': 'queued'})
                self.assertTrue(launched.wait(3))
                self.assertEqual(launches, [(ident,), (ident,)])
                state['demo_requests'][0]['status'] = 'cancelled'
                workbench.atomic_json(store.state_path, state)
                with self.assertRaisesRegex(ValueError, 'changed or is unavailable'):
                    queue.transition(store.folder, ident, 'claim', run='second')
                self.assertEqual(queue.entries(store.folder)['items'][ident]['status'], 'blocked')
            finally:
                store.dfy.stop()
                http.shutdown()
                http.server_close()
                thread.join()


if __name__ == '__main__':unittest.main()
