# The audit stages end to end on an in-memory database (no model).
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import (
    Base, Citation, Document, DocumentStatus, Finding, FindingCategory, FindingSeverity, Job, JobStatus, JobType,
    LedgerItem, LedgerKind, ReferenceEntry, Section,
)
from app.pipeline.audit_checks import AssembleReportStage, CrossCheckStage, RuleChecksStage, VerifyStage
from app.pipeline.worker import run_job, utcnow

CFG = SimpleNamespace(JOB_TOKEN_BUDGET=1000, JOB_MAX_ATTEMPTS=3, STALE_JOB_SECONDS=300, JOB_POLL_INTERVAL_SECONDS=0.01)
INTRO = ("Remote work has grown (Smith, 2020). Jones (2019) agrees with this view. Brown et al. (2018) found the "
         "opposite. Lee (2016) is rarely cited. Patel (2021) adds new data.")
RESULTS = ("The results show that remote work reduces cohesion. This proves the hypothesis. "
           "The sample comprised 240 employees. In total 250 respondents completed the survey.")
REFS = ("Smith, J. (2020). Title one. Journal A.\nJones, B. (2019). Title two. Journal B.\n"
        "Brown, C. (2017). Title three. Journal C.\nZed, Z. (2015). Never cited paper. Journal D.")
STAGES = lambda: [RuleChecksStage(), CrossCheckStage(), VerifyStage(), AssembleReportStage()]


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def setup(sf):
    ids = {k: str(uuid4()) for k in ("doc", "intro", "results", "refs")}
    with sf() as db:
        db.add(Document(id=ids["doc"], project_id="p", owner_id="u", version_no=1, storage_key=str(uuid4()),
                        file_hash="h", status=DocumentStatus.ANALYSING))
        for order, (key, kind, title, text) in enumerate([("intro", "chapter", "Introduction", INTRO),
                                                          ("results", "chapter", "Results", RESULTS),
                                                          ("refs", "references", "References", REFS)]):
            db.add(Section(id=ids[key], document_id=ids["doc"], kind=kind, title=title, order=order, text=text,
                           text_hash=key, stable_key=key))
        for kind, text in [(LedgerKind.FINDING, "The results show that remote work reduces cohesion."),
                           (LedgerKind.SAMPLE_SIZE, "The sample comprised 240 employees."),
                           (LedgerKind.SAMPLE_SIZE, "In total 250 respondents completed the survey.")]:
            db.add(LedgerItem(document_id=ids["doc"], section_id=ids["results"], kind=kind, label="x", text=text,
                              normalised_value=text.lower(), source_hash="x", extractor_version="v1"))
        job = Job(type=JobType.AUDIT, document_id=ids["doc"], owner_id="u", status=JobStatus.RUNNING, input_hash="h",
                  stage_progress={}, attempts=1, queued_at=utcnow(), heartbeat_at=utcnow())
        db.add(job)
        db.commit()
        ids["job"] = job.id
    return ids


def new_job(sf, doc):
    with sf() as db:
        job = Job(type=JobType.AUDIT, document_id=doc, owner_id="u", status=JobStatus.RUNNING, input_hash="h",
                  stage_progress={}, attempts=1, queued_at=utcnow(), heartbeat_at=utcnow())
        db.add(job)
        db.commit()
        return job.id


async def run(sf, job, stages):
    return await run_job(job, session_factory=sf, stages=stages, gateway=None, settings=CFG, heartbeat_seconds=5)


def findings(sf, doc):
    with sf() as db:
        return db.scalars(select(Finding).where(Finding.document_id == doc)).all()


@pytest.mark.asyncio
async def test_stages_produce_verified_findings_with_exact_evidence(sf):
    ids = setup(sf)
    assert await run(sf, ids["job"], STAGES()) == "completed"
    got = findings(sf, ids["doc"])
    assert {f.type for f in got} == {
        "no_objectives_or_questions", "results_without_method", "no_limitations", "cited_not_listed",
        "citation_year_mismatch", "listed_not_cited", "overstated_certainty", "inconsistent_sample_size"}
    for f in got:
        assert f.owner_id == "u" and f.model == "rules" and len(f.fingerprint) == 64
        assert f.first_seen_document_id == ids["doc"] and isinstance(f.category, FindingCategory)
        assert isinstance(f.severity, FindingSeverity)
    certainty = next(f for f in got if f.type == "overstated_certainty")
    assert certainty.evidence == [{"section_id": ids["results"], "section_title": "Results",
                                   "quote": "This proves the hypothesis."}]
    with sf() as db:
        assert len(db.scalars(select(ReferenceEntry)).all()) == 4
        cites = db.scalars(select(Citation)).all()
        assert len(cites) == 5 and sum(c.matched for c in cites) == 2


@pytest.mark.asyncio
async def test_rerunning_does_not_duplicate_findings_or_citations(sf):
    ids = setup(sf)
    await run(sf, ids["job"], STAGES())
    first = len(findings(sf, ids["doc"]))
    await run(sf, new_job(sf, ids["doc"]), STAGES())
    assert len(findings(sf, ids["doc"])) == first
    with sf() as db:
        assert len(db.scalars(select(ReferenceEntry)).all()) == 4 and len(db.scalars(select(Citation)).all()) == 5


@pytest.mark.asyncio
async def test_verify_drops_invented_evidence_but_keeps_absence_findings(sf):
    ids = setup(sf)
    fake = [{"section_id": ids["results"], "section_title": "Results", "quote": "This sentence is nowhere in the text."}]
    with sf() as db:
        for ftype, evidence in (("results_without_method", fake), ("no_limitations", [])):
            db.add(Finding(document_id=ids["doc"], owner_id="u", category=FindingCategory.METHODOLOGY, type=ftype,
                           severity=FindingSeverity.HIGH, confidence=0.5, explanation="e", evidence=evidence,
                           examiner_question="q", prompt_version="rules-v1", model="rules", fingerprint=ftype,
                           first_seen_document_id=ids["doc"]))
        db.commit()
    assert await run(sf, ids["job"], [VerifyStage()]) == "completed"
    assert {f.type for f in findings(sf, ids["doc"])} == {"no_limitations"}


@pytest.mark.asyncio
async def test_duplicate_fingerprints_are_removed(sf):
    ids = setup(sf)
    with sf() as db:
        for _ in range(2):
            db.add(Finding(document_id=ids["doc"], owner_id="u", category=FindingCategory.ARGUMENT, type="no_limitations",
                           severity=FindingSeverity.LOW, confidence=0.5, explanation="e", evidence=[], examiner_question="q",
                           prompt_version="rules-v1", model="rules", fingerprint="same", first_seen_document_id=ids["doc"]))
        db.commit()
    await run(sf, ids["job"], [AssembleReportStage()])
    assert len(findings(sf, ids["doc"])) == 1
