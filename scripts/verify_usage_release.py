#!/usr/bin/env python3
"""Offline release gate: verify shipped reporting capability, never consent/send."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--collector-sha256')
    args=parser.parse_args()
    sys.path.insert(0,str(args.root/'app'))
    import usage_reporting as usage
    import usage_reporting_v2 as provider
    config=usage.read(args.root/'app/usage-collector.json',{})
    metadata=args.root/'app/usage-provider-release.json'
    capability=provider.release_capability(config,metadata)
    if not capability:parser.error('The release lacks verified, digest-bound schema 2 collector metadata')
    proof=usage.read(metadata,{})['verification']
    receipts=[path for path in (args.root/'docs/verification').glob('*.json')
              if hashlib.sha256(path.read_bytes()).hexdigest()==proof['receipt_sha256']]
    if len(receipts)!=1:parser.error('The matching sanitized collector verification receipt is missing or ambiguous')
    receipt=usage.read(receipts[0],{})
    required_checks={'submit','duplicate','admin_exact','reject_extra_content','reject_unauthorized_read'}
    if (receipt.get('schema_version')!=2 or receipt.get('scope')!='daily_review_runs_week'
            or receipt.get('collector_sha256')!=proof['collector_sha256']
            or receipt.get('verified_at')!=proof['verified_at']
            or not isinstance(receipt.get('checks'),dict)
            or not required_checks<=set(receipt['checks'])
            or any(receipt['checks'][key] is not True for key in required_checks)):
        parser.error('The sanitized receipt does not verify the deployed collector and all required end-to-end checks')
    if args.collector_sha256 and proof['collector_sha256']!=args.collector_sha256:
        parser.error('Deployed collector hash does not match the reviewed release receipt')
    with tempfile.TemporaryDirectory(prefix='workbench-capability-gate-') as temporary:
        folder=Path(temporary)
        usage.save(folder/provider.CAPABILITY_FILE,{'enabled':False})
        provider.RELEASE_CAPABILITY_PATH=metadata
        state=usage.settings(folder,config)
        if state.get('usage_schema')!=2 or state.get('accepted') or (folder/provider.CONSENT_FILE).exists():
            parser.error('Fresh/upgraded installs must select v2 terms without preaccepting them')
    print(json.dumps({'verified':True,'usage_schema':2,'terms_version':state['terms_version'],
                      'collector_sha256':proof['collector_sha256'],'receipt_sha256':proof['receipt_sha256'],
                      'verified_at':proof['verified_at'],'fresh_acceptance_required':True}))


if __name__=='__main__':main()
