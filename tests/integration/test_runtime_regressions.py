"""Regression tests for runtime blockers found in real data runs."""

from __future__ import annotations

from datetime import datetime

import numpy as np

from src.clustering.engine import ClusterEngine
from src.clustering.kmeans import KMeansClustering
from src.models.clean_item import CleanItem
from src.models.raw_item import ContentType, RawItem
from src.processors.game_classifier import GameIndustryClassifier
from src.processors.cleaner import DataCleaner
from src.processors.pipeline import DataProcessorPipeline
from src.readers.trendradar import TrendRadarReader


def test_kmeans_can_use_configured_cluster_count_without_property_setter_error():
    """KMeans constructor should not write into BaseClusterAlgorithm.n_clusters property."""
    clustering = KMeansClustering({"n_clusters": 4, "random_state": 42})

    embeddings = np.array(
        [
            [0.0, 0.0],
            [0.1, 0.1],
            [9.9, 9.9],
            [10.0, 10.0],
        ]
    )
    result = clustering.fit(embeddings)

    assert clustering.target_n_clusters == 4
    assert result.n_clusters == 4
    assert clustering.n_clusters == 4


def test_trendradar_parse_datetime_supports_month_day(tmp_path):
    """Month-day strings from source snapshots should not fail parsing."""
    reader = TrendRadarReader({"name": "trendradar", "base_dir": str(tmp_path)})

    parsed = reader._parse_datetime("11-07")

    assert parsed is not None
    assert parsed.year == datetime.utcnow().year
    assert parsed.month == 11
    assert parsed.day == 7


def test_trendradar_parse_datetime_supports_time_only(tmp_path):
    """Time-only strings should map to today's date with parsed time."""
    reader = TrendRadarReader({"name": "trendradar", "base_dir": str(tmp_path)})

    parsed = reader._parse_datetime("11:07")

    assert parsed is not None
    assert parsed.date() == datetime.utcnow().date()
    assert parsed.hour == 11
    assert parsed.minute == 7


def test_cleaner_accepts_short_news_title_only_content():
    """News items with title-only payload should pass adaptive min-content checks."""
    cleaner = DataCleaner(min_content_length=100)
    raw_item = RawItem(
        id="news-1",
        uuid="news-1",
        title="英伟达财报超预期，AI基础设施投入继续加速",
        content="",
        content_type=ContentType.NEWS,
        source_name="trendradar:wallstreetcn-hot",
        source_url="https://example.com/news/1",
        published_at=datetime.utcnow(),
        collected_at=datetime.utcnow(),
    )

    cleaned = cleaner.clean(raw_item)

    assert cleaned is not None
    content_text, word_count = cleaned
    assert content_text == raw_item.title
    assert word_count > 0


def test_pipeline_low_quality_items_are_in_failed_items_for_status_update():
    """Low-quality items should be surfaced to caller for failed status persistence."""
    pipeline = DataProcessorPipeline(min_quality_score=0.9)
    raw_item = RawItem(
        id="news-2",
        uuid="news-2",
        title="行业快讯：某产品发布并启动全球灰度测试计划",
        content="",
        content_type=ContentType.NEWS,
        source_name="trendradar:zhihu",
        source_url="https://example.com/news/2",
        published_at=datetime.utcnow(),
        collected_at=datetime.utcnow(),
    )

    result = pipeline.process_batch([raw_item])

    assert result.low_quality_count == 1
    assert len(result.failed_items) == 1
    assert "Quality score too low" in result.failed_items[0][1]


def test_cluster_engine_auto_fallbacks_to_keyword_when_kmeans_dependency_missing(monkeypatch):
    """Auto clustering should fallback to keyword when KMeans dependencies are unavailable."""
    engine = ClusterEngine({"algorithm": "auto", "auto_select_threshold": 1, "n_clusters": 3})

    def _raise_import_error(self, items, use_title_only=False, batch_size=32):
        _ = (self, items, use_title_only, batch_size)
        raise ImportError("sentence-transformers is required")

    monkeypatch.setattr(KMeansClustering, "fit_from_items", _raise_import_error)

    now = datetime.utcnow()
    items = [
        CleanItem(
            uuid=f"item-{i}",
            title=f"关键词测试{i}",
            content=f"关键词测试内容{i}",
            content_text=f"关键词测试内容{i}",
            content_type=ContentType.NEWS,
            source_name="trendradar:test",
            source_url=f"https://example.com/{i}",
            source_weight=1.0,
            published_at=now,
            collected_at=now,
            quality_score=0.8,
            simhash=f"hash-{i}",
            keywords=["关键词", "测试"],
            entities=[],
            word_count=12,
            category="market",
            raw_item_uuid=f"item-{i}",
        )
        for i in range(5)
    ]

    clusters = engine.cluster(items, reference_time=now)

    assert clusters


def test_classifier_assigns_fallback_dimension_when_no_keyword_hit():
    """Classifier should avoid returning empty primary category on sparse hot-rank titles."""
    classifier = GameIndustryClassifier(min_confidence=0.3)
    item = CleanItem(
        uuid="fallback-item",
        title="今日热榜速览",
        content="今日热榜速览",
        content_text="今日热榜速览",
        content_type=ContentType.NEWS,
        source_name="trendradar:unknown",
        source_url="https://example.com/fallback",
        source_weight=1.0,
        published_at=datetime.utcnow(),
        collected_at=datetime.utcnow(),
        quality_score=0.8,
        simhash="fallback-hash",
        keywords=[],
        entities=[],
        word_count=6,
        raw_item_uuid="fallback-item",
    )

    result = classifier.classify(item)

    assert result.get_primary_dimension() is not None
