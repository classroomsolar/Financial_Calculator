"""MG-2 (G114, D82 #12 (b)): market context for the Experts & Market page - DISPLAY ONLY.

Two numbers-blocks from the SAME allowed NSE official MCP endpoint the price store uses (CLAUDE.md rule 3; no other
source): the Nifty 50 valuation (P/E, P/B, dividend yield as NSE publishes them, with where today's value sits in its
own look-back window) from tool `get_index_valuation`, and the market mood (India VIX and its range, how many
indices / stocks rose vs fell, the main benchmarks' day change) from tool `get_market_mood`. The tool names and their
answer shapes were confirmed on the engine's endpoint by `tools/list` (probe-sources run, 18 Dec 2026, MG-2).

Rules:
  * Display only: never a decision rule, never a rank input (D82 #12; test_market_context.py checks that no file of
    engine/decision/ other than the pipeline hookup reads it).
  * At most MAX_CALLS tool calls a run (one per tool, no paging); a call that fails -> that part says MISSING with
    the reason; the run never stops.
  * Every number keeps its tool name and the tool's own as-of date ("date" in the reply); nothing is filled in,
    rounded or derived here - a field the reply lacks is left out.
Standard library only.
"""
from __future__ import annotations

import re

from sources.nse_mcp import MARKET_CONTEXT_MAX_CALLS as MAX_CALLS  # G114: at most 2 extra calls a run

URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
SOURCE = f"NSE official MCP endpoint {URL}"
TOOL_VALUATION = "get_index_valuation"
TOOL_MOOD = "get_market_mood"
INDEX = "Nifty 50"
MONTHS = 0                 # 0 = the tool's own default look-back (24 months, capped by the data it holds)
TIMEOUT_S = 20.0
RULE = ("Display only (D82 #12, G114): context for reading the market, never a buy / sell rule and never a rank "
        "input. Percentiles describe the tool's own look-back window (window_from - window_to), not a long-term "
        "average. The market mood describes the day; it is not a forecast.")
NOT_ASKED = "not asked in this run: SYNTHETIC dry run or test (no live NSE call)"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
READINGS = ("broad advance", "mixed", "broad decline")
DIRECTIONS = ("rising", "falling", "flat")
STAT_KEYS = ("current", "min", "max", "median", "mean", "percentile", "observations")
STAT_DATES = ("min_date", "max_date")
TEXT_MAX = 200


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _date(v):
    return v if isinstance(v, str) and DATE.match(v) else None


def _pick(src: dict, nums=(), dates=(), enums: dict | None = None) -> dict:
    out = {}
    for k in nums:
        if _num((src or {}).get(k)) is not None:
            out[k] = src[k]
    for k in dates:
        if _date((src or {}).get(k)):
            out[k] = src[k]
    for k, allowed in (enums or {}).items():
        if (src or {}).get(k) in allowed:
            out[k] = src[k]
    return out


def _warning(reply: dict):
    w = (reply or {}).get("warning")
    return str(w)[:TEXT_MAX] if w else None


def parse_valuation(reply: dict) -> dict:
    """get_index_valuation reply -> the display part. Raises ValueError when the reply has no P/E or no as-of date."""
    if not isinstance(reply, dict):
        raise ValueError("reply is not an object")
    asof = _date(reply.get("date"))
    pe = _pick(reply.get("pe") or {}, STAT_KEYS, STAT_DATES)
    if not asof or _num(pe.get("current")) is None:
        raise ValueError("reply has no date or no pe.current")
    out = {"status": "ok", "tool": TOOL_VALUATION, "index": str(reply.get("index") or INDEX)[:60], "asof": asof,
           "pe": pe}
    for k in ("pb", "div_yield_pct"):
        part = _pick(reply.get(k) or {}, STAT_KEYS, STAT_DATES)
        if _num(part.get("current")) is not None:
            out[k] = part
    out.update(_pick(reply, ("close", "trading_days"), ("window_from", "window_to")))
    out["warning"] = _warning(reply)
    return out


def parse_mood(reply: dict) -> dict:
    """get_market_mood reply -> the display part. Raises ValueError when the reply has no date or no usable section."""
    if not isinstance(reply, dict):
        raise ValueError("reply is not an object")
    asof = _date(reply.get("date"))
    if not asof:
        raise ValueError("reply has no date")
    out = {"status": "ok", "tool": TOOL_MOOD, "asof": asof}
    vix = reply.get("india_vix") if isinstance(reply.get("india_vix"), dict) else {}
    v = _pick(vix, ("level", "change_1d_pct"))
    if v.get("level") is not None:
        for k in ("vs_1w_ago", "vs_1m_ago"):
            part = _pick(vix.get(k) or {}, ("change_pct", "base_level"), ("base_date",), {"direction": DIRECTIONS})
            if part:
                v[k] = part
        rng = _pick(vix.get("range") or {}, ("min", "max", "mean", "percentile", "trading_days"),
                    ("window_from", "window_to"))
        if rng:
            v["range"] = rng
        out["india_vix"] = v
    for k in ("index_breadth", "stock_breadth"):
        part = _pick(reply.get(k) or {}, ("up", "down", "unchanged", "up_pct", "equity_indices", "stocks"),
                     enums={"reading": READINGS})
        if _num(part.get("up")) is not None and _num(part.get("down")) is not None:
            out[k] = part
    bm = {}
    for name, row in (reply.get("benchmarks") or {}).items() if isinstance(reply.get("benchmarks"), dict) else ():
        part = _pick(row if isinstance(row, dict) else {}, ("close", "change_pct"))
        if isinstance(name, str) and len(name) <= 40 and _num(part.get("close")) is not None:
            bm[name] = part
        if len(bm) >= 8:
            break
    if bm:
        out["benchmarks"] = bm
    if not any(k in out for k in ("india_vix", "index_breadth", "stock_breadth", "benchmarks")):
        raise ValueError("reply has none of india_vix, index_breadth, stock_breadth, benchmarks")
    out["warning"] = _warning(reply)
    return out


def _missing(tool: str, reason: str) -> dict:
    return {"status": "MISSING", "tool": tool, "asof": None, "reason": str(reason)[:TEXT_MAX]}


def _mark_age(part: dict, signal_close: str | None) -> None:
    """A part whose as-of date is not the list's signal close says so (shown, never hidden)."""
    if part.get("status") == "ok":
        part["matches_signal_close"] = bool(signal_close) and part["asof"] == signal_close


def build(call, *, signal_close: str | None, checked_ist: str, reason_if_not_asked: str = NOT_ASKED) -> dict:
    """call(tool, arguments) -> parsed JSON (NseMcpClient.call), or None when this run does not ask (dry run / test).
    -> the latest.json market_context block. Never raises for a source fault: each part is ok or MISSING."""
    blk = {"status": "MISSING", "reason": None, "source": SOURCE, "rule": RULE, "checked_ist": checked_ist,
           "signal_close": signal_close, "calls": 0, "max_calls": MAX_CALLS}
    if call is None:
        blk["valuation"] = _missing(TOOL_VALUATION, reason_if_not_asked)
        blk["mood"] = _missing(TOOL_MOOD, reason_if_not_asked)
    else:
        for key, tool, args, parse in (
                ("valuation", TOOL_VALUATION, {"indexName": INDEX, "months": MONTHS, "date": "today"}, parse_valuation),
                ("mood", TOOL_MOOD, {"date": "today"}, parse_mood)):
            if blk["calls"] >= MAX_CALLS:
                blk[key] = _missing(tool, f"call budget of {MAX_CALLS} used up")
                continue
            blk["calls"] += 1
            try:
                blk[key] = parse(call(tool, args))
            except Exception as e:  # noqa: BLE001 - a display block never stops the run
                blk[key] = _missing(tool, f"{tool} failed: {type(e).__name__}: {str(e)[:120]}")
    for key in ("valuation", "mood"):
        _mark_age(blk[key], signal_close)
    ok = [blk[k]["status"] == "ok" for k in ("valuation", "mood")]
    blk["status"] = "ok" if all(ok) else ("partial" if any(ok) else "MISSING")
    if blk["status"] != "ok":
        blk["reason"] = "; ".join(f"{k}: {blk[k]['reason']}" for k in ("valuation", "mood")
                                  if blk[k]["status"] != "ok")[:400]
    return blk


def status_entry(blk: dict) -> dict:
    """pipeline_status.sources.market_context: ok / stale (a part not on the signal close) / failed (a part MISSING) /
    disabled (not asked: a SYNTHETIC dry run or a test)."""
    st = blk.get("status")
    if blk.get("calls") == 0 and all((blk.get(k) or {}).get("reason") == NOT_ASKED for k in ("valuation", "mood")):
        return {"status": "disabled", "error": blk.get("reason"), "asof": None, "calls": 0}
    asofs = [blk[k].get("asof") for k in ("valuation", "mood") if (blk.get(k) or {}).get("status") == "ok"]
    stale = any(not blk[k].get("matches_signal_close") for k in ("valuation", "mood")
                if (blk.get(k) or {}).get("status") == "ok")
    return {"status": "failed" if st != "ok" else ("stale" if stale else "ok"),
            "error": blk.get("reason"), "asof": max(asofs) if asofs else None, "calls": blk.get("calls")}


def live_call(url: str = URL, timeout: float = TIMEOUT_S):
    """The real caller for a real run: one client, no retries (the call budget is the 2 calls; a slow endpoint costs
    the run at most 3 x TIMEOUT_S with the handshake)."""
    from sources.nse_mcp import NseMcpClient
    client = NseMcpClient(url, retries=0, backoff=2.0, timeout=timeout)
    return client.call

