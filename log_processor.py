"""
日志采集与解析模块
支持多格式日志解析、数据清洗、批量处理
具备 ELK 对接扩展接口
"""
import json
import csv
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Iterator, List, Optional, Dict, Any, Callable, Union
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
from functools import lru_cache

import pandas as pd
from dateutil import parser as date_parser

from log_models import LogEntry, LogLevel, ProcessingResult
from config import Config


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class LogParserError(Exception):
    """日志解析异常"""
    pass


class LogFormatError(Exception):
    """日志格式异常"""
    pass


class BaseLogParser:
    """日志解析器基类"""
    
    def __init__(self, source: str):
        self.source = source
        self.parsed_count = 0
        self.failed_count = 0
    
    def parse(self, content: str) -> Iterator[LogEntry]:
        """解析日志内容，子类必须实现"""
        raise NotImplementedError
    
    def parse_file(self, file_path: Union[str, Path]) -> Iterator[LogEntry]:
        """解析日志文件"""
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        logger.info(f"开始解析文件: {file_path}")
        
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        yield from self.parse(content)


class JSONLogParser(BaseLogParser):
    """JSON 格式日志解析器"""
    
    def parse(self, content: str) -> Iterator[LogEntry]:
        """解析 JSON 格式日志"""
        lines = content.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            try:
                data = json.loads(line)
                entry = self._parse_json_entry(data)
                if entry:
                    self.parsed_count += 1
                    yield entry
            except json.JSONDecodeError as e:
                self.failed_count += 1
                logger.warning(f"JSON 解析失败: {e}, line: {line[:100]}")
            except Exception as e:
                self.failed_count += 1
                logger.error(f"解析异常: {e}")
    
    def _parse_json_entry(self, data: Dict[str, Any]) -> Optional[LogEntry]:
        """解析单条 JSON 日志条目"""
        try:
            timestamp = self._parse_timestamp(data.get('timestamp', data.get('time', data.get('@timestamp'))))
            level = self._parse_level(data.get('level', data.get('severity', 'INFO')))
            message = data.get('message', data.get('msg', data.get('log', '')))
            
            return LogEntry(
                timestamp=timestamp,
                level=level,
                message=str(message),
                source=self.source,
                logger_name=data.get('logger', data.get('logger_name')),
                thread_id=str(data.get('thread', data.get('thread_id', ''))),
                trace_id=data.get('trace_id', data.get('traceId')),
                span_id=data.get('span_id', data.get('spanId')),
                user_id=data.get('user_id', data.get('userId')),
                ip_address=data.get('ip', data.get('ip_address')),
                extra_fields={k: v for k, v in data.items() if k not in [
                    'timestamp', 'time', '@timestamp', 'level', 'severity',
                    'message', 'msg', 'log', 'logger', 'logger_name',
                    'thread', 'thread_id', 'trace_id', 'traceId',
                    'span_id', 'spanId', 'user_id', 'userId', 'ip', 'ip_address'
                ]},
                raw_line=json.dumps(data)
            )
        except Exception as e:
            logger.warning(f"解析条目失败: {e}")
            return None
    
    def _parse_timestamp(self, value: Any) -> datetime:
        """解析时间戳"""
        if isinstance(value, datetime):
            return value
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value)
        if isinstance(value, str):
            return date_parser.parse(value)
        return datetime.now()
    
    def _parse_level(self, value: Any) -> LogLevel:
        """解析日志级别"""
        if isinstance(value, str):
            try:
                return LogLevel(value.upper())
            except ValueError:
                pass
        return LogLevel.INFO


class CSVLogParser(BaseLogParser):
    """CSV 格式日志解析器"""
    
    def __init__(self, source: str, delimiter: str = ',', 
                 field_mapping: Optional[Dict[str, str]] = None):
        super().__init__(source)
        self.delimiter = delimiter
        self.field_mapping = field_mapping or {}
    
    def parse(self, content: str) -> Iterator[LogEntry]:
        """解析 CSV 格式日志"""
        lines = content.strip().split('\n')
        if not lines:
            return
        
        reader = csv.DictReader(lines, delimiter=self.delimiter)
        
        for row in reader:
            try:
                entry = self._parse_csv_row(row)
                if entry:
                    self.parsed_count += 1
                    yield entry
            except Exception as e:
                self.failed_count += 1
                logger.warning(f"CSV 行解析失败: {e}")


class RegexLogParser(BaseLogParser):
    """正则表达式日志解析器（适用于标准日志格式）"""
    
    DEFAULT_PATTERN = r'(?P<timestamp>\d{4}-\d{2}-\d{2}[\sT]\d{2}:\d{2}:\d{2}[\.\d]*)\s+(?P<level>\w+)\s+(?P<message>.*)'
    
    def __init__(self, source: str, pattern: Optional[str] = None,
                 timestamp_format: Optional[str] = None):
        super().__init__(source)
        self.pattern = re.compile(pattern or self.DEFAULT_PATTERN)
        self.timestamp_format = timestamp_format
    
    def parse(self, content: str) -> Iterator[LogEntry]:
        """使用正则表达式解析日志"""
        lines = content.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            try:
                match = self.pattern.match(line)
                if match:
                    entry = self._parse_match(match, line)
                    if entry:
                        self.parsed_count += 1
                        yield entry
                else:
                    self.failed_count += 1
                    logger.debug(f"无法匹配行: {line[:100]}")
            except Exception as e:
                self.failed_count += 1
                logger.warning(f"正则解析失败: {e}")


class XMLLogParser(BaseLogParser):
    """XML 格式日志解析器"""
    
    def parse(self, content: str) -> Iterator[LogEntry]:
        """解析 XML 格式日志"""
        try:
            root = ET.fromstring(content)
            
            for log_elem in root.findall('.//log'):
                try:
                    entry = self._parse_xml_entry(log_elem)
                    if entry:
                        self.parsed_count += 1
                        yield entry
                except Exception as e:
                    self.failed_count += 1
                    logger.warning(f"XML 条目解析失败: {e}")
        except ET.ParseError as e:
            raise LogParseError(f"XML 解析错误: {e}")


class LogProcessor:
    """日志处理器主类"""
    
    PARSERS = {
        'json': JSONLogParser,
        'csv': CSVLogParser,
        'regex': RegexLogParser,
        'xml': XMLLogParser,
        'txt': RegexLogParser,
        'log': RegexLogParser
    }
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()
        self.logger = logging.getLogger(self.__class__.__name__)
        self._data_cleaners: List[Callable[[LogEntry], LogEntry]] = []
        self._filters: List[Callable[[LogEntry], bool]] = []
    
    def add_data_cleaner(self, cleaner: Callable[[LogEntry], LogEntry]):
        """添加数据清洗器"""
        self._data_cleaners.append(cleaner)
    
    def add_filter(self, filter_fn: Callable[[LogEntry], bool]):
        """添加过滤器"""
        self._filters.append(filter_fn)
    
    def detect_format(self, file_path: Union[str, Path]) -> str:
        """检测日志文件格式"""
        file_path = Path(file_path)
        suffix = file_path.suffix.lower().lstrip('.')
        
        if suffix in self.config.LOG_CONFIG.SUPPORTED_FORMATS:
            return suffix
        
        # 尝试通过内容检测
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            sample = f.read(1024)
        
        if sample.strip().startswith('{'):
            return 'json'
        if sample.strip().startswith('<'):
            return 'xml'
        if ',' in sample and '\n' in sample:
            return 'csv'
        
        return 'log'
    
    def get_parser(self, file_path: Union[str, Path], 
                   format_type: Optional[str] = None) -> BaseLogParser:
        """获取对应格式的解析器"""
        if format_type is None:
            format_type = self.detect_format(file_path)
        
        parser_class = self.PARSERS.get(format_type, RegexLogParser)
        return parser_class(source=str(file_path))
    
    def process_file(self, file_path: Union[str, Path],
                     format_type: Optional[str] = None,
                     batch_size: Optional[int] = None) -> ProcessingResult:
        """处理单个日志文件"""
        start_time = datetime.now()
        batch_size = batch_size or self.config.LOG_CONFIG.BATCH_SIZE
        
        try:
            parser = self.get_parser(file_path, format_type)
            entries = list(parser.parse_file(file_path))
            
            # 应用数据清洗
            cleaned_entries = self._clean_data(entries)
            
            # 应用过滤器
            filtered_entries = self._apply_filters(cleaned_entries)
            
            end_time = datetime.now()
            
            return ProcessingResult(
                success=True,
                processed_count=len(filtered_entries),
                failed_count=parser.failed_count,
                start_time=start_time,
                end_time=end_time,
                metadata={
                    'file_path': str(file_path),
                    'format_type': format_type or self.detect_format(file_path),
                    'parser_type': parser.__class__.__name__
                }
            )
            
        except Exception as e:
            end_time = datetime.now()
            return ProcessingResult(
                success=False,
                processed_count=0,
                failed_count=0,
                start_time=start_time,
                end_time=end_time,
                errors=[str(e)],
                metadata={'file_path': str(file_path)}
            )
    
    def process_directory(self, directory: Union[str, Path],
                          pattern: str = '*.log',
                          recursive: bool = True) -> List[ProcessingResult]:
        """批量处理目录中的日志文件"""
        directory = Path(directory)
        results = []
        
        if recursive:
            files = list(directory.rglob(pattern))
        else:
            files = list(directory.glob(pattern))
        
        self.logger.info(f"发现 {len(files)} 个文件待处理")
        
        # 使用线程池并行处理
        max_workers = min(self.config.LOG_CONFIG.MAX_WORKERS, len(files))
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_file = {
                executor.submit(self.process_file, f): f 
                for f in files
            }
            
            for future in as_completed(future_to_file):
                file_path = future_to_file[future]
                try:
                    result = future.result()
                    results.append(result)
                    self.logger.info(f"处理完成: {file_path}, 成功: {result.processed_count}")
                except Exception as e:
                    self.logger.error(f"处理失败: {file_path}, 错误: {e}")
                    results.append(ProcessingResult(
                        success=False,
                        processed_count=0,
                        failed_count=0,
                        start_time=datetime.now(),
                        end_time=datetime.now(),
                        errors=[str(e)],
                        metadata={'file_path': str(file_path)}
                    ))
        
        return results
    
    def process_large_file(self, file_path: Union[str, Path],
                          format_type: Optional[str] = None,
                          chunk_size: Optional[int] = None) -> Iterator[List[LogEntry]]:
        """大文件分块处理，支持 10万+ 日志"""
        chunk_size = chunk_size or self.config.LOG_CONFIG.CHUNK_SIZE
        file_path = Path(file_path)
        
        parser = self.get_parser(file_path, format_type)
        chunk = []
        
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            while True:
                lines = []
                for _ in range(chunk_size):
                    line = f.readline()
                    if not line:
                        break
                    lines.append(line)
                
                if not lines:
                    break
                
                content = ''.join(lines)
                entries = list(parser.parse(content))
                
                # 应用清洗和过滤
                cleaned_entries = self._clean_data(entries)
                filtered_entries = self._apply_filters(cleaned_entries)
                
                if filtered_entries:
                    yield filtered_entries
        
        self.logger.info(f"大文件处理完成: {file_path}")
    
    def to_dataframe(self, entries: List[LogEntry]) -> pd.DataFrame:
        """将日志条目转换为 pandas DataFrame"""
        if not entries:
            return pd.DataFrame()
        
        data = [entry.to_dict() for entry in entries]
        df = pd.DataFrame(data)
        
        # 数据类型转换
        if 'timestamp' in df.columns:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
        
        return df
    
    def _clean_data(self, entries: List[LogEntry]) -> List[LogEntry]:
        """应用数据清洗"""
        cleaned = entries
        for cleaner in self._data_cleaners:
            cleaned = [cleaner(e) for e in cleaned]
        return cleaned
    
    def _apply_filters(self, entries: List[LogEntry]) -> List[LogEntry]:
        """应用过滤器"""
        filtered = entries
        for filter_fn in self._filters:
            filtered = [e for e in filtered if filter_fn(e)]
        return filtered
    
    def export_to_elk(self, entries: List[LogEntry],
                      elk_client: Optional[Any] = None) -> bool:
        """导出到 ELK（扩展接口）"""
        if not self.config.ELK_CONFIG.ENABLED:
            self.logger.warning("ELK 未启用")
            return False
        
        try:
            # 这里可以实现具体的 ELK 导出逻辑
            # 例如使用 elasticsearch-py 客户端
            self.logger.info(f"导出 {len(entries)} 条记录到 ELK")
            return True
        except Exception as e:
            self.logger.error(f"ELK 导出失败: {e}")
            return False


# 常用的数据清洗函数
def trim_message(entry: LogEntry) -> LogEntry:
    """修剪消息首尾空白"""
    entry.message = entry.message.strip()
    return entry


def normalize_level(entry: LogEntry) -> LogEntry:
    """标准化日志级别"""
    level_map = {
        'warn': 'WARNING',
        'fatal': 'CRITICAL',
        'trace': 'DEBUG'
    }
    level_str = entry.level.value.lower()
    if level_str in level_map:
        entry.level = LogLevel(level_map[level_str])
    return entry


def remove_empty_fields(entry: LogEntry) -> LogEntry:
    """移除空字段"""
    entry.extra_fields = {k: v for k, v in entry.extra_fields.items() 
                          if v is not None and v != ''}
    return entry
