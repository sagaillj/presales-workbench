"""Verified native Work connections for the private out-of-office planner."""
from contextlib import contextmanager
import json
import re
import subprocess
from time import sleep
from threading import Thread

from dfy_runner import AppServer, cli_binary, profile_matches
from usage_reporting import read

CONFIG = 'ooo-connections.json'


def config(folder):
    return read(folder/CONFIG,{})


def provider_payload(result):
    structured = result.get('structuredContent')
    if isinstance(structured,dict):
        return structured
    for part in result.get('content',[]):
        if part.get('type')!='text':
            continue
        try:
            parsed = json.loads(part['text'])
        except (ValueError,KeyError):
            continue
        if isinstance(parsed,dict):
            return parsed
    return {}


class WorkConnections:
    def __init__(self,root,settings):
        self.root,self.settings = root,settings

    def capabilities(self):
        return {'primary':False,'shared':False,'gmail':False,'slack':bool(cli_binary() and
                self.settings.get('slack_id') and self.settings.get('native_slack_status'))}

    @contextmanager
    def _thread(self):
        binary = cli_binary()
        if not binary:
            raise ValueError('The signed-in Work Codex connection is unavailable.')
        try:
            with AppServer(binary,self.root) as client:
                ident = client.start_thread(canary=True)
                yield client,ident
        except (OSError,RuntimeError,TimeoutError,subprocess.SubprocessError) as exc:
            raise ValueError('The Work connector could not verify the requested operation.') from exc

    def _slack_profile(self,client,thread):
        payload = provider_payload(client.tool(thread,'slack.slack_read_user_profile',{'response_format':'detailed'}))
        profile = payload.get('profile',payload)
        summary = payload.get('result','')
        fields = dict(re.findall(r'^(User ID|Email|Status):[ \t]*(.*)$',summary,re.MULTILINE)) if isinstance(summary,str) else {}
        email = profile.get('email',fields.get('Email'))
        ident = payload.get('user_id') or profile.get('id') or fields.get('User ID')
        if email!=self.settings.get('email') or ident!=self.settings.get('slack_id'):
            raise ValueError('The signed-in Slack identity no longer matches Workbench.')
        if 'status_text' in profile:
            return {field:profile.get(field) for field in ('status_text','status_emoji','status_expiration')}
        if 'Status' in fields and not fields['Status'].strip():
            return {'status_text':'','status_emoji':'','status_expiration':0}
        return {'status_text':None,'status_emoji':None,'status_expiration':None}

    def read_slack(self):
        with self._thread() as (client,thread):
            return self._slack_profile(client,thread)

    def set_slack(self,payload):
        required = {'status_text','status_emoji','status_expiration'}
        if (set(payload)!=required or not isinstance(payload['status_text'],str) or len(payload['status_text'])>100
                or payload['status_emoji'] not in {'',':palm_tree:'}
                or type(payload['status_expiration']) is not int or payload['status_expiration']<0):
            raise ValueError('Use an exact Workbench Slack status and expiry.')
        with self._thread() as (client,thread):
            self._slack_profile(client,thread)
            result = provider_payload(client.tool(thread,'slack.slack_update_user_profile',{'profile_patch':payload}))
            response = result.get('profile',result)
            if all(response.get(field)==payload[field] for field in required):
                return {field:response[field] for field in required}
            return self._slack_profile(client,thread)

    def read_calendar(self,calendar_id,event_id):
        if calendar_id not in {'primary',self.settings.get('shared_calendar_id')}:
            raise ValueError('This is not a configured Workbench vacation calendar.')
        with self._thread() as (client,thread):
            identity = client.tool(thread,'google_calendar.get_profile',{})
            if not profile_matches(identity,self.settings['email']):
                raise ValueError('The signed-in Calendar identity no longer matches Workbench.')
            return provider_payload(client.tool(thread,'google_calendar.read_event',
                                                {'calendar_id':calendar_id,'event_id':event_id}))


def start_worker(root,folder,settings_loader=None):
    def poll():
        import ooo
        while True:
            try:
                settings = settings_loader() if settings_loader else config(folder)
                if settings:
                    ooo.tick(folder,settings,WorkConnections(root,settings))
            except (OSError,ValueError,KeyError,TypeError):
                # User-directed retries and step receipts remain in their ledger.
                pass
            sleep(45)
    Thread(target=poll,name='workbench-out-of-office',daemon=True).start()
