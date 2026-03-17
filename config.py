"""
日志分析与告警系统配置文件
"""
import os
from dataclasses import dataclass
from typing import List, Dict, Optional


@dataclass
class LogConfig:
    """日志处理配置"""
    SUPPORTED_FORMATS: List[str] = None
    BATCH_SIZE: int = 10000
    MAX_WORKERS: int = 4
    CHUNK_SIZE: int = 5000
    
    def __post_init__(self):
        if self.SUPPORTED_FORMATS is None:
            self.SUPPORTED_FORMATS = ['json', 'csv', 'txt', 'log', 'xml']


@dataclass
class AlertConfig:
    """告警配置"""
    # 邮件配置
    SMTP_HOST: str = 'smtp.gmail.com'
    SMTP_PORT: int = 587
    SMTP_USER: str = ''
    SMTP_PASSWORD: str = ''
    EMAIL_FROM: str = ''
    EMAIL_TO: List[str] = None
    
    # 钉钉配置
    DINGTALK_WEBHOOK: str = ''
    DINGTALK_SECRET: str = ''
    
    # 告警阈值
    ERROR_THRESHOLD: int = 10
    WARNING_THRESHOLD: int = 50
    ALERT_COOLDOWN: int = 300  # 秒
    
    def __post_init__(self):
        if self.EMAIL_TO is None:
            self.EMAIL_TO = []


@dataclass
class VisualizationConfig:
    """可视化配置"""
    OUTPUT_DIR: str = 'reports'
    THEME: str = 'plotly'
    CHART_HEIGHT: int = 600
    CHART_WIDTH: int = 1000
    ENABLE_REALTIME: bool = True
    REFRESH_INTERVAL: int = 30


@dataclass
class ELKConfig:
    """ELK 对接配置"""
    ENABLED: bool = False
    HOST: str = 'localhost'
    PORT: int = 9200
    INDEX: str = 'logs'
    USERNAME: str = ''
    PASSWORD: str = ''
    SSL: bool = False


class Config:
    """全局配置类"""
    
    # 日志配置
    LOG_CONFIG = LogConfig()
    
    # 告警配置
    ALERT_CONFIG = AlertConfig()
    
    # 可视化配置
    VIS_CONFIG = VisualizationConfig()
    
    # ELK 配置
    ELK_CONFIG = ELKConfig()
    
    # 系统配置
    DEBUG: bool = False
    LOG_LEVEL: str = 'INFO'
    DATA_RETENTION_DAYS: int = 30
    
    @classmethod
    def load_from_env(cls):
        """从环境变量加载配置"""
        # 邮件配置
        cls.ALERT_CONFIG.SMTP_HOST = os.getenv('SMTP_HOST', cls.ALERT_CONFIG.SMTP_HOST)
        cls.ALERT_CONFIG.SMTP_PORT = int(os.getenv('SMTP_PORT', cls.ALERT_CONFIG.SMTP_PORT))
        cls.ALERT_CONFIG.SMTP_USER = os.getenv('SMTP_USER', cls.ALERT_CONFIG.SMTP_USER)
        cls.ALERT_CONFIG.SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', cls.ALERT_CONFIG.SMTP_PASSWORD)
        cls.ALERT_CONFIG.EMAIL_FROM = os.getenv('EMAIL_FROM', cls.ALERT_CONFIG.EMAIL_FROM)
        
        # 钉钉配置
        cls.ALERT_CONFIG.DINGTALK_WEBHOOK = os.getenv('DINGTALK_WEBHOOK', '')
        cls.ALERT_CONFIG.DINGTALK_SECRET = os.getenv('DINGTALK_SECRET', '')
        
        # ELK 配置
        cls.ELK_CONFIG.ENABLED = os.getenv('ELK_ENABLED', 'false').lower() == 'true'
        cls.ELK_CONFIG.HOST = os.getenv('ELK_HOST', cls.ELK_CONFIG.HOST)
        cls.ELK_CONFIG.PORT = int(os.getenv('ELK_PORT', cls.ELK_CONFIG.PORT))
        cls.ELK_CONFIG.USERNAME = os.getenv('ELK_USERNAME', '')
        cls.ELK_CONFIG.PASSWORD = os.getenv('ELK_PASSWORD', '')


# 初始化配置
Config.load_from_env()
