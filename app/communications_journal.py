"""Private transactional page checkpoints and separate per-version decisions."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from usage_reporting import read, save


class ExpiredCursor(ValueError):
    pass

DATABASE = 'communications.sqlite3'
MANIFEST = 'communications-pending.json'
GMAIL_SCOPE = '(in:inbox OR in:sent)'
ERRORS = (OSError, TimeoutError, RuntimeError, ValueError, TypeError, KeyError, AttributeError)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def grants_revision(profile):
    # An unrelated CRM setting must not invalidate a successful mail interval.
    identity = profile.get('identity', {})
    requests = profile.get('read_requests', {})
    consent = profile.get('schedules', {}).get('authorization', {})
    return digest([identity.get('email'), identity.get('verified'),
                   profile.get('edition', {}).get('edition'),
                   {k:requests.get(k) for k in ('email', 'slack')},
                   {k:consent.get(k) for k in ('owner','authorized_at','reference','state','local_polling')}])


def connect(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / DATABASE
    path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(path, timeout=4)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS windows (
            scope TEXT, lane TEXT, since INTEGER, until_at INTEGER, staged INTEGER,
            token TEXT, state TEXT, PRIMARY KEY(scope,lane));
        CREATE TABLE IF NOT EXISTS candidates (
            scope TEXT, source TEXT, id TEXT, version TEXT, body TEXT, state TEXT,
            first_seen INTEGER, run_id TEXT, PRIMARY KEY(scope,id,version));
        CREATE TABLE IF NOT EXISTS rotations (
            scope TEXT, lane TEXT, last_attempt INTEGER, PRIMARY KEY(scope,lane));
        CREATE INDEX IF NOT EXISTS todo ON candidates(scope,state,first_seen);
    """)
    return db


class Journal:
    def __init__(self, folder, email, edition, grants, *, preview=False):
        self.folder, self.email, self.edition = Path(folder), email.casefold(), edition
        self.grants = grants
        self.preview = preview
        self.scopes = {}
        self.windows = []
        self.calls = 0
        self.mapped = set()

    def bind(self, source, *identity):
        self.scopes[source] = digest([self.email, self.edition, self.grants, source, *identity])

    def read_window(self, source, lane, start, end):
        if not self.preview:
            with closing(connect(self.folder)) as db:
                row = db.execute('SELECT * FROM windows WHERE scope=? AND lane=?',
                                 (self.scopes[source], lane)).fetchone()
            if row:
                if row['state'] != 'checked':
                    return row['since'], row['until_at'], row['token'], row['staged']
                start = row['staged']
        return start, end, None, start

    def put(self, source, lane, left, right, staged, token, state, rows):
        # The page's next cursor and every returned ID become durable in one commit.
        scope = self.scopes[source]
        if state == 'checked':
            staged = right
        if not self.preview:
            with closing(connect(self.folder)) as db, db:
                for row in rows:
                    # An older pending snapshot cannot represent a new edit. Keep
                    # its proof for the daily reconciliation instead of hiding it.
                    db.execute("""UPDATE candidates SET state='daily' WHERE scope=? AND id=?
                                  AND version<>? AND state='pending'""", (scope, row['key'], row['version']))
                    db.execute("""INSERT OR IGNORE INTO candidates
                                  VALUES(?,?,?,?,?,'pending',?,NULL)""",
                               (scope, source, row['key'], row['version'], json.dumps(row), right))
                db.execute('INSERT OR REPLACE INTO windows VALUES(?,?,?,?,?,?,?)',
                           (scope, lane, left, right, staged, token, state))

    def page(self, source, lane, start, end, fetch, *, pages=4):
        """Resume an incomplete fixed interval first. Never combine a cursor with new bounds."""
        left, right, cursor, staged = self.read_window(source, lane, start, end)
        seen, found = set(), []
        state = 'bounded'
        for _ in range(pages):
            if left > right or right > end:
                state = 'clock_conflict'
                break
            try:
                self.calls += 1
                rows, token, terminal = fetch(left, right, cursor)
                if token and (not isinstance(token, str) or token == cursor or token in seen):
                    state = 'cursor_conflict'
                    self.put(source, lane, left, right, staged, None, state, rows)
                    found.extend(rows)
                    break
                if terminal and token:
                    raise ValueError('Conflicting end marker')
            except ERRORS as exc:
                # Retain the cursor on transient errors. Expiry restarts the exact
                # interval with deduplication, never a query using newer bounds.
                state = 'unavailable'
                if isinstance(exc, ExpiredCursor):
                    cursor = None
                self.put(source, lane, left, right, staged, cursor, state, [])
                break
            state = 'checked' if terminal else 'bounded'
            self.put(source, lane, left, right, staged, token, state, rows)
            found.extend(rows)
            if terminal:
                staged = right
                if right == end:
                    break
                left, right, cursor, state = right, end, None, 'catch_up'
                seen.clear()
            elif token:
                seen.add(token)
                cursor = token
            else:
                break
        self.windows.append({'source': source, 'lane': lane, 'after': left, 'before': right,
                             'staged_through': staged, 'state': state})
        return found, state

    def gmail(self, call, start, end):
        self.bind('gmail', GMAIL_SCOPE)
        def fetch(left, right, token):
            args = {'query': f'after:{left-1} before:{right} {GMAIL_SCOPE}', 'max_results': 100}
            if token:
                args['next_page_token'] = token
            data = call('gmail.search_email_ids', args)
            if token and data.get('error') in ('invalid_page_token','expired_page_token'):
                raise ExpiredCursor()
            ids, token = data.get('message_ids'), data.get('next_page_token')
            if (not isinstance(ids, list) or any(not isinstance(i, str) or not i.strip() for i in ids)
                    or token is not None and not isinstance(token, str)):
                raise ValueError('Unverified Gmail ID inventory')
            return [{'key': i, 'version': digest(i)} for i in ids], token, not token
        return self.page('gmail', 'inbox_sent', start, end, fetch, pages=8)

    def slack(self, call, owner, start, end, channels):
        import slack_fast
        from slack_daily_scan import formatted_end
        self.mapped = set(channels)
        direct_lanes = ('direct_dms', 'group_dms')
        dm_start = start
        if not self.preview:
            # A combined-query cursor cannot resume an individual DM lane.
            # Start new lanes at the last fully staged combined boundary;
            # the exact-ID journal deduplicates already captured pages.
            with closing(connect(self.folder)) as db:
                previous = db.execute('SELECT staged FROM windows WHERE scope=? AND lane=?',
                                      (self.scopes['slack'], 'direct_and_group_dms')).fetchone()
            if previous and previous['staged'] <= end:
                dm_start = previous['staged']
        lanes = [('direct_dms', {'channel_types': 'im'}, ()),
                 ('group_dms', {'channel_types': 'mpim'}, ()),
                 ('verified_user_tag', {'channel_types': 'public_channel,private_channel',
                                        'filters': f'to:<@{owner}>'}, ())]
        # Stable sets keep a continuation bound to its exact channel query.
        groups = [tuple(channels[i:i+16]) for i in range(0, len(channels), 16)]
        if groups:
            def name(group):
                return 'mapped:' + ','.join(group)
            selected = groups[0]
            if not self.preview:
                scope = self.scopes['slack']
                with closing(connect(self.folder)) as db, db:
                    for group in groups:
                        db.execute("INSERT OR IGNORE INTO windows VALUES(?,?,?,?,?,NULL,'queued')",
                                   (scope, name(group), start, end, start))
                    # Include failed attempts so one outage cannot starve other channels.
                    attempts = dict(db.execute('SELECT lane,last_attempt FROM rotations WHERE scope=?',(scope,)))
                    selected = min(groups, key=lambda group: attempts.get(name(group),-1))
                    db.execute('INSERT OR REPLACE INTO rotations VALUES(?,?,?)',(scope,name(selected),end))
            lanes.append(('mapped:' + ','.join(selected),
                          {'filters': ' '.join(f'in:<#{c}>' for c in selected)}, selected))
        found, coverage = [], {}
        for lane, filters, allowed in lanes:
            def fetch(left, right, token):
                args = {'after': str(left-1), 'before': str(right), 'limit': 20, 'include_bots': True,
                        'response_format': 'detailed', 'include_context': False, 'sort': 'timestamp',
                        'sort_dir': 'asc', 'content_types': 'messages', **filters}
                if token:
                    args['cursor'] = token
                data = call('slack.slack_search_public_and_private', args)
                if token and data.get('error') in ('invalid_cursor','expired_cursor'):
                    raise ExpiredCursor()
                if data.get('owner_id', owner) != owner:
                    raise ValueError('Wrong account')
                rows, valid = slack_fast.parse_results(data['results'],
                    datetime.fromtimestamp(left, timezone.utc), datetime.fromtimestamp(right, timezone.utc),
                    owner=owner)
                if (not valid or any(allowed and item['channel'] not in allowed for item in rows.values())
                        or lane == 'direct_dms' and any(not item['direct'] for item in rows.values())
                        or lane == 'group_dms' and any(not item['group_dm'] for item in rows.values())):
                    raise ValueError('Unverified Slack page')
                terminal, token = formatted_end(data, 'End of results')
                return [{**item, 'mapped_only': bool(allowed)} for item in rows.values()], token, terminal
            rows, coverage[lane] = self.page('slack', lane, dm_start if lane in direct_lanes else start,
                                             end, fetch, pages=3)
            found.extend(rows)
        if len(groups) > 1:
            coverage['additional_mapped_channels'] = 'rotating'
        return found, coverage

    def candidates(self, source, limit):
        if source not in self.scopes:
            return []
        result = []
        with closing(connect(self.folder)) as db:
            rows = db.execute("""SELECT body FROM candidates WHERE scope=? AND state='pending'
                                 ORDER BY first_seen,rowid""", (self.scopes[source],))
            for row in rows:
                item = json.loads(row['body'])
                if item.get('mapped_only') and item.get('channel') not in self.mapped:
                    continue
                result.append(item)
                if len(result) >= limit:
                    break
        return result

    def reserve(self, run, candidates):
        # An interrupted paid turn could have changed local tasks already. Hand
        # uncertain work to daily reconciliation instead of replaying it blindly.
        with closing(connect(self.folder)) as db, db:
            for source, rows in candidates.items():
                if source not in self.scopes:
                    continue
                for row in rows:
                    claim = db.execute("""UPDATE candidates SET state='daily',run_id=?
                                          WHERE scope=? AND id=? AND version=? AND state='pending'""",
                                       (run,self.scopes[source],row['key'],row['version']))
                    if claim.rowcount != 1:
                        raise ValueError('Candidate changed before triage.')

    def settle(self, run, updates):
        with closing(connect(self.folder)) as db, db:
            for source, ident, version, decision in updates:
                db.execute("""UPDATE candidates SET state=?,run_id=? WHERE scope=? AND id=?
                              AND version=? AND state='daily' AND run_id=?""",
                           ('daily' if decision == 'pending' else decision, run,
                            self.scopes[source], ident, version, run))

    def publish(self):
        if self.preview or not self.scopes:
            return 0
        path = self.folder/MANIFEST
        previous = read(path, {})
        # A Slack-only tick must not discard the last matching Gmail handoff.
        if (previous.get('owner_email'), previous.get('edition')) != (self.email, self.edition):
            previous = {}
        if previous.get('grants') != self.grants:
            previous = {}
        scopes = {**previous.get('scopes', {}), **self.scopes}
        pending, windows = [], []
        with closing(connect(self.folder)) as db:
            for source, scope in scopes.items():
                for row in db.execute("""SELECT source,id,version,state FROM candidates
                                         WHERE scope=? AND state IN ('pending','daily') ORDER BY first_seen,rowid""",
                                      (scope,)):
                    pending.append(dict(row))
                for row in db.execute("""SELECT lane,since AS 'after',until_at AS 'before',
                                       staged AS staged_through,state FROM windows WHERE scope=?""", (scope,)):
                    windows.append({'source': source, **dict(row)})
        save(path, {'owner_email': self.email, 'edition': self.edition, 'grants': self.grants, 'scopes': scopes,
                    'windows': windows, 'pending': pending})
        return sum(item['source'] in self.scopes for item in pending)


def proof_path(roots, reference):
    for root in roots:
        path = (root/reference['evidence']).resolve()
        if (path.is_relative_to((root/'reports').resolve()) and path.is_file()
                and sha256(path.read_bytes()).hexdigest() == reference['proof_sha256']):
            return path
    raise ValueError('Verify the private report location and SHA-256 digest.')


def advance_mail(db, manifest, receipt, proof):
    """Borrow a gap-free daily inbox/sent interval without replaying it after sleep."""
    scope = manifest['scopes']['gmail']
    row = db.execute("SELECT * FROM windows WHERE scope=? AND lane='inbox_sent'",(scope,)).fetchone()
    prior, through = proof.get('after'), proof.get('before')
    ids = proof.get('message_ids')
    if (not row or row['state']!='checked' or row['token'] or type(prior) is not int or prior!=row['staged']
            or type(through) is not int or not prior < through <= int(datetime.now(timezone.utc).timestamp())
            or any(proof.get(key) != receipt.get(key) for key in ('owner_email','edition','run_id'))
            or proof.get('query') != f'after:{prior-1} before:{through} {GMAIL_SCOPE}'
            or proof.get('source')!='gmail' or proof.get('scope') != scope
            or type(proof.get('pages')) is not int or proof['pages']<1
            or 'next_page_token' not in proof or proof['next_page_token'] is not None
            or proof.get('verified_readback') is not True or proof.get('complete') is not True
            or not isinstance(ids,list) or any(not isinstance(i,str) or not i.strip() for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('A contiguous verified daily Gmail interval with an exact ID union is required.')
    if db.execute("""SELECT 1 FROM candidates WHERE scope=? AND state IN ('pending','daily') LIMIT 1""",
                  (scope,)).fetchone():
        raise ValueError('Resolve staged Gmail work before adopting the daily checkpoint.')
    db.executemany("""INSERT OR IGNORE INTO candidates VALUES(?,'gmail',?,?,?,'reviewed',?,?)""",
                   ((scope,i,digest(i),json.dumps({'key':i,'version':digest(i)}),through,receipt['run_id']) for i in ids))
    db.execute("""UPDATE windows SET since=?,until_at=?,staged=? WHERE scope=? AND lane='inbox_sent'""",
               (prior,through,through,scope))


def acknowledge(folder, receipt):
    """Settle exact pending versions against a private, digested daily receipt."""
    folder = Path(folder)
    roots = [folder]
    if folder.parent.name == 'workspace':
        roots.append(folder.parent.parent)
    manifest = read(folder/MANIFEST, {})
    if not isinstance(receipt,dict):
        raise ValueError('Expected a structured daily receipt.')
    decisions = receipt.get('decisions')
    if (not manifest or not isinstance(decisions, list) or not decisions and not receipt.get('gmail_cutoff')
            or any(manifest.get(k) != receipt.get(k) for k in ('owner_email', 'edition'))
            or not isinstance(receipt.get('run_id'), str) or not receipt['run_id'].strip()
            or receipt.get('verified_readback') is not True):
        raise ValueError('Expected verified daily owner, edition, run and decisions.')
    profile_path = folder.parent/'profile.json'
    if folder.parent.name == 'workspace' and profile_path.exists():
        import automation_preferences
        from manager_policy import source_enabled
        profile = read(profile_path, {})
        features = automation_preferences.state(profile)['features']
        sources = {item['source'] for item in decisions}
        if receipt.get('gmail_cutoff'):
            sources.add('gmail')
        if (grants_revision(profile) != manifest.get('grants')
                or receipt['owner_email'] != profile.get('identity',{}).get('email','').casefold()
                or receipt['edition'] != profile.get('edition',{}).get('edition')
                or any(not source_enabled(profile, key) or not features.get(key+'_action_capture')
                       for name,key in (('gmail','email'),('slack','slack')) if name in sources)):
            raise ValueError('The source grant or account has changed. Reconcile the prior scope separately.')
    with closing(connect(folder)) as db, db:
        for item in decisions:
            proof_path(roots,item)
            if item['decision'] not in ('actionable','no_action') or item['source'] not in ('gmail','slack'):
                raise ValueError('Verify the decision and source.')
            result = db.execute("""UPDATE candidates SET state=?,run_id=? WHERE scope=? AND id=?
                                   AND version=? AND state IN ('pending','daily')""",
                                (item['decision'], receipt['run_id'], manifest['scopes'][item['source']],
                                 item['id'], item['version']))
            if result.rowcount != 1:
                raise ValueError('Unknown, duplicate or stale pending ID/version.')
        if receipt.get('gmail_cutoff'):
            advance_mail(db,manifest,receipt,read(proof_path(roots,receipt['gmail_cutoff']),{}))
    journal = Journal(folder, manifest['owner_email'], manifest['edition'], manifest.get('grants'))
    journal.scopes = manifest['scopes']
    return journal.publish()
