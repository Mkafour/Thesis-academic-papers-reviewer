"""Author-year citation and reference-list parsing (Harvard / APA style). Pure functions, no database."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.pipeline.chunking import split_sentences

NAME = r"[A-Z][\w'\u2019\-]+"
YEAR = r"(?:19|20)\d{2}[a-z]?"
_PAREN = re.compile(r"\(([^()]*?" + YEAR + r"[^()]*?)\)")
_ITEM = re.compile(rf"(?P<name>{NAME})(?:\s+(?:and|&)\s+{NAME}|\s+et\s+al\.?)?,?\s+(?P<year>{YEAR})\b")
_NARRATIVE = re.compile(rf"(?P<name>{NAME})(?:\s+(?:and|&)\s+{NAME}|\s+et\s+al\.?)?\s+\((?P<year>{YEAR})\b[^)]*\)")
_NUMERIC = re.compile(r"\[\d+(?:\s*[,\u2013\-]\s*\d+)*\]")
_REF_INDIVIDUAL = re.compile(r"^\s*(?P<s>[^\W\d_][\w'\u2019\-\s]{0,40}?)\s*,")
_REF_YEAR_PAREN = re.compile(rf"\(\s*(?P<y>{YEAR})\s*\)")
_REF_YEAR_ANY = re.compile(rf"\b(?P<y>{YEAR})\b")
_DOI = re.compile(r"10\.\d{4,9}/\S+")


@dataclass(frozen=True)
class InText:
    raw: str        # for display, e.g. "(Smith, 2020)"
    needle: str     # exactly as written in the text, used to find the sentence
    surname: str
    year: str       # "2020" or "2020a"
    position: int


@dataclass(frozen=True)
class ReferenceDraft:
    raw: str
    surname: str    # empty for corporate or unrecognised authors
    year: Optional[str]
    doi: Optional[str]
    corporate: bool


@dataclass
class CitationAnalysis:
    in_text: List[Tuple[str, InText]]
    references: List[ReferenceDraft]
    link: Dict[int, Optional[int]] = field(default_factory=dict)   # in-text index -> reference index
    unmatched: List[int] = field(default_factory=list)             # cited, not in the list
    year_mismatch: List[Tuple[int, int]] = field(default_factory=list)
    uncited: List[int] = field(default_factory=list)               # in the list, never cited


def find_in_text(text: str) -> List[InText]:
    found: List[InText] = []
    for m in _PAREN.finditer(text):
        content, base = m.group(1), m.start(1)
        for it in _ITEM.finditer(content):
            found.append(InText(f"({it.group(0)})", it.group(0), it.group("name"), it.group("year"), base + it.start()))
    for m in _NARRATIVE.finditer(text):
        found.append(InText(m.group(0), m.group(0), m.group("name"), m.group("year"), m.start()))
    return sorted(found, key=lambda c: c.position)


def extract_in_text(body: List[Tuple[str, str]]) -> Tuple[List[Tuple[str, InText]], int]:
    """body is a list of (section_id, text). Returns the citations and the count of [1]-style marks."""
    cites: List[Tuple[str, InText]] = []
    numeric = 0
    for section_id, text in body:
        cites.extend((section_id, c) for c in find_in_text(text))
        numeric += len(_NUMERIC.findall(text))
    return cites, numeric


def parse_reference(raw: str) -> ReferenceDraft:
    m = _REF_INDIVIDUAL.match(raw)
    surname = m.group("s").strip() if m else ""
    ym = _REF_YEAR_PAREN.search(raw) or _REF_YEAR_ANY.search(raw)
    doi = _DOI.search(raw)
    return ReferenceDraft(raw=raw, surname=surname, year=ym.group("y") if ym else None,
                          doi=doi.group(0).rstrip(".,;)") if doi else None, corporate=not surname)


def parse_reference_list(text: str) -> List[ReferenceDraft]:
    entries: List[ReferenceDraft] = []
    for line in text.split("\n"):
        line = " ".join(line.split())
        if len(line) >= 25 and (_REF_YEAR_PAREN.search(line) or _REF_YEAR_ANY.search(line)):
            entries.append(parse_reference(line))
    return entries


def norm_name(name: str) -> str:
    """Last word of a surname, lower-cased, accents and punctuation removed ("van der Berg" -> "berg")."""
    tokens = name.split()
    if not tokens:
        return ""
    last = "".join(ch for ch in unicodedata.normalize("NFKD", tokens[-1]) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", last.casefold())


def _years_match(cite: str, ref: Optional[str]) -> bool:
    if not ref or cite[:4] != ref[:4]:
        return False
    cs, rs = cite[4:], ref[4:]
    return not cs or not rs or cs == rs


def analyse_citations(in_text: List[Tuple[str, InText]], refs: List[ReferenceDraft],
                      numeric_marks: int = 0) -> Optional[CitationAnalysis]:
    """None means "cannot judge": numeric style, too few citations, or the formats do not line up."""
    if len(refs) < 3:
        return None
    if numeric_marks == 0 and len(in_text) == 0:
        uncited = [i for i, r in enumerate(refs) if not r.corporate and r.year]
        return CitationAnalysis(in_text=[], references=refs, uncited=uncited)
    if numeric_marks > len(in_text) or len(in_text) < 3:
        return None
    by_surname: Dict[str, List[int]] = {}
    for i, r in enumerate(refs):
        if r.surname:
            by_surname.setdefault(norm_name(r.surname), []).append(i)
    analysis = CitationAnalysis(in_text=in_text, references=refs)
    cited = set()
    for ci, (_, cite) in enumerate(in_text):
        candidates = by_surname.get(norm_name(cite.surname), [])
        hit = next((ri for ri in candidates if _years_match(cite.year, refs[ri].year)), None)
        if hit is not None:
            analysis.link[ci] = hit
            cited.add(hit)
        else:
            analysis.link[ci] = None
            if candidates:
                analysis.year_mismatch.append((ci, candidates[0]))
            else:
                analysis.unmatched.append(ci)
    if len(cited) == 0 or sum(1 for v in analysis.link.values() if v is not None) / len(in_text) < 0.3:
        return None  # almost nothing lines up: the citation style is probably not recognised
    analysis.uncited = [i for i, r in enumerate(refs) if i not in cited and not r.corporate and r.year]
    return analysis


def sentence_with(text: str, needle: str) -> Optional[str]:
    n = " ".join(needle.split())
    for s in split_sentences(text):
        if n in s:
            return s
    return None