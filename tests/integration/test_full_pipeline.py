"""Integration tests for the repaired CLI and storage pipeline contracts."""

from __future__ import annotations

from datetime import datetime, timedelta

from src.cli.commands.cluster import _resolve_week_period
from src.cli.commands.cluster import _build_clean_item
from src.cli.commands.fetch import _build_db_item
from src.cli.commands.fetch import _build_rss_reader_config
from src.cli.commands.generate import _build_db_report
from src.cli.commands.process import _build_raw_item
from src.llm.prompts import PromptManager
from src.models.cluster import Cluster
from src.models.report import ReportType
from src.models.summary import Insight, Summary
from src.reports.builder import ReportBuilder
from src.reports.workflow import generate_report_artifacts, period_for_start
from src.storage.models import ItemStatus, ReportStatus
from src.web import dependencies

from tests.conftest import create_test_cluster, create_test_item


def test_fetch_maps_raw_items_to_current_item_schema(sample_raw_item):
    """Fetched items should populate the current ORM columns."""
    db_item = _build_db_item(sample_raw_item)

    assert db_item.item_id == sample_raw_item.uuid
    assert db_item.url == str(sample_raw_item.source_url)
    assert db_item.content_text == sample_raw_item.content
    assert db_item.fetched_at == sample_raw_item.collected_at
    assert db_item.status == ItemStatus.PENDING.value
    assert db_item.content_hash


def test_fetch_rss_reader_config_loads_feeds_from_sources_yaml():
    """RSS fetch config should expose enabled feed list from sources.yaml."""
    config = _build_rss_reader_config(None)

    assert config["name"]
    assert config["sources"]
    assert len(config["sources"]) >= 15
    assert all(feed.get("url") for feed in config["sources"])
    assert all(feed.get("category") for feed in config["sources"])
    assert all(isinstance(feed.get("weight"), float) for feed in config["sources"])
    assert config["max_items_per_fetch"] > 0
    assert config["max_total_items_per_run"] > 0
    assert config["min_entry_date_fresh_days"] > 0


def test_process_builds_raw_item_from_current_item_schema():
    """Processing should read content/url/fetched_at from current item columns."""
    item = create_test_item()

    raw_item = _build_raw_item(item)

    assert raw_item.uuid == item.item_id
    assert raw_item.content == item.content_text
    assert str(raw_item.source_url) == item.url
    assert raw_item.collected_at == item.fetched_at


def test_cluster_builds_clean_item_from_current_item_schema():
    """Clustering should convert ORM items using current fields only."""
    item = create_test_item(content_text="聚类测试内容", status=ItemStatus.PENDING.value)

    clean_item = _build_clean_item(item)

    assert clean_item.uuid == item.item_id
    assert clean_item.content_text == item.content_text
    assert clean_item.source_url == item.url
    assert clean_item.raw_item_uuid == item.item_id
    assert clean_item.status == ItemStatus.PENDING.value


def test_generate_maps_report_to_current_report_schema(sample_report):
    """Generated reports should persist using the current ORM report contract."""
    db_report = _build_db_report(sample_report)

    assert db_report.report_id == sample_report.id
    assert db_report.period_start == sample_report.start_date
    assert db_report.period_end == sample_report.end_date
    assert db_report.stats_json == sample_report.statistics
    assert db_report.sections
    assert db_report.featured_clusters == sample_report.featured_clusters
    assert db_report.status == ReportStatus.COMPLETED.value


def test_close_storage_returns_fresh_manager(monkeypatch, temp_db_path):
    """Closing the singleton storage should not keep returning a disposed manager."""
    monkeypatch.setenv("INTELLIGENCE_DB_PATH", str(temp_db_path))
    dependencies.close_storage()

    first = dependencies.get_storage()
    dependencies.close_storage()
    second = dependencies.get_storage()

    assert first is not second


def test_generate_workflow_dry_run_has_no_persistence_side_effects(storage_manager, temp_dir):
    """Dry-run generation should not persist summaries/reports or create files."""
    now = datetime.utcnow()
    item = create_test_item(
        item_id="dry-run-item",
        status=ItemStatus.CLUSTERED.value,
        published_at=now - timedelta(hours=1),
    )
    storage_manager.save_item(item)
    week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
    storage_manager.save_cluster(create_test_cluster([item.item_id], cluster_id="dry-run-cluster", week=week))

    before = storage_manager.get_table_stats()
    output_dir = temp_dir / "reports"

    report = generate_report_artifacts(
        storage_manager,
        report_type=ReportType.WEEKLY,
        start_date=now - timedelta(days=7),
        end_date=now,
        output_dir=str(output_dir),
        formats=["markdown"],
        persist=False,
    )

    after = storage_manager.get_table_stats()
    assert report.sections
    assert report.markdown_path is None
    assert report.html_path is None
    assert after["summaries"] == before["summaries"]
    assert after["reports"] == before["reports"]
    assert not output_dir.exists()


def test_cluster_week_period_matches_report_workflow_iso_week():
    """Cluster CLI and report workflow should use the same ISO week period key."""
    start = datetime(2026, 2, 26, 10, 0, 0)

    assert _resolve_week_period(start) == period_for_start(start, ReportType.WEEKLY)
    assert _resolve_week_period(start) == "2026-W09"


def test_prompt_manager_default_path_resolves_project_prompts():
    """Prompt manager default root should point to this project configs/prompts."""
    manager = PromptManager()
    template = manager.load_template("weekly_topic_prompt")

    assert manager.prompts_dir.name == "prompts"
    assert manager.prompts_dir.parent.name == "configs"
    assert "topic" in template


def test_report_builder_handles_pydantic_insight_objects():
    """Builder overview sorting should support Summary.insights as Pydantic objects."""
    now = datetime.utcnow()
    cluster = Cluster(
        id="cluster-insight",
        start_time=now - timedelta(days=1),
        end_time=now,
        item_uuids=["item-1"],
        item_count=1,
        topic_keywords=["测试"],
        representative_title="洞察排序测试",
        source_distribution={"trendradar:test": 1},
        sentiment_distribution={"neutral": 1},
        heat_score=10.0,
        heat_factors={"recency": 0.5},
    )
    summary = Summary(
        cluster_id=cluster.id,
        short_summary="短摘要",
        detailed_summary="详细摘要",
        overall_sentiment="neutral",
        sentiment_score=0.0,
        sentiment_confidence=0.8,
        insights=[
            Insight(type="trend", content="中优先级洞察", importance="medium"),
            Insight(type="risk", content="高优先级洞察", importance="high"),
        ],
        llm_model="openai/MiniMax-M2.5",
        tokens_used=10,
        processing_time_ms=10,
    )

    builder = ReportBuilder({})
    overview = builder._build_overview_content([cluster], [summary])

    assert overview["key_insights"][0]["importance"] == "high"
