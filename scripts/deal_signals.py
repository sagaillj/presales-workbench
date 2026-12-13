"""Read-only CRM inventory and local evidence checks for an approved daily review."""
import argparse
import json
from pathlib import Path
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import backend_metrics
from deal_signals import execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    commands.add_parser('scan')
    commands.add_parser('review').add_argument('receipt',type=Path)
    args = parser.parse_args()
    started = monotonic()
    ok = False
    try:
        packet = None
        if args.command == 'review':
            if args.receipt.stat().st_size > 50000:
                raise ValueError('Oversized receipt')
            packet = json.loads(args.receipt.read_text())
            if not isinstance(packet,dict):
                raise ValueError('Expected an object')
        result = execute(ROOT,packet)
        print(json.dumps(result, separators=(',',':')))
        ok = True
        return 0
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError):
        print(json.dumps({'state':'partial','gap':'Verify CRM scope, current inventory and decision evidence.'}))
        return 1
    finally:
        backend_metrics.safe_record(ROOT/'workspace/personal','cli','deal-'+args.command,
                                    'completed' if ok else 'failed',(monotonic()-started)*1000)


if __name__ == '__main__':
    sys.exit(main())
