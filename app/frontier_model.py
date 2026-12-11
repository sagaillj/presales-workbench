"""Select the newest visible, versioned Sol model that supports High."""
import re
import subprocess

FALLBACK = 'gpt-6.2-sol'
EFFORT = 'high'
SOL = re.compile(r'gpt-(\d+(?:\.\d+)*)-sol')


def pick(catalog, *, fallback=FALLBACK):
    minimum = (6, 2)
    available = []
    for row in catalog:
        if not isinstance(row,dict) or row.get('hidden'):
            continue
        ident = row.get('model') or row.get('id')
        match = SOL.fullmatch(ident or '') if isinstance(ident,str) else None
        if not match:
            continue
        version = tuple(map(int,match[1].split('.')))
        high = any(isinstance(setting,dict) and setting.get('reasoningEffort')==EFFORT
                   for setting in row.get('supportedReasoningEfforts',[]) or [])
        if version>=minimum and high:
            available.append((version,ident))
    return max(available)[1] if available else fallback


def resolve(client):
    try:
        response = client.call('model/list',{'limit':100,'includeHidden':False},timeout=8)
        return pick(response['data'])
    except (OSError,RuntimeError,TimeoutError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        return FALLBACK
