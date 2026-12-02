"""Local operations CLI; usage-send uses only the accepted aggregate reporting path."""
import argparse
import json
import os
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
    commands.add_parser('eval-prompt')
    commands.add_parser('usage-send')
    commands.add_parser('career-status')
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
    with backend_metrics.cli(args.folder,args.command):
        if args.command in {'start', 'heartbeat', 'finish'}:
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
        elif args.command == 'usage-send':
            import usage_reporting
            from product_feedback import VERSION
            config=usage_reporting.read(Path(__file__).parent/'usage-collector.json',{})
            progress=usage_reporting.read(args.folder/'progress.json',{})
            profile=usage_reporting.read(args.folder/'profile.json',usage_reporting.read(args.folder.parent/'profile.json',{}))
            zone=profile.get('organization',{}).get('timezone') or 'UTC'
            result=usage_reporting.dispatch(args.folder,config,progress,VERSION,zone)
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
