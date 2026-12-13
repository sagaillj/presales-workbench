#!/usr/bin/env python3
"""Run synthetic review regressions and optionally compare saved decision sets offline."""
import argparse
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'app'), str(ROOT/'scripts'), str(ROOT)]
import review_evals
from hourly_review import api_estimate
from automation_costs import RATE_SOURCE

GROUPS = {
    'ic': ('test_deal_assignment_fast','test_hourly_calendar_cards'),
    'manager': ('test_manager_team_review','test_manager_integrity','test_manager_hourly'),
    'both': ('test_communications_polling','test_crm_delta','test_deal_signals',
             'test_hourly_context','test_adaptive_reads'),
    'recovery': ('test_review_context','test_review_routing','test_run_metrics','test_review_audit'),
}
SUITE = ROOT/'app/operation-eval-cases.json'


def fixtures():
    result = {}
    for name, modules in GROUPS.items():
        tests = unittest.defaultTestLoader.loadTestsFromNames(modules)
        run = unittest.TestResult()
        tests.run(run)
        result[name] = {'tests':run.testsRun, 'skipped':len(run.skipped),
                        'failed':[test.id() for test,_ in run.failures+run.errors],
                        'passed':bool(run.testsRun and run.wasSuccessful() and not run.skipped)}
    return result


def grade(suite, data, label):
    """Reuse the release evaluator without updating any installation's saved result."""
    metadata = {}
    if isinstance(data,dict) and 'candidate' in data:
        if set(data)-{'candidate','model','effort','usage'}:
            raise ValueError('Unsupported comparison fields')
        metadata,data = data,data['candidate']
    evaluated = review_evals.evaluate(suite,data,candidate_label=label)
    result = {key:evaluated[key] for key in ('suite_digest','candidate_digest','passed','total',
                                             'critical_failures','promotion_allowed')}
    result['failed_cases'] = [item['id'] for item in evaluated['cases'] if not item['passed']]
    model, effort, tokens = [metadata.get(key) for key in ('model','effort','usage')]
    amount = None
    if (isinstance(model,str) and effort in ('minimal','low','medium','high','xhigh')
            and isinstance(tokens,dict) and type(tokens.get('inputTokens')) is int and tokens['inputTokens']>0
            and type(tokens.get('outputTokens')) is int and tokens['outputTokens']>0):
        amount = api_estimate(model,tokens,precision=8)
    result['estimated_standard_usd'] = amount
    if amount is not None:
        result.update(model=model,effort=effort)
    return result


def report(paths):
    suite = review_evals.load_suite(SUITE)
    decisions = {}
    for role,path in paths.items():
        if path:
            if path.stat().st_size > 1_000_000:
                raise ValueError('Oversize decision file')
            label = 'release_candidate' if role=='baseline' else 'prompt_regression'
            decisions[role] = grade(suite,json.loads(path.read_text()),label)
    checks = fixtures()
    ok = (all(row['passed'] for row in checks.values()) and
          all(row['promotion_allowed'] for row in decisions.values()))
    delta = None
    if ok and set(decisions)=={'baseline','shadow'}:
        before,after = [decisions[key]['estimated_standard_usd'] for key in ('baseline','shadow')]
        if before is not None and after is not None:
            delta = round(before-after,8)
    return {'passed':ok,'regressions':checks,'decision_sets':decisions,
            'baseline_minus_shadow_estimated_usd':delta,'rate_source':RATE_SOURCE,
            'scope':'Local fixtures and supplied decisions only. No model invocation, billing evidence or model change.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--shadow',type=Path)
    args = parser.parse_args()
    if args.shadow and not args.baseline:
        parser.error('Supply --baseline when comparing a shadow decision set.')
    try:
        result = report(vars(args))
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
        parser.error('Cannot verify the local decision files. Check the offline comparison format.')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':
    sys.exit(main())
