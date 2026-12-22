"""Audit B, batch F3 "model money" (12 Dec 2026): each finding's planted case is a test here.

AUD-B-06  the paper clock carried a position's last close forward over sessions with no bar for it; now MISSING.
AUD-B-08  an out-of-date cost constant cancelled the MODEL's exits; exits now always fill (cost marked OUT_OF_DATE),
          only a BUY is cancelled.
AUD-B-09  fy_tax / is_long_term ignored the expiry of the tax constants they used; now flagged and shown.
Synthetic bars only. Out-of-date constants are made by moving an END date in a test copy of the frozen config
(AUD-B-01); no rate or value is ever changed or invented."""
from __future__ import annotations

import copy

import pytest

import costs_tax
import frozen_config as frozen
from costs_tax import fy_tax, is_long_term, is_long_term_info
from decision import ledger as led
from decision import paper_clock, rules

COSTS = frozen.costs()
HOL = frozen.holidays()


class FakeStore:
    def __init__(self, series):            # {sym: [(date, open, close), ...]}
        self.s = {k: [{"date": d, "open": o, "close": c, "adj_factor": 1.0} for d, o, c in v] for k, v in series.items()}

    def adj(self, sym):
        return self.s.get(sym, [])

    def raw(self, sym):
        return self.s.get(sym, [])


def in_force(entries, day):
    return max((e for e in entries if e["effective_from"] <= day), key=lambda e: e["effective_from"])


def ended(section: str, key: str, end: str, day: str) -> dict:
    """A copy of the frozen costs whose entry in force on `day` for section/key ends on `end` (test only)."""
    c = copy.deepcopy(COSTS)
    e = in_force(c[section][key], day)
    e.pop("review_by", None)
    e["valid_until"] = end
    return c


# ---------------------------------------------------------------- AUD-B-06: no bar = MISSING, not the last close
def test_auditor_case_paper_clock_marks_missing_without_a_bar():
    """Auditor: bought 2026-12-14 at 100, no bar on 12-15 / 12-16, close 75 on 12-17 -> marks were
    100000, 100000, 100000, 75000. Now 100000, MISSING, MISSING, 75000."""
    ps = FakeStore({"AAA": [("2026-12-14", 100.0, 100.0), ("2026-12-17", 75.0, 75.0)]})
    events = [{"event": "FILL", "order_id": "o1", "symbol": "AAA", "side": "BUY", "date": "2026-12-14",
               "raw_open": 100.0, "adj_open": 100.0, "value_inr": 100_000.0, "cost_inr": 0.0, "fraction": 1.0}]
    nav_at = paper_clock.default_nav_at(events, ps, 100_000.0)
    assert [nav_at(d) for d in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17")] == \
        [100_000.0, None, None, 75_000.0]


def test_paper_clock_cash_only_and_before_the_fill_is_still_valued():
    ps = FakeStore({"AAA": [("2026-12-14", 100.0, 100.0)]})
    events = [{"event": "FILL", "order_id": "o1", "symbol": "AAA", "side": "BUY", "date": "2026-12-14",
               "raw_open": 100.0, "adj_open": 100.0, "value_inr": 50_000.0, "cost_inr": 0.0, "fraction": 1.0}]
    nav_at = paper_clock.default_nav_at(events, ps, 100_000.0)
    assert nav_at("2026-12-11") == 100_000.0          # nothing held yet: cash is a priced value
    assert nav_at("2026-12-14") == 100_000.0


def test_paper_clock_build_uses_the_fresh_rule():
    src = (frozen.FROZEN.parents[2] / "decision" / "paper_clock.py").read_text(encoding="utf-8")
    assert "default_nav_at(events or []" in src and 'not m.get("fresh")' in src


# ---------------------------------------------------------------- AUD-B-08: exits fill, buys cancel
S3, S2, S1 = "2026-12-02", "2026-12-03", "2026-12-04"
STALE = ended("trading_costs_equity_delivery_nse", "brokerage_rate", "2026-11-30", S1)


def fill_case(costs, side="SELL", fraction=1.0):
    ps = FakeStore({"OLD": [(S3, 100.0, 100.0), (S2, 100.0, 100.0), (S1, 120.0, 125.0)],
                    "NEW": [(S2, 50.0, 50.0), (S1, 55.0, 56.0)]})
    evs = [{"event": "FILL", "order_id": "o0", "symbol": "OLD", "side": "BUY", "date": S3, "raw_open": 100.0,
            "adj_open": 100.0, "value_inr": 50_000.0, "cost_inr": 0.0, "fraction": 1.0},
           {"event": "ORDER", "order_id": "o1", "side": side, "symbol": "OLD", "signal_date": S2,
            "execute_date": S1, "fraction": fraction},
           {"event": "ORDER", "order_id": "o2", "side": "BUY", "symbol": "NEW", "signal_date": S2,
            "execute_date": S1, "value_inr": 20_000.0, "fraction": 1.0}]
    return evs, rules.process_fills(evs, ps, S1, HOL, start_value=100_000.0, liq_rank={}, costs=costs)


@pytest.mark.parametrize("side,fraction", [("SELL", 1.0), ("TRIM", 0.5)])
def test_auditor_case_exit_fills_when_a_cost_constant_is_out_of_date(side, fraction):
    evs, out = fill_case(STALE, side, fraction)
    by = {e["order_id"]: e for e in out}
    ex = by["o1"]
    assert ex["event"] == "FILL" and ex["value_inr"] == round(50_000.0 * fraction * 120 / 100, 2)
    assert ex["cost_status"] == "OUT_OF_DATE" and "brokerage_rate since 2026-11-30" in ex["cost_note"]
    assert "exit filled" in ex["cost_note"] and ex["cost_inr"] > 0
    assert by["o2"]["event"] == "CANCEL" and by["o2"]["reason"].startswith("CONSTANT_OUT_OF_DATE")
    st = led.replay(evs + out, 100_000.0)
    if side == "SELL":
        assert "OLD" not in st["positions"]
    else:
        assert st["positions"]["OLD"]["fraction"] == pytest.approx(0.5)


def test_with_constants_in_force_nothing_is_marked():
    _, out = fill_case(COSTS)
    assert all("cost_status" not in e for e in out) and [e["event"] for e in out] == ["FILL", "FILL"]


def test_an_out_of_date_exit_fill_goes_into_the_ledger(tmp_path):
    evs, out = fill_case(STALE)
    lg = led.Ledger(tmp_path)
    lg.append(evs)
    lg.append(out)
    again = led.Ledger(tmp_path)
    assert any(e.get("cost_status") == "OUT_OF_DATE" for e in again.events)


# ---------------------------------------------------------------- AUD-B-09: tax helpers show out-of-date constants
CG = "capital_gains_listed_equity_and_equity_mf"


def test_is_long_term_flags_an_out_of_date_holding_period():
    lt, flags = is_long_term_info("2025-01-02", "2026-12-10", COSTS)
    assert lt is True and flags == []
    c = ended(CG, "long_term_if_held_more_than_months", "2026-12-01", "2026-12-10")
    lt, flags = is_long_term_info("2025-01-02", "2026-12-10", c)
    assert lt is True and flags == ["EXPIRED_RATE:long_term_if_held_more_than_months:2026-12-01"]
    assert is_long_term("2025-01-02", "2026-12-10", c) is True        # the bool helper is unchanged


def test_fy_tax_flags_out_of_date_rates():
    rows = [{"buy_date": "2026-06-01", "sell_date": "2026-12-10", "gain_inr": 10_000.0}]
    ok = fy_tax(rows, constants=COSTS)
    assert ok["out_of_date"] is False and not [f for f in ok["flags"] if f.startswith("EXPIRED_RATE")]
    c = ended(CG, "stcg_rate", "2026-12-01", "2026-12-10")
    late = fy_tax(rows, constants=c)
    assert late["out_of_date"] is True and "EXPIRED_RATE:stcg_rate:2026-12-01" in late["flags"]
    assert late["tax_inr"] == ok["tax_inr"]              # the value itself is never changed, only flagged


def test_term_carries_the_flag_and_the_ltcg_delay_is_not_applied_on_it():
    c = ended(CG, "long_term_if_held_more_than_months", "2026-12-01", "2026-12-10")
    t = rules._term("2026-01-02", "2026-12-10", c)
    assert t["out_of_date"] == ["EXPIRED_RATE:long_term_if_held_more_than_months:2026-12-01"]
    assert rules._term("2026-01-02", "2026-12-10", COSTS)["out_of_date"] == []
    src = (frozen.FROZEN.parents[2] / "decision" / "rules.py").read_text(encoding="utf-8")
    assert 'not term["out_of_date"]' in src


# ---------------------------------------------------------------- G062 (MB-2): every backtest caller carries the flag
def test_backtest_carries_expired_tax_flag(tmp_path):
    """Frozen constants whose STCG rate ends 2026-03-31 and a sale on 2026-06-01: the backtest report (and the algo
    backtest) list EXPIRED_RATE:stcg_rate:2026-03-31 instead of dropping the tax helper's flag."""
    import backtest as bt
    from tests import backtest_fixtures as fx
    from tests.test_backtest import make_engine, settings
    c = ended(CG, "stcg_rate", "2026-03-31", "2026-06-01")
    eng, info = make_engine(tmp_path, n_syms=12, start="2025-01-01", n_sessions=420)
    # 03-1: the slab-tax row needs Jay's income-tax setting, which is newer than the frozen constants
    c["investor_income_tax_assumption"] = costs_tax.load_constants()["investor_income_tax_assumption"]
    eng.costs = fx.costs_without_tbill_history(c)
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    res = eng.simulate(settings(regime="off"), pay_tax=True)
    assert any(t["trade_date"] > "2026-03-31" for t in res["trades"] if t["side"] == "sell")
    assert "EXPIRED_RATE:stcg_rate:2026-03-31" in res["rate_flags"]
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "EXPIRED_RATE:stcg_rate:2026-03-31" in rep["flags"]
    fresh, _ = make_engine(tmp_path, name="fresh", n_syms=12, start="2025-01-01", n_sessions=420)
    fresh.set_window(fresh.weekly_days[55], info["sessions"][-1])
    assert not [f for f in fresh.simulate(settings(regime="off"))["rate_flags"] if f.startswith("EXPIRED_RATE:stcg")]


def test_algo_backtest_carries_expired_tax_flag():
    src = (frozen.FROZEN.parents[2] / "algo" / "algo_backtest.py").read_text(encoding="utf-8")
    assert 'res["flags"]' in src and "EXPIRED_RATE" in src
