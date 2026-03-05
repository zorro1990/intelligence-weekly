"""
CLI模块 - 情报周报系统命令行接口

提供统一的命令行入口，支持数据采集、处理、聚类分析和报告生成。

Example:
    >>> from src.cli import app
    >>> # 或使用命令行
    >>> # python -m src.cli.main fetch --since 2024-01-01
"""

from src.cli.main import app

__all__ = ["app"]
