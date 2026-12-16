"""Ingest actual saved review attempts without source text or status-poll retries.

Only this adapter's recovery registry is written. Existing review/source files,
user progress, source cursors and settings remain owned by their normal flows.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from review_recovery import (CATEGORIES, STAGES, diagnose, incident_fingerprint,
    load_registry, prepare_report_intent, record_attempt, save_registry)

FAILURE = frozenset(('failed', 'error', 'stalled'))
PARTIAL = frozenset(('partial', 'incomplete', 'blocked', 'not_completed',
    'saved_partial', 'completed_partial', 'completed_with_gaps', 'stale'))
SUCCESS = frozenset(('complete', 'completed', 'success', 'succeeded',
    'verified_complete', 'verified_bounded', 'recovered'))
TERMINAL = FAILURE | PARTIAL | SUCCESS
ALIASES = {'wispr': 'calls', 'call_audit': 'calls', 'call_logging': 'calls',
    'hex': 'scorecard', 'intake': 'assignments', 'assignment_intake': 'assignments',
    'deal_note_quality': 'hubspot', 'product_feedback': 'feedback',
    'meeting_preparation': 'prep', 'demo_prep': 'prep', 'internal': 'internal_work'}
REGISTRY_FILENAME = 'review-recovery.json'


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _clock(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result if result.utcoffset() is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def _identity(value):
    return isinstance(value, str) and 0 < len(value) <= 512 and not any(ord(x) < 32 for x in value)


def _safe_version(value):
    try:
        incident_fingerprint(value, 'closeout', 'unknown_failure')
        return value
    except (ValueError, TypeError):
        return 'unknown'


def _state(row):
    value = row.get('state', row.get('status')) if isinstance(row, dict) else None
    return value if isinstance(value, str) else None


def _is_poll(row):
    return (row.get('is_poll') is True or row.get('poll') is True
        or isinstance(row.get('kind'), str) and row['kind'] in {'poll', 'observation', 'status_poll'}
        or isinstance(row.get('execution_mode'), str) and row['execution_mode'] in {'poll', 'observation', 'status_poll'})


def _outcomes(receipt):
    """A narrow completed subphase cannot erase a broader partial source stage."""
    grouped = {}
    for container in ('source_coverage', 'stage_outcomes'):
        values = receipt.get(container, {})
        if not isinstance(values, dict):
            continue
        for name, row in values.items():
            stage = ALIASES.get(name, name)
            if stage not in STAGES or not isinstance(row, dict) or _state(row) not in TERMINAL:
                continue
            priority = 3 if _state(row) in FAILURE else 2 if _state(row) in PARTIAL else 1
            explicit = isinstance(row.get('recovery_category'), str) and row['recovery_category'] in CATEGORIES
            previous = grouped.get(stage)
            rank = (priority, int(explicit), int(container == 'stage_outcomes'))
            if previous is None or rank > previous[0]:
                grouped[stage] = (rank, deepcopy(row))
    return {key: value[1] for key, value in sorted(grouped.items())}


def _category(outcome):
    if outcome.get('error_code') == 'channel_not_found':
        return 'source_visibility_limit'
    explicit = outcome.get('recovery_category')
    if isinstance(explicit, str) and explicit in CATEGORIES:
        return explicit
    if _state(outcome)=='stalled':
        return 'ui_stall'
    return 'unknown_failure' if _state(outcome) in FAILURE else 'source_visibility_limit'


def _manifest(candidate):
    # Private reasons, source links and body-bearing receipt fields deliberately
    # do not participate. Changing presentation text is not another attempt.
    return _digest({'started_at': candidate['started_at'], 'completed_at': candidate['completed_at'],
        'terminal_state': candidate['terminal_state'], 'version': candidate['version'],
        'outcomes': {stage: {'state': _state(row), 'category': _category(row),
            'verified': row.get('verified') is True, 'verified_at': row.get('verified_at')}
            for stage, row in candidate['outcomes'].items()}})


def _candidates(review, run, version, ignored):
    candidates = []
    now = datetime.now(timezone.utc)

    def add(receipt, owner_id, actual_id, kind, terminal_state):
        if not isinstance(receipt, dict) or _is_poll(receipt):
            ignored['poll_or_nonterminal'] += 1
            return
        start = receipt.get('started_at')
        end = receipt.get('completed_at', receipt.get('finished_at'))
        a, b = _clock(start), _clock(end)
        if not a or not b or not a <= b <= now:
            ignored['missing_or_invalid_actual_clocks'] += 1
            return
        if not _identity(owner_id) or not _identity(actual_id):
            ignored['missing_actual_identity'] += 1
            return
        outcomes = _outcomes(receipt)
        if not outcomes:
            ignored['missing_structured_terminal_outcomes'] += 1
            return
        candidate = {'id': _digest([owner_id, kind, actual_id]), 'run_id': _digest(owner_id),
            'started_at': start, 'completed_at': end, 'version': version,
            'terminal_state': terminal_state, 'outcomes': outcomes}
        candidate['manifest'] = _manifest(candidate)
        candidates.append(candidate)

    owner = review.get('run_id')
    run_id = run.get('run_id', run.get('id'))
    origin_state = _state(run) if run else _state(review)
    if run and owner != run_id:
        ignored['origin_run_mismatch'] += 1
    elif origin_state in TERMINAL and not _is_poll(run or review):
        origin = {**review, 'started_at': run.get('started_at', review.get('started_at')),
            'completed_at': run.get('completed_at', run.get('finished_at',
                review.get('completed_at', review.get('finished_at'))))}
        add(origin, owner, owner, 'origin', origin_state)
    else:
        ignored['poll_or_nonterminal'] += 1
    repairs = review.get('repair_attempts', [])
    if not isinstance(repairs, list):
        ignored['missing_structured_terminal_outcomes'] += 1
    if isinstance(repairs, list):
        for repair in repairs:
            if not isinstance(repair, dict):
                ignored['missing_structured_terminal_outcomes'] += 1
                continue
            repair_state = _state(repair)
            if ((repair.get('state', repair.get('status')) is not None
                    and repair_state not in TERMINAL) or _is_poll(repair)):
                ignored['poll_or_nonterminal'] += 1
                continue
            owning = repair.get('owning_run_id', owner)
            if owning != owner:
                ignored['origin_run_mismatch'] += 1
                continue
            # Explicit completed clocks + terminal stage outcomes establish a
            # saved repair even where the older receipt has no parent status.
            add(repair, owning, repair.get('attempt_id'), 'repair', repair_state or 'completed')
    return sorted(candidates, key=lambda value: (_clock(value['completed_at']), value['id']))


def _verified_digest(folder, row, candidate):
    start, end = _clock(candidate['started_at']), _clock(candidate['completed_at'])
    stamp = _clock(row.get('verified_at'))
    if row.get('verified') is not True or not stamp or not start <= stamp <= end:
        return None
    evidence = row.get('evidence')
    if isinstance(evidence, (str, dict)):
        evidence = [evidence]
    paths = evidence if isinstance(evidence, list) else []
    roots = [folder.resolve(), (folder.parent / 'reports').resolve()]
    if folder.name == 'deal-workbench' and folder.parent.name == 'data':
        roots.append((folder.parent.parent / 'reports').resolve())
    hashes = []
    for item in paths:
        value = item if isinstance(item, str) else item.get('path') if isinstance(item, dict) else None
        if not isinstance(value, str) or not value:
            continue
        path = Path(value)
        path = path if path.is_absolute() else folder / path
        try:
            if path.is_symlink():
                continue
            resolved = path.resolve()
            if not any(resolved.is_relative_to(root) for root in roots):
                continue
            if not resolved.is_file() or resolved.stat().st_size > 50 * 1024 * 1024:
                continue
            actual = hashlib.sha256(resolved.read_bytes()).hexdigest()
            expected = item.get('sha256') if isinstance(item, dict) else None
            if expected is not None and expected != actual:
                continue
            hashes.append(actual)
        except (OSError, ValueError):
            continue
    if hashes:
        return _digest(sorted(hashes))
    receipt = row.get('readback_receipt')
    if isinstance(receipt, dict) and receipt.get('verified') is True:
        clock = _clock(receipt.get('verified_at'))
        digest = receipt.get('sha256')
        if clock and start <= clock <= end and isinstance(digest, str) and re.fullmatch('[a-f0-9]{64}', digest):
            return digest
    return None


def _progress(candidate, registry, failed_stage):
    saved = registry['progress_by_run'].get(candidate['run_id'], {})
    progress = {}
    for stage, row in candidate['outcomes'].items():
        if saved.get(stage, {}).get('state') == 'complete':
            if stage != failed_stage:
                progress[stage] = deepcopy(saved[stage])
            continue
        state = _state(row)
        if state in SUCCESS and row.get('verified') is True and stage != failed_stage:
            progress[stage] = {'state': 'complete'}
        elif state in FAILURE | PARTIAL:
            progress[stage] = {'state': 'failed' if state in FAILURE else 'partial'}
    return progress


def _apply(registry, candidates, folder):
    state = deepcopy(registry)
    stats = {'ingested_saved_attempts': 0, 'recorded_stage_attempts': 0,
             'changed_saved_attempts': 0, 'unproved_recoveries_ignored': 0}
    for candidate in candidates:
        seen = state['ingested_attempts'].get(candidate['id'])
        if seen:
            stats['changed_saved_attempts'] += seen != candidate['manifest']
            continue
        for stage, row in candidate['outcomes'].items():
            category = _category(row)
            fingerprint = incident_fingerprint(candidate['version'], stage, category)
            status = _state(row)
            proof = None
            if status in SUCCESS:
                existing = state['incidents'].get(fingerprint)
                if not existing or existing['state'] != 'open':
                    continue  # Success never invents a historical failed attempt.
                proof = _verified_digest(folder, row, candidate)
                if not proof:
                    stats['unproved_recoveries_ignored'] += 1
                    continue
            receipt = {'attempt_id': _digest([candidate['id'], stage]),
                'run_id': candidate['run_id'], 'version': candidate['version'],
                'stage': stage, 'category': category, 'started_at': candidate['started_at'],
                'completed_at': candidate['completed_at'],
                'outcome': 'recovered' if status in SUCCESS else 'failed' if status in FAILURE else 'partial',
                'progress': _progress(candidate, state, stage if status not in SUCCESS else None)}
            if proof:
                receipt.update(verified=True, verification_digest=proof)
            existing_ids = {x['attempt_id'] for x in state['attempts']}
            if receipt['attempt_id'] in existing_ids:
                continue
            incident = state['incidents'].get(fingerprint)
            if incident and _clock(candidate['completed_at']) < _clock(incident['last_seen_at']):
                # Older history arriving after a current saved attempt must not
                # roll back state or invent a current retry count.
                continue
            state = record_attempt(state, receipt)
            stats['recorded_stage_attempts'] += 1
        state['ingested_attempts'][candidate['id']] = candidate['manifest']
        stats['ingested_saved_attempts'] += 1
    return state, stats


def _public_status(registry, stats, ignored, state='ready'):
    intent = prepare_report_intent(registry)
    incidents = []
    for fp, row in sorted(registry['incidents'].items()):
        count = row['consecutive_failures']
        incidents.append({'fingerprint': fp, 'version': row['version'], 'stage': row['stage'],
            'category': row['category'], 'classification': row['classification'],
            'state': row['state'], 'count': count,
            'severity': 'resolved' if row['state'] == 'resolved' else 'escalated' if count >= 2 else 'diagnostic',
            'read_plan': diagnose(registry, fp)})
    return {'state': state, 'registry_revision': registry['revision'], **stats,
        'ignored_receipts': ignored, 'incidents': incidents,
        'queued_reports': sum(row['state'] == 'queued' for row in registry['outbox'].values()),
        'delivery_blocked': intent['delivery_blocked'], 'external_write_performed': False,
        'source_coverage_complete': False, 'review_complete': False}


def _sync_operations(folder, candidates, registry):
    # Only the exact sealed source attempt may enter the secondary event log.
    # Changed historical statuses are rejected by recovery before logging too.
    import operations
    try:
        operations.sync_candidates(folder, [row for row in candidates
            if registry['ingested_attempts'].get(row['id']) == row['manifest']])
    except (OSError, ValueError, __import__('sqlite3').Error):
        operations.record_warning(folder)


def _complete_timing_evidence(review, run, candidate):
    """A narrower success cannot erase an outstanding or contradictory stage."""
    if any(row.get('remaining_gaps') or row.get('gaps') or row.get('source_coverage_complete') is False
           or any(k in row and row[k] not in SUCCESS for k in ('state', 'status'))
           for row in (review, run)):
        return False
    for field in ('stage_outcomes', 'source_coverage'):
        stages = review.get(field, {})
        if not isinstance(stages, dict):
            return False
        for row in stages.values():
            if not isinstance(row, dict):
                return False
            if _state(row) in ('disabled','out_of_scope','not_requested','not_applicable'):
                continue
            if (_state(row) not in SUCCESS or row.get('verified') is not True
                    or row.get('status',_state(row)) not in SUCCESS):
                return False
    return bool(candidate['outcomes'])


def verified_daily_runs(folder, observed, *, include_evidence=False):
    """Read sealed daily receipts even when no Codex usage window bound."""
    folder = Path(folder)
    processed = folder/'review-executions'/'processed'
    if not processed.is_dir() or processed.is_symlink() or processed.parent.is_symlink():
        return {}
    registry = load_registry(folder/REGISTRY_FILENAME)
    sealed = registry['ingested_attempts']
    runs = {}
    ignored = dict.fromkeys(('poll_or_nonterminal','missing_or_invalid_actual_clocks',
        'missing_actual_identity','missing_structured_terminal_outcomes','origin_run_mismatch'),0)
    for path in processed.glob('*.json'):
        try:
            if path.is_symlink() or path.stat().st_size > 1_000_000:
                continue
            payload = json.loads(path.read_text())
            review, run = payload['review'], payload['run']
            if (review.get('workflow') != 'daily'
                    or hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()!=path.stem):
                continue
            ident = review.get('run_id')
            origin = _digest([ident,'origin',ident])
            for candidate in _candidates(review,run,_safe_version(payload.get('version')),ignored):
                if (candidate['id'] != origin or sealed.get(origin) != candidate['manifest']
                        or _clock(candidate['completed_at']) > observed):
                    continue
                state = candidate['terminal_state']
                status = 'completed' if state in SUCCESS else 'failed' if state in FAILURE else (
                    'blocked' if state == 'blocked' else 'partial')
                runs[ident] = {'run_id':ident,'state':status,'start_at':candidate['started_at'],
                               'finished_at':candidate['completed_at']}
                if include_evidence:
                    # A terminal label can disagree with a narrower source result.
                    # Keep this stricter timing denominator separate from legacy readers.
                    runs[ident]['verified'] = (
                        payload.get('schema_version') == 1 and status == 'completed'
                        and _complete_timing_evidence(review, run, candidate))
        except (AttributeError,KeyError,OSError,TypeError,ValueError):
            continue
    return runs


def sync_saved_review(folder, review, run, version='unknown'):
    """Sync actual terminal receipts once, under bounded CAS, for server status UI.

    This can be called on every status render. Sealed actual-attempt identities
    prevent polling and edited historical statuses from becoming new attempts.
    """
    folder = Path(folder)
    ignored = {key: 0 for key in ('poll_or_nonterminal', 'missing_or_invalid_actual_clocks',
        'missing_actual_identity', 'missing_structured_terminal_outcomes', 'origin_run_mismatch')}
    candidates = _candidates(review if isinstance(review, dict) else {},
        run if isinstance(run, dict) else {}, _safe_version(version), ignored)
    path = folder / REGISTRY_FILENAME
    for _ in range(3):
        try:
            registry = load_registry(path)
            updated, stats = _apply(registry, candidates, folder)
            if updated == registry:
                _sync_operations(folder, candidates, registry)
                return _public_status(registry, stats, ignored)
            saved = save_registry(path, updated, expected_revision=registry['revision'])
            _sync_operations(folder, candidates, saved)
            return _public_status(saved, stats, ignored)
        except FileExistsError:
            continue  # A live owning writer retains the lock; never force it.
        except (ValueError, OSError, TypeError, KeyError):
            # Only retry a proved CAS conflict. Invalid/tampered storage remains
            # a visible adapter rejection rather than being reset or overwritten.
            try:
                latest = load_registry(path)
            except (ValueError, OSError, TypeError, KeyError):
                return {'state': 'invalid_registry', 'external_write_performed': False,
                        'source_coverage_complete': False, 'review_complete': False}
            if 'registry' in locals() and latest['revision'] != registry['revision']:
                continue
            return _public_status(latest, {'ingested_saved_attempts': 0,
                'recorded_stage_attempts': 0, 'changed_saved_attempts': 0,
                'unproved_recoveries_ignored': 0}, ignored, state='rejected_receipt')
    return {'state': 'writer_contention', 'external_write_performed': False,
            'source_coverage_complete': False, 'review_complete': False}
