"""Pre-save review of proposed deal notes; never edits historical CRM readbacks.

Semantic evidence review remains the author's responsibility. This gate catches
known operations leakage and requires an explicit source-backed deal review.
"""
import hashlib
import re

POLICY_VERSION = 1
_OPERATIONAL = (
    r'\b(?:workbench|codex|agent)\s+(?:has\s+)?(?:created|updated|generated|logged|verified|completed|refreshed|saved)\b',
    r'\b(?:created|provisioned|set up)\s+(?:the\s+|a\s+|an\s+)?(?:private\s+|internal\s+|deal.team\s+)*(?:slack|deal)\s+channel\b',
    r'\bverified\s+deal\s+channel\b',
    r'\b(?:native|exact)\s+readback\b',
    r'\b(?:source|completion|task)\s+fingerprint\b',
    r'\b(?:marked|checked)\b[^.\n]{0,90}\b(?:complete|done)\s+in\s+workbench\b',
    r'\b(?:during this audit|retrospective completion reconciliation|checkpoint advanced)\b',
)
_REQUIRED_REVIEW = ('deal_relevance', 'actor_attribution', 'latest_evidence',
                    'remaining_path', 'no_invented_acceptance')


def review_proposed_note(payload):
    """Return a hash-bound gate receipt, not a claim of factual CRM completion.

    A source URL/excerpt plus the author's explicit semantic review is required.
    We deliberately do not rewrite prose or reject customer Slack integrations.
    """
    if not isinstance(payload, dict):
        payload = {}
    note = payload.get('note', '')
    errors = []
    if not isinstance(note, str) or not note.strip():
        errors.append('A nonempty proposed note is required.')
        note = ''
    if not str(payload.get('deal_id') or '').strip():
        errors.append('An exact matched deal ID is required.')
    evidence = payload.get('deal_evidence')
    if not isinstance(evidence, list) or not evidence or any(
        not isinstance(x, dict) or not isinstance(x.get('excerpt'), str) or not x['excerpt'].strip()
        or not re.match(r'^https?://[^\s/]+(?:/|$)', str(x.get('source_url', '')))
        for x in evidence
    ):
        errors.append('Provide actual deal evidence with a source URL and original excerpt.')
    review = payload.get('review', {})
    if not isinstance(review, dict):
        review = {}
    for field in _REQUIRED_REVIEW:
        if review.get(field) is not True:
            errors.append('Semantic review is missing: ' + field)
    if not isinstance(payload.get('substantive_delta'), str) or not payload['substantive_delta'].strip():
        errors.append('State the substantive deal change; operations-only work does not warrant a note.')
    for pattern in _OPERATIONAL:
        if re.search(pattern, note, re.I):
            errors.append('Remove agent operations/audit bookkeeping from proposed CRM prose: ' + pattern)
    return {'policy_version': POLICY_VERSION, 'deal_id': str(payload.get('deal_id') or ''),
            'note_sha256': hashlib.sha256(note.encode()).hexdigest(),
            'ready_for_native_save': not errors, 'errors': errors,
            'limitations': 'Author semantic review required; receipt does not prove truth, authority, saved CRM state or customer acceptance.'}
