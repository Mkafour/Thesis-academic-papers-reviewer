# The job worker against an in-memory SQLite database. No model needed.
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.llm.types import LLMUnavailable
from app.models import Base, Document, DocumentStatus, Job, JobStatus, JobType, Section
from app.pipeline.stages import IngestStage, SegmentStage, default_stages, load_chunks
from app.pipeline.worker import (
    AuditWorker, Stage, StageError, claim_next_job, reclaim_stale_jobs, run_job, utcnow,
)

SETTINGS = SimpleNamespace(JOB_TOKEN_BUDGET=1000, JOB_MAX_ATTEMPTS=3, STALE_JOB_SECONDS=300,
                           JOB_POLL_INTERVAL_SECONDS=0.01)
_counter = iter(range(1, 10_000))


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def make_doc(sf, status=DocumentStatus.ANALYSING):
    with sf() as db:
        doc = Document(id=str(uuid4()), project_id="p", owner_id="u", version_no=next(_counter),
                       storage_key=str(uuid4()), file_hash="h", status=status)
        db.add(doc)
        db.commit()
        return doc.id


def add_sections(sf, doc_id, specs):
    with sf() as db:
        for i, (kind, key, sentences) in enumerate(specs):
            text = " ".join(f"This is sentence number {n} about remote work." for n in range(sentences))
            db.add(Section(document_id=doc_id, kind=kind, title=key, order=i, text=text,
                           text_hash=f"h{i}", stable_key=key))
        db.commit()


def make_job(sf, doc_id, status=JobStatus.QUEUED, queued_at=None, attempts=0, heartbeat_at=None, jtype=JobType.AUDIT):
    with sf() as db:
        job = Job(type=jtype, document_id=doc_id, owner_id="u", status=status, input_hash="h", stage_progress={},
                  attempts=attempts, queued_at=queued_at or utcnow(), heartbeat_at=heartbeat_at)
        db.add(job)
        db.commit()
        return job.id


def get_job(sf, job_id):
    with sf() as db:
        return db.get(Job, job_id)


def get_doc(sf, doc_id):
    with sf() as db:
        return db.get(Document, doc_id)


class Ok(Stage):
    def __init__(self, name):
        self.name, self.ran = name, 0

    async def run(self, ctx):
        self.ran += 1


class Boom(Stage):
    def __init__(self, name, exc):
        self.name, self.exc = name, exc

    async def run(self, ctx):
        raise self.exc


async def go(sf, job_id, stages, **kw):
    return await run_job(job_id, session_factory=sf, stages=stages, gateway=None, settings=SETTINGS,
                         heartbeat_seconds=kw.pop("heartbeat_seconds", 5), **kw)


# ---------------------------------------------------------------- claiming

def test_claim_takes_the_oldest_job_first_and_marks_it_running(sf):
    d = make_doc(sf)
    old = make_job(sf, d, queued_at=utcnow() - timedelta(minutes=5))
    new = make_job(sf, d, queued_at=utcnow() - timedelta(minutes=1))
    assert claim_next_job(sf) == old
    j = get_job(sf, old)
    assert j.status == JobStatus.RUNNING and j.attempts == 1 and j.started_at and j.heartbeat_at
    assert claim_next_job(sf) == new
    assert claim_next_job(sf) is None  # nothing left, and running jobs are never claimed twice


def test_claim_ignores_future_and_non_audit_jobs(sf):
    d = make_doc(sf)
    make_job(sf, d, queued_at=utcnow() + timedelta(minutes=5))
    make_job(sf, d, jtype=JobType.RETENTION)
    assert claim_next_job(sf) is None


# ---------------------------------------------------------------- stale reclaim

def test_stale_jobs_are_requeued_then_failed_after_max_attempts(sf):
    d1, d2, d3 = make_doc(sf), make_doc(sf), make_doc(sf)
    old = utcnow() - timedelta(minutes=10)
    stale = make_job(sf, d1, JobStatus.RUNNING, attempts=1, heartbeat_at=old)
    fresh = make_job(sf, d2, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    exhausted = make_job(sf, d3, JobStatus.RUNNING, attempts=3, heartbeat_at=old)
    assert reclaim_stale_jobs(sf, 300, 3) == (1, 1)
    assert get_job(sf, stale).status == JobStatus.QUEUED
    assert get_job(sf, fresh).status == JobStatus.RUNNING
    j = get_job(sf, exhausted)
    assert j.status == JobStatus.FAILED and j.error_code == "stale_too_many_attempts"
    assert get_doc(sf, d3).status == DocumentStatus.OUTLINE_READY


# ---------------------------------------------------------------- running a job

@pytest.mark.asyncio
async def test_successful_job_completes_and_document_becomes_ready(sf):
    d = make_doc(sf)
    make_job(sf, d)
    job_id = claim_next_job(sf)
    assert await go(sf, job_id, [Ok("a"), Ok("b")]) == "completed"
    j = get_job(sf, job_id)
    assert j.status == JobStatus.COMPLETED and j.completed_at
    assert j.stage_progress == {"a": "completed", "b": "completed"}
    assert get_doc(sf, d).status == DocumentStatus.READY


@pytest.mark.asyncio
async def test_job_that_is_not_running_is_skipped(sf):
    job_id = make_job(sf, make_doc(sf))
    assert await go(sf, job_id, [Ok("a")]) == "skipped"
    assert get_job(sf, job_id).status == JobStatus.QUEUED


@pytest.mark.asyncio
async def test_known_stage_failure_stops_the_job_and_frees_the_document(sf):
    d = make_doc(sf)
    job_id = make_job(sf, d, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    c = Ok("c")
    assert await go(sf, job_id, [Ok("a"), Boom("b", StageError("no_sections")), c]) == "failed"
    j = get_job(sf, job_id)
    assert j.status == JobStatus.FAILED and j.error_code == "no_sections"
    assert j.stage_progress == {"a": "completed", "b": "failed", "c": "pending"} and c.ran == 0
    assert get_doc(sf, d).status == DocumentStatus.OUTLINE_READY


@pytest.mark.asyncio
async def test_unexpected_errors_get_a_generic_code(sf):
    job_id = make_job(sf, make_doc(sf), JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, job_id, [Boom("a", RuntimeError("SECRET dissertation text"))]) == "failed"
    assert get_job(sf, job_id).error_code == "pipeline_error"


@pytest.mark.asyncio
async def test_temporary_model_problems_are_retried_later_then_fail(sf):
    d = make_doc(sf)
    first = make_job(sf, d, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, first, [Boom("a", LLMUnavailable("down"))]) == "requeued"
    j = get_job(sf, first)
    assert j.status == JobStatus.QUEUED and j.queued_at > utcnow()
    assert get_doc(sf, d).status == DocumentStatus.ANALYSING
    last = make_job(sf, d, JobStatus.RUNNING, attempts=3, heartbeat_at=utcnow())
    assert await go(sf, last, [Boom("a", LLMUnavailable("down"))]) == "failed"
    assert get_job(sf, last).error_code == "llm_unavailable"


@pytest.mark.asyncio
async def test_heartbeat_keeps_a_slow_job_fresh(sf):
    class Slow(Stage):
        name = "slow"

        async def run(self, ctx):
            await asyncio.sleep(0.3)

    job_id = make_job(sf, make_doc(sf), JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow() - timedelta(minutes=10))
    started = utcnow()
    assert await go(sf, job_id, [Slow()], heartbeat_seconds=0.05) == "completed"
    assert get_job(sf, job_id).heartbeat_at >= started


@pytest.mark.asyncio
async def test_a_job_taken_over_elsewhere_is_not_overwritten(sf):
    class Steal(Stage):
        name = "steal"

        async def run(self, ctx):
            with ctx.session_factory() as db:
                db.execute(update(Job).where(Job.id == ctx.job_id).values(status=JobStatus.QUEUED))
                db.commit()
            await asyncio.sleep(0.3)

    d = make_doc(sf)
    job_id = make_job(sf, d, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, job_id, [Steal()], heartbeat_seconds=0.05) == "lost"
    assert get_job(sf, job_id).status == JobStatus.QUEUED
    assert get_doc(sf, d).status == DocumentStatus.ANALYSING


@pytest.mark.asyncio
async def test_stages_get_progress_reporting_and_the_job_token_budget(sf):
    seen = {}

    class Probe(Stage):
        name = "probe"

        async def run(self, ctx):
            await ctx.set_progress(2, 5)
            seen["limit"] = ctx.budget.limit

    job_id = make_job(sf, make_doc(sf), JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    await go(sf, job_id, [Probe()])
    j = get_job(sf, job_id)
    assert (j.section_progress_current, j.section_progress_total) == (2, 5)
    assert seen["limit"] == SETTINGS.JOB_TOKEN_BUDGET


# ---------------------------------------------------------------- the loop

@pytest.mark.asyncio
async def test_worker_loop_processes_queued_jobs_and_stops_on_cancel(sf):
    d = make_doc(sf)
    job_id = make_job(sf, d)
    worker = AuditWorker(sf, [Ok("a")], lambda: None, SETTINGS, heartbeat_seconds=5)
    assert await AuditWorker(sf, [Ok("a")], lambda: None, SETTINGS).run_once() == "completed"
    again = make_job(sf, make_doc(sf))
    task = asyncio.create_task(worker.run_forever())
    for _ in range(100):
        await asyncio.sleep(0.02)
        if get_job(sf, again).status == JobStatus.COMPLETED:
            break
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert get_job(sf, job_id).status == JobStatus.COMPLETED
    assert get_job(sf, again).status == JobStatus.COMPLETED


@pytest.mark.asyncio
async def test_empty_queue_returns_none(sf):
    assert await AuditWorker(sf, [Ok("a")], lambda: None, SETTINGS).run_once() is None


# ---------------------------------------------------------------- the real stages

def test_segment_plan_skips_references_front_matter_and_tiny_sections(sf):
    d = make_doc(sf)
    add_sections(sf, d, [("front_matter", "fm", 20), ("chapter", "ch1", 20), ("references", "refs", 60),
                         ("chapter", "ch2", 2), ("appendix", "appendix-a", 30)])
    chunks = load_chunks(sf, d)
    assert chunks and {c.stable_key for c in chunks} == {"ch1"}


@pytest.mark.asyncio
async def test_ingest_and_segment_run_end_to_end(sf):
    d = make_doc(sf)
    add_sections(sf, d, [("chapter", "ch1", 30), ("chapter", "ch2", 30)])
    job_id = make_job(sf, d, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, job_id, [IngestStage(), SegmentStage()]) == "completed"
    j = get_job(sf, job_id)
    assert j.stage_progress == {"ingest": "completed", "segment": "completed"}
    assert j.section_progress_total == len(load_chunks(sf, d)) > 0


@pytest.mark.asyncio
async def test_documents_without_sections_or_analysable_text_fail_with_clear_codes(sf):
    empty = make_doc(sf)
    j1 = make_job(sf, empty, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, j1, [IngestStage(), SegmentStage()]) == "failed"
    assert get_job(sf, j1).error_code == "no_sections"

    refs_only = make_doc(sf)
    add_sections(sf, refs_only, [("references", "refs", 50)])
    j2 = make_job(sf, refs_only, JobStatus.RUNNING, attempts=1, heartbeat_at=utcnow())
    assert await go(sf, j2, [IngestStage(), SegmentStage()]) == "failed"
    assert get_job(sf, j2).error_code == "nothing_to_analyse"
