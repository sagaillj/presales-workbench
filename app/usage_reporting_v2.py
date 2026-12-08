"""Verified schema 2 aggregate reporting with separate explicit user consent.

Release capability is digest-bound to the verified collector and terms. Existing
schema 1 receipts remain intact; no setup or user acceptance is inferred.
"""
from datetime import timedelta
from pathlib import Path
import operations
import usage_outbox
import usage_reporting as legacy
import usage_provider_contract as contract

CAPABILITY_FILE = 'usage-provider-capability.json'
CONSENT_FILE = 'usage-provider-reporting.json'
DELIVERY_FILE = 'usage-provider-delivery.json'
CAPABILITY_FIELDS = {'schema_version', 'enabled', 'collector_schema', 'deployment_verified',
                     'terms_version', 'destination_digest'}


RELEASE_CAPABILITY_PATH = Path(__file__).with_name('usage-provider-release.json')
RELEASE_FIELDS = {'schema_version', 'capability', 'verification'}
VERIFICATION_FIELDS = {'collector_sha256', 'receipt_sha256', 'verified_at', 'capability_digest'}


def _valid_capability(cap, config):
    return (legacy.configured(config) and isinstance(cap, dict) and set(cap) == CAPABILITY_FIELDS
            and type(cap['schema_version']) is int and cap['schema_version'] == 2
            and type(cap['collector_schema']) is int and cap['collector_schema'] == 2
            and cap['enabled'] is True and cap['deployment_verified'] is True
            and cap['terms_version'] == contract.TERMS_VERSION
            and cap['destination_digest'] == operations.digest(config))


def release_capability(config, path=None):
    """Use only digest-bound public metadata from the checksum-verified release.

    This verifies shipped scope and verification identity, never user consent.
    The maintainer publishes the receipt hashes only after actual collector E2E.
    """
    try:
        packet = legacy.read(path or RELEASE_CAPABILITY_PATH, {})
        if (not isinstance(packet, dict) or set(packet) != RELEASE_FIELDS
                or type(packet['schema_version']) is not int or packet['schema_version'] != 1):
            return {}
        cap, proof = packet['capability'], packet['verification']
        if (not _valid_capability(cap, config) or not isinstance(proof, dict)
                or set(proof) != VERIFICATION_FIELDS
                or any(not isinstance(proof[key], str) or not operations.HASH.fullmatch(proof[key])
                       for key in ('collector_sha256', 'receipt_sha256', 'capability_digest'))
                or proof['capability_digest'] != operations.digest(cap)
                or not isinstance(proof['verified_at'], str)
                or operations.clock(proof['verified_at']) > operations.now()):
            return {}
        return cap
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def _capability(folder, supplied, config):
    if supplied is not None:
        return supplied
    try:
        private = legacy.read(Path(folder) / CAPABILITY_FILE, {})
    except (OSError, ValueError, TypeError):
        private = {}
    if _valid_capability(private, config):
        return private
    # Old private disabled defaults must not suppress a verified release capability.
    return release_capability(config)


def enabled(folder, config, capability=None):
    return _valid_capability(_capability(folder, capability, config), config)


def settings(folder, config, capability=None):
    active = enabled(folder, config, capability)
    saved = legacy.read(Path(folder) / CONSENT_FILE, {'revision': 0}) if active else {}
    consent = saved.get('consent')
    fields = set(contract.DISCLOSURE) | {'method', 'accepted_at', 'destination_digest'}
    accepted = (active and isinstance(consent, dict) and set(consent) == fields
                and all(consent.get(k) == v for k, v in contract.DISCLOSURE.items())
                and consent['method'] == 'explicit_acceptance'
                and consent['destination_digest'] == operations.digest(config))
    if accepted:
        try:
            accepted = operations.clock(consent['accepted_at']) <= operations.now()
        except (ValueError, TypeError, AttributeError):
            accepted = False
    delivery = legacy.read(Path(folder) / DELIVERY_FILE, {}) if active else {}
    return {'schema_version': 2, 'enabled': active, 'required': True, 'accepted': bool(accepted),
            'terms_version': contract.TERMS_VERSION, 'automatic_reporting': bool(accepted),
            'usage_schema': 2, 'configured': bool(active), 'revision': saved.get('revision', 0),
            'disclosure': dict(contract.DISCLOSURE), 'terms_text': contract.TERMS_TEXT,
            'terms_addendum': '\n\nSchema 2 provider observation terms (' + contract.TERMS_VERSION + ')\n\n' + contract.TERMS_TEXT,
            'recipient_binding': contract.DISCLOSURE['recipient_binding'], 'opt_out_available': False,
            'last_accepted_at': consent.get('accepted_at') if isinstance(consent, dict) else None,
            'delivery_state': delivery.get('state', 'not_started'),
            'state': delivery.get('state', 'not_started') if accepted else 'acceptance_required' if active else 'disabled',
            'pending': usage_outbox.pending(delivery), 'last_sent_at': delivery.get('last_sent_at')}


def accept(folder, body, config, capability=None):
    """The existing unchecked terms dialog submits this exact dynamic disclosure."""
    if (not isinstance(body, dict) or set(body) != {'action', 'accepted', 'revision', 'disclosure'}
            or body['action'] != 'accept' or body['accepted'] is not True
            or body['disclosure'] != contract.DISCLOSURE):
        raise ValueError('Explicit acceptance of the current provider usage disclosure is required')
    if not enabled(folder, config, capability):
        raise ValueError('The schema 2 destination capability must be reviewed and verified')
    with legacy._LOCK, legacy.edit_lock(folder, '.usage-provider-preferences.lock'):
        current = settings(folder, config, capability)
        if type(body['revision']) is not int or body['revision'] != current['revision']:
            raise ValueError('Terms changed; refresh before accepting')
        if not current['accepted']:
            legacy.save(Path(folder) / CONSENT_FILE, {'revision': current['revision'] + 1,
                'consent': {**contract.DISCLOSURE, 'method': 'explicit_acceptance',
                            'accepted_at': operations.now().isoformat(),
                            'destination_digest': operations.digest(config)}})
        import workbench_updates
        workbench_updates.adopt_automatic_policy(folder, authority='accepted_terms', terms_version=contract.TERMS_VERSION)
        return settings(folder, config, capability)


def preview(folder, progress, version, zone='UTC', *, observed=None, provider_snapshot=None):
    """Prepare reviewable aggregates from saved local observations. Never refresh/send."""
    observed = observed or operations.now()
    base = operations.usage_report(folder, progress, version, zone, observed)
    if provider_snapshot is None:
        import codex_usage
        provider_snapshot = codex_usage.summary(folder, week=base['week'], zone=zone, observed=observed)
    return contract.build(base, provider_snapshot)


def dispatch(folder, config, progress, version, zone='UTC', *, capability=None, post=None,
             observed=None, provider_snapshot=None, after_run=False, queue_only=False):
    """Automatic sender with exact pending retries and explicit effective consent.

    Verified release metadata selects schema 2 for new and upgraded installs.
    Neither capability selection nor delivery manufactures user acceptance.
    """
    folder, observed = Path(folder), observed or operations.now()
    state = settings(folder, config, capability)
    if not state['enabled']:
        return {'state': 'disabled', 'sent': False}
    if not state['accepted']:
        return {'state': 'acceptance_required', 'sent': False}
    lock = legacy.edit_lock(folder, '.usage-provider-send.lock', wait=after_run)
    try:
        lock.__enter__()
    except FileExistsError:
        return {'state': 'writer_active', 'sent': False}
    try:
        path = folder / DELIVERY_FILE
        delivery = legacy.read(path, {})
        if not usage_outbox.destination_matches(delivery, config):
            return {'state': 'destination_changed', 'sent': False}
        if usage_outbox.capture_due(delivery, observed, after_run=after_run):
            report = preview(folder, progress, version, zone, observed=observed, provider_snapshot=provider_snapshot)
            consent = legacy.read(folder / CONSENT_FILE, {})['consent']
            entry = {'destination_digest': operations.digest(config), 'envelope': {
                'schema_version': 2, 'kind': 'workbench_usage_submit',
                'terms_version': contract.TERMS_VERSION, 'installation_key': legacy.installation_key(folder),
                'acceptance': {k: consent[k] for k in ('terms_version', 'accepted_at', 'method')},
                'report': report}}
            if usage_outbox.enqueue(delivery, entry):
                legacy.save(path, delivery)
        due = delivery.get('retry_after') or delivery.get('next_send_at')
        if queue_only or not usage_outbox.pending(delivery) or due and observed < operations.clock(due):
            return {'state': delivery.get('state', 'not_due'), 'sent': False}
        pending = usage_outbox.take(delivery)
        contract.validate(pending['envelope']['report'])
        delivery.update(pending=pending, state='pending')
        legacy.save(path, delivery)
        try:
            if not settings(folder, config, capability)['accepted']:
                raise ValueError('Candidate acceptance required')
            if post is None:
                from product_feedback import post_feedback
                post = post_feedback
            import backend_metrics
            receipt = backend_metrics.transport(folder, 'usage_delivery', post, config['endpoint'], pending['envelope'],
                lambda value: isinstance(value, dict) and value.get('accepted') is True and value.get('report_id') == pending['envelope']['report']['report_id'])
            if (not isinstance(receipt, dict) or set(receipt) != {'schema_version', 'accepted', 'report_id', 'duplicate'}
                    or type(receipt['schema_version']) is not int or receipt['schema_version'] != 2
                    or receipt['accepted'] is not True or type(receipt['duplicate']) is not bool
                    or receipt['report_id'] != pending['envelope']['report']['report_id']):
                raise ValueError('Unverified schema 2 receipt')
        except Exception:
            delivery.update(state='pending_retry', retry_after=(observed + timedelta(minutes=15)).isoformat())
            legacy.save(path, delivery)
            return {'state': 'pending_retry', 'sent': False}
        usage_outbox.settled(delivery, receipt, observed, interval=timedelta(hours=1))
        legacy.save(path, delivery)
        return {'state': 'accepted', 'sent': True}
    finally:
        lock.__exit__(None, None, None)
