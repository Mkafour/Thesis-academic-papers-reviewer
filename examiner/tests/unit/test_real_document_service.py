# B1: RealDocumentService against a real (in-memory) SQLite database
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import (
    Document, DocumentStatus, LedgerItem, LedgerKind, Project, ProjectLevel, Section, User,
)
from app.schemas import DocumentView, JobStatusView, LedgerView
from app.services.contracts import DocumentService
from app.services.document_service import RealDocumentService

ALICE = "11111111-1111-1111-1111-111111111111"
BOB = "22222222-2222-2222-2222-222222222222"


@pytest.fixture()
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add_all([
            User(id=ALICE, email="alice@example.com", display_name="Alice"),
            User(id=BOB, email="bob@example.com", display_name="Bob"),
        ])
        db.commit()
    yield factory
    engine.dispose()


@pytest.fixture()
def service(session_factory):
    return RealDocumentService(session_factory)


def make_project(session_factory, owner_id):
    with session_factory() as db:
        project = Project(owner_id=owner_id, title="Thesis", level=ProjectLevel.MSC, discipline="Business")
        db.add(project)
        db.commit()
        return project.id


def add_sections(session_factory, document_id, titles):
    with session_factory() as db:
        ids = []
        for order, title in enumerate(titles, start=1):
            s = Section(document_id=document_id, kind="chapter", title=title, order=order,
                        text="Some text." if order == 1 else "", text_hash=f"h{order}",
                        stable_key=f"ch{order}")
            db.add(s)
            db.flush()
            ids.append(s.id)
        db.commit()
        return ids


def _make_ready(svc, document_id):
    """Documents leave 'uploaded' only after parsing, so tests that start analysis skip to outline_ready."""
    with svc._session_factory() as db:
        doc = db.get(Document, document_id)
        if doc.status == DocumentStatus.UPLOADED:
            doc.status = DocumentStatus.OUTLINE_READY
            db.commit()


def test_implements_contract(service):
    assert isinstance(service, DocumentService)


@pytest.mark.asyncio
async def test_create_document_versions_and_filename(service, session_factory):
    pid = make_project(session_factory, ALICE)
    v1 = await service.create_document(ALICE, pid, "draft1.docx")
    v2 = await service.create_document(ALICE, pid, "draft2.docx")
    assert isinstance(v1, DocumentView)
    assert (v1.version_no, v2.version_no) == (1, 2)
    assert v1.file_name == "draft1.docx"
    assert v1.status == "uploaded"
    with session_factory() as db:
        assert db.get(Document, v2.id).previous_version_id == v1.id


@pytest.mark.asyncio
async def test_cannot_add_document_to_other_users_project(service, session_factory):
    bobs_project = make_project(session_factory, BOB)
    with pytest.raises(LookupError):
        await service.create_document(ALICE, bobs_project, "sneaky.docx")
    assert await service.list_documents(BOB, bobs_project) == []


@pytest.mark.asyncio
async def test_list_and_get_are_owner_only(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    assert [d.id for d in await service.list_documents(ALICE, pid)] == [doc.id]
    assert await service.list_documents(BOB, pid) == []
    assert await service.get_document(ALICE, doc.id) is not None
    assert await service.get_document(BOB, doc.id) is None
    assert await service.get_document(ALICE, "nope") is None


@pytest.mark.asyncio
async def test_outline_is_ordered_and_owner_only(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    add_sections(session_factory, doc.id, ["Introduction", "Methods"])
    outline = await service.get_outline(ALICE, doc.id)
    assert [s.title for s in outline] == ["Introduction", "Methods"]
    assert [s.has_text for s in outline] == [True, False]
    assert await service.get_outline(BOB, doc.id) == []


@pytest.mark.asyncio
async def test_update_outline_renames_only_for_owner(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    ids = add_sections(session_factory, doc.id, ["Introduction", "Methods"])

    after_bob = await service.update_outline(BOB, doc.id, [{"id": ids[0], "title": "Hacked"}])
    assert after_bob == []
    assert [s.title for s in await service.get_outline(ALICE, doc.id)] == ["Introduction", "Methods"]

    renamed = await service.update_outline(ALICE, doc.id, [{"id": ids[0], "title": "  1. Introduction "}, {"id": ids[1], "title": ""}])
    assert [s.title for s in renamed] == ["1. Introduction", "Methods"]  # empty title ignored, spaces trimmed


@pytest.mark.asyncio
async def test_start_analysis_queues_one_job(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    _make_ready(service, doc.id)
    job = await service.start_analysis(ALICE, doc.id)
    assert isinstance(job, JobStatusView)
    assert job.status == "queued"
    assert job.document_id == doc.id
    assert job.queue_position == 1

    _make_ready(service, doc.id)
    again = await service.start_analysis(ALICE, doc.id)  # idempotent while active
    assert again.id == job.id
    assert (await service.get_document(ALICE, doc.id)).status == "analysing"


@pytest.mark.asyncio
async def test_cannot_start_analysis_on_other_users_document(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    with pytest.raises(LookupError):
        await service.start_analysis(BOB, doc.id)


@pytest.mark.asyncio
async def test_job_status_is_owner_only(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    _make_ready(service, doc.id)
    job = await service.start_analysis(ALICE, doc.id)
    assert (await service.get_job_status(ALICE, job.id)).id == job.id
    assert await service.get_job_status(BOB, job.id) is None
    assert await service.get_job_status(ALICE, "nope") is None


@pytest.mark.asyncio
async def test_ledger_groups_items_and_builds_spine(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    (section_id,) = add_sections(session_factory, doc.id, ["Introduction"])
    with session_factory() as db:
        db.add(LedgerItem(document_id=doc.id, section_id=section_id, kind=LedgerKind.OBJECTIVE,
                          label="Objective 1", text="To assess X", normalised_value="assess x",
                          source_hash="s1", extractor_version="v1"))
        db.add(LedgerItem(document_id=doc.id, section_id=section_id, kind=LedgerKind.DESIGN,
                          label="Design", text="Survey design", normalised_value="survey",
                          source_hash="s2", extractor_version="v1"))
        db.commit()

    ledger = await service.get_ledger(ALICE, doc.id)
    assert isinstance(ledger, LedgerView)
    assert [i.label for i in ledger.items_by_kind["objective"]] == ["Objective 1"]
    assert ledger.spine.objectives == ["To assess X"]  # original casing, not the lowercased normalised_value
    assert ledger.spine.design == "Survey design"  # original casing, not the lowercased normalised_value
    assert await service.get_ledger(BOB, doc.id) is None


@pytest.mark.asyncio
async def test_deleting_the_project_removes_its_documents_and_sections(session_factory):
    from sqlalchemy import func, select
    from app.services.project_service import RealProjectService
    pid = make_project(session_factory, ALICE)
    docs = RealDocumentService(session_factory)
    doc = await docs.create_document(ALICE, pid, "a.docx")
    add_sections(session_factory, doc.id, ["Introduction"])
    _make_ready(docs, doc.id)
    await docs.start_analysis(ALICE, doc.id)

    assert await RealProjectService(session_factory).delete_project(ALICE, pid) is True
    with session_factory() as db:
        for model in (Document, Section):
            assert db.execute(select(func.count()).select_from(model)).scalar_one() == 0


@pytest.mark.asyncio
async def test_latest_job_is_owner_only(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    assert await service.get_latest_job(ALICE, doc.id) is None
    _make_ready(service, doc.id)
    job = await service.start_analysis(ALICE, doc.id)
    assert (await service.get_latest_job(ALICE, doc.id)).id == job.id
    assert await service.get_latest_job(BOB, doc.id) is None


# ---- B2: analysis gate and upload quota ----

@pytest.mark.asyncio
@pytest.mark.parametrize("status", [DocumentStatus.UPLOADED, DocumentStatus.PARSING, DocumentStatus.FAILED, DocumentStatus.READY])
async def test_analysis_needs_a_parsed_outline(service, session_factory, status):
    from sqlalchemy import func, select
    from app.models import Job
    from app.services.errors import NotReady
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    with session_factory() as db:
        db.get(Document, doc.id).status = status
        db.commit()
    with pytest.raises(NotReady):
        await service.start_analysis(ALICE, doc.id)
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 0


@pytest.mark.asyncio
async def test_outline_ready_documents_can_be_analysed(service, session_factory):
    pid = make_project(session_factory, ALICE)
    doc = await service.create_document(ALICE, pid, "a.docx")
    _make_ready(service, doc.id)
    assert (await service.start_analysis(ALICE, doc.id)).status == "queued"


@pytest.mark.asyncio
async def test_daily_upload_quota_is_per_user(service, session_factory, monkeypatch):
    from app.config import settings
    from app.services.errors import QuotaExceeded
    monkeypatch.setattr(settings, "DAILY_UPLOAD_QUOTA", 2, raising=False)
    pid = make_project(session_factory, ALICE)
    await service.create_document(ALICE, pid, "a.docx")
    await service.create_document(ALICE, pid, "b.docx")
    with pytest.raises(QuotaExceeded):
        await service.create_document(ALICE, pid, "c.docx")
    assert len(await service.list_documents(ALICE, pid)) == 2
    await service.create_document(BOB, make_project(session_factory, BOB), "x.docx")  # Bob is unaffected
