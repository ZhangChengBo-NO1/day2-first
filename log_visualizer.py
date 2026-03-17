# -*- coding: utf-8 -*-
"""
可视化报表生成模块
使用Plotly生成交互式图表，支持HTML/PDF报表导出
"""

import base64
import io
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from log_models import (
    Alert,
    LogEntry,
    LogStatistics,
    ReportConfig,
    LogLevel
)

logger = logging.getLogger(__name__)


class ChartTheme:
    """图表主题配置"""

    COLORS = {
        'DEBUG': '#6c757d',
        'INFO': '#28a745',
        'WARNING': '#ffc107',
        'ERROR': '#fd7e14',
        'CRITICAL': '#dc3545'
    }

    SEVERITY_COLORS = {
        'low': '#28a745',
        'medium': '#ffc107',
        'high': '#fd7e14',
        'critical': '#dc3545'
    }

    THEMES = {
        'light': {
            'bg_color': '#ffffff',
            'text_color': '#333333',
            'grid_color': '#e0e0e0',
            'paper_bgcolor': '#ffffff'
        },
        'dark': {
            'bg_color': '#1a1a2e',
            'text_color': '#eaeaea',
            'grid_color': '#404040',
            'paper_bgcolor': '#16213e'
        }
    }


class LogVisualizer:
    """日志可视化器"""

    def __init__(self, config: Optional[ReportConfig] = None):
        self.config = config or ReportConfig()
        self.theme = ChartTheme.THEMES.get(self.config.theme, ChartTheme.THEMES['light'])

    def create_level_distribution_pie(
        self,
        statistics: LogStatistics,
        title: str = "日志级别分布"
    ) -> go.Figure:
        if not statistics.level_counts:
            return self._create_empty_chart(title)

        labels = list(statistics.level_counts.keys())
        values = list(statistics.level_counts.values())
        colors = [ChartTheme.COLORS.get(label, '#999999') for label in labels]

        fig = go.Figure(data=[go.Pie(
            labels=labels,
            values=values,
            marker_colors=colors,
            hole=0.4,
            textinfo='label+percent',
            textposition='outside',
            hovertemplate='<b>%{label}</b><br>数量: %{value}<br>占比: %{percent}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            showlegend=True,
            legend=dict(orientation='h', yanchor='bottom', y=-0.2),
            paper_bgcolor=self.theme['paper_bgcolor'],
            font=dict(color=self.theme['text_color'])
        )

        return fig

    def create_level_distribution_bar(
        self,
        statistics: LogStatistics,
        title: str = "日志级别统计"
    ) -> go.Figure:
        if not statistics.level_counts:
            return self._create_empty_chart(title)

        levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        counts = [statistics.level_counts.get(level, 0) for level in levels]
        colors = [ChartTheme.COLORS[level] for level in levels]

        fig = go.Figure(data=[go.Bar(
            x=levels,
            y=counts,
            marker_color=colors,
            text=counts,
            textposition='outside',
            hovertemplate='<b>%{x}</b><br>数量: %{y}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="日志级别",
            yaxis_title="数量",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color'])
        )

        return fig

    def create_timeline_chart(
        self,
        statistics: LogStatistics,
        title: str = "日志时间分布"
    ) -> go.Figure:
        if not statistics.hourly_distribution:
            return self._create_empty_chart(title)

        hours = sorted(statistics.hourly_distribution.keys())
        counts = [statistics.hourly_distribution[h] for h in hours]
        hour_labels = [f"{h:02d}:00" for h in hours]

        fig = go.Figure(data=[go.Scatter(
            x=hour_labels,
            y=counts,
            mode='lines+markers',
            line=dict(color='#4a90d9', width=2),
            marker=dict(size=8, color='#4a90d9'),
            fill='tozeroy',
            fillcolor='rgba(74, 144, 217, 0.2)',
            hovertemplate='<b>%{x}</b><br>数量: %{y}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="时间",
            yaxis_title="日志数量",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color'])
        )

        return fig

    def create_daily_trend(
        self,
        statistics: LogStatistics,
        title: str = "每日日志趋势"
    ) -> go.Figure:
        if not statistics.daily_distribution:
            return self._create_empty_chart(title)

        dates = sorted(statistics.daily_distribution.keys())
        counts = [statistics.daily_distribution[d] for d in dates]

        fig = go.Figure(data=[go.Bar(
            x=dates,
            y=counts,
            marker_color='#4a90d9',
            text=counts,
            textposition='outside',
            hovertemplate='<b>%{x}</b><br>数量: %{y}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="日期",
            yaxis_title="日志数量",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color'])
        )

        return fig

    def create_source_distribution(
        self,
        statistics: LogStatistics,
        top_n: int = 10,
        title: str = "日志来源分布 (Top 10)"
    ) -> go.Figure:
        if not statistics.top_sources:
            return self._create_empty_chart(title)

        sources = [item['source'][:30] for item in statistics.top_sources[:top_n]]
        counts = [item['count'] for item in statistics.top_sources[:top_n]]

        fig = go.Figure(data=[go.Bar(
            x=counts,
            y=sources,
            orientation='h',
            marker_color='#4a90d9',
            text=counts,
            textposition='outside',
            hovertemplate='<b>%{y}</b><br>数量: %{x}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="日志数量",
            yaxis_title="来源",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color']),
            height=max(400, top_n * 30 + 100)
        )

        return fig

    def create_error_analysis(
        self,
        statistics: LogStatistics,
        top_n: int = 10,
        title: str = "高频错误分析 (Top 10)"
    ) -> go.Figure:
        if not statistics.top_errors:
            return self._create_empty_chart(title)

        messages = [item['message'][:50] + '...' if len(item['message']) > 50 else item['message']
                    for item in statistics.top_errors[:top_n]]
        counts = [item['count'] for item in statistics.top_errors[:top_n]]

        fig = go.Figure(data=[go.Bar(
            x=counts,
            y=messages,
            orientation='h',
            marker_color='#dc3545',
            text=counts,
            textposition='outside',
            hovertemplate='<b>%{y}</b><br>次数: %{x}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="出现次数",
            yaxis_title="错误信息",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color']),
            height=max(400, top_n * 30 + 100)
        )

        return fig

    def create_alert_summary(
        self,
        alerts: List[Alert],
        title: str = "告警统计概览"
    ) -> go.Figure:
        if not alerts:
            return self._create_empty_chart(title)

        severity_counts = {}
        for alert in alerts:
            severity = alert.severity.value
            severity_counts[severity] = severity_counts.get(severity, 0) + 1

        labels = list(severity_counts.keys())
        values = list(severity_counts.values())
        colors = [ChartTheme.SEVERITY_COLORS.get(label, '#999999') for label in labels]

        fig = go.Figure(data=[go.Pie(
            labels=labels,
            values=values,
            marker_colors=colors,
            hole=0.4,
            textinfo='label+percent',
            textposition='outside',
            hovertemplate='<b>%{label}</b><br>数量: %{value}<br>占比: %{percent}<extra></extra>'
        )])

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            showlegend=True,
            legend=dict(orientation='h', yanchor='bottom', y=-0.2),
            paper_bgcolor=self.theme['paper_bgcolor'],
            font=dict(color=self.theme['text_color'])
        )

        return fig

    def create_multi_level_timeline(
        self,
        logs: List[LogEntry],
        title: str = "多级别日志时间线"
    ) -> go.Figure:
        if not logs:
            return self._create_empty_chart(title)

        df_data = []
        for log in logs:
            if log.timestamp:
                df_data.append({
                    'timestamp': log.timestamp,
                    'level': log.level.value
                })

        if not df_data:
            return self._create_empty_chart(title)

        df = pd.DataFrame(df_data)
        df['hour'] = df['timestamp'].dt.floor('H')

        level_counts = df.groupby(['hour', 'level']).size().reset_index(name='count')

        fig = go.Figure()

        for level in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']:
            level_data = level_counts[level_counts['level'] == level]
            if not level_data.empty:
                fig.add_trace(go.Scatter(
                    x=level_data['hour'],
                    y=level_data['count'],
                    mode='lines+markers',
                    name=level,
                    line=dict(color=ChartTheme.COLORS[level], width=2),
                    marker=dict(size=6),
                    hovertemplate=f'<b>{level}</b><br>%{{x}}<br>数量: %{{y}}<extra></extra>'
                ))

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="时间",
            yaxis_title="日志数量",
            legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1),
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color']),
            xaxis=dict(gridcolor=self.theme['grid_color']),
            yaxis=dict(gridcolor=self.theme['grid_color'])
        )

        return fig

    def create_heatmap(
        self,
        logs: List[LogEntry],
        title: str = "日志热力图 (小时 x 星期)"
    ) -> go.Figure:
        if not logs:
            return self._create_empty_chart(title)

        heatmap_data = [[0] * 24 for _ in range(7)]

        for log in logs:
            if log.timestamp:
                day_of_week = log.timestamp.weekday()
                hour = log.timestamp.hour
                heatmap_data[day_of_week][hour] += 1

        days = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
        hours = [f'{h:02d}:00' for h in range(24)]

        fig = go.Figure(data=go.Heatmap(
            z=heatmap_data,
            x=hours,
            y=days,
            colorscale='Blues',
            hovertemplate='星期: %{y}<br>时间: %{x}<br>数量: %{z}<extra></extra>'
        ))

        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            xaxis_title="时间",
            yaxis_title="星期",
            paper_bgcolor=self.theme['paper_bgcolor'],
            plot_bgcolor=self.theme['bg_color'],
            font=dict(color=self.theme['text_color'])
        )

        return fig

    def _create_empty_chart(self, title: str) -> go.Figure:
        fig = go.Figure()
        fig.add_annotation(
            text="暂无数据",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=16, color='#999999')
        )
        fig.update_layout(
            title=dict(text=title, x=0.5, font=dict(size=16)),
            paper_bgcolor=self.theme['paper_bgcolor'],
            font=dict(color=self.theme['text_color'])
        )
        return fig


class ReportGenerator:
    """报表生成器"""

    def __init__(self, config: Optional[ReportConfig] = None):
        self.config = config or ReportConfig()
        self.visualizer = LogVisualizer(self.config)

    def generate_html_report(
        self,
        statistics: LogStatistics,
        logs: List[LogEntry] = None,
        alerts: List[Alert] = None,
        output_path: Optional[str] = None
    ) -> str:
        charts_html = self._generate_charts_html(statistics, logs, alerts)
        statistics_html = self._generate_statistics_html(statistics)
        alerts_html = self._generate_alerts_html(alerts) if alerts else ""
        raw_logs_html = self._generate_raw_logs_html(logs) if logs and self.config.include_raw_logs else ""

        html_content = self._build_html_document(
            charts_html,
            statistics_html,
            alerts_html,
            raw_logs_html
        )

        if output_path:
            Path(output_path).write_text(html_content, encoding='utf-8')
            logger.info(f"报表已保存: {output_path}")

        return html_content

    def _generate_charts_html(
        self,
        statistics: LogStatistics,
        logs: List[LogEntry] = None,
        alerts: List[Alert] = None
    ) -> str:
        charts = []

        if 'pie' in self.config.chart_types:
            fig = self.visualizer.create_level_distribution_pie(statistics)
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        if 'bar' in self.config.chart_types:
            fig = self.visualizer.create_level_distribution_bar(statistics)
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        fig = self.visualizer.create_timeline_chart(statistics)
        charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        fig = self.visualizer.create_daily_trend(statistics)
        charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        fig = self.visualizer.create_source_distribution(statistics)
        charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        if statistics.top_errors:
            fig = self.visualizer.create_error_analysis(statistics)
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        if logs and len(logs) > 0:
            fig = self.visualizer.create_multi_level_timeline(logs[:10000])
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

            fig = self.visualizer.create_heatmap(logs)
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        if alerts:
            fig = self.visualizer.create_alert_summary(alerts)
            charts.append(fig.to_html(include_plotlyjs=False, full_html=False))

        return '\n'.join(charts)

    def _generate_statistics_html(self, statistics: LogStatistics) -> str:
        start_time, end_time = statistics.time_range
        time_range_str = ""
        if start_time and end_time:
            time_range_str = f"{start_time.strftime('%Y-%m-%d %H:%M:%S')} 至 {end_time.strftime('%Y-%m-%d %H:%M:%S')}"

        html = f"""
        <div class="statistics-section">
            <h2>统计概览</h2>
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">{statistics.total_count:,}</div>
                    <div class="stat-label">总日志数</div>
                </div>
                <div class="stat-card error">
                    <div class="stat-value">{statistics.error_count:,}</div>
                    <div class="stat-label">错误日志</div>
                </div>
                <div class="stat-card warning">
                    <div class="stat-value">{statistics.warning_count:,}</div>
                    <div class="stat-label">警告日志</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{len(statistics.source_counts)}</div>
                    <div class="stat-label">日志来源</div>
                </div>
            </div>
            <div class="time-range">
                <strong>时间范围:</strong> {time_range_str}
            </div>
        </div>
        """
        return html

    def _generate_alerts_html(self, alerts: List[Alert]) -> str:
        if not alerts:
            return '<div class="alerts-section"><h2>告警记录</h2><p>暂无告警</p></div>'

        alert_rows = []
        for alert in alerts[:100]:
            severity_class = f"severity-{alert.severity.value}"
            acknowledged = "已确认" if alert.acknowledged else "待处理"
            alert_rows.append(f"""
            <tr class="{severity_class}">
                <td>{alert.timestamp.strftime('%Y-%m-%d %H:%M:%S')}</td>
                <td><span class="badge {severity_class}">{alert.severity.value.upper()}</span></td>
                <td>{alert.rule_name}</td>
                <td>{alert.message[:100]}...</td>
                <td>{alert.source}</td>
                <td>{acknowledged}</td>
            </tr>
            """)

        html = f"""
        <div class="alerts-section">
            <h2>告警记录 (最近 {min(len(alerts), 100)} 条)</h2>
            <table class="alerts-table">
                <thead>
                    <tr>
                        <th>时间</th>
                        <th>严重程度</th>
                        <th>规则名称</th>
                        <th>消息</th>
                        <th>来源</th>
                        <th>状态</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(alert_rows)}
                </tbody>
            </table>
        </div>
        """
        return html

    def _generate_raw_logs_html(self, logs: List[LogEntry]) -> str:
        if not logs:
            return ""

        display_logs = logs[:self.config.max_raw_logs]
        log_rows = []

        for log in display_logs:
            level_class = f"level-{log.level.value.lower()}"
            log_rows.append(f"""
            <tr class="{level_class}">
                <td>{log.timestamp.strftime('%Y-%m-%d %H:%M:%S') if log.timestamp else '-'}</td>
                <td><span class="badge {level_class}">{log.level.value}</span></td>
                <td>{log.source}</td>
                <td class="message-cell">{log.message[:200]}{'...' if len(log.message) > 200 else ''}</td>
            </tr>
            """)

        html = f"""
        <div class="raw-logs-section">
            <h2>原始日志 (最近 {len(display_logs)} 条)</h2>
            <table class="logs-table">
                <thead>
                    <tr>
                        <th>时间</th>
                        <th>级别</th>
                        <th>来源</th>
                        <th>消息</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(log_rows)}
                </tbody>
            </table>
        </div>
        """
        return html

    def _build_html_document(
        self,
        charts_html: str,
        statistics_html: str,
        alerts_html: str,
        raw_logs_html: str
    ) -> str:
        return f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{self.config.title}</title>
    <script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background-color: #f5f7fa;
            color: #333;
            line-height: 1.6;
        }}
        .container {{
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            text-align: center;
            border-radius: 10px;
            margin-bottom: 30px;
        }}
        .header h1 {{
            font-size: 2em;
            margin-bottom: 10px;
        }}
        .header .subtitle {{
            opacity: 0.9;
        }}
        .section {{
            background: white;
            border-radius: 10px;
            padding: 25px;
            margin-bottom: 25px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
        }}
        .section h2 {{
            color: #333;
            margin-bottom: 20px;
            padding-bottom: 10px;
            border-bottom: 2px solid #667eea;
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 20px;
        }}
        .stat-card {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 25px;
            border-radius: 10px;
            text-align: center;
        }}
        .stat-card.error {{
            background: linear-gradient(135deg, #f5576c 0%, #f093fb 100%);
        }}
        .stat-card.warning {{
            background: linear-gradient(135deg, #f6d365 0%, #fda085 100%);
        }}
        .stat-value {{
            font-size: 2.5em;
            font-weight: bold;
        }}
        .stat-label {{
            font-size: 0.9em;
            opacity: 0.9;
            margin-top: 5px;
        }}
        .time-range {{
            text-align: center;
            color: #666;
            margin-top: 15px;
        }}
        .chart-container {{
            margin-bottom: 30px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
        }}
        th, td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #eee;
        }}
        th {{
            background-color: #f8f9fa;
            font-weight: 600;
        }}
        tr:hover {{
            background-color: #f8f9fa;
        }}
        .badge {{
            display: inline-block;
            padding: 4px 10px;
            border-radius: 4px;
            font-size: 0.85em;
            font-weight: 500;
        }}
        .level-debug {{ background-color: #e9ecef; color: #495057; }}
        .level-info {{ background-color: #d4edda; color: #155724; }}
        .level-warning {{ background-color: #fff3cd; color: #856404; }}
        .level-error {{ background-color: #f8d7da; color: #721c24; }}
        .level-critical {{ background-color: #dc3545; color: white; }}
        .severity-low {{ background-color: #d4edda; color: #155724; }}
        .severity-medium {{ background-color: #fff3cd; color: #856404; }}
        .severity-high {{ background-color: #f8d7da; color: #721c24; }}
        .severity-critical {{ background-color: #dc3545; color: white; }}
        .message-cell {{
            max-width: 400px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }}
        .footer {{
            text-align: center;
            padding: 20px;
            color: #666;
            font-size: 0.9em;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>{self.config.title}</h1>
            <div class="subtitle">生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
        </div>

        <div class="section">
            {statistics_html}
        </div>

        <div class="section">
            <h2>可视化图表</h2>
            <div class="chart-container">
                {charts_html}
            </div>
        </div>

        {alerts_html}

        {raw_logs_html}

        <div class="footer">
            <p>企业级多维度日志分析与告警系统 | 自动生成报表</p>
        </div>
    </div>
</body>
</html>
        """

    def export_charts_to_images(
        self,
        statistics: LogStatistics,
        output_dir: str,
        format: str = 'png'
    ) -> List[str]:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        exported_files = []

        charts = [
            ('level_pie', self.visualizer.create_level_distribution_pie(statistics)),
            ('level_bar', self.visualizer.create_level_distribution_bar(statistics)),
            ('timeline', self.visualizer.create_timeline_chart(statistics)),
            ('daily_trend', self.visualizer.create_daily_trend(statistics)),
            ('source_dist', self.visualizer.create_source_distribution(statistics)),
        ]

        if statistics.top_errors:
            charts.append(('error_analysis', self.visualizer.create_error_analysis(statistics)))

        for name, fig in charts:
            file_path = output_path / f"{name}.{format}"
            fig.write_image(str(file_path))
            exported_files.append(str(file_path))

        return exported_files

    def export_to_json(
        self,
        statistics: LogStatistics,
        logs: List[LogEntry] = None,
        alerts: List[Alert] = None,
        output_path: Optional[str] = None
    ) -> str:
        data = {
            'generated_at': datetime.now().isoformat(),
            'statistics': statistics.to_dict(),
            'logs': [log.to_dict() for log in (logs or [])],
            'alerts': [alert.to_dict() for alert in (alerts or [])]
        }

        json_content = json.dumps(data, ensure_ascii=False, indent=2, default=str)

        if output_path:
            Path(output_path).write_text(json_content, encoding='utf-8')
            logger.info(f"JSON报表已保存: {output_path}")

        return json_content
