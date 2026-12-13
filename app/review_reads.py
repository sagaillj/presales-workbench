"""Repeat only a known read operation with the exact, immutable payload."""
import json
from email.utils import parsedate_to_datetime
from math import ceil
import time
from time import monotonic, sleep
from random import uniform
import review_budget as budget


def classify(reply):
    """Only recognize transport errors, never classify a customer's message text."""
    if not isinstance(reply,dict):
        return 'unverified',0
    detail=reply.get('structuredContent')
    if detail is None and reply.get('content'):
        from hourly_review import payload
        detail=payload(reply)
    if not isinstance(detail,dict):
        detail={}
    code=detail.get('error') or reply.get('error')
    status=next((int(value) for obj in (reply,detail) for value in (obj.get('statusCode'),obj.get('status'))
                 if str(value).isascii() and str(value).isdigit() and len(str(value))==3 and int(value)>=400),None)
    if (not reply.get('isError') and not code and not status and reply.get('ok') is not False
            and detail and detail.get('ok') is not False):
        return None,0
    if isinstance(code,dict):
        code=code.get('code')
    if status==401 or code in ('invalid_auth','not_authed','unauthenticated','token_expired','token_revoked'):
        return 'sign_in',0
    if status==403 or code in ('forbidden','missing_scope','access_denied','permission_denied'):
        return 'permission',0
    headers=detail.get('headers') or reply.get('headers') or {}
    hint=detail.get('retry_after',reply.get('retry_after'))
    if hint is None and isinstance(headers,dict):
        hint=headers.get('Retry-After',headers.get('retry-after'))
    if status==429 or code in ('ratelimited','rate_limited') or (status==503 and hint is not None):
        try:
            delay=float(hint)
        except (TypeError,ValueError,OverflowError):
            try:
                delay=max(0,ceil(parsedate_to_datetime(str(hint)).timestamp()-time.time()))
            except (TypeError,ValueError,OverflowError,OSError):
                delay=30
        return 'throttled',delay if 0<=delay<=86400 else 86400
    if status in (408,500,502,503,504) or code in ('service_unavailable','internal_error','request_timeout'):
        return 'transient',0
    return 'unverified',0


class SlackPages:
    """A single paused source cannot hold up the other lanes."""
    tools={'slack_search_public_and_private','slack_read_channel','slack_read_thread'}

    def __init__(self,folder,run,deadline,invoke,*,clock=monotonic,wait=sleep,authorized=lambda: True):
        self.folder,self.run,self.deadline,self.invoke=folder,run,deadline,invoke
        self.clock,self.wait,self.authorized=clock,wait,authorized
        self.halt=None

    def __call__(self,tool,inputs):
        if tool not in self.tools or self.halt:
            raise ValueError('Slack intake is not available for that operation.')
        payload=json.dumps(inputs,allow_nan=False)
        prior=None
        for attempt in range(budget.MAX_RETRIES+1):
            left=self.deadline-self.clock()
            if left<=0 or not self.authorized():
                raise TimeoutError('Slack budget ended or source approval changed.')
            permit=budget.receipt(self.folder,'open',self.run,lane='slack',kind='page',
                                  route='connector',retry_of=prior)
            if not permit['admitted']:
                self.halt=permit['reason']
                raise TimeoutError('Read budget exhausted')
            prior=permit['ticket']
            reply=None
            try:
                reply=self.invoke(tool,json.loads(payload),min(12,left,permit['timeout_ms']/1000))
                reason,delay=classify(reply)
                if not self.authorized():
                    reason='unsafe'
            except TimeoutError:
                reason,delay='timeout',0
            except (ConnectionError,OSError):
                reason,delay='transient',0
            except (RuntimeError,TypeError,ValueError,KeyError):
                reason,delay='unverified',0
            state=('completed' if not reason else 'timed_out' if reason=='timeout' else
                   'failed' if reason in budget.RETRYABLE else 'blocked')
            stamped=budget.receipt(self.folder,'finish',self.run,ticket=prior,
                                   state=state,reason=reason,retry_after=delay)
            if stamped['state']=='completed':
                return reply
            if reason is None:
                reason='timeout'
            # Cursor recovery belongs to the page decoder, not the transport.
            if reason=='unverified' and isinstance(reply,dict):
                return reply
            pause=max(delay,uniform(.3,1)*2**attempt)
            if (reason not in budget.RETRYABLE or attempt>=budget.MAX_RETRIES or
                    self.clock()+pause>=self.deadline):
                self.halt=reason
                raise ValueError('Slack read needs reconciliation.')
            self.wait(pause)
