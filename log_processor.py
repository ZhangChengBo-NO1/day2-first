import json
import re
import csv
from datetime import datetime
from typing import List, Dict, Any, Optional, Generator, TextIO
import pandas as pd
from io import StringIO
import os
from log_models import (
    LogEntry, LogLevel, LogFormat, ProcessingResult,
    LogStats, ELKConnector
)


class LogParser:
    SYSLOG_PATTERN = re.compile(
        r'(\w{3}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+(\S+)\s+(\S+):\s+(.*)'
    )

    TEXT_PATTERNS = [
        re.compile(
            r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[.,]?\d*)\s+'
            r'(D(?:EBUG)?|I(?:NFO)?|W(?:ARN(?:ING)?)?|E(?:RR(?:OR)?)?|C(?:RITICAL)?|FATAL)\s+(.*)'
        ),
        re.compile(
            r'\[(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}[.,]?\d*)\]\s+'
            r'\[(D(?:EBUG)?|I(?:NFO)?|W(?:ARN(?:ING)?)?|E(?:RR(?:OR)?)?|C(?:RITICAL)?|FATAL)\]\s+(.*)'
        ),
    ]

    @staticmethod
    def _normalize_level(level_str: str) -> LogLevel:
        mapping = {
            'WARN': 'WARNING',
            'W': 'WARNING',
            'ERR': 'ERROR',
            'E': 'ERROR',
            'I': 'INFO',
            'D': 'DEBUG',
            'C': 'CRITICAL',
            'FATAL': 'CRITICAL',
        }
        normalized = mapping.get(level_str.upper(), level_str.upper())
        try:
            return LogLevel(normalized)
        except ValueError:
            return LogLevel.INFO

    @staticmethod
    def parse_timestamp(ts_str: str) -> datetime:
        formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M:%S.%f",
            "%b %d %H:%M:%S",
            "%b %d %H:%M:%S %Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(ts_str.strip(), fmt)
                if dt.year == 1900:
                    dt = dt.replace(year=datetime.now().year)
                return dt
            except ValueError:
                continue
        return datetime.now()

    @staticmethod
    def parse_json(line: str) -> Optional[LogEntry]:
        try:
            data = json.loads(line)
            timestamp = data.get('timestamp', data.get('time', data.get('@timestamp')))
            if timestamp:
                timestamp = LogParser.parse_timestamp(str(timestamp))
            else:
                timestamp = datetime.now()

            level_str = data.get('level', data.get('loglevel', 'INFO'))
            level = LogParser._normalize_level(level_str)

            message = data.get('message', data.get('msg', ''))
            source = data.get('source', data.get('service', data.get('app', 'unknown')))

            metadata = {k: v for k, v in data.items() if k not in
                        ['timestamp', 'time', '@timestamp', 'level', 'loglevel', 'message', 'msg', 'source', 'service', 'app']}

            return LogEntry(
                timestamp=timestamp,
                level=level,
                message=str(message),
                source=str(source),
                metadata=metadata,
                raw_log=line
            )
        except (json.JSONDecodeError, ValueError):
            return None

    @staticmethod
    def parse_text(line: str) -> Optional[LogEntry]:
        for pattern in LogParser.TEXT_PATTERNS:
            match = pattern.match(line)
            if match:
                try:
                    timestamp = LogParser.parse_timestamp(match.group(1))
                    level = LogParser._normalize_level(match.group(2))
                    message = match.group(3)
                    return LogEntry(
                        timestamp=timestamp,
                        level=level,
                        message=message,
                        source='unknown',
                        raw_log=line
                    )
                except ValueError:
                    continue
        return None

    @staticmethod
    def parse_syslog(line: str) -> Optional[LogEntry]:
        match = LogParser.SYSLOG_PATTERN.match(line)
        if match:
            try:
                timestamp = LogParser.parse_timestamp(match.group(1))
                source = match.group(2)
                message = match.group(4)
                return LogEntry(
                    timestamp=timestamp,
                    level=LogLevel.INFO,
                    message=message,
                    source=source,
                    raw_log=line
                )
            except ValueError:
                pass
        return None

    @staticmethod
    def parse_line(line: str, log_format: LogFormat = LogFormat.TEXT) -> Optional[LogEntry]:
        line = line.strip()
        if not line:
            return None

        parsers = {
            LogFormat.JSON: LogParser.parse_json,
            LogFormat.SYSLOG: LogParser.parse_syslog,
            LogFormat.TEXT: LogParser.parse_text,
        }

        parser = parsers.get(log_format, LogParser.parse_text)
        result = parser(line)

        if result is None and log_format != LogFormat.JSON:
            try:
                result = LogParser.parse_json(line)
            except Exception:
                pass

        if result is None and log_format == LogFormat.TEXT:
            result = LogEntry(
                timestamp=datetime.now(),
                level=LogLevel.INFO,
                message=line,
                source='unknown',
                raw_log=line
            )

        return result


class LogCollector:
    def __init__(self):
        self.parsers = LogParser()

    def collect_from_file(self, file_path: str, log_format: LogFormat = LogFormat.TEXT,
                          chunk_size: int = 10000) -> Generator[List[LogEntry], None, None]:
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                chunk = []
                for line in f:
                    entry = self.parsers.parse_line(line, log_format)
                    if entry:
                        chunk.append(entry)
                    if len(chunk) >= chunk_size:
                        yield chunk
                        chunk = []
                if chunk:
                    yield chunk
        except FileNotFoundError:
            raise ValueError(f"File not found: {file_path}")
        except Exception as e:
            raise ValueError(f"Error reading file {file_path}: {str(e)}")

    def collect_from_directory(self, dir_path: str, pattern: str = "*.log",
                               log_format: LogFormat = LogFormat.TEXT,
                               chunk_size: int = 10000) -> Generator[List[LogEntry], None, None]:
        import glob
        if not os.path.isdir(dir_path):
            raise ValueError(f"Directory not found: {dir_path}")

        search_path = os.path.join(dir_path, pattern)
        for file_path in glob.glob(search_path, recursive=True):
            if os.path.isfile(file_path):
                yield from self.collect_from_file(file_path, log_format, chunk_size)

    def collect_from_string(self, content: str, log_format: LogFormat = LogFormat.TEXT) -> List[LogEntry]:
        entries = []
        for line in content.split('\n'):
            entry = self.parsers.parse_line(line, log_format)
            if entry:
                entries.append(entry)
        return entries


class LogCleaner:
    @staticmethod
    def remove_duplicates(entries: List[LogEntry]) -> List[LogEntry]:
        seen = set()
        result = []
        for entry in entries:
            key = (entry.timestamp.isoformat(), entry.level.value, entry.message, entry.source)
            if key not in seen:
                seen.add(key)
                result.append(entry)
        return result

    @staticmethod
    def filter_by_level(entries: List[LogEntry], levels: List[LogLevel]) -> List[LogEntry]:
        return [e for e in entries if e.level in levels]

    @staticmethod
    def filter_by_time_range(entries: List[LogEntry], start_time: datetime,
                             end_time: datetime) -> List[LogEntry]:
        return [e for e in entries if start_time <= e.timestamp <= end_time]

    @staticmethod
    def filter_by_keyword(entries: List[LogEntry], keyword: str, case_sensitive: bool = False) -> List[LogEntry]:
        if case_sensitive:
            return [e for e in entries if keyword in e.message or keyword in str(e.metadata)]
        keyword_lower = keyword.lower()
        return [e for e in entries if
                keyword_lower in e.message.lower() or
                keyword_lower in str(e.metadata).lower()]

    @staticmethod
    def sanitize_messages(entries: List[LogEntry], patterns: List[str] = None) -> List[LogEntry]:
        if patterns is None:
            patterns = [
                r'(password|pwd|token|secret|apikey)[=:]\s*\S+',
                r'\b\d{4}[-.\s]?\d{4}[-.\s]?\d{4}[-.\s]?\d{4}\b',
            ]
        for entry in entries:
            for pattern in patterns:
                entry.message = re.sub(pattern, '[REDACTED]', entry.message, flags=re.IGNORECASE)
        return entries


class LogProcessor:
    def __init__(self, elk_connector: Optional[ELKConnector] = None):
        self.collector = LogCollector()
        self.cleaner = LogCleaner()
        self.elk_connector = elk_connector

    def process_file(self, file_path: str, log_format: LogFormat = LogFormat.TEXT,
                     clean: bool = True, send_to_elk: bool = False) -> ProcessingResult:
        result = ProcessingResult(success=True)
        all_entries = []

        try:
            for chunk in self.collector.collect_from_file(file_path, log_format):
                result.processed_count += len(chunk)
                all_entries.extend(chunk)

                if send_to_elk and self.elk_connector:
                    if not self.elk_connector.connected:
                        self.elk_connector.connect()
                    self.elk_connector.bulk_index(chunk)

            if clean:
                all_entries = self.cleaner.remove_duplicates(all_entries)
                all_entries = self.cleaner.sanitize_messages(all_entries)

            result.log_entries = all_entries
            result.stats = self.calculate_stats(all_entries)

        except Exception as e:
            result.success = False
            result.error_messages.append(str(e))

        return result

    def process_files_batch(self, file_paths: List[str], log_format: LogFormat = LogFormat.TEXT,
                            chunk_size: int = 50000) -> ProcessingResult:
        result = ProcessingResult(success=True)
        all_entries = []

        for file_path in file_paths:
            try:
                for chunk in self.collector.collect_from_file(file_path, log_format, chunk_size):
                    result.processed_count += len(chunk)
                    all_entries.extend(chunk)
            except Exception as e:
                result.failed_count += 1
                result.error_messages.append(f"{file_path}: {str(e)}")

        result.log_entries = all_entries
        result.stats = self.calculate_stats(all_entries)
        return result

    def process_large_file(self, file_path: str, log_format: LogFormat = LogFormat.TEXT,
                           chunk_callback=None) -> ProcessingResult:
        result = ProcessingResult(success=True)

        try:
            for chunk in self.collector.collect_from_file(file_path, log_format):
                result.processed_count += len(chunk)
                chunk = self.cleaner.remove_duplicates(chunk)

                if chunk_callback:
                    chunk_callback(chunk)

                if result.stats is None:
                    result.stats = self.calculate_stats(chunk)
                else:
                    chunk_stats = self.calculate_stats(chunk)
                    result.stats = self.merge_stats(result.stats, chunk_stats)

        except Exception as e:
            result.success = False
            result.error_messages.append(str(e))

        return result

    @staticmethod
    def calculate_stats(entries: List[LogEntry]) -> LogStats:
        stats = LogStats()
        stats.total_count = len(entries)

        for entry in entries:
            stats.level_distribution[entry.level] = stats.level_distribution.get(entry.level, 0) + 1
            stats.source_distribution[entry.source] = stats.source_distribution.get(entry.source, 0) + 1

            if stats.time_range_start is None or entry.timestamp < stats.time_range_start:
                stats.time_range_start = entry.timestamp
            if stats.time_range_end is None or entry.timestamp > stats.time_range_end:
                stats.time_range_end = entry.timestamp

        error_count = sum(stats.level_distribution.get(l, 0) for l in [LogLevel.ERROR, LogLevel.CRITICAL])
        stats.error_rate = (error_count / stats.total_count) if stats.total_count > 0 else 0.0

        return stats

    @staticmethod
    def merge_stats(stats1: LogStats, stats2: LogStats) -> LogStats:
        merged = LogStats()
        merged.total_count = stats1.total_count + stats2.total_count

        for level in LogLevel:
            merged.level_distribution[level] = (
                stats1.level_distribution.get(level, 0) +
                stats2.level_distribution.get(level, 0)
            )

        all_sources = set(stats1.source_distribution.keys()) | set(stats2.source_distribution.keys())
        for source in all_sources:
            merged.source_distribution[source] = (
                stats1.source_distribution.get(source, 0) +
                stats2.source_distribution.get(source, 0)
            )

        if stats1.time_range_start and stats2.time_range_start:
            merged.time_range_start = min(stats1.time_range_start, stats2.time_range_start)
        else:
            merged.time_range_start = stats1.time_range_start or stats2.time_range_start

        if stats1.time_range_end and stats2.time_range_end:
            merged.time_range_end = max(stats1.time_range_end, stats2.time_range_end)
        else:
            merged.time_range_end = stats1.time_range_end or stats2.time_range_end

        error_count = sum(merged.level_distribution.get(l, 0) for l in [LogLevel.ERROR, LogLevel.CRITICAL])
        merged.error_rate = (error_count / merged.total_count) if merged.total_count > 0 else 0.0

        return merged

    def to_dataframe(self, entries: List[LogEntry]) -> pd.DataFrame:
        data = []
        for entry in entries:
            row = {
                'timestamp': entry.timestamp,
                'level': entry.level.value,
                'message': entry.message,
                'source': entry.source,
            }
            row.update(entry.metadata)
            data.append(row)
        return pd.DataFrame(data)

    def export_to_csv(self, entries: List[LogEntry], output_path: str) -> bool:
        try:
            df = self.to_dataframe(entries)
            df.to_csv(output_path, index=False, encoding='utf-8')
            return True
        except Exception:
            return False

    def export_to_json(self, entries: List[LogEntry], output_path: str) -> bool:
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump([e.to_dict() for e in entries], f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False
