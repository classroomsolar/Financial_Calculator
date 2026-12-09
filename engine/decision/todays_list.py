"""Today's list (W7, Sir's decision 9 Dec 2026; audit batch 5) and the news sections of latest.json 2.1 (additive).

What this module builds (pure functions, stdlib only, deterministic; NO holdings or profile data ever reach it):

  stock_news      per NSE symbol of the universe: expert calls (with the expert's scorecard record), company
                  news (POSITIVE / NEGATIVE / NEUTRAL by the W6 rule table), red flags and NSE filings over the
                  last 5 editions of newspaper facts (engine/news/stock_layer.build). Compact: at most
                  LIMITS["per_symbol"] rows per kind, summaries cut to 40 words, every row with paper, page label
                  ("p.N" / "sec.N") and date.
  experts_themes  every expert stock call and every theme mention with paper / page label / date, next to the
                  engine's own rank, quality, momentum and algo signals (engine/news/themes.analyse). Theme stock
                  lists are cut to LIMITS["theme_stocks"] (best-ranked first). Evidence only (D18, D19).
  todays_list     the merged list: BUY candidates + WATCH rows, each with its layers (quant, algo, news), a
                  confidence label, the entry reference, the stop-loss rule, reasons with source and date, and
                  the blocking codes. Holdings are NOT here: SELL / TRIM / HOLD / WATCH for Sir's own holdings is
                  worked out in his browser only (website/assets/wealth_core.js holdingVerdict).

BUY candidates (section 7, W7):
  QUANT  the watchlist row is decision BUY with a rank inside the buy band (every rank-model gate passed);
  ALGO   an actionable BUY signal of an ACTIVE algo strategy (latest.json algo.signals).
Every candidate must pass the HARD RULES (HARD_RULES below; the validator re-checks them from the raw sections):
regime RISK_ON, not paused, no freshness.no_new_buys reason (stale data, STORE_INCOMPLETE, red-flag check
incomplete, ledger invalid, quality lists stale or missing), the liquidity screen, no red flag of either level,
no price-gap / stale-price / data gate, no demerger under review, and no ACTIVE algo EXIT signal on the stock
today. FAIL CLOSED: a candidate that fails any of them, or whose own path did not pass, is a WATCH row with its
blocking codes, never BUY. Two layers that contradict each other are "in doubt" too: with ALGO_ONLY_AVOID_IS_WATCH
(the default) a candidate whose only passing source is ALGO while the rank model labels the stock AVOID (rank
worse than the hold rank - where the rank model itself sells, D22a) is a WATCH row with the code QUANT_AVOID; the
list says which rule it applied in rules.algo_only_avoid_is_watch and the validator checks the rows against it. News, expert calls and themes NEVER lift a row into BUY; they only move the
confidence label. Order: QUANT rows by quant rank (1 = best), then ALGO-only rows by quant rank (unranked last),
then symbol.

Confidence (CONFIDENCE_RULE; same function in website/assets/wealth_core.js todaysConfidence, shared vectors
website/data/test_vectors.json todays_confidence): an AGREEMENT COUNT, not a probability of profit.
  layers that agree = QUANT + ALGO + NEWS POSITIVE. 2 or 3 layers = HIGH, 1 = MEDIUM, 0 = LOW. One step down
  (never below LOW) for each of DATA_STALE, NEWS_MISSING (no paper or magazine of the edition was read - a FAILED
  paper is not read), NEWS_NEGATIVE, and - only in a list built with ALGO_ONLY_AVOID_IS_WATCH off - QUANT_AVOID (an
  algo-only BUY row whose quant label is AVOID). News score = expert BUY/ACCUMULATE calls of sources that have earned
  rank weight in the scorecard (D18) minus every expert SELL/REDUCE call, plus POSITIVE minus NEGATIVE company news.
  Themes never count (D19).

Honest labels (audit BT-02, BT-03): an algo strategy's ACTIVE status says it passed the activation screen on
the backtest window; it is not proof of an edge. The list carries the rank model's backtest verdict line, built
from engine/config/backtest_verdict.json (dated, sourced); no number is typed here.

Holdings (browser only; the Python functions at the end exist ONLY for the shared test vectors and are never
called by the pipeline): holding_verdict is SELL only for one of Sir's sell rules - a stop-loss (D22b), a CONFIRMED
red flag (D22c), a rank exit at the weekly check (D22a) - or a closed / exit algo signal on a position Sir marked
as an algo position; a weight above the trim level is TRIM (D22d), never SELL; everything in doubt is WATCH.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
VERDICT_FILE = ENGINE / "config" / "backtest_verdict.json"

LIMITS = {"per_symbol": 6, "theme_stocks": 12, "experts": 150, "themes": 60, "words": 40,
          "row_news_items": 4, "row_algo": 3, "row_themes": 3}
LEVELS = ("LOW", "MEDIUM", "HIGH")
NEWS_STATES = ("POSITIVE", "NEGATIVE", "NEUTRAL", "MISSING")
BUY_CALLS = ("BUY", "ACCUMULATE")
SELL_CALLS = ("SELL", "REDUCE")
LIQUIDITY_GATES = ("LIQUIDITY_BOTTOM_10PCT", "LIQUIDITY_DATA_MISSING")
DATA_GATES = ("PRICE_GAPS_IN_LOOKBACK", "STALE_PRICES", "PRICE_SOURCE_FAILED", "CORPORATE_ACTIONS_UNVERIFIED",
              "LENDER_TYPE_UNRESOLVED", "QUALITY_LISTS_STALE", "QUALITY_LISTS_MISSING", "UNIVERSE_TOO_SMALL",
              "COMPLETENESS_GATE", "PLEDGE_GATE", "SECTOR_MODEL_MISSING", "PEER_GROUP_TOO_SMALL")
# Conservative default (audit batch 5, reported to Sir as a new choice): an ACTIVE algo EXIT ("avoid") signal on
# the stock today keeps it out of BUY, whatever its rank or BUY signal says.
BLOCK_ON_ACTIVE_ALGO_EXIT = True
# Conservative default (audit batch 5, reported to Sir as a choice): a candidate whose only passing source is ALGO
# and whose rank-model label is AVOID (rank worse than the hold rank - where the rank model itself sells, D22a) is a
# WATCH row with the blocking code QUANT_AVOID, shown for information. The two layers contradict each other, and an
# ACTIVE strategy is not proof of an edge (audit BT-02), so the row is "in doubt" = WATCH (fail closed).
# False = the earlier behaviour: such a row is a BUY candidate one confidence step lower (DOWNGRADE_WHEN_QUANT_AVOID).
# The list publishes the value it applied in rules.algo_only_avoid_is_watch; the validator checks the rows against it.
ALGO_ONLY_AVOID_IS_WATCH = True
# Only matters when ALGO_ONLY_AVOID_IS_WATCH is False: an ALGO-only BUY row whose quant label is AVOID is one
# confidence step lower.
DOWNGRADE_WHEN_QUANT_AVOID = True
PAGE_LABEL_RE = re.compile(r"(p|sec)\.\d{1,4}")
LIVE_PRICE_NOTE = "Signals use the close of {close}; prices have moved since - check the live price before ordering."

CONFIDENCE_RULE = (
    "Confidence is an agreement count, not a probability of profit. Layers that agree: QUANT (watchlist BUY: rank "
    "in the buy band, every gate passed), ALGO (an actionable BUY signal of an ACTIVE algo strategy today), NEWS "
    "(the stock's news over the last 5 editions is POSITIVE). 2 or 3 layers = HIGH, 1 = MEDIUM, 0 = LOW. One step "
    "down (never below LOW) for each: DATA_STALE (price data stale), NEWS_MISSING (no paper or magazine of the "
    "edition was read, so news could not be checked), NEWS_NEGATIVE (the stock's news is NEGATIVE), "
    "and, only in a list whose rules.algo_only_avoid_is_watch is false, QUANT_AVOID (an algo-only BUY row whose "
    "quant label is AVOID: its rank is worse than the hold rank, where the rank model itself would sell; when "
    "that rule is true such a row is a WATCH row and carries no confidence label). News score = "
    "expert BUY/ACCUMULATE calls of sources that have earned rank weight in the scorecard (D18) minus every expert "
    "SELL/REDUCE call, plus POSITIVE minus NEGATIVE company news; above 0 = POSITIVE, below 0 = NEGATIVE, else "
    "NEUTRAL. Themes are reasons only (D19) and never count.")
POSITION_CONFIDENCE_RULE = (
    "Your holdings (worked out in your browser): the label says how the verdict was reached, not how the stock "
    "will do. HIGH = a price or official rule on complete data (D22b stop-loss, D22c CONFIRMED red flag, D22a rank "
    "exit at the weekly check, D22d trim), or a ranked stock with no rule firing (HOLD). MEDIUM = an algo signal, "
    "a SUSPECTED red flag, a pending rank exit, the LTCG delay, the triage review or negative news (WATCH). LOW = "
    "data is missing (not in the data, model inputs missing, cost basis or demerger to check). One step down for "
    "DATA_STALE; one step down for NEWS_MISSING on a HOLD or WATCH; one step down on a HOLD when the trailing stop "
    "is only partly checked (TRAIL_PARTLY_CHECKED).")
ORDER_RULE = ("BUY rows: QUANT rows first, by quant rank (1 = best); then ALGO-only rows by quant rank (unranked "
              "last), then symbol A-Z; the two kinds are separate groups, not one ranking. WATCH rows by rank, "
              "unranked last, then symbol.")
HARD_RULES = [
    "REGIME: the NIFTY 50 regime must be RISK_ON (AD11); UNKNOWN or RISK_OFF = no new buys.",
    "PAUSED: kill switch off (D26, S6).",
    "NO_NEW_BUYS: no freshness.no_new_buys reason - stale data, STORE_INCOMPLETE (price store under coverage), "
    "red-flag check incomplete, ledger invalid, quality lists stale or missing (D26, S3, S7, audit CODE-01).",
    "LIQUIDITY: the stock passed the liquidity screen (D12).",
    "RED_FLAG: no SUSPECTED or CONFIRMED red flag on the stock (D20).",
    "DATA: no price-gap (S4), stale-price, corporate-action or other data gate; no missing model input.",
    "DEMERGER: no unadjusted demerger under review (S12).",
    "ALGO_EXIT: no ACTIVE algo EXIT signal on the stock today (conservative default, audit batch 5).",
]
# Added to rules.hard_rules when the list is built with ALGO_ONLY_AVOID_IS_WATCH.
QUANT_AVOID_RULE = ("QUANT_AVOID: a stock whose only passing source is an algo BUY signal is not a BUY candidate while "
                    "the rank model labels it AVOID (rank worse than the hold rank, where the rank model itself sells "
                    "- D22a): the two layers contradict each other, so it is shown under WATCH for information "
                    "(conservative default, audit batch 5; an ACTIVE strategy is not proof of an edge).")
BLOCK_TEXT = {
    "PAUSED": "the kill switch is on (hold, no new buys)",
    "STALE_DATA": "the price data is stale",
    "STORE_INCOMPLETE": "the price store is not complete for the data date",
    "RED_FLAG_CHECK_INCOMPLETE": "the red-flag check is incomplete (no official source answered and no paper was read)",
    "LEDGER_INVALID": "the paper ledger failed its check",
    "QUALITY_LISTS_STALE": "the NSE quality lists are stale",
    "QUALITY_LISTS_MISSING": "the NSE quality lists are missing",
    "REGIME_RISK_OFF": "the NIFTY 50 is below its 200-day EMA (RISK_OFF)",
    "REGIME_UNKNOWN": "the NIFTY 50 regime is UNKNOWN",
    "UNIVERSE_TOO_SMALL": "too few stocks could be ranked",
    "NO_NEW_BUYS": "the engine says no new buys",
}


# ---------------------------------------------------------------- small helpers
def _words(s, n=LIMITS["words"]):
    if not s:
        return None
    return " ".join(str(s).split()[:n])


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _down(label: str, steps: int) -> str:
    return LEVELS[max(0, LEVELS.index(label) - steps)]


def _fmt(x, d=2):
    return "n/a" if _num(x) is None else f"{x:,.{d}f}"


def _uniq(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def canonical_hash(obj) -> str:
    """sha256 of the canonical JSON, written with the letters a-p for the 16 hex digits (0 -> a ... f -> p), so the
    privacy validator's long-digit-run check can never mistake it for an account number."""
    h = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                       .encode("ascii")).hexdigest()
    return "sha256:" + "".join(chr(97 + int(c, 16)) for c in h)


# ---------------------------------------------------------------- honest labels (audit BT-02, BT-03)
def load_verdict(path=VERDICT_FILE) -> dict | None:
    """engine/config/backtest_verdict.json, or None when it is missing or unreadable (then the list says the
    verdict is not available; a number is never typed in its place)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == "backtest-verdict-1.0" else None


def honesty_block(verdict: dict | None) -> dict:
    """The sentences Today's list shows where it explains itself. Built only from the verdict file's fields."""
    src = "engine/config/backtest_verdict.json"
    m = (verdict or {}).get("rank_model")
    a = (verdict or {}).get("algo")
    need = ("verdict", "failed_criteria", "window_from", "window_to", "window_years",
            "model_return_pct_per_year_after_tax", "benchmark", "benchmark_return_pct_per_year", "report")
    if not isinstance(m, dict) or any(m.get(k) in (None, "", []) for k in need):
        model = {"available": False, "source": src, "asof": None,
                 "line": "Backtest verdict of the rank model: not available in this file (" + src + " is missing or "
                         "incomplete). Read the Performance page before relying on the list."}
    else:
        crit = ", ".join(str(c) for c in m["failed_criteria"])
        line = (f"Backtest verdict of the rank model: {m['verdict']}"
                + (f" on criteria {crit}" if m["verdict"] != "PASS" and crit else "")
                + f" over {m['window_years']} years ({m['window_from']} to {m['window_to']}): "
                  f"{m['model_return_pct_per_year_after_tax']}% a year after tax against {m['benchmark']} "
                  f"{m['benchmark_return_pct_per_year']}%."
                + (f" Independent audit: {m['audit']}." if m.get("audit") else "")
                + (f" {m['reading']}" if m.get("reading") else "")
                + (f" {m['use']}" if m.get("use") else ""))
        model = {"available": True, "source": f"{src} <- {m['report']} ({m.get('report_location') or 'backtest-log'})",
                 "asof": m["window_to"], "verdict": m["verdict"], "failed_criteria": list(m["failed_criteria"]),
                 "line": line}
    if not isinstance(a, dict) or not a.get("label_note"):
        algo = {"available": False, "source": src,
                "line": "ACTIVE means the strategy passed the activation screen on the backtest window after costs. "
                        "It is not proof of an edge."}
    else:
        share = a.get("random_entry_pass_share_pct")
        extra = (f" Random entries pass the same screen {share[0]}-{share[1]}% of the time."
                 if isinstance(share, list) and len(share) == 2 and all(_num(x) is not None for x in share) else "")
        algo = {"available": True, "source": a.get("source") or src, "line": a["label_note"] + extra}
    return {"rank_model": model, "algo": algo,
            "confidence": "HIGH, MEDIUM and LOW count how many layers agree (quant rank, algo signal, news). They "
                          "are not a probability of profit and not a forecast."}


# ---------------------------------------------------------------- news status (W9: MISSING, never "no news")
def _paper_state(st) -> str:
    """READ / PARTIAL as the reader says; everything else (FAILED, NOT_RUN, MISSING, AMBIGUOUS) is not read."""
    return st if st in ("READ", "PARTIAL") else "MISSING"


def news_status(newspapers: dict | None, facts_doc: dict | None, filings: dict | None, official: dict | None,
                feeds: dict | None = None) -> dict:
    """READ / PARTIAL / MISSING per source for the edition (fault 9, fault 10).

    newspapers: latest.json newspapers section (FE, ET, Mint, BS); facts_doc: the edition's facts file (extra
    sources MAG1..MAG9) or None when the reader did not publish; filings: pipeline_status
    red_flags_nse_filings_facts; official: red_flags_official; feeds: news_feeds.
    overall = READ when every paper and magazine of the edition was READ, PARTIAL when at least one was READ or
    PARTIAL, MISSING when none was (reader did not publish, or every paper FAILED: an unreadable paper is not
    read, batch 4). The filings, official and headline rows are shown but do not change `overall`.
    layer = "OK"; the pipeline sets "FAILED" when the per-stock news layer itself failed in the run: then every
    row's news is MISSING too (news_effective), whatever the papers' own status says."""
    newspapers = newspapers or {"date": None, "papers": []}
    edition = newspapers.get("date")
    rows = []
    for p in newspapers.get("papers") or []:
        rows.append({"source": p.get("paper"), "name": p.get("name") or p.get("paper"), "kind": "paper",
                     "status": _paper_state(p.get("status")), "reader_status": p.get("status"),
                     "pages_read": p.get("pages_read"), "pages_total": p.get("pages_total")})
    for x in (facts_doc or {}).get("extra_sources") or []:
        if isinstance(x, dict) and x.get("paper"):
            rows.append({"source": x["paper"], "name": x.get("name") or x["paper"], "kind": "magazine",
                         "status": _paper_state(x.get("status")), "reader_status": x.get("status"),
                         "pages_read": x.get("pages_read"), "pages_total": x.get("pages_total")})
    sts = [r["status"] for r in rows]
    if sts and all(s == "READ" for s in sts):
        overall = "READ"
    elif any(s in ("READ", "PARTIAL") for s in sts):
        overall = "PARTIAL"
    else:
        overall = "MISSING"
    f = filings or {}
    fstate = f.get("state") or "MISSING"
    rows.append({"source": "NSE_FILINGS", "name": "NSE filings (reader task's filings step, branch filings-facts)",
                 "kind": "filings", "status": "READ" if fstate == "OK" else "MISSING", "reader_status": fstate,
                 "pages_read": None, "pages_total": None})
    o = official or {}
    rows.append({"source": "OFFICIAL_RED_FLAGS", "name": "SEBI / RBI / IBBI feeds", "kind": "official",
                 "status": "READ" if o.get("status") == "ok" else "MISSING", "reader_status": o.get("status"),
                 "pages_read": None, "pages_total": None})
    if feeds is not None:
        rows.append({"source": "HEADLINES", "name": "Daily headline feeds (titles and links only)", "kind": "headlines",
                     "status": "READ" if feeds.get("status") == "ok" else "MISSING",
                     "reader_status": feeds.get("status"), "pages_read": None, "pages_total": None})
    reader_published = facts_doc is not None
    failed = [r["source"] + " " + str(r["reader_status"]) for r in rows
              if r["kind"] in ("paper", "magazine") and r["status"] == "MISSING"]
    tail = (" Today's list uses the quant rank and the algo engine only; every confidence label is one step lower "
            "(NEWS_MISSING).")
    if overall == "READ":
        note = f"Every paper and magazine of the {edition} edition was read."
    elif overall == "PARTIAL":
        note = (f"News is PARTIAL for the {edition} edition: some papers or pages were not read"
                + (" (" + ", ".join(failed) + ")" if failed else "") + "; news evidence is incomplete.")
    elif not reader_published:
        note = (f"News MISSING: no newspaper facts were published for the {edition} edition (the reader task did "
                "not run, failed or was late)." + tail)
    else:
        note = (f"News MISSING: the reader published for the {edition} edition but no paper could be read"
                + (" (" + ", ".join(failed) + ")" if failed else "") + "." + tail)
    if fstate != "OK":
        note += (" NSE filing facts are from an earlier day." if fstate == "STALE"
                 else " NSE filing facts are MISSING today.")
    return {"overall": overall, "layer": "OK", "edition": edition, "sources": rows,
            "reader_published": reader_published, "filings_published": fstate == "OK", "filings_state": fstate,
            "claude_free": (not reader_published) and fstate != "OK", "note": note}


def news_effective(news: dict) -> str:
    """The news state the rows use: MISSING when no paper or magazine was read OR the news layer failed."""
    return "MISSING" if (news.get("layer") == "FAILED" or news.get("overall") not in ("READ", "PARTIAL")) \
        else news["overall"]


# ---------------------------------------------------------------- W6 sections (compact)
def _compact_call(c: dict) -> dict:
    sc = c.get("scorecard") or None
    return {"id": c.get("id"), "action": c.get("action"), "call": c.get("call"), "expert": c.get("expert"),
            "firm": c.get("firm"), "source_id": c.get("source_id"),
            "target": _num(c.get("target")), "stop_loss": _num(c.get("stop_loss")),
            "paper": c.get("paper"), "paper_name": c.get("paper_name"),
            "page": c.get("page"), "page_label": c.get("page_label"), "date": c.get("date"),
            "summary": _words(c.get("summary")),
            "scorecard": ({k: sc.get(k) for k in ("calls_total", "calls_resolved", "hit_rate_shrunk_pct",
                                                  "avg_excess_return_pct", "eligible_for_weight") if k in sc}
                          if sc else None)}


def stock_news_section(layer: dict, *, status: str, mode: str, edition: str | None) -> dict:
    """latest.json stock_news from engine/news/stock_layer.build output (universe symbols only, capped)."""
    n = LIMITS["per_symbol"]
    syms = {}
    for sym, r in sorted((layer.get("symbols") or {}).items()):
        if not r.get("in_universe"):
            continue
        row = {
            "expert_calls": [_compact_call(c) for c in r.get("expert_calls") or []][:n],
            "company_news": [{"id": x.get("id"), "category": x.get("category"), "polarity": x.get("polarity"),
                              "rule": x.get("rule"), "paper": x.get("paper"), "paper_name": x.get("paper_name"),
                              "page": x.get("page"), "page_label": x.get("page_label"), "date": x.get("date"),
                              "summary": _words(x.get("summary"))}
                             for x in r.get("company_news") or []][:n],
            "red_flags": [{"type": x.get("type"), "level": x.get("level")} for x in r.get("red_flags") or []][:n],
            "filings": [{"type": x.get("type"), "title": _words(x.get("title"), 30), "link": x.get("link"),
                         "published_ist": x.get("published_ist"), "summary": _words(x.get("summary"))}
                        for x in r.get("filings") or []][:n],
            "news_balance": dict(r.get("news_balance") or {}),
            "counts": dict(r.get("counts") or {})}
        syms[sym] = row
    return {"status": status, "built_by_mode": mode, "edition": edition, "asof": layer.get("asof"),
            "sessions": list(layer.get("sessions") or []), "symbols": syms,
            "unresolved": dict(layer.get("unresolved") or {}),
            "rules": layer.get("rules") or {},
            "limits": {"rows_per_kind_per_symbol": n, "summary_words": LIMITS["words"],
                       "scope": "symbols of the NSE universe file only; red-flag evidence is in red_flags[]"},
            "note": layer.get("note")}


def _theme_stock_key(s):
    return (s.get("rank") is None, s.get("rank") or 0, s.get("symbol") or "")


def experts_themes_section(analysis: dict, *, status: str, mode: str, edition: str | None,
                           sessions: list[str]) -> dict:
    """latest.json experts_themes from engine/news/themes.analyse output (paper, page label and date on every
    row). Compact: a theme's stock list is [symbol, rank or null, match level]; the engine's view of each stock
    is in watchlist[]."""
    experts = []
    all_experts = analysis.get("experts") or []
    for e in all_experts[:LIMITS["experts"]]:
        row = _compact_call(e)
        g = e.get("engine") or {}
        row.update(symbol=e.get("symbol"), resolved=e.get("resolved"), company_text=e.get("company_text"),
                   engine={"rank": g.get("rank"), "decision": g.get("decision"),
                           "quality_pct": g.get("quality_pct"), "momentum_pct": g.get("momentum_pct"),
                           "algo": [f"{a.get('strategy')} {a.get('side')} {a.get('status')}"
                                    for a in g.get("algo") or []]})
        experts.append(row)
    themes = []
    all_themes = analysis.get("themes") or []
    for t in all_themes[:LIMITS["themes"]]:
        stocks = sorted(t.get("stocks") or [], key=_theme_stock_key)
        themes.append({"theme": t.get("theme"), "label": t.get("label"), "group": t.get("group"),
                       "direction": t.get("direction"), "kind": t.get("kind"), "subject_text": t.get("subject_text"),
                       "paper": t.get("paper"), "paper_name": t.get("paper_name"), "page": t.get("page"),
                       "page_label": t.get("page_label"), "date": t.get("date"), "summary": _words(t.get("summary")),
                       "expert": t.get("expert"), "firm": t.get("firm"), "stocks_total": len(stocks),
                       "stocks": [[s.get("symbol"), s.get("rank"), s.get("match")]
                                  for s in stocks[:LIMITS["theme_stocks"]]]})
    return {"status": status, "built_by_mode": mode, "edition": edition, "sessions": list(sessions),
            "experts": experts, "experts_total": len(all_experts), "themes": themes, "themes_total": len(all_themes),
            "algo_status": analysis.get("algo_status"), "counts": dict(analysis.get("counts") or {}),
            "limits": {"experts": LIMITS["experts"], "themes": LIMITS["themes"],
                       "stocks_per_theme": LIMITS["theme_stocks"], "summary_words": LIMITS["words"],
                       "theme_stock_row": "[symbol, quant rank or null, match level]; ranked first by rank, then "
                                          "unranked by symbol; the basis of each match is in "
                                          "engine/config/theme_map.json"},
            "note": analysis.get("note")}


def theme_index(analysis: dict) -> dict:
    """symbol -> theme mentions (theme, label, direction, paper, page label, date, match), from the FULL lists."""
    out: dict = {}
    for t in analysis.get("themes") or []:
        for s in t.get("stocks") or []:
            out.setdefault(s["symbol"], []).append({"theme": t.get("theme"), "label": t.get("label"),
                                                    "direction": t.get("direction"), "paper": t.get("paper"),
                                                    "page_label": t.get("page_label"), "date": t.get("date"),
                                                    "match": s.get("match")})
    return out


# ---------------------------------------------------------------- news per stock + confidence (shared vectors)
def news_score(news_row: dict | None) -> dict:
    """The parts of the news score (rule in CONFIDENCE_RULE). A positive expert call counts only when its source
    has earned rank weight in the scorecard (D18); a negative call always counts (fail closed)."""
    r = news_row or {}
    calls = r.get("expert_calls") or []
    bal = r.get("news_balance") or {}
    buys = sum(1 for c in calls if c.get("call") in BUY_CALLS
               and (c.get("scorecard") or {}).get("eligible_for_weight") is True)
    buys_shown = sum(1 for c in calls if c.get("call") in BUY_CALLS)
    sells = sum(1 for c in calls if c.get("call") in SELL_CALLS)
    pos, neg, neu = (int(_num(bal.get(k)) or 0) for k in ("POSITIVE", "NEGATIVE", "NEUTRAL"))
    return {"score": buys - sells + pos - neg, "expert_buy_counted": buys, "expert_buy_shown": buys_shown,
            "expert_sell": sells, "positive": pos, "negative": neg, "neutral": neu,
            "mentions": len(calls) + pos + neg + neu}


def news_signal(news_row: dict | None, overall: str) -> str:
    """POSITIVE | NEGATIVE | NEUTRAL | MISSING for one stock. MISSING = no paper or magazine of the edition was
    read (news could not be checked); NEUTRAL also covers "the papers read carry nothing on this stock"."""
    if overall == "MISSING":
        return "MISSING"
    s = news_score(news_row)["score"]
    return "POSITIVE" if s > 0 else "NEGATIVE" if s < 0 else "NEUTRAL"


def confidence(quant: bool, algo: bool, news: str, stale: bool, quant_avoid: bool = False) -> dict:
    """The confidence label (CONFIDENCE_RULE). news: POSITIVE | NEGATIVE | NEUTRAL | MISSING. quant_avoid: the
    quant model's own label for the stock is AVOID (rank worse than the hold rank, the model's sell zone)."""
    agree = int(bool(quant)) + int(bool(algo)) + int(news == "POSITIVE")
    base = "HIGH" if agree >= 2 else "MEDIUM" if agree == 1 else "LOW"
    downs = []
    if stale:
        downs.append("DATA_STALE")
    if news == "MISSING":
        downs.append("NEWS_MISSING")
    if news == "NEGATIVE":
        downs.append("NEWS_NEGATIVE")
    if quant_avoid and DOWNGRADE_WHEN_QUANT_AVOID and not quant:
        downs.append("QUANT_AVOID")
    return {"label": _down(base, len(downs)), "base": base, "layers_agree": agree,
            "layers": {"quant": bool(quant), "algo": bool(algo), "news": news}, "downgrades": downs}


# ---------------------------------------------------------------- hard rules
def store_block(doc: dict) -> str | None:
    """Why the price store does not allow a BUY (status not ok, or coverage under the minimum), or None. The same
    test as validate_latest_json.store_problem, on the file's own numbers (audit CODE-01)."""
    st = (((doc.get("pipeline_status") or {}).get("sources") or {}).get("market_data_store"))
    if not isinstance(st, dict):
        return None
    if st.get("status") != "ok":
        return f"price store status {st.get('status')!r}"
    need, share = _num(st.get("min_coverage_share")), _num(st.get("coverage_share"))
    n, total = _num(st.get("coverage_symbols")), _num(st.get("coverage_universe"))
    if need is not None and n is not None and total:
        return f"coverage {n} of {total}" if n / total < need else None
    if need is not None and share is not None and share < need:
        return f"coverage share {share:g}"
    return None


def global_blocks(doc: dict) -> list[str]:
    """Codes that block EVERY new buy today (then the BUY list is empty and every candidate is WATCH)."""
    out = []
    st = (doc.get("regime") or {}).get("state")
    if st != "RISK_ON":
        out.append("REGIME_" + (st if st in ("RISK_OFF", "UNKNOWN") else "UNKNOWN"))
    if doc.get("paused") is True:
        out.append("PAUSED")
    fr = doc.get("freshness") or {}
    out += [str(r) for r in fr.get("no_new_buys_reasons") or []]
    if fr.get("is_stale") is True:
        out.append("STALE_DATA")
    if fr.get("no_new_buys") is True and not (fr.get("no_new_buys_reasons") or []):
        out.append("NO_NEW_BUYS")
    if store_block(doc):
        out.append("STORE_INCOMPLETE")
    m = doc.get("model") or {}
    ranked, min_u = _num(m.get("ranked_count")), _num(m.get("min_universe_for_buy"))
    if ranked is not None and min_u is not None and ranked < min_u:
        out.append("UNIVERSE_TOO_SMALL")
    return _uniq(out)


def red_flag_levels(red_flags: list[dict]) -> dict:
    """symbol -> CONFIRMED | SUSPECTED (a row without a valid level is SUSPECTED: it still blocks buys)."""
    lv = {}
    for r in red_flags or []:
        s = r.get("symbol") if isinstance(r, dict) else None
        if not s:
            continue
        lv[s] = "CONFIRMED" if (r.get("level") == "CONFIRMED" or lv.get(s) == "CONFIRMED") else "SUSPECTED"
    return lv


def stock_blocks(sym: str, row: dict | None, flags: dict, exit_signals: dict | None = None) -> list[str]:
    """Hard-rule failures that belong to one stock: red flag (either level), liquidity, data gates, missing
    inputs, demerger under review, an ACTIVE algo EXIT signal today. Empty = the stock passed them all."""
    out = []
    lvl = flags.get(sym)
    if lvl:
        out.append("RED_FLAG_" + lvl)
    if row is None:
        out.append("NOT_IN_UNIVERSE")
        return out
    reasons = [str(r) for r in row.get("reasons") or []]
    fl = [str(f) for f in row.get("flags") or []]
    if not lvl and (any(f.startswith("ADVERSE_EVENT:") for f in fl)
                    or (row.get("triage_inputs") or {}).get("red_flags")
                    or "NEWS_VETO_REVIEW_REQUIRED" in reasons):
        out.append("RED_FLAG_SUSPECTED")
    out += [r for r in reasons if r in LIQUIDITY_GATES]
    out += [r for r in reasons if r in DATA_GATES]
    if "DEMERGER_UNADJUSTED_REVIEW" in reasons or any(f.startswith("DEMERGER_UNADJUSTED_REVIEW") for f in fl):
        out.append("DEMERGER_UNADJUSTED_REVIEW")
    if row.get("decision") == "INSUFFICIENT_DATA" or row.get("missing"):
        out.append("INSUFFICIENT_DATA")
    if BLOCK_ON_ACTIVE_ALGO_EXIT and (exit_signals or {}).get(sym):
        out.append("ALGO_EXIT_ACTIVE")
    return _uniq(out)


# ---------------------------------------------------------------- rows
def _algo_view(sig: dict) -> dict:
    """The numbers of one ACTIVE BUY signal the row needs to be read alone. The signal's full text (entry rule,
    trailing rule, reasons, sizing rule) is in algo.signals[] and its strategy's backtest numbers in
    algo.strategies[] - looked up by symbol + strategy, never copied here (file size)."""
    return {"strategy": sig.get("strategy"), "status": sig.get("status"), "actionable": bool(sig.get("actionable")),
            "signal_at": sig.get("signal_at"), "reference_close": sig.get("reference_close"),
            "stop_loss": sig.get("stop_loss"), "target": sig.get("target"),
            "risk_per_share": sig.get("risk_per_share"), "blocked_by": list(sig.get("blocked_by") or [])}


def _news_view(news_row: dict | None, themes: list[dict] | None, status: str, edition: str | None) -> dict:
    """The row's news: status + the dated, cited items behind it (paper, page label, date on each)."""
    r = news_row or {}
    sc = news_score(news_row)
    items = []
    for c in r.get("expert_calls") or []:
        counted = c.get("call") in SELL_CALLS or (c.get("call") in BUY_CALLS
                                                  and (c.get("scorecard") or {}).get("eligible_for_weight") is True)
        items.append({"kind": "EXPERT_CALL", "polarity": ("POSITIVE" if c.get("call") in BUY_CALLS else
                                                         "NEGATIVE" if c.get("call") in SELL_CALLS else "NEUTRAL"),
                      "counted": bool(counted), "rule": "D18",
                      "text": f"{c.get('call') or c.get('action') or 'call'} call"
                              + (f" by {c['expert']}" if c.get("expert") else "")
                              + (f" ({c['firm']})" if c.get("firm") else "")
                              + (f", target {_fmt(c.get('target'))}" if _num(c.get("target")) is not None else ""),
                      "paper": c.get("paper"), "page_label": c.get("page_label"), "date": c.get("date")})
    for x in r.get("company_news") or []:
        items.append({"kind": "COMPANY_NEWS", "polarity": x.get("polarity"), "counted": True,
                      "rule": "W6 " + str(x.get("rule") or "")[:2],
                      "text": (str(x.get("category") or "news").replace("_", " ").lower() + ": "
                               + (_words(x.get("summary"), 24) or "summary removed by the copy check")),
                      "paper": x.get("paper"), "page_label": x.get("page_label"), "date": x.get("date")})
    cited = [i for i in items if i.get("paper") and i.get("date") and PAGE_LABEL_RE.fullmatch(str(i.get("page_label") or ""))]
    uncited = len(items) - len(cited)            # never shown as a reason: a news reason needs paper, page and date
    items = cited
    items.sort(key=lambda i: (str(i.get("date") or ""), i["kind"], str(i.get("paper") or "")), reverse=True)
    th = [{"label": t.get("label") or t.get("theme"), "direction": t.get("direction"), "paper": t.get("paper"),
           "page_label": t.get("page_label"), "date": t.get("date")} for t in (themes or [])]
    out = {"status": status, "mentions": sc["mentions"], "score": sc["score"],
           "items": items[:LIMITS["row_news_items"]], "themes": th[:LIMITS["row_themes"]]}
    if len(items) > len(out["items"]):
        out["items_total"] = len(items)
    if len(th) > len(out["themes"]):
        out["themes_total"] = len(th)
    if uncited:
        out["items_uncited"] = uncited
    if status == "MISSING":
        out["note"] = (f"No paper or magazine of the {edition} edition was read, so today's news on this stock "
                       "could not be checked." + (" Earlier items are shown with their dates." if items else ""))
    return out


def _reasons(row: dict, w: dict | None, doc: dict, edition: str | None, signals: list[dict]) -> list[dict]:
    """source / date / number / rule for the QUANT and ALGO statements of the row and for a news layer with no
    item (CLAUDE.md rule 2). Each news item carries its own paper, page label and date in news.items[]; the
    hard-rule evidence that is the same for every row is given once, in todays_list.hard_rules_evidence."""
    out = []
    asof = doc.get("data_asof")
    model = doc.get("model") or {}
    if w is not None and "QUANT_AVOID" in (row.get("blocked_by") or []):
        out.append({"layer": "QUANT", "rule": "QUANT_AVOID (D22a, audit batch 5)",
                    "text": avoid_text(row, model.get("hold_rank")) + ".", "source": w.get("source"),
                    "asof": w.get("asof") or asof})
    if w is not None and row.get("rank") is not None:
        comp = (w.get("components") or {})
        txt = (f"Quant rank {row['rank']} of {model.get('ranked_count', 'n/a')} (buy band = top "
               f"{model.get('top_n', 'n/a')}): quality-list score {_fmt(comp.get('quality_score'))} (percentile "
               f"{_fmt(comp.get('quality_pct'))}), momentum percentile {_fmt(comp.get('momentum_pct'))}; quant label "
               f"{w.get('decision')}" + ("; every rank gate passed." if "QUANT" in row["sources"] else "."))
        out.append({"layer": "QUANT", "rule": "AD11, D21", "text": txt, "source": w.get("source"),
                    "asof": w.get("asof") or asof})
    elif w is not None:
        out.append({"layer": "QUANT", "rule": "AD11", "text": "Not ranked by the quant model ("
                    + (", ".join(str(x) for x in (w.get("reasons") or [])) or "no rank") + ").",
                    "source": w.get("source"), "asof": w.get("asof") or asof})
    for s in signals:
        txt = (f"{s.get('strategy_name') or s.get('strategy')}: "
               + "; ".join(str(x) for x in (s.get("reasons") or [])[:2] or ["signal at the close"])
               + f". Status {s.get('status')}: passed the activation screen, not proof of an edge."
               + ("" if s.get("actionable") else " Not actionable today: "
                  + (", ".join(str(b) for b in s.get("blocked_by") or []) or "blocked") + "."))
        out.append({"layer": "ALGO", "rule": "W5 " + str(s.get("strategy")), "text": txt,
                    "source": s.get("stats_ref") or s.get("source"), "asof": s.get("signal_at") or asof})
    n = row.get("news") or {}
    if n.get("status") == "MISSING":
        out.append({"layer": "NEWS", "rule": "W9", "text": n.get("note"), "source": "branch news-facts",
                    "asof": edition})
    elif not n.get("items"):
        out.append({"layer": "NEWS", "rule": "W6", "text": "No news item on this stock in the editions read.",
                    "source": "branch news-facts", "asof": edition})
    return out


def avoid_text(r: dict, hold_rank) -> str:
    """The plain statement for a WATCH row with the code QUANT_AVOID (no full stop at the end)."""
    act = [a for a in r.get("algo") or [] if a.get("status") == "ACTIVE"]
    strat = (str(act[0].get("strategy")) + (f" +{len(act) - 1} more" if len(act) > 1 else "")) if act else "n/a"
    where = (f"rank {r['rank']}, worse than the hold rank {hold_rank}" if r.get("rank") is not None
             and hold_rank is not None else f"rank {r['rank']}" if r.get("rank") is not None else "not ranked")
    return (f"ACTIVE algo BUY signal {strat}, but the rank model labels the stock AVOID ({where}): shown for "
            "information, not a BUY candidate")


def reason_line(kind: str, r: dict, hold_rank=None) -> str:
    """One plain line built by rule from the row's evidence (no free text)."""
    if kind != "BUY" and "QUANT_AVOID" in (r.get("blocked_by") or []):
        n = r.get("news") or {}
        return ("WATCH: " + avoid_text(r, hold_rank) + "; news " + str(n.get("status") or "MISSING")
                + (f" ({n.get('mentions')} item(s))" if n.get("status") != "MISSING" and n.get("mentions") else "")
                + "; blocked by " + ", ".join(r.get("blocked_by") or ["-"]) + ".")
    parts = []
    if r.get("rank") is not None:
        parts.append(f"quant rank {r['rank']}" + (" in the buy band" if "QUANT" in r.get("sources", []) else ""))
    else:
        parts.append("not ranked")
    act = [a for a in r.get("algo") or [] if a.get("status") == "ACTIVE"]
    if act:
        parts.append(f"algo {act[0]['strategy']}" + (f" +{len(act) - 1} more" if len(act) > 1 else "")
                     + (" BUY signal (ACTIVE)" if any(a.get("actionable") for a in act)
                        else " BUY signal (ACTIVE, not actionable)"))
    n = r.get("news") or {}
    parts.append("news " + str(n.get("status") or "MISSING")
                 + (f" ({n.get('mentions')} item(s))" if n.get("status") != "MISSING" and n.get("mentions") else ""))
    if kind == "BUY":
        return "BUY candidate: " + "; ".join(parts) + "; every hard rule passed."
    return "WATCH: " + "; ".join(parts) + "; blocked by " + ", ".join(r.get("blocked_by") or ["-"]) + "."


# A watchlist reason that says the same as a blocking code of the list (the rank model words them differently).
SAME_AS = {"PAUSED_NO_NEW_BUYS": ("PAUSED",), "STALE_DATA_NO_NEW_BUYS": ("STALE_DATA", "STORE_INCOMPLETE"),
           "REGIME_NO_NEW_BUYS": ("REGIME_RISK_OFF",), "REGIME_UNKNOWN_NO_NEW_BUYS": ("REGIME_UNKNOWN",),
           "NEWS_VETO_REVIEW_REQUIRED": ("RED_FLAG_SUSPECTED", "RED_FLAG_CONFIRMED")}


def _repeats(reason: str, blocks: list[str]) -> bool:
    return any(b in blocks for b in SAME_AS.get(reason, ()))


def _quant_ok(w: dict | None, top_n) -> bool:
    return bool(w) and w.get("decision") == "BUY" and isinstance(w.get("rank"), int) \
        and not isinstance(w.get("rank"), bool) and isinstance(top_n, int) and w["rank"] <= top_n


def _in_band(w: dict | None, top_n) -> bool:
    return bool(w) and isinstance(w.get("rank"), int) and not isinstance(w.get("rank"), bool) \
        and isinstance(top_n, int) and w["rank"] <= top_n


def build(doc: dict, *, mode: str, finished_ist: str, stock_news: dict | None, themes_by_symbol: dict | None,
          news: dict, verdict: dict | None = None) -> dict:
    """latest.json todays_list from the assembled 2.1 doc (watchlist, algo, red_flags, regime, freshness,
    actions, actions_valid_from, sell_rules, pipeline_status) + stock_news + theme index + news_status.
    Deterministic: the same inputs give the same object and list_hash (published_ist and the valid_* fields are
    not part of the hash)."""
    asof = doc.get("data_asof")
    top_n = (doc.get("model") or {}).get("top_n")
    rows_by = {w["symbol"]: w for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")}
    algo = doc.get("algo") or {}
    algo_ok_section = algo.get("status") == "OK"
    sigs, exits = {}, {}
    for s in (algo.get("signals") or []) if algo_ok_section else []:
        if not isinstance(s, dict) or not s.get("symbol"):
            continue
        if s.get("side") == "BUY":
            sigs.setdefault(s["symbol"], []).append(s)
        elif s.get("side") == "EXIT" and s.get("status") == "ACTIVE":
            exits.setdefault(s["symbol"], []).append(s.get("strategy"))
    flags = red_flag_levels(doc.get("red_flags") or [])
    gblock = global_blocks(doc)
    stale = bool((doc.get("freshness") or {}).get("is_stale"))
    overall = news_effective(news)
    edition = news.get("edition")
    news_syms = (stock_news or {}).get("symbols") or {}
    themes_by_symbol = themes_by_symbol or {}
    model_buy = {a.get("symbol") for a in doc.get("actions") or [] if a.get("action") == "BUY"}
    sr = doc.get("sell_rules") or {}
    stop_pct = _num(sr.get("stop_loss_from_entry_pct"))
    hold_rank = (doc.get("model") or {}).get("hold_rank")
    avoid_is_watch = bool(ALGO_ONLY_AVOID_IS_WATCH)

    cand = {sym for sym, w in rows_by.items() if _in_band(w, top_n)}
    cand |= {sym for sym, lst in sigs.items() if any(s.get("status") == "ACTIVE" for s in lst)}

    buy, watch = [], []
    for sym in sorted(cand):
        w = rows_by.get(sym)
        comp = (w or {}).get("components") or {}
        price = comp.get("price") or {}
        active = sorted((s for s in sigs.get(sym, []) if s.get("status") == "ACTIVE"),
                        key=lambda s: (not s.get("actionable"), str(s.get("strategy"))))
        shown = active[:LIMITS["row_algo"]]
        algo_rows = [_algo_view(s) for s in shown]
        quant_ok = _quant_ok(w, top_n)
        algo_ok = any(s.get("actionable") is True and not s.get("blocked_by") for s in active)
        sblock = stock_blocks(sym, w, flags, exits)
        blocks = list(gblock) + [b for b in sblock if b not in gblock]
        for s in active:                 # a block the algo engine itself recorded and this module does not know
            for b in s.get("blocked_by") or []:
                if b not in blocks and not str(b).startswith(("REGIME_", "RED_FLAG_")) \
                        and b not in ("PAUSED", "NO_NEW_BUYS", "DEMERGER_UNADJUSTED_REVIEW"):
                    blocks.append(str(b))
        candidate_from = (["QUANT"] if _in_band(w, top_n) else []) + (["ALGO"] if active else [])
        sources = (["QUANT"] if quant_ok else []) + (["ALGO"] if algo_ok else [])
        status = news_signal(news_syms.get(sym), overall)
        close = _num(price.get("close"))
        row = {"symbol": sym, "name": (w or {}).get("name"), "sector": (w or {}).get("sector"),
               "rank": (w or {}).get("rank"), "score": (w or {}).get("score"),
               "quality_pct": comp.get("quality_pct"), "momentum_pct": comp.get("momentum_pct"),
               "decision": (w or {}).get("decision"), "close": close, "close_asof": (w or {}).get("asof"),
               "candidate_from": candidate_from, "sources": sources, "algo": algo_rows,
               "algo_signals_total": len(active),
               "news": _news_view(news_syms.get(sym), themes_by_symbol.get(sym), status, edition),
               "real_trading_authorized": False}
        if close and stop_pct is not None:
            # D22b reference only: the stop-loss rule applied to the last close (Sir's own entry price decides)
            row["stop_reference"] = round(close * (1 - stop_pct / 100), 2)
        if sym in model_buy:
            row["paper_ledger_action"] = "BUY at the weekly check (model paper ledger, S5)"
        # two layers that contradict each other = in doubt = WATCH (ALGO_ONLY_AVOID_IS_WATCH)
        quant_avoid = avoid_is_watch and sources == ["ALGO"] and (w or {}).get("decision") == "AVOID"
        if sources and not blocks and not quant_avoid:
            row["label"] = "BUY"
            row["blocked_by"] = []
            row["confidence"] = confidence(quant_ok, algo_ok, status, stale,
                                           quant_avoid=(w or {}).get("decision") == "AVOID")
            row["reason"] = reason_line("BUY", row)
            row["reasons"] = _reasons(row, w, doc, edition, shown)
            buy.append(row)
        else:
            why = []
            if "QUANT" in candidate_from and not quant_ok:
                # the rank model's own reasons for not labelling it BUY; one that only repeats a block already
                # listed (PAUSED_NO_NEW_BUYS next to PAUSED ...) is left out; QUANT_NOT_BUY only when it gave none
                own = [str(x) for x in ((w or {}).get("reasons") or [])]
                why += [x for x in own if x not in blocks and not _repeats(x, blocks)] or ([] if own else ["QUANT_NOT_BUY"])
            if "ALGO" in candidate_from and not algo_ok:
                why.append("ALGO_NOT_ACTIONABLE")
            if quant_avoid:
                why.append("QUANT_AVOID")
            row["label"] = "WATCH"
            row["blocked_by"] = _uniq(blocks + [str(x) for x in why])
            row["confidence"] = None
            row["reason"] = reason_line("WATCH", row, hold_rank)
            row["reasons"] = _reasons(row, w, doc, edition, shown)
            watch.append(row)
    if gblock:      # belt and braces: a global block always empties BUY
        for r in buy:
            r.update(label="WATCH", blocked_by=list(gblock), confidence=None)
            r["reason"] = reason_line("WATCH", r, hold_rank)
        watch += buy
        buy = []

    def rank_key(r):
        return (r["rank"] is None, r["rank"] or 0, r["symbol"])
    buy = sorted([r for r in buy if "QUANT" in r["sources"]], key=rank_key) + \
        sorted([r for r in buy if "QUANT" not in r["sources"]], key=rank_key)
    for i, r in enumerate(buy, start=1):
        r["position"] = i
    watch.sort(key=rank_key)

    v = doc.get("actions_valid_from") or {}
    status = "FINAL" if mode == "morning" else "PROVISIONAL"
    counts = {"buy": len(buy), "buy_quant": sum(1 for r in buy if "QUANT" in r["sources"]),
              "buy_both": sum(1 for r in buy if r["sources"] == ["QUANT", "ALGO"]),
              "buy_algo_only": sum(1 for r in buy if "QUANT" not in r["sources"]), "watch": len(watch),
              "watch_quant_avoid": sum(1 for r in watch if "QUANT_AVOID" in r["blocked_by"]),
              "confidence": {k: sum(1 for r in buy if r["confidence"]["label"] == k) for k in ("HIGH", "MEDIUM", "LOW")},
              "news": {k: sum(1 for r in buy + watch if r["news"]["status"] == k) for k in NEWS_STATES}}
    rules = {
        "buy_sources": ["QUANT: the watchlist row is decision BUY with a rank inside the buy band (top "
                        f"{top_n}); every rank-model gate passed (AD11, D21).",
                        "ALGO: an actionable BUY signal of an ACTIVE algo strategy today (W5; activation rule in "
                        "engine/config/algo.json)."
                        + (" A stock with only this source is a BUY candidate only while the rank model does not "
                           "label it AVOID (QUANT_AVOID)." if avoid_is_watch else "")],
        "algo_only_avoid_is_watch": avoid_is_watch,
        "hard_rules": HARD_RULES + ([QUANT_AVOID_RULE] if avoid_is_watch else []),
        "never": "News, expert calls and themes never lift a stock into BUY, and nothing lifts a stock that fails "
                 "a hard rule: it is shown under WATCH with its blocking codes (fail closed)."
                 + (" An algo BUY signal never lifts a stock the rank model labels AVOID into BUY: it is shown "
                    "under WATCH with the code QUANT_AVOID, for information." if avoid_is_watch else ""),
        "order": ORDER_RULE, "confidence": CONFIDENCE_RULE, "position_confidence": POSITION_CONFIDENCE_RULE,
        "entry": "Entry reference = the last close (close, close_asof). An algo signal's entry rule is its own "
                 "(at the next open, or during the session at the live price). The tool places no order (AD8).",
        "stop_loss": (f"Rank-model stop-loss (D22b): sell when the close is {sr.get('stop_loss_from_entry_pct')}% or "
                      f"more below your entry, or {sr.get('stop_loss_from_high_pct')}% or more below the highest "
                      "close since entry. stop_reference = that rule applied to the last close; your own entry "
                      "price decides. An algo signal carries its own stop-loss."),
        "position_size": (f"Rank model (D21): {sr.get('positions')} positions at equal weight, "
                          f"{sr.get('position_weight_pct')}% each at cost, at most {sr.get('sector_cap_pct')}% in "
                          "one sector. Your browser turns this into rupees from your private profile (the "
                          "planner's stock-model amount); an algo ticket is sized from algo.capital_inr. Nothing "
                          "about you is in this file."),
        "paper_ledger": "The model's paper ledger still buys only at the weekly check (S5); paper_ledger_action "
                        "says when it buys the stock. Today's list shows candidates every weekday for your own "
                        "decision.",
        "status": "FINAL = built by the morning run with that morning's news; PROVISIONAL = built by the evening "
                  "or weekly run on the same close, before the next newspapers are read."}
    browser = {"computed": "in your browser only; your file never leaves it and nothing about it is in this file",
               "inputs": ["watchlist[] rank / decision / triage_inputs / corporate_actions / flags / "
                          "components.price.close", "red_flags[]", "sell_rules", "price_history",
                          "pipeline_status.sources.engine_mode.weekly_check", "algo.signals (EXIT) and "
                          "algo.open_signals", "stock_news.symbols"],
               "rules": ["SELL only for: a stop-loss (D22b); a CONFIRMED red flag (D22c); a rank worse than the hold "
                         "rank at the weekly check (D22a, unless the LTCG delay D22f applies); or, on a position "
                         "you marked as an algo position (optional column algo_strategy), an ACTIVE algo EXIT "
                         "signal or that strategy's tracked signal closed by its stop, target or exit rule.",
                         "TRIM (never SELL): weight above the trim level, back to the target weight (D22d).",
                         "WATCH: a SUSPECTED red flag (check before deciding; no new buys), a rank exit pending "
                         "the weekly check, the LTCG delay, an algo exit on a position not marked as algo, the "
                         "underwater triage review (D14), negative news, a demerger or cost basis to check, "
                         "missing data.",
                         "HOLD: no rule fired, with the reason. Mutual funds are NOT_RATED by the stock rules."]}
    blocked_text = None
    if gblock:
        blocked_text = ("No new buys today: " + "; ".join(BLOCK_TEXT.get(c, c) for c in gblock)
                        + ". Every candidate is listed under WATCH with its blocking codes.")
    ur_total = doc.get("red_flags_unresolved_total")
    unresolved = {"shown": len(doc.get("red_flags_unresolved") or []),
                  "total": ur_total if _num(ur_total) is not None else len(doc.get("red_flags_unresolved") or []),
                  "note": "Newspaper red flags on companies with no NSE symbol in the engine's list are shown in "
                          "red_flags_unresolved[]. They are never attached to a symbol here and block nothing; "
                          "check them yourself if you hold the company."}
    reg = doc.get("regime") or {}
    hard_ev = {"rule": "AD11, D12, D20, D26, S4, S12",
               "text": (f"Checked for every BUY row: regime {reg.get('state')} (NIFTY 50 close {_fmt(reg.get('close'))} "
                        f"vs 200-day EMA {_fmt(reg.get('ema200'))}); kill switch "
                        f"{'ON' if doc.get('paused') is True else 'off'}; no-new-buys reasons "
                        f"{', '.join(gblock) or 'none'}; {len(doc.get('red_flags') or [])} red-flag row(s) today, none "
                        "on a BUY row; liquidity screen, price-gap and data gates, demerger review and ACTIVE algo "
                        "exit signals checked per stock."
                        + (f" {counts['watch_quant_avoid']} algo signal(s) on a stock the rank model labels AVOID "
                           "are under WATCH (QUANT_AVOID)." if avoid_is_watch else "")),
               "source": reg.get("source"), "asof": reg.get("asof") or asof}
    core = {"signal_close": asof, "buy_blocked_reasons": gblock, "buy": buy, "watch": watch, "rules": rules}
    return {"asof": asof, "built_by_mode": mode, "status": status, "signal_close": asof,
            "published_ist": finished_ist, "valid_from": v.get("session_date"), "valid_reason": v.get("reason"),
            "valid_note": v.get("note"), "live_price_note": LIVE_PRICE_NOTE.format(close=asof),
            "news_status": news, "buy_status": "BLOCKED" if gblock else "OPEN",
            "buy_blocked_reasons": gblock, "buy_blocked_text": blocked_text,
            "buy": buy, "watch": watch, "counts": counts, "rules": rules, "hard_rules_evidence": hard_ev,
            "honesty": honesty_block(verdict),
            "unresolved_red_flags": unresolved, "browser_side": browser,
            "list_hash": canonical_hash(core), "real_trading_authorized": False,
            "note": ("Research list only: you decide and place every order yourself in your broker app. "
                     + LIVE_PRICE_NOTE.format(close=asof)
                     + (" PROVISIONAL: the morning run replaces it after reading the newspapers."
                        if status != "FINAL" else ""))}


def recompute_hash(tl: dict) -> str:
    return canonical_hash({"signal_close": tl.get("signal_close"), "buy_blocked_reasons": tl.get("buy_blocked_reasons"),
                           "buy": tl.get("buy"), "watch": tl.get("watch"), "rules": tl.get("rules")})


# ---------------------------------------------------------------- holdings: BROWSER rule, Python mirror for vectors
# Nothing below is called by the pipeline (privacy, section 12): holdings never reach the engine. These functions
# mirror website/assets/wealth_core.js so that website/data/test_vectors.json gives the same answers in both.
SELL_RULE_CODES = ("STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "RED_FLAG_CONFIRMED", "RANK_EXIT")    # D22b, D22c, D22a
ALGO_SELL_CODES = ("ALGO_EXIT", "ALGO_STOPPED", "ALGO_TARGET_HIT", "ALGO_EXITED", "ALGO_EXPIRED")
PRICE_RULE_CODES = ("STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "TRIM")        # not evaluated across a demerger (CODE-03)
DATA_CODES = ("NEEDS_DATA", "NOT_IN_MODEL_DATA", "COST_BASIS_CHECK", "DEMERGER_CHECK", "PRICE_MISSING")
ALGO_CLOSED = ("STOPPED", "TARGET_HIT", "EXITED", "EXPIRED")


def algo_position_alerts(position: dict, algo: dict | None, asof: str | None) -> list[dict]:
    """Algo alerts for one held stock: position = {"id", "buy_date", "algo_strategy"} (algo_strategy = the strategy
    id Sir wrote in the optional column; None / "" = not an algo position). Same rule as
    wealth_core.algoPositionAlerts.

      * an ACTIVE EXIT signal on the symbol today: algo_position True on a marked position, else False;
      * an INFORMATION_ONLY EXIT signal: information, never a sale;
      * the marked strategy's tracked signal closed (STOPPED / TARGET_HIT / EXITED / EXPIRED) with
        signal_at <= buy_date <= since: algo_position True; any other closed tracked signal on the symbol is a
        WATCH note.
    The verdict turns an alert into SELL only when algo_position is True."""
    out = []
    a = algo or {}
    if a.get("status") != "OK":
        return out
    sym, marked, buy = position.get("id"), (position.get("algo_strategy") or None), position.get("buy_date")
    for s in sorted(a.get("signals") or [], key=lambda s: str(s.get("strategy"))):
        if s.get("symbol") != sym or s.get("side") != "EXIT":
            continue
        if s.get("status") == "ACTIVE":
            out.append({"code": "ALGO_EXIT", "rule": "W5", "severity": "SELL" if marked else "WATCH",
                        "algo_position": bool(marked), "strategy": s.get("strategy"),
                        "text": f"ACTIVE algo exit signal {s.get('strategy')} at the close of {s.get('signal_at')}"
                                + (": this row is marked as an algo position, so its exit applies (next open, or "
                                   "during the session at the live price)." if marked else
                                   ". This row is not marked as an algo position: a watch note, not a sale.")})
        else:
            out.append({"code": "ALGO_EXIT_INFO", "rule": "W5", "severity": "WATCH", "algo_position": False,
                        "strategy": s.get("strategy"),
                        "text": f"Algo exit signal {s.get('strategy')} of an INFORMATION_ONLY strategy (it did not "
                                "pass the activation screen). A watch note, never a sale."})
    for o in sorted(a.get("open_signals") or [], key=lambda o: (str(o.get("strategy")), str(o.get("since")))):
        if o.get("symbol") != sym or o.get("state") not in ALGO_CLOSED:
            continue
        mine = bool(marked) and o.get("strategy") == marked and isinstance(buy, str) and bool(buy) \
            and str(o.get("signal_at") or "") <= buy <= str(o.get("since") or "")
        out.append({"code": "ALGO_" + str(o.get("state")), "rule": "W5", "severity": "SELL" if mine else "WATCH",
                    "algo_position": mine, "strategy": o.get("strategy"),
                    "text": f"Algo {o.get('strategy')} signal of {o.get('signal_at')} is {o.get('state')} since the "
                            f"close of {o.get('since')}"
                            + (": you marked this row as bought on that strategy, so its exit rule applies."
                               if mine else ". Not matched to a position you marked as bought on it: a watch note.")})
    return out


def news_position_alerts(symbol: str, stock_news: dict | None) -> list[dict]:
    """Negative news on a held symbol -> WATCH note (never a sale by itself). wealth_core.newsPositionAlerts."""
    r = ((stock_news or {}).get("symbols") or {}).get(symbol)
    if not r:
        return []
    neg = int(_num((r.get("news_balance") or {}).get("NEGATIVE")) or 0)
    sells = sum(1 for c in r.get("expert_calls") or [] if c.get("call") in SELL_CALLS)
    if not neg and not sells:
        return []
    bits = ([f"{neg} negative company news item(s)"] if neg else []) + \
           ([f"{sells} expert sell/reduce call(s)"] if sells else [])
    return [{"code": "NEWS_NEGATIVE", "rule": "W6", "severity": "WATCH",
             "text": "Negative news in the last editions: " + ", ".join(bits) + ". A watch note, never a sale by itself."}]


def holding_verdict(alerts: list[dict], *, holding_type: str = "STOCK", ranked: bool = True, stale: bool = False,
                    news_missing: bool = False, trail_partial: bool = False) -> dict:
    """SELL / TRIM / WATCH / HOLD / NOT_RATED from the alerts (wealth_core.holdingVerdict; fault 1 of batch 5).

    SELL only for a code in SELL_RULE_CODES (Sir's D22a-c) or an algo code on a marked algo position. An alert
    with severity SELL and any other code is WATCH (fail closed). With a DEMERGER_CHECK alert the price rules
    (stop-loss, trim) are not applied. TRIM is never SELL."""
    alerts = [a for a in (alerts or []) if isinstance(a, dict)]
    codes = [a.get("code") for a in alerts]
    demerger = "DEMERGER_CHECK" in codes
    live = [a for a in alerts if not (demerger and a.get("code") in PRICE_RULE_CODES)]
    sell = [a for a in live if a.get("severity") == "SELL"
            and (a.get("code") in SELL_RULE_CODES or (a.get("code") in ALGO_SELL_CODES and a.get("algo_position") is True))]
    trim = [a for a in live if a.get("code") == "TRIM" and a.get("severity") == "TRIM"]
    watch = [a for a in live if a.get("severity") in ("WATCH", "SELL", "TRIM") and a not in sell and a not in trim]
    has_data = any(c in DATA_CODES for c in codes)
    if holding_type != "STOCK":
        verdict, base, basis = "NOT_RATED", "LOW", []
    elif sell:
        verdict, basis = "SELL", sell
        base = "HIGH" if any(a.get("code") in SELL_RULE_CODES for a in sell) else "MEDIUM"
    elif trim:
        verdict, base, basis = "TRIM", "HIGH", trim
    elif watch or has_data:
        verdict, basis = "WATCH", watch + [a for a in alerts if a.get("code") in DATA_CODES and a not in watch]
        base = "LOW" if has_data else "MEDIUM"
    else:
        verdict, base, basis = "HOLD", ("HIGH" if ranked else "LOW"), []
    downs = []
    if stale:
        downs.append("DATA_STALE")
    if news_missing and verdict in ("HOLD", "WATCH"):
        downs.append("NEWS_MISSING")
    if trail_partial and verdict == "HOLD":
        downs.append("TRAIL_PARTLY_CHECKED")
    return {"verdict": verdict, "rules": sorted({str(a.get("rule")) for a in basis if a.get("rule")}),
            "basis": [a.get("code") for a in basis], "codes": codes,
            "confidence": {"label": _down(base, len(downs)), "base": base, "downgrades": downs}}
