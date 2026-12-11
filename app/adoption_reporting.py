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
DETAIL_TERMS_VERSION = '2026-12-10.1'
DISCLOSURE = {'terms_version': TERMS_VERSION, 'recipient_binding': 'fixed_workbench_maintainer',
              'adoption_schema': 1, 'identity': 'user_confirmed_work_email'}
DETAIL_DISCLOSURE = {**DISCLOSURE, 'terms_version': DETAIL_TERMS_VERSION, 'adoption_schema': 2}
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
DETAIL_TERMS_TEXT = ('Detailed reporting adds the start and finish time and outcome of individual daily reviews, '
                     'and the time, workflow, phase, outcome and recorded coverage checks of failed, partial '
                     'or blocked operations. It goes to the same private maintainer. It starts with records '
                     'created after you enable it. No raw errors, messages, transcripts or source identifiers are sent.')
CONSENT_FILE = 'adoption-reporting.json'
DELIVERY_FILE = 'adoption-delivery.json'
LIFECYCLE_FILE = 'adoption-lifecycle.json'
CAPABILITY_PATH = Path(__file__).with_name('adoption-release.json')
RUN_STATES = {'completed', 'partial', 'failed', 'blocked', 'cancelled', 'expired', 'active'}
ISSUE_STATES = {'failed', 'partial', 'blocked'}
RUN_LIMIT = 28
ISSUE_LIMIT = 40
FIELDS = {'schema_version', 'kind', 'installation', 'observed_at', 'work_email', 'identity_basis',
          'first_app_seen_at', 'last_app_seen_at', 'last_daily_run_at', 'runs', 'errors', 'usage', 'report_id'}


def email(value):
    if not isinstance(value, str) or len(value) > 254 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]*@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}', value):
        raise ValueError('Enter a valid work email address')
    return value.lower()


def capability(config):
    try:
        value = usage.read(CAPABILITY_PATH, {})
        if (set(value)-{'detail_terms_version'} == {'schema_version', 'terms_version', 'destination_digest', 'collector_sha256', 'verified_at'}
                and value.get('detail_terms_version') in {None, DETAIL_TERMS_VERSION}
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
    supported = capability(config)
    detail_opt_in = saved.get('details', {})
    detail_configured = supported.get('detail_terms_version') == DETAIL_TERMS_VERSION
    detail_accepted = (valid and detail_opt_in.get('disclosure') == DETAIL_DISCLOSURE
                       and detail_opt_in.get('work_email') == consent['work_email']
                       and detail_opt_in.get('destination_digest') == consent['destination_digest'])
    return {'revision': saved.get('revision', 0), 'accepted': valid, 'configured': bool(supported),
            'terms_version': TERMS_VERSION, 'disclosure': DISCLOSURE, 'terms_text': TERMS_TEXT,
            'details_configured': detail_configured, 'details_accepted': detail_accepted,
            'details_disclosure': DETAIL_DISCLOSURE, 'details_terms_text': DETAIL_TERMS_TEXT,
            'work_email': consent.get('work_email') if valid else None,
            'delivery_state': delivery.get('state', 'not_started'), 'last_sent_at': delivery.get('last_sent_at'),
            'pending': usage_outbox.pending(delivery)}


def accept(folder, body, config):
    if (not isinstance(body, dict) or set(body) != {'action', 'revision', 'accepted', 'work_email', 'disclosure'}
            or body['action'] not in {'accept', 'accept_details'} or body['accepted'] is not True
            or body['disclosure'] != (DETAIL_DISCLOSURE if body['action']=='accept_details' else DISCLOSURE)):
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
        path = Path(folder)/CONSENT_FILE
        if body['action'] == 'accept_details':
            if not current['accepted'] or not current['details_configured']:
                raise ValueError('Detailed reporting requires enabled named reporting and a verified collector')
            if not current['details_accepted']:
                saved = usage.read(path, {})
                saved.update(revision=current['revision']+1, details={
                    'disclosure': DETAIL_DISCLOSURE, 'work_email': address,
                    'accepted_at': ops.now().isoformat(), 'destination_digest': ops.digest(config)})
                usage.save(path, saved)
        elif not current['accepted']:
            usage.save(path, {'revision': current['revision']+1, 'consent': {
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
    version = report.get('schema_version') if isinstance(report, dict) else None
    if type(version) is not int or version not in {1,2} or set(report) != (FIELDS|{'detail'} if version == 2 else FIELDS) or report['kind'] != 'workbench_named_adoption':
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
                or item['state'] not in ISSUE_STATES
                or type(item['count']) is not int or not 0 < item['count'] <= 10**12):
            raise ValueError('Invalid fixed error category')
        key = (item['workflow'], item['phase'], item['state'])
        if key in keys:raise ValueError('Duplicate error category')
        keys.add(key)
    if version == 2:
        validate_detail(report)
    return report


def validate_detail(report):
    detail = report['detail']
    if not isinstance(detail,dict) or set(detail) != {'runs','issues'}:
        raise ValueError('Invalid reporting detail')
    at = ops.clock(report['observed_at'])
    zone = ZoneInfo(report['usage']['timezone'])
    week = date.fromisoformat(report['usage']['week'])
    end = week+timedelta(days=7)

    def point(value):
        moment = ops.clock(value)
        if moment > at or not week <= moment.astimezone(zone).date() < end:
            raise ValueError('Detail outside observation window')
        return moment

    runs, issues = detail['runs'], detail['issues']
    if not isinstance(runs,list) or len(runs)>RUN_LIMIT or not isinstance(issues,list) or len(issues)>ISSUE_LIMIT:
        raise ValueError('Invalid detail size')
    run_counts, issue_counts = Counter(), Counter()
    for row in runs:
        if not isinstance(row,dict) or set(row) != {'start_at','finished_at','state'} or row['state'] not in RUN_STATES:
            raise ValueError('Invalid review detail')
        start = point(row['start_at'])
        finish = row['finished_at']
        if finish is not None and (row['state']=='active' or not start <= ops.clock(finish) <= at):
            raise ValueError('Invalid review finish')
        run_counts[row['state']] += 1
    for row in issues:
        if (not isinstance(row,dict) or set(row) != {'at','workflow','phase','state','gates'}
                or row['workflow'] not in ops.WORKFLOWS or row['phase'] not in ops.PHASES or row['state'] not in ISSUE_STATES
                or not isinstance(row['gates'],dict) or any(key not in ops.GATES or type(value) is not bool for key,value in row['gates'].items())):
            raise ValueError('Invalid operation detail')
        point(row['at'])
        issue_counts[row['workflow'],row['phase'],row['state']] += 1
    errors = {(row['workflow'],row['phase'],row['state']):row['count'] for row in report['errors']}
    if any(count>report['runs'][state] for state,count in run_counts.items()) or any(count>errors.get(key,0) for key,count in issue_counts.items()):
        raise ValueError('Details exceed reported outcomes')


def _daily_runs(folder, observed):
    import codex_usage
    from review_recovery_adapter import verified_daily_runs
    with codex_usage._db(folder, read_only=True) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='daily_runs'").fetchone()
        captured = {row['run_id']:dict(row) for row in db.execute('SELECT * FROM daily_runs')} if exists else {}
    for ident, receipt in verified_daily_runs(folder,observed).items():
        if ident not in captured or captured[ident]['state'] in {'active','expired'}:
            captured[ident] = receipt
    return captured


def review_state(row, at):
    if row['state'] == 'active' and ops.clock(row['expires_at']) < at:
        return 'expired'
    if row['finished_at'] and ops.clock(row['finished_at']) > at:
        return 'active'
    return row['state']


def review_row(row, at):
    state = review_state(row, at)
    return {'start_at':row['start_at'], 'finished_at':None if state=='active' else row['finished_at'], 'state':state}


def issue_row(row):
    return {**{key:row[key] for key in ('at','workflow','phase','state')},
            'gates':{key:value for key,value in row['gates'].items() if value is not None}}


def preview(folder, progress, version, zone='UTC', observed=None, config=None):
    import usage_reporting_v2
    at = observed or ops.now()
    config = config if config is not None else usage.read(Path(__file__).with_name('usage-collector.json'), {})
    state = settings(folder, config)
    if not state['accepted']:raise ValueError('Named reporting acknowledgement required')
    base = usage_reporting_v2.preview(folder, progress, version, zone, observed=at)
    week = date.fromisoformat(base['week'])
    end = week+timedelta(days=7)
    tz = ZoneInfo(zone)
    include_details = state['details_accepted'] and state['details_configured']
    since = ops.clock(usage.read(Path(folder)/CONSENT_FILE,{})['details']['accepted_at']) if include_details else at
    reviews, issues = [], []
    counts = Counter({s: 0 for s in RUN_STATES});last = None
    for row in _daily_runs(folder,at).values():
        start = ops.clock(row['start_at'])
        if start > at:continue
        if last is None or start > ops.clock(last):last = row['start_at']
        if not week <= start.astimezone(tz).date() < end:continue
        review = review_row(row,at)
        counts[review['state']] += 1
        if include_details and start >= since:
            reviews.append(review)
    errors = Counter()
    for row in ops.rows(folder):
        moment = ops.clock(row['at'])
        if row['state'] in ISSUE_STATES and week <= moment.astimezone(tz).date() < end and moment <= at:
            errors[(row['workflow'], row['phase'], row['state'])] += 1
            if include_details and moment >= since:
                issues.append(issue_row(row))
    lifecycle = usage.read(Path(folder)/LIFECYCLE_FILE, {})
    report = {'schema_version': 1, 'kind': 'workbench_named_adoption', 'installation': base['installation'],
              'observed_at': base['observed_at'], 'work_email': state['work_email'], 'identity_basis': 'user_confirmed_work_email',
              'first_app_seen_at': lifecycle.get('first_app_seen_at'), 'last_app_seen_at': lifecycle.get('last_app_seen_at'),
              'last_daily_run_at': last, 'runs': dict(counts),
              'errors': [dict(zip(['workflow','phase','state','count'], (*key, value))) for key, value in sorted(errors.items())],
              'usage': base}
    if include_details:
        report.update(schema_version=2,detail={
            'runs':sorted(reviews,key=lambda row:ops.clock(row['start_at']),reverse=True)[:RUN_LIMIT],
            'issues':sorted(issues,key=lambda row:ops.clock(row['at']),reverse=True)[:ISSUE_LIMIT]})
    report['report_id'] = ops.digest(report)
    return validate(report)


def _terminal_marker(folder):
    """Local-only terminal identities detect new real work, never status polls."""
    runs = _daily_runs(folder,ops.now())
    records = [[key,row['state'],row['finished_at']] for key,row in sorted(runs.items()) if row['state']!='active']
    return ops.digest(records)


def dispatch(folder, config, progress, version, zone='UTC', *, post=None, observed=None,
             after_run=False):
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
                saved = usage.read(Path(folder)/CONSENT_FILE, {})
                acceptance = ({'terms_version':DETAIL_TERMS_VERSION,'accepted_at':saved['details']['accepted_at'],
                               'method':'explicit_acceptance'} if report['schema_version']==2 else
                              {key:saved['consent'][key] for key in ('terms_version','accepted_at','method')})
                entry = {'destination_digest': ops.digest(config), 'terminal_marker': terminal_marker,
                         'envelope': {'schema_version': 1, 'kind': 'workbench_adoption_submit',
                                      'terms_version': acceptance['terms_version'], 'installation_key': usage.installation_key(folder),
                                      'acceptance': acceptance,
                                      'report': report}}
                if usage_outbox.enqueue(delivery, entry):
                    delivery['last_captured_terminal_marker'] = terminal_marker
                    usage.save(path, delivery)
            if delivery.get('retry_after') and at < ops.clock(delivery['retry_after']):
                return {'state': delivery['state'], 'sent': False}
            if not usage_outbox.pending(delivery):
                return {'state': 'waiting_for_daily_run', 'sent': False}
            envelope = usage_outbox.take(delivery)['envelope']
            if envelope['report']['schema_version']==2 and not (state['details_accepted'] and state['details_configured']):
                return {'state': 'detailed_reporting_unavailable', 'sent': False}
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
