"""engine/market_engine.py: the one EMA of the engine."""
import pytest

from market_engine import ema


def test_ema_starts_with_the_simple_average_and_then_follows_the_multiplier():
    assert ema([1, 2, 3], 3) == [None, None, 2.0]
    assert ema([1, 2, 3, 5], 3)[-1] == pytest.approx((5 - 2) * 0.5 + 2)


def test_ema_skips_missing_values_and_refuses_a_zero_length():
    assert ema([1, None, 2, 3, None, 5], 3) == [None, None, None, 2.0, None, pytest.approx(3.5)]
    with pytest.raises(ValueError):
        ema([1, 2], 0)
