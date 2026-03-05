"""
SQLAlchemy ORM 模型定义

对应 Pydantic 模型的数据库存储层实现
支持 SQLite 3.38+ 原生 JSON 字段
"""

import json
from datetime import datetime
from typing import Optional, List, Dict, Any, TYPE_CHECKING
from enum import Enum as PyEnum

from sqlalchemy import (
    create_engine,
    Column,
    String,
    Text,
    DateTime,
    Float,
    Boolean,
    Integer,
    ForeignKey,
    Index,
    event,
)
from sqlalchemy.orm import declarative_base, relationship, Session
from sqlalchemy.sql import func

# 处理 SQLite 的 JSON 支持
try:
    from sqlalchemy.dialects.sqlite import JSON
except ImportError:
    # 兼容旧版本 SQLAlchemy
    from sqlalchemy.types import TypeDecorator, Text as TextType

    class JSON(TypeDecorator):
        """SQLite JSON 类型装饰器"""
        impl = TextType

        def process_bind_param(self, value, dialect):
            if value is None:
                return None
            return json.dumps(value, ensure_ascii=False)

        def process_result_value(self, value, dialect):
            if value is None:
                return None
            return json.loads(value)


Base = declarative_base()


# ============================================
# 枚举类型定义
# ============================================

class ItemStatus(str, PyEnum):
    """条目处理状态"""
    PENDING = "pending"           # 待处理
    CLEANED = "cleaned"           # 已清洗
    CLUSTERED = "clustered"       # 已聚类
    SUMMARIZED = "summarized"     # 已摘要
    FAILED = "failed"             # 处理失败


class ReportType(str, PyEnum):
    """报告类型"""
    DAILY = "daily"               # 日报
    WEEKLY = "weekly"             # 周报
    TOPIC = "topic"               # 专题报告


class ReportStatus(str, PyEnum):
    """报告状态"""
    PENDING = "pending"           # 待生成
    GENERATING = "generating"     # 生成中
    COMPLETED = "completed"       # 已完成
    FAILED = "failed"             # 失败


class UrgencyLevel(str, PyEnum):
    """紧急程度"""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class Sentiment(str, PyEnum):
    """情感倾向"""
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"
    MIXED = "mixed"


# ============================================
# ORM 模型定义
# ============================================

class Item(Base):
    """
    数据条目表 (items)

    存储原始采集和清洗后的数据条目，是系统的核心数据表。
    支持全文搜索（通过 FTS5 虚拟表 items_fts）。
    """
    __tablename__ = "items"

    # 主键
    item_id = Column(String(36), primary_key=True, nullable=False, comment="系统生成的UUID")

    # 内容信息
    url = Column(Text, nullable=False, comment="原始URL")
    title = Column(Text, nullable=False, comment="标题")
    content_text = Column(Text, nullable=False, comment="纯文本内容（去HTML）")
    content_hash = Column(String(64), nullable=False, comment="内容SimHash指纹（用于去重）")

    # 来源信息
    source = Column(String(100), nullable=False, comment="数据源名称（如 trendradar, rss）")
    source_weight = Column(Float, default=1.0, comment="来源权重 (0.0-10.0)")

    # 时间信息
    published_at = Column(DateTime, nullable=False, comment="内容发布时间")
    fetched_at = Column(DateTime, default=func.current_timestamp(), comment="系统采集时间")

    # 语言和分类
    lang = Column(String(10), default="zh", comment="语言代码 (zh/en/ja/ko)")
    category = Column(String(100), comment="自动分类标签")

    # 处理状态
    status = Column(String(20), default=ItemStatus.PENDING.value,
                   comment="处理状态: pending/clustered/summarized/failed")

    # 质量评分
    quality_score = Column(Float, default=0.0, comment="质量评分 (0.0-1.0)")

    # 去重标记
    is_duplicate = Column(Boolean, default=False, comment="是否为重复项")
    duplicate_of = Column(String(36), comment="指向原始项的item_id")

    # 特征提取结果 (JSON)
    keywords = Column(JSON, comment="关键词列表 [\"word1\", \"word2\"]")
    entities = Column(JSON, comment="命名实体 [{\"type\": \"ORG\", \"name\": \"...\"}]")
    embedding = Column(JSON, comment="向量表示（用于聚类）")

    # 元数据 (JSON)
    extra_metadata = Column(JSON, default=dict, comment="原始数据的额外信息")

    # 原始数据备份
    raw_data = Column(JSON, comment="原始数据备份")

    # 更新时间
    updated_at = Column(DateTime, default=func.current_timestamp(),
                       onupdate=func.current_timestamp(), comment="最后更新时间")

    # 索引定义
    __table_args__ = (
        Index("idx_items_published_at", "published_at"),
        Index("idx_items_fetched_at", "fetched_at"),
        Index("idx_items_source", "source"),
        Index("idx_items_status", "status"),
        Index("idx_items_category", "category"),
        Index("idx_items_content_hash", "content_hash"),
        Index("idx_items_lang", "lang"),
        Index("idx_items_time_status", "published_at", "status"),
        Index("idx_items_cat_time", "category", "published_at"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "item_id": self.item_id,
            "url": self.url,
            "title": self.title,
            "content_text": self.content_text,
            "content_hash": self.content_hash,
            "source": self.source,
            "source_weight": self.source_weight,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
            "lang": self.lang,
            "category": self.category,
            "status": self.status,
            "quality_score": self.quality_score,
            "is_duplicate": self.is_duplicate,
            "duplicate_of": self.duplicate_of,
            "keywords": self.keywords,
            "entities": self.entities,
            "embedding": self.embedding,
            "metadata": self.extra_metadata,
            "raw_data": self.raw_data,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    @classmethod
    def from_pydantic(cls, clean_item: "CleanItem") -> "Item":
        """从 Pydantic CleanItem 创建 ORM Item"""
        return cls(
            item_id=clean_item.uuid,
            url=str(clean_item.source_url),
            title=clean_item.title,
            content_text=clean_item.content_text,
            content_hash=clean_item.simhash or "",
            source=clean_item.source_name,
            source_weight=clean_item.source_weight,
            published_at=clean_item.published_at,
            fetched_at=clean_item.collected_at,
            lang="zh",  # 默认中文，可从内容检测
            category=clean_item.category,
            status=clean_item.status,
            quality_score=clean_item.quality_score,
            is_duplicate=clean_item.is_duplicate,
            duplicate_of=clean_item.duplicate_of,
            keywords=clean_item.keywords,
            entities=clean_item.entities,
            embedding=None,  # 向量单独存储或计算
            extra_metadata={},
            raw_data=None,
        )


class Cluster(Base):
    """
    聚类结果表 (clusters)

    存储内容相似度聚类的结果，每个聚类代表一个话题/主题。
    """
    __tablename__ = "clusters"

    # 主键
    cluster_id = Column(String(36), primary_key=True, nullable=False, comment="聚类唯一ID")

    # 时间标识
    week = Column(String(10), nullable=False, comment="所属周，格式: YYYY-WW (如 2024-09)")

    # 聚类标签和分类
    topic_label = Column(String(200), nullable=False, comment="主题标签（LLM生成或关键词提取）")
    category = Column(String(100), comment="分类（如: 竞品动态, 行业趋势, 政策监管）")

    # 聚类成员 (JSON)
    item_ids = Column(JSON, nullable=False, comment="成员item_id列表")

    # 聚类特征
    keywords = Column(JSON, comment="主题关键词")
    centroid = Column(JSON, comment="簇中心向量")

    # 时间范围
    start_time = Column(DateTime, comment="最早内容时间")
    end_time = Column(DateTime, comment="最晚内容时间")

    # 热度信号 (JSON)
    trend_signal = Column(JSON, comment="热度信号 {heat_score, factors}")

    # 来源分布 (JSON)
    source_distribution = Column(JSON, default=dict, comment="来源分布 {source_name: count}")

    # 情感分布 (JSON)
    sentiment_distribution = Column(JSON, default=dict, comment="情感分布")

    # 报告关联
    report_type = Column(String(20), comment="关联的报告类型 (daily/weekly/topic)")
    is_featured = Column(Boolean, default=False, comment="是否重点报道")

    # 关联的摘要ID
    summary_id = Column(String(36), comment="关联的 summary 表记录")

    # 时间戳
    created_at = Column(DateTime, default=func.current_timestamp(), comment="创建时间")
    updated_at = Column(DateTime, default=func.current_timestamp(),
                       onupdate=func.current_timestamp(), comment="更新时间")

    # 关系
    summary = relationship("Summary", back_populates="cluster", foreign_keys="Summary.cluster_id",
                          primaryjoin="Cluster.cluster_id == Summary.cluster_id",
                          uselist=False, viewonly=True)

    # 索引
    __table_args__ = (
        Index("idx_clusters_week", "week"),
        Index("idx_clusters_category", "category"),
        Index("idx_clusters_report_type", "report_type"),
        Index("idx_clusters_summary_id", "summary_id"),
        Index("idx_clusters_time_range", "start_time", "end_time"),
        Index("idx_clusters_week_cat", "week", "category"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "cluster_id": self.cluster_id,
            "week": self.week,
            "topic_label": self.topic_label,
            "category": self.category,
            "item_ids": self.item_ids,
            "keywords": self.keywords,
            "centroid": self.centroid,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "trend_signal": self.trend_signal,
            "source_distribution": self.source_distribution,
            "sentiment_distribution": self.sentiment_distribution,
            "report_type": self.report_type,
            "is_featured": self.is_featured,
            "summary_id": self.summary_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    @classmethod
    def from_pydantic(cls, cluster: "ClusterPydantic") -> "Cluster":
        """从 Pydantic Cluster 创建 ORM Cluster"""
        return cls(
            cluster_id=cluster.id,
            week=f"{cluster.start_time.isocalendar()[0]}-W{cluster.start_time.isocalendar()[1]:02d}",
            topic_label=cluster.representative_title,
            category=cluster.report_type,
            item_ids=cluster.item_uuids,
            keywords=cluster.topic_keywords,
            centroid=cluster.centroid,
            start_time=cluster.start_time,
            end_time=cluster.end_time,
            trend_signal={
                "heat_score": cluster.heat_score,
                "factors": cluster.heat_factors
            },
            source_distribution=cluster.source_distribution,
            sentiment_distribution=cluster.sentiment_distribution,
            report_type=cluster.report_type,
            is_featured=cluster.is_featured,
            summary_id=cluster.summary_id,
        )


class Summary(Base):
    """
    LLM分析摘要表 (summaries)

    存储对聚类内容的智能分析结果，包括摘要、情感分析、洞察等。
    """
    __tablename__ = "summaries"

    # 主键
    summary_id = Column(String(36), primary_key=True, nullable=False, comment="摘要唯一ID")

    # 外键
    cluster_id = Column(String(36), ForeignKey("clusters.cluster_id"),
                       nullable=False, comment="关联的聚类ID")

    # 时间标识
    week = Column(String(10), nullable=False, comment="所属周，格式: YYYY-WW")

    # 分类
    category = Column(String(100), comment="主题分类")

    # 内容摘要 (JSON)
    what_changed = Column(JSON, nullable=False, comment="变化描述")
    why_it_matters = Column(JSON, nullable=False, comment="重要性说明")
    actions = Column(JSON, comment="建议行动")
    evidence = Column(JSON, comment="证据引用")

    # 简短和详细摘要
    short_summary = Column(Text, comment="50字以内摘要")
    detailed_summary = Column(Text, comment="500字以内详细摘要")

    # 关键要点
    key_points = Column(JSON, comment="关键要点列表")

    # 情感分析
    overall_sentiment = Column(String(20), comment="positive/negative/neutral/mixed")
    sentiment_score = Column(Float, comment="-1.0 到 1.0")
    sentiment_confidence = Column(Float, comment="0.0 到 1.0")

    # 洞察提取
    insights = Column(JSON, comment="洞察列表")

    # 提及的竞品和产品
    mentioned_competitors = Column(JSON, comment="竞品名称列表")
    mentioned_products = Column(JSON, comment="产品名称列表")

    # 紧急程度
    urgency_level = Column(String(20), default=UrgencyLevel.NORMAL.value, comment="紧急程度")

    # LLM元数据
    llm_model = Column(String(100), nullable=False, comment="使用的模型名称")
    prompt_version = Column(String(50), comment="Prompt版本")
    tokens_used = Column(Integer, default=0, comment="消耗的token数")
    processing_time_ms = Column(Integer, default=0, comment="处理耗时（毫秒）")

    # 时间戳
    created_at = Column(DateTime, default=func.current_timestamp(), comment="创建时间")

    # 关系
    cluster = relationship("Cluster", back_populates="summary", foreign_keys=[cluster_id],
                          primaryjoin="Summary.cluster_id == Cluster.cluster_id")

    # 索引
    __table_args__ = (
        Index("idx_summaries_cluster_id", "cluster_id"),
        Index("idx_summaries_week", "week"),
        Index("idx_summaries_category", "category"),
        Index("idx_summaries_urgency", "urgency_level"),
        Index("idx_summaries_sentiment", "overall_sentiment"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "summary_id": self.summary_id,
            "cluster_id": self.cluster_id,
            "week": self.week,
            "category": self.category,
            "what_changed": self.what_changed,
            "why_it_matters": self.why_it_matters,
            "actions": self.actions,
            "evidence": self.evidence,
            "short_summary": self.short_summary,
            "detailed_summary": self.detailed_summary,
            "key_points": self.key_points,
            "overall_sentiment": self.overall_sentiment,
            "sentiment_score": self.sentiment_score,
            "sentiment_confidence": self.sentiment_confidence,
            "insights": self.insights,
            "mentioned_competitors": self.mentioned_competitors,
            "mentioned_products": self.mentioned_products,
            "urgency_level": self.urgency_level,
            "llm_model": self.llm_model,
            "prompt_version": self.prompt_version,
            "tokens_used": self.tokens_used,
            "processing_time_ms": self.processing_time_ms,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    @classmethod
    def from_pydantic(cls, summary: "SummaryPydantic") -> "Summary":
        """从 Pydantic Summary 创建 ORM Summary"""
        insight_payloads = [
            insight.model_dump() if hasattr(insight, "model_dump") else insight
            for insight in (summary.insights or [])
        ]
        evidence_payloads = [
            evidence.model_dump() if hasattr(evidence, "model_dump") else evidence
            for evidence in (summary.evidence or [])
        ]

        # 从 summary 中提取结构化信息
        what_changed = []
        why_it_matters = []
        actions = []

        # 解析 insights 到结构化字段
        for insight in insight_payloads:
            if isinstance(insight, dict):
                insight_type = insight.get("type", "")
                content = insight.get("content", "")
                if "change" in insight_type.lower():
                    what_changed.append({"aspect": insight_type, "description": content})
                elif "matter" in insight_type.lower() or "impact" in insight_type.lower():
                    why_it_matters.append({"point": content, "impact": insight.get("importance", "")})
                elif "action" in insight_type.lower():
                    actions.append({"action": content, "priority": insight.get("priority", "medium")})

        return cls(
            summary_id=summary.id,
            cluster_id=summary.cluster_id,
            week=f"{summary.created_at.isocalendar()[0]}-W{summary.created_at.isocalendar()[1]:02d}",
            category=summary.topic_category,
            what_changed=what_changed or [{"aspect": "general", "description": summary.short_summary}],
            why_it_matters=why_it_matters or [{"point": "significance", "impact": "medium"}],
            actions=actions or summary.actions,
            evidence=evidence_payloads,
            short_summary=summary.short_summary,
            detailed_summary=summary.detailed_summary,
            key_points=summary.key_points,
            overall_sentiment=summary.overall_sentiment,
            sentiment_score=summary.sentiment_score,
            sentiment_confidence=summary.sentiment_confidence,
            insights=insight_payloads,
            mentioned_competitors=summary.mentioned_competitors,
            mentioned_products=summary.mentioned_products,
            urgency_level=summary.urgency_level,
            llm_model=summary.llm_model,
            prompt_version=None,  # 从 Pydantic 模型中没有直接对应字段
            tokens_used=summary.tokens_used,
            processing_time_ms=summary.processing_time_ms,
        )


class Report(Base):
    """
    报告产物表 (reports)

    存储生成的日报、周报、专题报告。
    """
    __tablename__ = "reports"

    # 主键
    report_id = Column(String(36), primary_key=True, nullable=False, comment="报告唯一ID")

    # 报告类型
    report_type = Column(String(20), nullable=False, comment="daily/weekly/topic")

    # 报告周期
    period = Column(String(20), nullable=False, comment="周期标识")
    period_start = Column(DateTime, nullable=False, comment="周期开始时间")
    period_end = Column(DateTime, nullable=False, comment="周期结束时间")

    # 报告标题
    title = Column(String(500), nullable=False, comment="报告标题")
    subtitle = Column(String(500), comment="副标题")

    # 输出文件路径
    markdown_path = Column(Text, comment="Markdown文件路径")
    html_path = Column(Text, comment="HTML文件路径")

    # 统计信息 (JSON)
    stats_json = Column(JSON, default=dict, comment="统计信息")

    # 报告结构 (JSON)
    sections = Column(JSON, comment="章节结构")

    # 重点聚类
    featured_clusters = Column(JSON, comment="重点聚类ID列表")

    # 状态
    status = Column(String(20), default=ReportStatus.PENDING.value,
                   comment="pending/generating/completed/failed")

    # 错误信息
    error_message = Column(Text, comment="错误信息")

    # 配置快照 (JSON)
    config_snapshot = Column(JSON, default=dict, comment="生成时的配置")

    # 时间戳
    generated_at = Column(DateTime, default=func.current_timestamp(), comment="生成时间")
    updated_at = Column(DateTime, default=func.current_timestamp(),
                       onupdate=func.current_timestamp(), comment="更新时间")

    # 索引
    __table_args__ = (
        Index("idx_reports_type", "report_type"),
        Index("idx_reports_period", "period"),
        Index("idx_reports_status", "status"),
        Index("idx_reports_generated_at", "generated_at"),
        Index("idx_reports_type_period", "report_type", "period"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "report_id": self.report_id,
            "report_type": self.report_type,
            "period": self.period,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "title": self.title,
            "subtitle": self.subtitle,
            "markdown_path": self.markdown_path,
            "html_path": self.html_path,
            "stats_json": self.stats_json,
            "sections": self.sections,
            "featured_clusters": self.featured_clusters,
            "status": self.status,
            "error_message": self.error_message,
            "config_snapshot": self.config_snapshot,
            "generated_at": self.generated_at.isoformat() if self.generated_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    @classmethod
    def from_pydantic(cls, report: "ReportPydantic") -> "Report":
        """从 Pydantic Report 创建 ORM Report"""
        # 生成周期标识
        if report.report_type == ReportType.DAILY:
            period = report.start_date.strftime("%Y-%m-%d")
        elif report.report_type == ReportType.WEEKLY:
            period = f"{report.start_date.isocalendar()[0]}-W{report.start_date.isocalendar()[1]:02d}"
        else:
            period = report.start_date.strftime("%Y-%m-%d")

        return cls(
            report_id=report.id,
            report_type=report.report_type.value,
            period=period,
            period_start=report.start_date,
            period_end=report.end_date,
            title=report.title,
            subtitle=report.subtitle,
            markdown_path=report.markdown_path,
            html_path=report.html_path,
            stats_json=report.statistics,
            sections=[
                section.model_dump() if hasattr(section, "model_dump") else section
                for section in report.sections
            ],
            featured_clusters=list(report.featured_clusters),
            status=report.status.value,
            error_message=report.error_message,
            config_snapshot=report.config_snapshot,
            generated_at=report.generated_at,
        )


class DBMetadata(Base):
    """
    数据库元数据表

    存储数据库版本和其他元信息。
    """
    __tablename__ = "db_metadata"

    key = Column(String(100), primary_key=True, nullable=False)
    value = Column(Text)
    updated_at = Column(DateTime, default=func.current_timestamp(),
                       onupdate=func.current_timestamp())


# ============================================
# 类型提示导入（避免循环导入）
# ============================================

if TYPE_CHECKING:
    from src.models.clean_item import CleanItem as CleanItemPydantic
    from src.models.cluster import Cluster as ClusterPydantic
    from src.models.summary import Summary as SummaryPydantic
    from src.models.report import Report as ReportPydantic


# ============================================
# 事件监听：自动更新时间戳
# ============================================

@event.listens_for(Item, "before_update")
def item_before_update(mapper, connection, target):
    """Item 更新前自动设置更新时间"""
    target.updated_at = datetime.utcnow()


@event.listens_for(Cluster, "before_update")
def cluster_before_update(mapper, connection, target):
    """Cluster 更新前自动设置更新时间"""
    target.updated_at = datetime.utcnow()


@event.listens_for(Report, "before_update")
def report_before_update(mapper, connection, target):
    """Report 更新前自动设置更新时间"""
    target.updated_at = datetime.utcnow()
