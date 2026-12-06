"""
Project repository with ownership filtering.

Provides project-specific queries beyond the base CRUD operations.
All queries automatically filter by owner_id to enforce access control.
Returns None instead of raising when a record is not found or belongs to another user.
"""

from typing import List, Optional
from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload

from app.models import Project, Document, DocumentStatus
from app.repositories.base import BaseRepository


class ProjectRepository(BaseRepository[Project]):
    """Repository for Project model with ownership enforcement."""

    def __init__(self, db: Session, owner_id: str):
        super().__init__(db, Project, owner_id)

    def get_with_documents(self, project_id: str) -> Optional[Project]:
        """Get project with documents eagerly loaded."""
        stmt = (
            self._base_query()
            .where(Project.id == project_id)
            .options(joinedload(Project.documents))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_with_document_counts(self, project_id: str) -> Optional[Project]:
        """Get project with document count and latest document status."""
        stmt = (
            self._base_query()
            .where(Project.id == project_id)
            .options(joinedload(Project.documents))
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_with_stats(self, *, offset: int = 0, limit: int = 100) -> List[Project]:
        """List projects with document counts."""
        stmt = (
            self._base_query()
            .options(joinedload(Project.documents))
            .order_by(Project.updated_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.execute(stmt).unique().scalars().all())

    def count_documents(self, project_id: str) -> int:
        """Count documents in a project (ownership checked via project)."""
        project = self.get(project_id)
        if not project:
            return 0
        stmt = select(func.count(Document.id)).where(Document.project_id == project_id)
        return self.db.execute(stmt).scalar_one()

    def get_latest_document(self, project_id: str) -> Optional[Document]:
        """Get the latest version document for a project."""
        project = self.get(project_id)
        if not project:
            return None
        stmt = (
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.version_no.desc())
        )
        return self.db.execute(stmt).scalars().first()

    def has_active_audit(self, project_id: str) -> bool:
        """Check if project has a running or queued audit job."""
        from app.models import Job, JobStatus, JobType
        project = self.get(project_id)
        if not project:
            return False
        stmt = select(func.count(Job.id)).where(
            Job.document_id.in_(select(Document.id).where(Document.project_id == project_id)),
            Job.type == JobType.AUDIT,
            Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING])
        )
        return self.db.execute(stmt).scalar_one() > 0
