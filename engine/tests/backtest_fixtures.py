"""SYNTHETIC fixtures for the Step 4 backtest tests (never real market data, never quoted as performance)."""
from __future__ import annotations

import datetime as dt
import json
import math
import random
from pathlib import Path

from universe import store

LABEL = "SYNTHETIC_ONLY backtest fixture"
SECTORS = ["Sector A", "Sector B", "Sector C", "Sector D", "Sector E"]


def sessions(start: str, n: int) -> list[str]:
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def symbols(n: int) -> list[str]:
    return [f"SYN{i:03d}" for i in range(n)]


def write_store(root: Path, *, n_syms: int = 30, n_sessions: int = 420, start: str = "2023-01-02", seed: int = 3,
                change_after: str | None = None, change_factor: float = 1.0, tv_change_after: str | None = None,
                index_sessions: int | None = None, drop: dict | None = None, flags: dict | None = None) -> dict:
    """Random-walk prices. change_after/change_factor: multiply every price AFTER that date (look-ahead test).
    tv_change_after: multiply traded value after that date by 50 (liquidity look-ahead test).
    drop: {symbol: set of dates} with no bar (recorded as series_unresolved_dates, like a source series
    collision; W3.1d). flags: {symbol: [manifest flags]} e.g. "DEMERGER_UNADJUSTED <date>" (W3.4)."""
    drop, flags = drop or {}, flags or {}
    rng = random.Random(seed)
    cal = sessions(start, n_sessions)
    root = Path(root)
    man = {"schema": 1, "source": LABEL, "adjusted_status": store.ADJUSTED_STATUS, "synthetic": True,
           "symbols": {}, "indices": {}, "target_session": cal[-1]}
    for i, sym in enumerate(symbols(n_syms)):
        drift = -0.0008 + 0.0025 * ((i * 37) % n_syms) / n_syms
        vol = 0.010 + 0.01 * rng.random()
        p, bars = 100.0 + 300 * rng.random(), []
        for d in cal:
            p *= math.exp(drift + vol * rng.gauss(0, 1))
            o = p * (1 + 0.003 * rng.gauss(0, 1))
            f = change_factor if (change_after and d > change_after) else 1.0
            c, o2 = round(p * f, 2), round(o * f, 2)
            v = 100_000 + 1000 * i + rng.randint(0, 50_000)
            tv = round(c * v, 2) * (50 if tv_change_after and d > tv_change_after and i % 2 else 1)
            bars.append({"date": d, "series": "EQ", "open": o2, "high": round(max(o2, c) * 1.01, 2),
                         "low": round(min(o2, c) * 0.99, 2), "close": c, "prev_close": bars[-1]["close"] if bars else c,
                         "volume": v, "traded_value": tv})
        gone = set(drop.get(sym) or ())
        bars = [b for b in bars if b["date"] not in gone]
        store.write_gz(store.raw_path(root, sym), store.to_csv_bytes(bars, store.RAW_COLUMNS))
        store.write_gz(store.adj_path(root, sym), store.to_csv_bytes(store.adjust(bars, []), store.ADJ_COLUMNS))
        man["symbols"][sym] = {"status": "ok", "first_date": cal[0], "last_date": cal[-1],
                               "flags": list(flags.get(sym) or []), "series_unresolved_dates": sorted(gone)}
    p, bars = 20000.0, []
    for d in cal[-(index_sessions or n_sessions):]:
        p *= math.exp(0.0006 + 0.008 * rng.gauss(0, 1))
        bars.append({"date": d, "open": round(p, 2), "high": round(p, 2), "low": round(p, 2), "close": round(p, 2),
                     "volume": 0, "turnover_cr": 0})
    store.write_gz(store.index_path(root, "Nifty 50"), store.to_csv_bytes(bars, store.INDEX_COLUMNS))
    store.save_json(root / "manifest.json", man)
    return {"sessions": cal, "symbols": symbols(n_syms)}


def write_universe(path: Path, syms: list[str]) -> Path:
    lines = ["symbol,company_name,isin,series,nifty_industry,macro_sector,sector,industry,basic_industry,is_financial,financial_type,classification_source,asof"]
    for i, s in enumerate(syms):
        lines.append(f"{s},{s} SYNTHETIC Ltd,INE000000000,EQ,X,X,{SECTORS[i % len(SECTORS)]},,,no,none,SYNTHETIC,2026-01-01")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Path(path)


def membership_doc(events: list[dict] | None = None) -> dict:
    return {"schema": "index-membership-history-1.0", "renames": {}, "launches": {}, "coverage": {"from": "2000-01-01"},
            "events": events or []}


def current_sets(syms: list[str]) -> dict:
    """Every SYNTHETIC stock is in the 'Nifty 500' and the Smallcap 250; every 4th is in the Smallcap250
    quality list and every 6th in the 'Nifty500 Quality 50'."""
    return {"nifty500": set(syms), "nifty200": set(), "midcap150": set(), "smallcap250": set(syms),
            "nifty500_quality50": set(syms[::6]), "nifty200_quality30": set(), "midcap150_quality50": set(),
            "smallcap250_quality50": set(syms[::4])}


def dump(obj, path):
    Path(path).write_text(json.dumps(obj), encoding="utf-8")


def costs_without_tbill_history(costs: dict) -> dict:
    """A copy of costs_tax.json without the weekly RBI T-bill history file (batch 6C, 6.6). The synthetic stores
    start 2023-01-02, inside the real history, so tests of other mechanics (no-trade = flat curve, buy-and-hold =
    return less costs, gaps) use this copy: idle cash then earns only the in-force constants (from 2026-09-30),
    i.e. 0 on the synthetic dates, as before 6C. The history itself is tested in test_b6c_money.py."""
    import copy
    c = copy.deepcopy(costs)
    (c.get("risk_free_and_cash_yield") or {}).pop("_history_file", None)
    return c
