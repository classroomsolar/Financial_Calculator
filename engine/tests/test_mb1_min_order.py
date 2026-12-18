"""MB-1 (G174): one minimum order size for the live rules / paper ledger and the backtest (mirror tests)."""
import json
import math
from pathlib import Path

import pytest

import backtest as bt
from decision import order_size
from decision import rules
from decision_helpers import COSTS, HOLIDAYS, MODEL
from test_backtest import _decide, _held, _rows, settings
from test_decision_rules import ASOF, S, FakeStore, ctx

MIN = order_size.min_order_inr()


def test_one_setting_read_by_both_engines():
    model = json.loads((Path(bt.ENGINE) / "config" / "model.json").read_text(encoding="utf-8"))
    assert MIN == model["min_order_value_inr"]["value"] == 1000
    assert bt.default_settings(model)["min_order_inr"] == MIN
    src = (Path(bt.ENGINE) / "backtest.py").read_text(encoding="utf-8")
    assert src.count("too_small(") == 2                       # the buy fill and the trim, one helper
    with pytest.raises(ValueError):
        order_size.min_order_inr({"min_order_value_inr": {"value": None}})    # never a silent 0


def test_too_small_rules():
    assert order_size.too_small(0.41, 120.0, 1000) and "one share" in order_size.too_small(0.41, 120.0, 1000)
    assert "minimum order" in order_size.too_small(500.0, 120.0, 1000)
    assert order_size.too_small(1000.0, 120.0, 1000) is None
    assert "one share" in order_size.too_small(1500.0, 2000.0, 1000)
    assert order_size.too_small(500.0, None, 0) is None


def test_live_leftover_cash_buy_is_not_placed_and_the_cash_stays():
    """RN-2's PRAJIND case: Rs 0.41 of cash left -> the paper ledger cancels the buy (before G174 it bought it)."""
    ps = FakeStore({"NEW": [(S[-2], 50.0, 50.0), (S[-1], 55.0, 56.0)]})
    start = 100_000.0
    evs = [{"event": "FILL", "order_id": "o0", "symbol": "OLD", "side": "BUY", "date": S[-3], "raw_open": 100.0,
            "adj_open": 100.0, "value_inr": start - 0.41, "cost_inr": 0.0, "fraction": 1.0},
           {"event": "ORDER", "order_id": "o2", "side": "BUY", "symbol": "NEW", "signal_date": S[-2],
            "execute_date": S[-1], "value_inr": 5_000.0, "fraction": 1.0}]
    f = rules.process_fills(evs, ps, ASOF, HOLIDAYS, start_value=start, liq_rank={}, costs=COSTS)
    assert f[0]["event"] == "CANCEL" and "below the minimum order" in f[0]["reason"]
    ok = rules.process_fills(evs, ps, ASOF, HOLIDAYS, start_value=start + 5_000, liq_rank={}, costs=COSTS)
    assert ok[0]["event"] == "FILL"


def test_live_and_backtest_trim_under_the_minimum_is_no_order():
    """A trim worth more than one share but under Rs 1,000: WATCH (live) and no order (backtest); a larger one trims."""
    total = 1_000_000.0
    # weight 10.05%: trim back to 10% = Rs 500 of a Rs 100,500 holding, one share Rs 100
    small_val, big_val = 100_500.0, 150_000.0
    out = _decide({"W": _held(value=small_val)}, _rows({"W": 1}), settings(), total=total)
    assert [o for o in out if o["kind"] == "trim"] == []
    assert [o["kind"] for o in _decide({"W": _held(value=big_val)}, _rows({"W": 1}), settings(), total=total)] == ["trim"]
    # live: same holding through rules.decide (cash fills the rest of the model portfolio)
    sym, close = "W", 100.0
    series = [(d, close, close) for d in S[-30:]]
    pos = {"entry_date": S[-30], "invested_inr": small_val, "fraction": 1.0, "order_id": "x", "raw_open": None,
           "sector": None}
    acts, orders = rules.decide(ctx(ps=FakeStore({sym: series}), weekly=False,
                                    state={"cash": total - small_val, "positions": {sym: pos}, "pending": []}))
    a = {x["symbol"]: x for x in acts}.get(sym)
    assert a is not None and a["action"] == "WATCH" and "minimum order" in json.dumps(a)
    assert not [o for o in orders if o.get("symbol") == sym]
    pos["invested_inr"] = big_val
    acts, orders = rules.decide(ctx(ps=FakeStore({sym: series}), weekly=False,
                                    state={"cash": total - big_val, "positions": {sym: pos}, "pending": []}))
    assert {x["symbol"]: x for x in acts}[sym]["action"] == "TRIM"
    assert math.isclose([o for o in orders if o["symbol"] == sym][0]["fraction"], 1 - 10 / 15, rel_tol=1e-4)
