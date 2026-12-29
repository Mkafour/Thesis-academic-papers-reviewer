"""Viva Prep: grounded practice/defense questions, generated once per audit run (stage 'generate_viva').

Three sources, in order of how much new model work they need:
1. Every open finding's existing examiner_question - already grounded, already stored, read directly
   from Finding at render time (RealVivaService), not duplicated here.
2. Every objective the cross-check stage found "addressed" - the match is already cached by
   CrossCheckStage (see audit_checks.alignment_inputs / _check_alignment); this stage re-reads that
   cache and turns it into a templated question. No new LLM call.
3. Every other ledger item not covered by (1) or (2) - one new, narrowly-scoped LLM call per item,
   capped and phrased by the project's level. The model is only ever asked to turn one sentence into
   one question; it is never asked to judge, compare, or argue.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import List, Tuple

from pydantic import BaseModel
from sqlalchemy import delete

from app.llm.prompts import build_prompt
from app.llm.types import LLMBadOutput, LLMError, LLMRequest
from app.models import VivaQuestion
from app.pipeline.audit_checks import (
    ALIGNMENT_ASK_KINDS, ALIGNMENT_DELIVERY_KINDS, ALIGNMENT_PROMPT_VERSION, ALIGNMENT_STAGE_NAME,
    alignment_inputs, load_inputs,
)
from app.pipeline.ledger import cache_get, cache_put, record_call, _sha
from app.pipeline.rules import LedgerData, _usable, level_key
from app.pipeline.worker import Stage, StageContext

VIVA_STAGE_NAME = "generate_viva_question"
VIVA_PROMPT_VERSION = "viva-v1"
VIVA_MIN_WORDS = 8
VIVA_LEFTOVER_FLOOR = 8
VIVA_LEFTOVER_CEILING = 30
VIVA_LEFTOVER_FRACTION = 0.25

PRIORITY_OBJECTIVE = 0
PRIORITY_HYPOTHESIS = 5
PRIORITY_METHOD = 10
PRIORITY_OTHER = 20
VIVA_MAX_MATCHED_SHOWN = 3
_METHOD_KINDS = {"design", "sampling", "sample_size", "instrument", "analysis_method"}

DEPTH_INSTRUCTIONS = {
    "bsc": "This is an undergraduate dissertation. Ask the student, in plain and simple terms, to "
           "explain what this statement means and why they included it.",
    "diploma": "This is a diploma-level project. Ask the student, in plain and simple terms, to "
               "explain what this statement means and why they included it.",
    "msc": "This is a Master's dissertation. Ask the student to explain the reasoning or basis "
           "behind this specific statement.",
    "phd": "This is a doctoral thesis. Ask the student to explain, in depth, the theoretical or "
           "methodological basis and the implications of this specific statement.",
}

_BANNED_PHRASES = ("better than", "instead of", "compared to", "unlike", "rather than",
                   "as opposed to", "alternative", "should have", "would have been")


class VivaAnswer(BaseModel):
    """Structured-only output: one question, nothing else."""
    question: str


@dataclass
class VivaQuestionDraft:
    source_kind: str
    priority: int
    question: str
    evidence: List[dict]


def priority_for_kind(kind: str) -> int:
    if kind == "hypothesis":
        return PRIORITY_HYPOTHESIS
    if kind in _METHOD_KINDS:
        return PRIORITY_METHOD
    return PRIORITY_OTHER


def _has_substance(text: str) -> bool:
    return len(text.split()) >= VIVA_MIN_WORDS


def _leftover_cap(n: int) -> int:
    return max(VIVA_LEFTOVER_FLOOR, min(VIVA_LEFTOVER_CEILING, round(n * VIVA_LEFTOVER_FRACTION)))


def _valid_question(q: str) -> bool:
    q = (q or "").strip()
    if not (10 <= len(q) <= 300) or not q.endswith("?"):
        return False
    low = q.lower()
    return not any(p in low for p in _BANNED_PHRASES)


def _fallback_question(quote: str) -> str:
    return f'What is the basis for this statement: "{quote.strip()}"?'


async def _addressed_objective_questions(ctx: StageContext, ledger: List[LedgerData],
                                         tier: str) -> Tuple[List[VivaQuestionDraft], set]:
    """Re-reads the cache CrossCheckStage already wrote for every ask - no new LLM calls. One question
    per OBJECTIVE, not per matched result - a broad objective matching many findings/claims used to
    produce one near-duplicate question per match; now all its matches are combined into one."""
    asks, deliveries, numbered = alignment_inputs(ledger)
    drafts: List[VivaQuestionDraft] = []
    matched = set()
    sf = ctx.session_factory
    for ask in asks:
        digest = _sha(f"{ask.text}||{numbered}")
        key = f"{ALIGNMENT_STAGE_NAME}:{ALIGNMENT_PROMPT_VERSION}:{digest}:{tier}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        if not cached or cached.get("verdict") != "addressed":
            continue
        matched_deliveries = []
        for idx in cached.get("matched_items", []):
            if 1 <= idx <= len(deliveries):
                d = deliveries[idx - 1]
                matched.add(d)
                matched_deliveries.append(d)
        if not matched_deliveries:
            continue
        shown = matched_deliveries[:VIVA_MAX_MATCHED_SHOWN]
        quoted = " ".join(f'"{d.text}"' for d in shown)
        extra = len(matched_deliveries) - len(shown)
        more = f" (and {extra} more result{'s' if extra != 1 else ''})" if extra else ""
        drafts.append(VivaQuestionDraft(
            "objective_addressed", PRIORITY_OBJECTIVE,
            f'You stated the objective: "{ask.text}" Your results report: {quoted}{more}. Explain how '
            "these results answer your objective.",
            [{"section_id": ask.section_id, "quote": ask.text, "role": "objective"}] +
            [{"section_id": d.section_id, "quote": d.text, "role": "matched_finding"} for d in shown]))
    return drafts, matched


def _leftover_items(ledger: List[LedgerData], matched: set) -> List[LedgerData]:
    items = [i for i in ledger if i.kind not in ALIGNMENT_ASK_KINDS and _usable(i.text) and _has_substance(i.text)
             and not (i.kind in ALIGNMENT_DELIVERY_KINDS and i in matched)]
    items.sort(key=lambda i: priority_for_kind(i.kind))
    return items[:_leftover_cap(len(items))]


async def _generate_leftover_questions(ctx: StageContext, items: List[LedgerData], tier: str,
                                       tier_key: str) -> List[VivaQuestionDraft]:
    sf = ctx.session_factory
    model = (getattr(ctx.settings, f"LLM_{tier.upper()}_MODEL", None)
             or getattr(ctx.settings, "LLM_MODEL", None) or tier)
    depth = DEPTH_INSTRUCTIONS.get(tier_key, DEPTH_INSTRUCTIONS["msc"])
    out: List[VivaQuestionDraft] = []
    for item in items:
        digest = _sha(f"{item.text}||{tier_key}")
        key = f"{VIVA_STAGE_NAME}:{VIVA_PROMPT_VERSION}:{digest}:{tier}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        question = cached.get("question", "") if cached else ""
        if not cached:
            task = (
                "You will be shown one sentence written by a student in their own academic dissertation. "
                f"{depth} Write exactly ONE question, ending in a question mark, under 300 characters. "
                "Only ask them to explain, justify, or elaborate on what they themselves wrote. Do not "
                "evaluate whether it is good or bad. Do not suggest improvements. Do not compare it to "
                "any other approach, method, or alternative. Reply with JSON only, for example "
                '{"question": "What led you to choose this approach?"}.'
            )
            data = f"Student's statement: {item.text}"
            system, user = build_prompt(task, data, nonce=ctx.job_id)
            started = time.perf_counter()
            try:
                result = await ctx.gateway.complete(
                    LLMRequest(VIVA_STAGE_NAME, system, user, tier=tier, output_model=VivaAnswer,
                               max_output_tokens=120), ctx.budget)
            except LLMBadOutput:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code="llm_bad_output")
            except LLMError as exc:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code=exc.code)
            else:
                question = result.parsed.question
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=result.input_tokens,
                    tokens_out=result.output_tokens, duration_ms=result.latency_ms, success=True)
                await asyncio.to_thread(cache_put, sf, key, digest, model, {"question": question})
        if not _valid_question(question):
            question = _fallback_question(item.text)
        out.append(VivaQuestionDraft(
            "ledger_item", priority_for_kind(item.kind), question,
            [{"section_id": item.section_id, "quote": item.text, "role": "source_statement"}]))
    return out


def add_viva_questions(sf, document_id: str, owner_id: str, drafts: List[VivaQuestionDraft]) -> None:
    """A re-run never duplicates: the document's previous viva questions are replaced, not appended."""
    with sf() as db:
        db.execute(delete(VivaQuestion).where(VivaQuestion.document_id == document_id))
        for d in drafts:
            db.add(VivaQuestion(document_id=document_id, owner_id=owner_id, source_kind=d.source_kind,
                                priority=d.priority, question=d.question, evidence=d.evidence))
        db.commit()


class GenerateVivaQuestionsStage(Stage):
    name = "generate_viva"

    def __init__(self, tier: str = "mid") -> None:
        self._tier = tier

    async def run(self, ctx: StageContext) -> None:
        level, _sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)
        tier_key = level_key(level)
        drafts, matched = await _addressed_objective_questions(ctx, ledger, self._tier)
        leftover = _leftover_items(ledger, matched)
        drafts.extend(await _generate_leftover_questions(ctx, leftover, self._tier, tier_key))
        await asyncio.to_thread(add_viva_questions, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)
