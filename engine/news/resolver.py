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
  3b. SHORT_NAME  - (audit 9 Dec 2026, OPS-13) the text equals a short form of ONE master company name: the name
                    minus trailing generic words (Ltd, India, Industries, Company, Corporation, Enterprises,
                    Solutions ... GENERIC_TAIL), e.g. "Gabriel" for Gabriel India Ltd., "TVS Motor" for TVS Motor
                    Company Ltd., "Hindalco" for Hindalco Industries Ltd. A short form is used ONLY when it is
                    unique in the whole master: no other company's name starts with it, no other company gives
                    the same short form, it is not another company's full name or alias, not on the ambiguity
                    list (group words such as Tata, Adani, Reliance, HDFC, Bajaj stay unresolved) and not a
                    blocked common word (SHORT_BLOCK). Also: a one-word text that equals an NSE symbol of 5 or
                    more letters in any letter case ("Lenskart" = LENSKART) is EXACT_SYMBOL; and for a text
                    "A (B)" each part is tried by the exact routes (never fuzzy) - one symbol from the parts is
                    used, two different symbols stay unresolved;
  4. FUZZY        - one clear winner: similarity >= fuzzy_min_ratio (0.92), at least
                    fuzzy_min_margin (0.06) ahead of the runner-up, same first word, and the
                    same numbers in both names (so "Bajaj Finance" never becomes "Bajaj Finserv");
  5. UNRESOLVED   - kept as printed, never guessed.

When the master file does not exist yet, only aliases can resolve a name; the run report says so.

Sector resolution: sector text -> a node of NSE Indices' industry classification
(engine/news/sector_map.json): exact official name (most specific level wins), else a curated
synonym, else (audit 9 Dec 2026, OPS-14) the KEYWORD route - a curated synonym found as a whole
phrase inside a longer subject ("Indian banks", "FMCG / consumer staples"), and the theme keywords of
engine/config/theme_map.json when a router is attached (themes.attach_router) - else UNMAPPED with
the text kept as printed. The keyword route maps only when every hit leads to ONE node, or to nodes
that share a sector (then that sector or the deepest shared node); hits in two sectors stay UNMAPPED,
and a subject holding a negative phrase (sector_map.json keyword_negative, e.g. "retail investors")
is not routed. Official node names are NOT searched inside a subject (too many are ordinary words).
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


# Trailing words that say nothing about WHICH company it is (after norm(): "company" -> "co", "corporation" -> "corp").
GENERIC_TAIL = {"ltd", "limited", "india", "industries", "industry", "co", "corp", "enterprises", "enterprise",
                "solutions", "technologies", "technology", "international", "global", "holdings", "ventures",
                "products", "services", "mobility", "insurance", "management", "wealth", "and", "of", "the"}
# Short forms and one-word symbol texts that are NEVER used (reviewed by hand against the Nifty 500 list of
# 7 Dec 2026): ordinary words and place names; a name another listed or well-known company also carries; group
# words; and the bare name of a multinational whose Indian arm is the listed company ("Abbott", "Hyundai Motor",
# "LG Electronics": the paper may mean the parent). Nestle is the one multinational short name kept (audit OPS-13).
SHORT_BLOCK = {
    # ordinary words, places, commodities
    "page", "info", "max", "bank", "india", "indian", "hero", "star", "global", "national", "general", "central",
    "union", "city", "home", "first", "new", "oil", "gas", "coal", "steel", "power", "cement", "sun", "blue",
    "asian", "united", "container", "container corp", "indus", "angel", "can", "supreme", "trident", "campus",
    "premier", "sapphire", "signature", "sonata", "great", "century", "poly", "prestige", "rainbow", "data",
    "delta", "action", "garden", "housing", "latent", "network", "sterling", "transformers", "state", "amber",
    "choice", "engineers", "graphite", "life", "shipping", "solar", "swan", "urban", "zen", "clean", "embassy",
    "intellect", "paradeep", "anthem", "central bank", "great eastern",
    # a name shared with another company or a wider group
    "apollo", "aarti", "au", "ge", "pi", "pg", "bse", "nse", "kirloskar", "jindal", "godrej", "usha", "anant",
    "jubilant", "minda", "inox", "aditya", "aditya birla", "adani", "tata", "reliance", "bajaj", "birla",
    "mahindra", "jsw", "hdfc", "icici", "kotak", "piramal", "torrent", "motherson", "jio", "tvs", "sbi", "lic",
    "l and t", "bharti", "vedanta resources", "ptc", "sterlite", "hcl", "bls", "brigade", "anand rathi",
    "patanjali", "poonawalla", "vijaya", "raymond", "ramco", "welspun", "zee", "vedant",
    # the bare name of a multinational parent
    "abb", "abbott", "whirlpool", "cummins", "castrol", "linde", "timken", "schaeffler", "gillette", "glaxo",
    "schneider", "hyundai", "hyundai motor", "lg electronics", "siemens energy", "hitachi energy",
    "sumitomo chemical", "cie automotive", "rhi magnesita", "colgate palmolive"}
SYMBOL_TEXT_MIN = 5


def short_forms(normalised_name: str) -> list[str]:
    """'gabriel india' -> ['gabriel']; 'tvs motor co' -> ['tvs motor']; 'jk tyre and industries' -> ['jk tyre'].
    Every form reached by dropping trailing GENERIC_TAIL words one at a time (the full name itself is not listed)."""
    toks = normalised_name.split()
    out = []
    while len(toks) > 1 and toks[-1] in GENERIC_TAIL:
        toks = toks[:-1]
        if toks[-1] not in GENERIC_TAIL and len(" ".join(toks)) >= 3:
            out.append(" ".join(toks))
    return out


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
        self.short = self._build_short()

    def _build_short(self) -> dict[str, str]:
        """short form -> SYMBOL, only where the short form is unique in the whole master (see the module text)."""
        cand: dict[str, set] = {}
        for name, syms in self.by_name.items():
            for f in short_forms(name):
                cand.setdefault(f, set()).update(syms)
        names = list(self.by_name)
        out = {}
        for f, syms in cand.items():
            if len(syms) != 1 or f in SHORT_BLOCK or f in self.ambiguous or f.isdigit():
                continue
            sym = next(iter(syms))
            if f in self.by_name and self.by_name[f] != [sym]:
                continue                                   # another company's full name
            if f in self.aliases and self.aliases[f] != sym:
                continue                                   # a curated alias says otherwise
            own = {n for n, ss in self.by_name.items() if sym in ss}
            if any(n.startswith(f + " ") for n in names if n not in own):
                continue                                   # another company's name starts with it (a group word)
            out[f] = sym
        return out

    def _exact(self, text: str, ticker_text: str | None = None, *, part: bool = False) -> dict | None:
        """The exact routes (symbol, name, alias, short name) for one text; None when none applies. An AMBIGUOUS
        text returns its UNRESOLVED record."""
        text = (text or "").strip()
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
        if n in self.short:
            return self._rec("SHORT_NAME", self.short[n], "short form of the listed name, unique in the master")
        up = text.upper()
        if (len(up) >= SYMBOL_TEXT_MIN and up.isalpha() and up in self.symbols and n not in SHORT_BLOCK
                and not self._other_name_starts(n, up)):
            return self._rec("EXACT_SYMBOL", up, "company text equals the NSE symbol (any letter case)")
        return None

    def _other_name_starts(self, n: str, sym: str) -> bool:
        """True when a master company OTHER than `sym` has a name starting with the word n (a group word)."""
        return any(name == n or name.startswith(n + " ") for name, ss in self.by_name.items() if sym not in ss)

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
        rec = self._exact(text, ticker_text)
        if rec is not None:
            return rec
        parts = self._parts(text)
        if parts:
            got = [(p, r) for p, r in ((p, self._exact(p)) for p in parts) if r is not None and r["nse_symbol"]]
            syms = {r["nse_symbol"] for _, r in got}
            if len(syms) == 1:
                p, r = got[0]
                return self._rec(r["status"], r["nse_symbol"], f"part '{p[:40]}' of the printed text"
                                 + (f" ({r['detail']})" if r["detail"] else ""))
            if len(syms) > 1:
                return self._rec("UNRESOLVED", None, "the parts of the printed text name different companies ("
                                 + ", ".join(sorted(syms)) + ")")
        return self._fuzzy(norm(text))

    @staticmethod
    def _parts(text: str) -> list[str]:
        """'IndiGo (InterGlobe Aviation)' -> ['IndiGo', 'InterGlobe Aviation']; [] when the text has no brackets."""
        m = re.fullmatch(r"\s*([^()]+?)\s*\(([^()]+)\)\s*", text or "")
        return [m.group(1).strip(), m.group(2).strip()] if m else []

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
        self.negative = [re.compile(r"(?<![A-Za-z0-9])(?:" + x + r")(?![A-Za-z0-9])", re.I)
                         for x in doc.get("keyword_negative", [])]
        self.phrases = []                       # (compiled phrase, synonym target), longest phrase first
        for key, target in sorted(doc.get("synonyms", {}).items(), key=lambda kv: -len(kv[0])):
            toks = [("IT" if t.lower() == "it" else "(?i:" + re.escape(t) + ")") for t in re.split(r"[\s]+", key.strip()) if t]
            if toks:
                self.phrases.append((re.compile(r"(?<![A-Za-z0-9])" + r"[\s]+".join(toks) + r"(?![A-Za-z0-9])"), target))
        self.theme_router = None                # callable(text) -> [(level, name)], set by themes.attach_router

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

    def _node(self, level: str, name: str) -> dict | None:
        return self._pick([c for c in self.by_name.get(norm(name), []) if c["level"] == level])

    def _chain(self, nd: dict) -> list[dict]:
        out = []
        while nd:
            out.append(nd)
            nd = self.nodes.get(nd["parent"]) if nd.get("parent") else None
        return list(reversed(out))               # macro sector first

    def _keyword_node(self, text: str) -> dict | None:
        """The keyword route (see the module text): one node, or None."""
        if not text.strip() or any(rx.search(text) for rx in self.negative):
            return None
        spans, found = [], []
        for rx, target in self.phrases:                         # longest phrases first
            for m in rx.finditer(text):
                if any(a <= m.start() and m.end() <= b for a, b in spans):
                    continue                                    # inside a longer phrase already taken
                spans.append((m.start(), m.end()))
                nd = self._node(target["level"], target["name"])
                if nd is not None:
                    found.append(nd)
        if not found and self.theme_router is not None:         # theme keywords only when no synonym phrase hit
            for level, name in self.theme_router(text):
                nd = self._node(level, name)
                if nd is None:
                    return None                                 # a theme target that is not one clear node
                found.append(nd)
        uniq = {nd["code"]: nd for nd in found}
        if not uniq:
            return None
        if len(uniq) == 1:
            return next(iter(uniq.values()))
        chains = [self._chain(nd) for nd in uniq.values()]
        common = None
        for level_nodes in zip(*chains):
            if len({n["code"] for n in level_nodes}) != 1:
                break
            common = level_nodes[0]
        return common if common is not None and common["level"] != "macro_sector" else None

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
        if nd is None:
            nd = self._keyword_node(text or "")
            status = "MAPPED_KEYWORD" if nd else "UNMAPPED"
        rec = {"status": status, "level": None, "code": None, "name": None, "path": [], "text": (text or "?")[:100]}
        if nd:
            rec.update(level=nd["level"], code=nd["code"], name=nd["name"], path=self._path(nd))
        return rec
