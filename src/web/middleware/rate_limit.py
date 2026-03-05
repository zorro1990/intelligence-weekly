"""
速率限制中间件

基于内存的滑动窗口速率限制实现，支持按客户端 IP 和端点进行限制。

特性:
- 滑动窗口算法，比固定窗口更平滑
- 支持按路径和方法配置不同限制
- 自动清理过期的请求记录
- 429 响应包含 Retry-After 头

参考 OWASP Rate Limiting Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Denial_of_Service_Cheat_Sheet.html
"""

import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


@dataclass
class RateLimitConfig:
    """
    速率限制配置

    Attributes:
        requests: 时间窗口内允许的请求数
        window: 时间窗口（秒）
        burst: 突发请求数（可选，用于令牌桶模式）
    """
    requests: int
    window: int
    burst: Optional[int] = None

    def __post_init__(self):
        if self.burst is None:
            self.burst = self.requests


@dataclass
class RequestRecord:
    """
    请求记录

    用于滑动窗口计数
    """
    timestamps: List[float] = field(default_factory=list)

    def count_in_window(self, window_start: float) -> int:
        """计算窗口内的请求数"""
        return sum(1 for ts in self.timestamps if ts >= window_start)

    def add_request(self, timestamp: float, window_start: float) -> None:
        """添加请求记录，同时清理过期记录"""
        # 清理过期记录
        self.timestamps = [ts for ts in self.timestamps if ts >= window_start]
        self.timestamps.append(timestamp)

    def cleanup(self, window_start: float) -> None:
        """清理过期记录"""
        self.timestamps = [ts for ts in self.timestamps if ts >= window_start]


class RateLimiter:
    """
    速率限制器

    使用滑动窗口算法实现，基于内存存储。
    注意：此实现适用于单实例部署，多实例需要使用 Redis 等共享存储。
    """

    def __init__(self):
        # 存储结构: {key: RequestRecord}
        self._storage: Dict[str, RequestRecord] = defaultdict(RequestRecord)
        self._last_cleanup = time.time()
        self._cleanup_interval = 60  # 每60秒清理一次过期记录

    def is_allowed(
        self,
        key: str,
        config: RateLimitConfig,
        now: Optional[float] = None
    ) -> Tuple[bool, int, int, int]:
        """
        检查请求是否允许

        Args:
            key: 限制键（通常是 IP + 端点）
            config: 速率限制配置
            now: 当前时间戳（可选，用于测试）

        Returns:
            Tuple of (allowed, current_count, limit, retry_after)
            - allowed: 是否允许请求
            - current_count: 当前窗口内的请求数
            - limit: 限制数
            - retry_after: 需要等待的秒数（如果受限）
        """
        now = now or time.time()
        window_start = now - config.window

        # 定期清理过期记录
        self._maybe_cleanup(now)

        record = self._storage[key]
        record.cleanup(window_start)

        current_count = record.count_in_window(window_start)

        if current_count >= config.requests:
            # 计算需要等待的时间
            if record.timestamps:
                oldest_in_window = min(record.timestamps)
                retry_after = int(oldest_in_window + config.window - now) + 1
            else:
                retry_after = config.window
            return False, current_count, config.requests, max(0, retry_after)

        record.add_request(now, window_start)
        return True, current_count + 1, config.requests, 0

    def _maybe_cleanup(self, now: float) -> None:
        """定期清理过期记录"""
        if now - self._last_cleanup < self._cleanup_interval:
            return

        # 找到最大的窗口时间
        max_window = 3600  # 默认1小时
        cutoff = now - max_window

        # 清理空记录
        empty_keys = [
            key for key, record in self._storage.items()
            if not record.timestamps or all(ts < cutoff for ts in record.timestamps)
        ]
        for key in empty_keys:
            del self._storage[key]

        self._last_cleanup = now
        if empty_keys:
            logger.debug(f"Rate limiter cleanup: removed {len(empty_keys)} expired records")


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    速率限制中间件

    为不同端点配置不同的速率限制策略。

    默认限制策略:
    - 搜索 API: 60/分钟
    - 报告生成: 5/分钟
    - 登录/敏感操作: 10/分钟
    - 其他 API: 100/分钟
    - 静态资源: 300/分钟

    Attributes:
        default_limit: 默认速率限制
        path_limits: 路径特定的速率限制
        exempt_paths: 豁免路径
        key_func: 生成限制键的函数
        header_mapping: 响应头映射
    """

    # 默认限制配置
    DEFAULT_LIMITS = {
        "search": RateLimitConfig(requests=60, window=60),      # 60/分钟
        "generate": RateLimitConfig(requests=5, window=60),     # 5/分钟
        "sensitive": RateLimitConfig(requests=10, window=60),   # 10/分钟
        "api": RateLimitConfig(requests=100, window=60),        # 100/分钟
        "static": RateLimitConfig(requests=300, window=60),     # 300/分钟
    }

    def __init__(
        self,
        app: FastAPI,
        default_limit: Optional[RateLimitConfig] = None,
        path_limits: Optional[Dict[str, RateLimitConfig]] = None,
        exempt_paths: Optional[Set[str]] = None,
        exempt_prefixes: Optional[List[str]] = None,
        key_func: Optional[Callable[[Request], str]] = None,
        enable_headers: bool = True,
    ):
        super().__init__(app)
        self.limiter = RateLimiter()
        self.default_limit = default_limit or self.DEFAULT_LIMITS["api"]
        self.path_limits = path_limits or self._default_path_limits()
        self.exempt_paths = exempt_paths or set()
        self.exempt_prefixes = exempt_prefixes or []
        self.key_func = key_func or self._default_key_func
        self.enable_headers = enable_headers

        logger.info("Rate limit middleware initialized")

    def _default_path_limits(self) -> Dict[str, RateLimitConfig]:
        """默认路径限制配置"""
        return {
            # 搜索 API
            "GET:/api/search": self.DEFAULT_LIMITS["search"],
            "POST:/api/search": self.DEFAULT_LIMITS["search"],

            # 报告生成
            "POST:/api/generate": self.DEFAULT_LIMITS["generate"],

            # 敏感操作（登录、下载等）
            "POST:/api/login": self.DEFAULT_LIMITS["sensitive"],
            "POST:/api/auth": self.DEFAULT_LIMITS["sensitive"],
            "GET:/api/reports/*/download": self.DEFAULT_LIMITS["sensitive"],
        }

    def _default_key_func(self, request: Request) -> str:
        """
        默认的限流键生成函数

        基于客户端 IP 和请求路径
        """
        # 获取客户端 IP
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            # 取第一个 IP（原始客户端）
            client_ip = forwarded.split(",")[0].strip()
        else:
            client_ip = request.client.host if request.client else "unknown"

        # 结合路径生成键
        path = request.url.path
        return f"{client_ip}:{path}"

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """
        处理请求，进行速率限制检查
        """
        path = request.url.path
        method = request.method

        # 检查是否豁免
        if self._is_exempt(path):
            return await call_next(request)

        # 获取速率限制配置
        config = self._get_limit_config(method, path)

        # 生成限制键
        key = self.key_func(request)

        # 检查速率限制
        allowed, current, limit, retry_after = self.limiter.is_allowed(key, config)

        if not allowed:
            logger.warning(f"Rate limit exceeded for {key}: {current}/{limit}")
            return self._rate_limit_response(retry_after, current, limit)

        # 处理请求
        response = await call_next(request)

        # 添加速率限制头
        if self.enable_headers:
            response.headers["X-RateLimit-Limit"] = str(limit)
            response.headers["X-RateLimit-Remaining"] = str(max(0, limit - current))
            response.headers["X-RateLimit-Window"] = str(config.window)

        return response

    def _is_exempt(self, path: str) -> bool:
        """检查路径是否豁免"""
        if path in self.exempt_paths:
            return True

        for prefix in self.exempt_prefixes:
            if path.startswith(prefix):
                return True

        return False

    def _get_limit_config(self, method: str, path: str) -> RateLimitConfig:
        """
        获取路径的速率限制配置

        按优先级查找：
        1. 精确匹配 METHOD:PATH
        2. 通配符匹配
        3. 默认配置
        """
        # 精确匹配
        exact_key = f"{method}:{path}"
        if exact_key in self.path_limits:
            return self.path_limits[exact_key]

        # 通配符匹配（简化实现）
        for pattern, config in self.path_limits.items():
            if self._match_pattern(pattern, method, path):
                return config

        # 根据路径类型返回默认配置
        if path.startswith("/static/") or "." in path.split("/")[-1]:
            return self.DEFAULT_LIMITS["static"]

        if path.startswith("/api/"):
            return self.DEFAULT_LIMITS["api"]

        return self.default_limit

    def _match_pattern(self, pattern: str, method: str, path: str) -> bool:
        """
        简单的通配符匹配

        支持 * 作为通配符
        """
        if not pattern.startswith(method + ":"):
            return False

        pattern_path = pattern[len(method) + 1:]

        if "*" in pattern_path:
            # 通配符匹配
            parts = pattern_path.split("*")
            if len(parts) == 2:
                prefix, suffix = parts
                return path.startswith(prefix) and path.endswith(suffix)

        return False

    def _rate_limit_response(
        self, retry_after: int, current: int, limit: int
    ) -> JSONResponse:
        """
        生成速率限制响应

        Args:
            retry_after: 需要等待的秒数
            current: 当前请求数
            limit: 限制数

        Returns:
            JSONResponse with 429 status
        """
        response = JSONResponse(
            status_code=429,
            content={
                "success": False,
                "error": "Rate limit exceeded",
                "message": f"Too many requests. Please try again in {retry_after} seconds.",
                "code": "RATE_LIMIT_EXCEEDED",
                "retry_after": retry_after,
            },
        )
        response.headers["Retry-After"] = str(retry_after)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = "0"
        return response


def setup_rate_limiting(
    app: FastAPI,
    default_requests: int = 100,
    default_window: int = 60,
    search_limit: int = 60,
    generate_limit: int = 5,
    sensitive_limit: int = 10,
    exempt_paths: Optional[Set[str]] = None,
    exempt_prefixes: Optional[List[str]] = None,
) -> None:
    """
    为 FastAPI 应用配置速率限制

    Args:
        app: FastAPI 应用实例
        default_requests: 默认请求限制
        default_window: 默认时间窗口（秒）
        search_limit: 搜索 API 限制
        generate_limit: 报告生成限制
        sensitive_limit: 敏感操作限制
        exempt_paths: 豁免路径集合
        exempt_prefixes: 豁免路径前缀列表

    Example:
        ```python
        from fastapi import FastAPI
        from src.web.middleware.rate_limit import setup_rate_limiting

        app = FastAPI()
        setup_rate_limiting(
            app,
            search_limit=60,
            generate_limit=5,
            sensitive_limit=10
        )
        ```
    """
    default_limit = RateLimitConfig(
        requests=default_requests,
        window=default_window
    )

    path_limits = {
        "GET:/api/search": RateLimitConfig(requests=search_limit, window=60),
        "POST:/api/search": RateLimitConfig(requests=search_limit, window=60),
        "POST:/api/generate": RateLimitConfig(requests=generate_limit, window=60),
    }

    app.add_middleware(
        RateLimitMiddleware,
        default_limit=default_limit,
        path_limits=path_limits,
        exempt_paths=exempt_paths or {"/api/health", "/api/stream"},
        exempt_prefixes=exempt_prefixes or ["/static/", "/api/docs", "/api/redoc"],
    )
    logger.info(
        f"Rate limiting enabled: search={search_limit}/min, "
        f"generate={generate_limit}/min, sensitive={sensitive_limit}/min"
    )
