"""
依赖注入模块

提供 FastAPI 依赖函数，用于数据库连接和存储管理器实例获取。
"""

import os
from pathlib import Path
from typing import Generator, Optional

from fastapi import Request, Depends
from sqlalchemy.orm import Session

from src.storage.manager import StorageManager, create_storage_manager


# 全局存储管理器实例（单例模式）
_storage_manager: Optional[StorageManager] = None


def get_db_path() -> str:
    """
    获取数据库路径

    Returns:
        数据库文件绝对路径
    """
    # 从环境变量获取，或使用默认路径
    db_path = os.getenv("INTELLIGENCE_DB_PATH")
    if db_path:
        return db_path

    # 默认路径：项目根目录下的 data/db/intelligence.db
    base_dir = Path(__file__).parent.parent.parent
    db_path = base_dir / "data" / "db" / "intelligence.db"
    return str(db_path)


def get_storage() -> StorageManager:
    """
    获取 StorageManager 实例（单例）

    Returns:
        StorageManager 实例

    Example:
        >>> storage = get_storage()
        >>> items = storage.get_items_by_timerange(start, end)
    """
    global _storage_manager

    if _storage_manager is None:
        db_path = get_db_path()
        _storage_manager = create_storage_manager(db_path, echo=False)
        # 确保数据库已初始化
        _storage_manager.init_schema()

    return _storage_manager


def get_db() -> Generator[Session, None, None]:
    """
    获取数据库会话（用于 FastAPI Depends）

    Yields:
        SQLAlchemy Session 对象

    Example:
        >>> @app.get("/api/items")
        >>> async def list_items(db: Session = Depends(get_db)):
        >>>     return db.query(Item).all()
    """
    storage = get_storage()
    with storage.session() as db:
        yield db


def get_storage_from_request(request: Request) -> StorageManager:
    """
    从请求中获取 StorageManager 实例

    用于需要在请求上下文中访问存储管理器的场景。

    Args:
        request: FastAPI Request 对象

    Returns:
        StorageManager 实例
    """
    return get_storage()


def close_storage() -> None:
    """
    关闭存储管理器连接

    在应用关闭时调用，释放数据库连接资源。
    """
    global _storage_manager
    if _storage_manager is not None:
        _storage_manager.close()
        _storage_manager = None


# 用于测试的依赖覆盖
def override_storage(storage: StorageManager) -> None:
    """
    覆盖存储管理器实例（用于测试）

    Args:
        storage: 测试用的 StorageManager 实例
    """
    global _storage_manager
    _storage_manager = storage
