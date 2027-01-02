"""Writes the Today's-list sections into the website contract (audit batch 5, W7).

Usage (from the repo root):  python website/tests/make_contract_sections.py [--check]

website/data/contract_latest_2_1.json is the hand-kept contract between the engine and the website. This script
adds or refreshes ONLY the additive 2.1 sections of batch 5 - todays_list, stock_news, experts_themes and their
<section>_reason strings - plus the pages that read them (x-website-reads). Every other part of the file is left
byte for byte as it is. Re-running gives the identical file; --check exits 1 when the file on disk differs
(engine/tests/test_audit_b5_todays_list.py runs it). Schema stays 2.1: none of the sections is required, so a
file written before batch 5 still validates and the website then says "Today's list not published yet".
Stdlib only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "website" / "data" / "contract_latest_2_1.json"

DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
DATE_N = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"}
IST = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:30$"}
STR = {"type": "string"}
STR_N = {"type": ["string", "null"]}
NUM_N = {"type": ["number", "null"]}
INT_N = {"type": ["integer", "null"]}
BOOL = {"type": "boolean"}
# G262 (D141 (2)): the same labels as engine/validate_latest_json._PAGE_LABEL and
# engine/decision/newsfeed.PAGE_LABEL_PATTERN (engine/tests/test_g262c_contract_printed_label.py checks all three
# agree), anchored because the contract check uses re.search. Every page_label of the contract uses this pattern.
PAGE_LABEL_PATTERN = r"^(?:(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\))$"
PAGE_LABEL = {"type": ["string", "null"], "pattern": PAGE_LABEL_PATTERN,
              "description": "Citation as shown: 'p.14' = a PDF page (or Drive's page marker), 'sec.16' = a text "
                             "section of a paper read from its Drive text (audit OPS-08), 'p.7 (printed)' = the "
                             "paper's own printed page number, read by the Gemini reader (G113, G262)."}
CALL_TYPE = {"type": "string", "enum": ["derivatives"],
             "description": "Optional (audit 1, P9-12): a futures or options idea, no call on the share. Shown with that word, never "
                            "counted in the scorecard. Absent = a share call."}
PRINTED_PAGE = {"type": ["integer", "null"], "minimum": 1,
                "description": "Optional (G262): the paper's own printed page number (a whole number, 1 or more) when "
                               "the reader saw it on a PDF page; page_label then reads 'p.<printed_page> (printed)'. "
                               "page stays the PDF page (the key for sorting and matching). Absent = not known."}
SOURCE_CODE = {"type": ["string", "null"], "pattern": r"^(FE|ET|Mint|BS|MAG[1-9])$",
               "description": "FE, ET, Mint, BS or an extra source (magazine) MAG1..MAG9."}
MODE = {"type": "string", "enum": ["morning", "evening", "weekly"]}
SECTION_STATUS = {"type": "string", "enum": ["OK", "CARRIED_FORWARD", "MISSING"],
                  "description": "OK = built by the morning run from that morning's facts; CARRIED_FORWARD = an "
                                 "evening or weekly run on the edition already read; MISSING = no paper or magazine "
                                 "of the edition was read (rows of earlier editions may still be listed, each with "
                                 "its own date)."}
NEWS_STATE = {"type": "string", "enum": ["POSITIVE", "NEGATIVE", "NEUTRAL", "MISSING"]}
CONF = {"type": "string", "enum": ["HIGH", "MEDIUM", "LOW"]}
SUMMARY = {"type": ["string", "null"], "maxLength": 400, "description": "Own words, 40 words or fewer (AD7)."}


def obj(props: dict, required=(), description=None, extra=None) -> dict:
    out = {"type": "object"}
    if description:
        out["description"] = description
    out["properties"] = props
    if required:
        out["required"] = list(required)
    if extra is not None:
        out["additionalProperties"] = extra
    return out


def arr(items: dict, description=None, **kw) -> dict:
    out = {"type": "array", "items": items}
    if description:
        out["description"] = description
    out.update(kw)
    return out


SCORECARD_REF = {"type": ["object", "null"], "properties": {
    "calls_total": INT_N, "calls_resolved": INT_N, "hit_rate_shrunk_pct": NUM_N, "avg_excess_return_pct": NUM_N,
    "eligible_for_weight": {"type": ["boolean", "null"]}},
    "description": "The source's scorecard record (D18) or null when it has none yet."}
CALL = {"id": STR_N, "action": STR_N,
        "call": {"type": ["string", "null"], "enum": ["BUY", "SELL", "HOLD", "ACCUMULATE", "REDUCE", None]},
        "expert": STR_N, "firm": STR_N, "source_id": STR_N, "call_type": CALL_TYPE, "target": NUM_N, "stop_loss": NUM_N,
        "paper": SOURCE_CODE, "paper_name": STR_N, "page": INT_N, "page_label": PAGE_LABEL, "printed_page": PRINTED_PAGE,
        "date": DATE_N, "summary": SUMMARY, "scorecard": SCORECARD_REF}

NEWS_SOURCE_ROW = obj({
    "source": {"type": "string", "pattern": r"^(FE|ET|Mint|BS|MAG[1-9]|NSE_FILINGS|OFFICIAL_RED_FLAGS|HEADLINES)$"},
    "name": STR_N, "kind": {"type": "string", "enum": ["paper", "magazine", "filings", "official", "headlines"]},
    "status": {"type": "string", "enum": ["READ", "PARTIAL", "MISSING"],
               "description": "READ / PARTIAL as the reader says; a paper that is FAILED, NOT_RUN, MISSING or "
                              "AMBIGUOUS is MISSING here (an unreadable paper is not read)."},
    "reader_status": STR_N, "pages_read": INT_N, "pages_total": INT_N}, ["source", "kind", "status"])
NEWS_STATUS = obj({
    "overall": {"type": "string", "enum": ["READ", "PARTIAL", "MISSING"]},
    "layer": {"type": "string", "enum": ["OK", "FAILED"],
              "description": "FAILED = the per-stock news layer failed in this run: every row's news is MISSING."},
    "edition": DATE_N,
    "sources": arr(NEWS_SOURCE_ROW), "reader_published": BOOL, "filings_published": BOOL,
    "filings_state": {"type": "string", "enum": ["OK", "PARTIAL", "STALE", "FAILED", "MISSING"],
                      "description": "PARTIAL (additive, audit A AUD-A-01, 12 Dec 2026): today's filings file lists at "
                                     "least one failed NSE feed; the names are in filings_failed_feeds."},
    "filings_failed_feeds": arr(STR, description="Additive (AUD-A-01): the NSE filing feeds that failed today when "
                                                 "filings_state is PARTIAL (e.g. Financial Results, Reason For "
                                                 "Encumbrance); empty otherwise."),
    "filings_truncated_feeds": arr(STR, description="Additive (G138, 24 Dec 2026): the NSE filing feeds that held more "
                                                    "items than the tool reads (2,000) in a fetch of the day, so the rest "
                                                    "was not read. Not empty = the NSE_FILINGS pill is WARN and names "
                                                    "them; filings_state stays OK (no fault). Empty otherwise."),
    "official_failed_feeds": arr(STR, description="Additive (audit 02-5, 22 Dec 2026): the official red-flag feeds "
                                                  "(SEBI, RBI, IBBI) not read in this run. Not empty = every row's "
                                                  "RED_FLAGS pill is NOT_CHECKED and names them, never 'clear'."),
    "lookback_unread": arr(STR, description="Additive (last audit 1 LA03-1, 2 Jan 2027): the stored days whose file is there and "
                                            "cannot be read, so their red flags are missing. Not empty = every row without a flag "
                                            "has the RED_FLAGS pill NOT_CHECKED, never 'clear'."),
    "claude_free": dict(BOOL, description="true when neither the newspaper facts nor the NSE filing facts of the "
                                          "edition were published (W9: the list is built from the quant rank alone)."),
    "note": dict(STR, description="The plain banner line shown on Today.")},
    ["overall", "sources", "reader_published", "filings_published", "claude_free", "note"],
    "News for the edition, per source. overall counts papers and magazines only: READ = every one READ; PARTIAL "
    "= at least one READ or PARTIAL; MISSING = none (then every row's news is MISSING and its pill reads "
    "'Newspapers: not read today').")

NEWS_ITEM = obj({
    "kind": {"type": "string", "enum": ["EXPERT_CALL", "COMPANY_NEWS"]},
    "polarity": {"type": ["string", "null"], "enum": ["POSITIVE", "NEGATIVE", "NEUTRAL", None]},
    "counted": dict(BOOL, description="false = shown but not counted in the news score (an expert BUY call of a "
                                      "source without rank weight in the scorecard, D18)."),
    "rule": STR_N, "text": STR, "paper": SOURCE_CODE, "page_label": PAGE_LABEL, "printed_page": PRINTED_PAGE,
    "date": DATE_N},
    ["kind", "text", "paper", "date"])
THEME_REF = obj({"label": STR_N, "direction": STR_N, "paper": SOURCE_CODE, "page_label": PAGE_LABEL,
                 "printed_page": PRINTED_PAGE, "date": DATE_N})
ROW_NEWS = obj({
    "status": NEWS_STATE, "mentions": {"type": "integer"}, "score": {"type": "integer"},
    "items": arr(NEWS_ITEM, maxItems=4), "items_total": {"type": "integer"},
    "themes": arr(THEME_REF, maxItems=3), "themes_total": {"type": "integer"},
    "items_uncited": {"type": "integer"}, "note": STR_N},
    ["status", "mentions", "items"],
    "The stock's news over the last 5 editions: POSITIVE / NEGATIVE / NEUTRAL by the news score (expert calls with "
    "scorecard weight, D18, and company news), "
    "or MISSING when no paper or magazine of the edition was read. Every item has paper, page label and date.")
REASON = obj({"layer": {"type": "string", "enum": ["QUANT", "NEWS", "LIVE_PRICE"]}, "rule": STR, "text": STR,
              "source": STR_N, "asof": DATE_N}, ["layer", "rule", "text"],
             "One statement of the row with its rule, source and date (every recommendation is traceable).")
CHECK_PILL = obj({
    "id": {"type": "string", "enum": ["RANK", "REGIME", "RED_FLAGS", "DATA", "LIQUIDITY_SERIES", "LIVE_PRICE",
                                      "NEWSPAPERS", "NSE_FILINGS"]},
    "state": {"type": "string", "enum": ["PASS", "WARN", "FAIL", "NOT_CHECKED"]}, "text": STR},
    ["id", "state", "text"], "One fact about the stock or the data on the signal close (rules.checks).")
CHECKS = obj({
    "pills": arr(CHECK_PILL, minItems=8, maxItems=8), "passed": {"type": "integer"}, "total": {"type": "integer"},
    "failed": arr(STR), "warned": arr(STR), "not_checked": arr(STR)},
    ["pills", "passed", "total", "failed", "warned", "not_checked"],
    "Checks passed (batch 6A.4, review C1 #5; replaces the batch 5 confidence label): one pill per non-overlapping "
    "fact, re-derived by the validator from the raw sections (engine/decision/todays_list.py check_inputs + "
    "checks_passed; website wealth_core.js checkInputs + checksPassed; shared vectors). A pill only informs, warns or "
    "blocks - nothing upgrades a row; a BUY row has no FAIL pill.")
SOURCES = arr({"type": "string", "enum": ["QUANT"]})
CASE_CODES = ["RED_FLAG", "EXPERT_SELL", "RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "REGIME_NEAR",
              "NEGATIVE_NEWS", "SECTOR_AGAINST", "SECTOR_CROWDED", "MOMENTUM_ONLY", "MARKET_FALL"]
CASE_LINE = obj({
    "code": {"type": "string", "enum": CASE_CODES},
    "check": {"type": "integer", "minimum": 0, "maximum": 9,
              "description": "The check's place in the fixed order (1-9: 1 = RED_FLAG / EXPERT_SELL, 2 = "
                             "RESULTS_SOON, 3 = STRETCHED, 4 = HIGH_VOLATILITY, 5 = REGIME_NEAR, 6 = NEGATIVE_NEWS, "
                             "7 = SECTOR_AGAINST, 8 = SECTOR_CROWDED, 9 = MOMENTUM_ONLY; DH-3b order: stock and sector "
                             "facts before the concentration / model notes); 0 = the MARKET_FALL fallback line."},
    "text": STR, "number": NUM_N, "source": STR, "asof": DATE_N},
    ["code", "check", "text", "number", "source", "asof"],
    "One line of the case against the pick, with its key number and source. number is null only on a MARKET_FALL "
    "line of a row without a close.")
CASE_SKIP = obj({"code": {"type": "string", "enum": CASE_CODES + ["ALGO_EXIT"]}, "check": {"type": "integer"}, "reason": STR,
                 "partly_checked": {"const": True, "description": "Optional (last audit 1, 2 Jan 2027): the check was made, but not with every "
                                                                  "paper; reason names the papers that were not read, or only in part."}},
                ["code", "check", "reason"], "A check that could not run for missing data, and why (never guessed).")
SECTOR_TREND = obj({
    "state": {"type": "string", "enum": ["UP", "FLAT", "FALLING", "SHORT_HISTORY", "NO_DATA"]},
    "tag": {"type": ["string", "null"], "enum": ["against", None],
            "description": "'against' exactly when state is FALLING (Jay's addition S16); null otherwise."},
    "kind": {"type": "string", "enum": ["INDEX", "PROXY"]},
    "index": STR_N, "basis": STR_N, "members": INT_N, "close": NUM_N, "average": NUM_N, "average_prev": NUM_N,
    "sessions": {"type": "integer"}, "date": DATE_N, "source": STR, "reason": STR_N},
    ["state", "tag", "kind", "index", "close", "average", "average_prev", "date", "source", "reason"],
    "Optional (DH-3, G166, Jay's addition S16, D85): only a stock that passed every hard rule has it (a BUY row, a row the "
    "live-price guard moved to WATCH, a not_good_enough row) - the trend of the stock's sector on the signal close. INDEX = the NSE sectoral price index mapped to the "
    "stock's NSE industry (engine/config/sector_index_map.json, store index/ from NSE MCP get_index_history; a bank "
    "by its NSE basic industry: Nifty PSU Bank / Nifty Private Bank / Nifty Bank, else the Financial Services index "
    "with the reason in basis - DH-3b, G181); PROXY "
    "= the chained average daily return of the industry's member stocks (no index for it; index null, members = how "
    "many). FALLING = close below its 50-session average AND that average below its value 20 sessions earlier; UP = "
    "close above a rising average; FLAT = otherwise; SHORT_HISTORY (fewer than 70 sessions) and NO_DATA (no value on "
    "the signal close) carry a reason and no numbers. FALLING takes the Buy away (D196); it sizes nothing. Re-checked by "
    "the validator.")
GRADE_CHECK = obj({
    "check": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
    "state": {"type": "string", "enum": ["PASS", "WEAK", "MISSING"]},
    "reason": dict(STR, description="Why the check is MISSING (never guessed)."),
    "outage": dict({"type": "boolean"}, description="true = MISSING because its source is down for the whole list."),
    "trend_state": STR, "close": NUM_N, "sma200": NUM_N, "sector_state": STR,
    "pct": NUM_N, "p95": NUM_N, "cut": NUM_N}, ["check", "state"])
SETUP_GRADE = obj({
    "grade": {"type": "string", "enum": ["A+", "B", "WATCH", "INCOMPLETE"]},
    "checks": obj({k: GRADE_CHECK for k in ("trend", "sector", "stretch", "results", "volatility")}, description=(
        "The five fixed checks in this order: (1) trend clean (G147 monthly state not LONG_DOWNTREND and close above "
        "the 200-day average; trend_state / close / sma200 published), (2) sector aligned (the row's sector_trend: UP / "
        "FLAT PASS, FALLING WEAK, SHORT_HISTORY / NO_DATA MISSING), (3) not stretched (case-against check 3; pct / "
        "p95), (4) no results or board meeting on the day of the close or within 5 sessions after it (check 2), (5) volatility not in the top fifth "
        "(check 4; pct / cut). Each read from the check's own result, never the two-line display list.")),
    "weak": arr(STR), "missing": arr(STR), "incomplete": arr(STR), "text": STR,
    "display_only": {"const": True}, "basis": STR,
    "fault": dict({"type": "boolean"}, description="true = the grading step faulted on this row: INCOMPLETE with its "
                                                   "reason, the row itself unchanged."),
    "reason": STR},
    ["grade", "weak", "missing", "incomplete", "text"],
    "Optional (DH-4, G167, Jay's addition S17, D85): BUY rows, a row the live-price guard moved to WATCH and a "
    "not_good_enough row (the paper order of that stock carries the grade, D198) - the setup grade. A+ = all five checks PASS; B = exactly one WEAK or MISSING; WATCH = two or more; INCOMPLETE = "
    "a check MISSING because its source is down for the whole list (incomplete names it), so an outage never turns the "
    "list into WATCH by itself (D85 choice 2). Information only: it never removes, reorders or resizes a BUY, never "
    "changes a count, a label or the paper ledger; BUY orders and fills in ledger.jsonl carry it as a tag. Re-derived "
    "by the validator from the row's own sector_trend, case_against and the published numbers.")
SETUP_GRADE_CONFIG = obj({
    "halve_b_on_tickets": {"type": "boolean"},
    "show_min_closed_trades_per_grade": {"type": "integer"}, "adopt_min_closed_trades_per_grade": {"type": "integer"},
    "source": STR, "note": STR}, ["halve_b_on_tickets", "adopt_min_closed_trades_per_grade"],
    "Optional (DH-4, G167, D85 choice 1): the ticket switch from engine/config/model.json setup_grade - OFF. Only when "
    "true does the website halve a B grade's risk-sized ticket quantity once (floor) and give WATCH no quantity; it is "
    "proposed for adoption only at 60+ closed trades per grade AND Jay's yes. Never typed in the site or the profile.")
NSE_TICK = obj({
    "tick": dict(NUM_N, description="The NSE tick in Rs for this stock in for_month."),
    "basis_close": dict(NUM_N, description="The stock's RAW (traded, not adjusted) close on basis_date."),
    "basis_date": DATE,
    "for_month": {"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$",
                  "description": "The month the tick is for: the month of the next NSE session after the signal "
                                 "close (the order day)."},
    "source": STR, "effective_from": DATE_N},
    ["tick", "basis_close", "basis_date", "for_month", "source"],
    "Optional (DH-2b, G150; NSE circular NSE/CMTR/67133): the tick NSE uses for this stock in for_month, set from its "
    "close on the last trading day of the month before (basis_date) with the bands of tax_constants.values."
    "nse_tick_size (a price exactly at 1,000 / 5,000 / 10,000 / 20,000 takes the lower band's tick, 250 the upper's). "
    "Absent (reason in order_helper_skipped) when that close is not in the store, the next session is not known or "
    "no tick table is in force. Re-derived by the validator.")
ROW_PROPS = {
    "symbol": STR, "name": STR_N, "sector": STR_N, "rank": INT_N, "score": NUM_N, "quality_pct": NUM_N,
    "momentum_pct": NUM_N,
    "decision": dict(STR_N, description="The quant model's own label for the stock (watchlist[].decision)."),
    "close": NUM_N, "close_asof": DATE_N,
    "candidate_from": dict(SOURCES, description="Why the stock is on the list at all: QUANT = rank inside the buy "
                                                "band (batch 6A: algo signals are research only, Algo Lab page)."),
    "sources": dict(SOURCES, description="The BUY path the row passed: QUANT (watchlist BUY in the buy band). Empty "
                                         "on a WATCH row whose rank-model label is not BUY."),
    "news": ROW_NEWS, "checks": CHECKS,
    "stop_reference": dict(NUM_N, description="The D22b stop-loss rule applied to the last close (close x (1 - "
                                              "stop_loss_from_entry_pct)); a reference only - the buyer's own "
                                              "entry price decides."),
    "paper_ledger_action": STR_N, "real_trading_authorized": {"const": False},
    "case_against": arr(CASE_LINE, minItems=1, maxItems=2, description=(
        "Optional (DH-1, G145, Jay's addition S2, D85): BUY rows only (a row the live-price guard moved to WATCH keeps "
        "it) - one or two lines on why the pick could go wrong, the first two that apply of nine checks in a fixed "
        "order (rules.case_against); none applies -> one MARKET_FALL line with the D22b stop. Since BL-2 (D196) a BUY row "
        "has none of the six points that take a Buy away; what is left here is a note. Re-checked by the validator.")),
    "not_good_enough": arr(CASE_LINE, minItems=1, maxItems=6, description=(
        "Optional (BL-2, D196): WATCH rows only - the stock passed every hard rule, but Buy means no 'but'. One full line for "
        "every point that takes the Buy away (RESULTS_SOON, STRETCHED, HIGH_VOLATILITY, NEGATIVE_NEWS, SECTOR_AGAINST, "
        "MOMENTUM_ONLY, in this order); blocked_by = exactly these codes. A check that could not be made does not block: it "
        "is in case_against_skipped. The paper portfolio does not follow this stricter rule. Re-derived by the validator.")),
    "sector_trend": SECTOR_TREND,
    "setup_grade": SETUP_GRADE,
    "case_against_skipped": arr(CASE_SKIP, description="Optional (G145): the checks skipped for missing data, with "
                                                         "their reasons. Absent when every check could run."),
    "lows_10": arr(NUM_N, minItems=10, maxItems=10, description=(
        "Optional (DH-2b, G149, S6): BUY rows only (a row the live-price guard moved to WATCH keeps it) - the last 10 "
        "split/bonus-adjusted daily lows up to store_date, oldest first (market-data store, NSE official MCP)."
        " Website: the suggested stop min(min(lows_10) - atr14, entry - atr14), research only (D116 (6)).")),
    "atr14": dict(NUM_N, description="Optional (DH-2b, G149): ATR(14) of the same adjusted bars, Wilder smoothing "
                                     "(engine/algo/indicators.atr, the input of backtest family 3 swing_atr)."),
    "store_date": dict(DATE, description="Optional (DH-2b): the date of the last store bar used for lows_10 and "
                                         "atr14 (always the signal close, data_asof)."),
    "nse_tick": NSE_TICK,
    "order_helper_skipped": {"type": "object", "additionalProperties": STR,
                             "description": "Optional (DH-2b): lows_10 / atr14 / nse_tick that could not be worked "
                                            "out for this row -> the reason (never guessed). Absent when all three "
                                            "are present."},
    "label": {"type": "string", "enum": ["BUY", "WATCH"]},
    "blocked_by": arr(STR, "Blocking codes; empty on a BUY row."),
    "reason": STR, "reasons": arr(REASON),
    "is_new": dict(BOOL, description="BL-2 (D195): BUY rows only, and only when previous_list.state is OK: true = the stock was "
                                     "not on the Buy list of the trading day before."),
    "position": {"type": "integer"}}
BUY_ROW = obj({**ROW_PROPS, "label": {"const": "BUY"}, "blocked_by": arr(STR, maxItems=0),
               "sources": dict(SOURCES, minItems=1)},
              ["symbol", "rank", "label", "sources", "candidate_from", "news", "checks", "blocked_by", "reason",
               "reasons", "position", "real_trading_authorized"])
WATCH_ROW = obj({**ROW_PROPS, "label": {"const": "WATCH"}, "blocked_by": arr(STR, minItems=1)},
                ["symbol", "rank", "label", "sources", "candidate_from", "news", "checks", "blocked_by", "reason",
                 "reasons", "real_trading_authorized"])

KEPT_AT = dict(STR, description="Additive (last audit 1, 2 Jan 2027): only on a price kept from an earlier price check of the same morning, "
                                "because no newer one came: the time of that check. The price is judged by it.")
LIVE_QUOTE = obj({
    "ltp": NUM_N, "prev_close": NUM_N, "prev_close_source": STR, "upper_band": NUM_N, "quote_ts": STR_N,
    "signal_close": dict(NUM_N, description="Additive (audit 02-4, 22 Dec 2026): the close the list is built on. A "
                                            "previous close more than 1% away from it (split, bonus) makes the row "
                                            "WATCH with PRICE_MOVED_TOO_FAR and says so."),
    "error": STR_N, "state": {"type": "string", "enum": ["PASS", "FAIL", "NOT_CHECKED"]}, "why": STR,
    "move_pct": NUM_N,
    "tool": {"type": "string", "enum": ["cm_get_equity_stocks", "cm_get_stock_quote"],
             "description": "G176 (SW-2, D115 (6)): the NSE cm-market MCP tool that gave this quote - "
                            "cm_get_equity_stocks (the market-hours universe snapshot, live_prices) or "
                            "cm_get_stock_quote (the per-symbol fallback). Any other value fails the validator."},
    "checked_ist": KEPT_AT},
    ["ltp", "prev_close", "prev_close_source", "quote_ts", "state", "why", "move_pct"],
    "One BUY row's live quote at publish time (NSE cm-market MCP: the universe snapshot cm_get_equity_stocks, else "
    "cm_get_stock_quote; field tool) and the guard's verdict; the validator re-derives state, why and move_pct from "
    "these numbers (todays_list.guard_eval).")
LIVE_GUARD = obj({
    "status": {"type": "string", "enum": ["CHECKED", "PARTIAL", "NOT_CHECKED", "NOT_APPLICABLE"]},
    "reason": STR_N, "source": STR, "checked_ist": STR, "rule": STR,
    "config": obj({"basis": {"const": "judgement"}, "as_of": DATE_N, "review_by": DATE_N, "up_move_pct": NUM_N,
                   "down_move_pct": NUM_N, "near_upper_band_pct": NUM_N, "max_quote_age_s": NUM_N}, ["basis"]),
    "quotes": {"type": "object", "additionalProperties": LIVE_QUOTE},
    "moved": arr(STR)}, ["status", "source", "checked_ist", "config", "quotes", "moved"],
    "Additive (batch B3, step L.2): the live-price guard of the morning list: when it is published in market "
    "hours, or about 5 minutes after the open for a list from before it (D244). A BUY row that moved +3.5% or more, -5% or less since the previous close, or to within 1% of an "
    "upper price band given in the quote, is WATCH with PRICE_MOVED_TOO_FAR. Thresholds are judgement "
    "(engine/config/live_guard.json). A failed quote = NOT_CHECKED, never a block. Absent on evening and weekly lists.")
EXPERT_CALL_CITED = obj({"call": STR_N, "action": STR_N, "call_type": CALL_TYPE, "expert": STR_N, "firm": STR_N, "target": NUM_N,
                         "stop_loss": NUM_N, "paper": SOURCE_CODE, "paper_name": STR_N,
                         "page_label": PAGE_LABEL, "printed_page": PRINTED_PAGE, "date": DATE},
                        ["paper", "page_label", "date"])
EXPERT_CALLED_ROW = obj({
    "symbol": STR, "name": STR_N, "sector": STR_N,
    "in_universe": dict(BOOL, description="true = a row of watchlist[] (the NSE Nifty 500 universe file); false = "
                                          "resolved outside it (NSE equity list, NF-3): no rank, no gates of its own."),
    "rank": INT_N, "decision": STR_N, "quality_pct": NUM_N, "momentum_pct": NUM_N, "close": NUM_N,
    "close_asof": DATE_N, "label": {"const": "WATCH"},
    "blocked_by": arr(STR, minItems=1, description="OUTSIDE_BUY_BAND, NOT_RANKED or NOT_IN_UNIVERSE plus the "
                                                   "list's global blocks and the stock's own hard-rule gates."),
    "calls": arr(EXPERT_CALL_CITED, minItems=1), "calls_total": {"type": "integer"},
    "themes": arr({"type": "object"}), "news": ROW_NEWS, "checks": CHECKS, "reason": STR,
    "real_trading_authorized": {"const": False}},
    ["symbol", "in_universe", "rank", "label", "blocked_by", "calls", "real_trading_authorized"])

TODAYS_LIST = obj({
    "asof": DATE, "built_by_mode": MODE,
    "status": {"type": "string", "enum": ["FINAL", "PROVISIONAL"]},
    "signal_close": DATE, "published_ist": IST, "valid_from": DATE_N,
    "valid_reason": {"type": ["string", "null"], "enum": ["PRE_OPEN", "MARKET_HOURS", "AFTER_CLOSE", None]},
    "valid_note": STR_N,
    "live_price_note": dict(STR, description="Always: 'Signals use the close of <signal_close>; prices have moved "
                                             "since - check the live price before ordering.'"),
    "news_status": NEWS_STATUS,
    "buy_status": {"type": "string", "enum": ["OPEN", "BLOCKED"]},
    "buy_blocked_reasons": arr(STR), "buy_blocked_text": STR_N,
    "weekly_check": dict(BOOL, description="S5, D165: true only when the signal close is the week's last session "
                                           "(pipeline_status.sources.engine_mode.weekly_check): the paper portfolio "
                                           "buys on this close. The Buy list itself is made every trading day (D195)."),
    "weekly_check_text": STR_N,
    "weekly_check_missed": dict(DATE_N, description="Audit 1 (P3-4): the date of a weekly check that did not take place (weekly_check_text "
                                                    "says why), else null: neither the paper portfolio's buys nor the rank sells were checked."),
    "previous_list": obj({
        "state": {"type": "string", "enum": ["OK", "FIRST_LIST", "MISSING"]}, "session": DATE_N, "signal_close": DATE_N,
        "status": {"type": ["string", "null"], "enum": ["FINAL", "PROVISIONAL", None]}, "symbols": arr(STR), "note": STR},
        ["state", "session", "signal_close", "status", "symbols", "note"],
        "BL-2 (D195): what the New marks compare with - the Buy list of the trading day before (the list whose valid_from is "
        "this list's signal_close), as published after the live-price guard. FIRST_LIST = the file before was in the old "
        "weekly format; MISSING = no such list: then no row carries is_new. Every list from BL-2 on has this block (a list "
        "without it is in the old format). note = one plain sentence for the page."),
    "buy": arr(BUY_ROW), "watch": arr(WATCH_ROW),
    "counts": obj({"buy": {"type": "integer"}, "watch": {"type": "integer"},
                   "buy_new": dict(INT_N, description="BUY rows that are New (is_new, D195); null when previous_list.state "
                                                      "is not OK."),
                   "watch_not_good_enough": dict({"type": "integer"}, description="WATCH rows that passed every hard "
                                                 "rule but have a point against them (not_good_enough, D196)."),
                   "watch_surveillance_series": dict({"type": "integer"}, description="WATCH rows with the code "
                                                     "SURVEILLANCE_SERIES (latest bar in series BE / BZ, 6A.7)."),
                   "watch_price_moved": dict({"type": "integer"}, description="WATCH rows with the code "
                                             "PRICE_MOVED_TOO_FAR (live-price guard, batch B3 L.2)."),
                   "news": obj({k: {"type": "integer"} for k in ("POSITIVE", "NEGATIVE", "NEUTRAL", "MISSING")}),
                   "checks": {"type": "object", "description": "check id -> {PASS, WARN, FAIL, NOT_CHECKED} counts "
                                                               "over every row"}},
                  ["buy", "watch", "watch_not_good_enough"]),
    "rules": obj({"buy_sources": arr(STR), "weekly_check": STR, "algo": STR, "hard_rules": arr(STR), "never": STR,
                  "order": STR, "checks": STR, "entry": STR, "stop_loss": STR, "position_size": STR,
                  "not_good_enough": STR, "paper_ledger": STR, "status": STR, "live_price": STR, "expert_called": STR,
                  "case_against": STR, "sector_trend": STR, "order_helpers": STR, "setup_grade": STR},
                 ["hard_rules", "order", "checks", "weekly_check"]),
    "hard_rules_evidence": obj({"rule": STR, "text": STR, "source": STR_N, "asof": DATE_N}, ["text"]),
    "live_guard": LIVE_GUARD,
    "setup_grade_config": SETUP_GRADE_CONFIG,
    "case_against_fault": obj({
        "reason": {"type": "string", "enum": ["CONTEXT_FAILED", "ROW_FAILED"]},
        "error": STR, "symbols": arr(STR), "note": STR}, ["reason", "error", "symbols", "note"],
        "Optional (G221, Jay's yes 17 Dec 2026; D111, D124): present only when the display-only case-against step "
        "faulted. CONTEXT_FAILED = no BUY row was checked today (rules.case_against is then absent); ROW_FAILED = "
        "the BUY rows in symbols have no case_against lines. error = the exception class name only (never a message "
        "or a path). The list itself is unchanged; the site shows 'Case against: not checked today' with the note."),
    "expert_called": arr(EXPERT_CALLED_ROW, description=(
        "Optional (NF-3, G016, D65; register D103): every stock with an expert call in today's edition "
        "(experts_themes.experts with date = the edition, resolved to an NSE symbol) that is NOT a rank-model "
        "candidate (outside the buy band, unranked or outside the universe): its own analysed WATCH row with the "
        "list's gates and global blocks, news and checks (universe stocks), the cited calls and linked themes. Never "
        "a BUY; not part of buy[] / watch[], counts or list_hash. Re-checked by the validator. Website: SW-3.")),
    "expert_called_total": dict({"type": "integer"}, description="Rows before the cap of 150 (NF-3, G016)."),
    "honesty": obj({
        "rank_model": obj({"available": BOOL, "line": STR, "source": STR_N, "asof": DATE_N, "verdict": STR_N,
                           "failed_criteria": arr(STR)}, ["available", "line"]),
        "algo": obj({"available": BOOL, "line": STR, "source": STR_N}, ["available", "line"]),
        "checks": STR}, ["rank_model", "algo", "checks"],
        "What the labels do and do not claim (audit BT-02, BT-03): the rank model's backtest verdict line from "
        "engine/config/backtest_verdict.json, what an algo strategy marked 'Passed screen (not proven)' (status "
        "ACTIVE) means, and what the checks are."),
    "unresolved_red_flags": obj({"shown": {"type": "integer"}, "total": {"type": "integer"}, "note": STR},
                                ["shown", "total"]),
    "browser_side": obj({"computed": STR, "inputs": arr(STR), "rules": arr(STR)}, ["computed"],
                        "A description only: the verdicts for the reader's own stocks are worked out in the "
                        "browser from the public sections; nothing about them is in this file."),
    "list_hash": {"type": "string", "pattern": "^sha256:[a-p]{64}$"},
    "real_trading_authorized": {"const": False}, "note": STR},
    ["asof", "built_by_mode", "status", "signal_close", "published_ist", "live_price_note", "news_status",
     "buy_status", "buy_blocked_reasons", "weekly_check", "buy", "watch", "counts", "rules", "honesty", "list_hash",
     "real_trading_authorized"],
    "Additive in 2.1 (W7, Jay's decision 9 Dec 2026; audit batch 5; batch 6A): Today's list, the first screen of "
    "the website. buy[] = rank-model BUY candidates (watchlist BUY inside the buy band) that passed every hard rule "
    "(rules.hard_rules) and have none of the six points that take a Buy away (D196), on every trading day (D195: the "
    "paper portfolio buys only at the weekly check), ordered by quant rank; each row has its rank, news status with cited items, stop "
    "reference, reasons with source and date, and its 'Checks passed' pills (checks, rules.checks). watch[] = "
    "candidates that failed a hard rule or their own rank-model label, or that are not good enough (a point against them, "
    "not_good_enough), with blocked_by; fail closed: nothing in doubt is BUY. Algo signals are research only (review C1 #4): they are not rows of this list "
    "(Algo Lab page); an algo EXIT signal of a strategy that passed its screen still blocks a BUY (decision 25). A "
    "global block (regime not RISK_ON, paused, any no-new-buys reason incl. STALE_DATA and STORE_INCOMPLETE) empties "
    "buy[] and lists buy_blocked_reasons. News, expert calls and themes never lift a row into BUY. NOTHING about the "
    "reader's own stocks is here: SELL / TRIM / HOLD / WATCH for them is computed in the browser (browser_side). "
    "status FINAL = morning run; PROVISIONAL = evening or weekly run. list_hash = sha256 (hex digits written a-p) of "
    "signal_close, buy_blocked_reasons, weekly_check, buy, watch and rules: the same inputs give the same list and "
    "hash. A file without this section (written before batch 5, or a run where the list could not be built: "
    "todays_list_reason) is valid; the website then says 'Today's list not published yet'.")

# NR-2 (G019): news vs NSE filings, optional on company_news items (and, hand-kept, on red_flags rows)
FILING_MATCH = {"type": "string", "enum": ["MATCH", "RELATED", "NONE"],
                "description": "News vs NSE filings (G019): MATCH = a filing of the same stock and event type from 3 "
                               "days before to 1 day after the news date; RELATED = another filing of the stock in "
                               "that window; NONE = none (filing_match_reason says why). Evidence only: it never "
                               "changes a red-flag level (D20). Company news has no red-flag type, so never MATCH."}
FILING_REF = {"type": ["object", "null"], "properties": {"feed": STR, "date": DATE, "type": STR,
                                                          "link": {"type": "string", "pattern": "^https://"}},
              "description": "The filing found (MATCH / RELATED); null with NONE."}
FILING_MATCH_REASON = {"type": ["string", "null"],
                       "enum": ["FILINGS_MISSING", "FILINGS_NOT_CURRENT", "NO_FILING_IN_WINDOW", "NO_NEWS_DATE",
                                "NO_SYMBOL", "LINKER_FAILED", None],
                       "description": "Why filing_match is NONE (only then)."}

STOCK_NEWS = obj({
    "status": SECTION_STATUS, "built_by_mode": MODE, "edition": DATE_N, "asof": DATE_N, "sessions": arr(DATE),
    "symbols": {"type": "object", "additionalProperties": obj({
        "expert_calls": arr(obj(CALL), maxItems=6),
        "company_news": arr(obj({"id": STR_N, "category": STR_N,
                                 "polarity": {"type": ["string", "null"], "enum": ["POSITIVE", "NEGATIVE", "NEUTRAL", None]},
                                 "rule": STR_N, "paper": SOURCE_CODE, "paper_name": STR_N, "page": INT_N,
                                 "page_label": PAGE_LABEL, "printed_page": PRINTED_PAGE, "date": DATE_N,
                                 "summary": SUMMARY, "filing_match": FILING_MATCH, "filing_ref": FILING_REF,
                                 "filing_match_reason": FILING_MATCH_REASON}), maxItems=6),
        "red_flags": arr(obj({"type": STR_N, "level": {"type": ["string", "null"]}}), maxItems=6),
        "filings": arr(obj({"type": STR_N, "title": STR_N, "link": {"type": ["string", "null"], "pattern": "^https://"},
                            "published_ist": STR_N, "summary": SUMMARY}), maxItems=6),
        "news_balance": obj({k: {"type": "integer"} for k in ("POSITIVE", "NEGATIVE", "NEUTRAL")}),
        "counts": {"type": "object"}}, ["expert_calls", "company_news", "news_balance"])},
    "unresolved": {"type": "object"}, "rules": {"type": "object"}, "limits": {"type": "object"}, "note": STR_N},
    ["status", "built_by_mode", "edition", "sessions", "symbols"],
    "Additive in 2.1 (W6 wiring, audit batch 5): per NSE symbol of the universe, the newspaper items of the last 5 "
    "editions - expert calls with the source's scorecard record, company news with its POSITIVE / NEGATIVE / "
    "NEUTRAL class and the rule that gave it, the red-flag types and levels (evidence is in red_flags[]) and the "
    "NSE filing facts. Every row has paper, page label and date. Evidence only: it changes no decision. Read by "
    "Stock detail and, for the reader's own stocks, by the browser (a negative item is a watch note, never a sale).")

EXPERTS_THEMES = obj({
    "status": SECTION_STATUS, "built_by_mode": MODE, "edition": DATE_N, "sessions": arr(DATE),
    "experts": arr(obj({**CALL, "symbol": STR_N, "resolved": {"type": ["boolean", "null"]}, "company_text": STR_N,
                        "engine": obj({"rank": INT_N, "decision": STR_N, "quality_pct": NUM_N, "momentum_pct": NUM_N,
                                       "algo": arr(STR)})}), maxItems=150),
    "experts_total": {"type": "integer"},
    "themes": arr(obj({"theme": STR_N, "label": STR_N, "group": STR_N, "direction": STR_N, "kind": STR_N,
                       "subject_text": STR_N, "paper": SOURCE_CODE, "paper_name": STR_N, "page": INT_N,
                       "page_label": PAGE_LABEL, "printed_page": PRINTED_PAGE, "date": DATE_N, "summary": SUMMARY,
                       "expert": STR_N, "firm": STR_N,
                       "stocks_total": {"type": "integer"},
                       "stocks": arr({"type": "array", "minItems": 3, "maxItems": 3,
                                      "description": "[symbol, quant rank or null, match level]"}, maxItems=12)}),
                  maxItems=60),
    "themes_total": {"type": "integer"}, "algo_status": STR_N, "counts": {"type": "object"},
    "limits": {"type": "object"}, "note": STR_N},
    ["status", "built_by_mode", "edition", "experts", "themes"],
    "Additive in 2.1 (W6 wiring, audit batch 5): every expert stock call of the last editions next to the engine's "
    "own view of the stock (rank, label, percentiles, algo signals), and every theme a paper named with the related "
    "NSE stocks (best ranked first, capped). Evidence only (D18, D19): an expert call earns rank weight only through "
    "the scorecard and a theme never creates a BUY.")

MONTH_END_CLOSES = obj({
    "asof": DATE, "source": STR, "basis": STR, "months_max": {"const": 60}, "rule": STR,
    "symbols": {"type": "object", "additionalProperties": obj({
        "c": arr({"type": "array", "minItems": 2, "maxItems": 3,
                  "description": "[YYYY-MM, split/bonus-adjusted close of the month's last store session, the date "
                                 "of that close] (G216; a 2-item row is the form before SW-3c, read by the site)"},
                 minItems=1, maxItems=60, description="Oldest first."),
        "last_date": DATE, "last_partial": BOOL,
        "high_5y": {"type": "array", "minItems": 2, "maxItems": 2,
                    "description": "[highest adjusted daily close in the window, its date]"},
        "from": DATE,
        "gaps": arr({"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$"},
                    description="G216: months inside the window with no store bar - shown as missing, never as an "
                                "earlier close."),
        "early": arr({"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$"},
                     description="G216: complete months whose close is from before the month's last NSE session "
                                 "(the stock did not trade at the month end).")},
        ["c", "last_date", "last_partial", "high_5y", "from"])},
    "skipped": {"type": "object", "additionalProperties": STR}},
    ["asof", "source", "basis", "months_max", "symbols", "skipped"],
    "Optional, additive (DH-2b, G146; D119 (8)): for the BUY rows of todays_list, the month-end closes of up to the "
    "last 5 years (60 months) and the 5-year high, from the market-data store (NSE official MCP, split/bonus "
    "adjusted, not dividend adjusted - like price_history). The last month is partial (last_partial) when its close is "
    "before that month's last NSE session (NSE holidays skipped, G217). A series cut by an unadjusted demerger or a corporate-action residual starts at "
    "'from' (G001). Stocks without a trustworthy series are in skipped with the reason. Absent when the engine could "
    "not build it (pipeline_status.sources.month_end_closes failed). Validator cap 60,000 bytes compact "
    "(latest21.MONTH_END_MAX_BYTES, judgement: about 2.0 kB per stock with the dated months of SW-3c). Website: Stock detail monthly view (SW-3).")
NSE_TICK_SIZE = obj({
    "value": obj({"bands": arr(obj({"up_to": NUM_N, "upper_inclusive": BOOL, "tick": {"type": "number"}},
                                   ["up_to", "tick"]), minItems=1),
                  "basis": STR, "review": STR, "applies_to": STR, "band_rule": STR}, ["bands", "basis"]),
    "effective_from": DATE, "status": {"type": "string", "enum": ["VERIFIED", "SECONDARY", "ASSUMPTION", "VERIFY",
                                                                  "UNVERIFIED"]},
    "source": STR, "review_by": DATE, "valid_until": DATE, "expired": BOOL,
    "resolved_for": dict(DATE, description="DH-2b (I2): the order day (the next NSE session) the table was resolved "
                                           "for - the same table every BUY row's nse_tick used; expired is judged on "
                                           "it. Absent when resolved on tax_constants.resolved_for.")},
    ["value", "effective_from", "status", "source"],
    "Optional (DH-2b, G150): the NSE tick-size bands of NSE circular NSE/CMTR/67133 (13 Mar 2025, effective 15 Apr "
    "2025), copied from engine/config/costs_tax.json trading_costs_equity_delivery_nse.nse_tick_size. A band covers "
    "prices below up_to; upper_inclusive true also takes a price exactly at up_to; the last band has up_to null. NSE "
    "applies the band of the stock's close on the previous month's last trading day (value.basis), not the current "
    "price: each BUY row's own tick is todays_list.buy[].nse_tick. Absent when the costs file has no entry.")

# RN-5 (G155 S12, G071 page, G132 overlap (a)): the MF review block (engine/sources/mf_tracking.py review_block)
MF_ROLLING = obj({
    "status": {"type": "string", "description": "OK, NEW_FUND_LT_3Y / NEW_FUND_LT_5Y (fund younger than the window: no "
                                                "fund number) or NO_DATA"},
    "years": {"type": "integer", "enum": [3, 5]}, "windows": {"type": "integer"},
    "first_start": DATE_N, "first_end": DATE_N, "last_end": DATE_N, "min_pct": NUM_N, "median_pct": NUM_N,
    "max_pct": NUM_N, "compared": {"type": "integer"}, "beat_index_share_pct": NUM_N, "median_diff_pct": NUM_N,
    "index": {"type": ["object", "null"], "description": "The fund's own index TRI over the SAME windows as the fund "
              "(identical start and end dates; windows = compared, first_start .. last_end); null when the fund has "
              "no window (young fund); the index's history before the fund's first window is not used (lead ruling I1)"},
    "index_note": STR_N},
    ["status", "years", "windows", "min_pct", "median_pct", "max_pct"])
MF_FALL = obj({
    "status": {"type": "string", "enum": ["OK", "NO_FALL", "NO_DATA"]}, "min_fall_pct": {"type": "number"},
    "since": DATE_N, "to": DATE_N, "episodes_total": {"type": "integer"},
    "episodes": arr(obj({"peak": DATE, "trough": DATE, "recovered": DATE_N, "ongoing": BOOL,
                         "nifty_fall_pct": {"type": "number"}, "fund_fall_pct": NUM_N, "index_fall_pct": NUM_N,
                         "capture_pct": NUM_N, "note": STR_N},
                        ["peak", "trough", "recovered", "ongoing", "nifty_fall_pct", "fund_fall_pct", "capture_pct"]),
                    maxItems=12)},
    ["status", "episodes"])
MF_LIST = obj({
    "status": {"type": "string", "enum": ["OK", "MISSING", "FAILED"]}, "asof": DATE_N, "file": STR_N,
    "source_url": STR_N, "sha256": STR_N,
    "members": arr(obj({"symbol": STR, "isin": STR}, ["symbol"])),
    "weights": {"type": "null"}, "note": STR_N, "reason": STR_N},
    ["status", "members", "reason"])
MF_REVIEW = obj({
    "schema": {"const": "mf-review-1"}, "status": {"type": "string", "enum": ["OK", "NOT_COMPUTED"]},
    "computed_on": DATE_N, "stale": BOOL, "reason": STR_N, "source": STR,
    "core_indices": arr(STR), "core_basis": STR,
    "rules": obj({"rolling": STR, "fall_capture": STR, "overlap": STR, "guidance": STR}),
    "funds": {"type": "object", "description": "scheme_code -> the fund check; only published mf_navs rows with "
              "tracks (same tracks)", "additionalProperties": obj({
                  "tracks": STR, "computed_on": DATE_N, "rolling_3y": MF_ROLLING, "rolling_5y": MF_ROLLING,
                  "fall_capture": MF_FALL, "note": STR_N}, ["tracks", "rolling_3y", "rolling_5y", "fall_capture"])},
    "index_lists": {"type": "object", "description": "index name -> its niftyindices constituent list (overlap (a))",
                    "additionalProperties": MF_LIST}},
    ["schema", "status", "stale", "core_indices", "rules", "funds", "index_lists"],
    "Optional, additive (RN-5: G155 / Jay's S12, G071 page, G132): the weekly fund check of the published index funds "
    "(mf_navs rows with tracks) - rolling 3- and 5-year returns vs the fund's own index TRI and each Nifty 50 TRI fall "
    "of 10% or more vs the fund's fall over the same dates - computed by benchmarks-weekly from the same MFapi.in NAV "
    "history call as tracking_diff_1y and the committed niftyindices TRI files (engine/research/fund_check.py has the "
    "exact definitions), plus the niftyindices constituent lists the repo holds for overlap (a) (names only, no "
    "weights; a list not committed is MISSING with the reason). NOT_COMPUTED (no fund numbers) until the weekly file "
    "has a fund check. Guidance (worked out in the browser): CORE_HOLD, NO_NEW_MONEY (D168) or REVIEW. Absent when the run has "
    "no tracked NAV row or the block failed (pipeline_status.sources.mf_review). Validator cap 60,000 bytes compact "
    "(mf_tracking.REVIEW_MAX_BYTES). Website: Planner, MF review card.")

REASON_KEY = dict(STR_N, description="Why the section is absent from this file (the website shows it instead of "
                                     "the section; never SAMPLE text).")
WEEKLY_RANKS = dict(obj({"date": DATE, "sale_day": DATE, "ranks": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 1}},
                         "no_rank": arr(STR)}, ["date", "sale_day", "ranks", "no_rank"]),
                    description="Optional, additive (audit 1, P12-2; D250): the ranks of the last weekly check, on every list that is no weekly "
                                "check itself. A holding whose rank was worse than the hold rank on `date` stays SELL, with that date, until the "
                                "next check (D22a); the tax delay (D22f) is worked out for sale_day, the session after it. ranks = {symbol: rank}; "
                                "no_rank = stocks a gate had taken out of the ranking (a rank sell too). In neither = not checked on that day. "
                                "Absent = not known: a weak rank is then only WATCH.")
SECTIONS = {"weekly_ranks": WEEKLY_RANKS, "todays_list": TODAYS_LIST, "todays_list_reason": REASON_KEY, "stock_news": STOCK_NEWS,
            "stock_news_reason": REASON_KEY, "experts_themes": EXPERTS_THEMES, "experts_themes_reason": REASON_KEY,
            "month_end_closes": MONTH_END_CLOSES, "mf_review": MF_REVIEW}
ALGO_FROZEN_POSITIONS = {      # G359
    "type": "array",
    "items": {"type": "object", "required": ["symbol", "code", "reason", "valued_at_close_of"], "properties": {
        "symbol": {"type": "string"}, "code": {"type": "string", "enum": ["DATA_CHECK"]}, "reason": {"type": "string"},
        "valued_at_close_of": {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$"}}},
    "description": "G359 (additive; absent in a file written before 25 Dec 2026): the paper positions that are frozen because the "
                   "price before and after a demerger, a corporate action or an unexplained jump can not be compared (04-1, "
                   "AS-39): valued at the last known close, no exit and no fill until the factor is known. No quantity."}
ALGO_BLOCK_CODES = ("ALGO_EXIT_ACTIVE", "DATA_CHECK", "LATE_SIGNAL", "UNIVERSE_REMOVED_PENDING_REVIEW")
ALGO_OUTSIDE_SCREEN = {"const": True, "description":
    "Optional (audit 04-6): present only on an EXIT of a universe stock that is outside today's liquidity / data screen. "
    "Such a stock never gets a BUY; its exit is shown because Jay may hold it."}
ALGO_EXIT_NOT_CHECKED = arr(obj({"symbol": STR, "reasons": arr(STR)}, ["symbol", "reasons"]),
    "Optional (audit 04-6): every universe stock whose EXIT rules were NOT checked at this close, with the reason codes: "
    "the data-gate codes of the stock, NO_BAR_OR_DEMERGER_WINDOW (no bar on the close, or inside a demerger window) or "
    "OUTSIDE_SCREEN_CHECK_FAILED. No exit signal on these stocks is not an all-clear. Absent = an older file.")
READS = {"Today": ["todays_list", "todays_list_reason", "stock_news.symbols", "algo.signals", "algo.open_signals",
                   "algo.closed_signals", "algo.exit_signals", "algo.exit_not_checked",
                   "sell_rules", "pipeline_status.sources.engine_mode.weekly_check", "weekly_ranks", "watchlist", "red_flags",
                   "regime", "freshness"],
         "My Portfolio": ["weekly_ranks"],
         "Stock detail": ["stock_news", "stock_news_reason"],
         "Experts & Market": ["experts_themes", "experts_themes_reason"],
         "Planner": ["mf_navs", "mf_review"]}


def apply(contract: dict) -> dict:
    props = contract["properties"]
    for k, v in SECTIONS.items():
        props[k] = v
    # DH-2b (G150): the optional tick table inside the hand-kept tax_constants section
    props["tax_constants"]["properties"]["values"]["properties"]["nse_tick_size"] = NSE_TICK_SIZE
    # G245 (D129 (3)): the stock's DH-2b tick on each live price (hand-kept live_prices section), for SELL / TRIM limits
    props["live_prices"]["properties"]["prices"]["additionalProperties"]["properties"]["checked_ist"] = KEPT_AT
    props["live_prices"]["properties"]["prices"]["additionalProperties"]["properties"]["nse_tick"] = dict(
        NSE_TICK, description="Optional (G245, D129 (3)): the stock's NSE tick for for_month by the DH-2b rule (raw "
                              "close on the last session of the month before the order day, tax_constants.values."
                              "nse_tick_size bands), from the evening price store. The website rounds Jay's SELL / "
                              "TRIM limit DOWN on it, only in for_month; absent = the limit stays in paise with a "
                              "note. Re-derived by the validator.")
    # G262 (D141 (2)): the two hand-kept newspaper citations (red_flags[] evidence, newspaper_views[]) use the same
    # page-label pattern as the sections above (only these keys are touched). newspaper_views[] also describes the
    # optional printed_page; red_flags[] evidence allows it (no additionalProperties: false) but its property list
    # is pinned by engine/tests/test_website_v4.py::test_contract_c1_c2_c3_alignment, so it is described there
    # only together with that test.
    for o in (props["red_flags"]["items"]["properties"]["evidence"]["items"], props["newspaper_views"]["items"]):
        o["properties"]["page_label"]["pattern"] = PAGE_LABEL_PATTERN
    props["newspaper_views"]["items"]["properties"]["printed_page"] = PRINTED_PAGE
    props["red_flags"]["items"]["properties"]["evidence"]["items"]["properties"]["printed_page"] = PRINTED_PAGE
    # Audit 04-1 / 04-4 / 04-5 / 04-6: the additive facts of the hand-kept algo section
    algo = props["algo"]["properties"]
    for part in ("signals", "open_signals"):
        codes = algo[part]["items"]["properties"]["blocked_by"]["items"]["x-known-codes"]
        codes += [c for c in ALGO_BLOCK_CODES if c not in codes]
    algo["signals"]["items"]["properties"]["outside_screen"] = ALGO_OUTSIDE_SCREEN
    algo["exit_not_checked"] = ALGO_EXIT_NOT_CHECKED
    algo["subledgers"]["items"]["properties"]["frozen_positions"] = ALGO_FROZEN_POSITIONS
    reads = contract["x-website-reads"]
    for page, keys in READS.items():
        cur = [k for k in reads.get(page, []) if k not in keys]
        reads[page] = (keys + cur) if page == "Today" else (cur + keys)
    return contract


def render(contract: dict) -> str:
    return json.dumps(contract, indent=1, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cur = CONTRACT.read_text(encoding="utf-8")
    new = render(apply(json.loads(cur)))
    if "--check" in argv:
        print("contract sections up to date" if new == cur else "contract sections DIFFER: run this script")
        return 0 if new == cur else 1
    CONTRACT.write_text(new, encoding="utf-8")
    print(f"wrote {CONTRACT} ({len(new)} bytes): " + ", ".join(SECTIONS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
