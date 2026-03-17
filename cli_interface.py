# -*- coding: utf-8 -*-
"""
命令行接口模块
提供完整的CLI交互界面，支持日志分析、告警管理、报表生成等功能
"""

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from log_models import (
    AlertChannel,
    AlertRule,
    AlertSeverity,
    ELKConfig,
    LogFormat,
    LogLevel,
    ReportConfig
)
from log_processor import LogProcessor
from alert_manager import (
    AlertManager,
    DingTalkConfig,
    EmailConfig,
    WebhookConfig
)
from log_visualizer import ReportGenerator

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class CLIInterface:
    """命令行接口主类"""

    def __init__(self):
        self.processor = LogProcessor()
        self.alert_manager: Optional[AlertManager] = None
        self.report_generator: Optional[ReportGenerator] = None
        self.config: Dict[str, Any] = {}

    def load_config(self, config_path: str) -> Dict[str, Any]:
        path = Path(config_path)
        if not path.exists():
            logger.warning(f"配置文件不存在: {config_path}")
            return {}

        with open(path, 'r', encoding='utf-8') as f:
            self.config = json.load(f)

        self._init_components()
        return self.config

    def _init_components(self) -> None:
        alert_config = self.config.get('alert', {})

        email_config = None
        if 'email' in alert_config:
            email_config = EmailConfig(**alert_config['email'])

        dingtalk_config = None
        if 'dingtalk' in alert_config:
            dingtalk_config = DingTalkConfig(**alert_config['dingtalk'])

        webhook_config = None
        if 'webhook' in alert_config:
            webhook_config = WebhookConfig(**alert_config['webhook'])

        self.alert_manager = AlertManager(
            email_config=email_config,
            dingtalk_config=dingtalk_config,
            webhook_config=webhook_config,
            suppress_time=alert_config.get('suppress_time', 300),
            aggregate_window=alert_config.get('aggregate_window', 60)
        )

        report_config = self.config.get('report', {})
        self.report_generator = ReportGenerator(
            ReportConfig(**report_config) if report_config else ReportConfig()
        )

    def cmd_analyze(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("日志分析任务")
        print(f"{'='*60}\n")

        files = self._collect_input_files(args.input)
        if not files:
            print("错误: 未找到有效的输入文件")
            return

        print(f"待分析文件: {len(files)} 个")
        for f in files[:5]:
            print(f"  - {f}")
        if len(files) > 5:
            print(f"  ... 还有 {len(files) - 5} 个文件")

        log_format = LogFormat(args.format) if args.format else None

        def progress_callback(current: int, total: int) -> None:
            percent = (current / total * 100) if total > 0 else 0
            print(f"\r处理进度: {current}/{total} ({percent:.1f}%)", end='', flush=True)

        print("\n开始处理日志...")
        result = self.processor.process_multiple_files(
            files,
            log_format=log_format,
            max_workers=args.workers
        )

        print(f"\n\n处理完成!")
        print(f"  - 处理成功: {result.processed_count} 条")
        print(f"  - 处理失败: {result.failed_count} 条")
        print(f"  - 耗时: {result.duration_seconds:.2f} 秒")

        if result.statistics:
            stats = result.statistics
            print(f"\n统计信息:")
            print(f"  - 总日志数: {stats.total_count:,}")
            print(f"  - 错误日志: {stats.error_count:,}")
            print(f"  - 警告日志: {stats.warning_count:,}")
            print(f"  - 日志来源: {len(stats.source_counts)} 个")

            if stats.level_counts:
                print(f"\n日志级别分布:")
                for level, count in sorted(stats.level_counts.items()):
                    print(f"  - {level}: {count:,}")

        if args.output:
            self._save_result(result, args.output)
            print(f"\n结果已保存: {args.output}")

        if args.report:
            self._generate_report(result.logs, result.statistics, args.report)

        if args.alert and self.alert_manager:
            self._process_alerts(result.logs)

    def cmd_alert(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("告警管理")
        print(f"{'='*60}\n")

        if not self.alert_manager:
            self.alert_manager = AlertManager()

        if args.action == 'list':
            rules = self.alert_manager.get_rules()
            if not rules:
                print("暂无告警规则")
                return

            print(f"告警规则列表 ({len(rules)} 条):\n")
            for rule in rules:
                status = "启用" if rule.enabled else "禁用"
                channels = ", ".join([c.value for c in rule.channels])
                print(f"  [{rule.rule_id}] {rule.name}")
                print(f"      状态: {status} | 严重程度: {rule.severity.value} | 渠道: {channels}")
                print(f"      条件: {rule.condition} | 阈值: {rule.threshold}")
                print()

        elif args.action == 'add':
            rule = AlertRule(
                rule_id=args.rule_id or f"rule-{datetime.now().strftime('%Y%m%d%H%M%S')}",
                name=args.name,
                description=args.description or "",
                condition=args.condition,
                threshold=args.threshold or 1,
                time_window=args.time_window or 300,
                severity=AlertSeverity(args.severity or 'medium'),
                channels=[AlertChannel(c) for c in (args.channels or ['email'])],
                enabled=True
            )
            self.alert_manager.add_rule(rule)
            print(f"告警规则已添加: {rule.rule_id}")

        elif args.action == 'remove':
            if self.alert_manager.remove_rule(args.rule_id):
                print(f"告警规则已删除: {args.rule_id}")
            else:
                print(f"告警规则不存在: {args.rule_id}")

        elif args.action == 'enable':
            if self.alert_manager.enable_rule(args.rule_id):
                print(f"告警规则已启用: {args.rule_id}")
            else:
                print(f"告警规则不存在: {args.rule_id}")

        elif args.action == 'disable':
            if self.alert_manager.disable_rule(args.rule_id):
                print(f"告警规则已禁用: {args.rule_id}")
            else:
                print(f"告警规则不存在: {args.rule_id}")

        elif args.action == 'history':
            alerts = self.alert_manager.get_alert_history()
            if not alerts:
                print("暂无告警历史")
                return

            print(f"告警历史 ({len(alerts)} 条):\n")
            for alert in alerts[-20:]:
                status = "已确认" if alert.acknowledged else "待处理"
                print(f"  [{alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}]")
                print(f"      规则: {alert.rule_name} | 严重程度: {alert.severity.value}")
                print(f"      消息: {alert.message[:80]}...")
                print(f"      状态: {status}")
                print()

        elif args.action == 'stats':
            stats = self.alert_manager.get_statistics()
            print("告警统计:")
            print(f"  - 总告警数: {stats['total_alerts']}")
            print(f"  - 已确认: {stats['acknowledged_count']}")
            print(f"  - 待处理: {stats['unacknowledged_count']}")
            print(f"  - 活跃规则: {stats['active_rules']}")
            print("\n严重程度分布:")
            for severity, count in stats['severity_counts'].items():
                print(f"  - {severity}: {count}")

        elif args.action == 'init':
            rules = self.alert_manager.create_default_rules()
            print(f"已创建 {len(rules)} 条默认告警规则:")
            for rule in rules:
                print(f"  - {rule.rule_id}: {rule.name}")

    def cmd_report(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("报表生成")
        print(f"{'='*60}\n")

        files = self._collect_input_files(args.input)
        if not files:
            print("错误: 未找到有效的输入文件")
            return

        log_format = LogFormat(args.format) if args.format else None

        print("正在处理日志数据...")
        result = self.processor.process_multiple_files(files, log_format=log_format)

        if not result.success:
            print("错误: 日志处理失败")
            return

        print(f"处理完成: {result.processed_count} 条日志")

        report_config = ReportConfig(
            title=args.title or "日志分析报告",
            output_format=args.format or "html",
            include_charts=not args.no_charts,
            include_statistics=not args.no_stats,
            include_alerts=args.include_alerts,
            include_raw_logs=args.include_logs,
            max_raw_logs=args.max_logs or 100,
            theme=args.theme or "light"
        )

        self.report_generator = ReportGenerator(report_config)

        output_path = args.output or f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"

        print(f"\n正在生成报表...")
        self.report_generator.generate_html_report(
            statistics=result.statistics,
            logs=result.logs,
            output_path=output_path
        )

        print(f"报表已生成: {output_path}")

    def cmd_elk(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("ELK对接")
        print(f"{'='*60}\n")

        elk_config = ELKConfig(
            elasticsearch_host=args.host or 'localhost',
            elasticsearch_port=args.port or 9200,
            elasticsearch_index=args.index or 'logs-*',
            username=args.username or '',
            password=args.password or '',
            use_ssl=args.ssl or False
        )

        print(f"连接ELK: {elk_config.elasticsearch_host}:{elk_config.elasticsearch_port}")

        if not self.processor.connect_elk(elk_config):
            print("错误: 无法连接到ELK")
            return

        print("ELK连接成功!")

        if args.action == 'fetch':
            query = json.loads(args.query) if args.query else {"query": {"match_all": {}}}
            print(f"\n执行查询: {json.dumps(query, ensure_ascii=False)}")

            logs = self.processor.fetch_from_elk(query, args.index, args.size or 10000)
            print(f"获取到 {len(logs)} 条日志")

            if args.output:
                self._save_logs(logs, args.output)
                print(f"日志已保存: {args.output}")

        elif args.action == 'export':
            files = self._collect_input_files(args.input)
            if not files:
                print("错误: 未找到输入文件")
                return

            result = self.processor.process_multiple_files(files)
            print(f"处理完成: {result.processed_count} 条日志")

            if self.processor.export_to_elk(result.logs, args.index or 'logs-analyzed'):
                print("导出到ELK成功!")
            else:
                print("导出到ELK失败")

    def cmd_filter(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("日志过滤")
        print(f"{'='*60}\n")

        files = self._collect_input_files(args.input)
        if not files:
            print("错误: 未找到输入文件")
            return

        result = self.processor.process_multiple_files(files)
        logs = result.logs

        level = LogLevel[args.level] if args.level else None

        start_time = None
        if args.start:
            start_time = datetime.strptime(args.start, '%Y-%m-%d %H:%M:%S')

        end_time = None
        if args.end:
            end_time = datetime.strptime(args.end, '%Y-%m-%d %H:%M:%S')

        filtered = self.processor.filter_logs(
            logs,
            level=level,
            source=args.source,
            start_time=start_time,
            end_time=end_time,
            message_pattern=args.pattern
        )

        print(f"过滤结果: {len(filtered)} 条日志 (共 {len(logs)} 条)")

        if args.output:
            self._save_logs(filtered, args.output)
            print(f"已保存: {args.output}")

        if args.show:
            print("\n日志预览:")
            for log in filtered[:args.show]:
                print(f"  [{log.timestamp}] {log.level.value} {log.source}: {log.message[:80]}")

    def cmd_stats(self, args: argparse.Namespace) -> None:
        print(f"\n{'='*60}")
        print("统计信息")
        print(f"{'='*60}\n")

        files = self._collect_input_files(args.input)
        if not files:
            print("错误: 未找到输入文件")
            return

        result = self.processor.process_multiple_files(files)
        stats = result.statistics

        if not stats:
            print("无法生成统计信息")
            return

        print(f"总日志数: {stats.total_count:,}")
        print(f"错误日志: {stats.error_count:,}")
        print(f"警告日志: {stats.warning_count:,}")

        if stats.time_range[0] and stats.time_range[1]:
            print(f"\n时间范围:")
            print(f"  开始: {stats.time_range[0].strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"  结束: {stats.time_range[1].strftime('%Y-%m-%d %H:%M:%S')}")

        print(f"\n日志级别分布:")
        for level, count in sorted(stats.level_counts.items()):
            percent = (count / stats.total_count * 100) if stats.total_count > 0 else 0
            bar = '█' * int(percent / 2)
            print(f"  {level:10} {count:>8,} ({percent:>5.1f}%) {bar}")

        print(f"\nTop 10 日志来源:")
        for i, item in enumerate(stats.top_sources[:10], 1):
            print(f"  {i:2}. {item['source'][:40]:<40} {item['count']:>8,}")

        if stats.top_errors:
            print(f"\nTop 10 错误:")
            for i, item in enumerate(stats.top_errors[:10], 1):
                print(f"  {i:2}. [{item['count']:>5}] {item['message'][:60]}")

        if args.output:
            self._save_stats(stats, args.output)
            print(f"\n统计信息已保存: {args.output}")

    def _collect_input_files(self, inputs: List[str]) -> List[str]:
        files = []

        for input_path in inputs:
            path = Path(input_path)

            if path.is_file():
                files.append(str(path))
            elif path.is_dir():
                for ext in ['*.log', '*.json', '*.txt', '*.log.gz']:
                    files.extend([str(f) for f in path.glob(ext)])
            else:
                for f in Path('.').glob(input_path):
                    if f.is_file():
                        files.append(str(f))

        return list(set(files))

    def _save_result(self, result, output_path: str) -> None:
        data = result.to_dict()
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def _save_logs(self, logs, output_path: str) -> None:
        data = [log.to_dict() for log in logs]
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def _save_stats(self, stats, output_path: str) -> None:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(stats.to_dict(), f, ensure_ascii=False, indent=2, default=str)

    def _generate_report(self, logs, statistics, output_path: str) -> None:
        if not self.report_generator:
            self.report_generator = ReportGenerator()

        self.report_generator.generate_html_report(
            statistics=statistics,
            logs=logs,
            output_path=output_path
        )
        print(f"报表已生成: {output_path}")

    def _process_alerts(self, logs) -> None:
        if not self.alert_manager:
            self.alert_manager = AlertManager()
            self.alert_manager.create_default_rules()

        alerts = self.alert_manager.process_logs(logs)
        print(f"\n生成告警: {len(alerts)} 条")


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='log-analyzer',
        description='企业级多维度日志分析与告警系统',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s analyze -i /var/log/app.log -o result.json
  %(prog)s analyze -i ./logs/ -f json --report report.html
  %(prog)s alert list
  %(prog)s alert add --name "错误检测" --condition "level:ERROR" --threshold 5
  %(prog)s report -i ./logs/ -o report.html --title "系统日志报告"
  %(prog)s filter -i app.log --level ERROR --output errors.json
  %(prog)s stats -i ./logs/ --output stats.json
  %(prog)s elk fetch --host localhost --port 9200 --output logs.json
"""
    )

    parser.add_argument('-c', '--config', help='配置文件路径')
    parser.add_argument('-v', '--verbose', action='store_true', help='详细输出')
    parser.add_argument('-q', '--quiet', action='store_true', help='静默模式')

    subparsers = parser.add_subparsers(dest='command', help='可用命令')

    analyze_parser = subparsers.add_parser('analyze', help='分析日志文件')
    analyze_parser.add_argument('-i', '--input', nargs='+', required=True, help='输入文件或目录')
    analyze_parser.add_argument('-f', '--format', choices=['json', 'apache', 'nginx', 'syslog', 'custom'],
                                help='日志格式')
    analyze_parser.add_argument('-o', '--output', help='输出文件路径')
    analyze_parser.add_argument('--report', help='生成HTML报表路径')
    analyze_parser.add_argument('--alert', action='store_true', help='触发告警检查')
    analyze_parser.add_argument('-w', '--workers', type=int, default=4, help='并行处理线程数')

    alert_parser = subparsers.add_parser('alert', help='告警管理')
    alert_parser.add_argument('action', choices=['list', 'add', 'remove', 'enable', 'disable', 'history', 'stats', 'init'],
                             help='告警操作')
    alert_parser.add_argument('--rule-id', help='规则ID')
    alert_parser.add_argument('--name', help='规则名称')
    alert_parser.add_argument('--description', help='规则描述')
    alert_parser.add_argument('--condition', help='触发条件')
    alert_parser.add_argument('--threshold', type=int, help='触发阈值')
    alert_parser.add_argument('--time-window', type=int, help='时间窗口(秒)')
    alert_parser.add_argument('--severity', choices=['low', 'medium', 'high', 'critical'], help='严重程度')
    alert_parser.add_argument('--channels', nargs='+', choices=['email', 'dingtalk', 'webhook'], help='告警渠道')

    report_parser = subparsers.add_parser('report', help='生成报表')
    report_parser.add_argument('-i', '--input', nargs='+', required=True, help='输入文件或目录')
    report_parser.add_argument('-o', '--output', help='输出文件路径')
    report_parser.add_argument('--title', help='报表标题')
    report_parser.add_argument('--format', choices=['html', 'json'], default='html', help='输出格式')
    report_parser.add_argument('--no-charts', action='store_true', help='不包含图表')
    report_parser.add_argument('--no-stats', action='store_true', help='不包含统计')
    report_parser.add_argument('--include-alerts', action='store_true', help='包含告警')
    report_parser.add_argument('--include-logs', action='store_true', help='包含原始日志')
    report_parser.add_argument('--max-logs', type=int, default=100, help='最大原始日志数')
    report_parser.add_argument('--theme', choices=['light', 'dark'], default='light', help='报表主题')

    filter_parser = subparsers.add_parser('filter', help='过滤日志')
    filter_parser.add_argument('-i', '--input', nargs='+', required=True, help='输入文件或目录')
    filter_parser.add_argument('-o', '--output', help='输出文件路径')
    filter_parser.add_argument('--level', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'], help='日志级别')
    filter_parser.add_argument('--source', help='日志来源')
    filter_parser.add_argument('--start', help='开始时间 (YYYY-MM-DD HH:MM:SS)')
    filter_parser.add_argument('--end', help='结束时间 (YYYY-MM-DD HH:MM:SS)')
    filter_parser.add_argument('--pattern', help='消息正则表达式')
    filter_parser.add_argument('--show', type=int, default=10, help='显示前N条日志')

    stats_parser = subparsers.add_parser('stats', help='统计信息')
    stats_parser.add_argument('-i', '--input', nargs='+', required=True, help='输入文件或目录')
    stats_parser.add_argument('-o', '--output', help='输出文件路径')

    elk_parser = subparsers.add_parser('elk', help='ELK对接')
    elk_parser.add_argument('action', choices=['fetch', 'export'], help='ELK操作')
    elk_parser.add_argument('--host', default='localhost', help='Elasticsearch主机')
    elk_parser.add_argument('--port', type=int, default=9200, help='Elasticsearch端口')
    elk_parser.add_argument('--index', help='索引名称')
    elk_parser.add_argument('--username', help='用户名')
    elk_parser.add_argument('--password', help='密码')
    elk_parser.add_argument('--ssl', action='store_true', help='使用SSL')
    elk_parser.add_argument('--query', help='查询语句(JSON)')
    elk_parser.add_argument('--size', type=int, default=10000, help='返回数量')
    elk_parser.add_argument('-i', '--input', nargs='+', help='输入文件(用于export)')
    elk_parser.add_argument('-o', '--output', help='输出文件路径')

    return parser


def main():
    parser = create_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    elif args.quiet:
        logging.getLogger().setLevel(logging.ERROR)

    cli = CLIInterface()

    if args.config:
        cli.load_config(args.config)

    command_handlers = {
        'analyze': cli.cmd_analyze,
        'alert': cli.cmd_alert,
        'report': cli.cmd_report,
        'filter': cli.cmd_filter,
        'stats': cli.cmd_stats,
        'elk': cli.cmd_elk
    }

    handler = command_handlers.get(args.command)
    if handler:
        try:
            handler(args)
        except KeyboardInterrupt:
            print("\n操作已取消")
            sys.exit(1)
        except Exception as e:
            logger.error(f"执行失败: {e}")
            if args.verbose:
                import traceback
                traceback.print_exc()
            sys.exit(1)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
