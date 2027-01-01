"""Liquidity screen (decision D12, borrowed from NSE's Momentum 30 screen): drop the bottom 10%
of the Nifty 500 by 6-month average daily traded value.

Plain words: for each stock, add up the rupees traded on each session of the last 6 months and
divide by the number of sessions. The 10% of stocks with the smallest figure are left out.

Definitions (fixed here so every run is the same):
  * traded value of a session = NSE's own `totalTradedValue` from get_stock_history (rupees),
    stored as `traded_value` in the raw price store. Only if that field is missing for a session,
    close x volume is used for that session and the row says how many sessions needed it.
  * window = store trading sessions (store.trading_calendar) after (asof - 6 calendar months) up to asof.
  * average = total traded value / sessions in the window on or after the stock's first stored
    date, LESS the sessions that are known source gaps for that stock. A known source gap is a date
    the store's manifest lists for the symbol as `series_unresolved_dates` (SOURCE_SERIES_COLLISION:
    NSE's MCP holds another series' row instead of the EQ row) or `series_repair_pending` (same,
    not yet re-queried), or under a generic `source_gap_dates` list, and that has no bar in the store.
    Such a date says nothing about trading, so it leaves the denominator (flag SOURCE_GAPS_EXCLUDED_n).
    Any other session in that span with no bar counts as zero (a day with no trade, e.g. a
    suspension). A stock listed inside the window is averaged over its own sessions only and
    flagged SHORT_HISTORY.
  * drop count = ceil(10% of the stocks that have a figure); a stock with no bar in the window
    has no figure and is reported as LIQUIDITY_DATA_MISSING (never ranked, never kept by default).

CLI:
  python engine/universe/liquidity.py --store DIR --universe CSV [--asof YYYY-MM-DD] \
      [--out-json FILE] [--out-csv FILE]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from universe import store  # noqa: E402
from universe.backfill import months_back, read_universe_symbols  # noqa: E402

WINDOW_MONTHS = 6
DROP_FRACTION = 0.10
CSV_COLUMNS = ["symbol", "liquidity_rank", "avg_daily_traded_value_rs", "sessions_used", "sessions_in_window",
               "fallback_sessions", "status", "flags", "window_from", "window_to"]


GAP_KEYS = ("series_unresolved_dates", "series_repair_pending", "source_gap_dates")


def known_gaps(st: Path, man: dict | None = None) -> dict[str, set[str]]:
    """Per symbol, the dates the store's manifest lists as source gaps (see module docstring). man: a manifest that was read already."""
    man = store.load_json(Path(st) / "manifest.json", {}) if man is None else man
    out = {}
    for sym, e in (man.get("symbols") or {}).items():
        dates = set()
        for k in GAP_KEYS:
            dates.update(e.get(k) or [])
        if dates:
            out[sym] = dates
    return out


def screen(st: Path, symbols: list[str], asof: str | None = None, months: int = WINDOW_MONTHS,
           drop_fraction: float = DROP_FRACTION, gaps: dict[str, set[str]] | None = None, raw=None,
           min_value_rs: float | None = None, calendar: list[str] | None = None) -> dict:
    """min_value_rs (D240, for the list of all companies): a stock below this average in rupees is BELOW_TRADING_LIMIT and no
    share of the list is dropped. None = today's rule for the 500, the lowest 10%.
    `gaps` = known source gaps per symbol; default = read from the store's manifest.json.
    raw: optional reader symbol -> RAW bars (the daily engine passes its cached, damage-tolerant reader; a
    symbol whose file it could not read has no bars here: LIQUIDITY_DATA_MISSING).
    calendar: the trading days, when the caller knows them; default = seen in the store."""
    gaps = known_gaps(st) if gaps is None else gaps
    cal = store.trading_calendar(st, symbols, raw=raw) if calendar is None else calendar
    if not cal:
        raise ValueError("no price data in the store")
    asof = asof or cal[-1]
    start = months_back(dt.date.fromisoformat(asof), months).isoformat()
    window = [d for d in cal if start < d <= asof]
    rows = []
    for sym in symbols:
        bars = raw(sym) if raw is not None else store.read_bars(store.raw_path(st, sym))
        in_win = [b for b in bars if start < b["date"] <= asof]
        row = {"symbol": sym, "window_from": window[0] if window else None, "window_to": asof,
               "sessions_in_window": None, "sessions_used": len(in_win), "fallback_sessions": 0,
               "avg_daily_traded_value_rs": None, "flags": [], "liquidity_rank": None}
        if not in_win:
            row["status"] = "LIQUIDITY_DATA_MISSING"
            rows.append(row)
            continue
        first = bars[0]["date"]
        have = {b["date"] for b in in_win}
        sym_gaps = gaps.get(sym) or set()
        excluded = [d for d in window if d >= first and d in sym_gaps and d not in have]
        span = [d for d in window if d >= first and d not in set(excluded)]
        total, fb = 0.0, 0
        for b in in_win:
            tv = b.get("traded_value")
            if tv is None:
                if b.get("close") is not None and b.get("volume") is not None:
                    tv = b["close"] * b["volume"]
                    fb += 1
                else:
                    tv = 0.0
                    row["flags"].append(f"NO_VALUE_{b['date']}")
            total += tv
        row["sessions_in_window"] = len(span)
        row["fallback_sessions"] = fb
        row["avg_daily_traded_value_rs"] = round(total / len(span), 2) if span else None
        if window and first > window[0]:
            row["flags"].append("SHORT_HISTORY")
        if excluded:
            row["flags"].append(f"SOURCE_GAPS_EXCLUDED_{len(excluded)}")
        if fb:
            row["flags"].append("CLOSE_X_VOLUME_FALLBACK")
        rows.append(row)
    ranked = sorted((r for r in rows if r["avg_daily_traded_value_rs"] is not None),
                    key=lambda r: (-r["avg_daily_traded_value_rs"], r["symbol"]))
    if min_value_rs is None:
        n_drop, out_word = math.ceil(drop_fraction * len(ranked)) if ranked else 0, "DROP_BOTTOM_10PCT"
    else:
        n_drop, out_word = sum(r["avg_daily_traded_value_rs"] < min_value_rs for r in ranked), "BELOW_TRADING_LIMIT"
    for i, r in enumerate(ranked, start=1):
        r["liquidity_rank"] = i
        r["status"] = out_word if i > len(ranked) - n_drop else "KEEP"
    for r in rows:
        r.setdefault("status", "LIQUIDITY_DATA_MISSING")
    eligible = [r["symbol"] for r in ranked if r["status"] == "KEEP"]
    rule = "bottom 10% dropped" if min_value_rs is None else f"below Rs {min_value_rs:,.0f} a day left out"
    return {"asof": asof, "window_months": months, "window_from": window[0] if window else None,
            "window_sessions": len(window), "drop_fraction": drop_fraction if min_value_rs is None else None,
            **({} if min_value_rs is None else {"min_value_rs": min_value_rs}), "ranked": len(ranked),
            "dropped": n_drop, "missing": sum(1 for r in rows if r["status"] == "LIQUIDITY_DATA_MISSING"),
            "eligible_count": len(eligible), "eligible": eligible,
            "method": f"6-month average daily traded value (NSE totalTradedValue, rupees); {rule}; "
                      "see engine/universe/liquidity.py docstring",
            "rows": sorted(rows, key=lambda r: (r["liquidity_rank"] is None, r["liquidity_rank"] or 0, r["symbol"]))}


def write_csv(res: dict, path: Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in res["rows"]:
            w.writerow({**{k: r.get(k) for k in CSV_COLUMNS}, "flags": "|".join(r["flags"])})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="6-month traded-value liquidity screen (D12)")
    ap.add_argument("--store", required=True)
    ap.add_argument("--universe", required=True)
    ap.add_argument("--asof")
    ap.add_argument("--out-json")
    ap.add_argument("--out-csv")
    a = ap.parse_args(argv)
    try:
        res = screen(Path(a.store), read_universe_symbols(Path(a.universe)), a.asof)
    except (OSError, ValueError) as e:
        print(f"liquidity screen FAILED: {e}")
        return 2
    if a.out_json:
        Path(a.out_json).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    if a.out_csv:
        write_csv(res, Path(a.out_csv))
    print(f"asof {res['asof']}: ranked {res['ranked']}, dropped {res['dropped']}, missing {res['missing']}, "
          f"eligible {res['eligible_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
