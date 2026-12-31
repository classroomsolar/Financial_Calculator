"""Company text -> NSE symbol, and sector text -> NSE industry. Never invents a symbol.

Company resolution, in this order (first hit wins):
  0. AMBIGUOUS    - the company text is on the explicit ambiguity list (engine/news/ambiguous.csv,
                    e.g. "BSE": exchange or BSE Ltd.; "Tata Motors": TMCV or TMPV after the
                    demerger) -> UNRESOLVED with detail "AMBIGUOUS: ...", never a symbol. Matching
                    keeps "Ltd" (so "BSE Ltd" still resolves by name) but ignores case/punctuation;
  1. EXACT_SYMBOL - the ticker printed in the paper (only when the company name does not contradict it,
                    05-9), or an all-capitals company text, is a symbol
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
  3c. ALL_NSE_NAME / ALL_NSE_SYMBOL - (NF-2, G018, register D102) a company OUTSIDE the Nifty 500, from the
                    second master = the NSE equity list (engine/config/universe/nse_equity_symbols.csv:
                    symbol,name,series, written by the market-data job from the official NSE MCP, NF-3). Exact routes
                    only: the normalised name equals ONE listed name (ALL_NSE_NAME); a printed ticker, or a one-word
                    text of 5+ letters equal to a listed symbol that no other listed name starts with
                    (ALL_NSE_SYMBOL). Never a short form, never fuzzy. in_master stays false (the symbol is shown,
                    never ranked: the red-flag rules keep an item outside the universe display-only);
  4. FUZZY        - one clear winner: similarity >= fuzzy_min_ratio (0.92), at least
                    fuzzy_min_margin (0.06) ahead of the runner-up, same first word, and the
                    same numbers in both names (so "Bajaj Finance" never becomes "Bajaj Finserv");
  5. UNRESOLVED   - kept as printed, never guessed.
  6. NOT_IN_NSE_EQUITY_LIST - (NF-2, G018) when the NSE equity list is loaded, a symbol found by any route that is
                    neither in the Nifty 500 master nor in today's equity list (SpiceJet: in NSE bhavcopy history,
                    last trading day 2023-04-28) gives no symbol; the detail names it and says why.

When the master file does not exist yet, only aliases can resolve a name; the run report says so. When the NSE
equity list does not exist yet (until NF-3), routes 3c and 6 are off and nothing else changes.
from_config() builds the resolver from engine/config/news_reader.json for EVERY reader path (Claude reader
finalize, Gemini import, the engine's re-resolve, the filings step), so both readers name a company alike.

Sector resolution: sector text -> a node of NSE Indices' industry classification
(engine/news/sector_map.json): exact official name (most specific level wins), else a curated
synonym, else (audit 9 Dec 2026, OPS-14) the KEYWORD route - a curated synonym found as a whole
phrase inside a longer subject ("Indian banks", "FMCG / consumer staples"), and the theme keywords of
engine/config/theme_map.json (both looked at together, 05-24) when a router is attached (themes.attach_router) - else UNMAPPED with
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

from redflags.company_map import RELATION_CUE

_SUFFIX = re.compile(r"\s+(limited|ltd)$")


def norm(text: str) -> str:
    t = (text or "").lower().replace("&", " and ").replace("’", "'")
    t = t.replace("'s ", "s ").replace("'", "")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    t = re.sub(r"^the\s+", "", t)
    t = re.sub(r"\bcompany\b", "co", t)
    t = re.sub(r"\bcorporation\b", "corp", t)
    t = re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", t)          # "J.K. Cement" = "JK Cement" (audit 1, P1-5)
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
    "sumitomo chemical", "cie automotive", "rhi magnesita", "colgate palmolive",
    # audit 1 (P9-8): the line of business; and a name a second listed company begins with (Shipping Corporation of India Land and Assets)
    "life insurance", "general insurance", "shipping corp"}
SYMBOL_TEXT_MIN = 5


def short_forms(normalised_name: str) -> list[str]:
    """'gabriel india' -> ['gabriel']; 'tvs motor co' -> ['tvs motor']; 'jk tyre and industries' -> ['jk tyre'].
    Every form reached by dropping trailing GENERIC_TAIL words one at a time (the full name itself is not listed); audit 1 (P9-8):
    also the ones in between ("dixon technologies" of Dixon Technologies (India)), never one that ends in a joining word."""
    toks = normalised_name.split()
    out = []
    while len(toks) > 1 and toks[-1] in GENERIC_TAIL:
        toks = toks[:-1]
        if toks[-1] not in ("and", "of", "the") and len(" ".join(toks)) >= 3:
            out.append(" ".join(toks))
    return out


class Resolver:
    def __init__(self, master_rows: list[dict] | None, alias_rows: list[dict], *,
                 ambiguous_rows: list[dict] | None = None, equity_rows: list[dict] | None = None,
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
        # NF-2 (G018): the NSE equity list, the second master (None = file not there yet: routes 3c and 6 off)
        self.equity_available = equity_rows is not None
        self.equity: dict[str, tuple[str, str]] = {}          # SYMBOL -> (name, series)
        self.equity_by_name: dict[str, list[str]] = {}
        for r in equity_rows or []:
            sym = (r.get("symbol") or "").strip().upper()
            if not sym:
                continue
            name = (r.get("name") or r.get("company_name") or "").strip()
            self.equity[sym] = (name, (r.get("series") or "").strip().upper())
            if name:
                self.equity_by_name.setdefault(norm(name), []).append(sym)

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

    def _exact(self, text: str) -> dict | None:
        """The exact routes (symbol, name, alias, short name) for one text; None when none applies. An AMBIGUOUS
        text returns its UNRESOLVED record."""
        text = (text or "").strip()
        amb = self.ambiguous.get(light_norm(text))
        if amb:
            return self._rec("UNRESOLVED", None, f"AMBIGUOUS: {text[:40]} could be {amb}"[:200])
        c = text.upper().removeprefix("NSE:").strip()
        if text.isupper() and c in self.symbols:
            return self._rec("EXACT_SYMBOL", c, "company text in capitals")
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
        rec = self._listed(self._resolve(company_text, ticker_text))
        parts = [p for p in re.split(r"\s+/\s+", company_text or "") if p.strip()]
        # audit #2 D10: a printed ticker that contradicts the name stays a contradiction
        if not rec.get("nse_symbol") and len(parts) > 1 and not str(rec.get("detail") or "").startswith("printed ticker"):
            # G265: "Coal India / Eastern Coalfields" - the company and its unit; used only when every part names one symbol
            recs = [self._listed(self._resolve(p)) for p in parts]
            if len({r.get("nse_symbol") for r in recs}) == 1 and recs[0].get("nse_symbol"):
                return recs[0]
        return rec

    def _listed(self, rec: dict) -> dict:
        """Route 6: with the equity list loaded, a symbol outside the Nifty 500 must be in it."""
        sym = rec.get("nse_symbol")
        if not (self.equity_available and sym) or sym in self.symbols or sym in self.equity:
            return rec
        why = f"{sym} (route {rec['status']}) is not in the NSE equity list: not trading in the NSE equity segment today"
        return self._rec("NOT_IN_NSE_EQUITY_LIST", None, why[:200])

    def _outside(self, text: str) -> dict | None:
        """Route 3c (exact only) against the NSE equity list, for a company outside the Nifty 500."""
        if not self.equity:
            return None

        rec = self._outside_rec
        n = norm(text)
        hits = self.equity_by_name.get(n, []) if n else []
        if len(hits) == 1:
            return rec("ALL_NSE_NAME", hits[0], "exact listed name")
        if len(hits) > 1:
            return self._rec("UNRESOLVED", None, f"name matches {len(hits)} symbols of the NSE equity list")
        up = text.upper()
        if (len(up) >= SYMBOL_TEXT_MIN and up.isalpha() and up in self.equity and n not in SHORT_BLOCK
                and not self._other_name_starts(n, up)
                and not any(nm == n or nm.startswith(n + " ") for nm, ss in self.equity_by_name.items() if up not in ss)):
            return rec("ALL_NSE_SYMBOL", up, "company text equals the NSE symbol (any letter case)")
        return None

    def _outside_rec(self, status: str, sym: str, why: str) -> dict:
        name, series = self.equity[sym]
        r = self._rec(status, sym, f"{why}; outside the Nifty 500 (NSE equity list, series {series or '?'})")
        r.update(matched_name=name or None, in_master=False)
        return r

    def _ticker_agrees(self, text: str, sym: str, listed_name: str) -> bool:
        """05-9 (audit 22 Dec 2026): may the printed ticker name this company text, when the text alone resolves to
        nothing? Yes when the text is the symbol, or shares its first distinctive word with the listed name (a group
        word such as Tata or Bajaj needs a second shared word). Listed name not known: only the symbol text counts -
        the text without spaces starts with a symbol of 5+ letters, or its first distinctive word is the symbol."""
        def words(t):
            return [w for w in norm(t).split() if w not in GENERIC_TAIL]
        a, b = words(text), words(listed_name)
        squeezed = re.sub(r"[^A-Z0-9&-]", "", text.upper())
        if squeezed == sym:
            return True
        if not a:
            return False
        if not b:
            return a[0].upper() == sym or (len(sym) >= SYMBOL_TEXT_MIN and squeezed.startswith(sym))
        if a[0] != b[0]:
            return False
        group = a[0] in SHORT_BLOCK or a[0] in self.ambiguous
        return not group or len(set(a) & set(b)) >= 2

    def _resolve(self, company_text: str, ticker_text: str | None = None) -> dict:
        """The name first, then the printed ticker: a ticker is used only when the name does not contradict it (05-9:
        a foreign company's own ticker can be an NSE symbol - Halliburton HAL, Cubic Corp CUB)."""
        text = (company_text or "").strip()
        rec = self._resolve_name(text)
        t = (ticker_text or "").strip().upper().removeprefix("NSE:").strip()
        if not t or (t not in self.symbols and t not in self.equity) or \
                str(rec.get("detail") or "").startswith("AMBIGUOUS"):
            return rec
        sym = rec["nse_symbol"]
        listed = self.symbols.get(t) or (self.equity.get(t) or ("",))[0]
        if sym == t or (sym is None and self._ticker_agrees(text, t, listed)):
            return self._rec("EXACT_SYMBOL", t, "printed ticker") if t in self.symbols \
                else self._outside_rec("ALL_NSE_SYMBOL", t, "printed ticker")
        why = f"the name is {sym}" if sym else f"{t} is {listed or 'an NSE symbol with no listed name here'}"
        return self._rec("UNRESOLVED", None, f"printed ticker {t} and company name disagree ({why})"[:200])

    def _resolve_name(self, text: str) -> dict:
        rec = self._exact(text)
        if rec is not None:
            return rec
        parts = self._parts(text)
        if parts:
            got = [(p, r) for p, r in ((p, self._exact(p)) for p in parts) if r is not None and r["nse_symbol"]]
            # 05-24: 'GAIL and Oil and Natural Gas Corporation (ONGC)' names two companies; only the bracket resolves
            if len(got) == 1 and got[0][0] == parts[1] and re.search(r",|/|&|\band\b", parts[0], re.I):
                return self._rec("UNRESOLVED", None, "the printed text may name more than one company")
            # audit #2 D15: 'Subsidiary of Infosys (Infosys)' is about another firm than the one in the bracket
            if len(got) == 1 and got[0][0] == parts[1] and RELATION_CUE.search(parts[0]):
                return self._rec("UNRESOLVED", None, "the printed text names a related firm, not the company itself")
            syms = {r["nse_symbol"] for _, r in got}
            if len(syms) == 1:
                p, r = got[0]
                return self._rec(r["status"], r["nse_symbol"], f"part '{p[:40]}' of the printed text"
                                 + (f" ({r['detail']})" if r["detail"] else ""))
            if len(syms) > 1:
                return self._rec("UNRESOLVED", None, "the parts of the printed text name different companies ("
                                 + ", ".join(sorted(syms)) + ")")
        out = self._outside(text)
        if out is not None:
            return out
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


def _rows(path) -> list[dict] | None:
    p = Path(path) if path else None
    if p is None or not p.exists():
        return None
    with p.open(newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip().lower(): (v or "") for k, v in row.items()} for row in csv.DictReader(f)]


def from_config(cfg: dict, repo: Path | None = None, master_rows: list[dict] | None = None) -> "Resolver":
    """THE resolver of every reader path (NF-2): engine/config/news_reader.json `resolver` block - the Nifty 500
    master (or `master_rows`, e.g. the SYNTHETIC master of a dry run), aliases, the ambiguity list and the NSE
    equity list (`nse_equity_list`; absent file = routes 3c and 6 off)."""
    repo = Path(repo) if repo is not None else Path(__file__).resolve().parents[2]
    r = cfg["resolver"]
    master = master_rows if master_rows is not None else _rows(repo / r["symbol_master"])
    with (repo / r["aliases"]).open(newline="", encoding="utf-8") as f:
        aliases = list(csv.DictReader(f))
    amb = None
    if r.get("ambiguous"):
        with (repo / r["ambiguous"]).open(newline="", encoding="utf-8") as f:
            amb = list(csv.DictReader(f))
    equity = _rows(repo / r["nse_equity_list"]) if r.get("nse_equity_list") else None
    return Resolver(master, aliases, ambiguous_rows=amb, equity_rows=equity,
                    fuzzy_min_ratio=r["fuzzy_min_ratio"], fuzzy_min_margin=r["fuzzy_min_margin"])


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
                self.phrases.append((re.compile(r"(?<![A-Za-z0-9])" + r"[\s-]+".join(toks) + r"(?![A-Za-z0-9])"), target))
        self.theme_router = None                # callable(text) -> [(level, name)], set by themes.attach_router
        self.theme_groups = None                # callable(text) -> [[(level, name), ...] per theme], set there too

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

    def _sector_code(self, nd: dict) -> str:
        return next((x["code"] for x in self._chain(nd) if x["level"] == "sector"), nd["code"])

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
        if not found and self.theme_router is not None:
            for level, name in self.theme_router(text):
                nd = self._node(level, name)
                if nd is None:
                    return None                                 # a theme target that is not one clear node
                found.append(nd)
        elif self.theme_groups is not None:
            # 05-24: beside a synonym phrase a theme counts only when ALL its targets lie in another sector: then the
            # subject is about two sectors and stays UNMAPPED. In the same sector the phrase is the more exact answer.
            sectors = {self._sector_code(nd) for nd in found}
            for group in self.theme_groups(text):
                nodes = [nd for nd in (self._node(level, name) for level, name in group) if nd is not None]
                if nodes and not any(self._sector_code(nd) in sectors for nd in nodes):
                    found += nodes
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
