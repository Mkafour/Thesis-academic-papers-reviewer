import logging
import sys

import pytest

from app.logging_setup import HygieneFilter


def run(msg, *args, exc_info=None, **extra):
    record = logging.LogRecord("test", logging.INFO, __file__, 1, msg, args, exc_info)
    record.__dict__.update(extra)
    HygieneFilter().filter(record)
    return record


@pytest.mark.parametrize("key", sorted(HygieneFilter.SENSITIVE_KEYS))
def test_sensitive_extra_is_redacted(key):
    assert getattr(run("event", **{key: "secret"}), key) == "[REDACTED]"


@pytest.mark.parametrize("args", [("x" * 600,), ()])
def test_long_text_is_redacted(args):
    record = run("Text: %s", *args) if args else run("x" * 600)
    assert "x" * 600 not in record.getMessage()


def test_exception_message_is_dropped():
    try:
        raise ValueError("secret quote")
    except ValueError:
        record = run("failed", exc_info=sys.exc_info())
    output = logging.Formatter().format(record)
    assert "ValueError" in output
    assert "secret quote\n" not in output and not output.endswith("secret quote")


def test_normal_message_passes():
    assert run("User %s logged in", 1).getMessage() == "User 1 logged in"
