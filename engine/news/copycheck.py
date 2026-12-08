"""Copy check: stored summaries must be our own words (AD7, PROJECT_MASTER section 12 rule 5).

Rules for every free-text field the reader keeps (summaries first of all):
  * never more than 12 consecutive words of the newspaper. A run of 13 or more words that also
    appears in the paper's extracted text -> the summary is REMOVED (the fact itself is kept);
    other short text fields (names, "as printed" prices) with such a run are also removed;
  * at most 40 words. A longer summary is TRIMMED to 40 words;
  * a page with no extractable text (a scanned image) cannot be checked: the summary is kept
    only up to 25 words and marked UNVERIFIABLE_SCANNED.

Words are compared lower-case with punctuation ignored, so "Rs 1,250-crore order" and
"rs 1 250 crore order" count as the same words. Before tokenising, pypdf's end-of-line
hyphenation is joined ("compa-\nny" -> "company"; soft hyphens removed) and whitespace is
normalised. Because a line-end hyphen can also be a real one ("long-\nterm"), the paper is
indexed both joined and as printed, so a copied run is caught either way.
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


def words(text: str, *, join_hyphens: bool = True) -> list[str]:
    t = normalise(text) if join_hyphens else " ".join((text or "").split())
    return WORD_RE.findall(t.lower().replace("’", "'").replace("'", ""))


class PaperText:
    """The extracted text of one paper, indexed for 'longest copied run' look-ups."""

    def __init__(self, page_texts: dict[int, str], max_run_words: int = 12):
        self.n = max_run_words + 1          # a forbidden run has n words
        self.page_has_text = {p: len(words(t)) >= 5 for p, t in page_texts.items()}
        self.shingles: set[tuple] = set()
        for t in page_texts.values():
            for w in {tuple(words(t)), tuple(words(t, join_hyphens=False))}:
                for i in range(len(w) - self.n + 1):
                    self.shingles.add(w[i:i + self.n])

    def has_text(self, page: int) -> bool:
        return self.page_has_text.get(page, False)

    def copied_run(self, text: str) -> bool:
        """True when `text` holds a run of more than max_run_words words found in the paper."""
        w = words(text)
        return any(tuple(w[i:i + self.n]) in self.shingles for i in range(len(w) - self.n + 1))


def _trim(text: str, limit: int) -> str:
    parts = text.split()
    return " ".join(parts[:limit]).rstrip(",;:-") + ("..." if len(parts) > limit else "")


def check_item(fact: dict, page: int, paper: PaperText, cfg: dict) -> dict:
    """Apply the copy rules to one AI fact IN PLACE; return its copy_check record."""
    max_words = int(cfg.get("max_summary_words", 40))
    max_scanned = int(cfg.get("max_summary_words_scanned", 25))
    notes = []
    # Short fields first: a copied run inside a name/price field is removed too (rare, but the rule is absolute).
    for k, v in list(fact.items()):
        if k != "summary" and isinstance(v, str) and len(words(v)) > paper.n - 1 and paper.copied_run(v):
            # required string fields cannot be null; shorten them to the first few words instead
            fact[k] = _trim(v, paper.n - 1) if k in ("market_text", "subject_text", "company_text", "action_text",
                                                      "name", "value_text") else None
            notes.append(f"{k} shortened: copied run")
    s = fact.get("summary")
    if not s:
        return {"status": "NO_SUMMARY", "words": 0, "detail": "; ".join(notes) or None}
    if paper.copied_run(s):
        fact["summary"] = None
        notes.append(f"summary removed: a run of {paper.n}+ words matches the paper text")
        return {"status": "REMOVED_COPY_RUN", "words": 0, "detail": "; ".join(notes)[:200]}
    if not paper.has_text(page):
        n = len(s.split())
        if n > max_scanned:
            fact["summary"] = _trim(s, max_scanned)
        notes.append(f"page {page} has no extractable text; summary kept to {max_scanned} words, run check not possible")
        return {"status": "UNVERIFIABLE_SCANNED", "words": min(n, max_scanned), "detail": "; ".join(notes)[:200]}
    n = len(s.split())
    if n > max_words:
        fact["summary"] = _trim(s, max_words)
        notes.append(f"summary trimmed from {n} to {max_words} words")
        return {"status": "TRIMMED", "words": max_words, "detail": "; ".join(notes)[:200]}
    return {"status": "PASS", "words": n, "detail": "; ".join(notes)[:200] or None}
