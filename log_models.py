from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any
import json


class LogLevel(Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogFormat(Enum):
    JSON = "json"
    TEXT = "text"
    CSV = "csv"
    SYSLOG = "syslog"


@dataclass
class LogEntry:
    timestamp: datetime
    level: LogLevel
    message: str
    source: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    raw_log: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "level": self.level.value,
            "message": self.message,
            "source": self.source,
            "metadata": self.metadata,
            "raw_log": self.raw_log
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LogEntry':
        if isinstance(data.get("timestamp"), str):
            data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        if isinstance(data.get("level"), str):
            data["level"] = LogLevel(data["level"])
        return cls(**data)


@dataclass
class AlertRule:
    name: str
    condition: str
    threshold: int
    window_minutes: int
    alert_channels: List[str] = field(default_factory=list)
    description: str = ""
    enabled: bool = True
    last_triggered: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "condition": self.condition,
            "threshold": self.threshold,
            "window_minutes": self.window_minutes,
            "alert_channels": self.alert_channels,
            "description": self.description,
            "enabled": self.enabled,
            "last_triggered": self.last_triggered.isoformat() if self.last_triggered else None
        }


@dataclass
class LogStats:
    total_count: int = 0
    level_distribution: Dict[LogLevel, int] = field(default_factory=dict)
    source_distribution: Dict[str, int] = field(default_factory=dict)
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    error_rate: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_count": self.total_count,
            "level_distribution": {k.value: v for k, v in self.level_distribution.items()},
            "source_distribution": self.source_distribution,
            "time_range_start": self.time_range_start.isoformat() if self.time_range_start else None,
            "time_range_end": self.time_range_end.isoformat() if self.time_range_end else None,
            "error_rate": self.error_rate
        }


@dataclass
class ProcessingResult:
    success: bool
    processed_count: int = 0
    failed_count: int = 0
    error_messages: List[str] = field(default_factory=list)
    stats: Optional[LogStats] = None
    log_entries: List[LogEntry] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "processed_count": self.processed_count,
            "failed_count": self.failed_count,
            "error_messages": self.error_messages,
            "stats": self.stats.to_dict() if self.stats else None
        }


class ELKConnector:
    def __init__(self, host: str = "localhost", port: int = 9200, index: str = "logs"):
        self.host = host
        self.port = port
        self.index = index
        self.connected = False

    def connect(self) -> bool:
        try:
            self.connected = True
            return True
        except Exception:
            self.connected = False
            return False

    def index_log(self, log_entry: LogEntry) -> bool:
        if not self.connected:
            return False
        return True

    def bulk_index(self, log_entries: List[LogEntry]) -> bool:
        if not self.connected:
            return False
        return True

    def search_logs(self, query: Dict[str, Any]) -> List[LogEntry]:
        return []

    def close(self) -> None:
        self.connected = False
