"""Viva Prep: grounded practice/defense questions, generated once per audit run (stage 'generate_viva').

Three sources, in order of how much new model work they need:
1. Every open finding's existing examiner_question - already grounded, already stored, read directly
   from Finding at render time (RealVivaService), not duplicated here.
2. Every objective the cross-check stage found "addressed" - the match is already cached by
   CrossCheckStage (see audit_checks.alignment_inputs / _check_alignment); this stage re-reads that
   cache and turns it into a templated question. No new LLM call.
3. Every other ledger item not covered by (1) or (2) - one new, narrowly-scoped LLM call per item,
   capped and phrased by the project's level. The model is only ever asked to turn one sentence into
   one question; it is never asked to judge, compare, or argue.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Dict, List, Tuple

from pydantic import BaseModel
from sqlalchemy import delete

from app.llm.prompts import build_prompt
from app.llm.types import LLMBadOutput, LLMError, LLMRequest
from app.models import VivaQuestion
from app.pipeline.audit_checks import (
    ALIGNMENT_ASK_KINDS, ALIGNMENT_DELIVERY_KINDS, ALIGNMENT_PROMPT_VERSION, ALIGNMENT_STAGE_NAME,
    alignment_inputs, load_inputs,
)
from app.pipeline.ledger import cache_get, cache_put, record_call, _sha
from app.pipeline.rules import LedgerData, _usable, level_key
from app.pipeline.worker import Stage, StageContext
import logging
import re

logger = logging.getLogger(__name__)

VIVA_STAGE_NAME = "generate_viva_question"
VIVA_PROMPT_VERSION = "viva-v3"
VIVA_MIN_WORDS = 8
VIVA_LEFTOVER_FLOOR = 8
VIVA_LEFTOVER_CEILING = 30
VIVA_LEFTOVER_FRACTION = 0.25

PRIORITY_OBJECTIVE = 0
PRIORITY_HYPOTHESIS = 5
PRIORITY_METHOD = 10
PRIORITY_OTHER = 20
VIVA_MAX_MATCHED_SHOWN = 3
_METHOD_KINDS = {"design", "sampling", "sample_size", "instrument", "analysis_method"}

PRIORITY_CAVEAT = 7
VIVA_MAX_CAVEATS = 4
CAVEATS_VERSION = "methodology-caveats-v1"

@dataclass(frozen=True)
class MethodologyCaveat:
    """A single pre-authored, human-reviewed methodological trade-off. Never model-invented:
    the question text is fixed; only the student's own quote is inserted. `kinds` restricts which
    ledger items can trigger it; `mitigation_pattern`, if given, is checked against the student's own
    Limitations text and suppresses firing when they've already addressed it themselves."""
    key: str
    pattern: str
    kinds: frozenset
    question: str
    mitigation_pattern: str = None

CAVEATS = [
    MethodologyCaveat(
        key="self_report_survey",
        pattern=r"\b(self-report|self-reported|questionnaire|survey)\b",
        kinds=frozenset({"design", "instrument"}),
        question='You describe your data as based on "{quote}" Self-reported survey data can be '
                 "affected by social-desirability or recall bias - what, if anything, did you do to "
                 "check for that?",
        mitigation_pattern=r"\b(social desirability|recall bias|response bias|triangulat|validat(ed|ion))\b",
    ),
    MethodologyCaveat(
        key="cross_sectional",
        pattern=r"\bcross-sectional\b",
        kinds=frozenset({"design"}),
        question='Your design is described as "{quote}" A cross-sectional design captures a single '
                 "point in time - how does that affect your ability to draw conclusions about change "
                 "or causation?",
        mitigation_pattern=r"\b(longitudinal|repeated measures|follow-?up|no causal claim|not claim(ed|ing) causa)\b",
    ),
    MethodologyCaveat(
        key="small_or_nonprobability_sample",
        pattern=r"\b(convenience sampl\w*|purposive sampl\w*|snowball sampl\w*|small sample)\b",
        kinds=frozenset({"sampling", "sample_size"}),
        question='Your sampling approach is described as "{quote}" How does this sampling strategy '
                 "affect how far your findings can be generalised?",
        mitigation_pattern=r"\b(generaliz\w*|generalis\w*|not (generalisable|generalizable|representative))\b",
    ),
    MethodologyCaveat(
        key="secondary_data",
        pattern=r"\b(secondary data|archival data|existing dataset|publicly available dataset)\b",
        kinds=frozenset({"design", "instrument"}),
        question='You relied on "{quote}" What checks did you make on the quality or completeness of '
                 "this secondary data?",
        mitigation_pattern=r"\b(data quality|missing data|completeness|verified|cross-check\w*)\b",
    ),
    MethodologyCaveat(
        key="single_case_study",
        pattern=r"\b(case study|single (site|organisation|organization|firm|institution))\b",
        kinds=frozenset({"design"}),
        question='Your study is based on "{quote}" What limits does a single-case design place on how '
                 "these findings might apply elsewhere?",
        mitigation_pattern=r"\b(generaliz\w*|transferab\w*|not (intended|claimed) to generalise)\b",
    ),
    MethodologyCaveat(
        key="correlational_or_predictive",
        pattern=r"\b(correlat(ion|ional)\w*|regression|predictive model)\b",
        kinds=frozenset({"analysis_method"}),
        question='Your analysis uses "{quote}" Correlational or predictive methods show association, '
                 "not causation - how do you address that distinction in your conclusions?",
        mitigation_pattern=r"\b(no causal claim|association,? not causation|not claim(ed|ing) causa)\b",
    ),
    MethodologyCaveat(
        key="experimental_lab",
        pattern=r"\b(laboratory (setting|experiment)|lab-based|controlled experiment)\b",
        kinds=frozenset({"design"}),
        question='Your experiment was conducted in "{quote}" What are the implications of a controlled '
                 "lab setting for how these results transfer to real-world conditions?",
        mitigation_pattern=r"\b(ecological validity|real-world|field (study|validation)|external validity)\b",
    ),
    MethodologyCaveat(
        key="simulation_model",
        pattern=r"\b(simulation|computational model|synthetic data)\b",
        kinds=frozenset({"design", "analysis_method", "instrument"}),
        question='Your work relies on "{quote}" What assumptions in this simulation or model most '
                 "affect whether its results reflect reality?",
        mitigation_pattern=r"\b(assumption\w*|validated against|real-world data|sensitivity analysis)\b",
    ),
]

DEPTH_INSTRUCTIONS = {
    "bsc": "This is an undergraduate dissertation. Ask the student, in plain and simple terms, to "
           "explain what this statement means and why they included it.",
    "diploma": "This is a diploma-level project. Ask the student, in plain and simple terms, to "
               "explain what this statement means and why they included it.",
    "msc": "This is a Master's dissertation. Ask the student to explain the reasoning or basis "
           "behind this specific statement.",
    "phd": "This is a doctoral thesis. Ask the student to explain, in depth, the theoretical or "
           "methodological basis and the implications of this specific statement.",
}

_BANNED_PHRASES = ("better than", "instead of", "compared to", "unlike", "rather than",
                   "as opposed to", "alternative", "should have", "would have been")


class VivaAnswer(BaseModel):
    """Structured-only output: one question, nothing else."""
    question: str


@dataclass
class VivaQuestionDraft:
    source_kind: str
    priority: int
    question: str
    evidence: List[dict]


def priority_for_kind(kind: str) -> int:
    if kind == "hypothesis":
        return PRIORITY_HYPOTHESIS
    if kind in _METHOD_KINDS:
        return PRIORITY_METHOD
    return PRIORITY_OTHER


def _has_substance(text: str) -> bool:
    return len(text.split()) >= VIVA_MIN_WORDS


def _leftover_cap(n: int) -> int:
    return max(VIVA_LEFTOVER_FLOOR, min(VIVA_LEFTOVER_CEILING, round(n * VIVA_LEFTOVER_FRACTION)))


_DANGLING_DEMONSTRATIVE_PATTERN = re.compile(r"\b(these|those|such|this specific)\b", re.IGNORECASE)
_NEGATION_PATTERN = re.compile(
    r"\b(?:not|no|never|without|fails?|failed|failing|lacks?|lacked|lacking|none|neither|nor)\b|n't\b",
    re.IGNORECASE)


def _has_negation(text: str) -> bool:
    return bool(_NEGATION_PATTERN.search(text))


def _valid_question(q: str) -> bool:
    q = (q or "").strip()
    if not (10 <= len(q) <= 300) or not q.endswith("?"):
        return False
    low = q.lower()
    if any(p in low for p in _BANNED_PHRASES):
        return False
    # A generated question leaning on "these"/"those"/"such"/"this specific" without the question
    # itself naming what they refer to is usually parroting an unresolved reference from the source
    # snippet - safer to fall back to the verbatim-anchored template than ship a vague card.
    if _DANGLING_DEMONSTRATIVE_PATTERN.search(q):
        return False
    # Two or more negation markers stacked in one question ("fail to indicate that ... do not
    # meaningfully contribute") reads as a confusing double negative - reject and fall back.
    if len(_NEGATION_PATTERN.findall(q)) >= 2:
        return False
    return True


def _fallback_question(quote: str) -> str:
    return f'What is the basis for this statement: "{quote.strip()}"?'


_GENERIC_ASK_PATTERN = re.compile(
    r"\b(this (study|research|thesis|dissertation) (aims to contribute|contributes|seeks to add)|"
    r"significance of (the|this) study|adds? to (the )?(body of )?knowledge|"
    r"extends? (current|existing) knowledge|"
    r"is (expected|anticipated|likely) to (make|have|be)|"
    r"methodologically,? it extends|"
    r"makes? an? (important|significant|valuable|meaningful) contribution|"
    r"will be of (value|benefit|use) to|"
    r"is of (practical|theoretical) (value|significance|importance))\b", re.IGNORECASE)

_INDIRECT_EVIDENCE_PATTERN = re.compile(
    r"\b(may|could|might|would likely|is expected to|aims? to|will (help|improve|extend|contribute|inform)|"
    r"extends? (current|existing) knowledge|future research|has implications for|is anticipated)\b",
    re.IGNORECASE)

_DIRECT_EVIDENCE_PATTERN = re.compile(
    r"\b(result|results|found that|showed that|revealed|data (show|showed|indicate[sd]?)|"
    r"statistically significant|p\s*[<=]\s*0\.\d+|increase[sd]?|decrease[sd]?|correlat(ed|ion)|"
    r"percent|%|mean|median|significant(ly)?)\b", re.IGNORECASE)

VIVA_MAX_DELIVERY_REUSE = 2
MAX_OBJECTIVE_CARDS = 6


def _is_generic_ask(text: str) -> bool:
    """True for broad significance/overview sentences mis-tagged with an objective-like kind - these
    produce flat, repetitive 'objective addressed' cards rather than testable claims."""
    return bool(_GENERIC_ASK_PATTERN.search(text))


def _evidence_posture(text: str) -> str:
    """'direct' if the sentence reads like a reported outcome; 'indirect' if it is aspirational or
    impact framing (a future claim, not a result) with no direct-evidence cue alongside it."""
    if _INDIRECT_EVIDENCE_PATTERN.search(text) and not _DIRECT_EVIDENCE_PATTERN.search(text):
        return "indirect"
    return "direct"


def _dedup_key(text: str) -> frozenset:
    return frozenset(re.sub(r"[^\w\s]", "", text.lower()).split())


def _is_near_duplicate(a: frozenset, b: frozenset) -> bool:
    if not a or not b:
        return False
    union = len(a | b)
    return union > 0 and len(a & b) / union >= 0.8


def _dedup_asks(asks: List[LedgerData]) -> List[LedgerData]:
    """Collapses near-identical objectives (the same aim restated across sections) so they do not
    each spawn a near-duplicate card. Keeps the most specific (longest) statement in each cluster as
    the canonical one, rather than whichever happened to appear first."""
    clusters: List[dict] = []
    for a in asks:
        key = _dedup_key(a.text)
        placed = False
        for cluster in clusters:
            if _is_near_duplicate(key, cluster["key"]):
                cluster["items"].append(a)
                placed = True
                break
        if not placed:
            clusters.append({"key": key, "items": [a]})
    return [max(cluster["items"], key=lambda item: len(item.text)) for cluster in clusters]


_PROBE_ANGLES = (
    "a trade-off or alternative they could have chosen and why they did not",
    "a sensitivity or failure mode: a condition under which this statement might not hold",
    "the specific numbers, scope, or boundary of what is being claimed",
)


def _probe_angle_for(text: str) -> str:
    """Picks one bounded defense angle instead of a flat, open-ended 'explain your reasoning'
    prompt - deterministic, based on simple cues in the student's own sentence."""
    if re.search(r"\d", text) or re.search(r"\b(percent|%|sample|participants|respondents)\b", text, re.IGNORECASE):
        return _PROBE_ANGLES[2]
    if re.search(r"\b(method|design|approach|model|technique|instrument|procedure)\b", text, re.IGNORECASE):
        return _PROBE_ANGLES[1]
    return _PROBE_ANGLES[0]


async def _addressed_objective_questions(ctx: StageContext, ledger: List[LedgerData],
                                         tier: str) -> Tuple[List[VivaQuestionDraft], set]:
    """Re-reads the cache CrossCheckStage already wrote for every ask - no new LLM calls. One question
    per OBJECTIVE, not per matched result. Also gates both sides before a card is built: generic or
    significance-style asks never enter the track (_is_generic_ask), near-identical asks are collapsed
    (_dedup_asks), matched deliveries are scored by evidence posture so only reported outcomes count as
    direct evidence (_evidence_posture) - an ask with only indirect/impact matches, or none at all,
    becomes an honest coverage-gap question instead of a card that treats aspirational language as a
    result - and no single delivery can be reused as evidence in more than VIVA_MAX_DELIVERY_REUSE
    cards."""
    asks, deliveries, numbered = alignment_inputs(ledger)
    asks = _dedup_asks([a for a in asks if not _is_generic_ask(a.text)])
    drafts: List[VivaQuestionDraft] = []
    matched = set()
    reuse_count: Dict[int, int] = {}
    sf = ctx.session_factory
    for ask in asks:
        digest = _sha(f"{ask.text}||{numbered}")
        key = f"{ALIGNMENT_STAGE_NAME}:{ALIGNMENT_PROMPT_VERSION}:{digest}:{tier}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        if not cached or cached.get("verdict") != "addressed":
            continue
        matched_deliveries = []
        for idx in cached.get("matched_items", []):
            if 1 <= idx <= len(deliveries):
                matched_deliveries.append(deliveries[idx - 1])
        direct = [d for d in matched_deliveries if _evidence_posture(d.text) == "direct"
                  and reuse_count.get(id(d), 0) < VIVA_MAX_DELIVERY_REUSE]
        if direct:
            shown = direct[:VIVA_MAX_MATCHED_SHOWN]
            quoted = " ".join(f'"{d.text}"' for d in shown)
            extra = len(direct) - len(shown)
            more = f" (and {extra} more result{'s' if extra != 1 else ''})" if extra else ""
            drafts.append(VivaQuestionDraft(
                "objective_addressed", PRIORITY_OBJECTIVE,
                f'You stated the objective: "{ask.text}" Your results report: {quoted}{more}. Explain how '
                "these results answer your objective.",
                [{"section_id": ask.section_id, "quote": ask.text, "role": "objective"}] +
                [{"section_id": d.section_id, "quote": d.text, "role": "matched_finding"} for d in shown]))
            for d in shown:
                matched.add(d)
                reuse_count[id(d)] = reuse_count.get(id(d), 0) + 1
        else:
            drafts.append(VivaQuestionDraft(
                "objective_addressed", PRIORITY_OBJECTIVE,
                f'You stated the objective: "{ask.text}" Where, specifically, does your document report a '
                "direct result against this objective, rather than a general statement of impact or intent?",
                [{"section_id": ask.section_id, "quote": ask.text, "role": "objective"}]))
    if len(drafts) > MAX_OBJECTIVE_CARDS:
        drafts = drafts[:MAX_OBJECTIVE_CARDS]
    return drafts, matched


_STUDY_REFERENCE_PATTERN = re.compile(
    r"\b(this study|the present study|this research|this thesis|this dissertation)\b", re.IGNORECASE)
_STUDY_DECISION_PATTERN = re.compile(
    r"\b(we|the researcher|the author|it)\s+\w{0,3}\s*(used|employed|adopted|selected|designed|conducted|"
    r"collected|administered|implemented|applied|developed|constructed|chose)\b|"
    r"\b(was|were)\s+(used|employed|adopted|selected|designed|conducted|collected|administered|implemented|"
    r"applied|developed|constructed|chosen|utilised|utilized)\b",
    re.IGNORECASE)


def _has_study_anchor(text: str) -> bool:
    """A leftover ledger item needs a concrete tie to THIS study - not a general textbook truism like
    'machine learning models are highly dependent on data quality' - before it earns its own card: a
    number or percentage, an explicit reference to this study/research, or a decision verb tied to the
    study (active, e.g. 'we selected', or passive, e.g. 'was administered')."""
    if re.search(r"\d", text):
        return True
    if _STUDY_REFERENCE_PATTERN.search(text):
        return True
    if _STUDY_DECISION_PATTERN.search(text):
        return True
    if _DIRECT_EVIDENCE_PATTERN.search(text):
        return True
    if re.search(r"\b(the results|the findings|the data|the intervention|the sample|the analysis|"
                 r"the participants|the respondents)\b", text, re.IGNORECASE):
        return True
    return False


def _leftover_items(ledger: List[LedgerData], used: set) -> List[LedgerData]:
    """`used` holds every ledger item already consumed by another viva source (addressed-objective
    deliveries, methodology caveats) so it never also gets a redundant generic leftover question -
    kind-agnostic, so any future source can feed into it too. Also drops generic textbook truisms with
    no concrete tie to this study (see _has_study_anchor)."""
    items = [i for i in ledger if i.kind not in ALIGNMENT_ASK_KINDS and _usable(i.text) and _has_substance(i.text)
             and i not in used and _has_study_anchor(i.text)]
    items.sort(key=lambda i: priority_for_kind(i.kind))
    return items[:_leftover_cap(len(items))]


def _methodology_caveat_questions(ledger: List[LedgerData], disabled_keys: set, document_id: str):
    """Deterministic, zero-LLM methodology caveats: a small, pre-authored library of broad,
    cross-disciplinary methodological trade-offs, matched by regex against the student's own ledger
    text. Never a model call, never a verdict - rendered as a standard defense check on a detected
    method, suppressed when the student's own Limitations already document the matching safeguard.
    Logs fired/suppressed caveat keys (with CAVEATS_VERSION) for the observability view. Returns
    (drafts, used_items) so callers can exclude fired items from the generic leftover pass."""
    limitation_texts = [i.text for i in ledger
                        if getattr(i.kind, "value", i.kind) == "limitation" and _usable(i.text)]
    drafts: List[VivaQuestionDraft] = []
    used: set = set()
    for caveat in CAVEATS:
        if len(drafts) >= VIVA_MAX_CAVEATS:
            break
        if caveat.key in disabled_keys:
            continue
        for item in ledger:
            kind_value = getattr(item.kind, "value", item.kind)
            if kind_value not in caveat.kinds or not _usable(item.text):
                continue
            if not re.search(caveat.pattern, item.text, re.IGNORECASE):
                continue
            if caveat.mitigation_pattern and any(
                re.search(caveat.mitigation_pattern, t, re.IGNORECASE) for t in limitation_texts
            ):
                logger.info("viva_caveat_suppressed", extra={"document_id": document_id,
                            "caveat_key": caveat.key, "caveats_version": CAVEATS_VERSION})
                break
            logger.info("viva_caveat_fired", extra={"document_id": document_id,
                        "caveat_key": caveat.key, "caveats_version": CAVEATS_VERSION})
            drafts.append(VivaQuestionDraft(
                "methodology_caveat", PRIORITY_CAVEAT, caveat.question.format(quote=item.text),
                [{"section_id": item.section_id, "quote": item.text, "role": "methodology_caveat",
                  "caveat_key": caveat.key, "caveats_version": CAVEATS_VERSION}]))
            used.add(item)
            break
    return drafts, used


async def _generate_leftover_questions(ctx: StageContext, items: List[LedgerData], tier: str,
                                       tier_key: str) -> List[VivaQuestionDraft]:
    sf = ctx.session_factory
    model = (getattr(ctx.settings, f"LLM_{tier.upper()}_MODEL", None)
             or getattr(ctx.settings, "LLM_MODEL", None) or tier)
    depth = DEPTH_INSTRUCTIONS.get(tier_key, DEPTH_INSTRUCTIONS["msc"])
    out: List[VivaQuestionDraft] = []
    for item in items:
        digest = _sha(f"{item.text}||{tier_key}")
        key = f"{VIVA_STAGE_NAME}:{VIVA_PROMPT_VERSION}:{digest}:{tier}"
        cached = await asyncio.to_thread(cache_get, sf, key)
        question = cached.get("question", "") if cached else ""
        if not cached:
            if _has_negation(item.text):
                task = (
                    "You will be shown one sentence written by a student in their own academic dissertation. "
                    "This sentence states a negative or null result (something that was NOT found, shown, "
                    f"or supported). {depth} Write exactly ONE question, ending in a question mark, under "
                    "300 characters, asking what evidence or threshold led them to that conclusion. Phrase "
                    "the question in a direct, positive frame - do not add a second negative word on top "
                    "of their already-negative statement. Ground the question in the student's own words. "
                    "Do not evaluate whether it is good or bad. Do not suggest improvements. Do not compare "
                    "it to any other approach, method, or alternative. Reply with JSON only, for example "
                    '{"question": "What threshold did you use to conclude this was not significant?"}.'
                )
            else:
                angle = _probe_angle_for(item.text)
                task = (
                    "You will be shown one sentence written by a student in their own academic dissertation. "
                    f"{depth} Write exactly ONE question, ending in a question mark, under 300 characters, "
                    f"that probes {angle}. Ground the question in the student's own words - never use a "
                    "demonstrative like 'these' or 'those' or 'this specific' without naming what it "
                    "refers to. Only ask them to explain, justify, or elaborate on what they themselves "
                    "wrote. Do not evaluate whether it is good or bad. Do not suggest improvements. Do not "
                    "compare it to any other approach, method, or alternative. Reply with JSON only, for "
                    "example "
                    '{"question": "What led you to choose this approach?"}.'
                )
            data = f"Student's statement: {item.text}"
            system, user = build_prompt(task, data, nonce=ctx.job_id)
            started = time.perf_counter()
            try:
                result = await ctx.gateway.complete(
                    LLMRequest(VIVA_STAGE_NAME, system, user, tier=tier, output_model=VivaAnswer,
                               max_output_tokens=120), ctx.budget)
            except LLMBadOutput:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code="llm_bad_output")
            except LLMError as exc:
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,
                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,
                    error_code=exc.code)
            else:
                question = result.parsed.question
                await asyncio.to_thread(
                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=result.input_tokens,
                    tokens_out=result.output_tokens, duration_ms=result.latency_ms, success=True)
                await asyncio.to_thread(cache_put, sf, key, digest, model, {"question": question})
        if not _valid_question(question):
            question = _fallback_question(item.text)
        out.append(VivaQuestionDraft(
            "ledger_item", priority_for_kind(item.kind), question,
            [{"section_id": item.section_id, "quote": item.text, "role": "source_statement"}]))
    return out


def add_viva_questions(sf, document_id: str, owner_id: str, drafts: List[VivaQuestionDraft]) -> None:
    """A re-run never duplicates: the document's previous viva questions are replaced, not appended."""
    with sf() as db:
        db.execute(delete(VivaQuestion).where(VivaQuestion.document_id == document_id))
        for d in drafts:
            db.add(VivaQuestion(document_id=document_id, owner_id=owner_id, source_kind=d.source_kind,
                                priority=d.priority, question=d.question, evidence=d.evidence))
        db.commit()


class GenerateVivaQuestionsStage(Stage):
    name = "generate_viva"

    def __init__(self, tier: str = "mid") -> None:
        self._tier = tier

    async def run(self, ctx: StageContext) -> None:
        level, _sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)
        tier_key = level_key(level)
        settings = getattr(ctx, "settings", None)
        disabled = set(getattr(settings, "DISABLED_VIVA_CAVEATS", None) or [])
        drafts, matched = await _addressed_objective_questions(ctx, ledger, self._tier)
        caveat_drafts, caveat_used = _methodology_caveat_questions(ledger, disabled, ctx.document_id)
        drafts.extend(caveat_drafts)
        leftover = _leftover_items(ledger, matched | caveat_used)
        drafts.extend(await _generate_leftover_questions(ctx, leftover, self._tier, tier_key))
        await asyncio.to_thread(add_viva_questions, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)
