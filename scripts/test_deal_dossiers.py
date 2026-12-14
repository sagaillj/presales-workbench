"""Private dossier contract against an offline, verified scan. All data is synthetic."""
from contextlib import contextmanager, redirect_stdout
import importlib.util
import io
import json
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import deal_dossiers as dd
from usage_reporting import save

OWNER = 'owner@example.test'
URL = 'https://app.hubspot.com/contacts/32/record/0-3/'


class DossierTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/'workspace/personal'
        self.now = datetime.now(timezone.utc)
        self.stamp = self.now.isoformat()
        self.profile = {
            'identity':{'email':OWNER,'verified':True},
            'edition':{'verified':True,'edition':'ic','email':OWNER,'observed_at':self.stamp,
                       'source_url':'https://app.slack.com/team/U00000001'},
            'hubspot':{'portal_id':'32','owner_id':'10','se_owner_property':'owner'},
            'read_requests':{'crm':{'requested':True,'status':'verified','requested_at':self.stamp},
                             'calendar':{'requested':True,'status':'verified','requested_at':self.stamp}},
            'schedules':{'enabled':True,'recurring_requested':True,'state':'verified',
                         'authorization':{'owner':OWNER,'state':'chat_authorization_recorded',
                                          'source_requests':{'crm':self.stamp,'calendar':self.stamp}}}}
        save(self.root/'workspace/profile.json',self.profile)
        self.tags = dict(segment='manufacturing',size_band='mid-market', need='inventory sync')
        self.deal = dict(**self.tags,deal_id='123',name='Example',se_owner_id='10',
                         checked_at=self.stamp,changed_at=self.stamp,verified=True,
                         change='ERP team requested a pilot',blocker='Missing item mappings',
                         ask='Check sample coverage',next_step='Test the mapping',se_work='Built a synthetic pilot')
        self.win = dict(**self.tags,deal_id='555',verified=True,closed_won=True,reuse_approved=True,
                        customer_validated=True,access_verified=True,checked_at=self.stamp,won_at=self.stamp,
                        title='Sample bill of materials',lesson='Customer confirmed the sample synchronized order line items.',
                        artifact_url='https://docs.google.com/presentation/d/demo123/edit',source_url=URL+'555')
        self.props = {'dealname':'Example','owner':'10','hs_is_closed':'false','hs_lastmodifieddate':self.stamp}
        self.scan()

    @contextmanager
    def connector(self,root):
        yield self, 'session'

    def call(self,method,params,timeout):
        if params['tool']=='hubspot.get_user_details':
            return {'structuredContent':{'accountId':32,'userInformation':{'ownerId':10,'email':OWNER}}}
        rows = [{'id':'123','properties':self.props}] if self.props else []
        return {'structuredContent':{'total':len(rows),'results':rows}}

    def scan(self, offset=0):
        return dd.signals.execute(self.root,connect=self.connector,now=self.now+timedelta(hours=offset))

    def update(self,**changes):
        receipt = dict(role='ic',owner_email=OWNER,portal_id='32',deals=[self.deal],wins=[self.win])
        return dd.update(self.root,{**receipt,**changes},now=self.now)

    def deals(self, hours=0):
        return dd.summary(self.root,self.profile,now=self.now+timedelta(hours=hours))['deals']

    def test_one_precise_useful_example_reused_incrementally(self):
        earlier = dict(self.win,deal_id='556',source_url=URL+'556',won_at=(self.now-timedelta(days=2)).isoformat())
        self.assertEqual(self.update(wins=[self.win,earlier])['changed'],3)
        self.assertEqual(self.update()['changed'],0)
        row, = self.deals()
        self.assertEqual(row['source_url'],URL+'123')
        self.assertEqual(row['precedent']['source_url'],URL+'555')
        self.assertNotIn('wins',row)
        self.assertEqual(row['owner_email'],OWNER)
        self.update(wins=[],deals=[dict(self.deal,size_band='enterprise')])
        self.assertIsNone(self.deals()[0]['precedent'])
        self.update(wins=[],deals=[dict(self.deal,segment='e-commerce')])
        self.assertIsNone(self.deals()[0]['precedent'])
        self.update(wins=[],deals=[dict(self.deal,need='Tax calculation')])
        self.assertIsNone(self.deals()[0]['precedent'])

    def test_revoked_or_ambiguous_proof_and_untrusted_links(self):
        for change in [dict(source_url=URL+'123'),dict(access_verified=False),dict(closed_won=False),
                       dict(portal_id='88'),dict(status='unknown'),dict(open=True),
                       dict(artifact_url='https://docs.google.com.evil.invalid/presentation/d/demo123/edit'),
                       dict(artifact_url='https://docs.google.com/presentation/d/demo123/edit?token=123'),
                       dict(artifact_url='javascript:alert(1)'),dict(reuse_approved=False),dict(customer_validated=False),
                       dict(won_at=(self.now-timedelta(days=95)).isoformat()),dict(need='unknown')]:
            with self.assertRaises(ValueError):
                self.update(wins=[{**self.win,**change}])
            self.assertEqual(self.deals(),[])
        self.update()
        self.update(deals=[],wins=[{'deal_id':'555','checked_at':self.stamp,'withdrawn':True,'verified':True}])
        self.assertIsNone(self.deals()[0]['precedent'])
        with self.assertRaises(ValueError):
            self.update()

    def test_owner_transfer_partial_refresh_and_retroactive_crm_edits(self):
        self.update()
        self.assertEqual(self.deals(49),[])
        self.scan(48)
        self.assertEqual(len(self.deals(49)),1)
        self.props['hs_lastmodifieddate'] = (self.now-timedelta(days=1)).isoformat()
        self.scan(49)
        self.assertEqual(self.deals(49),[])
        self.props = {}
        self.scan(50)
        self.assertEqual(self.deals(50),[])
        with self.assertRaises(ValueError):
            self.update(deals=[dict(self.deal,se_owner_id='81')])

    def test_opt_out_cross_account_and_local_corruption(self):
        self.update()
        for change in [{'role':'manager'},{'owner_email':'other@example.test'},{'portal_id':'11'}]:
            with self.assertRaises(ValueError):
                self.update(**change)
        self.profile['preferences'] = {'modules':{'demo_prep':False}}
        save(self.root/'workspace/profile.json',self.profile)
        self.assertIsNone(self.deals()[0]['precedent'])
        self.profile['preferences'] = {'modules':{'deal_followthrough':False}}
        save(self.root/'workspace/profile.json',self.profile)
        self.assertEqual(self.deals(),[])
        self.profile.pop('preferences')
        save(self.root/'workspace/profile.json',self.profile)
        (self.folder/dd.FILE).write_text('{')
        self.assertEqual(self.deals(),[])

    def test_exact_verified_commitments_and_backup(self):
        link = 'https://calendar.google.com/calendar/event?eid=abc123'
        backup = dict(name='Pat',email='pat@example.test',source_url=link,eligible=True,available=True,
                      verified=True,checked_at=self.stamp)
        event = dict(owner_email=OWNER,verified=True,kind='meeting',summary='Pilot demonstration',id='A',
                     at=(self.now+timedelta(days=1)).isoformat(),source_url=link,backup=backup)
        self.update(deals=[dict(self.deal,commitments=[event])])
        self.assertEqual(self.deals()[0]['commitments'][0]['backup']['name'],'Pat')
        with self.assertRaises(ValueError):
            self.update(deals=[dict(self.deal,commitments=[dict(event,owner_email='other@example.test')])])
        for flags in (dict(covered=True),dict(cancelled=True),dict(completed=True),dict(status='declined')):
            self.update(deals=[dict(self.deal,commitments=[dict(event,**flags)])])
            self.assertEqual(self.deals()[0]['commitments'],[])
        self.update(deals=[dict(self.deal,commitments=[event])])
        self.scan(48)
        self.assertEqual(self.deals(49)[0]['commitments'],[])
        self.scan()
        self.profile['read_requests']['calendar']['requested'] = False
        save(self.root/'workspace/profile.json',self.profile)
        self.assertEqual(self.deals()[0]['commitments'],[])

    def test_manager_authority_and_unverified_report(self):
        self.profile['edition']['edition']='manager'
        self.profile['leadership']={'source_reads_enabled':True}
        save(self.root/'workspace/profile.json',self.profile)
        roster={'manager_email':OWNER,'verified':True,'observed_at':self.stamp,
                'source_url':'https://app.slack.com/team/U00000001',
                'members':[dict(id='one',manager_email=OWNER,relationship='direct_report',name='Fictional SE',
                                work_email='report@example.test',slack_id='U123456789',
                                hubspot_owner_verified=True,hubspot_owner_id='11')]}
        path=self.root/'workspace/leadership/roster.json'
        save(path,roster)
        self.props['owner']='11'
        self.scan()
        self.update(role='manager',deals=[dict(self.deal,se_owner_id='11')])
        self.assertEqual(self.deals()[0]['owner_email'],'report@example.test')
        roster['members'][0]['hubspot_owner_verified']=False
        save(path,roster)
        self.assertEqual(self.deals(),[])

    def test_cli_is_scoped_and_body_free_on_update(self):
        spec = importlib.util.spec_from_file_location('cli',Path(__file__).with_name('deal_dossiers.py'))
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        cli.ROOT = self.root
        path = self.folder/'input.json'
        save(path,dict(role='ic',owner_email=OWNER,portal_id='32',deals=[self.deal],wins=[self.win]))
        def command(action,value,expected=0):
            output = io.StringIO()
            with patch.object(sys,'argv',['cli',action,str(value)]), redirect_stdout(output):
                self.assertEqual(cli.main(),expected)
            return json.loads(output.getvalue())
        self.assertEqual(command('update',path),dict(checked=2,changed=2))
        self.assertEqual(command('show','123')['precedent']['source_url'],URL+'555')
        self.assertEqual(command('show','555'),{})
        self.assertEqual(command('update',self.root/'workspace/profile.json',1)['state'],'partial')

    def test_hourly_assignment_supersedes_daily_inventory(self):
        self.update()
        save(self.folder/'fast-deal-intake.json',{'membership_verified':True,'binding':[32,'10',OWNER],
             'checked_at':(self.now+timedelta(hours=1)).isoformat(),'known':[],'members':{}})
        self.assertEqual(self.deals(1),[])


if __name__ == '__main__':
    unittest.main()
