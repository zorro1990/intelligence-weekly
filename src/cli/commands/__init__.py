"""
CLI命令模块

包含所有子命令的实现：
- fetch: 数据采集
- process: 数据处理
- cluster: 聚类分析
- generate: 报告生成
- serve: Web服务
"""

from src.cli.commands import cluster, fetch, generate, process, serve

__all__ = ["fetch", "process", "cluster", "generate", "serve"]
