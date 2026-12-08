"""Combine unresolved New deal outreach where the CRM rep identity matches."""
from collections import defaultdict
from hashlib import sha256

from followups import consolidate_followups


def project(state):
    plan = state['morning_plan']
    rows = plan.get('priorities', [])
    owner = str(state.get('profile', {}).get('hubspot', {}).get('owner_id') or '')
    if not owner:
        return
    progress = state.get('progress', {}).get('tasks', {})
    drafts = {item.get('task_id'): item for item in state.get('communications', {}).get('items', [])}
    roster = {str(record['id']): record.get('properties', {}) for record in state.get('roster', [])}
    first = [row for row in rows if row.get('external_view') == 'first-touchpoints']
    people = defaultdict(list)
    for row in first:
        intake = row.get('intake') or {}
        deal = str(row.get('deal_id') or intake.get('deal_id') or '')
        properties = roster.get(deal, {})
        rep = properties.get('hubspot_owner_id')
        if rep:
            row['recipient_owner_id'] = str(rep)
        if (rep and str(properties.get('solutions_engineer_owner') or '') == owner and intake.get('deal_id')
                and intake.get('assignment_verified') and row.get('recipient_name')
                and not row.get('task_ids') and not row.get('waiting')
                and not any(progress.get(row['task_id'], {}).get(key) for key in ('done', 'archived', 'deleted'))
                and intake.get('status') not in {'outreach_sent', 'existing_contact_verified', 'assignment_and_existing_contact_verified_remaining_prep_open'}
                and intake.get('first_touch_state') not in {'outreach_sent', 'rep_confirmed_no_help', 'rep_acknowledged_standby', 'deal_contact_reported'}
                and drafts.get(row['task_id'], {}).get('status') not in {'verified_sent', 'sent_verified'}):
            people[str(rep)].append(row)
    definitions = {}
    for rep, members in people.items():
        if len({str(row['intake']['deal_id']) for row in members}) < 2:
            continue
        if len({row['recipient_name'] for row in members}) != 1:
            continue
        ids = sorted(row['task_id'] for row in members)
        ident = 'slack-outreach:' + sha256('|'.join([rep, *ids]).encode()).hexdigest()[:20]
        name = members[0]['recipient_name']
        definitions[ident] = {'id': ident, 'recipient_key': rep, 'recipient_name': name,
                              'title': 'Check in with ' + name, 'audience': 'direct_person',
                              'topics': [{'task_id': row['task_id'], 'label': row['intake'].get('name') or row.get('title') or 'Deal'}
                                         for row in members]}
    if not definitions:
        return
    grouped, _, _, groups = consolidate_followups(first, [], [], definitions.values())
    for card in grouped:
        bundle = definitions.get(card['task_id'])
        if bundle:
            card['outreach_bundle'] = True
            card['recipient_owner_id'] = bundle['recipient_key']
            card['deal_ids'] = [str(topic['intake']['deal_id']) for topic in card['topics']]
            card.pop('deal_id', None)
            card.pop('deal_url', None)
    by_child = {ident: group['id'] for group in groups for ident in group['task_ids']}
    by_id = {row['task_id']: row for row in grouped}
    seen = set()
    combined = []
    for row in rows:
        ident = by_child.get(row['task_id'])
        if not ident:
            combined.append(row)
        elif ident not in seen:
            combined.append(by_id[ident])
            seen.add(ident)
    plan['priorities'] = combined
    plan['first_touchpoints'] = grouped
