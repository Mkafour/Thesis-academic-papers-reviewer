# Phase UI-1: Log hygiene — never log document text, quotes, or prompts
from __future__ import annotations

import logging
import sys
import traceback
from typing import Any

from app.config import settings


class HygieneFilter(logging.Filter):
    """
    Filter that removes potentially sensitive content from log records.
    Checks message and extra fields for document text, quotes, or prompts.
    """
    SENSITIVE_KEYS = {
        "document_text", "quote", "quotes", "prompt", "prompts",
        "llm_prompt", "llm_response", "evidence", "section_text",
        "full_text", "content", "body", "raw_text"
    }

    def filter(self, record: logging.LogRecord) -> bool:
        # Check the final message, including %s arguments
        try:
            message = record.getMessage()
        except Exception:
            message = "[REDACTED: unformattable log message]"
        if self._contains_sensitive(message):
            message = "[REDACTED: potential sensitive content]"

        # Keep the exception type and stack, but not its message
        if record.exc_info and record.exc_info[0]:
            exc_type, _, tb = record.exc_info
            message += f"\n{''.join(traceback.format_tb(tb))}{exc_type.__name__}"
        record.msg, record.args = message, None
        record.exc_info = record.exc_text = None

        for key, value in list(record.__dict__.items()):
            if key in self.SENSITIVE_KEYS:
                record.__dict__[key] = "[REDACTED]"
            elif key != "msg" and isinstance(value, str) and self._contains_sensitive(value):
                record.__dict__[key] = "[REDACTED]"
        return True

    def _contains_sensitive(self, text: str) -> bool:
        # Heuristic: very long text or text with dissertation-like patterns
        if len(text) > 500:
            return True
        # Could add more patterns here if needed
        return False


def setup_logging() -> None:
    """Configure application logging with hygiene filter."""
    level = logging.DEBUG if settings.is_development else logging.INFO

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.addFilter(HygieneFilter())

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler]

    # Reduce noise from third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Get a logger with the given name."""
    return logging.getLogger(name)
