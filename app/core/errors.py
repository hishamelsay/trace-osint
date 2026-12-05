"""Typed application exceptions and the single error response shape.

Every failure the API can produce is expressed as an :class:`AppError`
subclass, so handlers translate one type instead of guessing at strings. The
response body is always::

    {"error": {"code": "...", "message": "...", "request_id": "...", "details": ...}}

Infrastructure failures are never turned into negative findings here: an
upstream problem raises, it does not report "not found".
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status

# Starlette renamed this constant; support both spellings without a warning.
HTTP_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger, get_request_id

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for expected, typed application failures."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error"
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Any = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        self.message = message or self.message
        self.details = details
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        super().__init__(self.message)


class BadRequestError(AppError):
    """The request is well formed but cannot be honoured as sent."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"
    message = "The request could not be processed."


class NotFoundError(AppError):
    """A referenced resource does not exist."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    message = "The requested resource was not found."

    def __init__(self, resource: str, identifier: str | int) -> None:
        super().__init__(f"{resource} '{identifier}' was not found.", details={"resource": resource})


class ConflictError(AppError):
    """The request conflicts with the current state of a resource."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    message = "The request conflicts with the current state of the resource."


class RateLimitedError(AppError):
    """A dependency refused the request because of rate limiting."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"
    message = "Too many requests; retry later."


class UpstreamError(AppError):
    """A dependency failed. This is an infrastructure failure, not a finding."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "upstream_error"
    message = "An upstream dependency failed."


class ConfigurationError(AppError):
    """The application is misconfigured and cannot serve the request."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    code = "configuration_error"
    message = "The application is not configured correctly."


class ValidationFailedError(AppError):
    """One or more fields are invalid.

    Used by validation that needs the running application's settings, such as
    phone normalisation with a configured region. It produces the same envelope
    as a framework validation error, so a caller cannot tell the two apart.
    """

    status_code = HTTP_422
    code = "validation_error"
    message = "One or more fields are invalid."

    def __init__(self, details: list[dict[str, str]]) -> None:
        super().__init__(self.message, details=details)


def error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    """Build the canonical error body."""
    body: dict[str, Any] = {"code": code, "message": message}
    request_id = get_request_id()
    if request_id:
        body["request_id"] = request_id
    if details is not None:
        body["details"] = details
    return {"error": body}


def register_exception_handlers(app: FastAPI) -> None:
    """Attach handlers so every failure returns the same JSON shape."""

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        level = "warning" if exc.status_code < 500 else "error"
        logger.log(
            getattr(__import__("logging"), level.upper()),
            "application error",
            extra={"path": request.url.path, "code": exc.code, "status": exc.status_code},
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        source_markers = {"body", "query", "path", "header", "cookie"}
        details = [
            {
                "field": ".".join(
                    str(part)
                    for index, part in enumerate(error.get("loc", ()))
                    if not (index == 0 and part in source_markers)
                ),
                "message": error.get("msg", "invalid value"),
                "type": error.get("type", "value_error"),
            }
            for error in exc.errors()
        ]
        logger.warning("request validation failed", extra={"path": request.url.path, "errors": len(details)})
        return JSONResponse(
            status_code=HTTP_422,
            content=error_payload("validation_error", "One or more fields are invalid.", details),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled exception", extra={"path": request.url.path})
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_payload("internal_error", "An unexpected error occurred."),
        )
