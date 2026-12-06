"""
Real database-backed project service.

Uses ProjectRepository for all data access with ownership enforcement.
"""

from typing import List, Optional
from datetime import datetime

from sqlalchemy.orm import Session

from app.services.contracts import ProjectService
from app.schemas import ProjectView, ProjectDetailView, ProjectCreate
from app.repositories.projects import ProjectRepository
from app.models import Project, Document, DocumentStatus


class RealProjectService(ProjectService):
    """Real database-backed project service."""

    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id
        self.repo = ProjectRepository(db, user_id)

    async def list_projects(self) -> List[ProjectView]:
        projects = self.repo.list_with_stats()
        return [self._to_view(p) for p in projects]

    async def get_project(self, project_id: str) -> Optional[ProjectDetailView]:
        project = self.repo.get_with_document_counts(project_id)
        if not project:
            return None
        return self._to_detail_view(project)

    async def create_project(self, data: ProjectCreate) -> ProjectView:
        project = Project(
            title=data.title,
            level=data.level,
            discipline=data.discipline,
            owner_id=self.user_id,
        )
        self.db.add(project)
        self.db.flush()
        return self._to_view(project)

    async def delete_project(self, project_id: str) -> bool:
        project = self.repo.get(project_id)
        if not project:
            return False
        self.db.delete(project)
        self.db.flush()
        return True

    def _to_view(self, project: Project) -> ProjectView:
        # Count documents and get latest version/status
        doc_count = len(project.documents)
        latest_version = 0
        latest_status = None
        if project.documents:
            latest_doc = max(project.documents, key=lambda d: d.version_no)
            latest_version = latest_doc.version_no
            latest_status = latest_doc.status.value if latest_doc.status else None

        return ProjectView(
            id=project.id,
            title=project.title,
            level=project.level.value if project.level else "MSc",
            discipline=project.discipline,
            document_count=doc_count,
            latest_version=latest_version,
            latest_status=latest_status,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )

    def _to_detail_view(self, project: Project) -> ProjectDetailView:
        versions = []
        for doc in sorted(project.documents, key=lambda d: d.version_no, reverse=True):
            versions.append({
                "version_no": doc.version_no,
                "status": doc.status.value if doc.status else "unknown",
                "created_at": doc.created_at,
                "completed_at": doc.completed_at,
                "document_id": doc.id,
            })

        return ProjectDetailView(
            id=project.id,
            title=project.title,
            level=project.level.value if project.level else "MSc",
            discipline=project.discipline,
            versions=versions,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
