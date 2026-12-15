# B2: parse an uploaded file and save sections. In-memory DB, real python-docx files.
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Document, DocumentStatus, Section
from app.services.parsing import parse_document, parse_document_sync, recover_unparsed_sync


@pytest.fixture
def factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def storage(tmp_path):
    path = tmp_path / "store"
    path.mkdir()
    return path


@pytest.fixture
def good_docx(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Introduction", 1)
    d.add_paragraph("word " * 400)
    d.add_heading("Background", 2)
    d.add_paragraph("some background text")
    d.add_heading("Methods", 1)
    d.add_paragraph("method text")
    path = tmp_path / "good.docx"
    d.save(path)
    return path.read_bytes()


def add_doc(factory, storage, content=None, status=DocumentStatus.UPLOADED):
    # Foreign keys are not enforced on this throwaway engine, so project and user rows are not needed.
    key = str(uuid4())
    if content is not None:
        (storage / key).write_bytes(content)
    with factory() as db:
        doc = Document(project_id=str(uuid4()), owner_id=str(uuid4()), version_no=1, file_name="t.docx",
                       storage_key=key, file_hash="0" * 64, status=status)
        db.add(doc)
        db.commit()
        return doc.id


def load(factory, doc_id):
    with factory() as db:
        doc = db.get(Document, doc_id)
        secs = list(db.scalars(select(Section).where(Section.document_id == doc_id).order_by(Section.order)))
        return doc, secs


def test_successful_parse_saves_outline_and_counts(factory, storage, good_docx):
    doc_id = add_doc(factory, storage, good_docx)
    assert parse_document_sync(factory, doc_id, storage) == "outline_ready"
    doc, secs = load(factory, doc_id)
    assert doc.status == DocumentStatus.OUTLINE_READY and doc.parse_error_code is None
    assert [(s.kind, s.title) for s in secs if s.kind != "front_matter"] == [
        ("chapter", "Introduction"), ("section", "Background"), ("chapter", "Methods")]
    by_title = {s.title: s for s in secs}
    assert by_title["Background"].parent_id == by_title["Introduction"].id
    assert by_title["Methods"].parent_id is None
    assert doc.text_char_count > 2000 and doc.images_not_analysed == 0 and doc.equations_not_analysed == 0


def test_reparse_replaces_sections_instead_of_duplicating(factory, storage, good_docx):
    doc_id = add_doc(factory, storage, good_docx)
    parse_document_sync(factory, doc_id, storage)
    first = len(load(factory, doc_id)[1])
    assert parse_document_sync(factory, doc_id, storage) == "outline_ready"  # not pending: left alone
    with factory() as db:
        db.get(Document, doc_id).status = DocumentStatus.UPLOADED
        db.commit()
    parse_document_sync(factory, doc_id, storage)
    assert len(load(factory, doc_id)[1]) == first


def test_missing_file_marks_failed(factory, storage):
    doc_id = add_doc(factory, storage, content=None)
    assert parse_document_sync(factory, doc_id, storage) == "failed"
    doc, secs = load(factory, doc_id)
    assert doc.status == DocumentStatus.FAILED and doc.parse_error_code == "file_missing" and secs == []


def test_garbage_file_marks_failed_with_code(factory, storage):
    doc_id = add_doc(factory, storage, b"not a zip at all")
    assert parse_document_sync(factory, doc_id, storage) == "failed"
    assert load(factory, doc_id)[0].parse_error_code == "corrupt"


def test_document_with_too_little_text_marks_failed(factory, storage, tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Tiny", 1)
    d.add_paragraph("hello")
    path = tmp_path / "tiny.docx"
    d.save(path)
    doc_id = add_doc(factory, storage, path.read_bytes())
    parse_document_sync(factory, doc_id, storage)
    assert load(factory, doc_id)[0].parse_error_code == "too_short"


def test_unknown_document_id_is_harmless(factory, storage):
    assert parse_document_sync(factory, str(uuid4()), storage) == "missing"


def test_documents_past_parsing_are_not_touched(factory, storage):
    doc_id = add_doc(factory, storage, b"x", status=DocumentStatus.READY)
    assert parse_document_sync(factory, doc_id, storage) == "ready"
    assert load(factory, doc_id)[0].status == DocumentStatus.READY


def test_startup_sweep_recovers_only_pending_documents(factory, storage, good_docx):
    fresh = add_doc(factory, storage, good_docx, DocumentStatus.UPLOADED)
    stuck = add_doc(factory, storage, None, DocumentStatus.PARSING)
    done = add_doc(factory, storage, None, DocumentStatus.READY)
    assert recover_unparsed_sync(factory, storage) == 2
    assert load(factory, fresh)[0].status == DocumentStatus.OUTLINE_READY
    assert load(factory, stuck)[0].parse_error_code == "file_missing"
    assert load(factory, done)[0].status == DocumentStatus.READY


@pytest.mark.asyncio
async def test_async_wrapper_runs_in_a_thread(factory, storage, good_docx):
    doc_id = add_doc(factory, storage, good_docx)
    await parse_document(doc_id, factory, storage)
    assert load(factory, doc_id)[0].status == DocumentStatus.OUTLINE_READY


def test_evicts_oldest_version_once_a_third_parses_successfully(factory, storage, good_docx):
    """Keeps at most 2 versions per project. Eviction only runs after a successful parse, so a
    document stuck at FAILED is never counted and never evicted."""
    project_id = str(uuid4())
    owner_id = str(uuid4())

    def add(version_no, status, content=None):
        key = str(uuid4())
        if content is not None:
            (storage / key).write_bytes(content)
        with factory() as db:
            doc = Document(project_id=project_id, owner_id=owner_id, version_no=version_no,
                           file_name=f"v{version_no}.docx", storage_key=key, file_hash="0" * 64, status=status)
            db.add(doc)
            db.commit()
            db.refresh(doc)
            return doc.id, key

    v1_id, v1_key = add(1, DocumentStatus.OUTLINE_READY, content=good_docx)
    v2_id, v2_key = add(2, DocumentStatus.OUTLINE_READY, content=good_docx)
    v3_id, v3_key = add(3, DocumentStatus.UPLOADED, content=good_docx)

    assert parse_document_sync(factory, v3_id, storage) == DocumentStatus.OUTLINE_READY.value

    with factory() as db:
        assert db.get(Document, v1_id) is None  # oldest version evicted
        assert db.get(Document, v2_id) is not None
        assert db.get(Document, v3_id) is not None
    assert not (storage / v1_key).exists()
    assert (storage / v2_key).exists()
    assert (storage / v3_key).exists()


def test_a_failed_parse_evicts_nothing(factory, storage, good_docx):
    project_id = str(uuid4())
    owner_id = str(uuid4())

    def add(version_no, status, content=None):
        key = str(uuid4())
        if content is not None:
            (storage / key).write_bytes(content)
        with factory() as db:
            doc = Document(project_id=project_id, owner_id=owner_id, version_no=version_no,
                           file_name=f"v{version_no}.docx", storage_key=key, file_hash="0" * 64, status=status)
            db.add(doc)
            db.commit()
            db.refresh(doc)
            return doc.id, key

    v1_id, _ = add(1, DocumentStatus.OUTLINE_READY, content=good_docx)
    v2_id, _ = add(2, DocumentStatus.OUTLINE_READY, content=good_docx)
    v3_id, _ = add(3, DocumentStatus.UPLOADED, content=None)  # no file on disk: parsing fails

    assert parse_document_sync(factory, v3_id, storage) == DocumentStatus.FAILED.value

    with factory() as db:
        assert db.get(Document, v1_id) is not None  # nothing evicted: v3 never succeeded
        assert db.get(Document, v2_id) is not None
