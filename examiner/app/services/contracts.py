# Phase UI-1: Service interfaces (Protocol) for Project, Document, Analysis, Report, Finding, Compare, Quota, Retention
from __future__ import annotations

from typing import runtime_checkable, Protocol, Optional, List, Dict, Any
from datetime import datetime

from app.schemas import (
    UserView, ProjectView, DocumentView, SectionView,
    JobStatusView, FindingView, ReportView, CompareView, DemoBannerView,
    LedgerView, LedgerItemView, SpineView
)


@runtime_checkable
class ProjectService(Protocol):
    async def list_projects(self, user_id: int) -> List[ProjectView]: ...
    async def get_project(self, user_id: int, project_id: int) -> Optional[ProjectView]: ...
    async def create_project(self, user_id: int, title: str, level: str, discipline: str) -> ProjectView: ...
    async def delete_project(self, user_id: int, project_id: int) -> bool: ...


@runtime_checkable
class DocumentService(Protocol):
    async def list_documents(self, user_id: int, project_id: int) -> List[DocumentView]: ...
    async def get_document(self, user_id: int, document_id: int) -> Optional[DocumentView]: ...
    async def create_document(self, user_id: int, project_id: int, file_name: str) -> DocumentView: ...
    async def get_outline(self, user_id: int, document_id: int) -> List[SectionView]: ...
    async def update_outline(self, user_id: int, document_id: int, sections: List[Dict[str, Any]]) -> List[SectionView]: ...
    async def start_analysis(self, user_id: int, document_id: int) -> JobStatusView: ...
    async def get_job_status(self, user_id: int, job_id: int) -> Optional[JobStatusView]: ...
    async def get_ledger(self, user_id: int, document_id: int) -> Optional[LedgerView]: ...


@runtime_checkable
class AnalysisService(Protocol):
    async def run_audit(self, job_id: int) -> None: ...


@runtime_checkable
class ReportService(Protocol):
    async def get_report(self, user_id: int, document_id: int, filters: Dict[str, str]) -> ReportView: ...
    async def update_finding_status(self, user_id: int, finding_id: int, status: str, note: Optional[str]) -> FindingView: ...


@runtime_checkable
class CompareService(Protocol):
    async def compare_versions(self, user_id: int, project_id: int, from_version: int, to_version: int) -> CompareView: ...


@runtime_checkable
class QuotaService(Protocol):
    async def check_quota(self, user_id: int) -> bool: ...
    async def consume_quota(self, user_id: int) -> None: ...


@runtime_checkable
class RetentionService(Protocol):
    async def run_retention(self) -> int: ...


@runtime_checkable
class DemoService(Protocol):
    """Marker for demo implementations."""
    pass
