# 企业级多维度日志分析与告警系统

一个功能完整的企业级日志分析系统，支持多格式日志解析、批量处理、异常告警和可视化报表生成。

## 功能特性

- **多格式日志解析**: 支持 JSON、Apache、Nginx、Syslog 及自定义格式
- **批量处理**: 支持处理 10万+ 日志，多线程并行处理
- **数据清洗**: 自动清洗、去重、标准化日志数据
- **异常告警**: 支持邮件、钉钉、Webhook 多渠道告警
- **可视化报表**: 使用 Plotly 生成交互式 HTML 报表
- **ELK 对接**: 提供 Elasticsearch 扩展接口
- **命令行工具**: 完整的 CLI 交互界面

## 项目结构

```
GLM-5/
├── log_models.py       # 数据模型定义
├── log_processor.py    # 日志采集/解析/清洗
├── alert_manager.py    # 异常告警管理
├── log_visualizer.py   # 可视化报表生成
├── cli_interface.py    # 命令行接口
├── main.py            # 主入口文件
├── config.json        # 配置文件
└── requirements.txt   # 依赖列表
```

## 快速开始

### 安装依赖

```bash
pip install -r requirements.txt
```

### 运行演示

```bash
python main.py
```

### 命令行使用

```bash
# 分析日志文件
python main.py analyze -i /var/log/app.log -o result.json

# 分析目录下所有日志
python main.py analyze -i ./logs/ -f json --report report.html

# 生成报表
python main.py report -i ./logs/ -o report.html --title "系统日志报告"

# 过滤日志
python main.py filter -i app.log --level ERROR --output errors.json

# 查看统计
python main.py stats -i ./logs/

# 告警管理
python main.py alert list
python main.py alert add --name "错误检测" --condition "level:ERROR" --threshold 5
python main.py alert history

# ELK 对接
python main.py elk fetch --host localhost --port 9200 --output logs.json
```

## 核心模块说明

### log_models.py
定义核心数据结构：
- `LogEntry`: 日志条目模型
- `AlertRule`: 告警规则模型
- `Alert`: 告警模型
- `LogStatistics`: 统计数据模型
- `ELKConfig`: ELK 配置模型

### log_processor.py
日志处理核心功能：
- 多格式日志解析器
- 批量文件处理
- 数据清洗与过滤
- ELK 对接接口

### alert_manager.py
告警管理功能：
- 规则引擎
- 告警抑制与聚合
- 邮件/钉钉/Webhook 发送
- 异步告警处理

### log_visualizer.py
可视化报表功能：
- 多种图表类型（饼图、柱状图、折线图、热力图）
- HTML 报表生成
- JSON 数据导出

### cli_interface.py
命令行接口：
- 完整的 CLI 命令集
- 进度显示
- 配置文件支持

## 配置说明

编辑 `config.json` 配置告警渠道和报表设置：

```json
{
    "alert": {
        "email": {
            "smtp_host": "smtp.example.com",
            "smtp_port": 587,
            "smtp_user": "your_email@example.com",
            "smtp_password": "your_password"
        },
        "dingtalk": {
            "webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN"
        }
    }
}
```

## 技术栈

- Python 3.8+
- pandas: 数据处理
- plotly: 可视化图表
- requests: HTTP 请求
- smtplib: 邮件发送
- elasticsearch: ELK 对接

## 许可证

MIT License
