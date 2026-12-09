from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Type

from pydantic import BaseModel

TIERS = ("small", "mid", "large")


class LLMError(Exception):
    code = "llm_error"


class LLMDisabled(LLMError):
    code = "llm_disabled"


class LLMUnavailable(LLMError):
    code = "llm_unavailable"


class LLMTimeout(LLMError):
    code = "llm_timeout"


class LLMBadOutput(LLMError):
    code = "llm_bad_output"


class InputTooLarge(LLMError):
    code = "llm_input_too_large"


class TokenBudgetExceeded(LLMError):
    code = "token_budget_exceeded"


def estimate_tokens(text: str) -> int:
    """Cheap upper-ish estimate (about 3.5 characters per token) used for pre-checks."""
    return max(1, math.ceil(len(text) / 3.5))


@dataclass(frozen=True)
class LLMRequest:
    purpose: str                                  # e.g. "extract_ledger": for logs, caches and mocks
    system: str
    user: str
    tier: str = "mid"
    output_model: Optional[Type[BaseModel]] = None  # if set, the reply must be JSON for this model
    max_output_tokens: Optional[int] = None
    temperature: float = 0.0


@dataclass
class ProviderResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int


@dataclass
class LLMResponse:
    text: str
    parsed: Optional[BaseModel]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class TokenBudget:
    """Tokens one audit job may spend across all its calls."""

    def __init__(self, limit: int):
        self.limit = limit
        self.used = 0

    @property
    def remaining(self) -> int:
        return self.limit - self.used

    def would_exceed(self, tokens: int) -> bool:
        return self.used + tokens > self.limit

    def charge(self, tokens: int) -> None:
        self.used += tokens
        if self.used > self.limit:
            raise TokenBudgetExceeded("The token budget for this audit is used up.")
