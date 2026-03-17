import argparse
import sys
import json
import os
from datetime import datetime
from typing import List, Optional
from log_models import LogFormat, ELKConnector
from log_processor import LogProcessor
from alert_manager import (
    AlertManager, EmailAlertChannel, DingTalkAlertChannel, AlertRule
)
from log_visualizer import LogVisualizer


class LogAnalyzerCLI:
    def __init__(self):
        self.parser = self._create_parser()
        self.log_processor: Optional[LogProcessor] = None
        self.alert_manager: Optional[AlertManager] = None
        self.visualizer: Optional[LogVisualizer] = None
        self.elk_connector: Optional[ELKConnector] = None

    def _create_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog='log_analyzer',
            description='Enterprise Multi-Dimensional Log Analysis and Alerting System',
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
Examples:
  log_analyzer process -f app.log --format json
  log_analyzer process -d /var/logs --pattern "*.log" -o output.csv
  log_analyzer alert --add-rule "error_rate" --condition "error_rate > 5" --threshold 5
  log_analyzer visualize -f app.log --dashboard
  log_analyzer elk --host localhost --index logs --push processed.json
            """
        )

        subparsers = parser.add_subparsers(dest='command', help='Available commands')

        process_parser = subparsers.add_parser('process', help='Process log files')
        process_parser.add_argument('-f', '--file', help='Log file to process')
        process_parser.add_argument('-d', '--dir', help='Directory containing log files')
        process_parser.add_argument('-p', '--pattern', default='*.log', help='File pattern for directory processing')
        process_parser.add_argument('--format', type=str, default='text', choices=['json', 'text', 'csv', 'syslog'])
        process_parser.add_argument('-o', '--output', help='Output file path')
        process_parser.add_argument('--no-clean', action='store_true', help='Skip data cleaning')
        process_parser.add_argument('--chunk-size', type=int, default=10000, help='Chunk size for large files')
        process_parser.add_argument('--stats', action='store_true', help='Show statistics')

        alert_parser = subparsers.add_parser('alert', help='Manage alerts and notifications')
        alert_parser.add_argument('--add-rule', help='Add new alert rule name')
        alert_parser.add_argument('--condition', help='Alert condition (e.g., "ERROR count", "keyword:failed")')
        alert_parser.add_argument('--threshold', type=int, help='Alert threshold')
        alert_parser.add_argument('--window', type=int, default=60, help='Time window in minutes')
        alert_parser.add_argument('--channels', nargs='+', help='Alert channels')
        alert_parser.add_argument('--email-config', help='Email config JSON file')
        alert_parser.add_argument('--dingtalk-config', help='DingTalk config JSON file')
        alert_parser.add_argument('--test', nargs='+', help='Test alert channels')

        visualize_parser = subparsers.add_parser('visualize', help='Generate visual reports')
        visualize_parser.add_argument('-f', '--file', help='Log file or processed JSON')
        visualize_parser.add_argument('--level-chart', action='store_true', help='Generate level distribution chart')
        visualize_parser.add_argument('--time-chart', action='store_true', help='Generate time series chart')
        visualize_parser.add_argument('--dashboard', action='store_true', help='Generate full dashboard')
        visualize_parser.add_argument('-o', '--output', default='report', help='Output directory')

        elk_parser = subparsers.add_parser('elk', help='ELK Stack integration')
        elk_parser.add_argument('--host', default='localhost', help='ELK host')
        elk_parser.add_argument('--port', type=int, default=9200, help='ELK port')
        elk_parser.add_argument('--index', default='logs', help='ELK index name')
        elk_parser.add_argument('--push', help='Push logs to ELK from file')
        elk_parser.add_argument('--pull', help='Pull logs from ELK with query JSON')

        subparsers.add_parser('version', help='Show version information')

        return parser

    def _init_components(self, elk_config: dict = None) -> None:
        if elk_config:
            self.elk_connector = ELKConnector(**elk_config)
            self.log_processor = LogProcessor(elk_connector=self.elk_connector)
        else:
            self.log_processor = LogProcessor()

        self.alert_manager = AlertManager()
        self.visualizer = LogVisualizer()

    def _print_stats(self, stats) -> None:
        print("\n" + "=" * 50)
        print("LOG PROCESSING STATISTICS")
        print("=" * 50)
        print(f"Total logs processed: {stats.total_count}")
        print(f"Error rate: {stats.error_rate * 100:.2f}%")
        print(f"Time range: {stats.time_range_start} to {stats.time_range_end}")
        print("\nLevel distribution:")
        for level, count in sorted(stats.level_distribution.items(), key=lambda x: -x[1]):
            print(f"  {level.value:10s}: {count:6d}")
        print("\nTop sources:")
        for source, count in sorted(stats.source_distribution.items(), key=lambda x: -x[1])[:5]:
            print(f"  {source:20s}: {count:6d}")
        print("=" * 50 + "\n")

    def cmd_process(self, args) -> int:
        self._init_components()

        log_format = LogFormat(args.format)

        if args.file:
            print(f"Processing file: {args.file}")
            result = self.log_processor.process_file(
                args.file,
                log_format=log_format,
                clean=not args.no_clean
            )
        elif args.dir:
            print(f"Processing directory: {args.dir}")
            import glob
            pattern = os.path.join(args.dir, args.pattern)
            files = glob.glob(pattern, recursive=True)
            result = self.log_processor.process_files_batch(files, log_format=log_format)
        else:
            print("Error: Please specify --file or --dir")
            return 1

        if not result.success:
            print(f"Processing failed: {', '.join(result.error_messages)}")
            return 1

        print(f"Successfully processed {result.processed_count} logs")
        print(f"Failed: {result.failed_count}")

        if args.stats and result.stats:
            self._print_stats(result.stats)

        if args.output:
            if args.output.endswith('.csv'):
                self.log_processor.export_to_csv(result.log_entries, args.output)
            elif args.output.endswith('.json'):
                self.log_processor.export_to_json(result.log_entries, args.output)
            print(f"Results saved to: {args.output}")

        return 0

    def cmd_alert(self, args) -> int:
        self._init_components()

        if args.email_config:
            with open(args.email_config, 'r') as f:
                config = json.load(f)
            channel = EmailAlertChannel(**config)
            self.alert_manager.add_channel('email', channel)

        if args.dingtalk_config:
            with open(args.dingtalk_config, 'r') as f:
                config = json.load(f)
            channel = DingTalkAlertChannel(**config)
            self.alert_manager.add_channel('dingtalk', channel)

        if args.test:
            print("Testing alert channels...")
            results = self.alert_manager.test_channels()
            for name, success in results.items():
                status = "OK" if success else "FAILED"
                print(f"  {name}: {status}")
            return 0

        if args.add_rule:
            if not args.condition or args.threshold is None:
                print("Error: --condition and --threshold are required for --add-rule")
                return 1

            rule = AlertRule(
                name=args.add_rule,
                condition=args.condition,
                threshold=args.threshold,
                window_minutes=args.window,
                alert_channels=args.channels or []
            )
            self.alert_manager.add_rule(rule)
            print(f"Alert rule '{args.add_rule}' added")

            rules_file = 'alert_rules.json'
            self.alert_manager.save_rules_to_json(rules_file)
            print(f"Rules saved to {rules_file}")

        return 0

    def cmd_visualize(self, args) -> int:
        self._init_components()

        print(f"Loading data from: {args.file}")
        if args.file.endswith('.json'):
            with open(args.file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            from log_models import LogEntry
            entries = [LogEntry.from_dict(d) for d in data]
        else:
            result = self.log_processor.process_file(args.file)
            entries = result.log_entries

        print(f"Loaded {len(entries)} log entries")

        os.makedirs(args.output, exist_ok=True)

        if args.level_chart:
            path = os.path.join(args.output, 'level_distribution.html')
            self.visualizer.generate_level_distribution_chart(entries, output_path=path)
            print(f"Level chart saved: {path}")

        if args.time_chart:
            path = os.path.join(args.output, 'time_series.html')
            self.visualizer.generate_time_series_chart(entries, output_path=path)
            print(f"Time chart saved: {path}")

        if args.dashboard:
            path = os.path.join(args.output, 'dashboard.html')
            stats = self.log_processor.calculate_stats(entries)
            self.visualizer.generate_dashboard_report(entries, stats, output_path=path)
            print(f"Dashboard saved: {path}")

            self.visualizer.save_report_package(entries, stats, output_dir=args.output)
            print(f"Full report package saved to: {args.output}/")

        if not any([args.level_chart, args.time_chart, args.dashboard]):
            self.visualizer.save_report_package(entries, output_dir=args.output)
            print(f"Default report package saved to: {args.output}/")

        return 0

    def cmd_elk(self, args) -> int:
        elk_config = {
            'host': args.host,
            'port': args.port,
            'index': args.index
        }
        self._init_components(elk_config=elk_config)

        if not self.elk_connector.connect():
            print("Failed to connect to ELK")
            return 1

        print(f"Connected to ELK at {args.host}:{args.port}")

        if args.push:
            print(f"Pushing logs from: {args.push}")
            with open(args.push, 'r', encoding='utf-8') as f:
                data = json.load(f)
            from log_models import LogEntry
            entries = [LogEntry.from_dict(d) for d in data]
            success = self.elk_connector.bulk_index(entries)
            if success:
                print(f"Successfully pushed {len(entries)} logs to ELK")
            else:
                print("Failed to push logs to ELK")
                return 1

        if args.pull:
            print(f"Pulling logs with query: {args.pull}")
            with open(args.pull, 'r') as f:
                query = json.load(f)
            entries = self.elk_connector.search_logs(query)
            print(f"Found {len(entries)} logs")

        self.elk_connector.close()
        return 0

    def cmd_version(self, args) -> int:
        print("Enterprise Log Analysis System v1.0.0")
        print("Copyright (c) 2025")
        print("Modules: log_models, log_processor, alert_manager, log_visualizer")
        return 0

    def run(self, argv: List[str] = None) -> int:
        try:
            args = self.parser.parse_args(argv or sys.argv[1:])

            if not args.command:
                self.parser.print_help()
                return 0

            command_method = getattr(self, f'cmd_{args.command}', None)
            if command_method:
                return command_method(args)
            else:
                print(f"Unknown command: {args.command}")
                return 1

        except KeyboardInterrupt:
            print("\nOperation cancelled by user")
            return 130
        except Exception as e:
            print(f"Error: {str(e)}")
            return 1


def main():
    cli = LogAnalyzerCLI()
    sys.exit(cli.run())


if __name__ == '__main__':
    main()
