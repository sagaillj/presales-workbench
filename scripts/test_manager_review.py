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
                        {'contradicted':True},{'scope_changed':True},{'latest_context_checked':False},
                        {'latest_reply_at':stamp(-.5)},{'request_url':'https://mail.google.com/mail/u/0/#inbox'},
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

    def test_current_open_duty_survives_old_request_and_elapsed_due_date_but_stale_batches_do_not(self):
        duty=pending(request_at=stamp(-280),changed_at=stamp(-230),due_at=stamp(-2))
        data=packet([duty])
        data['interventions']['coverage']='partial'
        result=review.queue(SCOPE,data,at=NOW)
        self.assertEqual(result['state'],'partial')
        self.assertEqual(result['cards'][0]['action'],duty['action'])
        for key,value in [('checked_at',stamp(-180)),('checked_at',stamp(1)),('coverage','unavailable')]:
            data=packet([duty])
            data['interventions'][key]=value
            with self.subTest(key=key,value=value):
                result=review.queue(SCOPE,data,at=NOW)
                self.assertFalse(result['cards'])
                self.assertNotEqual(result['state'],'verified')
        self.assertFalse(review.queue(SCOPE,dict(packet([duty]),observed_at=stamp(-180)),at=NOW)['cards'])

    def test_latest_terminal_status_or_conflicting_evidence_never_revives_old_action(self):
        for status in ('reassigned','closed','withdrawn','resolved','superseded'):
            terminal={'deal_id':'123','portal_id':'53','verified':True,'target_email':OWNER,
                      'member':'casey','status':status,'request_url':SLACK,'checked_at':stamp(-.5)}
            self.assertEqual(review.queue(SCOPE,packet([terminal,pending()]),at=NOW)['cards'],[])
        for change in ({'deal_open':False},{'request_delivered':False},{'action_expired':True},
                       {'current_owner_verified':False},{'member':'former'},{'due_at':stamp(4)}):
            for items in ([pending(),pending(**change)],[pending(**change),pending()]):
                with self.subTest(change=change):
                    result=review.queue(SCOPE,packet(items),at=NOW)
                    self.assertEqual(result['cards'],[])
                    self.assertEqual(result['state'],'partial')
        self.assertEqual(len(review.queue(SCOPE,packet([pending(),pending()]),at=NOW)['cards']),1)

    def test_handoff_only_cancels_the_specific_request_and_obeys_the_roster(self):
        moved=pending(target_email='alternate@example.test',checked_at=stamp(-.5))
        self.assertFalse(review.queue(SCOPE,packet([pending(),moved]),at=NOW)['cards'])
        for other in (dict(moved,portal_id='54'),dict(moved,request_url=SLACK+'1'),
                      dict(moved,verified=False),dict(moved,checked_at=stamp(-4))):
            with self.subTest(other=other):
                self.assertEqual(len(review.queue(SCOPE,packet([pending(),other]),at=NOW)['cards']),1)
        scope=dict(SCOPE,members=[dict(SCOPE['members'][0],hubspot_owner_id='123')])
        self.assertFalse(review.queue(scope,packet([pending(se_owner_id='456')]),at=NOW)['cards'])
        self.assertEqual(len(review.queue(scope,packet([pending(se_owner_id='123')]),at=NOW)['cards']),1)

    def test_a_missing_source_holds_only_the_affected_decision(self):
        another=pending(deal_id='124',deal_url=DEAL[:-1]+'4',request_url=SLACK+'7')
        for change in ({'request_url':'https://example.slack.com/archives/C123456'},
                       {'request_url':DEAL},{'change_url':'https://app.hubspot.com/'},
                       {'request_url':SLACK+'?token=example'},{'change_url':DEAL+'2'},
                       {'member':'former','checked_at':stamp(-.5)}):
            data=packet([pending(**change),another])
            with self.subTest(change=change):
                result=review.queue(SCOPE,data,at=NOW)
                self.assertEqual([r['id'] for r in result['cards']],['124'])
                self.assertEqual(result['state'],'partial')
        malformed=review.queue(SCOPE,packet([pending(due_at='unconfirmed')]),at=NOW)
        self.assertEqual(malformed['state'],'partial')
        self.assertIsNone(malformed['cards'][0]['due_at'])
        valid=review.queue(SCOPE,packet([pending(change_url=DEAL)]),at=NOW)
        self.assertEqual(len(valid['cards']),1)

    def test_exact_review_version_can_reopen_even_for_a_late_logged_change(self):
        initial=packet([pending()])
        current=review.queue(SCOPE,initial,at=NOW)['cards'][0]
        receipts={'owner_email':OWNER,'deals':{'123':{'fingerprint':current['fingerprint'],'reviewed_at':NOW.isoformat()}}}
        refresh=pending(checked_at=stamp(-.5))
        self.assertTrue(review.queue(SCOPE,packet([refresh]),receipts,at=NOW)['cards'][0]['reviewed'])
        for change in ({'action':'Assign a different SE'},{'request_at':stamp(-1.5)},
                       {'changed_at':stamp(-1.5)},{'due_at':stamp(5)}):
            with self.subTest(change=change):
                result=review.queue(SCOPE,packet([pending(**change)]),receipts,at=NOW)
                self.assertFalse(result['cards'][0]['reviewed'])
        receipts['deals']['123']['reviewed_at']=stamp(2)
        self.assertFalse(review.queue(SCOPE,initial,receipts,at=NOW)['cards'][0]['reviewed'])
        earlier=pending(manager_last_review_at=stamp(-2.5),request_at=stamp(-2),changed_at=stamp(-3))
        self.assertFalse(review.queue(SCOPE,packet([earlier]),at=NOW)['cards'][0]['reviewed'])

    def test_coaching_keeps_specific_observations_and_withholds_conflicts(self):
        def call(key):
            return {'call_id':key,'member':'casey','call_url':CALL,'occurred_at':stamp(-64),
                    'customer_call':True,'disposition':'reviewed','duration_seconds':180}
        def card(key,kind='strong_example',offsets=(22,)):
            return {'call_id':key,'title':'Migration rehearsal','point':'The buyer confirmed the pilot scope.',
                    'kind':kind,'verified':True,'moments':[{'call_id':key,'source_url':CALL,
                        'offset_seconds':s,'summary':'Confirmed scope','speaker_verified':True} for s in offsets]}
        def result(calls,highlights,**changes):
            entry={'calls':calls,'highlights':highlights,'inventory_complete':True,'expected_count':len(calls)}
            batch={'start':'2026-11-30','end':'2026-12-07','published_from':'2026-12-07',
                   'checked_at':stamp(-1),'people':{'casey':entry},'coverage':'verified',**changes}
            data=dict(packet([]),coaching_reviews=[batch])
            return review.coaching(SCOPE,data,at=NOW)
        first=card('a',offsets=(22,22,68))
        good=result([call('a')],[first])
        self.assertEqual(good['state'],'verified')
        self.assertEqual([m['offset_seconds'] for m in good['people']['casey']['highlights'][0]['moments']],[22,68])
        for level in ('pattern','performance','team'):
            self.assertFalse(result([call('a')],[dict(first,scope=level)])['people']['casey']['highlights'])
        disputed=result([call('a'),dict(call('a'),disposition='missing_recording'),call('b')],
                         [card('a'),card('b')])
        self.assertEqual(disputed['state'],'partial')
        self.assertEqual([c['call_id'] for c in disputed['people']['casey']['highlights']],['b'])
        conflict=card('a','growth_opportunity')
        for cards in ([first,conflict],[conflict,first]):
            current=result([call('a')],cards)
            self.assertEqual([m['offset_seconds'] for m in current['people']['casey']['highlights'][0]['moments']],[68])
        for bad in (dict(call('a'),occurred_at=stamp(-24)),dict(call('a'),participation_verified=False)):
            current=result([bad,call('b')],[card('a'),card('b')],checked_at=stamp(-48))
            self.assertEqual(current['state'],'partial')
            self.assertEqual([c['call_id'] for c in current['people']['casey']['highlights']],['b'])
        self.assertFalse(result([dict(call('a'),contradicted=True)],[card('a')])['people']['casey']['highlights'])
        self.assertFalse(result([call('a')],[dict(card('a'),withdrawn=True)])['people']['casey']['highlights'])
        for change in ({'conflicting_evidence':True},{'source_url':'https://app.gong.io/'},{'source_url':'https://app.gong.io/call?id=other'},
                       {'offset_seconds':180},{'member':'another'},{'speaker_verified':False}):
            bad=card('a')
            bad['moments'][0].update(change)
            self.assertFalse(result([call('a')],[bad])['people']['casey']['highlights'])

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
