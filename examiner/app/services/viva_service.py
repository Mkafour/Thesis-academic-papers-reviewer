"""Database-backed Viva Prep: grounded practice/defense questions pulled from findings (already
grounded, free - just read from Finding.examiner_question) plus the VivaQuestion rows the
generate_viva pipeline stage computed (addressed-objective matches and leftover ledger items)."""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

from sqlalchemy import select

from app.models import Document, Finding, FindingStatus, Section, VivaQuestion
from app.schemas import VivaQuestionView, VivaView

VIVA_PAGE_CAP = 30

PRIORITY_BY_CATEGORY = {
    "structure": 0, "methodology": 10, "argument": 15, "evidence": 15,
    "referencing": 20, "consistency": 20, "presentation": 25,
}


def _normalize_question(q: str) -> str:
    """Lowercased, punctuation-stripped form used only to detect the same question surfacing from
    two different passages/sources, so it is merged into one card instead of shown twice."""
    return re.sub(r"[^\w\s]", "", (q or "").lower()).strip()


class RealVivaService:
    def __init__(self, session_factory):
        self._sf = session_factory

    async def get_viva(self, user_id: str, document_id: str) -> VivaView:
        with self._sf() as db:
            doc = db.scalar(select(Document).where(Document.id == document_id, Document.owner_id == user_id))
            if doc is None:
                raise LookupError("Document not found")
            titles: Dict[str, str] = {s.id: s.title for s in db.scalars(
                select(Section).where(Section.document_id == document_id))}

            ranked: List[Tuple[int, object, VivaQuestionView]] = []

            for f in db.scalars(select(Finding).where(Finding.document_id == document_id,
                                                        Finding.owner_id == user_id,
                                                        Finding.status != FindingStatus.DISMISSED)).all():
                evidence = [{"section_id": str(e.get("section_id", "")),
                            "section_title": titles.get(str(e.get("section_id", "")), "")
                                             or str(e.get("section_title", "")),
                            "quote": str(e.get("quote", ""))} for e in (f.evidence or [])]
                ranked.append((PRIORITY_BY_CATEGORY.get(f.category.value, 20), f.created_at,
                              VivaQuestionView(id=f.id, source_kind="finding", question=f.examiner_question,
                                              evidence=evidence)))

            for vq in db.scalars(select(VivaQuestion).where(VivaQuestion.document_id == document_id,
                                                             VivaQuestion.owner_id == user_id)).all():
                evidence = [{"section_id": str(e.get("section_id", "")),
                            "section_title": titles.get(str(e.get("section_id", "")), ""),
                            "quote": str(e.get("quote", ""))} for e in (vq.evidence or [])]
                ranked.append((vq.priority, vq.created_at,
                              VivaQuestionView(id=vq.id, source_kind=vq.source_kind, question=vq.question,
                                              evidence=evidence)))

            ranked.sort(key=lambda t: (t[0], t[1]))
            merged: Dict[str, VivaQuestionView] = {}
            for _, _, v in ranked:
                norm = _normalize_question(v.question)
                existing = merged.get(norm)
                if existing is None:
                    merged[norm] = v
                    continue
                seen_quotes = {e.get("quote") for e in existing.evidence}
                for e in v.evidence:
                    if e.get("quote") not in seen_quotes:
                        existing.evidence.append(e)
                        seen_quotes.add(e.get("quote"))
            return VivaView(document_id=document_id,
                            questions=list(merged.values())[:VIVA_PAGE_CAP])
