"""Structured logging configuration for the application."""

import json
import logging
import sys
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import Settings


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def __init__(self, timezone: str = "Asia/Kolkata") -> None:
        super().__init__()
        self._tz = ZoneInfo(timezone)

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=self._tz).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    """Human-readable structured log formatter with timezone-aware timestamps."""

    def __init__(self, timezone: str = "Asia/Kolkata") -> None:
        super().__init__()
        self._tz = ZoneInfo(timezone)

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=self._tz).strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        )
        req_part = f" [req={record.request_id}]" if hasattr(record, "request_id") else ""
        base = f"{timestamp} | {record.levelname:<8} | {record.name}{req_part} | {record.getMessage()}"
        if record.exc_info:
            return f"{base}\n{self.formatException(record.exc_info)}"
        return base


def configure_logging(settings: Settings) -> None:
    """Configure root and application logging handlers."""
    formatter: logging.Formatter = (
        JsonFormatter(settings.BUSINESS_TIMEZONE)
        if settings.LOG_FORMAT == "json"
        else TextFormatter(settings.BUSINESS_TIMEZONE)
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(settings.LOG_LEVEL)

    # Align uvicorn loggers with the application root handler
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    """Return a named logger instance."""
    return logging.getLogger(name)
