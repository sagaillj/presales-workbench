"""Local planning of saved Slack UI evidence; no Slack transport or cursor writes.

Receipts are reviewer attestations backed by file hashes, not proof that an app
was read. Existing inventory, semantic and final-delta guards remain mandatory.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from zoneinfo import ZoneInfo


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def instant(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Use timezone-aware clocks')
    return parsed


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Missing ' + name)
    return value.strip()


def integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError('Invalid ' + name)
    return value


def _shard(scope, start, end, parent=None, depth=0, final=False):
    zone = ZoneInfo(scope['timezone'])
    a, b = instant(start).astimezone(zone), instant(end).astimezone(zone)
    # Conservative date envelope, explicitly overlapped. UI receipts must verify
    # its actual query and count. Never claim a narrower unread interval covered.
    after = a.date() - timedelta(days=1)
    before = b.date() + timedelta(days=1)
    one_day = b.date() == a.date() or (b.date() == a.date()+timedelta(days=1) and b.hour == b.minute == b.second == 0)
    query = (f"{scope['query_base']} on:{a.date()}" if one_day else
             f"{scope['query_base']} after:{after} before:{before}")
    ident = digest([scope, start, end, parent, final])[:24]
    return {**({'conversation_id': scope['conversation_id']} if scope.get('conversation_id') else {}),
            'id': ident, 'window_start': start, 'window_end': end,
            'query': query, 'parent': parent, 'depth': depth, 'final': final,
            'generation': 1, 'pages': {}, 'messages': {}, 'history': [],
            'stalls': 0, 'last_progress': None, 'children': [], 'boundary_overlap': not one_day}


def new_plan(config):
    scope = {k: text(config.get(k), k) for k in
             ('run_id', 'workspace_id', 'user_id', 'lane', 'timezone', 'query_base')}
    if config.get('conversation_id') is not None:
        scope['conversation_id'] = text(config['conversation_id'], 'conversation ID')
    if re.search(r'(?:^|\s)in:', scope['query_base']) and not scope.get('conversation_id'):
        raise ValueError('A conversation query requires its verified conversation ID')
    ZoneInfo(scope['timezone'])
    if re.search(r'\b(?:after|before|on|during):', scope['query_base']):
        raise ValueError('query_base must exclude date operators')
    a, b = config['window_start'], config['window_end']
    if instant(a) >= instant(b):
        raise ValueError('Window must increase')
    limits = {'max_pages': 8, 'max_stalls': 2, 'max_depth': 8, 'min_days': 1}
    for key in limits:
        if key in config:
            limits[key] = integer(config[key], key, 1)
    shard = _shard(scope, a, b)
    return {'schema_version': 1, 'revision': 0, 'scope': scope, 'limits': limits,
            'baseline_start': a, 'baseline_end': b, 'shards': {shard['id']: shard},
            'final_cutoff': None, 'authority': 'local saved UI evidence only',
            'source_cursors_advanced': False}


def _checked(plan):
    if plan.get('schema_version') != 1 or not isinstance(plan.get('shards'), dict):
        raise ValueError('Unknown plan schema; retain evidence and inspect')
    return deepcopy(plan)


def _proof(receipt):
    rows = receipt.get('source_artifacts')
    if not isinstance(rows, list) or not rows:
        raise ValueError('Retain actual saved UI artifact paths and SHA256')
    for row in rows:
        text(row.get('path'), 'artifact path')
        if not re.fullmatch('[0-9a-f]{64}', row.get('sha256', '')):
            raise ValueError('Use exact artifact SHA256')


def _conversation_filter(shard, receipt):
    """Empty results cannot prove which conversation Slack actually searched.

    Group labels are lossy. The reviewer must read the actual UI filter binding
    from the retained artifact, including after pagination or date edits.
    """
    expected = shard.get('conversation_id')
    if not expected:
        return None
    binding = receipt.get('conversation_filter')
    if (not isinstance(binding, dict) or binding.get('verified') is not True
            or binding.get('modifier') != 'in' or binding.get('value') != expected):
        raise ValueError('Verify the actual bound conversation filter; labels or empty results are insufficient')
    return {'modifier': 'in', 'value': expected, 'verified': True}


def message_receipt(row, observed_at):
    ident = text(row.get('id'), 'stable message ID')
    conversation = text(row.get('conversation_id'), 'conversation ID')
    at = instant(row['source_at'])
    if at > instant(observed_at):
        raise ValueError('Message clock is after capture')
    body = row.get('body')
    placeholder = (not isinstance(body, str) or body.strip() in {'', '.', '…', '...'}
                   or bool(re.fullmatch(r'\s*Unknown user\s*:\s*[.\s…]*', body or '', re.I)))
    author = row.get('author', '').strip()
    current = {k: row.get(k) for k in ('body', 'author', 'source_at', 'attachment_fingerprint', 'thread_fingerprint', 'thread_required')}
    complete = (not placeholder and bool(author) and author.lower() != 'unknown user'
             and row.get('body_complete') is True and row.get('attachments_complete') is True
             and bool(row.get('attachment_fingerprint'))
             and bool(row.get('thread_fingerprint'))
             and (row.get('thread_required') is False or
                  row.get('thread_required') is True and row.get('thread_complete') is True
                  and bool(row.get('thread_fingerprint')))
             and isinstance(row.get('source_url'), str) and row['source_url'].startswith('https://'))
    return {'id': ident, 'conversation_id': conversation, 'source_at': row['source_at'],
            'observed_at': observed_at, 'content_fingerprint': digest(current),
            'placeholder': placeholder, 'evidence_complete': complete,
            'reviewed': complete and row.get('semantic_reviewed') is True,
            'source_url': row.get('source_url'),
            'pending': [] if complete and row.get('semantic_reviewed') is True else ['read actual full body, author, attachments and latest required thread tail; review meaning']}


def record_page(plan, shard_id, receipt):
    result = _checked(plan)
    shard = result['shards'][shard_id]
    if shard['children']:
        raise ValueError('Parent is split; record the exact child scope')
    if receipt.get('generation') != shard['generation'] or receipt.get('query') != shard['query']:
        raise ValueError('Receipt belongs to a different query/generation')
    for key in ('workspace_id', 'user_id'):
        if receipt.get(key) != result['scope'][key]:
            raise ValueError('Slack identity mismatch')
    if receipt.get('identity_verified') is not True or receipt.get('query_verified') is not True:
        raise ValueError('Verify current UI identity and exact query')
    binding = _conversation_filter(shard, receipt)
    text(receipt.get('known_positive_reference'), 'known-positive query control')
    observed = receipt['observed_at']; instant(observed); _proof(receipt)
    page = integer(receipt.get('page'), 'page', 1)
    pages = receipt.get('pages_total')
    total = receipt.get('results_total')
    if pages is not None: integer(pages, 'pages_total', 1)
    if total is not None: integer(total, 'results_total')
    if pages is not None and page > pages:
        raise ValueError('Page exceeds observed page denominator')
    messages = receipt.get('messages')
    if not isinstance(messages, list):
        raise ValueError('Explicit actual message rows required')
    rows = [message_receipt(row, observed) for row in messages]
    if shard.get('conversation_id') and any(row['conversation_id'] != shard['conversation_id'] for row in rows):
        raise ValueError('Partition returned a different conversation; verify actual UI filters')
    keys = [row['conversation_id'] + '/' + row['id'] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate message IDs on one page')
    prior = list(shard['pages'].values())
    changed = any(p['results_total'] != total or p['pages_total'] != pages for p in prior)
    incoming = {'page': page, 'pages_total': pages, 'results_total': total,
                'observed_at': observed, 'message_keys': keys,
                'source_artifacts': deepcopy(receipt['source_artifacts']),
                'query_verified': True, 'known_positive_reference': receipt['known_positive_reference']}
    if binding:
        incoming['conversation_filter'] = binding
    # Preserve every observation, but never let an old/out-of-order receipt
    # replace a newer page or resurrect an earlier complete body.
    shard['history'].append({'generation': shard['generation'], **incoming})
    old_page = shard['pages'].get(str(page))
    if old_page and instant(old_page['observed_at']) > instant(observed):
        result['revision'] += 1
        return result
    if changed:
        shard['count_changed'] = True
    shard['pages'][str(page)] = incoming
    shard.pop('closing_inventory', None)
    for key, row in zip(keys, rows):
        old = shard['messages'].get(key)
        if not old or instant(old['observed_at']) <= instant(observed):
            if old and old['reviewed'] and row['evidence_complete'] and old['content_fingerprint'] == row['content_fingerprint']:
                row.update(reviewed=True, pending=[], reused_semantic_review=True)
            if old and old != row:
                shard.setdefault('message_history', {}).setdefault(key, []).append(old)
            shard['messages'][key] = row
    signature = digest({'inventory_keys': sorted({key for p in shard['pages'].values() for key in p['message_keys']}),
                        'messages': {k: [v['content_fingerprint'],v['reviewed']] for k,v in shard['messages'].items()}})
    if signature == shard['last_progress'] and shard['stalls'] >= result['limits']['max_stalls']:
        raise ValueError('No-progress budget exhausted; split or change UI surface')
    shard['stalls'] = shard['stalls'] + 1 if signature == shard['last_progress'] else 0
    shard['last_progress'] = signature
    result['revision'] += 1
    return result


def recover_message(plan, ident, receipt):
    result = _checked(plan); shard = result['shards'][ident]; _proof(receipt)
    if receipt.get('generation') != shard['generation'] or receipt.get('query') != shard['query']:
        raise ValueError('Recovery belongs to a different generation/query')
    for key in ('workspace_id','user_id'):
        if receipt.get(key) != result['scope'][key]: raise ValueError('Recovery identity mismatch')
    if receipt.get('identity_verified') is not True: raise ValueError('Verify recovery identity')
    _conversation_filter(shard, receipt)
    observed = receipt['observed_at']; row = message_receipt(receipt['message'],observed)
    key = row['conversation_id']+'/'+row['id']
    if key not in {k for p in shard['pages'].values() for k in p['message_keys']}:
        raise ValueError('Recovery must reference a currently inventoried exact message')
    prior = shard['messages'][key]
    if instant(observed) < instant(prior['observed_at']): raise ValueError('Stale message recovery')
    shard.setdefault('message_history',{}).setdefault(key,[]).append(prior)
    shard['messages'][key] = row
    shard.setdefault('recovery_evidence',[]).append({'message_key':key,'observed_at':observed,'source_artifacts':deepcopy(receipt['source_artifacts'])})
    shard.pop('closing_inventory',None); result['revision'] += 1
    return result


def close_inventory(plan, ident, receipt):
    """Closing UI requery and exact stable ID/version union; never just a count."""
    result = _checked(plan); shard = result['shards'][ident]; _proof(receipt)
    if receipt.get('generation') != shard['generation'] or receipt.get('query') != shard['query']:
        raise ValueError('Closing requery must match current generation/query')
    for key in ('workspace_id', 'user_id'):
        if receipt.get(key) != result['scope'][key]: raise ValueError('Closing identity mismatch')
    if receipt.get('identity_verified') is not True or receipt.get('query_verified') is not True:
        raise ValueError('Verify closing identity/query')
    _conversation_filter(shard, receipt)
    text(receipt.get('known_positive_reference'), 'closing known-positive control')
    total = integer(receipt.get('results_total'), 'closing result count')
    pages = integer(receipt.get('pages_total'), 'closing pages', 1)
    if receipt.get('stable_result_observations') != [total,total]:
        raise ValueError('Closing UI counts must settle on two matching observations')
    keys = receipt.get('message_keys'); versions = receipt.get('content_fingerprints')
    if not isinstance(keys,list) or len(keys) != len(set(keys)) or len(keys) != total:
        raise ValueError('Closing count must equal exact unique ID union')
    if not isinstance(versions,dict) or set(versions) != set(keys):
        raise ValueError('Closing ID union requires current content/version evidence')
    if receipt.get('page_numbers') != list(range(1,pages+1)):
        raise ValueError('Closing query has unread pages')
    inventories = [shard]
    if shard.get('partition_kind') == 'conversation':
        inventories = leaf_shards(result,ident)
        if not shard.get('partition_inventory_complete'):
            raise ValueError('Discovered conversation subset is not a complete parent inventory')
    all_keys = [k for item in inventories for p in item['pages'].values() for k in p['message_keys']]
    current = set(all_keys)
    current_messages = {k:v for item in inventories for k,v in item['messages'].items()}
    if len(all_keys) != len(current):
        raise ValueError('Duplicate source rows across current query pages')
    if set(keys) != current: raise ValueError('Closing source IDs changed; resume missing/changed scope')
    observed = instant(receipt['observed_at'])
    if any(observed < instant(p['observed_at']) for item in inventories for p in item['pages'].values()):
        raise ValueError('Closing requery predates captured pages')
    if any(versions[k] != current_messages[k]['content_fingerprint'] for k in keys):
        raise ValueError('Closing source content changed; recover changed full bodies/tails')
    shard['closing_inventory'] = deepcopy(receipt)
    result['revision'] += 1
    return result


def shard_status(plan, ident):
    shard = plan['shards'][ident]
    if shard['children']:
        children = [shard_status(plan, child) for child in shard['children']]
        extra = (shard.get('partition_kind') == 'conversation' and
                 (not shard.get('partition_inventory_complete') or not shard.get('closing_inventory')))
        if shard.get('partition_kind') == 'conversation' and not extra:
            leaves=leaf_shards(plan,ident)
            current_keys={k for leaf in leaves for p in leaf['pages'].values() for k in p['message_keys']}
            versions={k:leaf['messages'][k]['content_fingerprint'] for leaf in leaves for k in current_keys if k in leaf['messages']}
            extra=(set(shard['closing_inventory']['message_keys']) != current_keys or shard['closing_inventory']['content_fingerprints'] != versions)
        unresolved = set()
        if shard.get('partition_kind') != 'conversation':
            # Date shards overlap. Repeated IDs must agree across leaves and
            # every known parent ID must still have a current child observation.
            versions = {}
            for leaf in leaf_shards(plan,ident):
                for key in {k for page in leaf['pages'].values() for k in page['message_keys']}:
                    versions.setdefault(key,set()).add(leaf['messages'][key]['content_fingerprint'])
            unresolved.update(key for key, value in versions.items() if len(value)>1)
            for key in {k for page in shard['pages'].values() for k in page['message_keys']}:
                if key not in versions:
                    unresolved.add(key)
                elif shard['messages'][key]['content_fingerprint'] not in versions[key]:
                    # A later exact, fully reviewed revision may supersede parent evidence.
                    if not any(key in leaf['messages'] and leaf['messages'][key]['reviewed'] and
                               instant(leaf['messages'][key]['observed_at']) > instant(shard['messages'][key]['observed_at'])
                               for leaf in leaf_shards(plan,ident)):
                        unresolved.add(key)
            extra = bool(unresolved)
        return {'id': ident, 'ready': all(c['ready'] for c in children) and not extra,
                'pending_message_keys': sorted(unresolved),
                'action': 'reconcile_date_partition_ids_and_versions' if unresolved else
                          'reconcile_parent_conversation_inventory_and_closing_union' if extra else 'resume_children',
                'parent_counter_gap_preserved': extra,
                'historical_counter_observations': sorted({p['results_total'] for p in shard['pages'].values() if p['results_total'] is not None}),
                'children': children}
    pages = list(shard['pages'].values())
    reasons = []
    if not pages:
        return {'id': ident, 'ready': False, 'action': 'read_ui_query', 'query': shard['query'], 'reasons': ['no_current_UI_inventory']}
    totals = {p['results_total'] for p in pages}; counts = {p['pages_total'] for p in pages}
    closing = shard.get('closing_inventory')
    if not closing and (shard.get('count_changed') or len(totals) != 1 or len(counts) != 1):
        reasons.append('result_or_page_denominator_changed')
    if not closing and (None in totals or None in counts): reasons.append('denominator_unknown')
    expected_pages = closing['pages_total'] if closing else max([n for n in counts if n is not None], default=0)
    missing = sorted(set(range(1, expected_pages+1)) - {int(p) for p in shard['pages']})
    if missing: reasons.append('missing_pages')
    keys = [k for p in pages for k in p['message_keys']]
    if len(keys) != len(set(keys)): reasons.append('duplicate_results_across_pages')
    if (closing and len(set(keys)) != closing['results_total'] or
            not closing and (len(set(keys)) not in totals or len(totals) != 1)):
        reasons.append('unique_result_count_mismatch')
    if not closing: reasons.append('closing_requery_and_ID_version_union_required')
    pending = sorted(k for k in set(keys) if not shard['messages'][k]['reviewed'])
    if pending: reasons.append('unread_body_attachment_or_thread')
    placeholder_count = sum(shard['messages'][k]['placeholder'] for k in set(keys))
    zone = ZoneInfo(plan['scope']['timezone'])
    local_start,local_end = instant(shard['window_start']).astimezone(zone),instant(shard['window_end']).astimezone(zone)
    daily = local_end <= (local_start+timedelta(days=plan['limits']['min_days']))
    bounded = shard['depth'] < plan['limits']['max_depth'] and not daily
    if not reasons: action = 'window_ready_for_existing_guards'
    elif expected_pages > plan['limits']['max_pages'] or shard.get('count_changed') or shard['stalls'] >= plan['limits']['max_stalls']:
        action = 'split_date_window' if bounded else 'change_UI_surface_or_verified_conversation_partition'
    elif not missing and ('unique_result_count_mismatch' in reasons or 'denominator_unknown' in reasons): action = 'change_UI_surface_or_verified_conversation_partition'
    elif pending: action = 'recover_exact_messages_via_screenshot_or_permalink'
    elif missing: action = 'read_next_missing_page'
    else: action = 'close_with_fresh_UI_requery_and_ID_version_union'
    return {'id': ident, 'ready': not reasons, 'action': action, 'reasons': reasons,
            'missing_pages': missing, 'pending_message_keys': pending,
            'placeholder_count': placeholder_count, 'unique_results': len(set(keys)),
            'expected_results_observed': sorted(totals,key=lambda v:(v is None,v or 0)), 'pages_observed': len(pages),
            'expected_pages_observed': sorted(counts,key=lambda v:(v is None,v or 0)), 'stalls': shard['stalls']}


def split_window(plan, ident):
    result = _checked(plan); shard = result['shards'][ident]
    if shard['children']: return result
    if shard_status(result, ident)['ready']:
        raise ValueError('Preserve completed windows; do not replay them')
    a, b = instant(shard['window_start']), instant(shard['window_end'])
    zone = ZoneInfo(result['scope']['timezone'])
    if shard['depth'] >= result['limits']['max_depth'] or b.astimezone(zone) <= a.astimezone(zone)+timedelta(days=result['limits']['min_days']):
        raise ValueError('Date split limit reached; use a different UI surface or evidenced conversation partition')
    local_mid = (a+(b-a)/2).astimezone(ZoneInfo(result['scope']['timezone']))
    mid = local_mid.replace(hour=0, minute=0, second=0, microsecond=0)
    if not a < mid < b: raise ValueError('No safe calendar-date split remains')
    for start,end in [(a.isoformat(),mid.isoformat()),(mid.isoformat(),b.isoformat())]:
        child = _shard(result['scope'],start,end,ident,shard['depth']+1,shard['final'])
        result['shards'][child['id']] = child; shard['children'].append(child['id'])
    result['revision'] += 1
    return result


def restart_inventory(plan, ident):
    result = _checked(plan); shard = result['shards'][ident]
    if shard['children'] or shard_status(result,ident)['ready']:
        raise ValueError('Do not restart a split or completed window')
    if shard.get('restarts',0) >= result['limits']['max_stalls']:
        raise ValueError('Restart budget exhausted; split or change UI surface')
    shard['generation'] += 1; shard['restarts'] = shard.get('restarts',0)+1
    shard['pages'] = {}; shard['count_changed'] = False; shard['last_progress'] = None; shard['stalls'] = 0
    shard.pop('closing_inventory', None)
    # Old bodies remain located/history-preserved, but only newly inventoried
    # rows with current full evidence can participate in this generation.
    result['revision'] += 1
    return result


def partition_conversations(plan, ident, receipt):
    """Plan only actual observed conversation filters; a subset stays partial."""
    result = _checked(plan); shard = result['shards'][ident]; _proof(receipt)
    if (shard['children'] and shard.get('partition_kind') != 'conversation') or shard_status(result,ident)['ready']:
        raise ValueError('Preserve date-split/completed windows')
    if shard['depth'] >= result['limits']['max_depth']:
        raise ValueError('Partition depth budget exhausted')
    if receipt.get('query') != shard['query']: raise ValueError('Parent query mismatch')
    if receipt.get('identity_verified') is not True or receipt.get('query_verified') is not True:
        raise ValueError('Verify parent inventory identity/query')
    for key in ('workspace_id','user_id'):
        if receipt.get(key) != result['scope'][key]: raise ValueError('Partition identity mismatch')
    instant(receipt['observed_at'])
    rows=receipt.get('partitions')
    if not isinstance(rows,list) or not rows: raise ValueError('Use actually discovered conversation scopes')
    seen=set()
    for row in rows:
        conversation=text(row.get('conversation_id'),'partition conversation ID')
        query=text(row.get('query'),'exact observed partition query')
        if row.get('query_verified') is not True or conversation in seen: raise ValueError('Unverified/duplicate conversation partition')
        _conversation_filter({'conversation_id': conversation}, row)
        seen.add(conversation)
        existing=[result['shards'][child] for child in shard['children'] if result['shards'][child].get('conversation_id')==conversation]
        if existing:
            if existing[0]['query'] != query: raise ValueError('Existing conversation filter changed; retain its scope and review separately')
            continue
        child=_shard(result['scope'],shard['window_start'],shard['window_end'],ident,shard['depth']+1,shard['final'])
        child.update(id=digest([child['id'],conversation,query])[:24],query=query,conversation_id=conversation)
        result['shards'][child['id']]=child;shard['children'].append(child['id'])
    expected={result['shards'][child]['conversation_id'] for child in shard['children']}
    shard.setdefault('partition_history',[]).append(deepcopy(receipt))
    shard.update(partition_kind='conversation',partition_inventory_complete=receipt.get('inventory_complete') is True and seen==expected,
                 partition_evidence=deepcopy(receipt))
    shard.pop('closing_inventory',None)
    result['revision']+=1
    return result


def leaf_shards(plan,ident):
    row=plan['shards'][ident]
    return [row] if not row['children'] else [leaf for child in row['children'] for leaf in leaf_shards(plan,child)]


def final_delta(plan, cutoff):
    result = _checked(plan); end = instant(cutoff)
    if end < instant(result['baseline_end']): raise ValueError('Final cutoff predates baseline end')
    if result.get('final_cutoff') and end <= instant(result['final_cutoff']):
        raise ValueError('Refresh the delta with a later explicit cutoff')
    start = (instant(result['baseline_end'])-timedelta(minutes=5)).isoformat()
    child = _shard(result['scope'],start,cutoff,final=True)
    result['shards'][child['id']] = child; result['final_cutoff'] = cutoff
    result['current_final_id'] = child['id']; result['revision'] += 1
    return result


def status(plan, now):
    _checked(plan); clock = instant(now)
    roots = [s for s in plan['shards'].values() if s['parent'] is None and not s['final']]
    rows = [shard_status(plan,s['id']) for s in roots]
    final = shard_status(plan,plan['current_final_id']) if plan.get('current_final_id') else None
    fresh = bool(final and timedelta(0) <= clock-instant(plan['final_cutoff']) <= timedelta(minutes=5))
    final_leaves = leaf_shards(plan,plan['current_final_id']) if plan.get('current_final_id') else []
    current = bool(final_leaves) and all(all(instant(p['observed_at']) >= instant(plan['final_cutoff']) and instant(p['observed_at']) <= clock for p in s['pages'].values()) and
                                        bool(s.get('closing_inventory')) and instant(s['closing_inventory']['observed_at']) <= clock for s in final_leaves)
    clocks_valid = all(instant(p['observed_at']) <= clock for s in plan['shards'].values() for p in s['pages'].values()) and all(not s.get('closing_inventory') or instant(s['closing_inventory']['observed_at']) <= clock for s in plan['shards'].values())
    return {'run_id': plan['scope']['run_id'], 'revision': plan['revision'], 'windows': rows,
            'final_delta': final, 'final_cutoff_fresh': fresh,
            'ready_for_existing_coverage_guards': bool(clocks_valid and rows and all(r['ready'] for r in rows) and final and final['ready'] and fresh and current),
            'source_coverage_complete': False, 'source_cursors_advanced': False,
            'note': 'Planning receipts never replace verified roster, DM/group-DM, deal-channel, tag, semantic and final-sweep gates.'}
