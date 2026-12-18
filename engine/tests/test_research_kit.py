"""Research round 4 tools (engine/research/, PROJECT_MASTER 7.2 steps 6.0, 6.10, 7.1-7.2): known-answer tests.
SYNTHETIC inputs only (never market evidence)."""
import math
import random
import statistics
from datetime import date, timedelta

import pytest

import costs_tax
from research import evidence as ev, nse_momentum as nm


# ------------------------------------------------------------------ evidence
def test_t_stat_known_answer():
    assert ev.t_stat([1, 2, 3, 4, 5]) == pytest.approx(3 / (statistics.stdev([1, 2, 3, 4, 5]) / math.sqrt(5)))
    assert ev.t_stat([1, 2, 3, 4, 5]) == pytest.approx(4.242640687, rel=1e-9)


def test_psr_half_when_sr_equals_benchmark():
    assert ev.probabilistic_sharpe(0.2, 100, 0, 3, 0.2) == pytest.approx(0.5)


def test_psr_matches_min_track_record_length():
    sr, sk, ku = 0.15, -0.5, 5.0
    n = ev.min_track_record_length(sr, sk, ku, 0.0, 0.95)
    assert ev.probabilistic_sharpe(sr, n, sk, ku, 0.0) == pytest.approx(0.95, abs=1e-9)


def test_min_trl_infinite_without_edge():
    assert ev.min_track_record_length(0.0) == math.inf


def test_expected_max_sharpe_single_trial_zero():
    assert ev.expected_max_sharpe(1, 0.01) == 0.0


def test_expected_max_sharpe_close_to_monte_carlo():
    rng = random.Random(7)
    n, sd = 71, 0.05  # 54 settings + 17 strategies
    sims = [max(rng.gauss(0, sd) for _ in range(n)) for _ in range(4000)]
    assert ev.expected_max_sharpe(n, sd * sd) == pytest.approx(statistics.fmean(sims), rel=0.04)


def test_dsr_of_noise_is_low_and_of_strong_edge_is_high():
    rng = random.Random(1)
    noise = [rng.gauss(0, 0.02) for _ in range(520)]
    strong = [rng.gauss(0.006, 0.02) for _ in range(520)]  # weekly SR 0.3, ~4 standard errors above SR0
    assert ev.deflated_sharpe(noise, 71, 0.05 ** 2)["dsr"] < 0.5
    assert ev.deflated_sharpe(strong, 71, 0.05 ** 2)["dsr"] > 0.95


def test_placebo_percentile_ties_half():
    assert ev.placebo_percentile(1.0, [1.0] * 10) == 50.0
    assert ev.placebo_percentile(2.0, [0, 1, 3, 4]) == 50.0
    assert ev.placebo_percentile(5.0, [0, 1, 3, 4]) == 100.0


def test_bootstrap_constant_series_degenerate_and_seeded():
    r = ev.block_bootstrap_ci([0.001] * 52, 52)
    assert r["lo"] == pytest.approx(0.052) and r["hi"] == pytest.approx(0.052)
    rng = random.Random(3)
    xs = [rng.gauss(0.001, 0.02) for _ in range(200)]
    assert ev.block_bootstrap_ci(xs, 52) == ev.block_bootstrap_ci(xs, 52)
    a = ev.block_bootstrap_ci(xs, 52)
    assert a["lo"] < a["mean_annual"] < a["hi"]


def test_per_year_table_and_years_add_up():
    rows = [("2022-01-07", 0.01), ("2022-06-03", -0.02), ("2023-03-03", 0.03), ("2024-05-05", 0.01)]
    t = ev.per_year_table(rows)
    assert [r["year"] for r in t["rows"]] == [2022, 2023, 2024]
    assert t["rows"][0]["excess"] == pytest.approx(1.01 * 0.98 - 1)
    assert sum(r["periods"] for r in t["rows"]) == 4
    # Audit A (AUD-A-10): each of these years has fewer than 12 months -> shown as partial, not counted as a year
    assert t["partial_years"] == [2022, 2023, 2024] and t["full_years"] == 0
    assert t["years_beaten"] == 0 and t["years_beaten_share"] == 0.0
    assert t["years_beaten_including_partial"] == 2


def test_evaluate_short_history_is_insufficient():
    rng = random.Random(5)
    start = date(2022, 12, 30)
    xs = [rng.gauss(0.002, 0.02) for _ in range(207)]  # 3.98 years of weeks, like the live test
    dated = [(start + timedelta(weeks=i), x) for i, x in enumerate(xs)]
    placebo = [rng.gauss(0, 0.05) for _ in range(1000)]
    r = ev.evaluate(xs, dated, 52, 71, 0.05 ** 2, placebo)
    assert r["label"] == "Insufficient history"
    assert r["tests"]["length"] is False
    # 6A.6 (C1 #7): no "x 0.42" haircut; the range shown is the 90% block-bootstrap range of the yearly excess
    assert "expected_live_edge" not in r and "publication_keep" not in r["bar"] and not hasattr(ev, "expected_live_edge")
    assert r["bootstrap_range_yearly_excess"] == {"lo": r["bootstrap"]["lo"], "hi": r["bootstrap"]["hi"], "level": 0.90}
    assert "0.42" not in (ev.__file__ and open(ev.__file__, encoding="utf-8").read())


def test_evaluate_strong_long_history_is_actionable():
    rng = random.Random(11)
    start = date(2012, 1, 6)
    xs = [rng.gauss(0.004, 0.015) for _ in range(52 * 12)]
    dated = [(start + timedelta(weeks=i), x) for i, x in enumerate(xs)]
    placebo = [rng.gauss(0, 0.03) for _ in range(1000)]
    r = ev.evaluate(xs, dated, 52, 71, 0.05 ** 2, placebo)
    assert r["label"] == "Actionable (passed evidence bar)", r["tests"]


def test_evaluate_noise_long_history_is_information_only():
    rng = random.Random(12)
    start = date(2012, 1, 6)
    xs = [rng.gauss(0.0, 0.02) for _ in range(52 * 12)]
    dated = [(start + timedelta(weeks=i), x) for i, x in enumerate(xs)]
    placebo = [rng.gauss(0, 0.03) for _ in range(1000)]
    assert ev.evaluate(xs, dated, 52, 71, 0.05 ** 2, placebo)["label"] == "Information only"


# ------------------------------------------------------------------ NSE momentum
def test_normalise_formula():
    assert nm.normalise(0) == 1.0
    assert nm.normalise(1) == 2.0
    assert nm.normalise(-1) == 0.5
    assert nm.normalise(-3) == 0.25


def _series(start_price, daily_growth, days=420, start=date(2025, 1, 1), wobble=0.01, seed=0):
    rng = random.Random(seed)
    out, p, d = [], start_price, start
    while len(out) < days:
        if d.weekday() < 5:
            p *= math.exp(daily_growth + rng.gauss(0, wobble))
            out.append((d, p))
        d += timedelta(days=1)
    return out


def test_momentum_inputs_use_month_end_without_skip():
    s = _series(100, 0.001, days=420)
    inp, why = nm.momentum_inputs(s, 2026, 6)
    assert why is None
    me = nm.month_end_closes(s)
    m = 2026 * 12 + 5
    assert inp["asof"] == me[m - 1][0].isoformat()        # last trading day of May 2026
    assert inp["r12"] == pytest.approx(me[m - 1][1] / me[m - 13][1] - 1)
    assert inp["r6"] == pytest.approx(me[m - 1][1] / me[m - 7][1] - 1)
    assert inp["sigma"] > 0


def test_momentum_inputs_reports_short_history():
    s = _series(100, 0.001, days=150, start=date(2026, 1, 1))
    inp, why = nm.momentum_inputs(s, 2026, 6)
    assert inp is None and why == "MISSING_MONTH_END"


def test_scores_rank_higher_risk_adjusted_return_first():
    inputs = {"A": {"r12": 0.40, "r6": 0.20, "sigma": 0.20},
              "B": {"r12": 0.40, "r6": 0.20, "sigma": 0.40},   # same return, double risk
              "C": {"r12": -0.10, "r6": -0.05, "sigma": 0.25}}
    sc = nm.scores(inputs)
    assert [s for s, _ in sorted(sc.items(), key=lambda kv: kv[1]["rank"])] == ["A", "B", "C"]
    assert sum(v["z12"] for v in sc.values()) == pytest.approx(0.0, abs=1e-12)
    assert all(v["score"] > 0 for v in sc.values())


def test_buffer_rules():
    ranked = {f"S{i:02d}": i for i in range(1, 61)}
    current = {f"S{i:02d}" for i in range(20, 50)}   # present members ranked 20..49
    r = nm.select_with_buffer(ranked, current)
    m = set(r["members"])
    assert len(m) == 30
    assert {f"S{i:02d}" for i in range(1, 16)} <= m             # top 15 always in
    assert not ({f"S{i:02d}" for i in range(46, 50)} & m)      # beyond 45 always out
    assert {f"S{i:02d}" for i in range(20, 35)} <= m           # best-ranked present members kept
    assert "S16" not in m                                      # buffer protects members over S16-S19
    assert set(r["dropped"]) == current - m


def test_buffer_fills_with_best_non_members_when_few_members_survive():
    ranked = {f"S{i:02d}": i for i in range(1, 61)}
    r = nm.select_with_buffer(ranked, {"S50", "S40"})
    assert r["members"] == [f"S{i:02d}" for i in range(1, 30)] + ["S40"]
    assert r["dropped"] == ["S50"]


def test_nse_weights_respect_caps_and_sum_to_one():
    score = {f"S{i}": 1.0 + i / 10 for i in range(30)}
    ff = {f"S{i}": (100 if i == 0 else 10) for i in range(30)}
    w = nm.nse_weights(score, ff)
    assert sum(w.values()) == pytest.approx(1.0)
    tot = sum(ff.values())
    for s in w:
        assert w[s] <= min(0.05, 5 * ff[s] / tot) + 1e-12


def test_nearness_and_circuit_share():
    d0 = date(2026, 1, 1)
    rows = [(d0 + timedelta(days=i), 100 + i, 100 + i) for i in range(252)]
    assert nm.nearness_to_52w_high(rows) == pytest.approx(1.0)
    rows[-1] = (rows[-1][0], 351, 315.9)
    assert nm.nearness_to_52w_high(rows) == pytest.approx(315.9 / 351)
    ohlc = [(d0, 100, 100, 100, 100), (d0 + timedelta(days=1), 105, 105, 105, 105),
            (d0 + timedelta(days=2), 104, 106, 103, 104)]
    assert nm.circuit_hit_share(ohlc) == pytest.approx(0.5)


# ------------------------------------------------------------------ cost check (step 6.7, research claim "about 0.22%")
def test_one_lakh_round_trip_statutory_cost_matches_research():
    """Rs 1,00,000 bought and sold in June 2026 (rates of config/costs_tax.json, no slippage, no DP):
    STT 200 + stamp 15 + exchange 6.14 (FA73061: Rs 307 per crore each side) + SEBI 0.20 + GST 1.1412."""
    b = costs_tax.trade_cost("buy", 100000, "2026-06-01", include_slippage=False)
    s = costs_tax.trade_cost("sell", 100000, "2026-06-15", include_slippage=False)
    statutory = b["total_inr"] + s["total_inr"] - s["parts_inr"]["dp_charge"]
    assert statutory == pytest.approx(222.4812, abs=1e-3)
    assert b["parts_inr"]["exchange_txn"] + b["parts_inr"]["ipft"] == pytest.approx(3.07)   # MB-1 (G060) split


# ------------------------------------------------------------------ DH-4 (G167): the setup-grade scorecard split
def test_grade_split_says_too_few_below_30():
    from decision import setup_grade as sg
    from research import backtest_evidence as be
    split = {"A+": {"trades": 29, "open": 2, "win_rate": 0.4, "avg_net_return_pct": 1.2, "profit_factor": 1.4,
                    "too_few_trades": True},
             "B": {"trades": 30, "open": 0, "win_rate": 0.3, "avg_net_return_pct": -0.4, "profit_factor": 0.9,
                   "too_few_trades": False},
             "WATCH": {"trades": 61, "open": 0, "win_rate": 0.2, "avg_net_return_pct": -2.0, "profit_factor": 0.6,
                       "too_few_trades": False}}
    blk = be.grade_split_block({"research_rn2": {"grade_replay": {"split": split, "label": "L", "min_trades_per_grade": 30,
                                                                  "adopt_min_closed_trades_per_grade": 60}}})
    assert blk["status"] == "ok"
    assert blk["grades"]["A+"]["evidence"] == "too few trades"
    assert blk["grades"]["B"]["evidence"] == "information only"
    assert blk["grades"]["WATCH"]["evidence"] == "enough trades to propose"
    assert blk["proposal_ready"] is False and "60+" in blk["halving_line"]     # A+ and B both need 60+
    assert be.grade_split_block({})["status"] == "MISSING"
    assert sg.evidence_line({"A+": {"trades": 60}, "B": {"trades": 60}})["proposal_ready"] is True
