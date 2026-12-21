"""W3.2 past Nifty 500 members: offline tests (no network).

Recorded behaviour of NSE's MCP (fixtures/past_members_2026_12_09/replies.json, 9 Dec 2026):
  * a merged stock (HDFC) answers "Symbol not found" for today's window, yet older windows still answer;
  * those older HDFC rows are series W3 (not the equity), so they are counted and dropped, never stored.
Other price rows below are SYNTHETIC test bars (labelled), never real prices.
"""
import datetime as dt
import gzip
import json
from pathlib import Path

import pytest

from sources.nse_mcp import SourceDataError
from universe import backfill, past_members as pm, store

FIX = Path(__file__).parent / "fixtures" / "past_members_2026_12_09" / "replies.json"
REC = json.loads(FIX.read_text(encoding="utf-8"))
TARGET = "2026-12-08"


def weekdays(a, z):
    d, out = dt.date.fromisoformat(a), []
    while d <= dt.date.fromisoformat(z):
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def synth(sym, a, z, series="EQ"):
    """SYNTHETIC bars (test only)."""
    return [{"symbol": sym, "series": series, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0 + i % 7,
             "prevClose": 100.0, "volume": 1000, "totalTradedValue": 100000.0, "date": d}
            for i, d in enumerate(weekdays(a, z))]


class FakeMcp:
    """Behaves like NseMcpClient.call: a {"error": ...} reply without data raises SourceDataError."""

    def __init__(self, bars_by_symbol, recorded_windows=None):
        self.bars, self.recorded = bars_by_symbol, recorded_windows or {}
        self.calls = []

    def call(self, tool, args):
        self.calls.append((tool, dict(args)))
        if tool == "get_index_snapshot":
            return {"date": TARGET, "indices": []}
        if tool == "get_corporate_actions":
            return {"actions": []}
        assert tool == "get_stock_history"
        sym, end = args["symbol"], args["endDate"]
        if (sym, end) in self.recorded:
            reply = self.recorded[(sym, end)]
        else:
            lo = backfill.months_back(dt.date.fromisoformat(end), args["months"]).isoformat()
            rows = [r for r in self.bars.get(sym, []) if lo < r["date"] <= end]
            reply = {"symbol": sym, "data": rows, "next_end_date": lo} if rows else \
                {"hint": "Use search_symbols tool to find valid symbols", "error": f"Symbol not found: {sym}"}
        if "error" in reply and "data" not in reply:
            raise SourceDataError(f"get_stock_history{args}: {reply['error']}")
        return reply


def run(tmp_path, listing, fake, **kw):
    f = backfill.Fetcher(fake, pause=0)
    kw.setdefault("calendar", [])
    rc = pm.run(tmp_path, listing, f, log=lambda *_: None, **kw)
    return rc, json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))


def test_committed_list_is_the_backtest_list():
    doc = pm.load_list()
    assert doc["count"] == len(doc["symbols"]) == 184
    assert set(doc["spans"]) == set(doc["symbols"])
    assert doc["source"]["file"] == "backtest_2026-12-04_6f83063c5c_f5a2065b.json"
    assert doc["source"]["commit"] == "69ccd3f"
    assert all(isinstance(s, list) and len(s) == 2 for v in doc["spans"].values() for s in v)


def test_recorded_hdfc_only_w3_rows_is_not_in_mcp(tmp_path):
    hdfc = REC["hdfc_2023_06_30"]
    fake = FakeMcp({}, {("HDFC", "2023-06-30"): hdfc})
    # the walk ends windows on month-ends only through next_end_date; give it the recorded window directly
    listing = {"symbols": ["HDFC"], "spans": {"HDFC": [["2022-12-16", "2023-07-13"]]}}
    orig = pm.walk_history

    def walk(f, sym, target, start, *a, **k):
        rows, notes, n = orig(f, sym, target, start, *a, **k)
        rows += f.call("get_stock_history", {"symbol": sym, "months": 3, "endDate": "2023-06-30"})["data"]
        return rows, notes, n + 1
    pm.walk_history = walk
    try:
        rc, man = run(tmp_path, listing, fake)
    finally:
        pm.walk_history = orig
    e = man["symbols"]["HDFC"]
    assert rc == 0 and e["status"] == "NOT_IN_MCP"
    assert e["non_normal_rows_returned"] == 3 and e["series_counts_returned"] == {"W3": 3}
    assert "W3" in e["reason"]
    assert not store.raw_path(tmp_path, "HDFC").exists()


def test_empty_recent_windows_do_not_stop_the_walk(tmp_path):
    # SYNTHETIC: a stock delisted on 2024-01-30 (recent windows answer "Symbol not found")
    fake = FakeMcp({"GONE": synth("GONE", "2021-12-07", "2024-01-30")})
    listing = {"symbols": ["GONE"], "spans": {"GONE": [["2022-12-16", "2024-02-01"]]}}
    rc, man = run(tmp_path, listing, fake)
    e = man["symbols"]["GONE"]
    assert e["status"] == "OK", e
    assert e["first_date"] == "2021-12-07" and e["last_date"] == "2024-01-30"
    assert e["notes"][0].startswith("window ending 2026-12-08: ")
    raw = store.read_bars(store.raw_path(tmp_path, "GONE"))
    assert [b["date"] for b in raw] == sorted({b["date"] for b in raw}) and len(raw) == e["rows"]
    with gzip.open(store.raw_path(tmp_path, "GONE"), "rt") as fh:
        assert fh.readline().strip() == ",".join(store.RAW_COLUMNS)
    assert store.adj_path(tmp_path, "GONE").exists()          # no split/bonus -> adjusted = raw, factor 1


def test_never_listed_symbol_walks_whole_window_then_not_in_mcp(tmp_path):
    fake = FakeMcp({})
    rc, man = run(tmp_path, {"symbols": ["NOPE"], "spans": {"NOPE": [["2023-03-31", "2024-03-28"]]}}, fake)
    e = man["symbols"]["NOPE"]
    assert e["status"] == "NOT_IN_MCP" and e["rows"] == 0 and e["non_normal_rows_returned"] == 0
    assert e["windows_called"] >= 20                           # 60 months / 3, never stopped early
    assert man["summary"]["not_in_mcp"] == ["NOPE"]


def test_history_starting_after_span_start_is_partial(tmp_path):
    fake = FakeMcp({"LATE": synth("LATE", "2024-06-03", "2026-12-08")})
    rc, man = run(tmp_path, {"symbols": ["LATE"], "spans": {"LATE": [["2022-12-16", "2026-09-30"]]}}, fake)
    e = man["symbols"]["LATE"]
    assert e["status"] == "PARTIAL"
    assert e["span_coverage"][0]["covered"] is False


def test_non_normal_rows_are_dropped_and_counted(tmp_path):
    bars = synth("MIX", "2021-12-07", "2026-12-08")
    bars[10] = dict(bars[10], series="N3")                    # a bond-series row instead of EQ on one date
    fake = FakeMcp({"MIX": bars})
    rc, man = run(tmp_path, {"symbols": ["MIX"], "spans": {"MIX": [["2022-12-16", "2026-09-30"]]}}, fake)
    e = man["symbols"]["MIX"]
    assert e["series_counts_returned"].get("N3") == 1 and e["non_normal_rows_returned"] == 1
    assert e["series_counts"] == {"EQ": len(bars) - 1}
    assert e["status"] == "PARTIAL" and e["series_unresolved_dates"] == [bars[10]["date"]]


def test_append_only_second_run_makes_no_history_call(tmp_path):
    fake = FakeMcp({"GONE": synth("GONE", "2021-12-07", "2024-01-30")})
    listing = {"symbols": ["GONE"], "spans": {"GONE": [["2022-12-16", "2024-02-01"]]}}
    run(tmp_path, listing, fake)
    before = store.raw_path(tmp_path, "GONE").read_bytes()
    fake.calls.clear()
    rc, man = run(tmp_path, listing, fake)
    assert rc == 0 and [c[0] for c in fake.calls] == ["get_index_snapshot"]
    assert store.raw_path(tmp_path, "GONE").read_bytes() == before


def test_batch_limit_leaves_pending_and_exit_10(tmp_path):
    fake = FakeMcp({})
    rc, man = run(tmp_path, {"symbols": ["A", "B"], "spans": {}}, fake, max_symbols=1)
    assert rc == 10 and man["summary"]["pending"] == ["B"]


def test_coverage_rules():
    bars = [{"date": "2022-12-19"}, {"date": "2024-03-27"}]
    c = pm.coverage(bars, [["2022-12-16", "2024-03-28"]], "2021-12-07")
    assert c[0]["covered"]
    c = pm.coverage(bars, [["2022-12-16", "2024-09-30"]], "2021-12-07")
    assert not c[0]["covered"]                                # ends half a year before the span end
    c = pm.coverage([{"date": "2021-12-07"}, {"date": "2023-01-02"}], [["2019-01-01", "2023-01-01"]], "2021-12-03")
    assert c[0]["covered"]                                    # span starts before the MCP window: window start counts


def test_duplicate_symbols_refused(tmp_path):
    p = tmp_path / "l.json"
    p.write_text(json.dumps({"symbols": ["A", "A"]}), encoding="utf-8")
    with pytest.raises(ValueError):
        pm.load_list(p)


def test_gap_count_against_calendar(tmp_path):
    bars = synth("GAP", "2023-01-02", "2023-03-31")
    bars = [b for b in bars if not ("2023-02-06" <= b["date"] <= "2023-02-10")]     # one missing week (SYNTHETIC)
    fake = FakeMcp({"GAP": bars})
    cal = weekdays("2021-12-07", "2026-12-08")
    rc, man = run(tmp_path, {"symbols": ["GAP"], "spans": {"GAP": [["2023-01-02", "2023-03-15"]]}}, fake, calendar=cal)
    e = man["symbols"]["GAP"]
    assert e["missing_sessions"] == 5 and e["missing_ranges"] == [["2023-02-06", "2023-02-10"]]
    assert e["missing_sessions_in_member_spans"] == 5
    assert man["gap_check"]["symbols_with_missing_sessions_in_spans"] == ["GAP"]


def test_calendar_from_committed_benchmarks_has_no_weekend_sessions():
    cal = pm.load_calendar()
    if not cal:
        pytest.skip("benchmarks not committed")
    assert cal == sorted(cal) and all(dt.date.fromisoformat(d).weekday() < 5 for d in cal)
    assert "2023-11-12" not in cal                            # Muhurat session (Sunday) left out


# ---------------- 07-7 (audit 22 Dec 2026): a reviewed override row added after the walk ----------------
def test_a_new_override_row_rebuilds_the_adjusted_file_without_a_price_call(tmp_path):
    """INFIBEAM's 1:1 bonus (ex-date 2022-03-14) is missing from NSE's list. The four real NSE closes around it; the walk
    is long done (status OK), so only the saved bars and events are used."""
    from universe import ca_overrides
    row = next(r for r in ca_overrides.load()["accepted"]["INFIBEAM"])
    assert (row["event"], row["ex_date"], row["factor"]) == ("EQUITY_FACTOR", "2022-03-14", 0.5)
    # CLAUDE.md rule 3 (NSE only, no BSE): the evidence is the company's own website
    assert row["source_url"].startswith("https://avenuesai.com/") and "bseindia" not in json.dumps(row)
    real = [("2022-03-10", 41.9, 43.8, 41.75), ("2022-03-11", 43.8, 44.75, 43.8), ("2022-03-14", 21.5, 21.5, 44.75),
            ("2022-03-15", 21.7, 21.05, 21.5)]
    raw = [{"date": d, "series": "EQ", "open": o, "high": max(o, c), "low": min(o, c), "close": c, "prev_close": p,
            "volume": 100.0, "traded_value": 1e6} for d, o, c, p in real]
    store.write_gz(store.raw_path(tmp_path, "INFIBEAM"), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    div = [{"exDate": "2022-03-15", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 0.1 Per Share"}]
    ca = {"status": "ok", "checked_from": "2022-03-10", "checked_to": "2022-03-15", "source": "x", "applied": [],
          "split_bonus_events": [], "other_events": [], "dividend_events": div}
    man = {"symbols": {"INFIBEAM": {"symbol": "INFIBEAM", "status": "OK", "rows": 4, "flags": [], "corporate_actions": ca,
                                    "first_date": "2022-03-10", "last_date": "2022-03-15"}}}
    store.save_json(tmp_path / "manifest.json", man)
    fake = FakeMcp({})
    rc, m = run(tmp_path, {"symbols": ["INFIBEAM"], "spans": {}}, fake)
    e = m["symbols"]["INFIBEAM"]
    assert rc == 0 and [c[0] for c in fake.calls] == ["get_index_snapshot"]
    adj = {b["date"]: b for b in store.read_bars(store.adj_path(tmp_path, "INFIBEAM"))}
    assert adj["2022-03-11"]["close"] == 22.375 and adj["2022-03-11"]["volume"] == 200 and adj["2022-03-14"]["close"] == 21.5
    assert e["flags"] == [] and e["status"] == "OK" and e["corporate_actions"]["dividend_events"] == div
    assert e["corporate_actions"]["applied"][0]["price_check"] == "confirmed" and "ca_checked_through" not in e
    before = e.pop("override_rebuilt_at_ist")
    _, m = run(tmp_path, {"symbols": ["INFIBEAM"], "spans": {}}, fake)                # once is enough
    assert m["symbols"]["INFIBEAM"].pop("override_rebuilt_at_ist") == before and m["symbols"]["INFIBEAM"] == e
