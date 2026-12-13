#!/usr/bin/env python3
"""Read private hourly receipts and attributable daily usage for a bounded week."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app'))
from communication_receipt import totals
from orientation import local_polling
ZONE = ZoneInfo('America/New_York')


def load(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def meter(costs):
    observed = [cost for cost in costs if type(cost) in (int, float) and cost >= 0]
    return {'observed_usd': round(sum(observed), 6) if observed else None,
            'measured': len(observed), 'unmeasured': len(costs) - len(observed)}


def daily_usage(folder, days, zone=ZONE):
    path = folder/'codex-usage.sqlite3'
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        window = ' '.join([
            "SELECT r.run_id,r.start_at,r.state,",
            "(SELECT SUM(d.value) FROM daily_native_deltas d WHERE d.run_id=r.run_id",
            "AND d.field='native_usd_micros') AS cost,",
            "(SELECT SUM(t.total_tokens) FROM daily_tokens t WHERE t.run_id=r.run_id) AS tokens",
            "FROM daily_runs r WHERE julianday(r.start_at)>=julianday(?) AND julianday(r.start_at)<julianday(?)",
        ])
        lower = datetime.combine(min(days), datetime.min.time(), zone)
        upper = datetime.combine(max(days) + timedelta(days=1), datetime.min.time(), zone)
        try:
            rows = db.execute(window, (lower.isoformat(), upper.isoformat())).fetchall()
        except sqlite3.OperationalError as error:
            if str(error).startswith('no such table'):
                return []
            raise
    results = []
    for row in rows:
        started = datetime.fromisoformat(row['start_at'].replace('Z', '+00:00')).astimezone(zone)
        if started.date() not in days:
            continue
        evening_candidate = not row['run_id'].startswith('manual-') and (
            'evening' in row['run_id'] or (17 * 60 + 25 <= started.hour * 60 + started.minute <= 18 * 60 + 30))
        results.append({'run_id': row['run_id'], 'date': started.date().isoformat(), 'state': row['state'],
                        'evening_candidate': evening_candidate, 'tokens': row['tokens'],
                        'observed_usd': row['cost']/1e6 if row['cost'] is not None else None})
    return results


def report_costs(rows):
    """Aggregate one total per attempt, without recounting its nested lanes."""
    turns = unknown = unpriced = missing_tokens = 0
    native, estimated, counters = 0.0, 0.0, Counter()
    for row in rows:
        while isinstance(row, dict) and row:
            usage = row.get('totals') or totals(row)
            count = usage.get('model_turns', 0)
            turns += count
            unknown += usage.get('unknown_cost_turns', count if usage.get('reported_cost_usd') is None else 0)
            unpriced += usage.get('unpriced_turns', count if usage.get('estimated_api_usd') is None else 0)
            native += usage.get('known_reported_cost_usd',usage.get('reported_cost_usd')) or 0
            estimated += usage.get('known_estimated_api_usd',usage.get('estimated_api_usd')) or 0
            if isinstance(usage.get('tokens'), dict):
                counters.update(usage['tokens'])
            elif count:
                missing_tokens += 1
            row = row.get('prior_attempt')
    return {'model_turns':turns, 'unknown_cost_turns':unknown, 'unpriced_turns':unpriced,
            'known_reported_cost_usd':round(native,7), 'known_estimated_api_usd':round(estimated,7),
            'reported_cost_usd':None if unknown else round(native,7),
            'estimated_api_usd':None if unpriced else round(estimated,7),
            'tokens':None if missing_tokens else dict(counters), 'known_tokens':dict(counters),
            'attempts_missing_tokens':missing_tokens}


def slot_rows(roots, days, lane):
    # Local date and time are encoded by the runner using the authorized IANA zone.
    for day in sorted(days):
        files = {p.name:p for root in reversed(roots) for p in (root/lane/day.isoformat()).glob('*.json')}
        for path in files.values():
            yield load(path)


def week(folder, start, end):
    days = {start+timedelta(days=k) for k in range((end-start).days+1)
            if (start+timedelta(days=k)).weekday() < 5}
    if not days:
        raise ValueError('Select a window containing weekdays.')
    # The starter writes personal activity under workspace/personal. Keep
    # workspace-level receipts readable across upgrades, and leave the
    # standalone data/deal-workbench layout and its proof root untouched.
    roots = [folder]
    if folder.name == 'workspace' and (folder/'personal').is_dir():
        roots.insert(0, folder/'personal')
    profile = load(folder/'profile.json')
    settings = profile.get('schedules', {})
    zone = ZONE
    if settings.get('timezone_verified') is True:
        try:
            zone = ZoneInfo(settings['timezone'])
        except (KeyError, TypeError, ValueError):
            raise ValueError('Verify the schedule time zone before comparing daily runs.') from None
    manager = profile.get('edition', {}).get('edition') == 'manager'
    preferences = next((p for p in (root/'operating-preferences.json' for root in roots)
                        if p.is_file()), folder/'operating-preferences.json')
    light = settings.get('light', {})
    polling = local_polling(profile)
    native_light = any(isinstance(job,dict) and job.get('kind') == 'light' and job.get('native_id')
                       for job in settings.get('jobs', []) + settings.get('previous_jobs', []))
    if polling.get('enabled'):
        schedule = polling['times']
    elif light.get('enabled') is False or settings.get('enabled') is False or light.get('local_polling') is True:
        schedule = []
    elif manager and not native_light:
        from manager_hourly import enabled_profile, TIMES
        owner = (profile.get('identity',{}).get('email') or '').casefold()
        schedule = list(TIMES) if enabled_profile(profile, owner) else []
    elif light.get('enabled') is True and 'local_times' in light:
        schedule = light['local_times']
    else:
        schedule = load(preferences).get('daytime_communications_review', {}).get('times', [])
    hourly_slots = list(slot_rows(roots, days, 'hourly-comms'))
    slack_slots = list(slot_rows(roots, days, 'slack-polls'))
    intake = list(slot_rows(roots, days, 'deal-intake-usage'))
    # Preserve historical cost even when an owner has changed their schedule.
    legacy = list(slot_rows(roots, days, 'five-minute-slack'))
    receipts, missing, gaps = [], [], []
    latest, calendar_gaps = {}, []
    call_cost, communication_cost, manager_cost = [], [], []
    luna_cost, luna_totals, comparisons, samples = [], Counter(), Counter(), {}
    manager_outcomes = Counter()
    for day in sorted(days):
        # Prefer the current slot even when incomplete. An older duplicate
        # must not turn a missing or partial observation into a finished one.
        slack_paths = {p.name: p for root in reversed(roots)
                       for p in (root/'five-minute-slack'/day.isoformat()).glob('*.json')}
        for path in sorted(slack_paths.values(), key=lambda p: p.name):
            row = load(path)
            luna_totals['slots'] += 1
            luna_totals['partial_slots'] += row.get('state') != 'checked'
            luna_totals['messages_screened'] += row.get('screened', 0)
            if row.get('model_started') is True:
                luna_cost.append(row.get('reported_cost_usd'))
                for name in ('inputTokens', 'cachedInputTokens', 'outputTokens', 'totalTokens'):
                    luna_totals[name] += (row.get('tokens') or {}).get(name, 0)
        for clock in schedule:
            relative = Path('hourly-comms')/day.isoformat()/(clock.replace(':', '')+'.json')
            row = next((load(root/relative) for root in roots if (root/relative).is_file()), {})
            if not row or not row.get('finished_at'):
                missing.append(f'{day.isoformat()} {clock}')
                continue
            receipts.append(row)
            if (row.get('state') in ('blocked', 'partial', 'failed') or row.get('gap')
                    or 'unavailable' in (row.get('sources') or {}).values()
                    or (row.get('manager_one_on_ones') or {}).get('state') in ('pending', 'partial')):
                gaps.append(f'{day.isoformat()} {clock}')
            if row.get('model_started') is True:
                communication_cost.append(row.get('reported_cost_usd'))
            comparison = row.get('luna_comparison') or {}
            for key in ('reviewed', 'pending', 'not_classified'):
                comparisons[key] += comparison.get(key, 0)
            for sample in comparison.get('samples', []):
                samples.setdefault(sample['fingerprint'], sample)
            lane = row.get('call_review') or {}
            if lane.get('attempted'):
                call_cost.append(lane.get('reported_cost_usd'))
            one_on_ones = row.get('manager_one_on_ones') or {}
            if one_on_ones:
                manager_outcomes[one_on_ones.get('state', 'unknown')] += 1
                manager_outcomes['filed'] += one_on_ones.get('filed', 0)
                if one_on_ones.get('turn'):
                    manager_cost.append(one_on_ones.get('reported_cost_usd'))
            calendar = row.get('calendar') or {}
            if not manager and calendar and calendar.get('state') not in ('checked','disabled'):
                calendar_gaps.append(f'{day.isoformat()} {clock}')
            for status in ('ready', 'pending', 'settled'):
                for record in calendar.get(status, []):
                    key = (record['calendar_id'], record['start'])
                    prior = latest.get(key, {})
                    if (prior.get('state') == 'verified_hourly' and
                            prior.get('fingerprint') == record.get('fingerprint') and
                            (status == 'settled' or record.get('reason') == 'logged_fields_pending')):
                        continue
                    latest[key] = {**record, 'state': status, 'slot': f'{day.isoformat()} {clock}'}
            for record in lane.get('verified', []):
                key = (record['calendar_id'], record['start'])
                latest[key] = {**record, 'state': 'verified_hourly', 'slot': f'{day.isoformat()} {clock}'}
    proofs = load(folder.parent/'call-audit-incremental/source-results.json').get('results', {})
    for record in latest.values():
        proof = proofs.get(record.get('meeting_id'), {})
        if (record['state'] in ('ready', 'pending') and record.get('fingerprint')
                and proof.get('fingerprint') == record['fingerprint']
                and proof.get('outcome') == 'excluded'
                and isinstance(proof.get('reason'), str) and proof['reason'].strip()
                and proof.get('calendar_id') == record['calendar_id']):
            record.update(state='excluded_after_observation', reason=proof['reason'])
        elif (record['state'] in ('ready', 'pending') and record.get('fingerprint')
                and proof.get('fingerprint') == record['fingerprint']
                and proof.get('calendar_id') == record['calendar_id']
                and proof.get('outcome') == 'verified' and proof.get('call_id') and proof.get('deal_id')):
            record.update(state='verified_after_observation', call_id=proof['call_id'], deal_id=proof['deal_id'])
    by_run = {row['run_id']: row for root in reversed(roots) for row in daily_usage(root, days, zone)}
    daily = sorted(by_run.values(), key=lambda item: (item['date'], item['run_id']))
    evening = [row for row in daily if row['evening_candidate']]
    return {
        'from': start.isoformat(), 'through': end.isoformat(), 'timezone':str(zone),
        'schedule_times':schedule, 'local_polling':bool(polling.get('enabled')),
        'hourly_totals':report_costs(hourly_slots),
        'slack_polls':{**report_costs(slack_slots), 'slots':len(slack_slots),
                       'partial_slots':sum(bool(not row.get('finished_at') or row.get('gap')
                                           or row.get('state') in ('partial','failed','blocked')) for row in slack_slots)},
        'deal_intake':report_costs(intake),
        'daytime_totals':report_costs(hourly_slots+slack_slots+intake+legacy),
        'expected_hourly_slots': len(days)*len(schedule), 'finished_hourly_slots': len(receipts),
        'missing_hourly_slots': missing, 'hourly_coverage_gaps': gaps, 'calendar_coverage_gaps': calendar_gaps,
        'hourly_communications': meter(communication_cost), 'hourly_calls': meter(call_cost),
        'luna_slack': {**meter(luna_cost), **dict(luna_totals)},
        'independent_slack_comparison': {
            'unique_sol_actionable': len(samples),
            'luna_observed': sum(sample['observed'] for sample in samples.values()),
            'luna_flagged': sum(sample['flagged'] for sample in samples.values()),
            'luna_previewed': sum(sample['previewed'] for sample in samples.values()),
            **dict(comparisons),
        },
        'manager_one_on_ones': {**meter(manager_cost), 'outcomes': dict(manager_outcomes)},
        'daily_evening_candidates': meter([row['observed_usd'] for row in evening]),
        'daily_runs': daily, 'call_dispositions': dict(Counter(row['state'] for row in latest.values())),
        'calls_to_reconcile': [row for row in latest.values() if row['state'] in ('ready', 'pending', 'verified_after_observation')],
        'basis': 'Daytime totals count each recorded model attempt once, including retries and nested lanes. Per-lane meters overlap these totals. Provider observations and API estimates are separate. Schedule comparisons use current profile settings. Daily observations may cover only part of a run. Connector credits and missing intervals excluded. Confirm evening candidates and later CALL outcomes against the exact review receipts.',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from', dest='start', type=date.fromisoformat, required=True)
    parser.add_argument('--through', type=date.fromisoformat, required=True)
    args = parser.parse_args()
    folder = ROOT/'workspace' if (ROOT/'workbench.py').is_file() else ROOT/'data/deal-workbench'
    print(json.dumps(week(folder, args.start, args.through), indent=2))
