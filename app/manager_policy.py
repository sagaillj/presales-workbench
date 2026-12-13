"""Shared, source-specific authority for local manager reads."""
import hashlib
import json
import re

import automation_preferences
import workbench_edition
from manager_continuity import obj
from orientation import recurring_source_covered


def source_enabled(profile, key, *, recurring=True):
    request = obj(obj(profile.get('read_requests')).get(key))
    if request.get('requested') is not True:
        return False
    if recurring and not recurring_source_covered(profile, key):
        return False
    # The setup request keeps this label after the orientation receipt arrives.
    if request.get('status') == 'awaiting_chat_approval':
        first = obj(obj(profile.get('onboarding')).get('first_run'))
        return bool(first.get('authorization_reference') and any(
            row.get('source') == key and row.get('status') in ('complete', 'partial')
            for row in first.get('coverage', []) if isinstance(row, dict)))
    return request.get('status') in (None, 'approved', 'verified') and (
        recurring or request.get('status') in ('approved', 'verified') or
        recurring_source_covered(profile, key))


def team_access(profile, scope):
    """A roster or a requested source is never sufficient on its own."""
    identity = obj(profile.get('identity'))
    email = str(identity.get('email') or '').casefold()
    prefs = obj(profile.get('leadership'))
    if (not scope or identity.get('verified') is not True or email != scope['email']
            or prefs.get('source_reads_enabled') is not True
            or workbench_edition.public(profile.get('edition'), email)['edition'] != 'manager'):
        return {}
    schedule = obj(profile.get('schedules'))
    recurring = bool(schedule.get('authorization')) and schedule.get('recurring_requested', True) is True
    allowed = {key for key in ('calendar','hex','crm','slack')
               if source_enabled(profile, key, recurring=recurring)}
    features = automation_preferences.state(profile)['features']
    if not features.get('slack_action_capture'):
        allowed.discard('slack')
    crm = obj(profile.get('hubspot'))
    if not re.fullmatch(r'[1-9][0-9]*', str(crm.get('portal_id', ''))):
        allowed.discard('crm')
    workspace = scope.get('slack_workspace_id')
    if not workspace or identity.get('slack_workspace_id', workspace) != workspace:
        allowed.discard('slack')
    auth = [scope,identity,profile.get('edition'),prefs,profile.get('read_requests'),
            profile.get('onboarding',{}).get('first_run'),schedule,features,crm]
    return {'allowed': sorted(allowed), 'crm': crm, 'workspace': workspace,
            'slack_id':identity.get('slack_id') or obj(profile.get('edition')).get('slack_id'),
            'revision': hashlib.sha256(json.dumps(auth,sort_keys=True).encode()).hexdigest()}


def crm_matches(data, email, expected, owner=None):
    portal = str(expected)
    user = obj(data.get('userInformation'))
    return (bool(re.fullmatch(r'[1-9][0-9]*', portal))
            and str(data.get('accountId')) == portal
            and (owner in (None,'') or (str(user.get('ownerId')) == str(owner)
                 and str(data.get('ownerId',owner)) == str(owner)))
            and str(user.get('email', '')).casefold() == email
            and all(str(row[key]).casefold() == value
                    for row in (data, user)
                    for key, value in (('email', email), ('accountId',portal), ('portalId',portal),('hubId',portal))
                    if key in row))


def slack_matches(data, email, workspace, owner=None):
    text = data.get('result')
    if not workspace or not isinstance(text,str):
        return False
    def fields(pattern, *keys):
        values = re.findall('^(?:'+pattern+r'):[ \t]*(.*)$',text,re.MULTILINE|re.IGNORECASE)
        values += [data[key] for key in keys if key in data]
        return {str(value).strip().casefold() for value in values}
    ids = fields('User ID','user_id','userId')
    return (fields('Email','email') == {email}
            and fields('Workspace ID|Team ID','team_id','workspace_id','teamId','workspaceId') == {workspace.casefold()}
            and len(ids) == 1 and bool(re.fullmatch('[uw][a-z0-9]+',next(iter(ids))))
            and (not owner or ids == {owner.casefold()}))
