"""Per-stock news layer (W6, Jay's decision 9 Dec 2026). Pure, deterministic, stdlib only.

For every NSE symbol named in the newspaper facts of the last N sessions (default 5; branch news-facts,
papers FE/ET/Mint/BS and extra sources MAG1..MAG9) and in the NSE filing facts (branch filings-facts):
  * expert_calls  every stock call with its source (paper, page, date, expert, firm, entry, target, stop) and
                  the expert's existing scorecard record (D18, by source_id; null when none yet). Calls earn
                  rank weight ONLY through the scorecard (engine/decision/scorecard.py, unchanged).
  * company_news  each company-news fact classified POSITIVE / NEGATIVE / NEUTRAL BY RULE from the reader's
                  two tags (category, sentiment) - the table POLARITY below; no free-text sentiment guessing.
                  One exception reads the summary (G377, rule N3): an OTHER item tagged NEGATIVE whose words tell
                  only one day's price fall, with no reason, is NEUTRAL. Every row names the rule it used.
  * red_flags     SUSPECTED / CONFIRMED by the unchanged D20 rules: taken from the engine's levelled rows when
                  given (latest.json red_flags / redfeed.rows_for_latest, which also hold the official sources),
                  otherwise levelled here from the same facts with engine/redflags/rules.evaluate.
  * filings       the NSE filing facts about the symbol (own-words summaries, NSE links).
Evidence only: nothing here is a BUY/SELL label and nothing changes a decision (W7 merges it; a stock that
fails a hard rule never becomes a BUY because of news).
"""
from __future__ import annotations

import datetime as dt
import re

from news import themes

SESSIONS = 5
CATEGORIES = ("RESULTS", "ORDER_WIN", "MERGER_ACQUISITION", "MANAGEMENT_CHANGE", "CAPEX_EXPANSION", "FUNDRAISE",
              "DIVIDEND_BUYBACK", "REGULATORY", "LEGAL", "PRODUCT_LAUNCH", "OTHER")
SENTIMENTS = ("POSITIVE", "NEGATIVE", "NEUTRAL")
# The rule table (W6). Key = (reader category, reader sentiment) -> (class, rule id). The reader tags what the
# article says about the company; code only maps the two tags. Every category keeps the reader's sentiment,
# except: a MANAGEMENT_CHANGE or an OTHER item is never POSITIVE by itself (a change of people or an
# unclassified item is context, so POSITIVE -> NEUTRAL); a NEGATIVE tag is kept in this table (a negative item must
# stay visible to Jay). The one exception is not in the table, because it needs the summary: rule N3 (G377),
# price_move_only below. Red flags are not company news: they go through D20.
POLARITY: dict = {}
for _c in CATEGORIES:
    for _s in SENTIMENTS:
        _cls = _s
        _rule = f"N1 keep reader sentiment ({_c}, {_s})"
        if _c in ("MANAGEMENT_CHANGE", "OTHER") and _s == "POSITIVE":
            _cls, _rule = "NEUTRAL", f"N2 {_c} is never positive by itself ({_c}, POSITIVE -> NEUTRAL)"
        POLARITY[(_c, _s)] = (_cls, _rule)
UNKNOWN_TAGS = ("NEUTRAL", "N0 unknown reader tags -> NEUTRAL")
PRICE_MOVE_ONLY = ("NEUTRAL", "N3 only one day's price move, no reason given (OTHER, NEGATIVE -> NEUTRAL)")

# G377: the ONLY words a one-day price line may hold (a closed list of allowed words, never a list of bad words: a word
# that is not here - a reason, a business word, a name, a longer time - keeps the item NEGATIVE).
_FALL_WORDS = frozenset("fell down dropped slipped declined lost".split())
_PRICE_WORDS = _FALL_WORDS | frozenset("shares stock scrip closed closing ended settled on at to by bse nse the a its day "
                                       "today session".split())
# One of these (or a rupee amount, or an up streak that ended) must say that it is the PRICE that fell: a bare "Fell 2.9 per
# cent" could be sales.
_PRICE_SUBJECT = frozenset("shares stock scrip closed closing bse nse".split())
_FIGURE = r"(?:[0-9]{1,3}(?:,[0-9]{2,3})+|[0-9]+)(?:\.[0-9]+)?"
_NUM = _FIGURE + r"(?![0-9a-z])"
_DAYS = r"(?:[0-9]{1,2}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[- ]day"
_UP_STREAK = rf"{_DAYS} (?:winning|gaining|rising) streak"
# An up streak that ENDED tells of this one day; a losing streak or a fall over several days is not here on purpose.
_STREAK_ENDED = re.compile(rf"\b(?:(?:snapped|ended) (?:a|its|the) {_UP_STREAK}"
                           rf"|(?:(?:a|its|the) )?{_UP_STREAK} (?:snapped|ended))\b")
_TOKEN = re.compile(rf"""\s*(?:
    (?P<percent>(?:(?<![^\s(])-)?{_FIGURE}\s?(?:%|per\ cent\b|percent\b))
  | (?P<rupees>(?:\brs\b\.?|₹)\s?{_NUM})
  | (?P<number>{_NUM})
  | (?P<word>[a-z]+(?![0-9a-z]))
  | (?P<mark>\.(?!\.)|[,;:()]))""", re.X)          # a full stop alone, never "..." (audit #3 D7: ",." and ")." are fine)


def price_move_only(summary) -> bool:
    """G377: True only when the summary tells one day's price fall and nothing else. Every token must be a price-report
    word of the closed list, a rupee amount, a price after "at" / "to", or the one percent figure. It needs a fall word,
    a word that says it is a price (_PRICE_SUBJECT) and exactly one percent figure, which is the size of the fall (after
    "at" / "to" it would be a level). A year-like number, a cut-off line ("...") and any other word or sign -> False: in
    doubt the item stays NEGATIVE. No limit on the size of the fall."""
    if not isinstance(summary, str):
        return False
    text = " ".join(summary.lower().replace("\u2212", "-").replace("\u2011", "-").split())
    text, streaks = _STREAK_ENDED.subn(",", text, count=1)
    pos, before, falls, percents, of_price = 0, "", 0, 0, streaks > 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            return False
        kind, tok, pos = m.lastgroup, m.group(m.lastgroup), m.end()
        if kind == "word" and tok not in _PRICE_WORDS:
            return False
        if kind == "percent" and before in ("at", "to"):
            return False
        if kind == "number" and (before not in ("at", "to") or re.fullmatch(r"(?:19|20)[0-9]{2}", tok)):
            return False
        falls += tok in _FALL_WORDS
        percents += kind == "percent"
        of_price = of_price or kind == "rupees" or tok in _PRICE_SUBJECT
        before = tok
    return falls > 0 and percents == 1 and of_price


def classify_news(category: str | None, sentiment: str | None, summary=None) -> tuple[str, str]:
    """(category, sentiment) tags -> (POSITIVE | NEGATIVE | NEUTRAL, rule id). A table lookup; the summary is read only
    for (OTHER, NEGATIVE), by rule N3 (price_move_only)."""
    if category == "OTHER" and sentiment == "NEGATIVE" and price_move_only(summary):
        return PRICE_MOVE_ONLY
    return POLARITY.get((category, sentiment), UNKNOWN_TAGS)


def _docs_window(facts_docs, asof: str, sessions: int) -> list[dict]:
    docs = {}
    for d in facts_docs or []:
        doc = d[1] if isinstance(d, tuple) else d
        if isinstance(doc, dict) and doc.get("kind") == "newspaper_facts" and isinstance(doc.get("items"), dict) \
                and isinstance(doc.get("date"), str) and doc["date"] <= asof:
            docs[doc["date"]] = doc
    keep = sorted(docs)[-sessions:] if sessions > 0 else []
    return [docs[d] for d in keep]


def _sym_of(it) -> str | None:
    return (((it or {}).get("derived") or {}).get("resolution") or {}).get("nse_symbol") or None


def _own_red_flags(docs, filings_docs, universe, asof) -> list[dict]:
    """D20 levels from the same facts (used only when the engine's rows are not given)."""
    from redflags import company_map, filings as rf_filings, news_adapter, rules
    uni = company_map.Universe(universe, source="stock_layer universe")
    facts, ignored = [], []
    for doc in docs:
        try:
            f, ig = news_adapter.from_news_facts(doc)
        except ValueError:
            continue
        facts += f
        ignored += ig
    now = dt.datetime.fromisoformat(asof).replace(hour=23, minute=59, tzinfo=rules.IST)
    res = rules.evaluate([], facts, lambda **kw: company_map.resolve(uni, **kw), now=now,
                         filing_items=rf_filings.items_from(filings_docs or []), pre_ignored=ignored)
    out = []
    for g in res["groups"]:
        out.append({"symbol": g["symbol"], "type": g["type"], "level": g["level"], "hard_event": g["hard_event"],
                    "reasons": g["reasons"], "evidence": [_ev_ref(e) for e in g["evidence"]]})
    return out


def _pp(printed) -> dict:
    """G262: {"printed_page": N} when the paper's own folio is a whole number >= 1, else {} - so a row without one is
    copied exactly as before. `page` (the PDF page) stays the key for sorting, de-duplication and matching."""
    return {"printed_page": printed} if isinstance(printed, int) and not isinstance(printed, bool) and printed >= 1 \
        else {}


def _printed_pages(doc: dict):
    """-> source -> printed page or None for one facts file (engine/decision/newsfeed.printed_page: a PDF page's
    folio only, never a text-route section's cut page). Imported here, as themes.page_labels does."""
    from decision import newsfeed
    tr = newsfeed.text_route_papers(doc)
    return lambda source: newsfeed.printed_page(source, tr)


def _ev_ref(e: dict) -> dict:
    keep = ("source_kind", "source", "paper", "extra_source", "page", "printed_page", "edition_date", "source_ref",
            "link", "published_ist", "title")       # G262: printed_page only when the evidence has one
    out = {k: e[k] for k in keep if k in e and e[k] is not None}
    if e.get("source_kind") == "official" and e.get("source_name"):
        out["source"] = e["source_name"]
    return out


def build(facts_docs, universe: list[dict], scorecard=None, *, asof: str, sessions: int = SESSIONS,
          filings_docs=None, red_flag_rows=None) -> dict:
    """-> {"asof", "sessions", "symbols": {SYM: {...}}, "unresolved", "rules", "note"}.

    facts_docs:    newspaper facts files (dicts or (date, dict) tuples, any order); only the last `sessions`
                   editions on or before `asof` are used
    universe:      NSE universe rows (symbol, company_name, ...), e.g. themes.load_universe()
    scorecard:     latest.json scorecard rows (D18) or None
    filings_docs:  filings-facts files (engine/redflags/filings.load_window) or None
    red_flag_rows: the engine's levelled red-flag rows for today (preferred) or None (levelled here)"""
    docs = _docs_window(facts_docs, asof, sessions)
    names = {r["symbol"]: r.get("company_name") for r in universe}
    out: dict = {}

    def slot(sym):
        if sym not in out:
            out[sym] = {"symbol": sym, "name": names.get(sym), "in_universe": sym in names, "expert_calls": [],
                        "company_news": [], "red_flags": [], "filings": [],
                        "news_balance": {"POSITIVE": 0, "NEGATIVE": 0, "NEUTRAL": 0}}
        return out[sym]
    unresolved = {"stock_calls": 0, "company_news": 0}
    for e in themes.expert_rows(docs, scorecard=scorecard):
        if not e["symbol"]:
            unresolved["stock_calls"] += 1
            continue
        slot(e["symbol"])["expert_calls"].append({**{k: e[k] for k in (
            "id", "action", "call", "expert", "firm", "source_id", "call_type", "entry", "target", "stop_loss",
            "entry_text", "target_text", "stop_loss_text", "horizon", "paper", "paper_name", "page", "page_label")},
            **_pp(e.get("printed_page")), **{k: e[k] for k in ("date", "summary", "price_status", "scorecard") if k in e}})
    for doc in docs:
        pnames = themes.source_names(doc)
        lab = themes.page_labels(doc)
        folio = _printed_pages(doc)
        for it in doc["items"].get("company_news") or []:
            sym = _sym_of(it)
            if not sym:
                unresolved["company_news"] += 1
                continue
            f, s = it.get("fact") or {}, it.get("source") or {}
            cls, rule = classify_news(f.get("category"), f.get("sentiment"), f.get("summary"))
            row = slot(sym)
            row["company_news"].append({"id": it.get("id"), "category": f.get("category"),
                                        "reader_sentiment": f.get("sentiment"), "polarity": cls, "rule": rule,
                                        "paper": s.get("paper"), "paper_name": pnames.get(s.get("paper")),
                                        "page": s.get("page"), "page_label": lab(s), **_pp(folio(s)),
                                        "date": s.get("date") or doc["date"],
                                        "summary": f.get("summary")})
            row["news_balance"][cls] += 1
    rows = red_flag_rows if red_flag_rows is not None else _own_red_flags(docs, filings_docs, universe, asof)
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("symbol"):
            continue
        slot(r["symbol"])["red_flags"].append({"type": r.get("type"), "level": r.get("level"),
                                               "hard_event": r.get("hard_event"), "reasons": r.get("reasons") or [],
                                               "evidence": [_ev_ref(e) for e in r.get("evidence") or []]})
    for fd in filings_docs or []:
        for it in fd.get("items") or []:
            slot(it["symbol"])["filings"].append({k: it.get(k) for k in ("type", "title", "link", "published_ist",
                                                                          "summary", "source")})
    for row in out.values():
        row["expert_calls"].sort(key=lambda x: (x["date"] or "", x["paper"] or "", x["page"] or 0, x["id"] or ""),
                                 reverse=True)
        row["company_news"].sort(key=lambda x: (x["date"] or "", x["paper"] or "", x["page"] or 0, x["id"] or ""),
                                 reverse=True)
        row["red_flags"].sort(key=lambda x: (x["level"] != "CONFIRMED", str(x["type"])))
        row["filings"].sort(key=lambda x: (str(x["published_ist"]), str(x["type"]), str(x["link"])), reverse=True)
        row["counts"] = {"expert_calls": len(row["expert_calls"]), "company_news": len(row["company_news"]),
                         "red_flags": len(row["red_flags"]), "filings": len(row["filings"])}
    return {"asof": asof, "sessions": [d["date"] for d in docs],
            "symbols": {k: out[k] for k in sorted(out)}, "unresolved": unresolved,
            "rules": {"news_polarity": {f"{c}/{s}": v[0] for (c, s), v in sorted(POLARITY.items())},
                      "red_flags": "D20 unchanged (CONFIRMED -> sell at next open; SUSPECTED -> check before "
                                   "deciding, no new buys)"},
            "note": ("Evidence only: no decision is made or changed here (D18, D19, D20). Expert calls earn rank "
                     "weight only through the scorecard.")}


def symbols_with(layer: dict, what: str) -> list[str]:
    """Symbols that have at least one row of `what` (expert_calls, company_news, red_flags, filings)."""
    return [s for s, r in layer["symbols"].items() if r.get(what)]

