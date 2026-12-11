"""Verify an original monitoring-only handoff without claiming prior contact."""
import hashlib
import html
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def current_intake_trigger(item, deal_id, queue=None):
    """A historical assessment never consumes a fresh assignment or action."""
    rows = [item] + [x for x in (queue or {}).get('items', [])
                     if str(x.get('deal_id')) == str(deal_id)]
    return any(x.get('intake_outreach') is True
               or x.get('trigger_type') in {'new_assignment', 'reassignment', 'current_ask', 'unanswered_ask'}
               or x.get('action_disposition') == 'personal_action'
               for x in rows)


def independent_historical_contact_window(item, deal_id, *, current_properties, as_of, queue=None):
    """Separate an older unknown from current action capture, never prove contact.

    Use the existing contact-only classification and original native assignment
    date. The conservative prior-month boundary matches historical intake reuse.
    """
    if (item.get('contact_only') is not True
            or item.get('classification') != 'historical_contact_unconfirmed'
            or item.get('first_touch_state') != 'unconfirmed'
            or item.get('assignment_verified') is not True
            or current_properties.get('solutions_engineer_status_53') != 'Tracking'
            or str(current_properties.get('hs_is_closed')).lower() == 'true'
            or current_intake_trigger(item, deal_id, queue)):
        return False
    try:
        review_day = datetime.fromisoformat(as_of[:10]).date()
        original = datetime.fromisoformat((item.get('original_native_assignment_date')
                                          or item['assigned_date'])[:10]).date()
        if original >= review_day.replace(day=1):
            return False
        for field in ('presales_solutions_engineer_assigned_date_53', 'presales_self_assigned_date_53'):
            if current_properties.get(field):
                assigned = datetime.fromisoformat(current_properties[field][:10]).date()
                if assigned > original:
                    return False
    except (KeyError, TypeError, ValueError):
        return False
    return True


def administrative_assignment_verified(item, deal_id, *, current_properties=None, root=None):
    proof = item.get('assignment_scope_verification') or {}
    current = current_properties or {}
    if not isinstance(proof, dict) or not isinstance(current, dict):
        return False
    if (item.get('contact_only') is not True
            or item.get('classification') != 'historical_contact_unconfirmed'
            or current.get('solutions_engineer_status_53') != 'Tracking'
            or str(current.get('hs_is_closed')).lower() == 'true'
            or proof.get('applies_to_historical_assignment_only') is not True
            or proof.get('scope') != 'administrative_monitoring_only'
            or proof.get('source_kind') != 'original_assignment_handoff'
            or proof.get('verified') is not True
            or proof.get('reviewer') != 'Coordinator'
            or str(proof.get('deal_id')) != str(deal_id)
            or not isinstance(proof.get('reactivation_trigger'), str)
            or not proof['reactivation_trigger'].strip()
            or not isinstance(proof.get('source_url'), str)
            or not proof['source_url'].startswith('https://app.hubspot.com/')):
        return False
    try:
        source = urlsplit(proof['source_url'])
        if (source.netloc != 'app.hubspot.com'
                or not re.fullmatch(r'/contacts/\d+/record/0-3/' + re.escape(str(deal_id)), source.path)
                or parse_qs(source.query).get('engagement') != [str(proof['source_record_id'])]):
            return False
        checked = datetime.fromisoformat(proof['verified_at'].replace('Z', '+00:00'))
        original = datetime.fromisoformat(proof['source_at'].replace('Z', '+00:00'))
        if (not checked.tzinfo or not original.tzinfo or checked < original
                or checked > datetime.now(checked.tzinfo)):
            return False
        base = Path(root or Path.cwd()).resolve()
        path = Path(proof['source_path'])
        path = (base / path).resolve() if not path.is_absolute() else path.resolve()
        # Receipts belong to this installation, never arbitrary external files.
        path.relative_to(base)
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != proof['source_sha256']:
            return False
        receipt = json.loads(raw)
        query, response = receipt['query'], receipt['response']
        if query.get('objectType') != 'NOTE':
            return False
        groups = query.get('filterGroups', [])
        # Every OR branch must bind the same deal; an unrelated workspace search
        # cannot certify that a quoted note belongs to this assignment.
        if not groups or not all(any(
                a.get('objectType') == 'DEAL' and a.get('operator') in {'EQUAL', 'IN'}
                and set(map(str, [*a.get('objectIds', []), *a.get('objectIdValues', [])])) == {str(deal_id)}
                for a in g.get('associatedWith', [])) for g in groups):
            return False
        records = response['results']
        if (response.get('total') != len(records)
                or len({str(r['id']) for r in records}) != len(records)):
            return False
        note = next(r for r in records if str(r['id']) == str(proof['source_record_id']))
        props = note['properties']
        normalize = lambda value: ' '.join(html.unescape(re.sub('<[^>]+>', ' ', value)).split())
        quote = normalize(proof['source_quote'])
        return bool(quote and quote in normalize(props['hs_note_body'])
                    and props.get('hubspot_owner_id')
                    and props.get('hs_timestamp') == proof['source_at'])
    except (OSError, ValueError, TypeError, KeyError, StopIteration, AttributeError):
        return False
