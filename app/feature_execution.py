"""Local feature execution receipts. Preferences and status reads never execute work."""
from pathlib import Path
import json
import re
import operations as ops
import usage_reporting as storage

TRACKED = {'call_logging': 'Call logging', 'weekly_qci_reviews': 'Weekly QCI',
           'private_deal_channels': 'Private deal channels'}
STATES = {'completed', 'partial', 'failed', 'source_blocked', 'approval_required', 'no_matches', 'not_due'}
REASONS = {'none', 'source_access', 'write_approval', 'native_job', 'ambiguous_match', 'unknown_save', 'source_coverage', 'not_due', 'no_matches', 'other'}
REPAIR_PROMPT = '''Diagnose my existing Workbench without resetting it. Read docs/FEATURE-EXECUTION.md (or docs/workbench-feature-execution.md in a private checkout), my effective automatic settings and feature-status. Verify my installed VERSION and actual native daily job's active state, folder, prompt and last run. Reconcile the agreed job to read current settings and docs at runtime, preserving its model, time, permissions and custom instructions. Do not create duplicate jobs. For enabled call logging, verify my real capture source, current CRM identity, correct deal matching, duplicates and my own explicit CALL-write approval. Reuse existing approval; if missing, ask once for this specific scope. Then complete high-confidence eligible calls through the native timeline and verify saved IDs, associations, owner, type and body. For enabled weekly QCI, prepare the due evidence-backed local packet and Coaching update within my existing approved daily review; catch up once this week if due, without a new weekly job or messages. For private deal channels, verify my own explicit channel-creation approval and internal membership policy before any creation; no messages. Save actual feature-record receipts with verified local evidence for each enabled tracked feature, including no matches, not due or the precise blocker. Preserve completed work, my custom settings and unresolved source windows. A switch, copied prompt or installed update is not execution. Never invent a past run or bypass an approval rule.'''


def read(folder):
    value=storage.read(Path(folder)/'feature-execution.json', {'schema_version': 1, 'receipts': []})
    if not isinstance(value,dict) or value.get('schema_version')!=1 or not isinstance(value.get('receipts'),list):
        raise ValueError('Invalid execution receipt file')
    for r in value['receipts']:
        if (not isinstance(r,dict) or r.get('feature_id') not in TRACKED or r.get('state') not in STATES
                or r.get('reason') not in REASONS or any(type(r.get(k)) is not int or r[k]<0 for k in ['checked','saved','feature_revision'])
                or not isinstance(r.get('run_id'),str) or r['saved']>r['checked']):
            raise ValueError('Invalid execution receipt')
        if not ops.clock(r['started_at'])<=ops.clock(r['finished_at'])<=ops.now():raise ValueError('Invalid execution clocks')
    return value


def record(folder, body):
    fields = {'feature_id', 'run_id', 'feature_revision', 'started_at', 'finished_at', 'state', 'checked', 'saved', 'reason', 'evidence_path'}
    if not isinstance(body, dict) or set(body) != fields or body['feature_id'] not in TRACKED or body['state'] not in STATES or body['reason'] not in REASONS:
        raise ValueError('Use the exact feature receipt schema from docs/FEATURE-EXECUTION.md')
    if not isinstance(body['run_id'], str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', body['run_id']):
        raise ValueError('Use the actual owning run ID')
    if any(type(body[k]) is not int or body[k] < 0 for k in ['feature_revision', 'checked', 'saved']) or body['saved'] > body['checked']:
        raise ValueError('Use actual nonnegative checked/saved counts')
    if not ops.clock(body['started_at']) <= ops.clock(body['finished_at']) <= ops.now():
        raise ValueError('Use actual ordered feature clocks')
    if body['state'] == 'completed' and (body['checked'] == 0 or body['saved'] == 0 or body['reason'] != 'none'):
        raise ValueError('Completion needs actual checked and saved outcomes')
    if body['state'] in {'no_matches', 'not_due', 'approval_required', 'source_blocked', 'failed'} and body['saved']:
        raise ValueError('Use partial for mixed saved and unresolved work')
    folder = Path(folder).resolve()
    if not isinstance(body['evidence_path'], str):raise ValueError('Use a verified local evidence path')
    evidence = (folder/body['evidence_path']).resolve()
    if not evidence.is_relative_to(folder) or not evidence.is_file() or evidence.suffix not in {'.json', '.md'}:
        raise ValueError('Keep actual evidence inside this private workspace')
    with storage.edit_lock(folder, '.feature-execution.lock'):
        saved = read(folder)
        prior = next((r for r in saved['receipts'] if (r['feature_id'],r['run_id']) == (body['feature_id'],body['run_id'])), None)
        if prior and prior != body:raise ValueError('Preserve finished attempts; use a distinct actual retry run ID')
        if not prior:
            if body['feature_id']=='weekly_qci_reviews' and (body['saved'] or body['state']=='not_due'):
                import qci_review
                if body['evidence_path'] != evidence.relative_to(folder).as_posix():
                    raise ValueError('Use the exact weekly evidence path')
                if body['saved']>1 or (body['saved'] and any(
                        r['feature_id']=='weekly_qci_reviews' and r['saved']
                        and r.get('evidence_path')==body['evidence_path'] for r in saved['receipts'])):
                    raise ValueError('Count the verified packet once. Use not_due for an unchanged packet.')
                qci_review.verify_week(folder,evidence,ops.clock(body['finished_at']),current_week=body['state']=='not_due')
            saved['receipts'].append(body);storage.save(folder/'feature-execution.json', saved)
    return {'recorded': True, 'duplicate': bool(prior), 'feature_id': body['feature_id'], 'state': body['state']}


def status(folder, settings, profile=None):
    version_file = Path(__file__).resolve().parents[1]/'VERSION'
    version = version_file.read_text().strip() if version_file.exists() else 'Private development checkout'
    try:
        receipts = read(folder)['receipts'];error = None
    except (OSError, ValueError, KeyError, TypeError):
        receipts = [];error = 'Execution receipts unavailable; saved preferences are preserved.'
    rows = []
    for ident, title in TRACKED.items():
        enabled = settings.get('features', {}).get(ident) is True
        history = [r for r in receipts if r.get('feature_id') == ident]
        last = max(history, key=lambda r:ops.clock(r['finished_at'])) if history else None
        state = 'off' if not enabled else 'not_run'
        label = 'Off' if not enabled else 'On · no execution receipt yet'
        if enabled and last:
            stale = last.get('feature_revision') != settings.get('revision', 0)
            state = 'settings_changed' if stale else last['state']
            label = 'On · settings changed since last receipt' if stale else 'On · '+last['state'].replace('_',' ')
        rows.append({'feature_id': ident, 'title': title, 'state': state, 'label': label,
                     'last_finished_at': last['finished_at'] if last else None,
                     'checked': last['checked'] if last else None, 'saved': last['saved'] if last else None,
                     'reason': last['reason'] if last else None})
    return {'version': version, 'rows': rows, 'load_error': error, 'repair_prompt': REPAIR_PROMPT,
            'note': 'On is a preference. Only an actual receipt shows execution; approvals and source access are checked during the review.'}
