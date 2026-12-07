"""Tests for engine/sources/nse_mcp.py. No network: a fake transport replays recorded answers."""
import datetime as dt
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources import nse_mcp  # noqa: E402
from sources.nse_mcp import (McpError, NseMcpClient, SessionDateError, TransportError,  # noqa: E402
                             check_session_date, previous_weekday, price_moving_actions, sse_to_json)

FIX = Path(__file__).resolve().parent / "fixtures" / "nse_mcp"


def fixture(name):
    return (FIX / f"{name}.json").read_text(encoding="utf-8").strip()


def rpc_result(text, mid=1, sse=False, is_error=False):
    body = json.dumps({"jsonrpc": "2.0", "id": mid,
                       "result": {"content": [{"type": "text", "text": text}], "isError": is_error}})
    return f"event: message\ndata: {body}\n\n" if sse else body


class FakeTransport:
    """Answers initialize, then tools/call from a {tool: [text, ...]} script (popped in order)."""

    def __init__(self, script, fail_first=0, http_status=200, sse=False):
        self.script = {k: list(v) for k, v in script.items()}
        self.fail_first = fail_first
        self.http_status = http_status
        self.sse = sse
        self.calls = []

    def __call__(self, payload, session):
        self.calls.append(payload)
        if self.fail_first:
            self.fail_first -= 1
            raise urllib.error.URLError("connection reset")
        method = payload.get("method")
        if method == "initialize":
            return 200, "sid-1", json.dumps({"jsonrpc": "2.0", "id": payload["id"],
                                             "result": {"protocolVersion": "2025-03-26"}})
        if method == "notifications/initialized":
            return 202, session, ""
        name = payload["params"]["name"]
        text = self.script[name].pop(0)
        return self.http_status, session, rpc_result(text, payload["id"], sse=self.sse)


def client(script, **kw):
    t = FakeTransport(script, **{k: v for k, v in kw.items() if k in ("fail_first", "http_status", "sse")})
    return NseMcpClient(t, retries=kw.get("retries", 3), sleep=lambda s: None), t


class PlumbingTests(unittest.TestCase):
    def test_sse_body_is_unwrapped(self):
        self.assertEqual(sse_to_json('event: message\ndata: {"a": 1}\n\n'), '{"a": 1}')
        self.assertEqual(sse_to_json('{"a": 1}'), '{"a": 1}')

    def test_initialize_once_and_session_id_kept(self):
        c, t = client({"get_bulk_quote": [fixture("bulk_quote")] * 2})
        c.bulk_quote(["RELIANCE"])
        c.bulk_quote(["TCS"])
        self.assertEqual(sum(1 for p in t.calls if p.get("method") == "initialize"), 1)
        self.assertEqual(c.session, "sid-1")

    def test_sse_answer_parses(self):
        c, _ = client({"get_bulk_quote": [fixture("bulk_quote")]}, sse=True)
        self.assertIn("TCS", c.bulk_quote(["TCS", "RELIANCE"])["quotes"])

    def test_retry_then_success(self):
        c, t = client({"get_bulk_quote": [fixture("bulk_quote")]}, fail_first=2)
        out = c.bulk_quote(["RELIANCE", "TCS"])
        self.assertEqual(len(out["quotes"]), 2)

    def test_retries_exhausted_raise_transport_error(self):
        c, _ = client({}, fail_first=10, retries=3)
        with self.assertRaises(TransportError):
            c.bulk_quote(["TCS"])

    def test_http_503_is_retried_then_fails(self):
        c, _ = client({"get_bulk_quote": [fixture("bulk_quote")] * 5}, http_status=503, retries=2)
        with self.assertRaises(TransportError):
            c.bulk_quote(["TCS"])

    def test_tool_error_payload_raises(self):
        c, _ = client({"get_corporate_actions": [json.dumps({"error": "NSE lookup failed"})]})
        with self.assertRaises(McpError):
            c.corporate_actions("INFY", "2018-01-01", "2019-01-01")

    def test_is_error_result_raises(self):
        t = FakeTransport({})

        def transport(payload, session):
            if payload.get("method") == "tools/call":
                return 200, session, rpc_result("unknown symbol", payload["id"], is_error=True)
            return t(payload, session)
        c = NseMcpClient(transport, sleep=lambda s: None)
        with self.assertRaises(McpError):
            c.call_tool("get_bulk_quote", {"symbols": ["X"]})

    def test_jsonrpc_error_raises(self):
        t = FakeTransport({})

        def transport(payload, session):
            if payload.get("method") == "tools/call":
                return 200, session, json.dumps({"jsonrpc": "2.0", "id": 9,
                                                 "error": {"code": -32602, "message": "bad args"}})
            return t(payload, session)
        c = NseMcpClient(transport, sleep=lambda s: None)
        with self.assertRaises(McpError):
            c.call_tool("get_bulk_quote", {"symbols": ["X"]})


class SessionDateTests(unittest.TestCase):
    def test_check_session_date(self):
        check_session_date("2026-12-04", "2026-12-04")
        check_session_date("2026-12-04", None)
        with self.assertRaises(SessionDateError):
            check_session_date("2026-12-03", "2026-12-04", "bulk_quote")

    def test_previous_weekday(self):
        self.assertEqual(previous_weekday(dt.date(2026, 12, 7)), dt.date(2026, 12, 4))  # Mon -> Fri
        self.assertEqual(previous_weekday(dt.date(2026, 12, 8)), dt.date(2026, 12, 7))

    def test_bulk_quote_stale_symbols_separated(self):
        c, _ = client({"get_bulk_quote": [fixture("bulk_quote")]})
        out = c.bulk_quote(["RELIANCE", "TCS", "NOSUCH"], expected_session="2026-12-07")
        self.assertEqual(out["quotes"], {})
        self.assertEqual(out["stale"], {"RELIANCE": "2026-12-04", "TCS": "2026-12-04"})
        self.assertEqual(out["missing"], ["NOSUCH"])

    def test_bulk_quote_matching_session(self):
        c, _ = client({"get_bulk_quote": [fixture("bulk_quote")]})
        out = c.bulk_quote(["reliance", "TCS"], expected_session="2026-12-04")
        self.assertEqual(out["quotes"]["RELIANCE"]["close"], 1341.6)
        self.assertEqual(out["quotes"]["TCS"]["date"], "2026-12-04")

    def test_bulk_quote_chunks_of_50(self):
        c, t = client({"get_bulk_quote": [json.dumps({"quotes": []})] * 3})
        c.bulk_quote([f"S{i}" for i in range(120)])
        sizes = [len(p["params"]["arguments"]["symbols"]) for p in t.calls
                 if p.get("method") == "tools/call"]
        self.assertEqual(sizes, [50, 50, 20])

    def test_index_snapshot_exact_name_and_holiday_date(self):
        c, _ = client({"get_index_snapshot": [fixture("index_snapshot")]})
        row = c.index_snapshot("Nifty 50", "2026-12-06")
        self.assertEqual(row["indexName"], "Nifty 50")  # not Nifty 500
        self.assertEqual(row["close"], 25698.9)
        self.assertEqual(row["session_date"], "2026-12-04")  # Sunday request -> Friday session
        self.assertEqual(row["requested_date"], "2026-12-06")

    def test_index_snapshot_missing_index(self):
        c, _ = client({"get_index_snapshot": [fixture("index_snapshot")]})
        with self.assertRaises(McpError):
            c.index_snapshot("Nifty Bank")


class HistoryTests(unittest.TestCase):
    def test_index_history_chains_and_sorts(self):
        older = json.dumps({"data": [{"close": 25000.0, "date": "2026-12-01"},
                                     {"close": 25670.0, "date": "2026-12-02"}],  # overlap de-duped
                            "next_end_date": "2026-11-30"})
        c, t = client({"get_index_history": [fixture("index_history"), older]})
        rows = c.index_history("Nifty 50", months=24, end_date="2026-12-04")
        self.assertEqual([r["date"] for r in rows],
                         ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"])
        args = [p["params"]["arguments"] for p in t.calls if p.get("method") == "tools/call"]
        self.assertEqual(args[0]["months"], 12)
        self.assertEqual(args[1]["endDate"], "2026-12-01")

    def test_stock_history_stops_when_empty(self):
        c, t = client({"get_stock_history": [fixture("stock_history"),
                                             json.dumps({"data": [], "next_end_date": "x"})]})
        rows = c.stock_history("TCS", months=15)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(1 for p in t.calls if p.get("method") == "tools/call"), 2)
        self.assertTrue(all(r["series"] == "EQ" for r in rows))

    def test_stock_history_drops_bad_rows(self):
        bad = json.dumps({"data": [{"close": 0, "date": "2026-12-01", "series": "EQ"},
                                   {"close": 10.0, "date": "2026-12-02", "series": "BE"},
                                   {"close": 11.0, "date": "2026-12-03", "series": "EQ"}]})
        c, _ = client({"get_stock_history": [bad]})
        self.assertEqual([r["date"] for r in c.stock_history("X", months=3)], ["2026-12-03"])


class CorporateActionTests(unittest.TestCase):
    def test_corporate_actions_parsed(self):
        c, _ = client({"get_corporate_actions": [fixture("corporate_actions")]})
        out = c.corporate_actions("INFY", "2018-01-01", "2019-01-01")
        self.assertEqual(len(out["actions"]), 3)
        self.assertIsNone(out["warning"])

    def test_price_moving_actions_only_split_bonus_in_window(self):
        acts = json.loads(fixture("corporate_actions"))["actions"]
        moving = price_moving_actions(acts, "2018-01-01", "2019-01-01")
        self.assertEqual([a["exDate"] for a in moving], ["2018-09-04"])
        self.assertEqual(price_moving_actions(acts, "2018-09-04", "2019-01-01"), [])  # ex on first day
        self.assertEqual(price_moving_actions(acts, "2019-01-01", "2020-01-01"), [])


class NoForbiddenHostsTests(unittest.TestCase):
    def test_only_official_mcp_endpoint(self):
        src = Path(nse_mcp.__file__).read_text(encoding="utf-8")
        self.assertEqual(nse_mcp.URL, "https://mcp.nseindia.in/bhavcopy/cm/mcp")
        for banned in ("www.nseindia.com/api", "yfinance", "nsepython", "bfinance"):
            self.assertNotIn(banned, src)


if __name__ == "__main__":
    unittest.main()
