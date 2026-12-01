"""Body-free review incident history and reporting outbox. No transport or execution.

Mutators return copies at the existing revision. Persist with save_registry and
the revision originally read. This registry never owns review coverage/progress.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

STAGES = frozenset(('slack', 'email', 'calendar', 'calls', 'hubspot', 'assignments',
    'prep', 'scorecard', 'training', 'feedback', 'cleanup', 'render', 'release',
    'closeout', 'internal_work', 'source_review', 'local_state'))
CATEGORIES = {
    'ui_stall': ('execution_failure', 'refresh_read_surface'),
    'body_unavailable': ('source_visibility_limit', 'switch_existing_surface'),
    'counter_mismatch': ('source_visibility_limit', 'split_read_window'),
    'pagination_gap': ('source_visibility_limit', 'resume_unread_partition'),
    'native_read_failure': ('execution_failure', 'retry_native_read_once'),
    'schema_mismatch': ('execution_failure', 'verify_schema_read_only'),
    'local_validation_failure': ('execution_failure', 'inspect_local_diagnostics'),
    'render_failure': ('execution_failure', 'inspect_local_diagnostics'),
    'authentication_required': ('user_action', 'request_existing_authentication'),
    'permission_required': ('user_action', 'request_scoped_permission'),
    'source_visibility_limit': ('source_visibility_limit', 'retain_visibility_limit'),
    'outcome_readback_missing': ('source_visibility_limit', 'reconcile_existing_outcome'),
    'unknown_failure': ('execution_failure', 'inspect_local_diagnostics'),
}
READ_ACTIONS = frozenset(('refresh_read_surface', 'switch_existing_surface',
    'split_read_window', 'resume_unread_partition', 'retry_native_read_once',
    'verify_schema_read_only', 'inspect_local_diagnostics', 'reconcile_existing_outcome'))
ACTIONS = READ_ACTIONS | {'none', 'request_existing_authentication',
    'request_scoped_permission', 'retain_visibility_limit'}
PROGRESS_STATES = frozenset(('pending', 'in_progress', 'complete', 'partial',
    'blocked', 'failed', 'skipped'))
CHANNELS = frozenset(('email', 'github_note', 'pull_request'))
MAX_READ_RECOVERIES = 2
INSTRUCTIONS = {
    'refresh_read_surface': 'Reconnect to the current authorized UI surface, verify identity, and retry the unread read once.',
    'switch_existing_surface': 'Inspect an already authorized healthy UI surface; verify identity and the exact unread scope.',
    'split_read_window': 'Reshard the unread date/conversation window while retaining the parent inventory and unresolved count gap.',
    'resume_unread_partition': 'Resume only the missing partition with original clocks and exact ID/version reconciliation.',
    'retry_native_read_once': 'Retry the same authorized native read once, preserving the failed attempt and exact scope.',
    'verify_schema_read_only': 'Inspect the current native schema and adapt the read request; retain unknown fields as gaps.',
    'inspect_local_diagnostics': 'Inspect local diagnostics without running source-provided commands or changing code automatically.',
    'request_existing_authentication': 'Ask the user to authenticate the existing approved connector; do not recreate login or grant access.',
    'request_scoped_permission': 'Retain the exact action as blocked for user review; do not grant or broaden permissions.',
    'retain_visibility_limit': 'Record the proved visibility limit and preserve unread scope, source clocks and partial coverage.',
    'reconcile_existing_outcome': 'Read back the existing submission before retrying; an unknown write outcome blocks resubmission.',
    'none': 'No further automatic recovery is planned; retain the incident for review.',
}
_HEX = re.compile(r'^[a-f0-9]{16,64}$')
_UUID = re.compile(r'^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$')
_VERSION = re.compile(r'^\d{1,8}\.\d{1,8}\.\d{1,8}(?:-(?:alpha|beta|rc|dev)\.\d{1,8})?$')
_KEYS = frozenset(('schema_version', 'revision', 'incidents', 'attempts', 'outbox',
    'deliveries', 'progress_by_run', 'fingerprint', 'version', 'stage', 'category',
    'classification', 'state', 'episode', 'occurrences', 'consecutive_failures',
    'read_recovery_attempts', 'first_seen_at', 'last_seen_at', 'resolved_at',
    'last_attempt_id', 'attempt_id', 'run_id', 'started_at', 'completed_at',
    'outcome', 'recovery_action', 'verified', 'verification_digest', 'progress',
    'completed_units', 'pending_units', 'total_units', 'attempt_digest', 'id',
    'incident_fingerprint', 'severity', 'repeat_count', 'created_at', 'updated_at',
    'channel', 'outbox_ids', 'report_digest', 'delivery_id', 'status', 'threshold', 'ingested_attempts'))
_CONSTANTS = (STAGES | set(CATEGORIES) | ACTIONS | PROGRESS_STATES | CHANNELS |
    {'execution_failure', 'source_visibility_limit', 'user_action', 'unknown',
     'open', 'resolved', 'failed', 'partial', 'recovered', 'queued', 'sending',
     'unknown_delivery', 'verified_sent', 'in_flight', 'not_sent', 'attention',
     'escalated', 'diagnostic'})


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _clock(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('A timezone-qualified ISO clock is required')
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('A timezone-qualified ISO clock is required') from None
    if stamp.utcoffset() is None:
        raise ValueError('Timezone is required')
    return stamp


def _opaque(value):
    if not isinstance(value, str) or not (_HEX.fullmatch(value) or _UUID.fullmatch(value)):
        raise ValueError('Identifiers must be opaque UUIDs or lowercase hex digests')
    return value


def _version(value):
    if not isinstance(value, str) or not (value == 'unknown' or _VERSION.fullmatch(value)):
        raise ValueError('Use a numeric release version or unknown')
    return value


def _integer(value):
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError('Counts must be bounded nonnegative integers')
    return value


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError('Unexpected fields; never supply messages, errors, URLs, paths or identities')


def _body_free(value):
    """Fail closed on tampered storage as well as new receipts. No free text sink."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in _KEYS and key not in STAGES and not _HEX.fullmatch(key) and not _UUID.fullmatch(key):
                raise ValueError('Unexpected registry field')
            _body_free(child)
    elif isinstance(value, list):
        for child in value:
            _body_free(child)
    elif isinstance(value, str):
        if value in _CONSTANTS or _HEX.fullmatch(value) or _UUID.fullmatch(value) or _VERSION.fullmatch(value):
            return
        _clock(value)
    elif value is not None and type(value) not in (int, bool):
        raise ValueError('Unsupported registry value')


def empty_registry():
    return {'schema_version': 1, 'revision': 0, 'incidents': {}, 'attempts': [],
            'outbox': {}, 'deliveries': {}, 'progress_by_run': {}, 'ingested_attempts': {}}


def _registry(value):
    result = deepcopy(value) if value else empty_registry()
    result.setdefault('ingested_attempts', {})  # Additive v1 storage migration.
    _keys(result, empty_registry())
    if set(result) != set(empty_registry()) or result['schema_version'] != 1:
        raise ValueError('Unsupported recovery registry schema')
    _integer(result['revision'])
    for key in ('incidents', 'outbox', 'deliveries', 'progress_by_run', 'ingested_attempts'):
        if not isinstance(result[key], dict):
            raise ValueError('Invalid registry mapping')
    if not isinstance(result['attempts'], list):
        raise ValueError('Invalid attempts ledger')
    _body_free(result)
    for identity, digest in result['ingested_attempts'].items():
        if (not isinstance(identity, str) or not re.fullmatch('[a-f0-9]{64}', identity)
                or not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest)):
            raise ValueError('Ingested attempts require opaque SHA256 identities and manifests')
    for fp, incident in result['incidents'].items():
        if (fp != incident_fingerprint(incident['version'], incident['stage'], incident['category'])
                or incident.get('fingerprint') != fp
                or incident.get('classification') != CATEGORIES[incident['category']][0]
                or incident.get('state') not in {'open', 'resolved'}):
            raise ValueError('Invalid incident identity or classification')
        for key in ('episode', 'occurrences', 'consecutive_failures', 'read_recovery_attempts'):
            _integer(incident[key])
        if incident['episode'] < 1:
            raise ValueError('Invalid incident episode')
    for key, row in result['outbox'].items():
        if (key != row.get('id') or row.get('incident_fingerprint') not in result['incidents']
                or row.get('threshold') not in {1, 2, 3}
                or row.get('state') not in {'queued', 'sending', 'unknown_delivery', 'verified_sent', 'resolved'}
                # Existing threshold3/attention receipts are immutable history.
                or row.get('severity') not in ({1: {'diagnostic'}, 2: {'attention', 'escalated'}, 3: {'escalated'}}[row['threshold']])
                or key != _digest([row['incident_fingerprint'], row['episode'], row['threshold']])):
            raise ValueError('Invalid reporting outbox identity')
        _integer(row['repeat_count'])
    return result


def incident_fingerprint(version, stage, category):
    _version(version)
    if stage not in STAGES or category not in CATEGORIES:
        raise ValueError('Unknown stage or category')
    return _digest([version, stage, category])


def _progress(value):
    if not isinstance(value, dict) or set(value) - STAGES:
        raise ValueError('Progress uses only known stage names')
    for row in value.values():
        _keys(row, ('state', 'completed_units', 'pending_units', 'total_units'))
        if row.get('state') not in PROGRESS_STATES:
            raise ValueError('Unknown progress state')
        for key in set(row) - {'state'}:
            _integer(row[key])
        if 'total_units' in row and row.get('completed_units', 0) + row.get('pending_units', 0) > row['total_units']:
            raise ValueError('Progress counts exceed their denominator')
    return deepcopy(value)


def record_attempt(registry, attempt):
    """Record an actual completed attempt, never an observation/planned retry.

    Recovered means the bounded failure was verified repaired, not full coverage.
    Verification digest points to a separately retained private receipt.
    """
    result = _registry(registry)
    _keys(attempt, ('attempt_id', 'run_id', 'version', 'stage', 'category',
        'started_at', 'completed_at', 'outcome', 'recovery_action', 'verified',
        'verification_digest', 'progress'))
    for key in ('attempt_id', 'run_id'):
        _opaque(attempt.get(key))
    fingerprint = incident_fingerprint(attempt.get('version'), attempt.get('stage'), attempt.get('category'))
    start, end = _clock(attempt.get('started_at')), _clock(attempt.get('completed_at'))
    if end < start or end > datetime.now(timezone.utc):
        raise ValueError('Only completed, ordered actual attempt clocks are allowed')
    if attempt.get('outcome') not in {'failed', 'partial', 'recovered'}:
        raise ValueError('Only terminal attempt outcomes are allowed')
    action = attempt.get('recovery_action', 'none')
    if action not in ACTIONS:
        raise ValueError('Recovery action is not allowlisted')
    if type(attempt.get('verified', False)) is not bool:
        raise ValueError('verified must be boolean')
    proof = attempt.get('verification_digest')
    if proof is not None and (not isinstance(proof, str) or not re.fullmatch('[a-f0-9]{64}', proof)):
        raise ValueError('Verification receipt must be a SHA256 digest')
    if attempt['outcome'] == 'recovered' and (attempt.get('verified') is not True or not proof):
        raise ValueError('Recovery requires a verified receipt digest')
    row = {**deepcopy(attempt), 'recovery_action': action,
           'progress': _progress(attempt.get('progress', {}))}
    digest = _digest(row)
    for prior in result['attempts']:
        if prior['attempt_id'] == attempt['attempt_id']:
            if prior['attempt_digest'] != digest:
                raise ValueError('Attempt identifier already has different evidence')
            return result
    prior = result['incidents'].get(fingerprint)
    if prior and end < _clock(prior['last_seen_at']):
        raise ValueError('An older attempt cannot replace the current incident state')
    progress = result['progress_by_run'].setdefault(attempt['run_id'], {})
    for stage, update in row['progress'].items():
        saved = progress.get(stage, {})
        if saved.get('state') == 'complete' and update != saved:
            raise ValueError('Completed progress is immutable within its owning run')
        if update.get('completed_units', saved.get('completed_units', 0)) < saved.get('completed_units', 0):
            raise ValueError('Completed units cannot be lost')
        if stage == attempt['stage'] and update['state'] == 'complete' and attempt['outcome'] != 'recovered':
            raise ValueError('A failed stage cannot claim completed progress')
        progress[stage] = {**saved, **update}
    classification = CATEGORIES[attempt['category']][0]
    incident = deepcopy(prior) if prior else {
        'fingerprint': fingerprint, 'version': attempt['version'], 'stage': attempt['stage'],
        'category': attempt['category'], 'classification': classification, 'state': 'open',
        'episode': 1, 'occurrences': 0, 'consecutive_failures': 0,
        'read_recovery_attempts': 0, 'first_seen_at': attempt['completed_at']}
    if prior and prior['state'] == 'resolved' and attempt['outcome'] != 'recovered':
        incident.update(episode=prior['episode'] + 1, consecutive_failures=0, read_recovery_attempts=0)
        incident.pop('resolved_at', None)
    incident.update(last_seen_at=attempt['completed_at'], last_attempt_id=attempt['attempt_id'])
    incident['occurrences'] += 1
    if action in READ_ACTIONS:
        incident['read_recovery_attempts'] += 1
    if attempt['outcome'] == 'recovered':
        incident.update(state='resolved', consecutive_failures=0, resolved_at=attempt['completed_at'])
        # Incident recovery is learning worth reporting. An unsent alert stays
        # queued; delivery status is independent of execution/source recovery.
    else:
        incident['state'] = 'open'
        incident['consecutive_failures'] += 1
        repeats = incident['consecutive_failures']
        threshold = min(repeats, 2)
        outbox_id = _digest([fingerprint, incident['episode'], threshold])
        entry = result['outbox'].setdefault(outbox_id, {'id': outbox_id,
            'incident_fingerprint': fingerprint, 'episode': incident['episode'],
            'threshold': threshold, 'state': 'queued', 'created_at': attempt['completed_at']})
        entry.update(repeat_count=repeats, severity={1: 'diagnostic', 2: 'escalated'}[threshold],
                     updated_at=attempt['completed_at'])
    result['incidents'][fingerprint] = incident
    result['attempts'].append({**row, 'fingerprint': fingerprint, 'attempt_digest': digest})
    _body_free(result)
    return result


def diagnose(registry, fingerprint):
    result = _registry(registry)
    incident = result['incidents'][fingerprint]
    remaining = max(0, MAX_READ_RECOVERIES - incident['read_recovery_attempts'])
    action = CATEGORIES[incident['category']][1]
    if incident['state'] == 'resolved' or remaining == 0:
        action = 'none'
    resolved = incident['state'] == 'resolved'
    depth = 'none' if resolved else 'deep_second_pass' if incident['consecutive_failures'] >= 2 else 'substantial_first_pass'
    steps = [] if resolved else [
        'Inspect the actual private evidence and owning read/code path before proposing a fix.',
        'Diagnose the evidenced cause; make an authorized bounded local fix and run a meaningful regression check where applicable.',
        'Rerun the affected read phase and reconcile its expected IDs, versions, bodies and final delta; preserve partial coverage until verified.',
    ]
    if depth == 'deep_second_pass':
        steps.insert(1, 'Start a deeper focused repair now: compare failing and healthy evidence/code paths and challenge the first diagnosis; do not wait for a third failure.')
        steps.append('If a verified repair cannot be completed safely, prepare the exact sanitized PR or engineering handoff within existing authority.')
    return {'fingerprint': fingerprint, 'classification': incident['classification'],
        'repeat_count': incident['consecutive_failures'], 'action': action,
        'instruction': INSTRUCTIONS[action], 'remaining_read_recovery_budget': remaining,
        'eligible_bounded_read_recovery': action in READ_ACTIONS and remaining > 0,
        'repair_depth': depth, 'required_steps': steps,
        'arbitrary_code_execution_allowed': False, 'authority_unchanged': True,
        'execution_performed': False, 'source_coverage_complete': False,
        'source_cursor_advanced': False, 'review_complete': False}


def sanitized_report(registry):
    """Construct a fresh allowlisted report. Never copy caller text or source IDs."""
    result = _registry(registry)
    incidents = []
    for fp, incident in sorted(result['incidents'].items()):
        if fp != incident_fingerprint(incident['version'], incident['stage'], incident['category']):
            raise ValueError('Incident identity mismatch')
        incidents.append({key: incident[key] for key in ('fingerprint', 'version', 'stage',
            'category', 'classification', 'state', 'occurrences', 'consecutive_failures', 'read_recovery_attempts')})
    return {'schema_version': 1, 'kind': 'sanitized_workbench_diagnostics',
        'incidents': incidents,
        'reporting': {'email_enabled_by_default': False, 'github_enabled_by_default': False},
        'source_coverage_complete': False, 'review_complete': False,
        'contains_source_content': False, 'external_write_performed': False}


def prepare_report_intent(registry, *, channel='email', enabled=False, outbox_ids=None):
    result = _registry(registry)
    if channel not in CHANNELS or type(enabled) is not bool:
        raise ValueError('Unknown report channel or preference')
    if outbox_ids is None:
        selected = set()
        ids = []
        for key, row in sorted(result['outbox'].items()):
            if row['state'] != 'queued':
                continue
            fp = row['incident_fingerprint']
            if fp not in selected and len(selected) == 20:
                continue
            selected.add(fp)
            ids.append(key)
    else:
        if (not isinstance(outbox_ids, list) or len(set(outbox_ids)) != len(outbox_ids)
                or any(result['outbox'].get(key, {}).get('state') != 'queued' for key in outbox_ids)):
            raise ValueError('Provide unique queued outbox IDs')
        ids = sorted(outbox_ids)
    fingerprints = {result['outbox'][key]['incident_fingerprint'] for key in ids}
    if len(fingerprints) > 20:
        raise ValueError('A report contains at most twenty incident fingerprints')
    blocked = any(row['status'] in {'in_flight', 'unknown_delivery'} for row in result['deliveries'].values())
    report = sanitized_report(result)
    report['incidents'] = [row for row in report['incidents'] if row['fingerprint'] in fingerprints]
    return {'channel': channel, 'recipient_binding': 'current_user' if channel == 'email' else 'explicitly_selected_repository',
        'outbox_ids': ids, 'ready': enabled and bool(ids) and not blocked, 'enabled': enabled,
        'delivery_blocked': blocked,
        'transport_action': 'prepare_unsent_report', 'report': report,
        'report_digest': _digest(report), 'separate_action_authority_required': True,
        'external_write_performed': False}


def begin_delivery(registry, *, delivery_id, outbox_ids, channel, started_at, enabled=False):
    """Persist this returned intent BEFORE any approved external send/save.

    An unresolved delivery blocks another attempt, including after a restart.
    This call never sends, opens PRs, or treats an enabled setting as authority.
    """
    result = _registry(registry)
    _opaque(delivery_id)
    if _clock(started_at) > datetime.now(timezone.utc):
        raise ValueError('A delivery intent cannot have a future clock')
    if channel not in CHANNELS or enabled is not True:
        raise ValueError('Report transport is off unless explicitly enabled')
    if delivery_id in result['deliveries']:
        raise ValueError('Delivery identifier already exists; reconcile it before any retry')
    if any(x['status'] in {'in_flight', 'unknown_delivery'} for x in result['deliveries'].values()):
        raise ValueError('Uncertain delivery blocks a new send')
    if not isinstance(outbox_ids, list) or not outbox_ids or len(set(outbox_ids)) != len(outbox_ids):
        raise ValueError('Provide unique queued outbox IDs')
    if any(result['outbox'].get(key, {}).get('state') != 'queued' for key in outbox_ids):
        raise ValueError('Only unsent queued incidents can be reported')
    intent = prepare_report_intent(result, channel=channel, enabled=True, outbox_ids=outbox_ids)
    result['deliveries'][delivery_id] = {'delivery_id': delivery_id, 'channel': channel,
        'outbox_ids': sorted(outbox_ids), 'started_at': started_at, 'status': 'in_flight',
        'report_digest': intent['report_digest']}
    for key in outbox_ids:
        result['outbox'][key]['state'] = 'sending'
    return result


def finish_delivery(registry, *, delivery_id, outcome, completed_at, verification_digest=None):
    result = _registry(registry)
    row = result['deliveries'][delivery_id]
    if outcome not in {'verified_sent', 'not_sent', 'unknown_delivery'}:
        raise ValueError('Unknown delivery outcome')
    if (row['status'] == outcome and row.get('completed_at') == completed_at
            and row.get('verification_digest') == verification_digest):
        return result
    if row['status'] not in {'in_flight', 'unknown_delivery'}:
        raise ValueError('Delivery already has a terminal readback')
    end = _clock(completed_at)
    if end < _clock(row['started_at']) or end > datetime.now(timezone.utc):
        raise ValueError('Delivery clocks must reflect an actual completed attempt')
    if outcome == 'verified_sent' or row['status'] == 'unknown_delivery' and outcome != 'unknown_delivery':
        if not isinstance(verification_digest, str) or not re.fullmatch('[a-f0-9]{64}', verification_digest):
            raise ValueError('A verified transport reconciliation receipt is required')
    if verification_digest is not None:
        if not isinstance(verification_digest, str) or not re.fullmatch('[a-f0-9]{64}', verification_digest):
            raise ValueError('Verification receipt must be a SHA256 digest')
        row['verification_digest'] = verification_digest
    row.update(status=outcome, completed_at=completed_at)
    for key in row['outbox_ids']:
        result['outbox'][key]['state'] = 'queued' if outcome == 'not_sent' else outcome
    return result


def requeue_unsent_resolutions(registry):
    """Explicit one-time migration of older discarded recovery-learning alerts.

    The owner must persist with CAS. Sent, in-flight or unknown-delivery history
    prevents requeueing, even if an old outbox row has a stale resolved state.
    No recipient, preference, transport or source state is changed.
    """
    result = _registry(registry)
    guarded = {key for delivery in result['deliveries'].values()
        if delivery['status'] in {'verified_sent', 'in_flight', 'unknown_delivery'}
        for key in delivery['outbox_ids']}
    for key, row in result['outbox'].items():
        if row['state'] == 'resolved' and key not in guarded:
            row['state'] = 'queued'
    return result


def load_registry(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Registry symlinks are not supported')
    return _registry(json.loads(path.read_text())) if path.exists() else empty_registry()


def save_registry(path, registry, *, expected_revision):
    """Atomic compare-and-swap under an exclusive lock; never overwrite progress."""
    _integer(expected_revision)
    result = _registry(registry)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('Registry symlinks are not supported')
    lock = path.with_name(path.name + '.lock')
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    temp = None
    try:
        os.close(descriptor)
        current = load_registry(path)
        if current['revision'] != expected_revision or result['revision'] != expected_revision:
            raise ValueError('Registry changed; reread and merge the current revision')
        if result == current:
            return current
        result['revision'] = expected_revision + 1
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
            temp = stream.name
            json.dump(result, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        temp = None
        return result
    finally:
        if temp is not None:
            os.unlink(temp)
        lock.unlink()
