"""Private local enrollment, counts and optional review sync."""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import getpass
import json
from pathlib import Path
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app'))
import backend_metrics
import signal_examples
import weekly_review as review
import weekly_sync


def counts(scope):
    """Keep unknowns distinct. Never turn a sample into a rollout decision."""
    review.require(scope.reviewer and scope.active)
    groups = defaultdict(Counter)
    with review.locked(scope) as data:
        for offset in range(8):
            monday = (date.fromisoformat(scope.due)-timedelta(weeks=offset)).isoformat()
            week = data['weeks'].get(monday,{})
            if not week.get('votes'):
                continue
            for row in review.sample(scope,data,week,monday):
                rating = week.get('ratings',{}).get(row['id'])
                if rating is None:
                    continue
                detail = signal_examples.describe(row['facts'])
                review.require(rating in review.RATINGS[detail['decision']])
                groups[row['role'],detail['category'],row['version'],detail['decision']][rating] += 1
        scope.current()
    return {'weeks':8, 'through_week':scope.due, 'rated_examples':[
        dict(role=role, category=category, version=version, decision=decision, counts=values)
        for (role,category,version,decision),values in sorted(groups.items())]}


def run(root, args):
    if args.action == 'sync':
        return weekly_sync.sync(root)
    scope = review.Scope(root, None, review.clock())
    if args.action == 'counts':
        return counts(scope)
    if args.action == 'enroll':
        review.require(sys.stdin.isatty())
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            key = getpass.getpass('Private review key (hidden): ')
        scope.enroll(key,args.access)
        return {'enrolled':args.access, 'sharing':False}
    with review.locked(scope) as data:
        return dict(active=scope.active, reviewer=scope.reviewer, enrolled=bool(scope.key),
                    sharing=review.sharing(scope, data), week=scope.due,
                    sync_issue=bool(scope.key and data['weeks'].get(scope.due,{}).get('sync_issue')))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action',required=True)
    for name in ('status','counts','sync'):
        sub.add_parser(name)
    sub.add_parser('enroll').add_argument('access',choices=['pull','submit'])
    args = parser.parse_args()
    try:
        with backend_metrics.cli(ROOT/'workspace/personal','weekly-review'):
            result = run(ROOT,args)
            print(json.dumps(result,indent=2))
            return int(result.get('state') == 'unavailable')
    except FileExistsError:
        print('An access file already exists. Review it privately before re-enrollment.',file=sys.stderr)
    except review.ERRORS + (EOFError, getpass.GetPassWarning):
        print('Check the verified personal profile, local pilot, access and private terminal.',file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
