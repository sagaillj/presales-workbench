"""Bounded, read-only pipeline intake for the current manager's due reports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from time import monotonic

from contributor_profile import merge_packet
from manager_continuity import clip, moment, obj, rows
from manager_sources import crm_filter, native, normalized, signed_in

MAX_WORKERS = 3
SOURCE_SECONDS = 85
PAGE_SIZE = 100
MAX_PAGES = 8
OWNER = 'solutions_engineer_owner'
STATUS = 'solutions_engineer_status_53'
STATUSES = ('Active', 'Tracking')


def lanes(scope, initial, weekly):
    """Re-use the installed cadence and keep Hex to one scoped team read."""
    baseline = {row['member']: set(row['lanes']) for row in initial}
    due = {row['member'] for row in weekly if row['pipeline']}
    reports = scope['members']
    crm = [row['id'] for row in reports if row['id'] in due
           or 'pipeline' in baseline.get(row['id'], ())]
    hex_due = weekly or any(needed & {'hex_scorecard', 'hex_capacity'} for needed in baseline.values())
    hex_members = [row['id'] for row in reports if row.get('work_email')] if hex_due else []
    count = min(MAX_WORKERS, len(crm))
    return {'hubspot': [crm[index::count] for index in range(count)],
            'hex': {'member_ids': hex_members} if hex_members else None}


def owner_id(call, member):
    email = member.get('work_email')
    if not email:
        return None
    data = call('hubspot.search_owners', {'searchQuery': email, 'ownerIds': None,
                                         'limit': 4, 'offset': None})
    matches = [row for row in rows(data.get('owners')) if row.get('isActive') is True
               and normalized(row.get('name')) == normalized(member['name'])
               and str(row.get('email') or email).casefold() == email.casefold()]
    if len(matches) == 1 and str(matches[0].get('ownerId', '')).isdigit():
        return str(matches[0]['ownerId'])
    return None


def search_open(call, owners, owner_property, status_property):
    """Keep the full, narrow membership read so moves and closures are visible."""
    filters = [
        {**crm_filter(owner_property, 'IN', None), 'values': list(owners)},
        {**crm_filter(status_property, 'IN', None), 'values': list(STATUSES)},
        crm_filter('hs_is_closed', 'EQ', 'false'),
    ]
    args = {'objectType': 'DEAL', 'query': None, 'offset': None, 'limit': PAGE_SIZE,
            'filterGroups': [{'associatedWith': [], 'filters': filters}],
            'sorts': [{'propertyName': 'hs_object_id', 'direction': 'ASCENDING'}],
            'properties': ['dealname', 'closedate', 'dealstage', owner_property, status_property, 'hs_is_closed']}
    found = {}
    total = None
    offsets = set()
    for _ in range(MAX_PAGES):
        result = call('hubspot.search_crm_objects', args.copy())
        page = result.get('results')
        reported = result.get('total')
        if (not isinstance(page, list) or type(reported) is not int
                or reported < 0 or total is not None and total != reported):
            break
        total = reported
        for row in page:
            props = obj(obj(row).get('properties'))
            ident = str(obj(row).get('id', ''))
            if (not ident.isdigit() or ident in found or str(props.get(owner_property)) not in owners
                    or props.get(status_property) not in STATUSES or props.get('hs_is_closed') not in (False, 'false')
                    or not clip(props.get('dealname'), 180)):
                return found, False
            found[ident] = props
        if len(found) == total:
            return found, True
        if not page or len(found) > total:
            break
        next_offset = result.get('offset')
        if type(next_offset) is not int or next_offset <= (args['offset'] or 0) or next_offset in offsets:
            break
        offsets.add(next_offset)
        args['offset'] = next_offset
    return found, False


def collect_shard(root, email, config, members, observed, deadline, connect):
    receipts = {member['id']: {'state': 'partial', 'reason': 'HubSpot connection unavailable.'}
                for member in members}
    try:
        with connect(root) as (client, thread):
            def call(tool, args):
                return native(client, thread, tool, args, deadline)

            identity = call('hubspot.get_user_details', {'include': ['USER_INFORMATION']})
            portal = str(identity.get('accountId', ''))
            actual = str(obj(identity.get('userInformation')).get('email', '')).casefold()
            expected_portal = str(config.get('portal_id') or '')
            if not portal.isdigit() or actual != email or expected_portal and portal != expected_portal:
                return {key: {'state': 'partial', 'reason': 'HubSpot account or portal was unverified.'}
                        for key in receipts}
            owners = {}
            for member in members:
                owner = owner_id(call, member)
                if owner:
                    owners.setdefault(owner, []).append(member['id'])
                receipts[member['id']]['reason'] = 'HubSpot owner match was unverified.'
            matched = {owner: ids[0] for owner, ids in owners.items() if len(ids) == 1}
            if not matched:
                return receipts
            owner_property = config.get('se_owner_property') or OWNER
            status_property = config.get('se_status_property') or STATUS
            deals, complete = search_open(call, matched, owner_property, status_property)
            for owner, member in matched.items():
                if not complete:
                    receipts[member]['reason'] = 'HubSpot pagination or deal ownership was incomplete.'
                    continue
                current = []
                for ident, props in deals.items():
                    if str(props[owner_property]) != owner:
                        continue
                    close = moment(props.get('closedate'))
                    current.append({'portal_id': portal, 'deal_id': ident, 'name': clip(props['dealname'], 180),
                                    'status': props[status_property], 'open': True, 'owner_verified': True,
                                    'close_date': close.date().isoformat() if close else None,
                                    'stage_id': clip(props.get('dealstage'), 80),
                                    'deal_url': f'https://app.hubspot.com/contacts/{portal}/record/0-3/{ident}'})
                receipts[member] = {'state': 'verified', 'portal_id': portal,
                                    'pipeline': {'checked_at': observed.isoformat(), 'verified': True,
                                                 'inventory_complete': True, 'expected_count': len(current),
                                                 'deals': current}}
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError):
        pass
    return receipts


def collect(root, scope, groups, config, *, connect=signed_in):
    """Independent connector sessions are read-only and make no model turns."""
    started = monotonic()
    observed = datetime.now(timezone.utc)
    by_id = {row['id']: row for row in scope['members']}
    results = {}
    if groups:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = [pool.submit(collect_shard, root, scope['email'], config,
                                   [by_id[member] for member in group], observed,
                                   started + SOURCE_SECONDS, connect) for group in groups]
            for future in futures:
                results.update(future.result())
    portals = {row['portal_id'] for row in results.values() if row['state'] == 'verified'}
    if len(portals) > 1:
        return {key: {'state': 'partial', 'reason': 'HubSpot connector returned conflicting portals.'}
                for key in results}
    return results


def record(pilot, scope, results, initial, weekly):
    """Commit complete inventories. A blocked batch cannot erase saved deals."""
    latest = pilot.scope()
    if latest != scope:
        raise ValueError('The verified manager roster changed during intake.')
    baseline = {row['member'] for row in initial if 'pipeline' in row['lanes']}
    weeks = {row['member']: row['week'] for row in weekly if row['pipeline']}
    updates = {}
    for member, result in results.items():
        if result['state'] != 'verified':
            continue
        pipeline = result['pipeline']
        data = {'pipeline_reviews': [pipeline]}
        if member in baseline:
            data['initial_review'] = {'pipeline': {
                'state': 'verified', 'checked_at': pipeline['checked_at'],
                'source_url': f"https://app.hubspot.com/contacts/{result['portal_id']}/objects/0-3/views/all",
            }}
        # The coordinator seals the weekly lane only after it has reconciled
        # material deltas and verified any intervention evidence.
        updates[member] = data
    if updates:
        merge_packet(pilot.profile_path(), scope, {'owner_email': scope['email'], 'verified': True,
                     'observed_at': datetime.now(timezone.utc).isoformat(), 'people': updates})
    return {member: {key: value for key, value in result.items() if key != 'pipeline'}
            | {'open_deals': result['pipeline']['expected_count'], 'week': weeks.get(member)}
            if result['state'] == 'verified' else result for member, result in results.items()}
