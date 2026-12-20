"""Order-ticket quantity for an algo BUY signal (fixed-fractional sizing, engine/config/algo.json sizing).

    by_risk   = floor(capital x risk_pct / 100 / risk_per_share)
    by_weight = floor(capital x max_weight_pct / 100 / price)
    quantity  = min(by_risk, by_weight)
Whole shares, rounded DOWN (never more risk than stated). The browser (website/assets/wealth_core.js algoQuantity)
does the same arithmetic on Jay's private capital; both must pass website/data/test_vectors.json algo_sizing.
latest.json never carries a quantity. Invalid input -> None (no guess).
"""
from __future__ import annotations

import math

EPS = 1e-9


def _pos(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def quantity(capital, risk_pct, risk_per_share, max_weight_pct, price) -> dict | None:
    if not all(_pos(v) for v in (capital, risk_pct, risk_per_share, max_weight_pct, price)):
        return None
    by_risk = math.floor(capital * risk_pct / 100.0 / risk_per_share + EPS)
    by_weight = math.floor(capital * max_weight_pct / 100.0 / price + EPS)
    q = min(by_risk, by_weight)
    return {"quantity": q, "by_risk": by_risk, "by_weight": by_weight, "capped": by_weight < by_risk,
            "risk_inr": round(q * risk_per_share, 2), "value_inr": round(q * price, 2)}
