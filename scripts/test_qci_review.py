"""Owner-specific QCI evidence, readback and private review regression tests."""
from datetime import datetime, date, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import feature_execution
import hourly_qci
import qci_review as qci
from usage_reporting import read, save


NOW=datetime(2026,12,13,19,tzinfo=timezone.utc)
OWNER='se@example.test'
URL='https://example.slack.com/archives/C001/p123456'
FRIDAY=date(2026,12,11)


def row(**changes):
    return {**dict(kind='contribution',owner_email=OWNER,project_id='guide',title='Guide',
                   action='I created the onboarding guide',beneficiary='New SEs',attributed=True,
                   scope='expanded',scope_basis='Cross-team project',at='2026-12-11T12:00:00Z',
                   source_url=URL,author='Colleague',excerpt='PRIVATE source passage',
                   relevance='Enabled new joiners'), **changes}


class QCI(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.folder=self.root/'workspace/personal'
        self.profile=dict(mode='personal',identity=dict(verified=True,email=OWNER,title='Solutions Engineer'),
                          schedules=dict(timezone='America/New_York',authorization={'state':'chat_authorization_recorded'}),
                          read_requests={'slack':dict(requested=True,status='approved')})
        save(self.folder.parent/'profile.json', self.profile)

    def capture(self,*rows):
        packet=dict(owner_email=OWNER,qci_evidence=list(rows))
        return qci.capture(self.root,self.profile,packet,now=NOW)

    def summary(self,period='quarter',now=NOW):
        return qci.summary(self.root,self.profile,period=period,now=now)

    def weekly(self,end=FRIDAY):
        return qci.weekly(self.root,self.profile,end,now=NOW)

    def receipt(self,artifact, **updates):
        body=dict(feature_id='weekly_qci_reviews',run_id='weekly',feature_revision=0,
                  checked=1,saved=1,started_at=NOW.isoformat(),finished_at=NOW.isoformat(),
                  state='completed',reason='none',evidence_path=artifact['evidence_path'])
        with patch.object(feature_execution.ops,'now',return_value=NOW):
            return feature_execution.record(self.folder,{**body,**updates})

    def test_one_project_many_events_no_double_credit_or_invented_outcome(self):
        first=row(outcome='Two teams adopted the guide',outcome_verified=True)
        later=row(at='2026-12-11T18:00:00Z',action='I trained new SEs',outcome='Saved 200 hours')
        other=row(project_id='mentoring',title='Mentoring',scope_basis='')
        self.assertEqual(self.capture(first,later,other)['changed'],3)
        self.assertEqual(self.capture(first,later,other)['changed'],0)
        result=self.summary()
        self.assertEqual([i['count'] for i in result['initiatives']],[2,1])
        self.assertEqual(result['initiatives'][1]['scope'],'unknown')
        self.assertIn('I trained new SEs',result['draft'])
        self.assertIn('Two teams adopted',result['draft'])
        self.assertNotIn('Saved 200',result['draft'])
        self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertEqual(self.summary(None)['draft'],'')
        self.assertFalse((self.folder/'qci').exists())

    def test_recent_activity_across_quarter_boundary_and_corrected_outcome(self):
        self.capture(row(at='2026-12-10T09:00:00Z',outcome_verified=True,outcome='Used in three pilots'))
        self.capture(row(at='2026-12-11T09:00:00Z',outcome_verified=False))
        self.assertNotIn('three pilots',self.summary()['draft'])
        self.assertIn('Beyond my role',self.summary()['draft'])
        january=datetime(2027,1,2,12,tzinfo=timezone.utc)
        rows=[row(at='2026-12-31T21:00:00Z',outcome_verified=True,outcome='Used in two pilots'),
              row(kind='positive_feedback',at='2026-12-31T22:00:00Z')]
        qci.capture(self.root,self.profile,dict(owner_email=OWNER,qci_evidence=rows),now=january)
        preview=self.summary(None,january)
        self.assertFalse(preview['initiatives'])
        self.assertEqual(preview['recent_projects'][0]['outcome'],'Used in two pilots')
        self.assertEqual(preview['recent'][0]['text'],'Enabled new joiners')
        self.assertNotIn('PRIVATE',json.dumps(preview))

    def test_manager_own_work_separate_from_private_reports(self):
        self.profile['identity']['title']='SE Manager'
        save(self.folder/'private-coaching.json',{'team':'Sensitive report details'})
        self.capture(row(scope='core',scope_basis='Regular team coaching'))
        self.assertEqual(self.summary()['initiatives'][0]['scope'],'core')
        self.assertNotIn('Sensitive',json.dumps(self.summary()))
        for bad in [row(owner_email='report@example.test'),row(private_team_note=True),
                    row(attributed=False),row(action='The team completed the guide')]:
            with self.assertRaises(ValueError):
                self.capture(bad)
        self.profile['identity']['email']='report@example.test'
        self.assertFalse(self.summary()['has_evidence'])

    def test_source_gate_opt_out_and_invalid_links(self):
        for url in ['javascript:void(0)','https://evilslack.com/files/x','https://docs.google.com@evil.org/a',
                    'https://docs.google.com/document/d/x/edit','https://foo.slack.com:42/a']:
            with self.assertRaises(ValueError):
                self.capture(row(source_url=url))
        self.profile['read_requests']['qci']=dict(requested=True,status='approved')
        self.capture(row(source_url='https://docs.google.com/document/d/x/edit'))
        self.profile['read_requests']['qci']['requested']=False
        self.assertFalse(self.summary()['has_evidence'])
        for prefs in [{'modules':{'weekly_qci':False}},
                      {'automatic_features':{'features':{'weekly_qci_reviews':False}}}]:
            self.profile['preferences']=prefs
            self.assertEqual(self.summary(),{})
            with self.assertRaises(ValueError):
                self.capture(row())
        self.profile['preferences']={}
        self.profile['identity']['verified']=False
        self.assertEqual(self.summary(),{})

    def test_prior_year_and_quarter_use_owner_timezone(self):
        self.capture(row(at='2026-10-01T01:00:00Z'))
        self.assertFalse(self.summary()['has_evidence'])
        self.assertTrue(self.summary(None)['has_evidence'])
        self.assertEqual(self.summary('previous-quarter')['initiatives'][0]['date'],'2026-09-30')
        self.assertTrue(self.summary('year')['draft'])
        self.capture(row())
        january=datetime(2027,1,3,tzinfo=timezone.utc)
        self.assertTrue(self.summary(None,january)['has_evidence'])
        self.assertEqual(self.summary('previous-quarter',january)['start'],'2026-10-01')
        self.assertEqual(self.summary('previous-year',january)['initiatives'][0]['count'],2)
        self.assertFalse(self.summary('year',january)['draft'])

    def test_legacy_ids_and_edits_same_thread_feedback_and_goal(self):
        self.profile['qci']={'goals':['Discovery']}
        prior={k:v for k,v in row(kind='positive_feedback').items()
               if k in ('at','kind','source_url','excerpt','author','relevance')}
        key=sha256((URL+'|positive_feedback').encode()).hexdigest()
        save(self.folder/hourly_qci.FILE,dict(owner_email=OWNER,items={key:{**prior,'manual':'KEEP'}}))
        self.capture(prior,{**prior,'excerpt':'Second observation'},row(kind='goal_progress',goal_reference='Discovery'))
        ledger=read(self.folder/hourly_qci.FILE,{})
        self.assertEqual(ledger['items'][key]['manual'],'KEEP')
        self.assertEqual(len(ledger['items']),3)
        self.assertIn('I made progress on Discovery',self.summary()['draft'])
        self.assertIn('I received feedback from Colleague',self.summary()['draft'])
        self.assertNotIn('KEEP',self.summary()['draft'])

    def test_unmatched_goal_is_only_a_private_gap(self):
        self.capture(row(kind='goal_progress',goal_reference='Unsupported goal'))
        for goals in [[],['Discovery']]:
            self.profile['qci']={'goals':goals}
            draft=self.summary()['draft']
            self.assertNotIn('I made progress',draft)
            self.assertIn('Evidence to check',draft)
            self.assertIn(URL,draft)
            with self.assertRaises(ValueError):
                self.weekly()
        self.capture(row(kind='goal_progress',goal_reference='  discovery ',excerpt='Verified second example'))
        draft=self.summary()['draft']
        self.assertIn('I made progress on Discovery',draft)
        self.assertEqual(self.weekly()['examples'],1)

    def test_sensitive_query_and_fragment_are_never_exported(self):
        for suffix in ['?access_token=test','#id_token=example','?thread_ts=23&%74oken=fake',
                       '?api_key=fixture','?X-Amz-Signature=fixture']:
            with self.assertRaises(ValueError):
                self.capture(row(source_url=URL+suffix))
        self.capture(row(source_url=URL+'?thread_ts=123.45&cid=C123'))
        self.assertIn('thread_ts=123.45',self.summary()['draft'])

    def test_removing_a_grant_hides_saved_evidence_without_erasing_it(self):
        self.capture(row())
        request=self.profile['read_requests'].pop('slack')
        self.assertFalse(self.summary()['has_evidence'])
        with self.assertRaises(ValueError):
            self.weekly()
        self.profile['read_requests']['slack']=request
        self.assertTrue(self.summary()['has_evidence'])

    def test_verified_packet_counts_once_across_attempts(self):
        self.capture(row())
        packet=self.weekly()
        self.assertTrue(self.receipt(packet)['recorded'])
        self.assertTrue(self.receipt(packet)['duplicate'])
        for state in ('completed','partial'):
            with self.assertRaises(ValueError):
                self.receipt(packet,run_id='again',state=state)
        self.assertTrue(self.receipt(packet,run_id='again',state='not_due',saved=0,reason='not_due')['recorded'])

    def test_partial_claim_requires_verified_canonical_evidence(self):
        self.capture(row())
        packet=self.weekly()
        for path in [hourly_qci.FILE,'./'+packet['evidence_path']]:
            with self.assertRaises(ValueError):
                self.receipt(dict(evidence_path=path),state='partial',reason='source_coverage')
        self.assertTrue(self.receipt(packet,state='partial',reason='source_coverage')['recorded'])
        with self.assertRaises(ValueError):
            self.receipt(packet,run_id='again')

    def test_weekly_packet_index_and_meaningful_receipt(self):
        self.capture(row())
        first=self.weekly()
        self.assertFalse(self.weekly()['changed'])
        path=self.folder/first['evidence_path']
        packet=read(path,{})
        week=packet['coaching']['weekly_reviews'][0]
        self.assertEqual(week['highlights'][0]['source_url'],URL)
        self.assertNotIn('PRIVATE',json.dumps(packet))
        save(path,{**packet,'manual':'KEEP'})
        with self.assertRaises(ValueError): self.receipt(first)
        with self.assertRaises(ValueError): self.weekly()
        self.assertEqual(read(path,{})['manual'],'KEEP')
        self.capture(row(project_id='training'))
        current=self.weekly()
        self.assertTrue(current['changed'])
        self.assertTrue(self.receipt(current)['recorded'])
        self.assertTrue(self.receipt(current)['duplicate'])
        save(path.parent/'index.json',{})
        with self.assertRaises(ValueError): self.receipt(current,run_id='retry')
        self.assertFalse((self.folder/'state.json').exists())

    def test_development_and_conflicting_actions(self):
        with self.assertRaises(ValueError):
            self.capture(row(),row(action='I delivered an incompatible action'))
        self.capture(row(kind='development',action='I missed the follow-up date',relevance='Confirm next steps'))
        snapshot=self.weekly()
        week=read(self.folder/snapshot['evidence_path'],{})['coaching']['weekly_reviews'][0]
        self.assertEqual(week['highlights'],[])
        self.assertEqual(week['lowlights'][0]['text'],'I missed the follow-up date')
        self.assertIn('Confirm next steps',self.summary()['draft'])
        self.assertEqual(self.summary()['initiatives'],[])

    def test_withdrawn_outcome_and_repeat_capture(self):
        confirmed=row(outcome_verified=True,outcome='Two teams adopted the guide')
        self.assertEqual(self.capture(confirmed,confirmed)['verified'],1)
        self.capture(row(outcome_verified=False))
        self.assertNotIn('Two teams adopted',self.summary()['draft'])

    def test_hourly_scopes_and_time_and_empty_receipt(self):
        packet=dict(qci_evidence=[row(),row(at='2027-01-11T12:00:00Z'),row(source_url='https://mail.google.com/mail/a')])
        self.assertEqual(hourly_qci.stage(self.folder,packet,OWNER,allowed={'slack'},through=NOW),1)
        self.assertEqual(hourly_qci.stage(self.folder,dict(packet,owner_email='other'),OWNER),0)
        self.assertEqual(len(read(self.folder/hourly_qci.FILE,{})['items']),1)
        with self.assertRaises(ValueError): self.receipt(dict(evidence_path=hourly_qci.FILE))
        with self.assertRaises(ValueError): self.weekly(date(2026,12,10))


if __name__=='__main__':
    unittest.main()
