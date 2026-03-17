"""
日志可视化报表生成模块
支持多种图表类型、实时数据展示、HTML 报表导出
使用 plotly 库生成交互式图表
"""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any, Union, Tuple
import logging
from collections import defaultdict
import base64
from io import BytesIO

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from plotly.offline import plot

from log_models import LogEntry, LogLevel, LogStatistics
from config import Config


logger = logging.getLogger(__name__)


class VisualizationError(Exception):
    """可视化异常"""
    pass


class LogVisualizer:
    """日志可视化器主类"""
    
    COLOR_MAP = {
        LogLevel.DEBUG: '#6c757d',
        LogLevel.INFO: '#28a745',
        LogLevel.WARNING: '#ffc107',
        LogLevel.ERROR: '#dc3545',
        LogLevel.CRITICAL: '#721c24'
    }
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # 确保输出目录存在
        self.output_dir = Path(self.config.VIS_CONFIG.OUTPUT_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # 图表默认样式
        self.default_layout = {
            'template': self.config.VIS_CONFIG.THEME,
            'height': self.config.VIS_CONFIG.CHART_HEIGHT,
            'width': self.config.VIS_CONFIG.CHART_WIDTH,
            'font': {'family': 'Arial, sans-serif', 'size': 12},
            'paper_bgcolor': 'white',
            'plot_bgcolor': '#f8f9fa'
        }
    
    def create_level_distribution_chart(self, entries: List[LogEntry],
                                        chart_type: str = 'pie') -> go.Figure:
        """创建日志级别分布图表"""
        if not entries:
            return go.Figure()
        
        # 统计各级别数量
        level_counts = defaultdict(int)
        for entry in entries:
            level_counts[entry.level.value] += 1
        
        levels = list(level_counts.keys())
        counts = list(level_counts.values())
        colors = [self.COLOR_MAP.get(LogLevel(l), '#808080') for l in levels]
        
        if chart_type == 'pie':
            fig = go.Figure(data=[go.Pie(
                labels=levels,
                values=counts,
                marker=dict(colors=colors),
                textinfo='label+percent',
                textposition='outside'
            )])
            fig.update_layout(
                title='日志级别分布',
                **self.default_layout
            )
        else:
            fig = go.Figure(data=[go.Bar(
                x=levels,
                y=counts,
                marker_color=colors
            )])
            fig.update_layout(
                title='日志级别统计',
                xaxis_title='日志级别',
                yaxis_title='数量',
                **self.default_layout
            )
        
        return fig
    
    def create_timeline_chart(self, entries: List[LogEntry],
                              freq: str = 'h') -> go.Figure:
        """创建日志时间线趋势图"""
        if not entries:
            return go.Figure()
        
        df = self._entries_to_dataframe(entries)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df.set_index('timestamp', inplace=True)
        
        # 按时间频率和级别分组统计
        resampled = df.groupby('level').resample(freq).size().unstack(level=0, fill_value=0)
        
        fig = go.Figure()
        
        for level in resampled.columns:
            color = self.COLOR_MAP.get(LogLevel(level), '#808080')
            fig.add_trace(go.Scatter(
                x=resampled.index,
                y=resampled[level],
                mode='lines+markers',
                name=level,
                line=dict(color=color, width=2),
                marker=dict(size=6)
            ))
        
        fig.update_layout(
            title=f'日志趋势 ({freq}频率)',
            xaxis_title='时间',
            yaxis_title='日志数量',
            hovermode='x unified',
            **self.default_layout
        )
        
        return fig
    
    def create_source_distribution_chart(self, entries: List[LogEntry]) -> go.Figure:
        """创建日志来源分布图表"""
        if not entries:
            return go.Figure()
        
        source_counts = defaultdict(int)
        for entry in entries:
            source_counts[entry.source] += 1
        
        # 取前 15 个来源
        top_sources = sorted(source_counts.items(), key=lambda x: x[1], reverse=True)[:15]
        sources = [s[0] for s in top_sources]
        counts = [s[1] for s in top_sources]
        
        fig = go.Figure(data=[go.Bar(
            x=counts,
            y=sources,
            orientation='h',
            marker_color='#3498db'
        )])
        
        fig.update_layout(
            title='日志来源分布 (Top 15)',
            xaxis_title='日志数量',
            yaxis_title='来源',
            yaxis=dict(autorange='reversed'),
            **self.default_layout
        )
        
        return fig
    
    def create_error_analysis_chart(self, entries: List[LogEntry]) -> go.Figure:
        """创建错误分析图表"""
        error_entries = [e for e in entries if e.level in (LogLevel.ERROR, LogLevel.CRITICAL)]
        
        if not error_entries:
            return go.Figure()
        
        # 按小时统计错误
        df = self._entries_to_dataframe(error_entries)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df['hour'] = df['timestamp'].dt.hour
        
        hourly_errors = df.groupby('hour').size()
        
        # 错误消息词云（使用条形图代替）
        error_messages = defaultdict(int)
        for entry in error_entries:
            # 简化错误消息（取前 50 个字符）
            msg = entry.message[:50] + '...' if len(entry.message) > 50 else entry.message
            error_messages[msg] += 1
        
        top_errors = sorted(error_messages.items(), key=lambda x: x[1], reverse=True)[:10]
        
        # 创建子图
        fig = make_subplots(
            rows=2, cols=1,
            subplot_titles=('每小时错误分布', 'Top 10 错误消息'),
            vertical_spacing=0.15
        )
        
        # 每小时错误分布
        fig.add_trace(
            go.Bar(x=hourly_errors.index, y=hourly_errors.values,
                   marker_color='#e74c3c', name='错误数'),
            row=1, col=1
        )
        
        # Top 错误消息
        fig.add_trace(
            go.Bar(x=[e[1] for e in top_errors],
                   y=[e[0] for e in top_errors],
                   orientation='h',
                   marker_color='#c0392b', name='出现次数'),
            row=2, col=1
        )
        
        fig.update_layout(
            title='错误分析报告',
            showlegend=False,
            height=800,
            **{k: v for k, v in self.default_layout.items() if k != 'height'}
        )
        
        return fig
    
    def create_heatmap(self, entries: List[LogEntry]) -> go.Figure:
        """创建日志热力图"""
        if not entries:
            return go.Figure()
        
        df = self._entries_to_dataframe(entries)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df['hour'] = df['timestamp'].dt.hour
        df['day'] = df['timestamp'].dt.date
        
        # 创建透视表
        pivot = df.pivot_table(
            index='hour',
            columns='day',
            values='id',
            aggfunc='count',
            fill_value=0
        )
        
        fig = go.Figure(data=go.Heatmap(
            z=pivot.values,
            x=[str(d) for d in pivot.columns],
            y=[f'{h:02d}:00' for h in pivot.index],
            colorscale='YlOrRd',
            colorbar=dict(title='日志数量')
        ))
        
        fig.update_layout(
            title='日志热力图 (小时 x 日期)',
            xaxis_title='日期',
            yaxis_title='小时',
            **self.default_layout
        )
        
        return fig
    
    def create_dashboard(self, entries: List[LogEntry],
                         title: str = '日志分析仪表板') -> go.Figure:
        """创建综合仪表板"""
        if not entries:
            return go.Figure()
        
        # 创建子图布局
        fig = make_subplots(
            rows=3, cols=2,
            subplot_titles=(
                '日志级别分布',
                '日志趋势',
                '日志来源 Top 10',
                '错误分析',
                '日志热力图',
                '实时统计'
            ),
            specs=[
                [{"type": "pie"}, {"type": "scatter"}],
                [{"type": "bar"}, {"type": "bar"}],
                [{"type": "heatmap"}, {"type": "indicator"}]
            ],
            vertical_spacing=0.1,
            horizontal_spacing=0.1
        )
        
        # 1. 日志级别分布 (饼图)
        level_counts = defaultdict(int)
        for entry in entries:
            level_counts[entry.level.value] += 1
        
        fig.add_trace(
            go.Pie(
                labels=list(level_counts.keys()),
                values=list(level_counts.values()),
                marker=dict(colors=[self.COLOR_MAP.get(LogLevel(l), '#808080') 
                                   for l in level_counts.keys()]),
                textinfo='label+percent',
                name='级别分布'
            ),
            row=1, col=1
        )
        
        # 2. 日志趋势
        df = self._entries_to_dataframe(entries)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df.set_index('timestamp', inplace=True)
        hourly_counts = df.resample('h').size()
        
        fig.add_trace(
            go.Scatter(
                x=hourly_counts.index,
                y=hourly_counts.values,
                mode='lines',
                fill='tozeroy',
                line=dict(color='#3498db'),
                name='日志数'
            ),
            row=1, col=2
        )
        
        # 3. 日志来源 Top 10
        source_counts = defaultdict(int)
        for entry in entries:
            source_counts[entry.source] += 1
        top_sources = sorted(source_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        
        fig.add_trace(
            go.Bar(
                x=[s[1] for s in top_sources],
                y=[s[0] for s in top_sources],
                orientation='h',
                marker_color='#2ecc71',
                name='来源'
            ),
            row=2, col=1
        )
        
        # 4. 错误分析
        error_entries = [e for e in entries if e.level in (LogLevel.ERROR, LogLevel.CRITICAL)]
        error_by_hour = defaultdict(int)
        for entry in error_entries:
            hour = entry.timestamp.hour
            error_by_hour[hour] += 1
        
        fig.add_trace(
            go.Bar(
                x=list(error_by_hour.keys()),
                y=list(error_by_hour.values()),
                marker_color='#e74c3c',
                name='错误数'
            ),
            row=2, col=2
        )
        
        # 5. 日志热力图
        df['hour'] = df.index.hour
        df['day'] = df.index.date
        pivot = df.pivot_table(index='hour', columns='day', values='level', aggfunc='count', fill_value=0)
        
        fig.add_trace(
            go.Heatmap(
                z=pivot.values if not pivot.empty else [[0]],
                x=[str(d) for d in pivot.columns] if not pivot.empty else [''],
                y=[f'{h:02d}:00' for h in pivot.index] if not pivot.empty else [''],
                colorscale='YlOrRd',
                showscale=True,
                name='热力图'
            ),
            row=3, col=1
        )
        
        # 6. 实时统计指标
        total = len(entries)
        errors = len(error_entries)
        error_rate = (errors / total * 100) if total > 0 else 0
        
        fig.add_trace(
            go.Indicator(
                mode="number+delta",
                value=total,
                title={"text": "总日志数"},
                domain={'row': 2, 'column': 1}
            ),
            row=3, col=2
        )
        
        fig.update_layout(
            title=title,
            showlegend=False,
            height=1200,
            width=1400,
            template=self.config.VIS_CONFIG.THEME,
            font={'family': 'Arial, sans-serif', 'size': 12},
            paper_bgcolor='white',
            plot_bgcolor='#f8f9fa'
        )
        
        return fig
    
    def generate_html_report(self, entries: List[LogEntry],
                            output_file: Optional[str] = None,
                            title: str = '日志分析报告') -> str:
        """生成 HTML 报表"""
        if output_file is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            output_file = self.output_dir / f'log_report_{timestamp}.html'
        else:
            output_file = Path(output_file)
        
        # 生成统计信息
        stats = self._calculate_statistics(entries)
        
        # 创建图表
        dashboard = self.create_dashboard(entries, title)
        level_chart = self.create_level_distribution_chart(entries)
        timeline_chart = self.create_timeline_chart(entries)
        source_chart = self.create_source_distribution_chart(entries)
        error_chart = self.create_error_analysis_chart(entries)
        heatmap = self.create_heatmap(entries)
        
        # 构建 HTML
        html_content = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
    <script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
    <style>
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f5;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            border-radius: 10px;
            margin-bottom: 30px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }}
        .header h1 {{
            margin: 0;
            font-size: 2.5em;
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .stat-card {{
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            text-align: center;
        }}
        .stat-value {{
            font-size: 2em;
            font-weight: bold;
            color: #667eea;
        }}
        .stat-label {{
            color: #666;
            margin-top: 5px;
        }}
        .chart-container {{
            background: white;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .footer {{
            text-align: center;
            color: #666;
            margin-top: 30px;
            padding: 20px;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>{title}</h1>
        <p>生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
    </div>
    
    <div class="stats-grid">
        <div class="stat-card">
            <div class="stat-value">{stats['total_count']:,}</div>
            <div class="stat-label">总日志数</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{stats['error_count']:,}</div>
            <div class="stat-label">错误数</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{stats['error_rate']:.2f}%</div>
            <div class="stat-label">错误率</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">{stats['unique_sources']}</div>
            <div class="stat-label">来源数</div>
        </div>
    </div>
    
    <div class="chart-container">
        <h2>综合仪表板</h2>
        {plot(dashboard, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="chart-container">
        <h2>日志级别分布</h2>
        {plot(level_chart, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="chart-container">
        <h2>日志趋势</h2>
        {plot(timeline_chart, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="chart-container">
        <h2>日志来源分布</h2>
        {plot(source_chart, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="chart-container">
        <h2>错误分析</h2>
        {plot(error_chart, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="chart-container">
        <h2>日志热力图</h2>
        {plot(heatmap, output_type='div', include_plotlyjs=False)}
    </div>
    
    <div class="footer">
        <p>由企业级日志分析与告警系统生成</p>
    </div>
</body>
</html>
        """
        
        # 保存文件
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        logger.info(f"HTML 报表已生成: {output_file}")
        return str(output_file)
    
    def export_chart(self, fig: go.Figure, output_file: str,
                     format: str = 'png') -> str:
        """导出图表为图片"""
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        if format.lower() == 'png':
            fig.write_image(str(output_path), scale=2)
        elif format.lower() == 'svg':
            fig.write_image(str(output_path))
        elif format.lower() == 'pdf':
            fig.write_image(str(output_path))
        else:
            raise VisualizationError(f"不支持的格式: {format}")
        
        logger.info(f"图表已导出: {output_path}")
        return str(output_path)
    
    def _entries_to_dataframe(self, entries: List[LogEntry]) -> pd.DataFrame:
        """将日志条目转换为 DataFrame"""
        if not entries:
            return pd.DataFrame()
        
        data = [entry.to_dict() for entry in entries]
        return pd.DataFrame(data)
    
    def _calculate_statistics(self, entries: List[LogEntry]) -> Dict[str, Any]:
        """计算统计信息"""
        if not entries:
            return {
                'total_count': 0,
                'error_count': 0,
                'error_rate': 0.0,
                'unique_sources': 0
            }
        
        total = len(entries)
        errors = sum(1 for e in entries if e.level in (LogLevel.ERROR, LogLevel.CRITICAL))
        sources = set(e.source for e in entries)
        
        return {
            'total_count': total,
            'error_count': errors,
            'error_rate': (errors / total * 100) if total > 0 else 0.0,
            'unique_sources': len(sources)
        }
    
    def create_realtime_chart(self, data_callback: callable,
                              interval: int = 5) -> None:
        """创建实时更新图表（扩展接口）"""
        # 这里可以实现实时图表逻辑
        # 使用 plotly Dash 或 streamlit 可以实现真正的实时更新
        logger.info("实时图表功能需要配合 Web 框架使用")


def quick_visualize(entries: List[LogEntry], output_dir: str = 'reports') -> str:
    """快速可视化入口函数"""
    visualizer = LogVisualizer()
    visualizer.output_dir = Path(output_dir)
    visualizer.output_dir.mkdir(parents=True, exist_ok=True)
    return visualizer.generate_html_report(entries)
