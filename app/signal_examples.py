"""Project current pilot decisions into a closed vocabulary for weekly review.

Only the facts are shareable. The first element of each pair is a local dedup
key. Neither the key nor the underlying receipts belong in a submission.
"""
from pathlib import Path

import deal_dossiers
import hex_reconciliation as credit
import team_patterns
import technical_win
from deal_signals import current, fingerprint, instant
from usage_reporting import read

STATES = ('blocked', 'open', 'demonstrated', 'accepted')
KINDS = {'strength': 'Team strength', 'friction': 'Team friction', 'stop': 'Repeated rework'}
CATEGORIES = {'product': 'Product', 'pricing': 'Pricing', 'process': 'Process',
              'rep': 'Sales practice', 'se': 'SE practice', 'enablement': 'Enablement'}


def validate(facts, role):
    """Fail closed on extra fields, wrong types (including bool counts) or new enum values."""
    if type(facts) is not dict or type(facts.get('lane')) is not str:
        return False
    if type(role) is not str or role not in ('ic', 'manager'):
        return False
    if facts['lane'] == 'technical':
        return (set(facts) == {'lane', *STATES}
                and all(type(facts[s]) is int and facts[s] >= 0 for s in STATES)
                and 1 <= sum(facts[s] for s in STATES) <= 30)
    if facts['lane'] == 'credit':
        return (set(facts) == {'lane', 'outcome', 'matched'} and type(facts['outcome']) is str
                and facts['outcome'] in ('won', 'lost') and type(facts['matched']) is bool)
    return (facts['lane'] == 'patterns' and role == 'manager'
            and set(facts) == {'lane', 'kind', 'category', 'support', 'exception', 'conflict'}
            and type(facts['kind']) is str and facts['kind'] in KINDS
            and type(facts['category']) is str and facts['category'] in CATEGORIES
            and type(facts['support']) is int and 3 <= facts['support'] <= 5
            and type(facts['exception']) is bool and type(facts['conflict']) is bool)


def describe(facts):
    """Templates summarize the decision. No source text or generated advice is replayed."""
    if not validate(facts, 'manager'):
        raise ValueError('Invalid pilot example.')
    decision = 'show'
    if facts['lane'] == 'technical':
        title = 'Technical win'
        total = sum(facts[s] for s in STATES)
        noun = 'criterion' if total == 1 else 'criteria'
        summary = f"Buyer acceptance was recorded for {facts['accepted']} of {total} required {noun}."
        evidence = [f"{facts[s]} {s}" for s in STATES[:-1] if facts[s]]
        if facts['demonstrated']:
            evidence.append('A demo alone does not establish acceptance.')
        if not evidence:
            evidence.append('Every listed criterion has explicit buyer acceptance.')
        proposal = 'Show the checklist in Pipeline.'
    elif facts['lane'] == 'credit':
        title = 'Contribution credit'
        summary = f"HubSpot marked a deal {facts['outcome']} by the Hex reporting cutoff."
        if facts['matched']:
            decision = 'quiet'
            evidence = ['The same deal ID appeared in the eligible Hex rows.']
            proposal = 'Skip the missing credit alert.'
        else:
            evidence = ['The eligible Hex rows did not include that deal ID.']
            proposal = 'Suggest checking the SE assignment and Hex filters before requesting a correction.'
    else:
        title = KINDS[facts['kind']]
        count = '5 or more' if facts['support'] == 5 else str(facts['support'])
        summary = f"{CATEGORIES[facts['category']]} came up on {count} separate deals in the reviewed month."
        evidence = ['Independent examples across at least three team members.']
        if facts['exception']:
            evidence.append('A counterexample limits where this applies.')
        if facts['conflict']:
            decision = 'quiet'
            evidence.append('Separate evidence contradicts the proposed action.')
            proposal = 'Withhold the recommendation.'
        else:
            proposal = 'Show the team pattern to the manager.'
    return dict(category=title, facts=summary, evidence=evidence, decision=decision, proposal=proposal)


def _technical(root, profile, delta, result, now):
    scope = deal_dossiers._scope(root, profile, now)
    incoming = {str(r['deal_id']): r for r in delta['deals']}
    if (result['checked'] != len(incoming) or delta['owner_email'] != scope['email']
            or delta['portal_id'] != scope['portal']):
        return
    # Match the owner filter in the personal and direct-report pipeline views.
    owners = dict(scope['emails'])
    if scope['role'] == 'manager':
        owners.pop(scope['owner'])
    deals = [d for d in deal_dossiers.summary(root, profile, now=now)['deals']
             if d['deal_id'] in incoming and owners.get(d['se_owner_id']) == d['owner_email']]
    checks = technical_win.summaries(root, profile, deals, now=now)
    for d in deals:
        row = incoming[d['deal_id']]
        item = checks.get(d['source_url'])
        if (not item or row['coverage'] != 'verified' or str(row['se_owner_id']) != d['se_owner_id']
                or instant(row['checked_at']) != instant(item['checked_at'])):
            continue
        criteria = sorted((c['requirement'], c['state'], c['next_test']) for c in item['criteria'])
        counts = {s: sum(state == s for _, state, _ in criteria) for s in STATES}
        yield [d['deal_id'], d['se_owner_id'], criteria], dict(lane='technical', **counts)


def _credit(root, profile, delta, result, now):
    if result['state'] != 'verified' or not result['checked']:
        return
    scope = credit._scope(root, profile, now)
    data = credit._store(root/'workspace/personal'/credit.FILE)
    checked = instant(delta['checked_at'])
    if (data['state'] != 'verified' or data['binding'] != scope['credit_binding']
            or delta['owner_email'] != scope['email'] or str(delta['portal_id']) != scope['portal']
            or not current(checked, now, credit.FRESH) or instant(data['checked_at']) != checked):
        return
    # Re-run the local comparison. Missing from the saved gaps alone does not
    # imply a match (open, ineligible, delayed and reopened deals also vanish).
    rows = []
    state, count, gaps = credit._compare(scope, delta, checked, compared=rows)
    if (state != 'verified' or count != data['checked'] or count != result['checked']
            or gaps != data['items'] or len(gaps) != result['flagged']):
        return
    missing = {r['deal_id'] for r in gaps}
    for r in credit._current_rows(root, scope, rows, now):
        facts = dict(lane='credit', outcome=r['outcome'], matched=r['deal_id'] not in missing)
        yield [r['deal_id'], r['member'], r['period']], facts


def _patterns(root, profile, delta, result, now, *, since=None):
    if delta['coverage'] != 'verified':
        return
    held = []
    view = team_patterns.summary(root, profile, now=now, _conflicts=held)
    if view['state'] != 'verified' or instant(view['as_of']) != instant(delta['checked_at']):
        return
    ctx = team_patterns.context(root, profile, now)
    data = read(ctx['path'], {})
    if data['binding'] != ctx['binding'] or data['digest'] != fingerprint(delta):
        return
    # An inventory-only receipt can complete the month and certify an earlier
    # decision. Use that theme's own review clock for the consent boundary.
    for conflict, rows in ((False, view['items']), (True, held)):
        for row in rows:
            if row['scope'] != 'team' or row['member_count'] < 3:
                continue
            theme = data['themes'][row['id']]
            reviewed = instant(theme.get('reviewed_at'))
            if since is not None and (not reviewed or reviewed < since):
                continue
            facts = dict(lane='patterns', kind=row['kind'], category=row['category'],
                         support=min(5, row['count']), exception=bool(row['exception_count']), conflict=conflict)
            sources = theme['examples']
            evidence = sorted((k, v['native'], v['position']) for k, v in sources.items()
                              if v['position'] != 'resolved')
            yield [row['id'], row['title'], row['action'], evidence], facts


def examples(root, profile, lane, delta, result, *, now, since=None):
    """After successful capture only. Unknown coverage never counts as a quiet decision."""
    try:
        role = profile['edition']['edition']
        project = {'technical': _technical, 'credit': _credit, 'patterns': _patterns}.get(lane)
        if not project or delta['role'] != role or result.get('accepted') is False:
            return []
        if since is not None:
            if lane == 'technical':
                if any(instant(r['checked_at']) < since for r in delta['deals']):
                    return []
            elif instant(delta['checked_at']) < since:
                return []
        extra = {'since': since} if lane == 'patterns' else {}
        return [(fingerprint([key, facts]), facts)
                for key, facts in project(Path(root).resolve(), profile, delta, result, now, **extra)
                if validate(facts, role)]
    except (ValueError, KeyError, TypeError, AttributeError, RuntimeError, OSError, OverflowError):
        return []
