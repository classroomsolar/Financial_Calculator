"""Batch B2 (old 6D): dividend rows in the store, backtest fixes, evidence statistics, index-fund shadow.

Offline. Stores and replies are SYNTHETIC stand-ins (made-up prices and dividend rows); never market evidence."""
import copy
import datetime as dt
import json
import re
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



def test_dividend_reread_keeps_the_pass_loop_alive_until_every_symbol_is_done(tmp_path):
    """11 Dec 2026: the run of 11 Dec filled 40 of 500 because exit 10 (one more pass) looked only at `pending`."""
    backfill.run(tmp_path, ["X", "Y"], F(DivMcp()), log=lambda *_: None)
    _strip_dividends(tmp_path)
    rc = backfill.run(tmp_path, ["X", "Y"], F(DivMcp()), max_symbols=1, log=lambda *_: None)
    m = manifest(tmp_path)
    assert m["pending"] == [] and len(m["dividend_pending"]) == 1 and rc == 10     # one batch left: loop goes on
    rc = backfill.run(tmp_path, ["X", "Y"], F(DivMcp()), max_symbols=1, log=lambda *_: None)
    assert manifest(tmp_path)["dividend_pending"] == [] and rc == 0
    # a failed re-read is marked tried for the target, so the loop still ends
    _strip_dividends(tmp_path)
    rc = backfill.run(tmp_path, ["X", "Y"], F(DivMcp(ca_fail={"X", "Y"})), log=lambda *_: None)
    assert manifest(tmp_path)["dividend_pending"] == [] and rc == 0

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
    keys = {k for k in model["sell_rules"] if k != "source"}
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


# ------------------------------------------------------------------ step 5: evidence statistics (SYNTHETIC curves)
from research import backtest_evidence as be  # noqa: E402


def _curve(start, months, monthly):
    d, v, out = dt.date.fromisoformat(start), 1_000_000.0, []
    out.append([d.isoformat(), v])
    for i in range(months):
        d = (d.replace(day=1) + dt.timedelta(days=32)).replace(day=28)
        v *= 1 + monthly(i)
        out.append([d.isoformat(), round(v, 2)])
    return out


def _report(model_m, bench_m, months=60):
    m = _curve("2021-01-28", months, model_m)
    n = _curve("2021-01-28", months, bench_m)
    blend = _curve("2021-01-28", months, lambda i: bench_m(i) * 0.9)
    mk = lambda c: {"cagr": be.cagr(c), "max_drawdown": be.max_drawdown(c), "status": "ok", "equity_curve": c}  # noqa: E731
    return {"run_id": "SYN", "report_sha256": "x", "flags": ["DIVIDENDS_NOT_INCLUDED:3"],
            "config": {"start": m[0][0], "end": m[-1][0]},
            "verdict": {"result": "FAIL", "failed_criteria": [1]},
            "variants": {"default_50q_50m": {"equity_curve_post_tax": m, "metrics": {
                "post_tax": {"cagr": be.cagr(m), "max_drawdown": be.max_drawdown(m), "sharpe": 0.5},
                "pre_tax": {"cagr": 0.1, "sharpe": 0.6}},
                "after_all_tax": {"status": "ok", "cagr": be.cagr(m) - 0.005, "max_drawdown": be.max_drawdown(m),
                                  "basis": "SYNTHETIC"}}},
            "studies": {"verdict_config": {"robustness": [{"post_tax": {"cagr": 0.08 + i / 1000, "sharpe": 0.3 + i / 50}}
                                                          for i in range(10)]}},
            "benchmarks": {be.N50: mk(n), be.MOM: mk(n), be.QUAL: mk(n), be.BLEND: mk(blend)}}


def test_monthly_excess_and_legs_by_hand():
    c = [["2024-01-01", 100.0], ["2024-01-31", 110.0], ["2024-02-29", 99.0], ["2024-03-29", 118.8]]
    assert be.monthly_returns(c) == pytest.approx({"2024-01": 0.10, "2024-02": -0.10, "2024-03": 0.20})
    lg = be.legs(c)
    assert lg["largest_fall"]["pct"] == pytest.approx(-0.10) and lg["largest_up_leg"]["pct"] == pytest.approx(0.20)
    assert be.max_drawdown(c) == pytest.approx(-0.10)


def test_trials_count_every_run_once_plus_earlier_ones():
    rep = _report(lambda i: 0.01, lambda i: 0.008)
    t = be.trial_inventory(rep)
    assert t["runs_in_this_report"] == 11                       # 1 variant + 10 grid rows
    # Audit A (AUD-A-06): the grid rows of this synthetic report hold no monthly series -> counted in N, not in the
    # variance; one run with a series is not enough for a same-basis variance (None, the DSR test fails closed)
    # AR-D31: the Step 4 floor is its file's 111 distinct runs (was 54, the W4 grid size)
    assert t["n_trials"] == 11 + 111 + 17 and t["var_trial_sharpe_per_month"] is None
    assert t["runs_in_variance"] == 1 and t["runs_without_monthly_series"] == 10 + 111 + 17


def test_switch_on_and_tier_are_computed_with_every_number():
    noise = lambda i: 0.03 * ((i * 7919) % 13 - 6) / 6  # noqa: E731  (SYNTHETIC wiggle with falls and rises)
    rep = _report(lambda i: 0.012 + noise(i), lambda i: 0.008 + noise(i))
    doc = be.build(rep, {"values": [0.0] * 999 + [0.01], "cagr_values": [0.05] * 1000}, report_name="SYN.json")
    assert doc["placebo"]["status"] == "ok" and doc["placebo"]["percentile"] > 95
    assert doc["t_stat"] > 3 and doc["evidence_bar"]["tests"]["t_stat"]
    sw = doc["switch_on_test1"]
    assert set(sw["parts"]) == {"beats_nifty50_tri", "beats_blend", "drawdown_within_blend_plus_5", "provisional_tier"}
    assert sw["parts"]["beats_nifty50_tri"]["met"] is True
    assert doc["provisional_tier"]["years"] == pytest.approx(5.0, abs=0.05)
    assert sw["status"] in ("MET", "NOT_MET")
    assert "0.42" not in json.dumps(be.site_json(doc, "loc"))
    v = be.verdict_file(rep, doc, "SYN.json", "loc", reviewed_on="2026-12-18")
    assert v["schema"] == "backtest-verdict-1.0" and v["rank_model"]["failed_criteria"] == ["C1"]
    from decision import todays_list
    assert todays_list.honesty_block(v)["rank_model"]["available"]


def test_without_placebo_the_test_is_not_run_and_never_passes():
    rep = _report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3))
    doc = be.build(rep, None)
    assert doc["placebo"]["status"] == "NOT_RUN" and doc["placebo"]["percentile"] is None
    assert doc["evidence_bar"]["tests"]["placebo"] is False


def test_placebo_engine_keeps_every_rule_but_the_order():
    Pl = be.placebo_engine_class()
    import inspect
    src = inspect.getsource(Pl)
    assert "super().rows(day, st)" in src and "sha256" in src


def test_verdict_file_keeps_the_algo_block_of_the_existing_file(tmp_path):
    noise = lambda i: 0.03 * ((i * 7919) % 13 - 6) / 6  # noqa: E731
    rp = tmp_path / "SYN.json"
    rp.write_text(json.dumps(_report(lambda i: 0.012 + noise(i), lambda i: 0.008 + noise(i))))
    vp = tmp_path / "verdict.json"
    vp.write_text(json.dumps({"schema": "backtest-verdict-1.0", "algo": {"label_note": "kept"}}))
    assert be.main(["--report", str(rp), "--placebos", "0", "--out", str(tmp_path), "--verdict-out", str(vp)]) == 0
    v = json.loads(vp.read_text())
    assert v["algo"] == {"label_note": "kept"} and v["rank_model"]["audit"] == "PENDING (backtest audit)"


def test_a_report_file_name_with_an_all_digit_hash_is_not_a_private_number():
    import validate_latest_json as V
    from decision import latest21
    name = "backtest_2026-12-08_8000129623_8356ac04.json"
    assert latest21._clean(f"x <- {name} (y)") == f"x <- {name} (y)"
    assert latest21._clean("acct 8000129623 x") == "acct [removed] x"
    errs = []
    V._walk({"a": f"src {name}"}, "", errs)
    assert errs == []
    V._walk({"a": "folio 8000129623"}, "", errs)
    assert errs and "long digit" in errs[0]


def test_evidence_carries_sharpe_and_sortino_of_the_model():
    """G057 (MB-2): the evidence doc copies the verdict variant's post-tax Sharpe and Sortino (same daily basis,
    backtest.curve_metrics); a report without Sortino gives null, never a computed stand-in."""
    rep = _report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3))
    rep["variants"]["default_50q_50m"]["metrics"]["post_tax"]["sortino"] = 0.9
    doc = be.build(rep, None)
    assert doc["model_risk_adjusted"] == {"sharpe": 0.5, "sortino": 0.9,
                                          "basis": "post-tax daily returns, backtest.curve_metrics (G057)"}
    del rep["variants"]["default_50q_50m"]["metrics"]["post_tax"]["sortino"]
    assert be.build(rep, None)["model_risk_adjusted"]["sortino"] is None


# ------------------------------------------------------------------ MB-4: Performance page evidence (G048, G049, G057)
def _vwap_block(rep, open_cagr, vwap_cagr):
    rep["execution_variants"] = {
        "basis": "next_open",
        "t1_vwap": {"verdict_information_only": {"result": "FAIL"}},
        "default_50q_50m_post_tax": {
            "next_open": {"cagr": open_cagr, "max_drawdown": -0.25, "sharpe": 0.36, "costs_inr": 58000.0,
                          "trade_win_rate": 0.37, "buys": 204},
            "t1_vwap": {"cagr": vwap_cagr, "max_drawdown": -0.24, "sharpe": 0.33, "costs_inr": 57000.0,
                        "trade_win_rate": 0.38, "buys": 204},
            "vwap_minus_open_cagr": round(vwap_cagr - open_cagr, 6)}}
    return rep


def test_verdict_has_your_execution_block():
    """G048 (D76, PLAN-4 BT-05): the T+1 VWAP result is copied as `your_execution` into the evidence doc, the
    Performance page file and the verdict file, labelled as the fill closest to how Jay orders from the morning list;
    the verdict basis stays next open (B8). A report without the variant gives MISSING, never a stand-in."""
    rep = _vwap_block(_report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3)), 0.1097, 0.1042)
    doc = be.build(rep, None, report_name="SYN.json")
    ye = doc["your_execution"]
    assert ye["status"] == "ok" and ye["basis"] == "t1_vwap" and ye["cagr"] == 0.1042
    assert ye["max_drawdown"] == -0.24 and ye["sharpe"] == 0.33 and ye["costs_inr"] == 57000.0
    assert ye["next_open"]["cagr"] == 0.1097 and ye["vwap_minus_open_cagr"] == round(0.1042 - 0.1097, 6)
    assert ye["verdict_information_only"] == "FAIL" and "next open" in ye["verdict_basis"]
    assert "average price" in ye["label"] and "morning list" in ye["label"]
    assert ye["source"] == "report execution_variants.default_50q_50m_post_tax.t1_vwap"
    site = be.site_json(doc, "loc")
    assert site["your_execution"]["cagr"] == 0.1042 and site["your_execution"]["next_open"]["cagr"] == 0.1097
    v = be.verdict_file(rep, doc, "SYN.json", "loc", reviewed_on="2026-12-18")["rank_model"]
    assert v["your_execution"]["return_pct_per_year_after_tax"] == 10.42
    assert v["your_execution"]["verdict_information_only"] == "FAIL" and v["verdict"] == "FAIL"
    del rep["execution_variants"]
    doc = be.build(rep, None)
    assert doc["your_execution"]["status"] == "MISSING" and doc["your_execution"].get("cagr") is None
    assert be.verdict_file(rep, doc, "SYN.json", "loc", reviewed_on="2026-12-18")["rank_model"]["your_execution"]["status"] == "MISSING"


def test_per_year_rows_compound_to_total():
    """G049 (B2-10, AUD-A-10): one row per calendar year - model after costs and tax, NIFTY 50 TRI, the 50/50 blend,
    the excess in points - first and last year marked PARTIAL with their dates; each line's years multiply back to
    its whole-window return."""
    m = [["2022-12-16", 100.0], ["2022-12-30", 101.0], ["2023-06-30", 110.0], ["2023-12-29", 121.2],
         ["2024-12-31", 115.0], ["2025-12-31", 130.0], ["2026-12-08", 140.0]]
    n = [[d, v * 0.98 if i else v] for i, (d, v) in enumerate(m)]
    b = [[d, 100.0 + 5 * i] for i, (d, _) in enumerate(m)]
    t = be.year_rows(m, n, b)
    ys = t["rows"]
    assert [r["year"] for r in ys] == [2022, 2023, 2024, 2025, 2026]
    assert [r["partial"] for r in ys] == [True, False, False, False, True]
    assert ys[0]["from"] == "2022-12-16" and ys[0]["to"] == "2022-12-30" and ys[1]["from"] == "2022-12-30"
    assert ys[-1]["to"] == "2026-12-08"
    assert ys[1]["model_post_tax"] == pytest.approx(121.2 / 101.0 - 1)
    for k, c in (("model_post_tax", m), ("nifty50_tri", n), ("blend", b)):
        prod = 1.0
        for r in ys:
            prod *= 1 + r[k]
        assert prod - 1 == pytest.approx(c[-1][1] / c[0][1] - 1, abs=1e-12)
        assert t["total"][k] == pytest.approx(c[-1][1] / c[0][1] - 1)
    assert all(r["excess_vs_nifty50_points"] == pytest.approx(r["model_post_tax"] - r["nifty50_tri"]) for r in ys)
    assert t["compounds_to_total"] is True
    # a line missing a year is null for that year (never filled in) and the check names it
    t2 = be.year_rows(m, n[:3], b)
    assert t2["rows"][2]["nifty50_tri"] is None and t2["total"]["nifty50_tri"] is None
    assert t2["rows"][2]["excess_vs_nifty50_points"] is None


def test_site_json_labels_pre_and_after_tax_the_verdict_and_the_in_sample_window():
    """Honest page: the pre-tax model line is labelled apart from the after-tax one; the verdict and its failed
    criteria are copied as they are; the last 12 months are labelled IN-SAMPLE (BA-3, both report key names);
    Sharpe and Sortino of the model (G057); the long-history TRI block or MISSING (G051)."""
    rep = _vwap_block(_report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3)), 0.11, 0.10)
    rep["verdict"] = {"result": "FAIL", "failed_criteria": [1, 2]}
    rep["config"]["oos_start"] = "2025-01-28"
    mt = rep["variants"]["default_50q_50m"]["metrics"]
    mt["pre_tax"].update(max_drawdown=-0.2)
    mt["post_tax"]["sortino"] = 0.49
    rep["variants"]["default_50q_50m"]["in_sample_vs_oos"] = {
        "post_tax": {"in_sample": {"cagr": 0.13}, "out_of_sample": {"cagr": 0.04}},
        "pre_tax": {"in_sample": {"cagr": 0.14}, "out_of_sample": {"cagr": 0.05}}}
    site = be.site_json(be.build(rep, None, report_name="SYN.json"), "loc")
    names = [r["name"] for r in site["rows"]]
    assert names[:3] == ["Model (after costs and capital-gains tax)",            # 03-1: it never had the slab tax
                         "Model (after costs, before tax)",
                         "Model (after costs and all tax: capital gains, dividends, interest)"]
    assert site["rows"][1]["cagr"] == 0.1 and site["rows"][1]["max_drawdown"] == -0.2
    assert site["verdict"] == {"result": "FAIL", "failed_criteria": ["C1", "C2"], "basis": "next_open",
                               "basis_note": "the published verdict fills at the next open (B8, D24)"}
    l12 = site["last_12_months_in_sample"]
    assert "not unseen data" in l12["caveat"] and l12["last_12_months_from"] == "2025-01-28"
    assert l12["post_tax"] == {"before_last_12_months": 0.13, "last_12_months": 0.04}
    assert l12["pre_tax"] == {"before_last_12_months": 0.14, "last_12_months": 0.05}
    assert site["model_risk_adjusted"]["sharpe"] == 0.5 and site["model_risk_adjusted"]["sortino"] == 0.49
    assert [r["year"] for r in site["per_year_returns"]["rows"]][0] == 2021
    assert site["long_history"]["status"] == "MISSING" and "G051" in site["long_history"]["reason"]
    rep["benchmarks_long_history"] = {"note": "x", be.N50: {"status": "ok", "first_date": "2005-04-01",
                                                            "last_date": "2026-12-11", "years": 21.7, "cagr": 0.12,
                                                            "max_drawdown": -0.55, "sessions": 5000, "files": ["a"]}}
    del rep["variants"]["default_50q_50m"]["in_sample_vs_oos"]
    rep["variants"]["default_50q_50m"]["last_12_months_in_sample"] = {
        "caveat": backtest.LAST_12M_CAVEAT, "last_12_months_from": "2025-01-28",
        "post_tax": {"before_last_12_months": {"cagr": 0.12}, "last_12_months": {"cagr": 0.03}},
        "pre_tax": {"before_last_12_months": {"cagr": 0.125}, "last_12_months": {"cagr": 0.035}}}
    site = be.site_json(be.build(rep, None, report_name="SYN.json"), "loc")
    assert site["long_history"]["status"] == "ok" and site["long_history"]["lines"][be.N50]["first_date"] == "2005-04-01"
    assert site["last_12_months_in_sample"]["post_tax"] == {"before_last_12_months": 0.12, "last_12_months": 0.03}


def test_regenerating_keeps_the_audit_lines_and_the_hand_entered_rerun(tmp_path):
    """The audit result is written by a person after the india-backtest-auditor; a re-run of this tool on the SAME
    report keeps it (verdict file and page file). The hand-entered `latest_rerun` block (a newer, not yet audited
    run, from the register) is kept for another report and dropped once its own report is the one written."""
    noise = lambda i: 0.03 * ((i * 7919) % 13 - 6) / 6  # noqa: E731
    rp = tmp_path / "SYN.json"
    rp.write_text(json.dumps(_report(lambda i: 0.012 + noise(i), lambda i: 0.008 + noise(i))))
    vp, sp = tmp_path / "verdict.json", tmp_path / "site.json"
    args = ["--report", str(rp), "--placebos", "0", "--out", str(tmp_path), "--verdict-out", str(vp),
            "--site-json", str(sp)]
    assert be.main(args) == 0
    v, s = json.loads(vp.read_text()), json.loads(sp.read_text())
    v["rank_model"].update(audit="AUDIT_CONFIRMED", audit_source="auditor 11 Dec", reviewed_on="2026-12-11")
    v["reviewed_on"] = "2026-12-11"
    s["step5_audit"] = "this re-run: AUDIT_CONFIRMED (11 Dec 2026)"
    s["latest_rerun"] = {"report": "OTHER.json", "status": "NOT_AUDITED"}
    vp.write_text(json.dumps(v)), sp.write_text(json.dumps(s))
    assert be.main(args) == 0
    v, s = json.loads(vp.read_text()), json.loads(sp.read_text())
    assert v["rank_model"]["audit"] == "AUDIT_CONFIRMED" and v["rank_model"]["audit_source"] == "auditor 11 Dec"
    assert v["reviewed_on"] == "2026-12-11"
    assert s["step5_audit"] == "this re-run: AUDIT_CONFIRMED (11 Dec 2026)" and s["latest_rerun"]["report"] == "OTHER.json"
    s["latest_rerun"]["report"] = "SYN.json"
    sp.write_text(json.dumps(s))
    assert be.main(args) == 0
    assert "latest_rerun" not in json.loads(sp.read_text())
    # another report: the audit lines are NOT carried over (a new report starts PENDING)
    rp2 = tmp_path / "SYN2.json"
    rp2.write_text(rp.read_text())
    assert be.main(["--report", str(rp2)] + args[2:]) == 0
    assert json.loads(vp.read_text())["rank_model"]["audit"] == "PENDING (backtest audit)"
    assert "PENDING" in json.loads(sp.read_text())["step5_audit"]


ROOT = Path(__file__).resolve().parents[2]


def test_committed_performance_evidence_is_honest():
    """The committed page file (22 Dec 2026, fixes of the audit of that day): the families re-run of the same window as
    G252 (engine e090e0c, market-data of 21 Dec, --end 2026-12-11) written by backtest_evidence.py - FAIL [criterion 1],
    AUDIT_CONFIRMED 22 Dec 2026 with its manual checks M1 to M13 (G297, D158; the move from the audited G252 page's 10.68% [1, 2] is 01-8: buys fill in rank
    order when cash is short, 203 -> 205 buys), your_execution, per-year rows, pre/after-tax labels, the in-sample label and the setup-grade split (A+ / B / WATCH, family 8 replay
    with check (2) sector) plus its sector-checked sub-block.
    The old hand block `latest_rerun` (the MB-2 report) is superseded by this file's own numbers and gone. The verdict
    file names the same report with the same numbers and the same audit result."""
    d = json.loads((ROOT / "website" / "data" / "performance_evidence.json").read_text(encoding="utf-8"))
    assert d["schema"] == "performance-evidence-1.0"
    assert d["report"] == "backtest_2026-12-11_4c5cdaa57e_e090e0cb.json"
    assert "backtest-log" in d["report_location"] and d["window"]["to"] == "2026-12-11"
    assert d["verdict"]["result"] == "FAIL" and d["verdict"]["failed_criteria"] == ["C1"]
    model = next(r for r in d["rows"] if r["name"] == "Model (after costs and capital-gains tax)")
    assert model["cagr"] == 0.1178 and model["max_drawdown"] == -0.2482
    assert d["after_all_tax"]["cagr"] == 0.1114 and d["after_all_tax"]["max_drawdown"] == -0.2531       # 03-1
    assert d["model_risk_adjusted"]["sharpe"] == 0.4133 and d["model_risk_adjusted"]["sortino"] == 0.547
    assert d["your_execution"]["status"] == "ok" and d["your_execution"]["basis"] == "t1_vwap"
    assert d["n_trials"] == 1941 and d["switch_on_test1"]["status"] == "NOT_MET"
    yr = d["per_year_returns"]
    assert yr["compounds_to_total"] is True and yr["rows"][0]["partial"] and yr["rows"][-1]["partial"]
    assert "not unseen data" in d["last_12_months_in_sample"]["caveat"]
    gs = d["setup_grade_split"]
    assert gs["status"] == "ok" and "(2) sector" in gs["label"] and gs["proposal_ready"] is False
    assert {g: gs["grades"][g]["trades"] for g in ("A+", "B", "WATCH")} == {"A+": 46, "B": 84, "WATCH": 55}
    assert "price_only" not in gs and "not yet" in gs["halving_line"]
    _check_sector_checked_sub_block(gs)
    sc = gs["sector_checked"]
    assert sc["status"] == "ok" and sc["sector_missing_buys"] == 78 and "sector mix" in sc["caveat"]
    assert {g: sc["grades"][g]["trades"] for g in ("A+", "B", "WATCH")} == {"A+": 46, "B": 51, "WATCH": 10}
    # G297: the audit line names the audit of THIS report and says its two limits (M10, M11) next to the result
    assert "this re-run: AUDIT_CONFIRMED (22 Dec 2026" in d["step5_audit"] and "PENDING" not in d["step5_audit"]
    assert "M1 to M13" in d["step5_audit"] and "no unseen data" in d["step5_audit"] and "10.93%" in d["step5_audit"]
    assert "latest_rerun" not in d
    v = json.loads((ROOT / "engine" / "config" / "backtest_verdict.json").read_text(encoding="utf-8"))["rank_model"]
    assert v["report"] == d["report"] and v["report_location"] == d["report_location"]
    assert v["failed_criteria"] == ["C1"] and v["model_return_pct_per_year_after_tax"] == 11.78
    assert v["model_return_pct_per_year_after_all_tax"] == 11.14
    assert v["audit"] == "AUDIT_CONFIRMED" and "M1 to M13" in v["audit_source"] and "22 Dec 2026" in v["audit_source"]
    assert v["your_execution"]["return_pct_per_year_after_tax"] == round(100 * d["your_execution"]["cagr"], 2)
    assert _verdict_drift(v, d) == []                     # G276: every shared field derived from the page file


_READING = re.compile(r"^Evidence: t-statistic (-?\d+\.\d{2}); 90% range of the yearly excess (-?\d+\.\d)% to "
                      r"(-?\d+\.\d)%; switch-on test 1 ([A-Z ]+)\.$")


def _verdict_drift(v: dict, d: dict) -> list[str]:
    """G276 (AR-D41, D134 (3)): the verdict file's rank_model fields that the page file also carries, derived from the
    page file and compared - benchmark return, window (from, to, years) and the reading line (t-statistic, 90%
    bootstrap range, switch-on test 1). Each file rounds on its own (page: cagr 4 places, t 3, bootstrap 4; verdict:
    percent 2 places, t 2, range 1), so a number may differ by at most the two roundings together - any real drift
    is far larger. Returns the list of mismatches (empty = equal)."""
    bad = []
    n50 = next((r for r in d["rows"] if r["name"] == v.get("benchmark")), None)
    if n50 is None or n50.get("cagr") is None or v.get("benchmark_return_pct_per_year") is None:
        bad.append("benchmark row or return missing")
    elif abs(v["benchmark_return_pct_per_year"] - 100 * n50["cagr"]) > 0.005 + 0.005 + 1e-9:
        bad.append(f"benchmark_return_pct_per_year {v['benchmark_return_pct_per_year']} vs page {n50['cagr']}")
    if v.get("window_from") != d["window"]["from"]:
        bad.append(f"window_from {v.get('window_from')} vs page {d['window']['from']}")
    if v.get("window_to") != d["window"]["to"]:
        bad.append(f"window_to {v.get('window_to')} vs page {d['window']['to']}")
    if not isinstance(v.get("window_years"), (int, float)) or abs(v["window_years"] - d["window"]["years"]) > 0.00505:
        bad.append(f"window_years {v.get('window_years')} vs page {d['window']['years']}")
    m = _READING.match(v.get("reading") or "")
    if not m:
        return bad + [f"reading not in the verdict_file() form: {v.get('reading')!r}"]
    t, lo, hi, sw = float(m[1]), float(m[2]), float(m[3]), m[4]
    bs = d["bootstrap_range_yearly_excess"]
    if abs(t - d["t_stat"]) > 0.005 + 0.0005 + 1e-9:
        bad.append(f"reading t-statistic {t} vs page {d['t_stat']}")
    if abs(lo - 100 * bs["lo"]) > 0.05 + 0.005 + 1e-9:
        bad.append(f"reading range low {lo}% vs page {bs['lo']}")
    if abs(hi - 100 * bs["hi"]) > 0.05 + 0.005 + 1e-9:
        bad.append(f"reading range high {hi}% vs page {bs['hi']}")
    if sw != d["switch_on_test1"]["status"].replace("_", " "):
        bad.append(f"reading switch-on {sw!r} vs page {d['switch_on_test1']['status']!r}")
    return bad


def test_verdict_drift_check_catches_a_planted_drift_g276():
    """G276: the check above fails on each planted drift (in-memory copies only; the committed files are never
    edited)."""
    d0 = json.loads((ROOT / "website" / "data" / "performance_evidence.json").read_text(encoding="utf-8"))
    v0 = json.loads((ROOT / "engine" / "config" / "backtest_verdict.json").read_text(encoding="utf-8"))["rank_model"]
    assert _verdict_drift(v0, d0) == []
    plants = [
        ("v", lambda v, d: v.__setitem__("benchmark_return_pct_per_year", v["benchmark_return_pct_per_year"] + 0.1),
         "benchmark_return"),
        ("d", lambda v, d: next(r for r in d["rows"] if r["name"] == "NIFTY 50 TRI").__setitem__("cagr", 0.12),
         "benchmark_return"),
        ("v", lambda v, d: v.__setitem__("window_from", "2022-12-15"), "window_from"),
        ("d", lambda v, d: d["window"].__setitem__("to", "2026-12-18"), "window_to"),
        ("v", lambda v, d: v.__setitem__("window_years", v["window_years"] + 0.02), "window_years"),
        ("d", lambda v, d: d.__setitem__("t_stat", d["t_stat"] + 0.1), "t-statistic"),
        ("d", lambda v, d: d["bootstrap_range_yearly_excess"].__setitem__("lo", -0.0987), "range low"),
        ("v", lambda v, d: v.__setitem__("reading", v["reading"].replace("to 11.4%", "to 12.4%")), "range high"),
        ("d", lambda v, d: d["switch_on_test1"].__setitem__("status", "MET"), "switch-on"),
        ("v", lambda v, d: v.__setitem__("reading", "Evidence: strong."), "reading not in"),
    ]
    for _who, plant, needle in plants:
        v, d = copy.deepcopy(v0), copy.deepcopy(d0)
        plant(v, d)
        found = _verdict_drift(v, d)
        assert found and any(needle in x for x in found), (needle, found)
    # the committed files are untouched
    assert json.loads((ROOT / "website" / "data" / "performance_evidence.json").read_text(encoding="utf-8")) == d0


def _check_sector_checked_sub_block(gs):
    """G252 (b): the sub-block 'buys with a real sector check only' is either absent (a page file made before G252 (b))
    / MISSING with its reason, or built from the same records: same grade keys, each grade a subset of the main one."""
    sc = gs.get("sector_checked")
    if sc is None or sc.get("status") == "MISSING":
        assert sc is None or "predates G252 (b)" in sc["reason"]
        return
    assert sc["status"] == "ok" and "PASS or WEAK" in sc["basis"] and "left out" in sc["basis"]
    assert set(sc["grades"]) == set(gs["grades"])
    for g, x in sc["grades"].items():
        assert x["trades"] <= gs["grades"][g]["trades"] and x["open"] <= gs["grades"][g]["open"], g
        assert x["evidence"] in ("too few trades", "information only", "enough trades to propose"), g
    assert isinstance(sc["sector_missing_buys"], int) and sc["sector_missing_buys"] >= 0
    assert set(sc["grade_counts"]) == {"A+", "B", "WATCH", "INCOMPLETE"}


def test_sector_checked_sub_block_check_catches_a_bad_block():
    gs = {"grades": {"A+": {"trades": 3, "open": 0}, "B": {"trades": 5, "open": 1}}}
    good = {"status": "ok", "basis": "only buys ... PASS or WEAK; buys with no sector reading left out",
            "grades": {"A+": {"trades": 2, "open": 0, "evidence": "too few trades"},
                       "B": {"trades": 5, "open": 1, "evidence": "too few trades"}},
            "grade_counts": {"A+": 2, "B": 6, "WATCH": 0, "INCOMPLETE": 0}, "sector_missing_buys": 1}
    _check_sector_checked_sub_block({**gs, "sector_checked": good})
    _check_sector_checked_sub_block(gs)
    bad = {**good, "grades": {**good["grades"], "A+": {"trades": 4, "open": 0, "evidence": "too few trades"}}}
    with pytest.raises(AssertionError):
        _check_sector_checked_sub_block({**gs, "sector_checked": bad})


# ------------------------------------------------------------------ AR-D31 (Check 2): cumulative trial inventory
def _series_report(seeds, name_sha="x"):
    """SYNTHETIC report whose grid rows carry their own monthly series (one row per seed)."""
    import math as _m
    rep = _report(lambda i: 0.01 + 0.004 * _m.sin(i), lambda i: 0.008 + 0.003 * _m.cos(i))
    rep["report_sha256"] = name_sha
    rows = []
    for k in seeds:
        c = _curve("2021-01-28", 60, lambda i, k=k: 0.01 * _m.sin(i + k) + 0.002 * k)
        rows.append({"label": f"s{k}", "post_tax": {"cagr": be.cagr(c), "sharpe": 0.1 * k},
                     "monthly_return_post_tax": be.monthly_returns(c)})
    rep["studies"] = {"verdict_config": {"robustness": rows}}
    return rep


def test_trials_without_history_use_the_step4_floor_and_are_flagged():
    t = be.trial_inventory(_series_report([1, 2, 3]))
    assert t["runs_in_this_report"] == 4                            # model + 3 rows
    assert t["n_trials"] == 4 + 111 + 17                             # floor = the Step 4 report's 111 distinct runs
    assert t["history"]["given"] is False and t["history"]["flag"] == "TRIAL_HISTORY_NOT_GIVEN"
    step4 = next(e for e in t["earlier"] if e["id"].startswith("step4"))
    assert step4["runs"] == 111 and step4["floor_used"] is True


def test_trial_history_is_cumulative_and_identical_series_count_once(tmp_path):
    now = _series_report([1, 2, 3], "now")
    old_same = _series_report([1, 2, 3], "old_same")                 # the same runs again: 0 new trials
    old_more = _series_report([1, 4, 5, 6], "old_more")              # 3 new series (4, 5, 6)
    step4 = {"variants": {"default_50q_50m": {"metrics": {"post_tax": {"cagr": 0.07, "sharpe": 0.2}}}},
             "studies": {"x": [{"post_tax": {"cagr": 0.05 + i / 100, "sharpe": 0.1 + i / 10}} for i in range(5)]},
             "config": {"start": "2021-12-01", "end": "2026-12-01"}}
    for nm, doc in (("backtest_a.json", old_same), ("backtest_b.json", old_more), (be.STEP4_REPORT, step4)):
        (tmp_path / nm).write_text(json.dumps(doc), encoding="utf-8")
    (tmp_path / "evidence_x.json").write_text(json.dumps({"schema": "backtest-evidence-1.0"}), encoding="utf-8")
    hist = be.load_trial_history(tmp_path)
    assert [h["name"] for h in hist] == sorted(["backtest_a.json", "backtest_b.json", be.STEP4_REPORT])  # reports only
    t = be.trial_inventory(now, history=hist)
    files = {f["name"]: f for f in t["history"]["files"]}
    assert files["backtest_a.json"]["new_distinct_runs"] == 0 and files["backtest_b.json"]["new_distinct_runs"] == 3
    assert files[be.STEP4_REPORT]["new_distinct_runs"] == 6
    import hashlib
    assert files["backtest_b.json"]["sha256"] == hashlib.sha256((tmp_path / "backtest_b.json").read_bytes()).hexdigest()
    step4row = next(e for e in t["earlier"] if e["id"].startswith("step4"))
    assert step4row["floor_used"] is False and step4row["runs"] == 0      # counted from its file, no floor on top
    assert t["n_trials"] == 4 + 0 + 3 + 6 + 17
    assert t["history"]["given"] is True and t["history"]["flag"] is None
    assert t["runs_in_variance"] == 4 + 3                                 # the step-4 rows hold no series
    # history without the Step 4 file: its floor (111) is still added
    t2 = be.trial_inventory(now, history=[h for h in hist if h["name"] != be.STEP4_REPORT])
    assert t2["n_trials"] == 4 + 3 + 111 + 17


def test_evidence_uses_the_trial_inventory_recorded_in_the_report():
    rep = _series_report([1, 2, 3])
    rec = be.trial_inventory(rep, history=[{"name": "backtest_b.json", "sha256": "s", "report": _series_report([7, 8])}])
    rep["trial_inventory"] = {k: v for k, v in rec.items() if k != "runs"}
    doc = be.build(rep, None, report_name="SYN.json")
    assert doc["trials"]["n_trials"] == rec["n_trials"] == 4 + 2 + 111 + 17
    assert doc["trials"]["var_trial_sharpe_per_month"] == pytest.approx(rec["var_trial_sharpe_per_month"])
    assert doc["trials"]["history"]["files"][0]["name"] == "backtest_b.json"
    from research import evidence as ev_
    xs = [x for _, x in be.excess_series(rep["variants"]["default_50q_50m"]["equity_curve_post_tax"],
                                         rep["benchmarks"][be.N50]["equity_curve"])]
    assert doc["deflated_sharpe"]["dsr"] == pytest.approx(
        ev_.deflated_sharpe(xs, rec["n_trials"], rec["var_trial_sharpe_per_month"])["dsr"])


def test_same_run_with_and_without_its_series_counts_once():
    """AR-D31: a variant (series from its curve) repeated as a grid row without a series (same window, post-tax CAGR
    and Sharpe) is one trial, not two (found on the real 4 Dec report: 114 would have been counted for its 111)."""
    rep = _series_report([1, 2])
    v = rep["variants"]["default_50q_50m"]["metrics"]["post_tax"]
    rep["studies"]["verdict_config"]["robustness"].append({"label": "dup", "post_tax": {"cagr": v["cagr"],
                                                                                          "sharpe": v["sharpe"]}})
    assert be.trial_inventory(rep)["runs_in_this_report"] == 3


# ------------------------------------------------------------------ G129 (OH-5): benchmarks.dir repo-relative
def test_benchmarks_dir_written_repo_relative_from_an_absolute_path_g129(tmp_path):
    """SYNTHETIC store. A hand run given an ABSOLUTE --benchmarks path inside the repo still writes the repo-relative
    `engine/config/benchmarks` into the stats file (no runner or sandbox path, PLAN-6); a path outside the repo is
    refused before anything is written."""
    import shutil
    import backtest_fixtures as bf
    from algo import algo_backtest as ab
    repo = Path(__file__).resolve().parents[2]
    info = bf.write_store(tmp_path / "s", n_syms=8, n_sessions=300, seed=5)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    out = tmp_path / "stats.json"
    absolute = (repo / "engine" / "config" / "benchmarks").resolve()
    assert absolute.is_absolute()
    doc = ab.run(tmp_path / "s", out_path=out, bench_dir=str(absolute), fixed_universe=syms, sectors=sectors,
                 warmup=260, run_date="2026-12-18", placebos=0)
    assert doc["benchmarks"]["dir"] == "engine/config/benchmarks"
    assert json.loads(out.read_text(encoding="utf-8"))["benchmarks"]["dir"] == "engine/config/benchmarks"
    assert ab.repo_relative(repo / "engine" / "config" / ".." / "config" / "benchmarks") == "engine/config/benchmarks"
    outside = tmp_path / "bm"
    shutil.copytree(absolute, outside)
    out2 = tmp_path / "stats2.json"
    with pytest.raises(ValueError, match="outside the repository"):
        ab.run(tmp_path / "s", out_path=out2, bench_dir=str(outside), fixed_universe=syms, sectors=sectors,
               warmup=260, run_date="2026-12-18", placebos=0)
    assert not out2.exists()


# ------------------------------------------------------------------ G067 (OH-5): the algo runs in the model inventory
def _algo_stats_doc():
    """SYNTHETIC algo_stats.json (OH-5 shape): 2 BUY strategies x 2 fill variants with monthly post-tax series and
    1 EXIT strategy (an event study: no return series)."""
    import math as _m
    s = {}
    for j, sid in enumerate(("buy_a", "buy_b")):
        rec = {"side": "BUY"}
        for v, var in enumerate(("next_open", "vwap")):
            c = _curve("2021-01-28", 60, lambda i, j=j, v=v: 0.009 * _m.sin(i * 0.7 + j + v) + 0.001 * (j + 1))
            rec[var] = {"monthly_return_post_tax": be.monthly_returns(c)}
        s[sid] = rec
    s["exit_c"] = {"side": "EXIT", "next_open": {"events": 70}, "vwap": {"events": 70}}
    return {"run_date": "2026-12-19", "stats_hash": "ab" * 32, "strategies": s}


def test_trials_count_every_algo_run_of_the_stats_file_g067():
    rep = _series_report([1, 2, 3])
    flat = be.trial_inventory(rep)
    t = be.trial_inventory(rep, algo_stats=_algo_stats_doc())
    assert flat["n_trials"] == 4 + 111 + 17 and flat["n_trials_algo"] == 17           # default: the flat row
    assert t["n_trials"] == 4 + 111 + 6 and t["n_trials_algo"] == 6                    # 3 strategies x 2 variants
    row = next(e for e in t["earlier"] if e["id"] == "algo_strategies_w5")
    assert row["runs"] == 2 and row["runs_with_series"] == 4 and "2026-12-19" in row["note"]
    assert t["runs_in_variance"] == flat["runs_in_variance"] + 4                       # the 4 BUY series join it
    assert t["var_trial_sharpe_per_month"] != flat["var_trial_sharpe_per_month"]
    assert t["runs_from_history"] == 0 and t["runs_in_this_report"] == 4
    # a stats file without the series (written before OH-5) keeps the flat row, said in the note
    old = {"run_date": "2026-12-12", "strategies": {"x": {"side": "BUY", "next_open": {}, "vwap": {}}}}
    t2 = be.trial_inventory(rep, algo_stats=old)
    assert t2["n_trials"] == flat["n_trials"] and "no monthly series" in next(
        e for e in t2["earlier"] if e["id"] == "algo_strategies_w5")["note"]
    # the evidence doc and the Performance-page summary carry the algo count the algo engine subtracts (G067)
    doc = be.build(rep, None, report_name="SYN.json", algo_stats=_algo_stats_doc())
    assert doc["trials"]["n_trials"] == t["n_trials"]
    assert be.site_json(doc, "branch backtest-log")["n_trials_algo"] == 6
    assert be.load_algo_stats(Path("/nonexistent/algo_stats.json")) is None


# ---------------------------------------------------------------- 03-9: an unfinished last month is no month end
def test_rolling_gap_ignores_an_unfinished_last_month():
    """03-9: a curve that ends on 11 Dec 2026 has 12 complete 3-year windows, not 13 (the 13th was 2.95 years long). A
    curve that ends on the last NSE session of its month keeps it (30 Oct 2026 is the last weekday of October)."""
    import datetime as dt

    def curve(end, g):
        out, d, v = [], dt.date(2022, 12, 16), 100.0
        while d.isoformat() <= end:
            if d.weekday() < 5:
                out.append([d.isoformat(), v])
                v *= 1 + g
            d += dt.timedelta(days=1)
        return out
    part = be.worst_rolling_gap(curve("2026-12-11", 0.001), curve("2026-12-11", 0.0005), years=3)
    full = be.worst_rolling_gap(curve("2026-11-30", 0.001), curve("2026-11-30", 0.0005), years=3)
    assert part["windows"] == full["windows"] == 12 and part["median_gap_pp_a_year"] == full["median_gap_pp_a_year"]
    assert part["worst_window"]["to"] <= "2026-11-30"
    assert be.month_finished("2026-11-30") and be.month_finished("2026-10-30") and not be.month_finished("2026-12-11")
    assert be.month_finished("2026-12-31") and not be.month_finished("2026-12-30")


# ---------------------------------------------------------------- 03-10: stub months are not months
def test_excess_series_excludes_partial_first_and_last_month():
    """03-10: a window from 16 Dec 2025 to 11 Dec 2026 has 11 full months (Jan to Nov 2026), not 13; one that starts on
    a month's first session (1 Jan 2026) and ends on a month's last one keeps both."""
    import datetime as dt

    def curve(a, z, g):
        out, d, v = [], dt.date.fromisoformat(a), 100.0
        while d.isoformat() <= z:
            if d.weekday() < 5:
                out.append([d.isoformat(), v])
                v *= 1 + g
            d += dt.timedelta(days=1)
        return out
    ex = be.excess_series(curve("2025-12-16", "2026-12-11", 0.001), curve("2025-12-16", "2026-12-11", 0.0))
    assert [m for m, _ in ex] == [f"2026-{m:02d}" for m in range(1, 12)]
    ex = be.excess_series(curve("2026-01-01", "2026-04-30", 0.001), curve("2026-01-01", "2026-04-30", 0.0))
    assert [m for m, _ in ex] == ["2026-01", "2026-02", "2026-03", "2026-04"]


# ---------------------------------------------------------------- 03-1: slab tax on dividends and idle-cash interest
def test_after_all_tax_known_answer():
    """03-1: Rs 10,000 of income in FY 2023-24 at 31.2% = Rs 3,120, paid on the FY's last session; the later growth on it
    is lost too; the last part-year pays at the end of the window."""
    import costs_tax
    costs = costs_tax.load_constants()
    curve = [["2024-03-01", 100_000.0], ["2024-03-28", 110_000.0], ["2024-04-01", 110_000.0], ["2025-02-28", 121_000.0]]
    assert backtest.slab_tax_rate("2024-03-01", costs) == pytest.approx(0.312)
    r = backtest.after_all_tax(curve, [("2024-03-10", 6_000.0), ("2024-03-20", 4_000.0), ("2024-06-03", 1_000.0)], costs)
    k1 = 1 - 3_120 / 110_000
    want = 121_000 * k1 * (1 - 312 / 121_000)
    assert r["end_value_inr"] == pytest.approx(want, abs=0.01) and r["slab_tax_inr"] == pytest.approx(3_120 + 312 * k1, abs=0.01)
    assert list(r["slab_tax_by_fy"]) == ["FY2023-24", "FY2024-25"] and "31.2%" in r["basis"]
    assert backtest.after_all_tax(curve, [], costs)["end_value_inr"] == 121_000.0


def test_switch_on_uses_model_after_slab_tax():
    """03-1: a 0.3-point lead over the NIFTY 50 TRI that is only untaxed income is 'not met', never 'met'."""
    rep = _report(lambda i: 0.0082 + 0.001 * (i % 3), lambda i: 0.008 + 0.001 * (i % 3))
    v = rep["variants"]["default_50q_50m"]
    lead = v["metrics"]["post_tax"]["cagr"] - rep["benchmarks"][be.N50]["cagr"]
    assert 0 < lead < 0.004
    sw = be.build(rep, None)["switch_on_test1"]
    assert sw["parts"]["beats_nifty50_tri"]["met"] is False and sw["status"] == "NOT_MET"
    assert "all tax" in sw["model_basis"]
    v.pop("after_all_tax")                          # an older report: a lead before the slab tax is not evaluated
    doc = be.build(rep, None)
    assert doc["switch_on_test1"]["parts"]["beats_nifty50_tri"]["met"] is None
    row = next(r for r in be.site_json(doc, "loc")["rows"] if "all tax" in r["name"])
    assert row["status"] == "MISSING" and row["cagr"] is None and "03-1" in row["reason"]


# ---------------------------------------------------------------- 03-2: the index-fund rows follow costs_tax.json
def test_committed_page_shadow_matches_costs_file():
    """03-2: the exit loads were filled on 20 Dec 2026 (G267), the page still said NOT_COMPUTED because of them."""
    d = json.loads((ROOT / "website" / "data" / "performance_evidence.json").read_text(encoding="utf-8"))
    funds = json.loads((ROOT / "engine" / "config" / "costs_tax.json").read_text(encoding="utf-8"))[
        "index_fund_tax_shadow"]["funds"]
    rows = {r["name"]: r for r in d["rows"]}
    for k in (be.N50, be.MOM, be.QUAL):
        ready = all(funds[k][f].get("status") == "VERIFIED" for f in backtest.SHADOW_FIELDS)
        r = rows[f"index fund shadow ({k})"]
        assert (r["status"] == "ok" and r["cagr"] is not None) if ready else r["status"] == "NOT_COMPUTED", k


def test_shadow_is_worked_out_from_the_reports_curves_not_its_stored_copy(tmp_path):
    """03-2: a report written while an input was missing gets the rows of today's costs file, also with
    --reuse-evidence."""
    rep = _report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3))
    rep["benchmarks"][be.N50]["index_fund_shadow"] = {"status": "NOT_COMPUTED", "reason": "exit_load_pct missing"}
    want = be.fund_shadows(rep)
    assert want[be.N50]["status"] == "ok" and "equity_curve" not in want[be.N50]
    doc = be.build(rep, None)
    name = f"index fund shadow ({be.N50})"
    assert doc["comparison"][name]["cagr"] == want[be.N50]["cagr_after_tax"]
    stored = {**doc, "comparison": {**doc["comparison"], name: {"status": "NOT_COMPUTED", "cagr": None}}}
    (tmp_path / "r.json").write_text(json.dumps(rep))
    (tmp_path / "e.json").write_text(json.dumps(be._clean(stored)))
    assert be.main(["--report", str(tmp_path / "r.json"), "--out", str(tmp_path / "o"), "--reuse-evidence",
                    str(tmp_path / "e.json"), "--site-json", str(tmp_path / "s.json")]) == 0
    site = json.loads((tmp_path / "s.json").read_text())
    row = next(r for r in site["rows"] if r["name"] == name)
    assert row["status"] == "ok" and row["cagr"] == round(want[be.N50]["cagr_after_tax"], 4)
    assert site["after_all_tax"]["status"] == "ok" and [r["name"] for r in site["rows"]][2].endswith("interest)")


def test_an_old_audit_line_never_covers_statistics_worked_out_after_it():
    """03-10: the audit line of the same report is kept, but says so once the statistics are not the audited ones."""
    old = "this re-run: AUDIT_CONFIRMED (19 Dec 2026)"
    assert be._audit_line(old, {"t_stat": 0.092}, {"t_stat": 0.092}, "2026-12-21") == old
    new = be._audit_line(old, {"t_stat": 0.092}, {"t_stat": 0.041}, "2026-12-21")
    assert new.startswith(old) and "worked out again on 2026-12-21" in new and "not part of that audit" in new
    assert be._audit_line(new, {"t_stat": 0.041}, {"t_stat": 0.05}, "2026-12-22") == new
