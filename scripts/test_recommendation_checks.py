"""Paired positives and counterexamples for both editions, with synthetic data only."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'app'),str(ROOT),str(ROOT/'scripts')]
import private_review
import recommendation_checks as check
import state_import
import task_freshness
import technical_win
import test_deal_dossiers as deals
import test_import_history as history
import test_private_brief as briefs
import test_signal_pilot as pilot
from usage_reporting import save

NOW=datetime.now(timezone.utc)
AT=NOW.isoformat()
LINK=deals.URL+'123'
ACTION='Test a split order in the sandbox before Friday.'
REQUEST={'person':'A buyer','quote':'Can you show us a split order?','url':LINK,'date':AT}


def example(**updates):
    brief=dict(task_id='prep',as_of=AT,requests=[REQUEST],facts=['Two warehouses'],recommended_answer=ACTION)
    brief.update(updates)
    return {'profile':{'identity':{'email':deals.OWNER,'verified':True},'hubspot':{'portal_id':'32'}},
            'tasks':[{'id':'prep','deal_id':'123'}],
            'communications':{'items':[{'id':'reply','task_id':'prep','draft_text':'Preserve user wording'}]},
            'task_briefs':{'items':{'prep':brief}},
            'morning_plan':{'priorities':[{'task_id':'prep','title':'Review request'}]}}


class Checks(unittest.TestCase):
    def fixture(self,kind):
        t=kind()
        t.setUp()
        self.addCleanup(t.doCleanups)
        return t

    def disposition(self,state,show):
        view=deepcopy(state)
        check.project(view,now=NOW)
        row,=view['morning_plan']['priorities']
        self.assertIs(bool(row.get('advice_withheld')),not show)
        brief=view['task_briefs']['items']['prep']
        self.assertIs('recommended_answer' in brief,show)
        self.assertEqual(brief['facts'],state['task_briefs']['items']['prep']['facts'])
        self.assertEqual(brief['requests'],state['task_briefs']['items']['prep']['requests'])
        self.assertEqual(view['communications'],state['communications'])
        return view

    def test_one_current_request_does_not_need_three_examples(self):
        for action in (ACTION,'Follow up with a sample API payload.','Review the mapping with the architect.',
                       'No action on SSO. Verify the separate sandbox requirement.'):
            self.disposition(example(recommended_answer=action,sources=[{'url':'https://vendor.example/guide'}]),True)

    def test_filler_and_newer_or_mismatched_sources_preserve_request(self):
        for change in [dict(as_of=None),dict(as_of=(NOW-timedelta(days=1)).isoformat()),dict(as_of='tomorrow'),
                       dict(as_of=(NOW+timedelta(seconds=1)).isoformat()),dict(latest_context_checked=False),
                       dict(owner_email='other@example.test'),dict(task_id='other'),dict(coverage='partial'),
                       dict(latest_reply_at=(NOW+timedelta(seconds=1)).isoformat()),dict(contradicted=True),
                       dict(source_url=deals.URL+'456'),dict(source_url=LINK.replace('/32/','/54/')),
                       dict(requests=[dict(REQUEST,url='https://app.hubspot.com.evil.invalid/123')]),
                       dict(requests=[dict(REQUEST,url=LINK+'?access_token=private')]),
                       dict(requests=[dict(REQUEST,verified=False)]),dict(recommended_answer='Check in.'),
                       dict(recommended_answer='Follow up with the rep for an update.')]:
            with self.subTest(change=change):
                self.disposition(example(**change),False)

    def test_canonical_task_and_duplicate_plan_views_cannot_revive_stale_advice(self):
        state=example()
        state['morning_plan']['deal_work']=[dict(task_id='prep',recommendation=ACTION)]
        state['tasks'][0]['superseded']=True
        actual=self.disposition(state,False)
        self.assertNotIn('recommendation',actual['morning_plan']['deal_work'][0])
        state['tasks'][0].pop('superseded')
        state['communications']['items'][0]['scope_changed']=True
        self.disposition(state,False)

    def test_sparse_refresh_holds_old_advice_until_actually_rechecked(self):
        source=example(as_of=(NOW-timedelta(hours=5)).isoformat())
        packet=lambda **x:{'task_briefs':{'items':{'prep':x}}}
        merged=state_import.merge(source,packet(as_of=AT,requests=[dict(REQUEST,quote='Our scope changed.')]))
        self.disposition(merged,False)
        self.assertEqual(merged['task_briefs']['items']['prep']['recommended_answer'],ACTION)
        self.disposition(state_import.merge(merged,packet(as_of=AT,recommended_answer=ACTION)),True)
        self.disposition(state_import.merge(source,packet(display_order=2)),True)
        stale=state_import.merge(merged,packet(as_of=(NOW-timedelta(minutes=30)).isoformat(),recommended_answer=ACTION))
        self.disposition(stale,False)
        legacy=example(as_of=None)
        self.assertEqual(state_import.merge(legacy,legacy),legacy)

    def test_personal_store_source_outage_and_recovery_never_rewrites_work(self):
        t=self.fixture(history.ImportHistoryTests)
        packet=example(as_of=(NOW-timedelta(minutes=2)).isoformat())
        packet.pop('communications')
        save(t.store.profile_path,packet.pop('profile'))
        t.put(packet)
        before=t.store.state_path.read_bytes()
        task_freshness.record(t.store.folder,[dict(task_id='prep',decision='source_unavailable',source=LINK,
                               checked_at=AT,reason='Report still loading')],now=NOW)
        view=t.store.state()
        self.assertNotIn('recommended_answer',view['task_briefs']['items']['prep'])
        self.assertEqual(t.store.state_path.read_bytes(),before)
        self.assertTrue(any(x.get('task_id')=='prep' for x in view['morning_plan']['priorities']))
        fresh=datetime.now(timezone.utc).isoformat()
        t.put({'task_briefs':{'items':{'prep':dict(as_of=fresh,recommended_answer=ACTION)}}})
        self.assertEqual(t.store.state()['task_briefs']['items']['prep']['recommended_answer'],ACTION)

    def test_assignment_refresh_does_not_refresh_recommendations(self):
        t=self.fixture(deals.DossierTest)
        t.update()
        self.assertTrue(t.deals()[0]['precedent'])
        t.scan(48)
        stale,=t.deals(49)
        self.assertFalse(stale['precedent'] or stale['ask'] or stale['next_step'] or stale['blocker'])
        self.assertEqual(stale['se_work'],t.deal['se_work'])

    def test_unavailable_backup_does_not_hide_a_real_commitment(self):
        t=self.fixture(deals.DossierTest)
        url='https://calendar.google.com/calendar/event?eid=abc123'
        event=dict(owner_email=deals.OWNER,verified=True,kind='meeting',summary='Pilot',id='A',
                   at=(t.now+timedelta(days=1)).isoformat(),source_url=url,
                   backup=dict(email='pat@example.test',name='Pat',verified=True,available=True,eligible=True,
                               out_of_office=True,checked_at=t.stamp,source_url=url))
        t.update(deals=[dict(t.deal,commitments=[event],demo_declined=True)])
        item,=t.deals()
        self.assertIsNone(item['precedent'])
        self.assertNotIn('backup',item['commitments'][0])
        self.assertEqual(item['next_step'],t.deal['next_step'])

    def test_resolved_topic_cannot_be_reopened_at_same_time(self):
        t=self.fixture(briefs.PrivateBrief)
        topic=briefs.topic(kind='friction')
        t.ingest(observations=[topic])
        self.assertEqual(len(t.brief()['topics']),1)
        t.ingest(observations=[dict(topic,status='resolved')])
        t.ingest(observations=[topic])
        self.assertFalse(t.brief())
        t.ingest(observations=[dict(topic,at=briefs.NOW.isoformat())])
        self.assertEqual(len(t.brief()['topics']),1)
        self.assertFalse(t.brief([briefs.deal(1,ask='Follow up with the rep.')])['deals'])

    def test_acceptance_and_repeated_build_advice_do_not_coexist(self):
        case=self.fixture(pilot.Signals)
        t=case.t
        t.update(deals=[dict(t.deal,next_step='Repeat the demo.')])
        case.mode('preview')
        case.row.update(required_count=1,criteria=[case.done])
        technical_win.capture(t.root,t.profile,case.packet,now=t.now)
        row,=private_review.view(t.root,'ic','work',now=t.now)['deals']
        self.assertEqual(row['technical']['accepted'],1)
        self.assertFalse(row['precedent'] or row['next_step'])
        self.assertEqual(row['se_work'],t.deal['se_work'])

    def test_keep_a_known_blocker_without_a_made_up_next_step(self):
        case=self.fixture(pilot.Signals)
        t=case.t
        case.mode('preview')
        case.open['next_test']='Check in'
        technical_win.capture(t.root,t.profile,case.packet,now=t.now)
        item,=case.get('pipeline')['pipeline']
        self.assertEqual(item['criteria'][0]['state'],'blocked')
        self.assertFalse(item['criteria'][0]['next_test'])
        case.done['evidence']='Buyer has not yet approved this catalog.'
        t.now+=timedelta(minutes=1)
        case.row['checked_at']=t.now.isoformat()
        technical_win.capture(t.root,t.profile,case.packet,now=t.now)
        self.assertFalse(case.get('pipeline')['pipeline'])


if __name__=='__main__':
    unittest.main()
