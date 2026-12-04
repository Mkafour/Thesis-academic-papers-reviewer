"""
Real ProjectService implementation using database repositories.

Implements the ProjectService protocol from app.services.contracts.
All operations enforce ownership via repositories.
"""

from typing import List, Optional
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import Project, ProjectLevel, User
from app.schemas import ProjectView, ProjectCreate, ProjectDetailView
from app.services.contracts import ProjectService
from app.repositories.projects import ProjectRepository
from app.repositories.base import BaseRepository


class RealProjectService(ProjectService):
    """Real database-backed project service."""

    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id
        self.projects = ProjectRepository(db, user_id)
        self.users = BaseRepository(db, User, user_id)  # For user lookups

    def list_projects(self) -> List[ProjectView]:
        """List all projects for the current user."""
        projects = self.projects.list_with_stats()
        return [self._to_view(p) for p in projects]

    def get_project(self, project_id: str) -> Optional[ProjectDetailView]:
        """Get a project with document versions."""
        project = self.projects.get_with_documents(project_id)
        if not project:
            return None
        return self._to_detail_view(project)

    def create_project(self, data: ProjectCreate) -> ProjectView:
        """Create a new project."""
        project = self.projects.create(
            title=data.title,
            level=data.level,
            discipline=data.discipline,
        )
        self.db.commit()
        return self._to_view(project)

    def delete_project(self, project_id: str) -> bool:
        """Delete a project (cascades to documents, sections, findings, jobs)."""
        project = self.projects.get(project_id)
        if not project:
            return False
        self.projects.delete(project)
        self.db.commit()
        return True

    def _to_view(self, project: Project) -> ProjectView:
        """Convert Project model to ProjectView."""
        doc_count = len(project.documents) if project.documents else 0
        latest_doc = project.documents[0] if project.documents else None
        return ProjectView(
            id=project.id,
            title=project.title,
            level=project.level.value,
            discipline=project.discipline,
            document_count=doc_count,
            latest_version=latest_doc.version_no if latest_doc else 0,
            latest_status=latest_doc.status.value if latest_doc else None,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )

    def _to_detail_view(self, project: Project) -> ProjectDetailView:
        """Convert Project model to ProjectDetailView with versions."""
        versions = []
        for doc in project.documents:
            versions.append({
                "id": doc.id,
                "version_no": doc.version_no,
                "status": doc.status.value,
                "created_at": doc.created_at,
                "completed_at": doc.completed_at,
                "text_char_count": doc.text_char_count,
            })
        return ProjectDetailView(
            id=project.id,
            title=project.title,
            level=project.level.value,
            discipline=project.discipline,
            versions=versions,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
