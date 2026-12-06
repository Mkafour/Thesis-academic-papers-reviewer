"""
Real database-backed document service.

Uses DocumentRepository for all data access with ownership enforcement.
"""

from typing import List, Optional, Dict, Any
from datetime import datetime

from sqlalchemy.orm import Session

from app.services.contracts import DocumentService
from app.schemas import (
    DocumentView, SectionView, OutlineView, LedgerView,
    LedgerItemView, SpineView, JobStatusView
)
from app.repositories.documents import DocumentRepository
from app.models import Document, Section, DocumentStatus, LedgerItem, Finding, Job, JobStatus, JobType


class RealDocumentService(DocumentService):
    """Real database-backed document service."""

    def __init__(self, db: Session, user_id: str):
        self.db = db
        self.user_id = user_id
        self.repo = DocumentRepository(db, user_id)

    async def list_documents(self, project_id: str) -> List[DocumentView]:
        documents = self.repo.list_by_project(project_id)
        return [self._to_document_view(d) for d in documents]

    async def get_document(self, document_id: str) -> Optional[DocumentView]:
        doc = self.repo.get(document_id)
        if not doc:
            return None
        return self._to_document_view(doc)

    async def create_document(self, project_id: str, file_name: str) -> DocumentView:
        # Get next version number
        version_no = self.repo.get_next_version_no(project_id)

        doc = Document(
            project_id=project_id,
            version_no=version_no,
            status=DocumentStatus.UPLOADED,
            original_filename=file_name,
            owner_id=self.user_id,
        )
        self.db.add(doc)
        self.db.flush()
        return self._to_document_view(doc)

    async def get_outline(self, document_id: str) -> List[SectionView]:
        sections = self.repo.get_sections(document_id)
        return [self._to_section_view(s) for s in sections]

    async def update_outline(self, document_id: str, sections: List[Dict[str, Any]]) -> List[SectionView]:
        # In real implementation, this would update section titles in the database
        # For now, return current outline
        return await self.get_outline(document_id)

    async def start_analysis(self, document_id: str) -> JobStatusView:
        doc = self.repo.get(document_id)
        if not doc:
            raise ValueError("Document not found")

        # Check for existing active job
        active_job = self.repo.get_active_job(document_id)
        if active_job:
            return self._to_job_status_view(active_job)

        # Create new audit job
        job = Job(
            document_id=document_id,
            type=JobType.AUDIT,
            status=JobStatus.QUEUED,
            stage="Queued",
            stage_progress={},
            owner_id=self.user_id,
        )
        self.db.add(job)
        self.db.flush()

        # Update document status
        doc.status = DocumentStatus.PROCESSING
        self.db.flush()

        return self._to_job_status_view(job)

    async def get_job_status(self, job_id: str) -> Optional[JobStatusView]:
        job = self.db.get(Job, job_id)
        if not job or job.owner_id != self.user_id:
            return None
        return self._to_job_status_view(job)

    async def get_ledger(self, document_id: str) -> Optional[LedgerView]:
        doc = self.repo.get_with_sections_and_ledger(document_id)
        if not doc:
            return None

        # Build spine from ledger items
        spine = self._build_spine(doc.ledger_items)

        # Group items by kind
        items_by_kind: Dict[str, List[LedgerItemView]] = {}
        for item in doc.ledger_items:
            items_by_kind.setdefault(item.kind.value, []).append(self._to_ledger_item_view(item))

        kinds_order = [
            "objective", "research_question", "hypothesis", "design",
            "sampling", "sample_size", "instrument", "analysis_method",
            "finding", "claim", "recommendation", "theory", "limitation"
        ]

        return LedgerView(
            document_id=document_id,
            spine=spine,
            items_by_kind=items_by_kind,
            kinds_order=kinds_order,
        )

    def _to_document_view(self, doc: Document) -> DocumentView:
        return DocumentView(
            id=doc.id,
            project_id=doc.project_id,
            version_no=doc.version_no,
            status=doc.status.value if doc.status else "unknown",
            images_not_analysed=doc.images_not_analysed or 0,
            equations_not_analysed=doc.equations_not_analysed or 0,
            text_char_count=doc.text_char_count or 0,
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
            has_text=bool(section.text_content),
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

    def _build_spine(self, ledger_items: List[LedgerItem]) -> SpineView:
        spine = SpineView()
        for item in ledger_items:
            kind = item.kind.value
            if kind == "objective":
                spine.objectives.append(item.normalised_value)
            elif kind == "research_question":
                spine.research_questions.append(item.normalised_value)
            elif kind == "hypothesis":
                spine.hypotheses.append(item.normalised_value)
            elif kind == "design":
                spine.design = item.normalised_value
            elif kind == "sampling":
                spine.sampling = item.normalised_value
            elif kind == "sample_size":
                spine.sample_size = item.normalised_value
            elif kind == "analysis_method":
                spine.analysis_method = item.normalised_value
            elif kind == "finding":
                spine.key_findings.append(item.normalised_value)
            elif kind == "claim":
                spine.key_claims.append(item.normalised_value)
            elif kind == "recommendation":
                spine.recommendations.append(item.normalised_value)
            elif kind == "theory":
                spine.theories.append(item.normalised_value)
            elif kind == "limitation":
                spine.limitations.append(item.normalised_value)
        return spine

    def _to_job_status_view(self, job: Job) -> JobStatusView:
        return JobStatusView(
            id=job.id,
            status=job.status.value if job.status else "unknown",
            stage=job.stage,
            stage_progress=job.stage_progress or {},
            section_progress_current=job.section_progress_current or 0,
            section_progress_total=job.section_progress_total or 0,
            queue_position=None,  # Would need separate query
            estimated_wait_seconds=None,
            error_code=job.error_code,
        )
