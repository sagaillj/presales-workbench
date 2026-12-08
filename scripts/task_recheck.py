#!/usr/bin/env python3
"""Read task references and record source-backed stale-task dispositions locally."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from workbench import Store, catalog
from task_freshness import record
from task_references import FILE, read, resolve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('due')
    reference = commands.add_parser('reference')
    reference.add_argument('--task', required=True)
    apply = commands.add_parser('record')
    apply.add_argument('evidence', type=Path)
    args = parser.parse_args()
    store = Store(ROOT, mode='personal')
    if args.command == 'due':
        result = store.state()['task_rechecks_due']
    elif args.command == 'record':
        result = record(store.folder, json.loads(args.evidence.read_text()))
    else:
        state = store.state()
        registry = read(store.folder / FILE, {'items': {}})['items']
        ident, snapshot = resolve(registry, args.task)
        task = catalog(state).get(ident) or snapshot
        if not task:
            parser.error('Task was not found in this installation.')
        result = {'task': task, 'active': ident in catalog(state),
                  'progress': state.get('progress', {}).get('tasks', {}).get(ident),
                  'communications': [row for row in state.get('communications', {}).get('items', [])
                                     if row.get('task_id') == ident]}
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
