"""RN-2 (G147, Jay's addition S4, D85): trend filter on the monthly chart - D44-style research family 6.

trend_state(monthly closes) -> NEAR_HIGH / NEUTRAL / LONG_DOWNTREND / SHORT_HISTORY:
  * LONG_DOWNTREND - the latest monthly close is below its `avg_months`-month simple average AND that average is
    lower than it was one month earlier (a falling average);
  * NEAR_HIGH - otherwise, the latest close is within `near_pct` of the highest monthly close in the series;
  * NEUTRAL - neither;
  * SHORT_HISTORY - fewer than avg_months + 1 closes, or a missing / non-positive close (never guessed).
The store holds about 5 years of bars, so "the high" is the 5-year high (store limit), never the all-time high.
Variant rule (backtest family 6): no new BUY when LONG_DOWNTREND; optional preference for NEAR_HIGH candidates.
Settings are registered in engine/backtest.py FAMILIES before the run and never tuned after (D85); every setting is
a trial in the deflated Sharpe. Research only: the live model is unchanged.
"""
from __future__ import annotations

import bisect
import math

STATES = ("NEAR_HIGH", "NEUTRAL", "LONG_DOWNTREND", "SHORT_HISTORY")
LABEL = "5-year high (store limit), not all-time"


def _ok(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def trend_state(monthly_closes: list, near_pct: float, avg_months: int = 10) -> str:
    v = list(monthly_closes or [])
    if len(v) < avg_months + 1 or not all(_ok(x) for x in v):
        return "SHORT_HISTORY"
    avg_now = sum(v[-avg_months:]) / avg_months
    avg_prev = sum(v[-avg_months - 1:-1]) / avg_months
    if v[-1] < avg_now and avg_now < avg_prev:
        return "LONG_DOWNTREND"
    if v[-1] >= (1.0 - float(near_pct)) * max(v) - 1e-12:
        return "NEAR_HIGH"
    return "NEUTRAL"


def monthly_closes(dates: list, closes: list, day: str) -> list:
    """The last close of every calendar month among bars dated on or before `day` (the running month = its
    latest close, as a monthly chart shows it). dates sorted ascending, closes aligned with them."""
    k = bisect.bisect_right(dates, day)
    out, last_month = [], None
    for d, c in zip(dates[:k], closes[:k]):
        m = d[:7]
        if m == last_month:
            out[-1] = c
        else:
            out.append(c)
            last_month = m
    return out
