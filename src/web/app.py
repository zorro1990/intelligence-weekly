"""
FastAPI 应用主入口

情报周报系统的 Web Dashboard 后端应用。
提供 RESTful API 和页面渲染功能。
"""

import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator
from urllib.parse import urlencode, parse_qs, urlparse, urlunparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src.web import dependencies
from src.web.middleware.csrf import setup_csrf_protection
from src.web.middleware.rate_limit import setup_rate_limiting
from src.web.routers import api, views
from src.web.sse import sse_manager

# 敏感参数列表 - 用于日志过滤
SENSITIVE_PARAMS = {'token', 'key', 'password', 'api_key', 'apikey', 'secret', 'auth', 'credential'}
# 用于替换敏感值的掩码
MASK_VALUE = '***'

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def _get_app_env() -> str:
    """Return the effective application environment."""
    return os.getenv("APP_ENV") or os.getenv("ENV", "development")


def _resolve_storage_for_lifespan(app: FastAPI):
    """Resolve the storage dependency, honoring FastAPI dependency overrides."""
    override = app.dependency_overrides.get(dependencies.get_storage)
    provider = override or dependencies.get_storage
    return provider()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """
    应用生命周期管理

    处理应用启动和关闭时的资源管理。
    """
    # 启动时执行
    logger.info("Starting up Intelligence Weekly Report Web Dashboard...")

    # 初始化数据库连接
    try:
        storage = _resolve_storage_for_lifespan(app)
        stats = storage.get_table_stats()
        logger.info(f"Database connected. Table stats: {stats}")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise

    yield

    # 关闭时执行
    logger.info("Shutting down Web Dashboard...")
    dependencies.close_storage()


def create_app() -> FastAPI:
    """
    应用工厂函数

    创建并配置 FastAPI 应用实例。

    Returns:
        配置好的 FastAPI 应用实例

    Example:
        >>> app = create_app()
        >>> # 使用 uvicorn 运行
        >>> # uvicorn src.web.app:app --reload
    """
    app = FastAPI(
        title="情报周报系统",
        description="游戏行业情报收集、分析与报告生成系统",
        version="2.0.0",
        lifespan=lifespan,
        docs_url="/api/docs" if _get_app_env() != "production" else None,
        redoc_url="/api/redoc" if _get_app_env() != "production" else None,
    )

    # 注册中间件
    _setup_middlewares(app)

    # 注册路由
    _setup_routers(app)

    # 挂载静态文件
    _setup_static_files(app)

    # 设置模板
    _setup_templates(app)

    return app


def _setup_middlewares(app: FastAPI) -> None:
    """配置中间件"""

    # CORS 中间件 - 生产环境必须配置具体域名白名单
    cors_origins = os.getenv("CORS_ORIGINS", "")
    if cors_origins:
        allow_origins = [origin.strip() for origin in cors_origins.split(",") if origin.strip()]
    else:
        # 默认只允许本地开发环境
        allow_origins = ["http://localhost:8000", "http://127.0.0.1:8000"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )

    # GZip 压缩
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # CSRF 保护中间件
    # API 端点使用 API Key 认证，不需要 CSRF
    is_production = _get_app_env() == "production"
    setup_csrf_protection(
        app,
        exempt_paths=["/api/health", "/api/stream", "/api/docs", "/api/redoc", "/api/openapi.json"],
        exempt_prefixes=["/api/", "/static/", "/reports/"],
        cookie_secure=is_production,  # 生产环境强制 HTTPS
        cookie_samesite="lax"
    )

    # 速率限制中间件
    setup_rate_limiting(
        app,
        search_limit=60,      # 搜索 API: 60/分钟
        generate_limit=5,     # 报告生成: 5/分钟
        sensitive_limit=10,   # 敏感操作: 10/分钟
        exempt_paths={"/api/health", "/api/stream"},
        exempt_prefixes=["/static/", "/reports/", "/api/docs", "/api/redoc"]
    )

    # 安全响应头中间件
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        """
        添加安全响应头

        参考 OWASP Secure Headers Project:
        - X-Content-Type-Options: 防止 MIME 类型嗅探
        - X-Frame-Options: 防止点击劫持
        - X-XSS-Protection: 启用 XSS 过滤器
        - Strict-Transport-Security: 强制 HTTPS
        - Content-Security-Policy: 内容安全策略
        - Referrer-Policy: 控制 Referrer 信息
        - Permissions-Policy: 限制浏览器功能
        """
        response = await call_next(request)

        # 防止 MIME 类型嗅探
        response.headers["X-Content-Type-Options"] = "nosniff"

        # 防止点击劫持
        response.headers["X-Frame-Options"] = "DENY"

        # 启用 XSS 过滤器
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # 强制 HTTPS (仅生产环境)
        if _get_app_env() == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        # 内容安全策略
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' cdn.jsdelivr.net cdn.tailwindcss.com unpkg.com; "
            "style-src 'self' 'unsafe-inline' cdn.jsdelivr.net cdn.tailwindcss.com fonts.googleapis.com; "
            "img-src 'self' data: https:; "
            "font-src 'self' cdn.jsdelivr.net fonts.gstatic.com; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self';"
        )

        # Referrer 策略
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # 权限策略 - 限制敏感功能
        response.headers["Permissions-Policy"] = (
            "geolocation=(), "
            "microphone=(), "
            "camera=(), "
            "payment=(), "
            "usb=(), "
            "magnetometer=(), "
            "gyroscope=(), "
            "speaker=()"
        )

        return response

    # 请求日志中间件（带敏感信息过滤）
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        from time import time

        start_time = time()
        response = await call_next(request)
        process_time = time() - start_time

        # 过滤URL中的敏感参数
        safe_url = _sanitize_url(str(request.url))

        logger.info(
            f"{request.method} {safe_url} - {response.status_code} - {process_time:.3f}s"
        )
        return response


def _sanitize_url(url: str) -> str:
    """
    过滤URL中的敏感参数

    Args:
        url: 原始URL字符串

    Returns:
        过滤后的安全URL字符串

    Example:
        >>> _sanitize_url("http://example.com/api?token=secret123&name=test")
        "http://example.com/api?token=***&name=test"
    """
    try:
        parsed = urlparse(url)
        if not parsed.query:
            return url

        # 解析查询参数
        params = parse_qs(parsed.query, keep_blank_values=True)

        # 过滤敏感参数
        sanitized_params = {}
        for key, values in params.items():
            # 检查参数名是否包含敏感关键词（不区分大小写）
            key_lower = key.lower()
            is_sensitive = any(
                sensitive in key_lower for sensitive in SENSITIVE_PARAMS
            )
            if is_sensitive:
                sanitized_params[key] = [MASK_VALUE]
            else:
                sanitized_params[key] = values

        # 重新构建查询字符串
        # 保持原始参数顺序和重复值
        new_query_parts = []
        for key, values in sanitized_params.items():
            for value in values:
                if value == MASK_VALUE:
                    new_query_parts.append(f"{key}={MASK_VALUE}")
                else:
                    new_query_parts.append(f"{key}={value}")

        new_query = "&".join(new_query_parts)

        # 重建URL
        sanitized_url = urlunparse(
            (parsed.scheme, parsed.netloc, parsed.path,
             parsed.params, new_query, parsed.fragment)
        )
        return sanitized_url
    except Exception:
        # 解析失败时返回原始URL的path部分，避免泄露敏感信息
        try:
            parsed = urlparse(url)
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        except Exception:
            return "[URL_PARSE_ERROR]"


def _setup_routers(app: FastAPI) -> None:
    """配置路由"""

    # API 路由
    app.include_router(api.router, prefix="/api")

    # 页面视图路由
    app.include_router(views.router)


def _setup_static_files(app: FastAPI) -> None:
    """配置静态文件"""

    # 获取静态文件目录
    base_dir = Path(__file__).parent
    static_dir = base_dir / "static"

    # 确保静态目录存在
    static_dir.mkdir(parents=True, exist_ok=True)
    (static_dir / "css").mkdir(exist_ok=True)
    (static_dir / "js").mkdir(exist_ok=True)

    # 挂载静态文件
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # 报告输出目录（用于下载生成的报告）
    output_dir = Path(__file__).parent.parent.parent / "output" / "reports"
    if output_dir.exists():
        app.mount("/reports", StaticFiles(directory=str(output_dir)), name="reports")


def _setup_templates(app: FastAPI) -> None:
    """配置模板引擎"""

    from datetime import datetime as dt

    base_dir = Path(__file__).parent
    templates_dir = base_dir / "templates"
    templates_dir.mkdir(parents=True, exist_ok=True)

    templates = Jinja2Templates(directory=str(templates_dir))

    # 添加全局变量和过滤器
    templates.env.globals["app_title"] = "情报周报系统"
    templates.env.globals["app_version"] = "2.0.0"
    templates.env.globals["now"] = dt.utcnow

    # 自定义过滤器
    def format_datetime(value, format="%Y-%m-%d %H:%M"):
        """格式化日期时间"""
        if value is None:
            return ""
        from datetime import datetime
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except:
                return value
        return value.strftime(format)

    def format_number(value, decimal_places=2):
        """格式化数字"""
        if value is None:
            return "0"
        try:
            return f"{float(value):.{decimal_places}f}"
        except:
            return str(value)

    def heat_color(value):
        """根据热度值返回颜色类名"""
        try:
            score = float(value)
            if score >= 80:
                return "text-red-500"
            elif score >= 60:
                return "text-orange-500"
            elif score >= 40:
                return "text-yellow-500"
            else:
                return "text-gray-400"
        except:
            return "text-gray-400"

    templates.env.filters["datetime"] = format_datetime
    templates.env.filters["number"] = format_number
    templates.env.filters["heat_color"] = heat_color

    # 保存到应用状态
    app.state.templates = templates


# 创建应用实例（用于 uvicorn）
app = create_app()
