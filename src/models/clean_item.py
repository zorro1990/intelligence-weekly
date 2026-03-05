"""
CleanItem Pydantic Model

清洗后的数据项模型，定义经过 Data Processor 处理后的标准化数据格式。
遵循 interfaces.md 中的契约定义。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from src.models.raw_item import ContentType


class CleanItem(BaseModel):
    """
    清洗后的数据项

    经过 Data Processor 处理后的标准化数据，包含清洗结果、质量评分、
    去重标记、特征提取和分类标签等信息。

    Attributes:
        uuid: 系统生成的唯一标识符
        title: 清洗后的标题
        content: 原始内容（可能包含HTML）
        content_text: 纯文本内容（已去除HTML）
        content_type: 内容类型枚举
        source_name: 数据源名称
        source_url: 原始URL字符串
        source_weight: 来源权重 (0.0-10.0)
        published_at: 内容发布时间
        collected_at: 数据采集时间
        processed_at: 数据处理时间
        quality_score: 质量评分 (0.0-1.0)
        is_duplicate: 是否为重复项
        duplicate_of: 指向原始项的UUID
        simhash: 内容SimHash指纹
        keywords: 提取的关键词列表
        entities: 命名实体列表
        word_count: 字数统计
        category: 自动分类标签
        tags: 标签列表
        status: 处理状态
        raw_item_uuid: 关联的RawItem UUID
        game_dimensions: 游戏行业五维度分类

    Examples:
        >>> item = CleanItem(
        ...     uuid="550e8400-e29b-41d4-a716-446655440000",
        ...     title="Clean Title",
        ...     content="<p>Content</p>",
        ...     content_text="Content",
        ...     source_name="trendradar",
        ...     source_url="https://example.com/article",
        ...     published_at=datetime.now(),
        ...     quality_score=0.85,
        ...     raw_item_uuid="raw-uuid"
        ... )
    """

    # 唯一标识
    uuid: str = Field(default_factory=lambda: str(uuid4()), description="系统生成的UUID")

    # 内容信息
    title: str = Field(..., min_length=1, max_length=500, description="清洗后的标题")
    content: str = Field(..., description="原始内容（可能包含HTML）")
    content_text: str = Field(..., min_length=1, description="纯文本内容（去HTML）")
    content_type: ContentType = Field(default=ContentType.OTHER, description="内容类型")

    # 来源信息
    source_name: str = Field(..., description="数据源名称，如 trendradar")
    source_url: str = Field(..., description="原始URL字符串")
    source_weight: float = Field(default=1.0, ge=0.0, le=10.0, description="来源权重")

    # 时间信息
    published_at: datetime = Field(..., description="发布时间")
    collected_at: datetime = Field(default_factory=datetime.utcnow, description="采集时间")
    processed_at: datetime = Field(default_factory=datetime.utcnow, description="处理时间")

    # 清洗结果
    quality_score: float = Field(..., ge=0.0, le=1.0, description="质量评分 (0.0-1.0)")
    is_duplicate: bool = Field(default=False, description="是否为重复项")
    duplicate_of: Optional[str] = Field(None, description="重复项的UUID")
    simhash: Optional[str] = Field(None, description="SimHash指纹")

    # 特征提取
    keywords: List[str] = Field(default_factory=list, description="提取的关键词")
    entities: List[Dict[str, Any]] = Field(default_factory=list, description="命名实体")
    word_count: int = Field(..., ge=0, description="字数")

    # 分类标签
    category: Optional[str] = Field(None, description="自动分类")
    tags: List[str] = Field(default_factory=list, description="标签列表")

    # 游戏行业五维度分类
    game_dimensions: Dict[str, Any] = Field(
        default_factory=dict,
        description="游戏行业五维度分类 {competitor: bool, tech: bool, policy: bool, market: bool, sentiment: bool}"
    )

    # 状态追踪
    status: str = Field(default="pending", description="处理状态: pending/clustered/summarized")

    # 关联原始数据
    raw_item_uuid: str = Field(..., description="关联的 RawItem UUID")

    @field_validator("title")
    @classmethod
    def validate_title_not_empty(cls, v: str) -> str:
        """验证标题不为空"""
        if not v or not v.strip():
            raise ValueError("Title cannot be empty")
        return v.strip()

    @field_validator("content_text")
    @classmethod
    def validate_content_text_not_empty(cls, v: str) -> str:
        """验证纯文本内容不为空"""
        if not v or not v.strip():
            raise ValueError("Content text cannot be empty")
        return v.strip()

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        """验证状态值合法"""
        valid_statuses = {"pending", "cleaned", "clustered", "summarized", "failed"}
        if v not in valid_statuses:
            raise ValueError(f"Status must be one of {valid_statuses}")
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
            "item_id": self.uuid,
            "url": self.source_url,
            "title": self.title,
            "content_text": self.content_text,
            "content_hash": self.simhash or "",
            "source": self.source_name,
            "source_weight": self.source_weight,
            "published_at": self.published_at,
            "fetched_at": self.collected_at,
            "lang": "zh",  # 默认中文，可从内容检测
            "category": self.category,
            "status": self.status,
            "quality_score": self.quality_score,
            "is_duplicate": self.is_duplicate,
            "duplicate_of": self.duplicate_of,
            "keywords": self.keywords,
            "entities": self.entities,
            "metadata": {
                "content_type": self.content_type.value,
                "word_count": self.word_count,
                "tags": self.tags,
                "game_dimensions": self.game_dimensions,
                "raw_item_uuid": self.raw_item_uuid,
            },
        }

    @classmethod
    def from_raw_item(
        cls,
        raw_item: "RawItem",
        content_text: str,
        quality_score: float,
        word_count: int,
        **kwargs
    ) -> "CleanItem":
        """
        从RawItem创建CleanItem

        Args:
            raw_item: 原始数据项
            content_text: 清洗后的纯文本内容
            quality_score: 质量评分
            word_count: 字数统计
            **kwargs: 其他可选字段

        Returns:
            CleanItem实例
        """
        from src.models.raw_item import RawItem

        if not isinstance(raw_item, RawItem):
            raise TypeError("raw_item must be an instance of RawItem")

        return cls(
            uuid=str(uuid4()),
            title=raw_item.title.strip(),
            content=raw_item.content,
            content_text=content_text.strip(),
            content_type=raw_item.content_type,
            source_name=raw_item.source_name,
            source_url=str(raw_item.source_url),
            source_weight=raw_item.source_weight,
            published_at=raw_item.published_at,
            collected_at=raw_item.collected_at,
            quality_score=quality_score,
            word_count=word_count,
            raw_item_uuid=raw_item.uuid,
            **kwargs
        )
