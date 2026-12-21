"""MB-1 (G174, TR-1 note): ONE minimum order size for the live rules / paper ledger and the backtest.

An order (a BUY fill or a TRIM) smaller than the larger of one share at the price used and
engine/config/model.json `min_order_value_inr` is not placed: a BUY's cash stays cash (the fill is cancelled with the
reason), a TRIM becomes a WATCH row in the live rules and no order in the backtest. A SELL (stop-loss, red flag, rank
exit) always sells the whole position, whatever its size - an exit is never blocked by this rule.
Both engine/decision/rules.py and engine/backtest.py call `too_small` with `min_order_inr()`, so the two engines
cannot drift (mirror test engine/tests/test_mb1_min_order.py).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parents[1] / "config" / "model.json"


def min_order_inr(model: dict | None = None) -> float:
    """model.json min_order_value_inr.value (rupees). A missing or bad setting raises: never a silent 0."""
    m = model if model is not None else json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    v = (m.get("min_order_value_inr") or {}).get("value")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise ValueError("model.json min_order_value_inr.value must be a number >= 0")
    return float(v)


def too_small(value_inr: float, one_share_inr: float | None, min_inr: float) -> str | None:
    """-> the reason an order of `value_inr` is not placed, or None. One share = the price the order is valued at
    (the close for a trim, the fill price for a buy); None / 0 = not known (only the rupee minimum applies)."""
    if one_share_inr and value_inr < one_share_inr:
        return f"Rs {value_inr:,.2f} is less than one share (Rs {one_share_inr:,.2f})"
    if value_inr < min_inr:
        return f"Rs {value_inr:,.2f} is below the minimum order of Rs {min_inr:,.0f} (model.json min_order_value_inr, G174)"
    return None


def position_limits(sell_rules: dict | None = None) -> tuple[int, int]:
    """(positions, positions per NSE sector) of the model portfolio (D21; model.json sell_rules: 20, and 25% / 5% = 5)."""
    sr = sell_rules if sell_rules is not None else \
        json.loads(MODEL_PATH.read_text(encoding="utf-8"))["sell_rules"]
    return int(sr["positions"]), int(sr["sector_cap_pct"] // sr["position_weight_pct"])
