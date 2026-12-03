# Phase UI-1: Fictional Business/Management MSc dissertation data (in-memory)
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime
import uuid

from app.schemas import (
    UserView, ProjectView, DocumentView, SectionView,
    JobStatusView, FindingView, ReportView, CompareView,
    LedgerItemView, SpineView, LedgerView
)


# ──────────────────────────────────────────────────────────────────────
# In-memory demo state (separate per user)
# ──────────────────────────────────────────────────────────────────────
@dataclass
class DemoUserState:
    user_id: int
    projects: Dict[int, ProjectView] = field(default_factory=dict)
    documents: Dict[int, DocumentView] = field(default_factory=dict)
    sections: Dict[int, List[SectionView]] = field(default_factory=dict)
    jobs: Dict[int, JobStatusView] = field(default_factory=dict)
    findings: Dict[int, List[FindingView]] = field(default_factory=dict)
    finding_status: Dict[int, str] = field(default_factory=dict)  # finding_id -> status
    finding_notes: Dict[int, str] = field(default_factory=dict)
    ledger_items: Dict[int, List[LedgerItemView]] = field(default_factory=dict)  # document_id -> items
    next_project_id: int = 1
    next_document_id: int = 1
    next_section_id: int = 1
    next_job_id: int = 1
    next_finding_id: int = 1
    next_ledger_id: int = 1


# Global demo state keyed by user_id
_DEMO_STATES: Dict[int, DemoUserState] = {}

# Two fake users for dev login
DEMO_USERS = {
    1: UserView(id=1, email="alice@example.com", display_name="Alice Researcher"),
    2: UserView(id=2, email="bob@example.com", display_name="Bob Scholar"),
}


def get_state(user_id: int) -> DemoUserState:
    """Get or create demo state for a user."""
    if user_id not in _DEMO_STATES:
        _DEMO_STATES[user_id] = DemoUserState(user_id=user_id)
        _seed_demo_data(_DEMO_STATES[user_id])
    return _DEMO_STATES[user_id]


def _seed_demo_data(state: DemoUserState) -> None:
    """Populate with one fictional Business/Management MSc dissertation."""
    # Project
    project = ProjectView(
        id=state.next_project_id,
        title="Digital Transformation in UK SMEs: A Mixed-Methods Study",
        level="MSc",
        discipline="Business/Management",
        created_at=datetime(2024, 1, 15, 10, 30),
        document_count=1,
    )
    state.projects[project.id] = project
    state.next_project_id += 1

    # Document (version 1)
    document = DocumentView(
        id=state.next_document_id,
        project_id=project.id,
        version_no=1,
        status="ready",
        created_at=datetime(2024, 1, 20, 14, 0),
        file_name="dissertation_v1.docx",
    )
    state.documents[document.id] = document
    state.next_document_id += 1

    # Sections (outline)
    sections = [
        SectionView(id=state.next_section_id, document_id=document.id, parent_id=None, kind="chapter", title="1. Introduction", order=1, stable_key="ch1", page_start=1, page_end=5),
        SectionView(id=state.next_section_id+1, document_id=document.id, parent_id=state.next_section_id, kind="section", title="1.1 Background", order=1, stable_key="ch1_s1", page_start=1, page_end=2),
        SectionView(id=state.next_section_id+2, document_id=document.id, parent_id=state.next_section_id, kind="section", title="1.2 Research Objectives", order=2, stable_key="ch1_s2", page_start=2, page_end=3),
        SectionView(id=state.next_section_id+3, document_id=document.id, parent_id=state.next_section_id, kind="section", title="1.3 Research Questions", order=3, stable_key="ch1_s3", page_start=3, page_end=4),
        SectionView(id=state.next_section_id+4, document_id=document.id, parent_id=None, kind="chapter", title="2. Literature Review", order=2, stable_key="ch2", page_start=6, page_end=25),
        SectionView(id=state.next_section_id+5, document_id=document.id, parent_id=state.next_section_id+4, kind="section", title="2.1 Digital Transformation Frameworks", order=1, stable_key="ch2_s1", page_start=6, page_end=12),
        SectionView(id=state.next_section_id+6, document_id=document.id, parent_id=state.next_section_id+4, kind="section", title="2.2 SME Context", order=2, stable_key="ch2_s2", page_start=12, page_end=18),
        SectionView(id=state.next_section_id+7, document_id=document.id, parent_id=state.next_section_id+4, kind="section", title="2.3 Theoretical Lens", order=3, stable_key="ch2_s3", page_start=18, page_end=25),
        SectionView(id=state.next_section_id+8, document_id=document.id, parent_id=None, kind="chapter", title="3. Methodology", order=3, stable_key="ch3", page_start=26, page_end=40),
        SectionView(id=state.next_section_id+9, document_id=document.id, parent_id=state.next_section_id+8, kind="section", title="3.1 Research Design", order=1, stable_key="ch3_s1", page_start=26, page_end=30),
        SectionView(id=state.next_section_id+10, document_id=document.id, parent_id=state.next_section_id+8, kind="section", title="3.2 Sampling Strategy", order=2, stable_key="ch3_s2", page_start=30, page_end=34),
        SectionView(id=state.next_section_id+11, document_id=document.id, parent_id=state.next_section_id+8, kind="section", title="3.3 Data Collection", order=3, stable_key="ch3_s3", page_start=34, page_end=37),
        SectionView(id=state.next_section_id+12, document_id=document.id, parent_id=state.next_section_id+8, kind="section", title="3.4 Analysis Methods", order=4, stable_key="ch3_s4", page_start=37, page_end=40),
        SectionView(id=state.next_section_id+13, document_id=document.id, parent_id=None, kind="chapter", title="4. Findings", order=4, stable_key="ch4", page_start=41, page_end=65),
        SectionView(id=state.next_section_id+14, document_id=document.id, parent_id=state.next_section_id+13, kind="section", title="4.1 Quantitative Results", order=1, stable_key="ch4_s1", page_start=41, page_end=50),
        SectionView(id=state.next_section_id+15, document_id=document.id, parent_id=state.next_section_id+13, kind="section", title="4.2 Qualitative Insights", order=2, stable_key="ch4_s2", page_start=50, page_end=58),
        SectionView(id=state.next_section_id+16, document_id=document.id, parent_id=state.next_section_id+13, kind="section", title="4.3 Integration", order=3, stable_key="ch4_s3", page_start=58, page_end=65),
        SectionView(id=state.next_section_id+17, document_id=document.id, parent_id=None, kind="chapter", title="5. Discussion", order=5, stable_key="ch5", page_start=66, page_end=80),
        SectionView(id=state.next_section_id+18, document_id=document.id, parent_id=state.next_section_id+17, kind="section", title="5.1 Objective Achievement", order=1, stable_key="ch5_s1", page_start=66, page_end=70),
        SectionView(id=state.next_section_id+19, document_id=document.id, parent_id=state.next_section_id+17, kind="section", title="5.2 Theoretical Contributions", order=2, stable_key="ch5_s2", page_start=70, page_end=75),
        SectionView(id=state.next_section_id+20, document_id=document.id, parent_id=state.next_section_id+17, kind="section", title="5.3 Practical Implications", order=3, stable_key="ch5_s3", page_start=75, page_end=80),
        SectionView(id=state.next_section_id+21, document_id=document.id, parent_id=None, kind="chapter", title="6. Conclusion", order=6, stable_key="ch6", page_start=81, page_end=88),
        SectionView(id=state.next_section_id+22, document_id=document.id, parent_id=state.next_section_id+21, kind="section", title="6.1 Summary", order=1, stable_key="ch6_s1", page_start=81, page_end=84),
        SectionView(id=state.next_section_id+23, document_id=document.id, parent_id=state.next_section_id+21, kind="section", title="6.2 Limitations", order=2, stable_key="ch6_s2", page_start=84, page_end=86),
        SectionView(id=state.next_section_id+24, document_id=document.id, parent_id=state.next_section_id+21, kind="section", title="6.3 Recommendations", order=3, stable_key="ch6_s3", page_start=86, page_end=88),
    ]
    for i, s in enumerate(sections):
        state.sections.setdefault(document.id, []).append(s)
        state.next_section_id += 1

    # Job (completed)
    job = JobStatusView(
        id=state.next_job_id,
        document_id=document.id,
        type="audit",
        status="completed",
        stage="Done",
        stage_progress={
            "ingest": "completed",
            "segment": "completed",
            "extract_ledger": "completed",
            "rule_checks": "completed",
            "cross_check": "completed",
            "verify": "completed",
            "assemble_report": "completed",
        },
        attempts=1,
        error_code=None,
        created_at=datetime(2024, 1, 20, 14, 5),
        updated_at=datetime(2024, 1, 20, 14, 15),
    )
    state.jobs[job.id] = job
    state.next_job_id += 1

    # Findings (8-12 across severities and types)
    findings_data = [
        {
            "category": "Objectives",
            "type": "objective_not_analysed",
            "severity": "high",
            "confidence": 0.92,
            "explanation": "The dissertation states three research objectives in Chapter 1, but only two are explicitly addressed in the findings and discussion chapters. Objective 3 ('To evaluate the long-term sustainability of digital transformation initiatives') is not analysed or discussed.",
            "evidence": [
                {"section_id": sections[2].id, "quote": "Objective 3: To evaluate the long-term sustainability of digital transformation initiatives in UK SMEs."},
                {"section_id": sections[17].id, "quote": "This study addressed two primary objectives: understanding adoption barriers and identifying success factors."},
            ],
            "examiner_question": "How does the analysis address Objective 3 regarding long-term sustainability, or should this objective be removed or reframed?",
        },
        {
            "category": "Research Questions",
            "type": "research_question_unanswered",
            "severity": "high",
            "confidence": 0.88,
            "explanation": "Research Question 2 ('How do organisational culture and leadership influence digital transformation outcomes?') is posed in Chapter 1 but the discussion chapter does not provide a clear answer. The qualitative findings touch on culture but do not synthesise a direct response.",
            "evidence": [
                {"section_id": sections[3].id, "quote": "RQ2: How do organisational culture and leadership influence digital transformation outcomes?"},
                {"section_id": sections[18].id, "quote": "The findings reveal several cultural factors that appear relevant to transformation outcomes."},
            ],
            "examiner_question": "What is the answer to Research Question 2 based on your evidence, and where is it explicitly stated?",
        },
        {
            "category": "Methodology",
            "type": "method_inconsistent_with_design",
            "severity": "medium",
            "confidence": 0.85,
            "explanation": "Chapter 3 states a 'sequential explanatory mixed-methods design' (quantitative survey followed by qualitative interviews), but the methodology section describes concurrent data collection. The design label and the described procedure are inconsistent.",
            "evidence": [
                {"section_id": sections[9].id, "quote": "This study employs a sequential explanatory mixed-methods design."},
                {"section_id": sections[11].id, "quote": "The survey and interviews were conducted concurrently over a 12-week period."},
            ],
            "examiner_question": "Is the design sequential or concurrent? Please clarify the design label or the procedure to ensure consistency.",
        },
        {
            "category": "Methodology",
            "type": "sampling_unjustified",
            "severity": "medium",
            "confidence": 0.78,
            "explanation": "The sampling strategy for the qualitative phase uses 'purposive sampling of 12 SME owner-managers' but provides no justification for the number 12, nor for the selection criteria beyond 'experience with digital transformation'. Saturation is not discussed.",
            "evidence": [
                {"section_id": sections[10].id, "quote": "A purposive sample of 12 SME owner-managers with experience of digital transformation was recruited."},
            ],
            "examiner_question": "How was the sample size of 12 determined, and what evidence supports that data saturation was achieved?",
        },
        {
            "category": "Methodology",
            "type": "sample_size_unexplained",
            "severity": "medium",
            "confidence": 0.81,
            "explanation": "The quantitative survey targets 200 responses but the power analysis or rationale for this number is not provided. The final achieved sample is 147, and no discussion of statistical power or non-response bias is included.",
            "evidence": [
                {"section_id": sections[10].id, "quote": "The target sample size for the survey was 200 UK SMEs."},
                {"section_id": sections[13].id, "quote": "A total of 147 valid responses were received."},
            ],
            "examiner_question": "What was the basis for the target sample size of 200, and how does the achieved sample of 147 affect the statistical power of your quantitative analyses?",
        },
        {
            "category": "Analysis",
            "type": "analysis_not_matching_question",
            "severity": "high",
            "confidence": 0.90,
            "explanation": "Research Question 1 asks about 'barriers to adoption' but the quantitative analysis uses multiple regression with 'digital maturity score' as the dependent variable. The independent variables are organisational factors, not barriers. The analysis does not directly model barriers.",
            "evidence": [
                {"section_id": sections[3].id, "quote": "RQ1: What are the primary barriers to digital transformation adoption in UK SMEs?"},
                {"section_id": sections[12].id, "quote": "A multiple regression model was estimated with digital maturity score as the dependent variable."},
            ],
            "examiner_question": "How does the regression model with digital maturity as the outcome address RQ1 about adoption barriers? Should RQ1 be reframed or the analysis changed?",
        },
        {
            "category": "Claims",
            "type": "overstated_claim",
            "severity": "high",
            "confidence": 0.95,
            "explanation": "The conclusion states that 'digital transformation proves to be essential for SME survival' based on correlational survey data. The study design cannot support causal claims about survival. The language 'proves' and 'essential' overstates the evidence.",
            "evidence": [
                {"section_id": sections[21].id, "quote": "This research proves that digital transformation is essential for SME survival in the modern economy."},
                {"section_id": sections[13].id, "quote": "Higher digital maturity scores were associated with higher self-reported growth (r = 0.34, p < 0.01)."},
            ],
            "examiner_question": "Given the correlational design, how do you justify the causal claim that digital transformation 'proves to be essential for survival'? Would 'is associated with' be more accurate?",
        },
        {
            "category": "Discussion",
            "type": "finding_not_discussed",
            "severity": "medium",
            "confidence": 0.83,
            "explanation": "The qualitative findings identify 'employee resistance' as a major theme (4.2), but this theme is not discussed in Chapter 5. The discussion focuses only on leadership and culture, omitting a key finding.",
            "evidence": [
                {"section_id": sections[14].id, "quote": "Employee resistance emerged as a dominant theme across all 12 interviews, with participants describing..."},
                {"section_id": sections[17].id, "quote": "The discussion focuses on leadership commitment and organisational culture as primary enablers."},
            ],
            "examiner_question": "Why is the theme of employee resistance from the qualitative findings not addressed in the discussion chapter?",
        },
        {
            "category": "Theory",
            "type": "theory_not_applied",
            "severity": "low",
            "confidence": 0.75,
            "explanation": "Chapter 2 introduces the 'Dynamic Capabilities Framework' as a theoretical lens, but the discussion chapter does not explicitly link findings back to this framework. The theory appears only in the literature review.",
            "evidence": [
                {"section_id": sections[7].id, "quote": "This study adopts the Dynamic Capabilities Framework (Teece, 2007) as its theoretical lens."},
                {"section_id": sections[18].id, "quote": "The findings contribute to understanding SME digital transformation in practice."},
            ],
            "examiner_question": "How do your findings relate to the Dynamic Capabilities Framework introduced in Chapter 2? Where is this framework applied in the analysis or discussion?",
        },
        {
            "category": "Recommendations",
            "type": "recommendation_unsupported",
            "severity": "high",
            "confidence": 0.89,
            "explanation": "The dissertation recommends that 'all UK SMEs should appoint a Chief Digital Officer' but the study only interviewed 12 owner-managers and surveyed 147 SMEs. No evidence is presented about the effectiveness of CDO appointments.",
            "evidence": [
                {"section_id": sections[23].id, "quote": "It is recommended that all UK SMEs appoint a Chief Digital Officer to lead transformation efforts."},
                {"section_id": sections[10].id, "quote": "A purposive sample of 12 SME owner-managers... was recruited."},
            ],
            "examiner_question": "What evidence from your study supports the recommendation that all SMEs should appoint a CDO? Is this recommendation grounded in your findings or external sources?",
        },
        {
            "category": "Consistency",
            "type": "contradiction",
            "severity": "high",
            "confidence": 0.93,
            "explanation": "Chapter 4 reports that 'larger SMEs (50-249 employees) show higher digital maturity' (quantitative), but the qualitative findings state that 'smaller SMEs are more agile and transform faster'. These claims are contradictory and neither is qualified.",
            "evidence": [
                {"section_id": sections[13].id, "quote": "Larger SMEs (50-249 employees) showed significantly higher digital maturity scores (M = 4.2) than smaller SMEs (M = 3.1)."},
                {"section_id": sections[14].id, "quote": "Participants from smaller SMEs consistently described greater agility and faster transformation cycles."},
            ],
            "examiner_question": "How do you reconcile the quantitative finding that larger SMEs have higher digital maturity with the qualitative claim that smaller SMEs transform faster? Are these measuring different constructs?",
        },
        {
            "category": "References",
            "type": "citation_mismatch",
            "severity": "medium",
            "confidence": 0.87,
            "explanation": "The in-text citation '(Smith & Jones, 2021)' appears multiple times but the reference list contains 'Smith, J. & Jones, A. (2022). Digital transformation in SMEs.' The year and author initials do not match.",
            "evidence": [
                {"section_id": sections[5].id, "quote": "Recent studies (Smith & Jones, 2021) have shown..."},
                {"section_id": sections[5].id, "quote": "Smith, J. & Jones, A. (2022). Digital transformation in SMEs. Journal of Business Research, 45, 112-128."},
            ],
            "examiner_question": "Please verify the citation '(Smith & Jones, 2021)' against the reference list entry for 2022. Which is correct?",
        },
        {
            "category": "References",
            "type": "outdated_sources_concentration",
            "severity": "low",
            "confidence": 0.72,
            "explanation": "The literature review on digital transformation frameworks (Section 2.1) cites 15 sources, of which 11 are from 2015 or earlier. The field has evolved rapidly; the review may not reflect current frameworks.",
            "evidence": [
                {"section_id": sections[5].id, "quote": "Key frameworks include those by Porter (1985), Teece (2007), and Westerman et al. (2014)."},
            ],
            "examiner_question": "Given the rapid evolution of digital transformation research, how current is the framework review in Section 2.1? Are there significant post-2020 frameworks that should be included?",
        },
    ]

    for i, f in enumerate(findings_data):
        finding = FindingView(
            id=state.next_finding_id,
            document_id=document.id,
            category=f["category"],
            type=f["type"],
            severity=f["severity"],
            confidence=f["confidence"],
            status="open",
            explanation=f["explanation"],
            evidence=f["evidence"],
            examiner_question=f["examiner_question"],
            prompt_version="v1",
            model="demo-model",
            fingerprint=f"demo-fingerprint-{i}",
            first_seen_document_id=document.id,
            resolved_in_document_id=None,
            user_note=None,
        )
        state.findings.setdefault(document.id, []).append(finding)
        state.finding_status[finding.id] = "open"
        state.next_finding_id += 1

    # Update project document count
    project.document_count = 1

    # ──────────────────────────────────────────────────────────────────────
    # NEW: Ledger items and spine (UI-5)
    # ──────────────────────────────────────────────────────────────────────
    ledger_items = [
        # Objectives
        LedgerItemView(
            id=state.next_ledger_id, document_id=document.id, section_id=sections[2].id,
            kind="objective", label="Objective 1",
            text="To identify the primary barriers to digital transformation adoption in UK SMEs.",
            normalised_value="identify primary barriers to digital transformation adoption in UK SMEs",
            canonical_value="identify primary barriers to digital transformation adoption in UK SMEs",
            source_hash="a1b2c3d4", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+1, document_id=document.id, section_id=sections[2].id,
            kind="objective", label="Objective 2",
            text="To determine the success factors for digital transformation implementation.",
            normalised_value="determine success factors for digital transformation implementation",
            canonical_value="determine success factors for digital transformation implementation",
            source_hash="e5f6g7h8", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+2, document_id=document.id, section_id=sections[2].id,
            kind="objective", label="Objective 3",
            text="To evaluate the long-term sustainability of digital transformation initiatives in UK SMEs.",
            normalised_value="evaluate long-term sustainability of digital transformation initiatives in UK SMEs",
            canonical_value="evaluate long-term sustainability of digital transformation initiatives in UK SMEs",
            source_hash="i9j0k1l2", extractor_version="v1",
        ),
        # Research Questions
        LedgerItemView(
            id=state.next_ledger_id+3, document_id=document.id, section_id=sections[3].id,
            kind="research_question", label="RQ 1",
            text="What are the primary barriers to digital transformation adoption in UK SMEs?",
            normalised_value="what are the primary barriers to digital transformation adoption in UK SMEs",
            canonical_value="what are the primary barriers to digital transformation adoption in UK SMEs",
            source_hash="m3n4o5p6", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+4, document_id=document.id, section_id=sections[3].id,
            kind="research_question", label="RQ 2",
            text="How do organisational culture and leadership influence digital transformation outcomes?",
            normalised_value="how do organisational culture and leadership influence digital transformation outcomes",
            canonical_value="how do organisational culture and leadership influence digital transformation outcomes",
            source_hash="q7r8s9t0", extractor_version="v1",
        ),
        # Design
        LedgerItemView(
            id=state.next_ledger_id+5, document_id=document.id, section_id=sections[9].id,
            kind="design", label="Research Design",
            text="Sequential explanatory mixed-methods design: quantitative survey followed by qualitative interviews.",
            normalised_value="sequential explanatory mixed-methods design",
            canonical_value="sequential explanatory mixed-methods design",
            source_hash="u1v2w3x4", extractor_version="v1",
        ),
        # Sampling
        LedgerItemView(
            id=state.next_ledger_id+6, document_id=document.id, section_id=sections[10].id,
            kind="sampling", label="Qualitative Sampling",
            text="Purposive sampling of 12 SME owner-managers with experience of digital transformation.",
            normalised_value="purposive sampling of 12 SME owner-managers",
            canonical_value="purposive sampling of 12 SME owner-managers",
            source_hash="y5z6a7b8", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+7, document_id=document.id, section_id=sections[10].id,
            kind="sample_size", label="Quantitative Sample Size",
            text="Target survey sample of 200 UK SMEs; 147 valid responses received.",
            normalised_value="target 200, achieved 147",
            canonical_value="target 200, achieved 147",
            source_hash="c9d0e1f2", extractor_version="v1",
        ),
        # Analysis Method
        LedgerItemView(
            id=state.next_ledger_id+8, document_id=document.id, section_id=sections[12].id,
            kind="analysis_method", label="Quantitative Analysis",
            text="Multiple regression with digital maturity score as dependent variable; organisational factors as independent variables.",
            normalised_value="multiple regression with digital maturity score as dependent variable",
            canonical_value="multiple regression with digital maturity score as dependent variable",
            source_hash="g3h4i5j6", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+9, document_id=document.id, section_id=sections[12].id,
            kind="analysis_method", label="Qualitative Analysis",
            text="Thematic analysis of interview transcripts using NVivo; codes grouped into themes.",
            normalised_value="thematic analysis of interview transcripts",
            canonical_value="thematic analysis of interview transcripts",
            source_hash="k7l8m9n0", extractor_version="v1",
        ),
        # Findings
        LedgerItemView(
            id=state.next_ledger_id+10, document_id=document.id, section_id=sections[13].id,
            kind="finding", label="Finding 1",
            text="Larger SMEs (50-249 employees) showed significantly higher digital maturity scores (M = 4.2) than smaller SMEs (M = 3.1).",
            normalised_value="larger SMEs show higher digital maturity scores",
            canonical_value="larger SMEs show higher digital maturity scores",
            source_hash="o1p2q3r4", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+11, document_id=document.id, section_id=sections[14].id,
            kind="finding", label="Finding 2",
            text="Employee resistance emerged as a dominant theme across all 12 interviews.",
            normalised_value="employee resistance is a dominant theme",
            canonical_value="employee resistance is a dominant theme",
            source_hash="s5t6u7v8", extractor_version="v1",
        ),
        LedgerItemView(
            id=state.next_ledger_id+12, document_id=document.id, section_id=sections[14].id,
            kind="finding", label="Finding 3",
            text="Participants from smaller SMEs consistently described greater agility and faster transformation cycles.",
            normalised_value="smaller SMEs are more agile and transform faster",
            canonical_value="smaller SMEs are more agile and transform faster",
            source_hash="w9x0y1z2", extractor_version="v1",
        ),
        # Claims
        LedgerItemView(
            id=state.next_ledger_id+13, document_id=document.id, section_id=sections[21].id,
            kind="claim", label="Claim 1",
            text="This research proves that digital transformation is essential for SME survival in the modern economy.",
            normalised_value="digital transformation proves essential for SME survival",
            canonical_value="digital transformation is associated with SME growth",
            source_hash="a3b4c5d6", extractor_version="v1",
        ),
        # Recommendations
        LedgerItemView(
            id=state.next_ledger_id+14, document_id=document.id, section_id=sections[23].id,
            kind="recommendation", label="Recommendation 1",
            text="It is recommended that all UK SMEs appoint a Chief Digital Officer to lead transformation efforts.",
            normalised_value="all UK SMEs should appoint a Chief Digital Officer",
            canonical_value="all UK SMEs should appoint a Chief Digital Officer",
            source_hash="e7f8g9h0", extractor_version="v1",
        ),
        # Theory
        LedgerItemView(
            id=state.next_ledger_id+15, document_id=document.id, section_id=sections[7].id,
            kind="theory", label="Theoretical Lens",
            text="Dynamic Capabilities Framework (Teece, 2007) adopted as theoretical lens.",
            normalised_value="dynamic capabilities framework",
            canonical_value="dynamic capabilities framework",
            source_hash="i1j2k3l4", extractor_version="v1",
        ),
        # Limitations
        LedgerItemView(
            id=state.next_ledger_id+16, document_id=document.id, section_id=sections[22].id,
            kind="limitation", label="Limitation 1",
            text="The study is limited to UK SMEs and may not generalise to other contexts.",
            normalised_value="limited to UK SMEs, may not generalise",
            canonical_value="limited to UK SMEs, may not generalise",
            source_hash="m5n6o7p8", extractor_version="v1",
        ),
    ]

    for item in ledger_items:
        state.ledger_items.setdefault(document.id, []).append(item)
        state.next_ledger_id += 1

    # Spine
    spine = SpineView(
        research_questions=[
            "What are the primary barriers to digital transformation adoption in UK SMEs?",
            "How do organisational culture and leadership influence digital transformation outcomes?",
        ],
        objectives=[
            "Identify primary barriers to digital transformation adoption in UK SMEs.",
            "Determine success factors for digital transformation implementation.",
            "Evaluate long-term sustainability of digital transformation initiatives in UK SMEs.",
        ],
        design="Sequential explanatory mixed-methods design (quantitative survey followed by qualitative interviews).",
        sampling="Purposive sampling of 12 SME owner-managers; target survey sample of 200 UK SMEs (147 achieved).",
        key_findings=[
            "Larger SMEs show higher digital maturity scores than smaller SMEs.",
            "Employee resistance is a dominant theme in qualitative interviews.",
            "Smaller SMEs described greater agility and faster transformation cycles.",
        ],
        conclusions=[
            "Digital maturity is associated with self-reported growth (r = 0.34, p < 0.01).",
            "Leadership commitment and organisational culture are primary enablers.",
        ],
        recommendations=[
            "UK SMEs should appoint a Chief Digital Officer to lead transformation efforts.",
        ],
        token_count=1250,
    )
    # Store spine in state (using a simple attribute)
    state.spine = spine
