# Ledger extraction with a mock model: exact-sentence copying, caching, call logging, failure handling.
import itertools
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.llm.gateway import LLMGateway
from app.llm.providers import MockProvider
from app.llm.types import LLMUnavailable
from app.models import (
    Base, Document, DocumentStatus, Job, JobStatus, JobType, LedgerItem, LedgerKind, LLMCall, Section,
)
from app.pipeline.ledger import KIND_VALUES, ExtractLedgerStage
from app.pipeline.stages import IngestStage, SegmentStage, load_chunks
from app.pipeline.worker import run_job, utcnow

CFG = SimpleNamespace(JOB_TOKEN_BUDGET=100000, JOB_MAX_ATTEMPTS=3, STALE_JOB_SECONDS=300,
                      JOB_POLL_INTERVAL_SECONDS=0.01, LLM_SMALL_MODEL="s", LLM_MID_MODEL="m", LLM_LARGE_MODEL="l",
                      GLOBAL_LLM_KILL_SWITCH=False, MAX_LLM_INPUT_TOKENS=4000, MAX_LLM_OUTPUT_TOKENS=2000,
                      LLM_TIMEOUT_SECONDS=30)
GOOD = {"items": [{"kind": "objective", "sentence": 1}, {"kind": "finding", "sentence": 2},
                  {"kind": "objective", "sentence": 3}, {"kind": "claim", "sentence": 99},
                  {"kind": "objective", "sentence": 1}]}
_counter = iter(range(1, 10_000))


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def sentence(n):
    return f"This is sentence number {n} about remote work."


def setup(sf, sentences=10):
    with sf() as db:
        doc = Document(id=str(uuid4()), project_id="p", owner_id="u", version_no=next(_counter),
                       storage_key=str(uuid4()), file_hash="h", status=DocumentStatus.ANALYSING)
        db.add(doc)
        db.add(Section(document_id=doc.id, kind="chapter", title="ch1", order=0,
                       text=" ".join(sentence(n) for n in range(sentences)), text_hash="x", stable_key="ch1"))
        db.commit()
        return doc.id, new_job(sf, doc.id)


def new_job(sf, doc_id, attempts=1):
    with sf() as db:
        job = Job(type=JobType.AUDIT, document_id=doc_id, owner_id="u", status=JobStatus.RUNNING, input_hash="h",
                  stage_progress={}, attempts=attempts, queued_at=utcnow(), heartbeat_at=utcnow())
        db.add(job)
        db.commit()
        return job.id


def items(sf, doc_id):
    with sf() as db:
        return db.scalars(select(LedgerItem).where(LedgerItem.document_id == doc_id).order_by(LedgerItem.label)).all()


async def run(sf, job_id, provider, stage=None, budget=None):
    settings = CFG if budget is None else SimpleNamespace(**{**vars(CFG), "JOB_TOKEN_BUDGET": budget})
    return await run_job(job_id, session_factory=sf, stages=[IngestStage(), SegmentStage(), stage or ExtractLedgerStage()],
                         gateway=LLMGateway(provider, CFG), settings=settings, heartbeat_seconds=5)


def test_kind_list_matches_the_database_enum():
    assert set(KIND_VALUES) == {k.value for k in LedgerKind}


@pytest.mark.asyncio
async def test_items_are_copied_from_the_source_and_labelled(sf):
    doc, job = setup(sf)
    provider = MockProvider({"extract_ledger": lambda s, u: GOOD})
    assert await run(sf, job, provider) == "completed"
    got = {(i.label, i.kind, i.text) for i in items(sf, doc)}
    assert got == {("Objective 1", LedgerKind.OBJECTIVE, sentence(0)),
                   ("Finding 1", LedgerKind.FINDING, sentence(1)),
                   ("Objective 2", LedgerKind.OBJECTIVE, sentence(2))}  # sentence 99 and the duplicate are dropped
    call = provider.calls[0]
    assert call["model"] == "m" and call["schema"] is not None
    assert "[1] " + sentence(0) in call["user"] and "Section title: ch1" in call["user"]


@pytest.mark.asyncio
async def test_extra_text_from_the_model_is_never_stored(sf):
    doc, job = setup(sf)
    reply = {"items": [{"kind": "objective", "sentence": 1, "text": "PWNED", "label": "PWNED"}]}
    await run(sf, job, MockProvider({"extract_ledger": lambda s, u: reply}))
    rows = items(sf, doc)
    assert len(rows) == 1 and rows[0].text == sentence(0) and rows[0].label == "Objective 1"


@pytest.mark.asyncio
async def test_calls_are_logged_and_counted(sf):
    doc, job = setup(sf)
    await run(sf, job, MockProvider({"extract_ledger": lambda s, u: GOOD}))
    with sf() as db:
        calls = db.scalars(select(LLMCall).where(LLMCall.job_id == job)).all()
        assert len(calls) == 1
        c = calls[0]
        assert (c.stage, c.tier, c.model, c.success, c.cost_usd) == ("extract_ledger", "mid", "m", True, 0.0)
        assert c.tokens_in > 0 and db.get(Job, job).llm_call_count == 1


@pytest.mark.asyncio
async def test_rerun_uses_the_cache_and_does_not_duplicate_items(sf):
    doc, job = setup(sf)
    provider = MockProvider({"extract_ledger": lambda s, u: GOOD})
    await run(sf, job, provider)
    await run(sf, new_job(sf, doc), provider)
    assert len(provider.calls) == 1          # second run came from the cache
    assert len(items(sf, doc)) == 3          # and the ledger was rebuilt, not doubled


@pytest.mark.asyncio
async def test_a_bad_chunk_is_skipped_but_the_audit_continues(sf):
    doc, job = setup(sf)
    assert len(load_chunks(sf, doc, 100)) == 2
    replies = itertools.chain(["garbage", "garbage"], itertools.repeat(GOOD))  # chunk 1 fails twice, chunk 2 is fine
    provider = MockProvider({"extract_ledger": lambda s, u: next(replies)})
    assert await run(sf, job, provider, ExtractLedgerStage(max_chunk_tokens=100)) == "completed"
    assert len(items(sf, doc)) > 0
    with sf() as db:
        failed = db.scalars(select(LLMCall).where(LLMCall.success.is_(False))).all()
        assert len(failed) == 1 and failed[0].error_code == "llm_bad_output"


@pytest.mark.asyncio
async def test_job_fails_when_most_chunks_fail(sf):
    doc, job = setup(sf)
    assert await run(sf, job, MockProvider({"extract_ledger": lambda s, u: "garbage"})) == "failed"
    with sf() as db:
        j = db.get(Job, job)
        assert j.error_code == "extraction_failed" and j.stage_progress["extract_ledger"] == "failed"
        assert db.get(Document, doc).status == DocumentStatus.OUTLINE_READY


@pytest.mark.asyncio
async def test_token_budget_stops_the_job_with_its_own_code(sf):
    doc, job = setup(sf)
    assert await run(sf, job, MockProvider({"extract_ledger": lambda s, u: GOOD}), budget=10) == "failed"
    with sf() as db:
        assert db.get(Job, job).error_code == "token_budget_exceeded"
        assert db.scalars(select(LLMCall)).first().error_code == "token_budget_exceeded"


@pytest.mark.asyncio
async def test_model_down_requeues_the_job_for_later(sf):
    doc, job = setup(sf)

    def down(system, user):
        raise LLMUnavailable("down")

    assert await run(sf, job, MockProvider({"extract_ledger": down})) == "requeued"
    with sf() as db:
        assert db.get(Job, job).status == JobStatus.QUEUED


@pytest.mark.asyncio
async def test_all_chunks_of_one_job_share_the_same_system_prompt(sf):
    doc, job = setup(sf)
    provider = MockProvider({"extract_ledger": lambda s, u: GOOD})
    await run(sf, job, provider, ExtractLedgerStage(max_chunk_tokens=100))
    assert len(provider.calls) == 2
    assert provider.calls[0]["system"] == provider.calls[1]["system"]
