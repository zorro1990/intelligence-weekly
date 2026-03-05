"""
读取器工厂模块

提供统一的读取器创建接口，根据配置创建对应类型的读取器实例。
支持 TrendRadar、RSS 等多种数据源类型。

配置示例:
    # config/sources.yaml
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
            weight: 1.0
"""

import logging
from typing import Any, Dict, List, Optional, Type, Union

from src.readers.base import BaseSourceReader
from src.readers.trendradar import TrendRadarReader
from src.readers.rss import RSSReader

logger = logging.getLogger(__name__)

# 读取器类型注册表
READER_REGISTRY: Dict[str, Type[BaseSourceReader]] = {
    "trendradar": TrendRadarReader,
    "rss": RSSReader,
}


def create_reader(
    source_type: str,
    config: Optional[Dict[str, Any]] = None
) -> BaseSourceReader:
    """
    创建对应类型的读取器

    工厂函数，根据 source_type 创建对应的读取器实例。

    Args:
        source_type: 读取器类型，如 "trendradar", "rss"
        config: 读取器配置字典，默认为空字典

    Returns:
        BaseSourceReader: 读取器实例

    Raises:
        ValueError: 未知的读取器类型
        TypeError: 配置类型错误

    Examples:
        >>> # 创建 TrendRadar 读取器
        >>> reader = create_reader("trendradar", {
        ...     "name": "trendradar_primary",
        ...     "base_dir": "/Users/zorro/TrendRadar/output"
        ... })

        >>> # 创建 RSS 读取器
        >>> reader = create_reader("rss", {
        ...     "name": "rss_backup",
        ...     "sources": [
        ...         {"name": "TechCrunch", "url": "https://techcrunch.com/feed/"}
        ...     ]
        ... })
    """
    if config is None:
        config = {}

    if not isinstance(config, dict):
        raise TypeError(f"Config must be a dict, got {type(config)}")

    # 确保配置中有 name 字段
    if "name" not in config:
        config["name"] = source_type

    # 查找读取器类
    reader_class = READER_REGISTRY.get(source_type.lower())

    if reader_class is None:
        available = ", ".join(READER_REGISTRY.keys())
        raise ValueError(
            f"Unknown reader type: '{source_type}'. "
            f"Available types: {available}"
        )

    try:
        reader = reader_class(config)
        logger.info(
            f"Created {reader_class.__name__} instance "
            f"with name='{config.get('name')}'"
        )
        return reader

    except Exception as e:
        logger.error(f"Failed to create {source_type} reader: {e}")
        raise


def create_readers_from_config(
    sources_config: List[Dict[str, Any]]
) -> List[BaseSourceReader]:
    """
    从配置列表批量创建读取器

    Args:
        sources_config: 数据源配置列表，每项必须包含 'type' 字段

    Returns:
        List[BaseSourceReader]: 读取器实例列表

    Raises:
        ValueError: 配置项缺少 'type' 字段

    Examples:
        >>> configs = [
        ...     {"type": "trendradar", "name": "primary"},
        ...     {"type": "rss", "name": "backup", "sources": [...]}
        ... ]
        >>> readers = create_readers_from_config(configs)
    """
    readers = []

    for i, source_config in enumerate(sources_config):
        if not isinstance(source_config, dict):
            logger.warning(f"Skipping invalid config at index {i}: not a dict")
            continue

        source_type = source_config.get("type")

        if not source_type:
            logger.warning(f"Skipping config at index {i}: missing 'type' field")
            continue

        try:
            reader = create_reader(source_type, source_config)
            readers.append(reader)
        except Exception as e:
            logger.error(f"Failed to create reader at index {i}: {e}")
            # 继续创建其他读取器，不中断整个流程
            continue

    logger.info(f"Created {len(readers)} readers from {len(sources_config)} configs")
    return readers


def get_available_reader_types() -> List[str]:
    """
    获取所有可用的读取器类型

    Returns:
        List[str]: 读取器类型名称列表
    """
    return list(READER_REGISTRY.keys())


def register_reader(
    source_type: str,
    reader_class: Type[BaseSourceReader]
) -> None:
    """
    注册新的读取器类型

    允许动态扩展支持的读取器类型。

    Args:
        source_type: 读取器类型标识
        reader_class: 读取器类，必须继承 BaseSourceReader

    Raises:
        TypeError: reader_class 不是 BaseSourceReader 的子类
        ValueError: source_type 已被注册

    Examples:
        >>> class MyCustomReader(BaseSourceReader):
        ...     def connect(self): ...
        ...     def fetch_since(self, since, until=None): ...
        ...     def health_check(self): ...
        >>> register_reader("custom", MyCustomReader)
    """
    if not issubclass(reader_class, BaseSourceReader):
        raise TypeError(
            f"Reader class must inherit from BaseSourceReader, "
            f"got {reader_class.__name__}"
        )

    if source_type.lower() in READER_REGISTRY:
        raise ValueError(f"Reader type '{source_type}' is already registered")

    READER_REGISTRY[source_type.lower()] = reader_class
    logger.info(f"Registered reader type: {source_type} -> {reader_class.__name__}")


def unregister_reader(source_type: str) -> bool:
    """
    注销读取器类型

    Args:
        source_type: 读取器类型标识

    Returns:
        bool: 是否成功注销
    """
    source_type = source_type.lower()

    if source_type not in READER_REGISTRY:
        logger.warning(f"Cannot unregister unknown reader type: {source_type}")
        return False

    del READER_REGISTRY[source_type]
    logger.info(f"Unregistered reader type: {source_type}")
    return True


def create_reader_with_fallback(
    primary_config: Dict[str, Any],
    fallback_configs: List[Dict[str, Any]]
) -> BaseSourceReader:
    """
    创建带备用方案的读取器

    尝试创建主读取器，如果失败则依次尝试备用配置。

    Args:
        primary_config: 主读取器配置
        fallback_configs: 备用读取器配置列表

    Returns:
        BaseSourceReader: 成功创建的读取器

    Raises:
        Exception: 所有配置都失败时抛出最后一个异常

    Examples:
        >>> primary = {"type": "trendradar", "name": "primary"}
        >>> fallbacks = [
        ...     {"type": "rss", "name": "rss_backup", "sources": [...]},
        ... ]
        >>> reader = create_reader_with_fallback(primary, fallbacks)
    """
    configs = [primary_config] + fallback_configs
    last_error = None

    for config in configs:
        source_type = config.get("type", "unknown")
        name = config.get("name", source_type)

        try:
            reader = create_reader(source_type, config)
            # 尝试连接
            if reader.connect():
                logger.info(f"Successfully created and connected reader: {name}")
                return reader
        except Exception as e:
            logger.warning(f"Failed to create/connect reader {name}: {e}")
            last_error = e
            continue

    # 所有配置都失败
    error_msg = "All reader configurations failed"
    logger.error(error_msg)
    if last_error:
        raise last_error
    raise RuntimeError(error_msg)


class ReaderManager:
    """
    读取器管理器

    管理多个读取器实例，提供统一的访问接口。
    """

    def __init__(self):
        self._readers: Dict[str, BaseSourceReader] = {}
        self._default_reader: Optional[str] = None

    def add_reader(self, name: str, reader: BaseSourceReader) -> None:
        """
        添加读取器

        Args:
            name: 读取器名称
            reader: 读取器实例
        """
        self._readers[name] = reader
        logger.debug(f"Added reader to manager: {name}")

        # 第一个添加的设为默认
        if self._default_reader is None:
            self._default_reader = name

    def remove_reader(self, name: str) -> bool:
        """
        移除读取器

        Args:
            name: 读取器名称

        Returns:
            bool: 是否成功移除
        """
        if name not in self._readers:
            return False

        reader = self._readers.pop(name)
        reader.close()

        # 如果移除的是默认读取器，重新选择
        if self._default_reader == name:
            self._default_reader = next(iter(self._readers.keys()), None)

        logger.debug(f"Removed reader from manager: {name}")
        return True

    def get_reader(self, name: Optional[str] = None) -> BaseSourceReader:
        """
        获取读取器

        Args:
            name: 读取器名称，None 返回默认读取器

        Returns:
            BaseSourceReader: 读取器实例

        Raises:
            KeyError: 读取器不存在
        """
        if name is None:
            name = self._default_reader

        if name is None or name not in self._readers:
            raise KeyError(f"Reader not found: {name}")

        return self._readers[name]

    def list_readers(self) -> List[str]:
        """
        列出所有读取器名称

        Returns:
            List[str]: 读取器名称列表
        """
        return list(self._readers.keys())

    def health_check_all(self) -> Dict[str, Any]:
        """
        检查所有读取器健康状态

        Returns:
            Dict: 各读取器的健康状态
        """
        results = {}

        for name, reader in self._readers.items():
            try:
                results[name] = reader.health_check()
            except Exception as e:
                results[name] = {
                    "status": "error",
                    "message": str(e),
                }

        return results

    def close_all(self) -> None:
        """
        关闭所有读取器
        """
        for name, reader in self._readers.items():
            try:
                reader.close()
                logger.debug(f"Closed reader: {name}")
            except Exception as e:
                logger.warning(f"Error closing reader {name}: {e}")

        self._readers.clear()
        self._default_reader = None

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close_all()


def create_manager_from_config(
    sources_config: List[Dict[str, Any]]
) -> ReaderManager:
    """
    从配置创建读取器管理器

    Args:
        sources_config: 数据源配置列表

    Returns:
        ReaderManager: 配置好的读取器管理器
    """
    manager = ReaderManager()
    readers = create_readers_from_config(sources_config)

    for reader in readers:
        manager.add_reader(reader.source_name, reader)

    return manager
