#!/usr/bin/env python3
"""Print the newest Workbench model verified on the signed-in Codex catalog."""
import json
from pathlib import Path
import sys

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
APP = ROOT/'app'
sys.path.insert(0,str(APP if APP.is_dir() else ROOT/'tools/deal-workbench'))

from dfy_runner import AppServer, cli_binary
from frontier_model import EFFORT,FALLBACK,pick


def main():
    try:
        binary = cli_binary()
        if binary:
            with AppServer(binary,ROOT) as client:
                response=client.call('model/list',{'limit':100,'includeHidden':False},timeout=8)
            model=pick(response['data'],fallback=None)
            if model:
                print(json.dumps({'model':model,'reasoning_effort':EFFORT,'source':'catalog'}))
                return
    except (OSError,RuntimeError,TimeoutError,KeyError,TypeError,ValueError):
        pass
    print(json.dumps({'model':FALLBACK,'reasoning_effort':EFFORT,'source':'fallback'}))


if __name__=='__main__':
    main()
