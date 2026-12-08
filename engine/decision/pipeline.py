"""One engine run -> latest.json schema 2.1 (+ ledger events and side files to persist).

Run modes (cron in .github/workflows/daily_run.yml, UTC with IST in comments):
  morning  07:30 IST weekdays: reads news-facts + official red flags, decides, and is the ONLY mode that
           appends to the paper ledger (fills of earlier orders, then today's orders) and saves the
           rank snapshot used for prev_rank.
  evening  23:30 IST weekdays: same computation on the evening's prices -> provisional list; persists nothing.
  weekly   Saturday: rank-exit list for Monday (signal = the week's last close), expert scorecard and
           ledger summary saved to branch paper-ledger (weekly/<date>.json); no ledger orders.
Fail closed: a failing source is a status + banner + "no new buys", never a crash. Only a missing price
store (no prices at all) stops the run (StoreError -> exit 3, previous latest.json kept).
"""
from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path

import build_latest as bl
import fundamentals as fund_mod
import quality_lists
from decision import calendar as cal
from decision import latest21, ledger as led, newsfeed, prices, redfeed, rules, scorecard
from scoring import rank_universe
from sources.nse_mcp import IST, check_session

SCHEMA_VERSION = "2.1"
MODES = ("morning", "evening", "weekly")
GATE_REASONS = {"BELOW_OWN_EMA200", "NEWS_VETO_REVIEW_REQUIRED", "REGIME_NO_NEW_BUYS", "REGIME_UNKNOWN_NO_NEW_BUYS"}


def default_mode(now: dt.datetime) -> str:
    now = now.astimezone(IST)
    if now.weekday() >= 5:
        return "weekly"
    return "morning" if 4 <= now.hour < 13 else "evening"


def _excluded(sym, meta, reasons, missing, source, asof=None, decision="INSUFFICIENT_DATA", flags=(), close=None):
    """An unranked watchlist row. close = the stock's latest adjusted close dated `asof` (prices.symbol_prices
    last_close), published as components.price.close so the website's My Portfolio still shows P&L and the
    D22b stop-loss distances for a held stock the model cannot rank (e.g. LIQUIDITY_BOTTOM_10PCT). No close is
    known -> components stays empty (the website shows NEEDS_DATA); a price is never invented."""
    comp = {"price": {"close": round(close, 4)}} if isinstance(close, (int, float)) and close > 0 else {}
    return {"symbol": sym, **meta, "rank": None, "score": None, "decision": decision, "missing": list(missing),
            "reasons": list(reasons), "flags": list(flags), "components": comp, "real_trading_authorized": False,
            "source": source, "asof": asof}


def _relabel(rows: list[dict], tilts: dict, cfg: dict, regime_state: str) -> None:
    """Apply D18 rank tilts (already capped) and re-derive BUY/HOLD/AVOID with the same gates as scoring."""
    ranked = [r for r in rows if r["rank"] is not None]
    # a tilted stock takes the place it moved to (ties go to the stock that moved, so the move is the full +/-n)
    order = sorted(ranked, key=lambda r: (r["rank"] - tilts.get(r["symbol"], 0), -tilts.get(r["symbol"], 0), r["rank"]))
    for i, r in enumerate(order, start=1):
        t = tilts.get(r["symbol"])
        if t:
            r["flags"].append(f"SCORECARD_TILT_{t:+d}")
        r["rank"] = i
        r["reasons"] = [x for x in r["reasons"] if x not in GATE_REASONS]
        d = "BUY" if i <= cfg["top_n"] else "HOLD" if i <= cfg["hold_rank"] else "AVOID"
        if d == "BUY":
            price = (r.get("components") or {}).get("price") or {}
            if not price.get("above_ema200"):
                d = "HOLD"
                r["reasons"].append("BELOW_OWN_EMA200")
            if any(str(f).startswith("ADVERSE_EVENT:") for f in r["flags"]):
                d = "HOLD"
                r["reasons"].append("NEWS_VETO_REVIEW_REQUIRED")
            if d == "BUY" and regime_state != "RISK_ON":
                d = "HOLD"
                r["reasons"].append("REGIME_NO_NEW_BUYS" if regime_state == "RISK_OFF" else "REGIME_UNKNOWN_NO_NEW_BUYS")
        r["decision"] = d


NSE_OPEN = dt.time(9, 15)


def actions_valid_from(finished: dt.datetime, planned_session: str, holidays: dict) -> dict:
    """The NSE open the published actions are valid from (latest.json 2.1 actions_valid_from, Step 4A).

    The actions are worked out for the open of planned_session (the session after the signal close, D24). A run
    that finishes before that open (09:15 IST) is ON_TIME. A run that finishes at or after it (GitHub ran the
    backup cron 11-12 h late on 8 Dec 2026) is a LATE_RUN: the planned open is in the past, so the actions are
    valid from the next NSE open after the run finished (today's, if today is a session and it is before 09:15;
    else the next session in engine/config/nse_holidays.json). Never a past open."""
    finished = finished.astimezone(IST)
    planned = dt.date.fromisoformat(planned_session)
    if finished < dt.datetime.combine(planned, NSE_OPEN, IST):
        session, reason = planned, "ON_TIME"
    else:
        d = finished.date()
        session = d if (cal.is_session(d, holidays) and finished.time() < NSE_OPEN) else cal.next_session(d, holidays)
        reason = "LATE_RUN"
    return {"session_date": session.isoformat(),
            "open_ist": dt.datetime.combine(session, NSE_OPEN, IST).isoformat(timespec="seconds"),
            "reason": reason, "planned_session": planned.isoformat(),
            "run_finished_ist": finished.isoformat(timespec="seconds")}


def _prev_ranks(ledger_dir, asof: str) -> dict:
    if ledger_dir is None:
        return {}
    d = Path(ledger_dir) / "ranks"
    files = sorted(p for p in d.glob("*.json") if p.stem < asof) if d.exists() else []
    if not files:
        return {}
    try:
        return json.loads(files[-1].read_text(encoding="utf-8")).get("ranks") or {}
    except (OSError, ValueError):
        return {}


def run(*, now: dt.datetime, mode: str, model: dict, holidays: dict, universe_csv, store_dir, news_dir,
        ledger_dir, fundamentals_files, costs: dict, mf_codes=(), nav_get=None,
        redflag_cfg: dict, redflag_http=None, red_flags_file=None, persist: bool = False, synthetic: bool = False,
        tri_file=None, quality_scores: dict | None = None, clock=None) -> dict:
    """-> {"doc", "ledger_events", "side_files": {relative path: obj}, "notes": [...]}

    quality_scores: {symbol: engine/quality_lists.score() entry}; default = the newest committed NSE Indices
    quality-list snapshot (quality_lists.score_universe). Used when model quality_source = nse_quality_lists
    (Sir, 8 Dec 2026): a stale or missing snapshot -> every stock INSUFFICIENT_DATA, no new buys.
    clock: optional () -> aware datetime, read once before the paper-ledger deadline check; that time is both the
    S9 "recorded after the 09:15 open" test and actions_valid_from.run_finished_ist (default: now)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    now = now.astimezone(IST)
    label = "SYNTHETIC_TEST_ONLY" if synthetic else "NSE official MCP"
    status, notes = {}, []
    expected, naive = bl.session_dates(now, model, holidays)
    market_note = None
    if naive != expected and naive in (holidays or {}).get("dates", {}):
        market_note = (f"NSE trading holiday on {naive.isoformat()} ({holidays['dates'][naive]}); "
                       f"expected session moved back to {expected.isoformat()}")

    # ---------- 1. universe + store ----------
    universe = prices.load_universe(universe_csv)
    meta = {u["symbol"]: {"name": u["name"], "sector": u["sector"], "industry": u["industry"]} for u in universe}
    ps = prices.PriceStore(store_dir)                                  # StoreError -> caller (exit 3)
    syms = [u["symbol"] for u in universe]
    calendar = ps.calendar(syms)
    upto = [d for d in calendar if d <= expected.isoformat()]
    if not upto:
        raise prices.StoreError("the price store has no session on or before the expected session")
    asof = upto[-1]
    st, msg = check_session(asof, expected)
    stale_reasons = []
    if st != "ok":
        stale_reasons.append(f"STALE_DATA: {msg}")
    status["market_data_store"] = {"status": "ok" if st == "ok" else ("stale" if st == "stale" else "failed"),
                                   "error": None if st == "ok" else msg, "asof": asof,
                                   "target_session": ps.target_session(), "symbols": len(ps.manifest.get("symbols") or {})}
    execute_at = cal.next_session(asof, holidays).isoformat()
    weekly = cal.is_week_end_session(asof, holidays)
    sr = model["sell_rules"]

    # ---------- 2. liquidity + per-symbol prices ----------
    liq = prices.liquidity_screen(ps, syms, asof)
    status["liquidity_screen"] = {"status": "ok", "error": None, "asof": asof,
                                  **{k: liq["summary"][k] for k in ("ranked", "dropped", "missing", "eligible_count")}}
    liq_rank = {s: r.get("liquidity_rank") for s, r in liq["by_symbol"].items()}
    fund_rows, fprob, fres = bl.load_fundamentals_files(fundamentals_files, today=now.date())
    quality_source = model.get("quality_source", "fundamentals")
    qsc = {}
    if quality_source == "nse_quality_lists":
        # newest valid snapshot of the market-data store (weekly refresh, quality_lists/) or engine/config
        qsc = quality_scores if quality_scores is not None else quality_lists.score_universe(
            syms, today=now.date(), store_root=Path(store_dir) / quality_lists.STORE_SUBDIR)
        any_q = next(iter(qsc.values()), {}) if qsc else {}
        q_state = any_q.get("status") or "QUALITY_LISTS_MISSING"
        status["quality_lists"] = {"status": "ok" if q_state == "ok" else
                                   ("stale" if q_state == "QUALITY_LISTS_STALE" else "failed"),
                                   "error": any_q.get("error") if q_state != "ok" else None,
                                   "asof": any_q.get("asof"), "source": any_q.get("source"),
                                   "scored": sum(1 for v in qsc.values() if v.get("score") is not None),
                                   "non_zero": sum(1 for v in qsc.values() if v.get("score")),
                                   # additive (Step 4A): which snapshot, where from, last verified (S3 age base)
                                   "snapshot": any_q.get("asof"), "effective_from": any_q.get("effective_from"),
                                   "location": any_q.get("location"), "verified_on": any_q.get("verified_on")}
    for res in fres:
        status[fund_mod.KINDS[res["kind"]]["status_key"]] = fund_mod.status_entry(
            res, [{"symbol": u["symbol"], "is_financial": u["is_financial"]} for u in universe])

    # ---------- 3. newspapers + red flags ----------
    edition = cal.edition_date(now.date()).isoformat()
    fdoc, frep, ferr = newsfeed.load_day(news_dir, edition)
    papers = newsfeed.newspapers_section(edition, fdoc, frep, ferr)
    status["newspaper_reader"] = newsfeed.status_entry(edition, fdoc, frep, ferr)
    lookback = float(redflag_cfg.get("lookback_days", 30))
    window_docs = newsfeed.load_window(news_dir, edition, int(lookback) + 1)
    if red_flags_file:
        rf_doc = json.loads(Path(red_flags_file).read_text(encoding="utf-8"))
        rf_summary = {"official_enabled": ["file"], "official_ok": ["file"], "newspaper_files": len(window_docs),
                      "bad_facts_files": [], "counts": rf_doc.get("counts") or {}}
    else:
        rf_doc, rf_summary = redfeed.build(redflag_cfg, now=now, universe_csv=universe_csv,
                                           facts_docs=[d for _, d in window_docs], http=redflag_http)
    status.update(redfeed.pipeline_entries(rf_doc, rf_summary))
    rf_rows = redfeed.rows_for_latest(rf_doc)
    flags_by = redfeed.levels_by_symbol(rf_rows)
    tmp = Path(tempfile.mkdtemp()) / "red_flags.json"
    tmp.write_text(json.dumps(rf_doc), encoding="utf-8")
    red_events, red_news, status["red_flags_loader"] = bl.load_red_flags(
        tmp, now, float(model.get("red_flags_max_age_hours", 96)))
    feed_ok = bool(rf_summary["official_ok"]) or newsfeed.any_paper_read(papers)

    # ---------- 4. rank ----------
    reg = prices.regime(ps, asof, int(model.get("ema_span", 200)), label)
    status["nse_mcp_index"] = {"status": "ok" if reg.get("asof") == asof else "failed",
                               "error": None if reg.get("asof") == asof else f"NIFTY 50 last bar {reg.get('asof')}",
                               "asof": reg.get("asof")}
    scored, excluded, closes_by, price_flags, history_syms = [], [], {}, {}, set()
    for u in universe:
        sym, m = u["symbol"], meta[u["symbol"]]
        lr = liq["by_symbol"].get(sym) or {}
        p = prices.symbol_prices(ps, sym, asof, calendar, model)
        price_flags[sym] = p["flags"]
        if p["closes"]:
            closes_by[sym] = p["closes"]
        lc = p.get("last_close")
        if lc is not None:
            history_syms.add(sym)          # price_history also for unranked rows with a usable close (D22b trail)
        src = f"{label} get_stock_history (market-data store, split/bonus adjusted)"
        if lr.get("status") == "DROP_BOTTOM_10PCT":
            excluded.append(_excluded(sym, m, ["LIQUIDITY_BOTTOM_10PCT"], [], src, p["last"], "AVOID",
                                      [f"LIQUIDITY_RANK_{lr.get('liquidity_rank')}"], close=lc))
            continue
        if lr.get("status") != "KEEP":
            excluded.append(_excluded(sym, m, ["LIQUIDITY_DATA_MISSING"], ["liquidity"], src, p["last"], close=lc))
            continue
        if not p["ok"]:
            excluded.append(_excluded(sym, m, p["reasons"], p["missing"], src, p["last"], flags=p["flags"], close=lc))
            continue
        if u["is_financial"] and u["financial_type"] == "":
            excluded.append(_excluded(sym, m, ["LENDER_TYPE_UNRESOLVED"], ["financial_type"], src, p["last"], close=lc))
            continue
        f = fund_rows.get(sym, {})
        scored.append({"symbol": sym, "is_financial": u["is_financial"],
                       "quality": qsc.get(sym) or {"score": None, "status": "QUALITY_LISTS_MISSING"},
                       "fundamentals": {k: f.get(k) for k in bl.ALL_FUND_FIELDS}, "closes": p["closes"],
                       "news": {"feed_available": feed_ok, "events": red_events.get(sym, [])}})
    cfg = {"top_n": int(model["top_n"]), "hold_rank": int(model["hold_rank"]), "ema_span": int(model.get("ema_span", 200)),
           "quality_source": quality_source, "rank_method": model.get("rank_method", "zscore"),
           "financials_model": bool(model.get("financials_model", False)),
           "min_peer_group": int(model.get("min_peer_group", 1))}
    ranked = rank_universe(scored, regime=reg, weights=model["weights"], cfg=cfg) if scored else []

    # ---------- 5. scorecard (D18) + tilt ----------
    all_days = [(d, doc) for d in newsfeed.available_days(news_dir) if d <= edition
                for doc in [newsfeed.load_day(news_dir, d)[0]] if doc is not None]
    sc = scorecard.build(newsfeed.calls_from(all_days), bars_adj=ps.adj,
                         index_bars=ps.index(prices.BENCHMARK_INDEX_FILE), calendar=calendar, asof=asof,
                         cfg=model["scorecard"])
    tilts = scorecard.rank_tilts(sc, {r["symbol"]: r["rank"] for r in ranked}, model["scorecard"])
    if tilts:
        _relabel(ranked, tilts, cfg, reg["state"])

    # ---------- 6. freshness / kill switch ----------
    paused = bool(model.get("paused"))
    nnb = []
    if paused:
        nnb.append("PAUSED")
    if stale_reasons:
        nnb.append("STALE_DATA")
    if reg["state"] != "RISK_ON":
        nnb.append("REGIME_" + reg["state"])
    if not feed_ok:
        nnb.append("RED_FLAG_CHECK_INCOMPLETE")
    if quality_source == "nse_quality_lists" and status["quality_lists"]["status"] != "ok":
        nnb.append("QUALITY_LISTS_STALE" if status["quality_lists"]["status"] == "stale" else "QUALITY_LISTS_MISSING")
    try:
        ledger = led.Ledger(ledger_dir) if ledger_dir is not None else None
        status["paper_ledger"] = {"status": "ok" if ledger else "disabled",
                                  "error": None if ledger else "no paper-ledger checkout", "events": len(ledger.events) if ledger else 0}
    except led.LedgerError as e:
        ledger = None
        status["paper_ledger"] = {"status": "failed", "error": str(e)[:200]}
        nnb.append("LEDGER_INVALID")

    n_ranked = sum(1 for r in ranked if r["rank"] is not None)
    min_u = int(model.get("min_universe_for_buy", 100))
    prev = _prev_ranks(ledger_dir, asof)
    stale_buy_reason = {"PAUSED": "PAUSED_NO_NEW_BUYS", "STALE_DATA": "STALE_DATA_NO_NEW_BUYS",
                        "RED_FLAG_CHECK_INCOMPLETE": "RED_FLAG_CHECK_INCOMPLETE", "LEDGER_INVALID": "LEDGER_INVALID"}
    for r in ranked:
        sym = r["symbol"]
        r.update(meta[sym])
        r["prev_rank"] = prev.get(sym)
        if r["decision"] == "BUY" and n_ranked < min_u:
            r["decision"] = "HOLD"
            r["reasons"].append("UNIVERSE_TOO_SMALL")
        for fl in price_flags.get(sym, []):
            r["flags"].append(fl)
            if fl.startswith("DEMERGER_UNADJUSTED_REVIEW") and r["decision"] == "BUY":
                r["decision"] = "HOLD"
                r["reasons"].append("DEMERGER_UNADJUSTED_REVIEW")
        if r["decision"] == "BUY":
            for k in nnb:
                if k in stale_buy_reason:
                    r["decision"] = "HOLD"
                    r["reasons"].append(stale_buy_reason[k])
        f = fund_rows.get(sym)
        if f and f.get("stale"):
            r["flags"].append("FUNDAMENTALS_STALE")
        price = r["components"].setdefault("price", {})
        price.setdefault("close", round(closes_by[sym][-1], 4) if closes_by.get(sym) else None)
        e = ps.entry(sym)
        r.update(source=f"{label} get_stock_history (market-data store, split/bonus adjusted)", asof=asof,
                 fundamentals_source=(f or {}).get("source") or r["components"].get("quality_source"),
                 fundamentals_asof=(f or {}).get("asof") or r["components"].get("quality_asof"),
                 corporate_actions_applied=list((e.get("corporate_actions") or {}).get("applied") or []))
    for r in ranked + excluded:
        sym = r["symbol"]
        c = closes_by.get(sym) or []
        price = (r.get("components") or {}).get("price") or {}
        r["triage_inputs"] = {"rank": r["rank"],
                              "below_200dma": None if "above_ema200" not in price else not price["above_ema200"],
                              "return_12m_pct": round(100 * (c[-1] / c[-253] - 1), 2) if len(c) >= 253 else None,
                              "red_flags": sorted({e["type"] for e in red_events.get(sym, [])})}
        r.setdefault("prev_rank", prev.get(sym))
        ca = prices.corporate_actions_block(ps.entry(sym))
        if ca:
            r["corporate_actions"] = ca
    watch = sorted(ranked, key=lambda r: (r["rank"] is None, r["rank"] or 0, r["symbol"])) + \
        sorted(excluded, key=lambda r: r["symbol"])

    # ---------- 7. ledger, fills, decisions ----------
    start_value = float(model["paper_ledger"]["start_value_inr"])
    actions, orders, fills, to_persist = [], [], [], []
    finished = (clock() if clock else now).astimezone(IST)
    valid = actions_valid_from(finished, execute_at, holidays)
    late_orders = 0
    if ledger is not None:
        fills = rules.process_fills(ledger.events, ps, asof, holidays, start_value=start_value,
                                    liq_rank=liq_rank, costs=costs)
        # orders already recorded for THIS signal session (a re-run of the same morning) are decided again
        # and de-duplicated by order id, so a duplicate day publishes the same actions and appends nothing
        state = led.replay([e for e in ledger.events + fills
                            if not (e["event"] == "ORDER" and e.get("signal_date") == asof)], start_value)
        rows_by = {r["symbol"]: r for r in watch}
        views_today = newsfeed.views_for_day(fdoc, execute_at)
        calls = {}
        for v in views_today:
            if v["kind"] == "STOCK_CALL" and v.get("symbol"):
                calls.setdefault(v["symbol"], []).append(v)
        sv = newsfeed.sector_views(all_days,
                                   int(model["scorecard"].get("theme_expiry_trading_days", 60)),
                                   lambda day: sum(1 for d in calendar if day < d <= asof))
        actions, orders = rules.decide({
            "asof": asof, "execute_at": execute_at, "weekly": weekly, "paused": paused,
            "no_new_buys": bool(nnb), "rows": rows_by,
            "flags": flags_by, "state": state, "ps": ps, "sell_rules": sr, "start_value": start_value,
            "costs": costs, "label": label, "sector_views": sv, "calls": calls})
        if mode == "morning" and persist:
            deadline = dt.datetime.combine(dt.date.fromisoformat(execute_at), dt.time(9, 15), IST)
            new_orders = [o for o in orders if not ledger.has_order(o["order_id"])]
            if finished >= deadline and new_orders:
                notes.append(f"{len(new_orders)} order(s) for {asof} NOT recorded: run after the {execute_at} open "
                             "(a paper trade is never back-dated)")
                late_orders = len(new_orders)
                new_orders = []
            to_persist = fills + new_orders
    else:
        views_today = newsfeed.views_for_day(fdoc, execute_at)
        sv = []

    # ---------- 7b. late run: never imply a past open (Step 4A) ----------
    n_orders = sum(1 for e in to_persist if e["event"] == "ORDER")
    if n_orders:
        valid["paper_orders_session"] = execute_at
        valid["paper_orders_note"] = (f"{n_orders} paper order(s) recorded for the {execute_at} open "
                                      "(model portfolio, branch paper-ledger).")
    else:
        valid["paper_orders_session"] = None
        valid["paper_orders_note"] = (
            f"{late_orders} paper order(s) for the {execute_at} open NOT recorded: the run finished after that open "
            "(S9: a paper trade is never back-dated); the model portfolio does not trade them." if late_orders else
            "No paper orders recorded by this run" + ("." if mode == "morning" and persist else
                                                      f" (only a persisted morning run records orders; this is {mode})."))
    if valid["reason"] == "LATE_RUN":
        for a in actions:
            a["execute_at"] = f"open {valid['session_date']} (late run; planned open {execute_at} had passed)"
        notes.append(f"LATE_RUN: finished {valid['run_finished_ist']}, after the {execute_at} 09:15 open; "
                     f"actions valid from the {valid['session_date']} open")

    # ---------- 8. side files ----------
    side = {}
    if mode in ("morning", "weekly") and persist:
        side[f"ranks/{asof}.json"] = {"asof": asof, "ranks": {r["symbol"]: r["rank"] for r in ranked if r["rank"]}}
    if mode == "weekly" and persist:
        state_now = led.replay((ledger.events if ledger else []) + fills, start_value)
        total, _ = rules.nav(state_now, ps, asof)
        side[f"weekly/{asof}.json"] = {
            "signal_session": asof, "execute_at": execute_at,
            "rank_exit_list": [a for a in actions if a["rule"] in ("D22a", "D22f")],
            "buy_list": [a for a in actions if a["action"] == "BUY"],
            "scorecard": sc["rows"],
            "model_portfolio": {"value_inr": round(total, 2) if total is not None else None,
                                "start_value_inr": start_value, "positions": len(state_now["positions"]),
                                "return_pct_pre_tax_after_costs":
                                    round(100 * (total / start_value - 1), 3) if total is not None else None,
                                "note": "Paper ledger only; tax and the Nifty 50 TRI comparison come in Steps 4/6."}}

    # ---------- 9. assemble ----------
    navs, nav_status = bl.fetch_navs(list(mf_codes), get=nav_get, today=now.date()) if mf_codes else ([], {})
    status.update(nav_status)
    if synthetic:
        for n in navs:
            n["source"] = "SYNTHETIC_TEST_ONLY " + n["source"]
    hol = {"status": (holidays or {}).get("status", "disabled"), "error": (holidays or {}).get("error")}
    if hol["status"] == "ok" and expected.year not in holidays["years"]:
        hol = {"status": "stale", "error": f"no NSE holiday list for {expected.year} yet"}
    status["nse_holiday_calendar"] = hol
    status["rss_business_standard"] = {"status": "disabled", "error": bl.BLOCKED_FROM_CI}
    status["nse_filings_rss"] = {"status": "disabled", "error": bl.BLOCKED_FROM_CI}
    status["engine_mode"] = {"status": "ok", "error": None, "mode": mode, "weekly_check": weekly,
                             "orders_recorded": sum(1 for e in to_persist if e["event"] == "ORDER"),
                             "fills_recorded": sum(1 for e in to_persist if e["event"] in ("FILL", "CANCEL"))}
    doc = {
        "schema_version": SCHEMA_VERSION,
        "model": {k: model[k] for k in ("name", "weights", "top_n", "hold_rank", "min_universe_for_buy", "universe",
                                         "ema_span", "quality_source", "rank_method", "financials_model", "min_peer_group") if k in model}
                 | {"ranked_count": n_ranked},
        "generated_at_ist": now.isoformat(timespec="seconds"),
        "data_asof": asof,
        "paused": paused,
        "paused_reason": (model.get("paused_reason") or "Kill switch on: hold, no new buys") if paused else None,
        "freshness": {"expected_session": expected.isoformat(), "data_asof": asof, "is_stale": bool(stale_reasons),
                      "stale_reasons": stale_reasons, "no_new_buys": bool(nnb), "no_new_buys_reasons": nnb},
        "regime": reg,
        "actions": actions,
        "actions_valid_from": valid,
        "red_flags": latest21.sanitize(rf_rows, latest21.TEXT_LIMITS),
        "newspapers": latest21.sanitize(papers, latest21.TEXT_LIMITS),
        "newspaper_views": latest21.sanitize(views_today, latest21.TEXT_LIMITS),
        "sector_views": latest21.sanitize(sv, latest21.TEXT_LIMITS),
        "scorecard": latest21.sanitize(sc["rows"], latest21.TEXT_LIMITS),
        "scorecard_rules": sc["rules"],
        "performance": latest21.performance_block(bool(tri_file and Path(tri_file).exists())),
        "sell_rules": latest21.sell_rules(model),
        "tax_constants": latest21.tax_constants_for(asof, costs),
        "watchlist": watch,
        "price_history": prices.price_history(ps, sorted(set(closes_by) | history_syms), calendar, asof,
                                              int(model.get("price_history_sessions", 260))),
        "mf_navs": navs,
        "news": bl._news_section(red_news),
        "pipeline_status": {"expected_session": expected.isoformat(),
                            "market_open": False if market_note else (True if asof == expected.isoformat() else None),
                            **({"market_closed_reason": market_note} if market_note else {}),
                            "sources": status},
        "disclaimer": bl.DISCLAIMER + " Actions are for a MODEL (paper) portfolio, never Sir's holdings.",
    }
    mo = newsfeed.market_outlook(fdoc)
    if mo:
        doc["market_outlook"] = latest21.sanitize(mo, latest21.TEXT_LIMITS)
    if synthetic:
        doc["synthetic"] = True
    return {"doc": doc, "ledger_events": to_persist, "side_files": side, "notes": notes,
            "red_flags_doc": rf_doc}
