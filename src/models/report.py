"""
Report Pydantic Model

情报报告模型，定义最终生成的报告实体。
遵循 interfaces.md 中的契约定义。
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class ReportType(str, Enum):
    """报告类型枚举"""
    DAILY = "daily"
    WEEKLY = "weekly"
    TOPIC = "topic"


class ReportStatus(str, Enum):
    """报告状态枚举"""
    PENDING = "pending"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class ReportSection(BaseModel):
    """
    报告章节

    报告中的一个章节，包含标题、内容和元数据。
    """
    id: str = Field(default_factory=lambda: str(uuid4()), description="章节唯一ID")
    title: str = Field(..., description="章节标题")
    section_type: str = Field(..., description="章节类型: overview, hot_topics, competitor_analysis, etc.")
    content: Dict[str, Any] = Field(default_factory=dict, description="章节内容")
    order: int = Field(default=0, description="章节顺序")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="章节元数据")


class Report(BaseModel):
    """
    情报报告

    最终生成的报告实体，包含完整的报告内容和元数据。

    Examples:
        >>> report = Report(
        ...     id="550e8400-e29b-41d4-a716-446655440000",
        ...     report_type=ReportType.WEEKLY,
        ...     start_date=datetime.now(),
        ...     end_date=datetime.now(),
        ...     title="情报周报 - 2024年第9周"
        ... )
    """

    # 标识
    id: str = Field(default_factory=lambda: str(uuid4()), description="报告唯一ID")
    report_type: ReportType = Field(..., description="报告类型")

    # 时间范围
    start_date: datetime = Field(..., description="报告覆盖开始时间")
    end_date: datetime = Field(..., description="报告覆盖结束时间")
    generated_at: datetime = Field(default_factory=datetime.utcnow, description="报告生成时间")

    # 内容
    title: str = Field(..., description="报告标题")
    subtitle: Optional[str] = Field(None, description="副标题")

    # 统计概览
    statistics: Dict[str, Any] = Field(
        default_factory=dict,
        description="统计信息 {total_items: n, total_clusters: n, sources: [...]}"
    )

    # 报告结构
    sections: List[ReportSection] = Field(
        default_factory=list,
        description="报告章节列表"
    )
    featured_clusters: List[str] = Field(
        default_factory=list,
        description="重点聚类ID列表"
    )

    # 输出文件
    markdown_path: Optional[str] = Field(None, description="Markdown文件路径")
    html_path: Optional[str] = Field(None, description="HTML文件路径")

    # 状态
    status: ReportStatus = Field(default=ReportStatus.PENDING)
    error_message: Optional[str] = Field(None, description="错误信息")

    # 元数据
    config_snapshot: Dict[str, Any] = Field(
        default_factory=dict,
        description="生成时的配置快照"
    )

    class Config:
        """Pydantic配置"""
        json_encoders = {datetime: lambda v: v.isoformat()}
        populate_by_name = True


class DimensionTag(BaseModel):
    """
    维度标签

    用于对报告内容进行分类的彩色标签。
    """
    name: str = Field(..., description="标签名称")
    color: str = Field(..., description="标签颜色代码")
    bg_color: str = Field(..., description="背景颜色代码")
    description: Optional[str] = Field(None, description="标签描述")


# 预定义的维度标签
DIMENSION_TAGS = {
    "competitor": DimensionTag(
        name="竞品",
        color="#ef4444",  # red-500
        bg_color="rgba(239, 68, 68, 0.15)",
        description="竞品动态"
    ),
    "technology": DimensionTag(
        name="技术",
        color="#3b82f6",  # blue-500
        bg_color="rgba(59, 130, 246, 0.15)",
        description="技术趋势"
    ),
    "policy": DimensionTag(
        name="政策",
        color="#eab308",  # yellow-500
        bg_color="rgba(234, 179, 8, 0.15)",
        description="政策法规"
    ),
    "market": DimensionTag(
        name="市场",
        color="#22c55e",  # green-500
        bg_color="rgba(34, 197, 94, 0.15)",
        description="市场动态"
    ),
    "sentiment": DimensionTag(
        name="舆情",
        color="#a855f7",  # purple-500
        bg_color="rgba(168, 85, 247, 0.15)",
        description="舆情监测"
    ),
}


class EvidenceItem(BaseModel):
    """
    证据项

    报告中的证据链条目，包含来源和引用信息。
    """
    id: str = Field(default_factory=lambda: str(uuid4()), description="证据ID")
    title: str = Field(..., description="证据标题")
    source_name: str = Field(..., description="来源名称")
    source_url: str = Field(..., description="来源URL")
    published_at: datetime = Field(..., description="发布时间")
    excerpt: Optional[str] = Field(None, description="引用片段")
    relevance_score: float = Field(default=1.0, ge=0.0, le=1.0, description="相关度评分")


class ReportItem(BaseModel):
    """
    报告条目

    报告中展示的具体情报条目。
    """
    id: str = Field(default_factory=lambda: str(uuid4()), description="条目ID")
    cluster_id: str = Field(..., description="关联的聚类ID")
    title: str = Field(..., description="条目标题")
    summary: str = Field(..., description="摘要内容")
    dimensions: List[str] = Field(default_factory=list, description="维度标签列表")
    urgency_level: str = Field(default="normal", description="紧急程度: low/normal/high/urgent")
    heat_score: float = Field(default=0.0, ge=0.0, description="热度评分")
    evidence_items: List[EvidenceItem] = Field(default_factory=list, description="证据链")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="附加元数据")
