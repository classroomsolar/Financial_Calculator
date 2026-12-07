"""Step 2A: price store, backfill/incremental update, verification report and liquidity screen.

Offline. SyntheticMcp is a SYNTHETIC stand-in for NSE's MCP endpoint (made-up prices, reply shapes
copied from the recorded replies in fixtures/recorded_2026_12_07). Never market evidence."""
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.nse_mcp import McpError, SourceDataError  # noqa: E402
from universe import backfill, liquidity, store  # noqa: E402

LAST = dt.date(2026, 12, 4)
SPLIT_DAY = dt.date(2025, 6, 2)


def weekdays(a, b):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += dt.timedelta(days=1)


def px(sym, d):
    p = 100.0 + (d - dt.date(2021, 1, 1)).days * 0.01 + (5 if sym == "Y" else 0)
    if sym == "X" and d < SPLIT_DAY:
        p *= 2                                   # SYNTHETIC 1:2 split on SPLIT_DAY (factor 0.5)
    return round(p, 2)


class SyntheticMcp:
    def __init__(self, last=LAST, listing=None, holes=(), ca_fail=(), no_factor=(), tv_missing=(), revise=None,
                 block=()):
        self.block = set(block)          # (sym, date): long chunks return a BL row instead of EQ
        self.last, self.listing, self.holes = last, listing or {}, set(holes)
        self.ca_fail, self.no_factor, self.tv_missing, self.revise = set(ca_fail), set(no_factor), set(tv_missing), revise
        self.log = []

    def call(self, tool, a):
        self.log.append((tool, dict(a)))
        if tool == "get_index_snapshot":
            if a.get("filter") == "":
                return {"date": self.last.isoformat(), "indices": [{"indexName": n} for n in
                        ("Nifty 50", "Nifty 500", "Nifty200 Momentum 30", "NIFTY200 Quality 30", "Nifty Bank")]}
            return {"date": self.last.isoformat(), "indices": [{"indexName": "Nifty 50"}]}
        if tool in ("get_stock_history", "get_index_history"):
            end = self.last if a["endDate"] == "today" else min(dt.date.fromisoformat(a["endDate"]), self.last)
            start = backfill.months_back(end, a["months"])
            name = a.get("symbol") or a.get("indexName")
            if name == "NOSUCH":
                raise SourceDataError("Symbol not found: NOSUCH")
            first = self.listing.get(name, dt.date(2021, 11, 1))
            rows = []
            for d in weekdays(max(start + dt.timedelta(days=1), first), end):
                if (name, d) in self.holes:
                    continue
                c = px(name, d)
                if self.revise and self.revise == (name, d):
                    c += 1.0
                ser = "EQ"
                if (name, d) in self.block and a["months"] > 1:
                    ser, c = "BL", c - 3.0
                r = {"symbol": name, "series": ser, "open": c, "high": c, "low": c, "close": c, "prevClose": c,
                     "volume": 1000, "totalTradedValue": None if name in self.tv_missing else c * 1000,
                     "turnoverCr": 1.0, "date": d.isoformat()}
                rows.append(r)
            if not rows:
                raise SourceDataError(f"no data for {name}")
            return {"data": rows, "next_end_date": start.isoformat()}
        if tool == "get_corporate_actions":
            if a["symbol"] in self.ca_fail:
                return {"error": "NSE lookup failed"}
            acts = [{"exDate": "2024-01-10", "actionType": "DIVIDEND", "purpose": "Dividend", "adjustmentFactor": 1.0}]
            if a["symbol"] == "X":
                acts.append({"exDate": SPLIT_DAY.isoformat(), "actionType": "SPLIT", "purpose": "Split 10 to 5",
                             "adjustmentFactor": None if "X" in self.no_factor else 0.5})
            if a["symbol"] == "Y":          # like TVSMOTOR 2025-08-25: preference-share bonus, equity price unmoved
                acts.append({"exDate": "2025-08-25", "actionType": "BONUS", "purpose": "Scheme Of Arrangement - "
                             "Bonus Ncrps 4:1", "adjustmentFactor": 0.2})
                acts.append({"exDate": "2026-04-30", "actionType": "OTHER", "purpose": "Demerger",
                             "adjustmentFactor": 1.0})
            return {"symbol": a["symbol"], "actions": acts}
        if tool == "get_ltp_by_date":
            return px(a["symbol"], dt.date.fromisoformat(a["date"]))
        raise AssertionError(tool)


def F(mcp):
    return backfill.Fetcher(mcp, pause=0)


def manifest(st):
    return json.loads((st / "manifest.json").read_text())


# ---------------- store helpers ----------------
def test_slug_roundtrip_and_deterministic_gzip(tmp_path):
    assert store.slug("M&M") == "M%26M" and store.unslug(store.slug("Nifty 50")) == "Nifty 50"
    bars = [{"date": "2026-01-02", "series": "EQ", "open": 1.0, "high": 2.5, "low": 1.0, "close": 2.0,
             "prev_close": 1.0, "volume": 10.0, "traded_value": 20.0}]
    data = store.to_csv_bytes(bars, store.RAW_COLUMNS)
    store.write_gz(tmp_path / "a.csv.gz", data)
    store.write_gz(tmp_path / "b.csv.gz", data)
    assert (tmp_path / "a.csv.gz").read_bytes() == (tmp_path / "b.csv.gz").read_bytes()
    assert gzip.decompress((tmp_path / "a.csv.gz").read_bytes()).decode().splitlines()[1] == "2026-01-02,EQ,1,2.5,1,2,1,10,20"
    assert store.read_bars(tmp_path / "a.csv.gz")[0]["close"] == 2.0


def test_bars_from_mcp_prefers_eq_and_maps_fields():
    rows = [{"date": "2026-01-02", "series": "BE", "close": 5, "totalTradedValue": 1},
            {"date": "2026-01-02", "series": "EQ", "close": 6, "prevClose": 5, "totalTradedValue": 2},
            {"date": "2026-01-01", "series": "BE", "close": 4}]
    b = store.bars_from_mcp(rows)
    assert [x["date"] for x in b] == ["2026-01-01", "2026-01-02"]
    assert b[1]["series"] == "EQ" and b[1]["prev_close"] == 5 and b[1]["traded_value"] == 2


def test_merge_appends_only_new_sessions_and_reports_revisions():
    old = [{"date": "2026-01-01", "close": 1.0}, {"date": "2026-01-02", "close": 2.0}]
    new = [{"date": "2026-01-02", "close": 2.0}, {"date": "2026-01-05", "close": 3.0}]
    merged, rev = store.merge_bars(old, new)
    assert [b["date"] for b in merged] == ["2026-01-01", "2026-01-02", "2026-01-05"] and rev == []
    _, rev = store.merge_bars(old, [{"date": "2026-01-02", "close": 2.5}])
    assert rev and "2026-01-02" in rev[0]


def test_gaps_as_ranges():
    cal = ["d1", "d2", "d3", "d4", "d5", "d6"]
    g = store.gaps(["d2", "d5", "d6"], cal)
    assert g["missing_sessions"] == 2 and g["ranges"] == [["d3", "d4"]]
    assert g["starts_after_calendar_start"] and not g["ends_before_calendar_end"]


def test_jumps_threshold():
    bars = [{"date": "a", "close": 100.0}, {"date": "b", "close": 141.0}, {"date": "c", "close": 140.0},
            {"date": "d", "close": 70.0}]
    j = store.jumps(bars)
    assert [x["date"] for x in j] == ["b", "d"] and j[1]["change_pct"] == -50.0


# ---------------- backfill ----------------
def test_backfill_full_then_resume_and_idempotent(tmp_path):
    mcp = SyntheticMcp(listing={"NEW": dt.date(2026, 8, 3)})
    syms = ["X", "Y", "NEW", "NOSUCH"]
    rc = backfill.run(tmp_path, syms, F(mcp), max_symbols=2, log=lambda *_: None)
    assert rc == 10                                       # more to do
    m = manifest(tmp_path)
    assert set(k for k, v in m["symbols"].items() if v.get("status") == "ok") == {"X", "Y"}
    assert m["symbols"]["X"]["first_date"] <= "2021-12-06" and m["symbols"]["X"]["last_date"] == "2026-12-04"
    assert m["symbols"]["X"]["history_starts_late"] is False
    assert all(m["indices"][n]["status"] == "ok" for n in backfill.INDICES)
    rc = backfill.run(tmp_path, syms, F(mcp), log=lambda *_: None)
    assert rc == 0                                        # NOSUCH failed this pass: no endless loop
    m = manifest(tmp_path)
    assert m["symbols"]["NEW"]["first_date"] == "2026-08-03" and m["symbols"]["NEW"]["history_starts_late"]
    assert m["symbols"]["NOSUCH"]["status"] == "failed" and m["pending"] == ["NOSUCH"]
    before = len(mcp.log)
    shas = {s: m["symbols"][s]["raw_sha256"] for s in ("X", "Y", "NEW")}
    backfill.run(tmp_path, syms, F(mcp), log=lambda *_: None)
    calls = [c for c in mcp.log[before:] if c[0] in ("get_stock_history", "get_corporate_actions")]
    assert all(c[1]["symbol"] == "NOSUCH" for c in calls)  # complete symbols cost no call
    m2 = manifest(tmp_path)
    assert {s: m2["symbols"][s]["raw_sha256"] for s in shas} == shas


def test_incremental_update_appends_new_sessions_only(tmp_path):
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp(last=dt.date(2026, 11, 27))), log=lambda *_: None)
    old = store.read_bars(store.raw_path(tmp_path, "Y"))
    mcp = SyntheticMcp(last=LAST)
    backfill.run(tmp_path, ["Y"], F(mcp), log=lambda *_: None)
    new = store.read_bars(store.raw_path(tmp_path, "Y"))
    assert new[:len(old)] == old and [b["date"] for b in new[len(old):]] == \
        ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    hist = [c for c in mcp.log if c[0] == "get_stock_history"]
    assert len(hist) == 1                                 # one 3-month chunk covers the new week


def test_revision_triggers_full_refetch(tmp_path):
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp(last=dt.date(2026, 11, 27))), log=lambda *_: None)
    mcp = SyntheticMcp(last=LAST, revise=("Y", dt.date(2026, 11, 27)))
    backfill.run(tmp_path, ["Y"], F(mcp), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["Y"]
    assert any("REVISION" in n for n in e["notes"])
    assert len([c for c in mcp.log if c[0] == "get_stock_history"]) > 5


def test_split_adjustment_and_no_false_jump(tmp_path):
    mcp = SyntheticMcp()
    backfill.run(tmp_path, ["X", "Z"], F(mcp), log=lambda *_: None)
    raw = store.read_bars(store.raw_path(tmp_path, "X"))
    adj = store.read_bars(store.adj_path(tmp_path, "X"))
    assert len(store.jumps(raw)) == 1 and store.jumps(adj) == []
    pre = next(b for b in adj if b["date"] == "2025-05-30")
    raw_pre = next(b for b in raw if b["date"] == "2025-05-30")
    assert pre["close"] == pytest.approx(raw_pre["close"] * 0.5) and pre["volume"] == pytest.approx(2000)
    assert pre["traded_value"] == raw_pre["traded_value"] and pre["adj_factor"] == 0.5
    e = manifest(tmp_path)["symbols"]["X"]
    assert e["corporate_actions"]["applied"][0]["exDate"] == "2025-06-02"
    assert e["adjusted_status"] == "daily-use adjusted, not backtest-approved"


@pytest.mark.parametrize("kw", [{"ca_fail": {"X"}}, {"no_factor": {"X"}}])
def test_corporate_action_problems_flag_and_withhold_adjusted(tmp_path, kw):
    backfill.run(tmp_path, ["X"], F(SyntheticMcp(**kw)), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["X"]
    assert e["status"] == "ok" and e["flags"] == ["CORPORATE_ACTIONS_UNVERIFIED"]
    assert not store.adj_path(tmp_path, "X").exists() and store.raw_path(tmp_path, "X").exists()


def test_verify_report_gaps_jumps_spot_checks_tri(tmp_path):
    holes = {("Y", d) for d in (dt.date(2026, 3, 9), dt.date(2026, 3, 10), dt.date(2026, 7, 1))}
    mcp = SyntheticMcp(holes=holes, ca_fail={"Z"})
    backfill.run(tmp_path, ["X", "Y", "Z", "NOSUCH"], F(mcp), log=lambda *_: None)
    rep = backfill.verify(tmp_path, ["X", "Y", "Z", "NOSUCH"], F(mcp), n_checks=20)
    assert rep["gaps"]["Y"]["ranges"] == [["2026-03-09", "2026-03-10"], ["2026-07-01", "2026-07-01"]]
    assert rep["jump_check"]["count"] == 0 and rep["jump_check"]["raw_jumps_explained_by_applied_split_bonus"] == 1
    assert rep["spot_checks"]["n"] == 3 and rep["spot_checks"]["matches"] == 3   # only 3 ok symbols
    assert rep["spot_checks"]["rows"][0]["tool"] == "get_ltp_by_date"
    assert [x["symbol"] for x in rep["corporate_actions_unverified"]] == ["Y", "Z"]   # Y: contradicted factor
    assert rep["symbols_missing_or_failed"][0]["symbol"] == "NOSUCH"
    assert rep["tri_check"]["tri_names_found"] == [] and "niftyindices" in rep["tri_check"]["conclusion"]
    assert "survivorship" in rep["survivorship_limit"].lower()
    assert json.loads((tmp_path / "coverage_report.json").read_text())["target_session"] == "2026-12-04"


def test_unexplained_adjusted_jump_is_listed(tmp_path):
    backfill.run(tmp_path, ["X"], F(SyntheticMcp()), log=lambda *_: None)
    # simulate NSE omitting the split event: rebuild adjusted with no events
    raw = store.read_bars(store.raw_path(tmp_path, "X"))
    store.write_gz(store.adj_path(tmp_path, "X"), store.to_csv_bytes(store.adjust(raw, []), store.ADJ_COLUMNS))
    m = manifest(tmp_path)
    m["symbols"]["X"]["corporate_actions"]["applied"] = []
    store.save_json(tmp_path / "manifest.json", m)
    rep = backfill.verify(tmp_path, ["X"], None)
    assert rep["jump_check"]["count"] == 1
    assert "no corporate action" in rep["jump_check"]["adjusted_jumps"][0]["corporate_action_status"]
    assert "spot_checks" not in rep                       # offline verify: no network checks


def test_mcp_down_gives_exit_3(tmp_path, monkeypatch):
    class Down:
        def call(self, *a):
            raise McpError("HTTP 503")
    monkeypatch.setattr(backfill, "NseMcpClient", lambda: Down())
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\nX,x\n", encoding="utf-8")
    assert backfill.main(["run", "--store", str(tmp_path / "st"), "--universe", str(u)]) == 3


def test_budget_stops_starting_new_symbols(tmp_path):
    t = iter(range(0, 10000, 100))
    rc = backfill.run(tmp_path, ["X", "Y"], F(SyntheticMcp()), budget_s=150, clock=lambda: next(t), log=lambda *_: None)
    assert rc == 10 and set(manifest(tmp_path)["symbols"]) == {"X"}


# ---------------- liquidity ----------------
def test_liquidity_screen_drops_bottom_ten_percent(tmp_path):
    mcp = SyntheticMcp(listing={"NEW": dt.date(2026, 10, 1)}, tv_missing={"FB"})
    syms = [f"S{i:02d}" for i in range(17)] + ["NEW", "FB", "NOSUCH"]
    backfill.run(tmp_path, syms, F(mcp), log=lambda *_: None)
    res = liquidity.screen(tmp_path, syms)
    by = {r["symbol"]: r for r in res["rows"]}
    assert res["ranked"] == 19 and res["dropped"] == 2 and res["missing"] == 1   # ceil(1.9) = 2
    assert by["NOSUCH"]["status"] == "LIQUIDITY_DATA_MISSING" and by["NOSUCH"]["liquidity_rank"] is None
    assert "SHORT_HISTORY" in by["NEW"]["flags"] and by["NEW"]["sessions_in_window"] < by["S00"]["sessions_in_window"]
    assert "CLOSE_X_VOLUME_FALLBACK" in by["FB"]["flags"] and by["FB"]["fallback_sessions"] == by["FB"]["sessions_used"]
    dropped = [r["symbol"] for r in res["rows"] if r["status"] == "DROP_BOTTOM_10PCT"]
    ranks = sorted(r["liquidity_rank"] for r in res["rows"] if r["liquidity_rank"])
    assert len(dropped) == 2 and all(by[s]["liquidity_rank"] > 17 for s in dropped) and ranks == list(range(1, 20))
    assert res["eligible_count"] == 17 and "NOSUCH" not in res["eligible"]
    s00 = by["S00"]
    assert s00["window_from"] > "2026-06-04" and s00["window_to"] == "2026-12-04"


def test_liquidity_csv_written(tmp_path):
    backfill.run(tmp_path / "st", ["X", "Y"], F(SyntheticMcp()), log=lambda *_: None)
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\nX,x\nY,y\n", encoding="utf-8")
    assert liquidity.main(["--store", str(tmp_path / "st"), "--universe", str(u), "--out-csv", str(tmp_path / "l.csv"),
                           "--out-json", str(tmp_path / "l.json")]) == 0
    lines = (tmp_path / "l.csv").read_text().splitlines()
    assert lines[0].split(",") == liquidity.CSV_COLUMNS and len(lines) == 3


def test_trading_calendar_from_store_ignores_one_stray_or_missing_symbol(tmp_path):
    def put(sym, dates):
        bars = [{"date": d, "series": "EQ", "close": 1.0} for d in dates]
        store.write_gz(store.raw_path(tmp_path, sym), store.to_csv_bytes(bars, store.RAW_COLUMNS))
    put("A", ["d1", "d2", "d3", "d4"])
    put("B", ["d1", "d2", "d4"])          # suspended on d3: d3 is still a session (2 of 3)
    put("C", ["d1", "d3", "d4", "d5"])    # stray bar on d5 nobody else has: B and A ended -> 1 of 1 alive
    put("D", ["d2", "d3", "d4"])
    cal = store.trading_calendar(tmp_path, ["A", "B", "C", "D", "NONE"])
    assert cal == ["d1", "d2", "d3", "d4", "d5"]
    put("E", ["d1", "d2", "d3", "d4", "d5"])   # now d5 has 2 of 2 alive
    put("F", ["d1", "d2", "d3", "d4", "d6"])   # d6: F alone among F (alive) -> counted
    assert "d5" in store.trading_calendar(tmp_path, ["A", "B", "C", "D", "E", "F"])


def test_index_history_limit_recorded(tmp_path):
    mcp = SyntheticMcp(listing={n: dt.date(2024, 10, 7) for n in backfill.INDICES})
    backfill.run(tmp_path, ["Y"], F(mcp), log=lambda *_: None)
    e = manifest(tmp_path)["indices"]["Nifty 50"]
    assert e["first_date"] == "2024-10-07" and e["history_starts_late"] and "niftyindices" in e["history_limit"]
    assert e["kind"] == "price index (not TRI)"


def test_block_deal_row_is_replaced_by_the_eq_row(tmp_path):
    bad = {("Y", dt.date(2024, 8, 26)), ("Y", dt.date(2025, 1, 6)), ("X", dt.date(2023, 3, 1))}
    mcp = SyntheticMcp(block=bad)
    backfill.run(tmp_path, ["X", "Y"], F(mcp), log=lambda *_: None)
    y = {b["date"]: b for b in store.read_bars(store.raw_path(tmp_path, "Y"))}
    assert y["2024-08-26"]["series"] == "EQ" and y["2024-08-26"]["close"] == px("Y", dt.date(2024, 8, 26))
    e = manifest(tmp_path)["symbols"]["Y"]
    assert e["series_dates_repaired"] == ["2024-08-26", "2025-01-06"] and e["series_unresolved_dates"] == []
    assert {r["series"] for r in e["series_rows_dropped"]} == {"BL"} and e["series_counts"] == {"EQ": e["rows"]}


def test_old_store_rows_of_other_series_are_repaired_on_next_run(tmp_path):
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp()), log=lambda *_: None)
    bars = store.read_bars(store.raw_path(tmp_path, "Y"))
    bars[10] = dict(bars[10], series="T0", close=1.0)
    store.write_gz(store.raw_path(tmp_path, "Y"), store.to_csv_bytes(bars, store.RAW_COLUMNS))
    m = manifest(tmp_path)
    m["symbols"]["Y"].pop("store_rev")                   # written by an older version
    store.save_json(tmp_path / "manifest.json", m)
    mcp = SyntheticMcp()
    backfill.run(tmp_path, ["Y"], F(mcp), log=lambda *_: None)
    fixed = store.read_bars(store.raw_path(tmp_path, "Y"))[10]
    assert fixed["series"] == "EQ" and fixed["close"] == px("Y", dt.date.fromisoformat(fixed["date"]))
    assert [c[0] for c in mcp.log].count("get_stock_history") == 1   # one 1-month re-query, no refetch


def test_corporate_actions_try_again_is_retried(tmp_path):
    class Flaky(SyntheticMcp):
        n = 0

        def call(self, tool, a):
            if tool == "get_corporate_actions" and Flaky.n < 2:
                Flaky.n += 1
                raise SourceDataError("Corporate actions for X could not be fetched from NSE right now. "
                                      "This does NOT mean there are none - try again shortly.")
            return super().call(tool, a)
    waits = []
    f = backfill.Fetcher(Flaky(), pause=0, sleep=waits.append)
    backfill.run(tmp_path, ["X"], f, log=lambda *_: None)
    assert manifest(tmp_path)["symbols"]["X"]["corporate_actions"]["status"] == "ok" and waits == [20, 60]


def test_series_collision_at_source_is_a_recorded_gap_not_retried(tmp_path):
    lost = {("Y", d) for d in weekdays(dt.date(2022, 3, 1), dt.date(2022, 6, 30))}

    class Collide(SyntheticMcp):
        def call(self, tool, a):
            out = super().call(tool, a)
            if tool == "get_stock_history":
                for r in out["data"]:
                    if (r["symbol"], dt.date.fromisoformat(r["date"])) in lost:
                        r["series"] = "N3"          # like BRITANNIA: only the debenture row exists
            return out
    mcp = Collide()
    backfill.run(tmp_path, ["X", "Y"], F(mcp), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["Y"]
    assert len(e["series_unresolved_dates"]) == len(lost) and e["series_repair_pending"] == []
    assert e["flags_series"][0].startswith("SOURCE_SERIES_COLLISION")
    repairs = [c for c in mcp.log if c[0] == "get_stock_history" and c[1]["months"] == 1]
    assert 4 <= len(repairs) <= 6                      # month windows, not one call per date
    assert not any(b["date"] < "2022-07-01" and b["date"] >= "2022-03-01"
                   for b in store.read_bars(store.raw_path(tmp_path, "Y")))
    n = len(mcp.log)
    backfill.run(tmp_path, ["X", "Y"], F(mcp), log=lambda *_: None)
    assert [c[0] for c in mcp.log[n:]] == ["get_index_snapshot"]   # complete: nothing retried
    rep = backfill.verify(tmp_path, ["Y", "X"], None)
    assert rep["gap_summary"]["missing_sessions_total"] >= len(lost) - 5


def test_factor_contradicted_by_prices_withholds_adjusted_and_flags_demerger(tmp_path):
    backfill.run(tmp_path, ["X", "Y"], F(SyntheticMcp()), log=lambda *_: None)
    e = manifest(tmp_path)["symbols"]["Y"]
    assert e["corporate_actions"]["status"] == "CORPORATE_ACTIONS_UNVERIFIED"
    assert "contradicted" in e["corporate_actions"]["error"] and "Ncrps" in e["corporate_actions"]["error"]
    assert e["flags"] == ["CORPORATE_ACTIONS_UNVERIFIED", "DEMERGER_UNADJUSTED 2026-04-30"]
    assert not store.adj_path(tmp_path, "Y").exists()
    assert e["ca_checked_through"] == "2026-12-04"          # a lookup that worked is not retried daily
    x = manifest(tmp_path)["symbols"]["X"]["corporate_actions"]["applied"][0]
    assert x["price_check"] == "confirmed" and x["raw_move"] == pytest.approx(0.5, abs=0.01)
    rep = backfill.verify(tmp_path, ["X", "Y"], None)
    assert rep["demergers_unadjusted"] == [{"symbol": "Y", "flag": "DEMERGER_UNADJUSTED 2026-04-30"}]


def test_offline_upgrade_of_older_entries_needs_no_call(tmp_path):
    backfill.run(tmp_path, ["X", "Z"], F(SyntheticMcp()), log=lambda *_: None)
    m = manifest(tmp_path)
    for s in ("X", "Z"):
        m["symbols"][s]["store_rev"] = 3
        for a in m["symbols"][s]["corporate_actions"]["applied"]:
            a.pop("price_check")
    store.save_json(tmp_path / "manifest.json", m)
    store.adj_path(tmp_path, "X").unlink()
    mcp = SyntheticMcp()
    backfill.run(tmp_path, ["X", "Z"], F(mcp), log=lambda *_: None)
    assert [c[0] for c in mcp.log] == ["get_index_snapshot"]
    m = manifest(tmp_path)
    assert m["symbols"]["X"]["store_rev"] == backfill.STORE_REV and store.adj_path(tmp_path, "X").exists()
    assert m["symbols"]["X"]["corporate_actions"]["applied"][0]["price_check"] == "confirmed"


def test_jump_across_a_gap_is_labelled(tmp_path):
    holes = {("Z", d) for d in weekdays(dt.date(2023, 1, 2), dt.date(2023, 6, 30))}

    class Moves(SyntheticMcp):
        def call(self, tool, a):
            out = super().call(tool, a)
            if tool == "get_stock_history" and a.get("symbol") == "Z":
                for r in out["data"]:
                    if r["date"] >= "2023-07-01":
                        for k in ("open", "high", "low", "close", "prevClose"):
                            r[k] = r[k] * 2
            return out
    backfill.run(tmp_path, ["X", "Z"], F(Moves(holes=holes)), log=lambda *_: None)
    rep = backfill.verify(tmp_path, ["X", "Z"], None)
    j = rep["jump_check"]["adjusted_jumps"]
    assert len(j) == 1 and j[0]["symbol"] == "Z" and "data gap" in j[0]["corporate_action_status"]


def test_factor_inside_a_data_gap_is_kept_unchecked():
    raw = [{"date": "2023-08-30", "close": 400.0}, {"date": "2023-11-13", "close": 450.0}]
    keep, bad, unchecked = store.check_factors(raw, [{"exDate": "2023-09-21", "actionType": "BONUS", "factor": 0.8}])
    assert bad == [] and len(unchecked) == 1 and keep[0]["price_check"].startswith("unchecked")
    raw = [{"date": "2025-08-22", "close": 3294.6}, {"date": "2025-08-25", "close": 3284.7}]
    keep, bad, _ = store.check_factors(raw, [{"exDate": "2025-08-25", "actionType": "BONUS", "factor": 0.2}])
    assert keep == [] and bad[0]["price_check"] == "contradicted"
