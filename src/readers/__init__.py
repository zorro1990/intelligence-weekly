"""
数据读取模块

提供统一的数据源读取接口，支持多种数据源类型。

主要组件:
    - BaseSourceReader: 抽象基类，定义读取器接口
    - TrendRadarReader: TrendRadar 数据源读取器
    - RSSReader: RSS 备用读取器
    - create_reader: 工厂函数，创建读取器实例

使用示例:
    >>> from src.readers import create_reader, TrendRadarReader
    >>>
    >>> # 使用工厂函数创建
    >>> reader = create_reader("trendradar", {
    ...     "name": "trendradar_primary",
    ...     "base_dir": "/Users/zorro/TrendRadar/output"
    ... })
    >>>
    >>> # 直接使用类
    >>> reader = TrendRadarReader({"name": "primary"})
    >>> reader.connect()
    >>>
    >>> # 获取数据
    >>> for item in reader.fetch_since(since=datetime.now() - timedelta(days=7)):
    ...     print(item.title)
    >>>
    >>> reader.close()

配置示例 (sources.yaml):
    sources:
      - type: trendradar
        name: trendradar_primary
        weight: 1.0
        base_dir: /Users/zorro/TrendRadar/output

      - type: rss
        name: rss_backup
        weight: 0.8
        fetch_content: true
        sources:
          - name: TechCrunch
            url: https://techcrunch.com/feed/
"""

from src.readers.base import BaseSourceReader
from src.readers.trendradar import TrendRadarReader
from src.readers.rss import RSSReader
from src.readers.factory import (
    create_reader,
    create_readers_from_config,
    create_reader_with_fallback,
    create_manager_from_config,
    get_available_reader_types,
    register_reader,
    ReaderManager,
)

__all__ = [
    # 基类
    "BaseSourceReader",
    # 读取器实现
    "TrendRadarReader",
    "RSSReader",
    # 工厂函数
    "create_reader",
    "create_readers_from_config",
    "create_reader_with_fallback",
    "create_manager_from_config",
    "get_available_reader_types",
    "register_reader",
    # 管理器
    "ReaderManager",
]

__version__ = "0.1.0"
