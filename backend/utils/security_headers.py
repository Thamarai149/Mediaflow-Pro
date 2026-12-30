"""Production HTTP security headers and request-size guard middlewares."""

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import get_settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach hardened OWASP security headers to every HTTP response."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        settings = get_settings()

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "0"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        # Required so Google Sign-In popup can postMessage credentials back safely.
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"

        # Content Security Policy allowing self, Google Sign-In, Font Awesome, and Google Fonts.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://accounts.google.com https://apis.google.com; "
            "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://fonts.googleapis.com https://accounts.google.com; "
            "font-src 'self' https://cdnjs.cloudflare.com https://fonts.gstatic.com data:; "
            "img-src 'self' data: https:; "
            "connect-src 'self' ws: wss: https://accounts.google.com https://oauth2.googleapis.com; "
            "frame-src 'self' https://accounts.google.com; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none';"
        )

        # Enforce HSTS in production or when served behind an HTTPS proxy (e.g. Cloud Run).
        forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
        if settings.APP_ENV == "production" or forwarded_proto == "https" or request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains; preload"
            )

        return response


class MaxBodySizeMiddleware(BaseHTTPMiddleware):
    """Reject oversized HTTP request bodies to prevent memory/DoS abuse."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > settings.MAX_REQUEST_BODY_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds maximum allowed size."},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
        return await call_next(request)
