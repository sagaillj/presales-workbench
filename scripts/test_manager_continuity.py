from datetime import date,datetime,timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import frontier_model
import manager_continuity as model
import manager_sources as sources

NOW=datetime.fromisoformat('2026-12-10T16:00:00-05:00')
LEADER='lead@example.com'
REPORT='casey@example.com'
ID='casey'
CAL='https://calendar.google.com/calendar/event?eid=verified'
SLACK='https://example.slack.com/archives/C0123456789/p12345'
SCOPE={'email':LEADER,'name':'Morgan Lead','members':[{'id':ID,'name':'Casey Example','work_email':REPORT}]}


def event(when, key='meeting'):
    return {'id':key,'summary':'Casey / Morgan 1-1','status':'confirmed','start':when.isoformat(),'url':CAL,
            'attendees':[{'email':email,'response_status':'accepted'} for email in (LEADER,REPORT)]}


def evidence(text, url=CAL, **extra):
    return {'text':text,'source_url':url,'observed_at':NOW.isoformat(),**extra}


class ManagerPrep(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.links=Path(self.directory.name)/'links.json'

    def sample(self,**fields):
        return {'owner_email':LEADER,'verified':True,'observed_at':NOW.isoformat(),**fields}

    def meeting(self,**fields):
        return {'id':'meeting','member':ID,'status':'confirmed','verified':True,'visibility':'shared',
                'checked_at':NOW.isoformat(),'starts_at':(NOW+timedelta(days=1)).isoformat(),
                'source_url':CAL,**fields}

    def test_exact_recipients_day_before_and_move_or_cancellation(self):
        start=NOW.astimezone(ZoneInfo('America/New_York')).replace(hour=0)
        valid=event(NOW+timedelta(days=1))
        unrelated={**event(NOW+timedelta(days=1),'unrelated'),'summary':'Casey / Morgan forecast'}
        trio=event(NOW+timedelta(days=1),'trio')
        trio['attendees'].append({'email':'other@example.com','response_status':'accepted'})
        cancelled={**event(NOW+timedelta(days=1),'cancelled'),'status':'cancelled'}
        private={**event(NOW+timedelta(days=1),'private'),'visibility':'private'}
        events=[valid,unrelated,trio,cancelled,private]
        def connector(name,args):
            if name.endswith('.search_events'):
                return {'events':events}
            return {'responses':[e for e in events if e['id'] in args['event_ids']]}
        meetings,complete=sources.calendar_matches(connector,SCOPE,start,start+timedelta(days=2),
                                                   'Morgan Lead',NOW,preview=True)
        self.assertTrue(complete)
        self.assertEqual([m['id'] for m in meetings],['meeting'])
        data=self.sample(meetings=[self.meeting(id='cancelled'),self.meeting(id='obsolete')],
                         people={ID:{'last_discussion':[evidence('Private goals'),
                                                         evidence('Shared outcome',visibility='shared')]}})
        row=model.snapshot(SCOPE,data,self.links,live={'calendar_state':'verified','meetings':meetings},observed=NOW)
        self.assertEqual([card['id'] for card in row['cards']],['meeting'])
        self.assertEqual([v['text'] for v in row['cards'][0]['sections']['last_discussion']],['Shared outcome'])
        future=self.meeting(starts_at=(NOW+timedelta(days=2)).isoformat())
        self.assertFalse(model.snapshot(SCOPE,self.sample(meetings=[future]),self.links,observed=NOW)['cards'])
        gone=self.meeting(starts_at=(NOW-timedelta(hours=2)).isoformat(),ends_at=(NOW-timedelta(hours=1)).isoformat())
        self.assertFalse(model.snapshot(SCOPE,self.sample(meetings=[gone]),self.links,observed=NOW)['cards'])

    def test_opportunities_require_explicit_fit_future_deadline_and_slack(self):
        base={'kind':'role','why':'Matches a stated QCI goal.','matches_explicit_interest':'Automation',
              'expires_at':(NOW+timedelta(days=2)).isoformat(),'visibility':'shared'}
        good=evidence('Apply for the automation role',SLACK,**base)
        wrong=evidence('Unrelated work',SLACK,**{**base,'matches_explicit_interest':'Something else'})
        expired=evidence('Expired posting',SLACK,**{**base,'expires_at':NOW.isoformat()})
        packet=self.sample(people={ID:{'interest_topics':['Automation'],'opportunities':[good,wrong,expired]}})
        view=model.snapshot(SCOPE,packet,self.links,observed=NOW)
        self.assertEqual([suggestion['text'] for suggestion in view['suggestions']],[good['text']])

    def test_three_business_days_skip_holiday_and_scope_milestones(self):
        # Tuesday Dec 15, with Monday a supplied holiday, starts reminders Wednesday Dec 9.
        self.assertEqual(model.day_minus(date(2026,12,15),3,{'2026-12-14'}),date(2026,12,9))
        shared={'member':ID,'kind':'birthday','month':12,'day':15,'verified':True,'source_url':CAL,'visibility':'shared'}
        packet=self.sample(milestones=[shared,{**shared,'share_on_team_calendar':True}],observed_holidays=['2026-12-14'])
        view=model.snapshot(SCOPE,packet,self.links,observed=NOW)
        self.assertEqual(len(view['reminders']),1)
        self.assertEqual(view['reminders'][0]['remind_on'],'2026-12-09')
        self.assertNotIn('birth_year',view['reminders'][0])

    def test_resource_links_restrict_scope_and_domain(self):
        model.save_links(self.links,SCOPE,{'person':ID,'links':{'hex':'https://app.hex.tech/project/test'}})
        self.assertIn('hex',model.links(self.links,SCOPE)[ID])
        with self.assertRaises(ValueError):
            model.save_links(self.links,SCOPE,{'person':'not-in-roster','links':{'hex':CAL}})
        with self.assertRaises(ValueError):
            model.save_links(self.links,SCOPE,{'person':ID,'links':{'hex':'https://hex.tech.evil.test'}})


class Frontier(unittest.TestCase):
    def test_newest_visible_stable_sol_that_supports_high(self):
        def row(ident,effort='high',hidden=False):
            return {'model':ident,'hidden':hidden,'supportedReasoningEfforts':[{'reasoningEffort':effort}]}
        catalog=[row('gpt-6.1-sol'),row('gpt-6.2-sol'),row('gpt-6.3-sol'),row('gpt-6.11-sol'),
                 row('gpt-6.12-sol','medium'),row('gpt-6.13-sol',hidden=True),row('gpt-7-sol-preview')]
        self.assertEqual(frontier_model.pick(catalog),'gpt-6.11-sol')
        self.assertEqual(frontier_model.pick(catalog[:1]),'gpt-6.2-sol')
        self.assertIsNone(frontier_model.pick(catalog[:1],fallback=None))


if __name__=='__main__':
    unittest.main()
