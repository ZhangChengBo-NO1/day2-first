# day2-first
first
开发企业级多维度日志分析与告警系统，模块化拆分至少 5 个核心文件（log_models.py、log_processor.py、alert_manager.py、log_visualizer.py、cli_interface.py），实现日志采集 / 解析、数据清洗、异常告警（邮件 / 钉钉）、可视化报表生成，支持多格式日志、批量处理 10 万 + 日志，具备完善异常处理与 ELK 对接扩展接口，使用 pandas/plotly/smtplib 等库，符合 PEP8 规范。