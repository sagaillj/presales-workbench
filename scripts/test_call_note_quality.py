import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from call_note_quality import REQUIRED_REVIEW, render_call_body, review_call_note


class CallNoteQualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'source.ndjson'
        self.path.write_text(json.dumps({'timestamp':'02:10','text':'The routing worked. We still need security approval.','speaker':{'id':1}})+'\n')
    def tearDown(self):self.tmp.cleanup()
    def payload(self):
        units=['The customer tested the proposed routing flow.','Routing worked in the example.','Security approval remains open.']
        return {'call_id':'123','deal_id':'456','summary_units':units,'body':render_call_body(units),
                'source_coverage':'full_transcript','private_sources':[{'path':str(self.path),'sha256':hashlib.sha256(self.path.read_bytes()).hexdigest(),'kind':'raw_transcript'}],
                'call_evidence':[{'source_path':str(self.path),'locator':'02:10','excerpt':'The routing worked. We still need security approval.'}],
                'review':{k:True for k in REQUIRED_REVIEW}}
    def test_concise_source_grounded_call_passes_without_invented_remaining_path_requirement(self):
        p=self.payload();self.assertNotIn('remaining_path',p['review']);self.assertTrue(review_call_note(p)['ready_for_native_save'])
    def test_one_sentence_real_business_outcome_passes_without_padding(self):
        p=self.payload();p['summary_units']=['The customer reported that routing worked, with security approval still open.'];p['body']=render_call_body(p['summary_units'])
        result=review_call_note(p)
        self.assertTrue(result['ready_for_native_save']);self.assertEqual(len(p['summary_units']),1)
        self.path.write_text(json.dumps({'timestamp':'02:10','text':'Only an unrelated greeting.'})+'\n')
        self.assertFalse(review_call_note(p)['ready_for_native_save'])

    def test_raw_source_survives_check_and_prose_hash_changes_with_edit(self):
        p=self.payload();before=copy.deepcopy(p);raw=self.path.read_bytes();one=review_call_note(p)
        self.assertEqual(p,before);self.assertEqual(self.path.read_bytes(),raw)
        p['summary_units'][1]='The customer said the example worked.';p['body']=render_call_body(p['summary_units'])
        self.assertNotEqual(one['body_sha256'],review_call_note(p)['body_sha256'])
    def test_archive_edits_or_missing_files_invalidate_saved_review(self):
        p=self.payload();self.path.write_text('{}\n');self.assertFalse(review_call_note(p)['ready_for_native_save'])
        self.path.unlink();self.assertFalse(review_call_note(p)['ready_for_native_save'])
    def test_invented_excerpt_or_wrong_timestamp_fails(self):
        for change in [{'excerpt':'The customer approved everything.'},{'locator':'03:10'}]:
            p=self.payload();p['call_evidence'][0].update(change);self.assertFalse(review_call_note(p)['ready_for_native_save'])
    def test_transcription_garbage_and_agent_bookkeeping_are_rejected(self):
        for text in ['Unknown speaker approved it.','<@speaker:2> answered.','<@person3:n=Pat> answered.',
                     'Meeting ID: 123','Source: Wispr Flow | Call','Original Wispr summary preserved below.',
                     'Workbench logged the call.','Exact readback verified.','Created a private Slack channel.',
                     'Speaker 2 approved it.','Reference 12345678-1234-1234-1234-123456789abc.']:
            p=self.payload();p['summary_units'][0]=text;p['body']=render_call_body(p['summary_units']);self.assertFalse(review_call_note(p)['ready_for_native_save'],text)
    def test_material_uncertainty_is_plain_language_not_placeholder(self):
        p=self.payload();p['summary_units'][2]='The other participant’s identity could not be confirmed.';p['body']=render_call_body(p['summary_units']);self.assertTrue(review_call_note(p)['ready_for_native_save'])
    def test_extra_commitments_need_real_semantic_review_not_truthy_flags(self):
        p=self.payload();p['summary_units'][2]='The SE will build a production integration by Friday.';p['body']=render_call_body(p['summary_units']);p['review']['accepted_next_steps_only']=False
        self.assertFalse(review_call_note(p)['ready_for_native_save']);p['review']['accepted_next_steps_only']='true';self.assertFalse(review_call_note(p)['ready_for_native_save'])
    def test_summary_and_optional_one_link_are_exactly_bound(self):
        p=self.payload();p['source_url']='https://example.invalid/call/123';p['body']=render_call_body(p['summary_units'],p['source_url']);self.assertTrue(review_call_note(p)['ready_for_native_save'])
        p['body']+='\nhttps://example.invalid/other';self.assertFalse(review_call_note(p)['ready_for_native_save'])
        p['source_url']='file:///private/source';self.assertFalse(review_call_note(p)['ready_for_native_save'])
    def test_malformed_payloads_fail_closed(self):
        for change in [{'summary_units':[]},{'private_sources':[None]},{'review':[]},{'call_evidence':[None]},
                       {'call_evidence':[{'source_path':[]}]},{'source_url':'http://[bad'}, {'source_coverage':[]}]:
            p=self.payload();p.update(change);self.assertFalse(review_call_note(p)['ready_for_native_save'])
