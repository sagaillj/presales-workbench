"""Acknowledge exact pending communication decisions after a verified daily readback."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
from communications_journal import acknowledge
from usage_reporting import edit_lock, read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    try:
        with edit_lock(args.folder, '.hourly-comms.lock'):
            print('Remaining pending:', acknowledge(args.folder, read(args.receipt, {})))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
