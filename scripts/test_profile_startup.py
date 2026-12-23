from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import profile_startup as startup
from usage_reporting import save, read


class ProfileStartup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/'workspace/profile.json'
        email='demo@example.invalid'
        self.profile={'mode':'personal','identity':{'verified':True,'email':email,'slack_id':'U00000001'},
            'edition':{'verified':True,'email':email,'edition':'ic',
                       'observed_at':datetime.now(timezone.utc).isoformat(),
                       'source_url':'https://app.slack.com/team/U00000001'},
            'schedules':{'state':'verified','enabled':True,'recurring_requested':True,
                         'authorization':{'owner':email,'state':'chat_authorization_recorded'}},
            'hubspot':{'portal_id':'53','owner_id':'45'},
            'read_requests':{'slack':{'requested':True},'crm':{'requested':True}}}
        self.photo='https://ca.slack-edge.com/T00000001-U00000001-abcde-192'
        self.calls=[]
        self.actor=email
        stub=patch.object(startup.manual_review,'active_daily',return_value=False)
        self.active=stub.start()
        self.addCleanup(stub.stop)
        save(self.path,self.profile)

    @contextmanager
    def connect(self,root):
        yield self,'fixture'

    def call(self,_,params,**kwargs):
        self.calls.append(params['tool'])
        return {'structuredContent':{'result':f'User ID: U00000001\nEmail: {self.actor}\nPhoto URL: {self.photo}'}}

    def test_resolve_missing_edition_and_directory_photo_before_pipeline(self):
        self.profile.pop('edition')
        save(self.path,self.profile)
        result={'result':f'User ID: U00000001\nEmail: {self.actor}\nTitle: Senior Solutions Engineer L2'}
        text=f'### Result 1 of 1\nUser ID: U00000001\nEmail: {self.actor}\nProfile Pic: [Photo]({self.photo})\n'
        with patch.object(startup,'native',side_effect=[result,{'results':text}]) as native, patch.object(startup.profile_visuals,'refresh') as crm:
            self.assertEqual(startup.recover(self.root,connect=self.connect),
                             dict(edition='checked',portrait='checked',pipeline='checked'))
            self.assertEqual(native.call_args.args[3]['keywords'],['demo'])
            self.assertEqual(read(self.path,{})['identity']['avatar_url'],self.photo)
            crm.assert_called_once()
        proof=startup.workbench_edition.receipt(self.profile,result)
        for invalid in (text.replace('00000001','00000002'),text.replace(self.actor,'other@example.invalid'),text+text):
            self.assertIsNone(startup.workbench_edition.directory_photo({'results':invalid},proof))

    def test_mismatch_and_unattended_feature_controls(self):
        self.profile['identity']['slack_workspace_id']='T00000001'
        with self.assertRaises(ValueError):
            startup.workbench_edition.receipt(self.profile,{'result':
                f'User ID: U00000001\nWorkspace ID: T00000002\nEmail: {self.actor}'})
        self.profile['preferences']={'automatic_features':{'features':{
            'slack_action_capture':False,'deal_context_research':False}}}
        self.assertEqual(startup.eligible(self.profile),set())

    def test_legacy_source_choice_does_not_grant_access(self):
        from onboarding import handoff,SOURCES
        self.assertIn(SOURCES['slack'],handoff(self.profile))
        self.assertEqual(self.profile['read_requests']['slack'],{'requested':True})

    def test_keeps_missing_sources_independent(self):
        with patch.object(startup.profile_visuals,'refresh',side_effect=ValueError) as crm:
            result=startup.recover(self.root,connect=self.connect)
            self.assertEqual(result,{'portrait':'checked','pipeline':'check_hubspot_access'})
            self.assertEqual(read(self.path,{})['identity']['avatar_url'],self.photo)
            self.assertEqual(startup.recover(self.root,connect=self.connect),{})
            crm.assert_called_once()
            self.assertTrue(crm.call_args.kwargs['recurring'])
        self.assertEqual(self.calls,['slack.slack_read_user_profile'])

    def test_does_not_change_identity_or_repeat_an_unsupported_photo_read(self):
        self.actor='other@example.invalid'
        self.profile['read_requests'].pop('crm')
        save(self.path,self.profile)
        self.assertEqual(startup.recover(self.root,connect=self.connect),{'portrait':'check_slack_access'})
        self.assertEqual(read(self.path,{}),self.profile)
        self.assertEqual(startup.recover(self.root,connect=self.connect),{})

    def test_skip_unapproved_demo_busy_and_healthy_workspaces(self):
        with patch.object(startup.profile_visuals,'refresh') as crm:
            for fields in ({'schedules':{}},{'mode':'demo'},{'read_requests':{}},{'identity':{}}):
                save(self.path,{**self.profile,**fields})
                self.assertEqual(startup.recover(self.root,connect=self.connect),{})
            save(self.path,self.profile)
            self.active.return_value=True
            self.assertEqual(startup.recover(self.root,connect=self.connect),{})
            self.active.return_value=False
            self.profile['identity']['avatar_url']=self.photo
            save(self.path,self.profile)
            with patch.object(startup.deal_signals,'own_pipeline',return_value={'state':'verified','deals':[]}):
                self.assertEqual(startup.recover(self.root,connect=self.connect),{})
            self.assertFalse(crm.called or self.calls)


if __name__=='__main__':
    unittest.main()
