"""Report-only CLI for deterministic Slack UI read plans."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from slack_read_plan import (new_plan, record_page, recover_message, close_inventory,
                             split_window, restart_inventory, partition_conversations, final_delta, status)


def verify_artifacts(rows):
    for proof in rows:
        file=Path(proof['path'])
        if file.is_symlink() or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()!=proof['sha256']:
            raise ValueError('Saved UI evidence file is missing/changed')


def verify_plan_artifacts(plan):
    for shard in plan['shards'].values():
        receipts=list(shard['pages'].values())+shard.get('recovery_evidence',[])
        receipts += [shard[key] for key in ['closing_inventory','partition_evidence'] if shard.get(key)]
        for receipt in receipts:verify_artifacts(receipt.get('source_artifacts',[]))


def main(output_root):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['init','page','recover','close','split','restart','partition','delta','status'])
    parser.add_argument('--plan',required=True)
    parser.add_argument('--input')
    parser.add_argument('--shard')
    parser.add_argument('--expected-revision',type=int)
    parser.add_argument('--now')
    args=parser.parse_args()
    output=Path(args.plan)
    if output.is_symlink():raise ValueError('Plan must not be a symlink')
    output=output.resolve();allowed=Path(output_root).resolve()
    if not output.is_relative_to(allowed) or not output.name.endswith('.slack-plan.json'):
        raise ValueError('Use a private report path ending .slack-plan.json')
    now=args.now or datetime.now(timezone.utc).isoformat()
    if args.command=='status':
        state=json.loads(output.read_text());verify_plan_artifacts(state)
        print(json.dumps(status(state,now),indent=2));return
    output.parent.mkdir(parents=True,exist_ok=True)
    lock=output.with_suffix(output.suffix+'.lock')
    descriptor=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        os.close(descriptor)
        state=json.loads(output.read_text()) if output.exists() else None
        if args.command=='init':
            if state is not None:raise ValueError('Existing plan preserved; resume it')
        elif state is None or args.expected_revision != state['revision']:
            raise ValueError('Plan revision changed or is missing; reread before writing')
        payload=json.loads(Path(args.input).read_text()) if args.input else None
        if args.command in {'init','page','recover','close','partition','delta'} and payload is None:
            raise ValueError('Use an exact saved input JSON file')
        if args.command in {'page','recover','close','partition'}:
            verify_artifacts(payload.get('source_artifacts',[]))
        if args.command=='init':result=new_plan(payload)
        elif args.command=='delta':result=final_delta(state,payload['cutoff'])
        elif args.command=='split':result=split_window(state,args.shard)
        elif args.command=='restart':result=restart_inventory(state,args.shard)
        elif args.command=='partition':result=partition_conversations(state,args.shard,payload)
        else:result={'page':record_page,'recover':recover_message,'close':close_inventory}[args.command](state,args.shard,payload)
        with tempfile.NamedTemporaryFile(mode='w',dir=output.parent,delete=False) as handle:
            json.dump(result,handle,indent=2);handle.write('\n');temporary=Path(handle.name)
        os.replace(temporary,output)
        print(json.dumps(status(result,now),indent=2))
    finally:lock.unlink(missing_ok=True)
