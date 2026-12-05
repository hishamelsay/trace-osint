"""Request correlation and access logging.

Every request gets an id, either supplied by the caller in the configured
header or generated here. The id is bound to the logging context, returned in
the response header and repeated in error bodies, so a user-visible failure can
be traced to the exact log line.
"""

from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger, set_request_id

logger = get_logger("app.access")

_MAX_REQUEST_ID_LENGTH = 64


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id and emit one structured access record per request."""

    def __init__(self, app, header_name: str = "X-Request-ID") -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self.header_name = header_name

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(self.header_name, "")
        request_id = incoming.strip()[:_MAX_REQUEST_ID_LENGTH] or uuid.uuid4().hex
        set_request_id(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "request failed",
                extra={"method": request.method, "path": request.url.path, "duration_ms": duration_ms},
            )
            raise
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers[self.header_name] = request_id
        logger.info(
            "request completed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
