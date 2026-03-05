"""
页面视图路由

提供 HTML 页面渲染。
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from src.storage.manager import StorageManager
from src.web.dependencies import get_storage

logger = logging.getLogger(__name__)

router = APIRouter(tags=["views"])

REPORT_TYPE_OPTIONS = [
    {"value": "daily", "label": "日报"},
    {"value": "weekly", "label": "周报"},
    {"value": "topic", "label": "专题"},
]


def _normalize_report_type(report_type: Optional[str]) -> Optional[str]:
    """Normalize optional report_type query input to known values only."""
    if not report_type:
        return None

    report_type = report_type.strip().lower()
    if report_type in {"daily", "weekly", "topic"}:
        return report_type
    return None


def get_templates(request: Request):
    """获取模板引擎"""
    return request.app.state.templates


@router.get("/", response_class=HTMLResponse)
@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, storage: StorageManager = Depends(get_storage)):
    """
    首页仪表盘

    展示今日数据概览、热点聚类等。
    """
    templates = get_templates(request)

    try:
        now = datetime.utcnow()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # 获取统计数据
        item_stats = storage.get_item_stats(today_start, now)

        # 获取本周热点聚类
        week_str = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
        hot_clusters = storage.get_hot_clusters(week_str, limit=6)

        # 格式化聚类数据
        clusters_data = []
        for cluster in hot_clusters:
            trend = cluster.trend_signal or {}
            clusters_data.append({
                "id": cluster.cluster_id,
                "title": cluster.topic_label,
                "keywords": cluster.keywords or [],
                "heat_score": trend.get("heat_score", 0),
                "change_marker": trend.get("change_marker"),
                "item_count": len(cluster.item_ids) if cluster.item_ids else 0,
                "category": cluster.category,
            })

        # 获取最近的报告
        recent_reports = storage.get_reports(limit=5)
        reports_data = []
        for report in recent_reports:
            reports_data.append({
                "id": report.report_id,
                "title": report.title,
                "type": report.report_type,
                "status": report.status,
                "created_at": report.generated_at.isoformat() if report.generated_at else None,
            })

        context = {
            "request": request,
            "page_title": "仪表盘",
            "nav_key": "dashboard",
            "active_query": None,
            "stats": {
                "today_items": item_stats.get("total_items", 0),
                "total_sources": len(item_stats.get("by_source", {})),
                "active_clusters": len(clusters_data),
                "pending_reports": sum(1 for r in recent_reports if r.status == "pending"),
            },
            "hot_clusters": clusters_data,
            "recent_reports": reports_data,
            "current_date": now.strftime("%Y年%m月%d日"),
            "current_week": week_str,
        }

        return templates.TemplateResponse("dashboard.html", context)
    except Exception as e:
        logger.error(f"Dashboard error: {e}")
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500
        )


@router.get("/items", response_class=HTMLResponse)
async def items_page(
    request: Request,
    page: int = Query(1, ge=1),
    source: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    storage: StorageManager = Depends(get_storage)
):
    """
    数据项列表页

    展示所有数据项，支持搜索和筛选。
    """
    templates = get_templates(request)

    try:
        size = 20
        offset = (page - 1) * size

        # 获取数据
        if search:
            items = storage.search_items(search, limit=size, offset=offset, highlight=True)
            total = storage.search_items_count(search)
        else:
            end = datetime.utcnow()
            start = end - timedelta(days=30)
            items_orm = storage.get_items_by_timerange(
                start=start,
                end=end,
                status=status,
                source=source,
                limit=size,
                offset=offset
            )
            items = [item.to_dict() for item in items_orm]
            total = storage.count_items_by_timerange(
                start=start,
                end=end,
                status=status,
                source=source,
            )

        # 格式化数据
        items_data = []
        for item in items:
            items_data.append({
                "id": item.get("item_id"),
                "title": item.get("title", "无标题"),
                "source": item.get("source", "未知"),
                "published_at": item.get("published_at"),
                "quality_score": item.get("quality_score", 0),
                "status": item.get("status", "pending"),
                "is_duplicate": item.get("is_duplicate", False),
                "category": item.get("category"),
                "snippet": item.get("content_snippet", item.get("content_text", "")[:200]),
            })

        # 获取来源列表（用于筛选器）
        now = datetime.utcnow()
        stats = storage.get_item_stats(now - timedelta(days=7), now)
        sources = list(stats.get("by_source", {}).keys())

        context = {
            "request": request,
            "page_title": "数据项",
            "nav_key": "items",
            "active_query": search,
            "items": items_data,
            "pagination": {
                "page": page,
                "size": size,
                "total": total,
                "pages": (total + size - 1) // size if total > 0 else 1,
            },
            "filters": {
                "source": source,
                "status": status,
                "search": search,
            },
            "sources": sources,
            "statuses": ["pending", "clustered", "summarized", "failed"],
        }

        return templates.TemplateResponse("items.html", context)
    except Exception as e:
        logger.error(f"Items page error: {e}")
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500
        )


@router.get("/clusters", response_class=HTMLResponse)
async def clusters_page(
    request: Request,
    week: Optional[str] = None,
    category: Optional[str] = None,
    storage: StorageManager = Depends(get_storage)
):
    """
    聚类视图页

    以卡片形式展示聚类，包含热度指示器和关键词标签。
    """
    templates = get_templates(request)

    try:
        now = datetime.utcnow()
        if not week:
            week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"

        # 获取聚类
        clusters = storage.get_clusters_by_week(week=week, category=category)

        # 格式化数据
        clusters_data = []
        for cluster in clusters:
            trend = cluster.trend_signal or {}
            summary = None
            if cluster.summary_id:
                summary = storage.get_summary(cluster.summary_id)

            clusters_data.append({
                "id": cluster.cluster_id,
                "title": cluster.topic_label,
                "keywords": cluster.keywords or [],
                "heat_score": trend.get("heat_score", 0),
                "change_marker": trend.get("change_marker"),
                "heat_change_ratio": trend.get("heat_change_ratio"),
                "item_count": len(cluster.item_ids) if cluster.item_ids else 0,
                "category": cluster.category,
                "is_featured": cluster.is_featured,
                "source_distribution": cluster.source_distribution or {},
                "sentiment_distribution": cluster.sentiment_distribution or {},
                "summary": summary.to_dict() if summary else None,
            })

        # 按热度排序
        clusters_data.sort(key=lambda x: x["heat_score"], reverse=True)

        # 提取所有关键词用于标签云
        all_keywords = {}
        for cluster in clusters_data:
            for kw in cluster["keywords"]:
                all_keywords[kw] = all_keywords.get(kw, 0) + 1

        top_keywords = sorted(all_keywords.items(), key=lambda x: x[1], reverse=True)[:20]

        context = {
            "request": request,
            "page_title": "聚类视图",
            "nav_key": "clusters",
            "active_query": None,
            "clusters": clusters_data,
            "week": week,
            "category": category,
            "top_keywords": top_keywords,
            "total_clusters": len(clusters_data),
        }

        return templates.TemplateResponse("clusters.html", context)
    except Exception as e:
        logger.error(f"Clusters page error: {e}")
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500
        )


def _render_reports_page(
    request: Request,
    storage: StorageManager,
    *,
    page: int,
    report_type: Optional[str],
    page_title: str,
    nav_key: str,
    type_filter_enabled: bool,
):
    """Render reports list for all/typed report pages."""
    templates = get_templates(request)

    size = 12
    offset = (page - 1) * size

    reports = storage.get_reports(
        report_type=report_type,
        limit=size,
        offset=offset,
    )
    total = storage.count_reports(report_type=report_type)

    reports_data = []
    for report in reports:
        reports_data.append({
            "id": report.report_id,
            "title": report.title,
            "subtitle": report.subtitle,
            "type": report.report_type,
            "period": report.period,
            "status": report.status,
            "created_at": report.generated_at.isoformat() if report.generated_at else None,
            "has_markdown": bool(report.markdown_path),
            "has_html": bool(report.html_path),
            "stats": report.stats_json or {},
        })

    context = {
        "request": request,
        "page_title": page_title,
        "nav_key": nav_key,
        "active_query": None,
        "reports": reports_data,
        "page": page,
        "report_type": report_type,
        "type_filter_enabled": type_filter_enabled,
        "report_types": REPORT_TYPE_OPTIONS,
        "pagination": {
            "page": page,
            "size": size,
            "total": total,
            "pages": (total + size - 1) // size if total > 0 else 1,
        },
    }
    return templates.TemplateResponse("reports.html", context)


@router.get("/reports", response_class=HTMLResponse)
async def reports_page(
    request: Request,
    page: int = Query(1, ge=1),
    report_type: Optional[str] = None,
    storage: StorageManager = Depends(get_storage)
):
    """
    报告列表页

    展示生成的报告列表。
    """
    try:
        normalized_type = _normalize_report_type(report_type)
        return _render_reports_page(
            request=request,
            storage=storage,
            page=page,
            report_type=normalized_type,
            page_title="报告列表",
            nav_key="reports",
            type_filter_enabled=True,
        )
    except Exception as e:
        logger.error(f"Reports page error: {e}")
        templates = get_templates(request)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500
        )


@router.get("/daily", response_class=HTMLResponse)
async def daily_reports_page(
    request: Request,
    page: int = Query(1, ge=1),
    storage: StorageManager = Depends(get_storage),
):
    """日报页面（计划路由别名）。"""
    try:
        return _render_reports_page(
            request=request,
            storage=storage,
            page=page,
            report_type="daily",
            page_title="日报",
            nav_key="daily",
            type_filter_enabled=False,
        )
    except Exception as e:
        logger.error(f"Daily reports page error: {e}")
        templates = get_templates(request)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500,
        )


@router.get("/weekly", response_class=HTMLResponse)
async def weekly_reports_page(
    request: Request,
    page: int = Query(1, ge=1),
    storage: StorageManager = Depends(get_storage),
):
    """周报页面（计划路由别名）。"""
    try:
        return _render_reports_page(
            request=request,
            storage=storage,
            page=page,
            report_type="weekly",
            page_title="周报",
            nav_key="weekly",
            type_filter_enabled=False,
        )
    except Exception as e:
        logger.error(f"Weekly reports page error: {e}")
        templates = get_templates(request)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500,
        )


@router.get("/topics", response_class=HTMLResponse)
async def topic_reports_page(
    request: Request,
    page: int = Query(1, ge=1),
    storage: StorageManager = Depends(get_storage),
):
    """专题页面（计划路由别名）。"""
    try:
        return _render_reports_page(
            request=request,
            storage=storage,
            page=page,
            report_type="topic",
            page_title="专题",
            nav_key="topics",
            type_filter_enabled=False,
        )
    except Exception as e:
        logger.error(f"Topic reports page error: {e}")
        templates = get_templates(request)
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500,
        )


@router.get("/search", response_class=HTMLResponse)
async def search_page(
    request: Request,
    q: Optional[str] = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    storage: StorageManager = Depends(get_storage),
):
    """独立全文检索页面。"""
    templates = get_templates(request)

    try:
        query = (q or "").strip()
        size = 20
        offset = (page - 1) * size
        total = 0
        results = []

        if query:
            try:
                rows = storage.search_items(query, limit=size, offset=offset, highlight=True)
                total = storage.search_items_count(query)
            except Exception as search_error:
                # FTS 在部分测试/运行环境下可能不可用，降级到普通匹配避免页面 500。
                logger.warning(f"FTS search unavailable, fallback to in-memory match: {search_error}")
                end = datetime.utcnow()
                start = end - timedelta(days=365)
                fallback_items = storage.get_items_by_timerange(
                    start=start,
                    end=end,
                    limit=max(size * 12, 240),
                    offset=0,
                )
                lowered = query.lower()
                matched = []
                for item in fallback_items:
                    title = (item.title or "").lower()
                    content_text = (item.content_text or "").lower()
                    if lowered in title or lowered in content_text:
                        matched.append(item.to_dict())

                total = len(matched)
                rows = matched[offset:offset + size]

            for row in rows:
                snippet = row.get("content_snippet") or row.get("content_text") or ""
                snippet = " ".join(snippet.split())
                if len(snippet) > 280:
                    snippet = f"{snippet[:280]}..."

                results.append({
                    "id": row.get("item_id"),
                    "title": row.get("title") or "无标题",
                    "source": row.get("source") or "未知来源",
                    "published_at": row.get("published_at"),
                    "status": row.get("status"),
                    "category": row.get("category"),
                    "quality_score": row.get("quality_score", 0),
                    "snippet": snippet,
                })

        context = {
            "request": request,
            "page_title": "搜索",
            "nav_key": "search",
            "active_query": query,
            "query": query,
            "results": results,
            "pagination": {
                "page": page,
                "size": size,
                "total": total,
                "pages": (total + size - 1) // size if total > 0 else 1,
            },
        }
        return templates.TemplateResponse("search.html", context)
    except Exception as e:
        logger.error(f"Search page error: {e}")
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500,
        )


@router.get("/reports/{report_id}", response_class=HTMLResponse)
async def report_view(
    request: Request,
    report_id: str,
    storage: StorageManager = Depends(get_storage)
):
    """
    报告预览页

    嵌入渲染后的 HTML 报告。
    """
    templates = get_templates(request)

    try:
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")

        # 读取 HTML 内容
        html_content = None
        if report.html_path:
            from pathlib import Path
            path = Path(report.html_path)
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        html_content = f.read()
                except Exception as e:
                    logger.error(f"Failed to read report HTML: {e}")

        context = {
            "request": request,
            "page_title": report.title,
            "nav_key": {
                "daily": "daily",
                "weekly": "weekly",
                "topic": "topics",
            }.get(report.report_type, "reports"),
            "active_query": None,
            "report": {
                "id": report.report_id,
                "title": report.title,
                "subtitle": report.subtitle,
                "type": report.report_type,
                "period": report.period,
                "status": report.status,
                "created_at": report.generated_at.isoformat() if report.generated_at else None,
            },
            "html_content": html_content,
            "has_markdown": bool(report.markdown_path),
            "has_html": bool(report.html_path),
        }

        return templates.TemplateResponse("report_view.html", context)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Report view error: {e}")
        return templates.TemplateResponse(
            "error.html",
            {"request": request, "error": str(e)},
            status_code=500
        )
