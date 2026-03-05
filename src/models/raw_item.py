"""
RawItem Pydantic Model

原始数据项模型，定义从数据源读取的统一数据格式。
遵循 interfaces.md 中的契约定义。
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ContentType(str, Enum):
    """内容类型枚举"""
    NEWS = "news"
    BLOG = "blog"
    SOCIAL = "social"
    FORUM = "forum"
    VIDEO = "video"
    REPORT = "report"
    OTHER = "other"


class RawItem(BaseModel):
    """
    原始数据项

    从数据源读取的原始格式，包含最完整的信息。
    这是整个系统的数据入口标准格式。

    Examples:
        >>> item = RawItem(
        ...     uuid="550e8400-e29b-41d4-a716-446655440000",
        ...     title="Example Title",
        ...     content="Example content",
        ...     source_name="trendradar",
        ...     source_url="https://example.com/article",
        ...     published_at=datetime.now()
        ... )
    """

    # 唯一标识
    id: Optional[str] = Field(None, description="数据源提供的唯一ID")
    uuid: str = Field(default_factory=lambda: str(uuid4()), description="系统生成的UUID")

    # 内容信息
    title: str = Field(..., min_length=1, max_length=500, description="标题")
    content: str = Field(default="", description="正文内容（HTML或纯文本）")
    content_type: ContentType = Field(default=ContentType.OTHER, description="内容类型")

    # 来源信息
    source_name: str = Field(..., description="数据源名称，如 trendradar")
    source_url: HttpUrl = Field(..., description="原始URL")
    source_weight: float = Field(default=1.0, ge=0.0, le=10.0, description="来源权重")

    # 时间信息
    published_at: datetime = Field(..., description="发布时间")
    collected_at: datetime = Field(default_factory=datetime.utcnow, description="采集时间")

    # 元数据
    author: Optional[str] = Field(None, description="作者")
    tags: List[str] = Field(default_factory=list, description="标签列表")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="原始元数据")

    # 媒体资源
    images: List[HttpUrl] = Field(default_factory=list, description="图片URL列表")
    videos: List[HttpUrl] = Field(default_factory=list, description="视频URL列表")

    # 原始数据保留
    raw_data: Optional[Dict[str, Any]] = Field(None, description="原始数据备份")

    @field_validator("title")
    @classmethod
    def validate_title_not_empty(cls, v: str) -> str:
        """验证标题不为空"""
        if not v or not v.strip():
            raise ValueError("Title cannot be empty")
        return v.strip()

    class Config:
        """Pydantic配置"""
        json_encoders = {datetime: lambda v: v.isoformat()}
        populate_by_name = True
        str_strip_whitespace = True


class NewsRawItem(RawItem):
    """
    热榜数据项

    从 TrendRadar 热榜库读取的数据，包含排名信息。
    """

    platform_id: str = Field(..., description="平台ID，如 zhihu, weibo")
    rank: Optional[int] = Field(None, description="排名")
    mobile_url: Optional[str] = Field(None, description="移动端URL")
    crawl_count: int = Field(default=1, description="抓取次数")

    def __init__(self, **data: Any):
        """初始化时设置内容类型为 NEWS"""
        data["content_type"] = ContentType.NEWS
        super().__init__(**data)


class RSSRawItem(RawItem):
    """
    RSS数据项

    从 TrendRadar RSS库读取的数据，包含摘要和作者信息。
    """

    feed_id: str = Field(..., description="Feed ID")
    summary: Optional[str] = Field(None, description="摘要")
    author: Optional[str] = Field(None, description="作者")
    crawl_count: int = Field(default=1, description="抓取次数")

    def __init__(self, **data: Any):
        """初始化时设置内容类型为 BLOG"""
        data["content_type"] = ContentType.BLOG
        # RSS 的 summary 映射到 content
        if "summary" in data and not data.get("content"):
            data["content"] = data["summary"]
        super().__init__(**data)
