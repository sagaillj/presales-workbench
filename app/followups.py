"""Present ready communications as one conversation, retaining the original tasks."""
from copy import deepcopy


def consolidate_followups(first, deals, internal, bundles, date_first=False):
    lanes = {'first-touchpoints': first, 'deal-work': deals, 'internal': internal}
    entries = {i.get('task_id', i.get('id')): (lane, i)
               for lane, items in lanes.items() for i in items}
    covered, groups = set(), []
    for bundle in bundles:
        if not bundle.get('recipient_key') or bundle.get('audience') != 'direct_person':
            continue
        ids = [t['task_id'] for t in bundle.get('topics', [])]
        if len(ids) != len(set(ids)) or bundle['id'] in entries:
            continue
        members = [(key, *entries[key]) for key in ids
                   if key in entries and key not in covered and not entries[key][1].get('waiting')]
        if len(members) < 2:
            continue
        if any(lane == 'internal' for _, lane, _ in members) and any(lane != 'internal' for _, lane, _ in members):
            continue  # Each work area keeps its own actionable drafts.
        target = ('internal' if all(lane == 'internal' for _, lane, _ in members)
                  else 'first-touchpoints' if any(lane == 'first-touchpoints' for _, lane, _ in members)
                  else 'deal-work')
        anchor = min((item for _, _, item in members),
                     key=lambda i: i.get('due_at') or '9999-12-31')
        group = deepcopy(anchor)
        group.pop('meeting', None)
        group.pop('meeting_date', None)
        group.pop('meeting_basis', None)
        labels = {t['task_id']: t['label'] for t in bundle['topics']}
        topics = [dict(deepcopy(item), task_id=key, topic_label=labels[key],
                       category='internal' if lane == 'internal' else 'external')
                  for key, lane, item in members]
        task_ids = [key for key, _, _ in members]
        summary = ' + '.join(labels[key] for key in task_ids)
        group.update(id=bundle['id'], task_id=bundle['id'], key=bundle['id'],
                     title=bundle['title'], label='Review one draft covering ' + summary + '.',
                     action='Review one draft covering ' + summary + '.', short_action=summary,
                     recipient_name=bundle['recipient_name'], topics=topics, task_ids=task_ids,
                     external_view=target, waiting=False, intake=None,
                     why='Handle these ready topics in one conversation with ' + bundle['recipient_name'] + '.',
                     done_when='Address every included topic and retain the reply or your completion report. You can complete one topic separately below.',
                     url=bundle.get('destination_url'), link=bundle.get('destination_url'),
                     date_basis='Earliest included deadline shown. Each topic retains its original dates and source.',
                     due_basis='Earliest included deadline. ' + (anchor.get('due_basis') or ''))
        added = [(i.get('added_at') or i.get('added_by'), i) for _, _, i in members
                 if i.get('added_at') or i.get('added_by')]
        if added:
            _, oldest = min(added, key=lambda x: x[0][:10])
            group.update(added_at=oldest.get('added_at'), added_by=oldest.get('added_by'),
                         added_basis='Oldest included task; original addition dates retained per topic.')
        insertion = min((lanes[target].index(item) for _, lane, item in members if lane == target),
                        default=len(lanes[target]))
        lanes[target].insert(insertion, group)
        covered.update(task_ids)
        groups.append({'id': bundle['id'], 'task_ids': task_ids})
    for lane in lanes:
        lanes[lane] = [i for i in lanes[lane] if i.get('task_id', i.get('id')) not in covered]
        # All members were ready. Waiting work stays separate and retains its deadline.
        if date_first:
            lanes[lane].sort(key=lambda i: i.get('due_at') or '9999-12-31')
        for rank, item in enumerate(lanes[lane], 1):
            item['rank'] = rank
    return lanes['first-touchpoints'], lanes['deal-work'], lanes['internal'], groups
