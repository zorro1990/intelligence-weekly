"""
RESTful API 路由

提供数据查询、报告生成等 API 接口。
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, BackgroundTasks
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from src.cli.runtime_config import load_runtime_config
from src.models.report import ReportType
from src.reports.workflow import generate_report_artifacts_async
from src.storage.manager import StorageManager
from src.web.dependencies import get_db, get_storage
from src.web.sse import sse_manager, ReportProgressTracker

logger = logging.getLogger(__name__)

router = APIRouter(tags=["api"])


def _get_app_env() -> str:
    """Return the current application environment."""
    import os

    return os.getenv("APP_ENV") or os.getenv("ENV", "development")


# ============== Pydantic 模型 ==============

class APIResponse(BaseModel):
    """统一 API 响应格式"""
    success: bool = True
    data: Optional[Dict[str, Any]] = None
    message: str = ""


class PaginatedResponse(BaseModel):
    """分页响应格式"""
    items: List[Dict[str, Any]]
    total: int
    page: int
    size: int
    pages: int


from datetime import date as date_type


class DateRangeValidator(BaseModel):
    """日期范围验证模型 - 用于严格的日期验证"""
    start_date: Optional[str] = Field(
        None,
        description="开始日期 (ISO格式 YYYY-MM-DD 或 datetime)",
        examples=["2024-01-01", "2024-01-01T00:00:00Z"]
    )
    end_date: Optional[str] = Field(
        None,
        description="结束日期 (ISO格式 YYYY-MM-DD 或 datetime)",
        examples=["2024-01-31", "2024-01-31T23:59:59Z"]
    )

    @field_validator('start_date', 'end_date')
    @classmethod
    def validate_date_format(cls, v: Optional[str]) -> Optional[str]:
        """验证日期格式是否有效"""
        if v is None:
            return v

        # 尝试解析日期
        parsed = parse_date_strict(v)
        if parsed is None:
            raise ValueError(f"Invalid date format: '{v}'. Expected ISO format (YYYY-MM-DD) or datetime string")

        # 验证日期范围（允许1900年到2100年）
        min_date = date_type(1900, 1, 1)
        max_date = date_type(2100, 12, 31)
        parsed_date = parsed.date() if hasattr(parsed, 'date') else parsed

        if parsed_date < min_date:
            raise ValueError(f"Date too early: '{v}'. Must be after 1900-01-01")
        if parsed_date > max_date:
            raise ValueError(f"Date too far in future: '{v}'. Must be before 2100-12-31")

        return v

    @model_validator(mode='after')
    def validate_date_range(self) -> 'DateRangeValidator':
        """验证开始日期不晚于结束日期"""
        if self.start_date and self.end_date:
            start = parse_date_strict(self.start_date)
            end = parse_date_strict(self.end_date)

            if start and end and start > end:
                raise ValueError(
                    f"Start date ({self.start_date}) must not be later than end date ({self.end_date})"
                )
        return self


class GenerateReportRequest(BaseModel):
    """生成报告请求 - 带严格日期验证"""
    report_type: str = Field(..., pattern="^(daily|weekly|topic)$")
    start_date: Optional[str] = Field(
        None,
        description="开始日期 (ISO格式 YYYY-MM-DD 或 datetime)",
        examples=["2024-01-01"]
    )
    end_date: Optional[str] = Field(
        None,
        description="结束日期 (ISO格式 YYYY-MM-DD 或 datetime)",
        examples=["2024-01-31"]
    )
    keywords: Optional[List[str]] = None
    title: Optional[str] = Field(None, max_length=200, description="报告标题")

    @field_validator('start_date', 'end_date')
    @classmethod
    def validate_date_format(cls, v: Optional[str]) -> Optional[str]:
        """验证日期格式是否有效"""
        if v is None:
            return v

        parsed = parse_date_strict(v)
        if parsed is None:
            raise ValueError(f"Invalid date format: '{v}'. Expected ISO format (YYYY-MM-DD)")

        # 验证日期范围
        min_date = date_type(1900, 1, 1)
        max_date = date_type(2100, 12, 31)
        parsed_date = parsed.date() if hasattr(parsed, 'date') else parsed

        if parsed_date < min_date or parsed_date > max_date:
            raise ValueError(f"Date out of valid range (1900-2100): '{v}'")

        return v

    @model_validator(mode='after')
    def validate_date_range(self) -> 'GenerateReportRequest':
        """验证日期范围逻辑"""
        if self.start_date and self.end_date:
            start = parse_date_strict(self.start_date)
            end = parse_date_strict(self.end_date)

            if start and end:
                if start > end:
                    raise ValueError("Start date must not be later than end date")

                # 验证日期跨度不超过1年（防止查询过大范围）
                from datetime import timedelta
                if (end - start) > timedelta(days=365):
                    raise ValueError("Date range must not exceed 1 year")

        return self


class GenerateResponse(BaseModel):
    """生成报告响应"""
    task_id: str
    status: str
    message: str


# ============== 工具函数 ==============

def success_response(data: Any = None, message: str = "") -> Dict:
    """构建成功响应"""
    return {
        "success": True,
        "data": data,
        "message": message
    }


def error_response(message: str, code: str = "ERROR") -> Dict:
    """构建错误响应"""
    return {
        "success": False,
        "data": None,
        "message": message,
        "code": code
    }


def parse_date(date_str: Optional[str]) -> Optional[datetime]:
    """
    解析日期字符串（兼容旧代码）

    注意: 新代码应使用 parse_date_strict 进行严格验证
    """
    return parse_date_strict(date_str)


def get_safe_error_message(exception: Exception, default_message: str = "Internal server error") -> str:
    """
    获取安全的错误消息

    生产环境只返回通用错误信息，避免泄露敏感信息。
    开发环境可以返回详细错误。
    所有详细错误都会记录到日志。

    Args:
        exception: 异常对象
        default_message: 默认错误消息

    Returns:
        安全的错误消息
    """
    is_production = _get_app_env() == "production"

    if is_production:
        # 生产环境返回通用错误信息
        return default_message
    else:
        # 开发环境返回详细错误
        return f"{default_message}: {str(exception)}"


def handle_exception(
    exception: Exception,
    logger_msg: str,
    status_code: int = 500,
    default_message: str = "Internal server error"
) -> HTTPException:
    """
    统一异常处理

    根据环境返回适当的错误信息，并记录详细错误到日志。

    Args:
        exception: 异常对象
        logger_msg: 日志消息
        status_code: HTTP 状态码
        default_message: 默认错误消息

    Returns:
        HTTPException 对象
    """
    # 记录详细错误到日志
    logger.error(f"{logger_msg}: {exception}")

    # 获取安全的错误消息
    safe_message = get_safe_error_message(exception, default_message)

    return HTTPException(status_code=status_code, detail=safe_message)


def parse_date_strict(date_str: Optional[str]) -> Optional[datetime]:
    """
    严格解析日期字符串，支持多种格式

    Args:
        date_str: 日期字符串

    Returns:
        datetime对象或None

    Raises:
        ValueError: 日期格式无效时

    Supported formats:
        - ISO 8601: 2024-01-01T00:00:00, 2024-01-01T00:00:00Z
        - Date only: 2024-01-01
        - With timezone: 2024-01-01T00:00:00+08:00
    """
    if not date_str:
        return None

    date_str = date_str.strip()

    # 尝试 ISO 8601 格式 (with timezone)
    try:
        # 处理 Z 后缀
        if date_str.endswith('Z'):
            date_str = date_str[:-1] + '+00:00'
        return datetime.fromisoformat(date_str)
    except ValueError:
        pass

    # 尝试日期格式 YYYY-MM-DD
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        pass

    # 尝试其他常见格式
    formats = [
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue

    # 所有格式都失败
    return None


# ============== API 路由 ==============

@router.get("/health", response_model=APIResponse)
async def health_check(storage: StorageManager = Depends(get_storage)):
    """
    健康检查接口

    检查数据库连接和基本功能是否正常。
    """
    try:
        stats = storage.get_table_stats()
        db_size = storage.get_db_size()

        return success_response({
            "status": "healthy",
            "database": {
                "connected": True,
                "size_bytes": db_size,
                "tables": stats
            },
            "timestamp": datetime.utcnow().isoformat()
        })
    except Exception as e:
        raise handle_exception(e, "Health check failed", 503, "Service unhealthy")


@router.get("/stats", response_model=APIResponse)
async def get_stats(
    period: str = Query("today", pattern="^(today|week|month)$"),
    storage: StorageManager = Depends(get_storage)
):
    """
    获取统计数据

    Args:
        period: 统计周期 (today/week/month)
    """
    now = datetime.utcnow()

    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
    elif period == "week":
        start = now - timedelta(days=7)
        end = now
    else:  # month
        start = now - timedelta(days=30)
        end = now

    try:
        item_stats = storage.get_item_stats(start, end)

        # 获取本周聚类统计
        week_str = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
        cluster_stats = storage.get_cluster_stats(week_str)

        # 获取报告统计
        reports = storage.get_reports(limit=100)
        report_stats = {
            "total": len(reports),
            "completed": sum(1 for r in reports if r.status == "completed"),
            "pending": sum(1 for r in reports if r.status == "pending"),
            "failed": sum(1 for r in reports if r.status == "failed"),
        }

        return success_response({
            "period": period,
            "items": item_stats,
            "clusters": cluster_stats,
            "reports": report_stats,
            "generated_at": datetime.utcnow().isoformat()
        })
    except Exception as e:
        raise handle_exception(e, "Failed to get stats", 500, "Failed to retrieve statistics")


@router.get("/items", response_model=APIResponse)
async def list_items(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    source: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    search: Optional[str] = None,
    min_quality: Optional[float] = Query(None, ge=0, le=1),
    storage: StorageManager = Depends(get_storage)
):
    """
    获取数据项列表（分页、筛选）

    Args:
        page: 页码
        size: 每页数量
        source: 数据源筛选
        status: 状态筛选
        category: 分类筛选
        start_date: 开始日期 (ISO格式)
        end_date: 结束日期 (ISO格式)
        search: 搜索关键词（FTS全文搜索）
        min_quality: 最低质量分数
    """
    try:
        offset = (page - 1) * size

        # 如果有搜索关键词，使用 FTS 搜索
        if search:
            items = storage.search_items(search, limit=size, offset=offset)
            total = storage.search_items_count(search)
        else:
            # 时间范围查询
            end = parse_date(end_date) or datetime.utcnow()
            start = parse_date(start_date) or (end - timedelta(days=7))

            items_orm = storage.get_items_by_timerange(
                start=start,
                end=end,
                status=status,
                category=category,
                source=source,
                limit=size,
                offset=offset
            )
            if min_quality is not None:
                items_orm = [
                    item for item in items_orm
                    if (item.quality_score or 0) >= min_quality
                ]
            items = [item.to_dict() for item in items_orm]
            total = storage.count_items_by_timerange(
                start=start,
                end=end,
                status=status,
                category=category,
                source=source,
                min_quality=min_quality,
            )

        # 质量筛选
        if search and min_quality is not None:
            items = [item for item in items if item.get("quality_score", 0) >= min_quality]

        return success_response({
            "items": items,
            "total": total,
            "page": page,
            "size": size,
            "pages": (total + size - 1) // size if total > 0 else 1
        })
    except Exception as e:
        raise handle_exception(e, "Failed to list items", 500, "Failed to retrieve items")


@router.get("/items/{item_id}", response_model=APIResponse)
async def get_item(
    item_id: str,
    storage: StorageManager = Depends(get_storage)
):
    """
    获取单个数据项详情

    Args:
        item_id: 数据项ID
    """
    try:
        item = storage.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")

        return success_response(item.to_dict())
    except HTTPException:
        raise
    except Exception as e:
        raise handle_exception(e, f"Failed to get item {item_id}", 500, "Failed to retrieve item")


@router.get("/clusters", response_model=APIResponse)
async def list_clusters(
    week: Optional[str] = None,
    category: Optional[str] = None,
    is_featured: Optional[bool] = None,
    min_heat: Optional[float] = None,
    limit: int = Query(50, ge=1, le=100),
    storage: StorageManager = Depends(get_storage)
):
    """
    获取聚类列表

    Args:
        week: 周标识 (YYYY-WW)
        category: 分类筛选
        is_featured: 是否重点
        min_heat: 最低热度分数
        limit: 返回数量
    """
    try:
        if not week:
            now = datetime.utcnow()
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"

        clusters = storage.get_clusters_by_week(
            week=week,
            category=category,
            is_featured=is_featured
        )

        result = []
        for cluster in clusters:
            data = cluster.to_dict()
            # 获取关联的摘要
            if cluster.summary_id:
                summary = storage.get_summary(cluster.summary_id)
                if summary:
                    data["summary"] = summary.to_dict()
            result.append(data)

        # 热度筛选
        if min_heat is not None:
            result = [
                c for c in result
                if c.get("trend_signal", {}).get("heat_score", 0) >= min_heat
            ]

        # 按热度排序
        result.sort(
            key=lambda x: x.get("trend_signal", {}).get("heat_score", 0),
            reverse=True
        )

        return success_response({
            "clusters": result[:limit],
            "week": week,
            "total": len(result)
        })
    except Exception as e:
        raise handle_exception(e, "Failed to list clusters", 500, "Failed to retrieve clusters")


@router.get("/clusters/{cluster_id}", response_model=APIResponse)
async def get_cluster(
    cluster_id: str,
    storage: StorageManager = Depends(get_storage)
):
    """
    获取聚类详情

    Args:
        cluster_id: 聚类ID
    """
    try:
        cluster = storage.get_cluster(cluster_id)
        if not cluster:
            raise HTTPException(status_code=404, detail="Cluster not found")

        data = cluster.to_dict()

        # 获取关联的摘要
        if cluster.summary_id:
            summary = storage.get_summary(cluster.summary_id)
            if summary:
                data["summary"] = summary.to_dict()

        # 获取成员数据项
        if cluster.item_ids:
            items = []
            for item_id in cluster.item_ids[:20]:  # 最多20个
                item = storage.get_item(item_id)
                if item:
                    items.append(item.to_dict())
            data["items"] = items

        return success_response(data)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_exception(e, f"Failed to get cluster {cluster_id}", 500, "Failed to retrieve cluster")


@router.get("/summaries", response_model=APIResponse)
async def list_summaries(
    week: Optional[str] = None,
    urgency: Optional[str] = None,
    sentiment: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    storage: StorageManager = Depends(get_storage)
):
    """
    获取摘要列表

    Args:
        week: 周标识
        urgency: 紧急程度筛选
        sentiment: 情感倾向筛选
        limit: 返回数量
    """
    try:
        if not week:
            now = datetime.utcnow()
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"

        summaries = storage.get_summaries_by_week(
            week=week,
            urgency=urgency,
            sentiment=sentiment
        )

        result = []
        for summary in summaries[:limit]:
            data = summary.to_dict()
            # 获取关联的聚类
            if summary.cluster_id:
                cluster = storage.get_cluster(summary.cluster_id)
                if cluster:
                    data["cluster"] = {
                        "cluster_id": cluster.cluster_id,
                        "topic_label": cluster.topic_label,
                        "heat_score": cluster.trend_signal.get("heat_score", 0) if cluster.trend_signal else 0,
                    }
            result.append(data)

        return success_response({
            "summaries": result,
            "week": week,
            "total": len(summaries)
        })
    except Exception as e:
        raise handle_exception(e, "Failed to list summaries", 500, "Failed to retrieve summaries")


@router.post("/generate", response_model=APIResponse)
async def generate_report(
    request: GenerateReportRequest,
    background_tasks: BackgroundTasks,
    storage: StorageManager = Depends(get_storage)
):
    """
    触发报告生成

    异步生成报告，通过 SSE 推送进度。
    """
    task_id = str(uuid4())

    try:
        # 解析日期
        now = datetime.utcnow()
        if request.start_date:
            start = parse_date(request.start_date)
        else:
            start = now - timedelta(days=7)

        if request.end_date:
            end = parse_date(request.end_date)
        else:
            end = now

        # 启动后台任务
        background_tasks.add_task(
            _generate_report_task,
            storage=storage,
            task_id=task_id,
            report_type=request.report_type,
            start=start,
            end=end,
            keywords=request.keywords,
            title=request.title
        )

        return success_response({
            "task_id": task_id,
            "status": "started",
            "message": "Report generation started"
        })
    except Exception as e:
        raise handle_exception(e, "Failed to start report generation", 500, "Failed to start report generation")


async def _generate_report_task(
    storage: StorageManager,
    task_id: str,
    report_type: str,
    start: datetime,
    end: datetime,
    keywords: Optional[List[str]] = None,
    title: Optional[str] = None
):
    """
    报告生成后台任务

    实际的报告生成逻辑，通过 SSE 推送进度。
    """
    tracker = ReportProgressTracker(sse_manager, task_id)
    await tracker.start()

    try:
        await tracker.update_progress(5, "正在收集数据...")
        await tracker.update_progress(25, "正在准备聚类数据...")
        await tracker.update_progress(55, "正在生成摘要...")
        await tracker.update_progress(85, "正在渲染报告...")

        runtime_config = load_runtime_config()
        llm_config = runtime_config.get("llm", {})
        model_name = os.getenv("DEFAULT_LLM_MODEL") or llm_config.get("default_model", "gpt-4o-mini")
        app_config = runtime_config.get("app", {})
        reports_config = runtime_config.get("reports", {})

        llm_analyzer = None
        try:
            from src.llm.analyzer import LLMAnalyzer
            from src.llm.provider import LiteLLMProvider

            provider = LiteLLMProvider.create_from_config(runtime_config, model_name=model_name)
            llm_analyzer = LLMAnalyzer(provider)
        except Exception as e:
            logger.warning(f"LLM initialization failed for task {task_id}, fallback summaries will be used: {e}")

        report = await generate_report_artifacts_async(
            storage,
            report_id=task_id,
            report_type=ReportType(report_type),
            start_date=start,
            end_date=end,
            title=title,
            keywords=keywords,
            llm_analyzer=llm_analyzer,
            output_dir=os.getenv("INTELLIGENCE_REPORTS_DIR") or reports_config.get("output_dir"),
            company_name=app_config.get("company", {}).get("name", "游戏公司"),
        )

        await tracker.complete({
            "report_id": report.id,
            "report_type": report_type,
            "title": report.title,
            "download_url": f"/api/reports/{report.id}"
        })

    except Exception as e:
        logger.error(f"Report generation failed: {e}")
        await tracker.fail(str(e))


@router.get("/reports", response_model=APIResponse)
async def list_reports(
    report_type: Optional[str] = None,
    status: Optional[str] = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
    storage: StorageManager = Depends(get_storage)
):
    """
    获取报告列表

    Args:
        report_type: 报告类型筛选
        status: 状态筛选
        page: 页码
        size: 每页数量
    """
    try:
        offset = (page - 1) * size

        reports = storage.get_reports(
            report_type=report_type,
            status=status,
            limit=size,
            offset=offset
        )

        items = []
        for report in reports:
            data = report.to_dict()
            # 添加下载链接
            if report.markdown_path:
                data["download_markdown"] = f"/api/reports/{report.report_id}/download?format=markdown"
            if report.html_path:
                data["download_html"] = f"/api/reports/{report.report_id}/download?format=html"
            items.append(data)

        return success_response({
            "items": items,
            "page": page,
            "size": size,
            "total": storage.count_reports(report_type=report_type, status=status),
        })
    except Exception as e:
        raise handle_exception(e, "Failed to list reports", 500, "Failed to retrieve reports")


@router.get("/reports/{report_id}", response_model=APIResponse)
async def get_report(
    report_id: str,
    storage: StorageManager = Depends(get_storage)
):
    """
    获取报告详情

    Args:
        report_id: 报告ID
    """
    try:
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")

        data = report.to_dict()

        # 添加下载链接
        if report.markdown_path:
            data["download_markdown"] = f"/api/reports/{report_id}/download?format=markdown"
        if report.html_path:
            data["download_html"] = f"/api/reports/{report_id}/download?format=html"

        return success_response(data)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_exception(e, f"Failed to get report {report_id}", 500, "Failed to retrieve report")


@router.get("/reports/{report_id}/download")
async def download_report(
    report_id: str,
    format: str = Query("html", pattern="^(html|markdown|md)$"),
    storage: StorageManager = Depends(get_storage)
):
    """
    下载报告文件

    Args:
        report_id: 报告ID
        format: 文件格式 (html/markdown)
    """
    from fastapi.responses import FileResponse
    from pathlib import Path
    import os

    try:
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")

        file_path = None
        if format in ("markdown", "md") and report.markdown_path:
            file_path = report.markdown_path
        elif format == "html" and report.html_path:
            file_path = report.html_path

        if not file_path:
            raise HTTPException(status_code=404, detail=f"{format} format not available")

        # 路径遍历防护：验证文件路径在允许的目录范围内
        path = Path(file_path).resolve()

        # 定义允许的报告目录
        configured_output = os.getenv("INTELLIGENCE_REPORTS_DIR")
        allowed_dirs = [
            Path("/app/output/reports").resolve(),  # Docker环境
            (Path(__file__).parent.parent.parent.parent / "output" / "reports").resolve(),  # 本地环境
        ]
        if configured_output:
            allowed_dirs.append(Path(configured_output).resolve())

        # 检查文件路径是否在允许目录下
        is_allowed = any(
            str(path).startswith(str(allowed_dir))
            for allowed_dir in allowed_dirs
        )

        if not is_allowed:
            logger.warning(f"Path traversal attempt detected: {file_path}")
            raise HTTPException(status_code=403, detail="Access denied: invalid file path")

        # 路径必须落在至少一个允许目录中
        within_allowed_dir = False
        for allowed_dir in allowed_dirs:
            try:
                path.relative_to(allowed_dir)
                within_allowed_dir = True
                break
            except ValueError:
                continue

        if not within_allowed_dir:
            logger.warning(f"Path outside allowed directories: {file_path}")
            raise HTTPException(status_code=403, detail="Access denied: path outside allowed directories")

        if not path.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")

        # 验证是文件而非目录
        if not path.is_file():
            raise HTTPException(status_code=400, detail="Invalid file path")

        media_type = "text/html" if format == "html" else "text/markdown"
        # 清理文件名，防止路径遍历
        safe_title = "".join(c for c in report.title if c.isalnum() or c in ' _-').strip()
        if not safe_title:
            safe_title = "report"
        filename = f"{safe_title}.{format if format != 'md' else 'md'}"

        return FileResponse(
            path=str(path),
            media_type=media_type,
            filename=filename
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to download report {report_id}: {e}")
        raise HTTPException(status_code=500, detail="Download failed")


@router.get("/search")
async def search(
    q: str = Query(..., min_length=1, description="搜索关键词"),
    limit: int = Query(20, ge=1, le=100),
    storage: StorageManager = Depends(get_storage)
):
    """
    全文搜索

    使用 FTS5 进行全文搜索。
    """
    try:
        results = storage.search_items(q, limit=limit, highlight=True)
        total = storage.search_items_count(q)

        return success_response({
            "query": q,
            "results": results,
            "total": total,
            "limit": limit
        })
    except Exception as e:
        raise handle_exception(e, "Search failed", 500, "Search operation failed")


@router.get("/stream")
async def sse_stream(request: Request):
    """
    SSE 实时流

    用于接收实时进度更新。
    """
    return await sse_manager.connect(request)
