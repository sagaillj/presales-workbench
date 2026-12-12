"""Regression: settled exclusions must clear stale hourly ready observations."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('hourly_week', HERE/'workbench-hourly-week.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class ExclusionTest(unittest.TestCase):
    def result(self, *, fingerprint='source-v1', calendar='event', reason='No substantive business call',
               outcome='excluded'):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory); folder=base/'workspace'
            def put(path, data):
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(data))
            put(folder/'operating-preferences.json', {'daytime_communications_review':{'times':['13:00']}})
            put(folder/'hourly-comms/2026-12-11/1300.json', {'finished_at':'2026-12-11T18:00:00Z','calendar':{'state':'checked','ready':[{'calendar_id':'event','start':'2026-12-10T12:00:00-05:00','meeting_id':'meeting','fingerprint':'source-v1'}]}})
            put(base/'call-audit-incremental/source-results.json', {'results':{'meeting':{'outcome':outcome,'fingerprint':fingerprint,'calendar_id':calendar,'reason':reason,'call_id':'call','deal_id':'deal'}}})
            return MODULE.week(folder, MODULE.date(2026,12,11), MODULE.date(2026,12,11))
    def test_matching_exclusion_clears_ready(self):
        result=self.result()
        self.assertEqual(result['calls_to_reconcile'],[])
        self.assertEqual(result['call_dispositions'],{'excluded_after_observation':1})
    def test_changed_fingerprint_stays_pending(self):
        self.assertEqual(len(self.result(fingerprint='source-v2')['calls_to_reconcile']),1)
    def test_wrong_occurrence_stays_pending(self):
        self.assertEqual(len(self.result(calendar='other')['calls_to_reconcile']),1)
    def test_missing_reason_stays_pending(self):
        self.assertEqual(len(self.result(reason='')['calls_to_reconcile']),1)
        self.assertEqual(len(self.result(reason='  ')['calls_to_reconcile']),1)
    def test_verification_requires_the_same_occurrence(self):
        self.assertEqual(self.result(outcome='verified')['call_dispositions'], {'verified_after_observation': 1})
        self.assertEqual(self.result(outcome='verified', calendar='other')['call_dispositions'], {'ready': 1})
if __name__=='__main__': unittest.main()
