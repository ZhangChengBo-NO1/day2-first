from datetime import datetime
from typing import List, Dict, Any, Optional
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import json
import os
from log_models import LogEntry, LogStats, LogLevel
from log_processor import LogProcessor


class LogVisualizer:
    def __init__(self, theme: str = "plotly_white"):
        self.theme = theme
        self.default_colors = {
            'DEBUG': '#6c757d',
            'INFO': '#17a2b8',
            'WARNING': '#ffc107',
            'ERROR': '#dc3545',
            'CRITICAL': '#6f42c1'
        }

    def _to_dataframe(self, entries: List[LogEntry]) -> pd.DataFrame:
        processor = LogProcessor()
        return processor.to_dataframe(entries)

    def generate_level_distribution_chart(self, entries: List[LogEntry],
                                          output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        level_counts = df['level'].value_counts().reset_index()
        level_counts.columns = ['level', 'count']

        color_map = {k: v for k, v in self.default_colors.items()}

        fig = px.pie(
            level_counts,
            values='count',
            names='level',
            title='Log Level Distribution',
            color='level',
            color_discrete_map=color_map,
            hole=0.4
        )

        fig.update_traces(textposition='inside', textinfo='percent+label')
        fig.update_layout(template=self.theme)

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_time_series_chart(self, entries: List[LogEntry],
                                   granularity: str = 'hour',
                                   output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df_sorted = df.sort_values('timestamp')

        if granularity == 'minute':
            freq = 'T'
        elif granularity == 'hour':
            freq = 'H'
        elif granularity == 'day':
            freq = 'D'
        else:
            freq = 'H'

        df_grouped = df_sorted.groupby([pd.Grouper(key='timestamp', freq=freq), 'level']).size().unstack(fill_value=0)

        fig = go.Figure()

        for level in LogLevel:
            if level.value in df_grouped.columns:
                fig.add_trace(go.Scatter(
                    x=df_grouped.index,
                    y=df_grouped[level.value],
                    mode='lines+markers',
                    name=level.value,
                    line=dict(color=self.default_colors.get(level.value, '#000000'), width=2)
                ))

        fig.update_layout(
            title='Log Events Over Time',
            xaxis_title='Time',
            yaxis_title='Number of Events',
            template=self.theme,
            hovermode='x unified'
        )

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_source_distribution_chart(self, entries: List[LogEntry],
                                           top_n: int = 10,
                                           output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        source_counts = df['source'].value_counts().head(top_n).reset_index()
        source_counts.columns = ['source', 'count']

        fig = px.bar(
            source_counts,
            x='source',
            y='count',
            title=f'Top {top_n} Log Sources',
            color='count',
            color_continuous_scale='Blues'
        )

        fig.update_layout(
            template=self.theme,
            xaxis_tickangle=-45
        )

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_error_timeline_chart(self, entries: List[LogEntry],
                                      output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        error_levels = [LogLevel.ERROR.value, LogLevel.CRITICAL.value]
        df_errors = df[df['level'].isin(error_levels)].copy()

        if df_errors.empty:
            return go.Figure()

        df_errors['timestamp'] = pd.to_datetime(df_errors['timestamp'])
        df_errors = df_errors.sort_values('timestamp')

        df_errors['count'] = 1
        df_errors['cumulative'] = df_errors['count'].cumsum()

        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=df_errors['timestamp'],
            y=df_errors['cumulative'],
            mode='lines',
            name='Cumulative Errors',
            line=dict(color=self.default_colors['ERROR'], width=3)
        ))

        critical_df = df_errors[df_errors['level'] == LogLevel.CRITICAL.value]
        if not critical_df.empty:
            fig.add_trace(go.Scatter(
                x=critical_df['timestamp'],
                y=critical_df['cumulative'],
                mode='markers',
                name='Critical Errors',
                marker=dict(color=self.default_colors['CRITICAL'], size=10, symbol='circle')
            ))

        fig.update_layout(
            title='Error and Critical Events Timeline',
            xaxis_title='Time',
            yaxis_title='Cumulative Count',
            template=self.theme
        )

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_heatmap_chart(self, entries: List[LogEntry],
                               output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df['hour'] = df['timestamp'].dt.hour
        df['day'] = df['timestamp'].dt.day_name()

        day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        df['day'] = pd.Categorical(df['day'], categories=day_order, ordered=True)

        heatmap_data = df.groupby(['day', 'hour']).size().unstack(fill_value=0)

        fig = px.imshow(
            heatmap_data,
            labels=dict(x="Hour of Day", y="Day of Week", color="Number of Logs"),
            x=[str(i) for i in range(24)],
            y=day_order,
            title='Log Activity Heatmap',
            color_continuous_scale='Viridis'
        )

        fig.update_layout(template=self.theme)

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_dashboard_report(self, entries: List[LogEntry],
                                  stats: Optional[LogStats] = None,
                                  output_path: str = None) -> go.Figure:
        df = self._to_dataframe(entries)
        if df.empty:
            return go.Figure()

        fig = make_subplots(
            rows=2, cols=2,
            subplot_titles=(
                'Log Level Distribution',
                'Log Events Over Time',
                'Top Sources',
                'Error Timeline'
            ),
            specs=[
                [{"type": "pie"}, {"type": "xy"}],
                [{"type": "xy"}, {"type": "xy"}]
            ]
        )

        level_counts = df['level'].value_counts()
        fig.add_trace(
            go.Pie(
                labels=level_counts.index,
                values=level_counts.values,
                hole=0.4,
                marker_colors=[self.default_colors.get(l, '#000000') for l in level_counts.index]
            ),
            row=1, col=1
        )

        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df_sorted = df.sort_values('timestamp')
        hourly_counts = df_sorted.groupby(pd.Grouper(key='timestamp', freq='H')).size()
        fig.add_trace(
            go.Scatter(x=hourly_counts.index, y=hourly_counts.values, mode='lines', name='Total Logs'),
            row=1, col=2
        )

        source_counts = df['source'].value_counts().head(5)
        fig.add_trace(
            go.Bar(x=source_counts.index, y=source_counts.values, name='Sources'),
            row=2, col=1
        )

        error_levels = [LogLevel.ERROR.value, LogLevel.CRITICAL.value]
        df_errors = df[df['level'].isin(error_levels)]
        if not df_errors.empty:
            df_errors = df_errors.sort_values('timestamp')
            error_hourly = df_errors.groupby(pd.Grouper(key='timestamp', freq='H')).size()
            fig.add_trace(
                go.Scatter(x=error_hourly.index, y=error_hourly.values, mode='lines', name='Errors',
                           line=dict(color=self.default_colors['ERROR'])),
                row=2, col=2
            )

        fig.update_layout(
            height=800,
            title_text="Log Analysis Dashboard",
            showlegend=True,
            template=self.theme
        )

        if output_path:
            fig.write_html(output_path)

        return fig

    def generate_stats_summary(self, entries: List[LogEntry],
                               stats: Optional[LogStats] = None,
                               output_format: str = 'html') -> str:
        if stats is None:
            processor = LogProcessor()
            stats = processor.calculate_stats(entries)

        if output_format == 'json':
            return json.dumps(stats.to_dict(), indent=2)

        html_content = f"""
        <div style="font-family: Arial, sans-serif; max-width: 800px; margin: 0 auto;">
            <h1 style="color: #333;">Log Analysis Summary Report</h1>
            <div style="background: #f8f9fa; padding: 20px; border-radius: 5px; margin-bottom: 20px;">
                <h2 style="margin-top: 0;">Overview</h2>
                <p><strong>Total Logs:</strong> {stats.total_count}</p>
                <p><strong>Error Rate:</strong> {stats.error_rate * 100:.2f}%</p>
                <p><strong>Time Range:</strong> {stats.time_range_start} to {stats.time_range_end}</p>
            </div>
            <div style="background: #f8f9fa; padding: 20px; border-radius: 5px; margin-bottom: 20px;">
                <h2>Level Distribution</h2>
                <ul>
        """

        for level, count in sorted(stats.level_distribution.items(), key=lambda x: -x[1]):
            color = self.default_colors.get(level.value, '#000000')
            html_content += f'<li><span style="color: {color};">{level.value}:</span> {count}</li>'

        html_content += """
                </ul>
            </div>
            <div style="background: #f8f9fa; padding: 20px; border-radius: 5px;">
                <h2>Top Sources</h2>
                <ul>
        """

        for source, count in sorted(stats.source_distribution.items(), key=lambda x: -x[1])[:10]:
            html_content += f'<li><strong>{source}:</strong> {count}</li>'

        html_content += """
                </ul>
            </div>
        </div>
        """

        return html_content

    def save_report_package(self, entries: List[LogEntry],
                            stats: Optional[LogStats] = None,
                            output_dir: str = "report") -> bool:
        try:
            os.makedirs(output_dir, exist_ok=True)

            summary_html = self.generate_stats_summary(entries, stats, output_format='html')
            with open(os.path.join(output_dir, 'summary.html'), 'w', encoding='utf-8') as f:
                f.write(summary_html)

            self.generate_level_distribution_chart(
                entries,
                output_path=os.path.join(output_dir, 'level_distribution.html')
            )

            self.generate_time_series_chart(
                entries,
                output_path=os.path.join(output_dir, 'time_series.html')
            )

            self.generate_source_distribution_chart(
                entries,
                output_path=os.path.join(output_dir, 'source_distribution.html')
            )

            self.generate_error_timeline_chart(
                entries,
                output_path=os.path.join(output_dir, 'error_timeline.html')
            )

            self.generate_dashboard_report(
                entries, stats,
                output_path=os.path.join(output_dir, 'dashboard.html')
            )

            return True
        except Exception:
            return False

    def export_chart_as_image(self, fig: go.Figure, output_path: str,
                              format: str = 'png', scale: int = 2) -> bool:
        try:
            if format == 'png':
                fig.write_image(output_path, format='png', scale=scale)
            elif format == 'svg':
                fig.write_image(output_path, format='svg')
            elif format == 'pdf':
                fig.write_image(output_path, format='pdf')
            else:
                return False
            return True
        except Exception:
            return False
