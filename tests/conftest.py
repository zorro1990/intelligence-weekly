"""Shared pytest fixtures for the current storage and API contracts."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Generator
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from src.models.clean_item import CleanItem
from src.models.cluster import Cluster as ClusterModel
from src.models.raw_item import ContentType, RawItem
from src.models.report import Report, ReportSection, ReportStatus, ReportType
from src.models.summary import Summary as SummaryModel
from src.storage.manager import StorageManager
from src.storage.models import Cluster, Item, ItemStatus, Report as DBReport, Summary
from src.utils.hash import SimHash

project_root = Path(__file__).parent.parent


@pytest.fixture(scope="session")
def project_root_path() -> Path:
    """Project root path."""
    return project_root


@pytest.fixture(scope="function")
def temp_dir() -> Generator[Path, None, None]:
    """Temporary directory for a single test."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture(scope="function")
def temp_db_path(temp_dir: Path) -> Path:
    """Temporary database path."""
    return temp_dir / "test.db"


@pytest.fixture(scope="function")
def storage_manager(temp_db_path: Path) -> Generator[StorageManager, None, None]:
    """Isolated storage manager per test."""
    manager = StorageManager(str(temp_db_path), echo=False)
    manager.init_schema()
    yield manager
    manager.close()


@pytest.fixture(scope="function")
def db_session(storage_manager: StorageManager) -> Generator[Session, None, None]:
    """SQLAlchemy session bound to the isolated storage."""
    with storage_manager.session() as session:
        yield session


@pytest.fixture(scope="session", autouse=True)
def setup_test_env() -> Generator[None, None, None]:
    """Minimal test environment variables."""
    original_env = {
        "ENV": os.environ.get("ENV"),
        "APP_ENV": os.environ.get("APP_ENV"),
        "TESTING": os.environ.get("TESTING"),
        "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),
        "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY"),
    }

    os.environ["ENV"] = "test"
    os.environ["APP_ENV"] = "test"
    os.environ["TESTING"] = "true"
    os.environ["OPENAI_API_KEY"] = "test-key"
    os.environ["ANTHROPIC_API_KEY"] = "test-key"

    yield

    for key, value in original_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture
def sample_raw_item() -> RawItem:
    """Raw item fixture aligned with the current model."""
    return RawItem(
        id="source-001",
        uuid=str(uuid4()),
        title="测试游戏发布新版本",
        content="这是一款热门游戏的新版本发布，包含多个功能更新与平衡调整。",
        content_type=ContentType.NEWS,
        source_name="trendradar",
        source_url="https://example.com/news/1",
        published_at=datetime.utcnow() - timedelta(hours=1),
        collected_at=datetime.utcnow(),
        metadata={"platform": "weibo"},
    )


@pytest.fixture
def sample_clean_item(sample_raw_item: RawItem) -> CleanItem:
    """Clean item fixture aligned with the current model."""
    content_text = sample_raw_item.content
    return CleanItem(
        uuid=sample_raw_item.uuid,
        title=sample_raw_item.title,
        content=sample_raw_item.content,
        content_text=content_text,
        content_type=sample_raw_item.content_type,
        source_name=sample_raw_item.source_name,
        source_url=str(sample_raw_item.source_url),
        source_weight=sample_raw_item.source_weight,
        published_at=sample_raw_item.published_at,
        collected_at=sample_raw_item.collected_at,
        quality_score=0.86,
        simhash=SimHash(content_text).hash_str,
        keywords=["游戏", "版本更新"],
        entities=[{"name": "测试游戏", "type": "PRODUCT"}],
        word_count=len(content_text),
        category="market",
        raw_item_uuid=sample_raw_item.uuid,
    )


@pytest.fixture
def sample_cluster(sample_clean_item: CleanItem) -> ClusterModel:
    """Cluster fixture aligned with the current Pydantic model."""
    cluster = ClusterModel.from_items(
        items=[sample_clean_item],
        representative_title=sample_clean_item.title,
        topic_keywords=["游戏", "版本更新"],
        heat_score=66.0,
        heat_factors={"volume": 0.4, "recency": 0.6},
    )
    cluster.change_marker = "NEW"
    cluster.is_featured = True
    return cluster


@pytest.fixture
def sample_summary(sample_cluster: ClusterModel) -> SummaryModel:
    """Summary fixture aligned with the current Pydantic model."""
    return SummaryModel(
        cluster_id=sample_cluster.id,
        short_summary="本周多款游戏发布了重要版本更新。",
        detailed_summary="多款头部游戏集中更新版本，重点集中在玩法扩展、数值调整和运营活动节奏上。",
        key_points=["版本更新集中发布", "玩法扩展明显"],
        what_changed="多家厂商集中推出版本更新。",
        why_it_matters="更新节奏会直接影响用户活跃和竞品对比。",
        actions=["跟踪竞品版本节奏"],
        overall_sentiment="positive",
        sentiment_score=0.52,
        sentiment_confidence=0.84,
        topic_category="market",
        urgency_level="normal",
        llm_model="fallback",
        tokens_used=0,
        processing_time_ms=1,
    )


@pytest.fixture
def sample_report(sample_cluster: ClusterModel, sample_summary: SummaryModel) -> Report:
    """Report fixture aligned with the current Pydantic model."""
    start = datetime.utcnow() - timedelta(days=7)
    end = datetime.utcnow()
    return Report(
        report_type=ReportType.WEEKLY,
        start_date=start,
        end_date=end,
        title="测试情报周报",
        subtitle="测试副标题",
        statistics={"total_clusters": 1, "total_items": 1},
        sections=[
            ReportSection(
                title="本周概览",
                section_type="overview",
                content={"summary": sample_summary.short_summary},
                order=1,
            )
        ],
        featured_clusters=[sample_cluster.id],
        status=ReportStatus.COMPLETED,
    )


def create_test_item(
    title: str = "测试标题",
    content_text: str = "测试内容，用于验证当前 ORM 契约。",
    *,
    item_id: str | None = None,
    source: str = "trendradar",
    source_url: str = "https://example.com/item",
    published_at: datetime | None = None,
    status: str = ItemStatus.PENDING.value,
    is_duplicate: bool = False,
) -> Item:
    """Create an ORM item using the current schema."""
    item_uuid = item_id or str(uuid4())
    published = published_at or datetime.utcnow()
    content_hash = SimHash(content_text).hash_str
    return Item(
        item_id=item_uuid,
        url=source_url,
        title=title,
        content_text=content_text,
        content_hash=content_hash,
        source=source,
        source_weight=1.0,
        published_at=published,
        fetched_at=published,
        lang="zh",
        category="market",
        status=status,
        quality_score=0.8,
        is_duplicate=is_duplicate,
        duplicate_of=None,
        keywords=["测试"],
        entities=[],
        extra_metadata={"raw_item_uuid": item_uuid},
        raw_data={"title": title, "content": content_text},
    )


def create_test_cluster(
    item_ids: list[str],
    *,
    cluster_id: str | None = None,
    week: str | None = None,
    title: str = "测试主题",
) -> Cluster:
    """Create an ORM cluster using the current schema."""
    now = datetime.utcnow()
    return Cluster(
        cluster_id=cluster_id or str(uuid4()),
        week=week or f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}",
        topic_label=title,
        category="market",
        item_ids=item_ids,
        keywords=["测试", "主题"],
        centroid=None,
        start_time=now - timedelta(days=1),
        end_time=now,
        trend_signal={"heat_score": 70.0, "change_marker": "NEW"},
        source_distribution={"trendradar": len(item_ids)},
        sentiment_distribution={"positive": len(item_ids)},
        report_type="weekly",
        is_featured=True,
    )


def create_test_summary(cluster_id: str, *, week: str | None = None) -> Summary:
    """Create an ORM summary using the current schema."""
    now = datetime.utcnow()
    return Summary(
        summary_id=str(uuid4()),
        cluster_id=cluster_id,
        week=week or f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}",
        category="market",
        what_changed=[{"aspect": "version", "description": "版本更新"}],
        why_it_matters=[{"point": "retention", "impact": "high"}],
        actions=[{"action": "跟踪竞品", "priority": "medium"}],
        evidence=[],
        short_summary="版本更新集中发布。",
        detailed_summary="版本更新集中发布，且热度较高。",
        key_points=["版本更新集中"],
        overall_sentiment="positive",
        sentiment_score=0.6,
        sentiment_confidence=0.8,
        insights=[{"type": "trend", "content": "更新节奏提升", "importance": "high"}],
        mentioned_competitors=["竞品A"],
        mentioned_products=["产品A"],
        urgency_level="normal",
        llm_model="fallback",
        prompt_version="test",
        tokens_used=0,
        processing_time_ms=1,
    )


def create_test_report(
    *,
    report_id: str | None = None,
    markdown_path: str | None = None,
    html_path: str | None = None,
) -> DBReport:
    """Create an ORM report using the current schema."""
    now = datetime.utcnow()
    return DBReport(
        report_id=report_id or str(uuid4()),
        report_type="weekly",
        period=f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}",
        period_start=now - timedelta(days=7),
        period_end=now,
        title="测试报告",
        subtitle="测试副标题",
        markdown_path=markdown_path,
        html_path=html_path,
        stats_json={"total_clusters": 1},
        sections=[{"title": "概览"}],
        featured_clusters=[],
        status="completed",
        config_snapshot={"source": "test"},
    )


def pytest_configure(config) -> None:
    """Register custom markers."""
    config.addinivalue_line("markers", "integration: Integration tests")
    config.addinivalue_line("markers", "e2e: End-to-end tests")
