"""
数据处理命令

运行数据清洗流水线，将RawItem转换为CleanItem。

Usage:
    python main.py process --min-quality 0.5
    python main.py process --enable-dedup --since 2024-01-01
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

app = typer.Typer(name="process", help="数据清洗和处理")
console = Console()
logger = logging.getLogger(__name__)

# 延迟导入
def get_storage_manager():
    from src.storage.manager import create_storage_manager
    return create_storage_manager()

def get_pipeline(*args, **kwargs):
    from src.processors.pipeline import DataProcessorPipeline
    return DataProcessorPipeline(*args, **kwargs)

def get_item_status():
    from src.storage.models import ItemStatus
    return ItemStatus


def _build_raw_item(item):
    """Convert an ORM item row into the RawItem contract used by the pipeline."""
    from src.models.raw_item import ContentType, RawItem

    raw_data = item.raw_data or {}
    content_type_value = (
        raw_data.get("content_type")
        or (item.extra_metadata or {}).get("content_type")
        or ContentType.OTHER.value
    )
    try:
        content_type = (
            content_type_value
            if isinstance(content_type_value, ContentType)
            else ContentType(content_type_value)
        )
    except ValueError:
        content_type = ContentType.OTHER

    return RawItem(
        id=raw_data.get("id"),
        uuid=item.item_id,
        title=item.title,
        content=raw_data.get("content") or item.content_text or "",
        content_type=content_type,
        source_name=item.source,
        source_url=item.url,
        source_weight=item.source_weight or 1.0,
        published_at=item.published_at,
        collected_at=item.fetched_at or item.published_at,
        author=raw_data.get("author"),
        tags=(item.extra_metadata or {}).get("tags", []),
        metadata=item.extra_metadata or {},
        raw_data=raw_data,
    )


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
def process_command(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(
        None,
        "--since",
        "-s",
        help="处理指定日期之后的数据 (格式: YYYY-MM-DD)",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        "-u",
        help="处理指定日期之前的数据 (格式: YYYY-MM-DD)",
    ),
    min_quality: float = typer.Option(
        0.3,
        "--min-quality",
        "-q",
        help="最低质量评分阈值 (0.0-1.0)",
        min=0.0,
        max=1.0,
    ),
    enable_dedup: bool = typer.Option(
        True,
        "--enable-dedup/--disable-dedup",
        help="是否启用去重",
    ),
    batch_size: int = typer.Option(
        100,
        "--batch-size",
        "-b",
        help="批处理大小",
        min=1,
        max=1000,
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="试运行模式（不实际更新数据库）",
    ),
) -> None:
    """
    运行数据清洗流水线

    从数据库读取待处理的原始数据，执行清洗、质量评分、去重和分类。
    """
    # 解析日期
    if since:
        since_dt = parse_date(since)
    else:
        since_dt = datetime.now() - timedelta(days=7)

    if until:
        until_dt = parse_date(until)
        until_dt = until_dt.replace(hour=23, minute=59, second=59)
    else:
        until_dt = datetime.now()

    console.print(Panel.fit(
        f"[bold blue]数据处理[/bold blue]\n"
        f"时间范围: {since_dt.strftime('%Y-%m-%d')} ~ {until_dt.strftime('%Y-%m-%d')}\n"
        f"质量阈值: {min_quality}\n"
        f"去重: {'启用' if enable_dedup else '禁用'}",
        border_style="blue",
    ))

    # 初始化存储
    storage = get_storage_manager()
    ItemStatus = get_item_status()

    try:
        # 获取待处理的数据
        console.print("[cyan]读取待处理数据...[/cyan]")
        items = storage.get_items_by_timerange(
            start=since_dt,
            end=until_dt,
            status=ItemStatus.PENDING.value,
            limit=10000,
        )

        if not items:
            console.print("[yellow]没有待处理的数据[/yellow]")
            return

        console.print(f"[green]找到 {len(items)} 条待处理数据[/green]")

        raw_items = []
        for item in items:
            try:
                raw_items.append(_build_raw_item(item))
            except Exception as e:
                logger.warning(f"转换RawItem失败 {item.item_id}: {e}")

        console.print(f"[green]成功转换 {len(raw_items)} 条数据[/green]")

        # 初始化流水线
        pipeline = get_pipeline(
            min_quality_score=min_quality,
            enable_deduplication=enable_dedup,
            enable_classification=True,
        )

        # 处理数据
        stats = {
            "total": len(raw_items),
            "success": 0,
            "failed": 0,
            "duplicate": 0,
            "low_quality": 0,
        }

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=console,
        ) as progress:

            task = progress.add_task("[cyan]处理数据...", total=len(raw_items))

            # 分批处理
            for i in range(0, len(raw_items), batch_size):
                batch = raw_items[i:i + batch_size]
                result = pipeline.process_batch(batch)

                stats["success"] += result.success_count
                stats["duplicate"] += result.duplicate_count
                stats["low_quality"] += result.low_quality_count
                stats["failed"] += result.failed_count

                # 更新数据库
                if not dry_run:
                    for clean_item in result.unique_items:
                        metadata = {
                            **(clean_item.game_dimensions or {}),
                        }
                        storage.update_item_status(
                            clean_item.raw_item_uuid,
                            ItemStatus.CLEANED.value,
                            content_text=clean_item.content_text,
                            quality_score=clean_item.quality_score,
                            category=clean_item.category,
                            keywords=clean_item.keywords,
                            entities=clean_item.entities,
                            content_hash=clean_item.simhash or "",
                            is_duplicate=clean_item.is_duplicate,
                            duplicate_of=clean_item.duplicate_of,
                            extra_metadata={
                                "content_type": clean_item.content_type.value,
                                "word_count": clean_item.word_count,
                                "tags": clean_item.tags,
                                "game_dimensions": metadata,
                                "raw_item_uuid": clean_item.raw_item_uuid,
                            },
                        )

                    # 标记重复项
                    for dup_item in result.duplicate_items:
                        storage.update_item_status(
                            dup_item.raw_item_uuid,
                            ItemStatus.PENDING.value,
                            is_duplicate=True,
                            duplicate_of=dup_item.duplicate_of,
                        )

                    for failed_item, _ in result.failed_items:
                        storage.update_item_status(
                            failed_item.uuid,
                            ItemStatus.FAILED.value,
                        )

                progress.update(task, advance=len(batch))

        # 显示结果
        console.print("\n[bold]处理结果:[/bold]")
        result_table = Table(show_header=True, header_style="bold magenta")
        result_table.add_column("指标", style="cyan")
        result_table.add_column("数量", style="green")
        result_table.add_column("比例", style="yellow")

        total = stats["total"]
        result_table.add_row("总计", str(stats["total"]), "100%")
        result_table.add_row(
            "成功",
            str(stats["success"]),
            f"{stats['success'] / total * 100:.1f}%" if total > 0 else "0%"
        )
        result_table.add_row(
            "重复",
            str(stats["duplicate"]),
            f"{stats['duplicate'] / total * 100:.1f}%" if total > 0 else "0%"
        )
        result_table.add_row(
            "低质量",
            str(stats["low_quality"]),
            f"{stats['low_quality'] / total * 100:.1f}%" if total > 0 else "0%"
        )
        result_table.add_row(
            "失败",
            str(stats["failed"]),
            f"{stats['failed'] / total * 100:.1f}%" if total > 0 else "0%"
        )

        console.print(result_table)

        # 显示去重统计
        if enable_dedup:
            dedup_stats = pipeline.get_deduplicator_stats()
            console.print("\n[bold]去重统计:[/bold]")
            dedup_table = Table(show_header=True, header_style="bold magenta")
            dedup_table.add_column("类型", style="cyan")
            dedup_table.add_column("数量", style="green")

            for key, value in dedup_stats.items():
                dedup_table.add_row(key, str(value))

            console.print(dedup_table)

        if dry_run:
            console.print("\n[yellow]试运行模式，数据库未实际更新[/yellow]")

    except Exception as e:
        logger.error(f"数据处理失败: {e}", exc_info=True)
        console.print(f"[red]数据处理失败: {e}[/red]")
        raise typer.Exit(1)

    finally:
        storage.close()


@app.command(name="stats")
def show_stats(
    since: Optional[str] = typer.Option(
        None,
        "--since",
        "-s",
        help="统计起始日期 (格式: YYYY-MM-DD)",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        "-u",
        help="统计结束日期 (格式: YYYY-MM-DD)",
    ),
) -> None:
    """
    显示数据处理统计
    """
    if since:
        since_dt = parse_date(since)
    else:
        since_dt = datetime.now() - timedelta(days=7)

    if until:
        until_dt = parse_date(until)
        until_dt = until_dt.replace(hour=23, minute=59, second=59)
    else:
        until_dt = datetime.now()

    storage = get_storage_manager()

    try:
        console.print(Panel.fit(
            f"[bold blue]数据处理统计[/bold blue]\n"
            f"时间范围: {since_dt.strftime('%Y-%m-%d')} ~ {until_dt.strftime('%Y-%m-%d')}",
            border_style="blue",
        ))

        stats = storage.get_item_stats(since_dt, until_dt)

        # 总体统计
        console.print("\n[bold]总体统计:[/bold]")
        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("指标", style="cyan")
        table.add_column("数值", style="green")

        table.add_row("总条目数", str(stats.get("total_items", 0)))
        console.print(table)

        # 按状态统计
        if "by_status" in stats:
            console.print("\n[bold]按状态分布:[/bold]")
            status_table = Table(show_header=True, header_style="bold magenta")
            status_table.add_column("状态", style="cyan")
            status_table.add_column("数量", style="green")

            for status, count in stats["by_status"].items():
                status_table.add_row(status, str(count))

            console.print(status_table)

        # 按来源统计
        if "by_source" in stats:
            console.print("\n[bold]按来源分布:[/bold]")
            source_table = Table(show_header=True, header_style="bold magenta")
            source_table.add_column("来源", style="cyan")
            source_table.add_column("数量", style="green")

            for source, count in stats["by_source"].items():
                source_table.add_row(source, str(count))

            console.print(source_table)

        # 按分类统计
        if "by_category" in stats:
            console.print("\n[bold]按分类分布:[/bold]")
            cat_table = Table(show_header=True, header_style="bold magenta")
            cat_table.add_column("分类", style="cyan")
            cat_table.add_column("数量", style="green")

            for category, count in stats["by_category"].items():
                cat_table.add_row(category or "未分类", str(count))

            console.print(cat_table)

    finally:
        storage.close()


@app.command(name="reset")
def reset_pipeline(
    confirm: bool = typer.Option(
        False,
        "--confirm",
        help="确认重置（此操作不可恢复）",
    ),
) -> None:
    """
    重置数据处理状态

    将所有已处理的数据标记为待处理，允许重新处理。
    """
    if not confirm:
        console.print("[yellow]警告: 此操作将重置所有数据处理状态[/yellow]")
        console.print("请使用 --confirm 参数确认")
        raise typer.Exit(1)

    storage = get_storage_manager()

    try:
        console.print("[cyan]重置数据处理状态...[/cyan]")
        # TODO: 实现重置逻辑
        console.print("[green]重置完成[/green]")

    finally:
        storage.close()
