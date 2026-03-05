"""
CLI主入口 - 情报周报系统

使用Typer实现的现代CLI，支持子命令、进度条和彩色输出。

Usage:
    python main.py --help
    python main.py fetch --since 2024-01-01 --until 2024-01-07
    python main.py process --min-quality 0.5
    python main.py cluster --algorithm kmeans --n-clusters 6
    python main.py generate --format both --output ./reports
    python main.py serve --host 0.0.0.0 --port 8000
"""

import logging
import logging.config
import sys
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel

from src.cli.runtime_config import (
    load_runtime_config,
    resolve_runtime_config_path,
)

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

# 导入子命令（延迟导入避免循环依赖）
# from src.cli.commands import cluster, fetch, generate, process, serve

# 版本信息
__version__ = "1.0.0"

# Rich控制台
console = Console()

# 创建Typer应用
app = typer.Typer(
    name="intel-weekly",
    help="情报周报系统 - 游戏行业情报采集与分析平台",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=True,
)


def setup_logging(config_path: Optional[str] = None, verbose: bool = False) -> None:
    """
    配置日志系统

    Args:
        config_path: 日志配置文件路径
        verbose: 是否启用详细日志
    """
    # 确保日志目录存在
    log_dir = project_root / "data" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    if config_path and Path(config_path).exists():
        # 从YAML文件加载配置
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        logging.config.dictConfig(config)
    else:
        # 默认配置
        level = logging.DEBUG if verbose else logging.INFO
        logging.basicConfig(
            level=level,
            format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            handlers=[
                RichHandler(console=console, rich_tracebacks=True),
                logging.FileHandler(log_dir / "cli.log", encoding="utf-8"),
            ],
        )

    # 设置第三方库的日志级别
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


# 全局回调函数
@app.callback()
def main_callback(
    ctx: typer.Context,
    config: Optional[str] = typer.Option(
        None,
        "--config",
        "-c",
        help="配置文件路径",
        envvar="INTEL_WEEKLY_CONFIG",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="启用详细日志输出",
    ),
    version: bool = typer.Option(
        False,
        "--version",
        help="显示版本信息",
        is_eager=True,
    ),
) -> None:
    """
    情报周报系统 CLI

    游戏行业情报采集、分析与报告生成平台。
    """
    if version:
        console.print(f"[bold green]情报周报系统[/bold green] 版本 {__version__}")
        raise typer.Exit()

    # 存储全局配置到上下文
    ctx.ensure_object(dict)
    runtime_config_path = resolve_runtime_config_path(config)
    ctx.obj["config_path"] = str(runtime_config_path)
    ctx.obj["verbose"] = verbose

    # 设置日志（固定读取 logging.yaml）
    log_config_path = project_root / "configs" / "logging.yaml"
    setup_logging(str(log_config_path), verbose)


# 注册子命令（延迟导入）
def register_commands():
    from src.cli.commands import cluster, fetch, generate, process, serve
    app.add_typer(fetch.app, name="fetch", help="从数据源采集数据")
    app.add_typer(process.app, name="process", help="数据清洗和处理")
    app.add_typer(cluster.app, name="cluster", help="聚类分析")
    app.add_typer(generate.app, name="generate", help="生成报告")
    app.add_typer(serve.app, name="serve", help="启动Web服务")

register_commands()


@app.command(name="init")
def init_command(
    db_path: Optional[str] = typer.Option(
        None,
        "--db-path",
        help="数据库文件路径",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="强制重新初始化（删除现有数据）",
    ),
) -> None:
    """
    初始化系统（创建数据库、目录结构等）
    """
    from src.storage.manager import create_storage_manager

    console.print(Panel.fit(
        "[bold blue]初始化情报周报系统[/bold blue]",
        border_style="blue",
    ))

    # 创建必要的目录
    dirs_to_create = [
        project_root / "data" / "db",
        project_root / "data" / "logs",
        project_root / "data" / "cache",
        project_root / "output" / "reports",
    ]

    for dir_path in dirs_to_create:
        dir_path.mkdir(parents=True, exist_ok=True)
        console.print(f"  [green]✓[/green] 创建目录: {dir_path}")

    # 初始化数据库
    try:
        storage = create_storage_manager(db_path)
        # Use ORM metadata as the source of truth for schema shape.
        # The legacy SQL migration file can drift from current models.
        storage.init_schema()

        console.print(f"  [green]✓[/green] 初始化数据库: {storage.db_path}")
        console.print(f"  [green]✓[/green] 数据库大小: {storage.get_db_size() / 1024:.1f} KB")

        storage.close()

        console.print("\n[bold green]初始化完成！[/bold green]")

    except Exception as e:
        console.print(f"\n[bold red]初始化失败: {e}[/bold red]")
        raise typer.Exit(1)


@app.command(name="status")
def status_command() -> None:
    """
    查看系统状态
    """
    from src.storage.manager import create_storage_manager

    console.print(Panel.fit(
        "[bold blue]系统状态[/bold blue]",
        border_style="blue",
    ))

    # 检查目录
    console.print("\n[bold]目录状态:[/bold]")
    dirs_to_check = [
        ("数据目录", project_root / "data"),
        ("输出目录", project_root / "output"),
        ("配置目录", project_root / "configs"),
    ]

    for name, dir_path in dirs_to_check:
        exists = dir_path.exists()
        status = "[green]✓ 存在[/green]" if exists else "[red]✗ 不存在[/red]"
        console.print(f"  {name}: {status}")

    # 检查数据库
    console.print("\n[bold]数据库状态:[/bold]")
    try:
        storage = create_storage_manager()
        db_exists = storage.db_path.exists()

        if db_exists:
            db_size = storage.get_db_size()
            table_stats = storage.get_table_stats()

            console.print(f"  数据库文件: [green]✓ 存在[/green]")
            console.print(f"  数据库大小: {db_size / 1024 / 1024:.2f} MB")
            console.print(f"  表统计:")
            for table, count in table_stats.items():
                console.print(f"    - {table}: {count} 条记录")
        else:
            console.print(f"  数据库文件: [red]✗ 不存在[/red]")

        storage.close()

    except Exception as e:
        console.print(f"  [red]无法连接数据库: {e}[/red]")

    # 版本信息
    console.print(f"\n[bold]版本信息:[/bold]")
    console.print(f"  CLI版本: {__version__}")
    console.print(f"  Python版本: {sys.version.split()[0]}")


@app.command(name="config")
def config_command(
    ctx: typer.Context,
    show: bool = typer.Option(
        False,
        "--show",
        "-s",
        help="显示当前配置",
    ),
    validate: bool = typer.Option(
        False,
        "--validate",
        "-v",
        help="验证配置文件",
    ),
) -> None:
    """
    查看和管理配置
    """
    config_path = resolve_runtime_config_path(
        (ctx.obj or {}).get("config_path") if ctx.obj else None
    )

    if not config_path.exists():
        console.print(f"[red]配置文件不存在: {config_path}[/red]")
        raise typer.Exit(1)

    try:
        config = load_runtime_config(str(config_path))
    except Exception as e:
        console.print(f"[red]读取配置失败: {e}[/red]")
        raise typer.Exit(1)

    if show or not validate:
        console.print(Panel.fit(
            "[bold blue]当前配置[/bold blue]",
            border_style="blue",
        ))

        try:
            console.print(f"[dim]配置文件: {config_path}[/dim]")

            # 显示关键配置
            console.print(f"\n[bold]应用配置:[/bold]")
            app_config = config.get("app", {})
            console.print(f"  名称: {app_config.get('name', 'N/A')}")
            console.print(f"  版本: {app_config.get('version', 'N/A')}")
            console.print(f"  时区: {app_config.get('timezone', 'N/A')}")

            console.print(f"\n[bold]存储配置:[/bold]")
            storage_config = config.get("storage", {})
            db_config = storage_config.get("database", {})
            console.print(f"  数据库路径: {db_config.get('path', 'N/A')}")

            console.print(f"\n[bold]LLM配置:[/bold]")
            llm_config = config.get("llm", {})
            console.print(f"  默认模型: {llm_config.get('default_model', 'N/A')}")
            models = list(llm_config.get("models", {}).keys())
            console.print(f"  可用模型: {', '.join(models)}")

            console.print(f"\n[bold]报告配置:[/bold]")
            reports_config = config.get("reports", {})
            console.print(f"  输出目录: {reports_config.get('output_dir', 'N/A')}")

        except Exception as e:
            console.print(f"[red]读取配置失败: {e}[/red]")

    if validate:
        console.print(f"\n[bold]配置验证:[/bold]")
        required_sections = ["app", "storage", "llm", "reports"]
        missing = [section for section in required_sections if section not in config]
        if missing:
            console.print(f"  [red]✗[/red] 缺少配置段: {', '.join(missing)}")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] 配置格式正确")


# 入口点
if __name__ == "__main__":
    app()
