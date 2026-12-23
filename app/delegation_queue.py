"""Private handoff queue shared by the hourly check and evening review."""
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from usage_reporting import edit_lock, read, save
from delegation_slack import verified as slack_verified
from workbench_intros import booking_verified


FILE = 'do-for-me-batch.json'
ACTIVE = {'queued', 'running', 'blocked'}
RULE = 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;BYHOUR=9,11,13,15,17;BYMINUTE=30'


def matches_rule(value):
    try:
        actual = dict(pair.split('=', 1) for pair in value.removeprefix('RRULE:').split(';'))
        if actual.pop('BYSECOND', '0') != '0':
            return False
        return actual == dict(pair.split('=', 1) for pair in RULE.split(';'))
    except (ValueError, AttributeError):
        return False
OUTCOME_REVIEW_AFTER = timedelta(hours=2)


def clock():
    return datetime.now(timezone.utc).isoformat()


def entries(folder):
    return read(Path(folder) / FILE, {'version': 1, 'items': {}})


def completed(folder, ident):
    return read(Path(folder) / 'progress.json', {}).get('tasks', {}).get(ident, {}).get('done') is True


def original_tasks(row):
    approval = row.get('approval') or {}
    return approval.get('task_ids') or (row.get('return_card') or {}).get('task_ids') or [row['task_id']]


def has_outcome(progress):
    return progress.get('done') is True and (progress.get('provenance', '').startswith('verified_') or
                                             bool((progress.get('handoff_result') or {}).get('summary')))


def recorded_outcome(folder, row):
    progress = read(Path(folder) / 'progress.json', {}).get('tasks', {})
    return all(has_outcome(progress.get(ident, {})) for ident in original_tasks(row))


def require_action_readback(folder, ident):
    for key, row in entries(folder)['items'].items():
        approval = row.get('approval')
        if not approval or (key != ident and ident not in original_tasks(row)):
            continue
        if row['status'] == 'cancelled':
            continue
        if approval['type'] == 'calendar_invite':
            if not booking_verified(folder, key, approval):
                raise ValueError('Verify the exact calendar invitation and any approved Slack draft before completing the task.')
        elif approval['type'] != 'slack_outreach' or not slack_verified(folder, key, approval):
            raise ValueError('Verify the exact Slack send before marking this delegated draft complete.')


def public(folder, progress, now=None, *, ledger=None):
    now = now or datetime.now(timezone.utc)
    tasks = progress.get('tasks', {})
    items = []
    for row in (ledger if ledger is not None else entries(folder))['items'].values():
        state = row['status']
        if state not in ACTIVE or (state != 'running' and all(
                tasks.get(ident, {}).get('done') for ident in original_tasks(row))):
            continue
        item = {k: v for k, v in row.items() if k not in {'prompt', 'history', 'return_card', 'approval', 'context', 'build_guard'}}
        if state == 'running' and not all(has_outcome(tasks.get(ident, {})) for ident in original_tasks(row)):
            try:
                started = datetime.fromisoformat(row.get('started_at') or row['queued_at'])
                overdue = now - started >= OUTCOME_REVIEW_AFTER
            except (KeyError, ValueError, TypeError):
                overdue = True
            if overdue:
                item['return_pending'] = True
                item['reason'] = 'The previous run still holds this task. No completion was verified. Check the outcome before retrying.'
        items.append(item)
    return {'items': sorted(items, key=lambda row: row['queued_at'])}


def return_card(task, lane):
    fields = ('title', 'label', 'why', 'short_action', 'done_when', 'due_at',
              'due', 'deal_id', 'deal_key', 'key', 'link', 'url', 'task_ids',
              'added_at', 'created_at')
    return {**{key: task[key] for key in fields if key in task}, 'lane': lane}


def returned_tasks(folder, progress, batch=None):
    """Keep an actionable local card when a review rebuild drops its source row."""
    batch = batch if batch is not None else public(folder, progress)
    returned = [row for row in batch['items'] if row['status'] == 'blocked' or row.get('return_pending')]
    if not returned:
        return []
    source = entries(folder)['items']
    refs = read(Path(folder) / 'task-references.json', {}).get('items', {})
    cards = []
    for row in returned:
        ident = row['task_id']
        saved = progress.get('tasks', {}).get(ident, {})
        if saved.get('done') or saved.get('archived') or saved.get('deleted_at'):
            continue
        ref = refs.get(ident, {})
        snapshot = source[ident].get('return_card') or ref.get('snapshot', {})
        internal = snapshot.get('lane') == 'internal' or ref.get('code', '').startswith('IW')
        # For a lost group, return its remaining original IDs individually.
        originals = original_tasks(row)
        for target in originals:
            done = progress.get('tasks', {}).get(target, {})
            if done.get('done') or done.get('archived') or done.get('deleted_at'):
                continue
            card = snapshot if target == ident else refs.get(target, {}).get('snapshot', {})
            cards.append({**card, 'id': target, 'task_id': target,
                          'lane': 'internal' if internal else 'external',
                          'title': card.get('title') or row['title'],
                          'label': card.get('label') or row['title'],
                          'short_action': card.get('short_action') or 'Review the saved request and the reason it returned.',
                          'waiting': False, 'delegation_issue': row, 'returned_snapshot': True})
    return cards


def schedule(folder, now=None, automation_root=None, receipt=None):
    if receipt is None:
        receipt = read(Path(folder) / 'delegation-schedule.json', {})
    ident = receipt.get('native_id', '')
    if not isinstance(ident, str) or not ident or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in ident):
        return {}
    try:
        # Python 3.10 lacks the standard TOML parser. Keep the rest of Workbench
        # available and leave the next native slot unknown without verification.
        import tomllib
        root = automation_root or Path.home() / '.codex/automations'
        job = tomllib.loads((root / ident / 'automation.toml').read_text())
        if job.get('status') != 'ACTIVE' or not matches_rule(job.get('rrule')):
            return {}
        if Path(folder).resolve().parents[1] not in {Path(path).resolve() for path in job.get('cwds', [])}:
            return {}
        zone = ZoneInfo(receipt['timezone'])
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        return {}
    local = (now or datetime.now(timezone.utc)).astimezone(zone)
    for delta in range(8):
        day = local.date() + timedelta(days=delta)
        if day.weekday() < 5:
            for hour in (9, 11, 13, 15, 17):
                candidate = datetime.combine(day, time(hour, 30), zone)
                if candidate > local:
                    return {'next_at': candidate.isoformat(), 'timezone': zone.key}


def action_label(row):
    """Show the approved kind of action without exposing the message or recipient."""
    approval = row.get('approval') or {}
    if approval.get('type') == 'slack_outreach':
        return 'Send Slack draft'
    if approval.get('type') == 'calendar_invite':
        return 'Send Slack and book' if approval.get('slack') else 'Book meeting'
    if row.get('build_guard'):
        return 'Build demo'
    return None


def dashboard(folder, progress, *, ledger=None):
    ledger=entries(folder) if ledger is None else ledger
    batch=public(folder,progress,ledger=ledger)
    current={row['task_id']:row for row in batch['items']}
    earliest=datetime.now(timezone.utc)-timedelta(days=1)
    activity=[]
    for row in ledger['items'].values():
        ident=row['task_id']
        visible=current.get(ident,row)
        state='blocked' if visible.get('return_pending') else row['status']
        if state not in {'queued','running','complete','blocked'}:
            continue
        at=row.get('finished_at') or row.get('started_at') or row.get('queued_at')
        try:
            if state in {'complete','blocked'} and not visible.get('return_pending') and datetime.fromisoformat(at)<earliest:
                continue
        except (TypeError,ValueError):
            continue
        activity.append({'task_id':ident,'title':row['title'],'at':at,'status':state,
                         'action_label':action_label(row),'review_required':bool(visible.get('return_pending')),
                         'reason':visible.get('reason') if state=='blocked' else None})
    activity.sort(key=lambda row:(row['review_required'],row['status'] in {'queued','running'},row['at']),reverse=True)
    return {**batch,'activity':activity[:30],'schedule':schedule(folder)}



def complete_claim(folder, body):
    ident, run = body.get('task_id'), body.get('run')
    row = entries(folder)['items'].get(ident, {})
    if row.get('status') != 'running' or row.get('run') != run:
        raise ValueError('Claim the exact task before recording completion.')
    require_action_readback(folder, ident)
    result = body.get('result')
    if not isinstance(result, dict):
        raise ValueError('A verified result is required.')
    summary, url = result.get('summary'), result.get('url')
    if not isinstance(summary, str) or not 0 < len(summary.strip()) <= 1600:
        raise ValueError('Summarize the verified completion.')
    if url and (not isinstance(url, str) or not url.startswith('https://') or len(url) > 1500):
        raise ValueError('Use a secure proof link.')
    return row, {'summary': summary.strip(), **({'url': url} if url else {})}


def enqueue(folder, packet, *, dispatch_now=False):
    ident = packet['task_id']
    with edit_lock(folder, '.do-for-me-edit.lock'):
        if completed(folder, ident):
            raise ValueError('This task is already complete.')
        data = entries(folder)
        row = data['items'].get(ident)
        if row and row['status'] in {'queued', 'running'}:
            return row['status']
        guard = packet.get('build_guard')
        if guard and guard['attempt'] != (row or {}).get('queued_at', ''):
            raise ValueError('A previous build was returned. Refresh the demo before retrying.')
        history = list(row.get('history', [])) if row else []
        if row:
            history.append({key: row[key] for key in ('status', 'run', 'queued_at', 'finished_at', 'reason')
                            if key in row})
        data['items'][ident] = {'task_id': ident, 'title': packet['title'], 'prompt': packet['prompt'],
                                'status': 'queued', 'queued_at': clock(), 'history': history[-12:],
                                **{key: packet[key] for key in ('context', 'approval', 'return_card', 'build_guard') if key in packet}}
        if dispatch_now:
            data['items'][ident]['dispatch_now']=True
        save(Path(folder) / FILE, data)
        return 'queued'


def reserve(folder, ids, run, now=None):
    """Reserve only disjoint, fresh work. The executor must still claim each exact task."""
    import delegation_slack
    import task_freshness
    now=now or datetime.now(timezone.utc)
    with edit_lock(folder,'.do-for-me-edit.lock',wait=True):
        data=entries(folder)
        rows=data['items']
        progress=read(Path(folder)/'progress.json',{}).get('tasks',{})
        reviews=read(Path(folder)/task_freshness.FILE,{}).get('items',{})
        intents=read(Path(folder)/delegation_slack.FILE,{})
        occupied=set()
        for key,row in rows.items():
            if row['status'] in ('running','blocked') or row.get('reserved_run') or key in intents:
                occupied.update([key,*original_tasks(row)])
        ready={}
        for ident in dict.fromkeys(ids):
            row=rows.get(ident)
            if not row or row.get('status')!='queued':
                continue
            keys={ident,*original_tasks(row)}
            stamp=task_freshness.stamp
            queued=stamp(row.get('queued_at'))
            card=row.get('return_card') or {}
            created=stamp(card.get('created_at')) or stamp(card.get('added_at'))
            reason=None
            if row.get('reserved_run'):
                since = stamp(row.get('reserved_at'))
                if since and timedelta(0) <= now - since < timedelta(minutes=25):
                    continue  # Leave another live launch intact.
                reason='Reconcile the previous launch before retrying.'
            elif keys & occupied:
                reason='Check the earlier claim or linked action before retrying.'
            elif not queued or queued>now or not row.get('prompt'):
                reason='This queue entry needs review.'
            elif any(any(progress.get(k,{}).get(f) for f in ('done','archived','deleted','deleted_at')) for k in keys):
                reason='Task progress changed. Check the current work before retrying.'
            else:
                for key in keys:
                    review=reviews.get(key,{})
                    baseline=(created if len(keys)==1 else None) or queued
                    checked=stamp(review.get('checked_at'))
                    if (review.get('decision') in ('obsolete','source_unavailable') or baseline>now
                            or now-max(baseline,checked if checked and checked<=now and review.get('decision')=='current'
                                       else baseline)>=task_freshness.MAX_AGE):
                        reason='Verify the latest request before retrying this task.'
                        break
            if reason:
                row.update(status='blocked',reason=reason,finished_at=now.isoformat())
                continue
            row.update(reserved_run=run,reserved_at=now.isoformat())
            ready[ident]=row['queued_at']
            occupied.update(keys)
            if len(ready)==8:
                break
        save(Path(folder)/FILE,data)
        return ready


def transition(folder, ident, action, *, run=None, reason=None):
    with edit_lock(folder, '.do-for-me-edit.lock'):
        data = entries(folder)
        row = data['items'].get(ident)
        if not row:
            raise ValueError('This task is no longer in the batch.')
        if action == 'claim' and row['status'] == 'queued' and run and row.get('reserved_run',run)==run and not any(
                completed(folder, key) for key in original_tasks(row)):
            if row.get('build_guard'):
                from demo_preparation import verify_claim
                try:
                    verify_claim(folder, ident, row['build_guard'])
                except (LookupError, ValueError, OSError, TypeError) as error:
                    reason = 'The demo, account or agenda changed or is unavailable. Review the latest version before building.'
                    row.update(status='blocked', reason=reason, finished_at=clock())
                    row.pop('reserved_run', None)
                    row.pop('reserved_at', None)
                    save(Path(folder) / FILE, data)
                    raise ValueError(reason) from error
            row.update(status='running', run=run, started_at=clock())
        elif action == 'reconcile' and row['status'] == 'queued' and run and recorded_outcome(folder, row):
            progress = read(Path(folder) / 'progress.json', {}).get('tasks', {})
            if not all(run in progress[key].get('handoff_result', {}).get('summary', '') for key in original_tasks(row)):
                raise ValueError('The existing outcome is not linked to this run.')
            require_action_readback(folder, ident)
            row.update(status='complete', run=run, finished_at=clock(), reconciled_without_claim=True)
        elif action == 'cancel' and row['status'] in {'queued', 'blocked'}:
            row.update(status='cancelled', finished_at=clock())
        elif (action == 'block_unclaimed' and row['status']=='queued' and run==row.get('queued_at')
                and isinstance(reason,str) and 0<len(reason.strip())<=1000):
            row.update(status='blocked',reason=reason.strip(),finished_at=clock())
        elif row['status'] == 'running' and run and row.get('run') == run:
            if action == 'finish' and recorded_outcome(folder, row):
                require_action_readback(folder, ident)
                row.update(status='complete', finished_at=clock())
            elif action == 'block' and isinstance(reason, str) and 0 < len(reason.strip()) <= 1000:
                row.update(status='blocked', reason=reason.strip(), finished_at=clock())
            else:
                raise ValueError('Record verified Workbench completion or a specific blocker before closing the claim.')
        else:
            raise ValueError('This task has changed or is already claimed. Check its status before retrying.')
        row.pop('reserved_run', None)
        row.pop('reserved_at', None)
        if action in {'finish', 'cancel', 'reconcile'}:
            row.pop('prompt', None)
            row.pop('build_guard', None)
        save(Path(folder) / FILE, data)
        return row if action == 'claim' else {k: v for k, v in row.items() if k != 'prompt'}


def hide_active(plan, batch, returned=()):
    active = {ident for row in batch['items'] if row['status'] in {'queued', 'running'} and not row.get('return_pending')
              for ident in [row['task_id'], *original_tasks(row)]}
    blocked = {ident: row for row in batch['items'] if row['status'] == 'blocked' or row.get('return_pending')
               for ident in [row['task_id'], *original_tasks(row)]}
    visible_ids = set()
    for lane in ('priorities', 'internal'):
        visible = []
        for row in plan.get(lane, []):
            ident = row.get('task_id') or row.get('id')
            if ident not in active:
                ids = row.get('task_ids') or [ident]
                previous = blocked.get(ident) or next((blocked[key] for key in ids if key in blocked), None)
                visible.append({**row, 'delegation_issue': previous, 'waiting': False} if previous else row)
                visible_ids.update(ids)
                visible_ids.add(ident)
        plan[lane] = visible
    for row in returned:
        if row['id'] not in visible_ids and row['id'] not in active:
            lane = 'internal' if row['lane'] == 'internal' else 'priorities'
            plan.setdefault(lane, []).append(row)
            visible_ids.add(row['id'])
