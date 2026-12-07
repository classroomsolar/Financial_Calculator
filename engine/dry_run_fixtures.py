"""SYNTHETIC inputs for `run_daily.py --dry-run`. Every number here is generated.

The dry run exercises the whole pipeline (MCP client, NAV parser, red flags, fundamentals,
scoring, build_latest, validator) with no network, so it runs the same in CI, offline and on
any laptop. Symbols are SYNTH_*, scheme codes are 00000x and links use example.invalid, so the
output can never be mistaken for market data. Never quote these numbers as performance.
"""
from __future__ import annotations

import datetime as dt
import json
import math

SRC = "SYNTHETIC_TEST_ONLY"
INDEX = "Nifty 50"

# symbol: (daily drift, wiggle, fundamentals or None, is_financial, split ex-date offset or None)
GOOD = {"roe_pct": 22, "roce_pct": 24, "ocf_to_pat": 1.1, "debt_to_equity": 0.1,
        "promoter_pledge_pct": 0, "pe": 20, "pe_5y_median": 26}
UNIVERSE = {
    "SYNTH_A": (0.0012, 0.004, GOOD, False, None),
    "SYNTH_B": (0.0009, 0.004, {**GOOD, "roe_pct": 18, "debt_to_equity": 0.4}, False, None),
    "SYNTH_C": (0.0006, 0.004, {**GOOD, "roe_pct": 15, "ocf_to_pat": 0.9}, False, None),
    "SYNTH_D": (0.0003, 0.004, {**GOOD, "roce_pct": 12, "pe": 35}, False, None),
    "SYNTH_FALLING": (-0.0010, 0.004, GOOD, False, None),
    "SYNTH_ADVERSE": (0.0011, 0.004, GOOD, False, None),
    "SYNTH_PLEDGED": (0.0010, 0.004, {**GOOD, "promoter_pledge_pct": 4.5}, False, None),
    "SYNTH_BANK": (0.0008, 0.004, GOOD, True, None),
    "SYNTH_SPLIT": (0.0008, 0.004, GOOD, False, 60),
    "SYNTH_NOFUND": (0.0008, 0.004, None, False, None),
}
MF = {"000001": ("SYNTHETIC Nifty 50 Index Fund - Direct - Growth", 123.4567),
      "000002": ("SYNTHETIC Liquid Fund - Direct - Growth", 2345.6789)}


def weekdays_ending(end: dt.date, n: int) -> list[dt.date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return out[::-1]


def _series(n, drift, wiggle, start):
    return [round(start * math.exp(drift * i) * (1 + wiggle * math.sin(i / 3.0)), 2) for i in range(n)]


def _months_back(d: dt.date, m: int) -> dt.date:
    y, mo = divmod(d.month - 1 - m, 12)
    return dt.date(d.year + y, mo + 1, min(d.day, 28))


class SyntheticMcp:
    """Callable transport with the NSE MCP answer shapes (see tests/fixtures/nse_mcp)."""

    def __init__(self, session: dt.date, sessions: int = 600):
        self.session = session
        self.days = weekdays_ending(session, sessions)
        self.index = _series(sessions, 0.0005, 0.01, 20000.0)
        self.bars = {}
        for sym, (drift, wiggle, _f, _fin, split_at) in UNIVERSE.items():
            closes = _series(sessions, drift, wiggle, 1000.0)
            if split_at:  # 2-for-1 split: unadjusted prices halve from the ex-date on
                closes = [c / 2 if i >= sessions - split_at else c for i, c in enumerate(closes)]
            self.bars[sym] = closes

    def split_exdate(self, sym):
        split_at = UNIVERSE[sym][4]
        return self.days[-split_at].isoformat() if split_at else None

    def _window(self, end_arg, months):
        end = self.session if end_arg in (None, "", "today") else dt.date.fromisoformat(end_arg)
        start = _months_back(end, months)
        idx = [i for i, d in enumerate(self.days) if start < d <= end]
        nxt = (self.days[idx[0]] - dt.timedelta(days=1)).isoformat() if idx else None
        return idx, nxt

    def _tool(self, name, a):
        s = self.session.isoformat()
        if name == "get_index_snapshot":
            c = self.index[-1]
            return {"date": s, "requested_date": a.get("date"), "indices": [
                {"indexName": INDEX, "open": c, "high": c, "low": c, "close": c, "date": s}]}
        if name == "get_index_history":
            idx, nxt = self._window(a.get("endDate"), a.get("months") or 3)
            return {"index": INDEX, "data": [{"indexName": INDEX, "close": self.index[i],
                                              "date": self.days[i].isoformat()} for i in idx],
                    "next_end_date": nxt}
        if name == "get_stock_history":
            sym = a["symbol"]
            idx, nxt = self._window(a.get("endDate"), a.get("months") or 3)
            return {"symbol": sym, "data": [{"symbol": sym, "series": "EQ", "close": self.bars[sym][i],
                                             "date": self.days[i].isoformat()} for i in idx],
                    "next_end_date": nxt}
        if name == "get_bulk_quote":
            return {"quotes": [{"symbol": x, "close": self.bars[x][-1], "date": s}
                               for x in a["symbols"] if x in self.bars]}
        if name == "get_corporate_actions":
            ex = self.split_exdate(a["symbol"])
            acts = [] if not ex or not (a["fromDate"] < ex <= a["toDate"]) else [
                {"exDate": ex, "actionType": "SPLIT", "purpose": "SYNTHETIC split 2:1",
                 "adjustmentFactor": 0.5}]
            return {"symbol": a["symbol"], "actions": acts}
        return {"error": f"unknown tool {name}"}

    def __call__(self, payload, session):
        if payload.get("method") == "initialize":
            return 200, "synthetic", json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": {}})
        if payload.get("method") != "tools/call":
            return 202, session, ""
        data = self._tool(payload["params"]["name"], payload["params"]["arguments"])
        return 200, session, json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": {
            "content": [{"type": "text", "text": json.dumps(data)}]}})


def synthetic_fetch(session: dt.date):
    """Fake HTTP GET for mf_nav: AMFI NAVAll text with the 2026 header."""
    stamp = session.strftime("%d-%b-%Y")
    lines = ["Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;"
             "Option;Net Asset Value;Date", "", "Open Ended Schemes(SYNTHETIC)", ""]
    lines += [f"{c};-;-;{n};Direct;Growth;{v};{stamp}" for c, (n, v) in MF.items()]
    text = "\r\n".join(lines)
    return lambda url: text


def write_manual_inputs(folder, now_ist: dt.datetime):
    """Write SYNTHETIC red-flags JSON and fundamentals CSV; return their paths."""
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rf = folder / "SYNTHETIC_red_flags.json"
    rf.write_text(json.dumps({
        "schema_version": "1.0", "generated_at_ist": now_ist.isoformat(), "source": SRC,
        "items": [{"symbol": "SYNTH_ADVERSE", "type": "auditor_resignation",
                   "title": "SYNTHETIC: SYNTH_ADVERSE auditor resigns",
                   "link": "https://example.invalid/filing/synth-adverse",
                   "source": "SYNTHETIC filing", "published_ist": (now_ist - dt.timedelta(hours=14)).isoformat(),
                   "summary": "Synthetic test item only.", "verified_on_exchange": False},
                  {"symbol": "SYNTH_A", "type": "not_a_real_type", "title": "SYNTHETIC: rejected item",
                   "link": "https://example.invalid/x", "published_ist": now_ist.isoformat()}]},
        indent=2), encoding="utf-8")
    fu = folder / "SYNTHETIC_fundamentals.csv"
    cols = ("symbol", "roe_pct", "roce_pct", "ocf_to_pat", "debt_to_equity", "promoter_pledge_pct",
            "pe", "pe_5y_median", "source_url", "asof")
    rows = [",".join(cols)]
    for sym, (_d, _w, f, _fin, _s) in UNIVERSE.items():
        if f:
            rows.append(",".join([sym] + [str(f[c]) for c in cols[1:8]]
                                 + ["https://example.invalid/annual-report/" + sym.lower(), "2026-03-31"]))
    fu.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return rf, fu


def watchlist_config():
    return {"universe_label": "SYNTHETIC 10-stock dry-run universe (not Nifty 200)",
            "index": INDEX, "top_n": 2, "hold_rank": 4, "min_universe": 5,
            "stocks": [{"symbol": s, "is_financial": v[3]} for s, v in UNIVERSE.items()],
            "mf_schemes": list(MF)}
