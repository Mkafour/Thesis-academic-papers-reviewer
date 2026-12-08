# B2: DOCX -> sections. Fixtures are hand-built XML, plus one real python-docx round trip.
import hashlib
import zipfile

import pytest

from app.docx_parser import ParseError, parse_docx
from app.upload_validation import UploadLimits, validate_docx

WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MNS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
MCNS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
NS = f'xmlns:w="{WNS}" xmlns:m="{MNS}" xmlns:mc="{MCNS}"'
LIMITS = UploadLimits(max_upload_bytes=5 * 1024 * 1024, max_extracted_bytes=200 * 1024 * 1024)
FILLER = "word " * 400


def doc_xml(body):
    return f'<?xml version="1.0"?><w:document {NS}><w:body>{body}</w:body></w:document>'


def p(text, style=None, ppr_extra=""):
    ppr = ""
    if style or ppr_extra:
        ppr = "<w:pPr>" + ('<w:pStyle w:val="' + style + '"/>' if style else "") + ppr_extra + "</w:pPr>"
    return f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"


def build(tmp_path, body="", styles=None, raw_doc=None):
    path = tmp_path / "t.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", raw_doc or doc_xml(body))
        if styles:
            zf.writestr("word/styles.xml", styles)
    return path


def parse(tmp_path, body, **kw):
    kw.setdefault("min_words", 0)
    return parse_docx(build(tmp_path, body, styles=kw.pop("styles", None)), **kw)


def outline(parsed):
    return [(s.kind, s.title, s.stable_key) for s in parsed.sections]


# ---- structure -------------------------------------------------------------

def test_headings_build_a_tree(tmp_path):
    body = (p("Introduction", "Heading1") + p(FILLER) + p("Background", "Heading2") + p("bg text")
            + p("Methods", "Heading1") + p("m"))
    parsed = parse(tmp_path, body)
    assert outline(parsed) == [("chapter", "Introduction", "ch1"), ("section", "Background", "ch1.1"),
                               ("chapter", "Methods", "ch2")]
    assert [s.order for s in parsed.sections] == [1, 2, 3]
    assert [s.parent_order for s in parsed.sections] == [None, 1, None]
    assert parsed.has_headings


def test_deeper_levels_become_subsections_and_skipped_levels_attach_to_nearest_parent(tmp_path):
    body = p("A", "Heading1") + p("B", "Heading3") + p("C", "Heading2") + p("D", "Heading3")
    parsed = parse(tmp_path, body)
    assert [(s.title, s.parent_order, s.kind) for s in parsed.sections] == [
        ("A", None, "chapter"), ("B", 1, "section"), ("C", 1, "section"), ("D", 3, "subsection")]


def test_text_before_first_heading_becomes_front_matter(tmp_path):
    parsed = parse(tmp_path, p("Preface words here") + p("One", "Heading1") + p("body"))
    assert outline(parsed)[0] == ("front_matter", "Front matter", "front-matter")
    assert parsed.sections[1].parent_order is None and parsed.sections[1].stable_key == "ch1"


def test_no_headings_gives_one_document_section(tmp_path):
    parsed = parse(tmp_path, p("just") + p("paragraphs"))
    assert outline(parsed) == [("section", "Document", "section")]
    assert not parsed.has_headings and parsed.sections[0].text == "just\n\nparagraphs"


def test_special_sections_get_their_own_kinds_and_keys(tmp_path):
    body = "".join(p(t, "Heading1") + p("x") for t in
                   ["Abstract", "1 Introduction", "References", "Appendix A", "Appendix B"])
    assert outline(parse(tmp_path, body)) == [
        ("abstract", "Abstract", "abstract"), ("chapter", "1 Introduction", "ch1"),
        ("references", "References", "references"), ("appendix", "Appendix A", "appendix-a"),
        ("appendix", "Appendix B", "appendix-b")]


def test_duplicate_titles_get_unique_keys(tmp_path):
    parsed = parse(tmp_path, p("Notes", "Heading1") + p("x") + p("Notes", "Heading1") + p("y"))
    keys = [s.stable_key for s in parsed.sections]
    assert len(set(keys)) == 2


# ---- heading detection ------------------------------------------------------

def test_direct_outline_level_makes_a_heading(tmp_path):
    parsed = parse(tmp_path, p("Custom heading", "Fancy", '<w:outlineLvl w:val="0"/>') + p("text"))
    assert outline(parsed)[0][:2] == ("chapter", "Custom heading")


def test_explicit_body_level_overrides_heading_style(tmp_path):
    parsed = parse(tmp_path, p("Not a heading", "Heading1", '<w:outlineLvl w:val="9"/>'))
    assert not parsed.has_headings


def test_custom_style_named_heading_2_and_inherited_levels(tmp_path):
    styles = (f'<w:styles xmlns:w="{WNS}">'
              '<w:style w:styleId="MyH2"><w:name w:val="heading 2"/></w:style>'
              '<w:style w:styleId="Child"><w:name w:val="Child"/><w:basedOn w:val="MyH2"/></w:style>'
              '<w:style w:styleId="Lvl1"><w:name w:val="Lvl1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style></w:styles>')
    body = p("Top", "Lvl1") + p("Sub", "Child")
    parsed = parse(tmp_path, body, styles=styles)
    assert [(s.title, s.kind, s.parent_order) for s in parsed.sections] == [("Top", "chapter", None), ("Sub", "section", 1)]


def test_very_long_heading_styled_paragraph_is_body_text(tmp_path):
    parsed = parse(tmp_path, p("long " * 150, "Heading1"))
    assert not parsed.has_headings


def test_table_cell_text_is_kept_but_never_a_heading(tmp_path):
    body = p("Results", "Heading1") + f'<w:tbl><w:tr><w:tc>{p("Cell text", "Heading1")}</w:tc></w:tr></w:tbl>'
    parsed = parse(tmp_path, body)
    assert len(parsed.sections) == 1 and "Cell text" in parsed.sections[0].text and parsed.table_count == 1


# ---- what is skipped / counted ---------------------------------------------

def test_table_of_contents_lines_are_skipped(tmp_path):
    parsed = parse(tmp_path, p("Contents", "Heading1") + p("1 Intro ..... 3", "TOC1") + p("real text"))
    assert "Intro" not in parsed.sections[0].text and "real text" in parsed.sections[0].text


def test_tracked_deletions_fallbacks_and_text_boxes_are_ignored(tmp_path):
    body = (p("S", "Heading1")
            + '<w:p><w:del><w:r><w:delText>gone</w:delText></w:r></w:del><w:r><w:t>kept</w:t></w:r></w:p>'
            + '<w:p><mc:AlternateContent><mc:Choice><w:r><w:t>real</w:t></w:r></mc:Choice>'
              '<mc:Fallback><w:r><w:t>dup</w:t></w:r></mc:Fallback></mc:AlternateContent></w:p>'
            + '<w:p><w:r><w:pict><w:txbxContent><w:p><w:r><w:t>boxed</w:t></w:r></w:p></w:txbxContent></w:pict></w:r></w:p>')
    text = parse(tmp_path, body).sections[0].text
    assert "kept" in text and "real" in text
    for hidden in ("gone", "dup", "boxed"):
        assert hidden not in text


def test_figures_equations_and_tables_are_counted(tmp_path):
    body = (p("S", "Heading1")
            + '<w:p><w:r><w:drawing/></w:r></w:p>'
            + '<w:p><w:r><w:pict/></w:r></w:p>'
            + '<w:p><m:oMathPara><m:oMath><m:r><m:t>x</m:t></m:r></m:oMath></m:oMathPara></w:p>'
            + '<w:p><w:r><w:t>see </w:t></w:r><m:oMath><m:r><m:t>y</m:t></m:r></m:oMath></w:p>'
            + f'<w:tbl><w:tr><w:tc>{p("a b")}</w:tc></w:tr></w:tbl>')
    parsed = parse(tmp_path, body)
    assert (parsed.image_count, parsed.equation_count, parsed.table_count) == (2, 2, 1)
    assert "[figure]" in parsed.sections[0].text and "[equation]" in parsed.sections[0].text
    assert parsed.word_count == 4  # S, see, a, b; markers are not words


# ---- limits and hostile input ----------------------------------------------

def test_too_long(tmp_path):
    with pytest.raises(ParseError) as exc:
        parse(tmp_path, p("S", "Heading1") + p(FILLER), max_words=100)
    assert exc.value.code == "too_long"


def test_too_short_by_default(tmp_path):
    with pytest.raises(ParseError) as exc:
        parse_docx(build(tmp_path, p("Tiny", "Heading1") + p("hello")), max_words=1000)
    assert exc.value.code == "too_short"


def test_too_many_sections(tmp_path):
    body = "".join(p(f"H{i}", "Heading1") for i in range(2001))
    with pytest.raises(ParseError) as exc:
        parse(tmp_path, body)
    assert exc.value.code == "too_many_sections"


def test_entity_declarations_are_rejected(tmp_path):
    raw = (f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
           f'<w:document {NS}><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(ParseError) as exc:
        parse_docx(build(tmp_path, raw_doc=raw), min_words=0)
    assert exc.value.code == "unsafe_xml"


def test_deeply_nested_structure_does_not_crash(tmp_path):
    nest = "<w:sdt><w:sdtContent>" * 3000 + p("x") + "</w:sdtContent></w:sdt>" * 3000
    with pytest.raises(ParseError) as exc:
        parse(tmp_path, nest)
    assert exc.value.code == "corrupt"


def test_missing_document_part_and_garbage_zip(tmp_path):
    path = tmp_path / "t.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("other.xml", "<x/>")
    with pytest.raises(ParseError) as exc:
        parse_docx(path, min_words=0)
    assert exc.value.code == "corrupt"
    path.write_bytes(b"not a zip")
    with pytest.raises(ParseError):
        parse_docx(path, min_words=0)


# ---- hashes ----------------------------------------------------------------

def test_text_hash_is_of_normalised_text(tmp_path):
    parsed = parse(tmp_path, p("S", "Heading1") + p("a   b") + p("c"))
    s = parsed.sections[0]
    assert s.text == "a b\n\nc"
    assert s.text_hash == hashlib.sha256(b"a b c").hexdigest()


# ---- a real Word-style file: must pass the validator AND parse --------------

def test_real_python_docx_file_passes_validator_and_parses(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Introduction", 1)
    d.add_paragraph("word " * 400)
    d.add_heading("Background", 2)
    d.add_paragraph("more words here")
    d.add_heading("Methods", 1)
    d.add_paragraph("method text")
    path = tmp_path / "real.docx"
    d.save(path)
    validate_docx(path, LIMITS)
    parsed = parse_docx(path, max_words=120000)
    assert [(s.kind, s.title) for s in parsed.sections if s.kind != "front_matter"] == [
        ("chapter", "Introduction"), ("section", "Background"), ("chapter", "Methods")]
    assert parsed.word_count >= 400


def test_a_book_length_document_parses_quickly(tmp_path):
    import time
    docx = pytest.importorskip("docx")
    d = docx.Document()
    for ch in range(1, 13):
        d.add_heading(f"Chapter {ch}", 1)
        for sec in range(1, 4):
            d.add_heading(f"Section {ch}.{sec}", 2)
            for _ in range(10):
                d.add_paragraph("lorem ipsum dolor sit amet " * 25)
    path = tmp_path / "book.docx"
    d.save(path)
    start = time.perf_counter()
    parsed = parse_docx(path, max_words=120000)
    assert time.perf_counter() - start < 3
    assert parsed.word_count > 30000
    assert sum(1 for s in parsed.sections if s.kind == "chapter") == 12
    assert len(parsed.sections) >= 48
