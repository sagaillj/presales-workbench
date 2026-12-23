import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from leadership_pilot import Leadership


class LeadershipTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pilot = Leadership(self.root)
        self.manager = 'manager@example.test'
        self.now = datetime.now(timezone.utc).isoformat()

    def save(self, relative, data):
        destination = self.root/'workspace'/relative
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_text(json.dumps(data))

    def roster(self):
        self.save('profile.json',{'identity':{'email':self.manager,'verified':True}})
        self.save('leadership/roster.json',{
            'team':'Verified team','manager_email':self.manager,'verified':True,
            'observed_at':self.now,'source_url':'https://docs.google.com/roster',
            'members':[
                {'id':'one','name':'First Report','manager_email':self.manager,'relationship':'direct_report'},
                {'id':'two','name':'Second Report','manager_email':self.manager,'relationship':'direct_report'},
                {'id':'peer','name':'Other Manager’s Report','manager_email':'other@example.test',
                 'relationship':'direct_report'},
            ]})

    def test_sample_is_available_without_a_verified_roster(self):
        result = self.pilot.state()
        self.assertEqual(result['mode'],'sample')
        self.assertEqual(result['metrics']['mode'],'sample')
        self.assertNotIn('coaching',result)
        self.assertTrue(self.pilot.coaching('alex'))
        self.assertIsNone(self.pilot.coaching('someone-else'))

    def test_direct_message_uses_verified_roster_workspace_and_slack_member(self):
        self.roster()
        path = self.root/'workspace/leadership/roster.json'
        roster = json.loads(path.read_text())
        roster['slack_workspace_id'] = 'T012345678'
        roster['members'][0]['slack_id'] = 'U012345678'
        self.save('leadership/roster.json', roster)
        first, second = self.pilot.scope()['members']
        self.assertEqual(first['slack_dm_url'], 'slack://user?team=T012345678&id=U012345678')
        self.assertNotIn('slack_dm_url', second)

    def test_reports_and_notes_require_matching_scope(self):
        self.roster()
        self.save('leadership/private-coaching.json',{'owner_email':self.manager,'notes':{
            'one':[{'title':'first','note':'local note'}],
            'peer':[{'title':'outside','note':'private note that must stay out'}],
        }})
        self.save('leadership/review.json',{'manager_email':self.manager,'observed_at':self.now,
            'actions':[
                {'id':'a','member':'one','title':'In scope','deal':'other-deal',
                 'source_url':'https://app.hubspot.com/record/1'},
                {'id':'b','member':'peer','title':'Outside scope','source_url':'https://app.hubspot.com/record/2'},
            ]})
        state = self.pilot.state()
        self.assertEqual(state['mode'],'verified')
        self.assertEqual([row['id'] for row in state['members']],['one','two'])
        self.assertEqual([row['id'] for row in state['actions']],['a'])
        self.assertNotIn('deal',state['actions'][0])
        self.assertNotIn('local note',json.dumps(state))
        self.assertEqual(self.pilot.coaching('one')[0]['note'],'local note')
        self.assertIsNone(self.pilot.coaching('peer'))
        self.save('leadership/private-coaching.json',{'owner_email':'other@example.test','notes':{
            'one':[{'title':'wrong owner','note':'cross-owner data'}],
        }})
        self.assertEqual(self.pilot.coaching('one'),[])
        self.save('profile.json',{'identity':{'email':'other@example.test','verified':True}})
        self.assertEqual(self.pilot.state()['mode'],'sample')

    def test_unavailable_hex_is_sample_and_partial_hex_leaves_missing_rows(self):
        self.roster()
        state = self.pilot.state()
        self.assertEqual(state['metrics']['mode'],'sample')
        self.assertNotIn('one',{row['member'] for row in state['metrics']['metrics']})
        self.save('leadership/hex.json',{'manager_email':self.manager,'verified':True,'period':'2026-11',
            'observed_at':self.now,'source_url':'https://app.hex.tech/scorecard','metrics':[
                {'member':'one','led':0,'assisted':2,'supported':1},
                {'member':'peer','led':100,'assisted':0,'supported':0},
            ]})
        report = self.pilot.state()['metrics']
        self.assertEqual(report['mode'],'verified')
        self.assertEqual([row['member'] for row in report['metrics']],['one'])
        self.assertEqual(report['metrics'][0]['led'],0)
        self.assertEqual(len(report['members']),2)

    def test_hex_icons_have_verified_destinations_only(self):
        self.roster()
        url = 'https://app.hex.tech/reports/user-1'
        row = {'member':'one','led':1,'assisted':1,'supported':0,'hex_profile_url':url}
        report = {'manager_email':self.manager, 'verified':True, 'period':'2026-11',
                  'source_url':'https://app.hex.tech/team','observed_at':self.now,
                  'observed_on':self.now[:10],'metrics':[row],'members':[row]}
        scope=self.pilot.scope()
        def links():
            return (self.pilot.metrics(scope,report)['metrics'][0].get('hex_profile_url'),
                    self.pilot.capacity(scope,report)['members']['one'].get('hex_profile_url'))
        self.assertEqual(links(),(url,url))
        for invalid in (report['source_url'],'https://example.test/path','https://hex.tech.invalid/path',None):
            row['hex_profile_url']=invalid
            self.assertEqual(links(),(None,None))
        row['hex_profile_url']=url
        for key in ('metrics','members'):
            report[key].append({**row,'member':'two'})
        self.assertEqual(links(),(None,None))

    def test_local_roster_preview_does_not_use_manager_coaching_or_scorecard(self):
        self.roster()
        self.save('leadership/private-coaching.json', {'owner_email':self.manager,
            'notes':{'one':[{'note':'Private manager data'}]}})
        self.save('leadership/hex.json', {'manager_email':self.manager,'verified':True,
            'period':'2026-11','observed_at':self.now,'source_url':'https://app.hex.tech/scorecard',
            'metrics':[{'member':'one','led':2,'assisted':4,'supported':3}]})
        preview = Leadership(self.root, preview_roster=self.root/'workspace/leadership/roster.json')
        self.save('profile.json', {'identity':{'email':'local-preview@example.test','verified':True}})
        state = preview.state()
        self.assertEqual(state['mode'], 'preview')
        self.assertEqual([member['id'] for member in state['members']], ['one','two'])
        self.assertEqual(state['metrics']['mode'], 'sample')
        self.assertEqual(preview.coaching('one'), [])
        self.assertIsNone(preview.coaching('peer'))

    def test_roster_uses_exact_directory_headshot_and_native_sizes(self):
        self.roster()
        path = self.root/'workspace/leadership/roster.json'
        roster = json.loads(path.read_text())
        roster['members'][0].update(slack_id='U0123456789', work_email='one@example.test')
        roster['members'][1].update(slack_id='U9876543210', work_email='two@example.test')
        avatar = 'https://ca.slack-edge.com/E0123456789-U0123456789-ab123-512'
        people = {email: {'email':email,'slack_id':'U0123456789','avatar_url':avatar,'verified_at':self.now}
                  for email in ('one@example.test','two@example.test')}
        self.save('personal/workbench-usage-directory.json', {'people':people})
        self.save('leadership/roster.json', roster)
        first, second = self.pilot.scope()['members']
        self.assertEqual(first['avatar_url'], avatar)
        self.assertNotIn('avatar_url', second)
        roster['members'][1]['image_192'] = avatar.replace('U0123456789', 'U9876543210')
        self.save('leadership/roster.json', roster)
        self.assertEqual(self.pilot.scope()['members'][1]['avatar_url'], roster['members'][1]['image_192'])

    def test_avatar_and_capacity_are_bound_to_the_verified_report(self):
        self.roster()
        roster_path = self.root/'workspace/leadership/roster.json'
        roster = json.loads(roster_path.read_text())
        avatar = 'https://ca.slack-edge.com/E0123456789-U0123456789-ab123-72'
        roster['members'][0].update(slack_id='U0123456789', avatar_url=avatar, timezone='America/Chicago')
        roster['members'][1].update(slack_id='U9876543210', avatar_url=avatar, timezone='Wrong/Zone')
        self.save('leadership/roster.json',roster)
        self.save('leadership/hex-capacity.json',{'manager_email':self.manager,'verified':True,
            'source_url':'https://app.hex.tech/example','observed_on':'2026-10-29',
            'members':[{'member':'one','open_attached':0,'capacity_t30':85.0,'benchmark':'20'},
                       {'member':'peer','open_attached':999}]})
        state = self.pilot.state()
        self.assertEqual(state['members'][0]['avatar_url'],avatar)
        self.assertEqual(state['members'][0]['timezone'],'America/Chicago')
        self.assertNotIn('avatar_url',state['members'][1])
        self.assertNotIn('timezone',state['members'][1])
        self.assertEqual(state['hex_capacity']['members'],{'one':
            {'segment':'','open_attached':0,'capacity_t30':85.0}})

    def test_internal_work_coaching_and_scorecard_stay_with_the_manager(self):
        self.roster()
        self.save('leadership/review.json',{'manager_email':self.manager,'observed_at':self.now,
            'internal_actions':[
                {'id':'1on1','owner_email':self.manager,'title':'Prepare for 1:1','coaching_member':'one',
                 'source_url':'https://calendar.google.com/event'},
                {'id':'foreign','owner_email':'other@example.test','title':'Other manager meeting',
                 'source_url':'https://calendar.google.com/event'},
            ]})
        self.save('leadership/one-on-one-prep.json',{'owner_email':self.manager,
            'verified':True,'observed_at':self.now,'people':{'one':{
                'last_discussion':[{'text':'Verify the migration criteria','source_url':'https://docs.google.com/note'},
                                   {'text':'Missing source'}]},
                'peer':{'last_discussion':[{'text':'Other manager notes','source_url':'https://docs.google.com/other'}]}}})
        self.save('leadership/hex-scorecards/2026-10.json',{'manager_email':self.manager,'verified':True,
            'period':'2026-10','observed_at':self.now,'source_url':'https://app.hex.tech/example',
            'header':{'team_imrr':50000,'currency':'USD','led_assisted_wins':2}})
        state = self.pilot.state()
        self.assertEqual([row['id'] for row in state['internal_actions']], ['1on1'])
        self.assertEqual(state['internal_actions'][0]['coaching_member'], 'one')
        self.assertEqual(state['scorecards']['2026-10']['header']['team_imrr'], 50000)
        self.assertNotIn('one_on_one',state)
        self.assertEqual(len(self.pilot.one_on_one('one')['last_discussion']),1)
        self.assertEqual(self.pilot.one_on_one('self'),{})
        self.assertIsNone(self.pilot.one_on_one('peer'))


if __name__=='__main__':
    unittest.main()
