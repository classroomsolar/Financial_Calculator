"""W3a data fixes (9 Dec 2026): W3.1 price gaps (cause classification, coverage check, backtest no-entry
rule), W3.4 demerger windows excluded from the backtest, W3.5 sourced cash yield / risk-free rate.

Offline. Every price and rate here is SYNTHETIC (made-up fixtures, never market evidence), except the
checks that read the committed engine/config files (costs_tax.json, backtest.json, price_gaps_2026-12-09.json)
for their recorded source fields."""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import statistics

import pytest

import backtest as bt
import costs_tax
import index_history
from tests import backtest_fixtures as fx
from tests.test_universe_store import F, SyntheticMcp, weekdays
from universe import backfill, store

MODEL = json.loads(bt.MODEL.read_text(encoding="utf-8"))
BCFG = json.loads(bt.CONFIG.read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
ENGINE_COSTS = fx.costs_without_tbill_history(COSTS)   # batch 6C: synthetic 2023 dates earn no real RBI history
GAPS_REPORT = bt.ENGINE / "config" / "price_gaps_2026-12-09.json"
SMALL = {"min_universe": 1}


# ------------------------------------------------------------------ W3.1b/c: causes and coverage check
def test_gap_causes_use_only_what_the_job_recorded():
    cal = [f"2026-01-{d:02d}" for d in range(1, 21)]
    dates = [d for d in cal if d not in {"2026-01-05", "2026-01-06", "2026-01-09"}][2:]   # first stored 01-03
    entry = {"series_unresolved_dates": ["2026-01-01", "2026-01-05", "2026-01-06"], "series_repair_pending": []}
    c = backfill.gap_causes(entry, dates, cal)
    assert c["counts"] == {"SOURCE_SERIES_COLLISION": 2, "REPAIR_PENDING": 0, "NO_ROW_FROM_SOURCE": 1}
    assert c["cause"] == "SOURCE_SERIES_COLLISION"
    assert c["pre_first_date_collision_sessions"] == 1             # 01-01: a non-EQ row before the first EQ date
    none = backfill.gap_causes({}, cal, cal)
    assert none["cause"] is None and not any(none["counts"].values())


def test_coverage_check_red_only_above_five_consecutive_in_the_window():
    cal = [f"S{i:03d}" for i in range(300)]
    five = [d for i, d in enumerate(cal) if not 200 <= i < 205]
    six = [d for i, d in enumerate(cal) if not 200 <= i < 206]
    assert backfill.coverage_check(five, cal)["red"] is False
    r = backfill.coverage_check(six, cal)
    assert r["red"] is True and r["longest_run"] == 6 and (r["longest_from"], r["longest_to"]) == ("S200", "S205")
    old = [d for i, d in enumerate(cal) if not 10 <= i < 30]        # long gap OUTSIDE the last 260 sessions
    assert backfill.coverage_check(old, cal)["red"] is False
    listing = cal[250:]                                               # new listing: sessions before it are no gap
    assert backfill.coverage_check(listing, cal)["missing_in_window"] == 0
    stopped = cal[:280]                                               # stopped updating: the tail counts
    s = backfill.coverage_check(stopped, cal)
    assert s["red"] and s["longest_run"] == 20 and s["s4_excluded"]
    scattered = [d for i, d in enumerate(cal) if i not in (100, 120, 140, 160, 180, 200)]
    sc = backfill.coverage_check(scattered, cal)
    assert sc["red"] is False and sc["s4_missing_253"] == 6 and sc["s4_excluded"] is True   # S4 counts totals


def test_verify_lists_coverage_red_without_failing_the_job(tmp_path, monkeypatch, capsys):
    holes = {("S1", d) for d in weekdays(dt.date(2026, 9, 1), dt.date(2026, 9, 10))}      # 8 sessions
    mcp = SyntheticMcp(holes=holes)
    backfill.run(tmp_path / "st", ["X", "S1"], F(mcp), log=lambda *_: None)
    u = tmp_path / "u.csv"
    u.write_text("symbol,company_name\nX,x\nS1,s1\n", encoding="utf-8")
    monkeypatch.setattr(backfill, "NseMcpClient", lambda: mcp)
    monkeypatch.setattr(backfill, "CALL_PAUSE_S", 0)
    rc = backfill.main(["verify", "--store", str(tmp_path / "st"), "--universe", str(u), "--checks", "5"])
    out = capsys.readouterr().out
    assert rc == 0                                                   # report only, never a failure
    assert "COVERAGE RED: S1 8 consecutive sessions without a bar (2026-09-01..2026-09-10" in out
    assert "cause NO_ROW_FROM_SOURCE" in out
    rep = json.loads((tmp_path / "st" / "coverage_report.json").read_text())
    red = rep["coverage_check"]["red"]
    assert [r["symbol"] for r in red] == ["S1"] and rep["coverage_check"]["s4_excluded"] == ["S1"]
    assert rep["gaps"]["S1"]["causes"]["counts"]["NO_ROW_FROM_SOURCE"] == 8
    assert rep["gap_summary"]["missing_sessions_by_cause"]["NO_ROW_FROM_SOURCE"] == 8


def test_verify_attributes_a_series_collision(tmp_path):
    lost = {("Y", d) for d in weekdays(dt.date(2026, 8, 3), dt.date(2026, 8, 14))}

    class Collide(SyntheticMcp):
        def call(self, tool, a):
            out = super().call(tool, a)
            if tool == "get_stock_history":
                for r in out["data"]:
                    if (r["symbol"], dt.date.fromisoformat(r["date"])) in lost:
                        r["series"] = "N3"
            return out
    backfill.run(tmp_path, ["X", "Y"], F(Collide()), log=lambda *_: None)
    rep = backfill.verify(tmp_path, ["X", "Y"], None)
    assert rep["gaps"]["Y"]["causes"]["cause"] == "SOURCE_SERIES_COLLISION"
    assert rep["gaps"]["Y"]["causes"]["counts"]["SOURCE_SERIES_COLLISION"] == len(lost)
    assert [r["symbol"] for r in rep["coverage_check"]["red"]] == ["Y"]
    lines = backfill.coverage_lines(rep)
    assert lines[0].startswith("COVERAGE RED: Y 10 consecutive") and "SOURCE_SERIES_COLLISION" in lines[0]
    assert lines[-1].startswith("COVERAGE: 1 RED symbol(s)")


def test_dated_gap_report_is_sourced_and_invents_no_price():
    doc = json.loads(GAPS_REPORT.read_text(encoding="utf-8"))
    assert doc["generated_on"] == "2026-12-09" and doc["store"]["manifest_sha256"]
    assert "NOT POSSIBLE" in doc["refetch"]["result"]
    s = doc["summary"]
    assert s["missing_sessions_total"] == sum(r["missing_sessions"] or 0 for r in doc["table"])
    assert s["missing_sessions_by_cause"]["SOURCE_SERIES_COLLISION"] + s["missing_sessions_by_cause"]["NO_ROW_FROM_SOURCE"] \
        + s["missing_sessions_by_cause"]["REPAIR_PENDING"] == s["missing_sessions_total"]
    for r in doc["table"]:
        assert r["cause"] and r["evidence"] and "close" not in r          # causes only, no price filled in
    for p in doc["probes"]:
        assert p["tool"].startswith(("get_stock_history", "get_ltp_by_date")) and p["date"]
    worst = sorted((r for r in doc["table"] if r["missing_sessions"]), key=lambda r: -r["missing_sessions"])[:20]
    probed = {p["symbol"] for p in doc["probes"]}
    assert sum(1 for r in worst if r["symbol"] in probed) >= 18
    assert doc["s4_gate_live_count"]["before"]["excluded"] == doc["s4_gate_live_count"]["after"]["excluded"]


# ------------------------------------------------------------------ W3.5: sourced cash yield
def _synthetic_costs(eff: str, value: float) -> dict:
    c = copy.deepcopy(COSTS)
    c["risk_free_and_cash_yield"] = {"tbill_91d_cutoff_yield": [
        {"value": value, "effective_from": eff, "status": "SYNTHETIC", "source": "https://example.invalid/SYNTHETIC"}]}
    return c


def test_cash_yield_on_is_point_in_time_and_never_borrows_a_later_rate():
    c = _synthetic_costs("2024-01-01", 0.0365)
    assert costs_tax.cash_yield_on("2023-12-31", c) == (None, {"status": "NOT_SOURCED", "source": None,
                                                               "effective_from": None})
    v, info = costs_tax.cash_yield_on("2024-06-01", c)
    assert v == 0.0365 and info["effective_from"] == "2024-01-01"
    assert costs_tax.cash_yield_on("2024-06-01", {})[0] is None
    assert costs_tax.cash_yield_first_date(c) == "2024-01-01"


def test_committed_tbill_entry_is_rbi_sourced_and_self_consistent():
    e = COSTS["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"]
    assert len(e) >= 1
    for x in e:
        assert x["source"].startswith("https://www.rbi.org.in/") and x["effective_from"] and x["retrieved_at"]
        price = float(x["as_printed"]["cut_off_price_inr"])
        assert abs((100 / price - 1) * 365 / 91 - x["value"]) < 1e-6       # printed price reproduces the yield
        assert x["as_printed"]["yield"].replace("(YTM: ", "").rstrip("%)") == f"{x['value'] * 100:.4f}"
    # batch 6C (6.6): the weekly RBI history (tbill_91d_history.json) starts with the 2022-08-03 auction;
    # the day before has no value (never a later rate borrowed)
    assert costs_tax.cash_yield_on("2022-08-02", COSTS)[0] is None
    assert costs_tax.cash_yield_on("2026-09-29", fx.costs_without_tbill_history(COSTS))[0] is None


def _engine(tmp_path, *, costs=None, bcfg=None, name="store", **store_kw):
    root = tmp_path / name
    info = fx.write_store(root, **store_kw)
    uni = fx.write_universe(tmp_path / f"{name}_universe.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    cur = fx.current_sets(info["symbols"])
    mem = index_history.Membership(fx.membership_doc(None), cur, "2099-12-31")
    eng = bt.Engine(data, mem, MODEL, bcfg or BCFG, costs or ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0,
                    today_sets=cur, overrides=dict(SMALL))
    return eng, info


def settings(**kw):
    return bt.Settings({**bt.default_settings(MODEL), **SMALL, **kw})


def test_idle_cash_earns_the_sourced_yield_from_its_date_and_sharpe_uses_it(tmp_path):
    probe, info = _engine(tmp_path, name="p", index_sessions=100)
    eff = info["sessions"][300]
    y = 0.0365                                                       # SYNTHETIC rate
    eng, _ = _engine(tmp_path, costs=_synthetic_costs(eff, y), index_sessions=100)
    assert BCFG["cash_yield"] == "costs_tax" and BCFG["risk_free_rate"] == "costs_tax"
    days = info["sessions"][260:]
    eng.set_window(days[0], days[-1])
    res = eng.simulate(settings())
    assert res["trades"] == []                                       # regime UNKNOWN: never a buy
    cash, want = 1_000_000.0, [[days[0], 1_000_000.0]]
    for a, b in zip(days, days[1:]):
        if a >= eff:
            cash += cash * y * (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days / 365.0
        want.append([b, round(cash, 2)])
    assert res["curve"] == want
    assert res["curve"][days.index(eff)][1] == 1_000_000.0           # nothing before the sourced date
    assert math.isclose(res["cash_interest_inr"], cash - 1_000_000.0, abs_tol=0.01)
    steps = [y if a >= eff else 0.0 for a in days[:-1]]
    assert math.isclose(bt.rf_scalar(res["curve"], eng.rf_rate), statistics.fmean(steps), abs_tol=1e-8)
    m = bt.curve_metrics(res["curve"], eng.rf_rate)
    assert m == bt.curve_metrics(res["curve"], bt.rf_scalar(res["curve"], eng.rf_rate))
    # without the 6C weekly history the costs file has no value for these 2023-2024 SYNTHETIC dates -> 0, flat
    probe.set_window(days[0], days[-1])
    assert {v for _, v in probe.simulate(settings())["curve"]} == {1_000_000.0}


def test_report_flags_partial_cash_yield_and_numeric_risk_free(tmp_path):
    _, info = _engine(tmp_path, name="p")
    eff = info["sessions"][380]
    eng, _ = _engine(tmp_path, costs=_synthetic_costs(eff, 0.05))
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert f"CASH_YIELD_ZERO_BEFORE:{eff}" in rep["flags"] and f"RISK_FREE_RATE_ZERO_BEFORE:{eff}" in rep["flags"]
    assert "CASH_YIELD_ZERO" not in rep["flags"] and "RISK_FREE_RATE_ASSUMPTION" not in rep["flags"]
    rf = rep["config"]["risk_free_rate"]
    assert isinstance(rf, float) and 0 < rf < 0.05
    m = rep["variants"]["default_50q_50m"]["metrics"]["post_tax"]
    curve = rep["variants"]["default_50q_50m"]["equity_curve_post_tax"]
    assert m["sharpe"] == bt.curve_metrics(curve, rf)["sharpe"]       # auditor's formula with config.risk_free_rate
    plain, _ = _engine(tmp_path, name="q")
    rep2, _ = bt.run(plain.d.root, tmp_path / "out2", grid="default", engine=plain, log=lambda *a: None)
    assert "CASH_YIELD_ZERO" in rep2["flags"] and "RISK_FREE_RATE_ASSUMPTION" in rep2["flags"]
    assert rep2["config"]["risk_free_rate"] == 0.0


# ------------------------------------------------------------------ W3.1d: no entry into a gap, held across a gap
HOLD = dict(positions=1, sector_cap=1.0, hold_rank=10 ** 6, stop_entry=0.99, stop_high=0.99, trim_above=99.0,
            regime="off", variant="control_momentum_only")


def _first_buy(tmp_path):
    eng, info = _engine(tmp_path, name="base", n_syms=12)
    start = eng.weekly_days[60]
    eng.set_window(start, info["sessions"][-1])
    res = eng.simulate(settings(**HOLD), pay_tax=False)
    b = next(t for t in res["trades"] if t["side"] == "buy")
    return b, start, info


def test_buy_into_a_session_without_eq_bar_is_cancelled_not_carried(tmp_path):
    b, start, info = _first_buy(tmp_path)
    eng, _ = _engine(tmp_path, name="gap", n_syms=12, drop={b["symbol"]: {b["trade_date"]}})
    eng.set_window(start, info["sessions"][-1])
    res = eng.simulate(settings(**HOLD), pay_tax=False)
    assert {"symbol": b["symbol"], "signal_date": b["signal_date"], "fill_date": b["trade_date"]} \
        in res["buys_cancelled_no_bar"]
    assert not [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["signal_date"] == b["signal_date"]]


def test_position_held_across_a_gap_is_valued_at_last_close_and_listed(tmp_path):
    b, start, info = _first_buy(tmp_path)
    cal = info["sessions"]
    k = cal.index(b["trade_date"])
    hole = cal[k + 3: k + 6]                                         # 3 sessions with no bar while held
    eng, _ = _engine(tmp_path, name="gap", n_syms=12, drop={b["symbol"]: set(hole)})
    eng.set_window(start, cal[-1])
    res = eng.simulate(settings(**HOLD), pay_tax=False)
    ep = [g for g in res["held_across_gaps"] if g["symbol"] == b["symbol"]]
    assert ep == [{"symbol": b["symbol"], "from": hole[0], "to": hole[-1], "sessions": 3,
                   "valued_at_close_of": cal[k + 2]}]
    curve = dict(res["curve"])
    assert curve[hole[0]] == curve[hole[1]] == curve[hole[2]] == curve[cal[k + 2]]   # frozen at the last close
    assert not [t for t in res["trades"] if t["trade_date"] in hole]


# ------------------------------------------------------------------ W3.4: demerger windows excluded
def test_demerger_window_is_excluded_and_a_held_stock_exits_before_it(tmp_path):
    b, start, info = _first_buy(tmp_path)
    cal = info["sessions"]
    k = cal.index(b["trade_date"])
    ex = cal[k + 40]
    eng, _ = _engine(tmp_path, name="dem", n_syms=12, flags={b["symbol"]: [f"DEMERGER_UNADJUSTED {ex}"]})
    w = eng.demerger_windows[b["symbol"]]
    assert w == [{"ex_date": ex, "from": cal[k + 20], "to": cal[k + 60]}]
    eng.set_window(start, cal[-1])
    res = eng.simulate(settings(**HOLD), pay_tax=False)
    sells = [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["side"] == "sell"]
    assert sells[0]["exit_reason"] == "demerger_window_exit"
    assert sells[0]["signal_date"] == cal[k + 19] and sells[0]["trade_date"] == cal[k + 20]   # before the ex-date
    assert res["demerger_window_exits"] == [{"symbol": b["symbol"], "signal_date": cal[k + 19], "ex_date": ex}]
    for t in res["trades"]:                                          # never bought inside the window
        if t["symbol"] == b["symbol"] and t["side"] == "buy":
            assert not (cal[k + 20] <= t["trade_date"] <= cal[k + 60])
    rows = eng.base(cal[k + 30], True)
    assert rows["insuff"].get(b["symbol"]) == "DEMERGER_WINDOW_EXCLUDED"


def test_demerger_config_covers_the_ten_flagged_demergers_with_no_official_ratio():
    dw = BCFG["demerger_window"]
    assert dw["sessions_before"] == 20 and dw["sessions_after"] == 20 and dw["treatment"] == "exclude"
    chk = dw["checked_2026_12_09"]
    assert set(chk["ex_dates"]) == {"AARTIIND", "BEML", "HINDUNILVR", "ITC", "NMDC", "RELIANCE", "SCI", "SIEMENS",
                                    "STLTECH", "VEDL"}
    assert chk["adjusted"] == {} and "get_corporate_actions" in chk["tool"]


def test_report_lists_demerger_windows_and_gap_handling(tmp_path):
    _, info = _engine(tmp_path, name="p")
    ex = info["sessions"][350]
    eng, _ = _engine(tmp_path, flags={"SYN003": [f"DEMERGER_UNADJUSTED {ex}"]})
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "DEMERGER_WINDOW_EXCLUDED:1" in rep["flags"]
    dr = rep["data_review"]
    assert dr["demerger_windows"]["windows"]["SYN003"][0]["ex_date"] == ex
    assert set(dr["source_gap_handling"]["default_50q_50m_post_tax"]) == {
        "held_across_gaps", "buys_cancelled_no_bar", "buys_cancelled_no_slot", "orders_expired_unfilled"}
    assert dr["cash_yield"]["source"] == "costs_tax"
