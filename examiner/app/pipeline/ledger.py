"""
Stage 3: extract the "ledger" (objectives, questions, methods, findings, claims ...) from each chunk.

The model only returns sentence numbers and a kind from a fixed list. The app copies the exact
sentence itself and assigns the label, so nothing the model writes is ever stored.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
import time
from typing import Dict, List, Literal, Optional, Set, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.llm.prompts import build_prompt
from app.llm.types import LLMBadOutput, LLMError, LLMRequest
from app.llm.verify import normalise
from app.models import Job, LedgerItem, LedgerKind, LLMCall, StageCache
from app.pipeline.chunking import Chunk
from app.pipeline.stages import CHUNK_TOKENS, load_chunks
from app.pipeline.worker import Stage, StageContext, StageError

logger = logging.getLogger(__name__)

STAGE_NAME = "extract_ledger"
STAGE_VERSION = "v2"
PROMPT_VERSION = "v2"

KindName = Literal["objective", "research_question", "hypothesis", "design", "sampling", "sample_size",
                   "instrument", "analysis_method", "finding", "claim", "recommendation", "theory", "limitation"]
KIND_VALUES = list(KindName.__args__)
KIND_BY_VALUE = {k.value: k for k in LedgerKind}
LABELS = {"objective": "Objective", "research_question": "RQ", "hypothesis": "Hypothesis", "design": "Design",
          "sampling": "Sampling", "sample_size": "Sample size", "instrument": "Instrument",
          "analysis_method": "Method", "finding": "Finding", "claim": "Claim",
          "recommendation": "Recommendation", "theory": "Theory", "limitation": "Limitation"}


class Pick(BaseModel):
    kind: KindName
    sentence: int = Field(ge=1)


class ChunkExtraction(BaseModel):
    items: List[Pick] = Field(default_factory=list)


_KIND_DESCRIPTIONS = {
    "objective": "- objective: an explicit stated aim or goal of this study (not general background context)",
    "research_question": "- research_question: an explicit research question this study seeks to answer",
    "hypothesis": "- hypothesis: a hypothesis",
    "design": "- design: the research design (for example survey, experiment, case study, mixed methods)",
    "sampling": "- sampling: how participants or data were selected",
    "sample_size": "- sample_size: the number of participants or cases",
    "instrument": "- instrument: a questionnaire, test, interview guide or other tool used",
    "analysis_method": "- analysis_method: a statistical or analytical method",
    "finding": "- finding: a result the study reports",
    "claim": "- claim: a conclusion or claim the author makes",
    "recommendation": "- recommendation: a recommendation",
    "theory": "- theory: a theory or framework the study is built on",
    "limitation": "- limitation: a stated limitation",
}


def build_task(allowed: Optional[Set[str]]) -> str:
    """The extraction task, narrowed to only the kinds this section's role calls for (or all of them if unsure)."""
    kinds = allowed if allowed else set(KIND_VALUES)
    lines = "\n".join(_KIND_DESCRIPTIONS[k] for k in KIND_VALUES if k in kinds)
    return (f"You will read numbered sentences from one section of a dissertation. Pick the sentences that state "
           f"any of these items:\n{lines}\nReply with JSON like {{\"items\": [{{\"kind\": \"objective\", "
           f"\"sentence\": 1}}]}}. Use the sentence numbers shown in square brackets. Pick only sentences that "
           f"clearly state an item. A sentence may appear under more than one kind. If nothing fits, reply "
           f"{{\"items\": []}}. Do not write any other text.")


TASK = build_task(None)  # kept for the dev smoke script, which asks about everything


# ---------------------------------------------------------------- section role: which kinds a section calls for

_ROLE_KEYWORDS = {
    "intro": re.compile(r"\b(abstract|introduction|background|problem statement|statement of the problem)\b", re.I),
    "methodology": re.compile(r"\b(method|methodology|research design)\b", re.I),
    "results": re.compile(r"\b(result|finding)s?\b", re.I),
    "discussion": re.compile(r"\b(discussion|conclusion|recommendation)s?\b", re.I),
}
_ROLE_ALLOWED_KINDS = {
    "intro": {"objective", "research_question", "hypothesis", "theory"},
    "methodology": {"design", "sampling", "sample_size", "instrument", "analysis_method"},
    "results": {"finding", "claim"},
    "discussion": {"claim", "recommendation", "limitation", "theory"},
}


def allowed_kinds_for(title: str) -> Optional[Set[str]]:
    """The kinds worth asking about for a section with this title, or None if its role is not recognisable
    (in which case nothing is narrowed, so an unusually-titled chapter is never silently skipped)."""
    for role, pattern in _ROLE_KEYWORDS.items():
        if pattern.search(title or ""):
            return _ROLE_ALLOWED_KINDS[role]
    return None


# ---------------------------------------------------------------- near-duplicate detection

_STOPWORDS = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "was", "were", "this",
             "that", "these", "those", "study", "research", "with", "by", "as", "at", "from", "be", "will", "it",
             "its", "which", "using", "about"}
_PUNCT = ".,;:!?\"'()[]{}-–—"
MAX_ITEMS_PER_KIND = 15


def _significant_words(normalised_text: str) -> Set[str]:
    words: Set[str] = set()
    for raw in normalised_text.split():
        w = raw.strip(_PUNCT)
        if len(w) > 2 and w not in _STOPWORDS:
            words.add(w)
    return words


def _numbers(words: Set[str]) -> Set[str]:
    return {w for w in words if w.isdigit()}


def _is_duplicate(words: Set[str], seen: List[Set[str]], threshold: float = 0.6, min_shared: int = 5) -> bool:
    """True if this looks like a restatement of something already recorded (same idea, different wording),
    not just two short sentences or items with different numbers."""
    if len(words) < min_shared:
        return False
    nums = _numbers(words)
    for other in seen:
        if len(other) < min_shared:
            continue
        other_nums = _numbers(other)
        if nums != other_nums and (nums or other_nums):
            continue
        shared = words & other
        if len(shared) >= min_shared and len(shared) / min(len(words), len(other)) >= threshold:
            return True
    return False


# ---------------------------------------------------------------- database helpers (synchronous)

def clear_ledger(sf, document_id: str) -> None:
    with sf() as db:
        db.execute(delete(LedgerItem).where(LedgerItem.document_id == document_id))
        db.commit()


def cache_get(sf, key: str) -> Optional[dict]:
    with sf() as db:
        row = db.scalar(select(StageCache).where(StageCache.cache_key == key))
        return dict(row.output) if row is not None else None


def cache_put(sf, key: str, input_hash: str, model: str, output: dict) -> None:
    with sf() as db:
        db.add(StageCache(cache_key=key, stage_name=STAGE_NAME, stage_version=STAGE_VERSION, input_hash=input_hash,
                          prompt_version=PROMPT_VERSION, model=model[:50], output=output))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another run cached the same chunk first


def record_call(sf, job_id: str, *, tier: str, model: str, tokens_in: int, tokens_out: int, duration_ms: int,
                success: bool, error_code: Optional[str] = None) -> None:
    with sf() as db:
        db.add(LLMCall(job_id=job_id, stage=STAGE_NAME, tier=tier, model=model[:50], prompt_version=PROMPT_VERSION,
                       tokens_in=tokens_in, tokens_out=tokens_out, duration_ms=duration_ms, cost_usd=0.0,
                       success=success, error_code=error_code))
        db.execute(update(Job).where(Job.id == job_id).values(llm_call_count=Job.llm_call_count + 1))
        db.commit()


def save_items(sf, document_id: str, section_id: str, version: str, rows: List[dict]) -> None:
    with sf() as db:
        db.add_all([LedgerItem(document_id=document_id, section_id=section_id, extractor_version=version, **row)
                    for row in rows])
        db.commit()


# ---------------------------------------------------------------- the stage

def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_rows(chunk: Chunk, picks: List[Tuple[str, int]], counters: Dict[str, int],
              seen: Dict[str, List[Set[str]]], allowed: Optional[Set[str]]) -> List[dict]:
    """Turns the model's picks into ledger rows: drops invalid kinds/numbers, picks this section's role doesn't
    call for, implausible spikes, and restatements of something already recorded elsewhere in the document."""
    rows: List[dict] = []
    seen_in_chunk = set()
    for kind, number in picks:
        if kind not in KIND_BY_VALUE or not (1 <= number <= len(chunk.sentences)) or (kind, number) in seen_in_chunk:
            continue
        if allowed is not None and kind not in allowed:
            continue  # this section's role doesn't call for this kind
        if counters.get(kind, 0) >= MAX_ITEMS_PER_KIND:
            continue  # implausible spike guard
        seen_in_chunk.add((kind, number))
        text = chunk.sentences[number - 1]  # copied from the source, never from the model
        words = _significant_words(normalise(text))
        if _is_duplicate(words, seen.setdefault(kind, [])):
            continue
        seen[kind].append(words)
        counters[kind] = counters.get(kind, 0) + 1
        rows.append({"kind": KIND_BY_VALUE[kind], "label": f"{LABELS[kind]} {counters[kind]}"[:100], "text": text,
                     "normalised_value": normalise(text), "source_hash": _sha(text)})
    return rows


class ExtractLedgerStage(Stage):
    name = STAGE_NAME

    def __init__(self, max_chunk_tokens: int = CHUNK_TOKENS, tier: str = "mid"):
        self._max_tokens = max_chunk_tokens
        self._tier = tier

    async def run(self, ctx: StageContext) -> None:
        sf = ctx.session_factory
        model = {"small": ctx.settings.LLM_SMALL_MODEL, "mid": ctx.settings.LLM_MID_MODEL,
                 "large": ctx.settings.LLM_LARGE_MODEL}[self._tier]
        chunks = await asyncio.to_thread(load_chunks, sf, ctx.document_id, self._max_tokens)
        await asyncio.to_thread(clear_ledger, sf, ctx.document_id)  # a re-run starts clean
        await ctx.set_progress(0, len(chunks))
        counters: Dict[str, int] = {}
        seen: Dict[str, List[Set[str]]] = {}
        skipped = 0
        nonce = secrets.token_hex(8)  # one boundary marker per job, unknown to the document's author
        version = f"{PROMPT_VERSION}:{model}"[:20]
        for i, chunk in enumerate(chunks):
            allowed = allowed_kinds_for(chunk.title)
            picks = await self._picks(ctx, chunk, model, nonce, allowed)
            if picks is None:
                skipped += 1
            else:
                rows = build_rows(chunk, picks, counters, seen, allowed)
                if rows:
                    await asyncio.to_thread(save_items, sf, ctx.document_id, chunk.section_id, version, rows)
            await ctx.set_progress(i + 1)
        if chunks and skipped * 2 > len(chunks):
            raise StageError("extraction_failed")

    async def _picks(self, ctx: StageContext, chunk: Chunk, model: str, nonce: str,
                     allowed: Optional[Set[str]]) -> Optional[List[Tuple[str, int]]]:
        sf = ctx.session_factory
        digest = _sha(chunk.numbered())
        key = f"{STAGE_NAME}:{STAGE_VERSION}:{digest}:{PROMPT_VERSION}:{model}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        if cached is not None:
            return [(str(p["kind"]), int(p["sentence"])) for p in cached.get("items", [])]

        task = build_task(allowed)
        system, user = build_prompt(task, f"Section title: {chunk.title}\n{chunk.numbered()}", nonce=nonce)
        started = time.perf_counter()
        try:
            result = await ctx.gateway.complete(
                LLMRequest(STAGE_NAME, system, user, tier=self._tier, output_model=ChunkExtraction,
                           max_output_tokens=400), ctx.budget)
        except LLMBadOutput:
            await asyncio.to_thread(record_call, sf, ctx.job_id, tier=self._tier, model=model, tokens_in=0,
                                    tokens_out=0, duration_ms=int((time.perf_counter() - started) * 1000),
                                    success=False, error_code="llm_bad_output")
            return None  # skip this chunk; the stage only fails if most chunks fail
        except LLMError as exc:
            await asyncio.to_thread(record_call, sf, ctx.job_id, tier=self._tier, model=model, tokens_in=0,
                                    tokens_out=0, duration_ms=int((time.perf_counter() - started) * 1000),
                                    success=False, error_code=exc.code)
            raise  # unavailable, timeout, budget or kill switch: the worker decides what to do
        items = [{"kind": p.kind, "sentence": p.sentence} for p in result.parsed.items]
        await asyncio.to_thread(record_call, sf, ctx.job_id, tier=self._tier, model=model,
                                tokens_in=result.input_tokens, tokens_out=result.output_tokens,
                                duration_ms=result.latency_ms, success=True)
        await asyncio.to_thread(cache_put, sf, key, digest, model, {"items": items})
        return [(i["kind"], i["sentence"]) for i in items]