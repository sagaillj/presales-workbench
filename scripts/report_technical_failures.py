#!/usr/bin/env python3
"""Dispatch explicitly opted-in body-free diagnostics during an existing review."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
sys.path.insert(0,str(ROOT))
import failure_reporting
from workbench import Store
if __name__=='__main__':
    ingestion=Store(ROOT,'personal').sync_review_recovery()
    if ingestion['state'] not in {'ready','not_recorded'}:
        print(json.dumps({'state':'pending_recovery_ingestion','external_write_performed':False}));raise SystemExit(0)
    config=json.loads((ROOT/'app/review-recovery-config.json').read_text())
    print(json.dumps(failure_reporting.dispatch(ROOT/'workspace/personal',config),indent=2))
