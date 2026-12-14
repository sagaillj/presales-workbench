"""Merge a source refresh in memory. Reject malformed collections before saving."""
from copy import deepcopy
from datetime import date, datetime


# Scope keys by path. A task's nested evidence or notes may be plain text arrays.
TASK_LISTS = {
    'tasks': 'id', 'internal_work': 'id', 'morning_plan.internal': 'id',
    'morning_plan.priorities': 'task_id', 'morning_plan.deal_work': 'task_id',
    'morning_plan.first_touchpoints': 'task_id',
}
COLLECTIONS = {
    **TASK_LISTS, 'calls': 'call_id', 'demo_requests': 'id', 'changes': 'id',
    'notes': 'id', 'roster': 'id', 'communications.items': 'id',
    'communications.bundles': 'id', 'snapshot.schedule': 'id', 'snapshot.feed': 'id',
    'coaching.feedback': 'id', 'coaching.evidence': 'id', 'coaching.focus': 'id',
    'coaching.qci_goals': 'id', 'coaching.weekly_reviews': 'id',
    'product_roadblocks.roadblocks': 'id', 'queue.items': 'id', 'weekly_suggestions.items': 'id',
}
OBJECTS = {key.split('.')[0] for key in COLLECTIONS if '.' in key} | {
    'task_briefs', 'task_briefs.items', 'task_history', 'task_history.items', 'demo_calendar',
}


def stable(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def aliases(row, path):
    """Use identities already recognized by the queue and coaching views."""
    if not isinstance(row, dict):
        raise ValueError(f'{path} needs object records')
    keys = set()
    for field in (('key', 'id') if path == 'queue.items' else ('id',)):
        if field in row:
            if not stable(row[field]) and type(row[field]) is not int:
                raise ValueError(f'{path} needs a stable {field}')
            keys.add(('id', str(row[field])))
    if path == 'coaching.weekly_reviews' and 'week_end' in row:
        if not stable(row['week_end']):
            raise ValueError('coaching.weekly_reviews needs a valid week_end')
        keys.add(('week', date.fromisoformat(row['week_end']).isoformat()))
    if path == 'coaching.feedback':
        day = row.get('received_date') or row.get('date')
        text = row.get('quote') or row.get('text')
        if isinstance(day, str) and isinstance(text, str) and text.strip():
            author = row.get('manager') or row.get('person') or row.get('author') or ''
            link = row.get('source_url') or ''
            if not isinstance(author, str) or not isinstance(link, str):
                raise ValueError('Use a source link and attribution in coaching.feedback')
            keys.add(('feedback', date.fromisoformat(day).isoformat(), author, link, text))
    if not keys:
        raise ValueError(f'{path} needs a stable identity')
    return keys


def merge_aliases(old, new, path):
    result, positions = [], {}
    for rows in (old, new):
        if not isinstance(rows, list):
            raise ValueError(f'{path} must be a list')
        touched = set()
        for row in rows:
            names = aliases(row, path)
            matches = {positions[name] for name in names if name in positions}
            if len(matches) > 1 or matches & touched:
                raise ValueError(f'Duplicate or conflicting identity in {path}')
            index = next(iter(matches), len(result))
            if matches:
                previous = result[index]
                for field in ('id', 'key') if path == 'queue.items' else ('id',):
                    if field in previous and field in row and str(previous[field]) != str(row[field]):
                        raise ValueError(f'Conflicting {field} in {path}')
                row = merge(previous, row, path + '[]')
                for alias in aliases(previous, path):
                    del positions[alias]
            else:
                result.append(None)
            for name in aliases(row, path):
                if name in positions:
                    raise ValueError(f'Ambiguous identity in {path}')
                positions[name] = index
            result[index] = deepcopy(row)
            touched.add(index)
    return result


def merge_events(old, new):
    """Compare whole observations so a reschedule cannot inherit stale consent."""
    latest, labels = {}, {}
    is_map = isinstance(old if old is not None else new, dict)
    for rows in ([] if old is None else old, new):
        if not isinstance(rows, (list, dict)):
            raise ValueError('demo_calendar.events needs an event list or map')
        entries = rows.items() if isinstance(rows, dict) else ((None, row) for row in rows)
        for label, event in entries:
            ident = event.get('id') if isinstance(event, dict) else None
            if not stable(ident) and type(ident) is not int:
                raise ValueError('demo_calendar.events needs a stable id')
            observed = zoned(event.get('verified_at'), 'demo_calendar.events.verified_at')
            key = str(ident)
            if is_map:
                labels.setdefault(key, label if label is not None else key)
            prior = latest.get(key)
            if prior and prior[0] == observed and prior[1] != event:
                raise ValueError('Conflicting demo calendar observations at the same time')
            if not prior or observed > prior[0]:
                latest[key] = (observed, deepcopy(event))
    if not is_map:
        return [event for _, event in latest.values()]
    if len(set(labels.values())) != len(labels):
        raise ValueError('Conflicting keys in demo_calendar.events')
    return {labels[key]: event for key, (_, event) in latest.items()}


def validate_task(row, label):
    if 'id' in row and 'task_id' in row and row['id'] != row['task_id']:
        raise ValueError(f'{label} has conflicting task identifiers')
    if 'task_ids' not in row:
        return
    members = row['task_ids']
    if (not isinstance(members, list) or any(not stable(key) for key in members)
            or len(set(members)) != len(members)):
        raise ValueError(f'{label} needs unique grouped task IDs')
    topics = row.get('topics', [])
    if not isinstance(topics, list) or not all(isinstance(item, dict) for item in topics):
        raise ValueError(f'{label} needs a list of topic records')
    seen = set()
    for topic in topics:
        key = topic.get('task_id', topic.get('id'))
        if not stable(key) or topic.get('id', key) != key or key not in members or key in seen:
            raise ValueError(f'{label} needs unique topic IDs matching the grouped tasks')
        seen.add(key)


def index_rows(rows, path, key):
    if not isinstance(rows, list):
        raise ValueError(f'{path} must be a list')
    result = {}
    for i, row in enumerate(rows):
        value = row.get(key) if isinstance(row, dict) else None
        if not stable(value) and (path in TASK_LISTS or type(value) is not int):
            raise ValueError(f'{path}[{i}] needs a stable {key}')
        if str(value) in result:
            raise ValueError(f'Duplicate {key} in {path}')
        if path in TASK_LISTS:
            validate_task(row, f'{path}[{i}]')
        result[str(value)] = row
    return result


def merge(old, new, path=''):
    """Upsert by the documented identity even when this is the first packet."""
    if path == 'demo_calendar.events':
        return merge_events(old, new)
    if path in ('queue.items', 'coaching.feedback', 'coaching.weekly_reviews'):
        return merge_aliases(old if old is not None else [], new, path)
    if path in COLLECTIONS:
        key = COLLECTIONS[path]
        current = index_rows(old if old is not None else [], path, key)
        for ident, row in index_rows(new, path, key).items():
            if path == 'weekly_suggestions.items' and current.get(ident, {}).get('status') in ('done', 'adopted'):
                # Preserve the exact suggestion the user acted on and their decision.
                continue
            current[ident] = merge(current.get(ident), row, path + '[]')
            if path in TASK_LISTS:
                # A sparse update can conflict with previously saved group members.
                validate_task(current[ident], path)
        return list(current.values())
    if path in OBJECTS and not isinstance(new, dict):
        raise ValueError(f'{path} must be an object')
    if isinstance(new, dict):
        result = dict(old) if isinstance(old, dict) else {}
        for field, value in new.items():
            if path in ('task_history.items', 'task_briefs.items'):
                if not stable(field) or not isinstance(value, dict) or value.get('task_id', field) != field:
                    raise ValueError(f'{path} needs objects keyed by stable task ID')
            before = result.get(field)
            result[field] = merge(before, value, f'{path}.{field}' if path else field)
            if path == 'task_briefs.items' and isinstance(before,dict):
                # A sparse source refresh cannot re-date or re-endorse a prior answer by accident.
                from recommendation_checks import DENIED, UNRELIABLE
                advice = ('recommended_answer','recommendation')
                supplied = any(isinstance(value.get(k),str) and value[k].strip() for k in advice)
                changed = any(k in value and before.get(k)!=value[k] for k in
                              ('as_of','checked_at','requests','source_url','sources','deal_id','owner_email',
                               'task_id','latest_reply_at','trigger','request_summary','source_modified_at','facts',
                               'coverage','status','portal_id','scope_changed_at','advice_gap_at',*UNRELIABLE,*DENIED))
                # Identical replays (including older, undated records) are a no-op.
                if value == before:
                    continue
                from task_freshness import stamp
                previous = stamp(before.get('as_of') or before.get('checked_at'))
                current = stamp(value.get('as_of') or value.get('checked_at'))
                if previous and current and current<previous:
                    # An out-of-order replay must not roll back the clock. Otherwise
                    # replaying it twice can confirm an answer we already withheld.
                    result[field] = before
                    continue
                revised = any(k in value and value[k]!=before.get(k) for k in advice)
                if current:
                    # Each pair is an alias. Do not let a previous, higher-priority
                    # spelling win over an explicitly refreshed time or answer.
                    for key in ('as_of','checked_at'):
                        if key not in value:
                            result[field].pop(key,None)
                if supplied and current and not value.get('advice_pending'):
                    for key in advice:
                        if key not in value:
                            result[field].pop(key,None)
                    result[field].pop('advice_pending',None)
                elif before.get('advice_pending') or revised or (changed and any(before.get(k) for k in advice)):
                    result[field]['advice_pending'] = True
        return result
    return deepcopy(new)


def zoned(raw, field):
    try:
        value = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if value.utcoffset() is None:
            raise ValueError
        return value
    except (AttributeError, ValueError, TypeError):
        raise ValueError(f'{field} needs a time zone') from None


def validate_schedule(rows):
    for row in rows:
        for field in ('at', 'end_at'):
            if field == 'at' or field in row:
                zoned(row.get(field), 'snapshot.schedule.' + field)
