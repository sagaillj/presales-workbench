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
    def test_count_attempts_once_across_three_lanes_and_mixed_cost_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'workspace'
            def write(rel,body):
                name=root/rel
                name.parent.mkdir(parents=True,exist_ok=True)
                name.write_text(json.dumps(body))
            owner='worker@example.test'
            profile={'identity':{'verified':True,'email':owner},
                     'edition':{'email':owner,'edition':'ic','observed_at':MODULE.datetime.now(MODULE.ZONE).isoformat(),
                               'verified':True,'source_url':'https://app.slack.com/team/U12345678'},
                     'schedules':{'enabled':True,'state':'verified','timezone_verified':True,
                     'timezone':'America/Denver','recurring_requested':True,
                     'light':{'enabled':True,'local_polling':True},
                     'authorization':{'local_polling':True,'state':'chat_authorization_recorded','owner':owner},
                     'jobs':[{'kind':'daily','readback':{'status':'ACTIVE'}}]}}
            write('profile.json',profile)
            row={'finished_at':'2026-12-11T18:00:00Z','state':'checked','model_started':True,
                 'reported_cost_usd':0.03,'tokens':{'totalTokens':4}}
            hourly={**row,'manager_one_on_ones':{'turn':'completed','reported_cost_usd':0.02,
                                                  'tokens':{'totalTokens':6}}}
            hourly['totals']=MODULE.totals(hourly)
            write('personal/hourly-comms/2026-12-11/0900.json',hourly)
            write('personal/slack-polls/2026-12-11/0905.json',{**row,'prior_attempt':row})
            write('personal/deal-intake-usage/2026-12-11/example.json',
                  {'attempted':True,'turn':'interrupted','tokens':{'totalTokens':3}})
            date=MODULE.date(2026,12,11)
            result=MODULE.week(root,date,date)
            self.assertEqual(result['expected_hourly_slots'],8)
            self.assertEqual(result['finished_hourly_slots'],1)
            self.assertEqual(result['timezone'],'America/Denver')
            aggregate=result['daytime_totals']
            self.assertEqual(aggregate['model_turns'],5)
            self.assertEqual(aggregate['unknown_cost_turns'],1)
            self.assertIsNone(aggregate['reported_cost_usd'])
            self.assertEqual(aggregate['known_reported_cost_usd'],0.11)
            self.assertEqual(aggregate['tokens']['totalTokens'],21)
            self.assertEqual(result['slack_polls']['slots'],1)
            profile['schedules']['light']['enabled']=False
            write('profile.json',profile)
            changed=MODULE.week(root,date,date)
            self.assertEqual(changed['expected_hourly_slots'],0)
            self.assertEqual(changed['daytime_totals'],aggregate)
            profile['schedules']['light']={'enabled':True,'local_times':['10:30']}
            write('profile.json',profile)
            self.assertEqual(MODULE.week(root,date,date)['schedule_times'],['10:30'])

if __name__=='__main__': unittest.main()
