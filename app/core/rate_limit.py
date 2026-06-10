"""
Redis-backed rate limiter for auth endpoints.

Spec requirement (NFR-SEC-03): max 10 auth attempts per 15 minutes per IP.
Uses a sliding fixed-window counter stored in Redis with TTL.
"""
import logging

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

_AUTH_PATHS = {
    "/api/driver/auth/login",
    "/api/parent/auth/login",
    "/api/vehicle-owner/auth/login",
    "/api/superadmin/auth/login",
    "/auth/login",
}

_WINDOW_SECONDS = 900  # 15 minutes
_MAX_ATTEMPTS = 10


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Block IPs that exceed _MAX_ATTEMPTS auth requests in _WINDOW_SECONDS."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method != "POST" or request.url.path not in _AUTH_PATHS:
            return await call_next(request)

        client_ip = (
            request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or (request.client.host if request.client else "unknown")
        )

        try:
            redis = request.app.state.redis
        except AttributeError:
            # Redis not wired to app.state — skip limiting rather than crash
            return await call_next(request)

        if redis is None:
            return await call_next(request)

        key = f"rate:auth:{client_ip}"
        try:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, _WINDOW_SECONDS)
            if count > _MAX_ATTEMPTS:
                logger.warning("Rate limit exceeded for IP %s on %s", client_ip, request.url.path)
                return Response(
                    content='{"detail":"Too many authentication attempts. Try again in 15 minutes."}',
                    status_code=429,
                    media_type="application/json",
                )
        except Exception as exc:
            # Redis failure must not block auth — degrade gracefully
            logger.error("Rate limiter Redis error: %s", exc)

        return await call_next(request)
