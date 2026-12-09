# The gateway's guard rails, tested with the mock provider (no model needed).
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.llm.gateway import LLMGateway
from app.llm.providers import MockProvider
from app.llm.types import (
    InputTooLarge, LLMBadOutput, LLMDisabled, LLMRequest, TokenBudget, TokenBudgetExceeded,
)


class Out(BaseModel):
    title: str
    n: int


def cfg(**kw):
    base = dict(GLOBAL_LLM_KILL_SWITCH=False, MAX_LLM_INPUT_TOKENS=4000, MAX_LLM_OUTPUT_TOKENS=2000,
                LLM_TIMEOUT_SECONDS=30, LLM_SMALL_MODEL="s", LLM_MID_MODEL="m", LLM_LARGE_MODEL="l")
    base.update(kw)
    return SimpleNamespace(**base)


def req(**kw):
    base = dict(purpose="p", system="sys", user="usr", output_model=Out)
    base.update(kw)
    return LLMRequest(**base)


GOOD = {"title": "ok", "n": 1}


@pytest.mark.asyncio
async def test_valid_json_is_parsed_and_tier_picks_the_model():
    gateway = LLMGateway(MockProvider({"p": lambda s, u: GOOD}), cfg())
    for tier, model in (("small", "s"), ("mid", "m"), ("large", "l")):
        r = await gateway.complete(req(tier=tier))
        assert r.parsed == Out(**GOOD) and r.model == model


@pytest.mark.asyncio
async def test_unknown_tier_is_a_programming_error():
    gateway = LLMGateway(MockProvider({"p": lambda s, u: GOOD}), cfg())
    with pytest.raises(ValueError):
        await gateway.complete(req(tier="huge"))


@pytest.mark.asyncio
async def test_kill_switch_blocks_every_call():
    provider = MockProvider({"p": lambda s, u: GOOD})
    with pytest.raises(LLMDisabled):
        await LLMGateway(provider, cfg(GLOBAL_LLM_KILL_SWITCH=True)).complete(req())
    assert provider.calls == []


@pytest.mark.asyncio
async def test_oversize_input_is_refused_before_calling_the_model():
    provider = MockProvider({"p": lambda s, u: GOOD})
    with pytest.raises(InputTooLarge):
        await LLMGateway(provider, cfg(MAX_LLM_INPUT_TOKENS=100)).complete(req(user="x" * 20000))
    assert provider.calls == []


@pytest.mark.asyncio
async def test_output_cap_applies_even_when_the_caller_asks_for_more():
    provider = MockProvider({"p": lambda s, u: GOOD})
    gateway = LLMGateway(provider, cfg(MAX_LLM_OUTPUT_TOKENS=500))
    await gateway.complete(req(max_output_tokens=9999))
    await gateway.complete(req())
    assert [c["max_output_tokens"] for c in provider.calls] == [500, 500]


@pytest.mark.asyncio
async def test_job_budget_is_charged_and_enforced():
    gateway = LLMGateway(MockProvider({"p": lambda s, u: GOOD}), cfg())
    budget = TokenBudget(10)
    await gateway.complete(req(), budget)
    assert budget.used > 0
    with pytest.raises(TokenBudgetExceeded):
        await gateway.complete(req(), budget)


@pytest.mark.asyncio
async def test_budget_too_small_for_the_prompt_stops_before_calling():
    provider = MockProvider({"p": lambda s, u: GOOD})
    with pytest.raises(TokenBudgetExceeded):
        await LLMGateway(provider, cfg()).complete(req(), TokenBudget(1))
    assert provider.calls == []


@pytest.mark.asyncio
async def test_one_retry_on_invalid_json_then_success():
    replies = iter(["not json at all", GOOD])
    provider = MockProvider({"p": lambda s, u: next(replies)})
    r = await LLMGateway(provider, cfg()).complete(req())
    assert r.parsed == Out(**GOOD) and len(provider.calls) == 2
    assert "not valid JSON" in provider.calls[1]["user"]


@pytest.mark.asyncio
async def test_bad_output_twice_raises_without_leaking_the_reply():
    replies = iter(["nope SECRET-DOCUMENT-TEXT", "still nope"])
    provider = MockProvider({"p": lambda s, u: next(replies)})
    with pytest.raises(LLMBadOutput) as exc:
        await LLMGateway(provider, cfg()).complete(req())
    assert "SECRET-DOCUMENT-TEXT" not in str(exc.value)


@pytest.mark.asyncio
async def test_json_in_a_code_fence_is_accepted():
    provider = MockProvider({"p": lambda s, u: '```json\n{"title": "ok", "n": 3}\n```'})
    assert (await LLMGateway(provider, cfg()).complete(req())).parsed.n == 3


@pytest.mark.asyncio
async def test_plain_text_requests_are_not_validated():
    provider = MockProvider({"p": lambda s, u: "hello"})
    r = await LLMGateway(provider, cfg()).complete(req(output_model=None))
    assert r.text == "hello" and r.parsed is None and len(provider.calls) == 1


@pytest.mark.asyncio
async def test_think_blocks_are_ignored_even_if_they_contain_braces():
    reply = '<think>maybe {"title": "wrong", "n": 0} hmm</think>\n{"title": "right", "n": 2}'
    provider = MockProvider({"p": lambda s, u: reply})
    assert (await LLMGateway(provider, cfg()).complete(req())).parsed.title == "right"
