"""Client for NSE's official MCP server (https://www.nseindia.in/nse-mcp).

Why this source: it is NSE's own documented, key-free endpoint for programs, and it was
tested working from GitHub Actions on 7 Dec 2026, while the nsearchives files are blocked
there (RESEARCH_UPGRADE_SPEC.md 2.0). NSE terms: "for information and learning", not for
real-time trading, investment advice or commercial products - this is personal research.

Response format (recorded 7 Dec 2026, see tests/fixtures/recorded_2026_12_07):
  JSON-RPC 2.0 over HTTP POST, plain JSON (SSE is also handled), no session header.
  tools/call -> result.content[0].text is a JSON string. A tool-level problem (unknown
  symbol) comes back as {"error": ..., "hint": ...} inside that text, NOT as an HTTP error,
  so every call is checked for it.

Prices are RAW (unadjusted). adjust_for_corporate_actions() applies SPLIT/BONUS factors
from get_corporate_actions so momentum and the 200-EMA are not distorted by a bonus.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse

from sources import net

DEFAULT_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
HISTORY_CHUNK_MONTHS = {"get_stock_history": 3, "get_index_history": 12}
BULK_MAX = 50
# MG-2 (G114, D82 #12): the display-only market context asks at most this many tool calls a run
# (get_index_valuation + get_market_mood, one each; engine/sources/market_context.py)
MARKET_CONTEXT_MAX_CALLS = 2


class McpError(Exception):
    """Protocol-level failure (JSON-RPC error, isError, unparseable reply)."""


class SourceDataError(Exception):
    """The source answered, but not with usable data (unknown symbol, empty, wrong date)."""


def _parse_body(body: str) -> dict:
    text = body.strip()
    if text.startswith("event:") or text.startswith("data:") or "\ndata:" in text:
        data = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        if not data:
            raise McpError("SSE reply without data lines")
        text = data[-1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise McpError(f"reply is not JSON: {text[:120]!r}") from e


def _validate_body(body: str) -> None:
    """net.request validator: raise ValueError when the reply is neither JSON nor SSE-wrapped JSON."""
    try:
        _parse_body(body)
    except McpError as e:
        raise ValueError(str(e)) from e


class NseMcpClient:
    """Small, explicit client. `post` is injectable so tests run offline."""

    def __init__(self, url: str = DEFAULT_URL, *, post=None, retries: int = 3, backoff: float = 2.0,
                 sleep=None, timeout: float = 60.0):
        self.url = url
        self._post_fn = post
        self.retries, self.backoff, self.timeout = retries, backoff, timeout
        self._sleep = sleep
        self._next_id = 0
        self._session = None
        self._initialised = False
        self.server_info = None

    # ---- transport ----
    def _post(self, payload: dict) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        body = json.dumps(payload).encode()
        if self._post_fn is not None:
            status, resp_headers, text = self._post_fn(self.url, payload, headers)
        else:
            kw = {"timeout": self.timeout, "retries": self.retries, "backoff": self.backoff}
            if self._sleep is not None:
                kw["sleep"] = self._sleep
            if "id" in payload:          # a reply is expected: an unparseable body is retried
                kw["validate"] = _validate_body
            status, resp_headers, text = net.request(self.url, data=body, headers=headers, **kw)
        sid = {k.lower(): v for k, v in (resp_headers or {}).items()}.get("mcp-session-id")
        if sid:
            self._session = sid
        if "id" not in payload:          # notification: no reply expected
            return {}
        if status >= 400:
            raise McpError(f"HTTP {status}")
        return _parse_body(text)

    def _rpc(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        reply = self._post({"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params or {}})
        if "error" in reply:
            raise McpError(f"{method}: JSON-RPC error {reply['error']}")
        if "result" not in reply:
            raise McpError(f"{method}: reply has no result")
        return reply["result"]

    def initialize(self) -> dict:
        if not self._initialised:
            res = self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                           "clientInfo": {"name": "financial-calculator", "version": "1.0"}})
            self.server_info = res.get("serverInfo")
            try:
                self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            except Exception:
                pass                     # optional for this server; never fatal
            self._initialised = True
        return self.server_info or {}

    def call(self, tool: str, arguments: dict) -> dict:
        self.initialize()
        res = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        content = res.get("content") or []
        text = next((c.get("text") for c in content if c.get("type") == "text"), None)
        if text is None:
            raise McpError(f"{tool}: no text content")
        if res.get("isError"):
            raise McpError(f"{tool}: tool error: {text[:200]}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise McpError(f"{tool}: text is not JSON: {text[:120]!r}") from e
        if isinstance(data, dict) and "error" in data and not any(k in data for k in ("data", "quotes", "indices", "actions")):
            raise SourceDataError(f"{tool}{arguments}: {data['error']}")
        return data

    # ---- typed helpers ----
    def bulk_quote(self, symbols: list[str]) -> tuple[dict, dict]:
        """-> (quotes by symbol, errors by symbol). Chunks of 50."""
        quotes, errors = {}, {}
        syms = [s.strip().upper() for s in symbols]
        for i in range(0, len(syms), BULK_MAX):
            data = self.call("get_bulk_quote", {"symbols": syms[i:i + BULK_MAX]})
            for q in data.get("quotes", []):
                if "error" in q:
                    errors[q.get("symbol")] = q["error"]
                else:
                    quotes[q["symbol"]] = q
        for s in syms:
            if s not in quotes and s not in errors:
                errors[s] = "not returned"
        return quotes, errors

    def index_snapshot(self, date: str = "today", name_filter: str = "") -> dict:
        return self.call("get_index_snapshot", {"date": date, "filter": name_filter})

    def _history(self, tool: str, key: str, name: str, months: int, end_date: str) -> list[dict]:
        chunk = HISTORY_CHUNK_MONTHS[tool]
        rows, seen, end, left = [], set(), end_date, months
        while left > 0:
            take = min(chunk, left)
            data = self.call(tool, {key: name, "months": take, "endDate": end})
            for r in data.get("data", []):
                # audit #3 B1: one row per date AND series; a block-deal row of the same day must not push out the EQ bar
                if r.get("date") and (r["date"], r.get("series")) not in seen:
                    seen.add((r["date"], r.get("series")))
                    rows.append(r)
            left -= take
            nxt = data.get("next_end_date")
            if not nxt or nxt == end:
                break
            end = nxt
        rows.sort(key=lambda r: r["date"])
        if not rows:
            raise SourceDataError(f"{tool} {name}: no rows")
        return rows

    def stock_history(self, symbol: str, months: int, end_date: str = "today") -> list[dict]:
        rows = self._history("get_stock_history", "symbol", symbol.upper(), months, end_date)
        return _usable(rows, f"stock history {symbol}", series="EQ")

    def series_rows(self, symbol: str, months: int, end_date: str) -> list[dict]:
        """Every row of the stock history with its series. NSE keeps one row per symbol and day, and on some days that is a
        preference share or a block deal and not the share (audit 1, P6-1): the caller looks at the series."""
        return self._history("get_stock_history", "symbol", symbol.upper(), months, end_date)

    def index_history(self, index_name: str, months: int, end_date: str = "today") -> list[dict]:
        return _usable(self._history("get_index_history", "indexName", index_name, months, end_date),
                       f"index history {index_name}")

    def index_valuation(self, index_name: str = "Nifty 50", months: int = 0, date: str = "today") -> dict:
        """MG-2 (G114): NSE-published P/E, P/B, dividend yield of an index and their place in the look-back window
        (months 0 = the tool's default). Display only (D82 #12)."""
        return self.call("get_index_valuation", {"indexName": index_name, "months": int(months), "date": date})

    def market_mood(self, date: str = "today") -> dict:
        """MG-2 (G114): India VIX, index / stock breadth and the main benchmarks' day change. Display only."""
        return self.call("get_market_mood", {"date": date})

    def corporate_actions(self, symbol: str, from_date: str, to_date: str) -> list[dict]:
        return corporate_events(self.call, symbol, from_date, to_date)


def event_symbols(symbol: str) -> list[str]:
    """Last Audit 1, LA06-1: NSE's tool for corporate actions puts the symbol into a web address as it is, so "M&M" is read as "M" and
    gives an empty list without an error. Written for an address ("M%26M") it gives all events. -> the ways to ask, best first;
    the plain one second, for the day on which NSE mends its tool. Prices and quotes take the plain symbol."""
    s = symbol.strip().upper()
    q = urllib.parse.quote(s, safe="")
    return [s] if q == s else [q, s]


def corporate_events(call, symbol: str, from_date: str, to_date: str) -> list[dict]:
    """The one reader of NSE's list of splits, bonuses, dividends and other events. call(tool, arguments) -> reply. Anything but a list is a
    failed lookup (SourceDataError), never "no events"."""
    for ask in event_symbols(symbol):
        data = call("get_corporate_actions", {"symbol": ask, "fromDate": from_date, "toDate": to_date})
        # audit 1, P6-3: NSE's tool says itself that a reply with "error" is a failed lookup, also beside an empty list
        if data.get("error"):
            raise SourceDataError(f"corporate actions {symbol}: lookup failed ({data['error']})")
        if data.get("warning"):
            raise SourceDataError(f"corporate actions {symbol}: incomplete ({data['warning']})")
        if not isinstance(data.get("actions"), list):
            raise SourceDataError(f"corporate actions {symbol}: the reply holds no list")
        if data["actions"]:
            return data["actions"]
    return []


def _usable(rows: list[dict], what: str, series: str | None = None) -> list[dict]:
    """Keep bars with a positive numeric close (and the wanted series). Empty -> SourceDataError,
    so callers never index into an empty list."""
    out = [r for r in rows if (series is None or r.get("series", series) == series)
           and isinstance(r.get("close"), (int, float)) and not isinstance(r.get("close"), bool) and r["close"] > 0]
    if not out:
        raise SourceDataError(f"{what}: no usable bars" + (f" in series {series}" if series else ""))
    return out


# ---- session date (the "holiday trap") ----
def expected_session(now_ist: dt.datetime, ready_hour: int = 18, holidays=None) -> dt.date:
    """Latest trading day whose end-of-day data should exist at now_ist.

    Before `ready_hour` IST the expected session is the previous day. `ready_hour` comes from
    engine/config/model.json data_ready_hour_ist (default 18). The 18:00 figure is an
    assumption, NOT verified against an NSE publication time (PROJECT_MASTER section 10).
    Weekends are skipped, and so are dates in `holidays` (a set of dates from the VERIFIED
    engine/config/nse_holidays.json). Without a holiday list a holiday shows up as an older
    session date, reported as 'stale' by check_session().
    """
    hol = set(holidays or ())
    now_ist = now_ist.astimezone(IST)
    d = now_ist.date() if now_ist.hour >= ready_hour else now_ist.date() - dt.timedelta(days=1)
    while d.weekday() >= 5 or d in hol:
        d -= dt.timedelta(days=1)
    return d


def check_session(returned: str | dt.date, expected: dt.date, max_gap_days: int = 4) -> tuple[str, str]:
    """-> ('ok'|'stale'|'failed', message)."""
    got = returned if isinstance(returned, dt.date) else dt.date.fromisoformat(str(returned)[:10])
    if got == expected:
        return "ok", f"session {got}"
    if got > expected:
        return "failed", f"session {got} is after the expected {expected} (clock or data problem)"
    gap = (expected - got).days
    if gap <= max_gap_days:
        return "stale", f"latest session {got}, expected {expected} (holiday or late data?)"
    return "failed", f"latest session {got} is {gap} days older than expected {expected}"


# ---- corporate-action adjustment ----
def adjust_for_corporate_actions(bars: list[dict], actions: list[dict]) -> tuple[list[dict], list[dict]]:
    """Back-adjust OHLC (x factor) and volume (/ factor) for SPLIT/BONUS before each ex-date.

    NSE's adjustmentFactor: 1:1 bonus -> 0.5, 10->2 split -> 0.2, 1-for-10 consolidation -> 10.
    Only events with first bar < ex-date <= last bar change anything: an ex-date after the last
    bar (e.g. a holiday-stale history) must not rescale the whole series, and one on or before
    the first bar has nothing before it. A SPLIT/BONUS without a usable factor raises
    SourceDataError: the stock is then excluded rather than ranked on a broken series.
    Returns (adjusted bars, events applied). Input bars are not modified.
    """
    out = [dict(b) for b in bars]
    if not out:
        return out, []
    first, last = out[0]["date"], out[-1]["date"]
    events = []
    for a in actions:
        if a.get("actionType") not in ("SPLIT", "BONUS"):
            continue
        ex, f = a.get("exDate"), a.get("adjustmentFactor")
        if not ex or not (first < ex <= last):
            continue
        if isinstance(f, bool) or not isinstance(f, (int, float)) or not f > 0:
            raise SourceDataError(f"{a.get('actionType')} on {ex} has no usable adjustmentFactor ({f!r})")
        if f != 1:
            events.append(a)
    applied = []
    for ev in sorted(events, key=lambda a: a["exDate"]):
        f, ex = float(ev["adjustmentFactor"]), ev["exDate"]
        for b in out:
            if b["date"] < ex:
                for k in ("open", "high", "low", "close", "prevClose", "ltp"):
                    if isinstance(b.get(k), (int, float)):
                        b[k] = b[k] * f
                if isinstance(b.get("volume"), (int, float)):
                    b["volume"] = b["volume"] / f
        applied.append({"exDate": ex, "actionType": ev["actionType"], "factor": f, "purpose": ev.get("purpose")})
    return out, applied
