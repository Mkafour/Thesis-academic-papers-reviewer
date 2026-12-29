"""Pipeline stages 4 to 7: rule_checks, cross_check, verify and assemble_report.

cross_check also makes one narrow, cached LLM call per stated objective/research question, comparing it
against the document's own reported findings/claims. The model only returns a categorical verdict - it
never writes the explanation shown to the student. The other stages never call the model.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import List, Literal, Optional, Tuple
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import delete, select

from app.llm.prompts import build_prompt
from app.llm.types import LLMBadOutput, LLMError, LLMRequest
from app.llm.verify import quote_in_text
from app.models import (
    Citation, Document, Finding, FindingCategory, FindingSeverity, FindingStatus, LedgerItem, Project,
    ReferenceEntry, Section,
)
from app.pipeline.citations import analyse_citations, extract_in_text, parse_reference_list
from app.pipeline.rules import (
    ABSENCE_TYPES, NON_BODY, PROMPT_VERSION, FindingDraft, LedgerData, SectionData, _usable,
    certainty_rules, citation_rules, consistency_rules, fingerprint, ledger_rules, policy_for,
)
from app.pipeline.ledger import cache_get, cache_put, record_call, _sha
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


class AlignmentVerdict(BaseModel):
    """Structured-only output: the model classifies, the app writes the explanation from real quotes."""
    verdict: Literal["addressed", "not_addressed", "cannot_tell"]
    matched_items: List[int] = []


ALIGNMENT_STAGE_NAME = "cross_check_alignment"
ALIGNMENT_PROMPT_VERSION = "argument-v1"
ALIGNMENT_ASK_KINDS = {"objective", "research_question"}
ALIGNMENT_DELIVERY_KINDS = {"finding", "claim"}
ALIGNMENT_MAX_DELIVERY_SHOWN = 3
ALIGNMENT_MAX_ROLLUP_EVIDENCE = 5


def alignment_inputs(ledger: List[LedgerData]) -> Tuple[List[LedgerData], List[LedgerData], str]:
    """Which ledger items are asks/deliveries for the alignment check, and the numbered delivery text
    sent to the model. Shared with GenerateVivaQuestionsStage (app.pipeline.viva) so it re-reads the
    exact same cache keys _check_alignment already wrote, instead of re-asking the model."""
    asks = [item for item in ledger if item.kind in ALIGNMENT_ASK_KINDS and _usable(item.text)]
    deliveries = [item for item in ledger if item.kind in ALIGNMENT_DELIVERY_KINDS and _usable(item.text)]
    numbered = "\n".join(f"[{i + 1}] {d.text}" for i, d in enumerate(deliveries))
    return asks, deliveries, numbered


async def _check_alignment(ctx: StageContext, sections: List[SectionData], ledger: List[LedgerData],
                            tier: str) -> List[FindingDraft]:
    """One narrow, cached LLM call per stated objective/research question: does any reported finding/claim
    address it? The model only returns a verdict and which items matched - never prose. Only mismatches
    become findings; ambiguous ("cannot_tell") verdicts roll up into one meta-finding when common."""
    asks, deliveries, numbered = alignment_inputs(ledger)
    if not asks or not deliveries:
        return []
    sf = ctx.session_factory
    model = (getattr(ctx.settings, f"LLM_{tier.upper()}_MODEL", None)
             or getattr(ctx.settings, "LLM_MODEL", None) or tier)
    drafts: List[FindingDraft] = []
    cannot_tell_asks: List[LedgerData] = []

    for ask in asks:
        digest = _sha(f"{ask.text}||{numbered}")
        key = f"{ALIGNMENT_STAGE_NAME}:{ALIGNMENT_PROMPT_VERSION}:{digest}:{tier}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        if cached is not None:
            verdict = cached.get("verdict", "cannot_tell")
        else:
            task = (
                "You will be shown one stated objective or research question from a dissertation, and a "
                "numbered list of findings/claims reported elsewhere in the same document. Decide whether "
                "any listed item clearly addresses the stated objective. Only say \"addressed\" if at "
                "least one listed item clearly speaks to it. If none clearly do, say \"not_addressed\". "
                "If you are not sure - the wording is vague, or it is a judgment call - say "
                "\"cannot_tell\" rather than guessing. Reply with JSON only, for example "
                "{\"verdict\": \"addressed\", \"matched_items\": [2]} (matched_items only when "
                "verdict is \"addressed\", using the bracketed numbers)."
            )
            data = f"Stated objective: {ask.text}\nReported findings/claims:\n{numbered}"
            system, user = build_prompt(task, data, nonce=ctx.job_id)
            started = time.perf_counter()
            try:
                result = await ctx.gateway.complete(
                    LLMRequest(ALIGNMENT_STAGE_NAME, system, user, tier=tier, output_model=AlignmentVerdict,
                               max_output_tokens=150), ctx.budget)
            except LLMBadOutput:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code="llm_bad_output")
                continue
            except LLMError as exc:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code=exc.code)
                continue
            verdict = result.parsed.verdict
            await asyncio.to_thread(
                record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=result.input_tokens,
                tokens_out=result.output_tokens, duration_ms=result.latency_ms, success=True)
            await asyncio.to_thread(cache_put, sf, key, digest, model,
                                     {"verdict": verdict, "matched_items": result.parsed.matched_items})

        if verdict == "not_addressed":
            shown = deliveries[:ALIGNMENT_MAX_DELIVERY_SHOWN]
            evidence = [{"section_id": ask.section_id, "quote": ask.text, "role": "objective"}]
            for d in shown:
                evidence.append({"section_id": d.section_id, "quote": d.text, "role": "finding_checked"})
            coverage = (f"We checked it against all {len(deliveries)} reported findings/claims."
                        if len(deliveries) <= ALIGNMENT_MAX_DELIVERY_SHOWN else
                        f"We checked it against {len(deliveries)} reported findings/claims "
                        f"(showing {len(shown)} below).")
            drafts.append(FindingDraft(
                "argument", "objective_not_addressed", "medium", 0.45,
                "The audit could not connect this stated objective to a specific reported finding or "
                f"claim. {coverage} This may mean the results don't clearly return to it, or the "
                "audit simply couldn't match the wording - check this yourself.",
                evidence,
                f"Where in your results does this get addressed: \"{ask.text}\"?"))
        elif verdict == "cannot_tell":
            cannot_tell_asks.append(ask)

    if cannot_tell_asks and len(cannot_tell_asks) >= max(1, (len(asks) + 1) // 2):  # ceiling: "at least half"
        rollup_evidence = [{"section_id": a.section_id, "quote": a.text, "role": "ambiguous_objective"}
                           for a in cannot_tell_asks[:ALIGNMENT_MAX_ROLLUP_EVIDENCE]]
        drafts.append(FindingDraft(
            "argument", "objective_alignment_unclear", "low", 0.3,
            f"The audit could not confidently match {len(cannot_tell_asks)} of your {len(asks)} stated "
            "objectives or research questions to specific reported findings. This may be because the "
            "findings are phrased differently from the objectives, or because the objectives are broad "
            "- check yourself that each one is clearly answered somewhere in your results.",
            rollup_evidence,
            "For each of your stated objectives, can you point to exactly where it is addressed in your "
            "results?"))

    return drafts


def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft],
                   model: str = "rules", prompt_version: str = PROMPT_VERSION) -> None:
    for d in drafts:
        db.add(Finding(
            document_id=document_id, owner_id=owner_id, category=FindingCategory(d.category), type=d.type,
            severity=FindingSeverity(d.severity), confidence=d.confidence, status=FindingStatus.OPEN,
            explanation=d.explanation, evidence=d.evidence, examiner_question=d.examiner_question,
            prompt_version=prompt_version, model=model, fingerprint=fingerprint(d),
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


def add_findings(sf, document_id: str, owner_id: str, drafts: List[FindingDraft],
                  model: str = "rules", prompt_version: str = PROMPT_VERSION) -> None:
    with sf() as db:
        _add_findings(db, document_id, owner_id, drafts, model=model, prompt_version=prompt_version)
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

    def __init__(self, tier: str = "mid") -> None:
        self._tier = tier

    async def run(self, ctx: StageContext) -> None:
        _, sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)
        drafts = consistency_rules(ledger, sections)
        if drafts:
            await asyncio.to_thread(add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)

        alignment_drafts = await _check_alignment(ctx, sections, ledger, self._tier)
        if alignment_drafts:
            model = (getattr(ctx.settings, f"LLM_{self._tier.upper()}_MODEL", None)
                     or getattr(ctx.settings, "LLM_MODEL", None) or self._tier)
            await asyncio.to_thread(
                add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, alignment_drafts,
                model=model, prompt_version=ALIGNMENT_PROMPT_VERSION)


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
