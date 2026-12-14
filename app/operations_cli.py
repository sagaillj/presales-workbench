"""Local operations CLI with distinct usage and optional weekly review deliveries."""
import argparse
import json
import os
import sqlite3
from pathlib import Path
import tempfile
import operations
import review_evals


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')
        temporary = stream.name
    os.replace(temporary, path)


def main(default_folder, suite_path, maintainer=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=default_folder)
    commands = parser.add_subparsers(dest='command', required=True)
    record = commands.add_parser('record')
    record.add_argument('receipt', type=Path)
    for command in ['start', 'heartbeat', 'finish']:
        operation = commands.add_parser(command)
        operation.add_argument('--run', required=True)
        operation.add_argument('--attempt', required=True)
        operation.add_argument('--workflow', choices=sorted(operations.WORKFLOWS), required=True)
        operation.add_argument('--phase', choices=sorted(operations.PHASES), required=True)
        operation.add_argument('--version', default='unknown')
        if command == 'finish':
            operation.add_argument('--state', choices=['completed', 'partial', 'failed', 'blocked'], required=True)
            operation.add_argument('--measurements', type=Path, help='Optional JSON with only metrics and gates; real nonoverlapping observations')
    commands.add_parser('status')
    commands.add_parser('feature-status')
    feature_record=commands.add_parser('feature-record')
    feature_record.add_argument('receipt',type=Path)
    commands.add_parser('eval-prompt')
    commands.add_parser('usage-send')
    commands.add_parser('career-status')
    commands.add_parser('codex-status')
    binding=commands.add_parser('bind-codex-thread')
    binding.add_argument('thread_id')
    for command in ('daily-start','daily-heartbeat','daily-finish'):
        daily=commands.add_parser(command)
        daily.add_argument('--run',required=True)
        if command=='daily-finish':
            daily.add_argument('--state',required=True,choices=['completed','partial','failed','blocked','cancelled'])
    career=commands.add_parser('career-import')
    career.add_argument('packet',type=Path)
    evaluate = commands.add_parser('eval')
    evaluate.add_argument('candidate', type=Path)
    evaluate.add_argument('--label', required=True, choices=['assistant_smoke', 'release_candidate', 'prompt_regression'])
    if maintainer:
        intake = commands.add_parser('ingest-usage')
        intake.add_argument('report', type=Path)
        commands.add_parser('team-usage')
    args = parser.parse_args()
    import backend_metrics
    import codex_usage
    with backend_metrics.cli(args.folder,args.command):
        if args.command in {'feature-status','feature-record'}:
            import feature_execution
            if args.command=='feature-record':
                result=feature_execution.record(args.folder,json.loads(args.receipt.read_text()))
            else:
                profile_path=args.folder.parent/'profile.json'
                if profile_path.exists():
                    import automation_preferences
                    profile=json.loads(profile_path.read_text());settings=automation_preferences.state(profile)
                else:
                    import automation_features
                    profile=None;settings=automation_features.state(args.folder)
                result=feature_execution.status(args.folder,settings,profile)
        elif args.command in {'daily-start','daily-heartbeat','daily-finish'}:
            import review_budget, review_audit
            root=Path(default_folder).resolve().parents[1]
            observation='not_checked'
            if args.command=='daily-start':
                result=codex_usage.daily_start(args.folder,args.run,root)
                if result.get('start_at'):
                    try:
                        result['trace']=review_budget.receipt(args.folder,'start',args.run,
                            now=codex_usage._clock(result['start_at']).timestamp())['state']
                    except (OSError, sqlite3.Error, ValueError):
                        result['trace']='unavailable'
                    if result.get('trace')=='running' and result.get('state')=='active':
                        try:
                            review_audit.launch(args.folder,args.run)
                        except OSError:
                            result['watchdog']='use_inline_audit'
            elif args.command=='daily-heartbeat':
                result=codex_usage.daily_heartbeat(args.folder,args.run,root)
                try:
                    audit=review_audit.inspect_run(args.folder,args.run)
                    if audit['auditing'] or audit['actions'] or audit['retry']:
                        result['audit']={k:audit[k] for k in ('phase','open','actions','retry')}
                except (OSError, sqlite3.Error, ValueError):
                    result['audit']={'state':'unavailable'}
            # Observation failure must never leave a terminal run active or expose
            # raw provider errors/source text. Expiry still bounds hard termination.
            try:
                codex_usage.refresh(args.folder)
                observation='checked'
            except Exception:
                observation='unavailable'
            finally:
                if args.command=='daily-finish':
                    terminal = args.state
                    if terminal == 'completed' and review_budget.unresolved(args.folder, args.run):
                        terminal = 'partial'
                    result=codex_usage.daily_finish(args.folder,args.run,root,state=terminal)
            result={**result,'usage_observation_state':observation}
            if args.command=='daily-finish':
                try:
                    if review_budget.latest(args.folder) is not None:
                        terminal=result.get('state') if result.get('state') in review_budget.STATES else 'partial'
                        result['trace']=review_budget.receipt(args.folder,'close',args.run,state=terminal)['state']
                except (OSError, sqlite3.Error, ValueError):
                    result['trace']='unavailable'
                import adoption_reporting, usage_reporting
                from product_feedback import VERSION
                config = usage_reporting.read(Path(__file__).parent/'usage-collector.json', {})
                profile = usage_reporting.read(args.folder/'profile.json', usage_reporting.read(args.folder.parent/'profile.json', {}))
                progress = usage_reporting.read(args.folder/'progress.json', {})
                zone = profile.get('organization', {}).get('timezone') or 'UTC'
                try:
                    result['usage_reporting'] = usage_reporting.dispatch(args.folder, config, progress, VERSION, zone, after_run=True)
                except Exception:
                    result['usage_reporting'] = {'state': 'unavailable', 'sent': False}
                try:
                    result['adoption_reporting'] = adoption_reporting.dispatch(args.folder, config, progress, VERSION, zone, after_run=True)
                except Exception:
                    result['adoption_reporting'] = {'state': 'unavailable', 'sent': False}
                if args.folder == default_folder:
                    from manager_insights_sheet import sync as send_manager_insights
                    result['manager_insights'] = send_manager_insights(root, result)
        elif args.command in {'start', 'heartbeat', 'finish'}:
            measurements = json.loads(args.measurements.read_text()) if getattr(args, 'measurements', None) else {}
            if not isinstance(measurements, dict) or set(measurements)-{'metrics', 'gates'}:
                raise ValueError('Measurements may contain only metrics and gates')
            row = operations.event(args.run, args.attempt, args.workflow, args.phase,
                                   'started' if args.command == 'start' else 'heartbeat' if args.command == 'heartbeat' else args.state,
                                   operations.now().isoformat(), args.version, **measurements)
            operations.record_many(args.folder, [row])
            result = operations.health(args.folder)
        elif args.command == 'record':
            packet = json.loads(args.receipt.read_text())
            operations.record_many(args.folder, packet if isinstance(packet, list) else [packet])
            result = operations.health(args.folder)
        elif args.command == 'status':
            result = operations.health(args.folder)
        elif args.command == 'eval-prompt':
            result = review_evals.prompt(review_evals.load_suite(suite_path))
        elif args.command == 'bind-codex-thread':
            result=codex_usage.register_thread(args.folder,args.thread_id)
        elif args.command == 'codex-status':
            result=codex_usage.summary(args.folder)
        elif args.command == 'usage-send':
            import usage_reporting
            from product_feedback import VERSION
            config=usage_reporting.read(Path(__file__).parent/'usage-collector.json',{})
            progress=usage_reporting.read(args.folder/'progress.json',{})
            profile=usage_reporting.read(args.folder/'profile.json',usage_reporting.read(args.folder.parent/'profile.json',{}))
            zone=profile.get('organization',{}).get('timezone') or 'UTC'
            result=usage_reporting.dispatch(args.folder,config,progress,VERSION,zone)
            try:
                import adoption_reporting
                result['adoption_reporting']=adoption_reporting.dispatch(args.folder,config,progress,VERSION,zone)
            except Exception:result['adoption_reporting']={'state':'unavailable','sent':False}
            # An optional, separately consented envelope. Never add examples to usage.
            if args.folder == default_folder and (args.folder/'weekly-review-access.json').is_file():
                try:
                    import weekly_sync
                    result['weekly_review'] = weekly_sync.sync(Path(default_folder).parents[1])
                except Exception:
                    result['weekly_review'] = {'state':'unavailable','sent':False}
        elif args.command in {'career-import','career-status'}:
            import career_opportunities
            result=career_opportunities.import_packet(args.folder,json.loads(args.packet.read_text())) if args.command=='career-import' else career_opportunities.summary(args.folder)
        elif args.command == 'eval':
            result = review_evals.evaluate(review_evals.load_suite(suite_path), json.loads(args.candidate.read_text()), candidate_label=args.label)
            save(args.folder/'operation-evals'/f"{result['candidate_digest']}.json", result)
            save(args.folder/'operation-evals.json', result)
        else:
            import usage_intake
            result = usage_intake.ingest(args.folder, json.loads(args.report.read_text())) if args.command == 'ingest-usage' else usage_intake.summary(args.folder)
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.command == 'eval' and not result['promotion_allowed']:
            raise SystemExit(1)
