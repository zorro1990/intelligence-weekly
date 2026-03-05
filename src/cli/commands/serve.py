"""
Web服务命令

启动FastAPI开发服务器提供Web界面。

Usage:
    python main.py serve --host 0.0.0.0 --port 8000
    python main.py serve --reload
"""

import logging
import os
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel

app = typer.Typer(name="serve", help="启动Web服务")
console = Console()
logger = logging.getLogger(__name__)

# 项目根目录
project_root = Path(__file__).parent.parent.parent.parent


@app.callback(invoke_without_command=True)
def serve_command(
    ctx: typer.Context,
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        "-h",
        help="服务器主机地址",
    ),
    port: int = typer.Option(
        8000,
        "--port",
        "-p",
        help="服务器端口",
        min=1,
        max=65535,
    ),
    reload: bool = typer.Option(
        False,
        "--reload",
        "-r",
        help="启用自动重载（开发模式）",
    ),
    workers: int = typer.Option(
        1,
        "--workers",
        "-w",
        help="工作进程数（生产模式）",
        min=1,
        max=10,
    ),
    log_level: str = typer.Option(
        "info",
        "--log-level",
        help="日志级别 (debug/info/warning/error)",
    ),
) -> None:
    """
    启动FastAPI Web服务

    提供Web界面用于查看报告、管理数据和配置系统。
    """
    console.print(Panel.fit(
        f"[bold blue]启动Web服务[/bold blue]\n"
        f"地址: http://{host}:{port}\n"
        f"模式: {'开发' if reload else '生产'}\n"
        f"日志级别: {log_level}",
        border_style="blue",
    ))

    # 检查web目录是否存在
    web_dir = project_root / "src" / "web"
    if not web_dir.exists():
        console.print(f"[yellow]Web目录不存在: {web_dir}[/yellow]")
        console.print("[yellow]将启动基础API服务[/yellow]")

    # 构建uvicorn命令
    cmd = [
        sys.executable, "-m", "uvicorn",
        "src.web.app:app",
        "--host", host,
        "--port", str(port),
        "--log-level", log_level,
    ]

    if reload:
        cmd.append("--reload")
        # 设置重载目录
        cmd.extend(["--reload-dir", "src"])
    else:
        cmd.extend(["--workers", str(workers)])

    # 设置环境变量
    env = os.environ.copy()
    env["INTEL_WEEKLY_HOST"] = host
    env["INTEL_WEEKLY_PORT"] = str(port)

    try:
        console.print(f"\n[cyan]启动命令: {' '.join(cmd)}[/cyan]\n")

        # 启动服务器
        subprocess.run(cmd, cwd=project_root, env=env)

    except KeyboardInterrupt:
        console.print("\n[yellow]服务器已停止[/yellow]")
    except Exception as e:
        logger.error(f"启动服务器失败: {e}", exc_info=True)
        console.print(f"[red]启动服务器失败: {e}[/red]")
        raise typer.Exit(1)


@app.command(name="check")
def check_web_deps() -> None:
    """
    检查Web依赖是否安装
    """
    console.print(Panel.fit(
        "[bold blue]检查Web依赖[/bold blue]",
        border_style="blue",
    ))

    required_deps = [
        ("fastapi", "FastAPI"),
        ("uvicorn", "Uvicorn"),
        ("jinja2", "Jinja2"),
        ("aiofiles", "aiofiles"),
    ]

    all_installed = True

    for module, name in required_deps:
        try:
            __import__(module)
            console.print(f"  [green]✓[/green] {name}")
        except ImportError:
            console.print(f"  [red]✗[/red] {name} (未安装)")
            all_installed = False

    if not all_installed:
        console.print("\n[yellow]请安装缺失的依赖:[/yellow]")
        console.print("  pip install fastapi uvicorn jinja2 aiofiles")
        raise typer.Exit(1)
    else:
        console.print("\n[green]所有依赖已安装[/green]")


@app.command(name="build")
def build_static() -> None:
    """
    构建静态文件（用于生产部署）
    """
    console.print(Panel.fit(
        "[bold blue]构建静态文件[/bold blue]",
        border_style="blue",
    ))

    # 检查静态文件目录
    static_dir = project_root / "src" / "web" / "static"
    if not static_dir.exists():
        static_dir.mkdir(parents=True, exist_ok=True)

    # TODO: 实现静态文件构建逻辑
    console.print("[yellow]静态文件构建功能待实现[/yellow]")
