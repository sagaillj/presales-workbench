"""Evidence-bound editorial CALL gate. Read-only; never writes CRM or sources."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

POLICY_VERSION = 1
REQUIRED_REVIEW = ('held_call_context', 'actor_attribution', 'source_grounded',
                   'outcomes_and_limits', 'accepted_next_steps_only',
                   'no_invented_acceptance', 'no_extra_commitments',
                   'no_operational_metadata', 'activity_fields_unchanged')
GARBAGE = (
    r'<@(?:speaker|person)\b', r'\bunknown\s*speaker\b',
    r'\bspeaker\s*[:#]?\s*\d+\b', r'\[UNKNOWN\]',
    r'\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b',
    r'(?m)^\s*(?:meeting id|recording start|calendar start|source fingerprint)\s*:',
    r'(?m)^\s*source:\s*(?:wispr|granola|gong|fellow)\b',
    r'\boriginal\s+(?:wispr\s+)?summary\s+(?:preserved|follows)\b',
    r'\b(?:native|exact)\s+readback\b',
    r'\b(?:workbench|codex|agent)\s+(?:has\s+)?(?:logged|verified|saved|refreshed|created)\b',
    r'\b(?:created|provisioned)\s+(?:a\s+|the\s+)?(?:private\s+)?slack\s+channel\b',
)


def _normal(text):
    return ' '.join(text.split())


def _strings(value):
    if isinstance(value, str):yield value
    elif isinstance(value, dict):
        for child in value.values():yield from _strings(child)
    elif isinstance(value, list):
        for child in value:yield from _strings(child)


def _url(value):
    if not isinstance(value, str) or re.search(r'\s', value):return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {'http', 'https'} and bool(parsed.hostname) and not parsed.username
    except ValueError:return False


def render_call_body(units, source_url=None):
    """Render reviewed sentences or parallel points, with at most one useful link."""
    body = ' '.join(units)
    return body + ('\n\n' + source_url if source_url else '')


def review_call_note(payload):
    """Check preservation, actual excerpts, clean prose and explicit semantic review.

    Booleans cannot establish factual truth or authority. A human/agent author must
    read the evidence and decide attribution, material uncertainty and scope.
    """
    if not isinstance(payload, dict):payload = {}
    errors = []
    for field in ('call_id', 'deal_id'):
        if not isinstance(payload.get(field), (str, int)) or isinstance(payload.get(field), bool) or not str(payload[field]).strip():
            errors.append('An exact ' + field + ' is required.')
    units = payload.get('summary_units')
    valid_units = (isinstance(units, list) and 1 <= len(units) <= 6
                   and all(isinstance(x, str) and x.strip() == x and x and len(x) <= 700 for x in units))
    if not valid_units:errors.append('Provide 1 to 6 concise, reviewed natural sentences or parallel points; never pad a short call.')
    source_url = payload.get('source_url')
    if source_url is not None and not _url(source_url):errors.append('Optional source link must be one actual useful HTTP(S) URL.')
    body = payload.get('body')
    if not isinstance(body, str) or not body.strip():
        errors.append('A nonempty CALL body is required.');body = ''
    if valid_units and body != render_call_body(units, source_url if isinstance(source_url, str) else None):
        errors.append('Body must exactly match reviewed summary units and optional source link.')
    if len(body) > 3500:errors.append('CALL body is too long for a concise recap.')
    for pattern in GARBAGE:
        if re.search(pattern, body, re.I):errors.append('Remove transcription identifiers or agent bookkeeping: ' + pattern)
    if re.search(r'<[^>]+>', body):errors.append('Provide plain reviewed prose, not raw transcript or HTML markup.')
    links = re.findall(r'https?://\S+', body)
    if len(links) > 1 or (links and links != [source_url]):errors.append('Keep at most the separately reviewed optional source link.')
    archives = payload.get('private_sources')
    sources = {}
    if not isinstance(archives, list) or not archives:errors.append('Archive the original full summary/transcript privately before editing CRM prose.')
    else:
        for source in archives:
            if not isinstance(source, dict):errors.append('Malformed private source receipt.');continue
            path, digest, kind = source.get('path'), source.get('sha256'), source.get('kind')
            if not isinstance(path, str) or not re.fullmatch(r'[a-f0-9]{64}', str(digest)) or not isinstance(kind,str) or kind not in {'raw_summary','raw_transcript','calendar_receipt'}:
                errors.append('Private source requires a path, SHA256 and recognized kind.');continue
            try:
                raw = Path(path).read_bytes()
                if hashlib.sha256(raw).hexdigest() != digest:raise ValueError('Source hash changed')
                if kind == 'raw_transcript':rows = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
                else:rows = [json.loads(raw)]
                sources[path] = {'rows': rows, 'kind': kind, 'text': [_normal(x) for x in _strings(rows)]}
            except (OSError, ValueError, UnicodeError):errors.append('Private source unavailable, malformed or hash changed: re-read source before saving.')
    if not isinstance(payload.get('source_coverage'),str) or payload.get('source_coverage') not in {'full_transcript','partial_transcript','summary_only','calendar_only'}:
        errors.append('State the actual reviewed source extent.')
    expected_kind={'full_transcript':'raw_transcript','partial_transcript':'raw_transcript','summary_only':'raw_summary','calendar_only':'calendar_receipt'}.get(payload.get('source_coverage')) if isinstance(payload.get('source_coverage'),str) else None
    if expected_kind and not any(s['kind']==expected_kind for s in sources.values()):errors.append('The source coverage must match the kind of original evidence preserved.')
    evidence = payload.get('call_evidence')
    if not isinstance(evidence, list) or not evidence:errors.append('Provide actual original call passages with source locators.')
    else:
        for entry in evidence:
            if not isinstance(entry, dict):errors.append('Malformed call evidence.');continue
            path=entry.get('source_path');source = sources.get(path) if isinstance(path,str) else None;excerpt = entry.get('excerpt')
            if not source or not isinstance(excerpt, str) or not excerpt.strip() or not entry.get('locator'):
                errors.append('Every passage needs an archived source, actual excerpt and locator.');continue
            if not any(_normal(excerpt) in text for text in source['text']):errors.append('Evidence excerpt does not match the preserved original source.')
            if source['kind'] == 'raw_transcript' and not any(
                isinstance(row, dict) and row.get('timestamp') == entry['locator'] and isinstance(row.get('text'), str)
                and _normal(excerpt) in _normal(row['text']) for row in source['rows']):
                errors.append('Transcript passage must match the actual timestamp and words together.')
    review = payload.get('review') or {}
    for key in REQUIRED_REVIEW:
        if not isinstance(review, dict) or review.get(key) is not True:errors.append('Semantic review is missing: ' + key)
    return {'policy_version': POLICY_VERSION, 'call_id': str(payload.get('call_id') or ''),
            'deal_id': str(payload.get('deal_id') or ''), 'body_sha256': hashlib.sha256(body.encode()).hexdigest(),
            'ready_for_native_save': not errors, 'errors': errors,
            'limitations': 'Author semantic review required. This receipt grants no CRM authority and proves neither save, delivery nor customer acceptance.'}
