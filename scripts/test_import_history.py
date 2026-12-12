"""Exercise incremental imports in a disposable personal workspace, without connectors."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import workbench
from state_import import merge

EARLY = '2026-12-01T08:00:00-05:00'
LATE = '2026-12-01T13:05:00Z'


class ImportHistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        shutil.copytree(ROOT / 'examples', root / 'examples')
        shutil.copy(ROOT / 'profile.example.json', root)
        self.store = workbench.Store(root, 'personal')
        self.put = self.store.import_packet

    def saved(self):
        return json.loads(self.store.state_path.read_text())

    def assert_rejected(self, packet):
        before = self.store.state_path.read_bytes()
        previous = set((self.store.folder / 'imports').glob('*.json'))
        with self.assertRaises(ValueError):
            self.put({'tasks': [{'id': 'never-committed'}], **packet})
        self.assertEqual(before, self.store.state_path.read_bytes())
        self.assertEqual(previous, set((self.store.folder / 'imports').glob('*.json')))

    def test_bad_history_or_brief_cannot_break_next_read(self):
        self.put({'morning_plan': {'internal': [{'id': 'a', 'title': 'Confirm'}]}})
        for collection in ('task_history', 'task_briefs'):
            for items in (None, [], {'': {}}, {'a': None}, {'a': []}, {'a': 'pending'}, {'a': {'task_id': 'b'}}):
                with self.subTest(collection=collection, items=items):
                    self.assert_rejected({collection: {'items': items}})
            self.put({collection: {'items': {'a': {'added_at': EARLY}}}})
            self.put({collection: {'items': {'a': {'title': 'Updated'}, 'b': {}}}})
            self.assertEqual(self.store.state()[collection]['items']['a'], {'added_at': EARLY, 'title': 'Updated'})

    def test_older_null_history_is_ignored_on_read_and_left_on_disk(self):
        self.put({'morning_plan': {'internal': [{'id':'a'}, {'id':'b'}]}})
        state = self.saved()
        state['task_history'] = {'items': {'a': None, 'b': {'added_at': '2000-01-01T00:00:00Z'}}}
        state['morning_plan']['internal'].append({'title': 'Old unidentified card'})
        workbench.atomic_json(self.store.state_path, state)
        before = self.store.state_path.read_bytes()
        due = {row['task_id'] for row in self.store.state()['task_rechecks_due']}
        self.assertNotIn('a', due)
        self.assertIn('b', due)
        self.assertEqual(before, self.store.state_path.read_bytes())

    def test_user_decisions_survive_reproposal_and_unrelated_updates(self):
        self.put({'weekly_suggestions': {'items': [
            {'id': ident, 'status':'proposed', 'title': ident} for ident in ('one','two','three')]}})
        self.store.suggestion({'id':'one', 'action':'done'})
        self.store.suggestion({'id':'two', 'action':'adopt'})
        original = self.saved()['weekly_suggestions']['items']
        self.assertEqual([row['status'] for row in original], ['done','adopted','proposed'])
        self.put({'weekly_suggestions': {'items': [
            {'id': ident, 'status':'proposed', 'title':'New title', 'decided_at': None}
            for ident in ('one','two','four')]}})
        self.assertEqual(self.saved()['weekly_suggestions']['items'][:3], original)
        self.assertEqual(self.saved()['weekly_suggestions']['items'][3]['id'], 'four')
        self.assert_rejected({'weekly_suggestions': {'items':[{'id':'one'}, {'id':'one'}]}})

    def test_newest_event_wins_across_retries_and_cancellation(self):
        event = {'id':'meeting', 'verified_at':EARLY, 'status':'scheduled', 'user_joining_verified':True}
        cancelled = {'id':'meeting', 'verified_at':LATE, 'status':'cancelled'}
        other = {'id':'unrelated', 'verified_at':EARLY}
        self.put({'demo_calendar': {'events': [other, event]}})
        for changes in ([cancelled, event, cancelled], [event], {'meeting':event}):
            self.put({'demo_calendar': {'events': changes}})
            self.assertEqual(self.saved()['demo_calendar']['events'], [other, cancelled])
        for invalid in ([{**cancelled,'status':'scheduled'}], [{'id':'new'}],
                        [{'verified_at':LATE}], [{'id':'meeting','verified_at':'2026-12-11T17:00:00'}], [None]):
            self.assert_rejected({'demo_calendar': {'events': invalid}})

    def test_calendar_map_remains_a_map_on_list_update(self):
        self.put({'demo_calendar': {'events': {'slot': {'id':'meeting','verified_at':EARLY}}}})
        self.put({'demo_calendar': {'events': [{'id':'new','verified_at':LATE},
                                              {'id':'meeting','verified_at':LATE}]}})
        saved = self.saved()['demo_calendar']['events']
        self.assertEqual(set(saved), {'slot','new'})
        self.assertEqual(saved['slot']['verified_at'], LATE)
        self.assert_rejected({'demo_calendar': {'events': {'slot': {'id':'other','verified_at':EARLY}}}})

    def test_conflicting_task_ids_are_rejected_in_every_lane(self):
        conflict = {'id':'task','task_id':'different'}
        for lane in ('tasks','internal_work'):
            with self.subTest(lane=lane):
                self.assert_rejected({lane:[conflict]})
        for lane in ('internal','priorities','deal_work','first_touchpoints'):
            with self.subTest(lane=lane):
                self.assert_rejected({'morning_plan': {lane:[conflict]}})

    def test_sparse_group_changes_cannot_corrupt_retirement(self):
        group = {'task_id':'group', 'task_ids':['a','b'], 'topics':[{'id':'a'}, {'task_id':'b'}]}
        self.put({'morning_plan': {'priorities':[group]}})
        for changes in [{'task_ids':['a',' b']}, {'task_ids':['a','c']}, {'topics':None}, {'topics':'a'},
                        {'topics':[None]}, {'topics':[{'task_id':'x'}]}, {'topics':[{'task_id':[]}]},
                        {'topics':[{'id':'a','task_id':'b'}]}, {'topics':[{'id':'a'},{'task_id':'a'}]}]:
            with self.subTest(changes=changes):
                self.assert_rejected({'morning_plan': {'priorities':[{'task_id':'group', **changes}]}})

    def test_queue_accepts_key_or_id_and_rejects_ambiguous_links(self):
        self.put({'queue': {'items':[{'key':'A','name':'Alpha'}, {'id':2}]}})
        self.put({'queue': {'items':[{'key':'A','id':1},{'id':2,'key':'B'}]}})
        self.put({'queue': {'items':[{'id':1,'verified':True},{'key':'B','name':'Beta'}]}})
        self.assertEqual(self.saved()['queue']['items'], [
            {'key':'A','id':1,'name':'Alpha','verified':True}, {'key':'B','id':2,'name':'Beta'}])
        for rows in ([{'id':2,'key':'A'}], [{'key':'A'}, {'id':1}], [{'key':'A','id':3}], [{}], [None]):
            self.assert_rejected({'queue': {'items': rows}})

    def test_shipped_examples_round_trip_without_fabricated_ids(self):
        for name in ('demo-state', 'empty-state', 'import-packet'):
            sample = json.loads((ROOT / 'examples' / (name + '.json')).read_text())
            self.assertEqual(merge({}, sample), sample)
            self.assertEqual(merge(sample, sample), sample)

    def test_additional_coaching_evidence_preserves_legacy_rows(self):
        demo = json.loads((ROOT / 'examples/demo-state.json').read_text())['coaching']
        self.put({'coaching':demo})
        last = demo['weekly_reviews'][-1]
        additions = {'feedback':[{'id':'fresh','text':'Additional evidence'},
                                 {'received_date':'2026-11-02','text':'Different feedback'}],
                     'weekly_reviews':[{'week_end':last['week_end'],'headline':'Revised'}]}
        self.put({'coaching':additions})
        self.put({'coaching':additions})
        saved = self.saved()['coaching']
        self.assertEqual(saved['feedback'], demo['feedback'] + additions['feedback'])
        self.assertEqual(saved['weekly_reviews'], [*demo['weekly_reviews'][:-1], {**last,'headline':'Revised'}])
        for field in ('weekly_reviews','feedback'):
            self.assert_rejected({'coaching':{field:[{'text':'No identity'}]}})
            self.assert_rejected({'coaching':{field:[demo[field][0],demo[field][0]]}})


if __name__ == '__main__':
    unittest.main()
