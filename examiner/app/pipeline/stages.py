"""Pipeline stages. Stage names match the progress page: ingest, segment, extract_ledger, rule_checks, ..."""
from __future__ import annotations

import asyncio
from typing import List

from sqlalchemy import func, select

from app.models import Section
from app.pipeline.chunking import Chunk, chunk_section
from app.pipeline.worker import Stage, StageContext, StageError

STAGE_ORDER = ["ingest", "segment", "extract_ledger", "rule_checks", "cross_check", "generate_viva", "verify", "assemble_report"]
SKIP_KINDS = {"references", "front_matter", "acknowledgements", "appendix"}
MIN_SECTION_WORDS = 40
CHUNK_TOKENS = 1800


def count_sections(sf, document_id: str) -> int:
    with sf() as db:
        return db.scalar(select(func.count()).select_from(Section).where(Section.document_id == document_id)) or 0


def load_chunks(sf, document_id: str, max_tokens: int = CHUNK_TOKENS) -> List[Chunk]:
    """The chunks the model will see: analysable sections only, in document order."""
    with sf() as db:
        rows = db.scalars(select(Section).where(Section.document_id == document_id).order_by(Section.order)).all()
        chunks: List[Chunk] = []
        for s in rows:
            if s.kind in SKIP_KINDS or len(s.text.split()) < MIN_SECTION_WORDS:
                continue
            chunks.extend(chunk_section(s.id, s.stable_key, s.title, s.text, max_tokens))
        return chunks


class IngestStage(Stage):
    name = "ingest"

    async def run(self, ctx: StageContext) -> None:
        if await asyncio.to_thread(count_sections, ctx.session_factory, ctx.document_id) == 0:
            raise StageError("no_sections")


class SegmentStage(Stage):
    name = "segment"

    async def run(self, ctx: StageContext) -> None:
        chunks = await asyncio.to_thread(load_chunks, ctx.session_factory, ctx.document_id)
        if not chunks:
            raise StageError("nothing_to_analyse")
        await ctx.set_progress(0, len(chunks))


def default_stages() -> List[Stage]:
    from app.pipeline.ledger import ExtractLedgerStage
    from app.pipeline.audit_checks import AssembleReportStage, CrossCheckStage, RuleChecksStage, VerifyStage
    from app.pipeline.viva import GenerateVivaQuestionsStage
    return [IngestStage(), SegmentStage(), ExtractLedgerStage(), RuleChecksStage(), CrossCheckStage(),
            GenerateVivaQuestionsStage(), VerifyStage(), AssembleReportStage()]
