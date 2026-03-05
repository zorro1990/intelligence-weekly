"""
BaseSourceReader 抽象基类

定义所有数据源读取器的统一接口。
遵循 interfaces.md 中的契约定义。
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

from src.models.raw_item import RawItem


class BaseSourceReader(ABC):
    """
    数据源读取器抽象基类

    所有具体数据源（TrendRadar、RSS、API等）必须继承此类
    实现统一的数据采集接口。

    Attributes:
        config: 读取器配置字典
        source_name: 数据源名称
        source_weight: 数据源权重

    Examples:
        >>> class MyReader(BaseSourceReader):
        ...     def connect(self) -> bool:
        ...         return True
        ...     def fetch_since(self, since, until=None):
        ...         yield RawItem(...)
        ...     def health_check(self):
        ...         return {"status": "ok"}
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化读取器

        Args:
            config: 配置字典，必须包含 name 字段
        """
        self.config = config
        self.source_name = config.get("name", "unknown")
        self.source_weight = config.get("weight", 1.0)
        self._connected = False

    @abstractmethod
    def connect(self) -> bool:
        """
        建立与数据源的连接

        Returns:
            bool: 连接是否成功

        Raises:
            SourceConnectionError: 连接失败时抛出
        """
        pass

    @abstractmethod
    def fetch_since(
        self,
        since: datetime,
        until: Optional[datetime] = None
    ) -> Iterator[RawItem]:
        """
        获取指定时间范围内的原始数据

        Args:
            since: 开始时间（包含）
            until: 结束时间（包含），None 表示当前时间

        Yields:
            RawItem: 原始数据项

        Examples:
            >>> reader = TrendRadarReader(config)
            >>> for item in reader.fetch_since(
            ...     since=datetime(2024, 1, 1),
            ...     until=datetime(2024, 1, 7)
            ... ):
            ...     print(item.title)
        """
        pass

    def fetch_by_cursor(self, cursor: str, limit: int = 100) -> Iterator[RawItem]:
        """
        基于游标分页获取数据

        Args:
            cursor: 分页游标
            limit: 每页数量

        Yields:
            RawItem: 原始数据项

        Note:
            默认实现抛出 NotImplementedError，
            支持游标分页的数据源可以覆盖此方法。
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support cursor-based pagination"
        )

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """
        数据源健康检查

        Returns:
            Dict 包含以下字段:
                - status (str): "ok", "degraded", 或 "down"
                - latency_ms (float): 响应延迟（毫秒）
                - message (str): 状态描述信息
                - details (dict, optional): 额外详细信息

        Examples:
            >>> reader.health_check()
            {
                "status": "ok",
                "latency_ms": 45.2,
                "message": "Connection healthy",
                "details": {"items_count": 100}
            }
        """
        pass

    def close(self) -> None:
        """
        关闭连接

        子类可以覆盖此方法以释放资源。
        """
        self._connected = False

    def __enter__(self):
        """上下文管理器入口"""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()

    def _validate_timerange(
        self,
        since: datetime,
        until: Optional[datetime] = None
    ) -> tuple[datetime, datetime]:
        """
        验证时间范围

        Args:
            since: 开始时间
            until: 结束时间

        Returns:
            验证后的 (since, until) 元组

        Raises:
            ValueError: 时间范围无效
        """
        if until is None:
            until = datetime.utcnow()

        if since > until:
            raise ValueError(
                f"Invalid time range: since ({since}) > until ({until})"
            )

        # 限制最大查询范围为 90 天
        max_range_days = 90
        range_days = (until - since).days
        if range_days > max_range_days:
            raise ValueError(
                f"Time range too large: {range_days} days (max: {max_range_days})"
            )

        return since, until

    def _apply_weight(self, items: List[RawItem]) -> List[RawItem]:
        """
        将数据源权重应用到所有数据项

        Args:
            items: 原始数据项列表

        Returns:
            应用权重后的数据项列表
        """
        for item in items:
            item.source_weight = self.source_weight
        return items
