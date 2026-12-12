# The deterministic checks (pure functions).
import pytest

from app.models import FindingCategory, FindingSeverity
from app.pipeline.citations import analyse_citations, extract_in_text, parse_reference_list
from app.pipeline.rules import (
    LedgerData, SectionData, certainty_rules, citation_rules, consistency_rules, ledger_rules, policy_for,
)

SECTIONS = [SectionData("s1", "chapter", "Introduction", "x"), SectionData("s2", "chapter", "Results", "y")]


def L(kind, text="A sentence that is long enough to be evidence.", section="s2"):
    return LedgerData(kind, f"{kind} 1", text, section)


def types(drafts):
    return {d.type for d in drafts}


def test_levels_change_severity_and_expectations_not_the_engine():
    ledger = [L("objective"), L("finding"), L("analysis_method")]
    sev = lambda level: {d.type: d.severity for d in ledger_rules(policy_for(level), ledger, SECTIONS)}
    assert sev("BSc")["no_limitations"] == "low" and sev("Diploma")["no_limitations"] == "low"
    assert sev("MSc")["no_limitations"] == "medium"
    assert "no_theory" not in sev("MSc") and "no_theory" in sev("PhD")
    assert types(ledger_rules(policy_for("something odd"), ledger, SECTIONS)) == types(ledger_rules(policy_for("MSc"), ledger, SECTIONS))


def test_missing_objectives_and_method_are_flagged():
    got = types(ledger_rules(policy_for("MSc"), [L("finding"), L("claim")], SECTIONS))
    assert {"no_objectives_or_questions", "results_without_method", "no_limitations"} <= got
    full = [L("objective"), L("finding"), L("analysis_method"), L("limitation")]
    assert types(ledger_rules(policy_for("MSc"), full, SECTIONS)) == set()


def test_empty_ledger_produces_one_clear_notice_not_silence():
    got = ledger_rules(policy_for("PhD"), [], SECTIONS)
    assert len(got) == 1 and got[0].type == "no_academic_content_detected" and got[0].evidence == []


def test_design_sampling_and_recommendation_checks():
    got = types(ledger_rules(policy_for("MSc"), [L("objective"), L("design"), L("recommendation"), L("limitation")], SECTIONS))
    assert {"design_without_sampling", "recommendations_without_findings"} <= got
    assert "sampling_without_size" in types(ledger_rules(policy_for("MSc"), [L("objective"), L("sampling"), L("limitation")], SECTIONS))


def test_more_questions_than_results_is_a_low_confidence_hint():
    items = [L("objective"), L("objective"), L("research_question"), L("finding"), L("analysis_method"), L("limitation")]
    d = next(x for x in ledger_rules(policy_for("MSc"), items, SECTIONS) if x.type == "questions_outnumber_findings")
    assert d.severity == "low" and d.confidence < 0.5 and len(d.evidence) >= 1


def test_certainty_only_scans_results_like_sections():
    sections = [SectionData("a", "chapter", "Introduction", "This proves the point of the whole study."),
                SectionData("b", "chapter", "Results and Discussion", "The data suggest a link. This clearly shows the effect.")]
    d = certainty_rules(policy_for("MSc"), sections)
    assert len(d) == 1 and [e["section_id"] for e in d[0].evidence] == ["b"]
    assert d[0].evidence[0]["quote"] == "This clearly shows the effect."


def test_sample_size_inconsistency():
    a = [L("sample_size", "The sample comprised 240 employees from 12 firms."), L("sample_size", "In total 250 respondents completed it.", "s1")]
    d = consistency_rules(a, SECTIONS)
    assert len(d) == 1 and d[0].category == "consistency" and len(d[0].evidence) == 2
    same = [L("sample_size", "The sample comprised 240 employees."), L("sample_size", "All 240 respondents completed it.")]
    assert consistency_rules(same, SECTIONS) == []
    years = [L("sample_size", "Data from 2019 and 2020 were used."), L("sample_size", "The 2021 wave was added.")]
    assert consistency_rules(years, SECTIONS) == []


def test_missing_reference_list_is_flagged_only_with_enough_citations():
    text = "A (Aaa, 2001). B (Bbb, 2002). C (Ccc, 2003). D (Ddd, 2004). E (Eee, 2005)."
    sections = [SectionData("s1", "chapter", "Intro", text)]
    cites, _ = extract_in_text([("s1", text)])
    assert types(citation_rules(sections, cites, None)) == {"no_reference_list"}
    assert citation_rules(sections, cites[:2], None) == []


def test_every_draft_uses_valid_enum_values():
    sections = [SectionData("s1", "chapter", "Results", "Smith (2020) shows it. Jones (2019) agrees. Lee (2016) too. "
                            "Brown (2018) differs. This proves it."),
                SectionData("s2", "references", "References",
                            "Smith, J. (2020). Title one. Journal A.\nJones, B. (2019). Title two. Journal B.\n"
                            "Brown, C. (2017). Title three. Journal C.\nZed, Z. (2015). Never cited paper. Journal D.")]
    cites, numeric = extract_in_text([("s1", sections[0].text)])
    analysis = analyse_citations(cites, parse_reference_list(sections[1].text), numeric)
    drafts = (citation_rules(sections, cites, analysis) + certainty_rules(policy_for("PhD"), sections)
              + ledger_rules(policy_for("PhD"), [L("finding")], sections))
    assert drafts
    for d in drafts:
        FindingCategory(d.category), FindingSeverity(d.severity)
        assert 0.0 <= d.confidence <= 1.0 and d.explanation and d.examiner_question
