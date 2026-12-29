# Phase UI-1: Demo implementations of all service interfaces
from __future__ import annotations

from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

from app.services.contracts import (
    ProjectService, DocumentService, AnalysisService,
    ReportService, CompareService, QuotaService, RetentionService
)
from app.schemas import (
    UserView, ProjectView, DocumentView, SectionView,
    JobStatusView, FindingView, ReportView, CompareView,
    LedgerView, LedgerItemView, SpineView, ProjectCreate
)
from app.demo.demo_data import get_state, DEMO_USERS


class DemoProjectService:
    """Demo implementation of ProjectService using in-memory state."""

    async def list_projects(self, user_id: str) -> List[ProjectView]:
        state = get_state(user_id)
        return list(state.projects.values())

    async def get_project(self, user_id: str, project_id: str) -> Optional[ProjectView]:
        state = get_state(user_id)
        return state.projects.get(project_id)

    async def create_project(self, user_id: str, title: str, level: str, discipline: str) -> ProjectView:
        state = get_state(user_id)
        project = ProjectView(
            id=str(uuid.uuid4()),
            title=title,
            level=level,
            discipline=discipline,
            document_count=0,
            latest_version=0,
            latest_status=None,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        state.projects[project.id] = project
        return project

    async def delete_project(self, user_id: str, project_id: str) -> bool:
        state = get_state(user_id)
        if project_id in state.projects:
            # Also delete associated documents (cascade)
            docs_to_delete = [d.id for d in state.documents.values() if d.project_id == project_id]
            for doc_id in docs_to_delete:
                state.documents.pop(doc_id, None)
                state.sections.pop(doc_id, None)
                state.findings.pop(doc_id, None)
                state.ledger_items.pop(doc_id, None)
                # Jobs for this document
                jobs_to_delete = [j.id for j in state.jobs.values() if j.document_id == doc_id]
                for job_id in jobs_to_delete:
                    state.jobs.pop(job_id, None)
            state.projects.pop(project_id, None)
            return True
        return False


class DemoDocumentService:
    """Demo implementation of DocumentService using in-memory state."""

    async def list_documents(self, user_id: str, project_id: str) -> List[DocumentView]:
        state = get_state(user_id)
        return [d for d in state.documents.values() if d.project_id == project_id]

    async def get_document(self, user_id: str, document_id: str) -> Optional[DocumentView]:
        state = get_state(user_id)
        return state.documents.get(document_id)

    async def create_document(self, user_id: str, project_id: str, file_name: str,
        storage_key: str | None = None, file_hash: str | None = None) -> DocumentView:
        state = get_state(user_id)
        # Get next version number for this project
        existing_versions = [d.version_no for d in state.documents.values() if d.project_id == project_id]
        next_version = max(existing_versions, default=0) + 1

        document = DocumentView(
            id=str(uuid.uuid4()),
            project_id=project_id,
            version_no=next_version,
            status="uploaded",
            images_not_analysed=0,
            equations_not_analysed=0,
            text_char_count=0,
            created_at=datetime.now(),
            file_name=file_name,
        )
        state.documents[document.id] = document

        # Update project document count
        project = state.projects.get(project_id)
        if project:
            project.document_count = len([d for d in state.documents.values() if d.project_id == project_id])
            project.latest_version = next_version
            project.latest_status = "uploaded"
            project.updated_at = datetime.now()

        return document

    async def get_outline(self, user_id: str, document_id: str) -> List[SectionView]:
        state = get_state(user_id)
        return state.sections.get(document_id, [])

    async def update_outline(self, user_id: str, document_id: str, sections: List[Dict[str, Any]]) -> List[SectionView]:
        state = get_state(user_id)
        # In demo, just return existing sections (corrections not persisted)
        return state.sections.get(document_id, [])

    async def start_analysis(self, user_id: str, document_id: str) -> JobStatusView:
        state = get_state(user_id)
        job = JobStatusView(
            id=str(uuid.uuid4()),
            document_id=document_id,
            type="audit",
            status="queued",
            stage="Queued",
            stage_progress={
                "ingest": "pending",
                "segment": "pending",
                "extract_ledger": "pending",
                "rule_checks": "pending",
                "cross_check": "pending",
                "verify": "pending",
                "assemble_report": "pending",
            },
            section_progress_current=0,
            section_progress_total=0,
            queue_position=1,
            estimated_wait_seconds=30,
            error_code=None,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        state.jobs[job.id] = job

        # Update document status
        doc = state.documents.get(document_id)
        if doc:
            doc.status = "processing"

        return job

    async def get_latest_job(self, user_id: str, document_id: str) -> Optional[JobStatusView]:
        state = get_state(user_id)
        for job in reversed(list(state.jobs.values())):
            if job.document_id == document_id:
                return job
        return None

    async def get_job_status(self, user_id: str, job_id: str) -> Optional[JobStatusView]:
        state = get_state(user_id)
        return state.jobs.get(job_id)

    async def get_ledger(self, user_id: str, document_id: str) -> Optional[LedgerView]:
        state = get_state(user_id)
        items = state.ledger_items.get(document_id, [])
        if not items:
            return None

        # Group items by kind
        items_by_kind: Dict[str, List[LedgerItemView]] = {}
        for item in items:
            items_by_kind.setdefault(item.kind, []).append(item)

        # Define display order
        kinds_order = [
            "objective", "research_question", "hypothesis", "design",
            "sampling", "sample_size", "instrument", "analysis_method",
            "finding", "claim", "recommendation", "theory", "limitation"
        ]

        # Get spine from state
        spine = getattr(state, 'spine', None)
        if spine is None:
            # Fallback spine
            spine = SpineView(
                research_questions=[],
                objectives=[],
                design="",
                sampling="",
                key_findings=[],
                conclusions=[],
                recommendations=[],
                theories=[],
                limitations=[],
                token_count=0,
            )

        return LedgerView(
            document_id=document_id,
            spine=spine,
            items_by_kind=items_by_kind,
            kinds_order=kinds_order,
        )


class DemoAnalysisService:
    """Demo implementation of AnalysisService - simulates job progress over time."""

    async def run_audit(self, job_id: str) -> None:
        # In demo mode, the job progress is simulated by the progress page
        # based on elapsed time. This method is not actually called.
        pass


class DemoReportService:
    """Demo implementation of ReportService using in-memory state."""

    async def get_report(self, user_id: str, document_id: str, filters: Dict[str, str]) -> ReportView:
        state = get_state(user_id)
        findings = state.findings.get(document_id, [])

        # Apply filters
        category_filter = filters.get("category", "")
        severity_filter = filters.get("severity", "")
        status_filter = filters.get("status", "")

        filtered = findings
        if category_filter:
            filtered = [f for f in filtered if f.category == category_filter]
        if severity_filter:
            filtered = [f for f in filtered if f.severity == severity_filter]
        if status_filter:
            filtered = [f for f in filtered if f.status == status_filter]

        # Compute summary
        high = sum(1 for f in findings if f.severity == "high" and f.status == "open")
        medium = sum(1 for f in findings if f.severity == "medium" and f.status == "open")
        low = sum(1 for f in findings if f.severity == "low" and f.status == "open")

        reasons = []
        if high:
            reasons.append(f"{high} high-severity issue{'s' if high != 1 else ''} open")
        if medium:
            reasons.append(f"{medium} medium-severity issue{'s' if medium != 1 else ''} open")
        if low:
            reasons.append(f"{low} low-severity issue{'s' if low != 1 else ''} open")

        return ReportView(
            document_id=document_id,
            summary={"high": high, "medium": medium, "low": low, "reasons": reasons},
            findings=filtered,
            filters=filters,
            is_preliminary=False,
        )

    async def update_finding_status(self, user_id: str, finding_id: str, status: str, note: Optional[str]) -> FindingView:
        state = get_state(user_id)
        # Find the finding across all documents
        for doc_findings in state.findings.values():
            for finding in doc_findings:
                if finding.id == finding_id:
                    finding.status = status
                    finding.user_note = note
                    state.finding_status[finding_id] = status
                    state.finding_notes[finding_id] = note or ""
                    return finding
        raise ValueError(f"Finding {finding_id} not found")


class DemoCompareService:
    """Demo implementation of CompareService."""

    async def compare_versions(self, user_id: str, project_id: str, from_version: int, to_version: int) -> CompareView:
        state = get_state(user_id)
        # Find documents for these versions
        from_doc = next((d for d in state.documents.values() if d.project_id == project_id and d.version_no == from_version), None)
        to_doc = next((d for d in state.documents.values() if d.project_id == project_id and d.version_no == to_version), None)

        if not from_doc or not to_doc:
            raise ValueError("Version not found")

        from_findings = state.findings.get(from_doc.id, [])
        to_findings = state.findings.get(to_doc.id, [])

        # Simple comparison by fingerprint
        from_fingerprints = {f.fingerprint: f for f in from_findings}
        to_fingerprints = {f.fingerprint: f for f in to_findings}

        new_findings = [f for fp, f in to_fingerprints.items() if fp not in from_fingerprints]
        persisting_findings = [f for fp, f in to_fingerprints.items() if fp in from_fingerprints]
        resolved_findings = [f for fp, f in from_fingerprints.items() if fp not in to_fingerprints]

        return CompareView(
            project_id=project_id,
            from_version=from_version,
            to_version=to_version,
            new_findings=new_findings,
            persisting_findings=persisting_findings,
            resolved_findings=resolved_findings,
        )


class DemoVivaService:
    """Demo implementation of VivaService - no practice questions until real data exists."""

    async def get_viva(self, user_id: str, document_id: str):
        from app.schemas import VivaView
        return VivaView(document_id=document_id, questions=[])


class DemoQuotaService:
    """Demo implementation of QuotaService - always allows."""

    async def check_quota(self, user_id: str) -> bool:
        return True

    async def consume_quota(self, user_id: str) -> None:
        pass


class DemoRetentionService:
    """Demo implementation of RetentionService."""

    async def run_retention(self) -> int:
        return 0


# Export the classes for the factory
DemoProjectService = DemoProjectService
DemoDocumentService = DemoDocumentService
DemoAnalysisService = DemoAnalysisService
DemoReportService = DemoReportService
DemoCompareService = DemoCompareService
DemoQuotaService = DemoQuotaService
DemoRetentionService = DemoRetentionService
