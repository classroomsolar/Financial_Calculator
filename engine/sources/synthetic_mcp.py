"""SYNTHETIC stand-in for the NSE MCP server and the NAV sources, for run_daily.py --dry-run and tests.

It answers in the exact shapes recorded from the real server on 7 Dec 2026 (JSON-RPC, text holding
JSON, chunking by months with next_end_date, unknown symbols as {"error": ...}). Every number is
generated. Symbols must start with SYNTH_ so synthetic prices can never be mistaken for real ones.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# drift per session, wiggle amplitude; chosen to give up/down/flat trends
PROFILES = {"SYNTH_ALPHA": (0.0012, 0.004), "SYNTH_BETA": (0.0008, 0.004), "SYNTH_GAMMA": (-0.0010, 0.004),
            "SYNTH_DELTA": (0.0010, 0.004), "SYNTH_EPSILON": (0.0012, 0.004), "SYNTH_BANK": (0.0005, 0.004),
            "SYNTH_BONUS": (0.0009, 0.004), "SYNTH_ZETA": (0.0007, 0.004),
            # SYNTHETIC lenders (bank/NBFC peer group, D16 proposal)
            "SYNTH_BANK_B": (0.0006, 0.004), "SYNTH_BANK_C": (0.0003, 0.004),
            "SYNTH_NBFC_D": (0.0011, 0.004), "SYNTH_NBFC_E": (-0.0002, 0.004)}
BONUS_EX = 40    # SYNTH_BONUS: 1:1 bonus this many sessions before the end (raw price halves)


def _weekdays(end: dt.date, n: int) -> list[dt.date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return out[::-1]


def _wrap(rid, payload):
    return json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
        "content": [{"type": "text", "text": json.dumps(payload)}], "isError": False}})


class SyntheticNse:
    """Callable with the NseMcpClient `post` signature: (url, payload, headers) -> (status, headers, body)."""

    def __init__(self, asof: dt.date, sessions: int = 400, index_drift: float = 0.0006):
        self.asof = asof
        self.days = _weekdays(asof, sessions)
        self.index_drift = index_drift

    def _series(self, name, drift, wiggle, start):
        h = int(hashlib.sha256(name.encode()).hexdigest()[:6], 16) % 7
        return [start * math.exp(drift * i) * (1 + wiggle * math.sin((i + h) / 3.0)) for i in range(len(self.days))]

    def _stock_rows(self, sym):
        drift, wig = PROFILES[sym]
        closes = self._series(sym, drift, wig, 500.0)
        rows = []
        for i, (d, c) in enumerate(zip(self.days, closes)):
            raw = c * 2 if (sym == "SYNTH_BONUS" and i < len(self.days) - BONUS_EX) else c
            rows.append({"symbol": sym, "series": "EQ", "ltp": round(raw, 2), "open": round(raw * 0.998, 2),
                         "high": round(raw * 1.006, 2), "low": round(raw * 0.994, 2), "close": round(raw, 2),
                         "prevClose": None, "volume": 100000 + 37 * i, "totalTradedValue": None,
                         "ch52WeekHigh": None, "ch52WeekLow": None, "mktType": "N", "deliveryQty": None,
                         "date": d.isoformat()})
        return rows

    def _index_rows(self, name):
        closes = self._series(name, self.index_drift, 0.01, 20000.0)
        return [{"indexName": name, "open": round(c, 2), "high": round(c * 1.004, 2), "low": round(c * 0.996, 2),
                 "close": round(c, 2), "pointsChange": None, "pctChange": None, "volume": None, "turnoverCr": None,
                 "pe": None, "pb": None, "divYield": None, "date": d.isoformat()} for d, c in zip(self.days, closes)]

    def _window(self, rows, months, end):
        end_d = self.asof if end == "today" else dt.date.fromisoformat(end)
        start = end_d - dt.timedelta(days=int(months * 30.4))
        sel = [r for r in rows if start < dt.date.fromisoformat(r["date"]) <= end_d]
        return sel, (start).isoformat()

    def __call__(self, url, payload, headers):
        if "id" not in payload:
            return 202, {}, ""
        rid, method = payload["id"], payload.get("method")
        if method == "initialize":
            return 200, {}, json.dumps({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                "serverInfo": {"name": "SYNTHETIC-nse-bhavcopy", "version": "0"}}})
        name, a = payload["params"]["name"], payload["params"]["arguments"]
        if name == "get_stock_history":
            sym = a["symbol"]
            if sym not in PROFILES:
                return 200, {}, _wrap(rid, {"error": f"Symbol not found: {sym}", "hint": "SYNTHETIC"})
            sel, nxt = self._window(self._stock_rows(sym), a["months"], a["endDate"])
            return 200, {}, _wrap(rid, {"symbol": sym, "trading_days": len(sel), "data": sel,
                                        "chunk_months": 3, "next_end_date": nxt})
        if name == "get_index_history":
            sel, nxt = self._window(self._index_rows(a["indexName"]), a["months"], a["endDate"])
            return 200, {}, _wrap(rid, {"index": a["indexName"], "trading_days": len(sel), "data": sel,
                                        "chunk_months": 12, "next_end_date": nxt})
        if name == "get_corporate_actions":
            acts = []
            if a["symbol"] == "SYNTH_BONUS":
                acts.append({"exDate": self.days[-BONUS_EX].isoformat(), "actionType": "BONUS",
                             "purpose": "SYNTHETIC Bonus 1:1", "adjustmentFactor": 0.5})
            acts.append({"exDate": self.days[-100].isoformat(), "actionType": "DIVIDEND",
                         "purpose": "SYNTHETIC Dividend", "adjustmentFactor": 1.0})
            return 200, {}, _wrap(rid, {"symbol": a["symbol"], "count": len(acts), "actions": acts})
        if name == "get_bulk_quote":
            quotes = []
            for sym in a["symbols"]:
                if sym not in PROFILES:
                    quotes.append({"symbol": sym, "error": "Symbol not found (SYNTHETIC)"})
                    continue
                last = self._stock_rows(sym)[-1]
                quotes.append({"symbol": sym, "close": last["close"], "open": last["open"], "high": last["high"],
                               "low": last["low"], "volume": last["volume"], "date": last["date"]})
            return 200, {}, _wrap(rid, {"quotes": quotes, "count": len(quotes)})
        return 200, {}, _wrap(rid, {"error": f"SYNTHETIC server has no tool {name}"})


def synthetic_nav_get(asof: dt.date):
    """get(url) for sources.mf_nav: AMFI fails (to exercise the fallback), MFapi answers code 100001 only."""
    def get(url):
        if "amfiindia" in url:
            raise OSError("SYNTHETIC: AMFI unreachable")
        if url.endswith("/100001/latest"):
            return json.dumps({"meta": {"scheme_code": 100001, "scheme_name": "SYNTHETIC Nifty 50 Index Fund"},
                               "data": [{"date": asof.strftime("%d-%m-%Y"), "nav": "123.45670"}],
                               "status": "SUCCESS"})
        raise OSError("SYNTHETIC: 404")
    return get


def write_red_flags(path, now: dt.datetime):
    """A SYNTHETIC digest file: one adverse event (veto) and one duplicate headline pair."""
    t = now.astimezone(IST).replace(microsecond=0)
    items = [
        {"symbol": "SYNTH_EPSILON", "type": "auditor_resignation",
         "title": "SYNTHETIC: SYNTH_EPSILON auditor resigns citing information gaps",
         "link": "https://example.invalid/nse/filings/555555555555", "source": "NSE filings RSS (SYNTHETIC)",
         "published_ist": (t - dt.timedelta(hours=10)).isoformat(), "summary": "Synthetic test item."},
        {"symbol": "", "type": "none", "title": "SYNTHETIC: Sensex, Nifty seen opening flat on global cues",
         "link": "https://example.invalid/bs/markets/123456789012?utm_source=rss",
         "source": "Business Standard RSS (SYNTHETIC)", "published_ist": (t - dt.timedelta(hours=1)).isoformat()},
        {"symbol": "", "type": "none", "title": "SYNTHETIC: Nifty, Sensex seen opening flat on global cues",
         "link": "https://example.invalid/bs/markets/123456789012", "source": "Business Standard RSS (SYNTHETIC)",
         "published_ist": (t - dt.timedelta(minutes=40)).isoformat()},
    ]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"generated_at_ist": (t - dt.timedelta(minutes=5)).isoformat(), "items": items}, fh, indent=2)
