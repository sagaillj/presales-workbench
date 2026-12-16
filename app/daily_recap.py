"""Read a dated recap tied to the completed daily review."""
from datetime import date, datetime, timezone
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

TERMINAL = {'complete','completed','partial','completed_partial','completed_with_gaps','saved_partial'}
STOPPED = {'failed','blocked','cancelled','expired','interrupted'}
KINDS = {'calls','deal','feedback','calendar','prep','tasks','metrics','dfy','tech_win','email','tabs'}
LABELS = {'calls':'Calls','deal':'Deal notes','feedback':'Product feedback','calendar':'Calendar',
          'prep':'Demo prep','tasks':'Completed tasks','metrics':'Metrics','dfy':'Done for you',
          'tech_win':'Technical wins','email':'Email','tabs':'Browser tabs','slack':'Slack',
          'gmail':'Email','local_refresh':'Workbench refresh','product_feedback':'Product feedback',
          'assignments':'Deal assignments','internal_requirements':'Internal work'}


def read_object(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            return {}
        data = json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data,dict) else {}


def clean_text(value, length):
    return value.strip()[:length] if isinstance(value,str) else ''


def source_links(entry):
    links = []
    raw = entry.get('links')
    for row in raw[:4] if isinstance(raw,list) else []:
        if not isinstance(row,dict):
            continue
        label = clean_text(row.get('label'),72)
        url = clean_text(row.get('url'),900)
        try:
            where = urlsplit(url)
            allowed = any(where.hostname == host or (where.hostname or '').endswith('.'+host)
                          for host in ('hubspot.com','slack.com','google.com','gong.io','hex.tech'))
        except ValueError:
            continue
        if label and where.scheme == 'https' and allowed and not (where.username or where.password):
            links.append({'label':label,'url':url})
    return links


def valid_ids(values, *, calls=False):
    if not isinstance(values, list) or not 0 < len(values) <= 10000:
        return set()
    if not all(isinstance(value, str) and 0 < len(value) <= 250 and value == value.strip()
               and (not calls or re.fullmatch(r'[1-9][0-9]{0,29}', value)) for value in values):
        return set()
    return set(values)


def evidence_ids(folder, reference, kind, review, started, finished):
    """Read only a digest-pinned receipt in this review's private evidence directory."""
    if not isinstance(reference, str) or not re.fullmatch(r'recap-evidence/[0-9a-f]{64}\.json', reference):
        return set()
    path = folder / reference
    try:
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            return set()
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != path.stem:
            return set()
        proof = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return set()
    if (not isinstance(proof, dict) or proof.get('kind') != kind or proof.get('actor') != 'workbench'
            or proof.get('run_id') != review.get('run_id') or proof.get('verified') is not True
            or proof.get('state') != 'verified' or proof.get('status', 'verified') != 'verified'
            or (review.get('owner_email') and proof.get('owner_email') != review['owner_email'])):
        return set()
    at = clock(proof.get('verified_at'))
    if not started or not at or not started <= at <= finished:
        return set()
    repairs = review.get('repair_attempts')
    for repair in repairs if isinstance(repairs, list) else []:
        if not isinstance(repair, dict) or repair.get('owning_run_id', review['run_id']) != review['run_id']:
            continue
        stages = repair.get('stage_outcomes')
        if not isinstance(stages, dict) or kind not in stages:
            continue
        end = clock(repair.get('completed_at'))
        if end and end >= at and not verified_stage(repair, kind):
            return set()
    return valid_ids(proof.get('ids'), calls=kind == 'calls')


def verified_stage(review, kind):
    if any(review.get(key) in STOPPED for key in ('state', 'status') if isinstance(review.get(key), str)):
        return False
    stages = review.get('stage_outcomes', {})
    if not isinstance(stages, dict):
        return False
    if kind not in stages:
        return kind != 'calls'
    stage = stages[kind]
    return (isinstance(stage, dict) and stage.get('verified') is True
            and stage.get('state') in ('complete', 'completed', 'verified', 'partial')
            and stage.get('status', stage['state']) == stage['state'])


def call_card(count):
    from time_savings import completion_estimate
    assumption = completion_estimate({'time_savings_category': 'call_logging'})
    return {'kind': 'calls', 'title': f'Logged {count} {"call" if count == 1 else "calls"}',
            'detail': 'The saved readbacks match these HubSpot call IDs.', 'links': [],
            'count': count, 'label': 'Calls logged',
            'estimated_minutes': count * (assumption['minutes_low'] + assumption['minutes_high']) // 2}


def project_evidence(folder, review, status, started, finished, seen_calls):
    """Separate historical prose from outcomes with matching saved readbacks."""
    cards, historical, additions = [], [], {}
    credited, call_ids = set(), set()
    call_position = 0
    recap = review.get('recap')
    items = recap[:5] if isinstance(recap, list) else []
    logged = valid_ids(review.get('calls_logged'), calls=True)
    stages = review.get('stage_outcomes')
    calls = stages.get('calls') if isinstance(stages, dict) else None
    if not items and logged and isinstance(calls, dict):
        # Some dated writers save the call IDs and proof directly on the stage.
        items = [{'kind': 'calls', 'actor': 'workbench', 'verified': True,
                  'title': 'Call logs', 'detail': 'Saved call IDs', 'receipt': calls.get('receipt')}]
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = item.get('kind')
        title, detail = clean_text(item.get('title'), 100), clean_text(item.get('detail'), 360)
        if (not isinstance(kind, str) or kind not in KINDS or not title or not detail
                or item.get('actor') != 'workbench' or item.get('verified') is not True):
            continue
        ids = set()
        if status in TERMINAL and verified_stage(review, kind):
            ids = evidence_ids(folder, item.get('receipt'), kind, review, started, finished)
        if kind == 'calls':
            # Never repeat a supplied count or a headline that could contradict the IDs.
            supported = ids & logged
            if 'ids' in item:
                supported &= valid_ids(item['ids'], calls=True)
            fresh = supported - seen_calls - call_ids
            if fresh:
                if not call_ids:
                    call_position = len(cards)
                call_ids.update(fresh)
            if supported:
                continue
        elif ids and ids == valid_ids(item.get('ids')):
            keys = {(kind, ident) for ident in ids}
            if not keys.isdisjoint(credited):
                continue
            credited.update(keys)
            card = {'kind': kind, 'title': title, 'detail': detail, 'links': source_links(item)}
            if 'count' in item:
                card.update(count=len(ids), label=clean_text(item.get('label'), 72) or LABELS[kind])
            cards.append(card)
            continue
        historical.append({'title': title, 'detail': detail})
    if call_ids:
        seen_calls.update(call_ids)
        cards.insert(call_position, call_card(len(call_ids)))
    tasks = review.get('tasks_added')
    if (status in TERMINAL and isinstance(tasks, dict) and tasks.get('verified') is True
            and verified_stage(review, 'tasks_added') and isinstance(tasks.get('items'), list)):
        ids = evidence_ids(folder, tasks.get('receipt'), 'tasks_added', review, started, finished)
        for item in tasks['items'][:100]:
            if isinstance(item, dict):
                ident, title = item.get('id'), clean_text(item.get('title'), 130)
                if isinstance(ident, str) and ident in ids and title:
                    additions.setdefault(ident, title)
    return cards, list(additions.values()), historical


def clock(value):
    if not isinstance(value,str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed if parsed.utcoffset() is not None else None
    except ValueError:
        return None


def delegation_card(folder, day, zone, now):
    # Import lazily so the private and manager recap readers can use this
    # module without importing the portable DFY runner.
    import delegation_queue

    progress = read_object(folder / 'progress.json').get('tasks', {})
    titles = []
    for row in delegation_queue.entries(folder)['items'].values():
        finished = clock(row.get('finished_at'))
        if (row.get('status') == 'complete' and row.get('run') and finished
                and finished <= now and finished.astimezone(zone).date() == day
                and all(delegation_queue.has_outcome(progress.get(ident, {}))
                        for ident in delegation_queue.original_tasks(row))):
            titles.append(clean_text(row.get('title'),100) or 'Workbench task')
    count = len(titles)
    if not count:
        return None
    detail = ', '.join(titles[:3])
    if count > 3:
        detail += f', and {count - 3} more'
    return {'kind':'dfy','title':f'Completed {count} Do this for me {"task" if count == 1 else "tasks"}',
            'detail':detail,'links':[],'count':count,'label':'DFY tasks completed'}


@dataclass(frozen=True)
class Attempt:
    folder: Path
    name: str
    started: datetime | None
    finished: datetime
    review: dict
    outcome: str
    portable: bool

    def rank(self):
        # A failure at the same clock outranks a success. Prefer actual
        # readbacks over an otherwise empty terminal marker.
        return (self.finished, self.outcome in STOPPED,
                bool(self.review.get('recap') or self.review.get('calls_logged')), self.name)


def project_attempts(attempts, seen_calls):
    """Keep an earlier result on an unrelated retry, never across a conflicting retry."""
    for attempt in attempts:
        record = attempt.review
        stages = record.get('stage_outcomes', {})
        if (attempt.outcome in STOPPED or record.get('recap') or 'tasks_added' in record
                or 'calls_logged' in record or record.get('repair_attempts') or not isinstance(stages, dict)
                or not set(stages).isdisjoint(KINDS | {'tasks_added'})):
            outcome = attempt.outcome
            for other in attempts:
                if other is attempt or other.finished != attempt.finished:
                    continue
                if other.outcome in STOPPED or not isinstance(other.review.get('stage_outcomes', {}), dict):
                    outcome = 'blocked'
                # Mirrors of the same verified readback are fine. Contradictory
                # outcomes must be reconciled before this run can earn credit.
                for key in ('calls_logged', 'recap', 'tasks_added', 'repair_attempts'):
                    if other.review.get(key) and other.review[key] != record.get(key):
                        outcome = 'blocked'
                for kind in KINDS | {'tasks_added'}:
                    if not verified_stage(other.review, kind) and (
                            isinstance(other.review.get('stage_outcomes'), dict)
                            and kind in other.review['stage_outcomes']):
                        outcome = 'blocked'
            return project_evidence(attempt.folder, record, outcome, attempt.started, attempt.finished, seen_calls)
    return [], [], []


def execution_history(folder, zone_name, *, manager_folder=None, owner=None):
    """Project terminal runs once per owning ID from the portable receipt store."""
    folder = Path(folder)
    processed = folder / 'review-executions' / 'processed'
    if processed.is_symlink() or processed.parent.is_symlink():
        return []
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError):
        zone = timezone.utc
    now = datetime.now(timezone.utc)
    runs = {}
    for path in processed.glob('*.json'):
        if path.is_symlink():
            continue
        receipt = read_object(path)
        review, run = receipt.get('review'), receipt.get('run')
        if (receipt.get('schema_version') != 1 or not isinstance(review,dict) or not isinstance(run,dict)
                or review.get('workflow') != 'daily' or not isinstance(run.get('run_id'),str) or not run['run_id'].strip()
                or not isinstance(run.get('status'),str)
                or review.get('run_id') != run['run_id'] or run.get('status') not in TERMINAL | STOPPED):
            continue
        if hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest() != path.stem:
            continue
        started, finished = clock(run.get('started_at')), clock(run.get('finished_at'))
        if started and finished and started <= finished <= now:
            runs.setdefault(run['run_id'], []).append(
                Attempt(folder, path.name, started, finished, review, run['status'], True))
    if manager_folder is not None and owner:
        collect_dated(manager_folder, runs, owner, now)
    reports = reports_for(runs, zone, now, delegation_folder=folder)
    # Only the matching review can inherit a user action. A later run or a
    # different teammate must never acquire an older sign-in instruction.
    if reports:
        import review_audit
        last = review_audit.health(folder)
        for report in reports:
            if report.get('partial') is True and review_audit.retry_scope(last, report['run_id']):
                report['can_retry_reads'] = True
            if report['run_id'] == last.get('run') and last['actions']:
                steps = [f"{row['remedy']} for {row['source']}." for row in last['actions']]
                report['manual'] = list(dict.fromkeys(steps + report['manual']))
                break
    return reports


def reports_for(runs, zone, now, *, delegation_folder=None):
    ranked = sorted((sorted(attempts, key=Attempt.rank, reverse=True) for attempts in runs.values()),
                    key=lambda attempts: attempts[0].rank(), reverse=True)[:30]
    # The earliest supported occurrence gets credit for a call in this history.
    seen_calls = set()
    projected = [project_attempts(attempts, seen_calls) for attempts in reversed(ranked)]
    reports, delegated_days = [], set()
    for attempts, (cards, additions, historical) in zip(ranked, reversed(projected)):
        current = attempts[0]
        status = current.outcome
        day = current.started.astimezone(zone).date() if current.portable else date.fromisoformat(current.name[:10])
        if delegation_folder is not None and day not in delegated_days and status in TERMINAL:
            cards = with_delegation(cards, delegation_folder, day, zone, now)
            delegated_days.add(day)
        reports.append(report_for(day, current.review, status, current.finished, cards[:5], portable=current.portable,
                                  new_tasks=additions, historical=historical))
    return reports


def latest_execution(folder, zone_name):
    return next((item for item in execution_history(folder,zone_name) if item['cards'] and item['status']!='attention'),None)


def with_delegation(cards, folder, day, zone, now):
    if not any(card['kind'] == 'dfy' for card in cards[:5]):
        delegated = delegation_card(folder,day,zone,now)
        if delegated:
            return [*cards[:4],delegated]
    return cards[:5]


def matching_packet(path, review):
    packet=read_object(path.with_suffix('.recap.json'))
    return packet if packet.get('run_id')==review['run_id'] and packet.get('date')==path.stem else {}


def report_for(day, review, status, finished, cards, *, portable=False, new_tasks=(), historical=()):
    complete=status in {'complete','completed'}
    phases=review.get('stage_outcomes')
    logs=[]
    for key, stage in (phases.items() if isinstance(phases,dict) else ()):
        if not isinstance(stage,dict):
            continue
        state=clean_text(stage.get('state'),48) or 'unverified'
        logs.append({'label':LABELS.get(key,clean_text(key,80).replace('_',' ').capitalize()),'state':state,
                     'detail':clean_text(stage.get('reason') or stage.get('blocker') or stage.get('recovery_category'),380),
                     'verified':stage.get('verified') is True})
    repairs=review.get('repair_attempts')
    for attempt in (repairs[-4:] if isinstance(repairs,list) else []):
        if isinstance(attempt,dict) and clock(attempt.get('completed_at')):
            outcomes=attempt.get('stage_outcomes')
            for key, outcome in (outcomes.items() if isinstance(outcomes,dict) else ()):
                if isinstance(outcome,dict):
                    logs.append({'label':'Repair · '+LABELS.get(key,clean_text(key,80).replace('_',' ').capitalize()),
                                 'state':clean_text(outcome.get('state'),48) or 'unverified',
                                 'detail':clean_text(outcome.get('reason') or outcome.get('blocker'),380),
                                 'verified':outcome.get('verified') is True})
    todo=review.get('pending_work')
    manual=[]
    for item in (todo if isinstance(todo,list) else []):
        if isinstance(item,dict) and item.get('requires_user') is True:
            note=clean_text(item.get('action') or item.get('reason'),260)
            if note:manual.append(note)
    scope_limits = set()
    for key, stage in (phases.items() if isinstance(phases,dict) else ()):
        if isinstance(stage,dict) and (stage.get('error_code') == 'channel_not_found'
                or stage.get('recovery_category') == 'source_visibility_limit'):
            scope_limits.add(LABELS.get(key,clean_text(key,80).replace('_',' ').capitalize()))
    required_work_pending = any(
        isinstance(stage,dict) and stage.get('required_work_unfinished') is True
        and stage.get('evidence') and stage.get('state') in STOPPED | {'partial','incomplete','needs_attention'}
        and LABELS.get(key,clean_text(key,80).replace('_',' ').capitalize()) not in scope_limits
        for key, stage in (phases.items() if isinstance(phases,dict) else ()))
    attention=[row for row in logs if not row['label'].startswith('Repair · ') and row['label'] not in scope_limits
               and row['state'] in STOPPED | {'partial','incomplete','needs_attention'}]
    if not complete and not attention and (status in STOPPED or not scope_limits):
        attention=[{'label':'Daily review','state':status,'detail':clean_text(review.get('error') or review.get('completion_note'),380) or 'Check the saved terminal review for the last completed step.','verified':False}]
    run_id=clean_text(review.get('run_id'),150)
    state='attention' if status in STOPPED else 'partial' if not complete or attention else 'complete'
    limits=[f"{row['label']} · {row['detail']}" for row in logs
            if row['label'] in scope_limits and row['detail']]
    residuals=review.get('retained_residuals')
    for row in (residuals if isinstance(residuals,list) else []):
        if not isinstance(row,dict) or row.get('kind') not in {'independent_historical_window','documented_coverage_limitation'}:
            continue
        note=clean_text(row.get('reason'),380)
        if note and note not in limits:limits.append(note)
    saved_limits=review.get('coverage_limits')
    for raw in (saved_limits if isinstance(saved_limits,list) else []):
        note=clean_text(raw,380)
        if note and note not in limits:limits.append(note)
    if not limits and review.get('coverage_state')=='partial':
        coverage=review.get('source_coverage')
        for source, entry in (coverage.items() if isinstance(coverage,dict) else ()):
            if isinstance(entry,dict) and entry.get('state') in {'partial','blocked','failed','incomplete'}:
                label=LABELS.get(source,clean_text(source,80).replace('_',' ').capitalize())
                reason=clean_text(entry.get('reason'),360)
                if reason:limits.append(f'{label} · {reason}')
    estimates=[card['estimated_minutes'] for card in cards if 'estimated_minutes' in card]
    return {'run_id':run_id,'date':day.isoformat(),'finished_at':finished.isoformat(),'status':state,
            'partial':state!='complete' or review.get('coverage_state')=='partial' or bool(limits),'cards':cards,
            'estimated_minutes':sum(estimates) if estimates else None,'estimated_cards':len(estimates),
            'attention':attention[:8],'manual':manual[:8],'coverage_limits':limits[:16],
            'tasks_added':len(new_tasks) if new_tasks else None,'new_task_titles':new_tasks[:12],
            'historical':historical,'logs':logs[:24],'required_work_pending':required_work_pending}


def collect_dated(folder, runs, owner, now):
    folder = Path(folder)
    if folder.is_symlink():
        return
    dates = {path.name[:10] for pattern in ('????-??-??.json', '????-??-??.run.json') for path in folder.glob(pattern)}
    for value in sorted(dates, reverse=True)[:30]:
        path = folder / (value + '.json')
        try:
            day = date.fromisoformat(value)
        except ValueError:
            continue
        for candidate in (path, path.with_suffix('.run.json')):
            review = read_object(candidate)
            status = review.get('status') or review.get('state')
            ident = review.get('run_id')
            finished = clock(review.get('finished_at') or review.get('completed_at'))
            if (not isinstance(status, str) or status not in TERMINAL | STOPPED or not isinstance(ident, str)
                    or not ident.strip() or not finished or finished > now or (owner and review.get('owner_email') != owner)):
                continue
            if candidate == path:
                supplement = matching_packet(path, review)
                for key in ('recap', 'tasks_added'):
                    if not review.get(key) and supplement.get(key):
                        review[key] = supplement[key]
            started = clock(review.get('started_at'))
            runs.setdefault(ident, []).append(Attempt(folder, candidate.name, started, finished, review, status, False))


def dated_history(folder, *, owner=None, delegation_folder=None, zone=timezone.utc):
    runs = {}
    now = datetime.now(timezone.utc)
    collect_dated(folder, runs, owner, now)
    return reports_for(runs, zone, now, delegation_folder=delegation_folder)


def latest(folder, **scope):
    return next((item for item in dated_history(folder,**scope) if item['cards']),None)
