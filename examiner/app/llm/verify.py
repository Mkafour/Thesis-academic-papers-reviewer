"""Check that a quote the model returned really appears in the source text. Unproven quotes are dropped."""
from __future__ import annotations

import re
import unicodedata

_TRANSLATE = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                            "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " "})


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).translate(_TRANSLATE).split()).casefold()


def quote_in_text(quote: str, text: str, min_chars: int = 12) -> bool:
    """True if every fragment of the quote (split at an ellipsis) appears in the text, in order."""
    q = normalise(quote).strip(" .\"'")
    fragments = [f.strip(" .\"'") for f in re.split(r"\.{3}|\u2026", q) if f.strip(" .\"'")]
    if len("".join(fragments)) < min_chars:
        return False
    haystack, pos = normalise(text), 0
    for fragment in fragments:
        found = haystack.find(fragment, pos)
        if found == -1:
            return False
        pos = found + len(fragment)
    return True
