"""Daily job: fetch -> rank -> build latest.json (schema 2.0) -> validate. Standard library only.

Usage (from the repo root):
  python engine/run_daily.py --dry-run            # offline, SYNTHETIC inputs, writes engine/reports/
  python engine/run_daily.py --dry-run --live     # real sources, but writes engine/reports/ only
  python engine/run_daily.py --out website/data/latest.json   # the scheduled job

Sources (RESEARCH_UPGRADE_SPEC.md 2.0, tested from GitHub Actions 7 Dec 2026):
  NSE official MCP endpoint (prices, index, corporate actions), AMFI NAVAll + MFapi (NAVs),
  red-flags file from the 07:45 digest (NSE filings RSS / BS RSS are blocked from GitHub).
A failed source never aborts the run: it is recorded in pipeline_status and the affected
rows fail closed (INSUFFICIENT_DATA / regime UNKNOWN). The validator decides the exit code.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
REPO = ENGINE.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from build_latest import build_document  # noqa: E402
from scoring import regime_state  # noqa: E402
from sources import mf_nav  # noqa: E402
from sources.manual_inputs import load_fundamentals, load_red_flags  # noqa: E402
from sources.nse_mcp import (McpError, NseMcpClient, SessionDateError, TransportError,  # noqa: E402
                             check_session_date, previous_weekday, price_moving_actions)
import validate_latest_json  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
EVENING_CUTOFF = dt.time(20, 0)   # after this IST, today's bhavcopy session is expected
INDEX_MONTHS = 24                 # ~490 sessions: EMA-200 well past its seed
STOCK_MONTHS = 15                 # ~310 sessions: covers the 253 the model needs
WEBSITE_OUT = REPO / "website" / "data" / "latest.json"
DRYRUN_OUT = ENGINE / "reports" / "latest_dryrun.json"
NET_ERRORS = (McpError, TransportError, SessionDateError, ValueError, KeyError, TypeError)


def expected_session(now_ist: dt.datetime) -> str:
    d = now_ist.date()
    if d.weekday() < 5 and now_ist.time() >= EVENING_CUTOFF:
        return d.isoformat()
    return previous_weekday(d).isoformat()


def st(status, error=None, **extra):
    return {"status": status, "error": (str(error)[:300] if error else None), **extra}


def collect_market(client: NseMcpClient, cfg: dict, now_ist: dt.datetime, sources: dict, log):
    """Regime + per-stock inputs from the NSE MCP endpoint."""
    expected = expected_session(now_ist)
    session, market_open = None, None
    regime = {"state": "UNKNOWN", "close": None, "ema200": None, "source": None, "asof": None}
    index = cfg.get("index", "Nifty 50")
    try:
        snap = client.index_snapshot(index, "today")
        session = snap["session_date"]
        market_open = session == expected
        sources["nse_mcp_session"] = st("ok" if market_open else "stale",
                                        None if market_open else
                                        f"NSE reported session {session}, expected {expected} "
                                        "(holiday or not yet published)", session=session, expected=expected)
        hist = client.index_history(index, months=INDEX_MONTHS, end_date="today")
        check_session_date(hist[-1]["date"] if hist else None, session, "index history")
        regime = regime_state([r["close"] for r in hist])
        regime.update(source="nse_mcp_bhavcopy:get_index_history", asof=session)
        if regime["close"] is not None and abs(regime["close"] - snap["close"]) > 0.005:
            raise McpError(f"index history close {regime['close']} != snapshot close {snap['close']}")
        sources["nse_mcp_index"] = st("ok", None, sessions=len(hist))
    except NET_ERRORS as e:
        regime = {"state": "UNKNOWN", "close": None, "ema200": None, "source": None, "asof": None}
        sources["nse_mcp_index"] = st("failed", e)
        sources.setdefault("nse_mcp_session", st("failed", e, expected=expected))
    log(f"regime {regime['state']} session {session} expected {expected}")

    symbols = [s["symbol"].upper() for s in cfg["stocks"]]
    quotes = {}
    if session:
        try:
            q = client.bulk_quote(symbols, expected_session=session)
            quotes = q["quotes"]
            bad = {**q["stale"], **{m: None for m in q["missing"]}}
            sources["nse_mcp_quotes"] = st("ok" if not bad else "stale",
                                           f"not current: {bad}" if bad else None, count=len(quotes))
        except NET_ERRORS as e:
            sources["nse_mcp_quotes"] = st("failed", e)
    else:
        sources["nse_mcp_quotes"] = st("failed", "no session date from the index snapshot")

    stocks, hist_fail, ca_fail = [], [], []
    for spec in cfg["stocks"]:
        sym = spec["symbol"].upper()
        row = {"symbol": sym, "closes": None, "is_financial": bool(spec.get("is_financial")),
               "extra_missing": [], "extra_reasons": [], "flags": [], "asof": session}
        stocks.append(row)
        if not session:
            row["extra_missing"].append("price_history_unavailable")
            continue
        try:
            bars = client.stock_history(sym, months=STOCK_MONTHS, end_date="today")
            if not bars or bars[-1]["date"] != session:
                row["extra_missing"].append("price_history_not_current")
                row["extra_reasons"].append("NOT_CURRENT_GATE")
                continue
            closes = [b["close"] for b in bars]
            if sym not in quotes or abs(quotes[sym]["close"] - closes[-1]) > 0.005:
                row["extra_missing"].append("quote_history_reconciliation")
                row["flags"].append("QUOTE_HISTORY_MISMATCH" if sym in quotes else "QUOTE_MISSING")
            row["closes"] = closes
        except NET_ERRORS as e:
            hist_fail.append(f"{sym}: {str(e)[:80]}")
            row["extra_missing"].append("price_history_fetch_failed")
            continue
        try:
            ca = client.corporate_actions(sym, bars[0]["date"], bars[-1]["date"])
            moving = price_moving_actions(ca["actions"], bars[0]["date"], bars[-1]["date"])
            if moving:
                row["extra_missing"].append("corporate_action_adjustment")
                row["extra_reasons"].append("CORPORATE_ACTION_GATE")
                row["flags"] += [f"UNADJUSTED_{a.get('actionType', 'CA')}:{a['exDate']}" for a in moving]
            if ca["warning"]:
                row["flags"].append("CORPORATE_ACTIONS_INCOMPLETE")
        except NET_ERRORS as e:
            ca_fail.append(f"{sym}: {str(e)[:80]}")
            row["extra_missing"].append("corporate_actions_unverified")
            row["extra_reasons"].append("CORPORATE_ACTION_GATE")
    n = len(cfg["stocks"])
    sources["nse_mcp_history"] = st("ok" if not hist_fail else ("failed" if len(hist_fail) == n else "stale"),
                                    "; ".join(hist_fail) or None)
    sources["nse_mcp_corporate_actions"] = st("ok" if not ca_fail else "stale", "; ".join(ca_fail) or None)
    return regime, stocks, session, market_open


def run(*, out: Path, dry_run: bool, live: bool, red_flags_path, fundamentals_path, config_path,
        now_ist: dt.datetime | None = None, log=print, client=None, fetch=None, sleep=None) -> int:
    """client/fetch: injectable transports for tests (default: the real endpoints)."""
    now_ist = now_ist or dt.datetime.now(IST)
    synthetic = dry_run and not live
    if synthetic:
        import dry_run_fixtures as fx
        cfg = fx.watchlist_config()
        client = NseMcpClient(fx.SyntheticMcp(dt.date.fromisoformat(expected_session(now_ist))),
                              sleep=lambda s: None)
        fetch = fx.synthetic_fetch(dt.date.fromisoformat(expected_session(now_ist)))
        red_flags_path, fundamentals_path = fx.write_manual_inputs(ENGINE / "reports" / "dry_run_inputs", now_ist)
        source_label = fx.SRC
    else:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        client = client or NseMcpClient()
        fetch = fetch or mf_nav.http_get
        source_label = "nse_mcp_bhavcopy"
    if not dry_run and out.resolve() != WEBSITE_OUT.resolve():
        log(f"note: writing to {out}")
    if dry_run and out.resolve() == WEBSITE_OUT.resolve():
        log("REFUSED: a dry run never writes website/data/latest.json")
        return 2

    sources = {
        "nse_filings_rss": st("disabled", "blocked from GitHub (7 Dec 2026 probe); red flags come via the 07:45 digest"),
        "rss_business_standard": st("disabled", "HTTP 403 from GitHub (7 Dec 2026 probe); headlines come via the 07:45 digest"),
    }
    regime, stocks, session, market_open = collect_market(client, cfg, now_ist, sources, log)

    flags_by_sym, news, sources["red_flags_digest"] = load_red_flags(red_flags_path, now=now_ist)
    funds, sources["fundamentals"] = load_fundamentals(fundamentals_path)
    for s in stocks:
        s["red_flags"] = flags_by_sym.get(s["symbol"], [])
        s["fundamentals"] = {k: v for k, v in (funds.get(s["symbol"]) or {}).items()
                             if k not in ("source_url", "asof")}

    navs, nav_status = mf_nav.fetch_navs(cfg.get("mf_schemes", []), today=now_ist.date(), fetch=fetch,
                                         **({"sleep": sleep} if sleep else {}))
    sources.update(nav_status)

    doc = build_document(generated_at=now_ist, data_asof=session, universe_label=cfg["universe_label"],
                         regime=regime, stocks=stocks, mf_navs=navs, news=news, sources=sources,
                         market_open=market_open, synthetic=synthetic, top_n=cfg.get("top_n", 20),
                         hold_rank=cfg.get("hold_rank", 40), min_universe=cfg.get("min_universe", 100),
                         source_label=source_label)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    mode = "DRY RUN (SYNTHETIC inputs, no network)" if synthetic else (
        "DRY RUN (live sources, not published)" if dry_run else "LIVE")
    log(f"mode: {mode}")
    log(f"data_asof {doc['data_asof']} | market_open {market_open} | MCP tool calls {client.calls}")
    for name, s in sorted(sources.items()):
        log(f"source {name:<26} {s['status']:<8} {s.get('error') or ''}")
    counts = {}
    for w in doc["watchlist"]:
        counts[w["decision"]] = counts.get(w["decision"], 0) + 1
    log("decisions " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    for w in doc["watchlist"]:
        why = ",".join(w["reasons"] + w["missing"])[:110]
        log(f"  {w['symbol']:<14} {w['decision']:<17} rank={w['rank']} {why}")
    return validate_latest_json.main([str(out)])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="never publish; SYNTHETIC offline inputs unless --live")
    ap.add_argument("--live", action="store_true", help="with --dry-run: use the real sources")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--red-flags", default=str(ENGINE / "inputs" / "red_flags.json"))
    ap.add_argument("--fundamentals", default=str(ENGINE / "inputs" / "fundamentals.csv"))
    ap.add_argument("--config", default=str(ENGINE / "config" / "watchlist.json"))
    a = ap.parse_args(argv)
    if a.live and not a.dry_run:
        ap.error("--live only makes sense with --dry-run (the plain run is already live)")
    out = a.out or (DRYRUN_OUT if a.dry_run else WEBSITE_OUT)
    return run(out=out, dry_run=a.dry_run, live=a.live, red_flags_path=a.red_flags,
               fundamentals_path=a.fundamentals, config_path=a.config)


if __name__ == "__main__":
    sys.exit(main())
