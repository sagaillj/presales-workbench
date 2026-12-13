#!/usr/bin/env python3
"""Operator-requested local preview. Does not refresh sources, write files or send data."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app'))
import run_metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--weekly-only', action='store_true',
                        help='Output only the reviewable aggregate JSON used by the comparison view')
    args = parser.parse_args()
    data = run_metrics.dashboard(ROOT/'workspace/personal')
    try:
        print(json.dumps(run_metrics.snapshot(data) if args.weekly_only else data, indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
