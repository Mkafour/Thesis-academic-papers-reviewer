"""
Adds the objectives/research-questions vs findings/claims "argument" cross-check.

Idempotent: safe to run more than once (each edit is skipped if already applied).
Run from the `examiner` project root:

    python patch_argument_crosscheck.py
    python -m pytest -q
"""
from pathlib import Path

RULES = Path("app/pipeline/rules.py")
AUDIT = Path("app/pipeline/audit_checks.py")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"skip (already applied): {label}")
        return text
    count = text.count(old)
    assert count == 1, f"expected exactly 1 match for {label!r}, found {count}"
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- rules.py

rules_src = RULES.read_text()

rules_src = replace_once(
    rules_src,
    'ABSENCE_TYPES = {"no_objectives_or_questions", "no_limitations", "no_theory", "no_reference_list", "no_academic_content_detected"}',
    'ABSENCE_TYPES = {\n'
    '    "no_objectives_or_questions", "no_limitations", "no_theory", "no_reference_list",\n'
    '    "no_academic_content_detected", "objective_alignment_unclear",\n'
    '}',
    "rules.py: ABSENCE_TYPES += objective_alignment_unclear",
)

RULES.write_text(rules_src)

# ---------------------------------------------------------------- audit_checks.py

src = AUDIT.read_text()

# 1. docstring - this stage now does call the model (narrow, cached, structured-only)
src = replace_once(
    src,
    '"""Pipeline stages 4 to 7: rule_checks, cross_check, verify and assemble_report. None of them calls the model."""',
    '"""Pipeline stages 4 to 7: rule_checks, cross_check, verify and assemble_report.\n\n'
    'cross_check also makes one narrow, cached LLM call per stated objective/research question, comparing it\n'
    'against the document\'s own reported findings/claims. The model only returns a categorical verdict - it\n'
    'never writes the explanation shown to the student. The other stages never call the model.\n'
    '"""',
    "audit_checks.py: module docstring",
)

# 2. imports - time / Literal / BaseModel / build_prompt / LLM types
src = replace_once(
    src,
    'import asyncio\n'
    'import json\n'
    'import logging\n'
    'from typing import List, Optional, Tuple\n'
    'from uuid import uuid4\n'
    '\n'
    'from sqlalchemy import delete, select\n'
    '\n'
    'from app.llm.verify import quote_in_text\n',
    'import asyncio\n'
    'import json\n'
    'import logging\n'
    'import time\n'
    'from typing import List, Literal, Optional, Tuple\n'
    'from uuid import uuid4\n'
    '\n'
    'from pydantic import BaseModel\n'
    'from sqlalchemy import delete, select\n'
    '\n'
    'from app.llm.prompts import build_prompt\n'
    'from app.llm.types import LLMBadOutput, LLMError, LLMRequest\n'
    'from app.llm.verify import quote_in_text\n',
    "audit_checks.py: top imports",
)

# 3. import the ledger module's cache/record helpers
src = replace_once(
    src,
    'from app.pipeline.worker import Stage, StageContext\n',
    'from app.pipeline.ledger import cache_get, cache_put, record_call, _sha\n'
    'from app.pipeline.worker import Stage, StageContext\n',
    "audit_checks.py: import ledger cache/record helpers",
)

# 4. pull in _usable from rules
src = replace_once(
    src,
    'from app.pipeline.rules import (\n'
    '    ABSENCE_TYPES, NON_BODY, PROMPT_VERSION, FindingDraft, LedgerData, SectionData, certainty_rules,\n'
    '    citation_rules, consistency_rules, fingerprint, ledger_rules, policy_for,\n'
    ')\n',
    'from app.pipeline.rules import (\n'
    '    ABSENCE_TYPES, NON_BODY, PROMPT_VERSION, FindingDraft, LedgerData, SectionData, _usable,\n'
    '    certainty_rules, citation_rules, consistency_rules, fingerprint, ledger_rules, policy_for,\n'
    ')\n',
    "audit_checks.py: import _usable",
)

# 5. insert AlignmentVerdict model + constants + _check_alignment, just before _add_findings
src = replace_once(
    src,
    '    return level, sections, ledger\n'
    '\n'
    '\n'
    'def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:\n',
    '    return level, sections, ledger\n'
    '\n'
    '\n'
    'class AlignmentVerdict(BaseModel):\n'
    '    """Structured-only output: the model classifies, the app writes the explanation from real quotes."""\n'
    '    verdict: Literal["addressed", "not_addressed", "cannot_tell"]\n'
    '    matched_items: List[int] = []\n'
    '\n'
    '\n'
    'ALIGNMENT_STAGE_NAME = "cross_check_alignment"\n'
    'ALIGNMENT_PROMPT_VERSION = "argument-v1"\n'
    'ALIGNMENT_ASK_KINDS = {"objective", "research_question"}\n'
    'ALIGNMENT_DELIVERY_KINDS = {"finding", "claim"}\n'
    'ALIGNMENT_MAX_DELIVERY_SHOWN = 3\n'
    '\n'
    '\n'
    'async def _check_alignment(ctx: StageContext, sections: List[SectionData], ledger: List[LedgerData],\n'
    '                            tier: str) -> List[FindingDraft]:\n'
    '    """One narrow, cached LLM call per stated objective/research question: does any reported finding/claim\n'
    '    address it? The model only returns a verdict and which items matched - never prose. Only mismatches\n'
    '    become findings; ambiguous ("cannot_tell") verdicts roll up into one meta-finding when common."""\n'
    '    asks = [item for item in ledger if item.kind in ALIGNMENT_ASK_KINDS and _usable(item.text)]\n'
    '    deliveries = [item for item in ledger if item.kind in ALIGNMENT_DELIVERY_KINDS and _usable(item.text)]\n'
    '    if not asks or not deliveries:\n'
    '        return []\n'
    '\n'
    '    numbered = "\\n".join(f"[{i + 1}] {d.text}" for i, d in enumerate(deliveries))\n'
    '    sf = ctx.session_factory\n'
    '    model = (getattr(ctx.settings, f"LLM_{tier.upper()}_MODEL", None)\n'
    '             or getattr(ctx.settings, "LLM_MODEL", None) or tier)\n'
    '    drafts: List[FindingDraft] = []\n'
    '    cannot_tell_count = 0\n'
    '\n'
    '    for ask in asks:\n'
    '        digest = _sha(f"{ask.text}||{numbered}")\n'
    '        key = f"{ALIGNMENT_STAGE_NAME}:{ALIGNMENT_PROMPT_VERSION}:{digest}:{tier}"\n'
    '        cached = await asyncio.to_thread(cache_get, sf, key)\n'
    '        if cached is not None:\n'
    '            verdict = cached.get("verdict", "cannot_tell")\n'
    '        else:\n'
    '            task = (\n'
    '                "You will be shown one stated objective or research question from a dissertation, and a "\n'
    '                "numbered list of findings/claims reported elsewhere in the same document. Decide whether "\n'
    '                "any listed item clearly addresses the stated objective. Only say \\"addressed\\" if at "\n'
    '                "least one listed item clearly speaks to it. If none clearly do, say \\"not_addressed\\". "\n'
    '                "If you are not sure - the wording is vague, or it is a judgment call - say "\n'
    '                "\\"cannot_tell\\" rather than guessing. Reply with JSON only, for example "\n'
    '                "{\\"verdict\\": \\"addressed\\", \\"matched_items\\": [2]} (matched_items only when "\n'
    '                "verdict is \\"addressed\\", using the bracketed numbers)."\n'
    '            )\n'
    '            data = f"Stated objective: {ask.text}\\nReported findings/claims:\\n{numbered}"\n'
    '            system, user = build_prompt(task, data, nonce=ctx.job_id)\n'
    '            started = time.perf_counter()\n'
    '            try:\n'
    '                result = await ctx.gateway.complete(\n'
    '                    LLMRequest(ALIGNMENT_STAGE_NAME, system, user, tier=tier, output_model=AlignmentVerdict,\n'
    '                               max_output_tokens=150), ctx.budget)\n'
    '            except LLMBadOutput:\n'
    '                await asyncio.to_thread(\n'
    '                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,\n'
    '                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,\n'
    '                    error_code="llm_bad_output")\n'
    '                continue\n'
    '            except LLMError as exc:\n'
    '                await asyncio.to_thread(\n'
    '                    record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=0, tokens_out=0,\n'
    '                    duration_ms=int((time.perf_counter() - started) * 1000), success=False,\n'
    '                    error_code=exc.code)\n'
    '                continue\n'
    '            verdict = result.parsed.verdict\n'
    '            await asyncio.to_thread(\n'
    '                record_call, sf, ctx.job_id, tier=tier, model=model, tokens_in=result.input_tokens,\n'
    '                tokens_out=result.output_tokens, duration_ms=result.latency_ms, success=True)\n'
    '            await asyncio.to_thread(cache_put, sf, key, digest, model,\n'
    '                                     {"verdict": verdict, "matched_items": result.parsed.matched_items})\n'
    '\n'
    '        if verdict == "not_addressed":\n'
    '            evidence = [{"section_id": ask.section_id, "quote": ask.text, "role": "objective"}]\n'
    '            for d in deliveries[:ALIGNMENT_MAX_DELIVERY_SHOWN]:\n'
    '                evidence.append({"section_id": d.section_id, "quote": d.text, "role": "finding_checked"})\n'
    '            drafts.append(FindingDraft(\n'
    '                "argument", "objective_not_addressed", "medium", 0.45,\n'
    '                "The audit could not connect this stated objective to a specific reported finding or "\n'
    '                "claim. This may mean the results don\'t clearly return to it, or the audit simply "\n'
    '                "couldn\'t match the wording - check this yourself.",\n'
    '                evidence,\n'
    '                f"Where in your results does this get addressed: \\"{ask.text}\\"?"))\n'
    '        elif verdict == "cannot_tell":\n'
    '            cannot_tell_count += 1\n'
    '\n'
    '    if cannot_tell_count and cannot_tell_count >= max(1, len(asks) // 2):\n'
    '        drafts.append(FindingDraft(\n'
    '            "argument", "objective_alignment_unclear", "low", 0.3,\n'
    '            "The audit could not confidently match your stated objectives or research questions to "\n'
    '            "specific reported findings for at least half of them. This may be because the findings are "\n'
    '            "phrased differently from the objectives, or because the objectives are broad - check "\n'
    '            "yourself that each one is clearly answered somewhere in your results.",\n'
    '            [],\n'
    '            "For each of your stated objectives, can you point to exactly where it is addressed in your "\n'
    '            "results?"))\n'
    '\n'
    '    return drafts\n'
    '\n'
    '\n'
    'def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:\n',
    "audit_checks.py: insert AlignmentVerdict + _check_alignment",
)

# 6. parameterize _add_findings with model/prompt_version
src = replace_once(
    src,
    'def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:\n'
    '    for d in drafts:\n'
    '        db.add(Finding(\n'
    '            document_id=document_id, owner_id=owner_id, category=FindingCategory(d.category), type=d.type,\n'
    '            severity=FindingSeverity(d.severity), confidence=d.confidence, status=FindingStatus.OPEN,\n'
    '            explanation=d.explanation, evidence=d.evidence, examiner_question=d.examiner_question,\n'
    '            prompt_version=PROMPT_VERSION, model="rules", fingerprint=fingerprint(d),\n'
    '            first_seen_document_id=document_id))\n',
    'def _add_findings(db, document_id: str, owner_id: str, drafts: List[FindingDraft],\n'
    '                   model: str = "rules", prompt_version: str = PROMPT_VERSION) -> None:\n'
    '    for d in drafts:\n'
    '        db.add(Finding(\n'
    '            document_id=document_id, owner_id=owner_id, category=FindingCategory(d.category), type=d.type,\n'
    '            severity=FindingSeverity(d.severity), confidence=d.confidence, status=FindingStatus.OPEN,\n'
    '            explanation=d.explanation, evidence=d.evidence, examiner_question=d.examiner_question,\n'
    '            prompt_version=prompt_version, model=model, fingerprint=fingerprint(d),\n'
    '            first_seen_document_id=document_id))\n',
    "audit_checks.py: parameterize _add_findings",
)

# 7. parameterize add_findings with model/prompt_version (pass-through)
src = replace_once(
    src,
    'def add_findings(sf, document_id: str, owner_id: str, drafts: List[FindingDraft]) -> None:\n'
    '    with sf() as db:\n'
    '        _add_findings(db, document_id, owner_id, drafts)\n'
    '        db.commit()\n',
    'def add_findings(sf, document_id: str, owner_id: str, drafts: List[FindingDraft],\n'
    '                  model: str = "rules", prompt_version: str = PROMPT_VERSION) -> None:\n'
    '    with sf() as db:\n'
    '        _add_findings(db, document_id, owner_id, drafts, model=model, prompt_version=prompt_version)\n'
    '        db.commit()\n',
    "audit_checks.py: parameterize add_findings",
)

# 8. CrossCheckStage: also run the alignment check
src = replace_once(
    src,
    'class CrossCheckStage(Stage):\n'
    '    name = "cross_check"\n'
    '\n'
    '    async def run(self, ctx: StageContext) -> None:\n'
    '        _, sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)\n'
    '        drafts = consistency_rules(ledger, sections)\n'
    '        if drafts:\n'
    '            await asyncio.to_thread(add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)\n',
    'class CrossCheckStage(Stage):\n'
    '    name = "cross_check"\n'
    '\n'
    '    def __init__(self, tier: str = "mid") -> None:\n'
    '        self._tier = tier\n'
    '\n'
    '    async def run(self, ctx: StageContext) -> None:\n'
    '        _, sections, ledger = await asyncio.to_thread(load_inputs, ctx.session_factory, ctx.document_id)\n'
    '        drafts = consistency_rules(ledger, sections)\n'
    '        if drafts:\n'
    '            await asyncio.to_thread(add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, drafts)\n'
    '\n'
    '        alignment_drafts = await _check_alignment(ctx, sections, ledger, self._tier)\n'
    '        if alignment_drafts:\n'
    '            model = (getattr(ctx.settings, f"LLM_{self._tier.upper()}_MODEL", None)\n'
    '                     or getattr(ctx.settings, "LLM_MODEL", None) or self._tier)\n'
    '            await asyncio.to_thread(\n'
    '                add_findings, ctx.session_factory, ctx.document_id, ctx.owner_id, alignment_drafts,\n'
    '                model=model, prompt_version=ALIGNMENT_PROMPT_VERSION)\n',
    "audit_checks.py: CrossCheckStage runs alignment check",
)

AUDIT.write_text(src)

print("done.")
