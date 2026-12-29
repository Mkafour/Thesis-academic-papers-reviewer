# Phase UI-1: Service interfaces (Protocol) for Project, Document, Analysis, Report, Finding, Compare, Quota, Retention
from __future__ import annotations

from typing import runtime_checkable, Protocol, Optional, List, Dict, Any
from datetime import datetime

from app.schemas import (
    UserView, ProjectView, DocumentView, SectionView,
    JobStatusView, FindingView, ReportView, CompareView, DemoBannerView,
    LedgerView, LedgerItemView, SpineView, VivaView
)


@runtime_checkable
class ProjectService(Protocol):
    async def list_projects(self, user_id: str) -> List[ProjectView]: ...
    async def get_project(self, user_id: str, project_id: str) -> Optional[ProjectView]: ...
    async def create_project(self, user_id: str, title: str, level: str, discipline: str) -> ProjectView: ...
    async def delete_project(self, user_id: str, project_id: str) -> bool: ...


@runtime_checkable
class DocumentService(Protocol):
    async def list_documents(self, user_id: str, project_id: str) -> List[DocumentView]: ...
    async def get_document(self, user_id: str, document_id: str) -> Optional[DocumentView]: ...
    async def create_document(self, user_id: str, project_id: str, file_name: str,
        storage_key: str | None = None, file_hash: str | None = None) -> DocumentView: ...
    async def get_outline(self, user_id: str, document_id: str) -> List[SectionView]: ...
    async def update_outline(self, user_id: str, document_id: str, sections: List[Dict[str, Any]]) -> List[SectionView]: ...
    async def start_analysis(self, user_id: str, document_id: str) -> JobStatusView: ...
    async def get_job_status(self, user_id: str, job_id: str) -> Optional[JobStatusView]: ...
    async def get_latest_job(self, user_id: str, document_id: str) -> Optional[JobStatusView]: ...
    async def get_ledger(self, user_id: str, document_id: str) -> Optional[LedgerView]: ...


@runtime_checkable
class AnalysisService(Protocol):
    async def run_audit(self, job_id: str) -> None: ...


@runtime_checkable
class ReportService(Protocol):
    async def get_report(self, user_id: str, document_id: str, filters: Dict[str, str]) -> ReportView: ...
    async def update_finding_status(self, user_id: str, finding_id: str, status: str, note: Optional[str]) -> FindingView: ...


@runtime_checkable
class CompareService(Protocol):
    async def compare_versions(self, user_id: str, project_id: str, from_version: int, to_version: int) -> CompareView: ...


@runtime_checkable
class VivaService(Protocol):
    async def get_viva(self, user_id: str, document_id: str) -> VivaView: ...


@runtime_checkable
class QuotaService(Protocol):
    async def check_quota(self, user_id: str) -> bool: ...
    async def consume_quota(self, user_id: str) -> None: ...


@runtime_checkable
class RetentionService(Protocol):
    async def run_retention(self) -> int: ...


@runtime_checkable
class DemoService(Protocol):
    """Marker for demo implementations."""
    pass
