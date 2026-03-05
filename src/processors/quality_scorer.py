"""
质量评分器模块

实现内容质量评分功能，包括内容长度评分、来源权重、时效性评分等。
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, Optional

from src.models.raw_item import RawItem

logger = logging.getLogger(__name__)


class QualityScorer:
    """
    质量评分器

    基于多维度指标计算内容质量评分，包括：
    - 内容长度评分：基于字数
    - 来源权重：数据源可信度
    - 时效性评分：内容新鲜度
    - 内容完整性：字段完整度

    最终评分范围：0.0 - 1.0

    Attributes:
        min_quality_score: 最低质量阈值
        content_weight: 内容长度权重
        source_weight_factor: 来源权重因子
        freshness_weight: 时效性权重
        completeness_weight: 完整性权重

    Examples:
        >>> scorer = QualityScorer(min_quality_score=0.3)
        >>> score = scorer.calculate(raw_item, word_count=500)
        >>> print(f"Quality score: {score:.2f}")
    """

    # 内容长度评分标准
    CONTENT_LENGTH_THRESHOLDS = {
        "excellent": 2000,   # 优秀：2000字以上
        "good": 1000,        # 良好：1000-2000字
        "average": 500,      # 一般：500-1000字
        "poor": 200,         # 较差：200-500字
        "bad": 100,          # 差：100-200字
    }

    # 来源权重映射
    SOURCE_WEIGHTS = {
        "trendradar": 1.0,      # 热榜数据源
        "rss_official": 1.0,    # 官方RSS
        "rss_blog": 0.8,        # 博客RSS
        "weibo": 0.7,           # 社交媒体
        "zhihu": 0.8,           # 问答社区
        "bilibili": 0.7,        # 视频平台
        "default": 0.5,         # 默认权重
    }

    # 时效性评分时间窗口（天）
    FRESHNESS_WINDOWS = {
        "very_fresh": 1,      # 1天内：非常新鲜
        "fresh": 3,           # 3天内：新鲜
        "recent": 7,          # 7天内：近期
        "old": 30,            # 30天内：较旧
    }

    def __init__(
        self,
        min_quality_score: float = 0.3,
        content_weight: float = 0.35,
        source_weight_factor: float = 0.25,
        freshness_weight: float = 0.25,
        completeness_weight: float = 0.15
    ):
        """
        初始化质量评分器

        Args:
            min_quality_score: 最低质量阈值 (0.0-1.0)
            content_weight: 内容长度权重
            source_weight_factor: 来源权重因子
            freshness_weight: 时效性权重
            completeness_weight: 完整性权重
        """
        self.min_quality_score = min_quality_score
        self.content_weight = content_weight
        self.source_weight_factor = source_weight_factor
        self.freshness_weight = freshness_weight
        self.completeness_weight = completeness_weight

        # 验证权重和为1
        total_weight = content_weight + source_weight_factor + freshness_weight + completeness_weight
        if abs(total_weight - 1.0) > 0.001:
            logger.warning(f"Quality score weights sum to {total_weight}, expected 1.0")

        logger.info(
            f"QualityScorer initialized with min_score={min_quality_score}, "
            f"weights=(content={content_weight}, source={source_weight_factor}, "
            f"freshness={freshness_weight}, completeness={completeness_weight})"
        )

    def calculate(self, raw_item: RawItem, word_count: int) -> float:
        """
        计算内容质量评分

        Args:
            raw_item: 原始数据项
            word_count: 字数统计

        Returns:
            质量评分 (0.0-1.0)
        """
        # 计算各维度评分
        content_score = self._score_content_length(word_count)
        source_score = self._score_source(raw_item)
        freshness_score = self._score_freshness(raw_item.published_at)
        completeness_score = self._score_completeness(raw_item)

        # 加权计算总分
        total_score = (
            content_score * self.content_weight +
            source_score * self.source_weight_factor +
            freshness_score * self.freshness_weight +
            completeness_score * self.completeness_weight
        )

        # 确保在0-1范围内
        total_score = max(0.0, min(1.0, total_score))

        logger.debug(
            f"Quality score for {raw_item.uuid}: "
            f"total={total_score:.3f}, "
            f"content={content_score:.3f}, "
            f"source={source_score:.3f}, "
            f"freshness={freshness_score:.3f}, "
            f"completeness={completeness_score:.3f}"
        )

        return round(total_score, 3)

    def _score_content_length(self, word_count: int) -> float:
        """
        基于字数计算内容长度评分

        评分标准：
        - 2000字以上：1.0（优秀）
        - 1000-2000字：0.85（良好）
        - 500-1000字：0.7（一般）
        - 200-500字：0.5（较差）
        - 100-200字：0.3（差）
        - 100字以下：0.1（很差）

        Args:
            word_count: 字数

        Returns:
            内容长度评分 (0.0-1.0)
        """
        if word_count >= self.CONTENT_LENGTH_THRESHOLDS["excellent"]:
            return 1.0
        elif word_count >= self.CONTENT_LENGTH_THRESHOLDS["good"]:
            return 0.85
        elif word_count >= self.CONTENT_LENGTH_THRESHOLDS["average"]:
            return 0.7
        elif word_count >= self.CONTENT_LENGTH_THRESHOLDS["poor"]:
            return 0.5
        elif word_count >= self.CONTENT_LENGTH_THRESHOLDS["bad"]:
            return 0.3
        else:
            return 0.1

    def _score_source(self, raw_item: RawItem) -> float:
        """
        基于来源计算评分

        Args:
            raw_item: 原始数据项

        Returns:
            来源评分 (0.0-1.0)
        """
        source_name = raw_item.source_name.lower()

        # 查找匹配的源权重
        base_weight = self.SOURCE_WEIGHTS.get("default")
        for key, weight in self.SOURCE_WEIGHTS.items():
            if key in source_name:
                base_weight = weight
                break

        # 结合配置的源权重
        combined_weight = (base_weight + raw_item.source_weight / 10.0) / 2

        return min(1.0, combined_weight)

    def _score_freshness(self, published_at: datetime) -> float:
        """
        基于发布时间计算时效性评分

        评分标准：
        - 1天内：1.0（非常新鲜）
        - 3天内：0.9（新鲜）
        - 7天内：0.75（近期）
        - 30天内：0.5（较旧）
        - 超过30天：0.3（过时）

        Args:
            published_at: 发布时间

        Returns:
            时效性评分 (0.0-1.0)
        """
        now = datetime.utcnow()

        # 处理未来时间（可能是时区问题）
        if published_at > now:
            return 0.8

        age = now - published_at

        if age <= timedelta(days=self.FRESHNESS_WINDOWS["very_fresh"]):
            return 1.0
        elif age <= timedelta(days=self.FRESHNESS_WINDOWS["fresh"]):
            return 0.9
        elif age <= timedelta(days=self.FRESHNESS_WINDOWS["recent"]):
            return 0.75
        elif age <= timedelta(days=self.FRESHNESS_WINDOWS["old"]):
            return 0.5
        else:
            # 超过30天，随时间递减
            days_old = age.days
            return max(0.1, 0.5 - (days_old - 30) * 0.01)

    def _score_completeness(self, raw_item: RawItem) -> float:
        """
        基于字段完整度计算评分

        检查以下字段：
        - 标题：必需
        - 内容：必需
        - 作者：可选
        - 标签：可选
        - 图片：可选

        Args:
            raw_item: 原始数据项

        Returns:
            完整性评分 (0.0-1.0)
        """
        score = 0.0
        total_fields = 5

        # 必需字段
        if raw_item.title and raw_item.title.strip():
            score += 2  # 标题权重更高
        if raw_item.content and raw_item.content.strip():
            score += 2  # 内容权重更高

        # 可选字段
        if raw_item.author and raw_item.author.strip():
            score += 0.5
        if raw_item.tags:
            score += 0.5

        return min(1.0, score / total_fields)

    def is_quality_acceptable(self, score: float) -> bool:
        """
        判断质量评分是否可接受

        Args:
            score: 质量评分

        Returns:
            是否可接受
        """
        return score >= self.min_quality_score

    def get_score_breakdown(
        self,
        raw_item: RawItem,
        word_count: int
    ) -> Dict[str, float]:
        """
        获取评分详细分解

        Args:
            raw_item: 原始数据项
            word_count: 字数

        Returns:
            各维度评分详情
        """
        content_score = self._score_content_length(word_count)
        source_score = self._score_source(raw_item)
        freshness_score = self._score_freshness(raw_item.published_at)
        completeness_score = self._score_completeness(raw_item)

        total_score = (
            content_score * self.content_weight +
            source_score * self.source_weight_factor +
            freshness_score * self.freshness_weight +
            completeness_score * self.completeness_weight
        )

        return {
            "total": round(total_score, 3),
            "content_length": round(content_score, 3),
            "source": round(source_score, 3),
            "freshness": round(freshness_score, 3),
            "completeness": round(completeness_score, 3),
        }
