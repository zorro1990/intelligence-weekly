"""
数据采集命令

从TrendRadar等数据源获取原始数据。

Usage:
    python main.py fetch --since 2024-01-01 --until 2024-01-07
    python main.py fetch --source trendradar --since 2024-01-01
"""

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from src.cli.runtime_config import (
    find_enabled_source_config,
    get_cli_sources_config,
)
from src.storage.models import ItemStatus
from src.utils.hash import SimHash

# 创建命令
app = typer.Typer(name="fetch", help="从数据源采集数据")
console = Console()
logger = logging.getLogger(__name__)

# 延迟导入（避免循环依赖）
def get_storage_manager():
    from src.storage.manager import create_storage_manager
    return create_storage_manager()

def get_trendradar_reader(config):
    from src.readers.trendradar import TrendRadarReader
    return TrendRadarReader(config)

def get_rss_reader(config):
    from src.readers.rss import RSSReader
    return RSSReader(config)

def get_db_item_class():
    from src.storage.models import Item
    return Item


def _build_db_item(raw_item):
    """Map a RawItem into the current ORM item schema."""
    Item = get_db_item_class()
    content_text = (raw_item.content or raw_item.title).strip()

    return Item(
        item_id=raw_item.uuid,
        url=str(raw_item.source_url),
        title=raw_item.title,
        content_text=content_text,
        content_hash=SimHash(f"{raw_item.title}\n{content_text}").hash_str,
        source=raw_item.source_name,
        source_weight=raw_item.source_weight,
        published_at=raw_item.published_at,
        fetched_at=raw_item.collected_at,
        lang=str(raw_item.metadata.get("lang", "zh")),
        category=raw_item.metadata.get("category"),
        status=ItemStatus.PENDING.value,
        quality_score=0.0,
        is_duplicate=False,
        keywords=[],
        entities=[],
        extra_metadata={
            "content_type": raw_item.content_type.value,
            "author": raw_item.author,
            "tags": raw_item.tags,
            "images": [str(image) for image in raw_item.images],
            "videos": [str(video) for video in raw_item.videos],
        },
        raw_data=raw_item.model_dump(mode="json"),
    )


def _build_trendradar_reader_config(ctx: typer.Context) -> dict:
    """Build TrendRadar reader config from sources.yaml/env/defaults."""
    sources_config = get_cli_sources_config(ctx)
    configured = find_enabled_source_config(sources_config, "trendradar")

    base_dir = Path(
        os.getenv("TRENDRADAR_BASE_DIR")
        or configured.get("base_dir")
        or configured.get("connection", {}).get("base_dir")
        or "/Users/zorro/TrendRadar/output"
    )

    quality = configured.get("quality", {})
    source_name = configured.get("name") or "trendradar"
    source_weight = float(quality.get("source_weight", configured.get("weight", 1.0)))

    return {
        "name": source_name,
        "base_dir": str(base_dir),
        "weight": source_weight,
    }


def _build_rss_reader_config(ctx: typer.Context) -> dict:
    """Build RSS reader config from sources.yaml."""
    sources_config = get_cli_sources_config(ctx)
    configured = find_enabled_source_config(sources_config, "rss")

    connection = configured.get("connection", {})
    collection = configured.get("collection", {})
    quality = configured.get("quality", {})

    feeds = []
    for feed in connection.get("feeds", []):
        url = feed.get("url")
        if not url:
            continue
        feeds.append({
            "name": feed.get("name", url),
            "url": url,
            "weight": float(feed.get("weight", 1.0)),
            "category": feed.get("category", "blog"),
        })

    source_name = configured.get("name") or "rss"
    source_weight = float(quality.get("source_weight", configured.get("weight", 1.0)))

    return {
        "name": source_name,
        "sources": feeds,
        "weight": source_weight,
        "fetch_content": bool(collection.get("fetch_content", True)),
        "timeout": int(connection.get("timeout", 30)),
        "max_items_per_fetch": int(collection.get("max_items_per_fetch", 100)),
        "max_total_items_per_run": int(collection.get("max_total_items_per_run", 300)),
        "min_entry_date_fresh_days": int(collection.get("min_entry_date_fresh_days", 30)),
    }


def _health_status_badge(status: str) -> str:
    """Render health status with stable rich color mapping."""
    mapping = {
        "ok": "[green]ok[/green]",
        "degraded": "[yellow]degraded[/yellow]",
        "down": "[red]down[/red]",
        "error": "[red]error[/red]",
        "empty": "[yellow]empty[/yellow]",
    }
    return mapping.get(status, f"[cyan]{status}[/cyan]")


def parse_date(date_str: str) -> datetime:
    """解析日期字符串"""
    formats = ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"]
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    raise ValueError(f"无法解析日期: {date_str}")


@app.callback(invoke_without_command=True)
def fetch_command(
    ctx: typer.Context,
    since: str = typer.Option(
        None,
        "--since",
        "-s",
        help="开始日期 (格式: YYYY-MM-DD)",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        "-u",
        help="结束日期 (格式: YYYY-MM-DD，默认为今天)",
    ),
    source: str = typer.Option(
        "trendradar",
        "--source",
        help="数据源名称 (trendradar/rss/all)",
    ),
    store: bool = typer.Option(
        True,
        "--store/--no-store",
        help="是否存储到数据库",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="试运行模式（不实际存储数据）",
    ),
) -> None:
    """
    从数据源采集数据

    支持从TrendRadar等数据源获取指定时间范围内的数据。
    """
    if ctx.invoked_subcommand is not None:
        return

    # 解析日期
    if since is None:
        # 默认获取过去7天的数据
        since_dt = datetime.now() - timedelta(days=7)
    else:
        since_dt = parse_date(since)

    if until is None:
        until_dt = datetime.now()
    else:
        until_dt = parse_date(until)
        # 设置为当天的最后一秒
        until_dt = until_dt.replace(hour=23, minute=59, second=59)

    console.print(Panel.fit(
        f"[bold blue]数据采集[/bold blue]\n"
        f"时间范围: {since_dt.strftime('%Y-%m-%d')} ~ {until_dt.strftime('%Y-%m-%d')}\n"
        f"数据源: {source}",
        border_style="blue",
    ))

    # 初始化存储
    storage = None
    if store and not dry_run:
        storage = get_storage_manager()
        console.print(f"[dim]数据库: {storage.db_path}[/dim]")

    # 根据数据源执行采集
    total_items = 0
    stored_items = 0

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:

            if source in ("trendradar", "all"):
                task = progress.add_task("[cyan]从 TrendRadar 采集数据...", total=None)

                config = _build_trendradar_reader_config(ctx)
                reader = get_trendradar_reader(config)

                if not reader.connect():
                    console.print("[red]无法连接到 TrendRadar 数据源[/red]")
                    raise typer.Exit(1)

                # 采集数据
                items = list(reader.fetch_since(since_dt, until_dt))
                total_items += len(items)

                progress.update(task, description=f"[cyan]采集到 {len(items)} 条数据")

                # 存储数据
                if store and not dry_run and items:
                    db_items = [_build_db_item(item) for item in items]

                    stored_count = storage.save_items(db_items)
                    stored_items += stored_count
                    progress.update(task, description=f"[green]已存储 {stored_count} 条数据")

                reader.close()

            if source in ("rss", "all"):
                task = progress.add_task("[cyan]从 RSS 订阅源采集数据...", total=None)
                config = _build_rss_reader_config(ctx)

                if not config.get("sources"):
                    progress.update(task, description="[yellow]RSS 源未配置或为空[/yellow]")
                else:
                    reader = get_rss_reader(config)

                    if not reader.connect():
                        console.print("[red]无法连接到 RSS 数据源[/red]")
                        raise typer.Exit(1)

                    items = list(reader.fetch_since(since_dt, until_dt))
                    total_items += len(items)
                    progress.update(task, description=f"[cyan]采集到 {len(items)} 条 RSS 数据")

                    if store and not dry_run and items:
                        db_items = [_build_db_item(item) for item in items]
                        stored_count = storage.save_items(db_items)
                        stored_items += stored_count
                        progress.update(task, description=f"[green]已存储 {stored_count} 条 RSS 数据")

                    reader.close()

    except Exception as e:
        logger.error(f"数据采集失败: {e}", exc_info=True)
        console.print(f"[red]数据采集失败: {e}[/red]")
        raise typer.Exit(1)

    finally:
        if storage:
            storage.close()

    # 显示结果
    console.print("\n[bold]采集结果:[/bold]")
    result_table = Table(show_header=True, header_style="bold magenta")
    result_table.add_column("指标", style="cyan")
    result_table.add_column("数值", style="green")

    result_table.add_row("总采集数", str(total_items))
    if store and not dry_run:
        result_table.add_row("成功存储", str(stored_items))
    result_table.add_row("时间范围", f"{since_dt.strftime('%Y-%m-%d')} ~ {until_dt.strftime('%Y-%m-%d')}")
    result_table.add_row("数据源", source)

    console.print(result_table)

    if dry_run:
        console.print("\n[yellow]试运行模式，数据未实际存储[/yellow]")


@app.command(name="sources")
def list_sources() -> None:
    """
    列出可用的数据源
    """
    console.print(Panel.fit(
        "[bold blue]可用数据源[/bold blue]",
        border_style="blue",
    ))

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("数据源", style="cyan")
    table.add_column("类型", style="green")
    table.add_column("状态", style="yellow")
    table.add_column("描述", style="white")

    sources_config = get_cli_sources_config(None)
    trendradar_cfg = find_enabled_source_config(sources_config, "trendradar")
    trendradar_path = Path(
        os.getenv("TRENDRADAR_BASE_DIR")
        or trendradar_cfg.get("base_dir")
        or trendradar_cfg.get("connection", {}).get("base_dir")
        or "/Users/zorro/TrendRadar/output"
    )
    trendradar_status = "[green]可用[/green]" if trendradar_path.exists() else "[red]不可用[/red]"
    table.add_row(
        "trendradar",
        "本地SQLite",
        trendradar_status,
        f"TrendRadar热榜和RSS数据 ({trendradar_path})",
    )

    rss_cfg = _build_rss_reader_config(None)
    rss_feeds = rss_cfg.get("sources", [])
    rss_status = "[yellow]未配置[/yellow]"
    rss_desc = f"RSS订阅源（{len(rss_feeds)} feeds）"
    if rss_feeds:
        try:
            reader = get_rss_reader(rss_cfg)
            health = reader.health_check()
            details = health.get("details", {})
            sources = details.get("sources", [])
            healthy = sum(1 for source in sources if source.get("status") == "ok")
            total = details.get("total_sources", len(rss_feeds))
            rss_status = _health_status_badge(health.get("status", "ok"))
            rss_desc = f"RSS订阅源（{len(rss_feeds)} feeds, healthy {healthy}/{total}）"
        except Exception as e:
            rss_status = "[red]不可用[/red]"
            rss_desc = f"RSS订阅源（{len(rss_feeds)} feeds, 健康检查失败: {e}）"
        finally:
            try:
                reader.close()
            except Exception:
                pass

    table.add_row(
        "rss",
        "RSS Feed",
        rss_status,
        rss_desc,
    )

    console.print(table)


@app.command(name="health")
def health_check(
    ctx: typer.Context,
    source: str = typer.Option(
        "all",
        "--source",
        "-s",
        help="要检查的数据源",
    ),
) -> None:
    """
    检查数据源健康状态
    """
    console.print(Panel.fit(
        "[bold blue]数据源健康检查[/bold blue]",
        border_style="blue",
    ))

    if source in ("trendradar", "all"):
        config = _build_trendradar_reader_config(ctx)
        reader = get_trendradar_reader(config)

        try:
            health = reader.health_check()

            table = Table(show_header=True, header_style="bold magenta")
            table.add_column("属性", style="cyan")
            table.add_column("值", style="green")

            table.add_row("数据源", "TrendRadar")
            table.add_row("状态", _health_status_badge(health["status"]))
            table.add_row("延迟", f"{health.get('latency_ms', 'N/A')} ms")
            table.add_row("消息", health.get("message", ""))

            if "details" in health:
                for key, value in health["details"].items():
                    table.add_row(key, str(value))

            console.print(table)

        except Exception as e:
            console.print(f"[red]健康检查失败: {e}[/red]")

        finally:
            reader.close()

    if source in ("rss", "all"):
        config = _build_rss_reader_config(ctx)
        feeds = config.get("sources", [])

        if not feeds:
            console.print("[yellow]RSS 源未配置，跳过检查[/yellow]")
            return

        reader = get_rss_reader(config)
        try:
            health = reader.health_check()

            summary = Table(show_header=True, header_style="bold magenta")
            summary.add_column("属性", style="cyan")
            summary.add_column("值", style="green")
            summary.add_row("数据源", "RSS")
            summary.add_row("状态", _health_status_badge(health.get("status", "unknown")))
            summary.add_row("延迟", f"{health.get('latency_ms', 'N/A')} ms")
            summary.add_row("消息", health.get("message", ""))
            summary.add_row("配置源数", str(len(feeds)))
            console.print(summary)

            details = health.get("details", {})
            source_rows = details.get("sources", [])
            if source_rows:
                source_table = Table(show_header=True, header_style="bold magenta")
                source_table.add_column("Feed", style="cyan")
                source_table.add_column("状态", style="yellow")
                source_table.add_column("HTTP", style="green")
                source_table.add_column("Entries", style="white")

                for item in source_rows:
                    source_table.add_row(
                        item.get("name", "-"),
                        _health_status_badge(item.get("status", "unknown")),
                        str(item.get("http_status", "-")),
                        str(item.get("entries_count", 0)),
                    )
                console.print(source_table)

        except Exception as e:
            console.print(f"[red]RSS 健康检查失败: {e}[/red]")
        finally:
            reader.close()
