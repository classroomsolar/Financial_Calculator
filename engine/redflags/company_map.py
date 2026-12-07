"""Item text -> NSE symbol, using the Step 2A universe file (symbol, company_name, isin).

Conservative by design: a wrong mapping could put a sell label on the wrong stock, while an
unmapped item only stays visible in the 'unresolved' list. So:
  * a name matches only as the company's FULL registered name ("Ltd." and "Limited" are treated
    as the same word; "&" and "and" too; punctuation and case are ignored);
  * the match must start a name: the word before it must be lower-case, punctuation, the start of
    the text or a linking word ("of", "on", "against", "M/s" ...). So "Kirloskar Ferrous
    Industries Limited" never matches a universe name "Industries Limited" inside it;
  * "ABC Power Private Limited" never matches "ABC Power Limited" (the words differ);
  * an explicit NSE symbol (from the newspaper reader) is accepted only if it is in the universe;
  * no fuzzy matching and no aliases here (the newspaper reader has its own resolver, Step 2B).
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

LINK_WORDS = {"of", "on", "against", "by", "in", "for", "and", "the", "m/s", "m/s.", "vs", "vs.", "v.", "v",
              "re", "to", "from", "with", "at", "between"}


def normalise(name: str) -> str:
    """Upper-case words only; LTD/LTD. -> LIMITED; & -> AND; other punctuation dropped."""
    s = (name or "").upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    words = ["LIMITED" if w == "LTD" else w for w in s.split()]
    return " ".join(words)


class Universe:
    """The NSE universe: {symbol: company_name}, with a name index for matching."""

    def __init__(self, rows: list[dict], source: str = "?"):
        self.source = source
        self.by_symbol = {}
        self.by_name = {}
        for r in rows:
            sym = (r.get("symbol") or "").strip().upper()
            name = (r.get("company_name") or "").strip()
            if not sym or not name:
                continue
            self.by_symbol[sym] = name
            self.by_name.setdefault(normalise(name), set()).add(sym)
        # longest names first, so "Tata Motors Limited" wins over a shorter name inside it
        self._names = sorted(self.by_name, key=len, reverse=True)

    def __len__(self):
        return len(self.by_symbol)

    @classmethod
    def load(cls, path) -> "Universe | None":
        p = Path(path)
        if not p.exists():
            return None
        with p.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        need = {"symbol", "company_name"}
        if rows and not need <= set(rows[0]):
            raise ValueError(f"{p}: needs columns {sorted(need)}, has {sorted(rows[0])}")
        return cls(rows, source=str(p))

    # ----- resolution -----
    def symbol_ok(self, symbol: str | None) -> str | None:
        s = (symbol or "").strip().upper()
        return s if s in self.by_symbol else None

    def by_exact_name(self, name: str | None) -> str | None:
        """A name given on its own (IBBI debtor, newspaper 'company'): exact normalised match, with or
        without a trailing LIMITED. Two symbols for one name -> None (ambiguous)."""
        n = normalise(name or "")
        if not n:
            return None
        cands = set(self.by_name.get(n, set()))
        if not n.endswith(" LIMITED"):
            cands |= self.by_name.get(n + " LIMITED", set())
        return next(iter(cands)) if len(cands) == 1 else None

    def find_in_text(self, text: str) -> list[str]:
        """Every universe company whose full name appears in the text at the start of a name."""
        found, taken = [], []
        if not text:
            return found
        tokens = list(re.finditer(r"[A-Za-z0-9&/.']+", text))
        norm_tokens = [normalise(t.group()) for t in tokens]
        # normalised token sequence with each token's index, skipping tokens that normalise to nothing
        seq = [(i, w) for i, t in enumerate(norm_tokens) for w in t.split()]
        words = [w for _, w in seq]
        joined = " " + " ".join(words) + " "
        for name in self._names:
            start = 0
            needle = " " + name + " "
            while True:
                pos = joined.find(needle, start)
                if pos < 0:
                    break
                start = pos + 1
                w_index = joined[:pos + 1].count(" ") - 1     # index of the first matched word
                span = (w_index, w_index + len(name.split()))
                if any(a < span[1] and span[0] < b for a, b in taken):
                    continue
                tok_i = seq[w_index][0]
                if not self._starts_name(tokens, tok_i):
                    continue
                taken.append(span)
                syms = self.by_name[name]
                if len(syms) == 1:
                    found.append(next(iter(syms)))
        return sorted(set(found))

    @staticmethod
    def _starts_name(tokens, i) -> bool:
        if i == 0:
            return True
        prev = tokens[i - 1].group()
        gap = ""
        # punctuation between the previous token and this one (e.g. "(" or ":" or ",") starts a name
        if tokens[i - 1].end() <= tokens[i].start():
            gap = tokens[i - 1].string[tokens[i - 1].end():tokens[i].start()]
        if any(ch in gap for ch in "(),:;-–—[\"'"):
            return True
        return prev.lower() in LINK_WORDS or not prev[:1].isupper()


def resolve(universe: "Universe | None", *, symbol=None, company=None, text=None, subject=None) -> dict:
    """-> {"symbols": [...], "status": resolved|unresolved|no_universe, "how": str}"""
    if universe is None:
        return {"symbols": [], "status": "no_universe", "how": "universe file not available"}
    if symbol:
        s = universe.symbol_ok(symbol)
        if s:
            return {"symbols": [s], "status": "resolved", "how": "symbol in universe"}
        if not company:
            return {"symbols": [], "status": "unresolved", "how": f"symbol {symbol!r} not in universe"}
    for name, how in ((subject, "subject name"), (company, "company name")):
        if name:
            s = universe.by_exact_name(name)
            if s:
                return {"symbols": [s], "status": "resolved", "how": f"exact {how}"}
    if subject:   # a structured subject (IBBI corporate debtor) is never searched loosely
        return {"symbols": [], "status": "unresolved", "how": "subject not in universe"}
    syms = universe.find_in_text(text or company or "")
    if syms:
        return {"symbols": syms, "status": "resolved", "how": "full name in text"}
    return {"symbols": [], "status": "unresolved", "how": "no universe name in text"}
