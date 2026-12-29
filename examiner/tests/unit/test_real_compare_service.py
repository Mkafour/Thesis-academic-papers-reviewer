# The database-backed version diff: new / persisting / resolved by fingerprint, scoped to the owner.
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Document, DocumentStatus, Finding, FindingCategory, FindingSeverity, Section
from app.services.compare_service import RealCompareService

ME, OTHER = "u", "someone-else"


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def _finding(doc_id, fp, section_id, owner=ME):
    return Finding(id=str(uuid4()), document_id=doc_id, owner_id=owner, category=FindingCategory.ARGUMENT,
                   type=fp, severity=FindingSeverity.MEDIUM, confidence=0.8, explanation="e",
                   examiner_question="q", prompt_version="rules-v1", model="rules", fingerprint=fp,
                   first_seen_document_id=doc_id,
                   evidence=[{"section_id": section_id, "section_title": "", "quote": "A quote."}])


def make(sf):
    doc1, doc2, sec1, sec2 = str(uuid4()), str(uuid4()), str(uuid4()), str(uuid4())
    with sf() as db:
        db.add(Document(id=doc1, project_id="p", owner_id=ME, version_no=1, storage_key=str(uuid4()),
                        file_hash="h1", status=DocumentStatus.READY))
        db.add(Document(id=doc2, project_id="p", owner_id=ME, version_no=2, storage_key=str(uuid4()),
                        file_hash="h2", previous_version_id=doc1, status=DocumentStatus.READY))
        db.add(Section(id=sec1, document_id=doc1, kind="chapter", title="Results v1", order=0, text="t",
                       text_hash="h", stable_key="ch1"))
        db.add(Section(id=sec2, document_id=doc2, kind="chapter", title="Results v2", order=0, text="t",
                       text_hash="h", stable_key="ch1"))
        # "a" only in v1 (resolved), "b" in both (persisting), "c" only in v2 (new)
        db.add(_finding(doc1, "a", sec1))
        db.add(_finding(doc1, "b", sec1))
        db.add(_finding(doc2, "b", sec2))
        db.add(_finding(doc2, "c", sec2))
        db.commit()
    return doc1, doc2


@pytest.mark.asyncio
async def test_findings_are_split_into_new_persisting_resolved_by_fingerprint(sf):
    make(sf)
    compare = await RealCompareService(sf).compare_versions(ME, "p", 1, 2)
    assert [f.type for f in compare.new_findings] == ["c"]
    assert [f.type for f in compare.persisting_findings] == ["b"]
    assert [f.type for f in compare.resolved_findings] == ["a"]
    assert compare.project_id == "p" and compare.from_version == 1 and compare.to_version == 2


@pytest.mark.asyncio
async def test_evidence_carries_each_version_own_section_title(sf):
    make(sf)
    compare = await RealCompareService(sf).compare_versions(ME, "p", 1, 2)
    assert compare.resolved_findings[0].evidence[0]["section_title"] == "Results v1"
    assert compare.new_findings[0].evidence[0]["section_title"] == "Results v2"


@pytest.mark.asyncio
async def test_other_users_cannot_compare_someone_elses_versions(sf):
    make(sf)
    with pytest.raises(ValueError):
        await RealCompareService(sf).compare_versions(OTHER, "p", 1, 2)


@pytest.mark.asyncio
async def test_unknown_version_raises(sf):
    make(sf)
    with pytest.raises(ValueError):
        await RealCompareService(sf).compare_versions(ME, "p", 1, 99)
