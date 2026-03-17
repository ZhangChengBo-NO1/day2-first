"""
日志数据模型定义模块
定义日志条目、告警规则、统计指标等数据模型
"""
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
import json
import uuid


class LogLevel(Enum):
    """日志级别枚举"""
    DEBUG = 'DEBUG'
    INFO = 'INFO'
    WARNING = 'WARNING'
    ERROR = 'ERROR'
    CRITICAL = 'CRITICAL'


class AlertStatus(Enum):
    """告警状态枚举"""
    PENDING = 'pending'
    SENT = 'sent'
    ACKNOWLEDGED = 'acknowledged'
    RESOLVED = 'resolved'


class AlertChannel(Enum):
    """告警渠道枚举"""
    EMAIL = 'email'
    DINGTALK = 'dingtalk'
    SMS = 'sms'
    WEBHOOK = 'webhook'


@dataclass
class LogEntry:
    """日志条目数据模型"""
    timestamp: datetime
    level: LogLevel
    message: str
    source: str
    logger_name: Optional[str] = None
    thread_id: Optional[str] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    user_id: Optional[str] = None
    ip_address: Optional[str] = None
    extra_fields: Dict[str, Any] = field(default_factory=dict)
    raw_line: Optional[str] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'id': self.id,
            'timestamp': self.timestamp.isoformat(),
            'level': self.level.value,
            'message': self.message,
            'source': self.source,
            'logger_name': self.logger_name,
            'thread_id': self.thread_id,
            'trace_id': self.trace_id,
            'span_id': self.span_id,
            'user_id': self.user_id,
            'ip_address': self.ip_address,
            'extra_fields': self.extra_fields,
            'raw_line': self.raw_line
        }
    
    def to_json(self) -> str:
        """转换为 JSON 字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=False)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LogEntry':
        """从字典创建实例"""
        level = LogLevel(data.get('level', 'INFO'))
        timestamp = datetime.fromisoformat(data['timestamp']) if isinstance(data.get('timestamp'), str) else data.get('timestamp', datetime.now())
        
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            timestamp=timestamp,
            level=level,
            message=data.get('message', ''),
            source=data.get('source', ''),
            logger_name=data.get('logger_name'),
            thread_id=data.get('thread_id'),
            trace_id=data.get('trace_id'),
            span_id=data.get('span_id'),
            user_id=data.get('user_id'),
            ip_address=data.get('ip_address'),
            extra_fields=data.get('extra_fields', {}),
            raw_line=data.get('raw_line')
        )


@dataclass
class AlertRule:
    """告警规则数据模型"""
    name: str
    description: str
    condition: str  # 条件表达式
    level: LogLevel
    channels: List[AlertChannel]
    cooldown: int = 300  # 冷却时间（秒）
    enabled: bool = True
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    last_triggered: Optional[datetime] = None
    trigger_count: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'condition': self.condition,
            'level': self.level.value,
            'channels': [c.value for c in self.channels],
            'cooldown': self.cooldown,
            'enabled': self.enabled,
            'created_at': self.created_at.isoformat(),
            'last_triggered': self.last_triggered.isoformat() if self.last_triggered else None,
            'trigger_count': self.trigger_count
        }


@dataclass
class Alert:
    """告警实例数据模型"""
    rule_id: str
    rule_name: str
    level: LogLevel
    message: str
    details: Dict[str, Any]
    channels: List[AlertChannel]
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=datetime.now)
    status: AlertStatus = AlertStatus.PENDING
    sent_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'id': self.id,
            'rule_id': self.rule_id,
            'rule_name': self.rule_name,
            'level': self.level.value,
            'message': self.message,
            'details': self.details,
            'channels': [c.value for c in self.channels],
            'created_at': self.created_at.isoformat(),
            'status': self.status.value,
            'sent_at': self.sent_at.isoformat() if self.sent_at else None,
            'acknowledged_at': self.acknowledged_at.isoformat() if self.acknowledged_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None
        }


@dataclass
class LogStatistics:
    """日志统计指标数据模型"""
    start_time: datetime
    end_time: datetime
    total_count: int = 0
    level_counts: Dict[str, int] = field(default_factory=dict)
    source_counts: Dict[str, int] = field(default_factory=dict)
    hourly_distribution: Dict[str, int] = field(default_factory=dict)
    error_rate: float = 0.0
    avg_response_time: Optional[float] = None
    top_errors: List[Dict[str, Any]] = field(default_factory=list)
    unique_ips: int = 0
    unique_users: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'start_time': self.start_time.isoformat(),
            'end_time': self.end_time.isoformat(),
            'total_count': self.total_count,
            'level_counts': self.level_counts,
            'source_counts': self.source_counts,
            'hourly_distribution': self.hourly_distribution,
            'error_rate': self.error_rate,
            'avg_response_time': self.avg_response_time,
            'top_errors': self.top_errors,
            'unique_ips': self.unique_ips,
            'unique_users': self.unique_users
        }


@dataclass
class ProcessingResult:
    """日志处理结果数据模型"""
    success: bool
    processed_count: int
    failed_count: int
    start_time: datetime
    end_time: datetime
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def duration(self) -> float:
        """计算处理耗时（秒）"""
        return (self.end_time - self.start_time).total_seconds()
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'success': self.success,
            'processed_count': self.processed_count,
            'failed_count': self.failed_count,
            'start_time': self.start_time.isoformat(),
            'end_time': self.end_time.isoformat(),
            'duration': self.duration,
            'errors': self.errors,
            'warnings': self.warnings,
            'metadata': self.metadata
        }


@dataclass
class ELKDocument:
    """ELK 文档数据模型"""
    index: str
    doc_type: str
    body: Dict[str, Any]
    doc_id: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            '_index': self.index,
            '_type': self.doc_type,
            '_id': self.doc_id,
            '_source': self.body,
            '@timestamp': self.timestamp.isoformat()
        }
