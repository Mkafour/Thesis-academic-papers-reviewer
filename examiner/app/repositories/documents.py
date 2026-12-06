"""
Document repository with ownership filtering.

Handles document versions, sections, and outline operations.
All queries automatically filter by owner_id to enforce access control.
Returns None instead of raising when a record is not found or belongs to another user.
"""

from typing import List, Optional
from sqlalchemy import select, func, delete
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import Document, Section, DocumentStatus, LedgerItem, Finding, Job, JobStatus, JobType
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[Document]):
    """Repository for Document model with ownership enforcement."""

    def __init__(self, db: Session, owner_id: str):
        super().__init__(db, Document, owner_id)

    def get_with_sections(self, document_id: str) -> Optional[Document]:
        """Get document with sections eagerly loaded in order."""
        stmt = (
            self._base_query()
            .where(Document.id == document_id)
            .options(selectinload(Document.sections))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_with_sections_and_ledger(self, document_id: str) -> Optional[Document]:
        """Get document with sections and ledger items."""
        stmt = (
            self._base_query()
            .where(Document.id == document_id)
            .options(
                selectinload(Document.sections),
                selectinload(Document.ledger_items)
            )
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_with_findings(self, document_id: str) -> Optional[Document]:
        """Get document with findings."""
        stmt = (
            self._base_query()
            .where(Document.id == document_id)
            .options(selectinload(Document.findings))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_latest_version(self, project_id: str) -> Optional[Document]:
        """Get the latest document version for a project."""
        stmt = (
            select(Document)
            .where(Document.project_id == project_id, Document.owner_id == self.owner_id)
            .order_by(Document.version_no.desc())
        )
        return self.db.execute(stmt).scalars().first()

    def get_next_version_no(self, project_id: str) -> int:
        """Get the next version number for a project."""
        stmt = select(func.max(Document.version_no)).where(
            Document.project_id == project_id,
            Document.owner_id == self.owner_id
        )
        max_version = self.db.execute(stmt).scalar_one_or_none()
        return (max_version or 0) + 1

    def list_by_project(self, project_id: str) -> List[Document]:
        """List all document versions for a project."""
        stmt = (
            select(Document)
            .where(Document.project_id == project_id, Document.owner_id == self.owner_id)
            .order_by(Document.version_no.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_sections(self, document_id: str) -> List[Section]:
        """Get all sections for a document in order."""
        doc = self.get(document_id)
        if not doc:
            return []
        stmt = (
            select(Section)
            .where(Section.document_id == document_id)
            .order_by(Section.order)
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_section(self, document_id: str, section_id: str) -> Optional[Section]:
        """Get a specific section by ID (verifies document ownership)."""
        doc = self.get(document_id)
        if not doc:
            return None
        stmt = select(Section).where(
            Section.id == section_id,
            Section.document_id == document_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def update_section(self, section: Section, **kwargs) -> Section:
        """Update a section (ownership verified via document)."""
        for key, value in kwargs.items():
            setattr(section, key, value)
        self.db.flush()
        return section

    def get_ledger_items(self, document_id: str) -> List[LedgerItem]:
        """Get all ledger items for a document."""
        doc = self.get(document_id)
        if not doc:
            return []
        stmt = select(LedgerItem).where(LedgerItem.document_id == document_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_findings(self, document_id: str) -> List[Finding]:
        """Get all findings for a document."""
        doc = self.get(document_id)
        if not doc:
            return []
        stmt = select(Finding).where(Finding.document_id == document_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_active_job(self, document_id: str) -> Optional[Job]:
        """Get the active (queued or running) audit job for a document."""
        doc = self.get(document_id)
        if not doc:
            return None
        stmt = select(Job).where(
            Job.document_id == document_id,
            Job.type == JobType.AUDIT,
            Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING])
        ).order_by(Job.queued_at.desc())
        return self.db.execute(stmt).scalars().first()

    def get_latest_completed_job(self, document_id: str) -> Optional[Job]:
        """Get the latest completed audit job for a document."""
        doc = self.get(document_id)
        if not doc:
            return None
        stmt = select(Job).where(
            Job.document_id == document_id,
            Job.type == JobType.AUDIT,
            Job.status == JobStatus.COMPLETED
        ).order_by(Job.completed_at.desc())
        return self.db.execute(stmt).scalars().first()

    def count_queued_jobs_systemwide(self) -> int:
        """Count all queued audit jobs across all users (for capacity check)."""
        stmt = select(func.count(Job.id)).where(
            Job.type == JobType.AUDIT,
            Job.status == JobStatus.QUEUED
        )
        return self.db.execute(stmt).scalar_one()

    def count_active_jobs_for_user(self) -> int:
        """Count running audit jobs for the current user."""
        stmt = select(func.count(Job.id)).where(
            Job.owner_id == self.owner_id,
            Job.type == JobType.AUDIT,
            Job.status == JobStatus.RUNNING
        )
        return self.db.execute(stmt).scalar_one()

    def get_queue_position(self, job_id: str) -> Optional[int]:
        """Get the queue position of a queued job (1-based)."""
        job = self.db.get(Job, job_id)
        if not job or job.status != JobStatus.QUEUED or job.owner_id != self.owner_id:
            return None
        stmt = select(func.count(Job.id)).where(
            Job.type == JobType.AUDIT,
            Job.status == JobStatus.QUEUED,
            Job.queued_at < job.queued_at
        )
        return self.db.execute(stmt).scalar_one() + 1

    def get_latest_job(self, document_id: str) -> Optional[Job]:
        """Most recently queued audit job for a document (ownership verified via document)."""
        if self.get(document_id) is None:
            return None
        stmt = (
            select(Job)
            .where(Job.document_id == document_id, Job.type == JobType.AUDIT)
            .order_by(Job.queued_at.desc())
        )
        return self.db.execute(stmt).scalars().first()
