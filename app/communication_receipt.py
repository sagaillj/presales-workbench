"""Bound a communication decision to the exact local attempt and candidate set."""
from math import isfinite
from uuid import uuid4

from usage_reporting import read
from communications_journal import digest


def contract(email, edition, start, end):
    return {'attempt': uuid4().hex, 'owner_email': email.casefold(), 'edition': edition,
            'from': start.isoformat(), 'through': end.isoformat()}


def task_versions(folder):
    from orientation import task_rows
    tasks = task_rows(read(folder/'state.json', {}))
    progress = read(folder/'progress.json', {}).get('tasks', {})
    return {key: digest([row, progress.get(key)]) for key, row in tasks.items()}


def saved_changes_match(folder, before, record):
    ids = record.get('changed_task_ids')
    if not ids:
        return True
    after = task_versions(folder)
    return len(set(ids)) == len(ids) and all(i in after and before.get(i) != after[i] for i in ids)


def validate(record, run, expected, candidates, turn):
    if (turn != 'completed' or not isinstance(record, dict) or record.get('run_id') != run
            or any(record.get(k) != v for k, v in expected.items())
            or record.get('status') not in ('completed', 'partial')
            or record.get('verified_readback') is not True
            or not isinstance(record.get('changed_task_ids'), list)
            or any(not isinstance(i, str) or not i.strip() for i in record['changed_task_ids'])
            or not isinstance(record.get('remaining_gaps'), list)):
        return None
    updates = []
    for source, rows in candidates.items():
        wanted = {row['key']: row['version'] for row in rows}
        if len(wanted) != len(rows):
            return None
        verdicts = record.get(source + '_verification', [])
        if not isinstance(verdicts, list) or len(verdicts) != len(wanted):
            return None
        for row in verdicts:
            if not isinstance(row, dict):
                return None
            ident, decision = row.get('id'), row.get('decision')
            if (not isinstance(ident, str) or ident not in wanted or
                    decision not in ('actionable', 'no_action', 'pending')):
                return None
            if decision != 'pending' and row.get('exact_review') is not True:
                return None
            updates.append((source, ident, wanted.pop(ident), decision))
    if record['changed_task_ids'] and not any(u[3]=='actionable' for u in updates):
        return None
    return updates


def lanes_incomplete(lanes):
    return any(isinstance(row, dict) and
               (row.get('state') in ('partial','unavailable','pending','blocked','failed','interrupted')
                or row.get('deferred_ready') or row.get('field_follow_up')
                or row.get('turn') and row.get('turn') != 'completed')
               for row in lanes.values())


def totals(result):
    """Keep legacy per-lane data intact. Unknown measurements are never counted as zero."""
    lanes = [row for row in (result, result.get('call_review'), result.get('manager_one_on_ones'))
             if isinstance(row, dict) and (row.get('model_started') or row.get('turn') or row.get('attempted'))]
    tokens = {}
    for row in lanes:
        if not isinstance(row.get('tokens'), dict):
            tokens = None
            break
        for name, value in row['tokens'].items():
            if type(value) is int and value >= 0:
                tokens[name] = tokens.get(name, 0) + value
    summary = {'model_turns': len(lanes), 'tokens': tokens}
    for field in ('reported_cost_usd','estimated_api_usd'):
        values = [row[field] for row in lanes if type(row.get(field)) in (int, float)
                  and isfinite(row[field]) and row[field] >= 0]
        summary['known_'+field] = round(sum(values), 7)
        summary[field] = summary['known_'+field] if len(values) == len(lanes) else None
        summary['unknown_cost_turns' if field == 'reported_cost_usd' else 'unpriced_turns'] = len(lanes)-len(values)
    return summary
