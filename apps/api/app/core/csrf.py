"""CSRF double-submit protection and HTTP security headers middleware."""

from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.exceptions import AppError
from app.core.security import constant_time_equals

CSRF_COOKIE_NAME = "sw_csrf_token"
ACCESS_COOKIE_NAME = "sw_access_token"
REFRESH_COOKIE_NAME = "sw_refresh_token"
CSRF_HEADER_NAME = "X-CSRF-Token"

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_CSRF_EXEMPT_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password/validate",
    "/api/v1/auth/reset-password",
}


def verify_csrf_if_cookie_auth(request: Request) -> None:
    """Enforce double-submit CSRF validation for cookie-authenticated mutations."""
    if request.method.upper() not in _MUTATING_METHODS:
        return
    if request.url.path in _CSRF_EXEMPT_PATHS:
        return

    # Requests using explicit Bearer token auth (non-cookie API clients) are not CSRF-vulnerable.
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return

    has_session_cookie = bool(
        request.cookies.get(ACCESS_COOKIE_NAME) or request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if not has_session_cookie:
        return

    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME, "")
    header_csrf = request.headers.get(CSRF_HEADER_NAME, "")
    if not cookie_csrf or not header_csrf or not constant_time_equals(cookie_csrf, header_csrf):
        raise AppError(
            status_code=403,
            title="CSRF Validation Failed",
            detail="Missing or invalid X-CSRF-Token header for cookie-authenticated request.",
            error_type="https://sourcewise.dev/problems/csrf-invalid",
        )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach strict defensive security headers to every HTTP response."""

    def __init__(self, app: Any, *, enable_hsts: bool = False) -> None:
        super().__init__(app)
        self._enable_hsts = enable_hsts

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        if self._enable_hsts:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response
