#!/usr/bin/env python3
"""Read and claim this installation’s private Workbench delegation queue."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from delegation_queue import matches_rule, public, read, save, schedule, transition
from delegation_slack import record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('ready', 'list', 'claim', 'finish', 'block',
                                           'slack-intent', 'slack-verify', 'record-schedule'))
    parser.add_argument('--run')
    parser.add_argument('--task')
    parser.add_argument('--reason')
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    folder = ROOT / 'workspace/personal'
    if args.action in {'ready', 'list'}:
        output = public(folder, read(folder / 'progress.json', {}))
        if args.action == 'ready':
            output['items'] = [row for row in output['items'] if row['status'] == 'queued']
    elif args.action == 'record-schedule':
        evidence = json.loads(args.evidence.read_text())
        if (not isinstance(evidence, dict) or set(evidence) != {'native_id', 'rrule', 'timezone', 'authorization_reference'}
                or not matches_rule(evidence['rrule']) or not evidence['authorization_reference']):
            raise ValueError('Record the verified native schedule and its authorization.')
        output = schedule(folder, receipt=evidence)
        if not output:
            raise ValueError('The active job does not match this installation and cadence.')
        save(folder / 'delegation-schedule.json', evidence)
    elif not args.task or not args.run:
        parser.error('--task and --run are required')
    elif args.action.startswith('slack-'):
        output = record(folder, args.task, args.run, args.action, json.loads(args.evidence.read_text()))
    else:
        output = transition(folder, args.task, args.action, run=args.run, reason=args.reason)
    print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, AttributeError) as error:
        raise SystemExit(str(error)) from error
