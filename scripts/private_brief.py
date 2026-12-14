"""Consume a verified, already-read primary calendar delta or attributable 1:1 topics."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from time import monotonic
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import backend_metrics
from hourly_calendar_cards import observe_calendar
from manager_policy import source_enabled
import one_on_one
from usage_reporting import read
import workbench_edition


def ingest(root, receipt, *, now=None):
    now = now or datetime.now(timezone.utc)
    folder = root/'workspace/personal'
    profile = read(folder.parent/'profile.json',{})
    identity = profile.get('identity') or {}
    schedule = profile.get('schedules') or {}
    owner = (identity.get('email') or '').strip().casefold()
    checked = one_on_one.stamp(receipt.get('checked_at'))
    zone = schedule.get('timezone') or (profile.get('organization') or {}).get('timezone')
    if (profile.get('mode','personal')!='personal' or identity.get('verified') is not True
            or not owner or receipt.get('owner_email')!=owner or not checked
            or not timedelta(0)<=now-checked<=timedelta(hours=1)
            or not workbench_edition.public(profile.get('edition'),owner,now=now)['verified']
            or schedule.get('enabled') is not True or schedule.get('state')!='verified'
            or schedule.get('recurring_requested') is not True or not source_enabled(profile,'calendar')
            or (schedule.get('authorization') or {}).get('owner',owner)!=owner
            or (profile.get('preferences',{}).get('modules') or {}).get('daily_closeout',True) is not True
            or not zone):
        raise ValueError('Check the personal owner and approved schedule.')
    ZoneInfo(zone)
    result = {}
    if 'events' in receipt:
        events = receipt['events']
        if (not isinstance(events,list) or len(events)>500 or receipt.get('calendar_verified') is not True
                or receipt.get('calendar_id') not in ('primary',owner)
                or any(not isinstance(e,dict) or e.get('calendar_id','primary') not in ('primary',owner) for e in events)):
            raise ValueError('Use verified primary Calendar deltas only.')
        result.update(observe_calendar(folder,owner,events,checked,zone))
    if 'observations' in receipt:
        result['topics'] = one_on_one.capture(folder,profile,receipt,now)
    if not result or None in result.values():
        raise ValueError('No complete observation.')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt',type=Path)
    args=parser.parse_args()
    folder=ROOT/'workspace/personal'
    start,ok=monotonic(),False
    try:
        path=args.receipt.resolve()
        if not path.is_relative_to(folder.resolve()) or path.stat().st_size>1000000:
            raise ValueError('Use a bounded private receipt.')
        print(json.dumps(ingest(ROOT,read(path,{}))))
        ok=True
        return 0
    except (OSError,ValueError,KeyError,TypeError,OverflowError,AttributeError,RuntimeError):
        print(json.dumps({'state':'partial','gap':'Check private Calendar or brief evidence and permissions.'}))
        return 1
    finally:
        backend_metrics.safe_record(folder,'cli','private-brief','completed' if ok else 'failed',(monotonic()-start)*1000)


if __name__=='__main__':
    sys.exit(main())
