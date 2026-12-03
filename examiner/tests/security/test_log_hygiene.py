# Phase UI-5: Log hygiene — logs never contain document text, quotes, prompts, or model output
from __future__ import annotations

import logging
import io
import pytest
from app.logging_setup import setup_logging, get_logger, HygieneFilter


@pytest.fixture(autouse=True)
def capture_logs():
    """Capture log output for inspection."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setLevel(logging.DEBUG)
    handler.addFilter(HygieneFilter())
    formatter = logging.Formatter("%(message)s")
    handler.setFormatter(formatter)
    
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG)
    
    yield stream
    
    root.handlers = []


def test_log_hygiene_redacts_long_text(capture_logs):
    """Log messages longer than 500 chars are redacted."""
    logger = get_logger("test")
    long_text = "x" * 600
    logger.info(long_text)
    
    output = capture_logs.getvalue()
    assert "[REDACTED: potential sensitive content]" in output
    assert "x" * 600 not in output


def test_log_hygiene_redacts_sensitive_keys_in_extra(capture_logs):
    """Extra fields with sensitive keys are redacted."""
    logger = get_logger("test")
    logger.info("Processing document", extra={"document_text": "This is the full dissertation text that should not appear in logs"})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "This is the full dissertation text" not in output


def test_log_hygiene_redacts_quote_field(capture_logs):
    """Extra field 'quote' is redacted."""
    logger = get_logger("test")
    logger.info("Found quote", extra={"quote": "This is a verbatim quote from the dissertation"})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "verbatim quote from the dissertation" not in output


def test_log_hygiene_redacts_prompt_field(capture_logs):
    """Extra field 'prompt' is redacted."""
    logger = get_logger("test")
    logger.info("Sending to LLM", extra={"prompt": "Analyze this dissertation: ..."})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "Analyze this dissertation" not in output


def test_log_hygiene_redacts_llm_response(capture_logs):
    """Extra field 'llm_response' is redacted."""
    logger = get_logger("test")
    logger.info("LLM responded", extra={"llm_response": '{"finding": "objective_not_analysed", "explanation": "..."}'})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "objective_not_analysed" not in output


def test_log_hygiene_redacts_evidence_field(capture_logs):
    """Extra field 'evidence' is redacted."""
    logger = get_logger("test")
    logger.info("Evidence collected", extra={"evidence": [{"section_id": 1, "quote": "verbatim text"}]})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output


def test_log_hygiene_allows_normal_messages(capture_logs):
    """Normal log messages without sensitive content pass through."""
    logger = get_logger("test")
    logger.info("User logged in", extra={"user_id": 1, "action": "login"})
    
    output = capture_logs.getvalue()
    assert "User logged in" in output
    assert "user_id" not in output  # Not a sensitive key
    assert "[REDACTED]" not in output


def test_log_hygiene_redacts_section_text(capture_logs):
    """Extra field 'section_text' is redacted."""
    logger = get_logger("test")
    logger.info("Processing section", extra={"section_text": "This is the full text of a dissertation section"})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "full text of a dissertation section" not in output


def test_log_hygiene_redacts_full_text(capture_logs):
    """Extra field 'full_text' is redacted."""
    logger = get_logger("test")
    logger.info("Document loaded", extra={"full_text": "Entire dissertation content here"})
    
    output = capture_logs.getvalue()
    assert "[REDACTED]" in output
    assert "Entire dissertation content" not in output


def test_log_hygiene_redacts_content_body_raw_text(capture_logs):
    """Extra fields 'content', 'body', 'raw_text' are redacted."""
    logger = get_logger("test")
    logger.info("Test", extra={"content": "sensitive", "body": "also sensitive", "raw_text": "very sensitive"})
    
    output = capture_logs.getvalue()
    assert output.count("[REDACTED]") >= 3
