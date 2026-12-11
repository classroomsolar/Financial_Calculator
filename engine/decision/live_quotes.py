"""Live quotes for the publish-time live-price guard (batch B3, step L.2).

Source: NSE's official cash-market live MCP endpoint https://mcp.nseindia.in/cmmkt/mcp, tool cm_get_stock_quote
(the same JSON-RPC client as the bhavcopy endpoint, engine/sources/nse_mcp.py; no key, honest User-Agent, no proxy).
Reachability from the GitHub runner in market hours is proven by the W3.6 intraday probe (run 48222758178, verdict
YES, 10-139 s behind). No other source is ever asked; www.nseindia.com/api is never called.

fetch(symbols, cfg) -> {symbol: {ltp, prev_close_quote, quote_ts, upper_band, series, error}}. It never raises: a
failed call is an "error" entry, and the guard then says "price not checked" for that row.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from sources.nse_mcp import McpError, NseMcpClient, SourceDataError  # noqa: E402

CM_URL = "https://mcp.nseindia.in/cmmkt/mcp"
CFG_FILE = ENGINE / "config" / "live_guard.json"
TOOL = "cm_get_stock_quote"
BUDGET_S = 120.0          # the whole guard; after this the rest of the rows say "price not checked"


def load_cfg(path=CFG_FILE) -> dict:
    """engine/config/live_guard.json; {} when missing or unreadable (the guard then says "guard settings missing"
    for every row and blocks nothing)."""
    import json
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def parse_quote(reply: dict, band_fields: list[str] | None = None) -> dict:
    """One cm_get_stock_quote reply -> the guard's raw record (only the fields the guard uses)."""
    st = (reply or {}).get("stock") or {}
    band = None
    for f in band_fields or []:
        if _num(st.get(f)) is not None:
            band = _num(st.get(f))
            break
    return {"ltp": _num(st.get("lastTradedPrice")), "prev_close_quote": _num(st.get("preClosePrice")),
            "quote_ts": st.get("latestTimestamp"), "upper_band": band, "series": st.get("series"), "error": None}


def fetch(symbols: list[str], cfg: dict, *, client=None, clock=time.monotonic) -> dict:
    out: dict[str, dict] = {}
    try:
        timeout = float(cfg.get("timeout_s") or 20)
        if client is None:
            client = NseMcpClient((cfg.get("source") or {}).get("url") or CM_URL, retries=1, backoff=2.0,
                                  timeout=timeout)
        client.initialize()
    except (McpError, SourceDataError, net.HttpError, OSError, ValueError) as e:
        return {s: {"error": f"cm-market MCP not reachable: {type(e).__name__}"} for s in symbols}
    start = clock()
    for s in symbols:
        if clock() - start > BUDGET_S:
            out[s] = {"error": "time budget used up"}
            continue
        try:
            out[s] = parse_quote(client.call(TOOL, {"symbol": s}), cfg.get("upper_band_fields") or [])
        except (McpError, SourceDataError, net.HttpError, OSError, ValueError, TypeError, AttributeError) as e:
            out[s] = {"error": f"{TOOL} failed: {type(e).__name__}"}
    return out
