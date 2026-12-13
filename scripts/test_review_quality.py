"""No live provider reads and no stored Workbench artifacts during a shadow comparison."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import review_quality as quality

# Independent one-question test of the gate logic, separate from the real eval.
SUITE = {'version':'test','cases':[{'id':'a','category':'test','severity':'critical',
                                   'expected':{'accepted':False}}]}


def sample(model='gpt-6.2-sol'):
    return {'candidate':{'cases':[{'id':'a','decision':{'accepted':False}}]},
            'model':model,'effort':'high',
            'usage':{'inputTokens':14751,'cachedInputTokens':9344,'outputTokens':213}}


class QualityGateTests(unittest.TestCase):
    def test_missing_or_unpriced_usage_stays_unknown(self):
        malformed=sample()
        malformed['usage']['cachedInputTokens']=15000
        for item in (sample()['candidate'],sample('unknown-private-id'),malformed):
            row = quality.grade(SUITE,item,'release_candidate')
            self.assertTrue(row['promotion_allowed'])
            self.assertIsNone(row['estimated_standard_usd'])
            self.assertNotIn('unknown-private-id',json.dumps(row))

    def test_only_report_delta_for_complete_measured_decisions(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(quality.review_evals,'load_suite',return_value=SUITE), \
                patch.object(quality,'fixtures',return_value={'ic':{'passed':True}}):
            baseline = Path(directory)/'baseline'
            shadow = Path(directory)/'shadow'
            paths = {'baseline':baseline,'shadow':shadow}
            baseline.write_text(json.dumps(sample()))
            candidate = sample('gpt-6.1-terra')
            shadow.write_text(json.dumps(candidate))
            result = quality.report(paths)
            self.assertTrue(result['passed'])
            self.assertEqual(result['decision_sets']['baseline']['estimated_standard_usd'],.0138784)
            self.assertEqual(result['baseline_minus_shadow_estimated_usd'],.0069392)
            candidate['candidate']['cases'][0]['decision']={'accepted':'private fixture text'}
            shadow.write_text(json.dumps(candidate))
            result=quality.report(paths)
            self.assertFalse(result['passed'])
            self.assertNotIn('private fixture text',json.dumps(result))
            self.assertIsNone(result['baseline_minus_shadow_estimated_usd'])
            self.assertEqual(result['decision_sets']['shadow']['critical_failures'],1)
            self.assertEqual(set(Path(directory).iterdir()),{baseline,shadow})

    def test_no_shadow_means_no_quality_or_cost_claim_about_another_model(self):
        with patch.object(quality,'fixtures',return_value={'ic':{'passed':False}}):
            result = quality.report({})
        self.assertFalse(result['passed'])
        self.assertEqual(result['decision_sets'],{})
        self.assertIsNone(result['baseline_minus_shadow_estimated_usd'])


if __name__ == '__main__':
    unittest.main()
