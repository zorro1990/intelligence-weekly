"""
RSS 备用读取器

当 TrendRadar 不可用时，使用 feedparser + trafilatura 直接采集 RSS 源。
作为 TrendRadar 的备用方案，确保数据采集的连续性。

支持的 RSS 源配置格式:
    sources:
      - name: "Example Blog"
        url: "https://example.com/feed.xml"
        weight: 1.0
        category: "tech"
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional
from uuid import uuid4

from src.exceptions import SourceConnectionError
from src.models.raw_item import ContentType, RawItem
from src.readers.base import BaseSourceReader

logger = logging.getLogger(__name__)

# 可选依赖，如果未安装则 gracefully degrade
try:
    import feedparser
    FEEDPARSER_AVAILABLE = True
except ImportError:
    FEEDPARSER_AVAILABLE = False
    logger.warning("feedparser not installed, RSSReader will be limited")

try:
    import trafilatura
    TRAFILATURA_AVAILABLE = True
except ImportError:
    TRAFILATURA_AVAILABLE = False
    logger.warning("trafilatura not installed, content extraction will be limited")


class RSSReader(BaseSourceReader):
    """
    RSS 数据源读取器

    使用 feedparser 解析 RSS/Atom 订阅源，
    使用 trafilatura 抓取正文内容。

    作为 TrendRadar 的备用方案，当 TrendRadar 不可用时使用。

    Attributes:
        sources: RSS 源配置列表
        fetch_content: 是否抓取正文内容
        timeout: 请求超时时间（秒）

    Examples:
        >>> config = {
        ...     "name": "rss_backup",
        ...     "sources": [
        ...         {"name": "TechCrunch", "url": "https://techcrunch.com/feed/"},
        ...     ],
        ...     "fetch_content": True,
        ...     "timeout": 30,
        ... }
        >>> reader = RSSReader(config)
        >>> reader.connect()
        True
        >>> for item in reader.fetch_since(since=datetime.now() - timedelta(days=1)):
        ...     print(item.title)
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化 RSS 读取器

        Args:
            config: 配置字典
                - name: 数据源名称
                - sources: RSS 源列表，每项包含 name, url, weight(可选)
                - fetch_content: 是否抓取正文（默认: True）
                - timeout: 请求超时秒数（默认: 30）
                - user_agent: User-Agent 字符串
        """
        super().__init__(config)
        self.sources = config.get("sources", [])
        self.fetch_content = config.get("fetch_content", True)
        self.timeout = config.get("timeout", 30)
        self.max_items_per_fetch = config.get("max_items_per_fetch", 100)
        self.max_total_items_per_run = int(config.get("max_total_items_per_run", 300))
        self.min_entry_date_fresh_days = int(config.get("min_entry_date_fresh_days", 30))
        self.user_agent = config.get(
            "user_agent",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
        self._last_fetch_times: Dict[str, datetime] = {}

        if not FEEDPARSER_AVAILABLE:
            logger.error("feedparser is required for RSSReader")
            raise ImportError(
                "feedparser is required. Install with: pip install feedparser"
            )

    def connect(self) -> bool:
        """
        验证 RSS 源配置

        检查所有配置的 RSS 源是否可访问。

        Returns:
            bool: 至少有一个源可访问返回 True

        Raises:
            SourceConnectionError: 所有源都不可访问
        """
        if not self.sources:
            raise SourceConnectionError("No RSS sources configured")

        accessible_count = 0
        failed_sources = []

        for source in self.sources:
            url = source.get("url")
            name = source.get("name", url)

            try:
                logger.debug(f"Checking RSS source: {name} ({url})")
                feed = feedparser.parse(url, request_headers={
                    "User-Agent": self.user_agent
                })

                if feed.get("status") in (200, 301, 302) or feed.entries:
                    accessible_count += 1
                    logger.info(f"RSS source accessible: {name}")
                else:
                    failed_sources.append(f"{name}: {feed.get('status', 'unknown')}")
                    logger.warning(f"RSS source may be unavailable: {name}")

            except Exception as e:
                failed_sources.append(f"{name}: {e}")
                logger.warning(f"Failed to check RSS source {name}: {e}")

        if accessible_count == 0:
            raise SourceConnectionError(
                f"All RSS sources failed: {', '.join(failed_sources)}"
            )

        self._connected = True
        logger.info(f"RSSReader connected: {accessible_count}/{len(self.sources)} sources accessible")
        return True

    def fetch_since(
        self,
        since: datetime,
        until: Optional[datetime] = None
    ) -> Iterator[RawItem]:
        """
        获取指定时间范围内的 RSS 数据

        Args:
            since: 开始时间（包含）
            until: 结束时间（包含），None 表示当前时间

        Yields:
            RawItem: RSS 数据项
        """
        since, until = self._validate_timerange(since, until)
        logger.info(f"Fetching RSS items from {since} to {until}")

        total_count = 0
        capped = False

        for source in self.sources:
            if self.max_total_items_per_run > 0 and total_count >= self.max_total_items_per_run:
                capped = True
                break

            name = source.get("name", "unknown")
            url = source.get("url")
            weight = source.get("weight", 1.0)

            if not url:
                logger.warning(f"Skipping source {name}: no URL configured")
                continue

            try:
                count = 0
                for item in self._fetch_source(source, since, until):
                    if self.max_total_items_per_run > 0 and total_count >= self.max_total_items_per_run:
                        capped = True
                        break

                    item.source_weight = self.source_weight * weight
                    yield item
                    count += 1
                    total_count += 1
                    if count >= self.max_items_per_fetch:
                        break

                logger.debug(f"Fetched {count} items from {name}")

                # 记录最后获取时间
                self._last_fetch_times[name] = datetime.utcnow()

                # 添加延迟避免请求过快
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"Error fetching from {name}: {e}")
                continue

            if capped:
                break

        if capped:
            logger.warning(
                "RSS fetch reached total run cap (%s items); remaining sources skipped",
                self.max_total_items_per_run,
            )
        logger.info(f"Total RSS items fetched: {total_count}")

    def _fetch_source(
        self,
        source: Dict[str, Any],
        since: datetime,
        until: datetime
    ) -> Iterator[RawItem]:
        """
        从单个 RSS 源获取数据

        Args:
            source: 源配置
            since: 开始时间
            until: 结束时间

        Yields:
            RawItem: RSS 数据项
        """
        url = source.get("url")
        name = source.get("name", url)
        category = source.get("category", "blog")

        # 解析 RSS
        feed = feedparser.parse(
            url,
            request_headers={"User-Agent": self.user_agent}
        )

        if feed.bozo:
            logger.warning(f"RSS parse warning for {name}: {feed.bozo_exception}")

        self._warn_if_feed_stale(feed.entries, name)

        for entry in feed.entries:
            try:
                item = self._parse_entry(entry, name, category, url)

                # 时间过滤
                if item.published_at < since or item.published_at > until:
                    continue

                # 抓取正文（如果启用）
                if self.fetch_content and TRAFILATURA_AVAILABLE and not item.content:
                    item.content = self._fetch_content(str(item.source_url))

                yield item

            except Exception as e:
                logger.warning(f"Failed to parse RSS entry from {name}: {e}")
                continue

    def _parse_entry(
        self,
        entry: Any,
        source_name: str,
        category: str,
        feed_url: str
    ) -> RawItem:
        """
        解析 RSS 条目为 RawItem

        Args:
            entry: feedparser 条目
            source_name: 源名称
            category: 分类
            feed_url: Feed URL

        Returns:
            RawItem: 原始数据项
        """
        # 提取标题
        title = entry.get("title", "Untitled").strip()

        # 提取链接
        link = entry.get("link", "")
        if not link and entry.get("links"):
            link = entry.links[0].get("href", "")

        # 提取发布时间
        published_at = self._parse_entry_date(entry)

        # 提取摘要/内容
        summary = entry.get("summary", "")
        content = entry.get("content", [{}])[0].get("value", "") if entry.get("content") else ""
        content = content or summary

        # 提取作者
        author = entry.get("author", "")
        if not author and entry.get("authors"):
            author = entry.authors[0].get("name", "")

        # 提取标签
        tags = []
        if entry.get("tags"):
            tags = [tag.get("term", "") for tag in entry.tags if tag.get("term")]

        # 确定内容类型
        content_type = self._detect_content_type(entry, category)

        return RawItem(
            id=entry.get("id", link),
            uuid=str(uuid4()),
            title=title,
            content=content,
            content_type=content_type,
            source_name=f"rss:{source_name}",
            source_url=link,
            published_at=published_at,
            author=author,
            tags=tags,
            metadata={
                "feed_url": feed_url,
                "category": category,
                "entry_id": entry.get("id", ""),
            },
            raw_data=dict(entry) if hasattr(entry, "keys") else None,
        )

    def _warn_if_feed_stale(self, entries: List[Any], source_name: str) -> None:
        """
        若订阅源最新条目过旧，记录告警但不中断采集。

        Args:
            entries: feedparser 返回的条目列表
            source_name: 源名称
        """
        if self.min_entry_date_fresh_days <= 0 or not entries:
            return

        latest = None
        for entry in entries:
            parsed = self._parse_entry_date_quiet(entry)
            if parsed and (latest is None or parsed > latest):
                latest = parsed

        if latest is None:
            return

        stale_before = datetime.utcnow() - timedelta(days=self.min_entry_date_fresh_days)
        if latest < stale_before:
            logger.warning(
                "RSS source %s may be stale: latest entry %s older than %s days",
                source_name,
                latest.isoformat(),
                self.min_entry_date_fresh_days,
            )

    def _parse_entry_date_quiet(self, entry: Any) -> Optional[datetime]:
        """Parse entry date silently for health/quality checks."""
        date_fields = ["published_parsed", "updated_parsed", "created_parsed"]
        for field in date_fields:
            parsed = entry.get(field)
            if parsed:
                try:
                    return datetime(*parsed[:6])
                except (TypeError, ValueError):
                    continue

        for field in ["published", "updated", "created"]:
            date_str = entry.get(field)
            if date_str:
                try:
                    return self._parse_date_string(date_str)
                except ValueError:
                    continue
        return None

    def _parse_entry_date(self, entry: Any) -> datetime:
        """
        解析 RSS 条目的发布时间

        Args:
            entry: feedparser 条目

        Returns:
            datetime: 发布时间
        """
        # 尝试多种日期字段
        date_fields = ["published_parsed", "updated_parsed", "created_parsed"]

        for field in date_fields:
            parsed = entry.get(field)
            if parsed:
                try:
                    return datetime(*parsed[:6])
                except (TypeError, ValueError):
                    continue

        # 尝试字符串解析
        for field in ["published", "updated", "created"]:
            date_str = entry.get(field)
            if date_str:
                try:
                    return self._parse_date_string(date_str)
                except ValueError:
                    continue

        # 默认返回当前时间
        logger.warning(f"Could not parse date for entry: {entry.get('title', 'unknown')}")
        return datetime.utcnow()

    def _parse_date_string(self, date_str: str) -> datetime:
        """
        解析日期字符串

        Args:
            date_str: 日期字符串

        Returns:
            datetime: 解析后的日期
        """
        # feedparser 通常返回的是结构化数据，
        # 这里处理一些常见格式
        formats = [
            "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%d %H:%M:%S",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        raise ValueError(f"Could not parse date: {date_str}")

    def _detect_content_type(self, entry: Any, category: str) -> ContentType:
        """
        检测内容类型

        Args:
            entry: feedparser 条目
            category: 分类

        Returns:
            ContentType: 内容类型
        """
        # 基于分类判断
        category_map = {
            "news": ContentType.NEWS,
            "blog": ContentType.BLOG,
            "social": ContentType.SOCIAL,
            "forum": ContentType.FORUM,
            "video": ContentType.VIDEO,
            "report": ContentType.REPORT,
        }

        if category in category_map:
            return category_map[category]

        # 基于内容判断
        if entry.get("media_content") or "video" in entry.get("summary", "").lower():
            return ContentType.VIDEO

        return ContentType.BLOG

    def _fetch_content(self, url: str) -> str:
        """
        使用 trafilatura 抓取网页正文

        Args:
            url: 网页 URL

        Returns:
            str: 正文内容
        """
        if not TRAFILATURA_AVAILABLE:
            return ""

        try:
            downloaded = trafilatura.fetch_url(url)
            if downloaded:
                content = trafilatura.extract(downloaded)
                return content or ""
        except Exception as e:
            logger.warning(f"Failed to fetch content from {url}: {e}")

        return ""

    def health_check(self) -> Dict[str, Any]:
        """
        RSS 源健康检查

        Returns:
            Dict 包含健康状态信息
        """
        start_time = datetime.utcnow()
        status = "ok"
        message = "All sources healthy"
        details = {
            "sources": [],
            "total_sources": len(self.sources),
        }

        healthy_count = 0

        for source in self.sources:
            url = source.get("url")
            name = source.get("name", url)
            source_status = {"name": name, "url": url}

            try:
                feed = feedparser.parse(url, request_headers={
                    "User-Agent": self.user_agent
                })

                if feed.entries:
                    source_status["status"] = "ok"
                    source_status["entries_count"] = len(feed.entries)
                    healthy_count += 1
                else:
                    source_status["status"] = "empty"
                    source_status["error"] = "No entries found"

                if feed.get("status"):
                    source_status["http_status"] = feed.status

            except Exception as e:
                source_status["status"] = "error"
                source_status["error"] = str(e)

            details["sources"].append(source_status)

        if healthy_count == 0:
            status = "down"
            message = "All sources failed"
        elif healthy_count < len(self.sources):
            status = "degraded"
            message = f"{healthy_count}/{len(self.sources)} sources healthy"

        latency_ms = (datetime.utcnow() - start_time).total_seconds() * 1000

        return {
            "status": status,
            "latency_ms": round(latency_ms, 2),
            "message": message,
            "details": details,
        }

    def close(self) -> None:
        """
        关闭读取器
        """
        self._connected = False
        logger.info("RSSReader closed")

    def fetch_by_cursor(self, cursor: str, limit: int = 100):
        """
        RSSReader 不支持游标分页

        Raises:
            NotImplementedError: 始终抛出此异常
        """
        raise NotImplementedError(
            "RSSReader does not support cursor-based pagination"
        )

    def add_source(self, name: str, url: str, weight: float = 1.0, **kwargs) -> None:
        """
        动态添加 RSS 源

        Args:
            name: 源名称
            url: Feed URL
            weight: 权重
            **kwargs: 其他配置
        """
        source = {
            "name": name,
            "url": url,
            "weight": weight,
            **kwargs
        }
        self.sources.append(source)
        logger.info(f"Added RSS source: {name} ({url})")

    def remove_source(self, name: str) -> bool:
        """
        移除 RSS 源

        Args:
            name: 源名称

        Returns:
            bool: 是否成功移除
        """
        for i, source in enumerate(self.sources):
            if source.get("name") == name:
                self.sources.pop(i)
                logger.info(f"Removed RSS source: {name}")
                return True
        return False
