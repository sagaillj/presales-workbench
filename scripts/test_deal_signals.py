"""Fictional deals and a local connector stub. No customer or model access."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import deal_signals as signals
from usage_reporting import save


OWNER = 'reviewer@example.test'
LEAD = 'manager@example.test'
LINK = 'https://app.slack.com/team/U00000001'
QUESTION = 'IT needs a sample migration to prove record mapping.'


class SignalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = datetime.now(timezone.utc)-timedelta(minutes=1)
        self.stamp = self.now.isoformat()
        self.profile = {
            'identity':{'verified':True,'email':OWNER},
            'edition':{'verified':True,'email':OWNER,'observed_at':self.stamp,'edition':'ic','source_url':LINK},
            'hubspot':{'portal_id':'32','owner_id':'10','se_owner_property':'se_owner'},
            'read_requests':{'crm':{'requested':True,'status':'verified','requested_at':self.stamp}},
            'organization':{'manager':{'email':LEAD}},
            'schedules':{'enabled':True,'recurring_requested':True,'state':'verified',
                         'authorization':{'owner':OWNER,'state':'chat_authorization_recorded',
                                          'source_requests':{'crm':self.stamp}}}}
        self.rows = [self.deal('123')]
        self.actor = {'accountId':32,'userInformation':{'ownerId':10,'email':OWNER}}
        self.calls = []
        self.sync()

    def sync(self):
        save(self.root/'workspace/profile.json',self.profile)

    def pod(self):
        scope={'owner_email':OWNER, 'manager_email':LEAD, 'portal_id':'32',
               'sales_owner_ids':['63'],'amount_property':'monthly','currency':'USD',
               'enabled':True,'verified':True,'source_url':LINK,'observed_at':self.stamp,
               'authorization_reference':'Verified permission for this specific pod'}
        self.profile['read_requests']['crm']['pod_review']=scope
        self.sync()
        return scope

    def deal(self, key, **fields):
        props={'dealname':'Fictional account', 'hs_object_id':key,'hubspot_owner_id':'63',
               'hs_is_closed':'false','hs_lastmodifieddate':self.stamp,'se_owner':'10',
               'hs_manual_forecast_category':'COMMIT','hs_next_step':QUESTION,
               'deal_currency_code':'USD','monthly':'2000.01'}
        return {'id':key,'properties':{**props,**fields}}

    @contextmanager
    def connector(self, root):
        yield self,'thread'

    def call(self,method,params,timeout):
        self.assertEqual(method,'mcpServer/tool/call')
        tool,args=params['tool'],params['arguments']
        self.calls.append((tool,args))
        if tool=='hubspot.get_user_details':
            return {'structuredContent':self.actor}
        self.assertEqual(tool,'hubspot.search_crm_objects')
        filters=args['filterGroups'][0]['filters']
        requested=next((r['values'] for r in filters if r['propertyName']=='hs_object_id'),None)
        selected=[row for row in self.rows if not requested or row['id'] in requested]
        offset=args.get('offset') or 0
        page=selected[offset:offset+100]
        data={'total':len(selected),'results':page}
        if offset+100<len(selected):
            data['offset']=offset+100
        return {'structuredContent':data}

    def run_cli(self,packet=None,delta=0):
        return signals.execute(self.root,packet,connect=self.connector,now=self.now+timedelta(minutes=delta))

    def receipt(self,scan,**changes):
        row=scan['candidates'][0]
        item=dict(id=row['id'], version=row['version'], checked_at=self.stamp,
                  decision='actionable',verified_readback=True,latest_context_checked=True,
                  technical_gap_open=True,can_help_now=True,quote=QUESTION,
                  change='IT added a mapping requirement.',blocker='Migration validity is unproven.',
                  action='Test the migration with synthetic records.',
                  safe_sample_feasible=True,migration_fit_verified=True,forecast_conflict_verified=True)
        return {'scan_id':scan['scan_id'],'role':self.profile['edition']['edition'],
                'owner_email':OWNER,'portal_id':'32','decisions':[{**item,**changes}]}

    def test_scout_is_scoped_and_cheap_across_more_than_a_thousand_deals(self):
        self.pod()
        self.rows=[self.deal(str(i),hs_next_step='Follow up with the rep about an unanswered email.')
                   for i in range(1,1100)]
        self.rows.extend([self.deal('1200',se_owner=None),self.deal('1700',se_owner=None)])
        scan=self.run_cli()
        self.assertEqual((scan['examined'],scan['pending']),(1101,2))
        self.assertEqual(len(self.calls),13)
        self.assertNotIn('mapping',json.dumps(scan))
        self.assertNotIn('Fictional',json.dumps(scan))
        groups=self.calls[-1][1]['filterGroups']
        self.assertEqual(len(groups),2)
        pod={r['propertyName']:r for r in groups[-1]['filters']}
        self.assertEqual(pod['monthly']['operator'],'GT')
        self.assertEqual(pod['monthly']['value'],'2000')
        self.assertEqual(pod['hubspot_owner_id']['values'],['63'])
        self.assertEqual(pod['se_owner']['operator'],'NOT_HAS_PROPERTY')
        self.assertIsNone(signals.public(self.root))
        self.run_cli(self.receipt(scan,coverage_gap_verified=True))
        card=signals.public(self.root)['items'][0]
        self.assertEqual(card['tags'],['SE help needed','Forecast risk','Build Before You Buy'])
        self.assertEqual(self.run_cli()['pending'],1)

    def test_own_profile_pipeline_reuses_complete_owner_inventory(self):
        self.pod()
        self.profile['hubspot']['se_status_property']='se_status'
        self.sync()
        self.rows=[self.deal('1',se_status='Active',dealname='My active deal',closedate='2027-01-15'),
                   self.deal('2',se_status='Tracking',dealname='My tracking deal'),
                   self.deal('3',se_status='Completed'),
                   self.deal('4',se_owner=None,se_status='Active',dealname='Unassigned deal')]
        self.assertEqual(signals.own_pipeline(self.root,now=self.now)['state'],'unavailable')
        scan=self.run_cli()
        self.assertEqual(len(self.calls),2)
        self.assertNotIn('My active deal',json.dumps(scan))
        result=signals.own_pipeline(self.root,now=self.now)
        self.assertEqual(result['state'],'verified')
        self.assertEqual([(row['id'],row['status']) for row in result['deals']],[('1','Active'),('2','Tracking')])
        self.assertEqual(result['deals'][0]['close_date'],'2027-01-15')
        self.assertEqual(result['deals'][0]['url'],'https://app.hubspot.com/contacts/32/record/0-3/1')
        self.assertNotIn(QUESTION,json.dumps(result))
        self.rows=[self.deal('5',se_status='Tracking',dealname='')]
        self.run_cli(delta=5)
        self.assertEqual(signals.own_pipeline(self.root,now=self.now+timedelta(minutes=5))['state'],'partial')
        self.profile['hubspot']['owner_id']='11'
        self.sync()
        self.assertEqual(signals.own_pipeline(self.root,now=self.now)['state'],'unavailable')

    def test_routine_deals_noise_and_closed_evidence_stay_quiet(self):
        self.rows=[self.deal(str(i),hs_next_step=s) for i,s in enumerate((
            'Send another reminder.', 'Migration approved. Test passed.',
            'Follow up with the rep about migration tests.',
            'Waiting for IT to confirm an integration.',
            'No technical blockers with the migration test.',
            'Finance needs signatures.', 'Unclear proposal.'),1)]
        self.rows.extend([self.deal('92',hs_lastmodifieddate=(self.now-timedelta(days=16)).isoformat()),
                          self.deal('93',hs_next_step='Validate API access.',hs_manual_forecast_category='PIPELINE')])
        self.assertEqual(self.run_cli()['pending'],0)
        self.assertIsNone(signals.public(self.root))

    def test_no_implicit_pod_or_cross_manager_scope(self):
        self.assertFalse(self.run_cli()['pod'])
        self.assertEqual(len(self.calls[-1][1]['filterGroups']),1)
        scope=self.pod()
        for key,value in [('manager_email','other@example.test'),('portal_id','44'),('enabled',False),
                          ('currency',''),('observed_at',(self.now-timedelta(days=15)).isoformat()),
                          ('authorization_reference',''),('sales_owner_ids',[])]:
            original=scope[key]
            scope[key]=value
            self.sync()
            self.assertFalse(self.run_cli()['pod'])
            scope[key]=original

    def test_next_steps_cannot_override_resolutions_or_forecast_counterevidence(self):
        self.profile['hubspot']['se_notes_property']='se_notes'
        self.sync()
        self.rows=[self.deal('1',description='The migration pilot passed.'),
                   self.deal('2',hs_next_step=QUESTION+' The test passed.'),
                   self.deal('3',se_notes='No technical blockers remain.'),
                   self.deal('4',hs_next_step='Validate API access.'),
                   self.deal('5',se_notes='Forecast is on track.')]
        scan=self.run_cli()
        row,=scan['candidates']
        self.assertEqual((row['id'],row['flags'],row['forecast']),('5',['migration'],None))
        self.run_cli(self.receipt(scan))
        self.assertEqual(signals.public(self.root)['items'][0]['tags'],['Build Before You Buy'])
        # An unrelated approval does not close an open need.
        self.rows=[self.deal('6',se_notes='Security review approved.')]
        self.assertEqual(self.run_cli()['candidates'][0]['flags'],['forecast','migration'])

    def test_reopened_or_unpassed_tests_survive_without_reusing_old_quote(self):
        renewal='IT now requires a new migration trial.'
        self.rows=[self.deal('1',hs_next_step=QUESTION+' The pilot passed. '+renewal)]
        scan=self.run_cli()
        with self.assertRaises(ValueError):
            self.run_cli(self.receipt(scan))
        self.run_cli(self.receipt(self.run_cli(),quote=renewal))
        self.assertEqual(signals.public(self.root)['items'][0]['quote'],renewal)
        self.rows=[self.deal('1',hs_next_step=QUESTION+' No technical blockers remain. '+renewal)]
        self.assertEqual(signals.evidence(self.rows[0]['properties'],['hs_next_step'])[0],[renewal])
        self.rows=[self.deal('2',hs_next_step='SSO has not yet passed.')]
        self.assertEqual(self.run_cli()['candidates'][0]['flags'],['forecast'])

    def test_optional_future_and_non_solutioning_work_does_not_use_the_shortlist(self):
        self.rows=[self.deal(str(i),hs_next_step=s) for i,s in enumerate((
            'Buyer may need a migration test.', 'IT might require an API test.',
            'Migration proof is optional.', 'IT needs an API test after signing.',
            'No migration sample needed.', 'Buyer needs no migration test.',
            'The vendor owns the migration test.', 'An important form needs approval.',
            'The migration test is not required.'),1)]
        self.rows.append(self.deal('10',hs_next_step='IT needs API validation by May 8.'))
        self.assertEqual([c['id'] for c in self.run_cli()['candidates']],['10'])

    def test_pod_checks_distinguish_actual_help_from_missing_owner_property(self):
        self.pod()
        self.profile['hubspot']['se_status_property']='se_status'
        self.sync()
        self.rows=[self.deal('1',se_owner=None,description='Another SE is already involved.'),
                   self.deal('2',se_owner=None,description='No SE support needed.'),
                   self.deal('3',se_owner=None,se_status='Engaged'),
                   self.deal('4',se_owner=None,description='No SE assigned.')]
        scan=self.run_cli()
        self.assertEqual([c['id'] for c in scan['candidates']],['4'])
        self.run_cli(self.receipt(scan,coverage_gap_verified=True))
        self.assertIn('SE help needed',signals.public(self.root)['items'][0]['tags'])

    def test_action_must_be_concrete_and_grounded_in_the_quoted_problem(self):
        for bad in [dict(action='Test SSO token expiry.'),dict(action='Review the status.'),
                    dict(action='Test migration with production records.'),
                    dict(blocker='Migration might cause a problem.'),dict(blocker='The rep owns migration testing.'),
                    dict(change='IT accepted the migration proof.')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_cli(self.receipt(self.run_cli(),**bad))
            self.assertIsNone(signals.public(self.root))
        self.run_cli(self.receipt(self.run_cli(),action='Validate the import with synthetic records.'))
        self.assertIsNotNone(signals.public(self.root))

    def test_forecast_and_migration_use_the_quoted_need_not_other_sentences(self):
        self.rows=[self.deal('1',hs_next_step='Buyer needs a migration demo.',hs_manual_forecast_category='PIPELINE')]
        self.assertEqual(self.run_cli()['pending'],0)
        self.rows=[self.deal('1',hs_next_step='Could you validate the migration mapping?',
                             hs_manual_forecast_category='PIPELINE')]
        self.assertEqual(self.run_cli()['candidates'][0]['flags'],['migration'])
        quote='Test the migration in a sandbox.'
        self.rows=[self.deal('2',hs_next_step='SSO is blocking signing. '+quote)]
        self.run_cli(self.receipt(self.run_cli(),quote=quote))
        self.assertEqual(signals.public(self.root)['items'][0]['tags'],['Build Before You Buy'])

    def test_partial_review_cannot_resurrect_an_earlier_verdict(self):
        self.rows=[self.deal('1'),self.deal('2')]
        scan=self.run_cli()
        packet=self.receipt(scan)
        second=scan['candidates'][1]
        packet['decisions'].append(dict(packet['decisions'][0],id=second['id'],version=second['version'],
                                        latest_context_checked=False))
        with self.assertRaises(ValueError):
            self.run_cli(packet)
        self.assertEqual(self.run_cli()['pending'],2)
        self.assertIsNone(signals.public(self.root))

    def test_reject_wrong_currency_equal_threshold_assigned_and_closed(self):
        self.pod()
        for change in [{'monthly':'2000'},{'monthly':'1900'},{'monthly':'NaN'},
                       {'deal_currency_code':'EUR'},{'hubspot_owner_id':'666'},
                       {'se_owner':'OTHERS'},{'hs_is_closed':'true'}]:
            self.rows=[self.deal('123', **{'se_owner':None,**change})]
            with self.assertRaises(ValueError):
                self.run_cli()

    def test_approved_scope_revoked_or_disabled_before_or_during_read(self):
        scan=self.run_cli()
        self.run_cli(self.receipt(scan))
        self.assertIsNotNone(signals.public(self.root))
        self.profile['preferences']={'modules':{'deal_followthrough':False}}
        self.sync()
        self.calls.clear()
        self.assertEqual(self.run_cli()['state'],'disabled')
        self.assertEqual(self.calls,[])
        self.assertIsNone(signals.public(self.root))
        self.profile.pop('preferences')
        self.sync()
        original=self.call
        def stop(method,params,timeout):
            reply=original(method,params,timeout)
            self.profile['read_requests']['crm']['requested']=False
            self.sync()
            return reply
        with patch.object(self,'call',side_effect=stop):
            with self.assertRaises(ValueError):
                self.run_cli()
        self.assertEqual(len(self.calls),1)
        self.assertIsNone(signals.public(self.root))

    def test_no_action_stays_quiet_and_work_reopens_on_real_change(self):
        scan=self.run_cli()
        self.run_cli(self.receipt(scan,decision='no_action'))
        self.assertEqual(self.run_cli()['pending'],0)
        self.assertIsNone(signals.public(self.root))
        self.rows=[self.deal('123',hs_next_step='Security review needs SSO validation.')]
        self.assertEqual(self.run_cli()['pending'],1)

    def test_migration_and_forecast_require_separate_proof(self):
        scan=self.run_cli()
        self.run_cli(self.receipt(scan,safe_sample_feasible=False))
        self.assertEqual(signals.public(self.root)['items'][0]['tags'],['Forecast risk'])
        self.assertIsNone(signals.public(self.root,now=self.now+timedelta(days=2)))
        self.rows=[self.deal('123',hs_manual_forecast_category='PIPELINE')]
        next_scan=self.run_cli()
        self.run_cli(self.receipt(next_scan))
        self.assertEqual(signals.public(self.root)['items'][0]['tags'],['Build Before You Buy'])

    def test_false_or_partial_verdict_cannot_become_a_card(self):
        for mismatch in [{'quote':'Missing'}, {'action':'Follow up with customer about the migration.'},
                         {'action':'Ping the AE.'}, {'can_help_now':False}, {'technical_gap_open':False},
                         {'contradicted':True}, {'conflicting_evidence':True}, {'scope_changed':True},
                         {'latest_reply_at':(self.now+timedelta(seconds=1)).isoformat()},
                         {'portal_id':'99'}, {'deal_id':'456'}, {'owner_email':'other@example.test'},
                         {'latest_context_checked':False}, {'version':'old'}, {'checked_at':'yesterday'}]:
            scan=self.run_cli()
            with self.assertRaises(ValueError):
                self.run_cli(self.receipt(scan,**mismatch))
            self.assertIsNone(signals.public(self.root))

    def test_recheck_exact_versions_and_reject_unscoped_review_ids_before_any_read(self):
        scan=self.run_cli()
        self.calls.clear()
        with self.assertRaises(ValueError):
            self.run_cli(self.receipt(scan,id='711'))
        self.assertEqual(self.calls,[])
        self.rows=[self.deal('123',hs_next_step='Buyer accepted the export.')]
        with self.assertRaises(ValueError):
            self.run_cli(self.receipt(scan))
        self.assertIsNone(signals.public(self.root))

    def test_wrong_actor_and_contradictory_paging_are_not_success(self):
        self.actor['portalId']=1234
        with self.assertRaises(ValueError):
            self.run_cli()
        self.actor.pop('portalId')
        self.rows=[self.rows[0]]*2
        with self.assertRaises(ValueError):
            self.run_cli()
        with self.assertRaises(ValueError):
            list(signals.inventory(lambda *_:{'total':0,'results':[],'hasMore':True},
                                    signals.authority(self.root,self.now)))

    def test_direct_reports_and_role_are_verified(self):
        self.profile['edition']['edition']='manager'
        self.profile['leadership']={'source_reads_enabled':True}
        self.sync()
        self.assertEqual(self.run_cli()['state'],'disabled')
        roster={'manager_email':OWNER,'verified':True,'observed_at':self.stamp,'source_url':LINK,
                'members':[dict(id='one',manager_email=OWNER,relationship='direct_report',name='Fictional SE',
                                work_email='report@example.test',slack_id='U123456789',
                                hubspot_owner_verified=True,hubspot_owner_id='11')]}
        path=self.root/'workspace/leadership/roster.json'
        save(path,roster)
        self.rows=[self.deal('123',se_owner='11')]
        scan=self.run_cli()
        self.run_cli(self.receipt(scan))
        self.assertIsNotNone(signals.public(self.root))
        self.rows[0]['properties']['description']='IT accepted the migration proof.'
        self.assertEqual(self.run_cli()['pending'],0)
        self.assertIsNone(signals.public(self.root))
        roster['members'].append(dict(roster['members'][0],id='two',work_email='second@example.test'))
        save(path,roster)
        self.assertEqual(self.run_cli()['state'],'disabled')
        roster['members'].pop()
        roster['members'][0]['hubspot_owner_verified']=False
        save(path,roster)
        self.assertIsNone(signals.public(self.root))
        with self.assertRaises(ValueError):
            self.run_cli()


if __name__ == '__main__':
    unittest.main()
