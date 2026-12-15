"""
Real database-backed project service (B1).

Matches the ProjectService contract: user_id is passed on every call, and every
query goes through ProjectRepository, which filters by owner_id. Another user's
project is indistinguishable from a missing one (None / False), so routes return 404.

Each call opens its own session from the injected factory and commits its own writes.
"""
from __future__ import annotations

from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from app.models import Project, ProjectLevel
from app.repositories.projects import ProjectRepository
from app.schemas import ProjectView

SessionFactory = Callable[[], Session]


class RealProjectService:
    def __init__(self, session_factory: SessionFactory):
        self._session_factory = session_factory

    async def list_projects(self, user_id: str) -> List[ProjectView]:
        with self._session_factory() as db:
            projects = ProjectRepository(db, user_id).list_with_stats()
            return [self._to_view(p) for p in projects]

    async def get_project(self, user_id: str, project_id: str) -> Optional[ProjectView]:
        with self._session_factory() as db:
            project = ProjectRepository(db, user_id).get_with_document_counts(project_id)
            return self._to_view(project) if project else None

    async def create_project(self, user_id: str, title: str, level: str, discipline: str) -> ProjectView:
        with self._session_factory() as db:
            project = Project(
                owner_id=user_id,
                title=title,
                level=ProjectLevel(level),  # ValueError for anything but "MSc" / "PhD"
                discipline=discipline,
            )
            db.add(project)
            db.commit()
            db.refresh(project)
            return self._to_view(project)

    async def delete_project(self, user_id: str, project_id: str) -> bool:
        with self._session_factory() as db:
            repo = ProjectRepository(db, user_id)
            project = repo.get(project_id)
            if project is None:
                return False
            storage_keys = [d.storage_key for d in project.documents if d.storage_key]
            db.delete(project)  # ORM cascade removes documents, sections, findings, jobs
            db.commit()
        from app.config import settings
        from app.services.parsing import _storage_dir
        for key in storage_keys:
            (_storage_dir(settings.STORAGE_DIR) / key).unlink(missing_ok=True)
        return True

    @staticmethod
    def _to_view(project: Project) -> ProjectView:
        docs = list(project.documents)
        latest = max(docs, key=lambda d: d.version_no) if docs else None
        return ProjectView(
            id=project.id,
            title=project.title,
            level=project.level.value,
            discipline=project.discipline,
            document_count=len(docs),
            latest_version=latest.version_no if latest else 0,
            latest_status=latest.status.value if latest else None,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
