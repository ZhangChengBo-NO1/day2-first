# -*- coding: utf-8 -*-
"""
日志数据模型定义模块
定义日志条目、告警规则、统计结果等核心数据结构
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
import json


class LogLevel(Enum):
    """日志级别枚举"""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"

    @classmethod
    def from_string(cls, level_str: str) -> 'LogLevel':
        level_map = {
            'debug': cls.DEBUG,
            'info': cls.INFO,
            'warning': cls.WARNING,
            'warn': cls.WARNING,
            'error': cls.ERROR,
            'critical': cls.CRITICAL,
            'fatal': cls.CRITICAL
        }
        return level_map.get(level_str.lower(), cls.INFO)


class LogFormat(Enum):
    """支持的日志格式枚举"""
    JSON = "json"
    APACHE = "apache"
    NGINX = "nginx"
    SYSLOG = "syslog"
    CUSTOM = "custom"


class AlertChannel(Enum):
    """告警渠道枚举"""
    EMAIL = "email"
    DINGTALK = "dingtalk"
    WEBHOOK = "webhook"
    SMS = "sms"


class AlertSeverity(Enum):
    """告警严重程度"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class LogEntry:
    """日志条目数据模型"""
    timestamp: datetime
    level: LogLevel
    message: str
    source: str = "unknown"
    logger_name: str = ""
    thread: str = ""
    module: str = ""
    function: str = ""
    line_number: int = 0
    exception: str = ""
    stack_trace: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)
    raw_log: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'level': self.level.value if self.level else None,
            'message': self.message,
            'source': self.source,
            'logger_name': self.logger_name,
            'thread': self.thread,
            'module': self.module,
            'function': self.function,
            'line_number': self.line_number,
            'exception': self.exception,
            'stack_trace': self.stack_trace,
            'extra': self.extra,
            'raw_log': self.raw_log
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, default=str)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LogEntry':
        if isinstance(data.get('timestamp'), str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        if isinstance(data.get('level'), str):
            data['level'] = LogLevel.from_string(data['level'])
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class AlertRule:
    """告警规则数据模型"""
    rule_id: str
    name: str
    description: str = ""
    condition: str = ""
    threshold: int = 1
    time_window: int = 300
    severity: AlertSeverity = AlertSeverity.MEDIUM
    channels: List[AlertChannel] = field(default_factory=list)
    enabled: bool = True
    tags: List[str] = field(default_factory=list)
    recipients: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'rule_id': self.rule_id,
            'name': self.name,
            'description': self.description,
            'condition': self.condition,
            'threshold': self.threshold,
            'time_window': self.time_window,
            'severity': self.severity.value,
            'channels': [c.value for c in self.channels],
            'enabled': self.enabled,
            'tags': self.tags,
            'recipients': self.recipients
        }


@dataclass
class Alert:
    """告警数据模型"""
    alert_id: str
    rule_id: str
    rule_name: str
    severity: AlertSeverity
    message: str
    timestamp: datetime
    source: str = ""
    details: Dict[str, Any] = field(default_factory=dict)
    related_logs: List[LogEntry] = field(default_factory=list)
    acknowledged: bool = False
    acknowledged_by: str = ""
    acknowledged_at: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'alert_id': self.alert_id,
            'rule_id': self.rule_id,
            'rule_name': self.rule_name,
            'severity': self.severity.value,
            'message': self.message,
            'timestamp': self.timestamp.isoformat(),
            'source': self.source,
            'details': self.details,
            'related_logs': [log.to_dict() for log in self.related_logs],
            'acknowledged': self.acknowledged,
            'acknowledged_by': self.acknowledged_by,
            'acknowledged_at': self.acknowledged_at.isoformat() if self.acknowledged_at else None
        }


@dataclass
class LogStatistics:
    """日志统计数据模型"""
    total_count: int = 0
    level_counts: Dict[str, int] = field(default_factory=dict)
    source_counts: Dict[str, int] = field(default_factory=dict)
    error_count: int = 0
    warning_count: int = 0
    time_range: tuple = (None, None)
    top_errors: List[Dict[str, Any]] = field(default_factory=list)
    top_sources: List[Dict[str, Any]] = field(default_factory=list)
    hourly_distribution: Dict[int, int] = field(default_factory=dict)
    daily_distribution: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'total_count': self.total_count,
            'level_counts': self.level_counts,
            'source_counts': self.source_counts,
            'error_count': self.error_count,
            'warning_count': self.warning_count,
            'time_range': (
                self.time_range[0].isoformat() if self.time_range[0] else None,
                self.time_range[1].isoformat() if self.time_range[1] else None
            ),
            'top_errors': self.top_errors,
            'top_sources': self.top_sources,
            'hourly_distribution': self.hourly_distribution,
            'daily_distribution': self.daily_distribution
        }


@dataclass
class ProcessingResult:
    """处理结果数据模型"""
    success: bool
    processed_count: int = 0
    failed_count: int = 0
    error_messages: List[str] = field(default_factory=list)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    duration_seconds: float = 0.0
    logs: List[LogEntry] = field(default_factory=list)
    statistics: Optional[LogStatistics] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'success': self.success,
            'processed_count': self.processed_count,
            'failed_count': self.failed_count,
            'error_messages': self.error_messages,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'duration_seconds': self.duration_seconds,
            'logs_count': len(self.logs),
            'statistics': self.statistics.to_dict() if self.statistics else None
        }


@dataclass
class ELKConfig:
    """ELK对接配置"""
    elasticsearch_host: str = "localhost"
    elasticsearch_port: int = 9200
    elasticsearch_index: str = "logs-*"
    kibana_host: str = "localhost"
    kibana_port: int = 5601
    username: str = ""
    password: str = ""
    use_ssl: bool = False
    verify_certs: bool = True
    ca_certs: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            'elasticsearch_host': self.elasticsearch_host,
            'elasticsearch_port': self.elasticsearch_port,
            'elasticsearch_index': self.elasticsearch_index,
            'kibana_host': self.kibana_host,
            'kibana_port': self.kibana_port,
            'username': self.username,
            'use_ssl': self.use_ssl,
            'verify_certs': self.verify_certs
        }


@dataclass
class ReportConfig:
    """报表配置"""
    title: str = "日志分析报告"
    output_format: str = "html"
    include_charts: bool = True
    include_statistics: bool = True
    include_alerts: bool = True
    include_raw_logs: bool = False
    max_raw_logs: int = 100
    chart_types: List[str] = field(default_factory=lambda: ['pie', 'bar', 'line'])
    theme: str = "light"

    def to_dict(self) -> Dict[str, Any]:
        return {
            'title': self.title,
            'output_format': self.output_format,
            'include_charts': self.include_charts,
            'include_statistics': self.include_statistics,
            'include_alerts': self.include_alerts,
            'include_raw_logs': self.include_raw_logs,
            'max_raw_logs': self.max_raw_logs,
            'chart_types': self.chart_types,
            'theme': self.theme
        }
