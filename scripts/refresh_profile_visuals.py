#!/usr/bin/env python3
"""Populate and verify local profile visuals under existing source approvals."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))

from contributor_profile import workspace_identity, own_profile_metrics
from deal_signals import own_pipeline
from manager_continuity import obj, read
from pipeline_activity import authorize
from profile_visuals import logos, refresh, import_headshot, import_logos


def check(root,member=''):
    profile = read(root/'workspace/profile.json')
    folder = root/'workspace/personal'
    if profile.get('mode','personal')!='personal' or obj(profile.get('identity')).get('verified') is not True:
        raise ValueError('Verify this work profile first.')
    pilot = None
    if member:
        from leadership_pilot import Leadership
        pilot = Leadership(root,allow_sample=False)
    access = authorize(profile,pilot,member)
    if member and not access:
        raise ValueError('Check the approved roster and team CRM access.')
    if member:
        packet = pilot.contributor(member) or {}
        person = obj(packet.get('person'))
        pipeline = obj(packet.get('pipeline'))
        metrics = obj(packet.get('metrics'))
    else:
        person = workspace_identity(folder,profile['identity'])
        pipeline = own_pipeline(root)
        snapshot = obj(read(folder/'state.json',max_size=50_000_000).get('snapshot'))
        metrics = own_profile_metrics(snapshot)
    rows = pipeline.get('deals',[]) if access else []
    brands = [logos(folder,access,row) for row in rows]
    return {'headshot':'available' if person.get('avatar_url') else 'missing',
            'pipeline':pipeline.get('state','unavailable') if access else 'disabled',
            'deals':len(rows) if pipeline.get('observed_at') and access else None,
            'company_logos':sum(bool(row.get('logo_url')) for row in brands),
            'partner_logos':sum(bool(obj(row.get('partner')).get('logo_url')) for row in brands),
            'hex_periods':sorted({row['period'] for row in metrics.get('scorecards',[]) if row.get('period')})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--approved-crm-read',action='store_true',help='One current operator inventory under the approved orientation read')
    options.add_argument('--recurring-crm-read',action='store_true',help='One inventory inside an authorized existing review')
    options.add_argument('--import-headshot',action='store_true',help='Import a matched local Slack profile receipt')
    options.add_argument('--import-logos',action='store_true',help='Import reviewed local logos for active assignments')
    parser.add_argument('--member',help='Check a verified direct report from the local manager roster only')
    args = parser.parse_args()
    try:
        if args.member and (args.approved_crm_read or args.recurring_crm_read or args.import_headshot):
            parser.error('Use the manager pipeline workflow for team reads.')
        if args.import_headshot:
            import_headshot(ROOT)
        if args.import_logos:
            import_logos(ROOT,args.member or '')
        if args.approved_crm_read or args.recurring_crm_read:
            refresh(ROOT,recurring=args.recurring_crm_read)
        print(json.dumps(check(ROOT,args.member or ''),indent=2))
    except (ValueError,RuntimeError,OSError,TimeoutError) as error:
        raise SystemExit(f'Profile refresh incomplete. {error}') from error


if __name__=='__main__':
    main()
