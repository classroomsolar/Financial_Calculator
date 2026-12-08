"""Company text -> NSE symbol, and sector text -> NSE industry. Never invents a symbol.

Company resolution, in this order (first hit wins):
  0. AMBIGUOUS    - the company text is on the explicit ambiguity list (engine/news/ambiguous.csv,
                    e.g. "BSE": exchange or BSE Ltd.; "Tata Motors": TMCV or TMPV after the
                    demerger) -> UNRESOLVED with detail "AMBIGUOUS: ...", never a symbol. Matching
                    keeps "Ltd" (so "BSE Ltd" still resolves by name) but ignores case/punctuation;
  1. EXACT_SYMBOL - the ticker printed in the paper, or an all-capitals company text, is a symbol
                    in the symbol master (Step 2A's engine/config/universe/nifty500.csv);
  2. EXACT_NAME   - the company text equals a master company name after normalising
                    (case, punctuation, "&" = "and", a trailing "Limited"/"Ltd" dropped);
  3. ALIAS        - the text is in engine/news/aliases.csv (each row sourced); the symbol is
                    used even if it is not in the master (in_master=false), because the alias
                    file only holds symbols seen trading on NSE;
  4. FUZZY        - one clear winner: similarity >= fuzzy_min_ratio (0.92), at least
                    fuzzy_min_margin (0.06) ahead of the runner-up, same first word, and the
                    same numbers in both names (so "Bajaj Finance" never becomes "Bajaj Finserv");
  5. UNRESOLVED   - kept as printed, never guessed.

When the master file does not exist yet, only aliases can resolve a name; the run report says so.

Sector resolution: sector text -> a node of NSE Indices' industry classification
(engine/news/sector_map.json): exact official name (most specific level wins), else a curated
synonym, else UNMAPPED with the text kept as printed.
"""
from __future__ import annotations

import csv
import difflib
import json
import re
from pathlib import Path

_SUFFIX = re.compile(r"\s+(limited|ltd)$")


def norm(text: str) -> str:
    t = (text or "").lower().replace("&", " and ").replace("’", "'")
    t = t.replace("'s ", "s ").replace("'", "")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    t = re.sub(r"^the\s+", "", t)
    t = re.sub(r"\bcompany\b", "co", t)
    t = re.sub(r"\bcorporation\b", "corp", t)
    for _ in range(2):
        t = _SUFFIX.sub("", t).strip()
    return t


def light_norm(text: str) -> str:
    """Case and punctuation only (keeps Ltd/Limited), for the ambiguity list."""
    t = (text or "").lower().replace("&", " and ").replace("’", "'").replace("'", "")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return re.sub(r"^the\s+", "", t)


def _numbers(t: str) -> list[str]:
    return re.findall(r"\d+", t)


class Resolver:
    def __init__(self, master_rows: list[dict] | None, alias_rows: list[dict], *,
                 ambiguous_rows: list[dict] | None = None,
                 fuzzy_min_ratio: float = 0.92, fuzzy_min_margin: float = 0.06):
        self.master_available = master_rows is not None
        self.symbols: dict[str, str] = {}          # SYMBOL -> company name
        self.by_name: dict[str, list[str]] = {}    # normalised name -> [SYMBOL]
        for r in master_rows or []:
            sym = (r.get("symbol") or "").strip().upper()
            name = (r.get("company_name") or "").strip()
            if not sym:
                continue
            self.symbols[sym] = name
            if name:
                self.by_name.setdefault(norm(name), []).append(sym)
        self.aliases: dict[str, str] = {}
        for r in alias_rows:
            a, s = norm(r.get("alias", "")), (r.get("symbol") or "").strip().upper()
            if a and s and r.get("source"):
                self.aliases[a] = s
        self.ambiguous: dict[str, str] = {}
        for r in ambiguous_rows or []:
            t = light_norm(r.get("text", ""))
            if t and r.get("candidates") and r.get("source"):
                self.ambiguous[t] = r["candidates"].strip()
        self.ratio, self.margin = fuzzy_min_ratio, fuzzy_min_margin

    @classmethod
    def from_files(cls, master_path, alias_path, ambiguous_path=None, **kw) -> "Resolver":
        master = None
        p = Path(master_path) if master_path else None
        if p is not None and p.exists():
            with p.open(newline="", encoding="utf-8-sig") as f:
                master = [{(k or "").strip().lower(): (v or "") for k, v in row.items()} for row in csv.DictReader(f)]
        with Path(alias_path).open(newline="", encoding="utf-8") as f:
            aliases = list(csv.DictReader(f))
        amb = None
        if ambiguous_path is not None:
            with Path(ambiguous_path).open(newline="", encoding="utf-8") as f:
                amb = list(csv.DictReader(f))
        return cls(master, aliases, ambiguous_rows=amb, **kw)

    def _rec(self, status, sym=None, detail=None):
        return {"status": status, "nse_symbol": sym,
                "matched_name": (self.symbols.get(sym) or None) if sym else None,
                "in_master": (sym in self.symbols) if (sym and self.master_available) else None,
                "detail": detail}

    def resolve(self, company_text: str, ticker_text: str | None = None) -> dict:
        text = (company_text or "").strip()
        amb = self.ambiguous.get(light_norm(text))
        if amb:
            return self._rec("UNRESOLVED", None, f"AMBIGUOUS: {text[:40]} could be {amb}"[:200])
        for cand, why in ((ticker_text, "printed ticker"), (text, "company text in capitals")):
            c = (cand or "").strip().upper().removeprefix("NSE:").strip()
            if cand and c in self.symbols and (why == "printed ticker" or text.isupper()):
                return self._rec("EXACT_SYMBOL", c, why)
        n = norm(text)
        if not n:
            return self._rec("UNRESOLVED", None, "empty company text")
        hits = self.by_name.get(n, [])
        if len(hits) == 1:
            return self._rec("EXACT_NAME", hits[0])
        if len(hits) > 1:
            return self._rec("UNRESOLVED", None, f"name matches {len(hits)} symbols")
        if n in self.aliases:
            return self._rec("ALIAS", self.aliases[n], "aliases.csv")
        return self._fuzzy(n)

    def _fuzzy(self, n: str) -> dict:
        if not self.by_name:
            return self._rec("UNRESOLVED", None, "no symbol master loaded" if not self.master_available else "no match")
        scored = sorted(((difflib.SequenceMatcher(None, n, name).ratio(), name) for name in self.by_name), reverse=True)
        best, name = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        ok = (best >= self.ratio and best - second >= self.margin and len(self.by_name[name]) == 1
              and n.split()[0] == name.split()[0] and _numbers(n) == _numbers(name))
        if not ok:
            return self._rec("UNRESOLVED", None, f"no clear match (best {best:.2f}, runner-up {second:.2f})")
        return self._rec("FUZZY", self.by_name[name][0], f"similarity {best:.2f}, runner-up {second:.2f}")


class SectorMap:
    LEVEL_ORDER = ["basic_industry", "industry", "sector", "macro_sector"]   # most specific first

    def __init__(self, doc: dict):
        self.nodes = {n["code"]: n for n in doc["nodes"]}
        self.by_name: dict[str, list[dict]] = {}
        for nd in doc["nodes"]:
            self.by_name.setdefault(norm(nd["name"]), []).append(nd)
        self.synonyms = {norm(k): v for k, v in doc.get("synonyms", {}).items()}

    @classmethod
    def from_file(cls, path) -> "SectorMap":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def _path(self, nd: dict) -> list[str]:
        out = []
        while nd:
            out.append(nd["name"])
            nd = self.nodes.get(nd["parent"]) if nd.get("parent") else None
        return list(reversed(out))

    def _pick(self, cands: list[dict]) -> dict | None:
        for level in self.LEVEL_ORDER:
            at = {c["code"]: c for c in cands if c["level"] == level}
            if len(at) == 1:
                return next(iter(at.values()))
            if len(at) > 1:
                return None          # the same name at one level in two places: ambiguous
        return None

    def map(self, text: str) -> dict:
        n = norm(text)
        nd, status = None, "UNMAPPED"
        if n in self.by_name:
            nd = self._pick(self.by_name[n])
            status = "MAPPED_EXACT" if nd else "UNMAPPED"
        if nd is None and n in self.synonyms:
            s = self.synonyms[n]
            nd = self._pick([c for c in self.by_name.get(norm(s["name"]), []) if c["level"] == s["level"]])
            status = "MAPPED_SYNONYM" if nd else "UNMAPPED"
        rec = {"status": status, "level": None, "code": None, "name": None, "path": [], "text": (text or "?")[:100]}
        if nd:
            rec.update(level=nd["level"], code=nd["code"], name=nd["name"], path=self._path(nd))
        return rec
