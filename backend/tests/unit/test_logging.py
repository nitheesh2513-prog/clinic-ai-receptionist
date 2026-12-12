"""Unit tests for structured logging formatters."""

import json
import logging

from app.core.logging import JsonFormatter, TextFormatter


def test_json_formatter_outputs_valid_json() -> None:
    """Verify JsonFormatter produces valid JSON with request_id."""
    formatter = JsonFormatter(timezone="Asia/Kolkata")
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Health check requested",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-123"

    output = formatter.format(record)
    parsed = json.loads(output)

    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "app.test"
    assert parsed["message"] == "Health check requested"
    assert parsed["request_id"] == "req-123"
    assert "+05:30" in parsed["timestamp"]


def test_text_formatter_includes_level_and_message() -> None:
    """Verify TextFormatter formats readable log lines."""
    formatter = TextFormatter(timezone="Asia/Kolkata")
    record = logging.LogRecord(
        name="app.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=20,
        msg="Sample warning",
        args=(),
        exc_info=None,
    )

    output = formatter.format(record)
    assert "WARNING" in output
    assert "app.test" in output
    assert "Sample warning" in output
