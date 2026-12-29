"""
Typed view models (Pydantic) for template rendering.

Templates receive ONLY these view models, never database models.
All models use snake_case fields matching template variable names.
"""

from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from uuid import UUID


class UserView(BaseModel):
    """Current user for template context."""
    id: str
    email: str
    display_name: str
    is_demo: bool = False


class DemoBannerView(BaseModel):
    """Demo mode banner data."""
    active: bool
    user_id: str | None = None
    message: str = "Demo mode — data is fictional and not persisted"


class ProjectCreate(BaseModel):
    """Form data for creating a project."""
    title: str = Field(..., min_length=1, max_length=200)
    level: Literal["Diploma", "BSc", "MSc", "PhD"]
    discipline: str = Field(..., min_length=1, max_length=100)


class ProjectView(BaseModel):
    """Project summary for list view."""
    id: str
    title: str
    level: str
    discipline: str
    document_count: int
    latest_version: int
    latest_status: Optional[str]
    created_at: datetime
    updated_at: datetime


class ProjectDetailView(BaseModel):
    """Project with version history for detail view."""
    id: str
    title: str
    level: str
    discipline: str
    versions: List[Dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class DocumentView(BaseModel):
    """Document summary."""
    id: str
    project_id: str
    version_no: int
    status: str
    images_not_analysed: int
    equations_not_analysed: int
    text_char_count: int
    created_at: datetime
    completed_at: Optional[datetime] = None
    file_name: str = ""
    parse_error_code: Optional[str] = None


class SectionView(BaseModel):
    """Section for outline view."""
    id: str
    parent_id: Optional[str]
    kind: str
    title: str
    order: int
    stable_key: str
    page_start: Optional[int]
    page_end: Optional[int]
    has_text: bool


class OutlineView(BaseModel):
    """Full document outline."""
    document_id: str
    document_title: str
    sections: List[SectionView]


class LedgerItemView(BaseModel):
    """Single ledger item for display."""
    id: str
    kind: str
    label: str
    text: str = ""
    normalised_value: str
    section_id: str
    section_title: str = ""
    extractor_version: str


class SpineView(BaseModel):
    """Compact spine summary from ledger."""
    objectives: List[str] = []
    research_questions: List[str] = []
    hypotheses: List[str] = []
    design: Optional[str] = None
    sampling: Optional[str] = None
    sample_size: Optional[str] = None
    analysis_method: Optional[str] = None
    key_findings: List[str] = []
    key_claims: List[str] = []
    recommendations: List[str] = []
    theories: List[str] = []
    limitations: List[str] = []


class LedgerView(BaseModel):
    """Full ledger page data."""
    document_id: str
    spine: SpineView
    items_by_kind: Dict[str, List[LedgerItemView]]
    kinds_order: List[str] = []


class JobStatusView(BaseModel):
    """Job status for progress polling."""
    id: str
    document_id: Optional[str] = None
    status: str  # queued, running, completed, failed
    stage_progress: Dict[str, str] = {}
    section_progress_current: int = 0
    section_progress_total: int = 0
    queue_position: Optional[int] = None
    estimated_wait_seconds: Optional[int] = None
    error_code: Optional[str] = None


class AnalyzeRequest(BaseModel):
    """Request to start analysis."""
    prompt_version: Optional[str] = None


class FindingView(BaseModel):
    """Finding for report display."""
    id: str
    document_id: Optional[str] = None
    category: str
    type: str
    severity: str
    confidence: float
    status: str
    explanation: str
    evidence: List[Dict[str, str]]
    examiner_question: str
    user_note: Optional[str] = None
    fingerprint: Optional[str] = None


class ReportView(BaseModel):
    """Full report page data."""
    document_id: str
    summary: Dict[str, Any]
    findings: List[FindingView]
    filters: Dict[str, Any]
    is_preliminary: bool = False


class CompareView(BaseModel):
    """Version comparison data."""
    project_id: str
    from_version: int
    to_version: int
    new_findings: List[FindingView]
    persisting_findings: List[FindingView]
    resolved_findings: List[FindingView]


class VivaQuestionView(BaseModel):
    """One grounded practice/defense question for the Viva Prep page."""
    id: str
    source_kind: str
    question: str
    evidence: List[Dict[str, str]]


class VivaView(BaseModel):
    """Full Viva Prep page data."""
    document_id: str
    questions: List[VivaQuestionView]


class FlashMessage(BaseModel):
    """Flash message for templates."""
    type: Literal["success", "error", "warning", "info"]
    message: str
