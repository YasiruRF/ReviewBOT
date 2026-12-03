import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class SecurityMiddleware(BaseHTTPMiddleware):
    """Enforces payload size limits, basic sliding-window rate limiting, and security headers."""

    def __init__(self, app, max_payload_bytes: int = 5 * 1024 * 1024, rate_limit_per_minute: int = 120) -> None:
        super().__init__(app)
        self.max_payload_bytes = max_payload_bytes
        self.rate_limit_per_minute = rate_limit_per_minute
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit():
            if int(content_length) > self.max_payload_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Payload exceeds maximum allowed size."},
                )

        # Sliding-window rate limit per client IP (exempt /health)
        if request.url.path != "/health":
            client_ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            bucket = self._buckets[client_ip]
            cutoff = now - 60.0
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.rate_limit_per_minute:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry later."},
                )
            bucket.append(now)

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
