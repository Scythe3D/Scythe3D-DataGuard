from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core import metrics


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.request_id = request.headers.get("x-request-id", uuid4().hex)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs one structured line per request and feeds /api/metrics."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        import logging
        import time

        logger = logging.getLogger("dataguard.http")
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - started) * 1000
        route = request.scope.get("route")
        route_path = getattr(route, "path", None) or request.url.path
        request_id = getattr(request.state, "request_id", "-")
        logger.info(
            "request method=%s path=%s route=%s status=%d duration_ms=%.1f request_id=%s",
            request.method,
            request.url.path,
            route_path,
            response.status_code,
            duration_ms,
            request_id,
        )
        metrics.observe_request(request.method, route_path, response.status_code, duration_ms / 1000)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response
