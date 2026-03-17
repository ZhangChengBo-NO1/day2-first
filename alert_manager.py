# -*- coding: utf-8 -*-
"""
异常告警管理模块
支持邮件告警、钉钉告警、告警规则管理、告警抑制与聚合
"""

import hashlib
import json
import logging
import re
import smtplib
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Callable, Dict, List, Optional, Set
from threading import Lock, Thread
import queue

import requests

from log_models import (
    Alert,
    AlertChannel,
    AlertRule,
    AlertSeverity,
    LogEntry,
    LogLevel
)

logger = logging.getLogger(__name__)


class AlertError(Exception):
    """告警异常"""
    pass


@dataclass
class EmailConfig:
    """邮件配置"""
    smtp_host: str = "smtp.example.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    use_tls: bool = True
    from_address: str = ""
    from_name: str = "日志告警系统"


@dataclass
class DingTalkConfig:
    """钉钉配置"""
    webhook_url: str = ""
    secret: str = ""
    at_mobiles: List[str] = field(default_factory=list)
    at_user_ids: List[str] = field(default_factory=list)
    is_at_all: bool = False


@dataclass
class WebhookConfig:
    """Webhook配置"""
    url: str = ""
    method: str = "POST"
    headers: Dict[str, str] = field(default_factory=lambda: {"Content-Type": "application/json"})
    timeout: int = 30


class AlertRuleEngine:
    """告警规则引擎"""

    def __init__(self):
        self.rules: Dict[str, AlertRule] = {}
        self._lock = Lock()

    def add_rule(self, rule: AlertRule) -> None:
        with self._lock:
            self.rules[rule.rule_id] = rule
            logger.info(f"添加告警规则: {rule.name} (ID: {rule.rule_id})")

    def remove_rule(self, rule_id: str) -> bool:
        with self._lock:
            if rule_id in self.rules:
                del self.rules[rule_id]
                logger.info(f"移除告警规则: {rule_id}")
                return True
            return False

    def get_rule(self, rule_id: str) -> Optional[AlertRule]:
        return self.rules.get(rule_id)

    def get_all_rules(self) -> List[AlertRule]:
        return list(self.rules.values())

    def enable_rule(self, rule_id: str) -> bool:
        with self._lock:
            if rule_id in self.rules:
                self.rules[rule_id].enabled = True
                return True
            return False

    def disable_rule(self, rule_id: str) -> bool:
        with self._lock:
            if rule_id in self.rules:
                self.rules[rule_id].enabled = False
                return True
            return False

    def evaluate(self, log: LogEntry) -> List[AlertRule]:
        matched_rules = []

        for rule in self.rules.values():
            if not rule.enabled:
                continue

            if self._match_condition(log, rule):
                matched_rules.append(rule)

        return matched_rules

    def _match_condition(self, log: LogEntry, rule: AlertRule) -> bool:
        condition = rule.condition.lower()

        if 'level:' in condition:
            level_match = re.search(r'level:\s*(\w+)', condition)
            if level_match:
                target_level = level_match.group(1).upper()
                if log.level.value != target_level:
                    return False

        if 'message:' in condition:
            msg_match = re.search(r'message:\s*["\']?(.+?)["\']?(?:\s|$)', condition)
            if msg_match:
                pattern = msg_match.group(1)
                if pattern not in log.message.lower():
                    return False

        if 'source:' in condition:
            src_match = re.search(r'source:\s*["\']?(.+?)["\']?(?:\s|$)', condition)
            if src_match:
                source_pattern = src_match.group(1)
                if source_pattern not in log.source.lower():
                    return False

        if 'regex:' in condition:
            regex_match = re.search(r'regex:\s*["\'](.+?)["\']', condition)
            if regex_match:
                pattern = regex_match.group(1)
                if not re.search(pattern, log.message, re.IGNORECASE):
                    return False

        return True


class AlertSuppression:
    """告警抑制管理"""

    def __init__(self, default_suppress_time: int = 300):
        self.default_suppress_time = default_suppress_time
        self._suppressed: Dict[str, datetime] = {}
        self._lock = Lock()

    def is_suppressed(self, alert_key: str) -> bool:
        with self._lock:
            if alert_key in self._suppressed:
                suppressed_until = self._suppressed[alert_key]
                if datetime.now() < suppressed_until:
                    return True
                else:
                    del self._suppressed[alert_key]
            return False

    def suppress(self, alert_key: str, duration: int = None) -> None:
        duration = duration or self.default_suppress_time
        with self._lock:
            self._suppressed[alert_key] = datetime.now() + timedelta(seconds=duration)

    def clear_suppression(self, alert_key: str) -> None:
        with self._lock:
            if alert_key in self._suppressed:
                del self._suppressed[alert_key]

    def clear_all(self) -> None:
        with self._lock:
            self._suppressed.clear()


class AlertAggregator:
    """告警聚合器"""

    def __init__(self, window_size: int = 60):
        self.window_size = window_size
        self._buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self._lock = Lock()

    def add_alert(self, rule_id: str, log: LogEntry) -> Optional[Dict[str, Any]]:
        with self._lock:
            now = datetime.now()
            cutoff = now - timedelta(seconds=self.window_size)

            self._buckets[rule_id] = [
                item for item in self._buckets[rule_id]
                if item['timestamp'] > cutoff
            ]

            self._buckets[rule_id].append({
                'timestamp': now,
                'log': log
            })

            return {
                'rule_id': rule_id,
                'count': len(self._buckets[rule_id]),
                'first_occurrence': self._buckets[rule_id][0]['timestamp'],
                'last_occurrence': now,
                'logs': [item['log'] for item in self._buckets[rule_id]]
            }

    def get_aggregated(self, rule_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            if rule_id in self._buckets and self._buckets[rule_id]:
                return {
                    'rule_id': rule_id,
                    'count': len(self._buckets[rule_id]),
                    'logs': [item['log'] for item in self._buckets[rule_id]]
                }
            return None

    def clear(self, rule_id: str = None) -> None:
        with self._lock:
            if rule_id:
                self._buckets.pop(rule_id, None)
            else:
                self._buckets.clear()


class EmailSender:
    """邮件发送器"""

    def __init__(self, config: EmailConfig):
        self.config = config

    def send(
        self,
        to_addresses: List[str],
        subject: str,
        content: str,
        html_content: str = None
    ) -> bool:
        try:
            msg = MIMEMultipart('alternative')
            msg['From'] = f"{self.config.from_name} <{self.config.from_address}>"
            msg['To'] = ', '.join(to_addresses)
            msg['Subject'] = subject

            msg.attach(MIMEText(content, 'plain', 'utf-8'))

            if html_content:
                msg.attach(MIMEText(html_content, 'html', 'utf-8'))

            if self.config.use_tls:
                smtp = smtplib.SMTP(self.config.smtp_host, self.config.smtp_port)
                smtp.starttls()
            else:
                smtp = smtplib.SMTP_SSL(self.config.smtp_host, self.config.smtp_port)

            smtp.login(self.config.smtp_user, self.config.smtp_password)
            smtp.sendmail(self.config.from_address, to_addresses, msg.as_string())
            smtp.quit()

            logger.info(f"邮件发送成功: {to_addresses}")
            return True

        except Exception as e:
            logger.error(f"邮件发送失败: {e}")
            return False

    def send_alert(self, alert: Alert, recipients: List[str]) -> bool:
        subject = f"[{alert.severity.value.upper()}] 告警: {alert.rule_name}"

        content = f"""
告警通知
================

告警ID: {alert.alert_id}
规则名称: {alert.rule_name}
严重程度: {alert.severity.value}
触发时间: {alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}
来源: {alert.source}

告警信息:
{alert.message}

详细信息:
{json.dumps(alert.details, ensure_ascii=False, indent=2)}

---
此邮件由日志告警系统自动发送
"""

        html_content = f"""
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; }}
        .alert-box {{ border: 1px solid #ddd; padding: 20px; border-radius: 5px; }}
        .severity-{alert.severity.value} {{ background-color: {self._get_severity_color(alert.severity)}; color: white; padding: 5px 10px; border-radius: 3px; }}
        .info-table {{ width: 100%; border-collapse: collapse; margin-top: 15px; }}
        .info-table td {{ padding: 8px; border-bottom: 1px solid #eee; }}
        .info-table td:first-child {{ font-weight: bold; width: 120px; }}
    </style>
</head>
<body>
    <div class="alert-box">
        <h2>告警通知</h2>
        <p><span class="severity-{alert.severity.value}">{alert.severity.value.upper()}</span></p>
        <table class="info-table">
            <tr><td>告警ID</td><td>{alert.alert_id}</td></tr>
            <tr><td>规则名称</td><td>{alert.rule_name}</td></tr>
            <tr><td>触发时间</td><td>{alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}</td></tr>
            <tr><td>来源</td><td>{alert.source}</td></tr>
        </table>
        <h3>告警信息</h3>
        <pre>{alert.message}</pre>
    </div>
</body>
</html>
"""

        return self.send(recipients, subject, content, html_content)

    def _get_severity_color(self, severity: AlertSeverity) -> str:
        colors = {
            AlertSeverity.LOW: "#28a745",
            AlertSeverity.MEDIUM: "#ffc107",
            AlertSeverity.HIGH: "#fd7e14",
            AlertSeverity.CRITICAL: "#dc3545"
        }
        return colors.get(severity, "#6c757d")


class DingTalkSender:
    """钉钉消息发送器"""

    def __init__(self, config: DingTalkConfig):
        self.config = config

    def _generate_sign(self, timestamp: str) -> str:
        import hmac
        import base64

        string_to_sign = f"{timestamp}\n{self.config.secret}"
        hmac_code = hmac.new(
            self.config.secret.encode('utf-8'),
            string_to_sign.encode('utf-8'),
            digestmod='sha256'
        ).digest()
        sign = base64.b64encode(hmac_code).decode('utf-8')
        return sign

    def send_markdown(self, title: str, content: str) -> bool:
        try:
            url = self.config.webhook_url
            timestamp = str(int(time.time() * 1000))

            if self.config.secret:
                sign = self._generate_sign(timestamp)
                url = f"{url}&timestamp={timestamp}&sign={sign}"

            data = {
                "msgtype": "markdown",
                "markdown": {
                    "title": title,
                    "text": content
                },
                "at": {
                    "atMobiles": self.config.at_mobiles,
                    "atUserIds": self.config.at_user_ids,
                    "isAtAll": self.config.is_at_all
                }
            }

            response = requests.post(
                url,
                json=data,
                headers={"Content-Type": "application/json"},
                timeout=10
            )

            result = response.json()
            if result.get('errcode') == 0:
                logger.info("钉钉消息发送成功")
                return True
            else:
                logger.error(f"钉钉消息发送失败: {result}")
                return False

        except Exception as e:
            logger.error(f"钉钉消息发送异常: {e}")
            return False

    def send_alert(self, alert: Alert) -> bool:
        title = f"[{alert.severity.value.upper()}] {alert.rule_name}"

        content = f"""
## 告警通知

**严重程度**: {alert.severity.value.upper()}

**规则名称**: {alert.rule_name}

**触发时间**: {alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}

**来源**: {alert.source}

**告警信息**:

{alert.message}

---

> 此消息由日志告警系统自动发送
"""

        if self.config.at_mobiles:
            at_list = ' '.join([f"@{mobile}" for mobile in self.config.at_mobiles])
            content += f"\n\n{at_list}"

        return self.send_markdown(title, content)


class WebhookSender:
    """Webhook发送器"""

    def __init__(self, config: WebhookConfig):
        self.config = config

    def send(self, data: Dict[str, Any]) -> bool:
        try:
            response = requests.request(
                method=self.config.method,
                url=self.config.url,
                json=data,
                headers=self.config.headers,
                timeout=self.config.timeout
            )

            if 200 <= response.status_code < 300:
                logger.info(f"Webhook调用成功: {self.config.url}")
                return True
            else:
                logger.error(f"Webhook调用失败: {response.status_code} - {response.text}")
                return False

        except Exception as e:
            logger.error(f"Webhook调用异常: {e}")
            return False

    def send_alert(self, alert: Alert) -> bool:
        data = alert.to_dict()
        return self.send(data)


class AlertManager:
    """告警管理器主类"""

    def __init__(
        self,
        email_config: Optional[EmailConfig] = None,
        dingtalk_config: Optional[DingTalkConfig] = None,
        webhook_config: Optional[WebhookConfig] = None,
        suppress_time: int = 300,
        aggregate_window: int = 60
    ):
        self.rule_engine = AlertRuleEngine()
        self.suppression = AlertSuppression(default_suppress_time=suppress_time)
        self.aggregator = AlertAggregator(window_size=aggregate_window)

        self.senders: Dict[AlertChannel, Any] = {}
        if email_config:
            self.senders[AlertChannel.EMAIL] = EmailSender(email_config)
        if dingtalk_config:
            self.senders[AlertChannel.DINGTALK] = DingTalkSender(dingtalk_config)
        if webhook_config:
            self.senders[AlertChannel.WEBHOOK] = WebhookSender(webhook_config)

        self._alert_history: List[Alert] = []
        self._history_lock = Lock()
        self._max_history = 10000

        self._alert_queue: queue.Queue = queue.Queue()
        self._worker_thread: Optional[Thread] = None
        self._running = False

    def start_async(self) -> None:
        if self._running:
            return

        self._running = True
        self._worker_thread = Thread(target=self._process_queue, daemon=True)
        self._worker_thread.start()
        logger.info("告警管理器异步处理已启动")

    def stop_async(self) -> None:
        self._running = False
        if self._worker_thread:
            self._worker_thread.join(timeout=5)
        logger.info("告警管理器已停止")

    def _process_queue(self) -> None:
        while self._running:
            try:
                alert, channels, recipients = self._alert_queue.get(timeout=1)
                self._send_alert(alert, channels, recipients)
                self._alert_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"处理告警队列异常: {e}")

    def add_rule(self, rule: AlertRule) -> None:
        self.rule_engine.add_rule(rule)

    def remove_rule(self, rule_id: str) -> bool:
        return self.rule_engine.remove_rule(rule_id)

    def get_rules(self) -> List[AlertRule]:
        return self.rule_engine.get_all_rules()

    def process_log(self, log: LogEntry, async_send: bool = False) -> List[Alert]:
        matched_rules = self.rule_engine.evaluate(log)
        alerts = []

        for rule in matched_rules:
            alert_key = self._generate_alert_key(rule.rule_id, log)

            if self.suppression.is_suppressed(alert_key):
                logger.debug(f"告警已抑制: {alert_key}")
                continue

            aggregated = self.aggregator.add_alert(rule.rule_id, log)

            if aggregated and aggregated['count'] >= rule.threshold:
                alert = self._create_alert(rule, aggregated)

                if async_send:
                    self._alert_queue.put((alert, rule.channels, rule.recipients))
                else:
                    self._send_alert(alert, rule.channels, rule.recipients)

                alerts.append(alert)
                self.suppression.suppress(alert_key, rule.time_window)

        return alerts

    def process_logs(
        self,
        logs: List[LogEntry],
        async_send: bool = False
    ) -> List[Alert]:
        all_alerts = []
        for log in logs:
            alerts = self.process_log(log, async_send)
            all_alerts.extend(alerts)
        return all_alerts

    def _generate_alert_key(self, rule_id: str, log: LogEntry) -> str:
        key_data = f"{rule_id}:{log.source}:{log.level.value}:{log.message[:100]}"
        return hashlib.md5(key_data.encode()).hexdigest()

    def _create_alert(self, rule: AlertRule, aggregated: Dict[str, Any]) -> Alert:
        logs = aggregated.get('logs', [])
        first_log = logs[0] if logs else None

        alert = Alert(
            alert_id=str(uuid.uuid4()),
            rule_id=rule.rule_id,
            rule_name=rule.name,
            severity=rule.severity,
            message=f"检测到 {aggregated['count']} 条匹配日志。规则: {rule.description or rule.name}",
            timestamp=datetime.now(),
            source=first_log.source if first_log else "unknown",
            details={
                'count': aggregated['count'],
                'first_occurrence': aggregated.get('first_occurrence'),
                'last_occurrence': aggregated.get('last_occurrence'),
                'threshold': rule.threshold,
                'time_window': rule.time_window
            },
            related_logs=logs[:10]
        )

        with self._history_lock:
            self._alert_history.append(alert)
            if len(self._alert_history) > self._max_history:
                self._alert_history = self._alert_history[-self._max_history:]

        return alert

    def _send_alert(
        self,
        alert: Alert,
        channels: List[AlertChannel],
        recipients: List[str]
    ) -> None:
        for channel in channels:
            sender = self.senders.get(channel)
            if not sender:
                logger.warning(f"未配置告警渠道: {channel.value}")
                continue

            try:
                if channel == AlertChannel.EMAIL:
                    sender.send_alert(alert, recipients)
                elif channel == AlertChannel.DINGTALK:
                    sender.send_alert(alert)
                elif channel == AlertChannel.WEBHOOK:
                    sender.send_alert(alert)
            except Exception as e:
                logger.error(f"发送告警失败 [{channel.value}]: {e}")

    def get_alert_history(
        self,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        severity: Optional[AlertSeverity] = None,
        acknowledged: Optional[bool] = None
    ) -> List[Alert]:
        with self._history_lock:
            result = list(self._alert_history)

        if start_time:
            result = [a for a in result if a.timestamp >= start_time]
        if end_time:
            result = [a for a in result if a.timestamp <= end_time]
        if severity:
            result = [a for a in result if a.severity == severity]
        if acknowledged is not None:
            result = [a for a in result if a.acknowledged == acknowledged]

        return result

    def acknowledge_alert(
        self,
        alert_id: str,
        acknowledged_by: str
    ) -> bool:
        with self._history_lock:
            for alert in self._alert_history:
                if alert.alert_id == alert_id:
                    alert.acknowledged = True
                    alert.acknowledged_by = acknowledged_by
                    alert.acknowledged_at = datetime.now()
                    return True
        return False

    def get_statistics(self) -> Dict[str, Any]:
        with self._history_lock:
            alerts = list(self._alert_history)

        severity_counts = defaultdict(int)
        acknowledged_count = 0

        for alert in alerts:
            severity_counts[alert.severity.value] += 1
            if alert.acknowledged:
                acknowledged_count += 1

        return {
            'total_alerts': len(alerts),
            'severity_counts': dict(severity_counts),
            'acknowledged_count': acknowledged_count,
            'unacknowledged_count': len(alerts) - acknowledged_count,
            'active_rules': len(self.rule_engine.get_all_rules())
        }

    def create_default_rules(self) -> List[AlertRule]:
        default_rules = [
            AlertRule(
                rule_id="error-spike",
                name="错误日志激增",
                description="检测到错误日志数量超过阈值",
                condition="level:ERROR",
                threshold=10,
                time_window=300,
                severity=AlertSeverity.HIGH,
                channels=[AlertChannel.EMAIL, AlertChannel.DINGTALK],
                enabled=True
            ),
            AlertRule(
                rule_id="critical-error",
                name="严重错误检测",
                description="检测到严重级别错误",
                condition="level:CRITICAL",
                threshold=1,
                time_window=60,
                severity=AlertSeverity.CRITICAL,
                channels=[AlertChannel.EMAIL, AlertChannel.DINGTALK],
                enabled=True
            ),
            AlertRule(
                rule_id="exception-pattern",
                name="异常堆栈检测",
                description="检测到包含异常堆栈的日志",
                condition="regex:(?i)(exception|error|failed|timeout)",
                threshold=5,
                time_window=300,
                severity=AlertSeverity.MEDIUM,
                channels=[AlertChannel.EMAIL],
                enabled=True
            ),
            AlertRule(
                rule_id="database-error",
                name="数据库错误检测",
                description="检测到数据库相关错误",
                condition="regex:(?i)(database|sql|connection.*refused|deadlock)",
                threshold=3,
                time_window=180,
                severity=AlertSeverity.HIGH,
                channels=[AlertChannel.EMAIL, AlertChannel.DINGTALK],
                enabled=True
            )
        ]

        for rule in default_rules:
            self.add_rule(rule)

        return default_rules
