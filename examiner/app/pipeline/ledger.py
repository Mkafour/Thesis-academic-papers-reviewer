"""
Stage 3: extract the "ledger" (objectives, questions, methods, findings, claims ...) from each chunk.

The model only returns sentence numbers and a kind from a fixed list. The app copies the exact
sentence itself and assigns the label, so nothing the model writes is ever stored.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
from typing import Dict, List, Literal, Optional, Tuple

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
STAGE_VERSION = "v1"
PROMPT_VERSION = "v1"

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


TASK = """You will read numbered sentences from one section of a dissertation. Pick the sentences that state any of these items:
- objective: a stated aim or objective of the study
- research_question: a research question
- hypothesis: a hypothesis
- design: the research design (for example survey, experiment, case study, mixed methods)
- sampling: how participants or data were selected
- sample_size: the number of participants or cases
- instrument: a questionnaire, test, interview guide or other tool used
- analysis_method: a statistical or analytical method
- finding: a result the study reports
- claim: a conclusion or claim the author makes
- recommendation: a recommendation
- theory: a theory or framework the study is built on
- limitation: a stated limitation
Reply with JSON like {"items": [{"kind": "objective", "sentence": 1}]}. Use the sentence numbers shown in square brackets. Pick only sentences that clearly state an item. A sentence may appear under more than one kind. If nothing fits, reply {"items": []}. Do not write any other text."""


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


def build_rows(chunk: Chunk, picks: List[Tuple[str, int]], counters: Dict[str, int]) -> List[dict]:
    """Turns the model's picks into ledger rows. Invalid kinds, bad numbers and duplicates are dropped."""
    rows: List[dict] = []
    seen = set()
    for kind, number in picks:
        if kind not in KIND_BY_VALUE or not (1 <= number <= len(chunk.sentences)) or (kind, number) in seen:
            continue
        seen.add((kind, number))
        text = chunk.sentences[number - 1]  # copied from the source, never from the model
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
        skipped = 0
        nonce = secrets.token_hex(8)  # one boundary marker per job, unknown to the document's author
        version = f"{PROMPT_VERSION}:{model}"[:20]
        for i, chunk in enumerate(chunks):
            picks = await self._picks(ctx, chunk, model, nonce)
            if picks is None:
                skipped += 1
            else:
                rows = build_rows(chunk, picks, counters)
                if rows:
                    await asyncio.to_thread(save_items, sf, ctx.document_id, chunk.section_id, version, rows)
            await ctx.set_progress(i + 1)
        if chunks and skipped * 2 > len(chunks):
            raise StageError("extraction_failed")

    async def _picks(self, ctx: StageContext, chunk: Chunk, model: str, nonce: str) -> Optional[List[Tuple[str, int]]]:
        sf = ctx.session_factory
        digest = _sha(chunk.numbered())
        key = f"{STAGE_NAME}:{STAGE_VERSION}:{digest}:{PROMPT_VERSION}:{model}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        if cached is not None:
            return [(str(p["kind"]), int(p["sentence"])) for p in cached.get("items", [])]

        system, user = build_prompt(TASK, f"Section title: {chunk.title}\n{chunk.numbered()}", nonce=nonce)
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
