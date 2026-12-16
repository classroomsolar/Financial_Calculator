"""RN-2 (G147, Jay's addition S4, D85): the D44-style family 6 trend filter on monthly closes (research only).

Known answers on hand-made monthly series (never market data)."""
from __future__ import annotations

from research import trend_filter as tf


def test_near_high_known_answer():
    closes = [100.0] * 9 + [120.0, 112.0]            # highest monthly close 120; 112 is 6.67% below it
    assert tf.trend_state(closes, near_pct=0.10) == "NEAR_HIGH"
    assert tf.trend_state(closes, near_pct=0.05) == "NEUTRAL"
    # exactly on the boundary counts as near (close >= (1 - near_pct) x highest)
    rising = [60.0, 70.0, 80.0, 90.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 90.0]
    assert tf.trend_state(rising, near_pct=0.10) == "NEAR_HIGH"


def test_falling_average_is_long_downtrend():
    closes = [200.0 - 10 * i for i in range(12)]      # 200, 190, ... 90: close below a falling 10-month average
    assert tf.trend_state(closes, near_pct=0.10) == "LONG_DOWNTREND"
    # below the average but the average is rising -> not a long downtrend
    up = [100.0 + 10 * i for i in range(11)] + [140.0]
    assert tf.trend_state(up, near_pct=0.05) == "NEUTRAL"


def test_short_history_never_guessed():
    assert tf.trend_state([100.0] * 10, near_pct=0.10) == "SHORT_HISTORY"   # needs avg_months + 1 closes
    assert tf.trend_state([], near_pct=0.10) == "SHORT_HISTORY"
    assert tf.trend_state([100.0, None, 90.0] + [100.0] * 9, near_pct=0.10) == "SHORT_HISTORY"


def test_monthly_closes_last_close_of_each_month_up_to_day():
    dates = ["2025-01-30", "2025-01-31", "2025-02-27", "2025-02-28", "2025-03-03", "2025-03-04"]
    closes = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert tf.monthly_closes(dates, closes, "2025-03-03") == [2.0, 4.0, 5.0]   # the running month = its latest close
    assert tf.monthly_closes(dates, closes, "2025-02-27") == [2.0, 3.0]
    assert tf.LABEL.startswith("5-year high (store limit)")
