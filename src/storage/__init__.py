"""
Storage Module - 数据存储模块

提供 SQLite + FTS5 的数据持久化能力，包括：
- ORM 模型定义
- 数据库管理器
- 全文搜索功能
"""

from src.storage.manager import StorageManager, create_storage_manager, StorageError
from src.storage.models import (
    Base,
    Item,
    Cluster,
    Summary,
    Report,
    DBMetadata,
    ItemStatus,
    ReportType,
    ReportStatus,
    UrgencyLevel,
    Sentiment,
)

__all__ = [
    # 管理器
    "StorageManager",
    "create_storage_manager",
    "StorageError",
    # ORM 模型
    "Base",
    "Item",
    "Cluster",
    "Summary",
    "Report",
    "DBMetadata",
    # 枚举类型
    "ItemStatus",
    "ReportType",
    "ReportStatus",
    "UrgencyLevel",
    "Sentiment",
]
