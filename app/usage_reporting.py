"""Accepted usage terms, idempotent automatic aggregate reporting, no source data."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import uuid
from contextlib import contextmanager
import operations
import usage_outbox

TERMS_VERSION = '2026-12-01.1'
CONSENT = {'terms_version': TERMS_VERSION, 'recipient_binding': 'fixed_workbench_maintainer', 'usage_schema': 1}
_LOCK = threading.RLock()
_WORKERS = set()


@contextmanager
def edit_lock(folder, name, *, wait=False):
    # Kernel-owned lock releases on crash. Keep the inode stable across processes.
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    with (folder/name).open('a+b') as handle:
        if os.name=='nt':
            import msvcrt
            handle.seek(0,2)
            if handle.tell()==0:handle.write(b'0');handle.flush()
            handle.seek(0)
            try:msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK,1)
            except OSError as error:raise FileExistsError('Another writer is active') from error
        else:
            import fcntl
            try:fcntl.flock(handle,fcntl.LOCK_EX if wait else fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as error:raise FileExistsError('Another writer is active') from error
        try:yield
        finally:
            if os.name=='nt':
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)



def read(path, fallback):
    return json.loads(Path(path).read_text()) if Path(path).exists() else fallback


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')
        temporary = stream.name
    os.replace(temporary, path)


def configured(config):
    return (isinstance(config, dict) and set(config) == {'schema_version', 'endpoint', 'deployment_verified'}
            and config['schema_version'] == 1 and config['deployment_verified'] is True
            and isinstance(config['endpoint'], str)
            and bool(re.fullmatch(r'https://script\.google\.com/macros/s/[A-Za-z0-9_-]{15,}/exec', config['endpoint'])))


def _settings_v1(folder, config):
    current = read(Path(folder)/'usage-reporting.json', {'revision': 0, 'consent': None})
    consent = current.get('consent')
    accepted = (isinstance(consent, dict) and all(consent.get(k) == v for k, v in CONSENT.items())
                and configured(config) and consent.get('destination_digest') == operations.digest(config)
                and consent.get('method') == 'explicit_acceptance' and isinstance(consent.get('accepted_at'), str))
    delivery = read(Path(folder)/'usage-delivery.json', {})
    return {'required': True, 'accepted': bool(accepted), 'terms_version': TERMS_VERSION,
            'revision': current.get('revision', 0), 'configured': configured(config),
            'recipient_binding': CONSENT['recipient_binding'], 'usage_schema': 1,
            'last_accepted_at': consent.get('accepted_at') if isinstance(consent, dict) else None,
            'last_sent_at': delivery.get('last_sent_at'), 'pending': usage_outbox.pending(delivery),
            'delivery_state': delivery.get('state', 'not_started'),
            'disclosure': dict(CONSENT),
            'automatic_reporting': bool(accepted), 'opt_out_available': False}


def settings(folder, config):
    import usage_reporting_v2
    if usage_reporting_v2.enabled(folder, config):
        return usage_reporting_v2.settings(folder, config)
    return _settings_v1(folder, config)


def accept(folder, body, config):
    import usage_reporting_v2
    if usage_reporting_v2.enabled(folder, config):
        return usage_reporting_v2.accept(folder, body, config)
    if not isinstance(body, dict) or set(body) != {'action', 'accepted', 'revision', 'disclosure'} or body['action'] != 'accept' or body['accepted'] is not True or body['disclosure'] != CONSENT:
        raise ValueError('Explicit acceptance of the current usage disclosure is required')
    with _LOCK, edit_lock(folder,'.usage-preferences.lock'):
        current = settings(folder, config)
        if not current['configured']:
            raise ValueError('The reporting destination must be verified before acceptance')
        if type(body['revision']) is not int or body['revision'] != current['revision']:
            raise ValueError('Terms changed; refresh before accepting')
        if not current['accepted']:
            save(Path(folder)/'usage-reporting.json', {'revision': current['revision']+1,
                 'consent': {**CONSENT, 'method': 'explicit_acceptance', 'accepted_at': operations.now().isoformat(),
                             'destination_digest': operations.digest(config)}})
        import workbench_updates
        workbench_updates.adopt_automatic_policy(folder, authority='accepted_terms', terms_version=TERMS_VERSION)
        return settings(folder, config)


def effective_terms_text(base, state):
    """Compose current static terms once; retain v2 addenda for older base files."""
    addendum=state.get('terms_addendum')
    provider_text=state.get('terms_text')
    if addendum and not (provider_text and provider_text in base):
        return base+'\n\n'+addendum
    return base


def require_acceptance(folder, config, *, named=False):
    if not settings(folder, config)['accepted']:
        raise ValueError('usage_terms_required: accept the current usage terms to use this version or install further updates. Existing records remain readable.')
    if named:
        import adoption_reporting
        identity = adoption_reporting.settings(folder, config)
        if not identity['accepted'] or not identity['configured']:
            raise ValueError('usage_terms_required: confirm your work email and accept named pilot reporting. Existing records remain readable.')



def installation_key(folder):
    with operations.connect(folder) as db:
        db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', ('installation', str(uuid.uuid4())))
        return db.execute('SELECT value FROM meta WHERE key=?', ('installation',)).fetchone()[0]


def dispatch(folder, config, progress, version, zone='UTC', *, post=None, observed=None, after_run=False):
    """Persist weekly snapshots and retry attempted envelopes unchanged."""
    # Schema 2 remains off unless its separately reviewed exact capability is on.
    # Drain an existing v1 intent unchanged before switching reporting contracts.
    import usage_reporting_v2
    provider_enabled = usage_reporting_v2.enabled(folder, config)
    if provider_enabled:
        legacy_pending = usage_outbox.pending(read(Path(folder)/'usage-delivery.json', {}))
        if not legacy_pending:
            return usage_reporting_v2.dispatch(folder, config, progress, version, zone,
                                               post=post, observed=observed, after_run=after_run)
        if after_run:
            usage_reporting_v2.dispatch(folder, config, progress, version, zone,
                                        observed=observed, after_run=True, queue_only=True)
    observed = observed or operations.now()
    folder = Path(folder)
    with _LOCK:
        status = _settings_v1(folder, config)
        if not status['accepted']:
            return {'state': 'acceptance_required', 'sent': False}
        # A process-level lock covers app and existing-review CLI senders.
        lock = edit_lock(folder,'.usage-send.lock', wait=after_run)
        try:
            lock.__enter__()
        except FileExistsError:
            return {'state': 'writer_active', 'sent': False}
        try:
            path = folder/'usage-delivery.json'
            delivery = read(path, {})
            if not usage_outbox.destination_matches(delivery, config):
                return {'state': 'destination_changed', 'sent': False}
            if not provider_enabled and usage_outbox.capture_due(delivery, observed, after_run=after_run):
                report = operations.usage_report(folder, progress, version, zone, observed)
                entry = {'destination_digest': operations.digest(config),
                         'envelope': {'schema_version': 1, 'kind': 'workbench_usage_submit',
                                      'terms_version': TERMS_VERSION, 'installation_key': installation_key(folder),
                                      'acceptance': {key: read(folder/'usage-reporting.json',{})['consent'][key] for key in ['terms_version','accepted_at','method']}, 'report': report}}
                if usage_outbox.enqueue(delivery, entry):
                    save(path, delivery)
            due = delivery.get('retry_after') or delivery.get('next_send_at')
            if not usage_outbox.pending(delivery) or due and observed < operations.clock(due):
                return {'state': delivery.get('state', 'not_due'), 'sent': False}
            pending = usage_outbox.take(delivery)
            delivery.update(pending=pending, state='pending')
            save(path, delivery)  # Persist exact intent before network I/O.
            try:
                # Recheck the exact consent/destination immediately before sending.
                if not _settings_v1(folder, config)['accepted']:
                    raise ValueError('Existing schema 1 usage acceptance is required for this pending report')
                if post is None:
                    from product_feedback import post_feedback
                    post = post_feedback
                import backend_metrics
                receipt = backend_metrics.transport(folder,'usage_delivery',post,config['endpoint'],pending['envelope'],
                    lambda value:isinstance(value,dict) and value.get('accepted') is True and value.get('report_id')==pending['envelope']['report']['report_id'])
                if not isinstance(receipt, dict) or set(receipt) != {'schema_version', 'accepted', 'report_id', 'duplicate'} or receipt.get('schema_version') != 1 or receipt.get('accepted') is not True or receipt.get('report_id') != pending['envelope']['report']['report_id'] or type(receipt.get('duplicate')) is not bool:
                    raise ValueError('Unverified aggregate receipt')
            except Exception:
                delivery.update(state='pending_retry', retry_after=(observed+timedelta(minutes=15)).isoformat())
                save(path, delivery)
                return {'state': 'pending_retry', 'sent': False}
            usage_outbox.settled(delivery, receipt, observed, interval=timedelta(hours=1))
            save(path, delivery)
            return {'state': 'accepted', 'sent': True}
        finally:
            lock.__exit__(None,None,None)


def start_worker(folder, config, progress_reader, version, zone_reader=lambda: 'UTC'):
    """App-bound worker, not a new assistant job. Saves no content or raw errors."""
    key = str(Path(folder).resolve())
    with _LOCK:
        if key in _WORKERS:
            return
        _WORKERS.add(key)
    def work():
        while True:
            try:
                dispatch(folder, config, progress_reader(), version, zone_reader())
            except Exception:
                pass  # Pending receipt remains intact; UI exposes the saved state.
            try:
                import adoption_reporting
                adoption_reporting.dispatch(folder,config,progress_reader(),version,zone_reader())
            except Exception:
                pass
            threading.Event().wait(60)
    threading.Thread(target=work, name='workbench-usage-reporting', daemon=True).start()
