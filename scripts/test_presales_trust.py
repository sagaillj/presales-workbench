"""Offline regression checks across personal imports, task projection and reporting."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import workbench as wb


class PresalesTrustTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        for folder in ("app", "examples"):
            shutil.copytree(SOURCE / folder, root / folder)
        for name in ("profile.example.json", "VERSION"):
            shutil.copy2(SOURCE / name, root / name)
        self.store = wb.Store(root, "personal")

    def test_internal_import_must_preserve_previous_work(self):
        first = {"id": "first", "title": "Confirm the review date"}
        self.store.import_packet({"morning_plan": {"internal": [first]}})
        before = self.store.state_path.read_bytes()
        second = {"task_id": "second", "title": "Prepare the walkthrough"}
        try:
            self.store.import_packet({"morning_plan": {"internal": [second]}})
        except ValueError:
            self.assertEqual(self.store.state_path.read_bytes(), before)
            return
        rows = self.store.state()["morning_plan"]["internal"]
        actual = {r.get("task_id") or r.get("id") for r in rows}
        self.assertIn("first", actual, "A new row displaced an unrelated obligation.")
        self.assertIn("second", actual)

    def test_unidentified_card_cannot_break_next_read(self):
        before = self.store.state_path.read_bytes()
        try:
            self.store.import_packet({"morning_plan": {"internal": [{"title": "Unknown ID"}]}})
        except ValueError:
            pass
        try:
            self.store.state()
        except KeyError as exc:
            self.fail(f"Import succeeded but reopening the workspace failed on {exc}.")
        self.assertEqual(self.store.state_path.read_bytes(), before)

    def test_fictional_example_earns_no_personal_savings(self):
        packet = json.loads((self.root / "examples/import-packet.json").read_text())
        ident = packet["tasks"][0]["id"]
        self.assertFalse(wb.orientation.real_task(packet["tasks"][0]))
        self.store.import_packet(packet)
        self.store.progress({"task_id": ident, "done": True})
        summary = self.store.state()["time_savings"]["all_time"]
        self.assertEqual(summary["estimated_tasks"], 0, str(summary))

    def test_slim_card_preserves_recommendation(self):
        ident = "proposal-a"
        self.store.import_packet({
            "tasks": [{"id": ident, "completion_kind": "accept_recommendation",
                       "title": "Accept plan", "deal_id": "deal-a", "done_when": "Accepted"}],
            "morning_plan": {"priorities": [{"task_id": ident, "title": "Accept plan"}]}
        })
        done = self.store.progress({"task_id": ident, "done": True})["tasks"][ident]
        self.assertNotIn("time_savings", done)
        self.assertEqual(done.get("completion_kind"), "accept_recommendation")
        self.assertEqual(done["task_snapshot"].get("deal_id"), "deal-a")

    def test_failed_calls_with_no_proof_receive_no_credit(self):
        end = datetime.now(timezone.utc) - timedelta(minutes=1)
        start = end - timedelta(minutes=5)
        card = {"kind": "calls", "title": "Logged 3 calls", "detail": "Synthetic test only",
                "actor": "workbench", "verified": True, "count": 3, "receipt": "missing.json"}
        review = {"workflow": "daily", "run_id": "demo-run", "recap": [card],
                  "stage_outcomes": {"calls": {"state": "failed", "verified": False}}}
        run = {"run_id": "demo-run", "status": "completed_partial",
               "started_at": start.isoformat(), "finished_at": end.isoformat()}
        try:
            self.store.import_packet({"review_execution": {
                "schema_version": 1, "version": (self.root / "VERSION").read_text().strip(),
                "review": review, "run": run}})
        except ValueError:
            return
        history = wb.daily_recap.execution_history(self.store.folder, "America/New_York")
        self.assertTrue(history, "No report found. Check the fixture against the latest schema.")
        report = history[0]
        self.assertTrue(report["partial"])
        self.assertFalse(report.get("estimated_minutes"), str(report["cards"]))
        self.assertFalse(any(c.get("kind") == "calls" and c.get("count") for c in report["cards"]))

    def test_control_orientation_completion_does_not_count(self):
        self.store.progress({"task_id": "orientation-customer-work", "done": True})
        self.assertEqual(self.store.state()["time_savings"]["all_time"]["estimated_tasks"], 0)


    def test_refresh_retirement_keeps_remaining_members_without_stale_draft(self):
        for removed, kept in [('a', 'b'), ('b', 'a')]:
            with self.subTest(removed=removed):
                tasks = [{'id': k, 'title': 'Task ' + k} for k in ('a', 'b')]
                card = {'task_id': 'a', 'task_ids': ['a', 'b'], 'title': 'Both',
                        'draft': 'combined draft', 'topics': [{'task_id': k} for k in ('a', 'b')]}
                self.store.import_packet({'tasks': tasks, 'morning_plan': {'priorities': [card]}})
                self.store.import_packet({'remove_task_ids': [removed]})
                reopened = wb.Store(self.root, 'personal')
                rows = reopened.state()['morning_plan']['priorities']
                self.assertEqual([r['task_id'] for r in rows if r['task_id'] in {'a', 'b'}], [kept])
                row = next(r for r in rows if r['task_id'] == kept)
                self.assertNotIn('draft', row)
                self.assertEqual(row['title'], 'Task ' + kept)
                reopened.progress({'task_id': kept, 'done': True})
                reopened.import_packet({'remove_task_ids': [kept]})

    def test_one_day_with_invalid_refresh_repeat_and_partial_readback(self):
        import hashlib
        s = self.store
        now = datetime.now(timezone.utc) - timedelta(days=1)
        def run(key, shift, status='completed'):
            end = now + timedelta(minutes=shift)
            return {'schema_version': 1, 'version': (self.root / 'VERSION').read_text().strip(),
                    'review': {'workflow': 'daily', 'run_id': key, 'stage_outcomes': {}},
                    'run': {'run_id': key, 'status': status,
                            'started_at': (end - timedelta(minutes=5)).isoformat(),
                            'finished_at': end.isoformat()}}
        s.import_packet({'review_execution': run('quiet', -20)})
        s.import_packet({'morning_plan': {'internal': [{'id': 'existing', 'title': 'Prior work'}]}})
        def saved():
            return {f: f.read_bytes() for f in s.folder.rglob('*.json')}
        before = saved()
        for bad in [[{'task_id': 'wrong'}], [{'id': ' ' }], [{'id': 'x'}, {'id': 'x'}], [None], None]:
            with self.assertRaises(ValueError):
                s.import_packet({'review_execution': run('bad', -10), 'morning_plan': {'internal': bad}})
            self.assertEqual(saved(), before)
        packet = {'tasks': [{'id': 'accept', 'title': 'Review a recommendation',
                             'completion_kind': 'accept_recommendation', 'deal_id': 'deal'}],
                  'morning_plan': {'priorities': [{'task_id': 'accept'}],
                                   'internal': [{'id': 'new', 'title': 'Prepare a summary'}]},
                  'weekly_suggestions': {'items': [{'id': 'suggestion', 'status': 'proposed'}]}}
        s.import_packet(packet)
        self.assertEqual(next(r for r in s.state()['morning_plan']['priorities']
                              if r['task_id'] == 'accept')['completion_kind'], 'accept_recommendation')
        s.suggestion({'id': 'suggestion', 'action': 'adopt'})
        s.progress({'task_ids': ['accept', 'new'], 'done': True})
        previous = s.progress_path.read_bytes()
        s.import_packet(packet)
        s.import_packet(packet)
        partial = run('closing', 0, 'completed_partial')
        proof = dict(run_id='closing', kind='calls', actor='workbench', state='verified',
                     verified=True, ids=['10', '11'], verified_at=now.isoformat())
        raw = json.dumps(proof, sort_keys=True).encode()
        name = 'recap-evidence/' + hashlib.sha256(raw).hexdigest() + '.json'
        (s.folder / name).parent.mkdir()
        (s.folder / name).write_bytes(raw)
        partial['review'].update(calls_logged=['10', '11', '12'], stage_outcomes={
            'calls': {'state': 'partial', 'verified': True}},
            recap=[dict(kind='calls', actor='workbench', verified=True, title='Logged 3 calls',
                        detail='Three claimed', receipt=name, count=3)])
        for _ in range(2):
            s.import_packet({'review_execution': partial})
        reader = wb.Store(self.root, 'personal')
        view = reader.state()
        self.assertEqual(reader.progress_path.read_bytes(), previous)
        self.assertEqual(view['weekly_suggestions']['items'][0]['status'], 'adopted')
        self.assertEqual(view['time_savings']['all_time']['estimated_tasks'], 1)
        self.assertEqual(sorted(r['id'] for r in view['morning_plan']['internal']
                                if r['id'] in ('new', 'existing')), ['existing', 'new'])
        report, quiet = wb.daily_recap.execution_history(reader.folder, 'UTC')
        self.assertTrue(report['partial'])
        self.assertEqual(report['cards'][0]['count'], 2)
        self.assertEqual(report['estimated_minutes'], 20)
        self.assertFalse(quiet['cards'])

    def test_eligibility_agrees_across_personal_feedback_and_usage(self):
        rows = [{'id': 'check', 'synthetic': True}, {'id': 'demo-coverage:event'},
                {'id': 'proposal', 'completion_kind': 'accept_recommendation'}]
        self.store.import_packet({'tasks': rows})
        progress = self.store.progress({'task_ids': [r['id'] for r in rows], 'done': True})
        at = datetime.now(timezone.utc)
        self.assertIn('time_savings', progress['tasks']['demo-coverage:event'])
        progress['tasks']['future'] = dict(progress['tasks']['demo-coverage:event'],
                                           updated_at=(at + timedelta(hours=1)).isoformat())
        self.assertEqual(wb.savings_summary(progress, now=at)['all_time']['estimated_tasks'], 1)
        self.assertEqual(wb.product_feedback.counts(self.store.folder, progress, at, 'UTC')['tasks_marked_done'], 1)
        report = wb.operations.usage_report(self.store.folder, progress, '0.1.0', observed=at)
        self.assertEqual(report['tasks_completed_user_reported'], 1)

    def test_scoped_progress_http_receipt_matches_ledger_and_excludes_unrelated_work(self):
        import threading
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        s = self.store
        wb.atomic_json(self.root / 'app/usage-collector.json', {})
        s.import_packet({'tasks': [{'id': 'a', 'title': 'One'}, {'id': 'b', 'title': 'Two'}]})
        s.progress({'note': 'Unrelated note'})
        s.progress({'task_id': 'orientation-customer-work', 'done': True})
        http = wb.ThreadingHTTPServer(('127.0.0.1', 0), wb.Handler)
        http.store = s
        worker = threading.Thread(target=http.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        worker.start()
        base = 'http://127.0.0.1:' + str(http.server_address[1]) + '/api/progress?mode=personal'
        def post(query, body):
            with urlopen(Request(base + query, data=json.dumps(body).encode()), timeout=5) as response:
                return json.load(response)
        try:
            before = s.progress_path.read_bytes()
            for query in ['&receipt=invalid', '&receipt=tasks', '&receipt=tasks&receipt=tasks']:
                with self.assertRaises(HTTPError) as error:
                    post(query, {'note': 'no task id'})
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
                self.assertEqual(before, s.progress_path.read_bytes())
            receipt = post('&receipt=tasks', {'task_ids': ['a', 'b'], 'done': True})
            saved = wb.read_json(s.progress_path)
            self.assertEqual(receipt, {'revision': saved['revision'],
                                       'tasks': {k: saved['tasks'][k] for k in ['a', 'b']}})
            full = post('', {'task_id': 'a', 'done': True})
            self.assertEqual(full, wb.read_json(s.progress_path))
            self.assertEqual(full['updates'][0]['text'], 'Unrelated note')
        finally:
            http.shutdown()
            http.server_close()
            worker.join()

    def test_delegated_receipt_keeps_every_group_member_and_proof(self):
        s = self.store
        s.import_packet({'tasks': [{'id': 'one'}, {'id': 'two'}]})
        row = {'task_id': 'group', 'return_card': {'task_ids': ['one', 'two']},
               'status': 'running', 'run': 'local'}
        wb.atomic_json(s.folder / wb.delegation_queue.FILE, {'version': 1, 'items': {'group': row}})
        result = {'summary': 'Verified work', 'url': 'https://example.test/receipt'}
        receipt = s.progress({'task_id': 'group', 'done': True, 'delegation_run': 'local',
                              'handoff_result': result}, receipt=True)
        self.assertEqual(set(receipt['tasks']), {'one', 'two'})
        for record in receipt['tasks'].values():
            self.assertEqual(record['handoff_result'], result)
            self.assertEqual(record['provenance'], 'verified_delegation')


if __name__ == "__main__":
    unittest.main()
