"""Process a private delta for the opt-in local signal pilot."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import backend_metrics
import signal_pilot as pilot


class RejectedLane(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command',required=True)
    sub.add_parser('status')
    sub.add_parser('capture').add_argument('receipt',type=Path)
    sub.add_parser('leadership').add_argument('--period',choices=pilot.PERIODS,default='month')
    args = parser.parse_args()
    folder = ROOT/'workspace/personal'
    try:
        with backend_metrics.cli(folder,'pilot-'+args.command):
            if args.command=='status':
                state = pilot.context(ROOT,None,datetime.now(timezone.utc))[1]
                result = {k:state[k] for k in ('mode','activity')}
            elif args.command=='capture':
                path = args.receipt.resolve(strict=True)
                pilot.require(path.is_relative_to(folder.resolve()) and path.is_file() and path.stat().st_size<=3000000)
                result = pilot.capture(ROOT,json.loads(path.read_bytes()))
                if any(r.get('accepted') is False for r in result.values()):
                    raise RejectedLane(result)
            else:
                result = pilot.leadership(ROOT,args.period)
            print(json.dumps(result))
        return 0
    except RejectedLane as error:
        print(json.dumps(error.args[0]))
        return 1
    except pilot.ERRORS:
        print(json.dumps({'state':'partial','gap':'Verify pilot mode, permissions and local evidence.'}))
        return 1


if __name__=='__main__':
    sys.exit(main())
