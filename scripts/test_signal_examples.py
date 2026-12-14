"""Only verified current decisions can become bounded weekly review examples."""
from datetime import timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import signal_examples as review
import technical_win
import test_deal_dossiers as dossiers
import test_hex_reconciliation as hex_tests
import test_signal_pilot as technical
import test_team_patterns as patterns
from usage_reporting import save


class Examples(unittest.TestCase):
    def fixture(self, cls):
        t = cls()
        t.setUp()
        self.addCleanup(t.doCleanups)
        return t

    def capture(self, t, lane, packet, *, since=None):
        module = {'credit': hex_tests.credit, 'technical': technical_win, 'patterns': patterns.pilot}[lane]
        result = module.capture(t.root, t.profile, packet, now=t.now)
        return review.examples(t.root, t.profile, lane, packet, result, now=t.now, since=since)

    def test_closed_schema_and_roles(self):
        t = dict(lane='technical', blocked=0, open=1, demonstrated=1, accepted=0)
        c = dict(lane='credit', outcome='lost', matched=False)
        p = dict(lane='patterns', kind='strength', category='rep', support=5, exception=True, conflict=False)
        for facts in [t, c, p]:
            self.assertTrue(review.validate(facts, 'manager'))
            self.assertEqual(review.validate(facts, 'ic'), facts != p)
            self.assertFalse(review.validate(facts, 'admin'))
            self.assertFalse(review.validate(dict(facts, notes='private'), 'manager'))
            self.assertEqual(set(review.describe(facts)), {'category','facts','evidence','decision','proposal'})
        for invalid in [None, [], {}, dict(t, open=True), dict(t, open=-1), dict(t, blocked=29),
                        dict(t, open=0, demonstrated=0), dict(t, demonstrated=1.0), dict(c, matched=0),
                        dict(c, outcome='Won'), dict(p, category=[]), dict(p, kind='individual'),
                        dict(p, support=2), dict(p, support=6), dict(p, conflict=1)]:
            self.assertFalse(review.validate(invalid, 'manager'))
            with self.assertRaises(ValueError):
                review.describe(invalid)
        self.assertIn('5 or more', review.describe(p)['facts'])

    def test_technical_rechecks_and_updates_disputes(self):
        s = self.fixture(technical.Signals)
        t = s.t
        original, = self.capture(t, 'technical', s.packet)
        self.assertRegex(original[0], r'^[0-9a-f]{64}$')
        self.assertEqual(original[1], dict(lane='technical', blocked=1, open=0, demonstrated=0, accepted=1))
        t.now += timedelta(minutes=1)
        s.row['checked_at'] = t.now.isoformat()
        self.assertEqual(self.capture(t, 'technical', s.packet), [original])
        t.now += timedelta(minutes=1)
        s.row['checked_at'] = t.now.isoformat()
        s.open.update(at=s.row['checked_at'], state='demonstrated')
        changed, = self.capture(t, 'technical', s.packet)
        self.assertNotEqual(original[0], changed[0])
        self.assertEqual(changed[1]['demonstrated'], 1)
        t.now += timedelta(minutes=1)
        s.row['checked_at'] = t.now.isoformat()
        s.open.update(state='blocked')  # Two different states on the same evidence clock.
        self.assertFalse(self.capture(t, 'technical', s.packet))

    def test_accepted_still_shown_partial_never_quiet(self):
        s = self.fixture(technical.Signals)
        s.row.update(criteria=[s.done], required_count=1)
        (_, facts), = self.capture(s.t, 'technical', s.packet)
        self.assertEqual(review.describe(facts)['decision'], 'show')
        s.t.now += timedelta(minutes=1)
        s.row.update(coverage='partial', checked_at=s.t.now.isoformat())
        self.assertFalse(self.capture(s.t, 'technical', s.packet))

    def test_technical_manager_only_current_direct_reports(self):
        s = self.fixture(technical.Signals)
        for owner in ['10', '11']:
            t = self.fixture(dossiers.DossierTest)
            t.profile.update(leadership={'source_reads_enabled':True})
            t.profile['edition']['edition'] = 'manager'
            save(t.root/'workspace/profile.json', t.profile)
            member = dict(id='one', manager_email=dossiers.OWNER, relationship='direct_report',
                          name='Example', work_email='one@example.test', slack_id='U12345671',
                          hubspot_owner_verified=True, hubspot_owner_id='11')
            path = t.root/'workspace/leadership/roster.json'
            roster = dict(manager_email=dossiers.OWNER, verified=True, observed_at=t.stamp,
                          source_url='https://app.slack.com/team/U00000001', members=[member])
            save(path, roster)
            t.props['owner'] = owner
            t.scan()
            t.update(role='manager', deals=[dict(t.deal, se_owner_id=owner)])
            row = dict(s.row, se_owner_id=owner, crm_modified_at=t.stamp, checked_at=t.stamp)
            packet = dict(s.packet, role='manager', deals=[row])
            self.assertEqual(len(self.capture(t, 'technical', packet)), int(owner == '11'))
            member['hubspot_owner_verified'] = False
            save(path, roster)
            self.assertFalse(review.examples(t.root, t.profile, 'technical', packet, {'checked':1}, now=t.now))

    def test_hex_missing_matched_and_excluded(self):
        t = self.fixture(hex_tests.CreditTest)
        t.report['deals'] += [dict(t.deal, deal_id='456', source_url=hex_tests.LINK[:-3]+'456'),
                              dict(t.deal, deal_id='789', source_url=hex_tests.LINK[:-3]+'789', eligible=False),
                              dict(t.deal, deal_id='987', source_url=hex_tests.LINK[:-3]+'987', outcome='open')]
        rows = self.capture(t, 'credit', t.packet)
        self.assertEqual([facts for _, facts in rows],
                         [dict(lane='credit', outcome='won', matched=match) for match in (False, True)])
        self.assertEqual([review.describe(f)['decision'] for _, f in rows], ['show','quiet'])
        self.assertEqual([row['deal_id'] for row in t.items()], ['123'])
        t.now += timedelta(minutes=1)
        t.packet['checked_at'] = t.detail['observed_at'] = t.now.isoformat()
        for row in t.report['deals']:
            row['checked_at'] = t.now.isoformat()
        self.assertEqual(self.capture(t, 'credit', t.packet), rows)
        t.detail['complete'] = False
        self.assertFalse(self.capture(t, 'credit', t.packet))

    def test_reopened_hex_match_is_not_quiet(self):
        t = self.fixture(hex_tests.CreditTest)
        t.detail['deal_ids'] = [123]
        save(t.folder/'fast-deal-intake.json',
             dict(binding=[32, '10', hex_tests.OWNER], checked_at=t.stamp, membership_verified=True,
                  members={'123': {'eligible':True}}))
        self.assertFalse(self.capture(t, 'credit', t.packet))

    def patterns(self, third=True):
        t = self.fixture(patterns.Patterns)
        if third:
            t.roster['members'].append(dict(t.roster['members'][0], id='casey', name='Casey',
                work_email='casey@example.test', slack_id='U12345672', hubspot_owner_id='13'))
            t.inventory['members'].append('casey')
            t.deals[2].update(member='casey', se_owner_id='13')
            t.examples[2].update(member='casey')
            t.persist()
        return t, dict(t.packet, checked_at=t.at, **t.full)

    def test_team_pattern_exception_then_independent_contradiction(self):
        t, packet = self.patterns()
        t.examples[3]['position'] = 'counterexample'
        normal, = self.capture(t, 'patterns', packet)
        self.assertEqual(normal[1], dict(lane='patterns', kind='friction', category='product',
                                         support=3, exception=True, conflict=False))
        self.assertEqual(review.describe(normal[1])['decision'], 'show')
        t.now += timedelta(minutes=1)
        packet['checked_at'] = t.now.isoformat()
        self.assertEqual(self.capture(t, 'patterns', packet), [normal])
        t.now += timedelta(minutes=1)
        packet['checked_at'] = t.now.isoformat()
        t.examples.append(dict(deal_id='5', member='alex', at=t.at, source_url='https://app.gong.io/call?id=55',
                               customer_call=True, offset_seconds=20, speaker_verified=True, verified=True,
                               position='contradicts_action', attributed=True, observation='Buyer disputes that action.'))
        held, = self.capture(t, 'patterns', packet)
        self.assertEqual(held[1], dict(normal[1], conflict=True))
        self.assertNotEqual(normal[0], held[0])
        self.assertEqual(review.describe(held[1])['decision'], 'quiet')
        self.assertFalse(t.show()['items'])

    def test_inventory_only_certifies_current_theme_and_held_decision(self):
        for conflict in (False, True):
            with self.subTest(conflict=conflict):
                t, packet = self.patterns()
                if conflict:
                    t.examples[3]['position'] = 'contradicts_action'
                inventory = packet.pop('inventory')
                consent = t.now
                self.assertFalse(self.capture(t, 'patterns', packet, since=consent))
                self.assertEqual(t.show()['state'], 'partial')
                t.now += timedelta(minutes=1)
                delta = dict(t.packet, checked_at=t.now.isoformat(), inventory=inventory)
                example, = self.capture(t, 'patterns', delta, since=consent)
                self.assertEqual(example[1]['conflict'], conflict)
                self.assertEqual(t.show()['state'], 'verified')
                t.now += timedelta(minutes=1)
                delta['checked_at'] = t.now.isoformat()
                self.assertEqual(self.capture(t, 'patterns', delta, since=consent), [example])

    def test_inventory_does_not_backfill_themes_reviewed_before_consent(self):
        t, packet = self.patterns()
        inventory = packet.pop('inventory')
        self.assertFalse(self.capture(t, 'patterns', packet))
        consent = t.now + timedelta(seconds=1)
        t.now += timedelta(minutes=1)
        delta = dict(t.packet, checked_at=t.now.isoformat(), inventory=inventory)
        self.assertFalse(self.capture(t, 'patterns', delta, since=consent))
        self.assertTrue(t.show()['items'])
        # An unrelated fresh theme does not refresh the original theme's review clock.
        t.now += timedelta(minutes=1)
        fresh = dict(t.theme, id='new', category='process')
        current = dict(delta, checked_at=t.now.isoformat(), themes=[fresh])
        (_, facts), = self.capture(t, 'patterns', current, since=consent)
        self.assertEqual(facts['category'], 'process')

    def test_individual_coaching_is_excluded_even_when_locally_visible(self):
        t, packet = self.patterns()
        calls = [dict(deal_id=str(i), member='alex', source_url='https://app.gong.io/call?id='+str(i),
                      at=t.at, offset_seconds=i, speaker_verified=True, customer_call=True, actor_member='alex',
                      observation='Verified export mapping '+str(i), attributed=True, verified=True)
                 for i in (1, 5, 7)]
        t.theme.update(member='alex', scope='individual', category='se', kind='strength', examples=calls,
                       title='Mapping checks', action='Share validation steps in a peer session.')
        self.assertFalse(self.capture(t, 'patterns', packet))
        self.assertEqual(t.show()['items'][0]['member_name'], 'Alex')

    def test_no_small_team_partial_month_or_duplicate_conflicts(self):
        t, packet = self.patterns(third=False)
        self.assertFalse(self.capture(t, 'patterns', packet))
        self.assertTrue(t.show()['items'])
        t, packet = self.patterns()
        packet.pop('inventory')
        self.assertFalse(self.capture(t, 'patterns', packet))
        t, packet = self.patterns()
        t.examples[3].update(position='contradicts_action', observation=t.examples[0]['observation'])
        self.assertFalse(self.capture(t, 'patterns', packet))


if __name__ == '__main__':
    unittest.main()
