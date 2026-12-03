# Phase UI-1: Typed view models (Pydantic) for templates — never ORM objects
from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from datetime import datetime


class UserView(BaseModel):
    """Minimal user view for templates."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str


class ProjectView(BaseModel):
    """Project view for templates."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    level: str  # "MSc" | "PhD"
    discipline: str
    created_at: datetime
    document_count: int = 0


class DocumentView(BaseModel):
    """Document view for templates."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    version_no: int
    status: str  # "uploaded" | "processing" | "ready" | "failed"
    created_at: datetime
    file_name: str


class SectionView(BaseModel):
    """Section view for outline/templates."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    parent_id: Optional[int]
    kind: str  # "chapter" | "section" | "subsection"
    title: str
    order: int
    stable_key: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class JobStatusView(BaseModel):
    """Job status view for progress polling."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    type: str
    status: str  # "queued" | "running" | "completed" | "failed"
    stage: str
    stage_progress: dict
    attempts: int
    error_code: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class FindingView(BaseModel):
    """Finding view for report/templates."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    category: str
    type: str
    severity: str  # "high" | "medium" | "low"
    confidence: float
    status: str  # "open" | "acknowledged" | "disputed" | "dismissed"
    explanation: str
    evidence: List[dict]  # [{"section_id": int, "quote": str}]
    examiner_question: str
    prompt_version: str
    model: str
    fingerprint: str
    first_seen_document_id: int
    resolved_in_document_id: Optional[int] = None
    user_note: Optional[str] = None


class ReportView(BaseModel):
    """Report view with summary and findings."""
    model_config = ConfigDict(from_attributes=True)

    document_id: int
    summary: dict  # {"high": int, "medium": int, "low": int, "reasons": List[str]}
    findings: List[FindingView]
    filters: dict  # {"category": str, "severity": str, "status": str}
    is_preliminary: bool = False


class CompareView(BaseModel):
    """Version compare view."""
    model_config = ConfigDict(from_attributes=True)

    project_id: int
    from_version: int
    to_version: int
    new_findings: List[FindingView]
    persisting_findings: List[FindingView]
    resolved_findings: List[FindingView]


class DemoBannerView(BaseModel):
    """Demo banner view model."""
    model_config = ConfigDict(from_attributes=True)

    active: bool
    message: str = "Demo mode — data is fictional and not saved"


# ──────────────────────────────────────────────────────────────────────
# NEW: Ledger view models (UI-5)
# ──────────────────────────────────────────────────────────────────────

class LedgerItemView(BaseModel):
    """Single ledger item for the Ledger page."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    section_id: int
    kind: str  # objective, research_question, hypothesis, design, sampling, sample_size, instrument, analysis_method, finding, claim, recommendation, theory, limitation
    label: str  # stable label, e.g. "Objective 2", "RQ 1"
    text: str  # extracted text
    normalised_value: str  # normalised for comparison
    canonical_value: Optional[str] = None  # canonical form if normalised differs
    source_hash: str  # hash of source text for verification
    extractor_version: str


class SpineView(BaseModel):
    """The 'spine' — compact summary assembled from ledger."""
    model_config = ConfigDict(from_attributes=True)

    research_questions: List[str]
    objectives: List[str]
    design: str
    sampling: str
    key_findings: List[str]
    conclusions: List[str]
    recommendations: List[str]
    token_count: int


class LedgerView(BaseModel):
    """Full ledger view for the Ledger page."""
    model_config = ConfigDict(from_attributes=True)

    document_id: int
    spine: SpineView
    items_by_kind: dict  # kind -> List[LedgerItemView]
    kinds_order: List[str]  # display order
