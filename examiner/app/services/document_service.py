"""
Real database-backed document service (B1).

Matches the DocumentService contract (user_id on every call). Every query goes through
DocumentRepository, which filters by owner_id, so another user's document looks missing.
Each call opens its own session and commits its own writes.

B1 scope: document records, outline, job creation, ledger read. Real upload (storage_key,
file_hash), parsing and the worker arrive in B2; until then storage_key is a placeholder UUID
and file_hash is 64 zeros.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import Document, DocumentStatus, Job, JobStatus, JobType, LedgerItem, Section
from app.repositories.documents import DocumentRepository
from app.repositories.projects import ProjectRepository
from app.schemas import DocumentView, JobStatusView, LedgerItemView, LedgerView, SectionView, SpineView

SessionFactory = Callable[[], Session]

LEDGER_KINDS_ORDER = [
    "objective", "research_question", "hypothesis", "design", "sampling", "sample_size",
    "instrument", "analysis_method", "finding", "claim", "recommendation", "theory", "limitation",
]
PLACEHOLDER_HASH = "0" * 64


class RealDocumentService:
    def __init__(self, session_factory: SessionFactory):
        self._session_factory = session_factory

    async def list_documents(self, user_id: str, project_id: str) -> List[DocumentView]:
        with self._session_factory() as db:
            docs = DocumentRepository(db, user_id).list_by_project(project_id)
            return [self._document_view(d) for d in docs]

    async def get_document(self, user_id: str, document_id: str) -> Optional[DocumentView]:
        with self._session_factory() as db:
            doc = DocumentRepository(db, user_id).get(document_id)
            return self._document_view(doc) if doc else None

    async def create_document(self, user_id: str, project_id: str, file_name: str,
        storage_key: str | None = None, file_hash: str | None = None) -> DocumentView:
        with self._session_factory() as db:
            if ProjectRepository(db, user_id).get(project_id) is None:
                raise LookupError("Project not found")
            from datetime import datetime, timezone
            from sqlalchemy import func, select
            from app.config import settings
            from app.services.errors import QuotaExceeded
            from app.models import UploadEvent
            day_start = datetime.now(timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
            uploaded_today = db.scalar(select(func.count()).select_from(UploadEvent).where(
                UploadEvent.owner_id == user_id, UploadEvent.created_at >= day_start)) or 0
            if uploaded_today >= settings.DAILY_UPLOAD_QUOTA:
                raise QuotaExceeded(f"Daily upload limit reached ({settings.DAILY_UPLOAD_QUOTA}). Try again tomorrow.")
            repo = DocumentRepository(db, user_id)
            previous = repo.get_latest_version(project_id)
            doc = Document(
                project_id=project_id,
                owner_id=user_id,
                version_no=repo.get_next_version_no(project_id),
                file_name=file_name[:255],
                storage_key=storage_key or str(uuid4()),
                file_hash=file_hash or PLACEHOLDER_HASH,
                previous_version_id=previous.id if previous else None,
                status=DocumentStatus.UPLOADED,
            )
            db.add(doc)
            db.add(UploadEvent(owner_id=user_id))  # counted toward the daily quota forever, even once a version is evicted
            db.commit()
            db.refresh(doc)
            return self._document_view(doc)

    async def get_outline(self, user_id: str, document_id: str) -> List[SectionView]:
        with self._session_factory() as db:
            sections = DocumentRepository(db, user_id).get_sections(document_id)
            return [self._section_view(s) for s in sections]

    async def update_outline(self, user_id: str, document_id: str, sections: List[Dict[str, Any]]) -> List[SectionView]:
        """Apply title corrections only. Section structure and keys never change here."""
        with self._session_factory() as db:
            repo = DocumentRepository(db, user_id)
            for correction in sections:
                title = str(correction.get("title", "")).strip()
                section = repo.get_section(document_id, str(correction.get("id", "")))
                if section is not None and title:
                    section.title = title[:500]
            db.commit()
            return [self._section_view(s) for s in repo.get_sections(document_id)]

    async def start_analysis(self, user_id: str, document_id: str) -> JobStatusView:
        with self._session_factory() as db:
            repo = DocumentRepository(db, user_id)
            doc = repo.get(document_id)
            if doc is None:
                raise LookupError("Document not found")

            job = repo.get_active_job(document_id)  # one active audit per document
            if job is None:
                if doc.status != DocumentStatus.OUTLINE_READY:
                    from app.services.errors import NotReady
                    reasons = {
                        DocumentStatus.UPLOADED: "This document is still being read. Try again in a moment.",
                        DocumentStatus.PARSING: "This document is still being read. Try again in a moment.",
                        DocumentStatus.FAILED: "This document could not be read, so it cannot be audited. Upload a corrected version.",
                        DocumentStatus.READY: "This document has already been audited.",
                    }
                    raise NotReady(reasons.get(doc.status, "This document is not ready for analysis."))
                job = Job(
                    type=JobType.AUDIT,
                    document_id=document_id,
                    owner_id=user_id,
                    status=JobStatus.QUEUED,
                    input_hash=doc.file_hash,
                    stage_progress={},
                )
                db.add(job)
                doc.status = DocumentStatus.ANALYSING
                db.commit()
                db.refresh(job)
            return self._job_view(job, repo.get_queue_position(job.id))

    async def get_job_status(self, user_id: str, job_id: str) -> Optional[JobStatusView]:
        with self._session_factory() as db:
            job = db.get(Job, job_id)
            if job is None or job.owner_id != user_id:
                return None
            return self._job_view(job, DocumentRepository(db, user_id).get_queue_position(job.id))

    async def get_latest_job(self, user_id: str, document_id: str) -> Optional[JobStatusView]:
        with self._session_factory() as db:
            repo = DocumentRepository(db, user_id)
            job = repo.get_latest_job(document_id)
            return self._job_view(job, repo.get_queue_position(job.id)) if job else None

    async def get_ledger(self, user_id: str, document_id: str) -> Optional[LedgerView]:
        with self._session_factory() as db:
            doc = DocumentRepository(db, user_id).get_with_sections_and_ledger(document_id)
            if doc is None:
                return None
            titles = {sec.id: sec.title for sec in doc.sections}
            items_by_kind: Dict[str, List[LedgerItemView]] = {}
            for item in doc.ledger_items:
                items_by_kind.setdefault(item.kind.value, []).append(
                    self._ledger_item_view(item, titles.get(item.section_id, "")))
            return LedgerView(
                document_id=document_id,
                spine=self._build_spine(doc.ledger_items),
                items_by_kind=items_by_kind,
                kinds_order=LEDGER_KINDS_ORDER,
            )

    # ---- view mapping -------------------------------------------------

    @staticmethod
    def _document_view(doc: Document) -> DocumentView:
        return DocumentView(
            id=doc.id,
            project_id=doc.project_id,
            version_no=doc.version_no,
            status=doc.status.value,
            images_not_analysed=doc.images_not_analysed or 0,
            equations_not_analysed=doc.equations_not_analysed or 0,
            text_char_count=doc.text_char_count or 0,
            created_at=doc.created_at,
            completed_at=doc.completed_at,
            file_name=doc.file_name or "",
            parse_error_code=doc.parse_error_code,
        )

    @staticmethod
    def _section_view(section: Section) -> SectionView:
        return SectionView(
            id=section.id,
            parent_id=section.parent_id,
            kind=section.kind,
            title=section.title,
            order=section.order,
            stable_key=section.stable_key,
            page_start=section.page_start,
            page_end=section.page_end,
            has_text=bool(section.text and section.text.strip()),
        )

    @staticmethod
    def _ledger_item_view(item: LedgerItem, section_title: str = "") -> LedgerItemView:
        return LedgerItemView(
            id=item.id,
            kind=item.kind.value,
            label=item.label,
            text=item.text,
            normalised_value=item.normalised_value,
            section_id=item.section_id,
            section_title=section_title,
            extractor_version=item.extractor_version,
        )

    @staticmethod
    def _build_spine(items: List[LedgerItem]) -> SpineView:
        spine = SpineView()
        lists = {
            "objective": "objectives", "research_question": "research_questions",
            "hypothesis": "hypotheses", "finding": "key_findings", "claim": "key_claims",
            "recommendation": "recommendations", "theory": "theories", "limitation": "limitations",
        }
        singles = {"design": "design", "sampling": "sampling",
                   "sample_size": "sample_size", "analysis_method": "analysis_method"}
        for item in items:
            kind = item.kind.value
            if kind in lists:
                getattr(spine, lists[kind]).append(item.normalised_value)
            elif kind in singles:
                setattr(spine, singles[kind], item.normalised_value)
        return spine

    @staticmethod
    def _job_view(job: Job, queue_position: Optional[int]) -> JobStatusView:
        eta = None
        if job.status == JobStatus.RUNNING and job.started_at and job.section_progress_current:
            from app.pipeline.worker import utcnow
            elapsed = (utcnow() - job.started_at).total_seconds()
            remaining = max(job.section_progress_total - job.section_progress_current, 0)
            if elapsed > 0 and remaining > 0:
                eta = int((elapsed / job.section_progress_current) * remaining)
        return JobStatusView(
            id=job.id,
            document_id=job.document_id,
            status=job.status.value,
            stage_progress=job.stage_progress or {},
            section_progress_current=job.section_progress_current or 0,
            section_progress_total=job.section_progress_total or 0,
            queue_position=queue_position,
            estimated_wait_seconds=eta,
            error_code=job.error_code,
        )
