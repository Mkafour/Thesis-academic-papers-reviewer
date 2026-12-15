"""
Parse an uploaded document into sections and save them (B2).

Runs in a worker thread, commits its own writes, and is safe to run twice: a document that is
not waiting to be parsed is left alone. Failures are recorded on the document as a short code
(never document text) and logged by id and code only.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.docx_parser import ParsedDocument, ParseError, parse_docx
from app.models import Document, DocumentStatus, Section

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
_PARSE_SLOTS = threading.BoundedSemaphore(2)  # parsing is CPU-heavy: at most two at a time
_PENDING = (DocumentStatus.UPLOADED, DocumentStatus.PARSING)


def _storage_dir(storage_dir) -> Path:
    if storage_dir is None:
        from app.config import settings
        storage_dir = settings.STORAGE_DIR
    return Path(storage_dir)


def _fail(session_factory: SessionFactory, document_id: str, code: str) -> None:
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status = DocumentStatus.FAILED
            doc.parse_error_code = code
            db.commit()
    logger.warning("Document parse failed", extra={"document_id": document_id, "error_code": code})


def _save(session_factory: SessionFactory, document_id: str, parsed: ParsedDocument) -> None:
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status != DocumentStatus.PARSING:
            return
        db.execute(delete(Section).where(Section.document_id == document_id))  # re-parse replaces
        ids = {s.order: str(uuid4()) for s in parsed.sections}
        for s in parsed.sections:  # parents come before children, so foreign keys hold
            db.add(Section(
                id=ids[s.order],
                document_id=document_id,
                parent_id=ids.get(s.parent_order) if s.parent_order else None,
                kind=s.kind,
                title=s.title,
                order=s.order,
                text=s.text,
                text_hash=s.text_hash,
                stable_key=s.stable_key,
            ))
        doc.images_not_analysed = parsed.image_count
        doc.equations_not_analysed = parsed.equation_count
        doc.text_char_count = sum(len(s.text) for s in parsed.sections)
        doc.parse_error_code = None
        doc.status = DocumentStatus.OUTLINE_READY
        db.commit()


def parse_document_sync(session_factory: SessionFactory, document_id: str, storage_dir=None) -> str:
    """Returns the resulting status value, or "missing" for an unknown id."""
    with _PARSE_SLOTS:
        with session_factory() as db:
            doc = db.get(Document, document_id)
            if doc is None:
                return "missing"
            if doc.status not in _PENDING:
                return doc.status.value
            doc.status = DocumentStatus.PARSING
            doc.parse_error_code = None
            db.commit()
            path = _storage_dir(storage_dir) / doc.storage_key
        try:
            _save(session_factory, document_id, parse_docx(path))
        except ParseError as exc:
            _fail(session_factory, document_id, exc.code)
            return DocumentStatus.FAILED.value
        except FileNotFoundError:
            _fail(session_factory, document_id, "file_missing")
            return DocumentStatus.FAILED.value
        except Exception:
            logger.exception("Unexpected parse error", extra={"document_id": document_id})
            _fail(session_factory, document_id, "parse_failed")
            return DocumentStatus.FAILED.value
        _evict_old_versions(session_factory, document_id, storage_dir)
        return DocumentStatus.OUTLINE_READY.value


def _evict_old_versions(session_factory: SessionFactory, document_id: str, storage_dir=None, keep: int = 2) -> None:
    """Once a document has parsed successfully, drop the oldest version(s) of its project beyond
    `keep` — so there is always at least one prior, already-analysed document to fall back on, and
    a bad upload (which never reaches here) can never evict a good one. A document stuck at FAILED
    never counts toward the kept total and is never evicted by this."""
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        kept = list(db.scalars(
            select(Document)
            .where(Document.project_id == doc.project_id, Document.owner_id == doc.owner_id,
                  Document.status != DocumentStatus.FAILED)
            .order_by(Document.version_no.desc())
        ))
        stale = kept[keep:]
        stale_keys = [d.storage_key for d in stale]
        for d in stale:
            db.delete(d)  # cascades to its sections, ledger items, findings and jobs
        db.commit()
    for key in stale_keys:
        (_storage_dir(storage_dir) / key).unlink(missing_ok=True)


def recover_unparsed_sync(session_factory: SessionFactory, storage_dir=None) -> int:
    """Startup sweep: parse anything a crash left in uploaded/parsing. Returns how many were tried."""
    with session_factory() as db:
        ids = list(db.scalars(select(Document.id).where(Document.status.in_(_PENDING))))
    for document_id in ids:
        parse_document_sync(session_factory, document_id, storage_dir)
    return len(ids)


async def parse_document(document_id: str, session_factory: Optional[SessionFactory] = None, storage_dir=None) -> None:
    if session_factory is None:
        from app.db import SessionLocal as session_factory
    await asyncio.to_thread(parse_document_sync, session_factory, document_id, storage_dir)


async def recover_unparsed(session_factory: Optional[SessionFactory] = None, storage_dir=None) -> int:
    if session_factory is None:
        from app.db import SessionLocal as session_factory
    return await asyncio.to_thread(recover_unparsed_sync, session_factory, storage_dir)
