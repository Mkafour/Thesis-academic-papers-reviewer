"""Database-backed report and finding actions (B4). Another user's data always looks like it does not exist."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import select

from app.models import Document, Finding, FindingCategory, FindingSeverity, FindingStatus, Section
from app.schemas import FindingView, ReportView

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
MAX_NOTE = 2000
TYPE_LABELS = {
    "no_objectives_or_questions": "no clear objectives or questions",
    "results_without_method": "results without a stated method",
    "hypothesis_without_method": "hypotheses without a method",
    "design_without_sampling": "design without sampling details",
    "sampling_without_size": "sample size not stated",
    "recommendations_without_findings": "recommendations without results",
    "questions_outnumber_findings": "fewer results than questions",
    "no_limitations": "no limitations stated",
    "no_theory": "no theoretical framework",
    "no_reference_list": "no reference list",
    "cited_not_listed": "citations missing from the reference list",
    "citation_year_mismatch": "citation years that do not match",
    "listed_not_cited": "references never cited",
    "overstated_certainty": "overstated certainty",
    "inconsistent_sample_size": "inconsistent sample sizes",
}


class RealReportService:
    def __init__(self, session_factory):
        self._sf = session_factory

    @staticmethod
    def _view(f: Finding, titles: Dict[str, str]) -> FindingView:
        evidence: List[Dict[str, str]] = []
        for e in f.evidence or []:
            sid = str(e.get("section_id", ""))
            evidence.append({"section_id": sid, "section_title": titles.get(sid) or str(e.get("section_title", "")),
                             "quote": str(e.get("quote", ""))})
        return FindingView(
            id=f.id, document_id=f.document_id, category=f.category.value, type=f.type, severity=f.severity.value,
            confidence=f.confidence, status=f.status.value, explanation=f.explanation, evidence=evidence,
            examiner_question=f.examiner_question, user_note=f.user_note, fingerprint=f.fingerprint)

    async def get_report(self, user_id: str, document_id: str, filters: Dict[str, str]) -> ReportView:
        filters = filters or {}
        with self._sf() as db:
            doc = db.scalar(select(Document).where(Document.id == document_id, Document.owner_id == user_id))
            if doc is None:
                raise LookupError("Document not found")
            titles = {s.id: s.title for s in db.scalars(select(Section).where(Section.document_id == document_id))}
            rows = list(db.scalars(select(Finding).where(Finding.document_id == document_id,
                                                         Finding.owner_id == user_id)).all())
            rows.sort(key=lambda f: (SEVERITY_ORDER[f.severity.value], -f.confidence, f.created_at, f.id))

            live = [f for f in rows if f.status != FindingStatus.DISMISSED]
            reasons: List[str] = []
            for f in live:
                label = TYPE_LABELS.get(f.type)
                if label and f.severity.value in ("high", "medium") and label not in reasons:
                    reasons.append(label)
            summary: Dict[str, Any] = {
                "high": sum(f.severity == FindingSeverity.HIGH for f in live),
                "medium": sum(f.severity == FindingSeverity.MEDIUM for f in live),
                "low": sum(f.severity == FindingSeverity.LOW for f in live),
                "total": len(live), "dismissed": len(rows) - len(live), "reasons": reasons[:3]}

            def valid(key: str, allowed: set) -> str:
                value = str(filters.get(key, "") or "")
                return value if value in allowed else ""   # unknown values are ignored, never an error

            applied = {"category": valid("category", {c.value for c in FindingCategory}),
                       "severity": valid("severity", {s.value for s in FindingSeverity}),
                       "status": valid("status", {s.value for s in FindingStatus})}
            chosen = [f for f in rows
                      if (not applied["category"] or f.category.value == applied["category"])
                      and (not applied["severity"] or f.severity.value == applied["severity"])
                      and (not applied["status"] or f.status.value == applied["status"])]
            return ReportView(document_id=document_id, summary=summary, filters=applied,
                              findings=[self._view(f, titles) for f in chosen], is_preliminary=False)

    async def update_finding_status(self, user_id: str, finding_id: str, status: str,
                                    note: Optional[str]) -> FindingView:
        with self._sf() as db:
            f = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.owner_id == user_id))
            if f is None:
                raise ValueError("Finding not found")
            try:
                f.status = FindingStatus(status)
            except ValueError:
                raise ValueError("Invalid status")
            if note is not None:                      # a blank button click never erases an existing note
                f.user_note = note.strip()[:MAX_NOTE] or None
            db.commit()
            titles = {s.id: s.title for s in db.scalars(select(Section).where(Section.document_id == f.document_id))}
            return self._view(f, titles)
