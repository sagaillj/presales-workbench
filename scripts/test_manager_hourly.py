from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
from manager_hourly import enabled_profile, match_report, wispr_candidates


class ManagerHourlyTest(unittest.TestCase):
    def test_only_verified_manager_with_opt_in_and_no_duplicate_native_schedule(self):
        owner = 'manager@example.test'
        profile = {'identity': {'verified': True, 'email': owner},
                   'edition': {'verified': True, 'email': owner, 'edition': 'manager',
                               'name': 'Example Manager', 'source_url': 'https://app.slack.com/team/U0123456789',
                               'observed_at': datetime.now(timezone.utc).isoformat()},
                   'schedules': {'light': {'enabled': True}, 'timezone': 'America/New_York',
                                 'timezone_verified': True, 'jobs': [],
                                 'authorization': {'state': 'chat_authorization_recorded'}}}
        self.assertTrue(enabled_profile(profile, owner))
        self.assertFalse(enabled_profile(profile, 'peer@example.test'))
        profile['schedules']['jobs'].append({'native_id': 'existing-light-check', 'kind': 'light'})
        self.assertFalse(enabled_profile(profile, owner))
        profile['schedules']['jobs'].clear()
        profile['schedules']['light']['enabled'] = False
        self.assertFalse(enabled_profile(profile, owner))

    def test_one_on_one_requires_exact_owner_and_one_direct_report(self):
        scope = {'email': 'manager@example.test', 'members': [{'id': 'fixture', 'work_email': 'rep@example.test'}]}
        manager = {'email': scope['email']}
        report = {'email': 'rep@example.test'}
        self.assertEqual(match_report([manager, report], scope), 'fixture')
        self.assertIsNone(match_report([report], scope))
        self.assertIsNone(match_report([manager, report, {'email': 'another@example.test'}], scope))
        self.assertIsNone(match_report([manager, {'email': 'lookalike@example.test'}], scope))

    def test_late_wispr_transcript_joins_exact_calendar_occurrence(self):
        at = datetime.now(timezone.utc)
        starts = int((at-timedelta(hours=1)).timestamp()*1000)
        ends = int((at-timedelta(minutes=30)).timestamp()*1000)
        owner = 'manager@example.test'
        scope = {'email': owner, 'members': [{'id': 'member', 'work_email': 'rep@example.test'}]}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            db = root/'flow.sqlite'
            transcript = root/'meetings'/'fixture'/'refined.ndjson'
            transcript.parent.mkdir(parents=True)
            transcript.write_text('{"text":"Synthetic proof"}\n')
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.executescript('CREATE TABLE Meetings(id,calendarEventExternalId,isDeleted,finalized,transcriptReady,recordedMs,endedAt);'
                                         'CREATE TABLE CalendarEvents(externalId,participants,startAtUtc);')
                connection.execute('INSERT INTO CalendarEvents VALUES(?,?,?)', ('event', json.dumps([
                    {'email': owner}, {'email': 'rep@example.test'}]), starts))
                connection.execute('INSERT INTO Meetings VALUES(?,?,?,?,?,?,?)',
                                   ('fixture', 'event', 0, 1, 0, 4000, ends))
            occurrences = {'event': {'calendar_id': 'event', 'start_ms': starts}}
            self.assertEqual(wispr_candidates(db, occurrences, scope, at), [])
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.execute('UPDATE Meetings SET transcriptReady=1')
            self.assertEqual(wispr_candidates(db, occurrences, scope, at)[0]['member_id'], 'member')
            occurrences['event']['start_ms'] += 600_000
            self.assertEqual(wispr_candidates(db, occurrences, scope, at), [])


if __name__ == '__main__':
    unittest.main()
