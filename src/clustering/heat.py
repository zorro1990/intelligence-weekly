"""
Heat Score Calculator

热度评分计算器，基于多维度因子计算聚类热度。
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np

from src.models.clean_item import CleanItem


@dataclass
class HeatFactors:
    """
    热度因子数据类

    Attributes:
        recency: 时效性因子 (0-1)
        volume: 数量因子 (0-1)
        source_weight: 来源权重因子 (0-1)
        quality: 质量因子 (0-1)
        velocity: 传播速度因子 (0-1)
    """
    recency: float = 0.0
    volume: float = 0.0
    source_weight: float = 0.0
    quality: float = 0.0
    velocity: float = 0.0

    def to_dict(self) -> Dict[str, float]:
        """转换为字典"""
        return {
            "recency": round(self.recency, 3),
            "volume": round(self.volume, 3),
            "source_weight": round(self.source_weight, 3),
            "quality": round(self.quality, 3),
            "velocity": round(self.velocity, 3),
        }


class HeatCalculator:
    """
    热度评分计算器

    基于多维度因子计算聚类热度评分，考虑：
    - 时效性：内容发布时间的远近
    - 数量：聚类内item数量
    - 来源权重：来源的权威性和可信度
    - 质量：内容质量评分
    - 传播速度：单位时间内的内容增长

    Attributes:
        recency_decay_hours: 时效性衰减半衰期（小时）
        max_volume_score: 数量因子最大值对应的item数
        source_weights: 来源权重配置
        weights: 各因子的权重配置

    Examples:
        >>> calculator = HeatCalculator()
        >>> score, factors = calculator.calculate(items, reference_time)
        >>> print(f"Heat Score: {score}, Factors: {factors}")
    """

    # 默认配置
    DEFAULT_RECENCY_DECAY_HOURS = 24.0  # 24小时半衰期
    DEFAULT_MAX_VOLUME = 50  # 50个item达到最大数量分
    DEFAULT_SOURCE_WEIGHTS = {
        "trendradar": 1.5,
        "official": 2.0,
        "rss_reputable": 1.3,
        "rss_normal": 1.0,
        "social_media": 0.8,
        "forum": 0.7,
    }

    # 默认因子权重
    DEFAULT_WEIGHTS = {
        "recency": 0.25,
        "volume": 0.20,
        "source_weight": 0.25,
        "quality": 0.20,
        "velocity": 0.10,
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化热度计算器

        Args:
            config: 配置字典，可包含:
                - recency_decay_hours: 时效性衰减半衰期
                - max_volume_score: 数量因子最大值对应的item数
                - source_weights: 来源权重配置
                - weights: 各因子的权重配置
        """
        self.config = config or {}

        # 时效性参数
        self.recency_decay_hours = self.config.get(
            "recency_decay_hours", self.DEFAULT_RECENCY_DECAY_HOURS
        )

        # 数量因子参数
        self.max_volume_score = self.config.get(
            "max_volume_score", self.DEFAULT_MAX_VOLUME
        )

        # 来源权重
        self.source_weights = self.config.get(
            "source_weights", self.DEFAULT_SOURCE_WEIGHTS.copy()
        )

        # 因子权重（归一化）
        self.weights = self._normalize_weights(
            self.config.get("weights", self.DEFAULT_WEIGHTS.copy())
        )

    def _normalize_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """
        归一化权重

        Args:
            weights: 原始权重

        Returns:
            归一化后的权重
        """
        total = sum(weights.values())
        if total == 0:
            return {k: 0.2 for k in weights}  # 平均分配
        return {k: v / total for k, v in weights.items()}

    def calculate(
        self,
        items: List[CleanItem],
        reference_time: Optional[datetime] = None,
        prev_items: Optional[List[CleanItem]] = None,
    ) -> tuple[float, HeatFactors]:
        """
        计算聚类热度评分

        Args:
            items: 聚类内的CleanItem列表
            reference_time: 参考时间（默认当前时间）
            prev_items: 上周同期的items（用于计算传播速度）

        Returns:
            (heat_score, heat_factors) 热度评分和因子详情
        """
        if not items:
            return 0.0, HeatFactors()

        if reference_time is None:
            reference_time = datetime.utcnow()

        # 计算各因子
        factors = HeatFactors(
            recency=self._calc_recency(items, reference_time),
            volume=self._calc_volume(items),
            source_weight=self._calc_source_weight(items),
            quality=self._calc_quality(items),
            velocity=self._calc_velocity(items, prev_items, reference_time),
        )

        # 计算加权总分
        heat_score = (
            factors.recency * self.weights["recency"] +
            factors.volume * self.weights["volume"] +
            factors.source_weight * self.weights["source_weight"] +
            factors.quality * self.weights["quality"] +
            factors.velocity * self.weights["velocity"]
        )

        # 归一化到0-100
        heat_score = min(100.0, max(0.0, heat_score * 100))

        return round(heat_score, 2), factors

    def _calc_recency(
        self,
        items: List[CleanItem],
        reference_time: datetime
    ) -> float:
        """
        计算时效性因子

        基于item发布时间与参考时间的差距，使用指数衰减。
        越新的内容分数越高。

        Args:
            items: CleanItem列表
            reference_time: 参考时间

        Returns:
            时效性因子 (0-1)
        """
        if not items:
            return 0.0

        # 计算平均时间差（小时）
        time_diffs = []
        for item in items:
            diff = (reference_time - item.published_at).total_seconds() / 3600
            time_diffs.append(max(0, diff))

        avg_diff = np.mean(time_diffs)

        # 指数衰减: score = exp(-diff / half_life)
        score = math.exp(-avg_diff / self.recency_decay_hours)

        return min(1.0, max(0.0, score))

    def _calc_volume(self, items: List[CleanItem]) -> float:
        """
        计算数量因子

        使用对数函数平滑增长，避免数量过多导致分数过高。

        Args:
            items: CleanItem列表

        Returns:
            数量因子 (0-1)
        """
        if not items:
            return 0.0

        n = len(items)

        # 对数增长: score = log(1 + n) / log(1 + max)
        score = math.log(1 + n) / math.log(1 + self.max_volume_score)

        return min(1.0, max(0.0, score))

    def _calc_source_weight(self, items: List[CleanItem]) -> float:
        """
        计算来源权重因子

        基于item来源的权重计算加权平均。

        Args:
            items: CleanItem列表

        Returns:
            来源权重因子 (0-1)
        """
        if not items:
            return 0.0

        weights = []
        for item in items:
            # 使用item的source_weight或查找配置
            source_weight = item.source_weight
            if source_weight <= 0:
                source_weight = self.source_weights.get(item.source_name, 1.0)
            weights.append(source_weight)

        # 计算加权平均，归一化到0-1（假设最大权重为10）
        avg_weight = np.mean(weights)
        score = avg_weight / 10.0

        return min(1.0, max(0.0, score))

    def _calc_quality(self, items: List[CleanItem]) -> float:
        """
        计算质量因子

        基于item的质量评分计算平均。

        Args:
            items: CleanItem列表

        Returns:
            质量因子 (0-1)
        """
        if not items:
            return 0.0

        scores = [item.quality_score for item in items]
        avg_score = np.mean(scores)

        return min(1.0, max(0.0, avg_score))

    def _calc_velocity(
        self,
        items: List[CleanItem],
        prev_items: Optional[List[CleanItem]],
        reference_time: datetime
    ) -> float:
        """
        计算传播速度因子

        比较当前周期与上一周期的item数量变化。

        Args:
            items: 当前周期CleanItem列表
            prev_items: 上一周期CleanItem列表
            reference_time: 参考时间

        Returns:
            传播速度因子 (0-1)
        """
        if prev_items is None or len(prev_items) == 0:
            # 无历史数据，基于当前数量估算
            if len(items) >= 5:
                return 0.5  # 中等速度
            return 0.3

        current_count = len(items)
        prev_count = len(prev_items)

        if prev_count == 0:
            return 0.8 if current_count > 0 else 0.0

        # 计算增长率
        growth_rate = (current_count - prev_count) / prev_count

        # 将增长率映射到0-1分数
        # 增长100%以上得满分，下降50%以上得0分
        if growth_rate >= 1.0:
            score = 1.0
        elif growth_rate <= -0.5:
            score = 0.0
        else:
            score = (growth_rate + 0.5) / 1.5

        return min(1.0, max(0.0, score))

    def compare_with_previous(
        self,
        current_items: List[CleanItem],
        prev_items: List[CleanItem],
        reference_time: Optional[datetime] = None,
        prev_reference_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        与上周热度对比

        Args:
            current_items: 当前周期items
            prev_items: 上一周期items
            reference_time: 当前参考时间
            prev_reference_time: 上一周期参考时间

        Returns:
            对比结果字典
        """
        if reference_time is None:
            reference_time = datetime.utcnow()
        if prev_reference_time is None:
            prev_reference_time = reference_time - timedelta(days=7)

        # 计算当前热度
        current_score, current_factors = self.calculate(
            current_items, reference_time, prev_items
        )

        # 计算上周热度
        prev_score, prev_factors = self.calculate(
            prev_items, prev_reference_time, None
        )

        # 计算变化
        if prev_score > 0:
            change_ratio = (current_score - prev_score) / prev_score
        else:
            change_ratio = 1.0 if current_score > 0 else 0.0

        # 确定变化标记
        if prev_score == 0 and current_score > 0:
            change_marker = "NEW"
        elif change_ratio >= 0.3:
            change_marker = "UP"
        elif change_ratio <= -0.3:
            change_marker = "DOWN"
        elif abs(change_ratio) >= 0.15:
            change_marker = "DELTA"
        else:
            change_marker = "STABLE"

        return {
            "current_score": current_score,
            "prev_score": prev_score,
            "change_ratio": round(change_ratio, 3),
            "change_marker": change_marker,
            "current_factors": current_factors.to_dict(),
            "prev_factors": prev_factors.to_dict(),
        }

    def get_source_distribution(self, items: List[CleanItem]) -> Dict[str, int]:
        """
        获取来源分布统计

        Args:
            items: CleanItem列表

        Returns:
            来源分布字典
        """
        distribution = {}
        for item in items:
            source = item.source_name
            distribution[source] = distribution.get(source, 0) + 1
        return distribution

    def get_temporal_distribution(
        self,
        items: List[CleanItem],
        bins: int = 7
    ) -> Dict[str, int]:
        """
        获取时间分布统计

        Args:
            items: CleanItem列表
            bins: 时间分箱数量

        Returns:
            时间分布字典
        """
        if not items:
            return {}

        # 获取时间范围
        times = [item.published_at for item in items]
        min_time = min(times)
        max_time = max(times)

        # 计算时间间隔
        time_range = (max_time - min_time).total_seconds()
        if time_range == 0:
            return {min_time.strftime("%Y-%m-%d"): len(items)}

        bin_size = time_range / bins

        # 分箱统计
        distribution = {}
        for item in items:
            bin_idx = int((item.published_at - min_time).total_seconds() / bin_size)
            bin_idx = min(bin_idx, bins - 1)  # 确保不越界

            # 使用日期作为key
            date_key = (min_time + timedelta(seconds=bin_idx * bin_size)).strftime("%Y-%m-%d")
            distribution[date_key] = distribution.get(date_key, 0) + 1

        return distribution
