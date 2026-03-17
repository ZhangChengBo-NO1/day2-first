"""
异常告警管理模块
支持邮件、钉钉等多种告警渠道
具备告警规则管理、告警历史记录、告警冷却等功能
"""
import json
import hmac
import hashlib
import base64
import urllib.parse
import smtplib
import logging
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any, Callable
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from collections import defaultdict
import threading
import time

import requests

from log_models import LogEntry, LogLevel, AlertRule, Alert, AlertStatus, AlertChannel
from config import Config


logger = logging.getLogger(__name__)


class AlertError(Exception):
    """告警异常"""
    pass


class AlertChannelBase:
    """告警渠道基类"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.name = self.__class__.__name__
    
    def send(self, alert: Alert) -> bool:
        """发送告警，子类必须实现"""
        raise NotImplementedError
    
    def format_message(self, alert: Alert) -> str:
        """格式化告警消息"""
        return f"""
【{alert.level.value}级别告警】

规则: {alert.rule_name}
时间: {alert.created_at.strftime('%Y-%m-%d %H:%M:%S')}
消息: {alert.message}

详情:
{json.dumps(alert.details, ensure_ascii=False, indent=2)}
        """.strip()


class EmailAlertChannel(AlertChannelBase):
    """邮件告警渠道"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.smtp_host = config.get('smtp_host', 'smtp.gmail.com')
        self.smtp_port = config.get('smtp_port', 587)
        self.smtp_user = config.get('smtp_user', '')
        self.smtp_password = config.get('smtp_password', '')
        self.email_from = config.get('email_from', '')
        self.email_to = config.get('email_to', [])
    
    def send(self, alert: Alert) -> bool:
        """发送邮件告警"""
        if not all([self.smtp_user, self.smtp_password, self.email_from, self.email_to]):
            logger.warning("邮件配置不完整，跳过发送")
            return False
        
        try:
            msg = MIMEMultipart('alternative')
            msg['Subject'] = f"[{alert.level.value}] 日志告警 - {alert.rule_name}"
            msg['From'] = self.email_from
            msg['To'] = ', '.join(self.email_to)
            
            # HTML 内容
            html_content = self._format_html(alert)
            msg.attach(MIMEText(html_content, 'html', 'utf-8'))
            
            # 纯文本内容
            text_content = self.format_message(alert)
            msg.attach(MIMEText(text_content, 'plain', 'utf-8'))
            
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_user, self.smtp_password)
                server.sendmail(self.email_from, self.email_to, msg.as_string())
            
            logger.info(f"邮件告警发送成功: {alert.rule_name}")
            return True
            
        except Exception as e:
            logger.error(f"邮件告警发送失败: {e}")
            return False
    
    def _format_html(self, alert: Alert) -> str:
        """格式化 HTML 邮件内容"""
        color_map = {
            LogLevel.DEBUG: '#808080',
            LogLevel.INFO: '#008000',
            LogLevel.WARNING: '#FFA500',
            LogLevel.ERROR: '#FF0000',
            LogLevel.CRITICAL: '#8B0000'
        }
        color = color_map.get(alert.level, '#000000')
        
        details_html = ""
        for key, value in alert.details.items():
            details_html += f"<tr><td><strong>{key}</strong></td><td>{value}</td></tr>"
        
        return f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <h2 style="color: {color};">[{alert.level.value}] 日志告警</h2>
            <table style="border-collapse: collapse; width: 100%;">
                <tr style="background-color: #f2f2f2;">
                    <td style="padding: 8px; border: 1px solid #ddd;"><strong>规则名称</strong></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{alert.rule_name}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><strong>告警时间</strong></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{alert.created_at.strftime('%Y-%m-%d %H:%M:%S')}</td>
                </tr>
                <tr style="background-color: #f2f2f2;">
                    <td style="padding: 8px; border: 1px solid #ddd;"><strong>告警消息</strong></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{alert.message}</td>
                </tr>
                {details_html}
            </table>
        </body>
        </html>
        """


class DingTalkAlertChannel(AlertChannelBase):
    """钉钉告警渠道"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.webhook = config.get('webhook', '')
        self.secret = config.get('secret', '')
    
    def _generate_sign(self, timestamp: str) -> str:
        """生成钉钉签名"""
        string_to_sign = f"{timestamp}\n{self.secret}"
        hmac_code = hmac.new(
            self.secret.encode('utf-8'),
            string_to_sign.encode('utf-8'),
            digestmod=hashlib.sha256
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        return sign
    
    def send(self, alert: Alert) -> bool:
        """发送钉钉告警"""
        if not self.webhook:
            logger.warning("钉钉 Webhook 未配置，跳过发送")
            return False
        
        try:
            timestamp = str(round(time.time() * 1000))
            
            # 构建 Webhook URL
            webhook_url = self.webhook
            if self.secret:
                sign = self._generate_sign(timestamp)
                webhook_url = f"{self.webhook}&timestamp={timestamp}&sign={sign}"
            
            # 构建消息内容
            color_map = {
                LogLevel.DEBUG: '#808080',
                LogLevel.INFO: '#008000',
                LogLevel.WARNING: '#FFA500',
                LogLevel.ERROR: '#FF0000',
                LogLevel.CRITICAL: '#8B0000'
            }
            
            message = {
                "msgtype": "markdown",
                "markdown": {
                    "title": f"日志告警 - {alert.rule_name}",
                    "text": f"""#### [{alert.level.value}] 日志告警
> **规则**: {alert.rule_name}
> **时间**: {alert.created_at.strftime('%Y-%m-%d %H:%M:%S')}
> **消息**: {alert.message}

**详情**:
```json
{json.dumps(alert.details, ensure_ascii=False, indent=2)}
```
                    """
                }
            }
            
            response = requests.post(
                webhook_url,
                json=message,
                headers={'Content-Type': 'application/json'},
                timeout=30
            )
            
            result = response.json()
            if result.get('errcode') == 0:
                logger.info(f"钉钉告警发送成功: {alert.rule_name}")
                return True
            else:
                logger.error(f"钉钉告警发送失败: {result}")
                return False
                
        except Exception as e:
            logger.error(f"钉钉告警发送异常: {e}")
            return False


class WebhookAlertChannel(AlertChannelBase):
    """通用 Webhook 告警渠道"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.url = config.get('url', '')
        self.headers = config.get('headers', {})
        self.method = config.get('method', 'POST')
    
    def send(self, alert: Alert) -> bool:
        """发送 Webhook 告警"""
        if not self.url:
            logger.warning("Webhook URL 未配置，跳过发送")
            return False
        
        try:
            payload = {
                'alert_id': alert.id,
                'rule_id': alert.rule_id,
                'rule_name': alert.rule_name,
                'level': alert.level.value,
                'message': alert.message,
                'details': alert.details,
                'created_at': alert.created_at.isoformat(),
                'channels': [c.value for c in alert.channels]
            }
            
            response = requests.request(
                self.method,
                self.url,
                json=payload,
                headers=self.headers,
                timeout=30
            )
            
            if response.status_code < 400:
                logger.info(f"Webhook 告警发送成功: {alert.rule_name}")
                return True
            else:
                logger.error(f"Webhook 告警发送失败: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Webhook 告警发送异常: {e}")
            return False


class AlertManager:
    """告警管理器主类"""
    
    CHANNELS = {
        AlertChannel.EMAIL: EmailAlertChannel,
        AlertChannel.DINGTALK: DingTalkAlertChannel,
        AlertChannel.WEBHOOK: WebhookAlertChannel
    }
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # 告警规则
        self._rules: Dict[str, AlertRule] = {}
        
        # 告警历史
        self._alerts: List[Alert] = []
        self._max_history = 10000
        
        # 告警渠道
        self._channels: Dict[AlertChannel, AlertChannelBase] = {}
        self._init_channels()
        
        # 冷却管理
        self._cooldown_tracker: Dict[str, datetime] = {}
        
        # 锁
        self._lock = threading.Lock()
        
        # 统计
        self._stats = defaultdict(int)
    
    def _init_channels(self):
        """初始化告警渠道"""
        # 邮件渠道
        if self.config.ALERT_CONFIG.SMTP_USER:
            self._channels[AlertChannel.EMAIL] = EmailAlertChannel({
                'smtp_host': self.config.ALERT_CONFIG.SMTP_HOST,
                'smtp_port': self.config.ALERT_CONFIG.SMTP_PORT,
                'smtp_user': self.config.ALERT_CONFIG.SMTP_USER,
                'smtp_password': self.config.ALERT_CONFIG.SMTP_PASSWORD,
                'email_from': self.config.ALERT_CONFIG.EMAIL_FROM,
                'email_to': self.config.ALERT_CONFIG.EMAIL_TO
            })
        
        # 钉钉渠道
        if self.config.ALERT_CONFIG.DINGTALK_WEBHOOK:
            self._channels[AlertChannel.DINGTALK] = DingTalkAlertChannel({
                'webhook': self.config.ALERT_CONFIG.DINGTALK_WEBHOOK,
                'secret': self.config.ALERT_CONFIG.DINGTALK_SECRET
            })
    
    def add_rule(self, rule: AlertRule) -> str:
        """添加告警规则"""
        with self._lock:
            self._rules[rule.id] = rule
            self.logger.info(f"添加告警规则: {rule.name}")
            return rule.id
    
    def remove_rule(self, rule_id: str) -> bool:
        """移除告警规则"""
        with self._lock:
            if rule_id in self._rules:
                del self._rules[rule_id]
                return True
            return False
    
    def get_rule(self, rule_id: str) -> Optional[AlertRule]:
        """获取告警规则"""
        return self._rules.get(rule_id)
    
    def list_rules(self) -> List[AlertRule]:
        """列出所有告警规则"""
        return list(self._rules.values())
    
    def enable_rule(self, rule_id: str) -> bool:
        """启用告警规则"""
        rule = self._rules.get(rule_id)
        if rule:
            rule.enabled = True
            return True
        return False
    
    def disable_rule(self, rule_id: str) -> bool:
        """禁用告警规则"""
        rule = self._rules.get(rule_id)
        if rule:
            rule.enabled = False
            return True
        return False
    
    def check_log(self, entry: LogEntry) -> List[Alert]:
        """检查单条日志是否触发告警"""
        triggered_alerts = []
        
        for rule in self._rules.values():
            if not rule.enabled:
                continue
            
            # 检查冷却
            if self._is_in_cooldown(rule.id):
                continue
            
            # 检查条件
            if self._evaluate_condition(rule.condition, entry):
                alert = self._create_alert(rule, entry)
                if self._send_alert(alert):
                    triggered_alerts.append(alert)
                    self._update_cooldown(rule.id)
                    rule.last_triggered = datetime.now()
                    rule.trigger_count += 1
        
        return triggered_alerts
    
    def check_logs(self, entries: List[LogEntry]) -> List[Alert]:
        """批量检查日志"""
        all_alerts = []
        for entry in entries:
            alerts = self.check_log(entry)
            all_alerts.extend(alerts)
        return all_alerts
    
    def _is_in_cooldown(self, rule_id: str) -> bool:
        """检查规则是否在冷却中"""
        last_triggered = self._cooldown_tracker.get(rule_id)
        if last_triggered is None:
            return False
        
        rule = self._rules.get(rule_id)
        if rule is None:
            return False
        
        cooldown_end = last_triggered + timedelta(seconds=rule.cooldown)
        return datetime.now() < cooldown_end
    
    def _update_cooldown(self, rule_id: str):
        """更新冷却时间"""
        self._cooldown_tracker[rule_id] = datetime.now()
    
    def _evaluate_condition(self, condition: str, entry: LogEntry) -> bool:
        """评估告警条件"""
        try:
            # 简单的条件评估
            # 支持: level == 'ERROR', message contains 'exception', etc.
            
            # 构建评估上下文
            context = {
                'level': entry.level.value,
                'message': entry.message,
                'source': entry.source,
                'logger_name': entry.logger_name or '',
                'user_id': entry.user_id or '',
                'ip_address': entry.ip_address or ''
            }
            context.update(entry.extra_fields)
            
            # 安全评估（简化版）
            if '==' in condition:
                key, value = condition.split('==', 1)
                key = key.strip()
                value = value.strip().strip("'\"")
                return str(context.get(key, '')) == value
            
            if 'contains' in condition.lower():
                key, value = condition.lower().split('contains', 1)
                key = key.strip()
                value = value.strip().strip("'\"")
                return value in str(context.get(key, '')).lower()
            
            return False
            
        except Exception as e:
            self.logger.error(f"条件评估失败: {e}")
            return False
    
    def _create_alert(self, rule: AlertRule, entry: LogEntry) -> Alert:
        """创建告警实例"""
        return Alert(
            rule_id=rule.id,
            rule_name=rule.name,
            level=rule.level,
            message=f"触发规则: {rule.description}",
            details={
                'log_message': entry.message,
                'log_level': entry.level.value,
                'log_source': entry.source,
                'log_timestamp': entry.timestamp.isoformat(),
                'condition': rule.condition
            },
            channels=rule.channels
        )
    
    def _send_alert(self, alert: Alert) -> bool:
        """发送告警"""
        success = False
        
        for channel_type in alert.channels:
            channel = self._channels.get(channel_type)
            if channel:
                if channel.send(alert):
                    success = True
                    self._stats[f'{channel_type.value}_success'] += 1
                else:
                    self._stats[f'{channel_type.value}_failed'] += 1
        
        # 更新告警状态
        if success:
            alert.status = AlertStatus.SENT
            alert.sent_at = datetime.now()
        
        # 保存到历史
        self._add_alert_to_history(alert)
        
        return success
    
    def _add_alert_to_history(self, alert: Alert):
        """添加告警到历史记录"""
        with self._lock:
            self._alerts.append(alert)
            # 限制历史记录大小
            if len(self._alerts) > self._max_history:
                self._alerts = self._alerts[-self._max_history:]
    
    def get_alert_history(self, limit: int = 100,
                          status: Optional[AlertStatus] = None) -> List[Alert]:
        """获取告警历史"""
        alerts = self._alerts
        if status:
            alerts = [a for a in alerts if a.status == status]
        return alerts[-limit:]
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        """确认告警"""
        for alert in self._alerts:
            if alert.id == alert_id:
                alert.status = AlertStatus.ACKNOWLEDGED
                alert.acknowledged_at = datetime.now()
                return True
        return False
    
    def resolve_alert(self, alert_id: str) -> bool:
        """解决告警"""
        for alert in self._alerts:
            if alert.id == alert_id:
                alert.status = AlertStatus.RESOLVED
                alert.resolved_at = datetime.now()
                return True
        return False
    
    def get_stats(self) -> Dict[str, Any]:
        """获取告警统计"""
        return {
            'total_rules': len(self._rules),
            'enabled_rules': sum(1 for r in self._rules.values() if r.enabled),
            'total_alerts': len(self._alerts),
            'pending_alerts': sum(1 for a in self._alerts if a.status == AlertStatus.PENDING),
            'sent_alerts': sum(1 for a in self._alerts if a.status == AlertStatus.SENT),
            'channel_stats': dict(self._stats)
        }
    
    def add_channel(self, channel_type: AlertChannel, config: Dict[str, Any]):
        """添加告警渠道"""
        channel_class = self.CHANNELS.get(channel_type)
        if channel_class:
            self._channels[channel_type] = channel_class(config)
            self.logger.info(f"添加告警渠道: {channel_type.value}")


# 预定义的告警规则模板
def create_error_alert_rule(name: str = "错误日志告警") -> AlertRule:
    """创建错误日志告警规则"""
    return AlertRule(
        name=name,
        description="检测到 ERROR 级别日志",
        condition="level == 'ERROR'",
        level=LogLevel.ERROR,
        channels=[AlertChannel.EMAIL, AlertChannel.DINGTALK],
        cooldown=300
    )


def create_exception_alert_rule(name: str = "异常告警") -> AlertRule:
    """创建异常告警规则"""
    return AlertRule(
        name=name,
        description="检测到异常关键字",
        condition="message contains 'exception'",
        level=LogLevel.ERROR,
        channels=[AlertChannel.DINGTALK],
        cooldown=600
    )


def create_high_frequency_alert_rule(name: str = "高频错误告警",
                                      threshold: int = 100) -> AlertRule:
    """创建高频错误告警规则"""
    return AlertRule(
        name=name,
        description=f"错误日志频率超过 {threshold} 条/分钟",
        condition=f"error_count > {threshold}",
        level=LogLevel.CRITICAL,
        channels=[AlertChannel.EMAIL, AlertChannel.DINGTALK],
        cooldown=300
    )
