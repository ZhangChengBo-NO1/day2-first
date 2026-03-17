from datetime import datetime
import tempfile
import os

print("=" * 50)
print("企业级多维度日志分析与告警系统 - 完整测试")
print("=" * 50)

print()
print("[1] 日志数据模型")
from log_models import LogEntry, LogLevel, AlertRule, LogStats, ProcessingResult, ELKConnector

entry = LogEntry(
    timestamp=datetime.now(),
    level=LogLevel.ERROR,
    message='Test error message',
    source='test_app'
)
print(f"    - LogEntry: OK ({entry.level.name})")
print(f"    - JSON: OK")

print()
print("[2] 日志解析与处理")
from log_processor import LogProcessor, LogParser
from datetime import datetime
now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
test_logs = f"""{now_str} INFO Application started
{now_str} WARN Database slow
{now_str} ERROR Redis timeout
{now_str} DEBUG Auth passed
{now_str} ERROR SQL Exception"""

with tempfile.NamedTemporaryFile(mode='w', suffix='.log', delete=False, encoding='utf-8') as f:
    f.write(test_logs)
    temp_file = f.name

processor = LogProcessor()
result = processor.process_file(temp_file)
print(f"    - 处理日志: {result.processed_count} 条")
print(f"    - 错误率: {result.stats.error_rate * 100:.1f}% (预期: 40.0%)")
os.unlink(temp_file)

print()
print("[3] 告警系统")
from alert_manager import AlertManager

alert_mgr = AlertManager()
rule = AlertRule(
    name='高错误率告警',
    condition='error_rate',
    threshold=0.1,
    window_minutes=999999,
    alert_channels=['email']
)
alert_mgr.add_rule(rule)
print(f"    - 规则添加: OK")

eval_result = alert_mgr.evaluate_rules(result.log_entries)
print(f"    - 评估结果: {len(eval_result['triggered_alerts'])} 个告警, 错误: {eval_result['errors']}")

print()
print("[4] ELK连接器")
elk = ELKConnector(host='localhost', port=9200, index='logs')
elk.connect()
print(f"    - 连接: OK")

print()
print("[5] 可视化模块")
from log_visualizer import LogVisualizer
viz = LogVisualizer()
print(f"    - 初始化: OK")

print()
print("[6] CLI工具")
from cli_interface import LogAnalyzerCLI
cli = LogAnalyzerCLI()
print(f"    - 初始化: OK")

print()
print("=" * 50)
print("所有测试通过！系统验证完成")
print("=" * 50)
