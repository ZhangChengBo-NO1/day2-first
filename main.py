"""
企业级多维度日志分析与告警系统 - 主程序入口
整合所有模块，提供完整的日志分析功能
"""
import sys
import os
from pathlib import Path

# 确保可以导入本地模块
sys.path.insert(0, str(Path(__file__).parent))

from cli_interface import main as cli_main


def main():
    """主入口函数"""
    cli_main()


if __name__ == '__main__':
    main()
