"""
Real DocumentService implementation using database repositories.

Implements the DocumentService protocol from app.services.contracts.
Handles upload, outline, ledger, and analysis operations.
"""

from typing import List, Optional, Dict, Any
from uuid import uuid4
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Document, Section, DocumentStatus, LedgerItem, LedgerKind, Finding, Job, JobStatus, JobType
from app.schemas import (
    DocumentView, SectionView, OutlineView, LedgerView, LedgerItemView,
    SpineView, JobStatusView, AnalyzeRequest
)
from app.services.contracts import DocumentService
from app.repositories.documents import DocumentRepository
from app.repositories.jobs import JobRepository
from app.repositories.findings import FindingRepository
from app.config import settings


class RealDocumentService(DocumentService):
    """Real database-backed document service."""

    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id
        self.documents = DocumentRepository(db, user_id)
        self.jobs = JobRepository(db, user_id)
        self.findings = FindingRepository(db, user_id)

    def get_document(self, document_id: str) -> Optional[DocumentView]:
        """Get document with basic info."""
        doc = self.documents.get(document_id)
        if not doc:
            return None
        return self._to_document_view(doc)

    def get_outline(self, document_id: str) -> Optional[OutlineView]:
        """Get document outline (sections hierarchy)."""
        doc = self.documents.get_with_sections(document_id)
        if not doc:
            return None

        sections = [self._to_section_view(s) for s in doc.sections]
        return OutlineView(
            document_id=doc.id,
            document_title=doc.project.title if doc.project else "Unknown",
            sections=sections,
        )

    def update_outline(self, document_id: str, corrections: List[Dict[str, Any]]) -> Optional[OutlineView]:
        """Apply user corrections to section titles/levels (demo: not persisted)."""
        # In real implementation, this would update section titles/kinds
        # For now, return current outline
        return self.get_outline(document_id)

    def get_ledger(self, document_id: str) -> Optional[LedgerView]:
        """Get extracted ledger items grouped by kind with spine."""
        doc = self.documents.get_with_sections_and_ledger(document_id)
        if not doc:
            return None

        # Group ledger items by kind
        items_by_kind: Dict[str, List[LedgerItemView]] = {}
        for item in doc.ledger_items:
            kind = item.kind.value
            if kind not in items_by_kind:
                items_by_kind[kind] = []
            items_by_kind[kind].append(self._to_ledger_item_view(item))

        # Build spine (compact summary from ledger)
        spine = self._build_spine(doc.ledger_items)

        return LedgerView(
            document_id=doc.id,
            spine=spine,
            items_by_kind=items_by_kind,
        )

    def analyze(self, document_id: str, request: AnalyzeRequest) -> Optional[JobStatusView]:
        """Start an audit analysis job."""
        doc = self.documents.get(document_id)
        if not doc:
            return None

        # Check quota and capacity
        if not self._check_quota_and_capacity():
            return None  # Caller should handle capacity error

        # Create job
        input_hash = f"{doc.file_hash}:{request.prompt_version or 'v1'}"
        job = self.jobs.create_audit_job(document_id, input_hash)
        self.db.commit()

        return self._to_job_status_view(job)

    def get_progress(self, document_id: str) -> Optional[JobStatusView]:
        """Get the active job for a document."""
        job = self.documents.get_active_job(document_id)
        if not job:
            return None
        return self._to_job_status_view(job)

    def get_job_status(self, job_id: str) -> Optional[JobStatusView]:
        """Get job status by ID (owner-only)."""
        job = self.jobs.get_by_id_unchecked(job_id)
        if not job or job.owner_id != self.user_id:
            return None
        return self._to_job_status_view(job)

    def get_report(self, document_id: str) -> Optional[Dict[str, Any]]:
        """Get findings report for a document."""
        doc = self.documents.get_with_findings(document_id)
        if not doc:
            return None

        findings = doc.findings
        summary = self.findings.get_summary_counts(document_id)

        return {
            "document_id": doc.id,
            "summary": summary,
            "findings": [self._to_finding_dict(f) for f in findings],
        }

    def _check_quota_and_capacity(self) -> bool:
        """Check daily quota and system capacity."""
        # Daily audit quota
        from app.models import Job, JobType, JobStatus
        from sqlalchemy import select, func
        from datetime import date

        today = date.today()
        stmt = select(func.count(Job.id)).where(
            Job.owner_id == self.user_id,
            Job.type == JobType.AUDIT,
            func.date(Job.queued_at) == today
        )
        daily_count = self.db.execute(stmt).scalar_one()
        if daily_count >= settings.DAILY_AUDIT_QUOTA:
            return False

        # Max active jobs per user
        active_count = self.documents.count_active_jobs_for_user()
        if active_count >= settings.MAX_ACTIVE_JOBS_PER_USER:
            return False

        # System queue length
        queued_count = self.documents.count_queued_jobs_systemwide()
        if queued_count >= settings.MAX_QUEUE_LENGTH:
            return False

        return True

    def _build_spine(self, ledger_items: List[LedgerItem]) -> SpineView:
        """Build spine summary from ledger items."""
        # Group by kind for spine
        objectives = [i for i in ledger_items if i.kind == LedgerKind.OBJECTIVE]
        research_questions = [i for i in ledger_items if i.kind == LedgerKind.RESEARCH_QUESTION]
        hypotheses = [i for i in ledger_items if i.kind == LedgerKind.HYPOTHESIS]
        design = [i for i in ledger_items if i.kind == LedgerKind.DESIGN]
        sampling = [i for i in ledger_items if i.kind == LedgerKind.SAMPLING]
        sample_size = [i for i in ledger_items if i.kind == LedgerKind.SAMPLE_SIZE]
        analysis_method = [i for i in ledger_items if i.kind == LedgerKind.ANALYSIS_METHOD]
        findings = [i for i in ledger_items if i.kind == LedgerKind.FINDING]
        claims = [i for i in ledger_items if i.kind == LedgerKind.CLAIM]
        recommendations = [i for i in ledger_items if i.kind == LedgerKind.RECOMMENDATION]
        theories = [i for i in ledger_items if i.kind == LedgerKind.THEORY]
        limitations = [i for i in ledger_items if i.kind == LedgerKind.LIMITATION]

        return SpineView(
            objectives=[i.normalised_value for i in objectives],
            research_questions=[i.normalised_value for i in research_questions],
            hypotheses=[i.normalised_value for i in hypotheses],
            design=design[0].normalised_value if design else None,
            sampling=sampling[0].normalised_value if sampling else None,
            sample_size=sample_size[0].normalised_value if sample_size else None,
            analysis_method=analysis_method[0].normalised_value if analysis_method else None,
            key_findings=[i.normalised_value for i in findings[:5]],
            key_claims=[i.normalised_value for i in claims[:5]],
            recommendations=[i.normalised_value for i in recommendations[:3]],
            theories=[i.normalised_value for i in theories[:3]],
            limitations=[i.normalised_value for i in limitations[:3]],
        )

    def _to_document_view(self, doc: Document) -> DocumentView:
        return DocumentView(
            id=doc.id,
            project_id=doc.project_id,
            version_no=doc.version_no,
            status=doc.status.value,
            images_not_analysed=doc.images_not_analysed,
            equations_not_analysed=doc.equations_not_analysed,
            text_char_count=doc.text_char_count,
            created_at=doc.created_at,
            completed_at=doc.completed_at,
        )

    def _to_section_view(self, section: Section) -> SectionView:
        return SectionView(
            id=section.id,
            parent_id=section.parent_id,
            kind=section.kind,
            title=section.title,
            order=section.order,
            stable_key=section.stable_key,
            page_start=section.page_start,
            page_end=section.page_end,
            has_text=bool(section.text.strip()),
        )

    def _to_ledger_item_view(self, item: LedgerItem) -> LedgerItemView:
        return LedgerItemView(
            id=item.id,
            kind=item.kind.value,
            label=item.label,
            normalised_value=item.normalised_value,
            section_id=item.section_id,
            extractor_version=item.extractor_version,
        )

    def _to_job_status_view(self, job: Job) -> JobStatusView:
        # Calculate queue position if queued
        queue_position = None
        estimated_wait = None
        if job.status == JobStatus.QUEUED:
            queue_position = self.jobs.get_queue_position(job.id)
            if queue_position:
                estimated_wait = queue_position * 60  # Rough estimate: 1 min per job

        return JobStatusView(
            id=job.id,
            status=job.status.value,
            stage_progress=job.stage_progress or {},
            section_progress_current=job.section_progress_current,
            section_progress_total=job.section_progress_total,
            queue_position=queue_position,
            estimated_wait_seconds=estimated_wait,
            error_code=job.error_code,
        )

    def _to_finding_dict(self, finding: Finding) -> Dict[str, Any]:
        return {
            "id": finding.id,
            "category": finding.category.value,
            "type": finding.type,
            "severity": finding.severity.value,
            "confidence": finding.confidence,
            "status": finding.status.value,
            "explanation": finding.explanation,
            "evidence": finding.evidence,
            "examiner_question": finding.examiner_question,
            "user_note": finding.user_note,
        }
