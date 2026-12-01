#!/usr/bin/env python3
"""Record local body-free recovery receipts or prepare an unsent diagnostics report."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from review_recovery import (begin_delivery, diagnose, finish_delivery, load_registry,
    prepare_report_intent, record_attempt, sanitized_report, save_registry)


def read(path):
    return json.loads(Path(path).read_text())


def output(value, path=None):
    serialized = json.dumps(value, indent=2) + '\n'
    if path:
        destination = Path(path)
        if destination.is_symlink():
            raise ValueError('Output symlinks are not supported')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=destination.parent, delete=False) as stream:
            stream.write(serialized)
            temporary = stream.name
        os.replace(temporary, destination)
    else:
        print(serialized, end='')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, default=ROOT / 'workspace/personal/review-recovery.json')
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('record', 'delivery-start', 'delivery-finish'):
        sub.add_parser(name).add_argument('--input', required=True, type=Path)
    sub.add_parser('status')
    sub.add_parser('diagnose').add_argument('--fingerprint', required=True)
    export = sub.add_parser('export')
    export.add_argument('--output', type=Path)
    intent = sub.add_parser('report-intent')
    intent.add_argument('--channel', choices=('email', 'github_note', 'pull_request'), default='email')
    intent.add_argument('--enable-reporting', action='store_true', help='One-off preference only; never a send grant')
    intent.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if getattr(args, 'output', None) and args.output.resolve() == args.state.resolve():
        raise ValueError('A report cannot overwrite its recovery registry')
    registry = load_registry(args.state)
    if args.command in ('record', 'delivery-start', 'delivery-finish'):
        receipt = read(args.input)
        if args.command == 'record':
            updated = record_attempt(registry, receipt)
        elif args.command == 'delivery-start':
            updated = begin_delivery(registry, **receipt)
        else:
            updated = finish_delivery(registry, **receipt)
        saved = save_registry(args.state, updated, expected_revision=registry['revision'])
        output({'revision': saved['revision'], 'incidents': len(saved['incidents']),
            'attempts': len(saved['attempts']), 'queued_reports': sum(
                x['state'] == 'queued' for x in saved['outbox'].values()),
            'external_write_performed': False, 'source_coverage_complete': False})
    elif args.command == 'diagnose':
        output(diagnose(registry, args.fingerprint))
    elif args.command == 'report-intent':
        output(prepare_report_intent(registry, channel=args.channel,
            enabled=args.enable_reporting), args.output)
    else:
        output(sanitized_report(registry), getattr(args, 'output', None))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, FileExistsError, TypeError):
        # Do not echo an untrusted input, raw tool error, credential, or path.
        print(json.dumps({'state': 'rejected', 'reason': 'invalid_receipt_or_stale_revision',
                          'external_write_performed': False}), file=sys.stderr)
        raise SystemExit(2)
