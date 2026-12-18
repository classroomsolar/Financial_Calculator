"""NR-3 (G022 rest, PLAN-C2-2 series part; Future_development F1-3): surveillance_series for symbols OUTSIDE the store.

A stock in the market-data store whose latest bar is in series BE / BZ already gets the row flag
SURVEILLANCE_SERIES <series> and no new buy (batch 6A.7, engine/decision/prices.py). A holding outside the store
has no bar, so this list carries the series from the NF-3 symbol master instead
(engine/config/universe/nse_equity_symbols.csv, columns symbol,name,series; NSE official MCP cm_get_equity_stocks).
The website turns a held symbol on this list into a WATCH note - never a SELL, never a BUY block of its own.

BZ: the MCP tool lists the EQUITY series EQ, BE, BL, BT, IL, IQ (its description); the symbol master of 16 Dec 2026
holds EQ 3,006 and BE 165 rows and no BZ row (read 18 Dec 2026 from branch market-data). BZ is kept in SERIES in
case NSE's list ever carries it, but is NOT_AVAILABLE from this source today - never guessed.

Missing or unreadable master -> None (the latest.json list is then absent, with a reason); never a guessed list.
Standard library only.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
MASTER = ENGINE / "config" / "universe" / "nse_equity_symbols.csv"
SERIES = ("BE", "BZ")                 # trade-for-trade (surveillance) series, as prices.SURVEILLANCE_SERIES
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")
MAX_ROWS = 2000


def surveillance_series(master=MASTER, in_store=()) -> list[dict] | None:
    """[{symbol, series}] sorted by symbol, for master rows in SERIES whose symbol is NOT in the store; None when the
    master is missing or has no symbol / series columns. A bad row, or a symbol with two different series, is left out."""
    p = Path(master)
    try:
        with p.open(encoding="utf-8", newline="") as fh:
            rd = csv.DictReader(fh)
            if not rd.fieldnames or "symbol" not in rd.fieldnames or "series" not in rd.fieldnames:
                return None
            rows = list(rd)
    except (OSError, UnicodeDecodeError, csv.Error):
        return None
    store = {str(s) for s in in_store}
    seen = {}
    for r in rows:
        s = (r.get("symbol") or "").strip()
        seen.setdefault(s, set()).add((r.get("series") or "").strip())
    out = [{"symbol": s, "series": next(iter(sers))} for s, sers in sorted(seen.items())
           if SYMBOL_RE.match(s) and s not in store and len(sers) == 1 and next(iter(sers)) in SERIES]
    return out[:MAX_ROWS]


def reason_absent(master=MASTER) -> str:
    """The latest.json surveillance_series_reason when the list is None."""
    if not Path(master).exists():
        return ("NSE equity symbol master not installed (symbol_master.py install): no series for symbols outside "
                "the store today")
    return "NSE equity symbol master unreadable (no symbol / series columns): no series for symbols outside the store"
