"""Batch B2 (old 6D): dividend rows in the store, backtest fixes, evidence statistics, index-fund shadow.

Offline. Stores and replies are SYNTHETIC stand-ins (made-up prices and dividend rows); never market evidence."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest  # noqa: E402
from universe import backfill, store  # noqa: E402
from test_universe_store import F, SyntheticMcp, manifest  # noqa: E402


# ------------------------------------------------------------------ step 1: dividends into the store (6C-M1)
class DivMcp(SyntheticMcp):
    """SYNTHETIC: two dividend rows (one with two amounts on one ex-date) for every symbol."""
    def call(self, tool, a):
        r = super().call(tool, a)
        if tool == "get_corporate_actions" and "actions" in r:
            r["actions"] = [x for x in r["actions"] if x["actionType"] != "DIVIDEND"] + [
                {"exDate": "2024-05-31", "actionType": "DIVIDEND", "adjustmentFactor": 1.0,
                 "purpose": "Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share"},
                {"exDate": "2025-10-27", "actionType": "DIVIDEND", "adjustmentFactor": 1.0,
                 "purpose": "Interim Dividend - Rs 6.25 Per Share"}]
        return r


def test_backfill_keeps_dividend_rows_and_backtest_reads_them(tmp_path):
    backfill.run(tmp_path, ["X"], F(DivMcp()), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["X"]
    ca = e["corporate_actions"]
    assert ca["status"] == "ok" and e["ca_checked_through"] == "2026-12-04"
    assert ca["dividend_events"] == [
        {"exDate": "2024-05-31", "actionType": "DIVIDEND",
         "purpose": "Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share"},
        {"exDate": "2025-10-27", "actionType": "DIVIDEND", "purpose": "Interim Dividend - Rs 6.25 Per Share"}]
    assert all(a["actionType"] != "DIVIDEND" for a in ca["other_events"])
    dv = backtest.dividend_events(e)
    assert dv["status"] == "OK" and dv["through"] == "2026-12-04"
    assert [(x[0], x[1]) for x in dv["events"]] == [("2024-05-31", 28.0), ("2025-10-27", 6.25)]


def test_failed_lookup_is_missing_never_no_dividends(tmp_path):
    backfill.run(tmp_path, ["X"], F(DivMcp(ca_fail={"X"})), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["X"]
    assert "dividend_events" not in e["corporate_actions"]
    assert backtest.dividend_events(e)["status"] == "MISSING"


def test_empty_list_after_a_good_lookup_means_no_dividends(tmp_path):
    class NoDiv(SyntheticMcp):
        def call(self, tool, a):
            r = super().call(tool, a)
            if tool == "get_corporate_actions" and "actions" in r:
                r["actions"] = [x for x in r["actions"] if x["actionType"] != "DIVIDEND"]
            return r
    backfill.run(tmp_path, ["Y"], F(NoDiv()), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["Y"]
    assert e["corporate_actions"]["dividend_events"] == []
    assert backtest.dividend_events(e)["status"] == "OK"


def _strip_dividends(st):
    m = manifest(st)
    for e in m["symbols"].values():
        e["corporate_actions"].pop("dividend_events", None)
        e["corporate_actions"].pop("dividend_lookup", None)
    (st / "manifest.json").write_text(json.dumps(m))


def test_old_entry_without_dividend_list_gets_one_full_window_reread(tmp_path):
    backfill.run(tmp_path, ["X", "Y"], F(DivMcp()), log=lambda *_: None)
    _strip_dividends(tmp_path)                         # an entry stored before batch B2
    adj_before = store.adj_path(tmp_path, "X").read_bytes()
    mcp = DivMcp()
    backfill.run(tmp_path, ["X", "Y"], F(mcp), log=lambda *_: None)
    ca_calls = [c[1] for c in mcp.log if c[0] == "get_corporate_actions"]
    hist_calls = [c for c in mcp.log if c[0] == "get_stock_history"]
    assert sorted(c["symbol"] for c in ca_calls) == ["X", "Y"]          # exactly one re-read per symbol
    assert all(c["fromDate"] <= "2021-12-06" and c["toDate"] == "2026-12-04" for c in ca_calls)  # full window
    assert not hist_calls                                                  # prices are not fetched again
    m = manifest(tmp_path)
    assert all(len(m["symbols"][s]["corporate_actions"]["dividend_events"]) == 2 for s in ("X", "Y"))
    assert store.adj_path(tmp_path, "X").read_bytes() == adj_before       # same adjusted series
    mcp2 = DivMcp()
    backfill.run(tmp_path, ["X", "Y"], F(mcp2), log=lambda *_: None)
    assert not [c for c in mcp2.log if c[0] == "get_corporate_actions"]  # complete now: no call


def test_failed_reread_keeps_the_adjusted_series_and_is_not_retried_for_the_target(tmp_path):
    backfill.run(tmp_path, ["X"], F(DivMcp()), log=lambda *_: None)
    _strip_dividends(tmp_path)
    mcp = DivMcp(ca_fail={"X"})
    backfill.run(tmp_path, ["X"], F(mcp), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["X"]
    assert e["corporate_actions"]["status"] == "ok" and store.adj_path(tmp_path, "X").exists()
    assert e["corporate_actions"]["dividend_lookup"]["status"] == "FAILED"
    assert e["dividend_refresh_tried_for"] == "2026-12-04"
    assert backtest.dividend_events(e)["status"] == "MISSING"
    mcp2 = DivMcp(ca_fail={"X"})
    backfill.run(tmp_path, ["X"], F(mcp2), log=lambda *_: None)
    assert not [c for c in mcp2.log if c[0] == "get_corporate_actions"]
