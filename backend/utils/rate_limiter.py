"""Sliding-window rate limiter with proxy support and stricter auth brute-force protection."""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import get_settings


AUTH_RATE_LIMITED_PATHS = {"/api/auth/login", "/api/auth/register", "/api/auth/google"}


def _get_client_ip(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip
    return request.client.host if request.client else "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Limits API requests per client IP, with tighter limits on authentication routes."""

    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/") or path == "/api/health":
            return await call_next(request)

        settings = get_settings()
        client_ip = _get_client_ip(request, settings.TRUST_PROXY_HEADERS)
        now = time.monotonic()
        window = settings.RATE_LIMIT_WINDOW_SECONDS

        is_auth_route = path in AUTH_RATE_LIMITED_PATHS
        limit = settings.AUTH_RATE_LIMIT_REQUESTS if is_auth_route else settings.RATE_LIMIT_REQUESTS
        bucket_key = f"auth:{client_ip}" if is_auth_route else f"api:{client_ip}"

        with self._lock:
            bucket = self._hits[bucket_key]
            cutoff = now - window
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Rate limit exceeded. Please wait before trying again.",
                        "retry_after_seconds": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        return response
