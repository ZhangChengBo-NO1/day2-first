# 企业级多维度日志分析与告警系统

一个功能强大的日志分析平台，支持多格式日志解析、实时告警、可视化报表生成，以及 ELK 对接扩展。

## 功能特性

- **多格式支持**: JSON、CSV、XML、标准日志格式
- **批量处理**: 支持 10万+ 日志批量处理
- **数据清洗**: 可扩展的数据清洗和过滤机制
- **异常告警**: 支持邮件、钉钉等多种告警渠道
- **可视化报表**: 交互式图表和 HTML 报表
- **CLI 工具**: 友好的命令行界面
- **ELK 对接**: 预留 ELK 扩展接口
- **符合 PEP8**: 代码规范，易于维护

## 项目结构

```
.
├── config.py              # 配置文件
├── log_models.py          # 数据模型定义
├── log_processor.py       # 日志采集与解析
├── alert_manager.py       # 异常告警系统
├── log_visualizer.py      # 可视化报表生成
├── cli_interface.py       # 命令行接口
├── main.py                # 主程序入口
├── requirements.txt       # 依赖包
├── generate_test_data.py  # 测试数据生成
├── sample_logs/           # 示例日志
│   ├── app.log
│   ├── app.json
│   └── large_sample.json
└── .env.example           # 环境变量示例
```

## 安装

1. 克隆仓库:
```bash
git clone <repository-url>
cd log-analyzer
```

2. 安装依赖:
```bash
pip install -r requirements.txt
```

3. 配置环境变量 (可选):
```bash
cp .env.example .env
# 编辑 .env 文件配置告警参数
```

## 使用方法

### 命令行工具

#### 处理日志文件

```bash
# 处理单个文件
python main.py process logs/app.log --format json

# 递归处理目录
python main.py process logs/ --recursive --visualize

# 处理并启用告警检查
python main.py process logs/app.log --alert --visualize
```

#### 告警管理

```bash
# 列出告警规则
python main.py alert list

# 添加告警规则
python main.py alert add --name "错误告警" --condition "level == 'ERROR'" --level ERROR --channels email dingtalk

# 删除告警规则
python main.py alert remove <rule-id>

# 启用/禁用告警规则
python main.py alert enable <rule-id>
python main.py alert disable <rule-id>

# 查看告警历史
python main.py alert history
```

#### 生成报表

```bash
# 生成 HTML 报表
python main.py report --input logs/ --output report.html

# 生成 JSON 报表
python main.py report --input logs/ --format json --output report.json

# 生成 CSV 报表
python main.py report --input logs/ --format csv --output report.csv
```

#### 查看统计

```bash
# 查看系统统计
python main.py stats

# 查看文件统计
python main.py stats --input logs/app.log
```

### 编程接口

```python
from log_processor import LogProcessor
from alert_manager import AlertManager, create_error_alert_rule
from log_visualizer import LogVisualizer

# 处理日志
processor = LogProcessor()
result = processor.process_file('logs/app.log')

# 设置告警
alert_manager = AlertManager()
rule = create_error_alert_rule()
alert_manager.add_rule(rule)

# 检查告警
entries = [...]  # 日志条目列表
alerts = alert_manager.check_logs(entries)

# 生成可视化
visualizer = LogVisualizer()
report_path = visualizer.generate_html_report(entries, title='日志分析报告')
```

## 生成测试数据

```bash
# 生成 10万条测试日志
python generate_test_data.py --count 100000

# 生成自定义数量
python generate_test_data.py --count 50000 --output my_logs.json
```

## 配置说明

### 邮件告警

在 `.env` 文件中配置:
```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
EMAIL_FROM=your-email@gmail.com
```

### 钉钉告警

```
DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=your-token
DINGTALK_SECRET=your-secret
```

### ELK 对接

```
ELK_ENABLED=true
ELK_HOST=localhost
ELK_PORT=9200
ELK_USERNAME=elastic
ELK_PASSWORD=your-password
```

## 告警规则条件语法

- 精确匹配: `level == 'ERROR'`
- 包含匹配: `message contains 'exception'`
- 组合条件: `level == 'ERROR' and source == 'auth-service'`

## 性能指标

- 支持批量处理 10万+ 日志
- 多线程并行处理
- 内存友好的分块处理大文件
- 可配置的批处理大小

## 技术栈

- **pandas**: 数据处理和分析
- **plotly**: 交互式可视化
- **smtplib**: 邮件发送
- **requests**: HTTP 请求 (钉钉 Webhook)
- **colorama**: 彩色终端输出
- **tqdm**: 进度条显示

## 许可证

MIT License
