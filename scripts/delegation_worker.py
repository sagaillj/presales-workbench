#!/usr/bin/env python3
"""Inspect the private queue or exercise the runner with synthetic data only."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import delegation_worker as worker
import delegation_queue as queue
from usage_reporting import save


SYNTHETIC_TASK = 'synthetic-count-check'
EXPECTED = {'count': 2, 'next_step': 'record the discrepancy'}
SCHEMA = {'type': 'object', 'additionalProperties': False,
          'properties': {'count': {'type': 'integer'}, 'next_step': {'type': 'string'}},
          'required': ['count', 'next_step']}


def smoke(use_codex):
    started = monotonic()
    codex = shutil.which('codex') if use_codex else None
    if use_codex:
        try:
            auth = codex and subprocess.run([codex, 'login', 'status'], capture_output=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            auth = None
        if not auth or auth.returncode:
            return {'state': 'runner_unavailable', 'launches': 0, 'browser_steps': 0,
                    'reason': 'The standalone Codex CLI did not verify an active login.'}
    launches = 0
    usage = {}
    tool_steps = 0

    with tempfile.TemporaryDirectory(prefix='workbench-queue-smoke-') as temp:
        fixture = Path(temp)
        folder = fixture / 'workspace' / 'personal'

        def run_synthetic(folder, ids, run, timeout):
            nonlocal launches, usage, tool_steps
            if ids != (SYNTHETIC_TASK,):
                raise ValueError('Unexpected synthetic batch.')
            launches += 1
            if codex:
                schema, output = fixture / 'schema.json', fixture / 'result.json'
                schema.write_text(json.dumps(SCHEMA))
                subprocess.run(['git', 'init', '--quiet', str(fixture)], capture_output=True, timeout=8, check=True)
                process = subprocess.run(
                    [codex, '-a', 'never', 'exec', '--ephemeral', '--sandbox', 'read-only',
                     '--json', '--output-schema', str(schema),
                     '--output-last-message', str(output), '--cd', str(fixture),
                     'Synthetic read-only test. Do not call tools or inspect files. The two observed counts are '
                     '5 and 3. Return the positive difference as count, and next_step as record the discrepancy.'],
                    capture_output=True, text=True, timeout=timeout, check=True,
                )
                answer = json.loads(output.read_text())
                for line in process.stdout.splitlines():
                    event = json.loads(line)
                    if event.get('type') == 'item.completed' and event.get('item', {}).get('type') not in {
                            'agent_message', 'reasoning'}:
                        tool_steps += 1
                    if event.get('type') == 'turn.completed':
                        usage = {key: value for key, value in event.get('usage', {}).items()
                                 if key in ('input_tokens', 'cached_input_tokens', 'output_tokens') and type(value) is int}
            else:
                answer = {'count': 5 - 3, 'next_step': 'record the discrepancy'}
            if answer != EXPECTED or tool_steps:
                raise ValueError('Synthetic output does not match the fixture.')
            save(folder / 'progress.json', {'tasks': {SYNTHETIC_TASK: {
                'done': True, 'provenance': 'verified_synthetic_fixture', 'delegation_run': run}}})

        empty = worker.tick(folder, run_synthetic)
        queue.enqueue(folder, {'task_id': SYNTHETIC_TASK, 'title': 'Compare counts',
                              'prompt': 'Compare 5 and 3.'}, wake_immediately=True)
        one = worker.tick(folder, run_synthetic)
        reopened = worker.tick(folder, run_synthetic)

    return {'state': 'passed' if one.get('verified') == 1 else one['state'],
            'runner': 'codex_read_only' if codex else 'recording_stub', 'launches': launches,
            'empty_launches': empty['launches'], 'reopen_launches': reopened['launches'],
            'browser_steps': 0 if tool_steps == 0 else None, 'tool_steps_observed': tool_steps,
            'expected_output_matched': one.get('verified') == 1,
            'elapsed_ms': round((monotonic() - started) * 1000), 'usage': usage or None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    inspect = commands.add_parser('inspect', help='Read saved local eligibility without a model')
    inspect.add_argument('--folder', type=Path, default=ROOT / 'workspace/personal')
    test = commands.add_parser('smoke', help='Run a fixture without using the personal queue')
    test.add_argument('--codex', action='store_true', help='Attempt one read-only synthetic Codex run')
    args = parser.parse_args()
    result = worker.tick(args.folder) if args.command == 'inspect' else smoke(args.codex)
    print(json.dumps(result, ensure_ascii=False))
    if args.command == 'smoke' and result['state'] != 'passed':
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
