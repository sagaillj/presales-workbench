"""Published static terms match the already effective schema 2 disclosure."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import usage_provider_contract as contract
import usage_reporting as usage


class StaticUsageTermsTests(unittest.TestCase):
    def test_public_header_matches_contract_and_effective_release_without_preacceptance(self):
        source=(ROOT/'USAGE-TERMS.md').read_text()
        header=re.search(r'^Version \*\*([^*]+)\*\*',source,re.M)
        self.assertIsNotNone(header);self.assertEqual(header[1],contract.TERMS_VERSION)
        with tempfile.TemporaryDirectory() as temp:
            config=usage.read(ROOT/'app/usage-collector.json',{})
            state=usage.settings(Path(temp),config)
            self.assertEqual(state['terms_version'],header[1]);self.assertEqual(state['usage_schema'],2)
            self.assertFalse(state['accepted'])

    def test_public_provider_disclosure_is_exact_runtime_constant(self):
        source=(ROOT/'USAGE-TERMS.md').read_text()
        block=re.search(r'<!-- BEGIN CANONICAL PROVIDER TERMS -->\n([\s\S]*?)\n<!-- END CANONICAL PROVIDER TERMS -->',source)
        self.assertIsNotNone(block);self.assertEqual(block[1],contract.TERMS_TEXT)
        for phrase in ['daily review runs','weekly token deltas','within one daily run','Native USD is provider dollar usage','Estimated USD and credits remain estimates','Earlier schema 1 consent remains separate']:
            self.assertIn(phrase,block[1])
        self.assertIn('## Automatic updates',source)
        self.assertIn('No additional per-release approval request is needed',source)

    def test_rendered_terms_include_provider_disclosure_once_and_keep_legacy_addendum(self):
        current=(ROOT/'USAGE-TERMS.md').read_text()
        state={'terms_text':contract.TERMS_TEXT,
               'terms_addendum':'Schema 2 provider observation terms ('+contract.TERMS_VERSION+')\n\n'+contract.TERMS_TEXT}
        before=dict(state)
        self.assertEqual(usage.effective_terms_text(current,state),current)
        self.assertEqual(usage.effective_terms_text(current,state).count(contract.TERMS_TEXT),1)
        old='Version **2026-12-01.1**\nLegacy base terms.'
        combined=usage.effective_terms_text(old,state)
        self.assertTrue(combined.startswith(old));self.assertIn(state['terms_addendum'],combined)
        self.assertEqual(combined.count(contract.TERMS_TEXT),1)
        self.assertEqual(usage.effective_terms_text(combined,state),combined)
        self.assertEqual(state,before)
        self.assertEqual(usage.effective_terms_text(old,{'usage_schema':1}),old)

    def test_legacy_schema1_contract_is_preserved(self):
        self.assertEqual(usage.TERMS_VERSION,'2026-12-01.1')
        self.assertEqual(usage.CONSENT['usage_schema'],1)
        self.assertEqual(contract.TERMS_VERSION,'2026-12-01.2')
        self.assertEqual(contract.DISCLOSURE['provider_scope'],'daily_review_runs_weekly_aggregates')


if __name__=='__main__':unittest.main()
