import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Callable
import json
import urllib.request
import urllib.error
from log_models import LogEntry, LogLevel, AlertRule, LogStats


class AlertChannel:
    def send_alert(self, subject: str, message: str, **kwargs) -> bool:
        raise NotImplementedError

    def test_connection(self) -> bool:
        return True


class EmailAlertChannel(AlertChannel):
    def __init__(self, smtp_server: str, smtp_port: int, username: str,
                 password: str, use_tls: bool = True):
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.username = username
        self.password = password
        self.use_tls = use_tls

    def send_alert(self, subject: str, message: str, recipients: List[str],
                   html_format: bool = False) -> bool:
        try:
            msg = MIMEMultipart()
            msg['From'] = self.username
            msg['To'] = ', '.join(recipients)
            msg['Subject'] = subject

            if html_format:
                msg.attach(MIMEText(message, 'html'))
            else:
                msg.attach(MIMEText(message, 'plain'))

            context = ssl.create_default_context()

            if self.use_tls:
                with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                    server.starttls(context=context)
                    server.login(self.username, self.password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port, context=context) as server:
                    server.login(self.username, self.password)
                    server.send_message(msg)

            return True
        except Exception:
            return False

    def test_connection(self) -> bool:
        try:
            context = ssl.create_default_context()
            if self.use_tls:
                with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                    server.starttls(context=context)
                    server.login(self.username, self.password)
            else:
                with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port, context=context) as server:
                    server.login(self.username, self.password)
            return True
        except Exception:
            return False


class DingTalkAlertChannel(AlertChannel):
    def __init__(self, webhook_url: str, secret: str = None):
        self.webhook_url = webhook_url
        self.secret = secret

    def _sign(self, timestamp: int) -> str:
        if not self.secret:
            return ""
        import hmac
        import hashlib
        import base64
        secret_enc = self.secret.encode('utf-8')
        string_to_sign = f"{timestamp}\n{self.secret}"
        string_to_sign_enc = string_to_sign.encode('utf-8')
        hmac_code = hmac.new(secret_enc, string_to_sign_enc, digestmod=hashlib.sha256).digest()
        return base64.b64encode(hmac_code).decode('utf-8')

    def send_alert(self, subject: str, message: str, is_at_all: bool = False,
                   at_mobiles: List[str] = None) -> bool:
        try:
            timestamp = int(datetime.now().timestamp() * 1000)
            sign = self._sign(timestamp)

            url = self.webhook_url
            if sign:
                url += f"&timestamp={timestamp}&sign={sign}"

            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "title": subject,
                    "text": f"## {subject}\n\n{message}"
                },
                "at": {
                    "atMobiles": at_mobiles or [],
                    "isAtAll": is_at_all
                }
            }

            data = json.dumps(payload).encode('utf-8')
            req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=10) as response:
                result = json.loads(response.read().decode('utf-8'))
                return result.get('errcode') == 0
        except (urllib.error.URLError, json.JSONDecodeError):
            return False


class AlertConditionEvaluator:
    @staticmethod
    def evaluate(entries: List[LogEntry], condition: str, threshold: int,
                 window_minutes: int) -> tuple[bool, int, List[LogEntry]]:
        if not entries:
            return False, 0, []

        cutoff_time = datetime.now() - timedelta(minutes=window_minutes)
        filtered_entries = [e for e in entries if e.timestamp >= cutoff_time]

        count = 0
        matched_entries = []

        condition_parts = condition.lower().split()

        if 'level' in condition.lower():
            target_levels = []
            for level in LogLevel:
                if level.value.lower() in condition.lower():
                    target_levels.append(level)
            if target_levels:
                for entry in filtered_entries:
                    if entry.level in target_levels:
                        count += 1
                        matched_entries.append(entry)

        elif 'keyword' in condition.lower() or 'contains' in condition.lower():
            keyword = AlertConditionEvaluator._extract_keyword(condition)
            if keyword:
                for entry in filtered_entries:
                    if keyword.lower() in entry.message.lower():
                        count += 1
                        matched_entries.append(entry)

        elif 'error' in condition.lower() and 'rate' in condition.lower():
            total = len(filtered_entries)
            error_count = sum(1 for e in filtered_entries if e.level in [LogLevel.ERROR, LogLevel.CRITICAL])
            rate = (error_count / total) if total > 0 else 0
            count = error_count
            if rate >= threshold:
                matched_entries = filtered_entries
            return rate >= threshold, count, matched_entries

        else:
            count = len(filtered_entries)
            matched_entries = filtered_entries

        return count >= threshold, count, matched_entries

    @staticmethod
    def _extract_keyword(condition: str) -> str:
        import re
        match = re.search(r'["\'](.*?)["\']', condition)
        if match:
            return match.group(1)
        return ""


class AlertManager:
    def __init__(self, cooldown_minutes: int = 30):
        self.channels: Dict[str, AlertChannel] = {}
        self.rules: List[AlertRule] = []
        self.cooldown_minutes = cooldown_minutes
        self.last_alert_times: Dict[str, datetime] = {}

    def add_channel(self, name: str, channel: AlertChannel) -> None:
        self.channels[name] = channel

    def add_rule(self, rule: AlertRule) -> None:
        self.rules.append(rule)

    def remove_rule(self, rule_name: str) -> bool:
        for i, rule in enumerate(self.rules):
            if rule.name == rule_name:
                del self.rules[i]
                return True
        return False

    def _is_in_cooldown(self, rule_name: str) -> bool:
        if rule_name not in self.last_alert_times:
            return False
        last_time = self.last_alert_times[rule_name]
        return (datetime.now() - last_time) < timedelta(minutes=self.cooldown_minutes)

    def _build_alert_message(self, rule: AlertRule, count: int,
                             matched_entries: List[LogEntry]) -> tuple[str, str]:
        subject = f"[ALERT] {rule.name} - Triggered"

        summary = (
            f"**Alert Rule:** {rule.name}\n"
            f"**Description:** {rule.description or 'No description'}\n"
            f"**Condition:** {rule.condition}\n"
            f"**Threshold:** {rule.threshold}\n"
            f"**Actual Count:** {count}\n"
            f"**Time Window:** {rule.window_minutes} minutes\n\n"
        )

        sample_entries = ""
        if matched_entries:
            sample_entries = "**Recent Matched Logs:**\n"
            for entry in matched_entries[:5]:
                sample_entries += f"- {entry.timestamp} [{entry.level.value}] {entry.message[:100]}\n"
            if len(matched_entries) > 5:
                sample_entries += f"... and {len(matched_entries) - 5} more\n"

        text_message = summary + sample_entries

        html_message = f"""
        <html>
        <body>
        <h2 style="color: #d9534f;">Alert Triggered: {rule.name}</h2>
        <table border="1" cellpadding="5" cellspacing="0">
        <tr><td><strong>Description</strong></td><td>{rule.description or 'No description'}</td></tr>
        <tr><td><strong>Condition</strong></td><td>{rule.condition}</td></tr>
        <tr><td><strong>Threshold</strong></td><td>{rule.threshold}</td></tr>
        <tr><td><strong>Actual Count</strong></td><td>{count}</td></tr>
        <tr><td><strong>Time Window</strong></td><td>{rule.window_minutes} minutes</td></tr>
        </table>
        <h3>Recent Matched Logs:</h3>
        <pre>{sample_entries}</pre>
        </body>
        </html>
        """

        return subject, text_message

    def evaluate_rules(self, entries: List[LogEntry],
                       stats: Optional[LogStats] = None) -> Dict[str, Any]:
        results = {
            "triggered_alerts": [],
            "errors": []
        }

        for rule in self.rules:
            if not rule.enabled:
                continue

            if self._is_in_cooldown(rule.name):
                continue

            try:
                triggered, count, matched_entries = AlertConditionEvaluator.evaluate(
                    entries, rule.condition, rule.threshold, rule.window_minutes
                )

                if triggered:
                    subject, message = self._build_alert_message(rule, count, matched_entries)

                    send_results = []
                    for channel_name in rule.alert_channels:
                        if channel_name in self.channels:
                            channel = self.channels[channel_name]
                            success = False

                            if isinstance(channel, EmailAlertChannel):
                                success = channel.send_alert(
                                    subject, message,
                                    recipients=[],
                                    html_format=True
                                )
                            elif isinstance(channel, DingTalkAlertChannel):
                                success = channel.send_alert(subject, message)
                            else:
                                success = channel.send_alert(subject, message)

                            send_results.append({
                                "channel": channel_name,
                                "success": success
                            })

                    self.last_alert_times[rule.name] = datetime.now()
                    rule.last_triggered = datetime.now()

                    results["triggered_alerts"].append({
                        "rule_name": rule.name,
                        "count": count,
                        "send_results": send_results
                    })

            except Exception as e:
                results["errors"].append({
                    "rule_name": rule.name,
                    "error": str(e)
                })

        return results

    def send_custom_alert(self, subject: str, message: str,
                          channels: List[str] = None) -> Dict[str, bool]:
        results = {}
        channels = channels or list(self.channels.keys())

        for channel_name in channels:
            if channel_name in self.channels:
                channel = self.channels[channel_name]
                try:
                    if isinstance(channel, EmailAlertChannel):
                        success = channel.send_alert(subject, message, recipients=[])
                    elif isinstance(channel, DingTalkAlertChannel):
                        success = channel.send_alert(subject, message)
                    else:
                        success = channel.send_alert(subject, message)
                    results[channel_name] = success
                except Exception:
                    results[channel_name] = False
            else:
                results[channel_name] = False

        return results

    def test_channels(self) -> Dict[str, bool]:
        results = {}
        for name, channel in self.channels.items():
            results[name] = channel.test_connection()
        return results

    def load_rules_from_json(self, file_path: str) -> bool:
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for rule_data in data.get('rules', []):
                rule = AlertRule(**rule_data)
                self.add_rule(rule)
            return True
        except Exception:
            return False

    def save_rules_to_json(self, file_path: str) -> bool:
        try:
            data = {'rules': [rule.to_dict() for rule in self.rules]}
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            return True
        except Exception:
            return False
