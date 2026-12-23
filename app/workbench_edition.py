"""The Workbench edition is presentation metadata from the signed-in Slack profile."""
from datetime import datetime, timedelta, timezone
from time import monotonic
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


def avatar(slack_id,*values):
    """Use only direct Slack-hosted profiles, never an arbitrary image URL."""
    if not isinstance(slack_id,str) or not SLACK_ID.fullmatch(slack_id):
        return None
    for value in values:
        if not isinstance(value,str) or len(value)>350:
            continue
        value = value.strip()
        if (re.fullmatch(r'https://ca\.slack-edge\.com/[A-Z0-9]+-'+slack_id+r'-[0-9a-fA-F]+-(?:24|32|48|72|192|512|1024)',value)
                or re.fullmatch(r'https://avatars\.slack-edge\.com/\d{4}-\d\d-\d\d/[a-zA-Z0-9_-]+\.(?:png|jpg|jpeg|webp)',value)):
            return value
    return None


def parse_native(data):
    # The connector returns a markdown-like report for this exact profile.
    if not isinstance(data,dict):
        return {}
    values={}
    record = obj(data.get('profile'))
    for item in (data,record):
        for key,field in [('user_id','User ID'),('real_name','Real Name'),('display_name','Display Name'),
                          ('email','Email'),('title','Title')]:
            if item.get(key):
                values[field]=clip(item[key],200)
    for line in str(data.get('result','')).splitlines():
        key,sep,value=line.partition(':')
        if sep and key in {'User ID','Real Name','Display Name','Email','Title','Profile Image','Profile Picture','Image URL','Avatar URL','Photo URL','Image 192','Image 512','image_192','image_512','image_original'}:
            value = clip(value,350)
            if key in {'Email','User ID'} and key in values and values[key]!=value:
                return {}
            values[key]=value
    for item in (data,record):
        if ((item.get('email') and clip(item['email']).casefold()!=values.get('Email','').casefold())
                or (item.get('user_id') and item['user_id']!=values.get('User ID'))):
            return {}
    fields = ('image_512','image_192','image_original','image_72','avatar_url')
    values['avatar_url'] = avatar(values.get('User ID'),
        *(item.get(key) for item in (record,data) for key in fields),
        *(values.get(key) for key in ('Image 512','Image 192','Profile Image','Profile Picture','Image URL','Avatar URL','Photo URL',*fields)))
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
    if (not email or slack.get('Email','').casefold()!=email or not SLACK_ID.fullmatch(slack_id)
            or (own.get('slack_id') and own['slack_id'] != slack_id)):
        raise ValueError('The signed-in Slack profile does not match this Workbench email.')
    team = own.get('slack_workspace_id')
    if team:
        known = [str(item[key]) for item in (native,obj(native.get('profile')))
                 for key in ('team_id','workspace_id','teamId','workspaceId') if key in item]
        known.extend(re.findall(r'^(?:Workspace ID|Team ID):[ \t]*(.*)$',
                                str(native.get('result','')),re.I|re.M))
        if any(value.strip()!=team for value in known):
            raise ValueError('The Slack workspace does not match the saved profile.')
    title=slack.get('Title','')
    return {'email':email,'title':title,'name':slack.get('Real Name') or own.get('name') or slack.get('Display Name'),
            **({'avatar_url':slack['avatar_url']} if slack.get('avatar_url') else {}),
            'source_url':'https://app.slack.com/team/'+slack_id,'slack_id':slack_id,'verified':True,
            'observed_at':current.isoformat(),'edition':classify(title)}


def directory_photo(result, evidence):
    """Search can return a photo that Slack omits from its profile response."""
    text = obj(result).get('results')
    if not isinstance(text,str) or len(text)>100000:
        return None
    matches = []
    for block in re.split(r'^### Result .+$',text,flags=re.M)[1:]:
        emails = re.findall(r'^Email:[ \t]*(.*)$',block,re.M)
        ids = re.findall(r'^User ID:[ \t]*(.*)$',block,re.M)
        if [email.strip().casefold() for email in emails] != [evidence['email']]:
            continue
        if ids != [evidence['slack_id']]:
            return None
        photos = re.findall(r'^Profile Pic: \[Photo\]\(([^()\s]+)\)$',block,re.M)
        if len(photos)!=1:
            return None
        matches.append(avatar(evidence['slack_id'],photos[0]))
    return matches[0] if len(matches)==1 else None


def signed_in_receipt(profile,client,thread,native):
    deadline=monotonic()+12
    result=native(client,thread,'slack.slack_read_user_profile',
                  {'response_format':'detailed'},deadline)
    proof=receipt(profile,result)
    if not proof.get('avatar_url'):
        username=proof['email'].partition('@')[0]
        if re.fullmatch(r'[a-z0-9][a-z0-9_.+-]{0,63}',username):
            search=native(client,thread,'slack.slack_search_users',
                          {'keywords':[username],'natural_language_query':'',
                           'response_format':'detailed','limit':10},deadline)
            photo=directory_photo(search,proof)
            if photo:
                proof['avatar_url']=photo
    return proof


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
