"""Liquidity screen (decision D12, borrowed from NSE's Momentum 30 screen): drop the bottom 10%
of the Nifty 500 by 6-month average daily traded value.

Plain words: for each stock, add up the rupees traded on each session of the last 6 months and
divide by the number of sessions. The 10% of stocks with the smallest figure are left out.

Definitions (fixed here so every run is the same):
  * traded value of a session = NSE's own `totalTradedValue` from get_stock_history (rupees),
    stored as `traded_value` in the raw price store. Only if that field is missing for a session,
    close x volume is used for that session and the row says how many sessions needed it.
  * window = sessions of the NIFTY 50 calendar after (asof - 6 calendar months) up to asof.
  * average = total traded value / sessions in the window on or after the stock's first stored
    date. A session in that span with no bar counts as zero (a day with no trade). A stock listed
    inside the window is averaged over its own sessions only and flagged SHORT_HISTORY.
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
from universe.backfill import CALENDAR_INDEX, months_back, read_universe_symbols  # noqa: E402

WINDOW_MONTHS = 6
DROP_FRACTION = 0.10
CSV_COLUMNS = ["symbol", "liquidity_rank", "avg_daily_traded_value_rs", "sessions_used", "sessions_in_window",
               "fallback_sessions", "status", "flags", "window_from", "window_to"]


def screen(st: Path, symbols: list[str], asof: str | None = None, months: int = WINDOW_MONTHS,
           drop_fraction: float = DROP_FRACTION) -> dict:
    cal = [b["date"] for b in store.read_bars(store.index_path(st, CALENDAR_INDEX))]
    if not cal:
        raise ValueError(f"no {CALENDAR_INDEX} calendar in the store")
    asof = asof or cal[-1]
    start = months_back(dt.date.fromisoformat(asof), months).isoformat()
    window = [d for d in cal if start < d <= asof]
    rows = []
    for sym in symbols:
        bars = store.read_bars(store.raw_path(st, sym))
        in_win = [b for b in bars if start < b["date"] <= asof]
        row = {"symbol": sym, "window_from": window[0] if window else None, "window_to": asof,
               "sessions_in_window": None, "sessions_used": len(in_win), "fallback_sessions": 0,
               "avg_daily_traded_value_rs": None, "flags": [], "liquidity_rank": None}
        if not in_win:
            row["status"] = "LIQUIDITY_DATA_MISSING"
            rows.append(row)
            continue
        first = bars[0]["date"]
        span = [d for d in window if d >= first]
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
        if len(span) < len(window):
            row["flags"].append("SHORT_HISTORY")
        if fb:
            row["flags"].append("CLOSE_X_VOLUME_FALLBACK")
        rows.append(row)
    ranked = sorted((r for r in rows if r["avg_daily_traded_value_rs"] is not None),
                    key=lambda r: (-r["avg_daily_traded_value_rs"], r["symbol"]))
    n_drop = math.ceil(drop_fraction * len(ranked)) if ranked else 0
    for i, r in enumerate(ranked, start=1):
        r["liquidity_rank"] = i
        r["status"] = "DROP_BOTTOM_10PCT" if i > len(ranked) - n_drop else "KEEP"
    for r in rows:
        r.setdefault("status", "LIQUIDITY_DATA_MISSING")
    eligible = [r["symbol"] for r in ranked if r["status"] == "KEEP"]
    return {"asof": asof, "window_months": months, "window_from": window[0] if window else None,
            "window_sessions": len(window), "drop_fraction": drop_fraction, "ranked": len(ranked),
            "dropped": n_drop, "missing": sum(1 for r in rows if r["status"] == "LIQUIDITY_DATA_MISSING"),
            "eligible_count": len(eligible), "eligible": eligible,
            "method": "6-month average daily traded value (NSE totalTradedValue, rupees); bottom 10% dropped; "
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
    res = screen(Path(a.store), read_universe_symbols(Path(a.universe)), a.asof)
    if a.out_json:
        Path(a.out_json).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    if a.out_csv:
        write_csv(res, Path(a.out_csv))
    print(f"asof {res['asof']}: ranked {res['ranked']}, dropped {res['dropped']}, missing {res['missing']}, "
          f"eligible {res['eligible_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
