"""Closed-won revenue selection and viewer-to-teammate scoping."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import hubspot_won as won


def deal(ident, owner='27', worked='SE Worked', amount='150.25'):
    return {'id':ident,'properties':{
        'solutions_engineer_owner':owner,'solutions_engineer_status_53':'Completed',
        'hs_is_closed_won':'true','closedate':'2026-12-10T12:00:00Z','presales_worked_53':worked,
        'dealname':'Example '+ident,'deal_currency_code':'USD','commissionable_mrr_for_sales':amount}}


class RevenueTests(unittest.TestCase):
    clock = datetime(2026,12,21,12,tzinfo=timezone.utc)
    access = {'viewer':'leader@example.com','owner':'11','portal':'53','zone':'America/New_York',
              'target':{'id':'person','name':'Teammate Example','work_email':'teammate@example.com'},
              'assignment':won.OWNER,'status':won.STATUS}

    def collect(self, rows, calls=()):
        def connector(tool,args):
            if tool.endswith('get_user_details'):
                return {'accountId':53,'userInformation':{'ownerId':11,'email':'leader@example.com'}}
            if tool.endswith('search_owners'):
                return {'owners':[{'name':'Teammate Example','email':'teammate@example.com','isActive':True,'ownerId':27}]}
            if args['objectType']=='DEAL':
                return {'results':rows,'total':len(rows)}
            deals=args['filterGroups'][0]['associatedWith'][0]['objectIds']
            result=list(calls) if deals==['51'] else []
            return {'results':result,'total':len(result)}
        return won.collect(connector,self.access,self.clock)

    def test_includes_worked_deals_and_verified_direct_activity(self):
        call={'id':'60','properties':{'hs_activity_type':'Technical call','hubspot_owner_id':'27',
             'hs_call_status':'COMPLETED','hs_timestamp':'2026-12-09T12:00:00Z'}}
        result=self.collect([deal('50'),deal('51',worked=''),deal('52',worked='')],[call])
        self.assertEqual(result['actual'],300.50)
        self.assertEqual([row['id'] for row in result['deals']],['50','51'])

    def test_rejects_wrong_owner_and_duplicate_pages(self):
        for rows in ([deal('50',owner='11')],[deal('50'),deal('50')]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                self.collect(rows)

    def test_wins_with_missing_usd_amount_do_not_invent_revenue(self):
        row=deal('50')
        row['properties']['deal_currency_code']='EUR'
        result=self.collect([row])
        self.assertIsNone(result['actual'])
        self.assertEqual(len(result['deals']),1)

    def test_manager_reads_require_approved_crm_scope(self):
        profile={'identity':{'email':'leader@example.com','verified':True},'hubspot':{'portal_id':'53','owner_id':'11'}}
        class Pilot:
            def scope(self):
                return {'members':[{'id':'person','name':'Teammate Example','work_email':'teammate@example.com'}]}
        with patch.object(won,'team_access',return_value={}):
            self.assertIsNone(won.authority(profile,Pilot(),'person'))
        with patch.object(won,'team_access',return_value={'allowed':['crm'],'revision':'test'}):
            self.assertIsNone(won.authority(profile,Pilot(),'unrelated'))
            self.assertEqual(won.authority(profile,Pilot(),'person')['target']['work_email'],'teammate@example.com')


if __name__=='__main__':
    unittest.main()
