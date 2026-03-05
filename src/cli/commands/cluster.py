"""
聚类分析命令

执行数据聚类和热度计算。

Usage:
    python main.py cluster --algorithm kmeans --n-clusters 6
    python main.py cluster --algorithm keyword --since 2024-01-01
"""

import logging
from datetime import datetime, timedelta
from typing import List, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

from src.models.report import ReportType
from src.reports.workflow import period_for_start

app = typer.Typer(name="cluster", help="聚类分析")
console = Console()
logger = logging.getLogger(__name__)

# 延迟导入
def get_storage_manager():
    from src.storage.manager import create_storage_manager
    return create_storage_manager()

def get_cluster_engine(*args, **kwargs):
    from src.clustering.engine import ClusterEngine
    return ClusterEngine(*args, **kwargs)

def get_item_status():
    from src.storage.models import ItemStatus
    return ItemStatus


def _resolve_week_period(target: datetime) -> str:
    """Resolve storage week key consistently with report generation workflow."""
    return period_for_start(target, ReportType.WEEKLY)


def _build_clean_item(item):
    """Convert an ORM item row into the CleanItem contract used by clustering."""
    from src.models.clean_item import CleanItem
    from src.models.raw_item import ContentType

    metadata = item.extra_metadata or {}
    raw_data = item.raw_data or {}
    content_type_value = metadata.get("content_type") or raw_data.get("content_type") or ContentType.OTHER.value
    try:
        content_type = (
            content_type_value
            if isinstance(content_type_value, ContentType)
            else ContentType(content_type_value)
        )
    except ValueError:
        content_type = ContentType.OTHER

    content = raw_data.get("content") or item.content_text or item.title
    word_count = metadata.get("word_count")
    if not isinstance(word_count, int):
        word_count = len((item.content_text or "").split())

    return CleanItem(
        uuid=item.item_id,
        title=item.title,
        content=content,
        content_text=item.content_text or content,
        content_type=content_type,
        source_name=item.source,
        source_url=item.url,
        source_weight=item.source_weight or 1.0,
        published_at=item.published_at,
        collected_at=item.fetched_at or item.published_at,
        processed_at=item.updated_at or item.fetched_at or item.published_at,
        quality_score=item.quality_score or 0.0,
        is_duplicate=item.is_duplicate,
        duplicate_of=item.duplicate_of,
        simhash=item.content_hash,
        keywords=item.keywords or [],
        entities=item.entities or [],
        word_count=word_count,
        category=item.category,
        tags=metadata.get("tags", []),
        game_dimensions=metadata.get("game_dimensions", {}),
        status=item.status,
        raw_item_uuid=metadata.get("raw_item_uuid", item.item_id),
    )


def _build_db_cluster(cluster, week_str: str):
    """Map a clustering result into the current ORM cluster schema."""
    from src.storage.models import Cluster as DBCluster

    return DBCluster(
        cluster_id=cluster.id,
        week=week_str,
        topic_label=cluster.representative_title,
        category=None,
        item_ids=cluster.item_uuids,
        keywords=cluster.topic_keywords,
        centroid=cluster.centroid,
        start_time=cluster.start_time,
        end_time=cluster.end_time,
        trend_signal={
            "heat_score": cluster.heat_score,
            "heat_factors": cluster.heat_factors,
            "change_marker": cluster.change_marker,
            "prev_week_heat": cluster.prev_week_heat,
            "heat_change_ratio": cluster.heat_change_ratio,
        },
        source_distribution=cluster.source_distribution,
        sentiment_distribution=cluster.sentiment_distribution,
        report_type="weekly",
        is_featured=cluster.is_featured,
        summary_id=cluster.summary_id,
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
def cluster_command(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(
        None,
        "--since",
        "-s",
        help="聚类起始日期 (格式: YYYY-MM-DD)",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        "-u",
        help="聚类结束日期 (格式: YYYY-MM-DD)",
    ),
    algorithm: str = typer.Option(
        "auto",
        "--algorithm",
        "-a",
        help="聚类算法 (auto/kmeans/keyword)",
    ),
    n_clusters: int = typer.Option(
        6,
        "--n-clusters",
        "-n",
        help="聚类数量（KMeans算法）",
        min=2,
        max=20,
    ),
    min_heat_score: float = typer.Option(
        0.0,
        "--min-heat",
        help="最小热度阈值",
        min=0.0,
        max=1.0,
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="试运行模式（不实际存储结果）",
    ),
) -> None:
    """
    执行聚类分析

    对清洗后的数据进行聚类，计算热度，并追踪变化。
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

    # 计算周标识
    week_str = _resolve_week_period(since_dt)

    console.print(Panel.fit(
        f"[bold blue]聚类分析[/bold blue]\n"
        f"时间范围: {since_dt.strftime('%Y-%m-%d')} ~ {until_dt.strftime('%Y-%m-%d')}\n"
        f"周标识: {week_str}\n"
        f"算法: {algorithm}\n"
        f"聚类数: {n_clusters if algorithm == 'kmeans' else 'auto'}",
        border_style="blue",
    ))

    # 初始化存储
    storage = get_storage_manager()
    ItemStatus = get_item_status()

    try:
        # 获取已处理的数据
        console.print("[cyan]读取已处理数据...[/cyan]")
        items = storage.get_items_by_timerange(
            start=since_dt,
            end=until_dt,
            status=ItemStatus.CLEANED.value,
            limit=10000,
        )
        items = [
            item for item in items
            if not item.is_duplicate and (item.content_text or "").strip()
        ]

        if not items:
            console.print("[yellow]没有可用的数据[/yellow]")
            return

        console.print(f"[green]找到 {len(items)} 条已处理数据[/green]")

        # 转换为CleanItem
        clean_items: List[CleanItem] = []
        for item in items:
            try:
                clean_items.append(_build_clean_item(item))
            except Exception as e:
                logger.warning(f"转换CleanItem失败 {item.item_id}: {e}")

        console.print(f"[green]成功转换 {len(clean_items)} 条数据[/green]")

        if len(clean_items) < 3:
            console.print("[yellow]数据量太少，无法进行聚类（至少需要3条）[/yellow]")
            return

        # 初始化聚类引擎
        engine = get_cluster_engine(config={
            "algorithm": algorithm,
            "n_clusters": n_clusters,
        })

        # 执行聚类
        console.print("[cyan]执行聚类...[/cyan]")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:

            task = progress.add_task("[cyan]聚类分析中...", total=None)

            try:
                clusters = engine.cluster(
                    items=clean_items,
                    reference_time=until_dt,
                )

                progress.update(task, description=f"[green]生成 {len(clusters)} 个聚类")

            except Exception as e:
                logger.error(f"聚类失败: {e}", exc_info=True)
                console.print(f"[red]聚类失败: {e}[/red]")
                raise typer.Exit(1)

        # 过滤低热度聚类
        if min_heat_score > 0:
            clusters = [c for c in clusters if c.heat_score >= min_heat_score]
            console.print(f"[green]过滤后剩余 {len(clusters)} 个聚类[/green]")

        # 显示聚类结果
        console.print("\n[bold]聚类结果:[/bold]")
        cluster_table = Table(show_header=True, header_style="bold magenta")
        cluster_table.add_column("排名", style="cyan", justify="right")
        cluster_table.add_column("主题", style="green")
        cluster_table.add_column("关键词", style="yellow")
        cluster_table.add_column("条目数", style="blue", justify="right")
        cluster_table.add_column("热度", style="red", justify="right")

        for i, cluster in enumerate(clusters[:10], 1):
            keywords_str = ", ".join(cluster.topic_keywords[:3])
            cluster_table.add_row(
                str(i),
                cluster.representative_title[:40] + "..." if len(cluster.representative_title) > 40 else cluster.representative_title,
                keywords_str,
                str(cluster.item_count),
                f"{cluster.heat_score:.2f}",
            )

        console.print(cluster_table)

        # 存储聚类结果
        if not dry_run:
            console.print("[cyan]存储聚类结果...[/cyan]")

            db_clusters = [_build_db_cluster(cluster, week_str) for cluster in clusters]

            stored_count = storage.save_clusters(db_clusters)
            console.print(f"[green]已存储 {stored_count} 个聚类[/green]")
            for cluster in clusters:
                for item_id in cluster.item_uuids:
                    storage.update_item_status(item_id, ItemStatus.CLUSTERED.value)

        # 显示统计信息
        stats = engine.get_cluster_statistics()
        console.print("\n[bold]聚类统计:[/bold]")
        stats_table = Table(show_header=True, header_style="bold magenta")
        stats_table.add_column("指标", style="cyan")
        stats_table.add_column("值", style="green")

        stats_table.add_row("算法", stats.get("algorithm", algorithm))
        stats_table.add_row("聚类数", str(stats.get("n_clusters", len(clusters))))
        stats_table.add_row("总条目数", str(stats.get("total_items", len(clean_items))))

        if "cluster_sizes" in stats:
            sizes = stats["cluster_sizes"]
            if sizes:
                stats_table.add_row("平均聚类大小", f"{sum(sizes) / len(sizes):.1f}")

        console.print(stats_table)

        if dry_run:
            console.print("\n[yellow]试运行模式，聚类结果未实际存储[/yellow]")

    except Exception as e:
        logger.error(f"聚类分析失败: {e}", exc_info=True)
        console.print(f"[red]聚类分析失败: {e}[/red]")
        raise typer.Exit(1)

    finally:
        storage.close()


@app.command(name="list")
def list_clusters(
    week: Optional[str] = typer.Option(
        None,
        "--week",
        "-w",
        help="周标识 (格式: YYYY-WW)",
    ),
    limit: int = typer.Option(
        20,
        "--limit",
        "-l",
        help="显示数量限制",
        min=1,
        max=100,
    ),
) -> None:
    """
    列出已生成的聚类
    """
    if week is None:
        week = _resolve_week_period(datetime.now())

    storage = get_storage_manager()

    try:
        console.print(Panel.fit(
            f"[bold blue]聚类列表[/bold blue]\n"
            f"周标识: {week}",
            border_style="blue",
        ))

        clusters = storage.get_clusters_by_week(week)

        if not clusters:
            console.print("[yellow]该周没有聚类数据[/yellow]")
            return

        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("ID", style="dim")
        table.add_column("主题", style="green")
        table.add_column("分类", style="cyan")
        table.add_column("条目数", style="blue", justify="right")
        table.add_column("热度", style="red", justify="right")
        table.add_column("重点", style="yellow")

        for cluster in clusters[:limit]:
            trend_signal = cluster.trend_signal or {}
            heat_score = trend_signal.get("heat_score", 0)

            table.add_row(
                cluster.cluster_id[:8] + "...",
                cluster.topic_label[:30] + "..." if len(cluster.topic_label) > 30 else cluster.topic_label,
                cluster.category or "未分类",
                str(len(cluster.item_ids)),
                f"{heat_score:.2f}",
                "★" if cluster.is_featured else "",
            )

        console.print(table)
        console.print(f"\n共 {len(clusters)} 个聚类")

    finally:
        storage.close()


@app.command(name="info")
def cluster_info(
    cluster_id: str = typer.Argument(..., help="聚类ID"),
) -> None:
    """
    查看聚类详细信息
    """
    storage = get_storage_manager()

    try:
        cluster = storage.get_cluster(cluster_id)

        if not cluster:
            console.print(f"[red]未找到聚类: {cluster_id}[/red]")
            raise typer.Exit(1)

        console.print(Panel.fit(
            f"[bold blue]聚类详情[/bold blue]",
            border_style="blue",
        ))

        # 基本信息
        console.print(f"\n[bold]基本信息:[/bold]")
        console.print(f"  ID: {cluster.cluster_id}")
        console.print(f"  主题: {cluster.topic_label}")
        console.print(f"  分类: {cluster.category or '未分类'}")
        console.print(f"  周标识: {cluster.week}")

        # 热度信息
        trend_signal = cluster.trend_signal or {}
        console.print(f"\n[bold]热度信息:[/bold]")
        console.print(f"  热度分数: {trend_signal.get('heat_score', 0):.2f}")
        console.print(f"  变化标记: {trend_signal.get('change_marker', 'N/A')}")
        console.print(f"  变化比例: {trend_signal.get('heat_change_ratio', 'N/A')}")

        # 关键词
        if cluster.keywords:
            console.print(f"\n[bold]关键词:[/bold]")
            console.print(f"  {', '.join(cluster.keywords)}")

        # 来源分布
        if cluster.source_distribution:
            console.print(f"\n[bold]来源分布:[/bold]")
            for source, count in cluster.source_distribution.items():
                console.print(f"  {source}: {count}")

        # 情感分布
        if cluster.sentiment_distribution:
            console.print(f"\n[bold]情感分布:[/bold]")
            for sentiment, count in cluster.sentiment_distribution.items():
                console.print(f"  {sentiment}: {count}")

        # 关联条目
        console.print(f"\n[bold]关联条目 ({len(cluster.item_ids)}):[/bold]")
        for item_id in cluster.item_ids[:10]:
            item = storage.get_item(item_id)
            if item:
                console.print(f"  - {item.title[:50]}...")

        if len(cluster.item_ids) > 10:
            console.print(f"  ... 还有 {len(cluster.item_ids) - 10} 条")

    finally:
        storage.close()
