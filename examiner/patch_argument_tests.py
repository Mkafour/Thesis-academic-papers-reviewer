"""
Fixes the cannot_tell roll-up threshold (was floor, should be ceiling - "at least half" of 3 asks
is 2, not 1) and appends real tests for the new objectives/findings "argument" cross-check.

Idempotent. Run from the `examiner` project root:

    python patch_argument_tests.py
    python -m pytest -q
"""
from pathlib import Path

AUDIT = Path("app/pipeline/audit_checks.py")
TEST = Path("tests/unit/test_pipeline_audit_stages.py")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"skip (already applied): {label}")
        return text
    count = text.count(old)
    assert count == 1, f"expected exactly 1 match for {label!r}, found {count}"
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- fix the off-by-one

src = AUDIT.read_text()
src = replace_once(
    src,
    '    if cannot_tell_count and cannot_tell_count >= max(1, len(asks) // 2):\n',
    '    if cannot_tell_count and cannot_tell_count >= max(1, (len(asks) + 1) // 2):  # ceiling: "at least half"\n',
    "audit_checks.py: fix cannot_tell roll-up threshold (ceiling, not floor)",
)
AUDIT.write_text(src)

# ---------------------------------------------------------------- append tests

test_src = TEST.read_text()
MARKER = "objectives/findings \"argument\" cross-check"
if MARKER in test_src:
    print("skip (already applied): test_pipeline_audit_stages.py alignment tests")
else:
    test_src = replace_once(
        test_src,
        'from app.pipeline.audit_checks import AssembleReportStage, CrossCheckStage, RuleChecksStage, VerifyStage\n'
        'from app.pipeline.worker import run_job, utcnow\n',
        'from app.llm.gateway import LLMGateway\n'
        'from app.llm.providers import MockProvider\n'
        'from app.pipeline.audit_checks import AssembleReportStage, CrossCheckStage, RuleChecksStage, VerifyStage\n'
        'from app.pipeline.worker import run_job, utcnow\n',
        "test_pipeline_audit_stages.py: import LLMGateway/MockProvider",
    )

    test_src += '''

# ---------------------------------------------------------------- objectives/findings "argument" cross-check

ALIGN_CFG = SimpleNamespace(JOB_TOKEN_BUDGET=100000, JOB_MAX_ATTEMPTS=3, STALE_JOB_SECONDS=300,
                            JOB_POLL_INTERVAL_SECONDS=0.01, LLM_SMALL_MODEL="s", LLM_MID_MODEL="m",
                            LLM_LARGE_MODEL="l", GLOBAL_LLM_KILL_SWITCH=False, MAX_LLM_INPUT_TOKENS=4000,
                            MAX_LLM_OUTPUT_TOKENS=2000, LLM_TIMEOUT_SECONDS=30)


def setup_alignment(sf, objective_texts):
    """Same document/section shape as setup(), plus caller-supplied objective ledger rows. Each text is a
    real substring of INTRO, so a VerifyStage run keeps their evidence instead of dropping it."""
    ids = setup(sf)
    with sf() as db:
        for i, text in enumerate(objective_texts):
            db.add(LedgerItem(document_id=ids["doc"], section_id=ids["intro"], kind=LedgerKind.OBJECTIVE,
                              label=f"Objective {i + 1}", text=text, normalised_value=text.lower(),
                              source_hash=f"obj{i}", extractor_version="v1"))
        db.commit()
    return ids


async def run_with_gateway(sf, job, stages, provider):
    return await run_job(job, session_factory=sf, stages=stages, gateway=LLMGateway(provider, ALIGN_CFG),
                         settings=ALIGN_CFG, heartbeat_seconds=5)


@pytest.mark.asyncio
async def test_not_addressed_verdict_creates_a_capped_argument_finding(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020)."])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "not_addressed", "matched_items": []}})
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage(), VerifyStage()], provider) == "completed"
    got = [f for f in findings(sf, ids["doc"]) if f.type == "objective_not_addressed"]
    assert len(got) == 1
    f = got[0]
    assert f.category == FindingCategory.ARGUMENT
    assert f.model == "m" and f.prompt_version == "argument-v1"
    assert f.confidence <= 0.6 and f.severity != FindingSeverity.HIGH
    assert any(e["quote"] == "Remote work has grown (Smith, 2020)." and e["role"] == "objective" for e in f.evidence)


@pytest.mark.asyncio
async def test_addressed_verdict_creates_no_finding(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020)."])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "addressed", "matched_items": [1]}})
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage()], provider) == "completed"
    assert not [f for f in findings(sf, ids["doc"])
                if f.type in ("objective_not_addressed", "objective_alignment_unclear")]


@pytest.mark.asyncio
async def test_cannot_tell_rolls_up_into_one_meta_finding_and_survives_verify(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020).", "Jones (2019) agrees with this view."])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "cannot_tell", "matched_items": []}})
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage(), VerifyStage()], provider) == "completed"
    got = [f for f in findings(sf, ids["doc"]) if f.type == "objective_alignment_unclear"]
    assert len(got) == 1 and got[0].evidence == [] and got[0].category == FindingCategory.ARGUMENT


@pytest.mark.asyncio
async def test_one_cannot_tell_out_of_three_is_not_half_so_it_does_not_roll_up(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020).", "Jones (2019) agrees with this view.",
                               "Brown et al. (2018) found the opposite."])
    replies = iter([{"verdict": "addressed", "matched_items": [1]}, {"verdict": "addressed", "matched_items": [1]},
                    {"verdict": "cannot_tell", "matched_items": []}])
    provider = MockProvider({"cross_check_alignment": lambda s, u: next(replies)})
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage()], provider) == "completed"
    assert not [f for f in findings(sf, ids["doc"]) if f.type == "objective_alignment_unclear"]


@pytest.mark.asyncio
async def test_two_cannot_tell_out_of_three_is_at_least_half_so_it_rolls_up(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020).", "Jones (2019) agrees with this view.",
                               "Brown et al. (2018) found the opposite."])
    replies = iter([{"verdict": "addressed", "matched_items": [1]}, {"verdict": "cannot_tell", "matched_items": []},
                    {"verdict": "cannot_tell", "matched_items": []}])
    provider = MockProvider({"cross_check_alignment": lambda s, u: next(replies)})
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage()], provider) == "completed"
    assert len([f for f in findings(sf, ids["doc"]) if f.type == "objective_alignment_unclear"]) == 1


@pytest.mark.asyncio
async def test_alignment_check_is_cached_on_rerun(sf):
    ids = setup_alignment(sf, ["Remote work has grown (Smith, 2020)."])
    provider = MockProvider({"cross_check_alignment": lambda s, u: {"verdict": "not_addressed", "matched_items": []}})
    await run_with_gateway(sf, ids["job"], [CrossCheckStage()], provider)
    await run_with_gateway(sf, new_job(sf, ids["doc"]), [CrossCheckStage()], provider)
    assert len(provider.calls) == 1  # second run came from the cache


@pytest.mark.asyncio
async def test_no_objectives_skips_the_alignment_check_entirely(sf):
    ids = setup(sf)  # setup() has no objective/research_question ledger items
    provider = MockProvider()  # no handlers registered - would raise LLMUnavailable if ever called
    assert await run_with_gateway(sf, ids["job"], [CrossCheckStage()], provider) == "completed"
    assert provider.calls == []
'''
    TEST.write_text(test_src)

print("done.")
