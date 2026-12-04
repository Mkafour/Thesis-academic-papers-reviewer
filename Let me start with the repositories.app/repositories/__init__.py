"""
Repository package for data access layer.

Repositories encapsulate all database queries and enforce ownership filtering.
Every query automatically filters by the current user's ID to prevent cross-user access.
"""

from app.repositories.base import BaseRepository
from app.repositories.projects import ProjectRepository
from app.repositories.documents import DocumentRepository
from app.repositories.findings import FindingRepository
from app.repositories.jobs import JobRepository

__all__ = [
    "BaseRepository",
    "ProjectRepository",
    "DocumentRepository",
    "FindingRepository",
    "JobRepository",
]
