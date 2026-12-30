# generate_viva: templated objective-addressed questions (free, cache re-read) + validated/fallback
# LLM-generated leftover-item questions. Never argues, never compares - just turns a verbatim
# statement into a question, or stitches two verbatim quotes together.
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import (
    Base, Document, DocumentStatus, Job, JobStatus, JobType, LedgerItem, LedgerKind, Section, VivaQuestion,
)
from app.llm.gateway import LLMGateway
from app.llm.providers import MockProvider
from app.pipeline.audit_checks import CrossCheckStage
from app.pipeline.viva import GenerateVivaQuestionsStage
from app.pipeline.worker import run_job, utcnow

CFG = SimpleNamespace(JOB_TOKEN_BUDGET=100000, JOB_MAX_ATTEMPTS=3, STALE_JOB_SECONDS=300,
                      JOB_POLL_INTERVAL_SECONDS=0.01, LLM_SMALL_MODEL="s", LLM_MID_MODEL="m",
                      LLM_LARGE_MODEL="l", GLOBAL_LLM_KILL_SWITCH=False, MAX_LLM_INPUT_TOKENS=4000,
                      MAX_LLM_OUTPUT_TOKENS=2000, LLM_TIMEOUT_SECONDS=30)


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def setup(sf, extra_ledger=()):
    ids = {k: str(uuid4()) for k in ("doc", "intro", "results")}
    with sf() as db:
        db.add(Document(id=ids["doc"], project_id="p", owner_id="u", version_no=1, storage_key=str(uuid4()),
                        file_hash="h", status=DocumentStatus.ANALYSING))
        db.add(Section(id=ids["intro"], document_id=ids["doc"], kind="chapter", title="Introduction", order=0,
                       text="t", text_hash="h", stable_key="intro"))
        db.add(Section(id=ids["results"], document_id=ids["doc"], kind="chapter", title="Results", order=1,
                       text="t", text_hash="h", stable_key="results"))
        db.add(LedgerItem(document_id=ids["doc"], section_id=ids["intro"], kind=LedgerKind.OBJECTIVE,
                          label="Objective 1", text="To examine remote work and team cohesion.",
                          normalised_value="x", source_hash="o1", extractor_version="v1"))
        db.add(LedgerItem(document_id=ids["doc"], section_id=ids["results"], kind=LedgerKind.FINDING,
                          label="Finding 1", text="Remote work reduces team cohesion significantly.",
                          normalised_value="x", source_hash="f1", extractor_version="v1"))
        for kind, text in extra_ledger:
            db.add(LedgerItem(document_id=ids["doc"], section_id=ids["results"], kind=kind, label="x", text=text,
                              normalised_value=text.lower(), source_hash=str(uuid4()), extractor_version="v1"))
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


async def run(sf, job, stages, provider):
    return await run_job(job, session_factory=sf, stages=stages, gateway=LLMGateway(provider, CFG),
                         settings=CFG, heartbeat_seconds=5)


def viva_questions(sf, doc):
    with sf() as db:
        return db.scalars(select(VivaQuestion).where(VivaQuestion.document_id == doc)).all()


@pytest.mark.asyncio
async def test_addressed_objective_becomes_a_templated_question_with_no_new_llm_call(sf):
    ids = setup(sf)
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = viva_questions(sf, ids["doc"])
    assert len(got) == 1
    assert got[0].source_kind == "objective_addressed"
    assert "To examine remote work and team cohesion." in got[0].question
    assert "Remote work reduces team cohesion significantly." in got[0].question


@pytest.mark.asyncio
async def test_leftover_ledger_item_gets_a_validated_model_question(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.LIMITATION, "This study was limited to a single urban hospital setting only."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "Why did you limit the study to one hospital setting?"},
    })
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind: q for q in viva_questions(sf, ids["doc"])}
    assert got["ledger_item"].question == "Why did you limit the study to one hospital setting?"


@pytest.mark.asyncio
async def test_invalid_model_output_falls_back_to_a_fixed_template(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.LIMITATION, "This study was limited to a single urban hospital setting only."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "This is better than other approaches"},
    })
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind: q for q in viva_questions(sf, ids["doc"])}
    assert got["ledger_item"].question == (
        'What is the basis for this statement: "This study was limited to a single urban hospital setting only."?')


@pytest.mark.asyncio
async def test_methodology_caveat_fires_with_evidence_and_version_stamp(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.DESIGN, "This study used a self-reported questionnaire design."),
    ])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind: q for q in viva_questions(sf, ids["doc"])}
    caveat = got["methodology_caveat"]
    assert "self-reported questionnaire design" in caveat.question
    assert caveat.evidence[0]["caveat_key"] == "self_report_survey"
    assert caveat.evidence[0]["caveats_version"] == "methodology-caveats-v1"


@pytest.mark.asyncio
async def test_mitigation_documented_in_limitations_suppresses_the_caveat(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.DESIGN, "This study used a self-reported questionnaire design."),
        (LedgerKind.LIMITATION, "We acknowledge possible social desirability bias in self-reported responses."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "Why does this matter for your study?"},
    })
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind for q in viva_questions(sf, ids["doc"])}
    assert "methodology_caveat" not in got


@pytest.mark.asyncio
async def test_disabled_caveat_key_is_suppressed_via_kill_switch(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.DESIGN, "This study used a self-reported questionnaire design."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "Why does this matter for your study?"},
    })
    custom_cfg = SimpleNamespace(**vars(CFG), DISABLED_VIVA_CAVEATS=["self_report_survey"])
    assert await run_job(ids["job"], session_factory=sf, stages=[CrossCheckStage(), GenerateVivaQuestionsStage()],
                          gateway=LLMGateway(provider, CFG), settings=custom_cfg,
                          heartbeat_seconds=5) == "completed"
    got = {q.source_kind for q in viva_questions(sf, ids["doc"])}
    assert "methodology_caveat" not in got


@pytest.mark.asyncio
async def test_generic_significance_statement_is_filtered_from_objective_track(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.OBJECTIVE, "This study contributes to the body of knowledge in this field."),
    ])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = [q for q in viva_questions(sf, ids["doc"]) if q.source_kind == "objective_addressed"]
    assert len(got) == 1
    assert "remote work and team cohesion" in got[0].question.lower()


@pytest.mark.asyncio
async def test_demonstrative_heavy_model_output_falls_back_to_the_fixed_template(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.LIMITATION, "This study was limited to a single urban hospital setting only."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "What do these specific findings mean for your field?"},
    })
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind: q for q in viva_questions(sf, ids["doc"])}
    assert got["ledger_item"].question == (
        'What is the basis for this statement: "This study was limited to a single urban hospital setting only."?')


@pytest.mark.asyncio
async def test_expanded_generic_phrases_are_filtered_from_objective_track(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.OBJECTIVE, "Methodologically, it extends current practice and is expected to make important contributions to the field."),
    ])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = [q for q in viva_questions(sf, ids["doc"]) if q.source_kind == "objective_addressed"]
    assert len(got) == 1
    assert "remote work and team cohesion" in got[0].question.lower()


@pytest.mark.asyncio
async def test_objective_cards_are_hard_capped(sf):
    extra = [(LedgerKind.OBJECTIVE, f"To examine topic {word} in this context.")
             for word in ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf")]
    ids = setup(sf, extra_ledger=extra)
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = [q for q in viva_questions(sf, ids["doc"]) if q.source_kind == "objective_addressed"]
    assert len(got) == 6


@pytest.mark.asyncio
async def test_textbook_truism_without_a_study_anchor_gets_no_card(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.LIMITATION, "Machine learning models are highly dependent on the quality of available data."),
    ])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = [q for q in viva_questions(sf, ids["doc"]) if q.source_kind == "ledger_item"]
    assert len(got) == 0


@pytest.mark.asyncio
async def test_double_negative_model_output_falls_back_to_the_fixed_template(sf):
    ids = setup(sf, extra_ledger=[
        (LedgerKind.LIMITATION, "The results do not indicate that the intervention significantly reduced costs."),
    ])
    provider = MockProvider({
        "cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]},
        "generate_viva_question": lambda s, u: {"question": "Why do the findings fail to indicate that costs did not decrease?"},
    })
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    got = {q.source_kind: q for q in viva_questions(sf, ids["doc"])}
    assert got["ledger_item"].question == (
        'What is the basis for this statement: "The results do not indicate that the intervention significantly reduced costs."?')


@pytest.mark.asyncio
async def test_rerun_replaces_instead_of_duplicating(sf):
    ids = setup(sf)
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run(sf, ids["job"], [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    assert len(viva_questions(sf, ids["doc"])) == 1
    job2 = new_job(sf, ids["doc"])
    assert await run(sf, job2, [CrossCheckStage(), GenerateVivaQuestionsStage()], provider) == "completed"
    assert len(viva_questions(sf, ids["doc"])) == 1
