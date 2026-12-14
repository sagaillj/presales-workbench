"""Synthetic direct-report evidence and denominator checks. No connectors."""
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import team_patterns as pilot
from usage_reporting import save

OWNER = 'owner@example.test'
URL = 'https://app.hubspot.com/contacts/32/record/0-3/'
ZONE = 'America/New_York'


class Patterns(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.now = datetime.now(timezone.utc).astimezone(ZoneInfo(ZONE)).replace(hour=0,minute=0,second=0,microsecond=0)
        stamp = (self.now-timedelta(minutes=1)).isoformat()
        self.at = self.now.astimezone(timezone.utc).isoformat()
        members = ['alex','blair']
        grants = {k:stamp for k in ['slack','crm','meeting_notes']}
        self.profile = {
            'identity':{'email':OWNER,'verified':True,'slack_workspace_id':'T12345678'},
            'edition':{'verified':True,'edition':'manager','email':OWNER,'observed_at':stamp,
                       'source_url':'https://app.slack.com/team/U00000001'},
            'leadership':{'source_reads_enabled':True},
            'hubspot':{'portal_id':'32','owner_id':'10','se_owner_property':'se_owner'},
            'read_requests':{k:{'requested':True,'status':'verified','requested_at':stamp} for k in grants},
            'schedules':{'enabled':True,'recurring_requested':True,'state':'verified','timezone':ZONE,'timezone_verified':True,
                         'authorization':{'owner':OWNER,'state':'chat_authorization_recorded','source_requests':grants}}}
        self.roster = dict(manager_email=OWNER,verified=True,observed_at=stamp,
            source_url='https://app.slack.com/team/U00000001',slack_workspace_id='T12345678',
            members=[dict(id=k,manager_email=OWNER,relationship='direct_report',name=k.title(),
                        work_email=k+'@example.test',slack_id='U1234567'+str(n),hubspot_owner_verified=True,
                        hubspot_owner_id=str(n+11)) for n,k in enumerate(members)])
        self.persist()
        self.deals = [dict(deal_id=str(i),member=members[(i-1)%2],se_owner_id=str(11+(i-1)%2),
                           outcome='lost' if i<=5 else 'won',closed_at=self.at,source_url=URL+str(i),
                           verified=True) for i in range(1,11)]
        for index in [0,5]:
            decision = dict(state='accepted',verified=True,decision_by='buyer',acceptance_explicit=True,
                            decision_basis='recorded_buyer_decision',at=self.at,source_url=self.deals[index]['source_url'])
            self.deals[index]['technical'] = dict(**decision,buyer_verified=True,latest_context_checked=True,
                all_required_criteria_accepted=True,required_count=1,
                criteria=[dict(**decision,id='mapping',required_by_buyer=True,buyer_confirmed=True)])
        self.examples = [dict(deal_id=d['deal_id'],member=d['member'],at=self.at,source_url=d['source_url'],
                              observation='Missing Data Hub connector for system '+str(i),verified=True,
                              attributed=True,customer_barrier=True,buyer_verified=True)
                         for i,d in enumerate(self.deals[:4])]
        self.theme = dict(id='datahub',scope='team',title='Missing connectors',kind='friction',
                          category='product',action='Review integration alternatives with enablement.',examples=self.examples)
        self.inventory = dict(start=str(self.now.date().replace(day=1)),end=str(self.now.date()),members=members,
                              closed_ids=[d['deal_id'] for d in self.deals],expected_count=10,complete=True)
        self.packet = dict(owner_email=OWNER,role='manager',portal_id=32,coverage='verified',
                           crm_account=dict(accountId=32,userInformation=dict(ownerId=10,email=OWNER)))
        self.full = dict(deals=self.deals,themes=[self.theme],inventory=self.inventory)

    def persist(self):
        save(self.root/'workspace/profile.json',self.profile)
        save(self.root/'workspace/leadership/roster.json',self.roster)

    def capture(self,seconds=0,**delta):
        now = self.now+timedelta(seconds=seconds)
        return pilot.capture(self.root,self.profile,dict(self.packet,checked_at=now.isoformat(),**delta),now=now)

    def show(self,period='month',days=0):
        return pilot.summary(self.root,self.profile,period=period,now=self.now+timedelta(days=days,minutes=2))

    def test_denominator_and_technical_unknown(self):
        self.assertEqual(self.capture(**self.full),{'changed':11})
        self.assertEqual(self.capture(**self.full),{'changed':0})
        result = self.show()
        self.assertEqual(result['state'],'verified')
        self.assertEqual(result['rollup'],dict(closed=10,lost=5,won=5,loss_rate=.5,accepted=2,
                         accepted_then_lost=1,accepted_then_won=1,unknown_technical=8))
        item, = result['items']
        self.assertEqual((item['lost_with_issue'],item['member_count'],len(item['evidence'])),(4,2,4))
        self.assertNotIn('caused',item['detail'])
        self.assertEqual(self.show(days=8)['state'],'unavailable')

    def test_labels_are_current_roster_only_and_dates_follow_local_observation(self):
        a,b = self.roster['members']
        a['name'],b['name'] = 'Alex Lee','Alex Moore'
        self.persist()
        yesterday = self.now-timedelta(minutes=10)
        self.examples[0].update(se_name='Spoof',at=yesterday.astimezone(timezone.utc).isoformat())
        self.capture(**self.full)
        def labels():
            item, = self.show()['items']
            return {e['deal_url']:e for e in item['evidence']}
        evidence = labels()
        self.assertEqual(evidence[URL+'1']['at_local'],str(yesterday.date()))
        self.assertTrue(evidence[URL+'1']['buyer_verified'])
        self.assertEqual(evidence[URL+'1']['se_name'],'Alex L.')
        self.assertEqual(evidence[URL+'2']['se_name'],'Alex M.')
        path = pilot.context(self.root,self.profile,self.now)['path']
        for value in ('Alex Lee','Alex L.','Spoof','se_name'):
            self.assertNotIn(value,path.read_text())
        b['name'] = 'Alex Lake'
        self.persist()
        self.assertEqual(labels()[URL+'2']['se_name'],'Alex Lake')
        a['name'] = b['name']
        self.persist()
        self.assertFalse(any(e['se_name'] for e in labels().values()))
        a['name'] = 'private@example.test'
        self.persist()
        self.assertFalse(labels()[URL+'1']['se_name'])
        self.assertEqual(labels()[URL+'2']['se_name'],'Alex')

    def test_retraction_and_stale_replay(self):
        self.capture(**self.full)
        self.capture(1,deals=[dict(d,outcome='open') for d in self.deals[:2]])
        self.assertEqual(self.show()['items'],[])
        self.assertIsNone(self.show()['rollup']['lost'])
        with self.assertRaises(ValueError):
            self.capture(**self.full)
        self.capture(2,**self.full)
        self.capture(3,themes=[dict(self.theme,examples=[dict(deal_id=i,verified=True,withdrawn=True) for i in ('1','2')])])
        self.assertEqual(self.show()['items'],[])
        self.capture(4,**self.full)
        self.capture(5,themes=[dict(id='datahub',withdrawn=True,verified=True)])
        self.assertEqual(self.show()['items'],[])

    def test_complete_roster_and_full_inventory_required_for_rates(self):
        for fields in [dict(members=['alex']),dict(closed_ids=['1']),dict(complete=False)]:
            with self.assertRaises(ValueError):
                self.capture(deals=self.deals,inventory=dict(self.inventory,**fields))
        self.capture(deals=self.deals,themes=[self.theme])
        self.assertEqual(self.show()['state'],'partial')
        self.assertIsNone(self.show()['rollup']['loss_rate'])
        self.assertIsNone(self.show()['items'][0]['lost_with_issue'])
        self.capture(1,inventory=self.inventory)
        self.assertEqual(self.show()['state'],'verified')
        self.capture(2,coverage='partial')
        self.assertEqual(self.show()['items'],[])
        self.assertIsNone(self.show()['rollup']['closed'])

    def test_terminal_and_independent_totals_required(self):
        for flags in [dict(paging={'next':{'after':'9'}}),dict(offset=42),dict(hasMore=True),
                      dict(next_page_token='12'),dict(truncated=True),dict(partial=True),dict(total=9),
                      dict(total=10.0),dict(coverage='partial'),dict(next='abc')]:
            with self.subTest(flags=flags):
                with self.assertRaises(ValueError):
                    self.capture(deals=self.deals,inventory=dict(self.inventory,**flags))
                with self.assertRaises(ValueError):
                    self.capture(**self.full,**flags)
        for expected in [None,9,10.0,False]:
            with self.assertRaises(ValueError):
                self.capture(deals=self.deals,inventory=dict(self.inventory,expected_count=expected))
        with self.assertRaises(ValueError):
            self.capture(deals=self.deals,inventory=dict(self.inventory,expected_count=11,
                         closed_ids=self.inventory['closed_ids']+['1']))
        self.assertEqual(self.show()['state'],'unavailable')
        self.capture(deals=self.deals,inventory=dict(self.inventory,total=10,hasMore=False))
        self.assertEqual(self.show()['state'],'verified')

    def test_acceptance_needs_all_explicit_buyer_decisions(self):
        deal = self.deals[0]
        technical = deal['technical']
        criterion = technical['criteria'][0]
        weak = dict(verified=True,buyer_verified=True,at=self.at,source_url=deal['source_url'],state='accepted')
        for altered in [weak,dict(technical,latest_context_checked=False),dict(technical,acceptance_explicit=False),
                        dict(technical,decision_by='se'),dict(technical,decision_basis='held_call'),
                        dict(technical,all_required_criteria_accepted=False),dict(technical,required_count=2),
                        dict(technical,required_count=2,criteria=[criterion,criterion]),
                        dict(technical,criteria=[dict(criterion,state='demonstrated')]),
                        dict(technical,criteria=[dict(criterion,buyer_confirmed=False)]),
                        dict(technical,criteria=[dict(criterion,source_url=URL+'9')]),
                        dict(technical,criteria=[dict(criterion,at=(self.now+timedelta(seconds=1)).isoformat())])]:
            with self.assertRaises(ValueError):
                self.capture(deals=[dict(deal,technical=altered)])
        self.capture(**self.full)
        decline = dict(weak,state='declined',decision_by='buyer',decision_basis='recorded_buyer_decision',
                       latest_context_checked=True,decline_explicit=True)
        self.capture(1,deals=[dict(deal,technical=decline)],inventory=self.inventory)
        self.assertEqual(self.show()['rollup']['accepted_then_lost'],0)
        self.assertEqual(self.show()['rollup']['unknown_technical'],8)

    def test_zone_and_scorecard_opt_out(self):
        self.profile['schedules'].update(timezone='UTC',timezone_verified=False)
        self.persist()
        with self.assertRaises(ValueError):
            self.capture(**self.full)
        self.profile['organization']={'timezone':ZONE}
        self.persist()
        self.assertEqual(str(pilot.context(self.root,self.profile,self.now)['zone']),ZONE)
        self.capture(**self.full)
        self.profile['preferences']={'automatic_features':{'features':{'scorecard_reconciliation':False}}}
        self.persist()
        self.assertEqual(self.show()['state'],'unavailable')
        with self.assertRaises(ValueError):
            self.capture(1,**self.full)
        self.profile['preferences']={'modules':{'weekly_qci':False}}
        self.persist()
        with self.assertRaises(ValueError):
            self.capture(2,themes=[dict(self.theme,category='se',examples=[])])

    def test_withdrawn_permissions_or_changed_roster(self):
        self.capture(**self.full)
        self.profile['read_requests']['crm']['requested']=False
        self.persist()
        self.assertEqual(self.show()['state'],'unavailable')
        self.profile['read_requests']['crm']['requested']=True
        self.roster['members'].pop()
        self.persist()
        self.assertEqual(self.show()['items'],[])
        self.profile['edition']['edition']='ic'
        self.persist()
        with self.assertRaises(ValueError):
            self.capture(**self.full)

    def test_call_coaching_requires_verified_offsets_and_distinct_deals(self):
        calls = [dict(deal_id=str(i),member='alex',source_url='https://app.gong.io/call?id='+str(i),
                      at=self.at,offset_seconds=i*10,speaker_verified=True,customer_call=True,
                      observation='Repeating the mapping in workshop '+str(i),attributed=True,
                      rework_verified=True,verified=True) for i in (1,3,5)]
        theme = dict(self.theme,member='alex',scope='individual',category='se',kind='stop',examples=calls,
                     title='Duplicate mapping',action='Try reusing the mapping from discovery.')
        for fields in [dict(member='blair'),dict(rework_verified=False),dict(offset_seconds=None),
                       dict(speaker_verified=False),dict(source_url=URL+'1'),dict(private=True)]:
            with self.assertRaises(ValueError):
                self.capture(deals=self.deals,themes=[dict(theme,examples=[dict(calls[0],**fields)])])
        self.capture(deals=self.deals,themes=[theme])
        self.assertEqual(self.show()['items'][0]['member_name'],'Alex')
        self.capture(1,themes=[dict(theme,examples=[dict(calls[0],required_step=True)])])
        self.assertEqual(self.show()['items'],[])
        self.capture(2,themes=[dict(theme,examples=[dict(calls[0],corrected=True)])])
        self.assertEqual(len(self.show()['items']),1)
        self.capture(3,themes=[dict(theme,examples=[dict(calls[0],source_url=calls[1]['source_url'])])])
        self.assertEqual(self.show()['items'],[])

    def test_thread_mirrors_cannot_create_a_pattern(self):
        base = 'https://example.slack.com/archives/C12345/p'
        rows = [dict(row,source_url=base+'123456789012345'+str(i),workspace='T12345678',public_channel=True,
                     thread_root=True,customer_barrier=False) for i,row in enumerate(self.examples[:3])]
        theme = dict(self.theme,category='rep',kind='strength',examples=rows)
        self.capture(deals=self.deals,themes=[theme])
        self.assertEqual(len(self.show()['items']),1)
        reply = dict(rows[1],source_url=rows[1]['source_url']+'?thread_ts=1234567890.123450&cid=C12345',thread_root=False)
        self.capture(1,themes=[dict(theme,examples=[reply])])
        self.assertEqual(self.show()['items'],[])

    def test_wrong_portal_or_malformed_source_rejected(self):
        for row in [dict(source_url='javascript:alert(1)'),dict(member='blair'),dict(verified=False),
                    dict(technical=dict(self.deals[0]['technical'],at=(self.now+timedelta(hours=1)).isoformat()))]:
            with self.assertRaises(ValueError):
                self.capture(deals=[dict(self.deals[0],**row)])
        with self.assertRaises(ValueError):
            self.capture(portal_id=42)
        with self.assertRaises(ValueError):
            self.capture(crm_account=dict(self.packet['crm_account'],accountId=42))
        self.assertEqual(self.show()['state'],'unavailable')

    def test_copied_observations_and_relabeling(self):
        copied = [dict(x,observation=self.examples[0]['observation']) for x in self.examples]
        self.capture(deals=self.deals,themes=[dict(self.theme,examples=copied)])
        self.assertEqual(self.show()['items'],[])
        with self.assertRaises(ValueError):
            self.capture(1,themes=[dict(self.theme,title='A different issue')])

    def test_counterexample_does_not_endorse_a_strength_or_erase_it(self):
        rows = [dict(x,customer_barrier=False,observation=reason) for x,reason in zip(self.examples,[
            'Buyer verified the invoice fields in discovery.', 'Buyer checked tax code mapping.',
            'Buyer supplied a sample address record.', 'Buyer needed a live technical test instead.'])]
        rows[-1]['position'] = 'counterexample'
        strength = dict(self.theme,kind='strength',title='Early sample validation',
                        action='Offer an early mapping test when a sample exists.',examples=rows)
        self.capture(deals=self.deals,themes=[strength])
        item, = self.show()['items']
        self.assertEqual(item['count'],3)
        self.assertEqual(item['kind'],'strength')
        self.assertIn('Exception',item['evidence'][-1]['observation'])
        self.assertEqual(item['exception_count'],1)
        self.assertTrue(item['evidence'][-1]['counterexample'])
        self.assertFalse(any(e['buyer_verified'] for e in item['evidence']))
        self.assertIn('counterexample',item['detail'])
        self.capture(1,themes=[dict(strength,examples=[dict(rows[1],position='counterexample')])])
        self.assertEqual(self.show()['items'],[])

    def test_direct_contradiction_holds_only_its_proposal(self):
        other = dict(self.theme,id='export',title='Test imports stalled',
                     action='Review the sandbox import path.',examples=[
                         dict(x,observation='No test file for region '+str(i),customer_barrier=False)
                         for i,x in enumerate(self.examples)])
        self.capture(deals=self.deals,themes=[other,self.theme])
        veto = dict(self.examples[-1],position='contradicts_action',customer_barrier=False,
                    observation='Integration alternative is prohibited under the signed policy.')
        self.capture(1,themes=[dict(self.theme,examples=[veto])])
        self.assertEqual([c['id'] for c in self.show()['items']],['export'])
        self.capture(2,themes=[self.theme])
        self.assertEqual([c['id'] for c in self.show()['items']],['export'])
        self.capture(3,themes=[dict(self.theme,examples=[dict(self.examples[-1],corrected=True)])])
        self.assertEqual(len(self.show()['items']),2)

    def test_specific_resolution_and_later_buyer_acceptance(self):
        rows = [dict(x,criterion_id='mapping') for x in self.examples]
        self.capture(deals=self.deals,themes=[dict(self.theme,examples=rows)])
        # The recorded buyer acceptance resolves only the matching criterion on deal one.
        self.assertEqual(self.show()['items'][0]['count'],3)
        self.capture(1,themes=[dict(self.theme,examples=[dict(rows[1],position='resolved')])])
        self.assertEqual(self.show()['items'],[])
        self.capture(2,themes=[dict(self.theme,examples=rows)])
        self.assertEqual(self.show()['items'],[])
        self.capture(3,themes=[dict(self.theme,examples=[dict(rows[1],corrected=True)])])
        self.assertEqual(self.show()['items'][0]['count'],3)

    def test_post_close_buyer_debrief_requires_verification_and_label(self):
        later = (self.now+timedelta(seconds=1)).isoformat()
        rows = [dict(x,at=later) for x in self.examples[:3]]
        self.capture(1,deals=self.deals,themes=[dict(self.theme,examples=rows)],inventory=self.inventory)
        self.assertEqual(self.show()['items'],[])
        rows = [dict(x,debrief_verified=True) for x in rows]
        self.capture(2,themes=[dict(self.theme,examples=rows)],inventory=self.inventory)
        item, = self.show()['items']
        self.assertEqual(item['lost_with_issue'],3)
        self.assertIn('post-close',item['detail'])
        self.assertEqual(item['debrief_count'],3)
        self.assertTrue(all(e['debrief'] for e in item['evidence']))
        self.assertTrue(all('post-close' in e['observation'] for e in item['evidence']))

    def test_coaching_follows_speaker_and_holds_on_judgments(self):
        calls = [dict(deal_id=str(i),member='alex',source_url='https://app.gong.io/call?id='+str(i),
                      at=self.at,offset_seconds=i*10,speaker_verified=True,customer_call=True,actor_member='alex',
                      observation='Validated export mapping '+str(i),attributed=True,verified=True) for i in (1,3,5)]
        strength = dict(self.theme,member='alex',scope='individual',category='se',kind='strength',examples=calls,
                        title='Mapping checks',action='Share the validation process in a peer session.')
        self.capture(deals=self.deals,themes=[strength])
        self.assertEqual(self.show()['items'][0]['member_name'],'Alex')
        self.capture(1,themes=[dict(strength,examples=[dict(calls[0],actor_member='blair')])])
        self.assertEqual(self.show()['items'],[])
        self.capture(2,themes=[dict(strength,examples=[dict(calls[0],corrected=True)])])
        self.assertEqual(len(self.show()['items']),1)
        self.capture(3,themes=[dict(strength,action='Rank the SE as a top performer.')])
        self.assertEqual(self.show()['items'],[])
        self.capture(4,themes=[dict(strength,latest_context_checked=True)])
        self.assertEqual(len(self.show()['items']),1)
        self.capture(5,themes=[dict(strength,examples=[dict(calls[1],actor_role='rep')])])
        self.assertEqual(self.show()['items'],[])

    def test_generic_action_disputes_and_retractions_retire_prior_advice(self):
        self.capture(**self.full)
        self.capture(1,themes=[dict(self.theme,examples=[],action='Follow up.')])
        self.assertEqual(self.show()['items'],[])
        self.capture(2,themes=[dict(self.theme,action='Follow up with enablement about the import field test.')])
        self.assertEqual(len(self.show()['items']),1)
        self.capture(3,themes=[dict(self.theme,scope_changed=True)])
        self.assertEqual(self.show()['items'],[])
        self.capture(4,themes=[dict(self.theme,latest_context_checked=True)])
        self.assertEqual(len(self.show()['items']),1)
        self.capture(5,themes=[dict(id='datahub',status='retracted',verified=True)])
        self.capture(6,themes=[self.theme])
        self.assertEqual(self.show()['items'],[])
        self.capture(7,themes=[dict(self.theme,latest_context_checked=True)])
        self.assertEqual(len(self.show()['items']),1)

    def test_no_renewal_from_unrelated_delta(self):
        self.capture(**self.full)
        self.capture(8*86400,deals=[self.deals[9]])
        period = self.inventory['start'][:7]
        self.assertEqual(self.show(period,days=8)['items'],[])
        self.capture(8*86400+1,themes=[dict(self.theme,examples=[],latest_context_checked=True)])
        self.assertEqual(self.show(period,days=8)['items'][0]['count'],4)
        self.capture(8*86400+2,themes=[dict(self.theme,examples=[],resolved=True)])
        self.assertEqual(self.show(period,days=8)['items'],[])

    def test_current_day_requires_a_final_receipt(self):
        self.capture(**self.full)
        self.assertEqual(self.show()['state'],'verified')
        self.assertEqual(self.show(period=self.inventory['start'][:7],days=1)['state'],'partial')
        later = self.now + timedelta(days=1)
        self.capture(int((later-self.now).total_seconds()),inventory=dict(self.inventory,end=str(later.date())))
        self.assertEqual(self.show(period=self.inventory['start'][:7],days=1)['state'],'verified')

    def test_calendar_boundaries(self):
        self.assertEqual(pilot.window('previous-quarter',date(2026,1,2)),(date(2025,10,1),date(2025,12,31)))
        self.assertEqual(pilot.window('2026-Q1',date(2026,12,1)),(date(2026,1,1),date(2026,3,31)))
        self.assertEqual(pilot.window('2024-02',date(2026,12,1))[1],date(2024,2,29))
        self.assertEqual(pilot.window('year',date(2026,12,1))[1],date(2026,12,1))
        d = dict(self.deals[0],closed_at='2026-04-01T01:00:00+00:00')
        self.assertEqual(list(pilot.closed_days({'1':d},ZoneInfo(ZONE))),[date(2026,3,31)])


if __name__ == '__main__':
    unittest.main()
