#!/usr/bin/env python3
"""Plan saved Slack UI evidence in private review reports; no Slack transport."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
from slack_read_plan_cli import main
if __name__=='__main__':main(ROOT/'workspace/review-plans')
