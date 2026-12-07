"""NSE official MCP client (https://mcp.nseindia.in/bhavcopy/cm/mcp). Standard library only.

Built from .github/scripts/probe_nse_mcp.py, which worked from GitHub Actions on 7 Dec 2026.
NSE terms: "for information and learning", not trading advice. Research use only.

Plain words: the MCP endpoint speaks JSON-RPC over HTTP. We say hello (`initialize`),
then ask for a named tool (`tools/call`). The answer's `result.content[0].text` is itself a
JSON string, which we parse. Every network call is retried with a growing pause, and every
price answer is checked against the trading session we expected (the holiday trap: on a
holiday NSE silently returns the previous session).

Tools used (names and arguments as listed by the server):
  get_bulk_quote(symbols<=50)                 latest close per symbol, with its date
  get_index_snapshot(date, filter)            all indices for one session; 'date' = real session
  get_index_history(indexName, months<=12, endDate)   chained with next_end_date
  get_stock_history(symbol, months<=3, endDate)       chained with next_end_date; UNADJUSTED
  get_corporate_actions(symbol, fromDate, toDate)     'error' = lookup failed, not "none"
"""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.error
import urllib.request

URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"
PROTOCOL = "2025-03-26"
SOURCE = "nse_mcp_bhavcopy"
BULK_MAX = 50
RETRY_HTTP = {429, 500, 502, 503, 504}


class McpError(RuntimeError):
    """The endpoint answered, but with an error (JSON-RPC error, isError, or 'error' payload)."""


class TransportError(RuntimeError):
    """Network / HTTP failure that survived every retry."""


class SessionDateError(RuntimeError):
    """NSE reported a different trading session from the one we asked for."""


def http_transport(payload: dict, session: str | None, *, url: str = URL, timeout: float = 40):
    """POST one JSON-RPC message. Returns (http_status, session_id, body_text)."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "User-Agent": UA}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers,
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers.get("Mcp-Session-Id") or session, r.read().decode("utf-8", "replace")


def sse_to_json(body: str) -> str:
    """Streamable HTTP may answer as Server-Sent Events: keep the last 'data:' line."""
    if body.lstrip().startswith("event:") or body.startswith("data:") or "\ndata:" in body:
        data = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
        if data:
            return data[-1]
    return body


def check_session_date(reported: str | None, expected: str | None, what: str = "") -> None:
    """Raise SessionDateError unless NSE's reported session equals the expected one."""
    if expected is None:
        return
    if reported != expected:
        raise SessionDateError(f"{what} NSE reported session {reported}, expected {expected} "
                               "(holiday, weekend or data not yet published)".strip())


def previous_weekday(day: dt.date) -> dt.date:
    """Last Mon-Fri strictly before `day`. NSE holidays are NOT known here; the snapshot's
    own 'date' field is the authority and a mismatch is reported, never guessed away."""
    d = day - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


class NseMcpClient:
    def __init__(self, transport=None, *, retries: int = 3, backoff: float = 2.0, sleep=time.sleep):
        self.transport = transport or http_transport
        self.retries = max(1, retries)
        self.backoff = backoff
        self.sleep = sleep
        self.session: str | None = None
        self.initialized = False
        self._id = 0
        self.calls = 0

    # ---------- JSON-RPC plumbing ----------
    def _post(self, payload: dict):
        last = None
        for attempt in range(1, self.retries + 1):
            try:
                status, sid, body = self.transport(payload, self.session)
                if status in RETRY_HTTP:
                    raise TransportError(f"HTTP {status}")
                self.session = sid or self.session
                return status, body
            except urllib.error.HTTPError as e:  # 4xx other than 429 will not get better
                last = e
                if e.code not in RETRY_HTTP:
                    raise TransportError(f"HTTP {e.code}: {e.reason}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, TransportError) as e:
                last = e
            if attempt < self.retries:
                self.sleep(self.backoff * (2 ** (attempt - 1)))
        raise TransportError(f"{type(last).__name__}: {last} after {self.retries} attempts")

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def initialize(self) -> None:
        _, body = self._post({"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
                              "params": {"protocolVersion": PROTOCOL, "capabilities": {},
                                         "clientInfo": {"name": "financial-calculator-engine",
                                                        "version": "1.0"}}})
        msg = json.loads(sse_to_json(body))
        if "error" in msg:
            raise McpError(f"initialize: {msg['error']}")
        try:  # servers may answer 202 with no body
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except TransportError:
            pass
        self.initialized = True

    def call_tool(self, name: str, arguments: dict) -> dict:
        """Call one tool and return its parsed JSON payload. Retries malformed answers too."""
        if not self.initialized:
            self.initialize()
        last = None
        for attempt in range(1, self.retries + 1):
            self.calls += 1
            _, body = self._post({"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/call",
                                  "params": {"name": name, "arguments": arguments}})
            try:
                msg = json.loads(sse_to_json(body))
            except json.JSONDecodeError as e:
                last = McpError(f"{name}: answer is not JSON ({e})")
                if attempt < self.retries:
                    self.sleep(self.backoff * (2 ** (attempt - 1)))
                continue
            if "error" in msg:
                raise McpError(f"{name}: {msg['error']}")
            result = msg.get("result") or {}
            content = result.get("content") or []
            text = content[0].get("text") if content and isinstance(content[0], dict) else None
            if result.get("isError"):
                raise McpError(f"{name}: {str(text)[:300]}")
            if text is None:
                raise McpError(f"{name}: empty result")
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                raise McpError(f"{name}: tool text is not JSON: {str(text)[:200]}") from e
            if isinstance(data, dict) and data.get("error"):
                raise McpError(f"{name}: {data['error']}")
            return data
        raise last

    # ---------- typed helpers ----------
    def bulk_quote(self, symbols: list[str], expected_session: str | None = None) -> dict:
        """{symbol: quote}. Quotes whose date != expected_session are moved to 'stale'.
        Returns {"quotes": {...}, "stale": {sym: date}, "missing": [sym]}."""
        symbols = [s.strip().upper() for s in symbols if s and s.strip()]
        quotes, stale = {}, {}
        for i in range(0, len(symbols), BULK_MAX):
            data = self.call_tool("get_bulk_quote", {"symbols": symbols[i:i + BULK_MAX]})
            for q in data.get("quotes") or []:
                sym = str(q.get("symbol", "")).upper()
                close = q.get("close")
                if not sym or not isinstance(close, (int, float)) or close <= 0:
                    continue
                if expected_session and q.get("date") != expected_session:
                    stale[sym] = q.get("date")
                    continue
                quotes[sym] = {k: q.get(k) for k in ("open", "high", "low", "close", "prev_close",
                                                     "volume", "date")}
        missing = [s for s in symbols if s not in quotes and s not in stale]
        return {"quotes": quotes, "stale": stale, "missing": missing}

    def index_snapshot(self, index_name: str = "Nifty 50", date: str = "today") -> dict:
        """Exact-name match (the server's filter is a substring: 'nifty 50' also hits Nifty 500).
        Returns the row plus 'session_date' (what NSE used) and 'requested_date'."""
        data = self.call_tool("get_index_snapshot", {"date": date, "filter": index_name})
        rows = [r for r in data.get("indices") or []
                if str(r.get("indexName", "")).strip().lower() == index_name.strip().lower()]
        if not rows:
            raise McpError(f"get_index_snapshot: index '{index_name}' not in answer")
        row = dict(rows[0])
        row["session_date"] = data.get("date") or row.get("date")
        row["requested_date"] = data.get("requested_date")
        if row.get("date") and row["session_date"] != row["date"]:
            raise McpError(f"get_index_snapshot: row date {row['date']} != session {row['session_date']}")
        return row

    def _chain(self, tool: str, base_args: dict, chunk_months: int, total_months: int,
               end_date: str) -> list[dict]:
        out, end, fetched = {}, end_date, 0
        while fetched < total_months:
            months = min(chunk_months, total_months - fetched)
            data = self.call_tool(tool, {**base_args, "months": months, "endDate": end})
            for r in data.get("data") or []:
                if r.get("date"):
                    out[r["date"]] = r
            fetched += months
            nxt = data.get("next_end_date")
            if not nxt or not data.get("data"):
                break
            end = nxt
        return [out[d] for d in sorted(out)]

    def index_history(self, index_name: str = "Nifty 50", *, months: int = 24,
                      end_date: str = "today") -> list[dict]:
        rows = self._chain("get_index_history", {"indexName": index_name}, 12, months, end_date)
        return [r for r in rows if isinstance(r.get("close"), (int, float)) and r["close"] > 0]

    def stock_history(self, symbol: str, *, months: int = 15, end_date: str = "today",
                      series: str = "EQ") -> list[dict]:
        """UNADJUSTED daily bars (raw bhavcopy). Pair with corporate_actions() before use."""
        rows = self._chain("get_stock_history", {"symbol": symbol.upper()}, 3, months, end_date)
        return [r for r in rows if r.get("series", series) == series
                and isinstance(r.get("close"), (int, float)) and r["close"] > 0]

    def corporate_actions(self, symbol: str, from_date: str, to_date: str) -> dict:
        """{'actions': [...], 'warning': str|None}. An 'error' raises McpError: a failed
        lookup must never be read as 'no corporate actions'."""
        data = self.call_tool("get_corporate_actions",
                              {"symbol": symbol.upper(), "fromDate": from_date, "toDate": to_date})
        return {"actions": list(data.get("actions") or []), "warning": data.get("warning")}


def price_moving_actions(actions: list[dict], first_date: str, last_date: str) -> list[dict]:
    """SPLIT / BONUS (or any adjustmentFactor != 1) with ex-date inside (first, last].
    Such an event makes the unadjusted series jump, so momentum on it would be wrong."""
    out = []
    for a in actions or []:
        ex = a.get("exDate")
        factor = a.get("adjustmentFactor")
        moves = a.get("actionType") in ("SPLIT", "BONUS") or (
            isinstance(factor, (int, float)) and abs(factor - 1.0) > 1e-12)
        if ex and moves and first_date < ex <= last_date:
            out.append(a)
    return out
