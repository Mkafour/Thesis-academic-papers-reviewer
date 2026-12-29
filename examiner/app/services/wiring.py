"""Swap demo services for database-backed ones, one area at a time (B1: project, document)."""
from __future__ import annotations

from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.services.document_service import RealDocumentService
from app.services.factory import ServiceFactory
from app.services.project_service import RealProjectService
from app.services.quota_service import RealQuotaService
from app.services.compare_service import RealCompareService
from app.services.viva_service import RealVivaService
from app.services.report_service import RealReportService


def use_real_services(session_factory: Optional[Callable[[], Session]] = None) -> None:
    if session_factory is None:
        from app.db import SessionLocal
        session_factory = SessionLocal
    ServiceFactory.set_project_service(RealProjectService(session_factory))
    ServiceFactory.set_document_service(RealDocumentService(session_factory))
    ServiceFactory.set_report_service(RealReportService(session_factory))
    ServiceFactory.set_quota_service(RealQuotaService(session_factory))
    ServiceFactory.set_compare_service(RealCompareService(session_factory))
    ServiceFactory.set_viva_service(RealVivaService(session_factory))
