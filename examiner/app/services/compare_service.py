"""Database-backed version comparison (new / still open / resolved findings by fingerprint).

Mirrors DemoCompareService's logic exactly, but reads real Document/Finding rows instead of
in-memory demo state. A finding "persists" across versions when the same fingerprint
(SHA-256 of type + sorted quotes) appears in both versions; this is the same fingerprint the
rules pipeline already computes when creating findings, so no new concept is introduced here.
"""
from __future__ import annotations

from typing import Dict, List

from sqlalchemy import select

from app.models import Document, Finding, Section
from app.schemas import CompareView, FindingView


class RealCompareService:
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

    async def compare_versions(self, user_id: str, project_id: str, from_version: int, to_version: int) -> CompareView:
        with self._sf() as db:
            from_doc = db.scalar(select(Document).where(Document.project_id == project_id,
                                                         Document.owner_id == user_id,
                                                         Document.version_no == from_version))
            to_doc = db.scalar(select(Document).where(Document.project_id == project_id,
                                                       Document.owner_id == user_id,
                                                       Document.version_no == to_version))
            if from_doc is None or to_doc is None:
                raise ValueError("Version not found")

            titles = {s.id: s.title for s in db.scalars(
                select(Section).where(Section.document_id.in_([from_doc.id, to_doc.id])))}

            from_findings = list(db.scalars(select(Finding).where(Finding.document_id == from_doc.id,
                                                                   Finding.owner_id == user_id)).all())
            to_findings = list(db.scalars(select(Finding).where(Finding.document_id == to_doc.id,
                                                                 Finding.owner_id == user_id)).all())

            from_by_fp = {f.fingerprint: f for f in from_findings}
            to_by_fp = {f.fingerprint: f for f in to_findings}

            new_findings = [f for fp, f in to_by_fp.items() if fp not in from_by_fp]
            persisting_findings = [f for fp, f in to_by_fp.items() if fp in from_by_fp]
            resolved_findings = [f for fp, f in from_by_fp.items() if fp not in to_by_fp]

            return CompareView(
                project_id=project_id, from_version=from_version, to_version=to_version,
                new_findings=[self._view(f, titles) for f in new_findings],
                persisting_findings=[self._view(f, titles) for f in persisting_findings],
                resolved_findings=[self._view(f, titles) for f in resolved_findings])
