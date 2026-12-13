"""Offline regressions for manager authorization, attribution, storage and coordination."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import contributor_profile as profiles
import manager_hourly
import manager_policy as policy
import manager_sources as sources
import manager_team_review as team
from leadership_pilot import Leadership

OWNER='lead@example.test'
REPORT='rep@example.test'
SLACK='https://app.slack.com/team/U0123456789'
CAL='https://calendar.google.com/event'
GONG='https://app.gong.io/call/1'
SCOPE={'email':OWNER,'name':'Manager','members':[
       {'id':'one','name':'First','work_email':REPORT},
       {'id':'two','name':'Second','work_email':'second@example.test'}]}


class ManagerIntegrity(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.path=self.root/'profiles.json'
        self.now=datetime.now(timezone.utc)-timedelta(seconds=10)
        self.stamp=self.now.isoformat()
        self.profile={'identity':{'verified':True,'email':OWNER},
                      'edition':{'email':OWNER,'verified':True,'source_url':SLACK,'observed_at':self.stamp,'edition':'manager'},
                      'leadership':{'source_reads_enabled':True},'hubspot':{'portal_id':'31'},
                      'read_requests':{'calendar':{'requested':True},'crm':{'requested':True}},
                      'schedules':{'state':'verified','enabled':True,'timezone':'America/New_York',
                                   'timezone_verified':True,'recurring_requested':True,
                                   'light':{'enabled':True,'local_polling':True},
                                   'jobs':[{'kind':'daily','readback':{'status':'ACTIVE'}}],
                                   'authorization':{'owner':OWNER,'local_polling':True,
                                                    'state':'chat_authorization_recorded'}}}
    def packet(self, people):
        return {'owner_email':OWNER,'verified':True,'observed_at':self.stamp,'people':people}

    def test_preserve_invalid_wrong_owner_and_oversize(self):
        incoming=self.packet({'one':{}})
        for raw in (b'{',b'{}',b' '*2000,json.dumps({**incoming,'owner_email':REPORT}).encode()):
            self.path.write_bytes(raw)
            with patch.object(profiles,'PACKET_LIMIT',1000), self.assertRaises(ValueError):
                profiles.merge_packet(self.path,SCOPE,incoming)
            self.assertEqual(self.path.read_bytes(),raw)
        self.path.write_bytes(json.dumps(incoming).encode())
        before=self.path.read_bytes()
        with patch.object(profiles,'PACKET_LIMIT',len(before)),self.assertRaises(ValueError):
            profiles.merge_packet(self.path,SCOPE,self.packet({'two':{}}))
        self.assertEqual(self.path.read_bytes(),before)

    def test_legacy_migration_recovery_and_missing_segment(self):
        receipts=[{'checked_at':(self.now-timedelta(days=7*n)).isoformat(),'verified':True,
                   'deals':[{'id':'0123','payload':'x'*600}]} for n in range(8)]
        original=self.packet({'one':{'pipeline_reviews':receipts},'two':{}})
        raw=json.dumps(original).encode()
        self.path.write_bytes(raw)
        with patch.object(profiles,'PACKET_LIMIT',3000):
            backup=profiles.migrate_profiles(self.path,SCOPE)
            self.assertEqual(backup.read_bytes(),raw)
            self.assertLess(self.path.stat().st_size,3000)
            self.assertEqual(profiles.load_profiles(self.path,SCOPE),original)
            segments=list((self.root/'contributor-inventories').glob('*.json'))
            self.assertEqual(len(segments),1)
            before=self.path.read_bytes()
            segments[0].write_text('{}')
            with self.assertRaises(ValueError):
                profiles.merge_packet(self.path,SCOPE,self.packet({'one':{}}))
            self.assertEqual(self.path.read_bytes(),before)

    def test_only_current_meeting_promotes_and_cancellation_needs_reconciliation(self):
        action={'source_id':'A','source_url':GONG,'verified':True,'title':'Research','speaker':'Manager',
                'assignee_email':OWNER,'observed_at':self.stamp,'excerpt':'I will research','offset':'00:03'}
        summary={'verified':True,'text':'Review','source_url':GONG,'actions':[action,{**action,'assignee_email':REPORT}]}
        event={'id':'M','verified':True,'status':'confirmed','observed_at':self.stamp,'source_url':CAL,
               'starts_at':(self.now-timedelta(hours=2)).isoformat(),
               'ends_at':(self.now-timedelta(hours=1)).isoformat(),'summary':summary}
        def packet(row):
            return self.packet({'one':{'meetings':[row]}})
        incoming=packet(event)
        saved=profiles.merge_packet(self.path,SCOPE,incoming)
        self.assertEqual(len(profiles.manager_actions(SCOPE,incoming,saved)[0]),1)
        cancel=packet({**event,'status':'cancelled','observed_at':datetime.now(timezone.utc).isoformat()})
        saved=profiles.merge_packet(self.path,SCOPE,cancel)
        actions,gaps=profiles.manager_actions(SCOPE,cancel,saved)
        self.assertFalse(actions)
        self.assertEqual(gaps[0]['meeting_id'],'M')
        self.assertFalse(profiles.manager_actions(SCOPE,incoming,saved)[0])
        self.assertIsNone(manager_hourly.match_report([{'email':OWNER},{'email':REPORT}],
                          {**SCOPE,'members':[SCOPE['members'][0]]*2}))

    def test_exact_scoped_identities_and_policy_revision(self):
        grants=policy.team_access(self.profile,SCOPE)
        self.assertEqual(grants['allowed'],['calendar','crm'])
        self.profile['read_requests']['crm']['requested']=False
        current=policy.team_access(self.profile,SCOPE)
        self.assertNotEqual(grants['revision'],current['revision'])
        self.assertEqual(current['allowed'],['calendar'])
        account={'accountId':31,'userInformation':{'email':OWNER}}
        self.assertTrue(policy.crm_matches(account,OWNER,'31'))
        self.assertFalse(policy.crm_matches({**account,'portalId':32},OWNER,'31'))
        self.assertFalse(policy.crm_matches(account,OWNER,None))
        self.assertIsNone(team.owner_id(lambda *args:{'owners':[{'isActive':True,'ownerId':1,'name':'First'}]},
                                        SCOPE['members'][0]))
        slack={'result':f'Email: {OWNER}\nUser ID: U12345678\nTeam ID: T12345678'}
        self.assertTrue(policy.slack_matches(slack,OWNER,'T12345678'))
        self.assertFalse(policy.slack_matches({**slack,'workspace_id':'T99999999'},OWNER,'T12345678'))

    def test_pending_only_with_backoff_and_no_hex_for_calls(self):
        now=datetime(2026,12,9,11,tzinfo=timezone.utc)
        scope={**SCOPE,'members':SCOPE['members'][:1]}
        incoming={**self.packet({'one':{'weeks':{'2026-12-07':{'pipeline':'verified','calls':'partial',
                     'pending_ids':{'calls':['missing']}}}}}),'observed_at':now.isoformat()}
        data=profiles.merge_packet(self.path,scope,incoming,at=now)
        self.assertFalse(profiles.plan(scope,data,[],at=now))
        due=profiles.plan(scope,data,[],at=now+timedelta(hours=1))
        self.assertEqual(due[0]['pending_ids'],{'calls':['missing']})
        self.assertEqual(team.lanes(scope,[],due),{'hex':None,'hubspot':[]})

    def test_coalescing_and_revocation(self):
        waiting=Event()
        release=Event()
        valid=[True]
        config={'email':OWNER,'timezone':'America/New_York','policy':policy.team_access(self.profile,SCOPE),
                'valid_scope':lambda:valid[0]}
        def work(*args):
            waiting.set()
            release.wait(2)
            return {'calendar_state':'verified'}
        with patch.object(sources,'_read_prep',side_effect=work) as read, ThreadPoolExecutor(3) as executor:
            requests=[executor.submit(sources.collect,self.root,SCOPE,config,{},preview=False) for _ in range(3)]
            self.assertTrue(waiting.wait(2))
            release.set()
            for future in requests:
                self.assertEqual(future.result()['calendar_state'],'verified')
            read.assert_called_once()
            valid[0]=False
            self.assertFalse(sources.collect(self.root,SCOPE,config,{},preview=False))

    def test_manager_prep_never_queries_unapproved_or_mismatched_portal(self):
        calls=[]
        upcoming=self.now+timedelta(minutes=20)
        event={'id':'M','status':'confirmed','start':upcoming.isoformat(),'summary':'1:1',
               'url':CAL,'attendees':[{'email':OWNER},{'email':REPORT}]}
        class Client:
            def call(self,_,params,**kw):
                tool=params['tool']
                calls.append(tool)
                return {'structuredContent':{
                    'google_calendar.get_profile':{'email':OWNER},
                    'google_calendar.search_events':{'events':[event]},
                    'google_calendar.batch_read_event':{'responses':[event]},
                    'hubspot.get_user_details':{'accountId':31,'portalId':42,'userInformation':{'email':OWNER}}
                }[tool]}
        @contextmanager
        def connect(root):
            yield Client(),'thread'
        for enabled in (True,False):
            self.profile['read_requests']['crm']['requested']=enabled
            config={'email':OWNER,'timezone':'America/New_York','policy':policy.team_access(self.profile,SCOPE),
                    'valid_scope':lambda:True}
            calls.clear()
            result=sources.collect(self.root,SCOPE,config,{},preview=False,observed=self.now,connect=connect)
            self.assertEqual('hubspot.get_user_details' in calls,enabled)
            self.assertFalse(any(key.startswith('slack.') or key.startswith('hubspot.search') for key in calls))
            self.assertEqual(result['people']['one']['coverage']['crm'],'unavailable')

    def test_cadence_never_runs_a_pending_edit_or_unconfirmed_poll(self):
        self.assertTrue(manager_hourly.enabled_profile(self.profile,OWNER))
        self.profile['schedules']['authorization']['local_polling']=False
        self.assertFalse(manager_hourly.enabled_profile(self.profile,OWNER))
        self.profile['schedules']['light']['local_polling']=False
        self.profile['schedules']['state']='changes_pending'
        self.assertFalse(manager_hourly.enabled_profile(self.profile,OWNER))

    def test_parallel_transfer_then_authorized_hourly_quiet_replay(self):
        exact=[]
        corrected=[False]
        class Client:
            def call(self, _, params, **kwargs):
                tool,req=params['tool'],params['arguments']
                if tool=='hubspot.get_user_details':
                    return {'structuredContent':{'accountId':31,'userInformation':{'email':OWNER}}}
                if tool=='hubspot.search_owners':
                    email=req['searchQuery']
                    first=email==REPORT
                    return {'structuredContent':{'owners':[{'ownerId':1 if first else 2,'name':'First' if first else 'Second',
                                                        'email':email,'isActive':True}]}}
                field=req['filterGroups'][0]['filters'][0]
                if field['propertyName']=='hs_object_id':
                    exact.append(field['values'])
                    if not corrected[0]:
                        return {'isError':True}
                    owner='2'
                else:
                    owner=field['values'][0]
                return {'structuredContent':{'results':[{'id':'777','properties':{
                    team.OWNER:owner,team.STATUS:'Tracking','hs_is_closed':'false','dealname':'Fixture'}}],'total':1}}
        @contextmanager
        def connect(_):
            yield Client(),'thread'
        result=team.collect(self.root,SCOPE,[['one'],['two']],self.profile['hubspot'],connect=connect)
        self.assertEqual(exact,[['777']])
        self.assertTrue(all(item['state']=='partial' for item in result.values()))
        corrected[0]=True
        pilot=Leadership(self.root,allow_sample=False)
        pilot.folder.mkdir(parents=True)
        roster={**SCOPE,'manager_email':OWNER,'verified':True,'source_url':SLACK,'observed_at':self.stamp,
                'members':[{**row,'slack_id':f'U0000000{n}','manager_email':OWNER,'relationship':'direct_report'}
                           for n,row in enumerate(SCOPE['members'])]}
        (pilot.folder/'roster.json').write_text(json.dumps(roster))
        path=pilot.folder.parent/'profile.json'
        path.write_text(json.dumps(self.profile))
        self.assertEqual(team.hourly(self.root,pilot.scope(),connect=None,authorized=lambda:False)['state'],'disabled')
        for _ in range(2):
            result=team.hourly(self.root,pilot.scope(),connect=connect)
            self.assertEqual(result['state'],'checked')
            self.assertEqual(result['deal_ids'],['777'])
            self.assertFalse(result['changes'])
        self.profile['read_requests']['crm']['requested']=False
        path.write_text(json.dumps(self.profile))
        self.assertEqual(team.hourly(self.root,pilot.scope(),connect=None)['state'],'disabled')


if __name__=='__main__':
    unittest.main()
