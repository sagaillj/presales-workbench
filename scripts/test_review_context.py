"""The small review index cannot stand in for the evidence behind it."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from review_context import context, review_budget


class ReviewContext(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_unknown_and_damaged_trace_stay_unavailable(self):
        with self.assertRaises(ValueError):
            context(self.folder, '../other')
        self.assertEqual(context(self.folder, 'unknown')['state'], 'unavailable')
        self.assertFalse(list(self.folder.iterdir()))
        path = self.folder / 'review-trace.sqlite3'
        path.write_bytes(b'broken')
        self.assertEqual(context(self.folder, 'unknown')['state'], 'unavailable')
        self.assertEqual(path.read_bytes(), b'broken')

    def test_stale_active_lease_before_collection_is_read_only(self):
        import sqlite3
        from contextlib import closing
        review_budget.receipt(self.folder, 'start', 'stale', now=100)
        with closing(sqlite3.connect(self.folder / 'codex-usage.sqlite3')) as db:
            db.execute('CREATE TABLE daily_runs(run_id TEXT, state TEXT, expires_at TEXT, finished_at TEXT)')
            db.execute("INSERT INTO daily_runs VALUES('stale','active','1970-01-01T00:11:40+00:00',NULL)")
            db.commit()
            self.assertEqual(context(self.folder, 'stale', now=700)['state'], 'running')
            self.assertEqual(context(self.folder, 'stale', now=801)['state'], 'usage_lease_expired')
            self.assertEqual(db.execute('SELECT state FROM daily_runs').fetchone()[0], 'active')

    def test_no_body_leaks_and_no_writes_or_inferred_coverage(self):
        def trace(action, now, **fields):
            return review_budget.receipt(self.folder, action, 'daily-1', now=now, **fields)
        trace('start', 100)
        query = dict(route='connector', kind='read', lane='slack')
        first = trace('open', 110, **query)['ticket']
        trace('finish', 115, ticket=first, state='blocked')
        last = trace('open', 120, **query)['ticket']
        files = self.folder / 'review-executions' / 'pending'
        files.mkdir(parents=True)
        def receipt(run):
            data = json.dumps({'schema_version': 1, 'run': {'run_id': run},
                               'review': {'run_id': run, 'detail': 'private text'}}, sort_keys=True)
            path = files / (hashlib.sha256(data.encode()).hexdigest() + '.json')
            path.write_text(data)
            return path
        receipt('daily-2')
        good = receipt('daily-1')
        (files / ('0' * 64 + '.json')).write_bytes(good.read_bytes())
        (self.folder / 'cursor.json').write_text('private cursor')
        def snapshot():
            return {p: p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        before = snapshot()
        self.assertEqual(context(self.folder, 'daily-2', now=121)['state'], 'unavailable')
        index = context(self.folder, 'daily-1', now=121)
        self.assertEqual(index['source_coverage'], 'unknown')
        self.assertEqual(index['lanes']['slack'], dict(reads=2, open=1, issues=2, last_ticket=last, last_issue_ticket=last))
        self.assertEqual(index['recent_receipts'], [good.relative_to(self.folder).as_posix()])
        self.assertNotIn('private', str(index))
        self.assertEqual(context(self.folder, 'daily-1', now=1901)['state'], 'deadline_expired')
        self.assertEqual(before, snapshot())
        trace('finish', 130, ticket=last, state='completed')
        trace('close', 135, state='partial')
        closed = context(self.folder, 'daily-1', now=140)
        self.assertEqual(closed['state'], 'partial')
        self.assertEqual(closed['lanes']['slack']['last_issue_ticket'], first)
        self.assertEqual(closed['lanes']['slack']['open'], 0)
        self.assertIn('Do not resume', closed['next'])


if __name__ == '__main__':
    unittest.main()
