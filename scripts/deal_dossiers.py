"""Update private prep from an approved review or retrieve one open deal. No network."""
import argparse
import json
from pathlib import Path
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import backend_metrics
import deal_dossiers as dossiers
from usage_reporting import read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    commands.add_parser('update').add_argument('receipt',type=Path)
    commands.add_parser('show').add_argument('deal_id')
    args = parser.parse_args()
    started, ok = monotonic(), False
    folder = ROOT/'workspace/personal'
    try:
        if args.command == 'update':
            path = args.receipt.resolve()
            if not path.is_relative_to(folder.resolve()) or path.stat().st_size > 250_000:
                raise ValueError('Use a small private receipt')
            output = dossiers.update(ROOT,read(path,{}))
        else:
            if not dossiers.ident(args.deal_id):
                raise ValueError('Use one numeric deal ID')
            profile = read(ROOT/'workspace/profile.json',{})
            result = dossiers.summary(ROOT,profile)
            output = next((row for row in result['deals'] if row['deal_id'] == args.deal_id),{})
        print(json.dumps(output,separators=(',',':')))
        ok = True
        return 0
    except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError):
        print(json.dumps({'state':'partial','gap':'Verify deal assignment, source permissions and current evidence.'}))
        return 1
    finally:
        backend_metrics.safe_record(folder,'cli','dossier-'+args.command,
                                    'completed' if ok else 'failed',(monotonic()-started)*1000)


if __name__ == '__main__':
    sys.exit(main())
