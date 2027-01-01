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
  * no fuzzy matching and no aliases here (the newspaper reader has its own resolver, Step 2B);
  * free text only (not IBBI's structured subject): when a relation word sits next to the matched name
    ("NTPC Ltd. vendor ...", "... arm", "subsidiary of ...") the item stays unresolved (RELATED_PARTY_CUE),
    and when the text names another company ("XYZ Private Limited", "ABC Ltd.") that is not the matched
    listed company it stays unresolved too (OTHER_COMPANY_NAMED). The event may belong to that other
    company, and a wrong mapping could put a sell label on the listed one.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

# Words that make the matched company a related party of the real subject (checked RELATION_WINDOW words
# before and after the matched name). "unit" and "plant" are deliberately NOT cues: "Fire at X Ltd. unit" or
# "X Ltd's Jamnagar unit shut" is X's own plant event. A subsidiary written "X Ltd. unit Y Private Limited"
# is still caught by OTHER_COMPANY_NAMED.
RELATION_CUE = re.compile(r"\b(?:arms?|subsidiar(?:y|ies)|vendors?|suppliers?|customers?|lenders? to|"
                          r"group (?:company|companies|firm|entity)|associates?|joint ventures?|jvs?|step[- ]down)\b",
                          re.IGNORECASE)
RELATION_WINDOW = 3
# A company name as written: capitalised words ending in Private Limited / Pvt Ltd / Pvt. Ltd. / Limited / Ltd
COMPANY_NAME = re.compile(r"(?:[A-Z0-9&][\w&'.\-/]*\s+){1,8}?(?i:private\s+limited|pvt\.?\s*ltd|limited|ltd)\b\.?")

LINK_WORDS = {"of", "on", "against", "by", "in", "for", "and", "the", "m/s", "m/s.", "vs", "vs.", "v.", "v",
              "re", "to", "from", "with", "at", "between", "upon",
              # audit 1 (R2): the verbs of an order, which a title writes with a capital ("SEBI Order Restraining Acme Limited")
              "restraining", "restrains", "debarring", "debars", "barring", "bars", "prohibiting", "prohibits", "penalising",
              "penalises", "penalizing", "penalizes", "directing", "directs", "fining", "fines", "raids", "raiding"}


_ENDS_A_NAME = re.compile(r"(?:limited|ltd|llp|pvt|private|inc|sebi|rbi|nse|ibbi|nclt|cbi|ed)\b\.?$", re.IGNORECASE)


def normalise(name: str) -> str:
    """Upper-case words only; LTD/LTD. -> LIMITED; CO/CO. -> COMPANY; CORP -> CORPORATION; & -> AND; other punctuation
    dropped; single letters stand together ("J.K. Cement" = "J K Cement" = "JK Cement", audit 1, P1-5)."""
    s = (name or "").upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    words = [{"LTD": "LIMITED", "CO": "COMPANY", "CORP": "CORPORATION"}.get(w, w) for w in s.split()]
    return re.sub(r"\b([A-Z]) (?=[A-Z]\b)", r"\1", " ".join(words))


ALIASES = Path(__file__).resolve().parents[1] / "news" / "aliases.csv"
OFFICIAL = "official name"


def official_names(symbols: set) -> list[dict]:
    """audit 1 (P1-5): the names the companies carry themselves where the Nifty 500 file writes them short or wrong ("Kirloskar Oil Eng
    Ltd."): the rows of engine/news/aliases.csv whose note begins with "official name". Full names only, never a short form."""
    if not ALIASES.exists():
        return []
    with ALIASES.open(newline="", encoding="utf-8") as fh:
        return [{"symbol": r["symbol"], "company_name": r["alias"]} for r in csv.DictReader(fh)
                if (r.get("note") or "").startswith(OFFICIAL) and r["symbol"] in symbols]


@lru_cache(maxsize=1)
def _renamed() -> dict:
    """{old symbol: symbol now} of the reviewed rows of engine/config/symbol_renames.json."""
    from universe import renames
    now = {r["old"]: new for new, r in renames.load()["accepted"].items()}
    for old in now:
        for _ in range(len(now)):
            now[old] = now.get(now[old], now[old])
    return now


ALL_COMPANIES = Path(__file__).resolve().parents[1] / "config" / "universe" / "all_companies.csv"


@lru_cache(maxsize=1)
def _longer_names() -> dict:
    """{"ENGINEERS INDIA LIMITED": ["DEEPAK BUILDERS AND ENGINEERS INDIA LIMITED"]}: what stands behind an "and" in the names of NSE's main
    market (last audit 1, LA01-12). In a text "and" parts two firms as often as it belongs to a name; only the list can tell."""
    out: dict[str, list[str]] = {}
    if ALL_COMPANIES.exists():
        with ALL_COMPANIES.open(newline="", encoding="utf-8-sig") as fh:
            for n in {normalise(r.get("company_name") or "") for r in csv.DictReader(fh)}:
                for i in range(1, n.count(" AND ") + 1):
                    out.setdefault(n.split(" AND ", i)[-1], []).append(n)
    return out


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
            self.by_symbol.setdefault(sym, name)         # the list's own name stays the one that is shown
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
        return cls(rows + official_names({(r.get("symbol") or "").strip().upper() for r in rows}), source=str(p))

    # ----- resolution -----
    def symbol_ok(self, symbol: str | None) -> str | None:
        s = (symbol or "").strip().upper()
        s = s if s in self.by_symbol else _renamed().get(s, s)          # audit 1 (R2): an old symbol in a stored fact
        return s if s in self.by_symbol else None

    def by_exact_name(self, name: str | None) -> str | None:
        """A name given on its own (IBBI debtor, newspaper 'company'): exact normalised match, with or
        without a trailing LIMITED. Two symbols for one name -> None (ambiguous)."""
        n = normalise(re.sub(r"^\s*M/s\b\.?\s*", "", name or "", flags=re.I))           # audit 1 (R2): IBBI writes "M/s."
        if not n:
            return None
        cands = set(self.by_name.get(n, set()))
        # audit 1 (P1-11): the list may leave the word out just as the text may
        cands |= self.by_name.get(n.removesuffix(" LIMITED") if n.endswith(" LIMITED") else n + " LIMITED", set())
        return next(iter(cands)) if len(cands) == 1 else None

    def find_in_text(self, text: str) -> list[str]:
        """Every universe company whose full name appears in the text at the start of a name."""
        return sorted({m["symbol"] for m in self.find_matches(text)})

    def find_matches(self, text: str) -> list[dict]:
        """Like find_in_text, with each match's character span: [{"symbol", "name", "start", "end"}]."""
        found, taken = [], []
        if not text:
            return found
        tokens = list(re.finditer(r"[A-Za-z0-9&/.']+", text))
        norm_tokens = [normalise(t.group()) for t in tokens]
        # normalised token sequence with each token's index, skipping tokens that normalise to nothing
        seq, ends = [], []
        for i, w in ((i, w) for i, t in enumerate(norm_tokens) for w in t.split()):
            if len(w) == 1 and w.isalpha() and seq and seq[-1][2] and ends[-1] == i - 1:      # "J K Cement": the letters stand together
                seq[-1] = (seq[-1][0], seq[-1][1] + w, True)
                ends[-1] = i
            else:
                seq.append((i, w, len(w) == 1 and w.isalpha()))
                ends.append(i)
        words = [w for _, w, _s in seq]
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
                if not self._starts_name(tokens, tok_i) or any(joined[:pos + 1 + len(name)].endswith(" " + n) for n in _longer_names().get(name, ())):
                    continue
                taken.append(span)
                syms = self.by_name[name]
                if len(syms) == 1:
                    last = ends[span[1] - 1]
                    found.append({"symbol": next(iter(syms)), "name": name,
                                  "start": tokens[tok_i].start(), "end": tokens[last].end()})
        return found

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
        # last audit 1 (LA01-12): "Alpha Builders & Engineers India Limited" is one name, not Engineers India
        if prev == "&" and i >= 2 and re.match(r"[A-Z]", before := tokens[i - 2].group()) and not _ENDS_A_NAME.match(before):
            return False
        return prev.lower() in LINK_WORDS or not prev[:1].isupper()


def resolve(universe: "Universe | None", *, symbol=None, company=None, text=None, subject=None) -> dict:
    """-> {"symbols": [...], "status": resolved|unresolved|no_universe, "how": str,
    "names": {symbol: listed name} when resolved (redflags/subject.py reads who the text is about)}"""
    if universe is None:
        return {"symbols": [], "status": "no_universe", "how": "universe file not available"}
    if symbol:
        s = universe.symbol_ok(symbol)
        if s:
            return {"symbols": [s], "status": "resolved", "how": "symbol in universe",
                    "names": {s: universe.by_symbol[s]}}
        if not company:
            return {"symbols": [], "status": "unresolved", "how": f"symbol {symbol!r} not in universe"}
    for name, how in ((subject, "subject name"), (company, "company name")):
        if name:
            s = universe.by_exact_name(name)
            if s:
                return {"symbols": [s], "status": "resolved", "how": f"exact {how}", "names": {s: universe.by_symbol[s]}}
    if subject:   # a structured subject (IBBI corporate debtor) is never searched loosely
        return {"symbols": [], "status": "unresolved", "how": "subject not in universe"}
    free = text or company or ""
    matches = universe.find_matches(free)
    if matches:
        why = related_party(free, matches)
        joint = bool(why) and why.startswith("OTHER_COMPANY_NAMED") and named_together(free, matches)
        if why and not joint:
            return {"symbols": [], "status": "unresolved", "how": why}
        syms = sorted({m["symbol"] for m in matches})
        if joint:                       # LA01-13: the order is on both; rules.official_evidence keeps such a flag SUSPECTED
            return {"symbols": syms, "status": "resolved", "how": "full name in text, beside another firm", "joint": True,
                    "names": {s: universe.by_symbol[s] for s in syms}}
        return {"symbols": syms, "status": "resolved", "how": "full name in text",
                "names": {s: universe.by_symbol[s] for s in syms}}
    return {"symbols": [], "status": "unresolved", "how": "no universe name in text"}


_TOGETHER = re.compile(r"\s*(?:,|&|and|,\s*(?:and|&)|as well as|along with)\s*(?:M/s\.?\s*)?", re.IGNORECASE)


def named_together(text: str, matches: list[dict]) -> bool:
    """last audit 1 (LA01-13): "Order in the matter of Wipro Limited and Alpha Beta Private Limited": every other firm of the text stands in one
    list with the listed company, with nothing but a comma or "and" between them."""
    spans = sorted([(m["start"], m["end"], True) for m in matches] + [
        (c.start(), c.end(), False) for c in COMPANY_NAME.finditer(text) if not any(c.start() < m["end"] and m["start"] < c.end() for m in matches)])
    runs = [[spans[0]]]
    for a, b in zip(spans, spans[1:]):
        if _TOGETHER.fullmatch(text[a[1]:b[0]]):
            runs[-1].append(b)
        else:
            runs.append([b])
    together = {normalise(text[a:b]) for r in runs if any(x[2] for x in r) for a, b, listed in r if not listed}
    return all(listed or normalise(text[a:b]) in together for a, b, listed in spans)


def related_party(text: str, matches: list[dict]) -> str | None:
    """Free text only. -> "RELATED_PARTY_CUE: ..." / "OTHER_COMPANY_NAMED: ..." when the event may belong to
    another company than the matched listed one(s); None when the match can stand."""
    for m in matches:
        before = re.findall(r"[\w'-]+", text[:m["start"]])[-RELATION_WINDOW:]
        after = re.findall(r"[\w'-]+", text[m["end"]:])[:RELATION_WINDOW]
        for side in (" ".join(before), " ".join(after)):
            cue = RELATION_CUE.search(side)
            if cue:
                return f"RELATED_PARTY_CUE: '{cue.group(0)}' next to {m['name'].title()}"
    for c in COMPANY_NAME.finditer(text):
        if not any(c.start() < m["end"] and m["start"] < c.end() for m in matches):
            return f"OTHER_COMPANY_NAMED: '{c.group(0).strip()[:60]}' is not the matched listed company"
    return None
