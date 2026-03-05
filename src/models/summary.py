"""
Summary Pydantic Model

LLM 分析摘要模型，定义对聚类内容的智能分析结果。
遵循 interfaces.md 中的契约定义。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class Evidence(BaseModel):
    """
    证据项

    支持LLM分析结论的具体证据，引用原始数据项。
    """
    item_id: str = Field(..., description="引用的 CleanItem UUID")
    quote: str = Field(..., description="引用片段")
    relevance: float = Field(..., ge=0.0, le=1.0, description="相关度分数")

    @field_validator("item_id")
    @classmethod
    def validate_item_id_not_empty(cls, v: str) -> str:
        """验证item_id不为空"""
        if not v or not v.strip():
            raise ValueError("item_id cannot be empty")
        return v.strip()


class Insight(BaseModel):
    """
    洞察项

    LLM提取的关键洞察，包含类型、内容和重要性。
    """
    type: str = Field(
        ...,
        pattern="^(trend|opportunity|risk|competitor|product|market|other)$",
        description="洞察类型"
    )
    content: str = Field(..., min_length=1, max_length=500, description="洞察内容")
    importance: str = Field(
        default="medium",
        pattern="^(low|medium|high|critical)$",
        description="重要性级别"
    )


class Summary(BaseModel):
    """
    LLM 分析摘要

    对聚类内容的智能分析结果，包含摘要、情感分析和洞察提取。

    Examples:
        >>> summary = Summary(
        ...     id="550e8400-e29b-41d4-a716-446655440000",
        ...     cluster_id="cluster-123",
        ...     short_summary="某游戏公司发布新游预告",
        ...     detailed_summary="详细描述新游特色和玩家反应...",
        ...     overall_sentiment="positive",
        ...     sentiment_score=0.7,
        ...     sentiment_confidence=0.85,
        ...     llm_model="gpt-4o",
        ...     tokens_used=1500,
        ...     processing_time_ms=2500
        ... )
    """

    # 标识
    id: str = Field(default_factory=lambda: str(uuid4()), description="摘要唯一ID")
    cluster_id: str = Field(..., description="关联的 Cluster ID")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="创建时间")

    # 内容摘要
    short_summary: str = Field(
        ...,
        max_length=200,
        description="一句话摘要（50字以内）"
    )
    detailed_summary: str = Field(
        ...,
        max_length=2000,
        description="详细摘要（500字以内）"
    )
    key_points: List[str] = Field(
        default_factory=list,
        max_length=10,
        description="关键要点列表"
    )

    # 结构化内容（周报格式）
    what_changed: str = Field(
        default="",
        max_length=1000,
        description="发生了什么变化"
    )
    why_it_matters: str = Field(
        default="",
        max_length=1000,
        description="为什么重要"
    )
    actions: List[str] = Field(
        default_factory=list,
        max_length=5,
        description="建议行动"
    )
    evidence: List[Evidence] = Field(
        default_factory=list,
        description="支撑证据列表"
    )

    # 情感分析
    overall_sentiment: str = Field(
        ...,
        pattern="^(positive|negative|neutral|mixed)$",
        description="整体情感倾向"
    )
    sentiment_score: float = Field(..., ge=-1.0, le=1.0, description="情感分数")
    sentiment_confidence: float = Field(..., ge=0.0, le=1.0, description="置信度")

    # 洞察提取
    insights: List[Insight] = Field(
        default_factory=list,
        description="洞察列表"
    )

    # 竞品相关
    mentioned_competitors: List[str] = Field(
        default_factory=list,
        description="提及的竞品名称"
    )
    mentioned_products: List[str] = Field(
        default_factory=list,
        description="提及的产品/游戏名称"
    )

    # 分类标签
    topic_category: Optional[str] = Field(None, description="主题分类")
    urgency_level: str = Field(
        default="normal",
        pattern="^(low|normal|high|urgent)$",
        description="紧急程度"
    )

    # 元数据
    llm_model: str = Field(..., description="使用的LLM模型")
    tokens_used: int = Field(..., ge=0, description="消耗的token数")
    prompt_tokens: int = Field(default=0, ge=0, description="提示词token数")
    completion_tokens: int = Field(default=0, ge=0, description="生成token数")
    processing_time_ms: int = Field(..., ge=0, description="处理耗时")
    raw_response: Optional[str] = Field(None, description="原始LLM响应（调试用）")

    @field_validator("short_summary")
    @classmethod
    def validate_short_summary(cls, v: str) -> str:
        """验证短摘要不为空且长度合适"""
        if not v or not v.strip():
            raise ValueError("short_summary cannot be empty")
        return v.strip()

    @field_validator("detailed_summary")
    @classmethod
    def validate_detailed_summary(cls, v: str) -> str:
        """验证详细摘要不为空"""
        if not v or not v.strip():
            raise ValueError("detailed_summary cannot be empty")
        return v.strip()

    def validate_evidence(self, valid_item_ids: set) -> List[str]:
        """
        验证evidence中的item_id是否有效

        Args:
            valid_item_ids: 有效的item_id集合

        Returns:
            无效item_id列表
        """
        invalid_ids = []
        for ev in self.evidence:
            if ev.item_id not in valid_item_ids:
                invalid_ids.append(ev.item_id)
        return invalid_ids

    def to_report_section(self) -> Dict[str, Any]:
        """
        转换为报告章节格式

        Returns:
            报告章节字典
        """
        return {
            "summary": self.short_summary,
            "what_changed": self.what_changed or self.detailed_summary,
            "why_it_matters": self.why_it_matters,
            "actions": self.actions,
            "sentiment": {
                "overall": self.overall_sentiment,
                "score": self.sentiment_score,
                "confidence": self.sentiment_confidence
            },
            "insights": [insight.model_dump() for insight in self.insights],
            "competitors": self.mentioned_competitors,
            "products": self.mentioned_products,
            "urgency": self.urgency_level,
            "evidence_count": len(self.evidence)
        }

    class Config:
        """Pydantic配置"""
        json_encoders = {datetime: lambda v: v.isoformat()}
        populate_by_name = True
        str_strip_whitespace = True
