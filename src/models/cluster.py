"""
Cluster Pydantic Model

聚类结果模型，定义内容相似度聚类的标准化数据格式。
遵循 interfaces.md 中的契约定义。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class Cluster(BaseModel):
    """
    内容聚类

    相似内容的聚合结果，代表一个话题/主题。

    Attributes:
        id: 聚类唯一ID
        start_time: 聚类最早内容时间
        end_time: 聚类最晚内容时间
        created_at: 聚类创建时间
        item_uuids: 成员 CleanItem UUID 列表
        item_count: 成员数量
        centroid: 簇中心向量
        topic_keywords: 主题关键词
        representative_title: 代表性标题
        source_distribution: 来源分布
        sentiment_distribution: 情感分布
        heat_score: 热度评分
        heat_factors: 热度因子
        report_type: 关联的报告类型
        is_featured: 是否重点报道
        summary_id: 关联的 Summary ID
        change_marker: 变化点标记 (NEW/UP/DOWN/DELTA)
        prev_week_heat: 上周热度（用于对比）

    Examples:
        >>> cluster = Cluster(
        ...     id="cluster-uuid",
        ...     item_uuids=["item1", "item2"],
        ...     item_count=2,
        ...     representative_title="AI技术发展趋势",
        ...     start_time=datetime.now(),
        ...     end_time=datetime.now(),
        ...     heat_score=85.5
        ... )
    """

    # 标识
    id: str = Field(default_factory=lambda: str(uuid4()), description="聚类唯一ID")

    # 时间范围
    start_time: datetime = Field(..., description="聚类最早内容时间")
    end_time: datetime = Field(..., description="聚类最晚内容时间")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="聚类创建时间")

    # 成员
    item_uuids: List[str] = Field(..., description="成员 CleanItem UUID 列表")
    item_count: int = Field(..., ge=1, description="成员数量")

    # 聚类特征
    centroid: Optional[List[float]] = Field(None, description="簇中心向量")
    topic_keywords: List[str] = Field(default_factory=list, description="主题关键词")
    representative_title: str = Field(..., description="代表性标题")

    # 统计信息
    source_distribution: Dict[str, int] = Field(
        default_factory=dict,
        description="来源分布 {source_name: count}"
    )
    sentiment_distribution: Dict[str, int] = Field(
        default_factory=dict,
        description="情感分布 {positive: n, negative: n, neutral: n}"
    )

    # 热度计算
    heat_score: float = Field(..., ge=0.0, description="热度评分")
    heat_factors: Dict[str, float] = Field(
        default_factory=dict,
        description="热度因子 {recency: 0.x, volume: 0.x, source_weight: 0.x}"
    )

    # 报告关联
    report_type: Optional[str] = Field(None, description="关联的报告类型")
    is_featured: bool = Field(default=False, description="是否重点报道")

    # LLM 分析结果（关联 Summary）
    summary_id: Optional[str] = Field(None, description="关联的 Summary ID")

    # 变化点追踪
    change_marker: Optional[str] = Field(
        None,
        description="变化点标记: NEW(新增)/UP(上升)/DOWN(下降)/DELTA(变化)/STABLE(稳定)"
    )
    prev_week_heat: Optional[float] = Field(None, description="上周热度评分")
    heat_change_ratio: Optional[float] = Field(None, description="热度变化比例")

    @field_validator("item_count")
    @classmethod
    def validate_item_count_matches(cls, v: int, info) -> int:
        """验证item_count与item_uuids长度一致"""
        data = info.data
        if "item_uuids" in data and len(data["item_uuids"]) != v:
            raise ValueError("item_count must match len(item_uuids)")
        return v

    @field_validator("change_marker")
    @classmethod
    def validate_change_marker(cls, v: Optional[str]) -> Optional[str]:
        """验证变化点标记值合法"""
        if v is None:
            return v
        valid_markers = {"NEW", "UP", "DOWN", "DELTA", "STABLE"}
        if v not in valid_markers:
            raise ValueError(f"change_marker must be one of {valid_markers}")
        return v

    class Config:
        """Pydantic配置"""
        json_encoders = {datetime: lambda v: v.isoformat()}
        populate_by_name = True
        str_strip_whitespace = True

    def to_storage_dict(self) -> Dict[str, Any]:
        """
        转换为存储字典格式

        Returns:
            适合数据库存储的字典格式
        """
        return {
            "cluster_id": self.id,
            "week": f"{self.start_time.isocalendar()[0]}-W{self.start_time.isocalendar()[1]:02d}",
            "topic_label": self.representative_title,
            "category": self.report_type,
            "item_ids": self.item_uuids,
            "keywords": self.topic_keywords,
            "centroid": self.centroid,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "trend_signal": {
                "heat_score": self.heat_score,
                "factors": self.heat_factors,
                "change_marker": self.change_marker,
                "prev_week_heat": self.prev_week_heat,
                "heat_change_ratio": self.heat_change_ratio
            },
            "source_distribution": self.source_distribution,
            "sentiment_distribution": self.sentiment_distribution,
            "report_type": self.report_type,
            "is_featured": self.is_featured,
            "summary_id": self.summary_id,
        }

    @classmethod
    def from_items(
        cls,
        items: List["CleanItem"],
        cluster_id: Optional[str] = None,
        topic_keywords: Optional[List[str]] = None,
        representative_title: Optional[str] = None,
        centroid: Optional[List[float]] = None,
        heat_score: float = 0.0,
        heat_factors: Optional[Dict[str, float]] = None,
    ) -> "Cluster":
        """
        从CleanItem列表创建Cluster

        Args:
            items: CleanItem列表
            cluster_id: 可选的聚类ID
            topic_keywords: 主题关键词
            representative_title: 代表性标题
            centroid: 簇中心向量
            heat_score: 热度评分
            heat_factors: 热度因子

        Returns:
            Cluster实例
        """
        from src.models.clean_item import CleanItem

        if not items:
            raise ValueError("Cannot create cluster from empty items list")

        # 提取所有UUID
        item_uuids = [item.uuid for item in items]

        # 计算时间范围
        pub_times = [item.published_at for item in items]
        start_time = min(pub_times)
        end_time = max(pub_times)

        # 计算来源分布
        source_dist: Dict[str, int] = {}
        for item in items:
            source_dist[item.source_name] = source_dist.get(item.source_name, 0) + 1

        # 如果没有提供代表性标题，使用第一个item的标题
        if representative_title is None and items:
            representative_title = items[0].title

        return cls(
            id=cluster_id or str(uuid4()),
            start_time=start_time,
            end_time=end_time,
            item_uuids=item_uuids,
            item_count=len(item_uuids),
            centroid=centroid,
            topic_keywords=topic_keywords or [],
            representative_title=representative_title or "Untitled Cluster",
            source_distribution=source_dist,
            heat_score=heat_score,
            heat_factors=heat_factors or {},
        )

    def update_change_marker(
        self,
        prev_week_heat: Optional[float] = None,
        new_threshold: float = 0.8,
        up_threshold: float = 0.3,
        down_threshold: float = -0.3
    ) -> str:
        """
        更新变化点标记

        Args:
            prev_week_heat: 上周热度评分
            new_threshold: 判定为NEW的热度阈值（相对于平均热度）
            up_threshold: 判定为UP的变化比例阈值
            down_threshold: 判定为DOWN的变化比例阈值

        Returns:
            变化点标记字符串
        """
        if prev_week_heat is None or prev_week_heat == 0:
            # 上周无数据，判定为NEW
            self.change_marker = "NEW"
            self.prev_week_heat = prev_week_heat
            self.heat_change_ratio = None
        else:
            # 计算变化比例
            ratio = (self.heat_score - prev_week_heat) / prev_week_heat
            self.prev_week_heat = prev_week_heat
            self.heat_change_ratio = ratio

            if ratio >= up_threshold:
                self.change_marker = "UP"
            elif ratio <= down_threshold:
                self.change_marker = "DOWN"
            elif abs(ratio) >= 0.15:  # 有显著变化但未达到UP/DOWN阈值
                self.change_marker = "DELTA"
            else:
                self.change_marker = "STABLE"

        return self.change_marker
