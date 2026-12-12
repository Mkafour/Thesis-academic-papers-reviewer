"""Pipeline stages 4 to 7: rule_checks, cross_check, verify and assemble_report. None of them calls the model."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import List, Optional, Tuple
from uuid import uuid4

from sqlalchemy import delete, select

from app.llm.verify import quote_in_text
from app.models import (
    Citation, Document, Finding, FindingCategory, FindingSeverity, FindingStatus, LedgerItem, Project,
    ReferenceEntry, Section,
)
from app.pipeline.citations import analyse_citations, extract_in_text, parse_reference_list
from app.pipeline.rules import (
    ABSENCE_TYPES, NON_BODY, PROMPT_VERSION, FindingDraft, LedgerData, SectionData, certainty_rules,
    citation_rules, consistency_rules, fingerprint, ledger_rules, policy_for,
)
from app.pipeline.worker import Stage, StageContext

logger = logging.getLogger(__name__)


def load_inputs(sf, document_id: str):
    with sf() as db:
        doc = db.get(Document, document_id)
        project = db.get(Project, doc.project_id) if doc is not None else None
        level = project.level if project is not None else ""
        sections = [SectionData(s.id, s.kind, s.title, s.text) for s in db.scalars(
            select(Section).where(Section.document_id == document_id).order_by(Section.order))]
        ledger = [LedgerData(i.kind.value, i.label, i.text, i.section_id) for i in db.scalars(
            select(LedgerItem).where(LedgerItem.document_id == document_id)
            .order_by(LedgerItem.created_at, LedgerItem.id))]
    return level, sections, ledger


def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:
    for d in drafts:
        db.add(Finding(
            document_id=document_id, owner_id=owner_id, category=FindingCategory(d.category), type=d.type,
            severity=FindingSeverity(d.severity), confidence=d.confidence, status=FindingStatus.OPEN,
            explanation=d.explanation, evidence=d.evidence, examiner_question=d.examiner_question,
            prompt_version=PROMPT_VERSION, model="rules", fingerprint=fingerprint(d),
            first_seen_document_id=document_id))


def replace_rule_outputs(sf, document_id: str, owner_id: str, analysis, drafts: List[FindingDraft]) -> None:
    """Starts the audit's derived data from scratch (a re-run never duplicates anything)."""
    with sf() as db:
        db.execute(delete(Finding).where(Finding.document_id == document_id))
        db.execute(delete(Citation).where(Citation.document_id == document_id))
        db.execute(delete(ReferenceEntry).where(ReferenceEntry.document_id == document_id))
        if analysis is not None:
            ids: List[str] = []
            for r in analysis.references:
                entry = ReferenceEntry(
                    id=str(uuid4()), document_id=document_id, raw_text=r.raw,
                    parsed_authors=json.dumps([r.surname]) if r.surname else None,
                    parsed_year=int(r.year[:4]) if r.year else None, parsed_doi=r.doi[:100] if r.doi else None)
                db.add(entry)
                ids.append(entry.id)
            db.flush()
            for ci, (section_id, cite) in enumerate(analysis.in_text):
                ri: Optional[int] = analysis.link.get(ci)
                db.add(Citation(document_id=document_id, section_id=section_id,
                                reference_entry_id=ids[ri] if ri is not None else None,
                                raw_text=cite.raw[:2000], position=cite.position, matched=ri is not None))
        _add_findings(db, document_id, owner_id, drafts)
        db.commit()


def add_findings(sf, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:
    with sf() as db:
        _add_findings(db, document_id, owner_id, drafts)
        db.commit()


def verify_findings(sf, document_id: str) -> Tuple[int, int]:
    """Drops evidence that is not word for word in its section, and findings left with no evidence."""
    dropped_quotes = removed = 0
    with sf() as db:
        texts = {s.id: s.text for s in db.scalars(select(Section).where(Section.document_id == document_id))}
        for f in db.scalars(select(Finding).where(Finding.document_id == document_id)).all():
            kept = [e for e in f.evidence
                    if e.get("section_id") in texts and quote_in_text(e.get("quote", ""), texts[e["section_id"]], min_chars=8)]
            dropped_quotes += len(f.evidence) - len(kept)
            if f.type not in ABSENCE_TYPES and not kept:
                db.delete(f)
                removed += 1
            elif len(kept) != len(f.evidence):
                f.evidence = kept
        db.commit()
    return dropped_quotes, removed


def dedupe_findings(sf, document_id: str) -> int:
    removed = 0
    seen = set()
    with sf() as db:
        for f in db.scalars(select(Finding).where(Finding.document_id == document_id)
                            .order_by(Finding.created_at, Finding.id)).all():
            if f.fingerprint in seen:
                db.delete(f)
                removed += 1
            else:
                seen.add(f.fingerprint)
        db.commit()
    return removed


class RuleChecksStage(Stage):
    name = "rule_checks"

    async def run(self, ctx: StageContext) -> None:
        level, sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)
        policy = policy_for(level)
        body = [(s.id, s.text) for s in sections if s.kind not in NON_BODY]
        ref_text = "\n".join(s.text for s in sections if s.kind == "references")
        in_text, numeric = extract_in_text(body)
        analysis = analyse_citations(in_text, parse_reference_list(ref_text), numeric)
        drafts = (ledger_rules(policy, ledger, sections) + citation_rules(sections, in_text, analysis)
                  + certainty_rules(policy, sections))
        await asyncio.to_thread(replace_rule_outputs, ctx.session_factory, ctx.document_id, ctx.owner_id,
                                analysis, drafts)


class CrossCheckStage(Stage):
    name = "cross_check"

    async def run(self, ctx: StageContext) -> None:
        _, sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)
        drafts = consistency_rules(ledger, sections)
        if drafts:
            await asyncio.to_thread(add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)


class VerifyStage(Stage):
    name = "verify"

    async def run(self, ctx: StageContext) -> None:
        dropped, removed = await asyncio.to_thread(verify_findings, ctx.session_factory, ctx.document_id)
        if dropped or removed:
            logger.info("Findings verified", extra={"job_id": ctx.job_id, "dropped_quotes": dropped, "removed": removed})


class AssembleReportStage(Stage):
    name = "assemble_report"

    async def run(self, ctx: StageContext) -> None:
        await asyncio.to_thread(dedupe_findings, ctx.session_factory, ctx.document_id)
