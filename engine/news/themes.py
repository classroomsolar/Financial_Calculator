"""Expert and theme analysis of the newspaper facts (W6, Jay's decision 9 Dec 2026). Pure functions, stdlib.

What it does, for the facts files it is given (the caller passes the last sessions it wants):
  (a) experts: every stock call (stock_calls[]) the papers and extra sources printed, with its source
      (paper, page, date, expert, firm, target, stop), resolved to an NSE symbol by the reader's resolver
      (derived.resolution, never re-guessed here), the expert's scorecard record (D18, by source_id), and the
      engine's own view of that stock taken from latest.json: rank, quality_pct, momentum_pct, decision, last
      close and its date, and the algo signals (latest.json `algo.signals[]`, built by W5; when the section is
      absent every row says algo_status "not available").
  (b) themes: every view (views[]) whose subject names a material, commodity, good or service in the reviewed
      engine/config/theme_map.json (copper, gold, crude oil, cement, power tariffs ...) is mapped to related
      NSE-listed stocks through the NSE Indices industry classification of the universe file
      (engine/config/universe/nifty500.csv: sector -> industry -> basic industry) and company-name keywords,
      each stock with its match level and basis, then analysed the same way as (a).

Hard rule (D18, D19, W7): this is EVIDENCE ONLY. The output never changes a decision: `decision` is copied
from latest.json as it is, nothing here is a BUY/SELL label, and a stock that fails a hard rule (red flag,
regime, liquidity, gaps ...) stays exactly as the engine labelled it. Expert calls earn rank weight only
through the scorecard (engine/decision/scorecard.py, unchanged). `direction` is the paper's printed stance on
the theme (BULLISH, BEARISH, NEUTRAL, MIXED, NOT_STATED), never an inferred effect on a stock.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
THEME_MAP = ENGINE / "config" / "theme_map.json"
STRUCTURE = ENGINE / "config" / "universe" / "nse_industry_structure.json"
UNIVERSE = ENGINE / "config" / "universe" / "nifty500.csv"

PAPER_NAMES = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
PAPER_ORDER = {"FE": 0, "ET": 1, "Mint": 2, "BS": 3}
LEVELS = ("sector", "industry", "basic_industry")
MATCH_ORDER = {"EXACT": 0, "NAME": 1, "EXPLICIT": 2, "INDUSTRY_ONLY": 3, "SECTOR_ONLY": 4}
ALGO_NOT_AVAILABLE = "not available"
# fact.action -> latest.json call enum (same table as engine/decision/newsfeed.py CALL_MAP)
CALL_MAP = {"BUY": "BUY", "SELL": "SELL", "HOLD": "HOLD", "ACCUMULATE": "ACCUMULATE", "REDUCE": "REDUCE",
            "ADD": "ACCUMULATE", "BOOK_PROFIT": "REDUCE", "AVOID": None, "OTHER": None}


class ThemeMapError(ValueError):
    pass


# ---------------------------------------------------------------- loading
def load_structure(path=STRUCTURE) -> dict:
    """-> {(level, name): {"sector": s, "industry": i|None, "basic_industry": b|None}} from the NSE guideline."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for _macro, secs in doc["structure"].items():
        for sec, inds in secs.items():
            out[("sector", sec)] = {"sector": sec, "industry": None, "basic_industry": None}
            for ind, basics in inds.items():
                out[("industry", ind)] = {"sector": sec, "industry": ind, "basic_industry": None}
                for b in basics:
                    out[("basic_industry", b)] = {"sector": sec, "industry": ind, "basic_industry": b}
    return out


def _word_re(patterns: list[str], prefix: bool = False) -> re.Pattern | None:
    """Whole-word (or, with prefix=True, word-start) case-insensitive alternation of the patterns."""
    if not patterns:
        return None
    tail = "" if prefix else r"(?![A-Za-z0-9])"
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(f"(?:{p})" for p in patterns) + r")" + tail, re.I)


def load_theme_map(path=THEME_MAP, structure=None) -> dict:
    """Load and check the reviewed theme map. Every target must exist in the NSE guideline at its level and carry a
    basis; every explicit symbol must carry a basis. Raises ThemeMapError otherwise."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    structure = structure if structure is not None else load_structure()
    if doc.get("schema") != "theme-map-1.0":
        raise ThemeMapError("theme_map.json schema must be theme-map-1.0")
    seen = set()
    for t in doc.get("themes") or []:
        tid = t.get("id")
        if not tid or tid in seen:
            raise ThemeMapError(f"theme id missing or repeated: {tid!r}")
        seen.add(tid)
        if "include_partial" in t:
            raise ThemeMapError(f"{tid}: partial matching is set per target ('partial'), not per theme")
        if not t.get("keywords"):
            raise ThemeMapError(f"{tid}: no keywords")
        for g in t.get("targets") or []:
            if g.get("level") not in LEVELS or (g["level"], g.get("name")) not in structure:
                raise ThemeMapError(f"{tid}: target {g} is not a node of the NSE classification")
            if not g.get("basis"):
                raise ThemeMapError(f"{tid}: target {g.get('name')} has no basis")
        for s in t.get("symbols") or []:
            if not s.get("symbol") or not s.get("basis"):
                raise ThemeMapError(f"{tid}: explicit symbol without a basis: {s}")
        if t.get("name_keywords") and t.get("name_sectors") is not None and not isinstance(t["name_sectors"], list):
            raise ThemeMapError(f"{tid}: name_sectors must be a list or null")
        if not (t.get("targets") or t.get("name_keywords") or t.get("symbols")):
            raise ThemeMapError(f"{tid}: maps to nothing")
        for p in (t.get("keywords") or []) + (t.get("name_keywords") or []) + (t.get("negative_keywords") or []):
            re.compile(p)
    return doc


def load_universe(path=UNIVERSE) -> list[dict]:
    """Rows of the universe CSV (symbol, company_name, sector, industry, basic_industry, ...)."""
    with Path(path).open(newline="", encoding="utf-8") as f:
        return [dict(r) for r in csv.DictReader(f)]


# ---------------------------------------------------------------- theme matching
def match_subject(text: str | None, theme_map: dict) -> list[str]:
    """Theme ids whose keywords appear (as whole words) in a view's subject text, in theme-map order."""
    if not text:
        return []
    out = []
    for t in theme_map["themes"]:
        rx = _word_re(t["keywords"])
        if rx and rx.search(text):
            neg = _word_re(t.get("negative_keywords") or [])      # OPS-14: "trade defence", "gold loans" ...
            if neg and neg.search(text):
                continue
            out.append(t["id"])
    return out


def targets_for(text: str | None, theme_map: dict) -> list[tuple[str, str]]:
    """(level, name) NSE classification targets of every theme a subject names - the theme half of the SECTOR-view
    keyword route (resolver.SectorMap, OPS-14). A theme without targets (name keywords only) gives nothing."""
    by_id = {t["id"]: t for t in theme_map["themes"]}
    out = []
    for tid in match_subject(text, theme_map):
        for g in by_id[tid].get("targets") or []:
            if (g["level"], g["name"]) not in out:
                out.append((g["level"], g["name"]))
    return out


def attach_router(sector_map, theme_map: dict | None = None):
    """Give a resolver.SectorMap the theme keywords for its keyword route. A theme map that cannot be loaded
    leaves the sector map as it is (synonym phrases only). -> the sector map."""
    try:
        tm = theme_map if theme_map is not None else load_theme_map()
    except (OSError, ValueError, KeyError):
        return sector_map
    sector_map.theme_router = lambda text: targets_for(text, tm)
    sector_map.theme_groups = lambda text: [targets_for(text, {"themes": [t]}) for t in tm["themes"]]
    return sector_map


def _stock_match(row: dict, target: dict, structure: dict) -> str | None:
    node = structure[(target["level"], target["name"])]
    sec, ind, bas = (row.get("sector") or "").strip(), (row.get("industry") or "").strip(), \
        (row.get("basic_industry") or "").strip()
    lvl = target["level"]
    if lvl == "sector":
        return "EXACT" if sec == node["sector"] else None
    if lvl == "industry":
        if ind:
            return "EXACT" if ind == node["industry"] else None
        return "SECTOR_ONLY" if sec == node["sector"] else None
    if bas:
        return "EXACT" if bas == node["basic_industry"] else None
    if ind:
        return "INDUSTRY_ONLY" if ind == node["industry"] else None
    return "SECTOR_ONLY" if sec == node["sector"] else None


def theme_stocks(theme: dict, universe: list[dict], structure: dict, name_source: str = "") -> list[dict]:
    """Related NSE stocks for one theme -> [{symbol, name, sector, industry, basic_industry, match, basis}], best
    match per symbol, sorted by match strength then symbol (deterministic)."""
    best: dict = {}

    def put(row, match, basis):
        sym = row["symbol"]
        cur = best.get(sym)
        if cur is None or MATCH_ORDER[match] < MATCH_ORDER[cur["match"]]:
            best[sym] = {"symbol": sym, "name": row.get("company_name"), "sector": row.get("sector") or None,
                         "industry": row.get("industry") or None, "basic_industry": row.get("basic_industry") or None,
                         "match": match, "basis": basis}
    name_rx = _word_re(theme.get("name_keywords") or [], prefix=True)
    sectors = theme.get("name_sectors")
    by_sym = {r["symbol"]: r for r in universe}
    for row in universe:
        for g in theme.get("targets") or []:
            m = _stock_match(row, g, structure)
            if m is None or (m in ("INDUSTRY_ONLY", "SECTOR_ONLY") and not g.get("partial")):
                continue
            basis = g["basis"] if m == "EXACT" else (
                f"{m}: the universe file classifies {row['symbol']} only down to "
                f"{'its industry' if m == 'INDUSTRY_ONLY' else 'its sector'} ({row.get('industry') or row.get('sector')}), "
                f"which holds '{g['name']}' - weak match")
            put(row, m, basis)
        if name_rx and (sectors is None or (row.get("sector") or "") in sectors):
            hit = name_rx.search(row.get("company_name") or "")
            if hit:
                put(row, "NAME", f"{name_source or 'company name'}: '{row.get('company_name')}' contains "
                                 f"'{hit.group(0)}'" + (f" (sector {row.get('sector')})" if row.get("sector") else ""))
    for s in theme.get("symbols") or []:
        row = by_sym.get(s["symbol"])
        if row is not None:
            put(row, "EXPLICIT", s["basis"])
    return sorted(best.values(), key=lambda x: (MATCH_ORDER[x["match"]], x["symbol"]))


# ---------------------------------------------------------------- engine view of a stock (read-only)
def index_latest(latest: dict | None) -> tuple[dict, dict, bool]:
    """latest.json -> (watchlist rows by symbol, algo signals by symbol, algo section present?)."""
    latest = latest or {}
    rows = {r.get("symbol"): r for r in latest.get("watchlist") or [] if isinstance(r, dict) and r.get("symbol")}
    algo = latest.get("algo")
    present = isinstance(algo, dict) and isinstance(algo.get("signals"), list)
    sig: dict = {}
    if present:
        for s in algo["signals"]:
            if isinstance(s, dict) and s.get("symbol"):
                sig.setdefault(s["symbol"], []).append(s)
    return rows, sig, present


def engine_view(symbol: str | None, rows: dict, signals: dict, algo_present: bool, universe_syms: set) -> dict:
    """What the engine already says about `symbol` (copied, never changed)."""
    r = rows.get(symbol) if symbol else None
    comp = (r or {}).get("components") or {}
    price = comp.get("price") or {}
    algo = []
    if algo_present and symbol:
        for s in sorted(signals.get(symbol, []), key=lambda x: (str(x.get("strategy")), str(x.get("side")))):
            algo.append({k: s.get(k) for k in ("strategy", "side", "status", "entry", "stop", "stop_loss", "target",
                                               "signal_date") if k in s})
    return {"in_universe": bool(symbol) and symbol in universe_syms,
            "ranked": r is not None and r.get("rank") is not None,
            "rank": (r or {}).get("rank"), "decision": (r or {}).get("decision"),
            "quality_score": comp.get("quality_score"), "quality_pct": comp.get("quality_pct"),
            "momentum_pct": comp.get("momentum_pct"), "close": price.get("close"), "close_asof": (r or {}).get("asof"),
            "algo": algo, "algo_status": "ok" if algo_present else ALGO_NOT_AVAILABLE}


# ---------------------------------------------------------------- helpers over facts files
def _num(parsed):
    if isinstance(parsed, dict) and parsed.get("parse") == "SINGLE" and isinstance(parsed.get("value"), (int, float)):
        return float(parsed["value"])
    return None


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def source_id(expert, firm, paper) -> str:
    """Same id as engine/decision/newsfeed.source_id (the scorecard key)."""
    if not expert and not firm:
        return f"unattributed-{paper}"
    return f"{_slug(expert) or 'none'}--{_slug(firm) or 'none'}"


def source_names(doc: dict) -> dict:
    """paper code -> display name, incl. the extra sources of a news-facts-1.1 file."""
    names = dict(PAPER_NAMES)
    for x in doc.get("extra_sources") or []:
        if isinstance(x, dict) and x.get("paper"):
            names[x["paper"]] = x.get("name") or x["paper"]
    return names


def _order(code: str) -> tuple:
    return (0, PAPER_ORDER[code]) if code in PAPER_ORDER else (1, str(code))


def _docs(facts_docs) -> list[dict]:
    out = []
    for d in facts_docs or []:
        doc = d[1] if isinstance(d, tuple) else d
        if isinstance(doc, dict) and doc.get("kind") == "newspaper_facts" and isinstance(doc.get("items"), dict):
            out.append(doc)
    return sorted(out, key=lambda x: x.get("date") or "")


def page_labels(doc: dict):
    """-> a function source -> 'p.14' | 'sec.16' for one facts file (engine/decision/newsfeed.page_label, audit
    OPS-08): a PDF page or Drive page marker is 'p.N'; a text section without a marker is 'sec.N'. Imported here,
    not at module level: newsfeed loads this module for its sector router."""
    from decision import newsfeed
    tr = newsfeed.text_route_papers(doc)
    return lambda source: newsfeed.page_label(source, tr)


def printed_pages(doc: dict):
    """G262: -> a function source -> {"printed_page": N} when the source is a PDF page with the paper's own printed
    page number (engine/decision/newsfeed.printed_page: never a text-route section's cut page), else {} - so a row
    without one is exactly as before. `page` (the PDF page) stays the key for sorting and matching."""
    from decision import newsfeed
    tr = newsfeed.text_route_papers(doc)

    def folio(source):
        pp = newsfeed.printed_page(source, tr)
        return {"printed_page": pp} if pp is not None else {}
    return folio


def expert_rows(facts_docs, *, scorecard=None) -> list[dict]:
    """Every stock call in the facts files (without those of an earlier date), with source and scorecard record. Sorted newest first,
    then paper, page."""
    sc = {r.get("source_id"): r for r in scorecard or [] if isinstance(r, dict) and r.get("source_id")}
    out = []
    from decision import newsfeed
    trust = newsfeed.gemini_verified_from()
    for doc in _docs(facts_docs):
        names = source_names(doc)
        lab, folio = page_labels(doc), printed_pages(doc)
        for it in doc["items"].get("stock_calls") or []:
            f, d, s = it.get("fact") or {}, it.get("derived") or {}, it.get("source") or {}
            if newsfeed.older_call(f, doc.get("date")):          # LA09-7: a call of an earlier day is no reason today
                continue
            res = d.get("resolution") or {}
            sid = source_id(f.get("expert_name"), f.get("firm"), s.get("paper"))
            rec = sc.get(sid)
            out.append({"id": it.get("id"), "symbol": res.get("nse_symbol") or None,
                        "resolved": bool(res.get("nse_symbol")), "resolution": res.get("status"),
                        "company_text": f.get("company_text"), "action": f.get("action"),
                        "call": CALL_MAP.get(f.get("action")), "expert": f.get("expert_name"), "firm": f.get("firm"),
                        "source_id": sid, "call_type": f.get("call_type"), "entry": _num(d.get("entry")),
                        "target": _num(d.get("target")), "stop_loss": _num(d.get("stop_loss")),
                        "entry_text": f.get("entry_text"), "target_text": f.get("target_text"),
                        "stop_loss_text": f.get("stop_loss_text"), "horizon": f.get("horizon_text"),
                        "paper": s.get("paper"), "paper_name": names.get(s.get("paper"), s.get("paper")),
                        "page": s.get("page"), "page_label": lab(s), **folio(s),
                        "date": s.get("date") or doc.get("date"), "summary": f.get("summary"),
                        **({"price_status": "UNVERIFIED"} if newsfeed.call_price_status(
                            s, doc.get("date"), trust) != "OK" else {}),
                        **newsfeed.futures_fields(f.get("call_type"), f.get("summary")),
                        "scorecard": ({k: rec.get(k) for k in ("calls_total", "calls_resolved", "hits",
                                                               "hit_rate_shrunk_pct", "avg_excess_return_pct",
                                                               "eligible_for_weight", "reason", "window")
                                       if k in rec} if rec else None)})
    return sorted(out, key=lambda r: (_neg(r["date"]), _order(r["paper"] or ""), r["page"] or 0, r["id"] or ""))


def _neg(date: str | None) -> str:
    """Sort key for newest-first on ISO dates."""
    return "".join(chr(0x10FFFF - ord(c)) for c in (date or ""))


def theme_mentions(facts_docs, theme_map: dict) -> list[dict]:
    """Every (view, theme) pair: the view's subject names the theme. Facts only (paper, page, date, stance)."""
    out = []
    for doc in _docs(facts_docs):
        names = source_names(doc)
        lab, folio = page_labels(doc), printed_pages(doc)
        for it in doc["items"].get("views") or []:
            f, s = it.get("fact") or {}, it.get("source") or {}
            for tid in match_subject(f.get("subject_text"), theme_map):
                out.append({"theme": tid, "direction": f.get("stance"), "kind": f.get("kind"),
                            "subject_text": f.get("subject_text"), "paper": s.get("paper"),
                            "paper_name": names.get(s.get("paper"), s.get("paper")), "page": s.get("page"),
                            "page_label": lab(s), **folio(s), "date": s.get("date") or doc.get("date"),
                            "summary": f.get("summary"),
                            "expert": f.get("expert_name"), "firm": f.get("firm"), "item_id": it.get("id")})
    return sorted(out, key=lambda r: (_neg(r["date"]), _order(r["paper"] or ""), r["page"] or 0,
                                      r["item_id"] or "", r["theme"]))


# ---------------------------------------------------------------- the analysis
def analyse(facts_docs, universe: list[dict], *, latest: dict | None = None, scorecard=None,
            theme_map: dict | None = None, structure: dict | None = None) -> dict:
    """-> {"experts": [...], "themes": [...], "algo_status", "counts", "note"}.

    facts_docs: facts files (dicts or (date, dict) tuples), e.g. newsfeed.load_window(news_dir, edition, 7)
    universe:   load_universe() rows (NSE Nifty 500 list with the industry classification)
    latest:     today's latest.json document (watchlist rows; `algo` section if W5 added it) or None
    scorecard:  latest.json `scorecard` rows (D18) or None
    Every row carries source paper and page. Evidence only: no decision is made or changed here."""
    structure = structure if structure is not None else load_structure()
    theme_map = theme_map if theme_map is not None else load_theme_map(structure=structure)
    rows, sig, algo_present = index_latest(latest)
    usyms = {r["symbol"] for r in universe}
    labels = {t["id"]: t for t in theme_map["themes"]}
    experts = []
    for e in expert_rows(facts_docs, scorecard=scorecard if scorecard is not None else (latest or {}).get("scorecard")):
        experts.append({**e, "engine": engine_view(e["symbol"], rows, sig, algo_present, usyms)})
    cache: dict = {}
    themes = []
    for m in theme_mentions(facts_docs, theme_map):
        t = labels[m["theme"]]
        if m["theme"] not in cache:
            cache[m["theme"]] = theme_stocks(t, universe, structure, theme_map.get("name_source", ""))
        stocks = []
        for s in cache[m["theme"]]:
            v = engine_view(s["symbol"], rows, sig, algo_present, usyms)
            stocks.append({"symbol": s["symbol"], "name": s["name"], "match": s["match"], "basis": s["basis"],
                           "rank": v["rank"], "quality_pct": v["quality_pct"], "momentum_pct": v["momentum_pct"],
                           "decision": v["decision"], "close": v["close"], "close_asof": v["close_asof"],
                           "algo": v["algo"], "algo_status": v["algo_status"]})
        themes.append({**m, "label": t["label"], "group": t.get("group"), "stocks": stocks})
    return {"experts": experts, "themes": themes,
            "algo_status": "ok" if algo_present else ALGO_NOT_AVAILABLE,
            "counts": {"expert_calls": len(experts),
                       "expert_stocks": len({e["symbol"] for e in experts if e["symbol"]}),
                       "theme_mentions": len(themes), "themes": len({t["theme"] for t in themes})},
            "note": ("Evidence only (D18, D19): decisions are copied from latest.json unchanged; news, expert and "
                     "theme evidence never turns a stock that fails a hard rule into a BUY. Expert calls earn rank "
                     "weight only through the scorecard.")}
