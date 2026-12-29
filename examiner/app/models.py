"""
SQLAlchemy models for the Examiner MVP.

This module defines all 14 database tables as specified in the Workplan §5.
Models use SQLAlchemy 2.x declarative style with Mapped annotations.

Key design decisions:
- All foreign keys have explicit indexes for query performance
- Cascading deletes: Project → Documents → Sections/Ledger/Findings/Jobs
- Finding fingerprint enables cross-version tracking (new/persisting/resolved)
- Stage cache keyed by (stage_name, stage_version, input_hash, prompt_version, model)
- LLM calls table never stores prompts, document text, or model output (only metadata)
"""

from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import (
    String, Text, Integer, DateTime, ForeignKey, Enum, Index, UniqueConstraint,
    CheckConstraint, func, JSON, Boolean, LargeBinary
)
from sqlalchemy.dialects.sqlite import BLOB
from sqlalchemy.orm import Mapped, mapped_column, relationship, declarative_mixin

from app.db import Base


def _utcnow() -> datetime:
    """Naive UTC with microseconds: consistent text format for SQLite timestamp comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ProjectLevel(PyEnum):
    """Dissertation level: Diploma, BSc, MSc or PhD."""
    DIPLOMA = "Diploma"
    BSC = "BSc"
    MSC = "MSc"
    PHD = "PhD"


class DocumentStatus(PyEnum):
    """Document processing status."""
    UPLOADED = "uploaded"
    PARSING = "parsing"
    OUTLINE_READY = "outline_ready"
    ANALYSING = "analysing"
    READY = "ready"
    FAILED = "failed"


class JobStatus(PyEnum):
    """Background job status."""
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class JobType(PyEnum):
    """Type of background job."""
    AUDIT = "audit"
    RETENTION = "retention"


class FindingSeverity(PyEnum):
    """Finding severity bands."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FindingStatus(PyEnum):
    """User-facing finding status."""
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISPUTED = "disputed"
    DISMISSED = "dismissed"


class FindingCategory(PyEnum):
    """Finding category for grouping in reports."""
    STRUCTURE = "structure"
    ARGUMENT = "argument"
    EVIDENCE = "evidence"
    METHODOLOGY = "methodology"
    REFERENCING = "referencing"
    CONSISTENCY = "consistency"
    PRESENTATION = "presentation"


class LedgerKind(PyEnum):
    """Ledger item kinds (stable labels)."""
    OBJECTIVE = "objective"
    RESEARCH_QUESTION = "research_question"
    HYPOTHESIS = "hypothesis"
    DESIGN = "design"
    SAMPLING = "sampling"
    SAMPLE_SIZE = "sample_size"
    INSTRUMENT = "instrument"
    ANALYSIS_METHOD = "analysis_method"
    FINDING = "finding"
    CLAIM = "claim"
    RECOMMENDATION = "recommendation"
    THEORY = "theory"
    LIMITATION = "limitation"


class LedgerRelation(PyEnum):
    """Relations between ledger items."""
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    REFERENCES = "references"
    DERIVES_FROM = "derives_from"


class User(Base):
    """User account (minimal; real auth in B6)."""
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    projects: Mapped[List["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    documents: Mapped[List["Document"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    jobs: Mapped[List["Job"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    findings: Mapped[List["Finding"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    audit_logs: Mapped[List["AuditLog"]] = relationship(back_populates="actor", cascade="all, delete-orphan")


class Project(Base):
    """Dissertation project owned by a user."""
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    level: Mapped[ProjectLevel] = mapped_column(Enum(ProjectLevel), nullable=False)
    discipline: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    owner: Mapped["User"] = relationship(back_populates="projects")
    documents: Mapped[List["Document"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Document.version_no.desc()")

    __table_args__ = (
        Index("ix_projects_owner_created", "owner_id", "created_at"),
    )


class Document(Base):
    """Uploaded dissertation document (one version per row)."""
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    storage_key: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)  # UUID filename in storage
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # SHA-256 of original file
    previous_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[DocumentStatus] = mapped_column(Enum(DocumentStatus), default=DocumentStatus.UPLOADED, nullable=False)
    images_not_analysed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    equations_not_analysed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    text_char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parse_error_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # why parsing failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationships
    project: Mapped["Project"] = relationship(back_populates="documents")
    owner: Mapped["User"] = relationship(back_populates="documents")
    sections: Mapped[List["Section"]] = relationship(back_populates="document", cascade="all, delete-orphan", order_by="Section.order")
    ledger_items: Mapped[List["LedgerItem"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    findings: Mapped[List["Finding"]] = relationship(back_populates="document", cascade="all, delete-orphan", foreign_keys="Finding.document_id")
    jobs: Mapped[List["Job"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    reference_entries: Mapped[List["ReferenceEntry"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    previous_version: Mapped[Optional["Document"]] = relationship(remote_side=[id], backref="next_version")

    __table_args__ = (
        UniqueConstraint("project_id", "version_no", name="uq_project_version"),
        Index("ix_documents_project_status", "project_id", "status"),
        Index("ix_documents_owner_created", "owner_id", "created_at"),
    )


class Section(Base):
    """Document section/chapter from heading structure."""
    __tablename__ = "sections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("sections.id", ondelete="CASCADE"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)  # chapter, section, subsection, etc.
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # SHA-256 of normalised text
    stable_key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)  # e.g. "ch1", "ch1.2", "appendix-a"
    page_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    page_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="sections")
    parent: Mapped[Optional["Section"]] = relationship(remote_side=[id], backref="children")
    ledger_items: Mapped[List["LedgerItem"]] = relationship(back_populates="section", cascade="all, delete-orphan")
    citations: Mapped[List["Citation"]] = relationship(back_populates="section", cascade="all, delete-orphan")
    finding_evidence: Mapped[List["Finding"]] = relationship(back_populates="evidence_sections", secondary="finding_evidence", viewonly=True)

    __table_args__ = (
        UniqueConstraint("document_id", "stable_key", name="uq_document_stable_key"),
        Index("ix_sections_document_order", "document_id", "order"),
    )


class LedgerItem(Base):
    """Extracted ledger item with stable label and normalised value."""
    __tablename__ = "ledger_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    section_id: Mapped[str] = mapped_column(String(36), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[LedgerKind] = mapped_column(Enum(LedgerKind), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "Objective 2", "RQ1"
    text: Mapped[str] = mapped_column(Text, nullable=False)  # Original extracted text
    normalised_value: Mapped[str] = mapped_column(Text, nullable=False)  # Normalised for comparison
    canonical_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Canonical form after cross-version linking
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # Hash of source text span
    extractor_version: Mapped[str] = mapped_column(String(20), nullable=False)  # Prompt version + model
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="ledger_items")
    section: Mapped["Section"] = relationship(back_populates="ledger_items")
    outgoing_links: Mapped[List["LedgerLink"]] = relationship(foreign_keys="LedgerLink.from_item_id", back_populates="from_item", cascade="all, delete-orphan")
    incoming_links: Mapped[List["LedgerLink"]] = relationship(foreign_keys="LedgerLink.to_item_id", back_populates="to_item", cascade="all, delete-orphan")
    finding_dependencies: Mapped[List["FindingDependency"]] = relationship(back_populates="ledger_item", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_ledger_document_kind", "document_id", "kind"),
        Index("ix_ledger_document_label", "document_id", "label"),
    )


class LedgerLink(Base):
    """Directed link between ledger items with relation type and confidence."""
    __tablename__ = "ledger_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    from_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("ledger_items.id", ondelete="CASCADE"), nullable=False, index=True)
    to_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("ledger_items.id", ondelete="CASCADE"), nullable=False, index=True)
    relation: Mapped[LedgerRelation] = mapped_column(Enum(LedgerRelation), nullable=False)
    confidence: Mapped[float] = mapped_column(nullable=False)  # 0.0 to 1.0
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    from_item: Mapped["LedgerItem"] = relationship(foreign_keys=[from_item_id], back_populates="outgoing_links")
    to_item: Mapped["LedgerItem"] = relationship(foreign_keys=[to_item_id], back_populates="incoming_links")

    __table_args__ = (
        UniqueConstraint("from_item_id", "to_item_id", "relation", name="uq_ledger_link"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_confidence_range"),
    )


class ReferenceEntry(Base):
    """Parsed reference list entry."""
    __tablename__ = "reference_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_authors: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    parsed_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    parsed_title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parsed_venue: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    parsed_doi: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="reference_entries")
    citations: Mapped[List["Citation"]] = relationship(back_populates="reference_entry", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_reference_document_year", "document_id", "parsed_year"),
    )


class Citation(Base):
    """In-text citation linked to a reference entry and section."""
    __tablename__ = "citations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    section_id: Mapped[str] = mapped_column(String(36), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True)
    reference_entry_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("reference_entries.id", ondelete="SET NULL"), nullable=True, index=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)  # e.g. "(Smith, 2020)"
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # Character offset in section text
    matched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship()
    section: Mapped["Section"] = relationship(back_populates="citations")
    reference_entry: Mapped[Optional["ReferenceEntry"]] = relationship(back_populates="citations")

    __table_args__ = (
        Index("ix_citations_document_section", "document_id", "section_id"),
    )


class Finding(Base):
    """Audit finding with explanation, evidence quotes, and examiner question."""
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category: Mapped[FindingCategory] = mapped_column(Enum(FindingCategory), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # e.g. "objective_not_analysed"
    severity: Mapped[FindingSeverity] = mapped_column(Enum(FindingSeverity), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(nullable=False)  # 0.0 to 1.0
    status: Mapped[FindingStatus] = mapped_column(Enum(FindingStatus), default=FindingStatus.OPEN, nullable=False, index=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[List[dict]] = mapped_column(JSON, nullable=False)  # [{"section_id": "...", "quote": "..."}]
    examiner_question: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(50), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256(type + sorted quotes)
    first_seen_document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    resolved_in_document_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    user_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="findings", foreign_keys=[document_id])
    owner: Mapped["User"] = relationship(back_populates="findings")
    first_seen_document: Mapped["Document"] = relationship(foreign_keys=[first_seen_document_id])
    resolved_in_document: Mapped[Optional["Document"]] = relationship(foreign_keys=[resolved_in_document_id])
    dependencies: Mapped[List["FindingDependency"]] = relationship(back_populates="finding", cascade="all, delete-orphan")
    evidence_sections: Mapped[List["Section"]] = relationship(secondary="finding_evidence", back_populates="finding_evidence", viewonly=True)

    __table_args__ = (
        Index("ix_findings_document_status", "document_id", "status"),
        Index("ix_findings_document_severity", "document_id", "severity"),
        Index("ix_findings_fingerprint", "fingerprint"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_finding_confidence_range"),
    )


# Association table for finding evidence (many-to-many with extra quote field)
class FindingEvidence(Base):
    """Association table linking findings to sections with verbatim quotes."""
    __tablename__ = "finding_evidence"

    finding_id: Mapped[str] = mapped_column(String(36), ForeignKey("findings.id", ondelete="CASCADE"), primary_key=True)
    section_id: Mapped[str] = mapped_column(String(36), ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True)
    quote: Mapped[str] = mapped_column(Text, nullable=False)


class FindingDependency(Base):
    """Links a finding to the ledger items it depends on (for invalidation)."""
    __tablename__ = "finding_dependencies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    finding_id: Mapped[str] = mapped_column(String(36), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True)
    ledger_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("ledger_items.id", ondelete="CASCADE"), nullable=False, index=True)
    indexed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    finding: Mapped["Finding"] = relationship(back_populates="dependencies")
    ledger_item: Mapped["LedgerItem"] = relationship(back_populates="finding_dependencies")

    __table_args__ = (
        UniqueConstraint("finding_id", "ledger_item_id", name="uq_finding_dependency"),
    )


class VivaQuestion(Base):
    """A grounded practice/defense question for the Viva Prep page - never a Finding: no verdict, no
    severity, no status. Just a question anchored to the student's own words."""
    __tablename__ = "viva_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(30), nullable=False)  # "objective_addressed" | "ledger_item"
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=20)  # lower sorts first
    question: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[List[dict]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)


class Job(Base):
    """Background job for audit pipeline."""
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    type: Mapped[JobType] = mapped_column(Enum(JobType), nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.QUEUED, nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    queued_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    locked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # Hash of inputs for idempotency
    stage_progress: Mapped[dict] = mapped_column(JSON, nullable=False)  # {"stage_name": "completed|running|failed", ...}
    section_progress_current: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    section_progress_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    document: Mapped["Document"] = relationship(back_populates="jobs")
    owner: Mapped["User"] = relationship(back_populates="jobs")
    llm_calls: Mapped[List["LLMCall"]] = relationship(back_populates="job", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_jobs_owner_status", "owner_id", "status"),
        Index("ix_jobs_document_status", "document_id", "status"),
        Index("ix_jobs_queued_at", "queued_at"),
    )


class StageCache(Base):
    """Cache for idempotent pipeline stages."""
    __tablename__ = "stage_cache"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    cache_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)  # stage_name:v:input_hash:prompt_version:model
    stage_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    stage_version: Mapped[str] = mapped_column(String(20), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(50), nullable=False)
    output: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    last_accessed: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_stage_cache_stage_input", "stage_name", "input_hash"),
    )


class LLMCall(Base):
    """Record of every LLM call for cost accounting and debugging."""
    __tablename__ = "llm_calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(50), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)  # small, mid, large
    model: Mapped[str] = mapped_column(String(50), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[float] = mapped_column(default=0.0, nullable=False)  # Zero for local models
    success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    error_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    # Relationships
    job: Mapped["Job"] = relationship(back_populates="llm_calls")

    __table_args__ = (
        Index("ix_llm_calls_job_stage", "job_id", "stage"),
        Index("ix_llm_calls_created", "created_at"),
    )


class UploadEvent(Base):
    """One row per successful document upload. Never deleted, even when the document it
    represents is later replaced — this is what the daily upload quota counts, so replacing
    or deleting a document can never be used to dodge the limit."""
    __tablename__ = "upload_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False, index=True)


class AuditEvent(Base):
    """One row per audit run started (the "Analyse" button). Never deleted - this is what the
    daily audit quota counts."""
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False, index=True)


class AuditLog(Base):
    """Immutable audit log for security-relevant actions."""
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    actor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # e.g. "project.create", "finding.dismiss"
    object_type: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "project", "finding"
    object_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # Additional context (no secrets)

    # Relationships
    actor: Mapped["User"] = relationship(back_populates="audit_logs")

    __table_args__ = (
        Index("ix_audit_logs_actor_time", "actor_id", "timestamp"),
        Index("ix_audit_logs_object", "object_type", "object_id"),
    )
