"""Regression coverage for incomplete first runs and portable settings parity."""
import json
import html
import re
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import onboarding
import orientation

class SettingsTree(HTMLParser):
    def __init__(self):
        super().__init__();self.stack=[];self.panels={};self.ids=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);ident=attrs.get('id');panel=attrs.get('data-settings-panel')
        if ident:self.ids.append(ident)
        if panel:self.panels[panel]=[]
        if ident:
            for _,ancestor in self.stack:
                if ancestor:self.panels[ancestor].append(ident)
        if tag not in {'input','link','meta','img','br','hr','path','circle'}:self.stack.append((tag,panel))
    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:
                self.stack=self.stack[:index];break

class SetupContinuationTests(unittest.TestCase):
    def profile(self):
        return json.loads((ROOT/'profile.example.json').read_text())
    def test_html_start_guide_embeds_exact_original_setup_prompt(self):
        source=(ROOT/'START-HERE.html').read_text()
        embedded=re.search(r'<pre(?:\s[^>]*)?>([\s\S]*?)</pre>',source,re.I)
        self.assertIsNotNone(embedded)
        self.assertEqual(html.unescape(embedded[1]).strip(),(ROOT/'SETUP-PROMPT.txt').read_text().strip())

    def test_pending_hex_includes_exact_recovery_without_granting_access(self):
        p=self.profile();p['read_requests']={'hex':{'requested':True},'slack':{'requested':False}}
        before=deepcopy(p);status=orientation.setup_status(p)
        self.assertEqual([r['source'] for r in status['pending_sources']],['hex'])
        self.assertIn('signed-in Hex tab',status['pending_sources'][0]['next_action'])
        self.assertEqual(status['pending_sources'][0]['status'],'not_reviewed')
        self.assertEqual(p,before)
        self.assertFalse(status['orientation']['completed'])
    def test_completed_source_not_reopened_and_gaps_retained(self):
        p=self.profile();p['read_requests']={k:{'requested':True,'scope':k} for k in ['email','hex','slack']}
        p['onboarding']={'first_run':{'state':'partial','completed':False,'coverage':[
            {'source':'email','status':'complete'},
            {'source':'hex','status':'unavailable','details':'Sign-in is required.'}]}}
        pending=orientation.setup_status(p)['pending_sources']
        self.assertEqual([r['source'] for r in pending],['hex','slack'])
        self.assertEqual(pending[0]['details'],'Sign-in is required.')
        slack_action = pending[1]['next_action']
        self.assertTrue(slack_action.startswith('Try connected read-only Slack tools first'))
        self.assertIn('Computer Use only for uncovered scopes', slack_action)
        self.assertIn('preserve unread boundaries', slack_action)
        self.assertIn('SOURCE-ROUTING.md', slack_action)
        handoff = onboarding.handoff(p)
        self.assertIn('use the connected Slack, Gmail, Calendar and Google Drive/Docs tools', handoff)
        self.assertIn('only for missing coverage', handoff)
    def test_no_selected_sources_or_recurring_consent_invents_nothing(self):
        p=self.profile();status=orientation.setup_status(p)
        self.assertEqual(status['pending_sources'],[])
        self.assertIn('Confirm the bounded source scope',status['next_step'])
        self.assertFalse(status['recurring_requested'])
        self.assertFalse(status['native_schedule_verified'])
    def test_portable_settings_expose_two_accessible_sections_without_losing_controls(self):
        tree=SettingsTree();tree.feed((ROOT/'app/index.html').read_text())
        self.assertEqual(set(tree.panels),{'general','automatic'})
        self.assertEqual(len(tree.ids),len(set(tree.ids)))
        for control in ['appearance-settings','extra-sources-settings','release-settings','metric-definitions']:
            self.assertIn(control,tree.panels['general']);self.assertNotIn(control,tree.panels['automatic'])
        for control in ['automation-settings','cadence-settings','demo-prep-settings']:
            self.assertIn(control,tree.panels['automatic']);self.assertNotIn(control,tree.panels['general'])

if __name__=='__main__':unittest.main()
