"""Today's list (W7, Jay's decision 9 Dec 2026; audit batch 5) and the news sections of latest.json 2.1 (additive).

What this module builds (pure functions, stdlib only, deterministic; NO holdings or profile data ever reach it):

  stock_news      per NSE symbol of the universe: expert calls (with the expert's scorecard record), company
                  news (POSITIVE / NEGATIVE / NEUTRAL by the W6 rule table), red flags and NSE filings over the
                  last 5 editions of newspaper facts (engine/news/stock_layer.build). Compact: at most
                  LIMITS["per_symbol"] rows per kind, summaries cut to 40 words, every row with paper, page label
                  ("p.N" / "sec.N") and date.
  experts_themes  every expert stock call and every theme mention with paper / page label / date, next to the
                  engine's own rank, quality, momentum and algo signals (engine/news/themes.analyse). Theme stock
                  lists are cut to LIMITS["theme_stocks"] (best-ranked first). Evidence only (D18, D19).
  todays_list     the list (batch 6A, D38 / D40): BUY candidates + WATCH rows of the RANK MODEL only, each with its
                  news (cited items), "Checks passed" pills, the entry reference, the stop-loss rule, reasons with
                  source and date, and the blocking codes. Holdings are NOT here: SELL / TRIM / HOLD / WATCH for
                  Jay's own holdings is worked out in his browser only (website/assets/wealth_core.js holdingVerdict).

BUY candidates (batch 6A):
  QUANT  the watchlist row is decision BUY with a rank inside the buy band (every rank-model gate passed).
  The algo engine's BUY signals are NOT part of the list any more (review C1 #4, D38): they are research only and
  shown on the "Algo Lab - research only (not proven)" page. An algo EXIT of a strategy that passed its screen
  still keeps a stock out of BUY (decision 25, fail closed), and a holding Jay tagged with algo_strategy still gets
  its algo exit in the browser (decision 26).
Every trading day (BL-2; D195, Jay, 25 Dec 2026; replaces the weekly list of D40): a candidate that passes every rule of
today is a BUY row on EVERY list. weekly_check (pipeline_status.sources.engine_mode.weekly_check) now says only that the
paper portfolio buys on this close (S5, D165): its orders come from decision/rules.py, never from this list.
"New" (D195): buy[].is_new = the stock was not on the Buy list of the trading day before (previous_list below); no mark
at all on the first daily list or when that list is missing, and the page says so.
Buy means no "but" (D196, D198): a candidate that passes every rule but has one of the six points of
case_against.BUY_BLOCKERS (MOMENTUM_ONLY, NEGATIVE_NEWS, SECTOR_AGAINST, RESULTS_SOON, HIGH_VOLATILITY, STRETCHED) is a
WATCH row with those codes in blocked_by and every reason in not_good_enough. Every point that applied is read, not the
two lines of a row; a check that could not be made never blocks, it is named. The paper portfolio does not follow this
stricter rule, so such a row keeps its setup grade (the paper order carries it) and its paper_ledger_action.
Every candidate must pass the HARD RULES (HARD_RULES below; the validator re-checks them from the raw sections):
regime RISK_ON, not paused, no freshness.no_new_buys reason (stale data, STORE_INCOMPLETE, red-flag check
incomplete, ledger invalid, quality lists stale or missing), the liquidity screen, a normal-market series on the
latest bar (BE / BZ = SURVEILLANCE_SERIES), no red flag of either level, no price-gap / stale-price / data gate, no
demerger under review, and no algo EXIT signal (of a strategy that passed its screen) on the stock today. FAIL
CLOSED: a candidate that fails any of them is a WATCH row with its blocking codes, never BUY. News, expert calls and
themes NEVER lift a row into BUY. Order: by quant rank (1 = best), then symbol.

Checks passed (CHECKS_RULE; same function in website/assets/wealth_core.js checksPassed, shared vectors
website/data/test_vectors.json checks_passed and check_inputs): one pill per non-overlapping fact - Rank #N,
Regime (NIFTY 50 vs its 200-day EMA), Red flags (clear / SUSPECTED / CONFIRMED), Data (fresh / stale), Liquidity &
series, Live price guard (not checked until step L.2), Newspapers (read / partly read / not read today; negative news
on the stock is a warning), NSE filings (checked / not checked). Each pill is PASS, WARN, FAIL or NOT_CHECKED. A
pill never upgrades anything: bad news, a red flag or a failed check can only warn or block (a FAIL pill is always
also a hard rule, so a BUY row has none). "Newspapers: not read today" is its own pill, not a penalty on the others.
Expert calls are information only (news items). It replaces the batch 5 "confidence" label (review C1 #5).

Honest labels (audit BT-02, BT-03): the list carries the rank model's backtest verdict line, built from
engine/config/backtest_verdict.json (dated, sourced); no number is typed here.

Holdings (browser only; the Python functions at the end exist ONLY for the shared test vectors and are never
called by the pipeline): holding_verdict is SELL only for one of Jay's sell rules - a stop-loss (D22b), a CONFIRMED
red flag (D22c), a rank exit at the weekly check (D22a) - or a closed / exit algo signal on a position Jay marked
as an algo position; a weight above the trim level is TRIM (D22d), never SELL; everything in doubt is WATCH.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

from decision import calendar as cal  # noqa: E402  (10-6: the week's last session)
from decision import case_against  # noqa: E402  (DH-1, G145)
from scoring import NO_SCORE  # noqa: E402  (Batch 7)
from decision import sector_trend  # noqa: E402  (DH-3, G166)
from decision import newsfeed  # noqa: E402  (P9-12: the word behind a futures idea)
from decision import setup_grade  # noqa: E402  (DH-4, G167)
from news import feeds as news_feeds  # noqa: E402  (LA09-3: the hours that no headline read reached)
from decision.newsfeed import PAGE_LABEL_PATTERN  # noqa: E402  (G113 display, MG-1)

ENGINE = Path(__file__).resolve().parents[1]
VERDICT_FILE = ENGINE / "config" / "backtest_verdict.json"

LIMITS = {"per_symbol": 6, "theme_stocks": 12, "experts": 150, "themes": 60, "words": 40,
          "row_news_items": 4, "row_themes": 3}
NEWS_STATES = ("POSITIVE", "NEGATIVE", "NEUTRAL", "MISSING")
BUY_CALLS = ("BUY", "ACCUMULATE")
SELL_CALLS = ("SELL", "REDUCE")


def is_sell_call(c: dict) -> bool:
    """A negative expert call: SELL / REDUCE, or an AVOID (it has no call code of its own, but the scorecard counts it
    as -1; audit 02-11: the list called it neutral)."""
    return c.get("call") in SELL_CALLS or c.get("action") == "AVOID"


LIQUIDITY_GATES = ("LIQUIDITY_BOTTOM_10PCT", "BELOW_TRADING_LIMIT", "LIQUIDITY_DATA_MISSING")
DATA_GATES = ("PRICE_GAPS_IN_LOOKBACK", "STALE_PRICES", "PRICE_SOURCE_FAILED", "CORPORATE_ACTIONS_UNVERIFIED",
              "LENDER_TYPE_UNRESOLVED", "QUALITY_LISTS_STALE", "QUALITY_LISTS_MISSING", *NO_SCORE["own_score"], "UNIVERSE_TOO_SMALL",
              "COMPLETENESS_GATE", "PLEDGE_GATE", "SECTOR_MODEL_MISSING", "PEER_GROUP_TOO_SMALL", "CA_RESIDUAL_REVIEW")
# Data gates that mean the stock's own price data is stale or incomplete (the DATA pill). CA_RESIDUAL_REVIEW
# (G034, B2-3): a corporate-action residual above 12% inside the lookback - the series is not trusted (DATA = FAIL).
STALE_DATA_GATES = ("STALE_PRICES", "PRICE_SOURCE_FAILED", "PRICE_GAPS_IN_LOOKBACK", "CORPORATE_ACTIONS_UNVERIFIED",
                    "CA_RESIDUAL_REVIEW")
# 6A.7: a latest bar in one of these NSE series = surveillance (BE = trade-to-trade, BZ = the Z group): no BUY.
SURVEILLANCE_SERIES = ("BE", "BZ")
# Decision 25 (audit batch 5, kept in batch 6A): an algo EXIT ("avoid") signal of a strategy that passed its screen
# (status ACTIVE) on the stock today keeps it out of BUY, whatever its rank says.
BLOCK_ON_ACTIVE_ALGO_EXIT = True
# a cited news reason needs one of the engine's page labels (OPS-08; G113 adds 'p.12 (printed)', MG-1)
PAGE_LABEL_RE = re.compile(PAGE_LABEL_PATTERN)
LIVE_PRICE_NOTE = "Signals use the close of {close}; prices have moved since - check the live price before ordering."
# The user-facing name of the algo status ACTIVE (decision 4, batch 6A.3). The value in latest.json stays "ACTIVE"
# (schema 2.1 enum, algo.strategies[].status); every page and text shows this label instead.
PASSED_SCREEN = "Passed screen (not proven)"

# ---------------------------------------------------------------- checks passed (review C1 #5, batch 6A.4)
CHECK_IDS = ("RANK", "REGIME", "RED_FLAGS", "DATA", "LIQUIDITY_SERIES", "LIVE_PRICE", "NEWSPAPERS", "NSE_FILINGS")
CHECK_STATES = ("PASS", "WARN", "FAIL", "NOT_CHECKED")
CHECKS_RULE = (
    "Checks passed: one pill per fact, none counted twice. RANK = the quant rank (PASS inside the buy band, WARN up "
    "to the hold rank, FAIL worse than the hold rank, NOT_CHECKED when not ranked). REGIME = NIFTY 50 against its "
    "200-day EMA (PASS above, FAIL below, NOT_CHECKED when unknown). RED_FLAGS = PASS none found (\"clear\" only "
    "when the NSE filings were checked in full today), WARN SUSPECTED, FAIL "
    "CONFIRMED, NOT_CHECKED when the red-flag check was incomplete or SEBI, RBI or IBBI was not read (named). DATA = the stock's price data (PASS fresh, FAIL "
    "stale or incomplete). LIQUIDITY_SERIES = the liquidity screen and the series of the latest bar (FAIL for the "
    "bottom 10% by traded value or series BE / BZ, NOT_CHECKED when the liquidity data is missing). LIVE_PRICE = "
    "the live-price guard of the morning run in market hours, BUY rows only (PASS inside the limits, FAIL moved too far "
    "since the previous close: the row is WATCH with PRICE_MOVED_TOO_FAR; NOT_CHECKED when no live quote was taken or "
    "it failed: check the live price yourself). NEWSPAPERS = PASS read today, "
    "WARN partly read today or negative news on the stock, NOT_CHECKED not read today. NSE_FILINGS = PASS checked "
    "today, WARN partly checked (the feeds that failed or were cut are named, e.g. the pledge or results feed), NOT_CHECKED otherwise. A pill only informs, warns or blocks: nothing upgrades a row, and every FAIL pill "
    "is also a hard rule, so a BUY row has none. Expert calls are information only (D18).")
WEEKLY_CHECK_RULE = (
    "The Buy list is made every trading day (D195). Only the paper portfolio still buys once a week, at the weekly check "
    "(S5, D165): on the lists whose signal close is the week's last session. Of these the site shows the first morning "
    "list after the week's last close, normally Monday's (D62). weekly_check says whether this list is one of them.")
NOT_GOOD_ENOUGH_RULE = (
    "Buy means no 'but' (D196): a stock that passes every hard rule but has one of six points against it - results or a "
    "board meeting on the day of the close or within 5 sessions after it, price stretched, high volatility, negative news, falling sector, in no NSE quality "
    "list (with our own quality score: weaker company figures than half of the stocks) - is not a BUY. It is under WATCH as not good enough, with every reason (not_good_enough). A check that could "
    "not be made does not block; it is named. The paper portfolio does not follow this stricter rule.")
ORDER_RULE = "BUY rows by quant rank (1 = best), then symbol A-Z. WATCH rows by rank, unranked last, then symbol."
HARD_RULES = [
    "REGIME: the NIFTY 50 regime must be RISK_ON (AD11); UNKNOWN or RISK_OFF = no new buys.",
    "PAUSED: kill switch off (D26, S6).",
    "NO_NEW_BUYS: no freshness.no_new_buys reason - stale data, STORE_INCOMPLETE (price store under coverage), "
    "red-flag check incomplete, ledger invalid, quality lists or company figures stale or missing (D26, S3, S7, audit CODE-01).",
    "LIQUIDITY: the stock passed the liquidity screen (D12).",
    "SERIES: the latest bar is not in a surveillance series BE (trade-to-trade) or BZ (SURVEILLANCE_SERIES, batch 6A.7).",
    "RED_FLAG: no SUSPECTED or CONFIRMED red flag on the stock (D20).",
    "DATA: no price-gap (S4), stale-price, corporate-action or other data gate; no missing model input.",
    "DEMERGER: no unadjusted demerger under review (S12).",
    "UNIVERSE: on the list of companies this model follows; where that is the Nifty 500, also still in the last list read from NSE Indices (G141, "
    "UNIVERSE_REMOVED_PENDING_REVIEW until the reviewed universe file is merged).",
    "ALGO_EXIT: no algo EXIT signal of a strategy that passed its screen on the stock today (decision 25).",
    "NOT_GOOD_ENOUGH: none of the six points that take a Buy away - results or a board meeting on the day of the close or within 5 sessions after it, price "
    "stretched, high volatility, negative news, falling sector, in no NSE quality list (with our own quality score: weaker company figures than half of the stocks) (D196). A check that could not be "
    "made does not block; it is named (D198).",
]
BLOCK_TEXT = {
    "PAUSED": "the kill switch is on (hold, no new buys)",
    "STALE_DATA": "the price data is stale",
    "STORE_INCOMPLETE": "the price store is not complete for the data date",
    "RED_FLAG_CHECK_INCOMPLETE": "the red-flag check is incomplete (no official source answered and no paper was read)",
    "LEDGER_INVALID": "the paper ledger failed its check",
    "QUALITY_LISTS_STALE": "the NSE quality lists are stale",
    "QUALITY_LISTS_MISSING": "the NSE quality lists are missing",
    "QUALITY_FIGURES_MISSING": "the yearly company figures behind the quality score are missing",
    "REGIME_RISK_OFF": "the NIFTY 50 is below its 200-day EMA (RISK_OFF)",
    "REGIME_UNKNOWN": "the NIFTY 50 regime is UNKNOWN",
    "UNIVERSE_TOO_SMALL": "too few stocks could be ranked",
    "NO_NEW_BUYS": "the engine says no new buys",
    # audit 02-13: two reasons the pipeline writes had no plain words
    "STORE_NOT_VERIFIED": "no verified copy of the price store was available",
    "SESSION_MISMATCH": "NSE's trading days and our holiday list do not agree on this date",
}


# ---------------------------------------------------------------- small helpers
def _words(s, n=LIMITS["words"]):
    if not s:
        return None
    return " ".join(str(s).split()[:n])


def _num(x):
    # audit 02-3: NaN / Infinity is no number (a NaN live price used to PASS the guard: every comparison is false)
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _fmt(x, d=2):
    return "n/a" if _num(x) is None else f"{x:,.{d}f}"


def _uniq(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def letters_hash(hex_digest: str) -> str:
    """A hex sha256 as it is published: "sha256:" + the letters a-p for the 16 hex digits (see canonical_hash; G401)."""
    return "sha256:" + "".join(chr(97 + int(c, 16)) for c in hex_digest)


def canonical_hash(obj) -> str:
    """sha256 of the canonical JSON, written with the letters a-p for the 16 hex digits (0 -> a ... f -> p), so the
    privacy validator's long-digit-run check can never mistake it for an account number."""
    h = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                       .encode("ascii")).hexdigest()
    return letters_hash(h)


# ---------------------------------------------------------------- honest labels (audit BT-02, BT-03)
def load_verdict(path=VERDICT_FILE) -> dict | None:
    """engine/config/backtest_verdict.json, or None when it is missing or unreadable (then the list says the
    verdict is not available; a number is never typed in its place)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == "backtest-verdict-1.0" else None


def _random_entries(algo: dict | None) -> str:
    """LA05-12: how often random entries pass the screen of the BUY strategies that pass it today, from this list's own algo part
    (the weekly test writes it); "" when no strategy passes or the statistics do not have the figure."""
    rows = [(s["evidence"]["placebo_pass_share_pct"], s["evidence"].get("placebo_runs")) for s in (algo or {}).get("strategies") or []
            if s.get("side") == "BUY" and s.get("status") == "ACTIVE" and _num((s.get("evidence") or {}).get("placebo_pass_share_pct")) is not None]
    if not rows:
        return ""
    lo, hi, runs = min(r[0] for r in rows), max(r[0] for r in rows), min(r[1] or 0 for r in rows)
    share = f"{lo:g}%" if lo == hi else f"{lo:g} to {hi:g}%"
    return (f" Random entries passed the screen of today's {'strategy' if len(rows) == 1 else 'strategies'} in {share} of {runs} runs "
            f"(test to {((algo or {}).get('stats_window') or {}).get('to')}).")


def honesty_block(verdict: dict | None, algo_part: dict | None = None) -> dict:
    """The sentences Today's list shows where it explains itself. Built only from the verdict file's fields and, for the random
    entries, from the list's own algo part."""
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
                + (f" {m['rules_note']}" if m.get("rules_note") else "")                                        # P4-1
                + (f" Independent audit: {m['audit']}." if m.get("audit") else "")
                + (f" {m['reading']}" if m.get("reading") else "")
                + (f" {m['use']}" if m.get("use") else ""))
        model = {"available": True, "source": f"{src} <- {m['report']} ({m.get('report_location') or 'backtest-log'})",
                 "asof": m["window_to"], "verdict": m["verdict"], "failed_criteria": list(m["failed_criteria"]),
                 "line": line}
    if not isinstance(a, dict) or not a.get("label_note"):
        algo = {"available": False, "source": src,
                "line": f"'{PASSED_SCREEN}' means the strategy passed the activation screen on the backtest window "
                        "after costs. It is not proof of an edge. Algo signals are research only (Algo Lab page) and "
                        "are not part of Today's list."}
    else:
        algo = {"available": True, "source": a.get("source") or src,
                "line": a["label_note"] + _random_entries(algo_part) + " Algo signals are research only (Algo Lab page) and are not part "
                                                  "of Today's list."}
    return {"rank_model": model, "algo": algo,
            "checks": "The checks are facts about the stock and the data on the signal close - not a probability of "
                      "profit and not a forecast. A pill can only warn or block; nothing upgrades a row."}


# ---------------------------------------------------------------- news status (W9: MISSING, never "no news")
def _paper_state(st) -> str:
    """READ / PARTIAL as the reader says; everything else (FAILED, NOT_RUN, MISSING, AMBIGUOUS) is not read."""
    return st if st in ("READ", "PARTIAL") else "MISSING"


def news_status(newspapers: dict | None, facts_doc: dict | None, filings: dict | None, official: dict | None,
                feeds: dict | None = None, lookback: dict | None = None) -> dict:
    """READ / PARTIAL / MISSING per source for the edition (fault 9, fault 10).

    newspapers: latest.json newspapers section (FE, ET, Mint, BS); facts_doc: the edition's facts file (extra
    sources MAG1..MAG9) or None when the reader did not publish; filings: pipeline_status
    red_flags_nse_filings_facts; official: red_flags_official; feeds: news_feeds; lookback: red_flags_lookback.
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
    ffailed = [str(x) for x in f.get("failed_feeds") or []] if fstate == "PARTIAL" else []
    fcut = [str(x) for x in f.get("truncated_feeds") or []] if fstate in ("OK", "PARTIAL") else []        # G138
    # who read them (redfeed.filings_status source): the GitHub runner or, until 23 Dec 2026, the 09:30 reader task
    fsrc = re.sub(r"^(branch filings-facts) \((.*)\)$", r"\1, \2", str(f.get("source") or "branch filings-facts"))
    rows.append({"source": "NSE_FILINGS", "name": f"NSE filings ({fsrc})",
                 "kind": "filings", "status": "READ" if fstate == "OK" and not fcut else "PARTIAL" if fstate in ("OK", "PARTIAL") else "MISSING",
                 "reader_status": fstate, "pages_read": None, "pages_total": None})
    o = official or {}
    ofailed = official_not_read(o)               # audit 02-5: one answering feed is not "READ" for the other two
    rows.append({"source": "OFFICIAL_RED_FLAGS", "name": "SEBI / RBI / IBBI feeds", "kind": "official",
                 "status": ("PARTIAL" if ofailed else "READ") if o.get("status") == "ok" else "MISSING",
                 "reader_status": o.get("status"),
                 "pages_read": None, "pages_total": None})
    if feeds is not None:
        rows.append({"source": "HEADLINES", "name": "Daily headline feeds (titles and links only)", "kind": "headlines",
                     "status": "MISSING" if feeds.get("status") != "ok" else "PARTIAL" if feeds.get("not_read") else "READ",
                     "reader_status": feeds.get("status"), "pages_read": None, "pages_total": None})
    reader_published = facts_doc is not None
    failed = [r["source"] + " " + str(r["reader_status"]) for r in rows
              if r["kind"] in ("paper", "magazine") and r["status"] == "MISSING"]
    tail = (" Today's list uses the quant rank only; every row shows the pill 'Newspapers: not read today' "
            "(news could not be checked).")
    if overall == "READ":
        note = f"Every paper and magazine of the {edition} edition was read."
    elif overall == "PARTIAL":
        note = (f"News is PARTIAL for the {edition} edition: some papers or pages were not read"
                + (" (" + ", ".join(failed) + ")" if failed else "") + "; news evidence is incomplete.")
    elif not reader_published:
        note = (f"News MISSING: no newspaper facts were published for the {edition} edition (the newspaper reader did "
                "not run, failed or was late)." + tail)
    else:
        note = (f"News MISSING: the reader published for the {edition} edition but no paper could be read"
                + (" (" + ", ".join(failed) + ")" if failed else "") + "." + tail)
    if fstate == "PARTIAL":
        note += f" NSE filings partly checked today: {filings_failed_text(ffailed)} failed."
    elif fstate != "OK":
        note += (" NSE filing facts are from an earlier day." if fstate == "STALE"
                 else " NSE filing facts are MISSING today.")
    if fstate in ("OK", "PARTIAL") and f.get("note"):       # G349: a later try failed, the read before it stands; G138: a cut feed
        note += " " + str(f["note"])
    if ofailed:
        note += f" Official red-flag feeds not read today: {', '.join(ofailed)}."
    gaps = (feeds or {}).get("not_read") or []                       # last audit 1 (LA09-3)
    if gaps:
        note += f" Headlines not read: {news_feeds.gaps_text(gaps)}."
    unread = [str(x) for x in (lookback or {}).get("unread") or []]  # last audit 1 (LA03-1)
    if unread:
        note += f" Stored news that cannot be read, its red flags are missing: {'; '.join(unread)}."
    return {"overall": overall, "layer": "OK", "edition": edition, "sources": rows,
            "reader_published": reader_published, "filings_published": fstate in ("OK", "PARTIAL"),
            "filings_state": fstate, "filings_failed_feeds": ffailed, "filings_truncated_feeds": fcut,
            "official_failed_feeds": ofailed, "lookback_unread": unread,
            "claude_free": (not reader_published) and fstate not in ("OK", "PARTIAL"), "note": note}


def official_not_read(o: dict | None) -> list[str]:
    """Audit 02-5: the official red-flag feeds (SEBI, RBI, IBBI) that were not read in this run, from pipeline_status
    red_flags_official: its failed_feeds; every one when the entry is missing or no source answered."""
    o = o or {}
    named = [str(x) for x in o.get("failed_feeds") or []]
    return named if o.get("status") == "ok" else named or ["SEBI", "RBI", "IBBI"]


FILINGS_CUT = " cut (more items than the tool reads)"          # G138; the same words in wealth_core.js


def filings_failed_text(failed) -> str:
    """'Financial Results, Reason For Encumbrance' (the same words as wealth_core.filingsFailedText)."""
    names = [str(x) for x in failed or [] if str(x).strip()]
    return ", ".join(names) if names else "some feeds"


def news_effective(news: dict) -> str:
    """The news state the rows use: MISSING when no paper or magazine was read OR the news layer failed."""
    return "MISSING" if (news.get("layer") == "FAILED" or news.get("overall") not in ("READ", "PARTIAL")) \
        else news["overall"]


# ---------------------------------------------------------------- W6 sections (compact)
def _pp(src: dict) -> dict:
    """G262: {"printed_page": N} when a news source line carries the paper's own printed page (a whole number >= 1,
    set upstream from the Gemini reader's folio), else {} - a line without one is copied exactly as before. Placed
    right after page_label; `page` / page_label stay what sorting, citing and matching use."""
    pp = src.get("printed_page") if isinstance(src, dict) else None
    return {"printed_page": pp} if isinstance(pp, int) and not isinstance(pp, bool) and pp >= 1 else {}


def _compact_call(c: dict) -> dict:
    sc = c.get("scorecard") or None
    return {"id": c.get("id"), "action": c.get("action"), "call": c.get("call"), "expert": c.get("expert"),
            "firm": c.get("firm"), "source_id": c.get("source_id"),
            "target": _num(c.get("target")), "stop_loss": _num(c.get("stop_loss")),
            "paper": c.get("paper"), "paper_name": c.get("paper_name"),
            "page": c.get("page"), "page_label": c.get("page_label"), **_pp(c), "date": c.get("date"),
            "summary": _words(c.get("summary")),
            **({"price_status": "UNVERIFIED"} if c.get("price_status") == "UNVERIFIED" else {}),
            **({"call_type": newsfeed.FUTURES} if c.get("call_type") == newsfeed.FUTURES else {}),
            "scorecard": ({k: sc.get(k) for k in ("calls_total", "calls_resolved", "hit_rate_shrunk_pct",
                                                  "avg_excess_return_pct", "eligible_for_weight") if k in sc}
                          if sc else None)}


def _news_cut(rows: list, n: int) -> list:
    """audit #3 A5: at most n company-news rows, in the order they came; when some must go, a cited NEGATIVE one goes last:
    it takes the Buy away (D196), and the label of the row counts it too."""
    if len(rows) <= n:
        return list(rows)
    bad = [i for i, x in enumerate(rows) if x.get("polarity") == "NEGATIVE" and x.get("paper") and x.get("date")]
    keep = set((bad + [i for i in range(len(rows)) if i not in set(bad)])[:n])
    return [x for i, x in enumerate(rows) if i in keep]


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
                              "page": x.get("page"), "page_label": x.get("page_label"), **_pp(x),
                              "date": x.get("date"),
                              "summary": _words(x.get("summary"))}
                             for x in _news_cut(r.get("company_news") or [], n)],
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
                           "algo": [f"{a.get('strategy')} {a.get('side')} "
                                    + (PASSED_SCREEN if a.get("status") == "ACTIVE" else "information only"
                                       if a.get("status") == "INFORMATION_ONLY" else str(a.get("status")))
                                    + " (research only)" for a in g.get("algo") or []]})
        experts.append(row)
    themes = []
    all_themes = analysis.get("themes") or []
    for t in all_themes[:LIMITS["themes"]]:
        stocks = sorted(t.get("stocks") or [], key=_theme_stock_key)
        themes.append({"theme": t.get("theme"), "label": t.get("label"), "group": t.get("group"),
                       "direction": t.get("direction"), "kind": t.get("kind"), "subject_text": t.get("subject_text"),
                       "paper": t.get("paper"), "paper_name": t.get("paper_name"), "page": t.get("page"),
                       "page_label": t.get("page_label"), **_pp(t), "date": t.get("date"),
                       "summary": _words(t.get("summary")),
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
                                                    "page_label": t.get("page_label"), **_pp(t),
                                                    "date": t.get("date"), "match": s.get("match")})
    return out


# ---------------------------------------------------------------- news per stock (shared vectors)
def news_score(news_row: dict | None) -> dict:
    """The parts of the news score. A positive expert call counts only when its source has earned rank weight in
    the scorecard (D18); a negative call always counts (fail closed). POSITIVE / NEGATIVE / NEUTRAL company news."""
    r = news_row or {}
    calls = r.get("expert_calls") or []
    bal = r.get("news_balance") or {}
    buys = sum(1 for c in calls if c.get("call") in BUY_CALLS
               and (c.get("scorecard") or {}).get("eligible_for_weight") is True)
    buys_shown = sum(1 for c in calls if c.get("call") in BUY_CALLS)
    sells = sum(1 for c in calls if is_sell_call(c))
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


# ---------------------------------------------------------------- checks passed (shared vectors; 6A.4)
def _pill(cid: str, state: str, text: str) -> dict:
    return {"id": cid, "state": state, "text": text}


def checks_passed(inp: dict) -> dict:
    """The "Checks passed" pills (CHECKS_RULE) from flat inputs - the same function as wealth_core.checksPassed:

    rank / top_n / hold_rank (int or None); regime RISK_ON | RISK_OFF | UNKNOWN | None; red_flag None | SUSPECTED |
    CONFIRMED; red_flag_check_complete bool; official_failed (only when some: the official feeds not read, 02-5); lookback_unread (only when some: stored days that cannot be read, LA03-1); data FRESH | STALE | MISSING (not in the watchlist); liquidity OK | BOTTOM_10PCT | BELOW_LIMIT | MISSING | None;
    series None | BE | BZ (a surveillance series of the latest bar); live_price PASS | FAIL | NOT_CHECKED with
    live_why (the guard's own words, or None = no live quote was asked for: the old default text); newspapers READ |
    PARTIAL | MISSING; news POSITIVE | NEGATIVE | NEUTRAL | MISSING; filings OK | PARTIAL | STALE | FAILED | MISSING
    with filings_failed (the failed feed names when PARTIAL, AUD-A-01; else None) and filings_truncated (only when some:
    the feeds cut at the item cap, G138).
    -> {"pills": [{id, state, text}] in CHECK_IDS order, "passed": n PASS, "total": 8, "failed": [ids],
        "warned": [ids], "not_checked": [ids]}. A pill never upgrades anything (CHECKS_RULE)."""
    i = inp or {}
    out = []
    rank, top_n, hold = _int(i.get("rank")), _int(i.get("top_n")), _int(i.get("hold_rank"))
    if rank is None:
        out.append(_pill("RANK", "NOT_CHECKED", "Not ranked"))
    elif top_n is not None and rank <= top_n:
        out.append(_pill("RANK", "PASS", f"Rank #{rank} (buy band: top {top_n})"))
    elif hold is not None and rank <= hold:
        out.append(_pill("RANK", "WARN", f"Rank #{rank} (hold zone, up to {hold})"))
    else:
        out.append(_pill("RANK", "FAIL", f"Rank #{rank}" + (f" (worse than the hold rank {hold})" if hold else "")))
    reg = i.get("regime")
    out.append(_pill("REGIME", "PASS", "Regime: NIFTY 50 above its 200-day EMA") if reg == "RISK_ON" else
               _pill("REGIME", "FAIL", "Regime: NIFTY 50 below its 200-day EMA") if reg == "RISK_OFF" else
               _pill("REGIME", "NOT_CHECKED", "Regime: unknown"))
    rf = i.get("red_flag")
    if rf == "CONFIRMED":
        out.append(_pill("RED_FLAGS", "FAIL", "Red flags: CONFIRMED"))
    elif rf == "SUSPECTED":
        out.append(_pill("RED_FLAGS", "WARN", "Red flags: SUSPECTED"))
    elif i.get("red_flag_check_complete") is False:
        out.append(_pill("RED_FLAGS", "NOT_CHECKED", "Red flags: check incomplete"))
    elif i.get("official_failed"):         # audit 02-5: never "clear" (nor PASS) with an official feed not read
        out.append(_pill("RED_FLAGS", "NOT_CHECKED", "Red flags: none found, but not checked today at "
                         + ", ".join(str(x) for x in i["official_failed"])))
    elif i.get("lookback_unread"):         # last audit 1 (LA03-1): a stored day that cannot be read was not looked at
        out.append(_pill("RED_FLAGS", "NOT_CHECKED", "Red flags: none found, but stored news cannot be read: "
                         + "; ".join(str(x) for x in i["lookback_unread"])))
    elif i.get("filings") == "OK" and not i.get("filings_truncated"):
        out.append(_pill("RED_FLAGS", "PASS", "Red flags: clear"))
    else:       # AUD-A-01: never "clear" for a check that could not run (the NSE_FILINGS pill carries the state)
        out.append(_pill("RED_FLAGS", "PASS", "Red flags: none found" + (
            " (NSE filings partly checked)" if i.get("filings") in ("OK", "PARTIAL") else " (NSE filings not checked today)")))
    out.append(_pill("DATA", "PASS", "Data: fresh") if i.get("data") == "FRESH" else
               _pill("DATA", "NOT_CHECKED", "Data: not in the engine's data") if i.get("data") == "MISSING" else
               _pill("DATA", "FAIL", "Data: stale or incomplete"))
    ser, liq = i.get("series"), i.get("liquidity")
    if ser in SURVEILLANCE_SERIES:
        out.append(_pill("LIQUIDITY_SERIES", "FAIL", f"Liquidity & series: series {ser} (surveillance)"))
    elif liq == "BOTTOM_10PCT":
        out.append(_pill("LIQUIDITY_SERIES", "FAIL", "Liquidity & series: bottom 10% by traded value"))
    elif liq == "BELOW_LIMIT":
        out.append(_pill("LIQUIDITY_SERIES", "FAIL", "Liquidity & series: below the daily trading limit"))
    elif liq == "OK":
        out.append(_pill("LIQUIDITY_SERIES", "PASS", "Liquidity & series: OK"))
    else:
        out.append(_pill("LIQUIDITY_SERIES", "NOT_CHECKED", "Liquidity & series: not checked"))
    lp, lw = i.get("live_price"), i.get("live_why")
    if lp == "PASS" and lw:
        out.append(_pill("LIVE_PRICE", "PASS", "Live price guard: " + lw))
    elif lp == "FAIL" and lw:
        out.append(_pill("LIVE_PRICE", "FAIL", "Live price guard: " + lw + " - moved too far, WATCH"))
    elif lw:
        out.append(_pill("LIVE_PRICE", "NOT_CHECKED", "Live price guard: price not checked (" + lw + ")"))
    else:
        out.append(_pill("LIVE_PRICE", "NOT_CHECKED", "Live price guard: not checked - check the live price yourself"))
    papers, news = i.get("newspapers"), i.get("news")
    if papers not in ("READ", "PARTIAL"):
        out.append(_pill("NEWSPAPERS", "NOT_CHECKED", "Newspapers: not read today"))
    elif news == "NEGATIVE":
        out.append(_pill("NEWSPAPERS", "WARN", "Newspapers: " + ("read" if papers == "READ" else "partly read")
                         + " today - negative news on this stock"))
    elif papers == "READ":
        out.append(_pill("NEWSPAPERS", "PASS", "Newspapers: read today"))
    else:
        out.append(_pill("NEWSPAPERS", "WARN", "Newspapers: partly read today"))
    fil, cut = i.get("filings"), [str(x) for x in i.get("filings_truncated") or []]
    cut_text = ", ".join(cut) + FILINGS_CUT if cut else ""
    out.append(_pill("NSE_FILINGS", "PASS", "NSE filings: checked today") if fil == "OK" and not cut else
               _pill("NSE_FILINGS", "WARN", "NSE filings partly checked: " + cut_text) if fil == "OK" else
               _pill("NSE_FILINGS", "WARN", "NSE filings partly checked: " + filings_failed_text(i.get("filings_failed"))
                     + " failed" + ("; " + cut_text if cut else "")) if fil == "PARTIAL" else
               _pill("NSE_FILINGS", "NOT_CHECKED", "NSE filings: not checked today"
                     + (" (facts from an earlier day)" if fil == "STALE" else "")))
    by = {"PASS": [], "WARN": [], "FAIL": [], "NOT_CHECKED": []}
    for x in out:
        by[x["state"]].append(x["id"])
    return {"pills": out, "passed": len(by["PASS"]), "total": len(out), "failed": by["FAIL"], "warned": by["WARN"],
            "not_checked": by["NOT_CHECKED"]}


def series_of(row: dict | None) -> str | None:
    """The surveillance series of the stock's latest bar from its watchlist flags ('SURVEILLANCE_SERIES BE'), or
    None (a normal-market series, or not known)."""
    for f in (row or {}).get("flags") or []:
        parts = str(f).split()
        if parts and parts[0] == "SURVEILLANCE_SERIES" and len(parts) > 1 and parts[1] in SURVEILLANCE_SERIES:
            return parts[1]
    if "SURVEILLANCE_SERIES" in [str(r) for r in (row or {}).get("reasons") or []]:
        return "BE"                                     # the code without its flag: treated as the stricter case
    return None


def outside_series(doc: dict, sym: str) -> str | None:
    """AS-64: BE / BZ of a symbol outside the store, from latest.json surveillance_series (NR-3); None = not on the list."""
    return next((x["series"] for x in doc.get("surveillance_series") or [] if isinstance(x, dict) and x.get("symbol") == sym
                 and x.get("series") in SURVEILLANCE_SERIES), None)


def check_inputs(doc: dict, sym: str, news: dict | None) -> dict:
    """The flat inputs of checks_passed for one symbol, from the public sections of latest.json only (the same rule
    as wealth_core.checkInputs; vectors check_inputs). news = todays_list.news_status (None = no list: MISSING)."""
    rows = {w.get("symbol"): w for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    w = rows.get(sym)
    model = doc.get("model") or {}
    fr = doc.get("freshness") or {}
    reasons = [str(r) for r in (w or {}).get("reasons") or []]
    lvl = red_flag_levels(doc.get("red_flags") or []).get(sym)
    if lvl is None and w is not None and (any(str(f).startswith("ADVERSE_EVENT:") for f in w.get("flags") or [])
                                          or (w.get("triage_inputs") or {}).get("red_flags")
                                          or "NEWS_VETO_REVIEW_REQUIRED" in reasons):
        lvl = "SUSPECTED"
    stale = fr.get("is_stale") is True or bool(store_block(doc)) or "STORE_INCOMPLETE" in (fr.get("no_new_buys_reasons") or []) \
        or any(r in STALE_DATA_GATES for r in reasons)
    liq = None if w is None else "BOTTOM_10PCT" if "LIQUIDITY_BOTTOM_10PCT" in reasons else \
        "BELOW_LIMIT" if "BELOW_TRADING_LIMIT" in reasons else "MISSING" if "LIQUIDITY_DATA_MISSING" in reasons else "OK"
    n = news or {}
    papers = news_effective(n) if n else "MISSING"
    sn = ((doc.get("stock_news") or {}).get("symbols") or {}).get(sym)
    lq = live_quote_of(doc, sym)
    return {"rank": _int((w or {}).get("rank")), "top_n": _int(model.get("top_n")), "hold_rank": _int(model.get("hold_rank")),
            "regime": (doc.get("regime") or {}).get("state"), "red_flag": lvl,
            "red_flag_check_complete": "RED_FLAG_CHECK_INCOMPLETE" not in (fr.get("no_new_buys_reasons") or []),
            "data": "MISSING" if w is None else "STALE" if stale else "FRESH", "liquidity": liq,
            "series": series_of(w) if w is not None else outside_series(doc, sym),
            "live_price": lq["state"] if lq else "NOT_CHECKED", "live_why": lq["why"] if lq else None,
            "newspapers": papers, "news": news_signal(sn, papers),
            "filings": n.get("filings_state") or "MISSING",
            "filings_failed": ([str(x) for x in n.get("filings_failed_feeds") or []] or None)
            if n.get("filings_state") == "PARTIAL" else None,
            **({"filings_truncated": [str(x) for x in n["filings_truncated_feeds"]]} if n.get("filings_truncated_feeds") else {}),
            **({"official_failed": [str(x) for x in n["official_failed_feeds"]]} if n.get("official_failed_feeds") else {}),
            **({"lookback_unread": [str(x) for x in n["lookback_unread"]]} if n.get("lookback_unread") else {})}


# ---------------------------------------------------------------- live-price guard (batch B3, step L.2)
LIVE_GUARD_STATES = ("PASS", "FAIL", "NOT_CHECKED")
LIVE_GUARD_STATUS = ("CHECKED", "PARTIAL", "NOT_CHECKED", "NOT_APPLICABLE")
PRICE_MOVED_CODE = "PRICE_MOVED_TOO_FAR"
LIVE_GUARD_SOURCE = ("NSE cm-market MCP https://mcp.nseindia.in/cmmkt/mcp (the morning live_prices snapshot, "
                     "cm_get_equity_stocks; else cm_get_stock_quote)")
LIVE_GUARD_RULE = (
    "Live-price guard (step L.2, thresholds are judgement, engine/config/live_guard.json): when the morning run "
    "publishes during market hours, or about 5 minutes after the open for a list from before it, each BUY row's live "
    "quote is taken from the NSE cm-market MCP. intraday move = "
    "live / previous close - 1. A move of +up_move_pct or more, -down_move_pct or less, or a live price within "
    "near_upper_band_pct of the upper price band (only when the quote carries a band) makes the row WATCH with "
    "PRICE_MOVED_TOO_FAR. So does a previous close in the quote more than 1% away from the close this list is built "
    "on (a split, bonus or other price change: the row's close, stop reference and lows are then on another scale). A failed, late or stale quote leaves the LIVE_PRICE pill NOT_CHECKED (price not checked) "
    "and blocks nothing: check the live price yourself.")


MARKET_OPEN, MARKET_CLOSE = "09:15", "15:30"


def made_before_session(t: dict) -> bool:
    """Was the list finished before 09:15 IST of the day it is for? Asked of its time, never of valid_reason (audit 1, P12-5):
    a list of 08:40 on an older close has the reason AFTER_CLOSE and no live prices either."""
    import datetime as _dt
    try:
        made = _dt.datetime.fromisoformat(str(t.get("published_ist")))
        return made < _dt.datetime.fromisoformat(f"{t.get('valid_from')}T{MARKET_OPEN}:00+05:30")
    except (TypeError, ValueError):              # no time, or one without an offset: not known
        return False


def prices_checkable(t: dict, checked_ist) -> bool:
    """May this list carry live prices taken at checked_ist? Yes for a list published in market hours, and (audit 1, P2-6)
    for a list from before the open once the market of its own day is open. Pure: the validator asks the same question."""
    import datetime as _dt
    if not isinstance(t, dict):
        return False
    if t.get("valid_reason") == "MARKET_HOURS":
        return True
    try:
        now = _dt.datetime.fromisoformat(str(checked_ist))
    except ValueError:
        return False
    if now.tzinfo is None or not made_before_session(t):
        return False
    now = now.astimezone(_dt.timezone(_dt.timedelta(hours=5, minutes=30)))
    return now.date().isoformat() == t.get("valid_from") and MARKET_OPEN <= f"{now:%H:%M}" <= MARKET_CLOSE


BASIS_TOLERANCE_PCT = 1.0       # audit 02-4: quote previous close against the list's own signal close


def guard_config_view(cfg: dict) -> dict:
    """The part of live_guard.json that latest.json carries (the validator re-derives every quote from it)."""
    c = cfg or {}
    return {k: c.get(k) for k in ("basis", "as_of", "review_by", "up_move_pct", "down_move_pct",
                                  "near_upper_band_pct", "max_quote_age_s")}


def _parse_quote_ts(s):
    """NSE quote time 'YYYY-MM-DD HH:MM:SS' (IST, as cm_get_stock_quote gives it) -> aware datetime or None."""
    import datetime as _dt
    if not isinstance(s, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S"):
        try:
            return _dt.datetime.strptime(s.strip(), fmt).replace(tzinfo=_dt.timezone(_dt.timedelta(hours=5, minutes=30)))
        except ValueError:
            continue
    return None


def quote_fresh(quote_ts, cfg: dict, checked_ist) -> tuple[bool, str | None]:
    """SW-2 (G074): is a quote usable as a live price at checked_ist? The time half of guard_eval: settings labelled
    judgement with max_quote_age_s, thresholds not past review_by, quote time readable, from the same IST day and not
    older than max_quote_age_s. -> (ok, why-not). Pure: the validator calls it again on latest.json live_prices."""
    import datetime as _dt
    c = cfg or {}
    max_age = _num(c.get("max_quote_age_s"))
    if c.get("basis") != "judgement" or max_age is None:
        return False, "guard settings missing"
    try:
        now = _dt.datetime.fromisoformat(str(checked_ist))
    except ValueError:
        return False, "check time missing"
    if now.tzinfo is None:
        return False, "check time missing"
    if isinstance(c.get("review_by"), str) and now.date().isoformat() > c["review_by"]:
        return False, f"guard thresholds out of date since {c['review_by']}"
    ts = _parse_quote_ts(quote_ts)
    if ts is None:
        return False, "quote time not readable"
    ist_now = now.astimezone(ts.tzinfo)
    if ts.date() != ist_now.date():
        return False, f"quote not from today ({quote_ts})"
    age = (ist_now - ts).total_seconds()
    if _future_quote(age):
        return False, _future_quote(age)
    if age > max_age:
        return False, f"quote {int(age // 60)} min old (limit {int(max_age // 60)} min)"
    return True, None


FUTURE_QUOTE_S = 300        # audit 02-12: the check time is taken just before the quotes, so up to 5 minutes is normal


def _future_quote(age_s: float) -> str | None:
    return f"quote time is {int(-age_s // 60)} min in the future" if age_s < -FUTURE_QUOTE_S else None


def _pct(x: float) -> str:
    return f"{x:+.2f}%"


def guard_eval(q: dict | None, cfg: dict, checked_ist: str | None) -> dict:
    """One quote -> {state PASS | FAIL | NOT_CHECKED, why, move_pct, code}. q = {ltp, prev_close, upper_band,
    quote_ts, error, signal_close}. signal_close (audit 02-4) = the close the list is built on: when the quote's own
    previous close is more than BASIS_TOLERANCE_PCT away from it, the row's numbers are on another scale -> FAIL. Pure: the validator calls it again on the numbers stored in latest.json. move_pct is rounded
    to 2 decimals and the thresholds are compared with that rounded number (what the page shows is what decided)."""
    import datetime as _dt
    q, c = q or {}, cfg or {}

    def nc(why):
        return {"state": "NOT_CHECKED", "why": why, "move_pct": None, "code": None}
    up, down, nb = _num(c.get("up_move_pct")), _num(c.get("down_move_pct")), _num(c.get("near_upper_band_pct"))
    max_age = _num(c.get("max_quote_age_s"))
    if c.get("basis") != "judgement" or None in (up, down, nb, max_age):
        return nc("guard settings missing")
    try:
        now = _dt.datetime.fromisoformat(str(checked_ist))
    except ValueError:
        return nc("check time missing")
    if now.tzinfo is None:
        return nc("check time missing")
    if isinstance(c.get("review_by"), str) and now.date().isoformat() > c["review_by"]:
        return nc(f"guard thresholds out of date since {c['review_by']}")
    if q.get("error"):
        return nc("quote failed")
    ltp, prev = _num(q.get("ltp")), _num(q.get("prev_close"))
    if ltp is None or ltp <= 0 or prev is None or prev <= 0:
        return nc("no live price in the quote")
    ts = _parse_quote_ts(q.get("quote_ts"))
    if ts is None:
        return nc("quote time not readable")
    ist_now = now.astimezone(ts.tzinfo)
    if ts.date() != ist_now.date():
        return nc(f"quote not from today ({q.get('quote_ts')})")
    age = (ist_now - ts).total_seconds()
    if _future_quote(age):
        return nc(_future_quote(age))
    if age > max_age:
        return nc(f"quote {int(age // 60)} min old (limit {int(max_age // 60)} min)")
    move = round((ltp / prev - 1) * 100, 2) + 0.0
    sig = _num(q.get("signal_close"))
    if sig is not None and sig > 0 and abs(round((prev / sig - 1) * 100, 2)) > BASIS_TOLERANCE_PCT:
        return {"state": "FAIL", "why": f"the quote's previous close {prev:g} is not the close {sig:g} of this list "
                f"({_pct(round((prev / sig - 1) * 100, 2))}): split, bonus or another price change, so the close and stop "
                "shown here do not fit the live price", "move_pct": move, "code": "PRICE_BASIS"}
    band = _num(q.get("upper_band"))
    if move >= up:
        return {"state": "FAIL", "why": f"{_pct(move)} since the previous close (limit +{up:g}%)", "move_pct": move,
                "code": "UP"}
    if move <= -down:
        return {"state": "FAIL", "why": f"{_pct(move)} since the previous close (limit -{down:g}%)", "move_pct": move,
                "code": "DOWN"}
    if band is not None and band > 0 and ltp >= band * (1 - nb / 100):
        return {"state": "FAIL", "why": f"live {ltp:g} within {nb:g}% of the upper price band {band:g}",
                "move_pct": move, "code": "NEAR_UPPER_BAND"}
    return {"state": "PASS", "why": f"{_pct(move)} since the previous close (limits +{up:g}% / -{down:g}%)",
            "move_pct": move, "code": None}


def live_quote_of(doc: dict, sym: str) -> dict | None:
    """The guard's verdict on one symbol from latest.json todays_list.live_guard.quotes, or None (not asked)."""
    lg = ((doc or {}).get("todays_list") or {}).get("live_guard") if isinstance((doc or {}).get("todays_list"), dict) else None
    q = ((lg or {}).get("quotes") or {}).get(sym) if isinstance(lg, dict) else None
    if not isinstance(q, dict) or q.get("state") not in LIVE_GUARD_STATES or not isinstance(q.get("why"), str):
        return None
    return {"state": q["state"], "why": q["why"]}


def guard_status(states: list[str]) -> str:
    if not states:
        return "NOT_APPLICABLE"
    if all(s == "NOT_CHECKED" for s in states):
        return "NOT_CHECKED"
    return "CHECKED" if all(s != "NOT_CHECKED" for s in states) else "PARTIAL"


def list_counts(buy: list[dict], watch: list[dict], previous: dict | None = None) -> dict:
    """previous = the previous_list block: buy_new = how many BUY rows are New, None when nothing could be compared."""
    rows_all = buy + watch
    return {"buy": len(buy), "watch": len(watch),
            "buy_new": sum(1 for r in buy if r.get("is_new") is True) if (previous or {}).get("state") == "OK" else None,
            "watch_not_good_enough": sum(1 for r in watch if r.get("not_good_enough")),
            "watch_surveillance_series": sum(1 for r in watch if "SURVEILLANCE_SERIES" in r["blocked_by"]),
            "watch_price_moved": sum(1 for r in watch if PRICE_MOVED_CODE in r["blocked_by"]),
            "news": {k: sum(1 for r in rows_all if r["news"]["status"] == k) for k in NEWS_STATES},
            "checks": {cid: {st: sum(1 for r in rows_all for p in r["checks"]["pills"]
                                     if p["id"] == cid and p["state"] == st) for st in CHECK_STATES}
                       for cid in CHECK_IDS}}


# ---------------------------------------------------------------- "New" (BL-2, D195)
PREVIOUS_STATES = ("OK", "FIRST_LIST", "MISSING")
PREVIOUS_FIELDS = ("state", "session", "signal_close", "status", "symbols", "note")
FIRST_LIST_NOTE = "No New marks: this is the first daily list."


def _no_previous(state: str, note: str) -> dict:
    return {"state": state, "session": None, "signal_close": None, "status": None, "symbols": [], "note": note}


def previous_missing(why: str = "") -> dict:
    return _no_previous("MISSING", "No New marks: the list of the trading day before is missing" + (f" ({why})" if why else "") + ".")


def previous_ok(session: str, signal_close, status, symbols) -> dict:
    return {"state": "OK", "session": session, "signal_close": signal_close, "status": status, "symbols": sorted(symbols),
            "note": f"New = not on the list of {session}."}


def previous_list_problem(p, asof=None) -> str | None:
    """What is wrong with a previous_list block, or None. asof = the signal close of the list that carries it: the day
    before is the list that was for that session (its valid_from), so an OK block has session == asof."""
    if not isinstance(p, dict) or set(p) != set(PREVIOUS_FIELDS):
        return "must have exactly " + ", ".join(PREVIOUS_FIELDS)
    if p["state"] not in PREVIOUS_STATES:
        return f"state {p['state']!r} is not one of {', '.join(PREVIOUS_STATES)}"
    if not isinstance(p["note"], str) or not p["note"].strip():
        return "needs its note"
    s = p["symbols"]
    if not isinstance(s, list) or not all(isinstance(x, str) and x for x in s) or s != sorted(set(s)):
        return "symbols must be a sorted list of stock names, each once"
    if p["state"] != "OK":
        return None if not s and p["session"] is None and p["signal_close"] is None and p["status"] is None else \
            f"state {p['state']} carries no list"
    if not _is_date(p["session"]) or not _is_date(p["signal_close"]) or p["status"] not in ("FINAL", "PROVISIONAL"):
        return "state OK needs the session, the signal close and the status of that list"
    if asof is not None and p["session"] != asof:
        return f"session {p['session']} is not the signal close {asof} of this list (the trading day before)"
    return None


def previous_list(prev_doc, asof, valid_from) -> dict:
    """D195: what the "New" mark compares with -> the previous_list block of THIS list (always there from BL-2 on; it is
    also the marker of the new format). prev_doc = the latest.json that was live before this run (None = none). The day
    before = the list whose valid_from equals this list's signal close, the last session with prices - so no holiday list is
    needed. An earlier run for the same day (evening list, or a second morning run) hands its own block on unchanged, as
    long as it was built on the same close. symbols = the BUY rows of that list as published, after the live-price guard:
    a stock that was not good enough, blocked or moved off then is New when it is a BUY today. Pure; anything in doubt is
    MISSING = no mark (a wrong mark would be a wrong fact)."""
    d = prev_doc if isinstance(prev_doc, dict) else {}
    t = d.get("todays_list")
    if d.get("sample") is True or d.get("synthetic") is True or not isinstance(t, dict) or not isinstance(t.get("buy"), list) \
            or not all(isinstance(r, dict) and isinstance(r.get("symbol"), str) and r["symbol"] for r in t["buy"]):
        return previous_missing()
    if not _is_date(asof) or not _is_date(t.get("valid_from")):
        return previous_missing()
    if "previous_list" not in t:
        return _no_previous("FIRST_LIST", FIRST_LIST_NOTE)
    if t["valid_from"] == valid_from:
        mine = t["previous_list"]
        return copy.deepcopy(mine) if previous_list_problem(mine, asof) is None else previous_missing()
    if t["valid_from"] == asof:
        p = previous_ok(asof, t.get("signal_close"), t.get("status"), {r["symbol"] for r in t["buy"]})
        return p if previous_list_problem(p, asof) is None else previous_missing()
    return previous_missing(f"the last one is of {t['valid_from']}, needed is {asof}")


def mark_new(buy: list[dict], previous: dict) -> None:
    """is_new on every BUY row when the day before is known (state OK), on none otherwise. In place."""
    known = set(previous["symbols"]) if previous.get("state") == "OK" else None
    for r in buy:
        r.pop("is_new", None)
        if known is not None:
            r["is_new"] = r["symbol"] not in known


def drop_new_marks(doc: dict) -> None:
    """The publish gate's answer to a wrong mark (in place): no mark at all and the note that says so, never a lost list."""
    t = doc.get("todays_list")
    if not isinstance(t, dict):
        return
    t["previous_list"] = previous_missing()
    for r in (t.get("buy") or []) + (t.get("watch") or []):
        r.pop("is_new", None)
    if isinstance(t.get("counts"), dict):
        t["counts"]["buy_new"] = None


def _rank_key(r):
    return (r.get("rank") is None, r.get("rank") or 0, r.get("symbol"))


def same_morning(earlier, t) -> dict | None:
    """The todays_list of `earlier` when it is a morning list for the same day on the same close as t, else None."""
    e = (earlier or {}).get("todays_list") if isinstance(earlier, dict) else None
    if not isinstance(e, dict) or not isinstance(t, dict) or earlier.get("sample") is True or earlier.get("synthetic") is True:
        return None
    same = all(t.get(k) and e.get(k) == t.get(k) for k in ("valid_from", "signal_close"))
    return e if same and e.get("built_by_mode") == t.get("built_by_mode") == "morning" else None


def kept_quotes(earlier, t) -> dict:
    """Last audit 1 (LA02-1, LA02-2): the quotes an earlier price check of the same morning could use, {symbol: raw quote with
    checked_ist = the time of that check}. They stand until NSE gives a newer price, so a Buy that had moved too far does not come back
    with the next list while NSE is silent."""
    lg = (same_morning(earlier, t) or {}).get("live_guard")
    out = {}
    for s, q in ((lg or {}).get("quotes") or {}).items():
        if isinstance(q, dict) and q.get("state") in ("PASS", "FAIL"):
            own = str(q.get("prev_close_source") or "").startswith("quote")
            out[s] = {"ltp": q.get("ltp"), "prev_close_quote": q.get("prev_close") if own else None, "upper_band": q.get("upper_band"),
                      "quote_ts": q.get("quote_ts"), "error": None, "tool": q.get("tool"), "checked_ist": q.get("checked_ist") or lg.get("checked_ist")}
    return out


def undo_live_guard(doc: dict) -> dict:
    """A copy of doc with its list as it was before the live-price guard, so that a later check can be made on all of its Buys."""
    t = copy.deepcopy(doc.get("todays_list") or {})
    moved = [r for r in t.get("watch") or [] if r.get("blocked_by") == [PRICE_MOVED_CODE]]
    watch = [r for r in t.get("watch") or [] if r.get("blocked_by") != [PRICE_MOVED_CODE]]
    for r in moved:
        r["label"], r["blocked_by"] = "BUY", []
    buy = sorted(list(t.get("buy") or []) + moved, key=_rank_key)
    for i, r in enumerate(buy, start=1):
        r["position"] = i
        r["reasons"] = [x for x in r.get("reasons") or [] if x.get("layer") != "LIVE_PRICE"]
    mark_new(buy, t.get("previous_list") or {})
    t["buy"], t["watch"] = buy, watch
    t.pop("live_guard", None)
    new = {**doc, "todays_list": t}
    for r in buy:
        r["checks"] = checks_passed(check_inputs(new, r["symbol"], t.get("news_status")))
        r["reason"] = reason_line("BUY", r)
    case_against.recount_sectors(buy, buy, doc)
    t["counts"] = list_counts(buy, t["watch"], t.get("previous_list"))
    t["list_hash"] = recompute_hash(t)
    return new


def apply_live_guard(doc: dict, raw_quotes: dict | None, cfg: dict, checked_ist: str, *, applies: bool,
                     why_not: str | None = None, status_if_not: str = "NOT_APPLICABLE", kept: dict | None = None) -> dict:
    """The publish-time guard on doc["todays_list"] -> a NEW todays_list (doc is not changed).

    applies False: only the live_guard block (status_if_not, reason why_not), rows unchanged. applies True: every
    BUY row gets its quote record (raw_quotes[symbol] = {ltp, prev_close, upper_band, quote_ts, error}); a FAIL row
    becomes WATCH PRICE_MOVED_TOO_FAR; pills, reason lines, crowded-sector lines, counts, positions and list_hash are worked out again.
    The guard never adds a BUY and never touches a WATCH row. kept = kept_quotes(): a row without a usable new quote goes by the one of
    an earlier check, judged at the time of that check (its record carries checked_ist)."""
    t = copy.deepcopy(doc.get("todays_list") or {})
    block = {"status": status_if_not, "reason": why_not, "source": LIVE_GUARD_SOURCE, "checked_ist": checked_ist,
             "rule": LIVE_GUARD_RULE, "config": guard_config_view(cfg), "quotes": {}, "moved": []}
    if not applies or not t.get("buy"):
        if applies:
            block.update(status="NOT_APPLICABLE", reason="no BUY row to check")
        t["live_guard"] = block
        return t
    raw_quotes, kept = raw_quotes or {}, kept or {}

    def record(r, raw):
        prev, src = _num(raw.get("prev_close_quote")), "quote preClosePrice"
        if prev is None or prev <= 0:
            prev, src = _num(r.get("close")), f"signal close {r.get('close_asof') or t.get('signal_close')}"
        rec = {"ltp": _num(raw.get("ltp")), "prev_close": prev, "prev_close_source": src,
               "signal_close": _num(r.get("close")),
               "upper_band": _num(raw.get("upper_band")), "quote_ts": raw.get("quote_ts"),
               "error": (str(raw["error"])[:120] if raw.get("error") else None),
               "tool": raw.get("tool") if raw.get("tool") in ("cm_get_equity_stocks", "cm_get_stock_quote")
               else "cm_get_stock_quote"}
        ev = guard_eval(rec, cfg, raw.get("checked_ist") or checked_ist)
        rec.update(state=ev["state"], why=ev["why"], move_pct=ev["move_pct"])
        if raw.get("checked_ist"):
            rec["checked_ist"] = raw["checked_ist"]
        return rec
    for r in t["buy"]:
        rec = record(r, dict(raw_quotes.get(r["symbol"]) or {"error": "no reply"}))
        if rec["state"] == "NOT_CHECKED" and r["symbol"] in kept:
            old = record(r, kept[r["symbol"]])
            rec = old if old["state"] != "NOT_CHECKED" else rec
        block["quotes"][r["symbol"]] = rec
    block["status"] = guard_status([q["state"] for q in block["quotes"].values()])
    old = sorted(s for s, q in block["quotes"].items() if q.get("checked_ist"))
    block["reason"] = {"CHECKED": "every BUY row was checked against its live quote",
                       "PARTIAL": "some quotes failed: those rows say price not checked",
                       "NOT_CHECKED": "no live quote could be used: check the live price yourself"}[block["status"]] + (
        f"; no newer price came for {', '.join(old)}: the one of the earlier check this morning stands" if old else "")
    t["live_guard"] = block
    doc2 = {**doc, "todays_list": t}
    asof_day = str(checked_ist)[:10]
    buy, moved = [], []
    for r in t["buy"]:
        q = block["quotes"][r["symbol"]]
        r["checks"] = checks_passed(check_inputs(doc2, r["symbol"], t.get("news_status")))
        if q["state"] in ("PASS", "FAIL"):
            r["reasons"] = list(r.get("reasons") or []) + [{
                "layer": "LIVE_PRICE", "rule": "L.2 (judgement)", "text": "Live price guard: " + q["why"] + ".",
                "source": "NSE cm-market MCP " + str(q.get("tool") or "cm_get_stock_quote") + ", quote "
                          + str(q.get("quote_ts")), "asof": asof_day}]
        if q["state"] == "FAIL":
            r.pop("position", None)
            r.pop("is_new", None)                       # D195: the mark is for BUY rows only
            r["label"], r["blocked_by"] = "WATCH", [PRICE_MOVED_CODE]
            r["reason"] = reason_line("WATCH", r)
            moved.append(r)
        else:
            r["reason"] = reason_line("BUY", r)
            buy.append(r)
    for i, r in enumerate(buy, start=1):
        r["position"] = i
    watch = sorted(list(t.get("watch") or []) + moved, key=_rank_key)
    block["moved"] = sorted(r["symbol"] for r in moved)
    case_against.recount_sectors(buy + moved, buy, doc)          # last audit 1 (LA02-6): "N of today's BUY rows" are the ones that are left
    t["buy"], t["watch"] = buy, watch
    t["counts"] = list_counts(buy, watch, t.get("previous_list"))
    t["list_hash"] = recompute_hash(t)
    return t


def publish_guard(doc: dict, *, cfg: dict | None, checked_ist: str, fetch=None, dry_run: bool = False,
                  prefetched: dict | None = None, earlier: dict | None = None) -> dict:
    """run_daily.py's publish-time hook (morning run only). Returns the todays_list to publish. Never raises: any
    error -> the list as built plus live_guard NOT_CHECKED with the reason (the list is never blocked).
    prefetched (SW-2, G074): the raw quotes of the live_prices snapshot (live_quotes.live_prices); a BUY row with a
    fresh one there is not asked again, the rest one by one with fetch (cm_get_stock_quote) as before.
    earlier (last audit 1, LA02-2): the latest.json that was live before; its usable quotes of the same morning stand in (kept_quotes)."""
    t = doc.get("todays_list")
    try:
        kept = {} if dry_run else kept_quotes(earlier, t)
        cfg = cfg or {}            # engine/config/live_guard.json, read by live_quotes.load_cfg (no file I/O here)
        if dry_run:
            return apply_live_guard(doc, None, cfg, checked_ist, applies=False,
                                    why_not="dry run (SYNTHETIC data): no live quote is asked for")
        if not prices_checkable(t, checked_ist):
            return apply_live_guard(doc, None, cfg, checked_ist, applies=False,
                                    why_not=f"published outside market hours ({t.get('valid_reason')}): no live price")
        syms = [r["symbol"] for r in t.get("buy") or []]
        if not syms:
            return apply_live_guard(doc, None, cfg, checked_ist, applies=True)
        pre = {}
        for s in syms:
            r = (prefetched or {}).get(s)
            if isinstance(r, dict) and not r.get("error") and quote_fresh(r.get("quote_ts"), cfg, checked_ist)[0]:
                pre[s] = r
        rest = [s for s in syms if s not in pre]
        if fetch is None and not pre and not kept:
            return apply_live_guard(doc, None, cfg, checked_ist, applies=False, status_if_not="NOT_CHECKED",
                                    why_not="no quote source in this run: check the live price yourself")
        cap = int(_num(cfg.get("max_symbols")) or 0)
        quotes = dict(pre)
        if rest and fetch is not None:
            quotes.update(fetch(rest[:cap] if cap else rest, cfg) or {})
        return apply_live_guard(doc, quotes, cfg, checked_ist, applies=True, kept=kept)
    except Exception as e:  # noqa: BLE001 - never stop or block the list
        try:
            return apply_live_guard(doc, None, cfg or {}, checked_ist, applies=False, status_if_not="NOT_CHECKED",
                                    why_not=f"guard error ({type(e).__name__}): check the live price yourself")
        except Exception:  # noqa: BLE001
            return t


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
    no_store = not isinstance(((doc.get("pipeline_status") or {}).get("sources") or {}).get("market_data_store"), dict)
    if store_block(doc) or (no_store and doc.get("sample") is not True):    # audit 02-1: no entry = unknown = no buys
        out.append("STORE_INCOMPLETE")
    m = doc.get("model") or {}
    ranked, min_u = _num(m.get("ranked_count")), _num(m.get("min_universe_for_buy"))
    if ranked is not None and min_u is not None and ranked < min_u:
        out.append("UNIVERSE_TOO_SMALL")
    return _uniq(out)


def weekly_check(doc: dict) -> bool:
    """True only when the run says its signal close is the week's last session: the paper portfolio buys on this close
    (S5); unknown = False. The Buy list itself does not depend on it (D195)."""
    return (((doc.get("pipeline_status") or {}).get("sources") or {}).get("engine_mode") or {}).get("weekly_check") is True


def missed_weekly_check(text: str | None) -> str | None:
    """The date of the missed weekly check that weekly_check_text names, or None (one place decides: the text)."""
    m = re.search(r"The weekly check of (\d{4}-\d{2}-\d{2}) was missed", text or "")
    return m[1] if m else None


RANK_SELLS_MISSED = " The rank sells (a rank worse than the hold rank) were not checked for that week either."


def weekly_check_text(asof, session, runs=None, ranks_date=None, too_few=False) -> str:
    """Why the paper portfolio buys nothing on this list's close (10-6; D195: the Buy list itself is made every trading
    day). session = the session this list is for (actions_valid_from.session_date): when the last week-end close before it
    is newer than this list's own close, that weekly check is missing, and the text says so. runs = the paper-ledger
    anchor's run list (rows {data_asof, mode, weekly_check}, one per persisted run): on a later list of the week it shows
    whether a run that records the weekly buys (evening, or the morning catch-up) ever used that close. No run list, or one
    that does not reach back before that close = not known, and nothing is claimed.
    ranks_date (P12-2, D250) = the date of latest.json weekly_ranks: when it is that check, its rank sells are on the list.
    too_few (last audit 1, LA03-7) = this is the week's last close, but too few stocks could be ranked for a check."""
    text = (f"Not a weekly-check list: the signal close {asof} is not the week's last session, so the paper portfolio "
            "buys nothing on it. It buys only once a week, at the weekly check. The Buy list itself is made every trading "
            "day.")
    try:
        if too_few and cal.is_week_end_session(str(asof)[:10], cal.load_holidays()):
            return (f"The weekly check of {asof} was missed: too few stocks could be ranked on that close, so the paper portfolio makes no buys on "
                    "this list. A later run on the same close can still make the check." + (RANK_SELLS_MISSED if ranks_date != str(asof)[:10] else ""))
        last = cal.week_end_on_or_before(dt.date.fromisoformat(str(session)[:10]) - dt.timedelta(days=1), cal.load_holidays()).isoformat()
        if dt.date.fromisoformat(str(asof)[:10]).isoformat() < last:
            text += (f" The weekly check of {last} was missed: this list uses the close of {asof}, so the paper portfolio "
                     "makes no buys for that week unless a later run of today brings that close." + (RANK_SELLS_MISSED if ranks_date != last else ""))
        else:
            rows = [r for r in runs or [] if isinstance(r, dict) and isinstance(r.get("data_asof"), str)]
            if any(r["data_asof"] < last for r in rows) and not any(
                    r["data_asof"] == last and r.get("mode") in ("evening", "morning") and r.get("weekly_check") is not False
                    for r in rows):
                text += (f" The weekly check of {last} was missed: no run of the paper portfolio made it on that close, so it "
                         "makes no buys this week." + (RANK_SELLS_MISSED if ranks_date != last else ""))
            elif ranks_date and ranks_date < last:            # LA03-8: older ranks are never on a list without a word
                text += f" The weekly check of {last} was missed: its ranks are not stored, those of {ranks_date} are used." + RANK_SELLS_MISSED
    except (TypeError, ValueError):
        pass                                          # no session date: nothing is claimed about a missed check
    return text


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
    """Hard-rule failures that belong to one stock: red flag (either level), liquidity, surveillance series, data
    gates, missing inputs, demerger under review, an algo EXIT signal (passed screen) today. Empty = all passed."""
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
    if series_of(row):
        out.append("SURVEILLANCE_SERIES")
    out += [r for r in reasons if r in DATA_GATES]
    if "DEMERGER_UNADJUSTED_REVIEW" in reasons or any(f.startswith("DEMERGER_UNADJUSTED_REVIEW") for f in fl):
        out.append("DEMERGER_UNADJUSTED_REVIEW")
    if "UNIVERSE_REMOVED_PENDING_REVIEW" in reasons or "UNIVERSE_REMOVED_PENDING_REVIEW" in fl:
        out.append("UNIVERSE_REMOVED_PENDING_REVIEW")       # G141 (B2-3): left NSE's fresh Nifty 500 list
    if row.get("decision") == "INSUFFICIENT_DATA" or row.get("missing"):
        out.append("INSUFFICIENT_DATA")
    if BLOCK_ON_ACTIVE_ALGO_EXIT and (exit_signals or {}).get(sym):
        out.append("ALGO_EXIT_ACTIVE")
    return _uniq(out)


# ---------------------------------------------------------------- rows
def _news_view(news_row: dict | None, themes: list[dict] | None, status: str, edition: str | None) -> dict:
    """The row's news: status + the dated, cited items behind it (paper, page label, date on each)."""
    r = news_row or {}
    sc = news_score(news_row)
    items = []
    for c in r.get("expert_calls") or []:
        counted = is_sell_call(c) or (c.get("call") in BUY_CALLS
                                                  and (c.get("scorecard") or {}).get("eligible_for_weight") is True)
        items.append({"kind": "EXPERT_CALL", "polarity": ("POSITIVE" if c.get("call") in BUY_CALLS else
                                                         "NEGATIVE" if is_sell_call(c) else "NEUTRAL"),
                      "counted": bool(counted), "rule": "D18",
                      "text": f"{c.get('call') or c.get('action') or 'call'} call" + newsfeed.futures_text(c)
                              + (f" by {c['expert']}" if c.get("expert") else "")
                              + (f" ({c['firm']})" if c.get("firm") else "")
                              + (f", target {_fmt(c.get('target'))}" if _num(c.get("target")) is not None else "")
                              + (" (price unverified: Gemini reading)" if c.get("price_status") == "UNVERIFIED"
                                 and _num(c.get("target")) is not None else ""),
                      "paper": c.get("paper"), "page_label": c.get("page_label"), **_pp(c), "date": c.get("date")})
    for x in r.get("company_news") or []:
        items.append({"kind": "COMPANY_NEWS", "polarity": x.get("polarity"), "counted": True,
                      "rule": "W6 " + str(x.get("rule") or "")[:2],
                      "text": (str(x.get("category") or "news").replace("_", " ").lower() + ": "
                               + (_words(x.get("summary"), 24) or "summary removed by the copy check")),
                      "paper": x.get("paper"), "page_label": x.get("page_label"), **_pp(x), "date": x.get("date")})
    cited = [i for i in items if i.get("paper") and i.get("date") and PAGE_LABEL_RE.fullmatch(str(i.get("page_label") or ""))]
    uncited = len(items) - len(cited)            # never shown as a reason: a news reason needs paper, page and date
    items = cited
    items.sort(key=lambda i: (str(i.get("date") or ""), i["kind"], str(i.get("paper") or "")), reverse=True)
    th = [{"label": t.get("label") or t.get("theme"), "direction": t.get("direction"), "paper": t.get("paper"),
           "page_label": t.get("page_label"), **_pp(t), "date": t.get("date")} for t in (themes or [])]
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


def _reasons(row: dict, w: dict | None, doc: dict, edition: str | None) -> list[dict]:
    """source / date / number / rule for the QUANT statement of the row, the series statement and a news layer with no item (CLAUDE.md rule 2). Each news item carries its own paper, page label and date in
    news.items[]; the hard-rule evidence that is the same for every row is given once, in hard_rules_evidence."""
    out = []
    asof = doc.get("data_asof")
    model = doc.get("model") or {}
    if w is not None and row.get("rank") is not None:
        comp = (w.get("components") or {})
        txt = (f"Quant rank {row['rank']} of {model.get('ranked_count', 'n/a')} (buy band = top "
               f"{model.get('top_n', 'n/a')}): {'quality score' if comp.get('quality_parts') else 'quality-list score'} {_fmt(comp.get('quality_score'))} (percentile "
               f"{_fmt(comp.get('quality_pct'))}), momentum percentile {_fmt(comp.get('momentum_pct'))}; quant label "
               f"{w.get('decision')}" + ("; every rank gate passed." if "QUANT" in row["sources"] else "."))
        out.append({"layer": "QUANT", "rule": "AD11, D21", "text": txt, "source": w.get("source"),
                    "asof": w.get("asof") or asof})
    elif w is not None:
        out.append({"layer": "QUANT", "rule": "AD11", "text": "Not ranked by the quant model ("
                    + (", ".join(str(x) for x in (w.get("reasons") or [])) or "no rank") + ").",
                    "source": w.get("source"), "asof": w.get("asof") or asof})
    ser = series_of(w)
    if ser:
        out.append({"layer": "QUANT", "rule": "6A.7 SURVEILLANCE_SERIES",
                    "text": f"The latest bar is in series {ser} ({'trade-to-trade' if ser == 'BE' else 'Z group'}): "
                            "no new buy while the exchange keeps the stock in a surveillance series.",
                    "source": w.get("source") if w else None, "asof": (w or {}).get("asof") or asof})
    n = row.get("news") or {}
    if n.get("status") == "MISSING":
        out.append({"layer": "NEWS", "rule": "W9", "text": n.get("note"), "source": "branch news-facts",
                    "asof": edition})
    elif not n.get("items"):
        out.append({"layer": "NEWS", "rule": "W6", "text": "No news item on this stock in the editions read.",
                    "source": "branch news-facts", "asof": edition})
    return out


def reason_line(kind: str, r: dict) -> str:
    """One plain line built by rule from the row's evidence (no free text)."""
    parts = []
    if r.get("rank") is not None:
        parts.append(f"quant rank {r['rank']}" + (" in the buy band" if "QUANT" in r.get("sources", []) else ""))
    else:
        parts.append("not ranked")
    n = r.get("news") or {}
    parts.append("news " + str(n.get("status") or "MISSING")
                 + (f" ({n.get('mentions')} item(s))" if n.get("status") != "MISSING" and n.get("mentions") else ""))
    ch = r.get("checks") or {}
    if isinstance(ch.get("passed"), int):
        parts.append(f"checks passed {ch['passed']} of {ch.get('total')}")
    if kind == "BUY":
        return "BUY candidate: " + "; ".join(parts) + "; every hard rule passed."
    if r.get("not_good_enough"):                 # D196: every hard rule passed, but a point against takes the Buy away
        return "Not good enough: " + "; ".join(parts) + "; point(s) against it: " + ", ".join(r.get("blocked_by") or ["-"]) + "."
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


def algo_exits(doc: dict) -> dict:
    """symbol -> [strategy ids] of algo EXIT signals with status ACTIVE (passed screen) today (decision 25)."""
    algo = doc.get("algo") or {}
    out: dict = {}
    if algo.get("status") != "OK":
        return out
    for s in algo.get("signals") or []:
        if isinstance(s, dict) and s.get("symbol") and s.get("side") == "EXIT" and s.get("status") == "ACTIVE":
            out.setdefault(s["symbol"], []).append(s.get("strategy"))
    return out


# ---------------------------------------------------------------- expert-called stocks outside the band (G016, NF-3)
EXPERT_CALLED_RULE = ("G016 (D65, NF-3 register D103): every stock with an expert call in today's edition (newspaper or "
                      "magazine stock_calls, resolved to an NSE symbol) that is NOT a rank-model candidate gets its own "
                      "analysed row here: rank, the same hard-rule gates and global blocks as the list, news, checks, "
                      "the calls with paper, page and date, and the themes that link it. Label at most WATCH: a stock "
                      "outside the buy band can never be a BUY (AD11, D21); expert calls earn rank weight only through "
                      "the scorecard (D18, D19). A called stock inside the band is already on buy[] or watch[].")


def expert_called_rows(doc: dict, *, rows_by: dict, top_n, flags: dict, exits: dict, gblock: list[str],
                       news_syms: dict, themes_by_symbol: dict, overall: str, edition: str | None,
                       doc_news: dict, news: dict) -> tuple[list[dict], int]:
    """-> (rows, total) for todays_list.expert_called. Source: latest.json experts_themes.experts (built from the
    facts files by engine/news/themes.analyse), only calls of `edition` with a resolved symbol."""
    et = doc.get("experts_themes") if isinstance(doc.get("experts_themes"), dict) else None
    if not et or not edition:
        return [], 0
    calls: dict = {}
    for e in et.get("experts") or []:
        sym = e.get("symbol") if isinstance(e, dict) else None
        if not sym or e.get("date") != edition:
            continue
        calls.setdefault(sym, []).append(
            {**{k: e.get(k) for k in ("call", "action", "expert", "firm", "target", "stop_loss", "paper", "paper_name",
                                      "page_label")}, **_pp(e), "date": e.get("date"),
             **({"call_type": newsfeed.FUTURES} if e.get("call_type") == newsfeed.FUTURES else {})})
    rows = []
    for sym, cs in calls.items():
        w = rows_by.get(sym)
        if _in_band(w, top_n):
            continue                                     # a rank-model candidate: already on buy[] or watch[]
        comp = (w or {}).get("components") or {}
        price = comp.get("price") or {}
        blocks = list(gblock) + [b for b in stock_blocks(sym, w, flags, exits) if b not in gblock]
        codes = []
        if w is not None:
            rk = w.get("rank")
            codes.append("OUTSIDE_BUY_BAND" if isinstance(rk, int) and not isinstance(rk, bool) else "NOT_RANKED")
            own = [str(x) for x in (w.get("reasons") or [])] if w.get("decision") != "BUY" else []
            codes += [x for x in own if x not in blocks and not _repeats(x, blocks)]
        row = {"symbol": sym, "name": (w or {}).get("name"), "sector": (w or {}).get("sector"),
               "in_universe": w is not None, "rank": (w or {}).get("rank"), "decision": (w or {}).get("decision"),
               "quality_pct": comp.get("quality_pct"), "momentum_pct": comp.get("momentum_pct"),
               "close": _num(price.get("close")), "close_asof": (w or {}).get("asof"),
               "label": "WATCH", "blocked_by": _uniq(blocks + codes),
               "calls": sorted(cs, key=lambda c: (str(c.get("paper") or ""), str(c.get("page_label") or "")))[:LIMITS["per_symbol"]],
               "calls_total": len(cs),
               "themes": [{"label": t.get("label") or t.get("theme"), "direction": t.get("direction"),
                           "paper": t.get("paper"), "page_label": t.get("page_label"), **_pp(t), "date": t.get("date"),
                           "match": t.get("match")} for t in (themes_by_symbol.get(sym) or [])][:LIMITS["row_themes"]],
               "real_trading_authorized": False}
        if w is not None:
            row["news"] = _news_view(news_syms.get(sym), themes_by_symbol.get(sym), news_signal(news_syms.get(sym), overall),
                                     edition)
            row["checks"] = checks_passed(check_inputs(doc_news, sym, news))
        row["reason"] = ("WATCH (expert-called, outside the rank model's candidates): "
                         + (f"quant rank {row['rank']}" if row["rank"] is not None else
                            "not in the NSE universe file" if w is None else "not ranked")
                         + f"; {len(cs)} expert call(s) in the {edition} edition; blocked by "
                         + ", ".join(row["blocked_by"]) + ".")
        rows.append(row)
    rows.sort(key=lambda r: (not r["in_universe"], r["rank"] is None, r["rank"] or 0, r["symbol"]))
    return rows[:LIMITS["experts"]], len(rows)


# ---------------------------------------------------------------- DH-2b order-helper data (G149, G150)
ORDER_FIELDS = ("lows_10", "atr14", "nse_tick")
ORDER_DATA_MISSING = "no order-helper data was worked out for this symbol in this run"
ORDER_HELPERS_RULE = (
    "DH-2b (G149, G150; D119, D116 (6)): display data for the website's order helpers, BUY rows only (a row the "
    "live-price guard moved to WATCH keeps it); it never changes a label, a block or the order. lows_10 = the last "
    "10 split/bonus-adjusted daily lows up to store_date (= the signal close), oldest first; atr14 = ATR(14) of the "
    "same adjusted bars, Wilder smoothing (engine/algo/indicators.atr, the input of backtest family 3 swing_atr): "
    "suggested stop = min(min(lows_10) - atr14, entry - atr14), research only beside the D22b stop. nse_tick = the "
    "NSE tick for the order month (for_month = the month of the next NSE session): NSE sets it from the stock's RAW "
    "close on the last trading day of the previous month (basis_close, basis_date), with the bands of "
    "tax_constants.values.nse_tick_size (NSE/CMTR/67133; a price exactly at 1,000 / 5,000 / 10,000 / 20,000 takes "
    "the lower band's tick, 250 the upper's). A field that could not be worked out is absent and "
    "order_helper_skipped says why - never guessed.")


def attach_order_data(r: dict, d: dict | None) -> None:
    """Copy one symbol's order-helper data onto a BUY row; a missing field gets its reason in order_helper_skipped."""
    d = d if isinstance(d, dict) else {}
    for k in ("lows_10", "atr14", "store_date", "nse_tick"):
        if d.get(k) is not None:
            r[k] = copy.deepcopy(d[k])
    sk = {f: str((d.get("skipped") or {}).get(f) or ORDER_DATA_MISSING) for f in ORDER_FIELDS if f not in r}
    if sk:
        r["order_helper_skipped"] = sk



def not_good_enough(r: dict, detail: dict) -> bool:
    """D196: turn a row that passed every hard rule into the WATCH row "not good enough" when one of the six points applied
    (case_against.blockers over EVERY check that applied, D198 (4)); in place. blocked_by = exactly those codes in their
    fixed order, not_good_enough = their full lines; a skipped check stays named. False = the Buy stays."""
    lines = case_against.blockers(detail["applied_lines"])
    if not lines:
        return False
    r.update(label="WATCH", blocked_by=[x["code"] for x in lines], not_good_enough=[dict(x) for x in lines])
    if detail["skipped"]:
        r["case_against_skipped"] = detail["skipped"]
    r["reason"] = reason_line("WATCH", r)
    return True


CASE_AGAINST_FAULT_NOTE = {
    "CONTEXT_FAILED": "Case against: not checked today - the step faulted before any BUY row was checked "
                      "(the list itself is unchanged; G221).",
    "ROW_FAILED": "Case against: not checked today for the BUY rows named - the step faulted on them "
                  "(the list itself is unchanged; G221)."}


def case_against_fault(reason: str, error: str, symbols: list) -> dict:
    """G221 (Jay's yes, 17 Dec 2026; D111, D124): the skip note of a faulted case-against step, so the site can say
    'not checked today'. Only the exception class name is kept (never its message: it may hold a runner path)."""
    return {"reason": reason, "error": str(error)[:60], "symbols": [s for s in symbols if s],
            "note": CASE_AGAINST_FAULT_NOTE[reason]}

def build(doc: dict, *, mode: str, finished_ist: str, stock_news: dict | None, themes_by_symbol: dict | None,
          news: dict, verdict: dict | None = None, case_stats: dict | None = None,
          case_events: dict | None = None, case_sessions: list | None = None,
          case_events_note: str | None = None, sector_trends: dict | None = None,
          order_data: dict | None = None, grade_config: dict | None = None, weekly_runs: list | None = None,
          prev_doc: dict | None = None) -> dict:
    """latest.json todays_list from the assembled 2.1 doc (watchlist, algo EXIT signals, red_flags, regime,
    freshness, actions, actions_valid_from, sell_rules, pipeline_status) + stock_news + theme index + news_status.
    Deterministic: the same inputs give the same object and list_hash (published_ist and the valid_* fields are
    not part of the hash).
    BL-2 (D195): every stock that passes today's rules is a BUY row on every list; weekly_check says only whether the
    paper portfolio buys on this close.
    DH-1 (G145), D196: the case against (engine/decision/case_against.py) is worked out for every stock that passes the
    hard rules. One of the six points of BUY_BLOCKERS, read from every check that applied, makes the row WATCH "not good
    enough" (not_good_enough below); a skipped check or a fault never does. The BUY rows that are left get their one or two
    lines, with the crowded-sector count over exactly these rows. case_stats = case_against.price_stats of the store (checks 3
    and 4), case_events / case_sessions = dated results / board-meeting events and the next NSE sessions (check 2);
    each None -> those checks are skipped with their reason (case_against_skipped), never guessed.
    DH-3 (G166): sector_trends = sector_trend.build of the run; every stock that passes the hard rules gets
    sector_trend (tag 'against' when its sector is FALLING) and case-against check 7 (SECTOR_AGAINST since DH-3b, D121 (1);
    AR-E20); None -> no field, check 7 skipped with its reason.
    DH-2b (G149, G150): order_data = prices.order_helper_data of the run ({symbol: {lows_10, atr14, store_date,
    nse_tick, skipped}}); every BUY row gets the fields it has and order_helper_skipped {field: reason} for the rest
    - display only, after the list is decided; None -> no field and no rules.order_helpers.
    DH-4 (G167): every BUY row, and every row that only the six points took off (D198 (7): the paper order of that stock
    carries the grade), gets setup_grade (engine/decision/setup_grade.py) after case_against and sector_trend - display
    only; a fault gives that row INCOMPLETE with the reason (fault: true) and a ::warning::, never a stopped
    list. grade_config = setup_grade.load_config() (the published ticket-halving switch, OFF), as
    setup_grade_config.
    10-6: weekly_runs = the paper-ledger anchor's run list, only for weekly_check_text (a missed weekly check).
    D195: prev_doc = the latest.json that was live before this run, only for the "New" marks (previous_list); None ->
    previous_list MISSING, no mark."""
    asof = doc.get("data_asof")
    top_n = (doc.get("model") or {}).get("top_n")
    rows_by = {w["symbol"]: w for w in doc.get("watchlist") or [] if isinstance(w, dict) and w.get("symbol")}
    exits = algo_exits(doc)
    flags = red_flag_levels(doc.get("red_flags") or [])
    gblock = global_blocks(doc)
    weekly = weekly_check(doc)
    overall = news_effective(news)
    edition = news.get("edition")
    news_syms = (stock_news or {}).get("symbols") or {}
    themes_by_symbol = themes_by_symbol or {}
    model_buy = {a.get("symbol") for a in doc.get("actions") or [] if a.get("action") == "BUY"}
    sr = doc.get("sell_rules") or {}
    stop_pct = _num(sr.get("stop_loss_from_entry_pct"))
    doc_news = {**doc, "stock_news": stock_news} if stock_news is not None else doc

    passed, watch = [], []                       # passed = every hard rule passed, before the six points of D196
    for sym in sorted(s for s, w in rows_by.items() if _in_band(w, top_n)):
        w = rows_by[sym]
        comp = w.get("components") or {}
        price = comp.get("price") or {}
        quant_ok = _quant_ok(w, top_n)
        sblock = stock_blocks(sym, w, flags, exits)
        blocks = list(gblock) + [b for b in sblock if b not in gblock]
        status = news_signal(news_syms.get(sym), overall)
        close = _num(price.get("close"))
        row = {"symbol": sym, "name": w.get("name"), "sector": w.get("sector"),
               "rank": w.get("rank"), "score": w.get("score"),
               "quality_pct": comp.get("quality_pct"), "momentum_pct": comp.get("momentum_pct"),
               "decision": w.get("decision"), "close": close, "close_asof": w.get("asof"),
               "candidate_from": ["QUANT"], "sources": ["QUANT"] if quant_ok else [],
               "news": _news_view(news_syms.get(sym), themes_by_symbol.get(sym), status, edition),
               "checks": checks_passed(check_inputs(doc_news, sym, news)),
               "real_trading_authorized": False}
        if close and stop_pct is not None:
            # D22b reference only: the stop-loss rule applied to the last close (Jay's own entry price decides)
            row["stop_reference"] = round(close * (1 - stop_pct / 100), 2)
        if sym in model_buy:
            row["paper_ledger_action"] = "BUY at the weekly check (paper portfolio, S5)"
        if quant_ok and not blocks:
            row["label"] = "BUY"
            row["blocked_by"] = []
            row["reason"] = reason_line("BUY", row)
            row["reasons"] = _reasons(row, w, doc, edition)
            passed.append(row)
        else:
            why = []
            if not quant_ok:
                # the rank model's own reasons for not labelling it BUY; one that only repeats a block already
                # listed (PAUSED_NO_NEW_BUYS next to PAUSED ...) is left out; QUANT_NOT_BUY only when it gave none
                own = [str(x) for x in (w.get("reasons") or [])]
                why += [x for x in own if x not in blocks and not _repeats(x, blocks)] or ([] if own else ["QUANT_NOT_BUY"])
            row["label"] = "WATCH"
            row["blocked_by"] = _uniq(blocks + why)
            row["reason"] = reason_line("WATCH", row)
            row["reasons"] = _reasons(row, w, doc, edition)
            watch.append(row)
    if gblock:                    # belt and braces: a global block empties BUY
        for r in passed:
            r.update(label="WATCH", blocked_by=_uniq(list(gblock)))
            r["reason"] = reason_line("WATCH", r)
        watch += passed
        passed = []

    def rank_key(r):
        return (r["rank"] is None, r["rank"] or 0, r["symbol"])
    passed.sort(key=rank_key)
    # DH-3 (G166): the sector trend of each stock that passed the hard rules (a fault never stops the list)
    for r in passed if sector_trends is not None else []:
        try:
            v = sector_trend.row_view(r.get("sector"), sector_trends, r.get("symbol"))   # DH-3b: banks by sub-class
        except Exception as e:  # noqa: BLE001
            print(f"::warning::sector_trend failed for {r.get('symbol')} ({type(e).__name__}: {e})")
            continue
        if v is not None:
            r["sector_trend"] = v
    # DH-1 (G145), D196: the case against each stock that passed. Pass 1 decides the Buy rows: one of the six points takes
    # the Buy away (none of the six depends on the crowded-sector count). A fault in this step never stops the list and
    # never blocks: the row stays a BUY, published without the lines, and case_against_fault names it.
    try:
        cctx = case_against.context(doc, buy_rows=passed, stock_news=stock_news, news=news, case_stats=case_stats,
                                    events=case_events, next_sessions=case_sessions, events_note=case_events_note,
                                    sector_trends=sector_trends)
    except Exception as e:  # noqa: BLE001
        print(f"::warning::case_against context failed ({type(e).__name__}: {e}); no case-against lines today")
        cctx = None
        ca_fault = case_against_fault("CONTEXT_FAILED", type(e).__name__, [r.get("symbol") for r in passed])
    else:
        ca_fault = None
    ca_details: dict = {}

    def ca_row_fault(r, e):
        nonlocal ca_fault
        print(f"::warning::case_against failed for {r.get('symbol')} ({type(e).__name__}: {e})")
        if ca_fault is None:
            ca_fault = case_against_fault("ROW_FAILED", type(e).__name__, [])
        ca_fault["symbols"].append(r.get("symbol"))
    buy = []
    for r in passed:
        try:
            if cctx is not None:
                d = case_against.case_against_detail(r, cctx)
                off = not_good_enough(r, d)
                ca_details[r["symbol"]] = d
                if off:
                    watch.append(r)
                    continue
        except Exception as e:  # noqa: BLE001
            ca_row_fault(r, e)
        buy.append(r)
    for i, r in enumerate(buy, start=1):
        r["position"] = i
    watch.sort(key=rank_key)
    # Pass 2: the one or two lines of each BUY row; the crowded-sector check counts the BUY rows that are left
    if cctx is not None:
        cctx = {**cctx, "sector_counts": case_against.sector_counts(buy)}
    for r in buy:
        if r["symbol"] not in ca_details:
            continue
        try:
            d = case_against.case_against_detail(r, cctx)
        except Exception as e:  # noqa: BLE001
            ca_details.pop(r["symbol"])
            ca_row_fault(r, e)
            continue
        r["case_against"] = d["lines"]
        if d["skipped"]:
            r["case_against_skipped"] = d["skipped"]
    # DH-2b (G149, G150): the order-helper data of each BUY, after the list is decided (display only)
    for r in buy if order_data is not None else []:
        try:
            attach_order_data(r, order_data.get(r["symbol"]))
        except Exception as e:  # noqa: BLE001 - a display-only step never stops the list
            print(f"::warning::order-helper data failed for {r.get('symbol')} ({type(e).__name__}: {e})")
            for k in ("lows_10", "atr14", "store_date", "nse_tick"):
                r.pop(k, None)
            r["order_helper_skipped"] = {f: ORDER_DATA_MISSING for f in ORDER_FIELDS}
    # DH-4 (G167, S17): the setup grade, after the case against and the sector trend (display only, D85 paper-first: it
    # never removes, reorders or resizes a row and never changes a count, a label or the ledger). It reads each check's
    # own result (ca_details: applied / skipped), never the two-line display list. D198 (7): worked out for every stock
    # that passed the hard rules, also for one that a point against took off the list - its paper order carries the grade.
    grade_cfg = grade_config if grade_config is not None else setup_grade.load_config()
    try:
        g_out = setup_grade.outages(ctx=cctx, sector_trends=sector_trends,
                                    ctx_fault=ca_fault is not None and ca_fault.get("reason") == "CONTEXT_FAILED")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::setup grade outages failed ({type(e).__name__}: {e}); every BUY row is INCOMPLETE")
        g_out = None
    for r in passed:
        try:
            if g_out is None:
                raise RuntimeError("the list-wide outage check faulted")
            if r["symbol"] not in ca_details and cctx is not None:
                # the case against faulted on THIS row: its checks 2-5 cannot be read - a fault, not a weak setup
                r["setup_grade"] = setup_grade.fault("the case against faulted on this row")
                continue
            r["setup_grade"] = setup_grade.grade(r, setup_grade.inputs(r, ca_details.get(r["symbol"]), cctx, g_out))
        except Exception as e:  # noqa: BLE001 - a display-only step never stops the list
            print(f"::warning::setup grade failed for {r.get('symbol')} ({type(e).__name__}: {e})")
            r["setup_grade"] = setup_grade.fault(f"{type(e).__name__}")

    v = doc.get("actions_valid_from") or {}
    try:
        previous = previous_list(prev_doc, asof, v.get("session_date"))
    except Exception as e:  # noqa: BLE001 - the mark is information only: never a stopped list
        print(f"::warning::the New marks failed ({type(e).__name__}); no mark on this list")
        previous = previous_missing()
    mark_new(buy, previous)
    status = "FINAL" if mode == "morning" else "PROVISIONAL"
    counts = list_counts(buy, watch, previous)
    rules = {
        "buy_sources": ["QUANT: the watchlist row is decision BUY with a rank inside the buy band (top "
                        f"{top_n}); every rank-model gate passed (AD11, D21)."],
        "weekly_check": WEEKLY_CHECK_RULE,
        "algo": (f"Algo signals are research only and are not part of this list (review C1 #4, D38): they are on the "
                 f"Algo Lab page with their evidence; '{PASSED_SCREEN}' is not proof of an edge. An algo EXIT signal "
                 "of a strategy that passed its screen still keeps a stock out of BUY (decision 25), and a holding "
                 "you tagged with algo_strategy still gets its algo exit in your browser (decision 26)."),
        "hard_rules": list(HARD_RULES),
        "never": "News, expert calls, themes and algo signals never lift a stock into BUY, and nothing lifts a stock "
                 "that fails a hard rule: it is shown under WATCH with its blocking codes (fail closed).",
        "not_good_enough": NOT_GOOD_ENOUGH_RULE,
        "order": ORDER_RULE, "checks": CHECKS_RULE, "live_price": LIVE_GUARD_RULE,
        "entry": "Entry reference = the last close (close, close_asof). The tool places no order (AD8).",
        "stop_loss": (f"Rank-model stop-loss (D22b): sell when the close is {sr.get('stop_loss_from_entry_pct')}% or "
                      f"more below your entry, or {sr.get('stop_loss_from_high_pct')}% or more below the highest "
                      "close since entry. stop_reference = that rule applied to the last close; your own entry "
                      "price decides."),
        "position_size": (f"Rank model (D21): {sr.get('positions')} positions at equal weight, "
                          f"{sr.get('position_weight_pct')}% each at cost, at most {sr.get('sector_cap_pct')}% in "
                          "one sector. Your browser turns this into rupees from your private profile (the "
                          "planner's stock-model amount). Nothing about you is in this file."),
        "paper_ledger": "The paper portfolio buys only at the weekly check (S5, D165); this list is made every trading day "
                        "(D195). The paper portfolio does not follow the stricter rule of D196 either: paper_ledger_action "
                        "names the stocks it buys, also one that is not good enough for this list.",
        "status": "FINAL = built by the morning run with that morning's news; PROVISIONAL = built by the evening "
                  "or weekly run on the same close, before the next newspapers are read."}
    if order_data is not None:
        rules["order_helpers"] = ORDER_HELPERS_RULE
    browser = {"computed": "in your browser only; your file never leaves it and nothing about it is in this file",
               "inputs": ["watchlist[] rank / decision / triage_inputs / corporate_actions / flags / "
                          "components.price.close", "red_flags[]", "sell_rules", "price_history",
                          "pipeline_status.sources.engine_mode.weekly_check", "weekly_ranks", "algo.signals (EXIT) and "
                          "algo.open_signals", "stock_news.symbols", "todays_list.news_status (checks)"],
               "rules": ["SELL only for: a stop-loss (D22b); a CONFIRMED red flag (D22c); a rank worse than the hold "
                         "rank at the weekly check (D22a, unless the LTCG delay D22f applies), which stays with the date of the "
                         "check until the next one (weekly_ranks, D250); or, on a position "
                         "you marked as an algo position (optional column algo_strategy), an algo EXIT signal of a "
                         f"strategy marked '{PASSED_SCREEN}' or that strategy's tracked signal closed by its stop, "
                         "target or exit rule.",
                         "TRIM (never SELL): weight above the trim level, back to the target weight (D22d).",
                         "WATCH: a SUSPECTED red flag (check before deciding; no new buys), a rank exit pending "
                         "the weekly check, the LTCG delay, an algo exit on a position not marked as algo, the "
                         "underwater triage review (D14), negative news, a demerger or cost basis to check, "
                         "missing data.",
                         "HOLD: no rule fired, with the reason. Mutual funds are NOT_RATED by the stock rules.",
                         "Checks passed: the same pills as the list rows, from the public sections (CHECKS_RULE)."]}
    blocked_text = None
    if gblock:
        blocked_text = ("No new buys today: " + "; ".join(BLOCK_TEXT.get(c, c) for c in gblock)
                        + ". Every candidate is listed under WATCH with its blocking codes.")
    weekly_text = None if weekly else weekly_check_text(asof, (doc.get("actions_valid_from") or {}).get("session_date"), weekly_runs,
                                                             (doc.get("weekly_ranks") or {}).get("date"), too_few="UNIVERSE_TOO_SMALL" in gblock)
    ur_total = doc.get("red_flags_unresolved_total")
    unresolved = {"shown": len(doc.get("red_flags_unresolved") or []),
                  "total": ur_total if _num(ur_total) is not None else len(doc.get("red_flags_unresolved") or []),
                  "note": "Newspaper red flags on companies with no NSE symbol in the engine's list are shown in "
                          "red_flags_unresolved[]. They are never attached to a symbol here and block nothing; "
                          "check them yourself if you hold the company."}
    reg = doc.get("regime") or {}
    hard_ev = {"rule": "AD11, D12, D20, D26, D195, D196, S4, S12, 6A.7",
               "text": (f"Checked for every BUY row: regime {reg.get('state')} (NIFTY 50 close {_fmt(reg.get('close'))} "
                        f"vs 200-day EMA {_fmt(reg.get('ema200'))}); kill switch "
                        f"{'ON' if doc.get('paused') is True else 'off'}; no-new-buys reasons "
                        f"{', '.join(gblock) or 'none'}; "
                        f"{len(doc.get('red_flags') or [])} red-flag row(s) today, none on a BUY row; liquidity screen, "
                        "series of the latest bar, price-gap and data gates, demerger review, algo exit signals and the six "
                        "points that take a Buy away checked per stock; a point that could not be checked is named on its "
                        f"row. The paper portfolio buys on this close: {'yes' if weekly else 'no'} (weekly check)."),
               "source": reg.get("source"), "asof": reg.get("asof") or asof}
    rules["expert_called"] = EXPERT_CALLED_RULE
    # G212 (D111, D123): the rule line only when the case against worked - the context was built and every BUY row
    # carries the field (0 BUY rows with a working context keeps the line: the validator has no row to refuse).
    # A fault gives no line and no field (the warning above is the skip note), so the doc passes the validator raw;
    # publish_gate stays as the second line.
    if cctx is not None and all("case_against" in r for r in buy):
        rules["case_against"] = case_against.RULE
    if sector_trends is not None:
        rules["sector_trend"] = sector_trend.RULE
    if passed:
        rules["setup_grade"] = setup_grade.RULE
    ec_rows, ec_total = expert_called_rows(doc, rows_by=rows_by, top_n=top_n, flags=flags, exits=exits, gblock=gblock,
                                           news_syms=news_syms, themes_by_symbol=themes_by_symbol, overall=overall,
                                           edition=edition, doc_news=doc_news, news=news)
    core = {"signal_close": asof, "buy_blocked_reasons": gblock, "weekly_check": weekly, "buy": buy, "watch": watch,
            "rules": rules}
    return {"asof": asof, "built_by_mode": mode, "status": status, "signal_close": asof,
            "published_ist": finished_ist, "valid_from": v.get("session_date"), "valid_reason": v.get("reason"),
            "valid_note": v.get("note"), "live_price_note": LIVE_PRICE_NOTE.format(close=asof),
            "news_status": news, "buy_status": "BLOCKED" if gblock else "OPEN",
            "buy_blocked_reasons": gblock, "buy_blocked_text": blocked_text,
            "weekly_check": weekly, "weekly_check_text": weekly_text, "weekly_check_missed": missed_weekly_check(weekly_text),
            "previous_list": previous,
            "buy": buy, "watch": watch, "counts": counts, "rules": rules, "hard_rules_evidence": hard_ev,
            "expert_called": ec_rows, "expert_called_total": ec_total,
            "honesty": honesty_block(verdict, doc.get("algo")),
            **({"case_against_fault": ca_fault} if ca_fault else {}),
            "setup_grade_config": grade_cfg,
            "unresolved_red_flags": unresolved, "browser_side": browser,
            "list_hash": canonical_hash(core), "real_trading_authorized": False,
            "note": ("Research list only: you decide and place every order yourself in your broker app. "
                     + LIVE_PRICE_NOTE.format(close=asof)
                     + (" PROVISIONAL: the morning run replaces it after reading the newspapers."
                        if status != "FINAL" else ""))}


def _refresh_news(doc: dict) -> None:
    """Work out news, pills, reason lines, counts and list_hash of every row again after news_status changed (used only
    by the publish gate, audit 02-12). No label, block, rank or order changes: news never lifts or blocks a row."""
    t = doc["todays_list"]
    ns = t["news_status"]
    overall, edition = news_effective(ns), ns.get("edition")
    for r in (t.get("buy") or []) + (t.get("watch") or []):
        if overall == "MISSING":
            r["news"] = _news_view(None, None, "MISSING", edition)
            r["reasons"] = [x for x in r.get("reasons") or [] if x.get("layer") != "NEWS"] + [
                {"layer": "NEWS", "rule": "W9", "text": r["news"]["note"], "source": "branch news-facts", "asof": edition}]
        r["checks"] = checks_passed(check_inputs(doc, r["symbol"], ns))
        r["reason"] = reason_line(r["label"], r)
    for r in t.get("expert_called") or []:
        if "checks" in r:
            r["checks"] = checks_passed(check_inputs(doc, r["symbol"], ns))
    t["counts"] = {**(t.get("counts") or {}), **list_counts(t.get("buy") or [], t.get("watch") or [], t.get("previous_list"))}
    t["list_hash"] = recompute_hash(t)


NEWS_NOT_TRUSTED_TEXT = ("Negative news was found on the stock, but today's papers could not be trusted (their reading record "
                         "contradicts itself), so it stays off the Buy list.")
NEWS_NOT_TRUSTED_SOURCE = "newspapers, not trusted today"             # wealth_core.js notGoodReasons reads these words


def without_news(doc: dict, edition: str, why: str) -> None:
    """Audit 02-12: the publish gate's answer to a newspaper section that contradicts itself (in place): no paper counts
    as read, every row says 'Newspapers: not read today', the news sections are left out with the reason. The rank,
    the blocks and the labels are untouched; rule S7 still counts the papers as not read. BL-2 (D196): a stock held off
    the Buy list by NEGATIVE_NEWS stays off (the gate never lifts a row); its line then cites no paper and says why."""
    note = f"Newspapers not shown: the reading record contradicted itself ({why})."[:300]
    np_ = doc.get("newspapers") if isinstance(doc.get("newspapers"), dict) else {}
    np_["date"] = edition
    for p in np_.get("papers") or []:
        p.update(status="FAILED", pages_read=0, note=note)
        p.pop("pages_unreadable", None)
    doc.update(newspaper_views=[], market_outlook=None, market_outlook_reason=note)
    for k in ("stock_news", "experts_themes"):
        doc.pop(k, None)
        doc[k + "_reason"] = note
    src = (doc.get("pipeline_status") or {}).get("sources") or {}
    src["news_layer"] = {"status": "failed", "state": "FAILED", "error": note[:200], "asof": None}
    t = doc.get("todays_list")
    if not isinstance(t, dict):
        return
    ns = t["news_status"]
    for s_ in ns.get("sources") or []:
        if s_.get("kind") in ("paper", "magazine"):
            s_.update(status="MISSING", reader_status="FAILED", pages_read=0)
    ns.update(overall="MISSING", layer="FAILED", edition=edition, note=note)
    t.update(expert_called=[], expert_called_total=0)
    for r in t.get("watch") or []:
        for x in r.get("not_good_enough") or []:
            if x.get("code") == "NEGATIVE_NEWS":
                x.update(text=NEWS_NOT_TRUSTED_TEXT, source=NEWS_NOT_TRUSTED_SOURCE, asof=edition)
    _refresh_news(doc)


def filings_not_today(doc: dict, why: str) -> None:
    """Audit 02-12: NSE filings called OK / PARTIAL although their newest file is not of today (in place): STALE, so the
    pills say 'not checked today' (never 'clear')."""
    src = ((doc.get("pipeline_status") or {}).get("sources") or {}).get("red_flags_nse_filings_facts")
    if isinstance(src, dict):
        src.update(status="stale", state="STALE", failed_feeds=[], error=why[:200])
        if src.get("truncated_feeds"):
            src["truncated_feeds"] = []
    t = doc.get("todays_list")
    if not isinstance(t, dict):
        return
    ns = t["news_status"]
    for s_ in ns.get("sources") or []:
        if s_.get("kind") == "filings":
            s_.update(status="MISSING", reader_status="STALE")
    if ns.get("filings_truncated_feeds"):
        ns["filings_truncated_feeds"] = []
    ns.update(filings_state="STALE", filings_failed_feeds=[], filings_published=False,
              note=str(ns.get("note") or "") + " NSE filing facts are from an earlier day.")
    _refresh_news(doc)


def recompute_hash(tl: dict) -> str:
    return canonical_hash({"signal_close": tl.get("signal_close"), "buy_blocked_reasons": tl.get("buy_blocked_reasons"),
                           "weekly_check": tl.get("weekly_check"), "buy": tl.get("buy"), "watch": tl.get("watch"),
                           "rules": tl.get("rules")})


# ---------------------------------------------------------------- holdings: BROWSER rule, Python mirror for vectors
# Nothing below is called by the pipeline (privacy, section 12): holdings never reach the engine. These functions
# mirror website/assets/wealth_core.js so that website/data/test_vectors.json gives the same answers in both.
SELL_RULE_CODES = ("STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "RED_FLAG_CONFIRMED", "RANK_EXIT")    # D22b, D22c, D22a
ALGO_SELL_CODES = ("ALGO_EXIT", "ALGO_STOPPED", "ALGO_TARGET_HIT", "ALGO_EXITED", "ALGO_EXPIRED")
PRICE_RULE_CODES = ("STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "TRIM", "TRIM_BELOW_ONE_SHARE", "TRIM_BELOW_MIN_ORDER")        # not evaluated across a demerger (CODE-03)
# not applied while an unadjusted demerger is in the lookback, bought before or after it (G001 / G125, B1-1)
LOOKBACK_RULE_CODES = ("RANK_EXIT",) + ALGO_SELL_CODES
DATA_CODES = ("NEEDS_DATA", "NOT_IN_MODEL_DATA", "COST_BASIS_CHECK", "DEMERGER_CHECK", "PRICE_MISSING", "CASH_EVENT_CHECK",
              "PRICE_JUMP_CHECK")
ALGO_CLOSED = ("STOPPED", "TARGET_HIT", "EXITED", "EXPIRED")


def algo_own_signal(rows: list[dict], symbol, marked, buy) -> dict | None:
    """LA05-1: the one tracked signal a marked row was bought on (wealth_core.algoOwnSignal). Of the signals of its strategy on the
    stock that were alive on the buying day (not closed before it): the newest from before that day, else the one of its close."""
    if not marked or not isinstance(buy, str) or not buy:
        return None
    live = [o for o in rows if o.get("symbol") == symbol and o.get("strategy") == marked and str(o.get("signal_at") or "9999") <= buy
            and (o.get("state") == "VALID" or buy <= str(o.get("since") or ""))]
    return max(live, key=lambda o: (str(o["signal_at"]) < buy, str(o["signal_at"])), default=None)


def algo_position_alerts(position: dict, algo: dict | None, asof: str | None) -> list[dict]:
    """Algo alerts for one held stock: position = {"id", "buy_date", "algo_strategy"} (algo_strategy = the strategy
    id Jay wrote in the optional column; None / "" = not an algo position). Same rule as
    wealth_core.algoPositionAlerts.

      * an ACTIVE EXIT signal on the symbol today: algo_position True on a marked position, else False;
      * an INFORMATION_ONLY EXIT signal: information, never a sale;
      * an ACTIVE EXIT signal of an earlier close, on or after the buying day (algo.exit_signals, LA05-2): algo_position True on
        a marked position, until it is gone from the file; nothing for others;
      * the marked strategy's own tracked signal (algo_own_signal, LA05-1) closed (STOPPED / TARGET_HIT / EXITED / EXPIRED):
        algo_position True; any other closed tracked signal on the symbol is a WATCH note.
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
                        "text": f"Algo exit signal {s.get('strategy')} ({PASSED_SCREEN}) at the close of {s.get('signal_at')}"
                                + (": this row is marked as an algo position, so its exit applies (next open, or "
                                   "during the session at the live price)." if marked else
                                   ". This row is not marked as an algo position: a watch note, not a sale.")})
        else:
            out.append({"code": "ALGO_EXIT_INFO", "rule": "W5", "severity": "WATCH", "algo_position": False,
                        "strategy": s.get("strategy"),
                        "text": f"Algo exit signal {s.get('strategy')} of an information-only strategy (it did not "
                                "pass the activation screen). A watch note, never a sale."})
    past = next((x for x in a.get("exit_signals") or [] if x.get("symbol") == sym), None)
    if past and marked and isinstance(buy, str) and buy and buy <= str(past.get("since") or "") and not any(x["code"] == "ALGO_EXIT" for x in out):
        out.append({"code": "ALGO_EXIT", "rule": "W5", "severity": "SELL", "algo_position": True, "strategy": past.get("strategy"),
                    "text": f"Algo exit signal {past.get('strategy')} ({PASSED_SCREEN}) at the close of {past.get('since')}: this row is marked as "
                            "an algo position and was bought on or before that day, so its exit applies until it is sold."})
    old = [{**o, "old": True} for o in a.get("closed_signals") or []]        # audit 1 (P5-2): closed more than 10 sessions ago
    rows = (a.get("open_signals") or []) + old
    own = algo_own_signal(rows, sym, marked, buy)
    for o in sorted(rows, key=lambda o: (str(o.get("strategy")), str(o.get("since")))):
        if o.get("symbol") != sym or o.get("state") not in ALGO_CLOSED:
            continue
        mine = o is own
        if o.get("old") and not mine:
            continue                                                             # an old signal of others is no news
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
    sells = sum(1 for c in r.get("expert_calls") or [] if is_sell_call(c))
    if not neg and not sells:
        return []
    bits = ([f"{neg} negative company news item(s)"] if neg else []) + \
           ([f"{sells} expert sell/reduce call(s)"] if sells else [])
    return [{"code": "NEWS_NEGATIVE", "rule": "W6", "severity": "WATCH",
             "text": "Negative news in the last editions: " + ", ".join(bits) + ". A watch note, never a sale by itself."}]


def buy_for_lots(verdicts: list[str], room: dict | None, checked: list | None = None) -> dict | None:
    """wealth_core.buyForLots (D197, D198 (10)): the room of a stock counts only when every lot of it says HOLD, and never
    when the trailing-stop rule of a lot could not be checked (checked: False = missing data, a "but" too)."""
    if not room or not verdicts or any(v != "HOLD" for v in verdicts):
        return None
    return {**room, "state": "RULE_NOT_CHECKED"} if room.get("state") == "ROOM" and False in (checked or []) else room


def holding_verdict(alerts: list[dict], *, holding_type: str = "STOCK", buy: dict | None = None) -> dict:
    """SELL / TRIM / WATCH / BUY / HOLD / NOT_RATED from the alerts (wealth_core.holdingVerdict; fault 1 of batch 5).

    BUY (D197, BL-2) only where it would be HOLD and buy = {"state": "ROOM"} (wealth_core.roomInStock through buyForLots);
    SELL, TRIM, WATCH and NOT_RATED always win.

    SELL only for a code in SELL_RULE_CODES (Jay's D22a-c) or an algo code on a marked algo position. An alert
    with severity SELL and any other code is WATCH (fail closed). With a DEMERGER_CHECK alert the rank exit and
    the algo exits are not applied (G001 / G125), nor the price rules (stop-loss, trim) unless the alert is
    rank_only (every ex-date on or before the buy date). TRIM is never SELL. Batch 6A.4: no confidence label any more - the browser
    shows the same "Checks passed" pills as the list rows (checks_passed)."""
    alerts = [a for a in (alerts or []) if isinstance(a, dict)]
    codes = [a.get("code") for a in alerts]
    # G140 / G158: CASH_EVENT_CHECK (an unread dividend / rights amount after the buy date) is always price-only
    # 07-2: PRICE_JUMP_CHECK (an unexplained price jump after the buy date) too, and it switches the algo exits off
    dem = [a if a.get("code") == "DEMERGER_CHECK" else {"price_only": True} for a in alerts
           if a.get("code") in ("DEMERGER_CHECK", "CASH_EVENT_CHECK", "PRICE_JUMP_CHECK")]
    jump = "PRICE_JUMP_CHECK" in codes
    demerger = bool(dem)
    # G001 / G125 (B1-1): the rank exit and the algo exits read the false fall in the lookback whether the stock was
    # bought before or after the ex-date; the price rules only when the ex-date is after the buy date (an alert
    # with rank_only true = every ex-date is on or before the buy date). G134 (B2-3): an alert with price_only true
    # (the demerger is ADJUSTED in the series, the lot was bought before it, cost basis not checked) blocks the price
    # rules only - the rank and the algo exits are valid again.
    price_blocked = any(a.get("rank_only") is not True for a in dem)
    demerger = any(a.get("price_only") is not True for a in dem)
    live = [a for a in alerts if not ((price_blocked and a.get("code") in PRICE_RULE_CODES)
                                      or (demerger and a.get("code") in LOOKBACK_RULE_CODES)
                                      or (jump and a.get("code") in ALGO_SELL_CODES))]
    sell = [a for a in live if a.get("severity") == "SELL"
            and (a.get("code") in SELL_RULE_CODES or (a.get("code") in ALGO_SELL_CODES and a.get("algo_position") is True))]
    trim = [a for a in live if a.get("code") == "TRIM" and a.get("severity") == "TRIM"]
    watch = [a for a in live if a.get("severity") in ("WATCH", "SELL", "TRIM") and a not in sell and a not in trim]
    has_data = any(c in DATA_CODES for c in codes)
    if holding_type != "STOCK":
        verdict, basis = "NOT_RATED", []
    elif sell:
        verdict, basis = "SELL", sell
    elif trim:
        verdict, basis = "TRIM", trim
    elif watch or has_data:
        verdict, basis = "WATCH", watch + [a for a in alerts if a.get("code") in DATA_CODES and a not in watch]
    else:
        verdict, basis = "BUY" if isinstance(buy, dict) and buy.get("state") == "ROOM" else "HOLD", []
    return {"verdict": verdict, "rules": sorted({str(a.get("rule")) for a in basis if a.get("rule")}),
            "basis": [a.get("code") for a in basis], "codes": codes}


def _is_date(s) -> bool:
    """A real YYYY-MM-DD calendar date (wealth_core isDate)."""
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return False
    try:
        import datetime as _dt
        _dt.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def adjusted_demerger_alert(holding: dict, row: dict) -> dict | None:
    """G134 / G157 mirror of wealth_core.adjustedDemergerAlert: a 'DEMERGER_ADJUSTED <ex>' or 'DEMERGER_UNADJUSTED_OLD <ex>'
    (LA10-7) row flag (ex <= asof) and a lot bought before it (or no buy date) whose cost basis is not checked -> price_only
    DEMERGER_CHECK."""
    if holding.get("cost_basis_checked") is True:
        return None
    buy, asof = holding.get("buy_date"), (row.get("asof") if _is_date(row.get("asof")) else None)
    dates: list[str] = []
    old = False
    for f in row.get("flags") or []:
        p = str(f).split()
        if not p or p[0] not in ("DEMERGER_ADJUSTED", "DEMERGER_UNADJUSTED_OLD") or len(p) < 2 or not _is_date(p[1]) or (asof and p[1] > asof):
            continue
        if (not _is_date(buy) or buy < p[1]) and p[1] not in dates:
            dates.append(p[1])
            old = old or p[0] != "DEMERGER_ADJUSTED"
    if not dates:
        return None
    dates.sort()
    return {"code": "DEMERGER_CHECK", "rule": "DATA", "severity": "WATCH", "price_only": True, "dates": dates,
            "text": f"Check cost basis (demerger {', '.join(dates)}): " +
                    ("a part of the company became a share of its own and the price fell without a loss to you, but " if old
                     else "the price history is now adjusted for the demerger, but ") + ("your lot was bought before it" if _is_date(buy) else
                                        "your file has no buy date") +
                    ", so the average cost your broker shows may be on a different basis. The stop-loss and trim "
                    "are not applied to this lot until you check the cost split and add cost_basis_checked=yes to "
                    "its row in your holdings file. The weekly rank exit and a CONFIRMED red flag still apply."}


def cash_event_alert(holding: dict, row: dict | None) -> dict | None:
    """G140 / G157 / G158 mirror of wealth_core.cashEventAlert: an 'UNADJUSTED_CASH_EVENT <ex> <KIND>' row flag (an
    unread amount, published for a limited time; ex <= asof) after the buy date (or no buy date) -> CASH_EVENT_CHECK
    (price rules off; rank exit on)."""
    if not holding or holding.get("type") != "STOCK" or not row:
        return None
    buy, asof = holding.get("buy_date"), (row.get("asof") if _is_date(row.get("asof")) else None)
    dates: list[str] = []
    kinds: list[str] = []
    for f in row.get("flags") or []:
        p = str(f).split()
        if not p or p[0] != "UNADJUSTED_CASH_EVENT" or len(p) < 2 or not _is_date(p[1]) or (asof and p[1] > asof):
            continue
        if (not _is_date(buy) or p[1] > buy) and p[1] not in dates:
            dates.append(p[1])
            kinds.append("rights issue" if (p[2] if len(p) > 2 else "").lower() == "rights" else "dividend")
    if not dates:
        return None
    both = ", ".join(f"{k} {d}" for k, d in zip(kinds, dates))
    return {"code": "CASH_EVENT_CHECK", "rule": "DATA", "severity": "WATCH", "dates": sorted(dates),
            "text": f"Amount not read: {both}" + (" after your buy date" if _is_date(buy) else
                                                  " (no buy date in your file, so it cannot be ruled out)") +
                    ": NSE's text gives no amount, so the price history cannot be adjusted for it and the drop on that "
                    "date may not be a loss (you got the money). The stop-loss and trim are not applied across it for "
                    "a few weeks (the engine then compares again). The weekly rank exit and a CONFIRMED red flag still "
                    "apply."}


OLD_JUMP_DAYS = 400      # as wealth_core.js: with cost_basis_checked=yes an older jump no longer counts


def price_jump_alert(holding: dict, row: dict | None) -> dict | None:
    """07-2 / G034 mirror of wealth_core.priceJumpAlert: 'CA_RESIDUAL_REVIEW <date>' (or the store's UNEXPLAINED_MOVE) on
    the row after the buy date, or no buy date, or the reason without a dated flag -> PRICE_JUMP_CHECK (both stops, trim
    and algo exits off; the rank exit and a CONFIRMED red flag stay on)."""
    if not holding or holding.get("type") != "STOCK" or not row:
        return None
    buy, asof = holding.get("buy_date"), (row.get("asof") if _is_date(row.get("asof")) else None)
    dates: list[str] = []
    bare = False
    for f in list(row.get("flags") or []) + list(row.get("reasons") or []):
        p = str(f).split()
        if not p or p[0] not in ("CA_RESIDUAL_REVIEW", "UNEXPLAINED_MOVE"):
            continue
        if len(p) > 1 and _is_date(p[1]):
            dates.append(p[1])
        else:
            bare = True
    checked = (dt.date.fromisoformat(asof) - dt.timedelta(days=OLD_JUMP_DAYS)).isoformat() \
        if holding.get("cost_basis_checked") is True and asof else ""
    after = sorted({d for d in dates if (not _is_date(buy) or d > buy) and (not asof or d <= asof) and d >= checked})
    if not after and (dates or not bare):
        return None
    return {"code": "PRICE_JUMP_CHECK", "rule": "DATA", "severity": "WATCH", "dates": after,
            "text": "Check by hand: price may include a split or bonus. The price jumped"
                    + (f" on {', '.join(after)}" if after else "")
                    + (" after your buy date" if _is_date(buy) else " (no buy date in your file, so it cannot be ruled out)")
                    + " and NSE's list gives no event that explains it. Until it is checked, both stop-losses, the trim, "
                      "algo exits, gain and loss are off for this lot. Compare the quantity and average cost in your "
                      "broker app. Once checked, write cost_basis_checked=yes in that row of your holdings file: a "
                      "jump more than 400 days old then no longer switches the rules off. The weekly rank exit and a CONFIRMED red flag still apply."}


def demerger_alert(holding: dict, row: dict | None) -> dict | None:
    """G001 / G125 / G134 / G157 mirror of wealth_core.demergerAlert: 'DEMERGER_UNADJUSTED_REVIEW <ex>' on the row
    (flag or reason) -> DEMERGER_CHECK (rank exit and algo exits off; the price rules off too unless every ex-date is
    on or before the buy date = rank_only); else the adjusted-demerger alert."""
    if not holding or holding.get("type") != "STOCK" or not row:
        return None
    dates: list[str] = []
    bare = False
    for f in list(row.get("flags") or []) + list(row.get("reasons") or []):
        f = str(f)
        if not f.startswith("DEMERGER_UNADJUSTED_REVIEW"):
            continue
        parts = f.split()
        d = parts[1] if len(parts) > 1 else None
        if _is_date(d):
            if d not in dates:
                dates.append(d)
        else:
            bare = True
    adjusted = adjusted_demerger_alert(holding, row)
    if not dates and not bare:
        return adjusted
    buy, asof = holding.get("buy_date"), (row.get("asof") if _is_date(row.get("asof")) else None)
    after = [d for d in dates if not _is_date(buy) or (d > buy and (not asof or d <= asof))]
    if not after and not bare and adjusted:
        t = adjusted["text"]
        return {"code": "DEMERGER_CHECK", "rule": "DATA", "severity": "WATCH", "dates": sorted(dates + adjusted["dates"]),
                "text": f"Unadjusted demerger on {', '.join(dates)} (the weekly rank exit and algo exits are not "
                        "checked) and " + t[0].lower() + t[1:]}
    if not after and not bare:
        return {"code": "DEMERGER_CHECK", "rule": "DATA", "severity": "WATCH", "rank_only": True, "dates": sorted(dates),
                "text": f"Unadjusted demerger on {', '.join(dates)}, before your buy date: the price history still "
                        "holds the false fall, so the model cannot rank the stock and the weekly rank exit is not "
                        "checked (algo exits neither). The stop-loss and trim rules still apply (they compare prices "
                        "after the demerger), and so does a CONFIRMED red flag."}
    return {"code": "DEMERGER_CHECK", "rule": "DATA", "severity": "WATCH", "dates": sorted(after),
            "text": "Unadjusted demerger" + (f" on {', '.join(after)}" if after else "")
                    + (" after your buy date" if _is_date(buy) else " (no buy date in your file, so it cannot be ruled out)")
                    + ": the price drop on that date is not a loss. The stop-loss and trim rules are not applied "
                      "across it - check the cost basis your broker shows. The weekly rank exit and algo exits are not "
                      "checked while the false fall is in the price history (G001). A CONFIRMED red flag still applies."}
