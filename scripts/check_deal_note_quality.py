#!/usr/bin/env python3
"""Check one proposed SESA/CSA note before native save; no CRM or state writes."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from deal_note_quality import review_proposed_note

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    result = review_proposed_note(json.loads(args.input.read_text()))
    print(json.dumps(result, indent=2))
    sys.exit(0 if result['ready_for_native_save'] else 1)
