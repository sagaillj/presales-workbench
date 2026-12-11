"""Current action capture stays independent from older contact reconstruction."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from assignment_scope import independent_historical_contact_window
from projection_gate import projection_gate


class HistoricalAssessmentTest(unittest.TestCase):
    def setUp(self):
        self.item = {'deal_id': 123, 'assignment_verified': True, 'contact_only': True,
                     'classification': 'historical_contact_unconfirmed',
                     'first_touch_state': 'unconfirmed', 'assigned_date': '2026-07-29'}
        self.props = {'solutions_engineer_status_53': 'Tracking'}

    def historical(self, **kw):
        return independent_historical_contact_window(self.item, 123,
            current_properties=self.props, as_of='2026-12-10', **kw)

    def test_unknown_is_preserved_but_not_current_capture_failure(self):
        before = deepcopy(self.item)
        self.assertTrue(self.historical())
        residual = {'deal_id': '123', 'kind': 'independent_historical_window',
                    'assessment_version': 1, 'scope': 'historical_contact_only',
                    'current_action_capture_failure': False}
        result = projection_gate([residual])
        self.assertTrue(result['completion_eligible'])
        self.assertEqual(result['historical_residuals'], [residual])
        self.assertEqual(self.item, before)
        self.assertFalse(result['full_source_coverage_claimed'])
        with self.assertRaises(ValueError):
            projection_gate([residual], require_full_historical=True)
        with self.assertRaises(ValueError):
            projection_gate([residual, {'deal_id': '123', 'task_id': 'current-request'}])

    def test_fresh_intake_and_current_status_never_become_historical(self):
        for trigger in ['new_assignment', 'reassignment', 'current_ask']:
            self.assertFalse(self.historical(queue={'items': [{'deal_id': 123, 'trigger_type': trigger}]}))
        for status in ['Active', 'Under Review', None]:
            self.props['solutions_engineer_status_53'] = status
            self.assertFalse(self.historical())
        self.props['solutions_engineer_status_53'] = 'Tracking'
        self.item['assigned_date'] = '2026-12-01'
        self.assertFalse(self.historical())


if __name__ == '__main__':
    unittest.main()
