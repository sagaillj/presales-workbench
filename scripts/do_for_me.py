#!/usr/bin/env python3
"""Read and claim this installation’s private Workbench delegation queue."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import delegation_plan
from delegation_dispatch import batch_window
from dfy_runner import qualify, verified_settings
import delegation_queue as queue
from delegation_queue import entries, matches_rule, public, read, save, schedule, transition
from delegation_slack import record
from workbench_intros import capture, record_booking, record_intro_slack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('ready', 'list', 'claim', 'finish', 'block',
                                           'slack-intent', 'slack-verify', 'record-schedule', 'capture-intro',
                                           'calendar-intent', 'calendar-verify', 'verify-runner'))
    parser.add_argument('--run')
    parser.add_argument('--task')
    parser.add_argument('--only', action='append', help='Limit ready output to an exact dispatched task ID')
    parser.add_argument('--receipt', action='store_true', help='Return only the finish or block receipt')
    parser.add_argument('--reason')
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    if args.receipt and args.action not in {'finish', 'block'}:
        parser.error('--receipt applies only to finish and block')
    if args.only and args.action != 'ready':
        parser.error('--only applies to ready')
    folder = ROOT / 'workspace/personal'
    if args.action == 'verify-runner':
        identity = read(ROOT / 'workspace/profile.json', {}).get('identity', {})
        if identity.get('verified') is not True or not identity.get('email'):
            raise ValueError('Verify your own Workbench work account before testing the runner.')
        output = qualify(ROOT, folder, queue, identity['email'])
    elif args.action in {'ready', 'list'}:
        output = public(folder, read(folder / 'progress.json', {}))
        if args.action == 'ready':
            output['items'] = [row for row in output['items'] if row['status'] == 'queued' and (not args.only or row['task_id'] in args.only)]
            email = read(ROOT / 'workspace/profile.json', {}).get('identity', {}).get('email')
            if not args.only and email and verified_settings(ROOT, folder, email):
                now = datetime.now(timezone.utc)
                deadline = batch_window(output['items'], now=now)['next_at']
                if deadline and datetime.fromisoformat(deadline) > now:
                    output['items'] = []
                    output['coalescing_until'] = deadline
            output['parallel'] = delegation_plan.plan(entries(folder)['items'],
                                                     [row['task_id'] for row in output['items']])
    elif args.action == 'record-schedule':
        evidence = json.loads(args.evidence.read_text())
        if (not isinstance(evidence, dict) or set(evidence) != {'native_id', 'rrule', 'timezone', 'authorization_reference'}
                or not matches_rule(evidence['rrule']) or not evidence['authorization_reference']):
            raise ValueError('Record the verified native schedule and its authorization.')
        output = schedule(folder, receipt=evidence)
        if not output:
            raise ValueError('The active job does not match this installation and cadence.')
        save(folder / 'delegation-schedule.json', evidence)
    elif args.action == 'capture-intro':
        if not args.evidence:
            parser.error('--evidence is required')
        output = capture(folder, json.loads(args.evidence.read_text()), read(ROOT / 'workspace/profile.json', {}))
    elif not args.task or not args.run:
        parser.error('--task and --run are required')
    elif args.action.startswith('slack-'):
        approval = entries(folder)['items'].get(args.task, {}).get('approval') or {}
        handler = record_intro_slack if approval.get('type') == 'calendar_invite' else record
        output = handler(folder, args.task, args.run, args.action, json.loads(args.evidence.read_text()) if args.evidence else None)
    elif args.action.startswith('calendar-'):
        output = record_booking(folder, args.task, args.run, args.action.removeprefix('calendar-'),
                                json.loads(args.evidence.read_text()) if args.evidence else None)
    else:
        output = transition(folder, args.task, args.action, run=args.run, reason=args.reason)
    if args.receipt:
        receipt = {key: output[key] for key in ('task_id', 'run', 'status', 'finished_at')}
        receipt['reason'] = output['reason'] if output['status'] == 'blocked' else None
        print(json.dumps(receipt, ensure_ascii=False, separators=(',', ':')))
    else:
        print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, AttributeError) as error:
        raise SystemExit(str(error)) from error
