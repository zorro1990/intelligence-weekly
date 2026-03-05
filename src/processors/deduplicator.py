"""
去重引擎模块

实现三层去重策略：
1. URL精确匹配 → 直接跳过
2. 标题模糊匹配 → rapidfuzz, 阈值90
3. 内容指纹 → simhash, 距离阈值≤3

支持增量去重和批量去重模式。
"""

import logging
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from src.models.clean_item import CleanItem
from src.utils.hash import SimHash, SimHashIndex
from src.exceptions import DataValidationError

logger = logging.getLogger(__name__)


@dataclass
class DedupResult:
    """
    去重结果

    Attributes:
        is_duplicate: 是否为重复项
        duplicate_of: 指向原始项的UUID（如果是重复项）
        method: 检测到的去重方法（url/title/simhash/none）
        confidence: 置信度（0.0-1.0）
    """
    is_duplicate: bool = False
    duplicate_of: Optional[str] = None
    method: str = "none"
    confidence: float = 0.0


class Deduplicator:
    """
    去重引擎

    实现三层去重策略，支持增量和批量去重：
    1. URL精确匹配：完全相同的URL视为重复
    2. 标题模糊匹配：使用rapidfuzz计算相似度，阈值90
    3. 内容指纹：使用SimHash，汉明距离≤3视为重复

    Attributes:
        url_index: URL索引 {normalized_url: item_uuid}
        title_index: 标题索引 {normalized_title: item_uuid}
        simhash_index: SimHash索引
        title_similarity_threshold: 标题相似度阈值
        simhash_max_distance: SimHash最大汉明距离

    Examples:
        >>> dedup = Deduplicator()
        >>> dedup.add_to_index(item)
        >>> result = dedup.check(item)
        >>> if result.is_duplicate:
        ...     print(f"Duplicate found: {result.duplicate_of}")
    """

    def __init__(
        self,
        title_similarity_threshold: float = 90.0,
        simhash_max_distance: int = 3,
        hash_bits: int = 64
    ):
        """
        初始化去重引擎

        Args:
            title_similarity_threshold: 标题相似度阈值 (0-100)
            simhash_max_distance: SimHash最大汉明距离
            hash_bits: SimHash位数
        """
        self.title_similarity_threshold = title_similarity_threshold
        self.simhash_max_distance = simhash_max_distance
        self.hash_bits = hash_bits

        # 索引存储
        self.url_index: Dict[str, str] = {}  # normalized_url -> item_uuid
        self.title_index: Dict[str, str] = {}  # normalized_title -> item_uuid
        self.simhash_index = SimHashIndex(hash_bits=hash_bits)
        self.items: Dict[str, CleanItem] = {}  # uuid -> item

        logger.info(
            f"Deduplicator initialized with "
            f"title_threshold={title_similarity_threshold}, "
            f"simhash_distance={simhash_max_distance}"
        )

    def _normalize_url(self, url: str) -> str:
        """
        标准化URL

        移除协议、www前缀、末尾斜杠、跟踪参数等。

        Args:
            url: 原始URL

        Returns:
            标准化后的URL
        """
        if not url:
            return ""

        normalized = url.lower().strip()

        # 移除协议
        if normalized.startswith('https://'):
            normalized = normalized[8:]
        elif normalized.startswith('http://'):
            normalized = normalized[7:]

        # 移除www前缀
        if normalized.startswith('www.'):
            normalized = normalized[4:]

        # 移除末尾斜杠
        normalized = normalized.rstrip('/')

        # 移除常见的跟踪参数
        tracking_params = [
            'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
            'fbclid', 'gclid', 'ttclid', 'si', 'feature', 'ref'
        ]

        if '?' in normalized:
            base, query = normalized.split('?', 1)
            params = query.split('&')
            filtered_params = [
                p for p in params
                if not any(p.startswith(tp + '=') for tp in tracking_params)
            ]
            if filtered_params:
                normalized = base + '?' + '&'.join(filtered_params)
            else:
                normalized = base

        return normalized

    def _normalize_title(self, title: str) -> str:
        """
        标准化标题

        移除多余空白、转换为小写、移除常见无意义词等。

        Args:
            title: 原始标题

        Returns:
            标准化后的标题
        """
        if not title:
            return ""

        # 转换为小写
        normalized = title.lower().strip()

        # 标准化空白字符
        normalized = ' '.join(normalized.split())

        # 移除常见无意义词（中文和英文）
        stopwords = {
            '的', '了', '在', '是', '我', '有', '和', '就', '不', '人',
            'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been',
            'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
        }

        words = normalized.split()
        filtered_words = [w for w in words if w not in stopwords]

        return ' '.join(filtered_words)

    def _check_url_duplicate(self, item: CleanItem) -> Optional[DedupResult]:
        """
        检查URL重复

        Args:
            item: 待检查的数据项

        Returns:
            如果是重复项返回DedupResult，否则None
        """
        normalized_url = self._normalize_url(item.source_url)

        if not normalized_url:
            return None

        if normalized_url in self.url_index:
            existing_uuid = self.url_index[normalized_url]
            logger.debug(f"URL duplicate found: {item.uuid} -> {existing_uuid}")
            return DedupResult(
                is_duplicate=True,
                duplicate_of=existing_uuid,
                method="url",
                confidence=1.0
            )

        return None

    def _check_title_duplicate(self, item: CleanItem) -> Optional[DedupResult]:
        """
        检查标题模糊重复

        使用rapidfuzz计算标题相似度。

        Args:
            item: 待检查的数据项

        Returns:
            如果是重复项返回DedupResult，否则None
        """
        if not item.title:
            return None

        normalized_title = self._normalize_title(item.title)

        if not normalized_title:
            return None

        # 遍历已有标题进行模糊匹配
        for existing_title, existing_uuid in self.title_index.items():
            similarity = fuzz.ratio(normalized_title, existing_title)

            if similarity >= self.title_similarity_threshold:
                logger.debug(
                    f"Title duplicate found: {item.uuid} -> {existing_uuid}, "
                    f"similarity={similarity:.1f}"
                )
                return DedupResult(
                    is_duplicate=True,
                    duplicate_of=existing_uuid,
                    method="title",
                    confidence=similarity / 100.0
                )

        return None

    def _check_simhash_duplicate(self, item: CleanItem) -> Optional[DedupResult]:
        """
        检查SimHash内容指纹重复

        Args:
            item: 待检查的数据项

        Returns:
            如果是重复项返回DedupResult，否则None
        """
        if not item.simhash:
            # 如果没有预计算SimHash，现场计算
            simhash = SimHash(item.content_text, hash_bits=self.hash_bits)
        else:
            simhash = SimHash(hash_bits=self.hash_bits)
            simhash.hash_str = item.simhash
            simhash.hash_value = int(item.simhash, 16)

        # 查找相似的SimHash
        similar = self.simhash_index.find_similar(
            simhash,
            max_distance=self.simhash_max_distance,
            limit=1
        )

        if similar:
            existing_uuid, distance = similar[0]
            confidence = 1.0 - (distance / self.hash_bits)
            logger.debug(
                f"SimHash duplicate found: {item.uuid} -> {existing_uuid}, "
                f"distance={distance}"
            )
            return DedupResult(
                is_duplicate=True,
                duplicate_of=existing_uuid,
                method="simhash",
                confidence=confidence
            )

        return None

    def check(self, item: CleanItem) -> DedupResult:
        """
        检查数据项是否为重复项

        按顺序执行三层去重检查：
        1. URL精确匹配
        2. 标题模糊匹配
        3. SimHash内容指纹

        Args:
            item: 待检查的数据项

        Returns:
            去重结果
        """
        # 第一层：URL精确匹配
        result = self._check_url_duplicate(item)
        if result:
            return result

        # 第二层：标题模糊匹配
        result = self._check_title_duplicate(item)
        if result:
            return result

        # 第三层：SimHash内容指纹
        result = self._check_simhash_duplicate(item)
        if result:
            return result

        return DedupResult(is_duplicate=False)

    def add_to_index(self, item: CleanItem) -> None:
        """
        将数据项添加到去重索引

        Args:
            item: 数据项
        """
        # 添加URL索引
        normalized_url = self._normalize_url(item.source_url)
        if normalized_url:
            self.url_index[normalized_url] = item.uuid

        # 添加标题索引
        normalized_title = self._normalize_title(item.title)
        if normalized_title:
            self.title_index[normalized_title] = item.uuid

        # 添加SimHash索引
        if item.simhash:
            simhash = SimHash(hash_bits=self.hash_bits)
            simhash.hash_str = item.simhash
            simhash.hash_value = int(item.simhash, 16)
        else:
            simhash = SimHash(item.content_text, hash_bits=self.hash_bits)

        self.simhash_index.add(item.uuid, simhash)

        # 保存item引用
        self.items[item.uuid] = item

    def remove_from_index(self, item_uuid: str) -> bool:
        """
        从去重索引中移除数据项

        Args:
            item_uuid: 数据项UUID

        Returns:
            是否成功移除
        """
        if item_uuid not in self.items:
            return False

        item = self.items[item_uuid]

        # 移除URL索引
        normalized_url = self._normalize_url(item.source_url)
        if normalized_url and normalized_url in self.url_index:
            del self.url_index[normalized_url]

        # 移除标题索引
        normalized_title = self._normalize_title(item.title)
        if normalized_title and normalized_title in self.title_index:
            del self.title_index[normalized_title]

        # 移除SimHash索引
        self.simhash_index.remove(item_uuid)

        # 移除item引用
        del self.items[item_uuid]

        return True

    def deduplicate_batch(
        self,
        items: List[CleanItem]
    ) -> Tuple[List[CleanItem], List[CleanItem]]:
        """
        批量去重

        Args:
            items: 待去重的数据项列表

        Returns:
            (唯一项列表, 重复项列表)
        """
        unique_items: List[CleanItem] = []
        duplicate_items: List[CleanItem] = []

        logger.info(f"Starting batch deduplication for {len(items)} items")

        for item in items:
            result = self.check(item)

            if result.is_duplicate:
                # 标记为重复项
                item.is_duplicate = True
                item.duplicate_of = result.duplicate_of
                duplicate_items.append(item)
                logger.debug(
                    f"Duplicate item found: {item.uuid} -> {result.duplicate_of} "
                    f"(method={result.method})"
                )
            else:
                # 添加到索引并标记为唯一项
                self.add_to_index(item)
                unique_items.append(item)

        logger.info(
            f"Batch deduplication complete: "
            f"{len(unique_items)} unique, {len(duplicate_items)} duplicates"
        )

        return unique_items, duplicate_items

    def clear_index(self) -> None:
        """清空去重索引"""
        self.url_index.clear()
        self.title_index.clear()
        self.simhash_index.clear()
        self.items.clear()
        logger.info("Deduplicator index cleared")

    def get_index_stats(self) -> Dict[str, int]:
        """
        获取索引统计信息

        Returns:
            索引统计
        """
        return {
            "url_index_size": len(self.url_index),
            "title_index_size": len(self.title_index),
            "simhash_index_size": len(self.simhash_index),
            "total_items": len(self.items),
        }

    def compute_simhash(self, text: str) -> str:
        """
        计算文本的SimHash值

        Args:
            text: 输入文本

        Returns:
            SimHash字符串
        """
        return SimHash(text, hash_bits=self.hash_bits).hash_str


class IncrementalDeduplicator(Deduplicator):
    """
    增量去重器

    继承自Deduplicator，支持从数据库加载已有索引，
    用于增量处理新数据。
    """

    def load_from_items(self, existing_items: List[CleanItem]) -> int:
        """
        从已有数据项加载索引

        Args:
            existing_items: 已有的数据项列表

        Returns:
            加载的项目数量
        """
        count = 0
        for item in existing_items:
            if not item.is_duplicate:
                self.add_to_index(item)
                count += 1

        logger.info(f"Loaded {count} items into deduplication index")
        return count

    def process_new_items(
        self,
        new_items: List[CleanItem]
    ) -> Tuple[List[CleanItem], List[CleanItem]]:
        """
        处理新数据项（增量去重）

        Args:
            new_items: 新数据项列表

        Returns:
            (唯一项列表, 重复项列表)
        """
        return self.deduplicate_batch(new_items)
