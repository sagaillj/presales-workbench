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
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
spec = importlib.util.spec_from_file_location('demo_build_portable', ROOT / 'workbench.py')
workbench = importlib.util.module_from_spec(spec);spec.loader.exec_module(workbench)


class PortableDemoRoutes(unittest.TestCase):
    def test_assets_cards_copy_and_preferences_use_real_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'starter'
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('workspace', '__pycache__', '*.pyc'))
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
                    copied = json.load(response);self.assertTrue(copied['copy_only'])
                    self.assertIn('Prepare the agreed demo.', copied['prompt'])
                body = {'action': 'preferences', 'revision': 0, 'flow': ['New opening', 'Customer proof'], 'notes': 'Brief'}
                with urlopen(Request(base + '/api/demo-preparation', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})) as response:
                    self.assertEqual(json.load(response)['revision'], 1)
                with urlopen(base + '/api/demo-preparation') as response:
                    self.assertEqual(json.load(response)['cards'][0]['flow'], body['flow'])
                self.assertEqual(json.loads(store.progress_path.read_text())['tasks'], {})

                ident = packet['cards'][0]['id']
                edited = ['Edited agenda opening', 'Customer proof']
                result = request('/api/demo-preparation', {'action': 'handoff', 'id': ident, 'flow': edited})
                self.assertIn('1. Edited agenda opening\n2. Customer proof', result['prompt'])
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


if __name__ == '__main__':unittest.main()
