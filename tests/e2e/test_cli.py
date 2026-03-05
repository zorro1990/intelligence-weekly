"""CLI smoke tests aligned with the current command surface."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterator

from typer.testing import CliRunner

from src.cli.main import app


def test_cli_help_renders():
    """CLI should render the top-level help surface."""
    runner = CliRunner()

    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "情报周报系统" in result.output


def test_cli_help_lists_pipeline_commands():
    """CLI help should list the main pipeline commands."""
    runner = CliRunner()

    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in ("fetch", "process", "cluster", "generate", "serve", "init", "status"):
        assert command in result.output


def test_cli_rejects_invalid_fetch_date():
    """Fetch should fail fast on invalid date input."""
    runner = CliRunner()

    result = runner.invoke(app, ["fetch", "--since", "not-a-date"])

    assert result.exit_code == 1
    assert isinstance(result.exception, ValueError)
    assert "无法解析日期" in str(result.exception)


def test_fetch_sources_does_not_trigger_default_fetch_flow():
    """`fetch sources` should only list sources without running the fetch callback."""
    runner = CliRunner()

    result = runner.invoke(app, ["fetch", "sources"])

    assert result.exit_code == 0
    assert "可用数据源" in result.output
    assert "数据采集" not in result.output


def test_fetch_health_rss_displays_feed_rows(monkeypatch):
    """`fetch health --source rss` should render RSS summary and feed-level rows."""
    from src.cli.commands import fetch as fetch_module

    class FakeRSSReader:
        def __init__(self, _config):
            pass

        def health_check(self):
            return {
                "status": "degraded",
                "latency_ms": 12.3,
                "message": "1/2 sources healthy",
                "details": {
                    "total_sources": 2,
                    "sources": [
                        {"name": "Feed A", "status": "ok", "http_status": 200, "entries_count": 10},
                        {"name": "Feed B", "status": "error", "http_status": 503, "entries_count": 0},
                    ],
                },
            }

        def close(self):
            return None

    monkeypatch.setattr(
        fetch_module,
        "_build_rss_reader_config",
        lambda _ctx: {"name": "rss", "sources": [{"name": "Feed A"}, {"name": "Feed B"}]},
    )
    monkeypatch.setattr(fetch_module, "get_rss_reader", lambda config: FakeRSSReader(config))

    runner = CliRunner()
    result = runner.invoke(app, ["fetch", "health", "--source", "rss"])

    assert result.exit_code == 0
    assert "RSS" in result.output
    assert "Feed A" in result.output
    assert "Feed B" in result.output


def test_fetch_rss_dry_run_respects_reader_total_cap(monkeypatch):
    """`fetch --source rss --dry-run` should honor reader-side run cap output."""
    from src.cli.commands import fetch as fetch_module

    class FakeRSSReader:
        def __init__(self, config):
            self.cap = int(config.get("max_total_items_per_run", 300))

        def connect(self):
            return True

        def fetch_since(self, since: datetime, until: datetime | None = None) -> Iterator[int]:
            _ = since, until
            for i in range(self.cap):
                yield i

        def close(self):
            return None

    monkeypatch.setattr(
        fetch_module,
        "_build_rss_reader_config",
        lambda _ctx: {
            "name": "rss",
            "sources": [{"name": "A", "url": "https://example.com/a"}],
            "max_total_items_per_run": 5,
        },
    )
    monkeypatch.setattr(fetch_module, "get_rss_reader", lambda config: FakeRSSReader(config))

    runner = CliRunner()
    since = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    result = runner.invoke(app, ["fetch", "--source", "rss", "--since", since, "--dry-run"])

    assert result.exit_code == 0
    assert "总采集数" in result.output
    assert "5" in result.output
