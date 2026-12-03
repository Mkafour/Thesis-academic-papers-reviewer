# Phase UI-1: Log hygiene — never log document text, quotes, or prompts
from __future__ import annotations

import logging
import sys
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

    def filter(self, record: logging.Record) -> bool:
        # Check the main message
        if hasattr(record, "msg") and isinstance(record.msg, str):
            if self._contains_sensitive(record.msg):
                record.msg = "[REDACTED: potential sensitive content]"

        # Check extra fields
        for key in list(record.__dict__.keys()):
            if key in self.SENSITIVE_KEYS:
                record.__dict__[key] = "[REDACTED]"
            elif isinstance(record.__dict__.get(key), str):
                if self._contains_sensitive(record.__dict__[key]):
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
