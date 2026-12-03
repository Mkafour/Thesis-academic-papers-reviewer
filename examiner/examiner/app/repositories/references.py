# Phase B1: Reference and Citation repositories
from __future__ import annotations

from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models import ReferenceEntry, Citation


class ReferenceRepository:
    """Repository for ReferenceEntry operations."""

    def __init__(self, db: Session):
        self.db = db

    def list_by_document(self, document_id: str, owner_id: int) -> List[ReferenceEntry]:
        """List all reference entries for a document (owned by user)."""
        from app.models import Document
        stmt = (
            select(ReferenceEntry)
            .join(Document, ReferenceEntry.document_id == Document.id)
            .where(ReferenceEntry.document_id == document_id, Document.owner_id == owner_id)
            .order_by(ReferenceEntry.position_in_list)
        )
        return list(self.db.execute(stmt).scalars().all())

    def create_batch(self, entries: List[ReferenceEntry]) -> List[ReferenceEntry]:
        """Create multiple reference entries at once."""
        self.db.add_all(entries)
        self.db.flush()
        return entries

    def get_by_id(self, entry_id: str) -> Optional[ReferenceEntry]:
        """Get a reference entry by ID."""
        stmt = select(ReferenceEntry).where(ReferenceEntry.id == entry_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def delete_by_document(self, document_id: str) -> int:
        """Delete all reference entries for a document. Returns count deleted."""
        stmt = select(ReferenceEntry).where(ReferenceEntry.document_id == document_id)
        entries = list(self.db.execute(stmt).scalars().all())
        for entry in entries:
            self.db.delete(entry)
        self.db.flush()
        return len(entries)


class CitationRepository:
    """Repository for Citation operations."""

    def __init__(self, db: Session):
        self.db = db

    def list_by_document(self, document_id: str, owner_id: int) -> List[Citation]:
        """List all citations for a document (owned by user)."""
        from app.models import Document
        stmt = (
            select(Citation)
            .join(Document, Citation.document_id == Document.id)
            .where(Citation.document_id == document_id, Document.owner_id == owner_id)
            .order_by(Citation.section_id, Citation.position_in_text)
        )
        return list(self.db.execute(stmt).scalars().all())

    def list_by_section(self, section_id: str, owner_id: int) -> List[Citation]:
        """List citations for a section (owned by user)."""
        from app.models import Document, Section
        stmt = (
            select(Citation)
            .join(Section, Citation.section_id == Section.id)
            .join(Document, Section.document_id == Document.id)
            .where(Citation.section_id == section_id, Document.owner_id == owner_id)
            .order_by(Citation.position_in_text)
        )
        return list(self.db.execute(stmt).scalars().all())

    def create_batch(self, citations: List[Citation]) -> List[Citation]:
        """Create multiple citations at once."""
        self.db.add_all(citations)
        self.db.flush()
        return citations

    def get_unmatched(self, document_id: str, owner_id: int) -> List[Citation]:
        """Get citations without a matched reference entry."""
        from app.models import Document
        stmt = (
            select(Citation)
            .join(Document, Citation.document_id == Document.id)
            .where(
                Citation.document_id == document_id,
                Document.owner_id == owner_id,
                Citation.reference_entry_id.is_(None),
            )
        )
        return list(self.db.execute(stmt).scalars().all())

    def delete_by_document(self, document_id: str) -> int:
        """Delete all citations for a document. Returns count deleted."""
        stmt = select(Citation).where(Citation.document_id == document_id)
        citations = list(self.db.execute(stmt).scalars().all())
        for citation in citations:
            self.db.delete(citation)
        self.db.flush()
        return len(citations)
