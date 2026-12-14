"""Local-only end-to-end pilot review checks against isolated synthetic workspaces."""
from datetime import timedelta
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import adoption_reporting as adoption
import signal_pilot as pilot
import test_hex_reconciliation as credit
import test_signal_pilot as technical
import test_team_patterns as patterns
import usage_reporting as usage
import weekly_review as review
import weekly_sync

CONFIG = {'schema_version':1, 'deployment_verified':True,
          'endpoint':'https://script.google.com/macros/s/SYNTHETIC_REVIEW_TEST_ONLY/exec'}
KEY = 'example_key_for_local_tests_only_' * 2


class WeeklyReview(unittest.TestCase):
    def setUp(self):
        network = patch('socket.socket.connect', side_effect=AssertionError('Unexpected network call'))
        network.start()
        self.addCleanup(network.stop)

    def fixture(self, cls):
        t = cls()
        t.setUp()
        self.addCleanup(t.doCleanups)
        return t

    def prepare(self, t, reviewer=True):
        self.root = t.root
        self.role = t.profile['edition']['edition']
        self.now = t.now
        self.folder = self.root/'workspace/personal'
        self.contact = self.root/'app/product-contact.json'
        self.owner = t.profile['identity']['email']
        self.save_contact(self.owner if reviewer else 'maintainer@example.test')
        t.profile['organization'] = {'timezone':'UTC'}
        usage.save(self.root/'workspace/profile.json', t.profile)
        (self.root/'VERSION').write_text('0.17.10')
        self.scope = review.Scope(self.root, self.role, self.now)
        monday = self.now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=self.now.weekday())
        self.friday = monday + timedelta(days=4)
        self.due = max(self.now, self.friday)
        self.assertEqual(pilot.context(self.root, self.role, self.now)[1]['mode'], 'silent')

    def save_contact(self, email):
        usage.save(self.contact, {'feedback_email':email})

    def view(self, page='card', at=None):
        return review.view(self.root, self.role, page, now=at or self.due)

    def body(self, view, **fields):
        base = {k:view[k] for k in ('binding','revision')}
        if 'case' in view:
            return dict(base, week=view['week'], id=view['case']['id'],
                        action='vote' if 'vote' in fields else 'rate', **fields)
        return dict(base, action='sharing', consent=view['consent'], **fields)

    def update(self, body, at=None):
        return review.update(self.root, self.role, body, now=at or self.due)

    def capture(self, lane, packet):
        return pilot.capture(self.root, {lane:packet}, now=self.now)[lane]

    def test_silent_ic_blind_vote_then_reveal_and_rate(self):
        s = self.fixture(technical.Signals)
        self.prepare(s.t)
        self.assertFalse(self.view())
        self.assertEqual(self.capture('technical', s.packet)['checked'], 1)
        with self.assertRaises(ValueError):
            pilot.view(self.root, self.role, 'mode=personal&view=pipeline', now=self.now)
        card = self.view()
        self.assertEqual((card['total'],card['reviewed']), (1,0))
        case = card['case']
        self.assertEqual((case['role'],case['origin'],case['version']), ('ic','local','0.17.10'))
        self.assertIsNone(case['vote'])
        self.assertNotIn('decision', case)
        self.assertNotIn('proposal', case)
        self.assertFalse(self.view('settings'))
        self.assertEqual(self.capture('technical', s.packet)['changed'], 0)
        self.assertEqual(self.view(), card)
        vote = self.body(card, vote='yes')
        for bad in [self.body(card, rating='helpful'), dict(vote, revision=True), dict(vote, vote='arbitrary'),
                    dict(vote, id='invalid'), dict(vote, binding='other'), dict(vote, week='2025-01-06'),
                    dict(vote, comment='unapproved free text')]:
            with self.assertRaises(ValueError):
                self.update(bad)
        revealed = self.update(vote)
        self.assertEqual(revealed['case']['decision'], 'show')
        self.assertTrue(revealed['case']['proposal'])
        self.assertEqual(self.view(), revealed)
        for bad in [vote, self.body(revealed, vote='no'), self.body(revealed, rating='miss')]:
            with self.assertRaises(ValueError):
                self.update(bad)
        done = self.update(self.body(revealed, rating='helpful'))
        self.assertIsNone(done['case'])
        self.assertEqual(done['results'][0]['rating'], 'helpful')
        self.assertEqual(done['reviewed'], 1)
        self.assertEqual(done, self.view())
        serialized = self.scope.path.read_text() + json.dumps([card, revealed, done])
        for value in [self.owner, 'https://', 'deal_id', 'source_url', s.open['next_test'],
                      s.open['requirement'], s.done['evidence'], s.t.deal['name']]:
            self.assertNotIn(value, serialized)

    def manager(self):
        t = self.fixture(patterns.Patterns)
        t.roster['members'].append(dict(t.roster['members'][0], id='casey', name='Casey',
            work_email='casey@example.test', slack_id='U12345672', hubspot_owner_id='13'))
        t.inventory['members'].append('casey')
        t.deals[2].update(member='casey', se_owner_id='13')
        t.examples[2].update(member='casey')
        t.persist()
        return t

    def test_manager_week_and_scope_guardrails(self):
        t = self.manager()
        self.prepare(t)
        self.capture('patterns', dict(t.packet, checked_at=t.at, **t.full))
        card = self.view()
        self.assertEqual(card['case']['role'], 'manager')
        self.assertEqual(card['week'], self.scope.week)
        self.assertNotIn(t.theme['action'], self.scope.path.read_text())
        self.assertNotIn('Casey', json.dumps(card))
        expiry = self.friday + timedelta(days=7)
        self.assertEqual(self.view(at=expiry-timedelta(seconds=1)), card)
        self.assertFalse(self.view(at=expiry))
        vote = self.body(card, vote='unsure')
        with self.assertRaises(ValueError):
            self.update(vote, at=expiry)
        with self.assertRaises(ValueError):
            review.view(self.root, 'ic', 'card', now=self.due)
        self.save_contact('other@example.test')
        self.assertFalse(self.view())
        with self.assertRaises(ValueError):
            self.update(vote)
        self.save_contact(self.owner)
        pending = self.update(vote)
        self.assertEqual(self.update(self.body(pending, rating='unknown'))['reviewed'], 1)
        t.profile['schedules']['enabled'] = False
        t.persist()
        self.assertFalse(self.view())

    def test_manager_revocation_blocks_delivery_of_already_staged_examples(self):
        for change in ('disable_reads', 'remove_direct_report'):
            with self.subTest(change=change):
                t = self.manager()
                self.prepare(t, reviewer=False)
                scope = self.configure()
                scope.enroll(KEY, 'submit')
                settings = self.view('settings', at=self.now)
                self.update(self.body(settings, enabled=True), at=self.now)
                self.capture('patterns', dict(t.packet, checked_at=t.at, **t.full))
                saved = usage.read(scope.path, {})['weeks'][scope.week]
                self.assertEqual(saved['local'][0]['facts']['lane'], 'patterns')
                if change == 'disable_reads':
                    t.profile['leadership']['source_reads_enabled'] = False
                else:
                    t.roster['members'].pop()
                t.persist()
                sent = []
                result = weekly_sync.sync(self.root, now=self.due, post=lambda *args: sent.append(True))
                self.assertFalse(sent)
                self.assertFalse(result['sent'])

    def test_balanced_bounded_review_and_quiet_ratings(self):
        t = self.fixture(credit.CreditTest)
        self.prepare(t)
        t.report['deals'] = [dict(t.deal, deal_id=str(i), source_url=credit.LINK[:-3]+str(i))
                             for i in range(100,120)]
        t.detail.update(deal_ids=list(range(110,120)), expected_count=10)
        self.assertEqual(self.capture('credit', t.packet)['checked'], 20)
        card = self.view()
        self.assertEqual(card['total'], 5)
        self.assertEqual(len(usage.read(self.scope.path, {})['weeks'][self.scope.week]['local']), 10)
        self.assertEqual(self.capture('credit', t.packet)['checked'], 20)
        self.assertEqual(self.view(), card)
        decisions = []
        for _ in range(5):
            pending = self.update(self.body(card, vote='no'))
            decision = pending['case']['decision']
            decisions.append(decision)
            if decision == 'quiet':
                with self.assertRaises(ValueError):
                    self.update(self.body(pending, rating='noise'))
            card = self.update(self.body(pending, rating='quiet' if decision == 'quiet' else 'noise'))
        self.assertCountEqual(decisions, ['show']*3 + ['quiet']*2)
        self.assertEqual(card['reviewed'], 5)
        self.assertIsNone(card['case'])

    def test_incomplete_and_untrusted_data_stay_out(self):
        t = self.fixture(credit.CreditTest)
        self.prepare(t)
        incomplete = dict(t.packet, coverage='partial')
        self.assertEqual(self.capture('credit', incomplete)['state'], 'partial')
        self.assertFalse(self.view())
        self.assertFalse(self.scope.path.exists())
        s = self.fixture(technical.Signals)
        self.prepare(s.t)
        self.capture('technical', s.packet)
        data = usage.read(self.scope.path, {})
        data['weeks'][self.scope.week]['local'][0]['facts']['notes'] = 'private'
        usage.save(self.scope.path, data)
        self.assertFalse(self.view())
        # A broken optional review file must not change a real lane's successful result.
        self.scope.path.write_text('bad fixture')
        self.assertEqual(self.capture('technical', s.packet), {'checked':1,'changed':0})

    def configure(self):
        capability = patch.object(adoption, 'capability', return_value={'test':True})
        capability.start()
        self.addCleanup(capability.stop)
        usage.save(self.root/'app/usage-collector.json', CONFIG)
        usage.accept(self.folder, dict(action='accept', revision=0, accepted=True, disclosure=usage.CONSENT), CONFIG)
        adoption.accept(self.folder, dict(action='accept', revision=0, accepted=True,
                                           work_email=self.owner, disclosure=adoption.DISCLOSURE), CONFIG)
        return review.Scope(self.root, self.role, self.now)

    def test_reporting_and_enrollment_do_not_grant_example_consent(self):
        t = self.fixture(credit.CreditTest)
        self.prepare(t, reviewer=False)
        self.due = self.now  # Consent and subsequent captures happen during this week's runs.
        scope = self.configure()
        self.assertFalse(self.view('settings'))
        with self.assertRaises(ValueError):
            scope.enroll(KEY, 'pull')
        scope.enroll(KEY, 'submit')
        scope = review.Scope(self.root, self.role, self.now)
        with self.assertRaises(FileExistsError):
            scope.enroll(KEY, 'submit')
        self.assertFalse(self.view())
        settings = self.view('settings')
        self.assertFalse(settings['enabled'])
        self.assertNotIn(KEY, json.dumps(settings))
        self.capture('credit', t.packet)
        self.assertFalse(scope.path.exists())
        opt_in = self.body(settings, enabled=True)
        for bad in [dict(opt_in, consent='stale'), dict(opt_in, enabled=1), dict(opt_in, key=KEY)]:
            with self.assertRaises(ValueError):
                self.update(bad)
        enabled = self.update(opt_in)
        self.assertTrue(enabled['enabled'])
        self.capture('credit', t.packet)
        data = usage.read(scope.path, {})
        self.assertEqual(len(data['weeks'][scope.week]['local']), 1)
        self.assertNotIn(KEY, json.dumps(data))
        self.assertFalse(self.view())
        with self.assertRaises(ValueError):
            self.update(self.body(enabled, enabled=False))  # Sampling advanced the revision.
        disabled = self.update(self.body(self.view('settings'), enabled=False))
        self.assertFalse(disabled['enabled'])
        before = scope.path.read_bytes()
        self.capture('credit', t.packet)
        self.assertEqual(scope.path.read_bytes(), before)
        self.update(self.body(disabled, enabled=True))
        self.capture('credit', t.packet)
        fresh = usage.read(scope.path, {})
        old, = data['weeks'][scope.week]['local']
        new, = fresh['weeks'][scope.week]['local']
        self.assertNotEqual(old['id'], new['id'])
        self.assertEqual(old['facts'], new['facts'])
        enabled = self.view('settings')
        self.assertTrue(enabled['enabled'])
        t.profile['read_requests']['hex']['status'] = 'revoked'
        usage.save(self.root/'workspace/profile.json', t.profile)
        self.assertFalse(self.view('settings')['enabled'])
        with self.assertRaises(ValueError):
            self.update(self.body(enabled, enabled=False))
        self.save_contact('another@example.test')
        self.assertFalse(self.view('settings'))

    def test_maintainer_cannot_share_or_reuse_a_stale_card_after_access_changes(self):
        t = self.fixture(credit.CreditTest)
        self.prepare(t)
        scope = self.configure()
        with self.assertRaises(ValueError):
            scope.enroll(KEY, 'submit')
        scope.enroll(KEY, 'pull')
        self.assertFalse(self.view('settings'))
        self.capture('credit', t.packet)
        card = self.view()
        self.assertNotIn(KEY, json.dumps(card))
        vote = self.body(card, vote='yes')
        t.profile['read_requests']['hex']['status'] = 'revoked'
        usage.save(self.root/'workspace/profile.json', t.profile)
        self.assertFalse(self.view())
        with self.assertRaises(ValueError):
            self.update(vote)


if __name__ == '__main__':
    unittest.main()
