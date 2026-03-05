"""
TrendRadar 读取器

从 TrendRadar 采集底座读取热榜和 RSS 数据。
数据存储在 SQLite 文件中，按日期组织。

数据路径结构:
    /Users/zorro/TrendRadar/output/
    ├── news/                          # 热榜数据
    │   ├── 2026-02-21.db
    │   └── 2026-02-26.db
    └── rss/                           # RSS数据
        └── 2026-02-26.db

热榜表 `news_items` 字段：
    id, title, platform_id, rank, url, mobile_url,
    first_crawl_time, last_crawl_time, crawl_count, created_at, updated_at

RSS表 `rss_items` 字段：
    id, title, feed_id, url, published_at, summary, author,
    first_crawl_time, last_crawl_time, crawl_count, created_at, updated_at
"""

import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from uuid import uuid4

from src.exceptions import SourceConnectionError
from src.models.raw_item import ContentType, RawItem
from src.readers.base import BaseSourceReader

logger = logging.getLogger(__name__)


class TrendRadarReader(BaseSourceReader):
    """
    TrendRadar 数据源读取器

    读取 TrendRadar 落盘的 SQLite 数据，包括热榜和 RSS 数据。
    支持按时间范围查询，自动处理日期范围到文件的映射。

    Attributes:
        base_dir: TrendRadar 输出目录路径
        news_dir: 热榜数据目录
        rss_dir: RSS数据目录

    Examples:
        >>> config = {
        ...     "name": "trendradar",
        ...     "base_dir": "/Users/zorro/TrendRadar/output",
        ...     "weight": 1.0
        ... }
        >>> reader = TrendRadarReader(config)
        >>> reader.connect()
        True
        >>> for item in reader.fetch_since(
        ...     since=datetime(2024, 2, 20),
        ...     until=datetime(2024, 2, 26)
        ... ):
        ...     print(f"{item.source_name}: {item.title}")
    """

    # 默认数据目录
    DEFAULT_BASE_DIR = "/Users/zorro/TrendRadar/output"

    def __init__(self, config: Dict[str, Any]):
        """
        初始化 TrendRadar 读取器

        Args:
            config: 配置字典
                - name: 数据源名称（默认: trendradar）
                - base_dir: 数据根目录（默认: /Users/zorro/TrendRadar/output）
                - weight: 数据源权重（默认: 1.0）
        """
        super().__init__(config)
        self.base_dir = Path(config.get("base_dir", self.DEFAULT_BASE_DIR))
        self.news_dir = self.base_dir / "news"
        self.rss_dir = self.base_dir / "rss"
        self._connection_pool: Dict[str, sqlite3.Connection] = {}
        # 线程锁用于保护连接池操作，防止多线程竞态条件
        self._pool_lock = threading.Lock()
        # 避免同一异常值在批量导入时刷屏
        self._datetime_parse_warned_values: set[str] = set()

        logger.info(
            f"TrendRadarReader initialized with base_dir: {self.base_dir}"
        )

    def connect(self) -> bool:
        """
        建立与数据源的连接

        验证数据目录存在且可访问。

        Returns:
            bool: 连接是否成功

        Raises:
            SourceConnectionError: 目录不存在或不可访问
        """
        try:
            if not self.base_dir.exists():
                raise SourceConnectionError(
                    f"TrendRadar base directory not found: {self.base_dir}"
                )

            # 验证子目录
            for subdir in [self.news_dir, self.rss_dir]:
                if not subdir.exists():
                    logger.warning(f"Subdirectory not found: {subdir}")
                else:
                    logger.debug(f"Found subdirectory: {subdir}")

            self._connected = True
            logger.info("TrendRadarReader connected successfully")
            return True

        except Exception as e:
            logger.error(f"Failed to connect to TrendRadar: {e}")
            raise SourceConnectionError(f"Connection failed: {e}") from e

    def fetch_since(
        self,
        since: datetime,
        until: Optional[datetime] = None
    ) -> Iterator[RawItem]:
        """
        获取指定时间范围内的原始数据

        遍历日期范围内的所有数据库文件，读取热榜和 RSS 数据。

        Args:
            since: 开始时间（包含）
            until: 结束时间（包含），None 表示当前时间

        Yields:
            RawItem: 原始数据项
        """
        since, until = self._validate_timerange(since, until)
        logger.info(f"Fetching items from {since} to {until}")

        total_count = 0

        # 遍历日期范围
        for current_date in self._date_range(since.date(), until.date()):
            db_name = f"{current_date.isoformat()}.db"

            # 读取热榜数据
            news_db = self.news_dir / db_name
            if news_db.exists():
                try:
                    count = 0
                    for item in self._read_news_db(str(news_db)):
                        yield item
                        count += 1
                    logger.debug(f"Read {count} items from news/{db_name}")
                    total_count += count
                except Exception as e:
                    logger.error(f"Error reading news db {news_db}: {e}")

            # 读取 RSS 数据
            rss_db = self.rss_dir / db_name
            if rss_db.exists():
                try:
                    count = 0
                    for item in self._read_rss_db(str(rss_db)):
                        yield item
                        count += 1
                    logger.debug(f"Read {count} items from rss/{db_name}")
                    total_count += count
                except Exception as e:
                    logger.error(f"Error reading rss db {rss_db}: {e}")

        logger.info(f"Total items fetched: {total_count}")

    def _read_news_db(self, db_path: str) -> Iterator[RawItem]:
        """
        读取热榜数据库

        从 news_items 表中读取数据，映射到 RawItem 格式。

        Args:
            db_path: 数据库文件路径

        Yields:
            RawItem: 热榜数据项
        """
        query = """
            SELECT
                id,
                title,
                platform_id,
                rank,
                url,
                mobile_url,
                first_crawl_time,
                last_crawl_time,
                crawl_count,
                created_at,
                updated_at
            FROM news_items
            ORDER BY platform_id, rank
        """

        with self._get_connection(db_path) as conn:
            cursor = conn.execute(query)
            for row in cursor.fetchall():
                try:
                    yield self._map_news_row_to_raw_item(row)
                except Exception as e:
                    logger.warning(f"Failed to map news row {row[0]}: {e}")
                    continue

    def _read_rss_db(self, db_path: str) -> Iterator[RawItem]:
        """
        读取 RSS 数据库

        从 rss_items 表中读取数据，映射到 RawItem 格式。

        Args:
            db_path: 数据库文件路径

        Yields:
            RawItem: RSS 数据项
        """
        query = """
            SELECT
                id,
                title,
                feed_id,
                url,
                published_at,
                summary,
                author,
                first_crawl_time,
                last_crawl_time,
                crawl_count,
                created_at,
                updated_at
            FROM rss_items
            ORDER BY published_at DESC
        """

        with self._get_connection(db_path) as conn:
            cursor = conn.execute(query)
            for row in cursor.fetchall():
                try:
                    yield self._map_rss_row_to_raw_item(row)
                except Exception as e:
                    logger.warning(f"Failed to map rss row {row[0]}: {e}")
                    continue

    def _map_news_row_to_raw_item(self, row: sqlite3.Row) -> RawItem:
        """
        将热榜数据库行映射为 RawItem

        Args:
            row: 数据库行

        Returns:
            RawItem: 原始数据项
        """
        (
            item_id,
            title,
            platform_id,
            rank,
            url,
            mobile_url,
            first_crawl_time,
            last_crawl_time,
            crawl_count,
            created_at,
            updated_at,
        ) = row

        # 解析时间
        published_at = self._parse_datetime(created_at) or datetime.utcnow()
        collected_at = self._parse_datetime(first_crawl_time) or datetime.utcnow()

        # 计算权重：排名越靠前权重越高
        rank_weight = self._calculate_rank_weight(rank)

        return RawItem(
            id=str(item_id),
            uuid=str(uuid4()),
            title=title.strip(),
            content="",  # 热榜数据没有正文
            content_type=ContentType.NEWS,
            source_name=f"trendradar:{platform_id}",
            source_url=url,
            source_weight=self.source_weight * rank_weight,
            published_at=published_at,
            collected_at=collected_at,
            metadata={
                "platform_id": platform_id,
                "rank": rank,
                "mobile_url": mobile_url,
                "crawl_count": crawl_count,
                "last_crawl_time": last_crawl_time,
                "updated_at": updated_at,
            },
            raw_data={
                "table": "news_items",
                "row_id": item_id,
                "platform_id": platform_id,
                "rank": rank,
            },
        )

    def _map_rss_row_to_raw_item(self, row: sqlite3.Row) -> RawItem:
        """
        将 RSS 数据库行映射为 RawItem

        Args:
            row: 数据库行

        Returns:
            RawItem: 原始数据项
        """
        (
            item_id,
            title,
            feed_id,
            url,
            published_at,
            summary,
            author,
            first_crawl_time,
            last_crawl_time,
            crawl_count,
            created_at,
            updated_at,
        ) = row

        # 解析时间
        pub_at = self._parse_datetime(published_at) or datetime.utcnow()
        collected_at = self._parse_datetime(first_crawl_time) or datetime.utcnow()

        return RawItem(
            id=str(item_id),
            uuid=str(uuid4()),
            title=title.strip(),
            content=summary or "",  # RSS 有摘要
            content_type=ContentType.BLOG,
            source_name=f"trendradar:{feed_id}",
            source_url=url,
            source_weight=self.source_weight,
            published_at=pub_at,
            collected_at=collected_at,
            author=author,
            metadata={
                "feed_id": feed_id,
                "crawl_count": crawl_count,
                "last_crawl_time": last_crawl_time,
                "updated_at": updated_at,
            },
            raw_data={
                "table": "rss_items",
                "row_id": item_id,
                "feed_id": feed_id,
                "summary": summary,
            },
        )

    def health_check(self) -> Dict[str, Any]:
        """
        数据源健康检查

        检查数据目录可访问性和最近的数据文件。

        Returns:
            Dict 包含健康状态信息
        """
        start_time = datetime.utcnow()
        status = "ok"
        message = "Healthy"
        details = {}

        try:
            # 检查目录
            if not self.base_dir.exists():
                status = "down"
                message = f"Base directory not found: {self.base_dir}"
            else:
                # 统计文件
                news_files = list(self.news_dir.glob("*.db")) if self.news_dir.exists() else []
                rss_files = list(self.rss_dir.glob("*.db")) if self.rss_dir.exists() else []

                details["news_db_count"] = len(news_files)
                details["rss_db_count"] = len(rss_files)

                # 检查最新文件日期
                all_files = news_files + rss_files
                if all_files:
                    latest_file = max(all_files, key=lambda p: p.stat().st_mtime)
                    latest_mtime = datetime.fromtimestamp(latest_file.stat().st_mtime)
                    details["latest_file"] = str(latest_file.name)
                    details["latest_mtime"] = latest_mtime.isoformat()

                    # 如果最新文件超过 7 天，标记为 degraded
                    if (datetime.utcnow() - latest_mtime).days > 7:
                        status = "degraded"
                        message = f"Latest data is {latest_mtime.date()}"

                # 尝试读取一个文件验证
                if news_files:
                    try:
                        with self._get_connection(str(news_files[0])) as conn:
                            conn.execute("SELECT 1")
                        details["db_readable"] = True
                    except Exception as e:
                        status = "degraded"
                        message = f"Database read error: {e}"
                        details["db_readable"] = False

        except Exception as e:
            status = "down"
            message = f"Health check failed: {e}"
            logger.error(message)

        latency_ms = (datetime.utcnow() - start_time).total_seconds() * 1000

        return {
            "status": status,
            "latency_ms": round(latency_ms, 2),
            "message": message,
            "details": details,
        }

    def close(self) -> None:
        """
        关闭所有数据库连接
        """
        for path, conn in self._connection_pool.items():
            try:
                conn.close()
                logger.debug(f"Closed connection to {path}")
            except Exception as e:
                logger.warning(f"Error closing connection to {path}: {e}")

        self._connection_pool.clear()
        self._connected = False
        logger.info("TrendRadarReader closed")

    @contextmanager
    def _get_connection(self, db_path: str):
        """
        获取数据库连接（带连接池和线程安全）

        Args:
            db_path: 数据库文件路径

        Yields:
            sqlite3.Connection: 数据库连接

        Thread Safety:
            使用锁保护连接池操作，防止多线程环境下的竞态条件。
        """
        # 使用锁保护连接池操作
        with self._pool_lock:
            if db_path not in self._connection_pool:
                conn = sqlite3.connect(db_path, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                self._connection_pool[db_path] = conn

        try:
            yield self._connection_pool[db_path]
        except sqlite3.Error as e:
            logger.error(f"Database error for {db_path}: {e}")
            raise

    def _date_range(self, start: date, end: date) -> Iterator[date]:
        """
        生成日期范围

        Args:
            start: 开始日期
            end: 结束日期

        Yields:
            date: 日期
        """
        current = start
        while current <= end:
            yield current
            current += timedelta(days=1)

    def _parse_datetime(self, value: Any) -> Optional[datetime]:
        """
        解析日期时间字符串

        Args:
            value: 日期时间值（可能是字符串或 datetime）

        Returns:
            datetime 或 None
        """
        if value is None:
            return None

        if isinstance(value, datetime):
            return value

        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None

            # 尝试多种格式
            formats = [
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M:%S.%f",
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f",
                "%Y-%m-%d",
            ]
            for fmt in formats:
                try:
                    return datetime.strptime(value, fmt)
                except ValueError:
                    continue

            # TrendRadar 部分源会出现月日或时间片段（如 11-07 / 11:07）
            # 这些值不完整，但可拼接到当前日期上下文，避免大量无意义失败。
            try:
                parsed_mm_dd = datetime.strptime(value, "%m-%d")
                current_year = datetime.utcnow().year
                return parsed_mm_dd.replace(year=current_year)
            except ValueError:
                pass

            try:
                parsed_mm_dd = datetime.strptime(value, "%m/%d")
                current_year = datetime.utcnow().year
                return parsed_mm_dd.replace(year=current_year)
            except ValueError:
                pass

            for fmt in ("%H:%M:%S", "%H:%M"):
                try:
                    parsed_time = datetime.strptime(value, fmt).time()
                    today = datetime.utcnow().date()
                    return datetime.combine(today, parsed_time)
                except ValueError:
                    continue

        value_str = str(value)
        if value_str not in self._datetime_parse_warned_values:
            self._datetime_parse_warned_values.add(value_str)
            logger.warning(f"Failed to parse datetime: {value}")
        else:
            logger.debug(f"Failed to parse datetime (repeated): {value}")
        return None

    def _calculate_rank_weight(self, rank: Optional[int]) -> float:
        """
        根据排名计算权重

        排名越靠前权重越高。前10名权重 1.5-2.0，前50名 1.0-1.5，其他 0.5-1.0。

        Args:
            rank: 排名

        Returns:
            权重系数
        """
        if rank is None:
            return 1.0

        if rank <= 10:
            return 2.0 - (rank - 1) * 0.05  # 2.0 -> 1.55
        elif rank <= 50:
            return 1.5 - (rank - 11) * 0.0125  # 1.5 -> 1.01
        else:
            return max(0.5, 1.0 - (rank - 50) * 0.005)

    def fetch_by_cursor(self, cursor: str, limit: int = 100):
        """
        TrendRadar 不支持游标分页

        Raises:
            NotImplementedError: 始终抛出此异常
        """
        raise NotImplementedError(
            "TrendRadarReader does not support cursor-based pagination"
        )

    def get_available_dates(self) -> Tuple[List[date], List[date]]:
        """
        获取可用的数据日期

        Returns:
            (news_dates, rss_dates) 元组
        """
        news_dates = []
        rss_dates = []

        if self.news_dir.exists():
            for f in self.news_dir.glob("*.db"):
                try:
                    d = datetime.strptime(f.stem, "%Y-%m-%d").date()
                    news_dates.append(d)
                except ValueError:
                    continue

        if self.rss_dir.exists():
            for f in self.rss_dir.glob("*.db"):
                try:
                    d = datetime.strptime(f.stem, "%Y-%m-%d").date()
                    rss_dates.append(d)
                except ValueError:
                    continue

        return sorted(news_dates), sorted(rss_dates)
