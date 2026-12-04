"""
Test database setup: models, migrations, and basic CRUD.

Run with: pytest tests/test_db_setup.py -v
"""

import pytest
from sqlalchemy.orm import Session

from app.db import engine, Base, SessionLocal, init_db
from app.models import (
    User, Project, ProjectLevel, Document, DocumentStatus,
    Section, LedgerItem, LedgerKind, Finding, FindingSeverity,
    FindingStatus, FindingCategory, Job, JobStatus, JobType,
    StageCache, LLMCall, AuditLog
)


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    """Create all tables before tests."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    """Provide a clean database session for each test."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


def test_user_crud(db_session: Session):
    """Test user create, read, update, delete."""
    user = User(email="test@example.com", display_name="Test User")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.id is not None
    assert user.email == "test@example.com"
    assert user.display_name == "Test User"
    assert user.created_at is not None

    # Read
    found = db_session.get(User, user.id)
    assert found is not None
    assert found.email == "test@example.com"

    # Update
    found.display_name = "Updated Name"
    db_session.commit()
    db_session.refresh(found)
    assert found.display_name == "Updated Name"

    # Delete
    db_session.delete(found)
    db_session.commit()
    assert db_session.get(User, user.id) is None


def test_project_crud(db_session: Session):
    """Test project create, read, delete with ownership."""
    user = User(email="owner@example.com", display_name="Owner")
    db_session.add(user)
    db_session.commit()

    project = Project(
        owner_id=user.id,
        title="Test Dissertation",
        level=ProjectLevel.MSC,
        discipline="Business"
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    assert project.id is not None
    assert project.title == "Test Dissertation"
    assert project.level == ProjectLevel.MSC
    assert project.discipline == "Business"
    assert project.owner_id == user.id

    # Verify relationship
    assert len(user.projects) == 1
    assert user.projects[0].id == project.id

    # Delete cascades
    db_session.delete(project)
    db_session.commit()
    assert db_session.get(Project, project.id) is None


def test_document_versioning(db_session: Session):
    """Test document versions within a project."""
    user = User(email="doc@example.com", display_name="Doc User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Version Test", level=ProjectLevel.PHD, discipline="CS")
    db_session.add(project)
    db_session.commit()

    # Version 1
    doc1 = Document(
        project_id=project.id,
        owner_id=user.id,
        version_no=1,
        storage_key="abc123",
        file_hash="hash1",
        status=DocumentStatus.READY,
        text_char_count=50000
    )
    db_session.add(doc1)
    db_session.commit()

    # Version 2
    doc2 = Document(
        project_id=project.id,
        owner_id=user.id,
        version_no=2,
        storage_key="def456",
        file_hash="hash2",
        previous_version_id=doc1.id,
        status=DocumentStatus.UPLOADED,
        text_char_count=52000
    )
    db_session.add(doc2)
    db_session.commit()

    # Verify versions
    versions = db_session.query(Document).filter(Document.project_id == project.id).order_by(Document.version_no).all()
    assert len(versions) == 2
    assert versions[0].version_no == 1
    assert versions[1].version_no == 2
    assert versions[1].previous_version_id == doc1.id


def test_section_hierarchy(db_session: Session):
    """Test section parent/child hierarchy."""
    user = User(email="sec@example.com", display_name="Sec User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Section Test", level=ProjectLevel.MSC, discipline="Edu")
    db_session.add(project)
    db_session.commit()

    doc = Document(
        project_id=project.id, owner_id=user.id, version_no=1,
        storage_key="key1", file_hash="hash1", status=DocumentStatus.READY
    )
    db_session.add(doc)
    db_session.commit()

    # Chapter 1
    ch1 = Section(
        document_id=doc.id, parent_id=None, kind="chapter",
        title="Introduction", order=1, text="Intro text",
        text_hash="hash1", stable_key="ch1"
    )
    db_session.add(ch1)
    db_session.commit()

    # Section 1.1
    s11 = Section(
        document_id=doc.id, parent_id=ch1.id, kind="section",
        title="Background", order=2, text="Background text",
        text_hash="hash2", stable_key="ch1.1"
    )
    db_session.add(s11)
    db_session.commit()

    # Verify hierarchy
    assert ch1.parent is None
    assert len(ch1.children) == 1
    assert ch1.children[0].id == s11.id
    assert s11.parent_id == ch1.id


def test_ledger_items_and_links(db_session: Session):
    """Test ledger items with links between them."""
    user = User(email="ledger@example.com", display_name="Ledger User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Ledger Test", level=ProjectLevel.MSC, discipline="Psych")
    db_session.add(project)
    db_session.commit()

    doc = Document(
        project_id=project.id, owner_id=user.id, version_no=1,
        storage_key="key1", file_hash="hash1", status=DocumentStatus.READY
    )
    db_session.add(doc)
    db_session.commit()

    section = Section(
        document_id=doc.id, parent_id=None, kind="chapter",
        title="Methods", order=1, text="Methods text",
        text_hash="hash1", stable_key="ch3"
    )
    db_session.add(section)
    db_session.commit()

    # Design ledger item
    design = LedgerItem(
        document_id=doc.id, section_id=section.id,
        kind=LedgerKind.DESIGN, label="Design 1",
        text="Qualitative case study", normalised_value="qualitative case study",
        source_hash="src1", extractor_version="v1"
    )
    db_session.add(design)

    # Sampling ledger item
    sampling = LedgerItem(
        document_id=doc.id, section_id=section.id,
        kind=LedgerKind.SAMPLING, label="Sampling 1",
        text="Purposive sampling of 10 participants", normalised_value="purposive, n=10",
        source_hash="src2", extractor_version="v1"
    )
    db_session.add(sampling)
    db_session.commit()

    # Link: design derives from sampling
    from app.models import LedgerLink, LedgerRelation
    link = LedgerLink(
        from_item_id=design.id, to_item_id=sampling.id,
        relation=LedgerRelation.DERIVES_FROM, confidence=0.9
    )
    db_session.add(link)
    db_session.commit()

    assert len(design.outgoing_links) == 1
    assert design.outgoing_links[0].to_item_id == sampling.id
    assert design.outgoing_links[0].relation == LedgerRelation.DERIVES_FROM


def test_finding_with_evidence(db_session: Session):
    """Test finding with evidence quotes and fingerprint."""
    user = User(email="finding@example.com", display_name="Finding User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Finding Test", level=ProjectLevel.MSC, discipline="Nursing")
    db_session.add(project)
    db_session.commit()

    doc = Document(
        project_id=project.id, owner_id=user.id, version_no=1,
        storage_key="key1", file_hash="hash1", status=DocumentStatus.READY
    )
    db_session.add(doc)
    db_session.commit()

    section = Section(
        document_id=doc.id, parent_id=None, kind="chapter",
        title="Results", order=1, text="Results text",
        text_hash="hash1", stable_key="ch4"
    )
    db_session.add(section)
    db_session.commit()

    finding = Finding(
        document_id=doc.id, owner_id=user.id,
        category=FindingCategory.METHODOLOGY,
        type="sample_size_unexplained",
        severity=FindingSeverity.HIGH,
        confidence=0.85,
        status=FindingStatus.OPEN,
        explanation="Sample size not justified for qualitative design",
        evidence=[{"section_id": section.id, "quote": "We interviewed 10 participants"}],
        examiner_question="How was the sample size of 10 determined for this qualitative study?",
        prompt_version="v1", model="qwen2.5:7b",
        fingerprint="abc123", first_seen_document_id=doc.id
    )
    db_session.add(finding)
    db_session.commit()

    assert finding.id is not None
    assert finding.severity == FindingSeverity.HIGH
    assert len(finding.evidence) == 1
    assert finding.evidence[0]["quote"] == "We interviewed 10 participants"


def test_job_lifecycle(db_session: Session):
    """Test job status transitions."""
    user = User(email="job@example.com", display_name="Job User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Job Test", level=ProjectLevel.MSC, discipline="Eng")
    db_session.add(project)
    db_session.commit()

    doc = Document(
        project_id=project.id, owner_id=user.id, version_no=1,
        storage_key="key1", file_hash="hash1", status=DocumentStatus.OUTLINE_READY
    )
    db_session.add(doc)
    db_session.commit()

    job = Job(
        type=JobType.AUDIT, document_id=doc.id, owner_id=user.id,
        status=JobStatus.QUEUED, input_hash="input1",
        stage_progress={}, section_progress_current=0, section_progress_total=5
    )
    db_session.add(job)
    db_session.commit()

    # Transition to running
    job.status = JobStatus.RUNNING
    job.started_at = job.queued_at
    db_session.commit()

    # Complete
    job.status = JobStatus.COMPLETED
    job.completed_at = job.started_at
    job.stage_progress = {"ingest": "completed", "segment": "completed"}
    db_session.commit()

    assert job.status == JobStatus.COMPLETED
    assert job.stage_progress["ingest"] == "completed"


def test_cascade_delete_project(db_session: Session):
    """Test that deleting a project cascades to all related data."""
    user = User(email="cascade@example.com", display_name="Cascade User")
    db_session.add(user)
    db_session.commit()

    project = Project(owner_id=user.id, title="Cascade Test", level=ProjectLevel.MSC, discipline="Law")
    db_session.add(project)
    db_session.commit()

    doc = Document(
        project_id=project.id, owner_id=user.id, version_no=1,
        storage_key="key1", file_hash="hash1", status=DocumentStatus.READY
    )
    db_session.add(doc)
    db_session.commit()

    section = Section(
        document_id=doc.id, parent_id=None, kind="chapter",
        title="Chapter 1", order=1, text="Text", text_hash="h1", stable_key="ch1"
    )
    db_session.add(section)
    db_session.commit()

    ledger = LedgerItem(
        document_id=doc.id, section_id=section.id,
        kind=LedgerKind.OBJECTIVE, label="Obj 1", text="Obj text",
        normalised_value="obj", source_hash="s1", extractor_version="v1"
    )
    db_session.add(ledger)
    db_session.commit()

    finding = Finding(
        document_id=doc.id, owner_id=user.id,
        category=FindingCategory.STRUCTURE, type="objective_not_analysed",
        severity=FindingSeverity.MEDIUM, confidence=0.7, status=FindingStatus.OPEN,
        explanation="Test", evidence=[], examiner_question="Q?",
        prompt_version="v1", model="m1", fingerprint="fp1", first_seen_document_id=doc.id
    )
    db_session.add(finding)
    db_session.commit()

    job = Job(
        type=JobType.AUDIT, document_id=doc.id, owner_id=user.id,
        status=JobStatus.COMPLETED, input_hash="inp1",
        stage_progress={}, section_progress_current=0, section_progress_total=0
    )
    db_session.add(job)
    db_session.commit()

    # Delete project - should cascade
    db_session.delete(project)
    db_session.commit()

    # Verify all cascaded
    assert db_session.get(Project, project.id) is None
    assert db_session.get(Document, doc.id) is None
    assert db_session.get(Section, section.id) is None
    assert db_session.get(LedgerItem, ledger.id) is None
    assert db_session.get(Finding, finding.id) is None
    assert db_session.get(Job, job.id) is None


def test_sqlite_pragmas_applied(db_session: Session):
    """Verify SQLite pragmas are applied on connection."""
    # Check foreign_keys pragma
    result = db_session.execute("PRAGMA foreign_keys").scalar()
    assert result == 1, "foreign_keys pragma should be ON"

    # Check journal_mode
    result = db_session.execute("PRAGMA journal_mode").scalar()
    assert result == "wal", "journal_mode should be WAL"

    # Check busy_timeout
    result = db_session.execute("PRAGMA busy_timeout").scalar()
    assert result >= 5000, "busy_timeout should be at least 5000ms"
