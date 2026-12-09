#!/usr/bin/env python3
"""Write a private index of existing Workbench review evidence and next steps."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from usage_reporting import save


def references(folder, paths):
    result = []
    for relative in paths:
        path = (folder / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(folder) or not path.is_file():
            raise ValueError('Reference existing files inside the private Workbench folder.')
        result.append(path.relative_to(folder).as_posix())
    return list(dict.fromkeys(result))


def write_index(folder, evidence, gaps, cursors, imported, next_step):
    folder = Path(folder).resolve()
    if not isinstance(next_step, str) or not 0 < len(next_step.strip()) <= 160:
        raise ValueError('Supply one short next step.')
    packet, = references(folder, [imported])
    if Path(packet).parent != Path('imports'):
        raise ValueError('Use the existing saved import packet.')
    metadata = json.loads((folder / packet).read_text()).get('review_execution', {})
    run_id = metadata.get('review', {}).get('run_id')
    if (not isinstance(run_id, str) or not run_id.strip()
            or metadata.get('run', {}).get('run_id') != run_id):
        raise ValueError('The saved import needs an actual review execution run ID.')
    document = {'run_id': run_id, 'import': packet, 'evidence': references(folder, evidence),
                'gaps': references(folder, gaps), 'cursors': references(folder, cursors),
                'next_step': next_step.strip()}
    save(folder / 'review-run-index.json', document)
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT / 'workspace/personal')
    parser.add_argument('--evidence', type=Path, action='append', required=True)
    parser.add_argument('--gap', type=Path, action='append', default=[])
    parser.add_argument('--cursor', type=Path, action='append', default=[])
    parser.add_argument('--import-receipt', type=Path, required=True)
    parser.add_argument('--next-step', required=True)
    args = parser.parse_args()
    try:
        write_index(args.folder, args.evidence, args.gap, args.cursor, args.import_receipt, args.next_step)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
