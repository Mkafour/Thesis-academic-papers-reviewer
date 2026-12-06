# B1: RealProjectService against a real (temporary) SQLite database
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Document, DocumentStatus, User
from app.schemas import ProjectView
from app.services.contracts import ProjectService
from app.services.project_service import RealProjectService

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
    return RealProjectService(session_factory)


def add_document(session_factory, project_id, owner_id, version_no, status=DocumentStatus.UPLOADED):
    with session_factory() as db:
        db.add(Document(
            project_id=project_id, owner_id=owner_id, version_no=version_no,
            storage_key=str(uuid.uuid4()), file_hash="0" * 64, status=status,
        ))
        db.commit()


def test_implements_contract(service):
    assert isinstance(service, ProjectService)


@pytest.mark.asyncio
async def test_create_and_list(service):
    created = await service.create_project(ALICE, "My Thesis", "MSc", "Business")
    assert isinstance(created, ProjectView)
    assert len(created.id) == 36
    assert created.title == "My Thesis"
    assert created.level == "MSc"
    assert created.document_count == 0

    projects = await service.list_projects(ALICE)
    assert [p.id for p in projects] == [created.id]


@pytest.mark.asyncio
async def test_data_is_persisted_across_calls(session_factory):
    """A new service instance (new sessions) still sees the project: writes are committed."""
    created = await RealProjectService(session_factory).create_project(ALICE, "Kept", "PhD", "Law")
    again = await RealProjectService(session_factory).get_project(ALICE, created.id)
    assert again is not None and again.title == "Kept"


@pytest.mark.asyncio
async def test_list_only_returns_own_projects(service):
    await service.create_project(ALICE, "Alice's", "MSc", "Business")
    await service.create_project(BOB, "Bob's", "PhD", "Law")
    assert [p.title for p in await service.list_projects(ALICE)] == ["Alice's"]
    assert [p.title for p in await service.list_projects(BOB)] == ["Bob's"]


@pytest.mark.asyncio
async def test_other_users_project_looks_missing(service):
    bobs = await service.create_project(BOB, "Bob's", "PhD", "Law")
    assert await service.get_project(ALICE, bobs.id) is None
    assert await service.get_project(ALICE, "does-not-exist") is None


@pytest.mark.asyncio
async def test_cannot_delete_other_users_project(service):
    bobs = await service.create_project(BOB, "Bob's", "PhD", "Law")
    assert await service.delete_project(ALICE, bobs.id) is False
    assert await service.get_project(BOB, bobs.id) is not None  # still there


@pytest.mark.asyncio
async def test_delete_cascades_to_documents(service, session_factory):
    project = await service.create_project(ALICE, "To delete", "MSc", "Business")
    add_document(session_factory, project.id, ALICE, 1)
    add_document(session_factory, project.id, ALICE, 2)

    assert await service.delete_project(ALICE, project.id) is True
    assert await service.get_project(ALICE, project.id) is None
    with session_factory() as db:
        assert db.execute(select(func.count()).select_from(Document)).scalar_one() == 0


@pytest.mark.asyncio
async def test_latest_version_and_status(service, session_factory):
    project = await service.create_project(ALICE, "Versions", "MSc", "Business")
    add_document(session_factory, project.id, ALICE, 1, DocumentStatus.READY)
    add_document(session_factory, project.id, ALICE, 2, DocumentStatus.OUTLINE_READY)

    view = await service.get_project(ALICE, project.id)
    assert view.document_count == 2
    assert view.latest_version == 2
    assert view.latest_status == "outline_ready"


@pytest.mark.asyncio
async def test_invalid_level_is_rejected(service):
    with pytest.raises(ValueError):
        await service.create_project(ALICE, "Bad", "Bachelor", "Business")
