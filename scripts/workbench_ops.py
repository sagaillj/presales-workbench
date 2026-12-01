#!/usr/bin/env python3
"""Local operation events and offline candidate evals. No transport."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
from operations_cli import main
if __name__=='__main__':
    main(ROOT/'workspace/personal',ROOT/'app/operation-eval-cases.json')
