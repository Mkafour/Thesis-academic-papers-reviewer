# Sentence splitting and chunking (pure functions, no database).
from app.llm.types import estimate_tokens
from app.pipeline.chunking import chunk_section, split_sentences


def test_basic_sentences():
    assert split_sentences("The sample was large. It had 240 people! Was it enough? Yes.") == [
        "The sample was large.", "It had 240 people!", "Was it enough?", "Yes."]


def test_abbreviations_and_citations_do_not_split():
    text = "Smith et al. (2020) found this. See Fig. 3 for details, e.g. the trend. Next point."
    assert split_sentences(text) == ["Smith et al. (2020) found this.", "See Fig. 3 for details, e.g. the trend.",
                                     "Next point."]


def test_decimals_and_initials_do_not_split():
    assert len(split_sentences("The mean was 3.5 overall. Next.")) == 2
    assert len(split_sentences("Written by J. Smith in 2020. Done.")) == 2


def test_paragraphs_and_markers():
    assert split_sentences("First para.\n\nSecond para.") == ["First para.", "Second para."]
    assert split_sentences("Results are shown. [figure] The chart shows growth.") == [
        "Results are shown.", "[figure] The chart shows growth."]


def test_empty_text():
    assert split_sentences("") == [] and split_sentences("  \n\n ") == []


def test_chunks_cover_every_sentence_in_order_and_fit_the_budget():
    text = " ".join(f"Sentence number {i} is right here." for i in range(400))
    chunks = chunk_section("sec1", "ch1", "Intro", text, max_tokens=200)
    assert len(chunks) > 1
    assert [s for c in chunks for s in c.sentences] == split_sentences(text)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(estimate_tokens(c.numbered()) <= 200 for c in chunks)


def test_numbering_starts_at_one_in_each_chunk():
    chunk = chunk_section("s", "ch1", "T", "Alpha is first. Beta is second.")[0]
    assert chunk.numbered() == "[1] Alpha is first.\n[2] Beta is second."


def test_a_giant_sentence_is_split_to_fit():
    chunks = chunk_section("s", "ch1", "T", "word " * 3000, max_tokens=500)
    assert len(chunks) > 1
    assert all(estimate_tokens(c.numbered()) <= 500 for c in chunks)
