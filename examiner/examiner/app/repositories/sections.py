# Phase B1: Section repository with ownership filtering
from __future__ import annotations

from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models import Section


class SectionRepository:
    """Repository for Section operations with ownership enforcement via document."""

    def __init__(self, db: Session):
        self.db = db

    def list_by_document(self, document_id: str, owner_id: int) -> List[Section]:
        """List all sections for a document (owned by user)."""
        from app.models import Document
        stmt = (
            select(Section)
            .join(Document, Section.document_id == Document.id)
            .where(Section.document_id == document_id, Document.owner_id == owner_id)
            .order_by(Section.order)
        )
        return list(self.db.execute(stmt).scalars().all())

    def create_batch(self, sections: List[Section]) -> List[Section]:
        """Create multiple sections at once."""
        self.db.add_all(sections)
        self.db.flush()
        return sections

    def get_by_id_and_owner(self, section_id: str, owner_id: int) -> Optional[Section]:
        """Get a section by ID, only if document owned by user."""
        from app.models import Document
        stmt = (
            select(Section)
            .join(Document, Section.document_id == Document.id)
            .where(Section.id == section_id, Document.owner_id == owner_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id(self, section_id: str) -> Optional[Section]:
        """Get a section by ID without ownership check."""
        stmt = select(Section).where(Section.id == section_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def update_title(self, section_id: str, owner_id: int, new_title: str) -> Optional[Section]:
        """Update section title (for outline corrections)."""
        section = self.get_by_id_and_owner(section_id, owner_id)
        if section:
            section.title = new_title
            self.db.flush()
        return section

    def delete_by_document(self, document_id: str) -> int:
        """Delete all sections for a document. Returns count deleted."""
        from app.models import Document
        stmt = select(Section).where(Section.document_id == document_id)
        sections = list(self.db.execute(stmt).scalars().all())
        for section in sections:
            self.db.delete(section)
        self.db.flush()
        return len(sections)
