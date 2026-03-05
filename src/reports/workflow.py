"""Shared report-generation workflow for CLI and API entry points."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence

from src.models.cluster import Cluster as ClusterModel
from src.models.report import Report, ReportType
from src.models.summary import Summary as SummaryModel
from src.reports.builder import ReportBuilder
from src.storage.manager import StorageManager
from src.storage.models import ItemStatus, Report as DBReport, Summary as DBSummary


def period_for_start(start_date: datetime, report_type: ReportType) -> str:
    """Build the period identifier used by persisted reports."""
    if report_type == ReportType.DAILY:
        return start_date.strftime("%Y-%m-%d")
    return f"{start_date.isocalendar()[0]}-W{start_date.isocalendar()[1]:02d}"


def get_reports_output_dir(default: str = "output/reports") -> str:
    """Resolve the report output directory with env override support."""
    return os.getenv("INTELLIGENCE_REPORTS_DIR", default)


def _periods_for_range(
    start_date: datetime,
    end_date: datetime,
    report_type: ReportType,
) -> List[str]:
    """Collect all storage periods touched by the requested date range."""
    periods = set()
    current = start_date
    while current <= end_date:
        periods.add(period_for_start(current, report_type))
        current += timedelta(days=1)
    periods.add(period_for_start(end_date, report_type))
    return sorted(periods)


def build_cluster_model(db_cluster) -> ClusterModel:
    """Convert an ORM cluster row into the current Pydantic model."""
    trend_signal = db_cluster.trend_signal or {}
    return ClusterModel(
        id=db_cluster.cluster_id,
        start_time=db_cluster.start_time,
        end_time=db_cluster.end_time,
        item_uuids=db_cluster.item_ids or [],
        item_count=len(db_cluster.item_ids or []),
        centroid=db_cluster.centroid,
        topic_keywords=db_cluster.keywords or [],
        representative_title=db_cluster.topic_label,
        source_distribution=db_cluster.source_distribution or {},
        sentiment_distribution=db_cluster.sentiment_distribution or {},
        heat_score=trend_signal.get("heat_score", 0.0),
        heat_factors=trend_signal.get("heat_factors", trend_signal.get("factors", {})),
        report_type=db_cluster.report_type,
        is_featured=db_cluster.is_featured,
        summary_id=db_cluster.summary_id,
        change_marker=trend_signal.get("change_marker"),
        prev_week_heat=trend_signal.get("prev_week_heat"),
        heat_change_ratio=trend_signal.get("heat_change_ratio"),
    )


def build_db_report(report: Report) -> DBReport:
    """Convert a Pydantic report into a serializable ORM report row."""
    db_report = DBReport.from_pydantic(report)
    db_report.sections = [
        section.model_dump(mode="json") if hasattr(section, "model_dump") else section
        for section in report.sections
    ]
    return db_report


def _load_cluster_item_context(
    storage: StorageManager,
    clusters: Sequence[ClusterModel],
) -> Dict[str, Dict[str, str]]:
    """Load the minimal item context required by the analyzer and fallback summaries."""
    items_map: Dict[str, Dict[str, str]] = {}

    for cluster in clusters:
        for item_id in cluster.item_uuids:
            if item_id in items_map:
                continue
            db_item = storage.get_item(item_id)
            if not db_item:
                continue
            items_map[item_id] = {
                "uuid": item_id,
                "title": db_item.title,
                "content_text": db_item.content_text or "",
                "source_name": db_item.source,
            }

    return items_map


def _build_fallback_summary(
    cluster: ClusterModel,
    cluster_items: Sequence[Dict[str, str]],
) -> SummaryModel:
    """Create a deterministic summary when LLM analysis is unavailable."""
    titles = [item["title"] for item in cluster_items if item.get("title")]
    sources = sorted(cluster.source_distribution.keys())
    title_snippet = "；".join(titles[:2]) or cluster.representative_title
    source_text = "、".join(sources[:3]) if sources else "多个来源"

    return SummaryModel(
        cluster_id=cluster.id,
        short_summary=f"{cluster.representative_title} 本周持续升温。",
        detailed_summary=(
            f"{source_text} 在当前周期持续关注“{cluster.representative_title}”，"
            f"相关样本共 {cluster.item_count} 条，代表标题包括：{title_snippet}。"
        ),
        key_points=[
            f"热度评分 {cluster.heat_score:.1f}",
            f"相关样本 {cluster.item_count} 条",
        ],
        what_changed=f"{cluster.representative_title} 在本周期内持续被多源提及。",
        why_it_matters="该主题已形成稳定讨论密度，值得纳入周报关注。",
        actions=["继续跟踪该主题的后续变化"],
        overall_sentiment="neutral",
        sentiment_score=0.0,
        sentiment_confidence=0.5,
        topic_category="market",
        urgency_level="normal",
        llm_model="fallback",
        tokens_used=0,
        processing_time_ms=0,
    )


async def _generate_summaries(
    storage: StorageManager,
    clusters: Sequence[ClusterModel],
    llm_analyzer=None,
    persist: bool = True,
) -> List[SummaryModel]:
    """Generate summaries for a cluster slice, persisting them as they are produced."""
    items_map = _load_cluster_item_context(storage, clusters)
    summaries: List[SummaryModel] = []

    for cluster in clusters:
        cluster_items = [
            items_map[item_id]
            for item_id in cluster.item_uuids
            if item_id in items_map
        ]

        summary: Optional[SummaryModel] = None
        if llm_analyzer and cluster_items:
            try:
                summary = await llm_analyzer.analyze_cluster(cluster, cluster_items)
            except Exception:
                summary = None

        if summary is None:
            summary = _build_fallback_summary(cluster, cluster_items)

        if persist:
            storage.save_summary(DBSummary.from_pydantic(summary))
            storage.update_cluster_summary(cluster.id, summary.id)
        summaries.append(summary)

    return summaries


async def generate_report_artifacts_async(
    storage: StorageManager,
    *,
    report_type: ReportType,
    start_date: datetime,
    end_date: datetime,
    report_id: Optional[str] = None,
    title: Optional[str] = None,
    keywords: Optional[List[str]] = None,
    llm_analyzer=None,
    output_dir: Optional[str] = None,
    template_dir: str = "src/reports/templates",
    formats: Optional[Sequence[str]] = None,
    persist: bool = True,
    company_name: str = "游戏公司",
) -> Report:
    """Generate, save, and persist a report for the requested period."""
    db_clusters = []
    for period in _periods_for_range(start_date, end_date, report_type):
        db_clusters.extend(storage.get_clusters_by_week(period))
    if not db_clusters:
        raise ValueError("No clusters found for selected period")

    clusters = [build_cluster_model(cluster) for cluster in db_clusters]
    summaries = await _generate_summaries(
        storage,
        clusters,
        llm_analyzer=llm_analyzer,
        persist=persist,
    )

    builder = ReportBuilder(
        {
            "template_dir": template_dir,
            "output_dir": output_dir or get_reports_output_dir(),
            "company_name": company_name,
        }
    )
    report = builder.build(
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        clusters=clusters,
        summaries=summaries,
        title=title,
        filter_keywords=keywords,
    )
    if report_id:
        report.id = report_id

    if persist:
        builder.save_report(report, list(formats) if formats is not None else ["markdown", "html"])
        storage.save_report(build_db_report(report))

        for cluster in clusters:
            for item_id in cluster.item_uuids:
                storage.update_item_status(item_id, ItemStatus.SUMMARIZED.value)

    return report


def generate_report_artifacts(
    storage: StorageManager,
    **kwargs,
) -> Report:
    """Synchronous wrapper for CLI use."""
    return asyncio.run(generate_report_artifacts_async(storage, **kwargs))
