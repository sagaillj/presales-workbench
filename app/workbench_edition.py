"""The Workbench edition is presentation metadata from the signed-in Slack profile."""
from datetime import datetime, timedelta, timezone
import re

from manager_continuity import clip, moment, obj, source

SLACK_ID = re.compile(r'[UW][A-Z0-9]{8,15}')
MANAGER = re.compile(r'^(?:(?:senior|associate|principal|global|regional|group)\s+)*(?:manager|director|head)\b|\b(?:people manager|engineering manager)\b',re.I)
IC = re.compile(r'\b(?:solutions? engineer|solutions? architect|solutions? consultant|solutions? specialist|presales consultant|technical consultant|account executive|account manager|product manager|project manager|program manager|customer success manager)\b',re.I)


def initials(name):
    words = re.findall(r'[^\W\d_]+',clip(name,100),re.UNICODE)
    if len(words)==1:
        return words[0][:2].upper()
    return (words[0][0]+words[-1][0]).upper() if words else ''


def parse_native(data):
    # The connector returns a markdown-like report for this exact profile.
    if not isinstance(data,dict) or not isinstance(data.get('result'),str):
        return {}
    values={}
    for line in data['result'].splitlines():
        key,sep,value=line.partition(':')
        if sep and key in {'User ID','Real Name','Display Name','Email','Title'}:
            values[key]=clip(value,200)
    return values


def classify(title):
    if MANAGER.search(title):
        return 'manager'
    if IC.search(title):
        return 'ic'
    return None


def receipt(profile, native, *, now=None):
    current=now or datetime.now(timezone.utc)
    slack=parse_native(native)
    own=obj(profile.get('identity'))
    email=clip(own.get('email'),160).casefold()
    slack_id=slack.get('User ID','')
    if not email or slack.get('Email','').casefold()!=email or not SLACK_ID.fullmatch(slack_id):
        raise ValueError('The signed-in Slack profile does not match this Workbench email.')
    title=slack.get('Title','')
    return {'email':email,'title':title,'name':slack.get('Real Name') or own.get('name') or slack.get('Display Name'),
            'source_url':'https://app.slack.com/team/'+slack_id,'slack_id':slack_id,'verified':True,
            'observed_at':current.isoformat(),'edition':classify(title)}


def public(observation, email=None, *, manager_scope=False, name=None, now=None):
    current=now or datetime.now(timezone.utc)
    if manager_scope:
        return {'edition':'manager','initials':initials(name),'verified':True}
    opening=obj(observation)
    at=moment(opening.get('observed_at'))
    if (opening.get('verified') is True and opening.get('email')==clip(email,160).casefold()
            and source(opening.get('source_url'),('slack.com',)) and at
            and timedelta(0)<=current-at<=timedelta(days=180)
            and opening.get('edition') in {'manager','ic'}):
        return {'edition':opening['edition'],'initials':initials(opening.get('name')),'verified':True}
    return {'edition':None,'initials':'','verified':False}
