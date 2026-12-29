"""
Deterministic audit checks (no model). They read the ledger, the sections and the parsed citations,
and return FindingDrafts whose evidence is always an exact sentence from the document.

Level (BSc, Diploma, MSc, PhD) changes which checks apply and how severe they are, not how the
document is read. Unknown levels are treated as MSc.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from app.llm.verify import normalise
from app.pipeline.chunking import split_sentences
from app.pipeline.citations import CitationAnalysis, InText, sentence_with

NON_BODY = {"references", "front_matter", "acknowledgements", "appendix"}
ABSENCE_TYPES = {
    "no_objectives_or_questions", "no_limitations", "no_theory", "no_reference_list",
    "no_academic_content_detected", "objective_alignment_unclear",
}
PROMPT_VERSION = "rules-v1"


@dataclass(frozen=True)
class SectionData:
    id: str
    kind: str
    title: str
    text: str


@dataclass(frozen=True)
class LedgerData:
    kind: str
    label: str
    text: str
    section_id: str


@dataclass
class FindingDraft:
    category: str
    type: str
    severity: str
    confidence: float
    explanation: str
    evidence: List[dict]
    examiner_question: str


@dataclass(frozen=True)
class Policy:
    needs_theory: bool
    limitation_severity: str
    method_severity: str
    certainty_severity: str


POLICIES = {
    "bsc": Policy(False, "low", "medium", "low"),
    "diploma": Policy(False, "low", "medium", "low"),
    "msc": Policy(False, "medium", "high", "low"),
    "phd": Policy(True, "medium", "high", "medium"),
}
_ALIASES = {"bsc": "bsc", "undergraduate": "bsc", "bachelor": "bsc", "bachelors": "bsc", "ba": "bsc",
            "diploma": "diploma", "msc": "msc", "masters": "msc", "master": "msc", "ma": "msc", "mphil": "msc",
            "phd": "phd", "doctorate": "phd", "doctoral": "phd"}


def level_key(level) -> str:
    """Canonical tier name (bsc/diploma/msc/phd). Unknown levels default to msc - shared by
    policy_for() (check severity) and the viva-question depth phrasing (app.pipeline.viva)."""
    key = str(getattr(level, "value", level) or "").strip().lower().replace(".", "").replace(" ", "")
    return _ALIASES.get(key, "msc")


def policy_for(level) -> Policy:
    return POLICIES[level_key(level)]


def fingerprint(d: FindingDraft) -> str:
    quotes = sorted(normalise(e["quote"]) for e in d.evidence)
    return hashlib.sha256((d.type + "|" + "|".join(quotes)).encode("utf-8")).hexdigest()


def _usable(text: str) -> bool:
    return 12 <= len(text) <= 600


def _evidence(titles: Dict[str, str], section_id: str, quote: str) -> dict:
    return {"section_id": section_id, "section_title": titles.get(section_id, ""), "quote": quote}


# ---------------------------------------------------------------- checks that read the ledger

def ledger_rules(policy: Policy, ledger: List[LedgerData], sections: List[SectionData]) -> List[FindingDraft]:
    if not ledger:
        return [FindingDraft(
            "structure", "no_academic_content_detected", "medium", 0.5,
            "The audit could not identify any objectives, methods, findings or claims in this document. "
            "This usually means the document has little substantive written content, or something went wrong "
            "while reading it.", [],
            "Does this document contain your actual dissertation text, and does the outline above look correct?")]
    titles = {s.id: s.title for s in sections}
    by: Dict[str, List[LedgerData]] = {}
    for item in ledger:
        by.setdefault(item.kind, []).append(item)

    def ev(*kinds: str, limit: int = 3) -> List[dict]:
        rows = [i for k in kinds for i in by.get(k, []) if _usable(i.text)]
        return [_evidence(titles, i.section_id, i.text) for i in rows[:limit]]

    has = lambda k: bool(by.get(k))
    out: List[FindingDraft] = []

    if not has("objective") and not has("research_question"):
        out.append(FindingDraft(
            "structure", "no_objectives_or_questions", "high", 0.7,
            "No research objective or research question could be identified. An examiner expects to see "
            "clearly what the study sets out to answer.", [],
            "In one sentence, what does this study set out to find out, and where in the text do you state it?"))
    if has("hypothesis") and not has("analysis_method"):
        out.append(FindingDraft(
            "methodology", "hypothesis_without_method", "medium", 0.6,
            "Hypotheses are stated, but no analysis method was identified for testing them.",
            ev("hypothesis"), "How exactly was each hypothesis tested, and with which statistical test or approach?"))
    if has("finding") and not has("analysis_method") and not has("design"):
        out.append(FindingDraft(
            "methodology", "results_without_method", policy.method_severity, 0.6,
            "Results are reported, but no research design or analysis method was identified. Readers cannot "
            "judge results without knowing how they were produced.",
            ev("finding", limit=2), "Which design and analysis method produced these results, and where are they described?"))
    if has("design") and not has("sampling") and not has("sample_size"):
        out.append(FindingDraft(
            "methodology", "design_without_sampling", "medium", 0.6,
            "A research design is stated, but neither how participants or data were selected nor the sample size "
            "was identified.", ev("design", limit=2),
            "How were participants or cases chosen, and how many were there?"))
    if has("sampling") and not has("sample_size"):
        out.append(FindingDraft(
            "methodology", "sampling_without_size", "low", 0.5,
            "Sampling is described, but the size of the sample was not identified.", ev("sampling", limit=2),
            "How large was the final sample, and how many were invited or excluded?"))
    if has("recommendation") and not has("finding"):
        out.append(FindingDraft(
            "argument", "recommendations_without_findings", "medium", 0.6,
            "Recommendations are made, but no results were identified that they could rest on.",
            ev("recommendation"), "Which of your results supports each recommendation?"))
    questions = len(by.get("objective", [])) + len(by.get("research_question", []))
    results = len(by.get("finding", []))
    if questions >= 2 and results > 0 and questions >= 2 * results:
        out.append(FindingDraft(
            "consistency", "questions_outnumber_findings", "low", 0.4,
            f"{questions} objectives or questions were identified but only {results} result"
            f"{'s' if results != 1 else ''}. Check that each objective or question is answered.",
            ev("objective", "research_question"), "Which result answers each of your objectives or questions?"))
    if not has("limitation"):
        out.append(FindingDraft(
            "argument", "no_limitations", policy.limitation_severity, 0.6,
            "No limitations of the study were identified. Examiners expect an honest account of what the study "
            "cannot show.", [], "What are the main limitations of this study, and how do they affect your conclusions?"))
    if policy.needs_theory and not has("theory"):
        out.append(FindingDraft(
            "argument", "no_theory", "medium", 0.6,
            "No theoretical framework was identified. At doctoral level the study is usually expected to be "
            "grounded in, or to contribute to, theory.", [],
            "Which theory or framework underpins this study, and what does it add to it?"))
    return out


# ---------------------------------------------------------------- citation checks

def citation_rules(sections: List[SectionData], in_text: List[Tuple[str, InText]],
                   analysis: Optional[CitationAnalysis]) -> List[FindingDraft]:
    titles = {s.id: s.title for s in sections}
    texts = {s.id: s.text for s in sections}
    ref_sections = [s for s in sections if s.kind == "references"]
    if not ref_sections:
        if len(in_text) >= 5:
            return [FindingDraft(
                "referencing", "no_reference_list", "high", 0.8,
                f"The text cites sources ({len(in_text)} citations were found) but no reference list was found.", [],
                "Where is the list of references for the works you cite?")]
        return []
    if analysis is None:
        return []

    def sentences(indices: List[int], limit: int = 4) -> List[dict]:
        out, seen = [], set()
        for ci in indices:
            section_id, cite = analysis.in_text[ci]
            s = sentence_with(texts.get(section_id, ""), cite.needle)
            if s and _usable(s) and s not in seen:
                seen.add(s)
                out.append(_evidence(titles, section_id, s))
            if len(out) >= limit:
                break
        return out

    def label(ci: int) -> str:
        c = analysis.in_text[ci][1]
        return f"{c.surname} ({c.year})"

    findings: List[FindingDraft] = []
    if analysis.unmatched:
        names = list(dict.fromkeys(label(ci) for ci in analysis.unmatched))
        findings.append(FindingDraft(
            "referencing", "cited_not_listed", "high" if len(names) >= 5 else "medium", 0.7,
            f"{len(names)} cited work{'s' if len(names) != 1 else ''} could not be found in the reference list: "
            f"{', '.join(names[:6])}{'…' if len(names) > 6 else ''}.",
            sentences(analysis.unmatched),
            f"Where can a reader find {names[0]} in your reference list, or should the citation be removed?"))
    if analysis.year_mismatch:
        pairs = list(dict.fromkeys(
            f"{label(ci)} (list: {analysis.references[ri].year})" for ci, ri in analysis.year_mismatch))
        findings.append(FindingDraft(
            "referencing", "citation_year_mismatch", "medium", 0.65,
            f"Some citations use a different year from the matching reference-list entry: {', '.join(pairs[:5])}.",
            sentences([ci for ci, _ in analysis.year_mismatch]),
            "Is the year in the text or the year in the reference list correct?"))
    if analysis.uncited:
        entries = [analysis.references[i] for i in analysis.uncited]
        names = [f"{e.surname} ({e.year})" for e in entries]
        ref_id = ref_sections[0].id
        evidence = [_evidence(titles, ref_id, e.raw) for e in entries if _usable(e.raw)][:4]
        findings.append(FindingDraft(
            "referencing", "listed_not_cited", "medium" if len(entries) >= 10 else "low", 0.65,
            f"{len(entries)} reference{'s' if len(entries) != 1 else ''} appear in the list but were not cited in "
            f"the text: {', '.join(names[:5])}{'…' if len(names) > 5 else ''}.",
            evidence, "Why is each of these works in your list if the text never cites it?"))
    return findings


# ---------------------------------------------------------------- wording and consistency

_CERTAINTY = re.compile(
    r"\b(?:proves?|proven|proved|undoubtedly|unquestionably|indisputabl[ey]|conclusively|"
    r"beyond (?:any |a )?doubt|clearly (?:shows?|demonstrates?|proves?)|it is (?:obvious|clear) that)\b", re.I)
_RESULT_TITLE = re.compile(r"result|finding|discussion|conclusion|analysis", re.I)


def certainty_rules(policy: Policy, sections: List[SectionData]) -> List[FindingDraft]:
    titles = {s.id: s.title for s in sections}
    hits: List[Tuple[str, str]] = []
    for s in sections:
        if s.kind in NON_BODY or not _RESULT_TITLE.search(s.title):
            continue
        for sentence in split_sentences(s.text):
            if _CERTAINTY.search(sentence) and _usable(sentence):
                hits.append((s.id, sentence))
    if not hits:
        return []
    severity = policy.certainty_severity
    if len(hits) >= 6 and severity == "low":
        severity = "medium"
    return [FindingDraft(
        "argument", "overstated_certainty", severity, 0.8,
        f"{len(hits)} sentence{'s' if len(hits) != 1 else ''} in the results or discussion use absolute wording "
        "such as 'proves' or 'clearly shows'. Research results usually support or suggest; they rarely prove.",
        [_evidence(titles, sid, q) for sid, q in hits[:4]],
        "Does your evidence justify this level of certainty, or should the wording be softened?")]


def _sample_value(text: str) -> Optional[int]:
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text) if n.replace(",", "").isdigit()]
    plausible = [n for n in nums if 5 <= n <= 10_000_000 and not 1900 <= n <= 2030]
    return max(plausible) if plausible else None


def consistency_rules(ledger: List[LedgerData], sections: List[SectionData]) -> List[FindingDraft]:
    titles = {s.id: s.title for s in sections}
    values: Dict[int, LedgerData] = {}
    for item in ledger:
        if item.kind == "sample_size" and _usable(item.text):
            v = _sample_value(item.text)
            if v is not None:
                values.setdefault(v, item)
    if len(values) < 2:
        return []
    chosen = sorted(values.items())[:3]
    return [FindingDraft(
        "consistency", "inconsistent_sample_size", "medium", 0.5,
        f"The sample size appears as {', '.join(str(v) for v, _ in chosen)} in different places. If the numbers "
        "differ because of invitations, exclusions or dropouts, say so explicitly.",
        [_evidence(titles, item.section_id, item.text) for _, item in chosen],
        "Which number is the final sample size, and what explains the others?")]
