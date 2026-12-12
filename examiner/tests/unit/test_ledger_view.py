# get_ledger must return the real extracted sentence and section title, not just the internal matching text.
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Document, DocumentStatus, LedgerItem, LedgerKind, Section
from app.services.document_service import LEDGER_KINDS_ORDER, RealDocumentService

USER = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def seed(sf):
    doc_id, section_id = str(uuid4()), str(uuid4())
    with sf() as db:
        db.add(Document(id=doc_id, project_id="p", owner_id=USER, version_no=1, storage_key=str(uuid4()),
                        file_hash="h", status=DocumentStatus.READY))
        db.add(Section(id=section_id, document_id=doc_id, kind="chapter", title="Introduction", order=0,
                       text="t", text_hash="h", stable_key="ch1"))
        db.add(LedgerItem(document_id=doc_id, section_id=section_id, kind=LedgerKind.OBJECTIVE, label="Objective 1",
                          text="The aim of this study is to examine remote work.",
                          normalised_value="the aim of this study is to examine remote work",
                          source_hash="x", extractor_version="v1"))
        db.commit()
    return doc_id


@pytest.mark.asyncio
async def test_ledger_items_carry_the_real_sentence_and_section_title(sf):
    doc_id = seed(sf)
    ledger = await RealDocumentService(sf).get_ledger(USER, doc_id)
    assert ledger.kinds_order == LEDGER_KINDS_ORDER
    item = ledger.items_by_kind["objective"][0]
    assert item.text == "The aim of this study is to examine remote work."
    assert item.section_title == "Introduction"


@pytest.mark.asyncio
async def test_another_users_document_returns_none(sf):
    doc_id = seed(sf)
    assert await RealDocumentService(sf).get_ledger("someone-else", doc_id) is None
