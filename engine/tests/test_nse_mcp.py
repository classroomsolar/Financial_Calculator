"""Offline tests for sources/nse_mcp.py using responses recorded from NSE's MCP on 7 Dec 2026."""
import datetime as dt
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources import net  # noqa: E402
from sources.nse_mcp import (IST, McpError, NseMcpClient, SourceDataError,  # noqa: E402
                             adjust_for_corporate_actions, check_session, expected_session)

REC = Path(__file__).resolve().parent / "fixtures" / "recorded_2026_12_07"


def recorded(name):
    return (REC / name).read_text(encoding="utf-8")


class Replay:
    """Serve recorded replies by tool name; record every call."""
    def __init__(self, by_tool):
        self.by_tool, self.calls = by_tool, []

    def __call__(self, url, payload, headers):
        self.calls.append(payload)
        if payload.get("method") == "initialize":
            return 200, {}, recorded("mcp_initialize.txt").split("BODY ", 1)[1]
        if "id" not in payload:
            return 202, {}, ""
        name = payload["params"]["name"]
        body = self.by_tool[name]
        return 200, {}, body(payload["params"]["arguments"]) if callable(body) else body


def client(by_tool):
    r = Replay(by_tool)
    return NseMcpClient(post=r), r


class RecordedFormatTests(unittest.TestCase):
    def test_bulk_quote_real_reply_and_unknown_symbol(self):
        c, _ = client({"get_bulk_quote": recorded("mcp_bulk_quote.txt")})
        quotes, errors = c.bulk_quote(["RELIANCE", "tcs", "NOSUCHSYMBOL"])
        self.assertEqual(quotes["RELIANCE"]["close"], 1341.6)
        self.assertEqual(quotes["TCS"]["date"], "2026-12-04")
        self.assertEqual(errors, {"NOSUCHSYMBOL": "not found"})
        self.assertEqual(c.server_info["name"], "nse-bhavcopy-redis-mcp")

    def test_stock_history_real_chunk(self):
        c, r = client({"get_stock_history": recorded("mcp_stock_history.txt")})
        rows = c.stock_history("TCS", 3)
        self.assertEqual(len(rows), 60)
        self.assertEqual(rows[0]["date"], "2026-09-07")
        self.assertEqual(rows[-1]["close"], 2546.0)
        self.assertEqual([x["date"] for x in rows], sorted(x["date"] for x in rows))

    def test_index_history_and_snapshot(self):
        c, _ = client({"get_index_history": recorded("mcp_index_history.txt"),
                       "get_index_snapshot": recorded("mcp_index_snapshot.txt")})
        rows = c.index_history("Nifty 50", 3)
        self.assertEqual(rows[-1]["close"], 25698.9)
        snap = c.index_snapshot("today", "nifty 50")
        self.assertEqual(snap["date"], "2026-12-04")

    def test_unknown_symbol_inside_ok_reply_is_an_error(self):
        c, _ = client({"get_stock_history": recorded("mcp_bad_symbol_history.txt")})
        with self.assertRaises(SourceDataError):
            c.stock_history("NOSUCHSYMBOL", 3)

    def test_corporate_actions_real_infy_bonus(self):
        c, _ = client({"get_corporate_actions": recorded("mcp_corporate_actions.txt")})
        acts = c.corporate_actions("INFY", "2018-01-01", "2026-12-07")
        bonus = [a for a in acts if a["actionType"] == "BONUS"]
        self.assertEqual(bonus[0]["exDate"], "2018-09-04")
        self.assertEqual(bonus[0]["adjustmentFactor"], 0.5)


class ChainingAndErrorsTests(unittest.TestCase):
    def test_history_chains_by_next_end_date_and_dedupes(self):
        def chunk(args):
            end = args["endDate"]
            if end == "today":
                return json.dumps({"jsonrpc": "2.0", "id": 9, "result": {"content": [{"type": "text", "text": json.dumps(
                    {"data": [{"date": "2026-12-03", "close": 2, "series": "EQ"}, {"date": "2026-12-04", "close": 3, "series": "EQ"}],
                     "next_end_date": "2026-09-05"})}]}})
            return json.dumps({"jsonrpc": "2.0", "id": 9, "result": {"content": [{"type": "text", "text": json.dumps(
                {"data": [{"date": "2026-09-04", "close": 1, "series": "EQ"}, {"date": "2026-12-03", "close": 2, "series": "EQ"}],
                 "next_end_date": "2026-06-05"})}]}})
        c, r = client({"get_stock_history": chunk})
        rows = c.stock_history("X", 6)
        self.assertEqual([x["date"] for x in rows], ["2026-09-04", "2026-12-03", "2026-12-04"])
        months = [p["params"]["arguments"]["months"] for p in r.calls if p.get("method") == "tools/call"]
        self.assertEqual(months, [3, 3])

    def test_jsonrpc_error_and_is_error(self):
        c, _ = client({"get_bulk_quote": json.dumps({"jsonrpc": "2.0", "id": 2, "error": {"code": -32602, "message": "bad"}})})
        with self.assertRaises(McpError):
            c.bulk_quote(["A"])
        c, _ = client({"get_bulk_quote": json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"isError": True, "content": [{"type": "text", "text": "boom"}]}})})
        with self.assertRaises(McpError):
            c.bulk_quote(["A"])

    def test_sse_reply_is_parsed(self):
        body = 'event: message\ndata: ' + recorded("mcp_bulk_quote.txt").strip() + '\n\n'
        c, _ = client({"get_bulk_quote": body})
        quotes, _ = c.bulk_quote(["RELIANCE"])
        self.assertIn("RELIANCE", quotes)

    def test_net_retries_then_succeeds_and_never_retries_403(self):
        calls, sleeps = [], []

        class Resp:
            status, headers = 200, {}
            def read(self): return b"ok"
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def flaky(req, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.URLError("reset")
            return Resp()
        self.assertEqual(net.request("https://x.invalid", opener=flaky, sleep=sleeps.append)[2], "ok")
        self.assertEqual(sleeps, [2.0, 4.0])

        def forbidden(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
        calls.clear()
        with self.assertRaises(net.HttpError):
            net.request("https://x.invalid", opener=forbidden, sleep=lambda s: None)


class SessionAndAdjustmentTests(unittest.TestCase):
    def test_expected_session(self):
        mon_0730 = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)
        self.assertEqual(expected_session(mon_0730), dt.date(2026, 12, 4))       # Friday
        tue_2330 = dt.datetime(2026, 12, 8, 23, 30, tzinfo=IST)
        self.assertEqual(expected_session(tue_2330), dt.date(2026, 12, 8))

    def test_check_session(self):
        exp = dt.date(2026, 12, 4)
        self.assertEqual(check_session("2026-12-04", exp)[0], "ok")
        self.assertEqual(check_session("2026-12-03", exp)[0], "stale")
        self.assertEqual(check_session("2026-11-25", exp)[0], "failed")
        self.assertEqual(check_session("2026-12-05", exp)[0], "failed")

    def test_bonus_adjustment_real_infy_factor(self):
        bars = [{"date": "2018-09-03", "close": 1400.0, "open": 1390.0, "volume": 100},
                {"date": "2018-09-04", "close": 710.0, "open": 705.0, "volume": 300}]
        acts = json.loads(json.loads(recorded("mcp_corporate_actions.txt"))["result"]["content"][0]["text"])["actions"]
        adj, applied = adjust_for_corporate_actions(bars, acts)
        self.assertEqual(adj[0]["close"], 700.0)
        self.assertEqual(adj[0]["volume"], 200.0)
        self.assertEqual(adj[1]["close"], 710.0)
        self.assertEqual(bars[0]["close"], 1400.0)              # input untouched
        self.assertEqual([a["actionType"] for a in applied], ["BONUS"])


SECTOR_REC = Path(__file__).resolve().parent / "fixtures" / "recorded_2026_12_16_sector"


def sector_reply(name):
    """DH-3 (G166): the recorded TOOL TEXT of get_index_history (NSE Bhavcopy MCP, read 16 Dec 2026 through Claude's
    nse-bhavcopy connector; README_SOURCES.txt in the folder) wrapped in the JSON-RPC result envelope the runner's
    NseMcpClient unwraps (the same envelope as recorded_2026_12_07/mcp_index_history.txt). Only the envelope is added
    here; the text is byte for byte the recorded reply."""
    text = (SECTOR_REC / name).read_text(encoding="utf-8")
    return json.dumps({"jsonrpc": "2.0", "id": 5, "result": {"content": [{"type": "text", "text": text}]}})


class SectorIndexTests(unittest.TestCase):
    def test_sector_index_history_parsed(self):
        from universe import store
        c, r = client({"get_index_history": sector_reply("get_index_history_Nifty_Auto_1m_2026-12-16.txt")})
        rows = c.index_history("Nifty Auto", 1, "2026-12-16")
        self.assertEqual(len(rows), 22)
        self.assertEqual((rows[0]["date"], rows[0]["close"]), ("2026-11-16", 27570.25))
        self.assertEqual((rows[-1]["date"], rows[-1]["close"]), ("2026-12-16", 28539.8))
        bars = store.bars_from_mcp(rows, store.MCP_INDEX_FIELDS)
        self.assertEqual(bars[-1]["high"], 28992.55)
        self.assertEqual(r.calls[-1]["params"]["arguments"], {"indexName": "Nifty Auto", "months": 1,
                                                              "endDate": "2026-12-16"})
        # a newer sectoral index has close-only rows (no open / high / low): stored with empty OHLC, close kept
        c2, _ = client({"get_index_history": sector_reply("get_index_history_Nifty_Capital_Goods_1m_today.txt")})
        cg = store.bars_from_mcp(c2.index_history("Nifty Capital Goods", 1), store.MCP_INDEX_FIELDS)
        self.assertEqual((cg[-1]["date"], cg[-1]["close"], cg[-1]["open"]), ("2026-12-16", 15837.67, None))
        # a window before the index's first value is a tool-level "No data" reply -> SourceDataError, never rows
        c3, _ = client({"get_index_history": sector_reply("get_index_history_Nifty_Capital_Goods_no_data_2022-01-31.txt")})
        with self.assertRaises(SourceDataError):
            c3.index_history("Nifty Capital Goods", 1, "2022-01-31")


if __name__ == "__main__":
    unittest.main()
