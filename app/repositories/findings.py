"""
Finding repository with ownership filtering.

Handles finding queries, filtering, and actions.
"""

from typing import List, Optional
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session, joinedload

from app.models import Finding, FindingStatus, FindingCategory, FindingSeverity, Section
from app.repositories.base import BaseRepository


class FindingRepository(BaseRepository[Finding]):
    """Repository for Finding model with ownership enforcement."""

    def __init__(self, db: Session, owner_id: str):
        super().__init__(db, Finding, owner_id)

    def get_with_evidence(self, finding_id: str) -> Optional[Finding]:
        """Get finding with evidence sections loaded."""
        stmt = (
            self._base_query()
            .where(Finding.id == finding_id)
            .options(joinedload(Finding.evidence_sections))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_document(
        self,
        document_id: str,
        *,
        category: Optional[FindingCategory] = None,
        severity: Optional[FindingSeverity] = None,
        status: Optional[FindingStatus] = None,
        offset: int = 0,
        limit: int = 100
    ) -> List[Finding]:
        """List findings for a document with optional filters."""
        stmt = self._base_query().where(Finding.document_id == document_id)

        if category:
            stmt = stmt.where(Finding.category == category)
        if severity:
            stmt = stmt.where(Finding.severity == severity)
        if status:
            stmt = stmt.where(Finding.status == status)

        stmt = stmt.order_by(Finding.severity.desc(), Finding.created_at.desc()).offset(offset).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_by_document(
        self,
        document_id: str,
        *,
        category: Optional[FindingCategory] = None,
        severity: Optional[FindingSeverity] = None,
        status: Optional[FindingStatus] = None
    ) -> int:
        """Count findings for a document with optional filters."""
        stmt = select(func.count(Finding.id)).where(
            Finding.owner_id == self.owner_id,
            Finding.document_id == document_id
        )
        if category:
            stmt = stmt.where(Finding.category == category)
        if severity:
            stmt = stmt.where(Finding.severity == severity)
        if status:
            stmt = stmt.where(Finding.status == status)
        return self.db.execute(stmt).scalar_one()

    def get_summary_counts(self, document_id: str) -> dict:
        """Get finding counts grouped by severity for a document."""
        stmt = select(
            Finding.severity,
            func.count(Finding.id)
        ).where(
            Finding.owner_id == self.owner_id,
            Finding.document_id == document_id,
            Finding.status == FindingStatus.OPEN
        ).group_by(Finding.severity)
        results = self.db.execute(stmt).all()
        return {severity.value: count for severity, count in results}

    def update_status(self, finding: Finding, status: FindingStatus, user_note: Optional[str] = None) -> Finding:
        """Update finding status and optional user note."""
        finding.status = status
        if user_note is not None:
            finding.user_note = user_note
        self.db.flush()
        return finding

    def find_by_fingerprint(self, fingerprint: str, document_id: str) -> Optional[Finding]:
        """Find a finding by fingerprint in a specific document."""
        stmt = select(Finding).where(
            Finding.owner_id == self.owner_id,
            Finding.document_id == document_id,
            Finding.fingerprint == fingerprint
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_persisting_findings(self, from_doc_id: str, to_doc_id: str) -> List[Finding]:
        """Find findings in from_doc that also exist in to_doc (by fingerprint)."""
        # Get fingerprints from the "to" document
        to_fingerprints_stmt = select(Finding.fingerprint).where(
            Finding.owner_id == self.owner_id,
            Finding.document_id == to_doc_id
        )
        to_fingerprints = set(self.db.execute(to_fingerprints_stmt).scalars().all())

        if not to_fingerprints:
            return []

        # Find matching findings in "from" document
        stmt = select(Finding).where(
            Finding.owner_id == self.owner_id,
            Finding.document_id == from_doc_id,
            Finding.fingerprint.in_(to_fingerprints)
        )
        return list(self.db.execute(stmt).scalars().all())
