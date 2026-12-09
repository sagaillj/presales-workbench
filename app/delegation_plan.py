"""Plan native DFY work from saved claims, without exposing their private contents."""

MAX_PARALLEL = 3


def conflict_keys(row):
    approval = row.get('approval') or {}
    card = row.get('return_card') or {}
    target = approval.get('target') or {}
    tasks = approval.get('task_ids') or card.get('task_ids') or []
    deals = approval.get('deal_ids') or [card.get('deal_id')]
    keys = {('task', key) for key in [row['task_id'], *tasks]}
    keys.update(('deal', str(deal)) for deal in deals if deal)
    if target.get('team') and target.get('conversation'):
        keys.add(('dm', (target['team'], target['conversation'])))
    if approval.get('rep_owner_id'):
        keys.add(('owner', str(approval['rep_owner_id'])))
    name = approval.get('recipient')
    if isinstance(name, str) and name.strip():
        keys.add(('recipient', ' '.join(name.casefold().split())))
    return keys


def plan(rows, ready_ids):
    active = set()
    for row in rows.values():
        if row['status'] == 'running':
            active.update(conflict_keys(row))

    waves, wave_keys, serial, deferred = [], [], [], []
    for ident in ready_ids:
        row = rows.get(ident, {})
        # The snapshot may have changed while the existing eligibility command was reading it.
        if row.get('status') != 'queued':
            continue
        keys = conflict_keys(row)
        approval = row.get('approval') or {}
        if keys & active:
            deferred.append(ident)
        elif approval.get('type') != 'slack_outreach' or not any(
                kind in {'dm', 'owner'} for kind, _ in keys):
            serial.append(ident)
        else:
            # Successive work for the same target waits for the preceding wave to settle.
            first = max((i + 1 for i, saved in enumerate(wave_keys) if keys & saved), default=0)
            index = next((i for i in range(first, len(waves)) if len(waves[i]) < MAX_PARALLEL), len(waves))
            if index == len(waves):
                waves.append([])
                wave_keys.append(set())
            waves[index].append(ident)
            wave_keys[index].update(keys)
    return {'waves': waves, 'serial': serial, 'deferred': deferred}
