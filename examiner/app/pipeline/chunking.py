"""
Split section text into numbered sentences and chunks small enough for one model call.

The model is asked to return sentence NUMBERS, never free text. The app then copies the exact
sentence itself, so a quote can never be invented and injected text has nowhere to go.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List

from app.llm.types import estimate_tokens

_ABBREV = {"e.g", "i.e", "etc", "al", "fig", "figs", "eq", "eqs", "no", "nos", "vs", "dr", "mr", "mrs", "ms",
           "prof", "cf", "approx", "ca", "sec", "ch", "pp", "p", "vol", "ed", "eds", "st", "inc", "ltd", "et", "resp",
           "ph.d", "d"}
_CANDIDATE = re.compile(
    r'[.!?]+["\u201d\u2019)\]]*\s+(?=["\u201c\u2018(\[]*[A-Z0-9]|\[(?:figure|equation)\])')
_TRAIL = '.!?"\u201d\u2019)]'
_QUOTES = '"\u201d\u2019)]'
_ORPHAN_FRAGMENT = re.compile(r"^[\s)\]}\.,;:!?0-9–—-]+$")


def _is_fragment(sentence: str) -> bool:
    """Reject stray fragments like '1995).' that contain no real words."""
    stripped = sentence.strip()
    if not stripped:
        return True
    has_word = bool(re.search(r"[A-Za-z]{3,}", stripped))
    return not has_word and bool(_ORPHAN_FRAGMENT.match(stripped))


def split_sentences(text: str) -> List[str]:
    sentences: List[str] = []
    for paragraph in re.split(r"\n+", text):
        para = " ".join(paragraph.split())
        if not para:
            continue
        start = 0
        for m in _CANDIDATE.finditer(para):
            end = m.start() + len(m.group().rstrip())
            candidate = para[start:end]
            if candidate.rstrip(_QUOTES).endswith("."):
                bare = candidate.rsplit(None, 1)[-1].rstrip(_TRAIL)
                if bare.lower() in _ABBREV or re.fullmatch(r"[A-Z]", bare):
                    continue  # abbreviation or initial: not a sentence end
            cleaned = candidate.strip()
            if not _is_fragment(cleaned):
                sentences.append(cleaned)
            start = m.end()
        tail = para[start:].strip()
        if tail and not _is_fragment(tail):
            sentences.append(tail)
    return sentences


@dataclass(frozen=True)
class Chunk:
    section_id: str
    stable_key: str
    title: str
    index: int                 # position of the chunk within its section
    sentences: tuple

    def numbered(self) -> str:
        return "\n".join(f"[{i}] {s}" for i, s in enumerate(self.sentences, 1))


def _hard_split(sentence: str, max_chars: int) -> List[str]:
    parts: List[str] = []
    cur = ""
    for word in sentence.split(" "):
        if cur and len(cur) + 1 + len(word) > max_chars:
            parts.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        parts.append(cur)
    out: List[str] = []
    for part in parts:
        while len(part) > max_chars:
            out.append(part[:max_chars])
            part = part[max_chars:]
        out.append(part)
    return out


def chunk_section(section_id: str, stable_key: str, title: str, text: str, max_tokens: int = 1800) -> List[Chunk]:
    limit_chars = int(max_tokens * 3.5)
    max_sentence = limit_chars - 16
    sentences: List[str] = []
    for s in split_sentences(text):
        sentences.extend([s] if len(s) <= max_sentence else _hard_split(s, max_sentence))
    groups: List[List[str]] = []
    cur: List[str] = []
    size = 0
    for s in sentences:
        cost = len(s) + 7  # room for "[nnn] " and a newline
        if cur and size + cost > limit_chars:
            groups.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += cost
    if cur:
        groups.append(cur)
    return [Chunk(section_id, stable_key, title, i, tuple(g)) for i, g in enumerate(groups)]


def plan_chunks(sections: Iterable, max_tokens: int = 1800) -> List[Chunk]:
    chunks: List[Chunk] = []
    for s in sections:
        chunks.extend(chunk_section(s.id, s.stable_key, s.title, s.text, max_tokens))
    return chunks