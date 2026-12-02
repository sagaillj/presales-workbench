"""Schema 2: aggregate daily-review provider observations, never local private detail.

This contract does not activate reporting. Native provider USD, billed USD,
estimated credits and observed debits have separate fields and denominators.
Provider token observations may overlap operation receipts; never add the two.
"""
from datetime import date, timedelta
import re
from zoneinfo import ZoneInfo
import operations

SCHEMA = 2
TERMS_VERSION = '2026-12-01.2'
DISCLOSURE = {'terms_version': TERMS_VERSION, 'recipient_binding': 'fixed_workbench_maintainer',
              'usage_schema': SCHEMA, 'provider_scope': 'daily_review_runs_weekly_aggregates'}
TERMS_TEXT = ('Automatic aggregate usage reporting sends the fixed Workbench maintainer a pseudonymous installation identifier, '
              'release version, local week/time zone, user-reported task counts, estimated savings ranges, operation outcomes and exposed usage measurements. '
              'Schema 2 reports only verified Workbench daily review runs: weekly token deltas and cache/reasoning subsets, aggregate daily run/chat/event/source coverage, '
              'and provider usage changes whose complete observation interval lies within one daily run and the reported week. '
              'Onboarding, manual setup, unrelated chat activity and lifetime usage are excluded. Expiring heartbeat and terminal bounds prevent interrupted runs extending indefinitely. '
              'Native USD is provider dollar usage, not an invoice or billed charge. '
              'Estimated USD and credits remain estimates, separate from actual billed USD and observed credit debits; unsupported values remain unknown. '
              'Provider and operation observations can overlap and must not be added. Chat/thread/event IDs, prompts, messages, tool arguments, customer records, '
              'credentials, lifetime usage snapshots, account identity, account allowance and credit balances are excluded. '
              'Reports run automatically at the existing hourly limit after explicit acceptance. Acceptance does not authorize source access, external business writes, '
              'a new assistant schedule, or publication of private records. Stable Workbench software updates run during existing daily reviews after acceptance, '
              'preserving private records and stopping for conflicts or unverified releases. Earlier schema 1 consent remains separate.')
BASE_FIELDS = {'schema_version', 'kind', 'installation', 'week', 'timezone', 'observed_at', 'version',
               'tasks_completed_user_reported', 'hours_saved_estimated_low', 'hours_saved_estimated_high',
               'hours_saved_measured', 'operations', 'failed_operations', 'partial_operations', 'metrics',
               'measurement_basis', 'report_id'}
TOKEN_FIELDS = {'input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens',
                'total_tokens', 'cache_write_input_tokens'}
MONEY_FIELDS = {'native_usd_micros', 'estimated_usd_micros', 'estimated_credits_micros',
                'billed_usd_micros', 'observed_credit_debits_micros'}
OBSERVED_FIELDS = {'native_usd_micros', 'estimated_usd_micros', 'estimated_credits_micros'}
COVERAGE_FIELDS = {'daily_runs', 'bound_chats', 'token_chats', 'token_events', 'source_chats_checked',
                   'source_chats_current', 'source_pending_bytes', 'native_windows',
                   'last_token_event_at', 'last_source_checked_at'}
PROVIDER_FIELDS = {'scope', 'tokens', 'coverage'} | MONEY_FIELDS


def _exact(value, fields):
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError('Invalid aggregate schema')


def _count(value, nullable=False):
    return value is None and nullable or type(value) is int and 0 <= value <= 10**12


def _signed(report):
    return operations.digest({k: v for k, v in report.items() if k != 'report_id'})


def codex_aggregate(snapshot, *, week, zone, observed_at):
    """Strict outgoing whitelist. IDs, source text and account/lifetime data drop here."""
    if (not isinstance(snapshot, dict) or snapshot.get('scope') != 'daily_review_runs'
            or snapshot.get('week') != week or snapshot.get('zone') != zone):
        raise ValueError('Provider observation week does not match the report')
    coverage = snapshot.get('observation_coverage', {})
    events = snapshot.get('token_events', 0)
    source = snapshot.get('source_checks', [])
    result = {
        'scope': 'daily_review_runs_week',
        'tokens': {k: snapshot.get('tokens', {}).get(k) if events else None for k in TOKEN_FIELDS},
        'coverage': {
            'daily_runs': snapshot.get('daily_runs', 0), 'bound_chats': snapshot.get('bound_threads', 0),
            'token_chats': snapshot.get('token_reporting_threads', 0), 'token_events': events,
            'source_chats_checked': len({r['thread_id'] for r in source if r.get('last_checked_at')}),
            'source_chats_current': len({r['thread_id'] for r in source if r.get('state') == 'current'}),
            'source_pending_bytes': snapshot.get('source_pending_bytes', 0),
            'native_windows': {k: {field: coverage.get(k, {}).get(field, 0)
                                   for field in ('intervals', 'threads', 'excluded_boundary_intervals')}
                               for k in OBSERVED_FIELDS},
            'last_token_event_at': snapshot.get('last_token_event_at'),
            'last_source_checked_at': snapshot.get('last_source_checked_at')},
        **{k: snapshot.get('observed_window_deltas', {}).get(k) for k in OBSERVED_FIELDS},
        'billed_usd_micros': None, 'observed_credit_debits_micros': None}
    validate_provider(result, week=week, zone=zone, observed_at=observed_at)
    return result


def validate_provider(provider, *, week, zone, observed_at):
    _exact(provider, PROVIDER_FIELDS)
    if provider['scope'] != 'daily_review_runs_week':
        raise ValueError('Unsupported provider observation scope')
    _exact(provider['tokens'], TOKEN_FIELDS)
    coverage = provider['coverage']
    _exact(coverage, COVERAGE_FIELDS)
    for key in COVERAGE_FIELDS - {'native_windows', 'last_token_event_at', 'last_source_checked_at'}:
        if not _count(coverage[key]):
            raise ValueError('Invalid provider coverage')
    bound = coverage['bound_chats']
    if not (bound <= coverage['daily_runs'] and coverage['token_chats'] <= min(bound, coverage['token_events'])
            and coverage['source_chats_current'] <= coverage['source_chats_checked'] <= bound
            and bool(coverage['token_chats']) == bool(coverage['token_events'])):
        raise ValueError('Inconsistent provider coverage')
    tokens = provider['tokens']
    for value in tokens.values():
        if not _count(value, nullable=True) or (value is None) != (coverage['token_events'] == 0):
            raise ValueError('Unknown tokens cannot become zero')
    if coverage['token_events']:
        if (tokens['total_tokens'] != tokens['input_tokens'] + tokens['output_tokens']
                or tokens['cached_input_tokens'] > tokens['input_tokens']
                or tokens['cache_write_input_tokens'] > tokens['input_tokens']
                or tokens['reasoning_output_tokens'] > tokens['output_tokens']):
            raise ValueError('Token subsets cannot inflate totals')
    _exact(coverage['native_windows'], OBSERVED_FIELDS)
    for key in MONEY_FIELDS:
        if not _count(provider[key], nullable=True):
            raise ValueError('Invalid provider usage amount')
        if key in OBSERVED_FIELDS:
            window = coverage['native_windows'][key]
            _exact(window, {'intervals', 'threads', 'excluded_boundary_intervals'})
            if (not all(_count(v) for v in window.values())
                    or window['threads'] > min(bound, window['intervals'])
                    or bool(window['threads']) != bool(window['intervals'])
                    or (provider[key] is None) != (window['intervals'] == 0)):
                raise ValueError('Invalid provider observation windows')
        elif provider[key] is not None:
            raise ValueError('No billed USD or observed debit source is supported')
    at = operations.clock(observed_at)
    for key in ('last_token_event_at', 'last_source_checked_at'):
        if coverage[key] is not None and operations.clock(coverage[key]) > at:
            raise ValueError('Provider freshness cannot follow report observation')
    return provider


def validate(report):
    _exact(report, BASE_FIELDS | {'providers'})
    if report['schema_version'] != SCHEMA or type(report['schema_version']) is not int or report['kind'] != 'workbench_aggregate_usage':
        raise ValueError('Unsupported aggregate schema')
    if (not isinstance(report['installation'], str) or not operations.HASH.fullmatch(report['installation'])
            or report['report_id'] != _signed(report)):
        raise ValueError('Invalid report identity or digest')
    if not isinstance(report['version'], str) or not re.fullmatch(r'(?:unknown|\d{1,8}\.\d{1,8}\.\d{1,8})', report['version']):
        raise ValueError('Invalid release version')
    week = date.fromisoformat(report['week'])
    at, zone = operations.clock(report['observed_at']), ZoneInfo(report['timezone'])
    if week.weekday() or not week <= at.astimezone(zone).date() < week + timedelta(days=7) or at > operations.now() + timedelta(seconds=5):
        raise ValueError('Invalid snapshot observation window')
    if report['hours_saved_measured'] is not None or report['measurement_basis'] != 'local_observations_and_user_reported_completions_v2':
        raise ValueError('Unsupported measurement basis')
    for key in ('tasks_completed_user_reported', 'operations', 'failed_operations', 'partial_operations'):
        if not _count(report[key]):
            raise ValueError('Invalid aggregate count')
    for key in ('hours_saved_estimated_low', 'hours_saved_estimated_high'):
        if report[key] is None or not operations.number(report[key]):
            raise ValueError('Invalid savings range')
    if report['hours_saved_estimated_low'] > report['hours_saved_estimated_high'] or report['failed_operations'] + report['partial_operations'] > report['operations']:
        raise ValueError('Inconsistent aggregate range')
    _exact(report['metrics'], operations.METRICS)
    for key, metric in report['metrics'].items():
        _exact(metric, {'known_total', 'observed_attempts', 'eligible_attempts'})
        if not operations.number(metric['known_total'], key in operations.COUNTERS):
            raise ValueError('Invalid operation measurement')
        if (not _count(metric['observed_attempts']) or not _count(metric['eligible_attempts'])
                or not 0 <= metric['observed_attempts'] <= metric['eligible_attempts'] == report['operations']
                or (metric['known_total'] is None) != (metric['observed_attempts'] == 0)):
            raise ValueError('Invalid operation measurement coverage')
    _exact(report['providers'], {'codex'})
    validate_provider(report['providers']['codex'], week=report['week'], zone=report['timezone'], observed_at=report['observed_at'])
    return report


def build(base, snapshot):
    """Enrich a freshly built v1 base without mixing provider/operation totals."""
    if not isinstance(base, dict) or set(base) != BASE_FIELDS or base.get('schema_version') != 1:
        raise ValueError('A valid v1 aggregate base is required')
    report = {**base, 'schema_version': SCHEMA,
              'measurement_basis': 'local_observations_and_user_reported_completions_v2',
              'providers': {'codex': codex_aggregate(snapshot, week=base['week'], zone=base['timezone'], observed_at=base['observed_at'])}}
    report['report_id'] = _signed(report)
    return validate(report)


def base_equivalent(report):
    """Canonical base for same-time v1/v2 enrichment conflict checks."""
    result = {k: v for k, v in report.items() if k not in {'providers', 'report_id'}}
    result.update(schema_version=1, measurement_basis='local_observations_and_user_reported_completions_v1')
    return operations.digest(result)


def summarize(selected):
    """Latest received reports only; v1 installations never enter provider coverage."""
    represented = [r['providers']['codex'] for r in selected if r.get('schema_version') == SCHEMA]
    result = {'provider': 'codex', 'scope': 'daily_review_runs_week',
              'reporting_installations': len(represented), 'fleet_reporting_installations': len(selected),
              'tokens': {}, 'amounts': {}, 'coverage': {},
              'basis': 'Latest snapshot per installation/week only. Bound chat/event counts are reported observations, not people or complete account coverage. Provider tokens may overlap operation receipts; do not add them. Native USD is provider usage, not a billed charge. Estimated credits are not observed debits.'}
    for key in TOKEN_FIELDS:
        known = [r['tokens'][key] for r in represented if r['tokens'][key] is not None]
        result['tokens'][key] = {'known_total': sum(known) if known else None, 'reporting_installations': len(known)}
    for key in MONEY_FIELDS:
        known = [r[key] for r in represented if r[key] is not None]
        result['amounts'][key] = {'known_total': sum(known) if known else None, 'reporting_installations': len(known)}
    for key in COVERAGE_FIELDS - {'native_windows', 'last_token_event_at', 'last_source_checked_at'}:
        result['coverage'][key] = sum(r['coverage'][key] for r in represented)
    result['coverage']['native_windows'] = {key: {field: sum(r['coverage']['native_windows'][key][field] for r in represented)
                                                  for field in ('intervals', 'threads', 'excluded_boundary_intervals')}
                                            for key in OBSERVED_FIELDS}
    for key in ('last_token_event_at', 'last_source_checked_at'):
        result['coverage'][key] = max((r['coverage'][key] for r in represented if r['coverage'][key]), default=None)
    return result
