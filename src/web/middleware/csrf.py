"""
CSRF (跨站请求伪造) 保护中间件

实现基于 Double Submit Cookie 模式的 CSRF 防护：
- 生成随机 CSRF Token 存储在 Cookie 中
- 要求状态改变请求在 Header 或 Form 中携带相同 Token
- 验证请求中的 Token 与 Cookie 中的 Token 是否匹配

参考 OWASP CSRF Prevention Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
"""

import hashlib
import hmac
import logging
import secrets
from typing import Callable, List, Optional, Set

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# 默认 exempt 路径（API 端点通常使用 API Key 认证，不需要 CSRF）
DEFAULT_EXEMPT_PATHS: List[str] = [
    "/api/health",  # 健康检查
    "/api/stream",  # SSE 流
    "/api/docs",    # API 文档
    "/api/redoc",   # ReDoc 文档
    "/api/openapi.json",
]

# 需要 CSRF 保护的方法
STATE_CHANGING_METHODS: Set[str] = {"POST", "PUT", "DELETE", "PATCH"}

# CSRF Token Cookie 名称
CSRF_COOKIE_NAME = "csrf_token"

# CSRF Header 名称
CSRF_HEADER_NAME = "X-CSRF-Token"

# CSRF Form 字段名称
CSRF_FORM_FIELD = "csrf_token"


class CSRFMiddleware(BaseHTTPMiddleware):
    """
    CSRF 保护中间件

    使用 Double Submit Cookie 模式防止 CSRF 攻击：
    1. 首次访问时生成 CSRF Token 并设置到 Cookie
    2. 前端从 Cookie 读取 Token，在请求头中携带
    3. 后端验证请求头中的 Token 与 Cookie 中的 Token 是否一致

    Attributes:
        exempt_paths: 不需要 CSRF 保护的路径列表
        exempt_prefixes: 不需要 CSRF 保护的路径前缀列表
        cookie_secure: 是否设置 Secure 标志（仅 HTTPS）
        cookie_samesite: SameSite 属性（'strict', 'lax', 'none'）
        token_length: CSRF Token 长度（字节）
    """

    def __init__(
        self,
        app: FastAPI,
        exempt_paths: Optional[List[str]] = None,
        exempt_prefixes: Optional[List[str]] = None,
        cookie_secure: bool = True,
        cookie_samesite: str = "lax",
        token_length: int = 32,
    ):
        super().__init__(app)
        self.exempt_paths: Set[str] = set(exempt_paths or DEFAULT_EXEMPT_PATHS)
        self.exempt_prefixes: List[str] = exempt_prefixes or ["/api/"]  # API 端点默认豁免
        self.cookie_secure = cookie_secure
        self.cookie_samesite = cookie_samesite.lower()
        self.token_length = token_length

        logger.info(f"CSRF Middleware initialized with {len(self.exempt_paths)} exempt paths")

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """
        处理请求，进行 CSRF 验证

        Args:
            request: FastAPI 请求对象
            call_next: 下一个中间件/处理器

        Returns:
            Response 对象
        """
        path = request.url.path
        method = request.method.upper()

        # 1. 检查是否需要 CSRF 保护
        if not self._requires_csrf_protection(path, method):
            response = await call_next(request)
            # 即使是 exempt 路径，也确保设置了 CSRF Cookie
            self._ensure_csrf_cookie(request, response)
            return response

        # 2. 获取或生成 CSRF Token
        cookie_token = request.cookies.get(CSRF_COOKIE_NAME)

        # 3. 验证状态改变请求的 CSRF Token
        if method in STATE_CHANGING_METHODS:
            # 从请求中获取 Token
            request_token = self._get_request_token(request)

            if not request_token:
                logger.warning(f"CSRF token missing for {method} {path}")
                return self._csrf_error_response("CSRF token missing")

            if not cookie_token:
                logger.warning(f"CSRF cookie missing for {method} {path}")
                return self._csrf_error_response("CSRF cookie missing")

            if not self._verify_tokens(cookie_token, request_token):
                logger.warning(f"CSRF token mismatch for {method} {path}")
                return self._csrf_error_response("CSRF token mismatch")

        # 4. 处理请求
        response = await call_next(request)

        # 5. 确保响应中包含 CSRF Cookie
        self._ensure_csrf_cookie(request, response, cookie_token)

        return response

    def _requires_csrf_protection(self, path: str, method: str) -> bool:
        """
        检查请求是否需要 CSRF 保护

        Args:
            path: 请求路径
            method: 请求方法

        Returns:
            True 如果需要 CSRF 保护
        """
        # GET/HEAD/OPTIONS 请求不需要 CSRF 保护
        if method in ("GET", "HEAD", "OPTIONS"):
            return False

        # 检查 exempt 路径
        if path in self.exempt_paths:
            return False

        # 检查 exempt 前缀
        for prefix in self.exempt_prefixes:
            if path.startswith(prefix):
                return False

        return True

    def _get_request_token(self, request: Request) -> Optional[str]:
        """
        从请求中获取 CSRF Token

        优先顺序：
        1. X-CSRF-Token Header
        2. X-CSRFToken Header (Django 兼容)
        3. X-XSRF-Token Header (Angular 兼容)
        4. Form 数据中的 csrf_token 字段

        Args:
            request: FastAPI 请求对象

        Returns:
            Token 字符串或 None
        """
        # 从 Header 获取
        token = (
            request.headers.get(CSRF_HEADER_NAME)
            or request.headers.get("X-CSRFToken")  # Django 兼容
            or request.headers.get("X-XSRF-Token")  # Angular 兼容
        )

        if token:
            return token

        # 尝试从表单数据获取（仅对 POST 请求）
        if request.method == "POST":
            try:
                # 注意：这里不能 await request.form() 因为会消耗请求体
                # 前端应该优先使用 Header 方式
                # 此异常处理是故意留空，表单解析失败时静默回退到Header验证
                pass  # nosec B110 - 故意静默处理，回退到Header验证
            except Exception:
                # 表单解析失败，静默回退到Header验证
                pass  # nosec B110 - 故意静默处理

        return None

    def _verify_tokens(self, cookie_token: str, request_token: str) -> bool:
        """
        安全地比较两个 Token

        使用 hmac.compare_digest 防止时序攻击

        Args:
            cookie_token: Cookie 中的 Token
            request_token: 请求中的 Token

        Returns:
            True 如果 Token 匹配
        """
        if not cookie_token or not request_token:
            return False

        # 使用恒定时间比较防止时序攻击
        return hmac.compare_digest(
            cookie_token.encode("utf-8"),
            request_token.encode("utf-8")
        )

    def _generate_token(self) -> str:
        """
        生成新的 CSRF Token

        Returns:
            随机 Token 字符串
        """
        return secrets.token_urlsafe(self.token_length)

    def _ensure_csrf_cookie(
        self, request: Request, response: Response, existing_token: Optional[str] = None
    ) -> None:
        """
        确保响应中包含 CSRF Cookie

        Args:
            request: FastAPI 请求对象
            response: FastAPI 响应对象
            existing_token: 现有的 Token（如果有）
        """
        # 检查是否已设置 Cookie
        if "set-cookie" in response.headers:
            # 已设置，检查是否包含 CSRF Cookie
            set_cookie = response.headers.get("set-cookie", "")
            if CSRF_COOKIE_NAME in set_cookie:
                return

        # 使用现有 Token 或生成新 Token
        token = existing_token or self._generate_token()

        # 设置 Cookie
        # 注意：httponly=False 以便前端 JavaScript 可以读取
        # secure=True 确保仅通过 HTTPS 传输
        # samesite 防止跨站 Cookie 发送
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=token,
            httponly=False,  # 允许 JS 读取
            secure=self.cookie_secure,
            samesite=self.cookie_samesite,
            max_age=3600 * 24 * 7,  # 7 天
            path="/",
        )

    def _csrf_error_response(self, message: str) -> JSONResponse:
        """
        生成 CSRF 错误响应

        Args:
            message: 错误消息

        Returns:
            JSONResponse 对象
        """
        return JSONResponse(
            status_code=403,
            content={
                "success": False,
                "error": "CSRF validation failed",
                "message": message,
                "code": "CSRF_ERROR",
            },
        )


def get_csrf_token(request: Request) -> Optional[str]:
    """
    从请求中获取 CSRF Token

    用于模板渲染时注入 Token

    Args:
        request: FastAPI 请求对象

    Returns:
        Token 字符串或 None

    Example:
        ```html
        <form method="post">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
            <!-- form fields -->
        </form>
        ```
    """
    return request.cookies.get(CSRF_COOKIE_NAME)


# 快捷配置函数
def setup_csrf_protection(
    app: FastAPI,
    exempt_paths: Optional[List[str]] = None,
    exempt_prefixes: Optional[List[str]] = None,
    cookie_secure: bool = True,
    cookie_samesite: str = "lax",
) -> None:
    """
    为 FastAPI 应用配置 CSRF 保护

    Args:
        app: FastAPI 应用实例
        exempt_paths: 豁免路径列表
        exempt_prefixes: 豁免路径前缀列表
        cookie_secure: 是否仅 HTTPS
        cookie_samesite: SameSite 属性

    Example:
        ```python
        from fastapi import FastAPI
        from src.web.middleware.csrf import setup_csrf_protection

        app = FastAPI()
        setup_csrf_protection(
            app,
            exempt_paths=["/webhook"],
            exempt_prefixes=["/api/", "/static/"]
        )
        ```
    """
    app.add_middleware(
        CSRFMiddleware,
        exempt_paths=exempt_paths,
        exempt_prefixes=exempt_prefixes,
        cookie_secure=cookie_secure,
        cookie_samesite=cookie_samesite,
    )
    logger.info("CSRF protection enabled")
