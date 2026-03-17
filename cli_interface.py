"""
命令行接口模块
提供友好的命令行交互界面
支持日志分析、告警管理、报表生成等功能
"""
import argparse
import sys
import os
from pathlib import Path
from typing import Optional, List
from datetime import datetime
import json
import logging

from colorama import init, Fore, Style
from tqdm import tqdm

from log_models import LogEntry, LogLevel, AlertRule, AlertChannel
from log_processor import LogProcessor, trim_message, normalize_level
from alert_manager import AlertManager, create_error_alert_rule, create_exception_alert_rule
from log_visualizer import LogVisualizer
from config import Config


# 初始化 colorama
init(autoreset=True)


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ColoredFormatter:
    """彩色输出格式化器"""
    
    @staticmethod
    def success(message: str):
        print(f"{Fore.GREEN}✓ {message}{Style.RESET_ALL}")
    
    @staticmethod
    def error(message: str):
        print(f"{Fore.RED}✗ {message}{Style.RESET_ALL}", file=sys.stderr)
    
    @staticmethod
    def warning(message: str):
        print(f"{Fore.YELLOW}⚠ {message}{Style.RESET_ALL}")
    
    @staticmethod
    def info(message: str):
        print(f"{Fore.CYAN}ℹ {message}{Style.RESET_ALL}")
    
    @staticmethod
    def header(message: str):
        print(f"\n{Fore.MAGENTA}{'='*60}{Style.RESET_ALL}")
        print(f"{Fore.MAGENTA}{message.center(60)}{Style.RESET_ALL}")
        print(f"{Fore.MAGENTA}{'='*60}{Style.RESET_ALL}\n")


class LogAnalysisCLI:
    """日志分析命令行界面"""
    
    def __init__(self):
        self.formatter = ColoredFormatter()
        self.processor = LogProcessor()
        self.alert_manager = AlertManager()
        self.visualizer = LogVisualizer()
        self.config = Config()
        
        # 添加默认数据清洗器
        self.processor.add_data_cleaner(trim_message)
        self.processor.add_data_cleaner(normalize_level)
    
    def run(self):
        """运行 CLI"""
        parser = argparse.ArgumentParser(
            prog='loganalyzer',
            description='企业级多维度日志分析与告警系统',
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
示例:
  %(prog)s process logs/app.log --format json
  %(prog)s process logs/ --recursive --visualize
  %(prog)s alert add --name "错误告警" --condition "level == 'ERROR'"
  %(prog)s report --input logs/ --output report.html
            """
        )
        
        subparsers = parser.add_subparsers(dest='command', help='可用命令')
        
        # process 命令
        self._add_process_parser(subparsers)
        
        # alert 命令
        self._add_alert_parser(subparsers)
        
        # report 命令
        self._add_report_parser(subparsers)
        
        # config 命令
        self._add_config_parser(subparsers)
        
        # stats 命令
        self._add_stats_parser(subparsers)
        
        args = parser.parse_args()
        
        if not args.command:
            parser.print_help()
            return
        
        try:
            self._execute_command(args)
        except KeyboardInterrupt:
            self.formatter.warning("\n操作已取消")
            sys.exit(1)
        except Exception as e:
            self.formatter.error(f"执行失败: {e}")
            logger.exception("详细错误信息:")
            sys.exit(1)
    
    def _add_process_parser(self, subparsers):
        """添加 process 子命令"""
        process_parser = subparsers.add_parser(
            'process',
            help='处理日志文件或目录'
        )
        process_parser.add_argument(
            'path',
            help='日志文件或目录路径'
        )
        process_parser.add_argument(
            '--format', '-f',
            choices=['json', 'csv', 'xml', 'log', 'auto'],
            default='auto',
            help='日志格式 (默认: auto)'
        )
        process_parser.add_argument(
            '--recursive', '-r',
            action='store_true',
            help='递归处理子目录'
        )
        process_parser.add_argument(
            '--pattern', '-p',
            default='*.log',
            help='文件匹配模式 (默认: *.log)'
        )
        process_parser.add_argument(
            '--output', '-o',
            help='输出处理结果到文件'
        )
        process_parser.add_argument(
            '--visualize', '-v',
            action='store_true',
            help='生成可视化报表'
        )
        process_parser.add_argument(
            '--alert', '-a',
            action='store_true',
            help='启用告警检查'
        )
    
    def _add_alert_parser(self, subparsers):
        """添加 alert 子命令"""
        alert_parser = subparsers.add_parser(
            'alert',
            help='告警规则管理'
        )
        alert_subparsers = alert_parser.add_subparsers(
            dest='alert_command',
            help='告警子命令'
        )
        
        # alert list
        alert_subparsers.add_parser('list', help='列出所有告警规则')
        
        # alert add
        add_parser = alert_subparsers.add_parser('add', help='添加告警规则')
        add_parser.add_argument('--name', required=True, help='规则名称')
        add_parser.add_argument('--description', help='规则描述')
        add_parser.add_argument('--condition', required=True, help='触发条件')
        add_parser.add_argument('--level', default='ERROR',
                               choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
                               help='告警级别')
        add_parser.add_argument('--channels', nargs='+',
                               choices=['email', 'dingtalk', 'webhook'],
                               default=['email'],
                               help='告警渠道')
        add_parser.add_argument('--cooldown', type=int, default=300,
                               help='冷却时间(秒)')
        
        # alert remove
        remove_parser = alert_subparsers.add_parser('remove', help='删除告警规则')
        remove_parser.add_argument('rule_id', help='规则ID')
        
        # alert enable/disable
        enable_parser = alert_subparsers.add_parser('enable', help='启用告警规则')
        enable_parser.add_argument('rule_id', help='规则ID')
        
        disable_parser = alert_subparsers.add_parser('disable', help='禁用告警规则')
        disable_parser.add_argument('rule_id', help='规则ID')
        
        # alert history
        alert_subparsers.add_parser('history', help='查看告警历史')
    
    def _add_report_parser(self, subparsers):
        """添加 report 子命令"""
        report_parser = subparsers.add_parser(
            'report',
            help='生成分析报告'
        )
        report_parser.add_argument(
            '--input', '-i',
            required=True,
            help='输入日志文件或目录'
        )
        report_parser.add_argument(
            '--output', '-o',
            help='输出报告路径'
        )
        report_parser.add_argument(
            '--format', '-f',
            choices=['html', 'json', 'csv'],
            default='html',
            help='报告格式'
        )
        report_parser.add_argument(
            '--title', '-t',
            default='日志分析报告',
            help='报告标题'
        )
    
    def _add_config_parser(self, subparsers):
        """添加 config 子命令"""
        config_parser = subparsers.add_parser(
            'config',
            help='配置管理'
        )
        config_subparsers = config_parser.add_subparsers(
            dest='config_command',
            help='配置子命令'
        )
        
        # config show
        config_subparsers.add_parser('show', help='显示当前配置')
        
        # config set
        set_parser = config_subparsers.add_parser('set', help='设置配置项')
        set_parser.add_argument('key', help='配置键')
        set_parser.add_argument('value', help='配置值')
    
    def _add_stats_parser(self, subparsers):
        """添加 stats 子命令"""
        stats_parser = subparsers.add_parser(
            'stats',
            help='查看统计信息'
        )
        stats_parser.add_argument(
            '--input', '-i',
            help='输入日志文件'
        )
    
    def _execute_command(self, args):
        """执行命令"""
        if args.command == 'process':
            self._cmd_process(args)
        elif args.command == 'alert':
            self._cmd_alert(args)
        elif args.command == 'report':
            self._cmd_report(args)
        elif args.command == 'config':
            self._cmd_config(args)
        elif args.command == 'stats':
            self._cmd_stats(args)
    
    def _cmd_process(self, args):
        """处理 process 命令"""
        self.formatter.header("日志处理")
        
        path = Path(args.path)
        
        if not path.exists():
            self.formatter.error(f"路径不存在: {path}")
            return
        
        all_entries = []
        
        if path.is_file():
            # 处理单个文件
            self.formatter.info(f"处理文件: {path}")
            format_type = None if args.format == 'auto' else args.format
            result = self.processor.process_file(path, format_type)
            
            if result.success:
                self.formatter.success(f"处理完成: {result.processed_count} 条记录")
                # 重新解析获取条目
                parser = self.processor.get_parser(path, format_type)
                all_entries = list(parser.parse_file(path))
            else:
                self.formatter.error(f"处理失败: {result.errors}")
                return
                
        else:
            # 处理目录
            self.formatter.info(f"处理目录: {path}")
            results = self.processor.process_directory(
                path,
                pattern=args.pattern,
                recursive=args.recursive
            )
            
            total_processed = sum(r.processed_count for r in results)
            total_failed = sum(r.failed_count for r in results)
            
            self.formatter.success(f"处理完成: {len(results)} 个文件")
            self.formatter.info(f"总计: {total_processed} 条成功, {total_failed} 条失败")
            
            # 收集所有条目
            for result in results:
                if result.success and 'file_path' in result.metadata:
                    file_path = Path(result.metadata['file_path'])
                    parser = self.processor.get_parser(file_path)
                    all_entries.extend(list(parser.parse_file(file_path)))
        
        # 告警检查
        if args.alert and all_entries:
            self.formatter.info("执行告警检查...")
            alerts = self.alert_manager.check_logs(all_entries)
            if alerts:
                self.formatter.warning(f"触发 {len(alerts)} 条告警")
            else:
                self.formatter.success("未触发告警")
        
        # 生成可视化
        if args.visualize and all_entries:
            self.formatter.info("生成可视化报表...")
            report_path = self.visualizer.generate_html_report(all_entries)
            self.formatter.success(f"报表已生成: {report_path}")
        
        # 保存结果
        if args.output and all_entries:
            self._save_entries(all_entries, args.output)
    
    def _cmd_alert(self, args):
        """处理 alert 命令"""
        if not hasattr(args, 'alert_command') or not args.alert_command:
            self.formatter.error("请指定子命令: list, add, remove, enable, disable, history")
            return
        
        if args.alert_command == 'list':
            self.formatter.header("告警规则列表")
            rules = self.alert_manager.list_rules()
            if not rules:
                self.formatter.info("暂无告警规则")
            else:
                for rule in rules:
                    status = f"{Fore.GREEN}启用" if rule.enabled else f"{Fore.RED}禁用"
                    print(f"\nID: {rule.id}")
                    print(f"  名称: {rule.name}")
                    print(f"  描述: {rule.description}")
                    print(f"  条件: {rule.condition}")
                    print(f"  级别: {rule.level.value}")
                    print(f"  渠道: {', '.join(c.value for c in rule.channels)}")
                    print(f"  状态: {status}{Style.RESET_ALL}")
                    print(f"  触发次数: {rule.trigger_count}")
        
        elif args.alert_command == 'add':
            rule = AlertRule(
                name=args.name,
                description=args.description or args.name,
                condition=args.condition,
                level=LogLevel(args.level),
                channels=[AlertChannel(c) for c in args.channels],
                cooldown=args.cooldown
            )
            rule_id = self.alert_manager.add_rule(rule)
            self.formatter.success(f"告警规则已添加，ID: {rule_id}")
        
        elif args.alert_command == 'remove':
            if self.alert_manager.remove_rule(args.rule_id):
                self.formatter.success("告警规则已删除")
            else:
                self.formatter.error("规则不存在")
        
        elif args.alert_command == 'enable':
            if self.alert_manager.enable_rule(args.rule_id):
                self.formatter.success("告警规则已启用")
            else:
                self.formatter.error("规则不存在")
        
        elif args.alert_command == 'disable':
            if self.alert_manager.disable_rule(args.rule_id):
                self.formatter.success("告警规则已禁用")
            else:
                self.formatter.error("规则不存在")
        
        elif args.alert_command == 'history':
            self.formatter.header("告警历史")
            alerts = self.alert_manager.get_alert_history(limit=50)
            if not alerts:
                self.formatter.info("暂无告警记录")
            else:
                for alert in alerts:
                    print(f"\n时间: {alert.created_at.strftime('%Y-%m-%d %H:%M:%S')}")
                    print(f"  规则: {alert.rule_name}")
                    print(f"  级别: {alert.level.value}")
                    print(f"  消息: {alert.message}")
                    print(f"  状态: {alert.status.value}")
    
    def _cmd_report(self, args):
        """处理 report 命令"""
        self.formatter.header("生成报告")
        
        input_path = Path(args.input)
        
        if not input_path.exists():
            self.formatter.error(f"路径不存在: {input_path}")
            return
        
        # 收集日志条目
        all_entries = []
        
        if input_path.is_file():
            parser = self.processor.get_parser(input_path)
            all_entries = list(parser.parse_file(input_path))
        else:
            for file_path in input_path.rglob('*.log'):
                parser = self.processor.get_parser(file_path)
                all_entries.extend(list(parser.parse_file(file_path)))
        
        if not all_entries:
            self.formatter.error("未找到日志条目")
            return
        
        self.formatter.info(f"共收集 {len(all_entries)} 条日志")
        
        # 生成报告
        if args.format == 'html':
            output_file = args.output or f"report_{datetime.now():%Y%m%d_%H%M%S}.html"
            report_path = self.visualizer.generate_html_report(
                all_entries,
                output_file=output_file,
                title=args.title
            )
            self.formatter.success(f"HTML 报告已生成: {report_path}")
        
        elif args.format == 'json':
            output_file = args.output or f"report_{datetime.now():%Y%m%d_%H%M%S}.json"
            data = [e.to_dict() for e in all_entries]
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.formatter.success(f"JSON 报告已生成: {output_file}")
        
        elif args.format == 'csv':
            output_file = args.output or f"report_{datetime.now():%Y%m%d_%H%M%S}.csv"
            df = self.processor.to_dataframe(all_entries)
            df.to_csv(output_file, index=False, encoding='utf-8')
            self.formatter.success(f"CSV 报告已生成: {output_file}")
    
    def _cmd_config(self, args):
        """处理 config 命令"""
        if not hasattr(args, 'config_command') or not args.config_command:
            self.formatter.error("请指定子命令: show, set")
            return
        
        if args.config_command == 'show':
            self.formatter.header("当前配置")
            print(f"\n日志配置:")
            print(f"  支持格式: {', '.join(self.config.LOG_CONFIG.SUPPORTED_FORMATS)}")
            print(f"  批处理大小: {self.config.LOG_CONFIG.BATCH_SIZE}")
            print(f"\n告警配置:")
            print(f"  SMTP 服务器: {self.config.ALERT_CONFIG.SMTP_HOST}")
            print(f"  发件人: {self.config.ALERT_CONFIG.EMAIL_FROM}")
            print(f"  钉钉 Webhook: {'已配置' if self.config.ALERT_CONFIG.DINGTALK_WEBHOOK else '未配置'}")
            print(f"\n可视化配置:")
            print(f"  输出目录: {self.config.VIS_CONFIG.OUTPUT_DIR}")
            print(f"  主题: {self.config.VIS_CONFIG.THEME}")
            print(f"\nELK 配置:")
            print(f"  启用: {self.config.ELK_CONFIG.ENABLED}")
            print(f"  主机: {self.config.ELK_CONFIG.HOST}:{self.config.ELK_CONFIG.PORT}")
        
        elif args.config_command == 'set':
            self.formatter.info(f"设置配置: {args.key} = {args.value}")
            # 这里可以实现配置持久化逻辑
            self.formatter.warning("配置持久化功能需要实现配置文件保存逻辑")
    
    def _cmd_stats(self, args):
        """处理 stats 命令"""
        self.formatter.header("统计信息")
        
        # 告警统计
        alert_stats = self.alert_manager.get_stats()
        print(f"\n告警统计:")
        print(f"  规则总数: {alert_stats['total_rules']}")
        print(f"  启用规则: {alert_stats['enabled_rules']}")
        print(f"  历史告警: {alert_stats['total_alerts']}")
        print(f"  待处理: {alert_stats['pending_alerts']}")
        print(f"  已发送: {alert_stats['sent_alerts']}")
        
        # 文件统计
        if args.input:
            input_path = Path(args.input)
            if input_path.exists():
                if input_path.is_file():
                    result = self.processor.process_file(input_path)
                    print(f"\n文件统计 ({input_path}):")
                    print(f"  处理数量: {result.processed_count}")
                    print(f"  失败数量: {result.failed_count}")
                    print(f"  处理耗时: {result.duration:.2f} 秒")
                else:
                    results = self.processor.process_directory(input_path)
                    total = sum(r.processed_count for r in results)
                    print(f"\n目录统计 ({input_path}):")
                    print(f"  文件数量: {len(results)}")
                    print(f"  总记录数: {total}")
    
    def _save_entries(self, entries: List[LogEntry], output_path: str):
        """保存条目到文件"""
        output_path = Path(output_path)
        
        if output_path.suffix == '.json':
            data = [e.to_dict() for e in entries]
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        elif output_path.suffix == '.csv':
            df = self.processor.to_dataframe(entries)
            df.to_csv(output_path, index=False, encoding='utf-8')
        else:
            # 默认 JSON 格式
            data = [e.to_dict() for e in entries]
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        
        self.formatter.success(f"结果已保存: {output_path}")


def main():
    """主入口函数"""
    cli = LogAnalysisCLI()
    cli.run()


if __name__ == '__main__':
    main()
