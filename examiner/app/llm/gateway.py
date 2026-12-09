"""
Every model call goes through here. The gateway enforces, in order: the global kill switch,
the input size cap, the per-job token budget and the output cap. It validates JSON replies
against the requested model, retries once, and logs counts and timings, never prompt or reply text.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

from pydantic import ValidationError

from app.llm.providers import LLMProvider
from app.llm.types import (
    TIERS, InputTooLarge, LLMBadOutput, LLMDisabled, LLMRequest, LLMResponse, TokenBudget,
    TokenBudgetExceeded, estimate_tokens,
)

logger = logging.getLogger(__name__)
_RETRY_NOTE = "\n\nYour previous reply was not valid JSON for the requested schema. Reply again with only the JSON object."


def _extract_json(text: str) -> str:
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object")
    return t[start:end + 1]


class LLMGateway:
    def __init__(self, provider: LLMProvider, settings=None):
        if settings is None:
            from app.config import settings as default_settings
            settings = default_settings
        self._provider = provider
        self._s = settings

    def _model_for(self, tier: str) -> str:
        if tier not in TIERS:
            raise ValueError(f"Unknown tier '{tier}'")
        return {"small": self._s.LLM_SMALL_MODEL, "mid": self._s.LLM_MID_MODEL, "large": self._s.LLM_LARGE_MODEL}[tier]

    async def complete(self, request: LLMRequest, budget: Optional[TokenBudget] = None) -> LLMResponse:
        s = self._s
        if s.GLOBAL_LLM_KILL_SWITCH:
            raise LLMDisabled("Model calls are switched off.")
        model = self._model_for(request.tier)
        estimated_in = estimate_tokens(request.system) + estimate_tokens(request.user)
        if estimated_in > s.MAX_LLM_INPUT_TOKENS:
            raise InputTooLarge("The text is too long for one model call. Split it into smaller pieces.")
        if budget is not None and budget.would_exceed(estimated_in):
            raise TokenBudgetExceeded("The token budget for this audit is used up.")
        max_out = min(request.max_output_tokens or s.MAX_LLM_OUTPUT_TOKENS, s.MAX_LLM_OUTPUT_TOKENS)
        schema = request.output_model.model_json_schema() if request.output_model else None

        user = request.user
        for attempt in range(2 if schema else 1):
            started = time.perf_counter()
            result = await self._provider.complete(
                purpose=request.purpose, model=model, system=request.system, user=user, schema=schema,
                max_output_tokens=max_out, temperature=request.temperature, timeout=s.LLM_TIMEOUT_SECONDS)
            latency_ms = int((time.perf_counter() - started) * 1000)
            if budget is not None:
                budget.charge(result.input_tokens + result.output_tokens)
            parsed = None
            if request.output_model is not None:
                try:
                    parsed = request.output_model.model_validate_json(_extract_json(result.text))
                except (ValidationError, ValueError):
                    logger.warning("LLM reply invalid", extra={"purpose": request.purpose, "attempt": attempt + 1})
                    user = request.user + _RETRY_NOTE
                    continue
            logger.info("LLM call", extra={"purpose": request.purpose, "model": result.model,
                                           "tokens_in": result.input_tokens, "tokens_out": result.output_tokens,
                                           "latency_ms": latency_ms})
            return LLMResponse(result.text, parsed, result.model, result.input_tokens, result.output_tokens, latency_ms)
        raise LLMBadOutput("The model's reply did not match the expected format.")  # never includes reply text


_gateway: Optional[LLMGateway] = None


def get_gateway() -> LLMGateway:
    global _gateway
    if _gateway is None:
        from app.llm.providers import build_provider
        _gateway = LLMGateway(build_provider())
    return _gateway
