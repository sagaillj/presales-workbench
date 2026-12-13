#!/usr/bin/env python3
"""List private CRM discovery IDs only. Verify all outcomes against approved sources."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
from crm_delta import daily_changes

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--day',required=True,type=date.fromisoformat,metavar='YYYY-MM-DD')
    print(json.dumps(daily_changes(ROOT,parser.parse_args().day),separators=(',',':')))
