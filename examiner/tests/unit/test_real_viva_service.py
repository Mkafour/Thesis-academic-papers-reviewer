# The database-backed Viva Prep: findings' own questions + stored VivaQuestion rows, merged and ranked.
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Document, DocumentStatus, Finding, FindingCategory, FindingSeverity, Section, VivaQuestion
from app.services.viva_service import RealVivaService

ME, OTHER = "u", "someone-else"


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def make(sf):
    doc, section = str(uuid4()), str(uuid4())
    with sf() as db:
        db.add(Document(id=doc, project_id="p", owner_id=ME, version_no=1, storage_key=str(uuid4()), file_hash="h",
                        status=DocumentStatus.READY))
        db.add(Section(id=section, document_id=doc, kind="chapter", title="Results", order=0, text="t",
                       text_hash="h", stable_key="ch1"))
        db.add(Finding(id="f1", document_id=doc, owner_id=ME, category=FindingCategory.METHODOLOGY,
                      type="design_without_sampling", severity=FindingSeverity.MEDIUM, confidence=0.6,
                      explanation="e", examiner_question="How were participants selected?",
                      prompt_version="rules-v1", model="rules", fingerprint="f1", first_seen_document_id=doc,
                      evidence=[{"section_id": section, "section_title": "", "quote": "A quote."}]))
        db.add(VivaQuestion(id="v1", document_id=doc, owner_id=ME, source_kind="objective_addressed", priority=0,
                            question="Explain how this answers your objective.",
                            evidence=[{"section_id": section, "quote": "Another quote."}]))
        db.commit()
    return doc, section


@pytest.mark.asyncio
async def test_findings_and_viva_questions_are_merged_and_ranked_by_priority(sf):
    doc, _ = make(sf)
    viva = await RealVivaService(sf).get_viva(ME, doc)
    assert [q.source_kind for q in viva.questions] == ["objective_addressed", "finding"]


@pytest.mark.asyncio
async def test_evidence_carries_the_section_title(sf):
    doc, section = make(sf)
    viva = await RealVivaService(sf).get_viva(ME, doc)
    finding_q = next(q for q in viva.questions if q.source_kind == "finding")
    assert finding_q.evidence == [{"section_id": section, "section_title": "Results", "quote": "A quote."}]


@pytest.mark.asyncio
async def test_other_users_see_nothing(sf):
    doc, _ = make(sf)
    with pytest.raises(LookupError):
        await RealVivaService(sf).get_viva(OTHER, doc)
