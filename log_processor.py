# -*- coding: utf-8 -*-
"""
日志采集、解析与数据清洗模块
支持多格式日志解析、批量处理、数据清洗与ELK对接
"""

import gzip
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple, Union
import logging

import pandas as pd

from log_models import (
    ELKConfig,
    LogEntry,
    LogFormat,
    LogLevel,
    LogStatistics,
    ProcessingResult
)

logger = logging.getLogger(__name__)


class LogParseError(Exception):
    """日志解析异常"""
    pass


class LogProcessor:
    """日志处理器核心类"""

    BATCH_SIZE = 10000
    MAX_WORKERS = 4

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.parsers: Dict[LogFormat, Callable] = {
            LogFormat.JSON: self._parse_json,
            LogFormat.APACHE: self._parse_apache,
            LogFormat.NGINX: self._parse_nginx,
            LogFormat.SYSLOG: self._parse_syslog,
            LogFormat.CUSTOM: self._parse_custom
        }
        self.custom_patterns: Dict[str, str] = {}
        self._elk_client = None

    def register_custom_pattern(self, name: str, pattern: str) -> None:
        self.custom_patterns[name] = pattern

    def detect_format(self, sample_lines: List[str]) -> LogFormat:
        if not sample_lines:
            return LogFormat.JSON

        for line in sample_lines[:10]:
            line = line.strip()
            if not line:
                continue

            if line.startswith('{') and line.endswith('}'):
                try:
                    json.loads(line)
                    return LogFormat.JSON
                except json.JSONDecodeError:
                    pass

            apache_pattern = r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}'
            if re.match(apache_pattern, line):
                return LogFormat.APACHE

            syslog_pattern = r'^[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}'
            if re.match(syslog_pattern, line):
                return LogFormat.SYSLOG

            nginx_pattern = r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\s+-\s+'
            if re.match(nginx_pattern, line):
                return LogFormat.NGINX

        return LogFormat.CUSTOM

    def _parse_json(self, line: str) -> LogEntry:
        try:
            data = json.loads(line.strip())
        except json.JSONDecodeError as e:
            raise LogParseError(f"JSON解析失败: {e}")

        timestamp = self._extract_timestamp(data.get('timestamp') or data.get('time') or data.get('@timestamp'))
        level_str = data.get('level') or data.get('severity') or 'INFO'
        level = LogLevel.from_string(str(level_str))

        return LogEntry(
            timestamp=timestamp,
            level=level,
            message=data.get('message') or data.get('msg') or '',
            source=data.get('source') or data.get('logger') or 'unknown',
            logger_name=data.get('logger') or data.get('loggerName') or '',
            thread=data.get('thread') or data.get('threadName') or '',
            module=data.get('module') or '',
            function=data.get('function') or data.get('method') or '',
            line_number=data.get('line') or data.get('lineNumber') or 0,
            exception=data.get('exception') or data.get('error') or '',
            stack_trace=data.get('stackTrace') or '',
            extra={k: v for k, v in data.items() if k not in [
                'timestamp', 'time', '@timestamp', 'level', 'severity',
                'message', 'msg', 'source', 'logger', 'loggerName',
                'thread', 'threadName', 'module', 'function', 'method',
                'line', 'lineNumber', 'exception', 'error', 'stackTrace'
            ]},
            raw_log=line
        )

    def _parse_apache(self, line: str) -> LogEntry:
        pattern = r'^(\S+)\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"([^"]+)"\s+(\d+)\s+(\d+|-)'
        match = re.match(pattern, line)

        if not match:
            raise LogParseError(f"Apache日志格式不匹配: {line[:100]}")

        ip, timestamp_str, request, status, _ = match.groups()
        timestamp = self._parse_apache_timestamp(timestamp_str)

        status_code = int(status)
        level = LogLevel.ERROR if status_code >= 500 else (
            LogLevel.WARNING if status_code >= 400 else LogLevel.INFO
        )

        return LogEntry(
            timestamp=timestamp,
            level=level,
            message=f"{request} - Status: {status}",
            source=ip,
            extra={'status_code': status_code, 'request': request},
            raw_log=line
        )

    def _parse_nginx(self, line: str) -> LogEntry:
        pattern = r'^(\S+)\s+-\s+(\S+)\s+\[([^\]]+)\]\s+"([^"]+)"\s+(\d+)\s+(\d+)'
        match = re.match(pattern, line)

        if not match:
            raise LogParseError(f"Nginx日志格式不匹配: {line[:100]}")

        ip, user, timestamp_str, request, status, bytes_sent = match.groups()
        timestamp = self._parse_nginx_timestamp(timestamp_str)

        status_code = int(status)
        level = LogLevel.ERROR if status_code >= 500 else (
            LogLevel.WARNING if status_code >= 400 else LogLevel.INFO
        )

        return LogEntry(
            timestamp=timestamp,
            level=level,
            message=f"{request} - Status: {status}",
            source=ip,
            extra={'status_code': status_code, 'user': user, 'bytes_sent': int(bytes_sent)},
            raw_log=line
        )

    def _parse_syslog(self, line: str) -> LogEntry:
        pattern = r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+(\S+)\s+(.+)$'
        match = re.match(pattern, line)

        if not match:
            raise LogParseError(f"Syslog格式不匹配: {line[:100]}")

        timestamp_str, hostname, message = match.groups()
        timestamp = self._parse_syslog_timestamp(timestamp_str)

        level = LogLevel.INFO
        if 'error' in message.lower():
            level = LogLevel.ERROR
        elif 'warning' in message.lower() or 'warn' in message.lower():
            level = LogLevel.WARNING

        return LogEntry(
            timestamp=timestamp,
            level=level,
            message=message,
            source=hostname,
            raw_log=line
        )

    def _parse_custom(self, line: str) -> LogEntry:
        for name, pattern in self.custom_patterns.items():
            match = re.match(pattern, line)
            if match:
                groups = match.groupdict()
                timestamp = self._extract_timestamp(groups.get('timestamp'))
                level = LogLevel.from_string(groups.get('level', 'INFO'))

                return LogEntry(
                    timestamp=timestamp,
                    level=level,
                    message=groups.get('message', ''),
                    source=groups.get('source', 'unknown'),
                    extra=groups,
                    raw_log=line
                )

        return LogEntry(
            timestamp=datetime.now(),
            level=LogLevel.INFO,
            message=line,
            source='unknown',
            raw_log=line
        )

    def _extract_timestamp(self, value: Any) -> datetime:
        if value is None:
            return datetime.now()

        if isinstance(value, datetime):
            return value

        if isinstance(value, (int, float)):
            if value > 1e12:
                return datetime.fromtimestamp(value / 1000)
            return datetime.fromtimestamp(value)

        value = str(value)

        iso_formats = [
            '%Y-%m-%dT%H:%M:%S.%fZ',
            '%Y-%m-%dT%H:%M:%SZ',
            '%Y-%m-%dT%H:%M:%S.%f',
            '%Y-%m-%dT%H:%M:%S',
            '%Y-%m-%d %H:%M:%S.%f',
            '%Y-%m-%d %H:%M:%S',
        ]

        for fmt in iso_formats:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue

        return datetime.now()

    def _parse_apache_timestamp(self, timestamp_str: str) -> datetime:
        try:
            return datetime.strptime(timestamp_str, '%d/%b/%Y:%H:%M:%S %z')
        except ValueError:
            return datetime.now()

    def _parse_nginx_timestamp(self, timestamp_str: str) -> datetime:
        try:
            return datetime.strptime(timestamp_str, '%d/%b/%Y:%H:%M:%S %z')
        except ValueError:
            return datetime.now()

    def _parse_syslog_timestamp(self, timestamp_str: str) -> datetime:
        try:
            parsed = datetime.strptime(timestamp_str, '%b %d %H:%M:%S')
            return parsed.replace(year=datetime.now().year)
        except ValueError:
            return datetime.now()

    def parse_line(self, line: str, log_format: LogFormat = LogFormat.JSON) -> LogEntry:
        parser = self.parsers.get(log_format, self._parse_custom)
        return parser(line)

    def read_file(
        self,
        file_path: str,
        log_format: Optional[LogFormat] = None,
        encoding: str = 'utf-8'
    ) -> Generator[LogEntry, None, None]:
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        open_func = gzip.open if path.suffix == '.gz' else open
        mode = 'rt' if path.suffix == '.gz' else 'r'

        sample_lines = []
        with open_func(file_path, mode, encoding=encoding, errors='ignore') as f:
            for i, line in enumerate(f):
                if i < 100:
                    sample_lines.append(line)
                else:
                    break

        detected_format = log_format or self.detect_format(sample_lines)

        with open_func(file_path, mode, encoding=encoding, errors='ignore') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield self.parse_line(line, detected_format)
                except LogParseError as e:
                    logger.warning(f"解析失败: {e}")
                    continue

    def read_directory(
        self,
        directory: str,
        pattern: str = "*.log",
        log_format: Optional[LogFormat] = None,
        recursive: bool = True
    ) -> Generator[LogEntry, None, None]:
        dir_path = Path(directory)

        if not dir_path.exists():
            raise FileNotFoundError(f"目录不存在: {directory}")

        glob_pattern = f"**/{pattern}" if recursive else pattern

        for file_path in dir_path.glob(glob_pattern):
            if file_path.is_file():
                yield from self.read_file(str(file_path), log_format)

    def process_batch(
        self,
        logs: List[LogEntry],
        cleaners: Optional[List[Callable]] = None
    ) -> List[LogEntry]:
        if not cleaners:
            cleaners = [
                self._clean_empty_fields,
                self._normalize_level,
                self._deduplicate
            ]

        result = logs
        for cleaner in cleaners:
            result = cleaner(result)

        return result

    def _clean_empty_fields(self, logs: List[LogEntry]) -> List[LogEntry]:
        for log in logs:
            if not log.source or log.source.strip() == '':
                log.source = 'unknown'
            if not log.message or log.message.strip() == '':
                log.message = '(empty message)'
        return logs

    def _normalize_level(self, logs: List[LogEntry]) -> List[LogEntry]:
        return logs

    def _deduplicate(self, logs: List[LogEntry]) -> List[LogEntry]:
        seen = set()
        result = []

        for log in logs:
            key = (log.timestamp, log.level, log.message, log.source)
            if key not in seen:
                seen.add(key)
                result.append(log)

        return result

    def process_large_file(
        self,
        file_path: str,
        log_format: Optional[LogFormat] = None,
        cleaners: Optional[List[Callable]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None
    ) -> ProcessingResult:
        start_time = datetime.now()
        processed_count = 0
        failed_count = 0
        error_messages = []
        all_logs = []

        try:
            total_lines = self._count_lines(file_path)

            batch = []
            for log in self.read_file(file_path, log_format):
                batch.append(log)
                processed_count += 1

                if len(batch) >= self.BATCH_SIZE:
                    cleaned = self.process_batch(batch, cleaners)
                    all_logs.extend(cleaned)
                    batch = []

                    if progress_callback:
                        progress_callback(processed_count, total_lines)

            if batch:
                cleaned = self.process_batch(batch, cleaners)
                all_logs.extend(cleaned)

            statistics = self._calculate_statistics(all_logs)

            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()

            return ProcessingResult(
                success=True,
                processed_count=processed_count,
                failed_count=failed_count,
                error_messages=error_messages,
                start_time=start_time,
                end_time=end_time,
                duration_seconds=duration,
                logs=all_logs,
                statistics=statistics
            )

        except Exception as e:
            logger.error(f"处理文件失败: {e}")
            return ProcessingResult(
                success=False,
                error_messages=[str(e)],
                start_time=start_time,
                end_time=datetime.now()
            )

    def _count_lines(self, file_path: str) -> int:
        path = Path(file_path)
        open_func = gzip.open if path.suffix == '.gz' else open
        mode = 'rt' if path.suffix == '.gz' else 'r'

        count = 0
        with open_func(file_path, mode, encoding='utf-8', errors='ignore') as f:
            for _ in f:
                count += 1
        return count

    def process_multiple_files(
        self,
        file_paths: List[str],
        log_format: Optional[LogFormat] = None,
        cleaners: Optional[List[Callable]] = None,
        max_workers: int = None
    ) -> ProcessingResult:
        start_time = datetime.now()
        all_logs = []
        total_processed = 0
        total_failed = 0
        all_errors = []

        workers = max_workers or self.MAX_WORKERS

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    self.process_large_file,
                    fp,
                    log_format,
                    cleaners
                ): fp for fp in file_paths
            }

            for future in as_completed(futures):
                file_path = futures[future]
                try:
                    result = future.result()
                    all_logs.extend(result.logs)
                    total_processed += result.processed_count
                    total_failed += result.failed_count
                    all_errors.extend(result.error_messages)
                except Exception as e:
                    all_errors.append(f"处理 {file_path} 失败: {e}")

        statistics = self._calculate_statistics(all_logs)
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        return ProcessingResult(
            success=len(all_errors) == 0,
            processed_count=total_processed,
            failed_count=total_failed,
            error_messages=all_errors,
            start_time=start_time,
            end_time=end_time,
            duration_seconds=duration,
            logs=all_logs,
            statistics=statistics
        )

    def _calculate_statistics(self, logs: List[LogEntry]) -> LogStatistics:
        if not logs:
            return LogStatistics()

        level_counts = {}
        source_counts = {}
        error_count = 0
        warning_count = 0
        hourly_distribution = {}
        daily_distribution = {}
        timestamps = []

        for log in logs:
            level_str = log.level.value
            level_counts[level_str] = level_counts.get(level_str, 0) + 1

            source_counts[log.source] = source_counts.get(log.source, 0) + 1

            if log.level in (LogLevel.ERROR, LogLevel.CRITICAL):
                error_count += 1
            elif log.level == LogLevel.WARNING:
                warning_count += 1

            if log.timestamp:
                timestamps.append(log.timestamp)
                hour = log.timestamp.hour
                hourly_distribution[hour] = hourly_distribution.get(hour, 0) + 1

                day_key = log.timestamp.strftime('%Y-%m-%d')
                daily_distribution[day_key] = daily_distribution.get(day_key, 0) + 1

        time_range = (min(timestamps), max(timestamps)) if timestamps else (None, None)

        sorted_sources = sorted(source_counts.items(), key=lambda x: x[1], reverse=True)
        top_sources = [{'source': s, 'count': c} for s, c in sorted_sources[:10]]

        error_messages = {}
        for log in logs:
            if log.level in (LogLevel.ERROR, LogLevel.CRITICAL):
                key = log.message[:100]
                error_messages[key] = error_messages.get(key, 0) + 1

        sorted_errors = sorted(error_messages.items(), key=lambda x: x[1], reverse=True)
        top_errors = [{'message': m, 'count': c} for m, c in sorted_errors[:10]]

        return LogStatistics(
            total_count=len(logs),
            level_counts=level_counts,
            source_counts=source_counts,
            error_count=error_count,
            warning_count=warning_count,
            time_range=time_range,
            top_errors=top_errors,
            top_sources=top_sources,
            hourly_distribution=hourly_distribution,
            daily_distribution=daily_distribution
        )

    def to_dataframe(self, logs: List[LogEntry]) -> pd.DataFrame:
        if not logs:
            return pd.DataFrame()

        data = [log.to_dict() for log in logs]
        df = pd.DataFrame(data)

        if 'timestamp' in df.columns:
            df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')

        return df

    def filter_logs(
        self,
        logs: List[LogEntry],
        level: Optional[LogLevel] = None,
        source: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        message_pattern: Optional[str] = None
    ) -> List[LogEntry]:
        result = logs

        if level:
            result = [log for log in result if log.level == level]

        if source:
            result = [log for log in result if source.lower() in log.source.lower()]

        if start_time:
            result = [log for log in result if log.timestamp and log.timestamp >= start_time]

        if end_time:
            result = [log for log in result if log.timestamp and log.timestamp <= end_time]

        if message_pattern:
            pattern = re.compile(message_pattern, re.IGNORECASE)
            result = [log for log in result if pattern.search(log.message)]

        return result

    def connect_elk(self, config: ELKConfig) -> bool:
        try:
            from elasticsearch import Elasticsearch

            hosts = [{'host': config.elasticsearch_host, 'port': config.elasticsearch_port}]

            self._elk_client = Elasticsearch(
                hosts,
                http_auth=(config.username, config.password) if config.username else None,
                use_ssl=config.use_ssl,
                verify_certs=config.verify_certs,
                ca_certs=config.ca_certs if config.ca_certs else None
            )

            return self._elk_client.ping()
        except ImportError:
            logger.warning("elasticsearch库未安装，ELK功能不可用")
            return False
        except Exception as e:
            logger.error(f"连接ELK失败: {e}")
            return False

    def fetch_from_elk(
        self,
        query: Dict[str, Any],
        index: str = "logs-*",
        size: int = 10000
    ) -> List[LogEntry]:
        if not self._elk_client:
            raise RuntimeError("未连接到ELK，请先调用connect_elk")

        try:
            response = self._elk_client.search(
                index=index,
                body=query,
                size=size
            )

            logs = []
            for hit in response['hits']['hits']:
                source = hit['_source']
                source['_id'] = hit['_id']
                source['_index'] = hit['_index']

                log_entry = LogEntry(
                    timestamp=self._extract_timestamp(source.get('@timestamp') or source.get('timestamp')),
                    level=LogLevel.from_string(source.get('level', 'INFO')),
                    message=source.get('message', ''),
                    source=source.get('source', 'elk'),
                    extra=source,
                    raw_log=json.dumps(source)
                )
                logs.append(log_entry)

            return logs

        except Exception as e:
            logger.error(f"从ELK获取日志失败: {e}")
            return []

    def export_to_elk(
        self,
        logs: List[LogEntry],
        index: str = "logs-analyzed"
    ) -> bool:
        if not self._elk_client:
            raise RuntimeError("未连接到ELK，请先调用connect_elk")

        try:
            from elasticsearch.helpers import bulk

            actions = []
            for log in logs:
                doc = log.to_dict()
                doc['@timestamp'] = doc.pop('timestamp')
                actions.append({
                    '_index': index,
                    '_source': doc
                })

            success, _ = bulk(self._elk_client, actions, chunk_size=500)
            logger.info(f"成功导出 {success} 条日志到ELK")
            return True

        except Exception as e:
            logger.error(f"导出到ELK失败: {e}")
            return False
