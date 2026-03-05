"""Integration tests for the current FastAPI surface."""

from __future__ import annotations

from datetime import datetime, timedelta
import re

import pytest
from fastapi.testclient import TestClient

from src.storage.models import Report as DBReport
from src.web import dependencies
from src.web.app import create_app

from tests.conftest import create_test_cluster, create_test_item


def _normalized_html_text(html: str) -> str:
    """Collapse HTML into a whitespace-normalized plain-text string."""
    text = re.sub(r"<[^>]+>", " ", html)
    return " ".join(text.split())


@pytest.fixture
def client(storage_manager, temp_dir, monkeypatch):
    """Test client bound to the isolated storage manager."""
    reports_dir = temp_dir / "reports"
    monkeypatch.setenv("INTELLIGENCE_REPORTS_DIR", str(reports_dir))
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ENV", "test")

    dependencies.close_storage()
    app = create_app()
    app.dependency_overrides[dependencies.get_storage] = lambda: storage_manager

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    dependencies.close_storage()


def test_list_items_returns_real_total(client, storage_manager):
    """Pagination metadata should reflect the full filtered result set."""
    now = datetime.utcnow()
    items = [
        create_test_item(item_id=f"item-{index}", source_url=f"https://example.com/{index}", published_at=now - timedelta(hours=index))
        for index in range(3)
    ]
    storage_manager.save_items(items)

    response = client.get("/api/items?page=1&size=2")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 3
    assert payload["pages"] == 2
    assert len(payload["items"]) == 2


def test_items_html_uses_real_total_on_out_of_range_page(client, storage_manager):
    """HTML list pagination should keep the real total instead of offset-based approximation."""
    now = datetime.utcnow()
    items = [
        create_test_item(
            item_id=f"view-item-{index}",
            source_url=f"https://example.com/view/{index}",
            published_at=now - timedelta(minutes=index),
        )
        for index in range(21)
    ]
    storage_manager.save_items(items)

    response = client.get("/items?page=3")

    assert response.status_code == 200
    normalized = _normalized_html_text(response.text)
    assert "共 21 条" in normalized
    assert "第 3 / 2 页" in normalized


def test_generate_report_creates_persisted_report(client, storage_manager):
    """Posting to generate should create a real report that can be fetched immediately."""
    now = datetime.utcnow()
    items = [
        create_test_item(
            item_id=f"item-{index}",
            title=f"游戏更新 {index}",
            content_text=f"游戏 {index} 发布了新版本和活动内容。",
            source_url=f"https://example.com/{index}",
            published_at=now - timedelta(hours=index),
            status="clustered",
        )
        for index in range(2)
    ]
    storage_manager.save_items(items)

    cluster = create_test_cluster(
        item_ids=[item.item_id for item in items],
        cluster_id="cluster-001",
        week=f"{(now - timedelta(days=1)).isocalendar()[0]}-W{(now - timedelta(days=1)).isocalendar()[1]:02d}",
        title="本周版本更新",
    )
    storage_manager.save_cluster(cluster)

    response = client.post(
        "/api/generate",
        json={
            "report_type": "weekly",
            "start_date": (now - timedelta(days=7)).strftime("%Y-%m-%d"),
            "end_date": now.strftime("%Y-%m-%d"),
            "title": "自动生成周报",
        },
    )

    assert response.status_code == 200
    task_id = response.json()["data"]["task_id"]

    report_response = client.get(f"/api/reports/{task_id}")

    assert report_response.status_code == 200
    report = report_response.json()["data"]
    assert report["report_id"] == task_id
    assert report["status"] == "completed"
    assert report["markdown_path"]
    assert report["html_path"]


def test_startup_uses_dependency_override(storage_manager, monkeypatch):
    """App startup should respect dependency overrides instead of constructing real storage."""
    def fail_create_storage(*args, **kwargs):
        raise AssertionError("startup should not create a new storage manager")

    monkeypatch.setattr(dependencies, "create_storage_manager", fail_create_storage)
    dependencies.close_storage()

    app = create_app()
    app.dependency_overrides[dependencies.get_storage] = lambda: storage_manager

    with TestClient(app) as test_client:
        response = test_client.get("/api/health")

    assert response.status_code == 200


def test_report_route_shortcuts_filter_by_type(client, storage_manager):
    """Shortcut pages should map to filtered report listings."""
    now = datetime.utcnow()
    weekly_report = DBReport(
        report_id="report-weekly-001",
        report_type="weekly",
        period="2026-W10",
        period_start=now - timedelta(days=7),
        period_end=now,
        title="周报样例",
        subtitle="weekly",
        markdown_path="output/reports/weekly.md",
        html_path="output/reports/weekly.html",
        stats_json={"total_items": 10},
        sections=[],
        featured_clusters=[],
        status="completed",
        config_snapshot={},
        generated_at=now,
    )
    daily_report = DBReport(
        report_id="report-daily-001",
        report_type="daily",
        period=now.strftime("%Y-%m-%d"),
        period_start=now - timedelta(days=1),
        period_end=now,
        title="日报样例",
        subtitle="daily",
        markdown_path="output/reports/daily.md",
        html_path="output/reports/daily.html",
        stats_json={"total_items": 3},
        sections=[],
        featured_clusters=[],
        status="completed",
        config_snapshot={},
        generated_at=now - timedelta(minutes=5),
    )
    storage_manager.save_report(weekly_report)
    storage_manager.save_report(daily_report)

    weekly_page = client.get("/weekly")
    assert weekly_page.status_code == 200
    assert "周报样例" in weekly_page.text
    assert "日报样例" not in weekly_page.text

    daily_page = client.get("/daily")
    assert daily_page.status_code == 200
    assert "日报样例" in daily_page.text
    assert "周报样例" not in daily_page.text

    topics_page = client.get("/topics")
    assert topics_page.status_code == 200


def test_search_page_returns_fts_results(client, storage_manager):
    """Search page should render FTS matches with result metadata."""
    now = datetime.utcnow()
    storage_manager.save_item(
        create_test_item(
            item_id="search-hit-001",
            title="引擎版本更新",
            content_text="这条资讯讨论了新引擎版本和跨平台渲染优化。",
            source_url="https://example.com/search-hit",
            published_at=now,
        )
    )

    response = client.get("/search?q=引擎")
    assert response.status_code == 200
    normalized = _normalized_html_text(response.text)
    assert "引擎版本更新" in normalized
    assert "匹配到 1 条结果" in normalized
