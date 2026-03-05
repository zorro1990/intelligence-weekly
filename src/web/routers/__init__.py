"""
Web 路由模块

包含 API 路由和页面视图路由。
"""

from src.web.routers.api import router as api_router
from src.web.routers.views import router as views_router

__all__ = ["api_router", "views_router"]
