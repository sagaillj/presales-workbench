"""Native type-family counters must not turn valid internal work into gaps."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from call_metrics import call_type_group


class CallMetricsTest(unittest.TestCase):
    def test_native_partner_call_and_unknowns(self):
        types = ['Internal - Call Prep'] * 2 + ['Internal - Deal Team Sync'] * 5
        types += ['Internal - Partner Call'] + ['Discovery - Discovery Call'] * 5
        self.assertEqual([sum(call_type_group(t) == group for t in types)
                          for group in ('internal', 'external', 'unclassified')], [8, 5, 0])
        self.assertEqual(call_type_group('Internal - Custom Demo Build'), 'build')
        for value in ('', None, 'Unknown', 'Internal - ', 'Discovery - '):
            self.assertEqual(call_type_group(value), 'unclassified')


if __name__ == '__main__':
    unittest.main()
