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
        p=self.profile();p['read_requests']={k:{'requested':True} for k in ['email','hex','slack']}
        p['onboarding']={'first_run':{'state':'partial','completed':False,'coverage':[
            {'source':'email','status':'complete'},
            {'source':'hex','status':'unavailable','details':'Sign-in is required.'}]}}
        pending=orientation.setup_status(p)['pending_sources']
        self.assertEqual([r['source'] for r in pending],['hex','slack'])
        self.assertEqual(pending[0]['details'],'Sign-in is required.')
        self.assertIn('administrator-blocked',pending[1]['next_action'])
    def test_no_selected_sources_or_recurring_consent_invents_nothing(self):
        p=self.profile();status=orientation.setup_status(p)
        self.assertEqual(status['pending_sources'],[])
        self.assertIn('Confirm the bounded source scope',status['next_step'])
        self.assertFalse(status['recurring_requested'])
        self.assertFalse(status['native_schedule_verified'])
    def test_portable_settings_expose_accessible_sections_without_losing_controls(self):
        tree=SettingsTree();tree.feed((ROOT/'app/index.html').read_text())
        self.assertEqual(set(tree.panels),{'general','automatic','out-of-office','diagnostics'})
        self.assertIn('settings-tab-out-of-office',tree.ids)
        self.assertIn('settings-panel-out-of-office',tree.ids)
        self.assertIn('operations-panel',tree.panels['diagnostics'])
        self.assertEqual(len(tree.ids),len(set(tree.ids)))
        for control in ['appearance-settings','extra-sources-settings','release-settings','metric-definitions']:
            self.assertIn(control,tree.panels['general']);self.assertNotIn(control,tree.panels['automatic'])
        for control in ['automation-settings','cadence-settings','demo-prep-settings']:
            self.assertIn(control,tree.panels['automatic']);self.assertNotIn(control,tree.panels['general'])

    def test_out_of_office_is_in_both_settings_dialogs_only(self):
        js=(ROOT/'app/ooo.js').read_text()
        self.assertIn('[data-settings-panel="out-of-office"]',js)
        self.assertIn('workbench:coverage-change',js)
        self.assertNotIn('ooo-toggle',js)
        for path,dialog,tab,panel in [
            ('index.html','settings-dialog','settings-tab-out-of-office','settings-panel-out-of-office'),
            ('leadership/index.html','manager-settings','manager-tab-out-of-office','manager-settings-out-of-office')
        ]:
            with self.subTest(view=path):
                page=(ROOT/'app'/path).read_text()
                self.assertEqual(page.count('data-settings-panel="out-of-office"'),1)
                self.assertNotIn('ooo-toggle',page)
                settings=page.split('<dialog id="'+dialog+'"',1)[1].split('</dialog>',1)[0]
                self.assertRegex(settings,rf'id="{tab}"[^>]*role="tab"[^>]*aria-controls="{panel}"[^>]*>Out of office</button>')
                self.assertRegex(settings,rf'id="{panel}"[^>]*data-settings-panel="out-of-office"[^>]*aria-labelledby="{tab}"[^>]*hidden')

if __name__=='__main__':unittest.main()
