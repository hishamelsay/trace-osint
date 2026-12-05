"""Structured logging with request correlation and secret redaction.

Two output formats are supported. ``json`` is the default because it is what a
log collector expects; ``text`` is for a human reading a terminal. In both
formats every record carries the current request id, which is what lets one
HTTP request be followed across modules.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, MutableMapping

from app.core.config import LogFormat, LogLevel

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

#: Field names whose values are replaced before a record is written.
_SENSITIVE_MARKERS = ("password", "secret", "token", "api_key", "apikey", "authorization", "cookie")

_REDACTED = "[redacted]"


def set_request_id(value: str | None) -> None:
    """Bind the request id used by every log record until it is cleared."""
    _request_id.set(value)


def get_request_id() -> str | None:
    """Return the request id bound to the current context, if any."""
    return _request_id.get()


def _redact(payload: dict[str, Any]) -> dict[str, Any]:
    """Replace values of sensitive-looking keys anywhere in ``payload``."""
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        if any(marker in key.lower() for marker in _SENSITIVE_MARKERS):
            cleaned[key] = _REDACTED
        elif isinstance(value, dict):
            cleaned[key] = _redact(value)
        else:
            cleaned[key] = value
    return cleaned


class JsonFormatter(logging.Formatter):
    """Render each record as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id
        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_FIELDS and not key.startswith("_")
        }
        if extras:
            payload["context"] = _redact(extras)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    """Render a compact single-line record for terminal use."""

    def format(self, record: logging.LogRecord) -> str:
        request_id = getattr(record, "request_id", None) or get_request_id()
        stamp = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime("%H:%M:%S")
        prefix = f"{stamp} {record.levelname:<7} {record.name:<28}"
        if request_id:
            prefix += f" [{request_id[:8]}]"
        line = f"{prefix} {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


_STANDARD_RECORD_FIELDS = set(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__.keys()
) | {"message", "asctime", "request_id"}


def configure_logging(level: LogLevel = "INFO", fmt: LogFormat = "json") -> None:
    """Install a single stdout handler on the root logger.

    Uvicorn's own loggers are re-pointed at the root handler so that server
    messages and application messages share one format and one stream.
    """
    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False  # the application emits its own access records


def get_logger(name: str) -> logging.Logger:
    """Return a module logger; a thin wrapper so imports stay uniform."""
    return logging.getLogger(name)


def log_extra(**fields: Any) -> dict[str, MutableMapping[str, Any]]:
    """Build the ``extra=`` mapping for a structured log call."""
    return {"extra": _redact(fields)} if fields else {}
