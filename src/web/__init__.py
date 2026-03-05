"""
Web Dashboard 模块

情报周报系统的 Web 界面模块，提供数据可视化和报告管理功能。
"""

from src.web.app import create_app
from src.web.dependencies import get_db, get_storage
from src.web.sse import SSEManager

__all__ = [
    "create_app",
    "get_db",
    "get_storage",
    "SSEManager",
]