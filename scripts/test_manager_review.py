from datetime import datetime,timedelta
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import manager_review as review
import workbench_edition as edition

NOW=datetime.fromisoformat('2026-12-07T17:00:00-05:00')
OWNER='lead@example.test'
SCOPE={'email':OWNER,'members':[{'id':'casey','name':'Casey Example'}]}
SLACK='https://example.slack.com/archives/C123456/p1234'
DEAL='https://app.hubspot.com/contacts/53/record/0-3/123'
CALL='https://app.gong.io/call?id=verified'
SHARED={'visibility':'shared'}


def stamp(hours):
    return (NOW+timedelta(hours=hours)).isoformat()


def pending(**overrides):
    return {'status':'pending','member':'casey','target_email':OWNER,'deal_id':'123','portal_id':'53',
            'deal_name':'Example customer','deal_url':DEAL,'request_url':SLACK,'change_url':SLACK,
            'action_kind':'coverage','action':'Confirm the backup SE','change':'The schedule moved.',
            'verified':True,'request_delivered':True,'current_owner_verified':True,'deal_open':True,
            'checked_at':stamp(-1),'changed_at':stamp(-2),'request_at':stamp(-3),**SHARED,**overrides}


def packet(items):
    return {'verified':True,'owner_email':OWNER,'observed_at':stamp(-.1),
            'interventions':{'coverage':'verified','checked_at':stamp(-1),'items':items}}


class ReviewTests(unittest.TestCase):
    def test_actions_use_named_recipient_fresh_native_sources_and_pending_status(self):
        self.assertEqual(len(review.queue(SCOPE,packet([pending()]),preview=True,at=NOW)['cards']),1)
        for changes in ({'request_delivered':False},{'target_email':'other@example.test'},
                        {'visibility':'private'},{'checked_at':stamp(-180),'changed_at':stamp(-190),'request_at':stamp(-191)},
                        {'deal_url':DEAL+'4'},{'member':'former-report'},{'action_expired':True}):
            with self.subTest(changes=changes):
                self.assertEqual(review.queue(SCOPE,packet([pending(**changes)]),preview=True,at=NOW)['cards'],[])
        newer=pending(status='reassigned',checked_at=stamp(-.5))
        self.assertEqual(review.queue(SCOPE,packet([newer,pending()]),at=NOW)['cards'],[])

    def test_review_records_version_and_reopens_changed_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'read.json'
            first=packet([pending()])
            card=review.queue(SCOPE,first,at=NOW)['cards'][0]
            saved=review.mark_reviewed(path,SCOPE,first,{'deal':'123','fingerprint':card['fingerprint']},at=NOW)
            self.assertTrue(saved['cards'][0]['reviewed'])
            changed={'verified':True,'owner_email':OWNER,'observed_at':stamp(2),
                     'interventions':{'coverage':'verified','checked_at':stamp(2),'items':[
                         pending(action='Approve a different backup',changed_at=stamp(1),checked_at=stamp(2))]}}
            self.assertFalse(review.queue(SCOPE,changed,review.read(path),at=NOW+timedelta(hours=2))['cards'][0]['reviewed'])
            self.assertFalse(review.queue(SCOPE,first,review.read(path),preview=True,at=NOW)['cards'][0]['reviewed'])

    def test_coaching_waits_until_due_date_limits_results_and_keeps_gaps(self):
        inventory=[{'call_id':str(i),'member':'casey','occurred_at':stamp(-72-i),'call_url':CALL,
                    'customer_call':True,'disposition':'reviewed' if i<3 else 'missing_recording',**SHARED}
                   for i in range(4)]
        items=[{'call_id':str(i),'kind':'strong_example' if i==0 else 'growth_opportunity','title':'Example',
                'point':'Clear decision and next step','verified':True,'moments':[
                    {'call_id':str(i),'speaker_verified':True,'source_url':CALL,'offset_seconds':45,'summary':'Decision',**SHARED}],**SHARED}
               for i in range(4)]
        entry={'calls':inventory,'highlights':items,'expected_count':4,'inventory_complete':True,**SHARED}
        batch={'start':(NOW.date()-timedelta(days=14)).isoformat(),'end':NOW.date().isoformat(),
               'published_from':NOW.date().isoformat(),
               'people':{'casey':entry},'coverage':'verified','checked_at':stamp(-2),**SHARED}
        data={'owner_email':OWNER,'verified':True,'observed_at':stamp(-3),'coaching_reviews':[batch]}
        self.assertEqual(review.coaching(SCOPE,data,preview=True,at=NOW-timedelta(days=1))['people'],{})
        outcome=review.coaching(SCOPE,data,preview=True,at=NOW)
        self.assertEqual(outcome['state'],'partial')
        result=outcome['people']['casey']
        self.assertEqual((result['calls_reviewed'],result['calls_found']), (3,4))
        self.assertEqual([c['kind'] for c in result['highlights']],list(review.STYLES))
        self.assertEqual(result['highlights'][0]['moments'][0]['offset_seconds'],45)

    def test_editions_require_exact_slack_identity_and_avoid_ambiguous_titles(self):
        native={'result':'User ID: U0123456789\nReal Name: Casey Example\nEmail: lead@example.test\nTitle: Manager, Solutions Engineering'}
        current=edition.receipt({'identity':{'email':OWNER}},native,now=NOW)
        self.assertEqual(edition.public(current,OWNER,now=NOW),{'edition':'manager','initials':'CE','verified':True})
        self.assertEqual(edition.classify('Senior Solutions Engineer'),'ic')
        self.assertEqual(edition.classify('Account Manager'),'ic')
        self.assertIsNone(edition.classify('Senior Principal Lead'))
        self.assertFalse(edition.public(current,'changed@example.test',now=NOW)['verified'])
        with self.assertRaises(ValueError):
            edition.receipt({'identity':{'email':'changed@example.test'}},native,now=NOW)


if __name__=='__main__':
    unittest.main()
