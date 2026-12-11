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


# ------------------------------------------------------------------ step 2: not-traded gap rule (6C-S1) everywhere
from decision import prices  # noqa: E402

CAL = [f"2026-01-{d:02d}" for d in range(1, 21)]


def _bars(dates, lost=()):
    """SYNTHETIC bars on `dates`; close = day number. prev_close = the last stored close (nothing traded in a
    gap), except after a date in `lost` (a trade the store lacks: prev_close = 999)."""
    out = []
    for i, d in enumerate(dates):
        pc = out[-1]["close"] if out else float(i)
        if out and any(out[-1]["date"] < x < d for x in lost):
            pc = 999.0
        out.append({"date": d, "close": float(int(d[-2:])), "prev_close": pc})
    return out


def test_not_traded_map_matches_store_rule_and_names_the_proof_bar():
    dates = [d for d in CAL if d not in ("2026-01-05", "2026-01-06", "2026-01-12")]
    bars = _bars(dates, lost=("2026-01-12",))
    nt = prices.not_traded_map(bars, CAL)
    assert nt == {"2026-01-05": "2026-01-07", "2026-01-06": "2026-01-07"}
    pg = store.prev_close_gaps(bars, CAL)
    assert set(nt) == set(pg["not_traded"]) and pg["missing"] == ["2026-01-12"]


def test_gap_counter_has_no_look_ahead():
    dates = [d for d in CAL if d not in ("2026-01-05", "2026-01-06", "2026-01-12")]
    bars = _bars(dates, lost=("2026-01-12",))
    g = prices.GapCounter(CAL, set(dates), bars, dates[0])
    assert g.count("2026-01-04", 20) == 0
    assert g.count("2026-01-06", 20) == 2      # proof bar (01-07) not known yet: missing on the day
    assert g.count("2026-01-07", 20) == 0      # proven NOT_TRADED once 01-07 is known
    assert g.count("2026-01-20", 20) == 1      # 01-12 is a proven lost bar
    assert g.count("2026-01-20", 5) == 0       # outside the 5-session window


def test_backtest_and_algo_use_the_same_gap_count():
    import inspect
    from algo import data as algo_data
    assert "GapCounter" in inspect.getsource(algo_data.AlgoData.__init__)
    assert "GapCounter" in inspect.getsource(backtest.Data.gaps_in_lookback)


# ------------------------------------------------------------------ step 2: BT-06 staleness guard
def test_algo_stats_older_than_the_limit_are_stale_and_information_only():
    from algo import live
    st = {"data_window": {"from": "2022-12-22", "to": "2026-12-08"}}
    assert live.stats_staleness(st, "2026-12-18")["stale"] is False          # 10 days: still fresh
    s = live.stats_staleness(st, "2026-12-19")
    assert s["stale"] and s["age_days"] == 11 and "STATS_STALE" in s["label"]
    assert live.stats_staleness(None, "2026-12-19")["stale"] is False
    wf = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "algo_stats.yml").read_text()
    assert "algo_backtest.py --store .data/market-data --out engine/config/algo_stats.json" in wf
    assert 'cron: "13 5 * * 6"' in wf and "pull_request" not in wf.split("jobs:")[0]


# ------------------------------------------------------------------ step 2: membership history (DATA-14)
import index_history  # noqa: E402


def test_three_interim_releases_replace_the_inferred_rows():
    h = index_history.load_history()
    ids = {e["id"] for e in h["events"]}
    assert not ids & {"inferred:PEL:nifty500", "inferred:KIRLFER:nifty500", "inferred:TATAMTRDVR:nifty200"}
    by = {e["id"]: e for e in h["events"]}
    assert by["2023-10-17:nifty500"]["effective_date"] == "2023-10-26"
    assert by["2023-10-17:nifty500"]["excluded"] == ["KIRLFER"] and by["2023-10-17:nifty500"]["included"] == ["CONCORDBIO"]
    assert by["2025-09-15:nifty500"]["excluded"] == ["PEL"] and by["2025-09-15:nifty500"]["included"] == ["RELINFRA"]
    assert by["2024-08-23_1:nifty500"]["included"] == [] and by["2024-08-23_1:nifty200"]["excluded"] == ["TATAMTRDVR"]
    m = index_history.build()
    assert m.anomalies == []
    off = {k: [(d, n) for d, n in v if n != index_history.EXPECTED_SIZE[k]] for k, v in m.sizes().items()}
    # the only size differences left: the Tata Motors DVR share class counted as an extra constituent until its
    # exclusion without replacement on 2024-08-30 (Nifty 500 501, Nifty 200 201 from its 2023-09-29 entry)
    assert all(n == 501 and d < "2024-08-30" for d, n in off["nifty500"])
    assert off["nifty200"] == [("2023-09-29", 201), ("2024-03-28", 201)]
    assert m.members("nifty500", "2023-10-25") >= {"KIRLFER"} and "CONCORDBIO" not in m.members("nifty500", "2023-10-25")
    assert "CONCORDBIO" in m.members("nifty500", "2023-10-26") and "KIRLFER" not in m.members("nifty500", "2023-10-26")


def test_price_coverage_drops_member_rows_before_a_proven_listing():
    class M:
        def members(self, idx, d):
            return frozenset({"A", "NEW"})
    days = ["2024-01-01", "2024-01-02", "2024-01-03"]
    cov = index_history.price_coverage(M(), "nifty500", days, {"A": ("2020-01-01", "2030-01-01"),
                                                              "NEW": ("2024-01-03", "2030-01-01")},
                                       listed={"NEW": "2024-01-03"})
    assert cov["member_days"] == 4 and cov["member_days_without_prices"] == 0 and cov["pre_listing_member_days"] == 2
    import inspect
    assert "membership_check.clip" in inspect.getsource(backtest.Engine.members)


# ------------------------------------------------------------------ BT-07 / BT-09
def test_every_live_sell_rule_key_is_used_by_the_backtest():
    """A new key in model.json sell_rules must be replayed by the backtest (or listed on purpose) - BT-07."""
    model = json.loads((Path(backtest.ENGINE) / "config" / "model.json").read_text())
    keys = {k for k in model["sell_rules"] if k not in ("source", "trim_to_weight_pct")}
    src = Path(backtest.__file__).read_text()
    assert keys <= set(backtest.MODEL_JSON_KEYS_USED)
    assert all(f'sr["{k}"]' in src for k in backtest.MODEL_JSON_KEYS_USED)
    cov = backtest.model_coverage()
    assert "surveillance_series_no_buy" in {r["rule"] for r in cov["rows"] if r["status"] == "TESTED"}
    assert "red_flag_exit_and_block" in cov["not_testable"]


def test_surveillance_bar_blocks_a_backtest_buy():
    import inspect
    assert 'f.get("surveillance")' in inspect.getsource(backtest.decide)


def test_a_test_file_runs_alone_from_another_folder(tmp_path):
    import subprocess
    f = Path(__file__).resolve().parent / "test_backtest_w4.py"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--co", "-p", "no:cacheprovider", str(f)],
                       cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-500:]


# ------------------------------------------------------------------ step 3: 50/50 blend line
def test_blend_rebalances_monthly_and_matches_hand_numbers():
    a = [["2026-01-30", 100.0], ["2026-02-02", 110.0], ["2026-02-27", 121.0], ["2026-03-02", 121.0]]
    b = [["2026-01-30", 100.0], ["2026-02-02", 100.0], ["2026-02-27", 100.0], ["2026-03-02", 110.0]]
    c = backtest.blend_curve(a, b, start_value=1000.0)
    # Jan 30 is a month end: reset 500/500. Feb: A +21% -> 605, B flat 500 -> 1105; reset 552.5/552.5 on Feb 27;
    # Mar 2: A flat, B +10% -> 552.5 + 607.75 = 1160.25
    assert c == [["2026-01-30", 1000.0], ["2026-02-02", 1050.0], ["2026-02-27", 1105.0], ["2026-03-02", 1160.25]]
