"""Private, user-controlled career suggestions. No eligibility inference or sends."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import json
import re
from urllib.parse import urlsplit
import operations
from usage_reporting import read, save
from usage_reporting import edit_lock
from functools import wraps

ALLOWED_SIGNALS = {'explicit_goal', 'manager_suggestion', 'demonstrated_work', 'tentative_interest'}
GENERIC_WORDS = {'a', 'an', 'and', 'for', 'the', 'role', 'roles', 'job', 'jobs', 'career', 'work'}


def words(value):
    value = re.sub(r'\bgo[\s-]+to[\s-]+market\b', 'gtm', value.casefold())
    return re.findall(r'[a-z0-9]+', value)


def specific_match(value, role):
    interest = words(value)
    title = words(role['title'])
    distinct = set(interest) - GENERIC_WORDS
    if not distinct:
        return False
    if interest == title:
        return True
    if len(distinct) < 2:
        return False
    return any(interest == title[start:start + len(interest)] for start in range(len(title))) or any(
        interest == words(topic) for topic in role['topics'])


def locked(function):
    @wraps(function)
    def call(folder,*args,**kwargs):
        with edit_lock(folder,'.career-edit.lock'):
            return function(folder,*args,**kwargs)
    return call


def source(value):
    if not isinstance(value, dict) or set(value) != {'author', 'at', 'url', 'excerpt'}:
        raise ValueError('Career evidence needs exact author, clock, URL and excerpt')
    if any(not isinstance(value[k], str) or not 0 < len(value[k]) <= n for k, n in [('author', 160), ('url', 2000), ('excerpt', 2000)]):
        raise ValueError('Invalid career evidence')
    url = urlsplit(value['url'])
    if url.scheme != 'https' or not url.hostname or url.username:
        raise ValueError('Use an actual HTTPS source link')
    operations.clock(value['at'])
    return value


def empty():
    return {'schema_version': 1, 'revision': 0, 'enabled': False, 'desired_hubspot_roles': [], 'signals': [], 'roles': [],
            'decisions': {}, 'coverage': {'state': 'not_reviewed', 'scopes': [], 'checked_at': None}}


def validate(packet):
    if not isinstance(packet, dict) or set(packet)-{'signals', 'roles', 'coverage'}:
        raise ValueError('Career imports contain only signals, roles and source coverage')
    for signal in packet.get('signals', []):
        if not isinstance(signal, dict) or set(signal) != {'kind', 'topic', 'confirmed', 'source'} or signal['kind'] not in ALLOWED_SIGNALS or type(signal['confirmed']) is not bool or not isinstance(signal['topic'], str) or not 1 <= len(signal['topic']) <= 200:
            raise ValueError('Use a supported, attributed career signal')
        source(signal['source'])
    for role in packet.get('roles', []):
        if not isinstance(role, dict) or set(role) != {'title', 'employer', 'url', 'locations', 'topics', 'source', 'verified_open_at', 'requirements_to_check'}:
            raise ValueError('Use a source-backed role, not inferred eligibility')
        for key in ['title', 'employer']:
            if not isinstance(role[key], str) or not 1 <= len(role[key]) <= 200:
                raise ValueError('Invalid role identity')
        if not isinstance(role['url'], str) or urlsplit(role['url']).scheme != 'https' or not urlsplit(role['url']).hostname or urlsplit(role['url']).username:
            raise ValueError('Use the exact HTTPS job description')
        for key in ['locations', 'topics', 'requirements_to_check']:
            if not isinstance(role[key], list) or len(role[key]) > 30 or any(not isinstance(v, str) or not 1 <= len(v) <= 500 for v in role[key]):
                raise ValueError('Invalid role requirements')
        source(role['source'])
        if role['verified_open_at'] is not None:
            operations.clock(role['verified_open_at'])
    coverage = packet.get('coverage')
    if coverage is not None:
        if not isinstance(coverage, dict) or set(coverage) != {'state', 'scopes', 'checked_at'} or coverage['state'] not in {'partial', 'complete', 'not_reviewed'} or not isinstance(coverage['scopes'], list) or any(not isinstance(v, str) or len(v)>200 for v in coverage['scopes']):
            raise ValueError('Career source coverage must be explicit')
        if coverage['checked_at'] is not None:
            operations.clock(coverage['checked_at'])


@locked
def import_packet(folder, packet):
    validate(packet)
    path = Path(folder)/'career-opportunities.json'
    current = read(path, empty())
    result = deepcopy(current)
    # Preserve stable decisions and source-backed history across refreshes.
    for key, identity in [('signals', lambda s: operations.digest([s['kind'], s['topic'], s['source']['url']])),
                          ('roles', lambda r: operations.digest([r['employer'], r['url']]))]:
        values = {identity(v): v for v in result[key]}
        for value in packet.get(key, []):
            values[identity(value)] = value
        result[key] = list(values.values())
    if 'coverage' in packet:
        result['coverage'] = deepcopy(packet['coverage'])
    result['revision'] += 1
    save(path, result)
    return summary(folder)


@locked
def update(folder, body):
    if not isinstance(body, dict) or body.get('action') not in {'enabled', 'decision', 'preferences'}:
        raise ValueError('Choose a career preference or a role decision')
    path = Path(folder)/'career-opportunities.json'
    saved = read(path, empty())
    if type(body.get('revision')) is not int or body['revision'] != saved['revision']:
        raise ValueError('Career suggestions changed; refresh first')
    if body['action'] == 'enabled':
        if set(body) != {'action', 'revision', 'enabled'} or type(body['enabled']) is not bool:
            raise ValueError('Choose whether to surface career opportunities')
        saved['enabled'] = body['enabled']
    elif body['action'] == 'preferences':
        desired = body.get('desired_hubspot_roles')
        if (set(body) != {'action', 'revision', 'enabled', 'desired_hubspot_roles'}
                or type(body['enabled']) is not bool or not isinstance(desired, list)
                or len(desired) > 12 or any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 160
                                           or re.search(r'[\x00-\x1f\x7f]', value) for value in desired)):
            raise ValueError('Choose up to 12 desired HubSpot roles, each at most 160 characters')
        saved['enabled'] = body['enabled']
        saved['desired_hubspot_roles'] = list(dict.fromkeys(value.strip() for value in desired))
    else:
        if set(body) != {'action', 'revision', 'role_id', 'decision'} or body['decision'] not in {'interested', 'saved', 'dismissed', 'new'} or body['role_id'] not in {operations.digest([r['employer'], r['url']]) for r in saved['roles']}:
            raise ValueError('Choose an existing role and supported local decision')
        saved['decisions'][body['role_id']] = body['decision']
    saved['revision'] += 1
    save(path, saved)
    return summary(folder)


def summary(folder, observed=None):
    saved = read(Path(folder)/'career-opportunities.json', empty())
    observed = observed or operations.now()
    roles = []
    if saved['enabled']:
        for role in saved['roles']:
            ident = operations.digest([role['employer'], role['url']])
            decision = saved['decisions'].get(ident, 'new')
            if decision == 'dismissed':
                continue
            matching = [s for s in saved['signals'] if s['confirmed'] and
                        s['kind'] == 'explicit_goal' and specific_match(s['topic'], role)]
            work = [s for s in saved['signals'] if s['confirmed'] and
                    s['kind'] == 'demonstrated_work' and specific_match(s['topic'], role)]
            manager = [s for s in saved['signals'] if s['kind'] == 'manager_suggestion' and s['source']['url'] == role['source']['url']]
            desired = [value for value in saved.get('desired_hubspot_roles', [])
                       if role['employer'].casefold() == 'hubspot' and specific_match(value, role)]
            chosen = decision in {'saved', 'interested'}
            if not matching and not desired and not chosen:
                continue
            verified = role['verified_open_at']
            fresh = bool(verified and timedelta(0) <= observed-operations.clock(verified) <= timedelta(days=7))
            roles.append({**role, 'id': ident, 'decision': decision,
                          'fit_reasons': list(dict.fromkeys((['Your manager shared this role with you.'] if manager else [])+
                              ['Matches your goal of '+s['topic']+'.' for s in matching]+
                              ['You listed '+value+' as a desired HubSpot role.' for value in desired]+
                              ['Matches your work on '+s['topic']+'.' for s in work]+
                              (['You saved this role for later.' if decision == 'saved' else 'You marked this role as interesting.'] if chosen else []))),
                          'fit_evidence': [s['source'] for s in matching+work],
                          'interest_confirmation_needed': False,
                          'posting_state': 'open_recently_verified' if fresh else 'recheck_current_posting',
                          'eligibility_state': 'not_assessed',
                          'eligibility_note': 'Confirm internal mobility requirements, tenure, location/work authorization and any good-standing requirement yourself. Workbench does not infer HR standing from QCI, meeting tone or manager feedback.'})
    return {'enabled': saved['enabled'], 'revision': saved['revision'], 'roles': roles,
            'desired_hubspot_roles': saved.get('desired_hubspot_roles', []),
            'dismissed_count': sum(v == 'dismissed' for v in saved['decisions'].values()),
            'coverage': saved['coverage'], 'private': True, 'external_actions': False,
            'sharing': 'Career signals, excerpts, interests and decisions are local only and excluded from usage reporting.'}
