from datetime import datetime,timedelta,timezone
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import workbench
from one_on_one_actions import display, import_rows

OWNER='manager@example.test'
SOURCE='https://calendar.google.com/calendar/event?eid=verified'
NOW=datetime.now(timezone.utc)
ID={'email':OWNER,'verified':True,'name':'Fixture Manager'}


def row(**fields):
    return {'verified':True,'source_id':'session:commitment','source_url':SOURCE,
            'title':'Prepare the research agreed in the 1:1','assignee_email':OWNER,'owner_name':'Fixture Manager',
            'speaker':'Fixture Manager','offset':'12:15','excerpt':'I will review the research before the 1:1.',
            'observed_at':(NOW-timedelta(minutes=1)).isoformat(),'visibility':'shared',**fields}


def packet(*entries):
    return {'owner_email':OWNER,'verified':True,'commitments':list(entries)}


class OneOnOneActions(unittest.TestCase):
    def test_exact_owner_only_and_no_duplicate_for_existing_action(self):
        item=row()
        task=import_rows(packet(item),ID,{})[0]
        self.assertEqual(task['work_scope'],'internal')
        self.assertFalse(import_rows(packet(item),ID,{task['id']:task}))
        self.assertFalse(import_rows(packet(row(task_id='existing')) ,ID,{'existing':{}}))
        with self.assertRaises(ValueError):
            import_rows(packet(row(assignee_email='someone@example.test')),ID,{})
        with self.assertRaises(ValueError):
            import_rows(packet(row(verified=False)),ID,{})

    def test_normal_store_progress_updates_the_meeting_record(self):
        with tempfile.TemporaryDirectory() as destination:
            root=Path(destination)
            (root/'app').symlink_to(ROOT/'app',target_is_directory=True)
            (root/'examples').symlink_to(ROOT/'examples',target_is_directory=True)
            (root/'profile.example.json').symlink_to(ROOT/'profile.example.json')
            (root/'workspace').mkdir()
            configuration=json.loads((root/'profile.example.json').read_text())
            configuration.update(mode='personal',identity=ID)
            (root/'workspace/profile.json').write_text(json.dumps(configuration))
            store=workbench.Store(root,'personal')
            task=row(work_scope='customer',deal_url='https://app.hubspot.com/contacts/53/record/0-3/123')
            self.assertEqual(store.import_one_on_one_actions(packet(task))['added'],1)
            self.assertEqual(store.import_one_on_one_actions(packet(task))['added'],0)
            persisted=json.loads(store.state_path.read_text())
            result=next(task for task in persisted['morning_plan']['priorities']
                        if task.get('type')=='one_on_one_commitment')
            self.assertEqual(result['deal_id'],'123')
            record=row(task_id=result['id'])
            updated=store.progress({'task_id':result['id'],'done':True})
            self.assertEqual(display([record],updated,observer=OWNER)[0]['status'],'Done')
            self.assertEqual(display([record],updated,observer='other@example.test')[0]['status'],'Owner status unavailable')
            reversed_=store.progress({'task_id':result['id'],'done':False})
            self.assertEqual(display([record],reversed_,observer=OWNER)[0]['status'],'Open')


if __name__=='__main__':
    unittest.main()
