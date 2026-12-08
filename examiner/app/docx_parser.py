"""
DOCX -> section tree (B2).

Reads word/document.xml (and styles.xml) directly with defusedxml, so the parser only ever sees
XML that upload_validation has already screened. Pure functions: no web, database or file writes.

Rules:
- Headings come from paragraph outline level, then style outline level (following basedOn),
  then the standard "Heading N" style names. Very long "headings" are treated as body text.
- Skipped on purpose: tracked deletions, mc:Fallback duplicates, text boxes, table-of-contents lines.
- Figures and equations stay in the text as [figure] / [equation] markers, so later stages can tell
  that something was there. They are not counted as words.
"""
from __future__ import annotations

import hashlib
import re
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional
from xml.etree.ElementTree import ParseError as XmlParseError

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

MAX_XML_BYTES = 40 * 1024 * 1024
MAX_SECTIONS = 2000
MAX_HEADING_CHARS = 200
MIN_WORDS_DEFAULT = 300

_HEADING_RE = re.compile(r"^heading\s*([1-9])$")
_TOC_RE = re.compile(r"^toc\s*\d")
_WORD_RE = re.compile(r"\w+(?:['\u2019\-]\w+)*")
_MARKER_RE = re.compile(r"\[(?:figure|equation)\]")

_CONTAINERS = {W + n for n in ("sdt", "sdtContent", "tr", "tc", "customXml", "ins", "moveTo", "smartTag")}
_SKIP = {W + n for n in ("delText", "instrText", "del", "moveFrom", "txbxContent", "rPr", "pPr")} | {MC + "Fallback"}

_SPECIAL_KINDS = [
    (re.compile(r"^(abstract|summary)\b"), "abstract"),
    (re.compile(r"^(references?|bibliography|works cited|reference list)$"), "references"),
    (re.compile(r"^appendi(x|ces)\b"), "appendix"),
    (re.compile(r"^acknowledge?ments?$"), "acknowledgements"),
    (re.compile(r"^(table of contents|contents|list of (figures|tables|abbreviations|symbols))$"), "front_matter"),
]


class ParseError(Exception):
    """A document we cannot turn into an outline. `code` is stable; `message` is user-safe."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParsedSection:
    order: int                  # 1-based position in the document
    parent_order: Optional[int]  # order of the parent section, None for top level
    kind: str
    title: str
    text: str
    text_hash: str
    stable_key: str
    word_count: int


@dataclass(frozen=True)
class ParsedDocument:
    sections: list
    word_count: int
    image_count: int
    equation_count: int
    table_count: int
    has_headings: bool


@dataclass
class _Counts:
    images: int = 0
    equations: int = 0
    tables: int = 0


@dataclass
class _Style:
    name: str
    level: Optional[int]
    based_on: Optional[str]


@dataclass
class _Draft:
    title: str
    parent: Optional[int]
    paras: list


# ---- reading ------------------------------------------------------------

def _read_xml(zf: zipfile.ZipFile, name: str, required: bool):
    try:
        info = zf.getinfo(name)
    except KeyError:
        if required:
            raise ParseError("corrupt", "This is not a valid Word document.")
        return None
    with zf.open(info) as fh:
        data = fh.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES:
        raise ParseError("too_long", "The document is too large to analyse.")
    try:
        return SafeET.fromstring(data, forbid_dtd=True)
    except DefusedXmlException:
        raise ParseError("unsafe_xml", "The file contains unsafe XML.")
    except XmlParseError:
        raise ParseError("corrupt", "The file is damaged or is not a valid .docx.")


def _outline_level(ppr) -> Optional[int]:
    """1-8 for outline levels 0-7, 0 for explicit body text (9), None if not set."""
    if ppr is None:
        return None
    el = ppr.find(W + "outlineLvl")
    if el is None:
        return None
    try:
        v = int(el.get(W + "val"))
    except (TypeError, ValueError):
        return None
    return v + 1 if 0 <= v <= 8 else 0


def _load_styles(root) -> dict:
    out = {}
    if root is None:
        return out
    for st in root.iter(W + "style"):
        sid = st.get(W + "styleId")
        if not sid:
            continue
        name_el, based = st.find(W + "name"), st.find(W + "basedOn")
        out[sid] = _Style(
            ((name_el.get(W + "val") if name_el is not None else "") or "").lower(),
            _outline_level(st.find(W + "pPr")),
            based.get(W + "val") if based is not None else None,
        )
    return out


def _style_level(styles: dict, sid: Optional[str]) -> int:
    seen = set()
    while sid and sid not in seen and len(seen) < 10:
        seen.add(sid)
        st = styles.get(sid)
        if st is not None and st.level is not None:
            return st.level
        m = (st and _HEADING_RE.match(st.name)) or _HEADING_RE.match(sid.lower())
        if m:
            return int(m.group(1))
        sid = st.based_on if st is not None else None
    return 0


# ---- walking ------------------------------------------------------------

def _iter_paragraphs(el, in_table: bool, counts: _Counts) -> Iterator:
    for ch in el:
        tag = ch.tag
        if tag == W + "p":
            yield ch, in_table
        elif tag == W + "tbl":
            counts.tables += 1
            yield from _iter_paragraphs(ch, True, counts)
        elif tag in _CONTAINERS:
            yield from _iter_paragraphs(ch, in_table, counts)


def _walk(el, out: list, counts: _Counts) -> None:
    for ch in el:
        tag = ch.tag
        if tag == W + "t":
            out.append(ch.text or "")
        elif tag == W + "tab":
            out.append(" ")
        elif tag in (W + "br", W + "cr"):
            out.append(" ")
        elif tag in (W + "drawing", W + "pict"):
            counts.images += 1
            out.append(" [figure] ")
        elif tag in (M + "oMathPara", M + "oMath"):
            counts.equations += 1
            out.append(" [equation] ")
        elif tag in _SKIP:
            continue
        else:
            _walk(ch, out, counts)


def _words(text: str) -> int:
    return len(_WORD_RE.findall(_MARKER_RE.sub(" ", text)))


def _normalise(text: str) -> str:
    return " ".join(text.split())


def _classify(title: str, depth: int) -> str:
    if depth == 1:
        plain = re.sub(r"^[\d.\s]+", "", title.strip().lower())
        for pattern, kind in _SPECIAL_KINDS:
            if pattern.match(plain):
                return kind
        return "chapter"
    return "section" if depth == 2 else "subsection"


# ---- building -----------------------------------------------------------

def parse_docx(path, max_words: Optional[int] = None, min_words: int = MIN_WORDS_DEFAULT) -> ParsedDocument:
    if max_words is None:
        from app.config import settings
        max_words = settings.MAX_WORDS
    try:
        with zipfile.ZipFile(Path(path)) as zf:
            doc = _read_xml(zf, "word/document.xml", True)
            styles = _load_styles(_read_xml(zf, "word/styles.xml", False))
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
        raise ParseError("corrupt", "The file is damaged or is not a valid .docx.")
    body = doc.find(W + "body")
    if body is None:
        raise ParseError("corrupt", "This is not a valid Word document.")
    try:
        return _build(body, styles, max_words, min_words)
    except RecursionError:
        raise ParseError("corrupt", "The document structure is too deeply nested.")


def _build(body, styles: dict, max_words: int, min_words: int) -> ParsedDocument:
    counts = _Counts()
    drafts: list = []
    stack: list = []          # (depth, index into drafts)
    depths: list = []
    front: list = []
    total_words = 0

    for p, in_table in _iter_paragraphs(body, False, counts):
        ppr = p.find(W + "pPr")
        ps = ppr.find(W + "pStyle") if ppr is not None else None
        sid = ps.get(W + "val") if ps is not None else None
        style = styles.get(sid) if sid else None
        if sid and (_TOC_RE.match(sid.lower()) or (style and _TOC_RE.match(style.name))):
            continue

        direct = _outline_level(ppr)
        level = direct if direct is not None else _style_level(styles, sid)

        parts: list = []
        _walk(p, parts, counts)
        text = _normalise("".join(parts))
        if not text:
            continue
        total_words += _words(text)

        title = _normalise(_MARKER_RE.sub(" ", text))
        if level >= 1 and not in_table and title and len(title) <= MAX_HEADING_CHARS:
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else None
            drafts.append(_Draft(title[:500], parent, []))
            depths.append(len(stack) + 1)
            stack.append((level, len(drafts) - 1))
        elif drafts:
            drafts[-1].paras.append(text)
        else:
            front.append(text)

    if total_words > max_words:
        raise ParseError("too_long", f"The document is longer than {max_words:,} words.")
    if total_words < min_words:
        raise ParseError("too_short", "The document has too little text to audit. Is it made of scanned images?")
    if len(drafts) > MAX_SECTIONS:
        raise ParseError("too_many_sections", "The document has too many headings to outline.")

    entries: list = []        # (title, parent_index_in_entries, depth, paras, kind_override)
    if drafts:
        if any(_words(t) for t in front):
            entries.append(("Front matter", None, 1, front, "front_matter"))
        offset = len(entries)
        for i, d in enumerate(drafts):
            entries.append((d.title, None if d.parent is None else d.parent + offset, depths[i], d.paras, None))
    else:
        entries.append(("Document", None, 1, front, "section"))

    sections = _assemble(entries)
    return ParsedDocument(sections, total_words, counts.images, counts.equations, counts.tables, bool(drafts))


def _assemble(entries: list) -> list:
    keys: list = []
    used: set = set()
    child_counts: dict = {}
    chapters = appendices = 0
    out = []
    for idx, (title, parent, depth, paras, forced) in enumerate(entries):
        kind = forced or _classify(title, depth)
        if parent is None:
            if kind == "chapter":
                chapters += 1
                key = f"ch{chapters}"
            elif kind == "appendix":
                appendices += 1
                key = f"appendix-{chr(96 + appendices) if appendices <= 26 else appendices}"
            else:
                key = re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-") or "section"
        else:
            child_counts[parent] = child_counts.get(parent, 0) + 1
            key = f"{keys[parent]}.{child_counts[parent]}"
        base, n = key[:100], 2
        while key in used:
            key = f"{base[:90]}-{n}"
            n += 1
        used.add(key)
        keys.append(key)

        text = "\n\n".join(paras)
        out.append(ParsedSection(
            order=idx + 1,
            parent_order=None if parent is None else parent + 1,
            kind=kind,
            title=title,
            text=text,
            text_hash=hashlib.sha256(_normalise(text).encode("utf-8")).hexdigest(),
            stable_key=key,
            word_count=_words(text),
        ))
    return out
