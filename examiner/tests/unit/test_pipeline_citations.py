# Citation and reference parsing (pure functions).
from app.pipeline.citations import (
    analyse_citations, extract_in_text, find_in_text, norm_name, parse_reference, parse_reference_list, sentence_with,
)

TEXT = ("Remote work has grown (Smith, 2020). Jones and Lee (2019) disagree, while Brown et al. (2018) "
        "found mixed results (see Garcia, 2017; Smith & Wu, 2020a).")


def test_parenthetical_narrative_and_grouped_citations_are_found_in_order():
    got = [(c.surname, c.year) for c in find_in_text(TEXT)]
    assert got == [("Smith", "2020"), ("Jones", "2019"), ("Brown", "2018"), ("Garcia", "2017"), ("Smith", "2020a")]


def test_plain_numbers_and_years_alone_are_not_citations():
    assert find_in_text("In 2020 there were 240 people (n = 240) and the figure (2020) rose.") == []


def test_individual_reference_entry():
    r = parse_reference("Smith, J. A., & Jones, B. (2020). Remote work and trust. Journal of Work, 12(3), 45-67. "
                        "https://doi.org/10.1000/xyz123.")
    assert (r.surname, r.year, r.doi, r.corporate) == ("Smith", "2020", "10.1000/xyz123", False)


def test_corporate_and_unrecognised_authors_are_marked_corporate():
    assert parse_reference("World Health Organization. (2020). Global report on remote work.").corporate
    assert parse_reference("J. Smith (2020). Some title that is long enough.").corporate


def test_reference_list_skips_headings_and_short_lines():
    text = "References\nSmith, J. (2020). Title one. Journal A.\n\nshort 2020\nJones, B. (2019). Title two. Journal B."
    assert [r.surname for r in parse_reference_list(text)] == ["Smith", "Jones"]


def test_surname_matching_uses_the_last_word_and_ignores_accents():
    assert norm_name("van der Berg") == norm_name("Berg") == "berg"
    assert norm_name("Müller") == "muller"


BODY = [("s1", "Work (Smith, 2020) matters. Jones (2019) agrees. Brown et al. (2018) differ. "
               "Also Lee (2016) and (Patel, 2021).")]
REFS = ("Smith, J. (2020). Title one. Journal A.\nJones, B. (2019). Title two. Journal B.\n"
        "Brown, C., Dale, D., & Eve, E. (2017). Title three. Journal C.\nZed, Z. (2015). Never cited paper. Journal D.")


def test_analysis_finds_unlisted_mismatched_and_uncited():
    cites, numeric = extract_in_text(BODY)
    a = analyse_citations(cites, parse_reference_list(REFS), numeric)
    assert {a.in_text[i][1].surname for i in a.unmatched} == {"Lee", "Patel"}
    assert [a.in_text[ci][1].surname for ci, _ in a.year_mismatch] == ["Brown"]
    assert {a.references[i].surname for i in a.uncited} == {"Brown", "Zed"}


def test_analysis_refuses_to_judge_when_unsure():
    cites, numeric = extract_in_text([("s", "Shown in [1], [2], [3], [4] and [5].")])
    assert analyse_citations(cites, parse_reference_list(REFS), numeric) is None        # numeric style
    cites, numeric = extract_in_text([("s", "See (Aaa, 2001), (Bbb, 2002), (Ccc, 2003), (Ddd, 2004).")])
    assert analyse_citations(cites, parse_reference_list(REFS), numeric) is None        # nothing lines up
    assert analyse_citations(*extract_in_text(BODY)[:1], [], 0) is None                 # no reference list


def test_sentence_lookup_survives_whitespace_differences():
    assert sentence_with("First one.  Smith   (2020) said it. Last.", "Smith   (2020)") == "Smith (2020) said it."
