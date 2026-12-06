"""Swap demo services for database-backed ones, one area at a time (B1: project, document)."""
from __future__ import annotations

from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.services.document_service import RealDocumentService
from app.services.factory import ServiceFactory
from app.services.project_service import RealProjectService


def use_real_services(session_factory: Optional[Callable[[], Session]] = None) -> None:
    if session_factory is None:
        from app.db import SessionLocal
        session_factory = SessionLocal
    ServiceFactory.set_project_service(RealProjectService(session_factory))
    ServiceFactory.set_document_service(RealDocumentService(session_factory))
