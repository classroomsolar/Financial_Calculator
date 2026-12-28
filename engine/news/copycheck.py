"""The words of a text, for the rule that at most 12 consecutive words of a source may be kept
(web_articles.py). Lower case, punctuation ignored, end-of-line hyphenation joined ("compa-\\nny" -> "company").
"""
from __future__ import annotations

import re

WORD_RE = re.compile(r"[a-z0-9]+")
_EOL_HYPHEN = re.compile(r"(\w)[-\u2010\u00ad][ \t]*\r?\n\s*(\w)")


def normalise(text: str) -> str:
    """Join end-of-line hyphenation, drop soft hyphens, collapse whitespace."""
    t = _EOL_HYPHEN.sub(r"\1\2", text or "")
    t = t.replace("\u00ad", "")
    return " ".join(t.split())


def words(text: str) -> list[str]:
    return WORD_RE.findall(normalise(text).lower().replace("’", "'").replace("'", ""))


