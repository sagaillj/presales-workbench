import json
from pathlib import Path
import tempfile
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'app'))
import career_opportunities as career


class CareerPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.source = {'author': 'Example source', 'at': '2026-12-01T10:00:00Z',
                       'url': 'https://example.invalid/source', 'excerpt': 'Example open role'}
        self.role = {'title': 'Solutions Architect', 'employer': 'HubSpot',
                     'url': 'https://example.invalid/job', 'locations': ['Remote'],
                     'topics': ['Solutions architecture'], 'source': self.source,
                     'verified_open_at': None, 'requirements_to_check': ['Confirm location']}

    def preferences(self, **overrides):
        return career.update(self.folder, {'action': 'preferences', 'enabled': True,
                             'desired_hubspot_roles': ['Solutions Architect'],
                             'revision': career.summary(self.folder)['revision'], **overrides})

    def test_explicit_desired_hubspot_role_matches_only_source_backed_hubspot_posting(self):
        self.preferences()
        self.assertEqual(career.summary(self.folder)['roles'], [])
        career.import_packet(self.folder, {'roles': [self.role, {**self.role, 'employer': 'Other', 'url': 'https://example.invalid/other'}]})
        result = career.summary(self.folder)
        self.assertEqual(len(result['roles']), 1)
        self.assertEqual(result['roles'][0]['employer'], 'HubSpot')
        self.assertEqual(result['roles'][0]['eligibility_state'], 'not_assessed')
        self.assertFalse(result['external_actions'])

    def test_disable_reenable_and_reimport_preserve_saved_and_dismissed_choices(self):
        second = {**self.role, 'url': 'https://example.invalid/two'}
        career.import_packet(self.folder, {'roles': [self.role, second]})
        state = self.preferences()
        for role, decision in zip(state['roles'], ['saved', 'dismissed']):
            state = career.update(self.folder, {'action': 'decision', 'revision': state['revision'], 'role_id': role['id'], 'decision': decision})
        self.preferences(enabled=False)
        career.import_packet(self.folder, {'roles': [self.role, second]})
        state = self.preferences()
        self.assertEqual([role['decision'] for role in state['roles']], ['saved'])
        self.assertEqual(state['dismissed_count'], 1)
        self.assertEqual(state['desired_hubspot_roles'], ['Solutions Architect'])
        state = self.preferences(desired_hubspot_roles=[])
        self.assertEqual([role['decision'] for role in state['roles']], ['saved'])
        self.assertIn('You saved this role for later.', state['roles'][0]['fit_reasons'])

    def test_legacy_ledgers_and_enabled_action_still_work_without_migration_write(self):
        saved = career.empty()
        del saved['desired_hubspot_roles']
        path = self.folder/'career-opportunities.json'
        path.write_text(json.dumps(saved))
        original = path.read_bytes()
        self.assertEqual(career.summary(self.folder)['desired_hubspot_roles'], [])
        self.assertEqual(path.read_bytes(), original)
        state = career.update(self.folder, {'action': 'enabled', 'enabled': True, 'revision': 0})
        self.assertTrue(state['enabled'])

    def test_invalid_or_stale_preferences_leave_ledger_unchanged(self):
        self.preferences()
        path = self.folder/'career-opportunities.json'
        original = path.read_bytes()
        for values in [[''], ['x'*161], ['x\ny'], ['x']*13, 'Solutions Architect']:
            with self.assertRaises(ValueError):
                self.preferences(desired_hubspot_roles=values)
            self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ValueError):
            self.preferences(revision=0)
        self.assertEqual(path.read_bytes(), original)

    def test_new_suggestions_require_a_specific_preference_or_confirmed_goal(self):
        role = {**self.role, 'title': 'Lead GTM Engineer, Agentic Selling', 'topics': ['AI', 'Agentic selling']}
        def signal(kind, topic, confirmed=True):
            return {'kind': kind, 'topic': topic, 'confirmed': confirmed, 'source': self.source}
        self.preferences(desired_hubspot_roles=['AI'])
        state = career.import_packet(self.folder, {'roles': [role], 'signals': [
            signal('manager_suggestion', 'Agentic selling'),
            signal('tentative_interest', 'GTM Engineer', False),
            signal('demonstrated_work', 'Agentic selling'),
        ]})
        self.assertEqual(state['roles'], [])
        self.assertEqual(len(self.preferences(desired_hubspot_roles=['Go-to-market Engineer'])['roles']), 1)
        self.preferences(desired_hubspot_roles=[])
        state = career.import_packet(self.folder, {'signals': [signal('explicit_goal', 'Agentic selling')]})
        self.assertEqual(len(state['roles']), 1)


if __name__ == '__main__':
    unittest.main()
