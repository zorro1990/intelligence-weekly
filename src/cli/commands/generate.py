"""
报告生成命令

调用LLM分析聚类内容并生成报告。

Usage:
    python main.py generate --format both --output ./reports
    python main.py generate --type weekly --template weekly
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.cli.runtime_config import get_cli_runtime_config
from src.models.report import ReportType
from src.reports.workflow import build_db_report as _build_db_report
from src.reports.workflow import generate_report_artifacts

app = typer.Typer(name="generate", help="生成报告")
console = Console()
logger = logging.getLogger(__name__)

# 延迟导入
def get_storage_manager():
    from src.storage.manager import create_storage_manager
    return create_storage_manager()

def get_llm_provider(*args, **kwargs):
    from src.llm.provider import LiteLLMProvider
    return LiteLLMProvider(*args, **kwargs)

def get_llm_analyzer(*args, **kwargs):
    from src.llm.analyzer import LLMAnalyzer
    return LLMAnalyzer(*args, **kwargs)


def _resolve_formats(format_option: str) -> list[str]:
    """Resolve file formats from CLI option."""
    if format_option == "markdown":
        return ["markdown"]
    if format_option == "html":
        return ["html"]
    return ["markdown", "html"]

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
def generate_command(
    ctx: typer.Context,
    report_type: str = typer.Option(
        "weekly",
        "--type",
        "-t",
        help="报告类型 (daily/weekly/topic)",
    ),
    since: Optional[str] = typer.Option(
        None,
        "--since",
        "-s",
        help="报告起始日期 (格式: YYYY-MM-DD)",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        "-u",
        help="报告结束日期 (格式: YYYY-MM-DD)",
    ),
    format: str = typer.Option(
        "both",
        "--format",
        "-f",
        help="输出格式 (markdown/html/both)",
    ),
    output: Optional[str] = typer.Option(
        None,
        "--output",
        "-o",
        help="输出目录",
    ),
    template: Optional[str] = typer.Option(
        None,
        "--template",
        help="报告模板名称",
    ),
    keywords: Optional[str] = typer.Option(
        None,
        "--keywords",
        "-k",
        help="专题报告关键词（逗号分隔）",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="试运行模式（不实际生成文件）",
    ),
    model: Optional[str] = typer.Option(
        None,
        "--model",
        help="覆盖配置中的 LLM 模型名（如 gpt-4o-mini）",
    ),
) -> None:
    """
    生成情报报告

    对聚类结果进行LLM分析，生成结构化报告。
    """
    # 解析日期
    if since:
        start_date = parse_date(since)
    else:
        # 默认上周
        start_date = datetime.now() - timedelta(days=7)

    if until:
        end_date = parse_date(until)
        end_date = end_date.replace(hour=23, minute=59, second=59)
    else:
        end_date = datetime.now()

    # 解析报告类型
    try:
        report_type_enum = ReportType(report_type)
    except ValueError:
        console.print(f"[red]无效的报告类型: {report_type}[/red]")
        console.print("可用类型: daily, weekly, topic")
        raise typer.Exit(1)

    runtime_config = get_cli_runtime_config(ctx)
    reports_config = runtime_config.get("reports", {})
    app_config = runtime_config.get("app", {})
    llm_config = runtime_config.get("llm", {})
    model_name = model or os.getenv("DEFAULT_LLM_MODEL") or llm_config.get("default_model", "gpt-4o-mini")
    output_dir = output or os.getenv("INTELLIGENCE_REPORTS_DIR") or reports_config.get("output_dir") or "output/reports"
    formats = _resolve_formats(format)

    # 计算周标识
    week_str = f"{start_date.isocalendar()[0]}-W{start_date.isocalendar()[1]:02d}"

    console.print(Panel.fit(
        f"[bold blue]报告生成[/bold blue]\n"
        f"类型: {report_type}\n"
        f"时间范围: {start_date.strftime('%Y-%m-%d')} ~ {end_date.strftime('%Y-%m-%d')}\n"
        f"周标识: {week_str}\n"
        f"格式: {', '.join(formats)}\n"
        f"输出目录: {output_dir}\n"
        f"模型: {model_name}\n"
        f"模式: {'dry-run' if dry_run else 'persist'}",
        border_style="blue",
    ))

    # 初始化存储
    storage = get_storage_manager()

    try:

        # 初始化LLM提供者
        try:
            from src.llm.provider import LiteLLMProvider

            provider = LiteLLMProvider.create_from_config(
                runtime_config,
                model_name=model_name,
            )
            analyzer = get_llm_analyzer(provider)
        except Exception as e:
            console.print(f"[yellow]LLM初始化失败: {e}[/yellow]")
            console.print("[yellow]将使用默认摘要生成[/yellow]")
            analyzer = None

        # 解析关键词（专题报告）
        filter_keywords = None
        if keywords:
            filter_keywords = [k.strip() for k in keywords.split(",")]

        if template:
            console.print("[yellow]自定义模板参数暂未启用，当前使用默认模板映射[/yellow]")

        console.print("[cyan]生成报告...[/cyan]")
        report = generate_report_artifacts(
            storage,
            report_type=report_type_enum,
            start_date=start_date,
            end_date=end_date,
            title=None,
            keywords=filter_keywords,
            llm_analyzer=analyzer,
            output_dir=output_dir,
            template_dir="src/reports/templates",
            formats=formats,
            persist=not dry_run,
            company_name=app_config.get("company", {}).get("name", "游戏公司"),
        )

        if dry_run:
            console.print("\n[yellow]dry-run: 已完成报告构建预览，未写入数据库或文件[/yellow]")

        console.print(f"[green]报告构建完成: {report.title}[/green]")
        console.print("\n[bold]报告文件:[/bold]")
        if report.markdown_path:
            console.print(f"  [green]✓[/green] markdown: {report.markdown_path}")
        if report.html_path:
            console.print(f"  [green]✓[/green] html: {report.html_path}")
        if dry_run and not report.markdown_path and not report.html_path:
            console.print("  [yellow]未输出文件（dry-run）[/yellow]")

        # 显示报告统计
        console.print("\n[bold]报告统计:[/bold]")
        stats_table = Table(show_header=True, header_style="bold magenta")
        stats_table.add_column("指标", style="cyan")
        stats_table.add_column("数值", style="green")

        stats_table.add_row("聚类数", str(report.statistics.get("total_clusters", 0)))
        stats_table.add_row("重点聚类数", str(len(report.featured_clusters)))
        stats_table.add_row("章节数", str(len(report.sections)))

        if report.statistics:
            stats_table.add_row("总条目数", str(report.statistics.get("total_items", 0)))
            stats_table.add_row("平均热度", f"{report.statistics.get('avg_heat_score', 0):.2f}")

        console.print(stats_table)

    except Exception as e:
        logger.error(f"报告生成失败: {e}", exc_info=True)
        console.print(f"[red]报告生成失败: {e}[/red]")
        raise typer.Exit(1)

    finally:
        storage.close()


@app.command(name="list")
def list_reports(
    report_type: Optional[str] = typer.Option(
        None,
        "--type",
        "-t",
        help="报告类型过滤",
    ),
    limit: int = typer.Option(
        10,
        "--limit",
        "-l",
        help="显示数量限制",
        min=1,
        max=100,
    ),
) -> None:
    """
    列出已生成的报告
    """
    storage = get_storage_manager()

    try:
        console.print(Panel.fit(
            "[bold blue]报告列表[/bold blue]",
            border_style="blue",
        ))

        reports = storage.get_reports(
            report_type=report_type,
            limit=limit,
        )

        if not reports:
            console.print("[yellow]没有报告数据[/yellow]")
            return

        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("ID", style="dim")
        table.add_column("类型", style="cyan")
        table.add_column("周期", style="green")
        table.add_column("标题", style="yellow")
        table.add_column("状态", style="blue")
        table.add_column("生成时间", style="white")

        for report in reports:
            table.add_row(
                report.report_id[:8] + "...",
                report.report_type,
                report.period,
                report.title[:40] + "..." if len(report.title) > 40 else report.title,
                report.status,
                report.generated_at.strftime("%Y-%m-%d %H:%M"),
            )

        console.print(table)

    finally:
        storage.close()


@app.command(name="show")
def show_report(
    report_id: str = typer.Argument(..., help="报告ID"),
) -> None:
    """
    查看报告详情
    """
    storage = get_storage_manager()

    try:
        report = storage.get_report(report_id)

        if not report:
            console.print(f"[red]未找到报告: {report_id}[/red]")
            raise typer.Exit(1)

        console.print(Panel.fit(
            "[bold blue]报告详情[/bold blue]",
            border_style="blue",
        ))

        console.print(f"\n[bold]基本信息:[/bold]")
        console.print(f"  ID: {report.report_id}")
        console.print(f"  类型: {report.report_type}")
        console.print(f"  周期: {report.period}")
        console.print(f"  标题: {report.title}")
        console.print(f"  状态: {report.status}")
        console.print(f"  生成时间: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}")

        console.print(f"\n[bold]文件路径:[/bold]")
        if report.markdown_path:
            console.print(f"  markdown: {report.markdown_path}")
        if report.html_path:
            console.print(f"  html: {report.html_path}")

        if report.featured_clusters:
            console.print(f"\n[bold]重点聚类 ({len(report.featured_clusters)}):[/bold]")
            for cluster_id in report.featured_clusters[:10]:
                cluster = storage.get_cluster(cluster_id)
                if cluster:
                    console.print(f"  - {cluster.topic_label}")

    finally:
        storage.close()
