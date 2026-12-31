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
        if tool == "get_bulk_quote":            # the newest day with a price, as NSE answers for a share that did not trade
            day = {s: max(d for d in weekdays(self.last - dt.timedelta(days=30), self.last) if (s, d) not in self.holes) for s in a["symbols"]}
            return {"quotes": [{"symbol": s, "close": px(s, d), "date": d.isoformat()} for s, d in day.items()]}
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


def test_an_older_snapshot_never_cuts_newer_stored_bars(tmp_path, monkeypatch):
    """07-9: NSE's snapshot answers a session BEFORE the store's own -> nothing is changed, exit 3 (red, next slot)."""
    monkeypatch.setattr(backfill, "today_ist", lambda now=None: LAST)
    backfill.run(tmp_path, ["X", "Y"], F(SyntheticMcp()), log=lambda *_: None)
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    lines = []
    mcp = SyntheticMcp(last=dt.date(2026, 12, 3))
    assert backfill.run(tmp_path, ["X", "Y"], F(mcp), log=lines.append) == 3
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == files
    assert any("SNAPSHOT_WENT_BACK" in x and "2026-12-03" in x and "2026-12-04" in x for x in lines)
    assert [c[0] for c in mcp.log] == ["get_index_snapshot"]
    # a stored session that lies in the future (a bad snapshot once) must not lock the store for good
    m = manifest(tmp_path)
    m["target_session"] = "2027-01-04"
    store.save_json(tmp_path / "manifest.json", m)
    assert backfill.run(tmp_path, ["X", "Y"], F(SyntheticMcp()), log=lambda *_: None) == 0


def test_a_bar_nse_adds_late_is_picked_up_with_a_note(tmp_path):
    """07-8: the 3-month answer of a daily update now holds a session the store missed -> stored, note LATE_BAR."""
    hole = {("Y", dt.date(2026, 11, 24))}
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp(last=dt.date(2026, 11, 27), holes=hole)), log=lambda *_: None)
    assert "2026-11-24" not in {b["date"] for b in store.read_bars(store.raw_path(tmp_path, "Y"))}
    backfill.run(tmp_path, ["Y"], F(SyntheticMcp()), log=lambda *_: None)
    days = [b["date"] for b in store.read_bars(store.raw_path(tmp_path, "Y"))]
    assert "2026-11-24" in days and days == sorted(set(days))
    e = manifest(tmp_path)["symbols"]["Y"]
    assert any(n.startswith("LATE_BAR") and "2026-11-24" in n for n in e["notes"]) and not any("REVISION" in n for n in e["notes"])


def test_merge_bars_takes_late_bars_of_a_normal_series_only():
    def b(d, series="EQ", c=1.0):
        return {"date": d, "series": series, "close": c}
    old = [b("2026-12-14"), b("2026-12-18")]
    new = [b("2026-12-11"), b("2026-12-14"), b("2026-12-15"), b("2026-12-16", "N3"), b("2026-12-18"), b("2026-12-21")]
    merged, rev = store.merge_bars(old, new)
    assert [x["date"] for x in merged] == ["2026-12-14", "2026-12-15", "2026-12-18", "2026-12-21"] and rev == []
    assert store.late_dates(old, new) == ["2026-12-15"]             # not before the first bar, not the bond row


def test_a_recent_collision_date_is_asked_again_once_a_week(tmp_path):
    """07-8: a date whose EQ row NSE's MCP lost was asked once, ever. Now: the last 3 months, at most every 7 days."""
    d = dt.date(2026, 11, 25)
    old_d = dt.date(2026, 3, 11)

    class Collide(SyntheticMcp):
        fixed = False

        def call(self, tool, a):
            out = super().call(tool, a)
            if tool == "get_stock_history" and a["symbol"] == "Z":
                for r in out["data"]:
                    if r["date"] == old_d.isoformat() or (r["date"] == d.isoformat() and not self.fixed):
                        r["series"] = "N3"
            return out

    def day(last, fixed=False):
        mcp = Collide(last=last)
        mcp.fixed = fixed
        backfill.run(tmp_path, ["Z"], F(mcp), log=lambda *_: None)
        asked = [c[1]["endDate"] for c in mcp.log if c[0] == "get_stock_history" and c[1]["months"] == 1]
        return asked, manifest(tmp_path)["symbols"]["Z"]["series_unresolved_dates"]
    both = [old_d.isoformat(), d.isoformat()]
    assert day(dt.date(2026, 11, 27))[1] == both
    assert day(dt.date(2026, 11, 30)) == ([], both)                               # 3 days later: not asked
    assert day(dt.date(2026, 12, 4)) == ([d.isoformat()], both)                   # a week later: only the recent one
    asked, left = day(dt.date(2026, 12, 11), fixed=True)
    assert left == [old_d.isoformat()]
    assert d.isoformat() in {b["date"] for b in store.read_bars(store.raw_path(tmp_path, "Z")) if b["series"] == "EQ"}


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


def _halving(day="2026-03-10", factor=0.5, prev=None, **ca):
    """SYNTHETIC raw bars at 100 that stand at 100 x factor from `day` on, prev_close = the last close (NSE's own)."""
    days = [d.isoformat() for d in weekdays(dt.date(2026, 1, 5), dt.date(2026, 4, 30))]
    raw, last = [], 100.0
    for d in days:
        c = 100.0 * factor if d >= day else 100.0
        raw.append({"date": d, "series": "EQ", "open": c, "high": c, "low": c, "close": c,
                    "prev_close": prev if prev is not None and d == day else last, "volume": 10.0, "traded_value": 1e3})
        last = c
    return raw


def _flags_of(tmp_path, raw, actions, sym="HALF"):
    e = {}
    backfill._adjusted(tmp_path, sym, raw, actions, e, {"checked_from": raw[0]["date"], "checked_to": raw[-1]["date"]},
                       raw[-1]["date"])
    return [f for f in e["flags"] if f.startswith("UNEXPLAINED_MOVE")], e


def test_a_halving_without_any_event_is_flagged_unexplained_move(tmp_path):
    """07-2: NSE's list leaves a split or bonus out (INFIBEAM 2022-03-14) -> the store flags the date."""
    d = "2026-03-10"
    fl, e = _flags_of(tmp_path, _halving(d), [])
    assert fl == [f"UNEXPLAINED_MOVE {d}"] and e["corporate_actions"]["status"] == "ok"
    assert e["corporate_actions"]["unexplained_moves"][0]["close_move"] == 0.5
    assert _flags_of(tmp_path, _halving(d, 2.0), [])[0] == [f"UNEXPLAINED_MOVE {d}"]            # a consolidation
    for act in ({"actionType": "BONUS", "purpose": "Bonus 1:1", "adjustmentFactor": 0.5},
                {"actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0},
                {"actionType": "OTHER", "purpose": "Scheme Of Arrangement", "adjustmentFactor": 1.0},   # residual flag
                {"actionType": "DIVIDEND", "purpose": "Special Dividend - Rs 50 Per Share"}):
        assert _flags_of(tmp_path, _halving(d), [dict(act, exDate=d)])[0] == [], act
    assert _flags_of(tmp_path, _halving(d), [{"exDate": d, "actionType": "DIVIDEND", "purpose": "Dividend - Rs 1 Per Share"}])[0]
    assert _flags_of(tmp_path, _halving(d, 0.75), [])[0] == []                                # an ordinary crash limit
    assert _flags_of(tmp_path, _halving(d, prev=80.0), [])[0] == [f"UNEXPLAINED_MOVE {d}"]    # audit 1, P6-2: also with another base of NSE
    crash = _halving(d)
    crash[[b["date"] for b in crash].index(d)]["open"] = 95.0                                 # fell during the day: real
    assert _flags_of(tmp_path, crash, [])[0] == []


def test_verify_names_an_unexplained_move_until_it_is_cleared(tmp_path, monkeypatch):
    from universe import ca_overrides
    raw = _halving()
    store.write_gz(store.raw_path(tmp_path, "HALF"), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    _, e = _flags_of(tmp_path, raw, [])
    e.update(status="ok", first_date=raw[0]["date"], last_date=raw[-1]["date"], rows=len(raw))
    store.save_json(tmp_path / "manifest.json", {"target_session": raw[-1]["date"], "symbols": {"HALF": e}, "indices": {}})
    rep = backfill.verify(tmp_path, ["HALF"], None)
    assert [r["symbol"] for r in rep["unexplained_moves"]["open"]] == ["HALF"]
    assert any(w.startswith("UNEXPLAINED_MOVE HALF 2026-03-10") for w in backfill.verify_warnings(rep))
    assert backfill.verify_failures(rep) == []
    monkeypatch.setattr(ca_overrides, "cleared_moves", lambda *a: {("HALF", "2026-03-10")})
    rep = backfill.verify(tmp_path, ["HALF"], None)
    assert rep["unexplained_moves"]["open"] == [] and backfill.verify_warnings(rep) == []


def test_cleared_moves_reads_only_complete_reviewed_rows(tmp_path):
    from universe import ca_overrides
    row = {"symbol": "HALF", "date": "2026-03-10", "flag": "UNEXPLAINED_MOVE", "decision": "CLEARED",
           "reviewed_by": "x", "reviewed_on": "2026-12-21", "evidence": "y"}
    bad = [dict(row, decision="EXCLUDE", symbol="B1"), dict(row, evidence="", symbol="B2"),
           dict(row, flag="CA_RESIDUAL_ABOVE_12PCT", symbol="B3")]
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"rows": [row] + bad}))
    assert ca_overrides.cleared_moves(p) == {("HALF", "2026-03-10")}
    p.write_text("not json")
    assert ca_overrides.cleared_moves(p) == set() == ca_overrides.cleared_moves(tmp_path / "none.json")
    # the committed file: every row of this flag that says CLEARED is complete and counts (a new row is no fault, P8-1)
    rows = json.loads(ca_overrides.SERIES_REVIEW_FILE.read_text(encoding="utf-8"))["rows"]
    mine = [r for r in rows if r.get("flag") == "UNEXPLAINED_MOVE" and r.get("decision") == "CLEARED"]
    assert ca_overrides.cleared_moves() == {(r["symbol"], r["date"]) for r in mine}


def test_a_move_inside_the_price_band_never_contradicts_a_small_factor():
    """07-10: 1:10 bonus (factor 0.909), stock up 5.6% on the ex-date (raw move 0.96) -> the factor is kept, marked
    unchecked (the price cannot tell). TVSMOTOR's 0.2 with an unmoved price stays contradicted."""
    def check(f, raw_move):
        raw = [{"date": "2026-12-17", "close": 100.0}, {"date": "2026-12-18", "close": 100.0 * raw_move}]
        return store.check_factors(raw, [{"exDate": "2026-12-18", "actionType": "BONUS", "factor": f}])
    keep, bad, unchecked = check(0.909091, 0.96)
    assert bad == [] and keep[0]["price_check"].startswith("unchecked") and unchecked == keep
    assert keep[0]["raw_move"] == 0.96
    keep, bad, unchecked = check(0.909091, 0.91)                      # the normal case stays confirmed
    assert keep[0]["price_check"] == "confirmed" and bad == unchecked == []
    for f, move in ((0.2, 0.997), (0.5, 0.99), (0.5, 0.75), (0.8, 1.05)):   # beyond the band: still contradicted
        keep, bad, _ = check(f, move)
        assert keep == [] and bad[0]["price_check"] == "contradicted", (f, move)


# ---------------- review fixes (8 Dec 2026) ----------------
def test_liquidity_excludes_known_source_gaps_but_counts_no_trade_days(tmp_path):
    """A SOURCE_SERIES_COLLISION date (NSE's MCP lost the EQ row) is a data gap: it leaves the average's
    denominator. A session simply missing from the store (no trade, e.g. a suspension) still counts as zero."""
    gap_days = [d for d in weekdays(dt.date(2026, 9, 1), dt.date(2026, 9, 4))]
    lost = {("Y", d) for d in gap_days}

    class Collide(SyntheticMcp):
        def call(self, tool, a):
            out = super().call(tool, a)
            if tool == "get_stock_history":
                for r in out["data"]:
                    if (r["symbol"], dt.date.fromisoformat(r["date"])) in lost:
                        r["series"] = "N3"
            return out
    syms = ["S0", "S1", "S2", "Y", "Z"]
    mcp = Collide(holes={("Z", d) for d in gap_days})          # Z: no row at all = a no-trade session
    backfill.run(tmp_path, syms, F(mcp), log=lambda *_: None)
    assert manifest(tmp_path)["symbols"]["Y"]["series_unresolved_dates"] == [d.isoformat() for d in gap_days]
    res = liquidity.screen(tmp_path, syms)
    by = {r["symbol"]: r for r in res["rows"]}
    n = res["window_sessions"]
    assert by["S0"]["sessions_in_window"] == n

    def avg(sym):
        bars = [b for b in store.read_bars(store.raw_path(tmp_path, sym)) if res["window_from"] <= b["date"] <= "2026-12-04"]
        return sum(b["traded_value"] for b in bars), len(bars)
    tot_y, used_y = avg("Y")
    tot_z, used_z = avg("Z")
    assert used_y == used_z == n - len(gap_days)
    assert by["Y"]["sessions_in_window"] == n - len(gap_days)                   # gaps left out
    assert by["Y"]["avg_daily_traded_value_rs"] == round(tot_y / (n - len(gap_days)), 2)
    assert f"SOURCE_GAPS_EXCLUDED_{len(gap_days)}" in by["Y"]["flags"]
    assert by["Z"]["sessions_in_window"] == n                                   # no-trade days count as zero
    assert by["Z"]["avg_daily_traded_value_rs"] == round(tot_z / n, 2)
    assert not any(f.startswith("SOURCE_GAPS_EXCLUDED") for f in by["Z"]["flags"])


def test_liquidity_gap_list_also_read_from_pending_repairs_and_ignores_dates_with_a_bar(tmp_path):
    backfill.run(tmp_path, ["S0", "S1", "S2"], F(SyntheticMcp()), log=lambda *_: None)
    m = manifest(tmp_path)
    bars = store.read_bars(store.raw_path(tmp_path, "S1"))
    drop = [b["date"] for b in bars if "2026-10-05" <= b["date"] <= "2026-10-06"]
    keep = [b for b in bars if b["date"] not in drop]
    store.write_gz(store.raw_path(tmp_path, "S1"), store.to_csv_bytes(keep, store.RAW_COLUMNS))
    m["symbols"]["S1"]["series_repair_pending"] = drop
    m["symbols"]["S1"]["series_unresolved_dates"] = ["2026-11-02"]   # listed, but a bar exists: counts normally
    store.save_json(tmp_path / "manifest.json", m)
    res = liquidity.screen(tmp_path, ["S0", "S1", "S2"])
    by = {r["symbol"]: r for r in res["rows"]}
    assert by["S1"]["sessions_in_window"] == res["window_sessions"] - 2
    assert "SOURCE_GAPS_EXCLUDED_2" in by["S1"]["flags"]


def test_liquidity_cli_exits_nonzero_on_empty_store(tmp_path, capsys):
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\nX,x\n", encoding="utf-8")
    assert liquidity.main(["--store", str(tmp_path / "empty"), "--universe", str(u)]) != 0


def test_today_is_the_ist_date_not_the_runner_utc_date():
    utc_evening = dt.datetime(2026, 12, 7, 20, 0, tzinfo=dt.timezone.utc)   # 01:30 IST on 8 Dec
    assert backfill.today_ist(utc_evening) == dt.date(2026, 12, 8)
    assert backfill.today_ist(dt.datetime(2026, 12, 7, 18, 29, tzinfo=dt.timezone.utc)) == dt.date(2026, 12, 7)


def test_chunks_from_today_step_back_from_the_ist_date(monkeypatch):
    monkeypatch.setattr(backfill, "today_ist", lambda now=None: dt.date(2026, 12, 8))

    class NoNext:
        def __init__(self):
            self.log = []

        def call(self, tool, a):
            self.log.append(dict(a))
            return {"data": [{"date": "2026-12-04"}]}          # no next_end_date: caller steps back itself
    mcp = NoNext()
    backfill.Fetcher(mcp, pause=0).chunks("get_stock_history", "symbol", "X", 3, "today", "2026-01-01")
    assert mcp.log[0]["endDate"] == "today"
    assert mcp.log[1]["endDate"] == backfill.months_back(dt.date(2026, 12, 8), 3).isoformat()


def _verify_cli(tmp_path, monkeypatch, mcp, syms):
    backfill.run(tmp_path / "st", syms, F(mcp), log=lambda *_: None)
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\n" + "".join(f"{s},{s.lower()}\n" for s in syms), encoding="utf-8")
    monkeypatch.setattr(backfill, "NseMcpClient", lambda: mcp)
    monkeypatch.setattr(backfill, "CALL_PAUSE_S", 0)
    return backfill.main(["verify", "--store", str(tmp_path / "st"), "--universe", str(u), "--checks", "5"])


def test_verify_cli_exit_0_when_clean(tmp_path, monkeypatch, capsys):
    assert _verify_cli(tmp_path, monkeypatch, SyntheticMcp(), ["X", "S1"]) == 0
    assert '"verify_failures": []' in capsys.readouterr().out


def test_verify_cli_fails_on_spot_check_mismatch(tmp_path, monkeypatch, capsys):
    class Wrong(SyntheticMcp):
        def call(self, tool, a):
            out = super().call(tool, a)
            return out + 1.0 if tool == "get_ltp_by_date" and a["symbol"] == "S1" else out
    assert _verify_cli(tmp_path, monkeypatch, Wrong(), ["X", "S1"]) == backfill.VERIFY_FAILED_EXIT
    assert "SPOT_CHECK_MISMATCH S1" in capsys.readouterr().out


def test_verify_cli_fails_on_failed_symbol(tmp_path, monkeypatch, capsys):
    assert _verify_cli(tmp_path, monkeypatch, SyntheticMcp(), ["X", "NOSUCH"]) == backfill.VERIFY_FAILED_EXIT
    assert "SYMBOL_NOT_OK NOSUCH" in capsys.readouterr().out


def test_verify_failures_lists_spot_check_errors_too():
    rep = {"symbols_missing_or_failed": [],
           "spot_checks": {"rows": [{"symbol": "A", "date": "2026-01-02", "match": True},
                                    {"symbol": "B", "date": "2026-01-02", "match": False, "error": "HTTP 503"}]}}
    out = backfill.verify_failures(rep)
    assert len(out) == 1 and out[0].startswith("SPOT_CHECK_MISMATCH B 2026-01-02")
    assert backfill.verify_failures({"symbols_missing_or_failed": []}) == []      # offline verify: nothing to fail


def test_market_data_workflow_guards():
    """Review of PR #6: PR runs verify-only, rollback copy kept, failures not hidden, log before failing."""
    wf = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    publish = next(ln for ln in wf.splitlines() if ln.strip().startswith("PUBLISH:"))
    assert "github.event_name == 'schedule'" in publish and "github.event_name == 'workflow_dispatch'" in publish
    assert "github.ref == 'refs/heads/main'" in publish and "pull_request" not in publish
    for ln in wf.splitlines():
        if any(k in ln for k in ("backfill.py verify", "liquidity.py --store", "classify.py build", "backfill.py run")):
            assert "|| true" not in ln, ln
    assert 'if [ "$PUBLISH" != true ]; then' in wf and "push to $2 refused" in wf          # push.sh refuses
    assert "remote set-url --push origin" in wf                                          # read-only copies
    assert "Guard - pull_request runs are verify-only" in wf and "Guard - verify-only run changed no branch" in wf
    assert "HEAD:refs/heads/market-data-prev" in wf and "*VERIFIED-OK*" in wf
    assert "git push --force origin FETCH_HEAD:refs/heads/market-data" in wf             # restore command documented
    i_log, i_fail = wf.index("- name: Publish log"), wf.index("- name: Fail the job")
    assert i_log < i_fail and "if: always()" in wf[i_log:i_log + 200] and "if: always()" in wf[i_fail:i_fail + 200]
    assert "NSE Indices Ltd" in wf


def test_spot_check_asks_the_old_symbol_for_stitched_dates(tmp_path):
    """11 Dec 2026: a stitched rename's pre-rename bars are checked against the OLD symbol at NSE."""
    bars = [{"date": "2022-07-05", "open": 793.05, "high": 793.05, "low": 793.05, "close": 793.05,
             "prev_close": 793.05, "volume": 1, "traded_value": 1.0, "series": "EQ"},
            {"date": "2024-06-07", "open": 1200.0, "high": 1200.0, "low": 1200.0, "close": 1200.0,
             "prev_close": 1200.0, "volume": 1, "traded_value": 1.0, "series": "EQ"}]
    cols = list(bars[0])
    store.write_gz(store.raw_path(tmp_path, "UNITDSPR"), store.to_csv_bytes(bars, cols))
    man = {"symbols": {"UNITDSPR": {"status": "ok", "stitched_from": {
        "old": "MCDOWELL-N", "last_old_session": "2024-06-06"}}}}
    closes = {("MCDOWELL-N", "2022-07-05"): 793.05, ("UNITDSPR", "2024-06-07"): 1200.0}

    class Fake:
        def __init__(self):
            self.asked = []

        def call(self, tool, a):
            self.asked.append(a["symbol"])
            return closes.get((a["symbol"], a["date"]))

    seen = {}
    for seed in map(str, range(40)):
        fk = Fake()
        row = backfill.spot_checks(tmp_path, man, fk, 1, seed)[0]
        assert row["match"], row
        seen[row["date"]] = (fk.asked[0], row.get("queried_symbol"))
    assert seen["2022-07-05"] == ("MCDOWELL-N", "MCDOWELL-N")
    assert seen["2024-06-07"] == ("UNITDSPR", None)


# ---------------------------------------------------------------- G140 (B2-3): large cash events are flagged
def _cash_raw():
    """SYNTHETIC raw bars: close 100 every day."""
    return [{"date": d, "series": "EQ", "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
             "prev_close": 100.0, "volume": 1.0, "traded_value": 100.0}
            for d in ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09"]]


def test_large_special_dividend_flags_unadjusted_event():
    """G140: a DIVIDEND or RIGHTS ex-date whose AMOUNT (NSE's corporate-action text, never the price move) is at
    least min_share of the T-1 raw close is an unadjusted cash event; a smaller one is not; an amount that cannot
    be read is flagged (fail closed); a reviewed factor date is not."""
    divs = [{"exDate": "2026-03-03", "actionType": "DIVIDEND", "purpose": "Special Dividend - Rs 5 Per Share"},
            {"exDate": "2026-03-04", "actionType": "DIVIDEND", "purpose": "Interim Dividend - Rs 1 Per Share"},
            {"exDate": "2026-03-05", "actionType": "DIVIDEND", "purpose": "Dividend"},
            {"exDate": "2026-03-06", "actionType": "DIVIDEND", "purpose": "Final Dividend - Rs 1 Per Share"},
            {"exDate": "2026-03-06", "actionType": "DIVIDEND", "purpose": "Special Dividend - Rs 1.5 Per Share"}]
    rights = [{"exDate": "2026-03-09", "actionType": "RIGHTS", "purpose": "Rights 1:4 @ Premium Rs 20/-"}]
    ev = store.unadjusted_cash_events(_cash_raw(), divs, rights, 0.02)
    got = {(e["ex_date"], e["kind"]): e for e in ev}
    assert set(got) == {("2026-03-03", "DIVIDEND"), ("2026-03-05", "DIVIDEND"), ("2026-03-06", "DIVIDEND"),
                        ("2026-03-09", "RIGHTS")}
    assert got[("2026-03-03", "DIVIDEND")]["share"] == pytest.approx(0.05)
    assert got[("2026-03-05", "DIVIDEND")]["share"] is None                    # no amount printed: flagged
    assert got[("2026-03-06", "DIVIDEND")]["share"] == pytest.approx(0.025)    # Rs 1 + Rs 1.5 on one ex-date
    # rights 1 new for 4 held at an issue price of at least Rs 20 (premium; face value unknown): the price effect is
    # at most 1 x (100 - 20) / (5 x 100) = 16%
    assert got[("2026-03-09", "RIGHTS")]["share"] == pytest.approx(0.16)
    small = [{"exDate": "2026-03-09", "actionType": "RIGHTS", "purpose": "Rights 1:10 @ Premium Rs 95/-"}]
    assert store.unadjusted_cash_events(_cash_raw(), [], small, 0.02) == []    # at most 1 x 5 / 1100 = 0.45%
    odd = [{"exDate": "2026-03-09", "actionType": "RIGHTS", "purpose": "Rights Issue"}]
    assert store.unadjusted_cash_events(_cash_raw(), [], odd, 0.02)[0]["share"] is None
    assert store.unadjusted_cash_events(_cash_raw(), divs, rights, 0.02, reviewed_dates={"2026-03-03"}) and \
        ("2026-03-03", "DIVIDEND") not in {(e["ex_date"], e["kind"]) for e in
                                           store.unadjusted_cash_events(_cash_raw(), divs, rights, 0.02,
                                                                        reviewed_dates={"2026-03-03"})}


def test_rights_issue_exact_needs_a_ratio_and_a_price_that_is_not_a_premium():
    """G158 (AR-E17): a rights issue is adjusted automatically (factor TERP / P) only when NSE's text gives the ratio
    AND the issue price itself; a price printed only as a premium (face value not given) is not exact."""
    assert store.rights_issue_exact("Rights 1:4 @ Rs 20/-")
    assert store.rights_issue_exact("Rights 3:10 @ Rs. 145.50 Per Share")
    assert not store.rights_issue_exact("Rights 1:4 @ Premium Rs 20/-")
    assert not store.rights_issue_exact("Rights 1:6 @ Premium of Rs 2045/-")
    assert not store.rights_issue_exact("Rights Issue")
    assert not store.rights_issue_exact("Rights @ Rs 20/-")                    # no ratio
    assert not store.rights_issue_exact(None)


# ---------------------------------------------------------------- G042 (MB-5): PC bhavcopy backfill
LEGACY_HDR = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,"
UDIFF_HDR = ("TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,"
             "OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,"
             "ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4")
PC_LOST = [dt.date(2024, 7, d) for d in (3, 4, 5, 8, 9, 10)]     # spans the 8 Jul 2024 legacy -> UDiFF change


def _prev_weekday(d):
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


class PrevMcp(SyntheticMcp):
    """SYNTHETIC MCP whose prevClose is the previous session's close (as NSE's own), so the join check can run."""
    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history":
            for r in out["data"]:
                r["prevClose"] = px(r["symbol"], _prev_weekday(dt.date.fromisoformat(r["date"])))
        return out


class PcCollide(PrevMcp):
    """NSE's MCP keeps a bond row (N5, price 1050) instead of Z's EQ row on PC_LOST (the NTPC shape)."""
    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history":
            for r in out["data"]:
                if r["symbol"] == "Z" and dt.date.fromisoformat(r["date"]) in PC_LOST:
                    r.update(series="N5", open=1050.0, high=1050.0, low=1050.0, close=1050.0, prevClose=1049.0)
        return out


def _bhav_files(folder, syms=("X", "Z"), bump=None, rename=None, field_bump=None):
    """SYNTHETIC bhavcopy files for PC_LOST in the right format per date (legacy before 8 Jul 2024, UDiFF from it),
    with the same numbers as the SYNTHETIC MCP's EQ rows, plus Z's bond row; one legacy day zipped."""
    import zipfile
    folder.mkdir(parents=True, exist_ok=True)
    for d in PC_LOST:
        rows = []
        for s in syms:
            c = px(s, d) + ((bump or {}).get((s, d), 0.0))
            p = px(s, _prev_weekday(d))
            fb = (field_bump or {}).get((s, d)) or {}
            f = {k: (c * 1000 if k == "traded_value" else 1000 if k == "volume" else c) for k in
                 ("open", "high", "low", "close", "volume", "traded_value")}
            for k, how in fb.items():
                f[k] = how(f[k])
            rows.append(((rename or {}).get((s, d), s), "EQ", f, p))
        rows.append(("Z", "N5", {"open": 1050.0, "high": 1050.0, "low": 1050.0, "close": 1050.0, "volume": 3,
                                 "traded_value": 3150.0}, 1049.0))
        rows = [(s, ser, f["open"], f["high"], f["low"], f["close"], p, f["volume"], f["traded_value"])
                for s, ser, f, p in rows]
        if d < dt.date(2024, 7, 8):
            ts = d.strftime("%d-%b-%Y").upper()
            lines = [LEGACY_HDR] + [f"{s},{ser},{o},{h},{lo},{c},{c},{p},{q},{v},{ts},1,INE000SYN{i:03d},"
                                    for i, (s, ser, o, h, lo, c, p, q, v) in enumerate(rows)]
            name = f"cm{d.strftime('%d%b%Y').upper()}bhav.csv"
        else:
            iso = d.isoformat()
            lines = [UDIFF_HDR] + [f"{iso},{iso},CM,NSE,STK,{900 + i},INE000SYN{i:03d},{s},{ser},,,,,SYNTHETIC {s},"
                                   f"{o},{h},{lo},{c},{c},{p},,{c},,,{q},{v},1,F1,1,,,,,"
                                   for i, (s, ser, o, h, lo, c, p, q, v) in enumerate(rows)]
            name = f"BhavCopy_NSE_CM_0_0_0_{d.strftime('%Y%m%d')}_F_0000.csv"
        text = "\n".join(lines) + "\n"
        if d == PC_LOST[0]:
            with zipfile.ZipFile(folder / (name + ".zip"), "w") as zf:
                zf.writestr(name, text)
        else:
            (folder / name).write_text(text)
    return folder


def test_pc_backfill_rows_pass_store_checks(tmp_path, capsys):
    """G042 (MB-5): bars rebuilt from LOCAL bhavcopy files (both formats, SYNTHETIC) fill the SOURCE_SERIES_COLLISION
    gaps with exactly the bars NSE's MCP would have stored (same CSV bytes as a store that never had the collision),
    pass the store's checks (overlap, prev_close join within 0.01, factor check, residuals), clear the collision
    flag, leave 0 gated sessions, and carry PC_BACKFILL provenance in the verify report. A dry run writes nothing."""
    from universe import pc_backfill
    clean, st = tmp_path / "clean", tmp_path / "store"
    backfill.run(clean, ["X", "Z"], F(PrevMcp()), log=lambda *_: None)
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    z = manifest(st)["symbols"]["Z"]
    assert sorted(z["series_unresolved_dates"]) == [d.isoformat() for d in PC_LOST]
    assert backfill.verify(st, ["X", "Z"], None)["gated"]["sessions"] == len(PC_LOST)
    files = _bhav_files(tmp_path / "bhav")

    # plan: the dates Jay downloads
    assert pc_backfill.plan(st)["dates"] == [d.isoformat() for d in PC_LOST]

    before = {p: p.read_bytes() for p in st.rglob("*") if p.is_file()}
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "Z: +6 session(s)" in out
    assert {p: p.read_bytes() for p in st.rglob("*") if p.is_file()} == before      # nothing written

    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 0
    assert store.raw_path(st, "Z").read_bytes() == store.raw_path(clean, "Z").read_bytes()
    assert store.adj_path(st, "Z").read_bytes() == store.adj_path(clean, "Z").read_bytes()
    assert store.raw_path(st, "X").read_bytes() == store.raw_path(clean, "X").read_bytes()   # overlap only: unchanged
    z = manifest(st)["symbols"]["Z"]
    assert z["series_unresolved_dates"] == [] and not any("SOURCE_SERIES_COLLISION" in f for f in z["flags"])
    assert z["rows"] == manifest(clean)["symbols"]["Z"]["rows"]
    assert z["corporate_actions"]["status"] == "ok"
    pcb = z["pc_backfill"]
    assert pcb["provenance"] == "PC_BACKFILL" and pcb["dates"] == [d.isoformat() for d in PC_LOST]
    assert {f["format"] for f in pcb["files"]} == {"LEGACY_CM_BHAVCOPY", "UDIFF_CM_BHAVCOPY"}
    rep = json.loads((st / "coverage_report.json").read_text())
    assert rep["gated"]["sessions"] == 0
    assert rep["pc_backfill"]["provenance"] == "PC_BACKFILL" and rep["pc_backfill"]["sessions"] == len(PC_LOST)
    assert rep["pc_backfill"]["rows"][0]["symbol"] == "Z"
    # a second run adds nothing (idempotent)
    snap = store.raw_path(st, "Z").read_bytes()
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 0
    assert store.raw_path(st, "Z").read_bytes() == snap


@pytest.mark.parametrize("field,how", [
    ("open", lambda v: v + 0.5), ("high", lambda v: v + 0.5), ("low", lambda v: v - 0.5), ("close", lambda v: v + 0.5),
    ("volume", lambda v: v + 1), ("traded_value", lambda v: v / 100000.0),     # traded value in lakhs, not rupees
    ("traded_value", lambda v: v * 1.001)])
def test_pc_backfill_refuses_the_file_when_any_mapped_field_disagrees_with_the_store(tmp_path, capsys, field, how):
    """Review I-3: a wrong header map (swapped columns, another unit) must fail loudly. On every date the store
    already holds, EVERY mapped field of the bhavcopy bar (open, high, low, close, volume, traded value) must agree
    with the stored bar; one mismatch refuses that file: exit 5, the field and both values printed, NOTHING written
    (not even other symbols)."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    files = _bhav_files(tmp_path / "bhav", field_bump={("X", PC_LOST[2]): {field: how}})
    before = {p: p.read_bytes() for p in st.rglob("*") if p.is_file()}
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 5
    out = capsys.readouterr().out
    assert "OVERLAP_MISMATCH" in out and f" {field} " in out and "cm05JUL2024bhav.csv" in out and " X " in out
    assert {p: p.read_bytes() for p in st.rglob("*") if p.is_file()} == before


def test_pc_backfill_crash_mid_move_leaves_the_store_restorable(tmp_path, capsys, monkeypatch):
    """Q1b audit M10: an exception after the first file move must not leave new files next to the old manifest. The
    store comes back byte for byte, the run says do not push and exits non-zero."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    files = _bhav_files(tmp_path / "bhav")
    before = {p.relative_to(st): p.read_bytes() for p in st.rglob("*") if p.is_file()}
    real_move, calls = pc_backfill.shutil.move, []

    def flaky(src, dst, *a, **k):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("disk full (test)")
        return real_move(src, dst, *a, **k)
    monkeypatch.setattr(pc_backfill.shutil, "move", flaky)
    rc = pc_backfill.main(["apply", "--store", str(st), "--files", str(files)])
    out = capsys.readouterr().out
    assert len(calls) >= 2 and rc != 0 and "do not push" in out.lower()
    after = {p.relative_to(st): p.read_bytes() for p in st.rglob("*") if p.is_file()}
    assert after == before


def test_pc_backfill_overlap_skips_a_field_the_store_does_not_hold(tmp_path):
    """Store bars without a traded value (MCP gave none) are compared on the other fields only."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide(tv_missing=("X",))), log=lambda *_: None)
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(_bhav_files(tmp_path / "bhav"))]) == 0
    assert manifest(st)["symbols"]["Z"]["series_unresolved_dates"] == []


def test_pc_backfill_refuses_a_bar_whose_prev_close_does_not_join(tmp_path, capsys):
    """A rebuilt bar whose close the next stored bar's previous close does not confirm (within 0.01) is refused."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    files = _bhav_files(tmp_path / "bhav", syms=("Z",), bump={("Z", PC_LOST[-1]): 0.02})
    raw_z = store.raw_path(st, "Z").read_bytes()
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 6
    assert store.raw_path(st, "Z").read_bytes() == raw_z
    assert "JOIN_MISMATCH" in capsys.readouterr().out


def test_pc_backfill_refuses_the_whole_run_on_an_unknown_header(tmp_path, capsys):
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    files = _bhav_files(tmp_path / "bhav")
    bad = files / "cm09JUL2024bhav.csv"
    bad.write_text(LEGACY_HDR.replace("PREVCLOSE", "PREV_CLOSE") + "\nZ,EQ,1,1,1,1,1,1,1,1,09-JUL-2024,1,X,\n")
    before = {p: p.read_bytes() for p in st.rglob("*") if p.is_file()}
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 5
    out = capsys.readouterr().out
    assert "PREV_CLOSE" in out and "cm09JUL2024bhav.csv" in out
    assert {p: p.read_bytes() for p in st.rglob("*") if p.is_file()} == before


def test_pc_backfill_reads_the_old_symbol_before_a_stitched_rename_and_plans_with_file_hints(tmp_path, capsys):
    """A stitched rename (DATA-02) holds the OLD symbol's bars under the new name up to last_old_session; the
    bhavcopy prints those dates under the old symbol, so they are read under it. plan --out writes the dates with the
    NSE file-name hint per format."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    m = manifest(st)
    m["symbols"]["Z"]["stitched_from"] = {"old": "ZOLD", "last_old_session": "2024-07-05"}
    store.save_json(st / "manifest.json", m)
    old_days = [d for d in PC_LOST if d <= dt.date(2024, 7, 5)]
    files = _bhav_files(tmp_path / "bhav", rename={("Z", d): "ZOLD" for d in old_days})
    out = tmp_path / "dates.txt"
    assert pc_backfill.main(["plan", "--store", str(st), "--out", str(out)]) == 0
    lines = out.read_text().splitlines()
    assert lines[0] == "2024-07-03 cm03JUL2024bhav.csv.zip 1"
    assert lines[-1] == "2024-07-10 BhavCopy_NSE_CM_0_0_0_20240710_F_0000.csv.zip 1"
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 0
    assert manifest(st)["symbols"]["Z"]["series_unresolved_dates"] == []


def test_pc_backfill_refuses_two_files_of_one_session_that_disagree(tmp_path, capsys):
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    files = _bhav_files(tmp_path / "bhav")
    twin = files / "BhavCopy_NSE_CM_0_0_0_20240710_F_0000.csv"
    lines = twin.read_text().splitlines()
    cells = lines[2].split(",")                       # Z's EQ row
    cells[25] = str(float(cells[25]) * 2)             # TtlTrfVal: a second file of the same session disagrees
    (files / "copy_of_10jul.csv").write_text("\n".join(lines[:2] + [",".join(cells)] + lines[3:]) + "\n")
    before = store.raw_path(st, "Z").read_bytes()
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files)]) == 5
    out = capsys.readouterr().out
    assert "disagree" in out and "traded_value" in out and store.raw_path(st, "Z").read_bytes() == before


def test_pc_backfill_never_fills_dates_before_the_corporate_action_check_range(tmp_path, capsys):
    """Corporate actions were checked only from corporate_actions.checked_from: earlier dates stay gated (a split
    there would be unknown), reported BEFORE_CA_RANGE, never written."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    m = manifest(st)
    m["symbols"]["Z"]["corporate_actions"]["checked_from"] = "2024-07-09"
    store.save_json(st / "manifest.json", m)
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(_bhav_files(tmp_path / "bhav"))]) == 0
    assert "BEFORE_CA_RANGE 2024-07-03" in capsys.readouterr().out
    # review M-4: plan never lists a date apply would refuse (no wasted download)
    assert pc_backfill.plan(st)["dates"] == []                        # 07-09 / 07-10 filled, the rest before range
    assert manifest(st)["symbols"]["Z"]["series_unresolved_dates"] == ["2024-07-03", "2024-07-04", "2024-07-05",
                                                                        "2024-07-08"]


def test_pc_backfill_bars_survive_a_later_full_refetch(tmp_path):
    """The daily job refetches a symbol in full when NSE revises a stored close (merge_refetch: the refetched bar
    wins). On a PC_BACKFILL date the refetch brings back only the MCP's bond row; the rebuilt EQ bar must be kept
    and the date must not return to series_unresolved_dates."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(_bhav_files(tmp_path / "bhav"))]) == 0
    later = dt.date(2026, 12, 7)

    class Revised(PcCollide):
        def __init__(self):
            super().__init__(last=later, revise=("Z", LAST))
    mcp = Revised()
    backfill.run(st, ["X", "Z"], F(mcp), log=lambda *_: None)
    z = manifest(st)["symbols"]["Z"]
    assert any("REVISION" in n for n in z.get("notes") or [])                 # the full refetch did happen
    dates = {b["date"]: b for b in store.read_bars(store.raw_path(st, "Z"))}
    for d in PC_LOST:
        assert dates[d.isoformat()]["series"] == "EQ" and dates[d.isoformat()]["close"] == px("Z", d)
    assert z["series_unresolved_dates"] == []
    assert z["pc_backfill"]["dates"] == [d.isoformat() for d in PC_LOST]


def test_pc_backfill_refuses_a_symbol_whose_raw_file_disagrees_with_the_manifest(tmp_path, capsys):
    """Review M-2: a crash between moving the files and saving the manifest leaves raw files newer than the manifest.
    apply then refuses that symbol (RAW_SHA_MISMATCH: re-clone market-data and run again) instead of silently finding
    nothing to do; it also names, per symbol, wanted dates that no file held (a missing download)."""
    from universe import pc_backfill
    st = tmp_path / "store"
    backfill.run(st, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    m = manifest(st)
    m["symbols"]["Z"]["raw_sha256"] = "0" * 64
    store.save_json(st / "manifest.json", m)
    files = _bhav_files(tmp_path / "bhav")
    assert pc_backfill.main(["apply", "--store", str(st), "--files", str(files), "--dry-run"]) == 6
    assert "RAW_SHA_MISMATCH" in capsys.readouterr().out
    st2 = tmp_path / "store2"
    backfill.run(st2, ["X", "Z"], F(PcCollide()), log=lambda *_: None)
    (files / "BhavCopy_NSE_CM_0_0_0_20240710_F_0000.csv").unlink()
    assert pc_backfill.main(["apply", "--store", str(st2), "--files", str(files), "--dry-run"]) == 0
    assert "NOT_IN_FILES 1 date(s) 2024-07-10..2024-07-10" in capsys.readouterr().out


def test_legacy_month_names_parse_without_the_locale():
    """Review M-4: the legacy TIMESTAMP month (JUL) is read with a fixed English table, not strptime's %b (locale)."""
    from universe import pc_backfill
    assert pc_backfill.legacy_date("05-JUL-2024") == "2024-07-05"
    assert pc_backfill.legacy_date("31-dec-2021") == "2021-12-31"
    with pytest.raises(ValueError):
        pc_backfill.legacy_date("05-JUI-2024")


def test_rights_listed_as_other_is_an_unadjusted_cash_event():
    """G235 (ST13-B2-6): the market-data store (manifest of 18 Dec 2026, 500 symbols) holds every rights issue as
    actionType OTHER with a 'Rights R:N @ ...' text (15 rows, none typed RIGHTS); such a row is a RIGHTS cash event.
    An OTHER row that is not a rights text stays out; a DIVIDEND typed row is still the only dividend."""
    other = [{"exDate": "2026-03-09", "actionType": "OTHER", "purpose": "Rights 1:4 @ Premium Rs 20/-"},
             {"exDate": "2026-03-05", "actionType": "OTHER", "purpose": "Amalgamation"},
             {"exDate": "2026-03-04", "actionType": "OTHER", "purpose": "Dividend - Rs 9 Per Share"}]
    ev = store.unadjusted_cash_events(_cash_raw(), [], other, 0.02)
    assert [(e["ex_date"], e["kind"]) for e in ev] == [("2026-03-09", "RIGHTS")]
    assert ev[0]["share"] == pytest.approx(0.16)
    assert ev[0]["purposes"] == ["Rights 1:4 @ Premium Rs 20/-"]
    # the same rights date given both as OTHER and as RIGHTS is one event with both texts
    both = other[:1] + [{"exDate": "2026-03-09", "actionType": "RIGHTS", "purpose": "Rights 1:4 @ Premium Rs 20/-"}]
    ev = store.unadjusted_cash_events(_cash_raw(), [], both, 0.02)
    assert len(ev) == 1 and ev[0]["kind"] == "RIGHTS" and len(ev[0]["purposes"]) == 2
