# The database-backed report: ordering, summary, filters, ownership, actions.
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import (
    Base, Document, DocumentStatus, Finding, FindingCategory, FindingSeverity, FindingStatus, Section,
)
from app.services.report_service import RealReportService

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
        specs = [("no_limitations", FindingCategory.ARGUMENT, FindingSeverity.LOW, 0.9),
                 ("no_objectives_or_questions", FindingCategory.STRUCTURE, FindingSeverity.HIGH, 0.6),
                 ("listed_not_cited", FindingCategory.REFERENCING, FindingSeverity.MEDIUM, 0.8),
                 ("cited_not_listed", FindingCategory.REFERENCING, FindingSeverity.HIGH, 0.9)]
        for ftype, cat, sev, conf in specs:
            db.add(Finding(id=ftype, document_id=doc, owner_id=ME, category=cat, type=ftype, severity=sev,
                           confidence=conf, explanation="e", examiner_question="q", prompt_version="rules-v1",
                           model="rules", fingerprint=ftype, first_seen_document_id=doc,
                           evidence=[{"section_id": section, "section_title": "", "quote": "A quote."}]))
        db.commit()
    return doc, section


@pytest.mark.asyncio
async def test_findings_are_ordered_by_severity_then_confidence_and_summarised(sf):
    doc, _ = make(sf)
    report = await RealReportService(sf).get_report(ME, doc, {})
    assert [f.type for f in report.findings] == ["cited_not_listed", "no_objectives_or_questions",
                                                 "listed_not_cited", "no_limitations"]
    s = report.summary
    assert (s["high"], s["medium"], s["low"], s["total"]) == (2, 1, 1, 4)
    assert "no clear objectives or questions" in s["reasons"] and len(s["reasons"]) <= 3


@pytest.mark.asyncio
async def test_evidence_carries_the_section_title(sf):
    doc, section = make(sf)
    first = (await RealReportService(sf).get_report(ME, doc, {})).findings[0]
    assert first.evidence == [{"section_id": section, "section_title": "Results", "quote": "A quote."}]
    assert first.document_id == doc


@pytest.mark.asyncio
async def test_filters_apply_and_unknown_values_are_ignored(sf):
    doc, _ = make(sf)
    service = RealReportService(sf)
    only = await service.get_report(ME, doc, {"category": "referencing", "severity": "high"})
    assert [f.type for f in only.findings] == ["cited_not_listed"]
    assert only.filters == {"category": "referencing", "severity": "high", "status": ""}
    junk = await service.get_report(ME, doc, {"category": "Objectives", "severity": "scary"})
    assert len(junk.findings) == 4 and junk.filters["category"] == ""


@pytest.mark.asyncio
async def test_other_users_see_nothing_and_cannot_change_findings(sf):
    doc, _ = make(sf)
    service = RealReportService(sf)
    with pytest.raises(LookupError):
        await service.get_report(OTHER, doc, {})
    with pytest.raises(ValueError):
        await service.update_finding_status(OTHER, "no_limitations", "dismissed", None)
    with pytest.raises(LookupError):
        await service.get_report(ME, "no-such-document", {})


@pytest.mark.asyncio
async def test_status_changes_notes_and_reopening(sf):
    doc, _ = make(sf)
    service = RealReportService(sf)
    view = await service.update_finding_status(ME, "no_limitations", "disputed", "I discuss this in chapter 6.")
    assert view.status == "disputed" and view.user_note == "I discuss this in chapter 6."
    again = await service.update_finding_status(ME, "no_limitations", "acknowledged", None)   # blank click keeps the note
    assert again.status == "acknowledged" and again.user_note == "I discuss this in chapter 6."
    await service.update_finding_status(ME, "no_limitations", "dismissed", "")
    report = await service.get_report(ME, doc, {})
    assert report.summary["total"] == 3 and report.summary["dismissed"] == 1 and len(report.findings) == 4
    reopened = await service.update_finding_status(ME, "no_limitations", "open", None)
    assert reopened.status == "open" and reopened.user_note is None
    with pytest.raises(ValueError):
        await service.update_finding_status(ME, "no_limitations", "banana", None)
