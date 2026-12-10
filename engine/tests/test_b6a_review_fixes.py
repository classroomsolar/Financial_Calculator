"""Batch 6A (plan v2, PROJECT_MASTER section 7.2.2): the review fixes. SYNTHETIC data only.

  6A.1  STT out of the capital-gains basis and the sale deductions (Python + JS vectors); every tax / fee constant
        of engine/config/costs_tax.json carries a source and a date.
  (the later steps add their own tests below)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

import costs_tax

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
VEC = json.loads((REPO / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ============================================================================ 6A.1 STT
def test_trade_cost_splits_stt_from_the_tax_deductible_charges():
    b = costs_tax.trade_cost("buy", 100000, "2026-03-02", include_slippage=False)
    assert b["stt_inr"] == pytest.approx(100.0)
    assert b["tax_deductible_inr"] == pytest.approx(b["total_inr"] - 100.0, abs=1e-4)
    assert b["total_inr"] == pytest.approx(118.7406, abs=1e-4)       # the cash cost still includes STT
    s = costs_tax.trade_cost("sell", 110000, "2026-12-04")
    assert s["stt_inr"] == pytest.approx(110.0) and s["parts_inr"]["stt"] == pytest.approx(110.0)
    assert s["tax_deductible_inr"] == pytest.approx(s["total_inr"] - 110.0, abs=1e-4)


@pytest.mark.parametrize("v", VEC["taxable_gain"], ids=lambda v: v["id"])
def test_taxable_gain_vectors_keep_stt_out(v):
    sc = costs_tax.trade_cost("sell", v["sell"]["value"], v["sell"]["on"], include_slippage=v["sell"]["include_slippage"],
                              liquidity_bucket=v["sell"]["bucket"])
    bc = costs_tax.trade_cost("buy", v["buy"]["value"], v["buy"]["on"], include_slippage=v["buy"]["include_slippage"],
                              liquidity_bucket=v["buy"]["bucket"])
    g = costs_tax.taxable_gain(v["sell"]["value"], sc, v["purchase_value"], bc, v["share"])
    assert g == pytest.approx(v["expect"]["taxable_gain"], abs=1e-3)
    # the gain with STT inside the basis and the deductions is lower by exactly the STT of both legs
    assert g - v["expect"]["gain_if_stt_were_deducted"] == pytest.approx(sc["stt_inr"] + v["share"] * bc["stt_inr"],
                                                                         abs=1e-3)


@pytest.mark.parametrize("v", VEC["trade_cost"])
def test_trade_cost_vectors_carry_the_stt_split(v):
    r = costs_tax.trade_cost(v["side"], v["value"], v["on"], liquidity_bucket=v["bucket"],
                             include_slippage=v["include_slippage"])
    assert r["stt_inr"] == pytest.approx(v["expected_stt_inr"], abs=1e-4)
    assert r["tax_deductible_inr"] == pytest.approx(v["expected_tax_deductible_inr"], abs=1e-4)


def test_backtest_realised_gain_excludes_stt_but_cash_pays_it(tmp_path):
    """engine/backtest.py: the realised gain fy_tax sees = sale value - sell charges without STT - share of the buy
    (value + buy charges without STT). Before 6A.1 the basis and the deduction both carried STT."""
    from tests.test_backtest import make_engine, settings
    eng, info = make_engine(tmp_path, n_sessions=700, start="2023-01-02")
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    res = eng.simulate(settings(regime="off"))
    buys = {(t["symbol"], t["trade_date"]): t for t in res["trades"] if t["side"] == "buy"}
    sells = [t for t in res["trades"] if t["side"] == "sell"]
    assert sells
    for t in sells:
        b = buys[(t["symbol"], t["buy_date"])]
        bc = costs_tax.trade_cost("buy", b["value_inr"], b["trade_date"], liquidity_bucket=b["liquidity_bucket"],
                                  constants=COSTS)
        sc = costs_tax.trade_cost("sell", t["value_inr"], t["trade_date"], liquidity_bucket=t["liquidity_bucket"],
                                  constants=COSTS)
        share = t["quantity"] / b["quantity"]
        want = costs_tax.taxable_gain(t["value_inr"], sc, b["value_inr"], bc, share)
        assert t["realised_gain_inr"] == pytest.approx(want, abs=0.05), t
        with_stt = t["value_inr"] - sc["total_inr"] - share * (b["value_inr"] + bc["total_inr"])
        assert t["realised_gain_inr"] - with_stt == pytest.approx(sc["stt_inr"] + share * bc["stt_inr"], abs=0.05)
        assert abs(t["cost_inr"] - sc["total_inr"]) <= 0.01          # the cash cost still includes STT


def test_algo_backtest_tax_gain_excludes_stt(tmp_path):
    """engine/algo/algo_backtest.py: tax uses the gain without STT; the trade's net P&L (cash) still pays it."""
    from algo import algo_backtest as ab
    from algo.signals import SignalEngine
    from tests import backtest_fixtures as bf
    info = bf.write_store(tmp_path / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    bcfg = json.loads((ENGINE / "config" / "backtest.json").read_text(encoding="utf-8"))
    cfg = ab.load_cfg()
    data = ab.AlgoData.from_store(tmp_path / "a", sectors=sectors, fixed_universe=syms, model=model, bcfg=bcfg,
                                  bench=None)
    eng = SignalEngine(data, cfg)
    days = data.calendar[260:]
    st = next(s for s in cfg["strategies"] if s["id"] == "ma_cross_20_50")
    sigs = {}
    for day in days:
        for h in eng.signals_on(day):
            if h["strategy"] == st["id"]:
                sigs.setdefault(day, []).append(h)
    kw = dict(variant="next_open", capital=1_000_000.0, sizing=cfg["sizing"], costs=COSTS, max_wait=5, regime=None)
    post = ab.simulate(eng, st, days, sigs, pay_tax=True, **kw)
    assert post["trades"]
    for t in post["trades"]:
        # tax_gain_inr = the gain fy_tax sees; it is above the cash P&L by the STT of both legs (> 0)
        assert t["tax_gain_inr"] > t["net_pnl_inr"]
        assert t["tax_gain_inr"] - t["net_pnl_inr"] < 0.0021 * (t["basis_inr"] + abs(t["net_pnl_inr"])) + 1
    # tax paid per FY = fy_tax on exactly those gains (carry-forward chained)
    st_cf = lt_cf = 0.0
    for fy in sorted(post["tax_by_fy"]):
        rows = [{"buy_date": t["entry_date"], "sell_date": t["exit_date"], "gain_inr": t["tax_gain_inr"]}
                for t in post["trades"] if costs_tax.financial_year(t["exit_date"]) == fy]
        exp = costs_tax.fy_tax(rows, carried_stcl=st_cf, carried_ltcl=lt_cf, constants=COSTS)
        assert post["tax_by_fy"][fy] == pytest.approx(exp["tax_inr"], abs=0.5)
        st_cf, lt_cf = exp["carry_forward_stcl"], exp["carry_forward_ltcl"]


def test_stt_rule_is_a_dated_sourced_constant_and_cited():
    e = COSTS["capital_gains_listed_equity_and_equity_mf"]["stt_deductible_in_capital_gains"][0]
    assert e["value"] is False and e["source"].startswith("https://www.incometaxindia.gov.in/")
    assert ISO.match(e["effective_from"]) and "s.48" in e["law"]
    assert "to verify" in e["law"]                     # the new-Act section is not cited until verified
    assert "s.48" in costs_tax.STT_TAX_RULE and "to verify" in costs_tax.STT_TAX_RULE


def _constants(node, path=""):
    """Every dated constant entry (a dict with a 'value') of costs_tax.json, with its path."""
    if isinstance(node, list):
        for i, x in enumerate(node):
            yield from _constants(x, f"{path}[{i}]")
    elif isinstance(node, dict):
        if "value" in node:
            yield path, node
            return
        for k, v in node.items():
            if not k.startswith("_"):
                yield from _constants(v, f"{path}.{k}")


def test_every_tax_and_fee_constant_carries_a_source_and_a_date():
    found = list(_constants(COSTS))
    assert len(found) >= 20
    bad = [p for p, e in found if not (isinstance(e.get("source"), str) and e["source"].strip()
                                       and isinstance(e.get("effective_from"), str) and ISO.match(e["effective_from"]))]
    assert bad == [], bad
    # a section without per-entry dates (the 1961 -> 2025 section map) carries a source, a status and the file's
    # review date
    sm = COSTS["section_map_1961_to_2025"]
    assert sm.get("_source") and sm.get("_status") and ISO.match(COSTS["_reviewed_on"])
    # every trading-cost and capital-gains key is a list of dated entries (none typed as a bare number)
    for sec in ("trading_costs_equity_delivery_nse", "capital_gains_listed_equity_and_equity_mf", "other_instruments"):
        for k, v in COSTS[sec].items():
            if not k.startswith("_"):
                assert isinstance(v, list) and v, (sec, k)


def test_the_222_48_round_trip_test_is_unchanged():
    src = (ENGINE / "tests" / "test_research_kit.py").read_text(encoding="utf-8")
    assert "statutory == pytest.approx(222.4812, abs=1e-3)" in src
