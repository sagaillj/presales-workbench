"""Offline, synthetic credit reconciliation for ICs and managers."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import hex_reconciliation as credit
from usage_reporting import read, save

OWNER = 'owner@example.test'
LINK = 'https://app.hubspot.com/contacts/32/record/0-3/123'


class CreditTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/'workspace/personal'
        self.path = self.folder/credit.FILE
        self.now = datetime.now(timezone.utc)
        self.stamp = self.now.isoformat()
        self.profile = {
            'identity': {'email': OWNER, 'verified': True},
            'edition': {'verified': True, 'edition': 'ic', 'email': OWNER, 'observed_at': self.stamp,
                        'source_url': 'https://app.slack.com/team/U00000001'},
            'hubspot': {'portal_id': '32', 'owner_id': '10', 'se_owner_property': 'owner'},
            'read_requests': {key: dict(requested=True, status='verified', requested_at=self.stamp)
                              for key in ('crm', 'hex')},
            'schedules': {'enabled': True, 'recurring_requested': True, 'state': 'verified',
                          'authorization': {'owner': OWNER, 'state': 'chat_authorization_recorded',
                                            'source_requests': {'crm': self.stamp, 'hex': self.stamp}}}}
        save(self.root/'workspace/profile.json', self.profile)
        period = (self.now - timedelta(days=4)).strftime('%Y-%m')
        self.deal = dict(deal_id='123', name='Example', source_url=LINK, se_owner_id='10', verified=True,
                         checked_at=self.stamp, changed_at=self.ago(72), closed_at=self.ago(96),
                         outcome='won', eligible=True)
        self.detail = dict(account_email=OWNER, portal_id='32', subject_email=OWNER, period=period,
                           source_url='https://app.hex.tech/workspace/report', complete=True, verified=True,
                           observed_at=self.stamp, credit_ready_through=self.ago(24), outcomes=['won'],
                           expected_count=1, deal_ids=[456])
        self.report = dict(period=period, timezone='UTC', member='self', se_owner_id='10', subject_email=OWNER,
                           coverage='verified', deals=[self.deal], hex=self.detail)
        self.packet = dict(owner_email=OWNER, portal_id='32', role='ic', checked_at=self.stamp, coverage='verified',
                           crm_account=dict(accountId=32, userInformation=dict(ownerId=10, email=OWNER)),
                           reports=[self.report])

    def ago(self, hours):
        return (self.now-timedelta(hours=hours)).isoformat()

    def capture(self, packet=None, offset=0):
        at = self.now + timedelta(minutes=offset)
        packet = deepcopy(packet or self.packet)
        packet['checked_at'] = at.isoformat()
        if offset:
            for report in packet.get('reports', []):
                report['hex']['observed_at'] = at.isoformat()
                for deal in report['deals']:
                    if deal['checked_at'] == self.stamp:
                        deal['checked_at'] = at.isoformat()
        return credit.capture(self.root, self.profile, packet, now=at)

    def items(self, offset=0):
        return credit.summary(self.root, self.profile, now=self.now + timedelta(minutes=offset))['items']

    def test_exact_match_retires_gap_without_saving_inventory_or_other_fields(self):
        self.deal['notes'] = 'PRIVATE_EXTRA_TEXT'
        self.detail['deal_ids'] = [9999999999999]
        self.assertEqual(self.capture(), dict(state='verified', checked=1, flagged=1))
        self.assertEqual(self.capture()['flagged'], 1)
        item, = self.items()
        self.assertEqual((item['deal_id'], item['member'], item['deal_url']), ('123', 'self', LINK))
        for term in ('9999999999999', 'PRIVATE_EXTRA_TEXT', OWNER, 'deal_ids'):
            self.assertNotIn(term, self.path.read_text())
        self.detail['deal_ids'] = [123]
        self.assertEqual(self.capture(offset=1), dict(state='verified', checked=1, flagged=0))
        self.assertEqual(self.items(1), [])
        with self.assertRaises(ValueError):
            self.capture()

    def test_unexpired_gap_may_be_carried_but_partial_outer_page_retires_it(self):
        self.capture()
        for offset,mark in enumerate(({}, {'hasMore':True}),1):
            at = self.now + timedelta(minutes=offset)
            packet = dict(self.packet, checked_at=at.isoformat(), **mark)
            result = credit.capture(self.root, self.profile, packet, now=at)
            self.assertEqual(result['flagged'], 2-offset)
        self.assertEqual(self.items(2),[])

    def test_insufficient_hex_evidence_never_creates_a_flag(self):
        for changes in [dict(complete=False), dict(verified=False), dict(expected_count=0), dict(hasMore=True), dict(partial=True), dict(total=2),
                        dict(sampled=True), dict(filtered_sample=True), dict(conflicting_evidence=True),
                        dict(member='other'), dict(timezone='America/New_York'),
                        dict(deal_ids=['456', 456], expected_count=2), dict(credit_ready_through=None),
                        dict(observed_at=self.ago(49)), dict(observed_at=self.ago(-1)), dict(credit_ready_through=self.ago(-1)),
                        dict(portal_id='42'), dict(account_email='other@example.test'), dict(subject_email='other@example.test'),
                        dict(period='2001-01'), dict(source_url='https://app.hex.tech.evil.example/workspace/report'),
                        dict(source_url='https://app.hex.tech/report?token=secret'), dict(outcomes=[]),
                        dict(expected_count=True), dict(deal_ids=None), dict(deal_ids=[True]), dict(paging={'next': 1})]:
            with self.subTest(changes=changes):
                packet = deepcopy(self.packet)
                packet['reports'][0]['hex'].update(changes)
                self.assertEqual(self.capture(packet), dict(state='partial', checked=0, flagged=0))
                self.assertFalse(self.items())

    def test_missing_and_conflicting_crm_proof_suppress_old_results(self):
        self.capture()
        for i, change in enumerate([dict(verified=False), dict(eligible=None), dict(source_url=LINK+'0'),
                                    dict(checked_at=self.ago(49)), dict(closed_at='2001-01-01T00:00:00Z'),
                                    dict(changed_at=self.ago(1)), dict(se_owner_id='99'), dict(reopened=True),
                                    dict(outcome='unknown'), dict(outcome='lost')], 1):
            packet = deepcopy(self.packet)
            packet['reports'][0]['deals'][0].update(change)
            self.assertEqual(self.capture(packet, i)['flagged'], 0)
            self.assertFalse(self.items(i))
        self.deal.update(outcome='lost')
        self.detail.update(outcomes=['won', 'lost'], deal_ids=[], expected_count=0)
        self.assertEqual(self.capture(offset=11)['flagged'], 1)
        self.deal.update(outcome='open')
        self.assertEqual(self.capture(offset=12)['flagged'], 0)
        self.deal.update(outcome='won', eligible=False)
        self.assertEqual(self.capture(offset=13)['flagged'], 0)

    def test_disputed_outcomes_never_create_credit_flags_or_erase_other_reports(self):
        another = dict(self.deal, deal_id='124', source_url=LINK[:-1]+'4')
        for i, changes in enumerate((dict(subject_email='other@example.test'), dict(closed_lost=True),
                                     dict(closed_won=False), dict(closed=False), dict(contradicted=True),
                                     dict(scope_changed=True), dict(source_unavailable=True))):
            with self.subTest(changes=changes):
                self.report['deals'] = [dict(self.deal, **changes), another]
                self.assertEqual(self.capture(offset=i), dict(state='partial', checked=1, flagged=1))
                self.assertEqual([item['deal_id'] for item in self.items(i)], ['124'])

    def test_partial_delayed_unavailable_or_ambiguous_snapshots_retire_prior_flags(self):
        for i, coverage in enumerate(('partial', 'delayed', 'unavailable')):
            self.assertEqual(self.capture(offset=i*2)['flagged'], 1)
            gap = dict(owner_email=OWNER, role='ic', portal_id='32', coverage=coverage)
            self.assertEqual(self.capture(gap, i*2+1)['flagged'], 0)
            self.assertFalse(self.items(i*2+1))
        self.assertEqual(self.capture(offset=6)['flagged'], 1)
        self.detail['deal_ids'] = [123]
        self.assertEqual(self.capture(offset=6)['state'], 'partial')
        self.detail['deal_ids'] = []
        self.detail['expected_count'] = 0
        self.report['deals'].append({**self.deal, 'outcome': 'open'})
        self.assertEqual(self.capture(offset=7)['state'], 'partial')
        self.assertFalse(self.items(7))

    def test_repackaging_old_source_reads_cannot_revive_a_retired_gap(self):
        self.capture()
        self.capture({**self.packet, 'coverage': 'partial'}, offset=1)
        at = self.now + timedelta(minutes=2)
        packet = {**self.packet, 'checked_at': at.isoformat()}
        self.assertEqual(credit.capture(self.root, self.profile, packet, now=at)['flagged'], 0)
        self.assertFalse(self.items(2))

    def test_reopened_pipeline_takes_precedence_and_results_expire(self):
        self.capture()
        self.assertFalse(self.items(48*60+1))
        save(self.folder/'fast-deal-intake.json', dict(binding=[32, '10', OWNER], checked_at=self.ago(-1),
                                                       membership_verified=True, members={'123': {'eligible': True}}))
        self.assertTrue(self.items())
        self.assertFalse(self.items(60))

    def test_permission_role_and_account_revocation(self):
        self.capture()
        for changes in [dict(role='manager'), dict(owner_email='stranger@example.test'), dict(portal_id='77')]:
            with self.assertRaises(ValueError):
                self.capture({**self.packet, **changes})
        self.assertEqual(self.capture({**self.packet, 'crm_account': {'accountId': 999}}, 1)['flagged'], 0)
        self.capture(offset=2)
        self.profile['preferences'] = {'automatic_features': {'features': {'scorecard_reconciliation': False}}}
        save(self.root/'workspace/profile.json', self.profile)
        self.assertFalse(self.items(2))
        self.profile.pop('preferences')
        self.profile['read_requests']['hex']['requested'] = False
        save(self.root/'workspace/profile.json', self.profile)
        self.assertFalse(self.items(2))
        with self.assertRaises(ValueError):
            self.capture(offset=3)

    def test_manager_must_have_current_verified_roster_and_subject(self):
        self.profile['edition']['edition'] = self.packet['role'] = 'manager'
        self.profile['leadership'] = {'source_reads_enabled': True, 'hex_revision': 'r2'}
        save(self.root/'workspace/profile.json', self.profile)
        email = 'report@example.test'
        member = dict(id='one', manager_email=OWNER, relationship='direct_report', name='Fictional SE',
                      work_email=email, slack_id='U123456789', hubspot_owner_verified=True, hubspot_owner_id='11')
        roster = dict(manager_email=OWNER, verified=True, observed_at=self.stamp,
                      source_url='https://app.slack.com/team/U00000001', members=[member])
        path = self.root/'workspace/leadership/roster.json'
        save(path, roster)
        self.report.update(member='one', subject_email=email, se_owner_id='11')
        self.deal.update(se_owner_id='11')
        self.detail.update(source_revision='r2')
        self.assertEqual(self.capture()['flagged'], 0)
        self.detail.update(subject_email=email, source_revision='r1')
        self.assertEqual(self.capture(offset=1)['flagged'], 0)
        self.detail.update(source_revision='r2')
        self.assertEqual(self.capture(offset=2)['flagged'], 1)
        self.assertEqual(self.items(2)[0]['subject'], 'Fictional SE')
        member['hubspot_owner_verified'] = False
        save(path, roster)
        self.assertFalse(self.items(2))

    def test_tamper_and_replay_do_not_restore_findings(self):
        self.capture()
        data = read(self.path, {})
        data['items'][0]['hex_url'] = 'javascript:alert(1)'
        save(self.path, data)
        self.assertFalse(self.items())
        with self.assertRaises(ValueError):
            self.capture(offset=1)


if __name__ == '__main__':
    unittest.main()
