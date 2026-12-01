import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import copy
import unittest
from deal_note_quality import review_proposed_note


class NoteQualityTests(unittest.TestCase):
    def payload(self):
        return {'deal_id': '123', 'note': '11/30: the SE demonstrated the proposed routing flow with the customer. API ownership remains unresolved; the customer needs to confirm its integration owner before technical sign-off.',
                'substantive_delta': 'Routing flow demonstrated; integration ownership remains open.',
                'deal_evidence': [{'excerpt': 'The routing works for us, but we still need an integration owner.', 'source_url': 'https://example.invalid/call/1'}],
                'review': {k: True for k in ('deal_relevance', 'actor_attribution', 'latest_evidence', 'remaining_path', 'no_invented_acceptance')}}

    def test_substantive_deal_note_passes(self):
        self.assertTrue(review_proposed_note(self.payload())['ready_for_native_save'])

    def test_operations_cannot_be_disguised_as_deal_progress(self):
        for text in ('Workbench created the Slack channel.', 'Created a private Slack channel for the deal.',
                     'Exact readback verified.', 'the SE marked review complete in Workbench.',
                     'Retrospective completion reconciliation.', 'Verified deal channel, welcome, and next step correction.'):
            p = self.payload(); p['note'] = text
            self.assertFalse(review_proposed_note(p)['ready_for_native_save'], text)

    def test_customer_slack_automation_is_valid_deal_content(self):
        p = self.payload(); p['note'] = 'Customer requires Slack channel creation from workflows; permissions remain untested.'
        self.assertTrue(review_proposed_note(p)['ready_for_native_save'])

    def test_evidence_and_semantic_review_required(self):
        for change in ({'deal_evidence': []}, {'review': {}}, {'deal_id': ''}, {'substantive_delta': ''}):
            p = self.payload(); p.update(change)
            self.assertFalse(review_proposed_note(p)['ready_for_native_save'])

    def test_receipt_bound_to_exact_prose(self):
        p = self.payload(); before = review_proposed_note(p)
        p['note'] += ' Next customer meeting is not yet agreed.'
        self.assertNotEqual(before['note_sha256'], review_proposed_note(p)['note_sha256'])

    def test_historical_readbacks_are_not_mutated(self):
        p = self.payload(); original = copy.deepcopy(p)
        review_proposed_note(p)
        self.assertEqual(p, original)

    def test_review_booleans_cannot_be_truthy_strings(self):
        p = self.payload(); p['review']['actor_attribution'] = 'true'
        self.assertFalse(review_proposed_note(p)['ready_for_native_save'])

    def test_malformed_evidence_and_note_fail_closed(self):
        for change in ({'note': None}, {'review': None}, {'deal_evidence': [None]}, {'deal_evidence': [{'excerpt': '', 'source_url': 'file:///tmp/private'}]}):
            p = self.payload(); p.update(change)
            self.assertFalse(review_proposed_note(p)['ready_for_native_save'])
