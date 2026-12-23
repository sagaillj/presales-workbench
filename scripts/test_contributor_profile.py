from datetime import datetime,timedelta
import json
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import contributor_profile as profile
import manager_review as review

NOW=datetime.fromisoformat('2026-12-10T18:00:00-05:00')
CALENDAR='https://calendar.google.com/calendar/event?eid=verified'
DEAL='https://app.hubspot.com/contacts/53/record/0-3/1'
GONG='https://app.gong.io/call?id=123'
MANAGER='lead@example.test'
SCOPE={'email':MANAGER,'name':'Test Lead','members':[{'id':'casey','name':'Casey'}]}


def packet(people, at=NOW):
    return {'verified':True,'owner_email':MANAGER,'observed_at':at.isoformat(),'people':people}


def date_offset(days):
    return (NOW+timedelta(days=days)).isoformat()


def receipt(at, status, close):
    return {'checked_at':date_offset(at),'verified':True,'visibility':'shared',
            'expected_count':1,'inventory_complete':True,'deals':[
                {'open':True,'owner_verified':True,'portal_id':'53','deal_id':'1',
                 'name':'Example','status':status,'close_date':close,'deal_url':DEAL}]}


class ContributorTests(unittest.TestCase):
    def test_momentum_requires_current_deal_evidence(self):
        row = {'url': DEAL}
        calls = {'observed_at': NOW.isoformat(),
                 'last_presales_call_at': date_offset(-22),
                 'last_customer_call_at': date_offset(-22),
                 'unattributed': 0}
        self.assertIsNone(profile.pipeline_momentum(row, NOW))
        self.assertEqual(profile.pipeline_momentum({**row, 'call_volume': calls}, NOW)['state'], 'quiet')
        self.assertIsNone(profile.pipeline_momentum({**row, 'call_volume': {
            **calls, 'unattributed': 1, 'last_unattributed_call_at': date_offset(-2)}}, NOW))
        self.assertIsNone(profile.pipeline_momentum({**row, 'call_volume': {
            **calls, 'observed_at': date_offset(-5)}}, NOW))
        self.assertIsNone(profile.pipeline_momentum({**row, 'call_volume': calls,
                         'se_update': {'source_date': date_offset(-2)[:10]}}, NOW))
        paused = {**row, 'workbench_close': {'buyer_pause': True, 'observed_at': date_offset(-3),
                  'start_on': date_offset(22)[:10], 'reason': 'Buyer deferred evaluation.', 'source_url': DEAL}}
        self.assertEqual(profile.pipeline_momentum(paused, NOW)['state'], 'paused')
        self.assertEqual(profile.pipeline_momentum({**paused, 'call_volume': {
            **calls, 'last_customer_call_at': date_offset(-1)}}, NOW)['state'], 'moving')

    def test_pipeline_call_volume_requires_a_terminal_exact_deal_read(self):
        volume = {'deal_id': '1', 'source': 'hubspot_completed_deal_calls',
                  'verified': True, 'visibility': 'shared', 'coverage': 'terminal',
                  'observed_at': NOW.isoformat(), 'internal': 2,
                  'external': 2, 'partner': 1, 'unclassified': 0, 'unattributed': 1,
                  'types':{'external':{'Discovery - Tech Discovery':1,'Solution Considerations - Presales Led Demo':1},
                           'internal':{'Internal - Deal Team Sync':1}}}
        result = profile.pipeline_call_volume(volume, '1', NOW, True)
        self.assertEqual((result['total'],result['partner'],result['unattributed']), (5,1,1))
        self.assertEqual([row['label'] for row in result['types']],
                         ['Discovery - Tech Discovery','Solution Considerations - Presales Led Demo'])
        self.assertIsNone(profile.pipeline_call_volume(volume, '2', NOW, True))
        self.assertIsNone(profile.pipeline_call_volume({**volume,'coverage':'partial'}, '1', NOW, True))
        self.assertIsNone(profile.pipeline_call_volume({**volume,'visibility':'private'}, '1', NOW, True))
        self.assertIsNone(profile.pipeline_call_volume({**volume,'partner':True}, '1', NOW, False))

    def test_close_forecast_preserves_a_lower_bound_and_requires_current_shared_evidence(self):
        timing = {'kind': 'earliest', 'precision': 'month', 'start_on': '2027-01-01',
                  'observed_at': NOW.isoformat(), 'source_url': DEAL,
                  'reason': 'Buyer moved evaluation to January.', 'verified': True}
        self.assertEqual(profile.pipeline_close_forecast(timing, NOW, False)['kind'], 'earliest')
        self.assertIsNone(profile.pipeline_close_forecast(timing, NOW, True))
        self.assertIsNone(profile.pipeline_close_forecast({**timing, 'end_on': '2027-02-01'}, NOW, False))
        self.assertIsNone(profile.pipeline_close_forecast({**timing, 'start_on': '2027-01-02'}, NOW, False))
        self.assertIsNone(profile.pipeline_close_forecast({**timing, 'observed_at': date_offset(-15)}, NOW, False))
        self.assertEqual(profile.pipeline_close_forecast({**timing, 'kind': 'estimate',
                         'visibility': 'shared', 'end_on': '2027-02-01'}, NOW, True)['end_on'], '2027-02-01')

    def test_collapsed_crm_headline_skips_history_and_keeps_a_future_note_date(self):
        today=NOW.date()
        self.assertEqual(profile.pipeline_step_headline('09/18 - RFP due 09/04 - internal sync',today),'')
        self.assertEqual(profile.pipeline_step_headline('12/09 - Send the quote. 11/15 - discovery',today),'Send the quote.')
        self.assertEqual(profile.pipeline_step_headline('01/15 - Send RFP',today),'Jan 15 · Send RFP')
        self.assertEqual(profile.pipeline_step_headline('2026-12-01 akm',today),'')

    def test_pipeline_meeting_is_future_current_and_shared_in_a_preview(self):
        event={'observed_at':date_offset(0),'starts_at':date_offset(1),'status':'confirmed',
               'source_url':CALENDAR,'verified':True,'visibility':'shared','kind':'prep'}
        self.assertEqual(profile.pipeline_meeting(event,NOW,True)['label'],'Prep')
        self.assertIsNone(profile.pipeline_meeting({**event,'visibility':'private'},NOW,True))
        self.assertIsNone(profile.pipeline_meeting({**event,'rsvp':'declined'},NOW,False))
        self.assertIsNone(profile.pipeline_meeting({**event,'starts_at':date_offset(-1)},NOW,False))
        self.assertIsNone(profile.pipeline_meeting({**event,'observed_at':date_offset(-2)},NOW,False))

    def test_forecast_requires_current_conversation_and_priced_skus_in_one_basis(self):
        evidence = {'observed_at':date_offset(-1),'verified':True,'visibility':'private',
                    'conversation_url':GONG,'basis':'annual','currency':'USD','items':[
                        {'sku':'Support seats','quantity':3,'net_unit_amount':'120.50','basis':'annual',
                         'currency':'USD','price_url':DEAL,'verified':True},
                    ]}
        forecast = profile.pipeline_forecast(evidence,NOW,False)
        self.assertEqual((forecast['amount'],forecast['basis'],forecast['sku_count']),(361.5,'annual',1))
        self.assertNotIn('crm_amount',forecast)
        crm = {'source_url':DEAL,'observed_at':date_offset(0),'verified':True,
               'amount':500,'currency':'USD','basis':'annual'}
        self.assertEqual(profile.pipeline_forecast({**evidence,'crm_amount':crm},NOW,False)['crm_amount']['amount'],500)
        for unverified in ({**crm,'verified':False},{**crm,'observed_at':date_offset(-31)},{**crm,'basis':'unknown'}):
            self.assertNotIn('crm_amount',profile.pipeline_forecast({**evidence,'crm_amount':unverified},NOW,False))
        self.assertIsNone(profile.pipeline_forecast(evidence,NOW,True))
        self.assertIsNone(profile.pipeline_forecast({**evidence,'conversation_url':''},NOW,False))
        self.assertIsNone(profile.pipeline_forecast({**evidence,'observed_at':date_offset(-31)},NOW,False))
        evidence['items'][0]['basis']='monthly'
        self.assertIsNone(profile.pipeline_forecast(evidence,NOW,False))

    def test_resource_tray_prefers_verified_intake_files_and_preserves_audience(self):
        proposal = {'url':'https://docs.google.com/document/d/proposal/edit','title':'RFI response',
                    'kind':'rfi_response','verified':True,'visibility':'shared'}
        request = {'url':'https://work.enterprise.slack.com/files/U123/F045/requirements.pdf',
                   'title':'Customer RFI PDF','kind':'customer_rfi','verified':True,'visibility':'private'}
        duplicate = {**proposal,'url':proposal['url']+'?usp=sharing'}
        misplaced = {**request,'url':'https://work.slack.com/archives/C123/p123'}
        unverified = {**request,'verified':False,'url':'https://work.slack.com/files/U123/F046/draft.pdf'}
        links = profile.pipeline_resource_links([proposal,duplicate,misplaced,unverified,request])
        self.assertEqual([row['label'] for row in links],['Customer RFI PDF','RFI response'])
        self.assertEqual([row['label'] for row in profile.pipeline_resource_links([request,proposal],True)],['RFI response'])

    def test_first_review_covers_all_reports_and_preserves_a_verified_lane(self):
        scope={**SCOPE,'members':[{'id':f'report-{i}'} for i in range(8)]}
        planned=profile.initial_checks(scope,{},at=NOW)
        self.assertEqual(len(planned),8)
        self.assertTrue(all(row['lanes']==list(profile.INITIAL_LANES) for row in planned))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'profiles.json'
            baseline={
                'pipeline':{'state':'verified','checked_at':NOW.isoformat(),'source_url':DEAL},
                'one_on_ones':{'state':'unavailable','checked_at':NOW.isoformat(),'reason':'Calendar scope is disabled.'},
                'goals':{'state':'partial','checked_at':NOW.isoformat(),'reason':'One source remains unchecked.'},
                'hex_scorecard':{'state':'verified','checked_at':NOW.isoformat()},
            }
            saved=profile.merge_packet(path,scope,packet({'report-0':{'initial_review':baseline}}),at=NOW)
            pending=profile.initial_checks(scope,saved,at=NOW)
            self.assertEqual(pending[0]['lanes'],['hex_scorecard','hex_capacity','call_highlights','goals'])
            self.assertEqual(pending[1:],planned[1:])
            stale={**baseline['pipeline'],'state':'partial','reason':'Older source','checked_at':date_offset(-1)}
            saved=profile.merge_packet(path,scope,packet({'report-0':{'initial_review':{'pipeline':stale}}}),at=NOW)
            self.assertEqual(saved['people']['report-0']['initial_review']['pipeline']['state'],'verified')

    def test_shared_profile_matches_own_identity_and_filters_private_evidence(self):
        event={'id':'meeting-1','starts_at':date_offset(-4),'ends_at':date_offset(-3),
               'status':'confirmed','observed_at':date_offset(-2),'verified':True,
               'visibility':'shared','source_url':CALENDAR}
        shared={'text':'Agreed on the practice goal.','source_url':GONG,
                'observed_at':date_offset(-1),'verified':True,'visibility':'shared'}
        action={'source_id':'accepted','assignee_email':'casey@example.test','title':'Practice the opener',
                'excerpt':'I will practice the opener','speaker':'Casey','offset':'02:00',
                'observed_at':date_offset(-1),'source_url':GONG,'verified':True,'visibility':'shared',
                'completion':{'verified':True,'at':date_offset(-1),'source_url':DEAL,'visibility':'private'}}
        batch={'start':'2026-12-03','end':'2026-12-10','published_from':'2026-12-10',
               'checked_at':NOW.isoformat(),'coverage':'verified','visibility':'shared','people':{'casey':{
                   'visibility':'shared','calls':[{'call_id':'call1','member':'casey','occurred_at':date_offset(-3),
                   'customer_call':True,'call_url':GONG,'disposition':'reviewed','visibility':'shared'}],
                   'highlights':[{'call_id':'call1','kind':'strong_example','verified':True,
                       'title':'Strong example','point':'Confirmed criteria','visibility':'shared',
                       'moments':[{'call_id':'call1','offset_seconds':15,'source_url':GONG,
                           'summary':'Confirmed criteria','speaker_verified':True,'visibility':'shared'}]}]}}}
        data={**packet({'casey':{
            'meetings':[{**event,'summary':{**shared,'actions':[action,{**action,'title':'Private action','visibility':'private'}]}},
                        {**event,'id':'private','summary':{**shared,'text':'Private notes','visibility':'private'}}],
            'goals':[shared,{**shared,'text':'Private goal','visibility':'private'}],
            'feedback':[{**shared,'text':'Private feedback'}]}}),'coaching_reviews':[batch]}
        manager=profile.shared_profile(SCOPE,'casey',data,data,at=NOW)
        self.assertEqual(len(manager['history']),1)
        self.assertEqual(manager['history'][0]['summary'],shared['text'])
        self.assertEqual([row['text'] for row in manager['commitments']],['Practice the opener'])
        self.assertIsNone(manager['commitments'][0]['completion_url'])
        self.assertEqual([row['text'] for row in manager['goals']],[shared['text']])
        self.assertEqual([row['title'] for row in manager['highlights']],['Strong example'])
        self.assertNotIn('Private',json.dumps(manager))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'shared-coaching-profile.json'
            path.write_text(json.dumps({**data,'contributor_email':'casey@example.test','manager_name':'Test Lead','member':'casey'}))
            identity={'verified':True,'email':'casey@example.test','name':'Casey'}
            self.assertEqual(profile.own_shared_profile(path.parent,identity,at=NOW),manager)
            different={**identity,'email':'somebody-else@example.test'}
            self.assertFalse(profile.own_shared_profile(path.parent,different,at=NOW)['history'])
            self.assertIsNone(profile.own_shared_profile(path.parent,{**identity,'verified':False},at=NOW))

    def test_first_snapshot_and_material_pipeline_delta(self):
        first=receipt(-7,'Tracking','2026-12-19')
        next_=receipt(-1,'Active','2026-12-22')
        self.assertEqual(profile.pipeline([first],NOW,True)['deals'][0]['delta'],[])
        row=profile.pipeline([next_,first],NOW,True)['deals'][0]
        self.assertEqual(row['delta'],['Tracking → Active','Expected close moved to 2026-12-22'])
        self.assertEqual(profile.pipeline([next_,first],NOW,True)['baseline_at'],date_offset(-7))
        self.assertEqual(profile.pipeline([first],NOW+timedelta(days=3),True)['state'],'stale')

    def test_separate_lanes_for_weekly_portfolio_and_verified_next_day_one_on_one(self):
        meeting={'id':'occurrence','member':'casey','starts_at':date_offset(1),
                 'verified':True,'status':'confirmed','source_url':CALENDAR}
        due=profile.plan(SCOPE,packet({}),[meeting],NOW)
        self.assertEqual((due[0]['start'],due[0]['end']),('2026-12-04','2026-12-11'))
        existing=packet({'casey':{'weeks':{'2026-12-07':{'pipeline':'verified'}}}})
        checks=profile.plan(SCOPE,existing,[meeting],NOW)
        self.assertFalse(checks[0]['pipeline'])
        self.assertTrue(checks[0]['calls'])
        self.assertEqual(profile.plan(SCOPE,existing,[],NOW),[])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'profiles.json'
            profile.merge_packet(path,SCOPE,packet({'casey':{'weeks':{'2026-12-07':{'pipeline':'partial'}}}}),at=NOW)
            after=profile.read(path)
            self.assertNotIn('calls',after['people']['casey']['weeks']['2026-12-07'])
            self.assertTrue(profile.plan(SCOPE,after,[meeting],NOW)[0]['calls'])

    def test_history_merges_same_occurrence_without_losing_late_summary_or_leaking_private_note(self):
        event={'id':'meeting-1','starts_at':date_offset(-4),
               'ends_at':(NOW-timedelta(days=4)+timedelta(minutes=30)).isoformat(),
               'status':'confirmed','observed_at':date_offset(-1),'verified':True,
               'visibility':'shared','source_url':CALENDAR}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'profiles.json'
            profile.merge_packet(path,SCOPE,packet({'casey':{'meetings':[event]}}),at=NOW)
            enriched={**event,'observed_at':date_offset(-2),
                      'summary':{'verified':True,'text':'Agree on a weekly next step.',
                                 'source_url':GONG,'visibility':'private'}}
            data=profile.merge_packet(path,SCOPE,packet({'casey':{'meetings':[enriched]}}),at=NOW)
            saved=data['people']['casey']['meetings']
            self.assertEqual(len(saved),1)
            self.assertEqual(profile.meetings(saved,NOW,False)[0]['summary'],'Agree on a weekly next step.')
            self.assertEqual(profile.meetings(saved,NOW,True)[0]['summary'],'')
        empty={'queue':{'cards':[],'state':'unavailable'},'coaching':{'people':{}}}
        self.assertIsNone(profile.snapshot(SCOPE,'other',packet({}),{},None,empty,at=NOW))

    def test_latest_weekly_call_highlights_have_three_total_moments(self):
        calls=[]; highlights=[]
        for i in range(4):
            ident=str(i)
            calls.append({'call_id':ident,'member':'casey','occurred_at':date_offset(-3),
                          'customer_call':True,'call_url':GONG,'disposition':'reviewed'})
            highlights.append({'call_id':ident,'kind':'growth_opportunity' if i else 'strong_example',
                'verified':True,'title':'Example','point':'A useful moment',
                'moments':[{'call_id':ident,'offset_seconds':j*15,'source_url':GONG,
                            'summary':'A useful moment','speaker_verified':True} for j in range(1,4)]})
        batch={'start':'2026-12-03','end':'2026-12-10','published_from':'2026-12-10',
               'checked_at':NOW.isoformat(),'coverage':'verified','people':{'casey':{
                     'calls':calls,'highlights':highlights,'inventory_complete':True,'expected_count':4}}}
        data={**packet({}),'coaching_reviews':[batch]}
        cards=review.coaching(SCOPE,data,at=NOW)['people']['casey']['highlights']
        self.assertEqual(len(cards),3)
        self.assertEqual(sum(len(row['moments']) for row in cards),3)
        self.assertFalse(review.coaching(SCOPE,data,at=NOW-timedelta(days=1))['people'])


if __name__=='__main__':
    unittest.main()
