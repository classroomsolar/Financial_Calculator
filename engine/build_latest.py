"""Build the public-safe website/data/latest.json (schema 2.0) from cron-safe sources.

Inputs (all public, all committed):
  config/watchlist.csv      symbols to rank (is_financial=yes -> bank/NBFC peer group, D16 proposed)
  config/mf_watchlist.csv   public AMFI scheme codes
  config/model.json         weights, top_n, hold_rank, min_universe_for_buy, regime index,
                            min_peer_group, financials_model, data_ready_hour_ist
  config/nse_holidays.json  NSE trading holidays, copied only from NSE's own circulars
  inputs/fundamentals.csv   ROE/ROCE/OCF-PAT/DE/pledge/PE with source + asof per row
  inputs/fundamentals_financials.csv   banks/NBFCs: ROA/ROE/GNPA/NNPA/CRAR/pledge/PB
                            (header only -> every stock is honestly INSUFFICIENT_DATA)
                            loading and validation live in fundamentals.py
  inputs/red_flags.json     red-flag document of the run (engine/redflags); adverse events act as a veto only

Never reads holdings or the user profile. The output never says whether Sir owns a stock.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import fundamentals as fund_mod
from news_dedupe import dedupe
from scoring import ADVERSE_EVENT_TYPES, rank_universe, regime_state
from sources.mf_nav import fetch_navs
from sources.net import HttpError
from sources.nse_mcp import (IST, McpError, SourceDataError, adjust_for_corporate_actions,
                             check_session, expected_session)

ENGINE = Path(__file__).resolve().parent
SCHEMA_VERSION = "2.0"
FUND_FIELDS = fund_mod.NON_FINANCIAL_FIELDS                       # kept for old callers
ALL_FUND_FIELDS = tuple(dict.fromkeys(fund_mod.NON_FINANCIAL_FIELDS + fund_mod.FINANCIAL_FIELDS))
HOLIDAYS_FILE = ENGINE / "config" / "nse_holidays.json"
SOURCE_ERRORS = (McpError, SourceDataError, HttpError, OSError, ValueError, KeyError)
DISCLAIMER = ("Research output only. Not investment advice. No orders are placed. "
              "NSE data is used for information and learning; AMFI and MFapi.in for NAVs.")
# CODE-18 (audit 9 Dec 2026): the 07:45 / 10:30 digest task is retired; the 09:30 reader task's filings step reads
# the NSE filings RSS and publishes the facts to branch filings-facts (D30).
BLOCKED_FROM_CI = ("blocked from GitHub Actions (tested 7 Dec 2026); read by the 09:30 reader task's filings step "
                   "instead")


class NseUnavailable(Exception):
    """No usable NSE data at all: the caller must keep the previous latest.json."""


# ---------- input loaders ----------
def load_watchlist(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]
    out, seen = [], set()
    for r in rows:
        sym = r["symbol"].strip().upper()
        if sym in seen:
            raise ValueError(f"duplicate symbol {sym} in {path}")
        seen.add(sym)
        out.append({"symbol": sym, "is_financial": (r.get("is_financial") or "").strip().lower() in ("yes", "true", "1")})
    return out


def load_model(path) -> dict:
    m = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("name", "weights", "top_n", "hold_rank", "regime_index"):
        if k not in m:
            raise ValueError(f"model.json missing '{k}'")
    return m


def load_mf_codes(path) -> list[str]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [r["scheme_code"].strip() for r in csv.DictReader(fh) if (r.get("scheme_code") or "").strip()]


def _num(v):
    v = (v or "").strip()
    if v == "":
        return None
    return float(v)


def load_fundamentals(path, today: dt.date | None = None) -> tuple[dict, list[str]]:
    """-> ({symbol: row}, problems). Thin wrapper over fundamentals.load (kind from the header)."""
    res = fund_mod.load(path, today=today)
    problems = ([res["file_error"]] if res["file_error"] else []) + res["problems"]
    return res["rows"], problems


def load_fundamentals_files(paths, today: dt.date | None = None) -> tuple[dict, list[str], list[dict]]:
    """Load several fundamentals files -> (merged rows, all problems, per-file results for pipeline_status)."""
    results = [fund_mod.load(p, today=today) for p in paths]
    merged = fund_mod.merge(results)
    problems = [x for r in results for x in ([r["file_error"]] if r["file_error"] else []) + r["problems"]]
    return merged, problems, results


def load_holidays(path=HOLIDAYS_FILE) -> dict:
    """NSE trading holidays -> {"dates": {date: description}, "years": {year,...}, "status", "error", "source_url"}.

    Only a file with status VERIFIED (copied from NSE's own circulars) is used; anything else
    means "holidays unknown" and a holiday then shows up as stale data, as before."""
    p = Path(path) if path else None
    empty = {"dates": {}, "years": set(), "source_url": None}
    if p is None or not p.exists():
        return empty | {"status": "disabled", "error": "no NSE holiday file"}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        if doc.get("status") != "VERIFIED":
            return empty | {"status": "disabled", "source_url": doc.get("source_url"),
                            "error": f"holiday list status {doc.get('status')!r}, not VERIFIED: not used"}
        dates = {}
        for year, items in (doc.get("years") or {}).items():
            for it in items:
                d = dt.date.fromisoformat(it["date"])
                if str(d.year) != str(year):
                    raise ValueError(f"{it['date']} listed under {year}")
                dates[d] = str(it.get("description") or "NSE trading holiday")
        # Batch O (O.3): special sessions NSE announces by circular (e.g. Muhurat trading on a weekend). They are
        # NOT normal sessions for the engine's calendar (signals, fills); they only tell the session cross-check
        # that NSE bars on that date are expected.
        special = {}
        for year, items in (doc.get("special_sessions") or {}).items():
            for it in items:
                d = dt.date.fromisoformat(it["date"])
                if str(d.year) != str(year):
                    raise ValueError(f"special session {it['date']} listed under {year}")
                special[d] = str(it.get("description") or "NSE special session")
        return {"dates": dates, "years": {int(y) for y in (doc.get("years") or {})}, "status": "ok",
                "error": None, "source_url": doc.get("source_url"), "special": special,
                "valid_until": {int(y): v for y, v in (doc.get("valid_until") or {}).items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return empty | {"status": "failed", "error": f"unreadable holiday file: {type(e).__name__}: {e}"[:200]}


def session_dates(now: dt.datetime, model: dict, holidays: dict | None) -> tuple[dt.date, dt.date]:
    """-> (expected session skipping listed holidays, naive expected session ignoring holidays)."""
    ready = int(model.get("data_ready_hour_ist", 18))
    hol = set((holidays or {}).get("dates") or {})
    return expected_session(now, ready, hol), expected_session(now, ready)


def load_red_flags(path, now: dt.datetime, max_age_hours: float) -> tuple[dict, list[dict], dict]:
    """-> (events by symbol, news items, status). A stale file is still applied: a veto only removes BUYs."""
    p = Path(path) if path else None
    if p is None or not p.exists():
        return {}, [], {"status": "disabled", "error": "no red-flags file for this run"}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {}, [], {"status": "failed", "error": f"unreadable red-flags file: {e}"[:200]}
    gen = doc.get("generated_at_ist")
    if not gen:
        return {}, [], {"status": "disabled", "error": "red-flags file has never been written (it came from the retired market digest; the daily run builds its own red flags)"}
    try:
        gen_t = dt.datetime.fromisoformat(gen)
        if gen_t.tzinfo is None:
            raise ValueError("generated_at_ist needs a timezone")
    except ValueError as e:
        return {}, [], {"status": "failed", "error": f"bad generated_at_ist: {e}"}
    by_sym, news, bad, unmapped = {}, [], 0, set()
    for it in doc.get("items") or []:
        try:
            t = dt.datetime.fromisoformat(it["published_ist"])
            if t.tzinfo is None or not all(it.get(k) for k in ("title", "link", "source", "type")) \
                    or not str(it["link"]).startswith("https://"):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            bad += 1
            continue
        sym = (it.get("symbol") or "").strip().upper()
        typ = it["type"].strip()
        if typ not in ADVERSE_EVENT_TYPES and typ != "none":
            unmapped.add(typ)
        if sym:
            by_sym.setdefault(sym, []).append({"type": typ})
        news.append({k: it[k] for k in ("title", "link", "source", "published_ist")} |
                    {"symbol": sym or None, "type": typ,
                     **({"summary": it["summary"]} if it.get("summary") else {})})
    age_h = (now - gen_t).total_seconds() / 3600
    errs = []
    if bad:
        errs.append(f"{bad} item(s) skipped (missing title/link/source/type, non-https link or no timezone)")
    if unmapped:
        errs.append("types not in the veto list (shown, no veto): " + ", ".join(sorted(unmapped)))
    state = "ok"
    if age_h > max_age_hours:
        state = "stale"
        errs.insert(0, f"red-flags file is {age_h:.0f} h old (limit {max_age_hours:.0f} h); still applied as a veto")
    return by_sym, news, {"status": state, "error": "; ".join(errs) or None, "asof": gen}


# ---------- helpers ----------
def _excluded_row(sym, reasons, missing, source, asof=None):
    return {"symbol": sym, "rank": None, "score": None, "decision": "INSUFFICIENT_DATA", "missing": missing,
            "reasons": reasons, "flags": [], "components": {}, "real_trading_authorized": False,
            "source": source, "asof": asof}


def _months_back(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    return dt.date(y, m + 1, min(d.day, 28))


def _news_section(items):
    if not items:
        return []
    out = []
    for c in dedupe(items):
        h = c["head"]
        row = {"title": h["title"], "link": h["link"], "source": h["source"], "published_ist": h["published_ist"],
               "symbol": h.get("symbol"), "type": h.get("type"), "also_reported_by": c["sources"],
               "duplicates": len(c["duplicates"])}
        if h.get("summary") and len(h["summary"].split()) <= 60:
            row["summary"] = h["summary"]
        out.append(row)
    return out


# ---------- main builder ----------
def build(client, *, watchlist, mf_codes, fundamentals, fundamentals_problems, red_flags_path, model, now,
          nav_get=None, synthetic=False, fundamentals_results=None, holidays=None) -> dict:
    """fundamentals_results: per-file results from load_fundamentals_files (pipeline_status per file).
    holidays: load_holidays() result; None = holidays unknown (pre-holiday-list behaviour)."""
    now = now.astimezone(IST)
    expected, naive = session_dates(now, model, holidays)
    market_note = None
    if naive != expected and naive in (holidays or {}).get("dates", {}):
        market_note = (f"NSE trading holiday on {naive.isoformat()} ({holidays['dates'][naive]}); "
                       f"expected session moved back to {expected.isoformat()}")
    months = int(model.get("history_months", 14))
    label = "SYNTHETIC_TEST_ONLY" if synthetic else "NSE official MCP"
    status: dict = {}

    try:
        client.initialize()
    except SOURCE_ERRORS as e:
        raise NseUnavailable(f"NSE MCP initialize failed: {type(e).__name__}: {e}") from e

    # 1) regime: NIFTY 50 vs its 200-EMA
    regime, data_asof = {"state": "UNKNOWN", "close": None, "ema200": None, "index": model["regime_index"]}, None
    try:
        # The 200-EMA is seeded with a 200-day simple average, so it needs a long run-in to settle:
        # 24 months (~490 sessions) instead of the 14 months used for stock momentum.
        idx = client.index_history(model["regime_index"], int(model.get("index_history_months", months)))
        st, msg = check_session(idx[-1]["date"], expected)
        status["nse_mcp_index"] = {"status": st, "error": None if st == "ok" else msg, "asof": idx[-1]["date"]}
        if st != "failed":
            regime = regime_state([r["close"] for r in idx], int(model.get("ema_span", 200)))
            regime.update(index=model["regime_index"], source=f"{label} get_index_history", asof=idx[-1]["date"],
                          sessions=len(idx))
            data_asof = idx[-1]["date"]
    except SOURCE_ERRORS as e:
        status["nse_mcp_index"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}

    # 2) prices, corporate actions, adjustment
    red_by_sym, red_news, status["red_flags_digest"] = load_red_flags(
        red_flags_path, now, float(model.get("red_flags_max_age_hours", 96)))
    feed_ok = status["red_flags_digest"]["status"] in ("ok", "stale")
    ca_from = _months_back(expected, months + 1).isoformat()
    universe, excluded, closes_by, applied_by, asof_by = [], [], {}, {}, {}
    price_err, ca_err, stale = [], [], []
    # Cross-check: the last bar of each history must equal NSE's own latest quote for that session.
    quotes, quote_err = {}, {}
    if watchlist:
        try:
            quotes, quote_err = client.bulk_quote([w["symbol"] for w in watchlist])
        except SOURCE_ERRORS as e:
            status["nse_mcp_quotes"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
    mismatch, not_compared = [], []
    for w in watchlist:
        sym = w["symbol"]
        try:
            bars = client.stock_history(sym, months)
        except SOURCE_ERRORS as e:
            price_err.append(f"{sym}: {type(e).__name__}: {e}"[:160])
            excluded.append(_excluded_row(sym, ["PRICE_SOURCE_FAILED"], ["price_history"], label))
            continue
        last = bars[-1]["date"]
        st, msg = check_session(last, expected)
        if st == "failed":
            stale.append(f"{sym}: {msg}")
            excluded.append(_excluded_row(sym, ["STALE_PRICES"], ["price_history_current"], label, last))
            continue
        if st == "stale":
            stale.append(f"{sym}: {msg}")
        q = quotes.get(sym)
        if q and q.get("date") != last:
            # Different sessions cannot be compared; say so instead of reporting the check as ok.
            not_compared.append(f"{sym}: quote date {q.get('date')} vs history date {last}, not compared")
        elif q and abs(float(q["close"]) - float(bars[-1]["close"])) > 0.005:
            mismatch.append(f"{sym}: quote {q['close']} vs history {bars[-1]['close']} on {last}")
            excluded.append(_excluded_row(sym, ["QUOTE_HISTORY_MISMATCH"], ["price_history_reconciled"], label, last))
            continue
        try:
            acts = client.corporate_actions(sym, ca_from, expected.isoformat())
        except SOURCE_ERRORS as e:
            ca_err.append(f"{sym}: {type(e).__name__}: {e}"[:160])
            excluded.append(_excluded_row(sym, ["CORPORATE_ACTIONS_UNVERIFIED"], ["corporate_actions"], label, last))
            continue
        try:
            adj, applied = adjust_for_corporate_actions(bars, acts)
        except SourceDataError as e:
            ca_err.append(f"{sym}: {e}"[:160])
            excluded.append(_excluded_row(sym, ["CORPORATE_ACTIONS_UNVERIFIED"], ["corporate_action_factor"], label, last))
            continue
        closes_by[sym], applied_by[sym], asof_by[sym] = [b["close"] for b in adj], applied, last
        f = fundamentals.get(sym, {})
        universe.append({"symbol": sym, "is_financial": w["is_financial"],
                         "fundamentals": {k: f.get(k) for k in ALL_FUND_FIELDS}, "closes": closes_by[sym],
                         "news": {"feed_available": feed_ok, "events": red_by_sym.get(sym, [])}})
        data_asof = max(data_asof or last, last)

    n_ok = len(universe)
    if watchlist and n_ok == 0 and status["nse_mcp_index"]["status"] == "failed":
        raise NseUnavailable("NSE MCP returned no usable index or stock data")
    status["nse_mcp_prices"] = {
        "status": "disabled" if not watchlist else ("failed" if n_ok == 0 else
                                                    ("stale" if price_err or stale else "ok")),
        "error": "; ".join(price_err + stale)[:600] or None, "asof": max(asof_by.values()) if asof_by else None}
    if "nse_mcp_quotes" not in status and watchlist:
        unchecked = sorted(s for s in quote_err if s in {w["symbol"] for w in watchlist})
        status["nse_mcp_quotes"] = {"status": "failed" if mismatch else ("stale" if unchecked or not_compared
                                                                         else "ok"),
                                    "error": "; ".join(mismatch + not_compared +
                                                       [f"{s}: no quote ({quote_err[s]})"[:80]
                                                        for s in unchecked])[:600] or None}
    status["nse_mcp_corporate_actions"] = {"status": "failed" if ca_err and len(ca_err) == len(watchlist) else
                                           ("stale" if ca_err else ("ok" if watchlist else "disabled")),
                                           "error": "; ".join(ca_err)[:600] or None}
    if fundamentals_results is not None:
        for res in fundamentals_results:
            status[fund_mod.KINDS[res["kind"]]["status_key"]] = fund_mod.status_entry(res, watchlist)
    else:                                   # old callers: one merged dict, no per-file detail
        status["fundamentals_file"] = {
            "status": ("stale" if fundamentals_problems else "ok") if fundamentals else
                      ("failed" if fundamentals_problems else "disabled"),
            "error": "; ".join(fundamentals_problems)[:400] or (None if fundamentals else "no sourced rows yet"),
            "rows": len(fundamentals),
            "symbols_missing": [w["symbol"] for w in watchlist if w["symbol"] not in fundamentals]}
    hol_status = {"status": (holidays or {}).get("status", "disabled"),
                  "error": (holidays or {}).get("error") or (None if holidays else "holiday list not supplied")}
    if hol_status["status"] == "ok" and expected.year not in holidays["years"]:
        hol_status = {"status": "stale", "error": f"no NSE holiday list for {expected.year} yet; "
                                                  "a holiday will show as stale data"}
    if holidays and holidays.get("source_url"):
        hol_status["source"] = holidays["source_url"]
    status["nse_holiday_calendar"] = hol_status

    # 3) rank
    cfg = {"top_n": int(model["top_n"]), "hold_rank": int(model["hold_rank"]), "ema_span": int(model.get("ema_span", 200)),
           "financials_model": bool(model.get("financials_model", False)),
           "min_peer_group": int(model.get("min_peer_group", 1))}
    ranked = rank_universe(universe, regime=regime, weights=model["weights"], cfg=cfg) if universe else []
    n_ranked = sum(1 for r in ranked if r["rank"] is not None)
    min_u = int(model.get("min_universe_for_buy", 100))
    for r in ranked:
        sym = r["symbol"]
        if r["decision"] == "BUY" and n_ranked < min_u:
            r["decision"] = "HOLD"
            r["reasons"].append("UNIVERSE_TOO_SMALL")
        c = closes_by[sym]
        price = r["components"].get("price", {})
        r["triage_inputs"] = {
            "rank": r["rank"],
            "below_200dma": None if "above_ema200" not in price else not price["above_ema200"],
            "return_12m_pct": round(100 * (c[-1] / c[-253] - 1), 2) if len(c) >= 253 else None,
            "red_flags": sorted({e["type"] for e in red_by_sym.get(sym, [])}),
        }
        f = fundamentals.get(sym)
        if f and f.get("stale"):
            r["flags"].append("FUNDAMENTALS_STALE")
        r.update(source=f"{label} get_stock_history (split/bonus adjusted)", asof=asof_by[sym],
                 fundamentals_source=(f or {}).get("source"), fundamentals_asof=(f or {}).get("asof"),
                 corporate_actions_applied=applied_by[sym])
    for r in excluded:
        r["triage_inputs"] = {"rank": None, "below_200dma": None, "return_12m_pct": None,
                              "red_flags": sorted({e["type"] for e in red_by_sym.get(r["symbol"], [])})}
    watch = ranked + excluded

    # 4) NAVs
    navs, nav_status = fetch_navs(mf_codes, get=nav_get, today=now.date()) if mf_codes else ([], {})
    status.update(nav_status)
    if synthetic:
        for n in navs:
            n["source"] = "SYNTHETIC_TEST_ONLY " + n["source"]

    status["rss_business_standard"] = {"status": "disabled", "error": BLOCKED_FROM_CI}
    status["nse_filings_rss"] = {"status": "disabled", "error": BLOCKED_FROM_CI}

    doc = {
        "schema_version": SCHEMA_VERSION,
        "model": {k: model[k] for k in ("name", "weights", "top_n", "hold_rank", "min_universe_for_buy",
                                         "universe", "ema_span", "financials_model", "min_peer_group") if k in model} | {"ranked_count": n_ranked},
        "generated_at_ist": now.isoformat(timespec="seconds"),
        "data_asof": data_asof,
        "regime": regime,
        "watchlist": watch,
        "mf_navs": navs,
        "news": _news_section(red_news),
        "pipeline_status": {"expected_session": expected.isoformat(),
                            "market_open": False if market_note else
                            (True if data_asof == expected.isoformat() else None),
                            **({"market_closed_reason": market_note} if market_note else {}),
                            "sources": status},
        "disclaimer": DISCLAIMER,
    }
    if synthetic:
        doc["synthetic"] = True
    return doc
