#!/usr/bin/env python3
"""
情报周报系统 - 主入口

提供统一的命令行入口，支持数据采集、处理、聚类分析和报告生成。

Usage:
    python main.py --help
    python main.py fetch --since 2024-01-01 --until 2024-01-07
    python main.py process --min-quality 0.5
    python main.py cluster --algorithm kmeans --n-clusters 6
    python main.py generate --format both --output ./reports
    python main.py serve --host 0.0.0.0 --port 8000
    python main.py init
    python main.py status

Environment Variables:
    INTEL_WEEKLY_CONFIG: 配置文件路径
    OPENAI_API_KEY: OpenAI API密钥
    ANTHROPIC_API_KEY: Anthropic API密钥

Examples:
    # 初始化系统
    python main.py init

    # 采集过去7天的数据
    python main.py fetch

    # 处理数据
    python main.py process

    # 聚类分析
    python main.py cluster

    # 生成周报
    python main.py generate --type weekly

    # 启动Web服务
    python main.py serve
"""

import sys
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.cli.main import app

if __name__ == "__main__":
    app()
