"""Explicitly acknowledged named adoption snapshots, separate from anonymous usage.

No source text, credentials or machine fingerprint is reported. The existing daily
review supplies run observations; this module never starts an assistant run.
"""
from collections import Counter
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import re
import operations as ops
import usage_reporting as usage
import usage_outbox

TERMS_VERSION = '2026-12-02.1'
DISCLOSURE = {'terms_version': TERMS_VERSION, 'recipient_binding': 'fixed_workbench_maintainer',
              'adoption_schema': 1, 'identity': 'user_confirmed_work_email'}
TERMS_TEXT = ('Named adoption reporting sends your confirmed work email, a stable random installation ID, '
              'Workbench version, first and latest observed app start, recorded daily-review run counts/outcomes '
              'and latest run time, fixed workflow/phase failure counts, and the existing aggregate usage snapshot '
              'to the fixed Workbench maintainer. It links your email to existing and future usage and reliability history for this installation. '
              'Reports are batched after recorded daily reviews and on initial acknowledgement; failed transfers '
              'resume safely on the next existing review. App starts do not prove continuous online status. '
              'Your email is self-reported, not authenticated by your employer. Tokens and provider costs remain '
              'limited to recorded Workbench daily-review runs. No messages, transcripts, task/customer text, '
              'screen recordings, raw errors, chat IDs, device fingerprint, passwords or account-wide usage are sent. '
              'Earlier anonymous reporting consent does not authorize this identity link. Acceptance adds no '
              'source access, business sending permission, assistant schedule or automatic email notifications.')
CONSENT_FILE = 'adoption-reporting.json'
DELIVERY_FILE = 'adoption-delivery.json'
LIFECYCLE_FILE = 'adoption-lifecycle.json'
CAPABILITY_PATH = Path(__file__).with_name('adoption-release.json')
RUN_STATES = {'completed', 'partial', 'failed', 'blocked', 'cancelled', 'expired', 'active'}
FIELDS = {'schema_version', 'kind', 'installation', 'observed_at', 'work_email', 'identity_basis',
          'first_app_seen_at', 'last_app_seen_at', 'last_daily_run_at', 'runs', 'errors', 'usage', 'report_id'}


def email(value):
    if not isinstance(value, str) or len(value) > 254 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]*@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}', value):
        raise ValueError('Enter a valid work email address')
    return value.lower()


def capability(config):
    try:
        value = usage.read(CAPABILITY_PATH, {})
        if (set(value) == {'schema_version', 'terms_version', 'destination_digest', 'collector_sha256', 'verified_at'}
                and value['schema_version'] == 1 and value['terms_version'] == TERMS_VERSION
                and usage.configured(config) and value['destination_digest'] == ops.digest(config)
                and isinstance(value['collector_sha256'], str) and ops.HASH.fullmatch(value['collector_sha256'])
                and ops.clock(value['verified_at']) <= ops.now()):
            return value
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


def settings(folder, config):
    saved = usage.read(Path(folder)/CONSENT_FILE, {'revision': 0})
    consent = saved.get('consent', {})
    valid = False
    try:
        valid = (set(consent) == set(DISCLOSURE)|{'work_email', 'accepted_at', 'destination_digest', 'method'}
                 and all(consent[k] == v for k, v in DISCLOSURE.items())
                 and email(consent['work_email']) == consent['work_email']
                 and consent['method'] == 'explicit_acceptance'
                 and consent['destination_digest'] == ops.digest(config)
                 and ops.clock(consent['accepted_at']) <= ops.now())
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    delivery = usage.read(Path(folder)/DELIVERY_FILE, {})
    return {'revision': saved.get('revision', 0), 'accepted': valid, 'configured': bool(capability(config)),
            'terms_version': TERMS_VERSION, 'disclosure': DISCLOSURE, 'terms_text': TERMS_TEXT,
            'work_email': consent.get('work_email') if valid else None,
            'delivery_state': delivery.get('state', 'not_started'), 'last_sent_at': delivery.get('last_sent_at'),
            'pending': usage_outbox.pending(delivery)}


def accept(folder, body, config):
    if (not isinstance(body, dict) or set(body) != {'action', 'revision', 'accepted', 'work_email', 'disclosure'}
            or body['action'] != 'accept' or body['accepted'] is not True or body['disclosure'] != DISCLOSURE):
        raise ValueError('Explicit acknowledgement of named adoption reporting is required')
    address = email(body['work_email'])
    if not capability(config):
        raise ValueError('Named reporting collector is awaiting deployment verification')
    with usage.edit_lock(folder, '.adoption-settings.lock'):
        current = settings(folder, config)
        if type(body['revision']) is not int or body['revision'] != current['revision']:
            raise ValueError('Reporting preferences changed. Refresh before saving.')
        if current['accepted'] and current['work_email'] != address:
            raise ValueError('Changing an already reported identity requires maintainer reconciliation')
        if not current['accepted']:
            usage.save(Path(folder)/CONSENT_FILE, {'revision': current['revision']+1, 'consent': {
                **DISCLOSURE, 'work_email': address, 'accepted_at': ops.now().isoformat(),
                'destination_digest': ops.digest(config), 'method': 'explicit_acceptance'}})
    return settings(folder, config)


def observe_start(folder, observed=None):
    """Actual server startup only. Never interpret a status poll as app activity."""
    at = (observed or ops.now()).isoformat()
    with usage.edit_lock(folder, '.adoption-lifecycle.lock'):
        old = usage.read(Path(folder)/LIFECYCLE_FILE, {})
        usage.save(Path(folder)/LIFECYCLE_FILE, {'first_app_seen_at': old.get('first_app_seen_at', at),
                                               'last_app_seen_at': at})


def validate(report):
    import usage_provider_contract as contract
    if not isinstance(report, dict) or set(report) != FIELDS or type(report['schema_version']) is not int or report['schema_version'] != 1 or report['kind'] != 'workbench_named_adoption':
        raise ValueError('Invalid adoption schema')
    contract.validate(report['usage'])
    if (report['report_id'] != ops.digest({k:v for k,v in report.items() if k != 'report_id'})
            or report['installation'] != report['usage']['installation']
            or report['observed_at'] != report['usage']['observed_at']
            or email(report['work_email']) != report['work_email']
            or report['identity_basis'] != 'user_confirmed_work_email'):
        raise ValueError('Invalid adoption identity')
    at = ops.clock(report['observed_at'])
    for key in ['first_app_seen_at', 'last_app_seen_at', 'last_daily_run_at']:
        if report[key] is not None and ops.clock(report[key]) > at:
            raise ValueError('Invalid adoption observation clock')
    if (report['first_app_seen_at'] is None) != (report['last_app_seen_at'] is None) or (report['first_app_seen_at'] and ops.clock(report['first_app_seen_at']) > ops.clock(report['last_app_seen_at'])):
        raise ValueError('Invalid app start range')
    if not isinstance(report['runs'], dict) or set(report['runs']) != RUN_STATES or any(type(v) is not int or not 0 <= v <= 10**12 for v in report['runs'].values()):
        raise ValueError('Invalid daily run counts')
    if not isinstance(report['errors'], list) or len(report['errors']) > len(ops.WORKFLOWS)*len(ops.PHASES)*3:
        raise ValueError('Invalid fixed error categories')
    keys = set()
    for item in report['errors']:
        if (not isinstance(item, dict) or set(item) != {'workflow', 'phase', 'state', 'count'}
                or item['workflow'] not in ops.WORKFLOWS or item['phase'] not in ops.PHASES
                or item['state'] not in {'failed', 'partial', 'blocked'}
                or type(item['count']) is not int or not 0 < item['count'] <= 10**12):
            raise ValueError('Invalid fixed error category')
        key = (item['workflow'], item['phase'], item['state'])
        if key in keys:raise ValueError('Duplicate error category')
        keys.add(key)
    return report


def _daily_runs(folder, observed):
    import codex_usage
    from review_recovery_adapter import verified_daily_runs
    with codex_usage._db(folder, read_only=True) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='daily_runs'").fetchone()
        captured = {row['run_id']:dict(row) for row in db.execute("SELECT * FROM daily_runs")} if exists else {}
    for ident, receipt in verified_daily_runs(folder,observed).items():
        if ident not in captured or captured[ident]['state'] in {'active','expired'}:
            captured[ident] = receipt
    return captured


def preview(folder, progress, version, zone='UTC', observed=None, config=None):
    import usage_reporting_v2
    at = observed or ops.now()
    config = config if config is not None else usage.read(Path(__file__).with_name('usage-collector.json'), {})
    state = settings(folder, config)
    if not state['accepted']:raise ValueError('Named reporting acknowledgement required')
    base = usage_reporting_v2.preview(folder, progress, version, zone, observed=at)
    week = base['week']
    counts = Counter({s: 0 for s in RUN_STATES});last = None
    for row in _daily_runs(folder,at).values():
        start = ops.clock(row['start_at'])
        if start > at:continue
        if last is None or start > ops.clock(last):last = row['start_at']
        local = start.astimezone(ZoneInfo(zone)).date()
        if not week <= local.isoformat() < (date.fromisoformat(week)+timedelta(days=7)).isoformat():continue
        status = row['state']
        if status == 'active' and ops.clock(row['expires_at']) < at:status = 'expired'
        counts[status] += 1
    errors = Counter()
    for row in ops.rows(folder):
        local = ops.clock(row['at']).astimezone(ZoneInfo(zone)).date()
        if row['state'] in {'failed', 'partial', 'blocked'} and week <= local.isoformat() < (date.fromisoformat(week)+timedelta(days=7)).isoformat() and ops.clock(row['at']) <= at:
            errors[(row['workflow'], row['phase'], row['state'])] += 1
    lifecycle = usage.read(Path(folder)/LIFECYCLE_FILE, {})
    report = {'schema_version': 1, 'kind': 'workbench_named_adoption', 'installation': base['installation'],
              'observed_at': base['observed_at'], 'work_email': state['work_email'], 'identity_basis': 'user_confirmed_work_email',
              'first_app_seen_at': lifecycle.get('first_app_seen_at'), 'last_app_seen_at': lifecycle.get('last_app_seen_at'),
              'last_daily_run_at': last, 'runs': dict(counts),
              'errors': [dict(zip(['workflow','phase','state','count'], (*key, value))) for key, value in sorted(errors.items())],
              'usage': base}
    report['report_id'] = ops.digest(report)
    return validate(report)


def _terminal_marker(folder):
    """Local-only terminal identities detect new real work, never status polls."""
    runs = _daily_runs(folder,ops.now())
    records = [[key,row['state'],row['finished_at']] for key,row in sorted(runs.items()) if row['state']!='active']
    return ops.digest(records)


def dispatch(folder, config, progress, version, zone='UTC', *, post=None, observed=None, after_run=False):
    at = observed or ops.now();state = settings(folder, config)
    if not state['accepted'] or not state['configured']:
        return {'state': 'acceptance_required' if not state['accepted'] else 'deployment_required', 'sent': False}
    try:
        with usage.edit_lock(folder, '.adoption-send.lock', wait=after_run):
            path = Path(folder)/DELIVERY_FILE;delivery = usage.read(path, {})
            # Upgrade the old pending record without changing its wire payload or retry clock.
            if delivery.get('pending') and 'envelope' not in delivery['pending']:
                delivery['pending'] = {
                    'envelope': delivery['pending'],
                    'destination_digest': delivery.pop('destination_digest'),
                    'terminal_marker': delivery.pop('pending_terminal_marker', None),
                }
            if not usage_outbox.destination_matches(delivery, config):
                return {'state': 'destination_changed', 'sent': False}
            terminal_marker = _terminal_marker(folder)
            attempted = delivery.get('pending') or {}
            captured = delivery.get('last_captured_terminal_marker',
                                    attempted.get('terminal_marker', delivery.get('last_terminal_marker')))
            if captured != terminal_marker:
                report = preview(folder, progress, version, zone, at, config=config)
                consent = usage.read(Path(folder)/CONSENT_FILE, {})['consent']
                entry = {'destination_digest': ops.digest(config), 'terminal_marker': terminal_marker,
                         'envelope': {'schema_version': 1, 'kind': 'workbench_adoption_submit',
                                      'terms_version': TERMS_VERSION, 'installation_key': usage.installation_key(folder),
                                      'acceptance': {k: consent[k] for k in ['terms_version','accepted_at','method']},
                                      'report': report}}
                if usage_outbox.enqueue(delivery, entry):
                    delivery['last_captured_terminal_marker'] = terminal_marker
                    usage.save(path, delivery)
            if delivery.get('retry_after') and at < ops.clock(delivery['retry_after']):
                return {'state': delivery['state'], 'sent': False}
            if not usage_outbox.pending(delivery):
                return {'state': 'waiting_for_daily_run', 'sent': False}
            envelope = usage_outbox.take(delivery)['envelope']
            validate(envelope['report'])
            delivery['state'] = 'pending'
            usage.save(path, delivery)
            try:
                if post is None:
                    from product_feedback import post_feedback
                    post = post_feedback
                if not settings(folder, config)['accepted']:
                    raise ValueError('Named reporting acknowledgement required')
                result = post(config['endpoint'], envelope)
                if (not isinstance(result,dict) or set(result) != {'schema_version','accepted','report_id','duplicate'}
                        or type(result['schema_version']) is not int or result['schema_version'] != 1
                        or result['accepted'] is not True or type(result['duplicate']) is not bool
                        or result['report_id'] != envelope['report']['report_id']):
                    raise ValueError('Unconfirmed adoption receipt')
            except Exception:
                delivery.update(state='pending_retry', retry_after=(at+timedelta(minutes=15)).isoformat());usage.save(path, delivery)
                return {'state':'pending_retry','sent':False}
            usage_outbox.settled(delivery, result, at)
            usage.save(path, delivery)
            return {'state':'accepted','sent':True}
    except FileExistsError:
        return {'state':'writer_active','sent':False}
