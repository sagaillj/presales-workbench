from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import threading
import json
from unittest.mock import patch

import sys
from pathlib import Path as _AppPath
sys.path.insert(0, str(_AppPath(__file__).resolve().parents[1] / 'app'))

import deal_assignment_fast as intake
from usage_reporting import save


class FastDealIntakeTest(unittest.TestCase):
    now = datetime(2026, 12, 14, 15, tzinfo=timezone.utc)
    settings = {'email': 'se@example.test', 'portal': 53, 'owner': '101', 'status_property': 'status'}
    old = {'dealname': 'Historical deal', 'status': 'Tracking'}
    new = {'dealname': 'New deal', 'status': 'Under Review'}

    def profile(self):
        email = self.settings['email']
        return {'identity':{'email':email, 'verified':True}, 'edition':{
                'email':email, 'verified':True, 'edition':'ic','source_url':'https://app.slack.com/team/U12345678',
                'observed_at':datetime.now(timezone.utc).isoformat()},
                'hubspot':{'portal_id':53,'owner_id':'101','se_owner_property':'se','se_status_property':'status'},
                'read_requests':{k:{'requested':True} for k in ('crm','slack')},
                'schedules':{'enabled':True,'state':'verified','timezone_verified':True,'recurring_requested':True,
                    'timezone':'America/New_York','authorization':{'owner':email, 'local_polling':True,
                    'state':'chat_authorization_recorded'}, 'light':{'enabled':True,'local_polling':True},
                    'jobs':[{'kind':'daily','readback':{'status':'ACTIVE'}}]}}

    def test_scheduling_is_hourly_and_bound_to_recurring_approval(self):
        profile = self.profile()
        settings = intake.policy(Path('.'), profile)
        self.assertFalse(settings['calendar'])
        self.assertTrue(intake.intake_slot(self.now, intake.portable_preferences(profile)))
        for field, value in (('enabled',False),('state','changes_pending'),('authorization',{})):
            changed = {**profile, 'schedules':{**profile['schedules'],field:value}}
            self.assertIsNone(intake.policy('.',changed))
        profile['schedules']['light']['deal_intake_enabled']=False
        self.assertIsNone(intake.policy('.',profile))
        profile = self.profile()
        profile['schedules']['light']={'enabled':True, 'local_times':['10:30'], 'deal_intake_enabled':True}
        self.assertTrue(intake.intake_slot(self.now+timedelta(minutes=30), intake.portable_preferences(profile)))
        profile['schedules']['authorization']['source_requests']={'crm':None}
        self.assertFalse(intake.policy('.',profile)['prepare'])

    def test_assignment_lifecycle_tracks_membership_and_eligibility(self):
        reconcile=lambda saved,rows:intake.reconcile(saved,rows,self.settings,self.now)
        first = reconcile({},{})
        denied = reconcile(first, {'1':{**self.new,'status':'Rejected'}})
        eligible = reconcile(denied, {'1': self.new})
        self.assertEqual(eligible['items']['1']['state'],'pending')
        lost = reconcile(eligible, {'1':{**self.new,'status':'Rejected'}})
        self.assertEqual(lost['items']['1']['state'],'withdrawn')
        returned = reconcile(reconcile(lost,{}), {'1':self.new})
        self.assertEqual(returned['items']['1']['generation'],2)
        returned['items']['1'].update(state='prepared',result={'welcome_draft':'Hello','rep_draft':'Prep?'})
        later = reconcile(returned, {'1':{**self.new, 'hs_lastmodifieddate':'2026-12-14T14:59:00Z'}})
        self.assertEqual(later['changes'],['1'])
        self.assertEqual(later['items']['1']['state'],'prepared')
        with TemporaryDirectory() as tmp:
            save(Path(tmp)/intake.LEDGER,later)
            state={'profile':self.profile(),'morning_plan':{}}
            intake.project(tmp,state)
            self.assertEqual([d['body'] for d in state['communications']['items']],['Hello','Prep?'])
            self.assertTrue(all(d['copy_only'] for d in state['communications']['items']))
            profile=self.profile()
            profile['hubspot']['owner_id']='102'
            state={'profile':profile,'morning_plan':{}}
            intake.project(tmp,state)
            self.assertFalse(state['morning_plan'])
            save(Path(tmp)/intake.LEDGER,reconcile(later,{}))
            state={'profile':self.profile(),'morning_plan':{}}
            intake.project(tmp,state)
            self.assertFalse(state['morning_plan'])

    def test_interrupted_attempt_cannot_reuse_a_saved_draft(self):
        class Client:
            def start_thread(self,**kwargs):return 'thread'
            def turn(self,*args,**kwargs):return 'interrupted'
            def call(self,*args,**kwargs):return {}
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            settings=intake.policy(folder,self.profile())
            entry={'run_id':'example','generation':1,'fingerprint':'fp','deal':self.new}
            save(folder/'fast-deal-intake-receipts/1-example-result.json',
                 {**intake.attempt_scope('1',entry,settings),'state':'prepared'})
            self.assertEqual(intake.launch(folder,folder,Client(),'1',entry,settings)['state'],'partial')
            Client.turn=lambda *args,**kwargs:'completed'
            entry['generation']=2
            self.assertEqual(intake.launch(folder,folder,Client(),'1',entry,settings)['state'],'partial')

    def test_local_polling_has_no_write_authority_and_receipts_survive_timeout(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            profile=self.profile()
            profile['permissions']={'create_private_deal_channels':True, 'update_se_status':True}
            profile['write_authorizations']=[{'feature_id':'private_deal_channels','authorized':True}]
            settings=intake.policy(folder,profile)
            self.assertFalse(any(settings[key] for key in ('send_personal_welcome','create_channel','update_status')))
            profile['read_requests']['crm']['status']='awaiting_chat_approval'
            self.assertIsNone(intake.policy(folder,profile))
            entry={'run_id':'test','generation':1,'fingerprint':'fp','deal':self.new,'attempt_at':self.now.isoformat()}
            class Client:
                last_started_model='gpt-6.2-sol'
                def start_thread(self,**kwargs):
                    self.options=kwargs
                    return 'fake'
                def turn(self,*args,**kwargs):
                    kwargs['collect_usage']({'inputTokens':7,'outputTokens':3,'cachedInputTokens':1,'totalTokens':10})
                    raise TimeoutError()
                def call(self,*args,**kwargs):
                    return {}
            client=Client()
            with self.assertRaises(TimeoutError):
                intake.launch(folder,folder,client,'1',entry,settings)
            self.assertTrue(client.options['canary'])
            row=intake.read(folder/'deal-intake-usage/2026-12-14/test.json',{})
            self.assertEqual(row['tokens']['totalTokens'],10)
            self.assertEqual(row['turn'],'interrupted')
            self.assertIsNone(row['reported_cost_usd'])
            self.assertGreater(row['estimated_api_usd'],0)
            def completed(*args,**kwargs):
                reply={**intake.attempt_scope('1',entry,settings),'state':'prepared',
                       'welcome_draft':'Team draft','rep_draft':'Rep draft'}
                kwargs['collect']({'type':'agentMessage','text':json.dumps(reply)})
                return 'completed'
            client.turn=completed
            entry['run_id']='second'
            self.assertEqual(intake.launch(folder,folder,client,'1',entry,settings)['state'],'prepared')

    def test_changed_account_or_incomplete_roster_fails_closed(self):
        class Client:
            def tool(self,thread,tool,args):
                if tool=='hubspot.get_user_details':
                    return {'structuredContent':{'accountId':53,'userInformation':{
                            'ownerId':101,'email':'se@example.test'},**self.changes}}
                return {'structuredContent':{'total':1,'results':[]}}
        client=Client()
        for identity in ({},{'email':'other@example.test'},{'portalId':99}):
            client.changes=identity
            with self.assertRaisesRegex(ValueError,'identity' if identity else 'total'):
                intake.roster(client,'fixture',{**self.settings,'owner_property':'se'})

    def test_crash_reclaims_only_read_only_claims(self):
        settings={**self.settings,'polling':True}
        baseline=intake.reconcile({}, {}, settings,self.now)
        rows={'1':self.new,'2':self.new}
        current=intake.reconcile(baseline,rows,settings,self.now)
        current['items']['1'].update(state='started', read_only=True)
        current['items']['2'].update(state='started', read_only=False)
        recovered=intake.reconcile(current,rows,settings,self.now+timedelta(hours=1))
        self.assertEqual(recovered['items']['1']['state'],'pending')
        self.assertEqual(recovered['items']['2']['state'],'started')

    def test_baseline_and_duplicate_assignment(self):
        first = intake.reconcile({}, {'1000': self.old}, self.settings, self.now)
        self.assertEqual(first['items'], {})
        new_rows = {'1000': self.old, '1001': self.new, '1002': {**self.new, 'status': 'Completed'}}
        observed = intake.reconcile(first, new_rows, self.settings, self.now+timedelta(minutes=5))
        self.assertEqual(list(observed['items']), ['1001'])
        observed['items']['1001']['state'] = 'started'
        later = intake.reconcile(observed, new_rows, self.settings, self.now+timedelta(minutes=10))
        self.assertEqual(later['items']['1001']['state'], 'started')
        with self.assertRaises(ValueError):
            intake.reconcile(first, new_rows, {**self.settings, 'owner': '999'}, self.now)

    def test_withdrawn_assignment_and_partial_project_as_expected(self):
        first = intake.reconcile({}, {'1000': self.old}, self.settings, self.now)
        second = intake.reconcile(first, {'1000': self.old, '1001': self.new}, self.settings, self.now)
        self.assertEqual(intake.reconcile(second, {}, self.settings, self.now)['items']['1001']['state'], 'withdrawn')
        second['items']['1001'].update(state='partial', result={'gap': 'Calendar access unavailable.'})
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save(folder/intake.LEDGER, second)
            state = {'profile':self.profile(), 'morning_plan': {}, 'progress': {'tasks': {}}}
            intake.project(folder, state)
            card = state['morning_plan']['first_touchpoints'][0]
            self.assertIn('Calendar access unavailable', card['why'])
            self.assertNotIn('communications', state)  # An uncertain attempt is never a fresh send.
            state = {'profile':self.profile(), 'morning_plan': {}, 'progress': {'tasks': {card['id']: {'done': True}}}}
            intake.project(folder, state)
            self.assertEqual(state['morning_plan'], {})

    def test_foreign_slack_channel_and_missing_result_do_not_confirm(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'outcome.json'
            self.assertEqual(intake.save_job_result(path, '1001')['state'], 'partial')
            save(path, {'deal_id': '1001', 'state': 'prepared', 'channel_url': 'https://evil.test/archives/C01HELLO',
                        'channel_id': 'C01HELLO', 'slack_team_id': 'E01HELLO'})
            self.assertNotIn('channel_url', intake.save_job_result(path, '1001'))

    def test_hourly_worker_drains_disjoint_claims_with_two_sessions(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            settings = {**self.settings, 'owner_property': 'se', 'status_property': 'status'}
            current = {'1000': self.old}
            now = [self.now]
            jobs = []
            barrier = threading.Barrier(2)

            class Connector:
                def __init__(self, *args):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *_):
                    pass

                def start_thread(self, **kwargs):
                    return 'canary'

            def work(root, folder, client, ident, entry, settings):
                jobs.append(ident)
                if ident in ('1001','1002'):
                    barrier.wait(timeout=3)
                claimed = intake.read(folder/intake.LEDGER, {})['items'][ident]
                self.assertEqual(claimed['state'], 'started')
                return {'state': 'prepared', 'welcome_draft': 'Hey team, looking forward to working together.'}

            def preferences():
                return {'enabled': True, 'timezone': 'America/New_York', 'times': ['10:00','11:00']}

            watcher = intake.Watcher(folder, folder, preferences, client=Connector, work=work, clock=lambda: now[0])
            with patch.object(intake, 'policy', return_value=settings), patch.object(intake, 'cli_binary', return_value='codex'), patch.object(intake, 'active_daily', return_value=None), patch.object(intake, 'roster', side_effect=lambda *_: current.copy()):
                self.assertEqual(watcher.tick()['items'], {})
                current.update({str(i): self.new for i in range(1001,1016)})
                now[0] += timedelta(minutes=5)
                self.assertIsNone(watcher.tick())
                now[0] += timedelta(minutes=55)
                observed = watcher.tick()
                self.assertEqual({row['state'] for row in observed['items'].values()}, {'prepared'})
                self.assertIsNone(watcher.tick())
                self.assertEqual(sorted(jobs), sorted(set(current)-{'1000'}))

    def test_rfp_and_six_distinct_questions_link_only_verified_workbooks(self):
        source = 'https://docs.google.com/spreadsheets/d/fictional-id/edit'
        verified = {'worksheet_url': source, 'worksheet_verified': True}
        self.assertEqual(intake.requirements_review({'requirements': {**verified, 'formal_rfp': True}})['url'], source)
        self.assertIsNone(intake.requirements_review({'requirements': {**verified, 'question_ids': ['a']*6}}))
        sixth = {'question_ids': list('abcdef')}
        self.assertEqual(intake.requirements_review({'requirements': {**verified, **sixth}})['label'], 'Requirements first pass')
        self.assertIsNone(intake.requirements_review({'requirements': {**sixth, 'worksheet_url': source}})['url'])

    def test_long_email_exchange_and_historical_reference(self):
        emails = [f'msg-{i}' for i in range(10)]
        self.assertIsNone(intake.requirements_review({'requirements': {'substantive_email_ids': [emails[0]]*10}}))
        self.assertEqual(intake.requirements_review({'requirements': {'substantive_email_ids': emails}})['label'],
                         'Email thread summary')
        precedent = {'url': 'https://work.slack.com/archives/C01A/p1797024896211689',
                     'name': 'Former Author', 'summary': 'The same setting was tested.'}
        result = intake.precedent_reference({'precedent': precedent})
        self.assertNotIn(precedent['name'], result['summary'])
        result = intake.precedent_reference({'precedent': {**precedent, 'current_employee_verified': True}})
        self.assertIn(precedent['name'], result['summary'])


if __name__ == '__main__':
    unittest.main()
