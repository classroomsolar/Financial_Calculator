"""Audit 1, step 6 (30 Dec 2026): P8-1 the renewals of the runbook keep the tests green, P4-3 the charges of Jay's broker,
P5-4 the algo test never buys in series BE / BZ, P5-6 full months only for the exit rules.
Report and proofs: plan/Audit_report.md 18.10. All data is SYNTHETIC but the committed settings."""
import copy
import datetime as dt
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import costs_tax
import decision_helpers as H
import runbook_renewals as RR
import validate_latest_json as V
from algo import algo_backtest as ab
from algo.signals import SignalEngine
from decision import latest21
from frozen_config import entries_until
from test_algo import CFG, STRATS, data_for, fx  # noqa: F401  (fixture)

REPO = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
FEES = "trading_costs_equity_delivery_nse"


# ================================================================ P8-1: a renewal by the runbook keeps `ci` green
# The tests that read the live setting files. The whole suite was run on renewed copies too (30 Dec 2026, clocks of 1 Feb 2027 and
# 3 Jan 2028); a new test of a live setting file belongs into this list (D249).
READERS = """test_audit_b1_engine.py::test_code06_committed_public_files_still_validate
test_audit_b3_store.py::test_demerger_cost_split_row_stays_unreviewed_and_never_reaches_the_store
test_audit_b5_todays_list.py::test_sample_file_has_a_labelled_list_built_by_the_engine
test_audit_b5_todays_list.py::test_the_real_file_on_main_still_validates
test_audit_b5_todays_list.py::test_a_wrong_tax_number_in_the_real_file_is_never_refreshed_away
test_audit_b_f1_config_rules.py::test_live_costs_follow_the_rules
test_audit_b_f1_config_rules.py::test_live_holiday_list_follows_the_rules
test_audit_b_f1_config_rules.py::test_next_years_rates_do_not_turn_the_tests_of_this_years_entries_red
test_audit_b_f1_config_rules.py::test_live_costs_inside_plausibility_bounds
test_b3_live_guard.py::test_expired_thresholds_check_nothing
test_b4_paper_clock.py
test_b6c_money.py::test_sebi_fee_and_stamp_duty_cite_primary_sources
test_b6c_money.py::test_round_trip_statutory_cost_still_222_48
test_b6c_store.py::test_committed_override_file_has_the_reviewed_TVSMOTOR_row
test_batch_o_expiry.py::test_every_constant_in_force_has_an_end_date_today
test_job5_small_items.py::test_g142_is_a_new_dated_entry_with_its_circular_and_no_old_entry_changed
test_mb1b_research.py::test_young_fund_gets_the_proxy_line_only_with_a_sourced_ter
test_rn6_tax_features.py
test_runbook_rb1.py
test_scoring_costs_tax.py
test_universe_store.py::test_cleared_moves_reads_only_complete_reviewed_rows
test_w3a_data_fixes.py::test_committed_tbill_entry_is_rbi_sourced_and_self_consistent
test_website_v4.py::test_sample_tax_constants_are_an_exact_copy_of_costs_tax_json
test_audit_1_step_6.py::test_the_public_file_is_judged_by_the_settings_of_its_own_day
test_audit_1_step_6.py::test_a_broker_charge_past_its_date_cancels_the_buy_as_any_other
test_audit_1_step_6.py::test_a_number_the_file_never_had_is_still_refused
test_audit_1_step_6.py::test_browser_and_engine_charge_the_same
test_audit_1_step_10.py::test_the_live_price_check_and_the_index_lists_have_an_end_date""".split()


def test_every_renewal_of_the_runbook_keeps_the_tests_green(tmp_path):
    """Types in what part C asks for, quarter by quarter, each on the day after the old number ended, and runs the tests
    there. What is not renewed (the optional fund charges) stays out of date, as it may."""
    root = tmp_path / "repo"
    root.mkdir()
    RR.copy_repo(root)
    steps = {}
    for end, name in RR.due():
        steps.setdefault((end.year, (end.month + 2) // 3), []).append((end, name))
    names = {name for _, name in RR.due()}
    assert {"ppf_rate", "tbill_91d_cutoff_yield", "stcg_rate", "brokerage_rate", "live_guard", "holidays", "split", "fall"} <= names
    tests = [f"engine/tests/{t}" for t in READERS]
    for quarter in sorted(steps):
        for end, name in steps[quarter]:
            RR.type_in(root, name, end)
        day = max(end for end, _ in steps[quarter]) + dt.timedelta(days=1)
        r = RR.run_tests(root, day, tests, tmp_path / "plug")
        assert r.returncode == 0, f"{day}, after {[n for _, n in steps[quarter]]}:\n{r.stdout[-3000:]}{r.stderr[-1000:]}"


def _of_the_day(costs, day, renewed=False):
    """The costs file as it stood on `day`; renewed = every number renewed on that very day, with another value where it has one."""
    c = copy.deepcopy(costs)
    for sec in c.values():
        for v in (sec.values() if isinstance(sec, dict) else ()):
            if isinstance(v, list) and v and isinstance(v[0], dict) and "effective_from" in v[0]:
                v[:] = entries_until(v, day)
                if renewed and v and v[-1]["effective_from"] < day:
                    val = v[-1]["value"]
                    v.append({"value": val * 2 if isinstance(val, float) else val, "effective_from": day, "valid_until": "2099-12-31",
                              "status": "VERIFIED", "source": "https://example.invalid/TEST"})
    return c


def _live():
    return json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))


def test_the_public_file_is_judged_by_the_settings_of_its_own_day(monkeypatch):
    live, day = costs_tax.load_constants(), _live()["tax_constants"]["resolved_for"]

    def rates(doc):
        return [e for e in V.validate(copy.deepcopy(doc), "2.1") if "published_rates" in e]
    monkeypatch.setattr(costs_tax, "load_constants", lambda *a, **k: _of_the_day(live, day))
    doc = H.to_todays_settings(_live())
    assert rates(doc) == []
    monkeypatch.setattr(costs_tax, "load_constants", lambda *a, **k: _of_the_day(live, day, renewed=True))
    assert len(rates(doc)) > 15                                          # the publish gate itself is as strict as before
    assert rates(H.to_todays_settings(doc)) == []


@pytest.mark.parametrize("key,wrong", [("stcg_rate", 0.02), ("brokerage_max_inr", 200.0), ("dp_charge_per_scrip_sell_inr", 2.36)])
def test_a_number_the_file_never_had_is_still_refused(key, wrong):
    doc = H.to_todays_settings(_live())
    doc["tax_constants"]["values"][key]["value"] = wrong
    assert any(f"values.{key} differs" in e for e in V.validate(H.to_todays_settings(doc), "2.1"))
    doc = _live()
    doc["tax_constants"]["dated_periods"]["exchange_txn_rate"][0]["value"] = 0.1
    assert any("dated_periods differ" in e for e in V.validate(H.to_todays_settings(doc), "2.1"))


# ================================================================ P4-3: the charges of Jay's broker (Groww, D249)
HAND = [  # value, brokerage without GST: 0.1% of the order, at least Rs 5, at most Rs 20 (groww.in/pricing, read 30 Dec 2026)
    (1_000, 5.0), (4_999, 5.0), (5_000, 5.0), (5_001, 5.001), (12_000, 12.0), (19_999, 19.999), (20_000, 20.0), (20_001, 20.0),
    (50_000, 20.0), (1_000_000, 20.0)]


@pytest.mark.parametrize("value,fee", HAND)
def test_the_brokers_charge_by_hand(value, fee):
    for day in ("2022-12-16", "2024-08-01", "2026-12-30"):
        for side in ("buy", "sell"):
            p = costs_tax.trade_cost(side, value, day, include_slippage=False)["parts_inr"]
            assert p["brokerage"] == pytest.approx(fee, abs=1e-4)
            assert p["dp_charge"] == pytest.approx(23.60 if side == "sell" else 0.0)          # (3.50 + 16.50) x 1.18
            assert p["gst"] == pytest.approx(0.18 * (fee + p["exchange_txn"] + p["ipft"] + p["sebi_fee"]), abs=1e-4)


def test_what_was_missing_per_round_trip():
    """The report's figures: Rs 55.46 for Rs 50,000 and Rs 20.06 for Rs 5,000, bought and sold."""
    old = copy.deepcopy(costs_tax.load_constants())
    for k in ("brokerage_rate", "dp_charge_per_scrip_sell_inr"):
        old[FEES][k] = [e for e in old[FEES][k] if "zerodha" in e["source"]]
    for value, more in ((50_000, 55.46), (5_000, 20.06)):
        a, b = (sum(costs_tax.trade_cost(s, value, "2026-12-30", constants=c)["total_inr"] for s in ("buy", "sell"))
                for c in (old, costs_tax.load_constants()))
        assert b - a == pytest.approx(more, abs=0.001)


def test_a_broker_without_brokerage_pays_no_least_amount_either():
    assert costs_tax.brokerage_of(1000, 0.0, 5.0, 20.0) == 0.0
    assert costs_tax.brokerage_of(1000, 0.001) == 1.0 and costs_tax.brokerage_of(1e6, 0.001) == 1000.0     # a plain rate
    p = costs_tax.trade_cost("buy", 1000, "2020-06-15")["parts_inr"]                     # the old entry: a rate of 0
    assert p["brokerage"] == 0.0


def test_past_years_say_that_the_charge_is_an_assumption():
    c = costs_tax.load_constants()
    past, now = (costs_tax.trade_cost("sell", 50_000, d)["flags"] for d in ("2024-06-03", "2026-12-30"))
    assert "ASSUMED_RATE:brokerage_rate" in past and "ASSUMED_RATE:dp_charge_per_scrip_sell_inr" in past
    assert not any(f.startswith("ASSUMED_RATE") for f in now)
    assert costs_tax.assumed_broker_rates(c, "2022-12-16", "2027-01-15") == [
        "ASSUMED_RATE:brokerage_rate:2022-12-16..2026-12-29", "ASSUMED_RATE:dp_charge_per_scrip_sell_inr:2022-12-16..2026-12-29"]
    assert costs_tax.assumed_broker_rates(c, "2026-12-30", "2027-06-30") == []


def test_a_broker_charge_past_its_date_cancels_the_buy_as_any_other():
    c = copy.deepcopy(costs_tax.load_constants())
    c[FEES]["brokerage_max_inr"] = entries_until(c[FEES]["brokerage_max_inr"])
    c[FEES]["brokerage_max_inr"][-1]["review_by"] = "2027-01-31"
    flags = costs_tax.trade_cost("buy", 50_000, "2027-02-01", constants=c)["flags"]
    assert "EXPIRED_RATE:brokerage_max_inr:2027-01-31" in flags


JS = """
const W = require(process.argv[1]); const [tc, jobs] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(jobs.map(([s, v]) => W.tradeCost(s, v, tc, { includeSlippage: false }))));
"""


def _browser(tc, jobs):
    r = subprocess.run([NODE, "-e", JS, str(REPO / "website" / "assets" / "wealth_core.js")], input=json.dumps([tc, jobs]),
                       capture_output=True, text=True, timeout=60, check=True)
    return json.loads(r.stdout)


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_browser_and_engine_charge_the_same():
    day = "2026-12-30"
    tc = latest21.tax_constants_for(day, costs_tax.load_constants())
    jobs = [[s, v] for v, _ in HAND for s in ("buy", "sell")]
    for (s, v), r in zip(jobs, _browser(tc, jobs)):
        want = costs_tax.trade_cost(s, v, day, include_slippage=False)
        assert r["ok"] and r["total_inr"] == pytest.approx(want["total_inr"], abs=2e-4), (s, v)
        assert r["parts_inr"]["brokerage"] == pytest.approx(want["parts_inr"]["brokerage"], abs=1e-4)


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_browser_with_a_list_from_before_and_with_an_amount_past_its_date():
    tc = latest21.tax_constants_for("2026-12-30", costs_tax.load_constants())
    old = copy.deepcopy(tc)
    for k in ("brokerage_min_inr", "brokerage_max_inr"):
        del old["values"][k]
    old["values"]["brokerage_rate"]["value"] = 0.0                     # the list on the site before the first run after the merge
    assert _browser(old, [["buy", 1000]])[0]["parts_inr"]["brokerage"] == 0
    tc["values"]["brokerage_max_inr"]["expired"] = True
    r = _browser(tc, [["buy", 50_000]])[0]
    assert r["ok"] is False and r["missing"] == ["brokerage_max_inr"]


# ================================================================ P5-4: series BE / BZ
def _in_series(d, sym, days, series="BE"):
    """The module's data with bars of `sym` in a surveillance series on `days`, read the way the store's files are read."""
    x = d.series[sym]
    raw = [{"date": q, "series": series if q in days else "EQ", "close": 1.0, "volume": 1.0} for q in x.raw_dates]
    adj = [{"date": q, "open": x.o[i], "high": x.h[i], "low": x.l[i], "close": x.c[i], "volume": x.v[i]} for q, i in x.pos.items()]
    x.surveillance = type(x)(sym, adj, raw, x.entry).surveillance
    return d


def _run(d, cal, sym="SYN000"):
    x, day = d.series[sym], cal[-10]
    st = {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": 3, "target": None}
    sig = {day: [{"symbol": sym, "stop": 0.5 * x.c[x.pos[day]], "target": None}]}
    return ab.simulate(SignalEngine(d, CFG), st, cal[-12:], sig, variant="next_open", capital=1e6, sizing=CFG["sizing"],
                       costs=costs_tax.load_constants(), max_wait=5, regime=None, pay_tax=False)


@pytest.mark.parametrize("series,bought", [("EQ", 1), ("BE", 0), ("BZ", 0), (" be ", 0)])
def test_the_algo_test_never_buys_in_series_be_or_bz(fx, series, bought):  # noqa: F811
    cal = fx["cal"]
    r = _run(_in_series(data_for(fx["store"], fx), "SYN000", {cal[-10]}, series), cal)
    assert len(r["trades"]) == bought and r["cancelled"]["surveillance_series"] == 1 - bought


def test_only_the_day_of_the_signal_counts(fx):  # noqa: F811
    """As in the live list and in backtest.py: the series of the latest bar at the close of the signal."""
    cal = fx["cal"]
    r = _run(_in_series(data_for(fx["store"], fx), "SYN000", {cal[-11], cal[-9]}), cal)
    assert len(r["trades"]) == 1


def test_the_random_runs_neither_replace_nor_draw_such_a_share(fx):  # noqa: F811
    cal = fx["cal"]
    d = data_for(fx["store"], fx)
    day = cal[-10]
    elig = sorted(d.eligible(day))
    barred = elig[: len(elig) // 2]
    for s in barred:
        _in_series(d, s, {day})
    eng, st = SignalEngine(d, CFG), STRATS["ma_cross_20_50"]
    one = [h for k in range(40) for h in ab.placebo_signals(eng, st, [day], {day: [{"symbol": elig[-1]}]}, random.Random(k)).get(day, [])]
    assert one and not {h["symbol"] for h in one} & set(barred)
    assert ab.placebo_signals(eng, st, [day], {day: [{"symbol": barred[0]}]}, random.Random(1)) == {}
    assert ab.PLACEBO_VERSION >= 5                                     # the stored random runs are made again


# ================================================================ P5-6: full months only for the exit rules
def test_exit_rules_count_full_and_fully_measured_months_only():
    from decision import calendar as cal
    hol = cal.load_holidays()
    days = [q.isoformat() for q in (dt.date(2026, 1, 16) + dt.timedelta(days=n) for n in range(150)) if cal.is_session(q, hol)]
    assert days[0] == "2026-01-16" and days[-1] == "2026-06-12"
    # January starts on the 16th; an event of 15 May is known 20 sessions later, on 12 June: May is not measured to its end
    assert ab.exit_months(days, 20) == {"2026-02", "2026-03", "2026-04"}
    assert ab.exit_months(days, 0) == {"2026-02", "2026-03", "2026-04", "2026-05"} and ab.exit_months(days[:15], 20) == set()
    rows = [("2026-01-20", -0.9, 0.0), ("2026-02-03", -0.1, 0.1), ("2026-02-10", 0.1, 0.1), ("2026-05-05", -0.9, 0.0)]
    assert ab.exit_monthly_edge(rows, ab.exit_months(days, 20)) == [("2026-02", pytest.approx(0.1))]
