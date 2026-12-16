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
                "pre_tax": {"cagr": 0.1, "sharpe": 0.6}}}},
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
    assert t["n_trials"] == 11 + 54 + 17 and t["var_trial_sharpe_per_month"] is None
    assert t["runs_in_variance"] == 1 and t["runs_without_monthly_series"] == 10 + 54 + 17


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
    v = be.verdict_file(rep, doc, "SYN.json", "loc")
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
