"""Simple fixed-window rate limiting per client.

In-process, so the limit applies per API instance. That is enough for the
single-instance deployment in render.yaml; with several instances, put a
shared limiter (for example at the load balancer) in front.
"""

import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, per_minute: int) -> None:
        super().__init__(app)
        self.per_minute = per_minute
        self._windows: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))

    def _key(self, request: Request) -> str:
        auth = request.headers.get("authorization", "")
        if auth:
            return "t:" + auth[-32:]
        return "ip:" + (request.client.host if request.client else "unknown")

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if self.per_minute <= 0 or request.url.path == "/health":
            return await call_next(request)
        window = int(time.time() // 60)
        key = self._key(request)
        start, count = self._windows[key]
        if start != window:
            start, count = window, 0
        count += 1
        self._windows[key] = (start, count)
        if len(self._windows) > 50_000:
            self._windows = defaultdict(
                lambda: (0, 0), {k: v for k, v in self._windows.items() if v[0] == window}
            )
        if count > self.per_minute:
            return JSONResponse(
                {"detail": "Too many requests"},
                status_code=429,
                headers={"Retry-After": str(60 - int(time.time()) % 60)},
            )
        return await call_next(request)
