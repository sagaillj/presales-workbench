"""Offline checks. No source access, real logos or private profiles."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
sys.path.append(str(ROOT/'scripts'))
import contributor_profile
import deal_signals
import pipeline_activity
import profile_visuals
from refresh_profile_visuals import check
from usage_reporting import save
import workbench_edition

EMAIL = 'alex@example.invalid'
SLACK = 'U00000001'
AVATAR = 'https://ca.slack-edge.com/T00000001-U00000001-abcde-192'


class Visuals(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.folder=self.root/'workspace/personal'
        self.path=self.root/'workspace/profile.json'
        self.profile={'mode':'personal','identity':{'email':EMAIL,'verified':True,'name':'Alex Example'},
                      'hubspot':{'portal_id':'53','owner_id':'45'},
                      'read_requests':{'crm':{'requested':True,'status':'verified'}}}
        self.now=datetime.now(timezone.utc).isoformat()
        save(self.path,self.profile)
        self.actor={'accountId':'53','userInformation':{'email':EMAIL,'ownerId':'45'}}
        self.page={'results':[{'id':'17','properties':{
            'dealname':'Example','solutions_engineer_owner':'45','solutions_engineer_status_53':'Active',
            'amount':'741.41','deal_currency_code':'USD','closedate':'2027-01-02','hs_is_closed':'false'
        }}],'total':1}
        self.calls=[]

    @contextmanager
    def connect(self,root):
        yield self,'fixture'

    def call(self,_,params,**kwargs):
        tool=params['tool']
        self.calls.append(tool)
        if tool=='hubspot.get_user_details':
            return {'structuredContent':self.actor}
        self.assertEqual(tool,'hubspot.search_crm_objects')
        self.assertIn('deal_currency_code',params['arguments']['properties'])
        return {'structuredContent':self.page}

    def test_first_read_without_recurring_approval_and_partial_retention(self):
        self.assertEqual(check(self.root)['pipeline'],'unavailable')
        with self.assertRaises(ValueError):
            profile_visuals.refresh(self.root,recurring=True,connect=self.connect)
        self.assertEqual(self.calls,[])
        profile_visuals.refresh(self.root,connect=self.connect)
        row=deal_signals.own_pipeline(self.root)['deals'][0]
        self.assertEqual((row['close_date'],row['amount'],row['currency']),('2027-01-02',741.41,'USD'))
        self.assertEqual(check(self.root)['deals'],1)
        before=(self.folder/profile_visuals.INVENTORY).read_bytes()
        self.page['total']=2
        with self.assertRaises(ValueError):
            profile_visuals.refresh(self.root,connect=self.connect)
        self.assertEqual(before,(self.folder/profile_visuals.INVENTORY).read_bytes())
        self.actor['accountId']='54'
        with self.assertRaises(ValueError):
            profile_visuals.refresh(self.root,connect=self.connect)
        self.profile['read_requests']['crm']['requested']=False
        save(self.path,self.profile)
        self.assertFalse(deal_signals.own_pipeline(self.root)['deals'])
        self.profile['read_requests']['crm']['requested']=True
        self.profile['identity']['email']='someone.else@example.invalid'
        save(self.path,self.profile)
        self.assertFalse(deal_signals.own_pipeline(self.root)['deals'])

    def test_identity_and_directory_filters(self):
        who=self.profile['identity']
        native={'result':f'User ID: {SLACK}\nEmail: {EMAIL}\nTitle: Solutions Engineer\nImage 192: {AVATAR}'}
        self.assertEqual(workbench_edition.receipt(self.profile,native)['avatar_url'],AVATAR)
        self.assertNotIn('avatar_url',workbench_edition.receipt(self.profile,{'result':native['result'].replace(AVATAR,'https://example.invalid/x')}))
        with self.assertRaises(ValueError):
            workbench_edition.receipt(self.profile,{'result':native['result']+'\nUser ID: U00000002'})
        who.update(slack_id=SLACK,avatar_url=AVATAR.replace(SLACK,'U00000002'))
        self.assertNotIn('avatar_url',contributor_profile.workspace_identity(self.folder,who))
        person={**who,'avatar_url':AVATAR,'verified_at':self.now}
        save(self.folder/'workbench-usage-directory.json',{'people':{EMAIL:person}})
        self.assertEqual(contributor_profile.workspace_identity(self.folder,who)['avatar_url'],AVATAR)
        self.assertNotIn('avatar_url',contributor_profile.workspace_identity(self.folder,{**who,'verified':False}))

    def test_signed_in_profile_receipt_requires_approved_matching_user(self):
        who=self.profile['identity']
        who.update(slack_id=SLACK,slack_workspace_id='T00000001')
        save(self.path,self.profile)
        photo={'verified':True,'email':EMAIL,'slack_id':SLACK,'workspace_id':'T00000001',
               'observed_at':self.now,'avatar_url':AVATAR}
        source=self.folder/'profile-input/headshot.json'
        save(source,photo)
        with self.assertRaises(ValueError):
            profile_visuals.import_headshot(self.root)
        self.profile['read_requests']['slack']={'requested':True,'status':'approved'}
        save(self.path,self.profile)
        profile_visuals.import_headshot(self.root)
        self.assertEqual(check(self.root)['headshot'],'available')
        for change in ({'email':'other@example.invalid'},{'slack_id':'U00000002'},{'workspace_id':'T00000010'},
                       {'avatar_url':AVATAR+'?secret=1'},{'verified':False}):
            save(source,{**photo,**change})
            with self.assertRaises(ValueError):
                profile_visuals.import_headshot(self.root)
            self.assertEqual(check(self.root)['headshot'],'available')
        who['email']='other@example.invalid'
        save(self.path,self.profile)
        self.assertEqual(check(self.root)['headshot'],'missing')

    def test_brands_require_exact_owner_and_validated_local_images(self):
        profile_visuals.refresh(self.root,connect=self.connect)
        access=pipeline_activity.authorize(self.profile,None,'')
        folder=self.folder/profile_visuals.IMAGES
        logo=(ROOT/'app/branding/hex-icon.png').read_bytes()
        h=sha256(logo).hexdigest()
        packet={'verified':True,'observed_at':self.now,'email':EMAIL,'portal_id':'53','owner_id':'45','deal_id':'17',
                'company':{'company_id':'32','name':'Example','domain':'example.invalid','sha256':h},
                'partner':{'company_id':'33','name':'Partner','domain':'example.invalid/foo','sha256':h}}
        source=self.folder/'profile-input'
        save(source/'17.json',packet)
        for key in ('company','partner'):
            (source/f'17-{key}.png').write_bytes(logo)
        profile_visuals.import_logos(self.root)
        (source/'17-company.png').write_bytes(b'bad image')
        profile_visuals.import_logos(self.root)
        self.assertEqual((folder/'17-company.png').read_bytes(),logo)
        def project(member=''):
            scope=(*access[:6],member,False)
            return pipeline_activity.enrich(deal_signals.own_pipeline(self.root),self.folder,scope,member)['deals'][0]
        self.assertEqual(project()['company_website'],'https://example.invalid/')
        self.assertNotIn('website',project()['partner'])
        self.assertIn('/profile-logo/17/partner/',project()['partner']['logo_url'])
        self.assertIn('member=person1',project('person1')['logo_url'])
        self.assertEqual(check(self.root)['company_logos'],1)
        (folder/'17-company.png').write_bytes(b'not an image')
        self.assertNotIn('logo_url',project())
        save(folder/'17.json',{**packet,'email':'other@example.invalid'})
        self.assertNotIn('partner',project())
        save(folder/'17.json',{**packet,'deal_id':'18'})
        self.assertNotIn('partner',project())


if __name__=='__main__':
    unittest.main()
