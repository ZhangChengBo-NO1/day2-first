# -*- coding: utf-8 -*-
"""
企业级多维度日志分析与告警系统
主入口文件

功能特性:
- 多格式日志解析 (JSON, Apache, Nginx, Syslog, 自定义)
- 批量处理支持 (10万+日志)
- 数据清洗与去重
- 异常告警 (邮件/钉钉/Webhook)
- 可视化报表生成
- ELK对接扩展接口
"""

import json
import logging
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from log_models import (
    AlertChannel,
    AlertRule,
    AlertSeverity,
    ELKConfig,
    LogEntry,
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
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('log_analyzer.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)


class LogAnalysisSystem:
    """日志分析系统主类"""

    def __init__(self, config_path: Optional[str] = None):
        self.config = self._load_config(config_path) if config_path else {}
        self.processor = LogProcessor(self.config.get('processor', {}))
        self.alert_manager: Optional[AlertManager] = None
        self.report_generator: Optional[ReportGenerator] = None
        self._init_components()

    def _load_config(self, config_path: str) -> dict:
        path = Path(config_path)
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}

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

    def analyze_files(
        self,
        file_paths: List[str],
        log_format: Optional[LogFormat] = None,
        enable_alerts: bool = False
    ):
        logger.info(f"开始分析 {len(file_paths)} 个文件")

        result = self.processor.process_multiple_files(
            file_paths,
            log_format=log_format
        )

        logger.info(f"处理完成: {result.processed_count} 条日志, 耗时 {result.duration_seconds:.2f}秒")

        if enable_alerts and self.alert_manager:
            self.alert_manager.create_default_rules()
            alerts = self.alert_manager.process_logs(result.logs)
            logger.info(f"生成告警: {len(alerts)} 条")

        return result

    def analyze_directory(
        self,
        directory: str,
        pattern: str = "*.log",
        log_format: Optional[LogFormat] = None,
        recursive: bool = True
    ):
        logger.info(f"扫描目录: {directory}")

        dir_path = Path(directory)
        glob_pattern = f"**/{pattern}" if recursive else pattern
        files = [str(f) for f in dir_path.glob(glob_pattern) if f.is_file()]

        if not files:
            logger.warning(f"未找到匹配的文件: {directory}/{pattern}")
            return None

        return self.analyze_files(files, log_format)

    def generate_report(
        self,
        result,
        output_path: str,
        include_alerts: bool = False
    ) -> str:
        alerts = None
        if include_alerts and self.alert_manager:
            alerts = self.alert_manager.get_alert_history()

        html = self.report_generator.generate_html_report(
            statistics=result.statistics,
            logs=result.logs,
            alerts=alerts,
            output_path=output_path
        )

        logger.info(f"报表已生成: {output_path}")
        return html

    def connect_elk(self, elk_config: ELKConfig) -> bool:
        return self.processor.connect_elk(elk_config)

    def fetch_from_elk(self, query: dict, index: str = "logs-*", size: int = 10000) -> List[LogEntry]:
        return self.processor.fetch_from_elk(query, index, size)

    def export_to_elk(self, logs: List[LogEntry], index: str = "logs-analyzed") -> bool:
        return self.processor.export_to_elk(logs, index)


def generate_sample_logs(count: int = 1000, output_path: str = "sample_logs.json") -> str:
    """生成示例日志文件"""
    levels = [LogLevel.DEBUG, LogLevel.INFO, LogLevel.WARNING, LogLevel.ERROR, LogLevel.CRITICAL]
    sources = ["app-server-1", "app-server-2", "db-server", "cache-server", "api-gateway"]
    messages = [
        "Request processed successfully",
        "Connection established",
        "Cache hit for key: user_{}",
        "Database query executed in {}ms",
        "User {} logged in",
        "Failed to connect to database",
        "Timeout waiting for response",
        "Memory usage exceeded threshold",
        "Exception occurred: NullPointerException",
        "Critical system error detected"
    ]

    logs = []
    base_time = datetime.now() - timedelta(hours=24)

    for i in range(count):
        timestamp = base_time + timedelta(seconds=random.randint(0, 86400))
        level = random.choices(
            levels,
            weights=[10, 50, 25, 12, 3]
        )[0]
        source = random.choice(sources)
        message = random.choice(messages).format(
            random.randint(1, 1000),
            random.randint(10, 500)
        )

        log_entry = {
            "timestamp": timestamp.isoformat(),
            "level": level.value,
            "message": message,
            "source": source,
            "logger": f"com.example.{source.replace('-', '.')}",
            "thread": f"thread-{random.randint(1, 20)}",
            "trace_id": f"trace-{random.randint(10000, 99999)}"
        }

        if level in [LogLevel.ERROR, LogLevel.CRITICAL]:
            log_entry["exception"] = "java.lang.RuntimeException: Simulated error"
            log_entry["stack_trace"] = "\n".join([
                "    at com.example.Service.process(Service.java:42)",
                "    at com.example.Controller.handle(Controller.java:28)",
                "    at sun.reflect.NativeMethodAccessorImpl.invoke0(Native Method)"
            ])

        logs.append(log_entry)

    with open(output_path, 'w', encoding='utf-8') as f:
        for log in logs:
            f.write(json.dumps(log, ensure_ascii=False) + '\n')

    logger.info(f"生成示例日志: {output_path} ({count} 条)")
    return output_path


def demo():
    """演示系统功能"""
    print("=" * 60)
    print("企业级多维度日志分析与告警系统 - 功能演示")
    print("=" * 60)

    sample_file = generate_sample_logs(10000, "demo_logs.json")
    print(f"\n[1] 生成示例日志: {sample_file}")

    system = LogAnalysisSystem("config.json")
    print("\n[2] 初始化系统组件...")

    print("\n[3] 分析日志文件...")
    result = system.analyze_files([sample_file], enable_alerts=True)

    if result and result.statistics:
        stats = result.statistics
        print(f"\n统计结果:")
        print(f"  - 总日志数: {stats.total_count:,}")
        print(f"  - 错误日志: {stats.error_count:,}")
        print(f"  - 警告日志: {stats.warning_count:,}")
        print(f"  - 处理耗时: {result.duration_seconds:.2f}秒")

        print(f"\n日志级别分布:")
        for level, count in sorted(stats.level_counts.items()):
            print(f"  - {level}: {count:,}")

    print("\n[4] 生成可视化报表...")
    system.generate_report(result, "demo_report.html", include_alerts=True)
    print("  报表已生成: demo_report.html")

    if system.alert_manager:
        alert_stats = system.alert_manager.get_statistics()
        print(f"\n[5] 告警统计:")
        print(f"  - 总告警数: {alert_stats['total_alerts']}")
        print(f"  - 待处理: {alert_stats['unacknowledged_count']}")

    print("\n" + "=" * 60)
    print("演示完成!")
    print("=" * 60)

    Path(sample_file).unlink(missing_ok=True)


def main():
    if len(sys.argv) > 1:
        from cli_interface import main as cli_main
        cli_main()
    else:
        demo()


if __name__ == '__main__':
    main()
