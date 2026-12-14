"""Recheck aging Workbench tasks without changing their original dates or progress."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usage_reporting import edit_lock, read, save

FILE = 'task-freshness.json'
MAX_AGE = timedelta(hours=24)
DECISIONS = {'current', 'obsolete', 'source_unavailable'}


def stamp(value):
    try:
        at = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return at if at.utcoffset() is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def record(folder, rows, now=None):
    now = now or datetime.now(timezone.utc)
    path = Path(folder) / FILE
    if not isinstance(rows, list) or not rows:
        raise ValueError('Supply exact task review dispositions.')
    staged = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Each disposition must be an object.')
        ident, decision = row.get('task_id'), row.get('decision')
        reason, source, at = row.get('reason'), row.get('source'), stamp(row.get('checked_at'))
        if (not isinstance(ident, str) or not ident or ident in staged or decision not in DECISIONS
                or not isinstance(reason, str) or not reason.strip() or not isinstance(source, str)
                or not source.strip() or not at or at > now):
            raise ValueError('Provide a unique task ID, evidence source, check time and reasoned disposition.')
        staged[ident] = {'decision': decision, 'reason': reason, 'source': source, 'checked_at': at.isoformat()}
    with edit_lock(folder, '.task-freshness.lock', wait=True):
        evidence = read(path, {'items': {}})
        for ident, row in staged.items():
            previous = evidence['items'].get(ident)
            if previous and stamp(previous['checked_at']) > stamp(row['checked_at']):
                continue
            if previous and previous['decision'] == 'obsolete' and row['decision'] == 'source_unavailable':
                continue
            evidence['items'][ident] = row
        save(path, evidence)
    return staged


def as_object(value):
    # Older packets may have persisted null history entries. Ignore them on
    # read without rewriting the source record or treating it as verification.
    return value if isinstance(value, dict) else {}


def project(folder, state, now=None):
    from hourly_calendar_cards import FILE as OCCURRENCES, retirement_reason, project_schedule
    now = now or datetime.now(timezone.utc)
    plan = state['morning_plan']
    saved = as_object(as_object(read(Path(folder) / FILE, {})).get('items'))
    history = as_object(as_object(state.get('task_history')).get('items'))
    occurrences = as_object(read(Path(folder) / OCCURRENCES, {}))
    project_schedule(state.get('snapshot'), occurrences, now)
    due = []
    retired = set()
    for lane in ('priorities', 'internal'):
        current = []
        for item in plan.get(lane, []):
            ident = (item.get('task_id') or item.get('id')) if isinstance(item, dict) else None
            if not isinstance(ident, str) or not ident.strip():
                # Keep damaged legacy records on disk, never treat them as actionable.
                continue
            progress = state.get('progress', {}).get('tasks', {}).get(ident, {})
            if any(progress.get(key) for key in ('done', 'archived', 'deleted')):
                current.append(item)
                continue
            reason = retirement_reason(item, occurrences, now)
            if reason:
                retired.add(ident)
                plan.setdefault('not_on_today', []).append({**item, 'task_id': ident, 'filter_reason': reason})
                continue
            review = as_object(saved.get(ident))
            if review.get('decision')=='source_unavailable' and stamp(review.get('checked_at')):
                item['advice_gap_at']=review['checked_at']
            if review.get('decision') == 'obsolete':
                retired.add(ident)
                plan.setdefault('not_on_today', []).append(
                    {**item, 'task_id': ident, 'filter_reason': review['reason'], 'freshness_source': review['source']})
                continue
            current.append(item)
            created = stamp(item.get('created_at')) or stamp(item.get('added_at')) or stamp(as_object(history.get(ident)).get('added_at'))
            # A source outage does not reset the last successful recheck.
            checked = stamp(review.get('checked_at')) if review.get('decision') == 'current' else None
            baseline = max(filter(None, (created, checked)), default=None)
            if baseline and now - baseline >= MAX_AGE:
                due.append({'task_id': ident, 'lane': lane, 'title': item.get('title') or item.get('label'),
                            'deal_id': item.get('deal_id'), 'last_verified_or_added_at': baseline.isoformat()})
        plan[lane] = current
    for lane in ('deal_work', 'first_touchpoints'):
        if lane in plan:
            plan[lane] = [item for item in plan[lane] if isinstance(item, dict) and (item.get('task_id') or item.get('id')) not in retired]
    state['task_rechecks_due'] = due
