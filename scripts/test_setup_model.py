"""Canonical first-setup model guidance, copy parity and read-only continuation."""
from copy import deepcopy
import html
import json
from pathlib import Path
import re
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import onboarding
import orientation
import setup_model


class FirstSetupModelTests(unittest.TestCase):
    def test_canonical_prompt_starts_with_model_and_safe_once_only_confirmation(self):
        prompt=(ROOT/'SETUP-PROMPT.txt').read_text().strip()
        self.assertTrue(prompt.startswith(setup_model.MODEL_PRELUDE+'\n\n'))
        self.assertIn('GPT-6.2 Sol',prompt.splitlines()[0])
        self.assertIn('High',prompt.splitlines()[0])
        self.assertIn('gpt-6.2-sol',prompt.splitlines()[0])
        for phrase in ['trusted runtime metadata','ask me once','initial bounded-source consent','reuse a confirmation','cannot change the active model','Do not edit global Codex model settings','existing daily-job models, cadence, consent or source permissions']:
            self.assertIn(phrase,setup_model.MODEL_PRELUDE)

    def test_both_start_guides_embed_the_entire_exact_canonical_prompt(self):
        canonical=(ROOT/'SETUP-PROMPT.txt').read_text().strip()
        source=(ROOT/'START-HERE.html').read_text()
        block=re.search(r'<pre(?:\s[^>]*)?>([\s\S]*?)</pre>',source,re.I)
        self.assertIsNotNone(block);self.assertEqual(html.unescape(block[1]).strip(),canonical)
        text=(ROOT/'START-HERE.txt').read_text()
        block=re.search(r'BEGIN SETUP-PROMPT.txt\n([\s\S]*?)\nEND SETUP-PROMPT.txt',text)
        self.assertIsNotNone(block);self.assertEqual(block[1].strip(),canonical)
        self.assertIn('GPT-6.2 Sol',text[:500]);self.assertIn('High reasoning',text[:500])
        self.assertLess(source.index('GPT-6.2 Sol'),source.index('<pre>'))

    def test_runtime_handoff_and_status_recommend_same_model_without_changing_profile(self):
        profile=json.loads((ROOT/'profile.example.json').read_text())
        profile['existing_jobs']=[{'model':'unchanged-existing-model','reasoning':'low','rrule':'unchanged'}]
        before=deepcopy(profile)
        self.assertTrue(onboarding.handoff(profile).startswith(setup_model.MODEL_PRELUDE+'\n\n'))
        self.assertIn('changed call-capture provider is a preference',onboarding.handoff(profile))
        self.assertIn('General and Automatic features Settings tabs',onboarding.handoff(profile))
        recommendation=orientation.setup_status(profile)['first_setup_model']
        self.assertEqual(recommendation['instructions'],setup_model.MODEL_PRELUDE)
        self.assertEqual(recommendation['model_id'],'gpt-6.2-sol')
        self.assertEqual(recommendation['reasoning_effort'],'high')
        self.assertEqual(recommendation['verification'],'not_checked')
        self.assertEqual(recommendation['scope'],'first_long_setup_only')
        self.assertFalse(recommendation['changes_model']);self.assertFalse(recommendation['changes_existing_jobs'])
        self.assertEqual(profile,before)

    def test_settings_and_documentation_use_canonical_guidance(self):
        source=(ROOT/'app/appearance.js').read_text()
        matched=re.search(r'const setupModelPrelude=("(?:\\.|[^"\\])*");',source)
        self.assertIsNotNone(matched)
        self.assertEqual(json.loads(matched[1]),setup_model.MODEL_PRELUDE)
        self.assertIn('setupGuide()',source)
        self.assertIn(setup_model.MODEL_PRELUDE,(ROOT/'docs/ONBOARDING.md').read_text())


if __name__=='__main__':unittest.main()
