"""Standard technical indicators on daily bars (stdlib only). Every function is causal: the value at index i
uses only bars 0..i, so a signal at the close of T never sees T+1 (look-ahead tests in engine/tests/test_algo.py).
A value that cannot be computed yet is None, never 0 or a guess.

Definitions (published sources; hand-worked examples in engine/tests/test_algo.py):
  * SMA(n): arithmetic mean of the last n closes.
  * EMA(n): engine/market_engine.ema - multiplier 2/(n+1), seeded with the SMA of the first n values (the same
    EMA the live 200-EMA gate and the NIFTY 50 regime use).
  * RSI(n): J. Welles Wilder Jr., "New Concepts in Technical Trading Systems" (1978): change d_i = c_i - c_{i-1};
    first average gain/loss = simple mean of the first n gains/losses; then avg = (prev x (n-1) + current) / n
    (Wilder smoothing); RS = avg gain / avg loss; RSI = 100 - 100 / (1 + RS). avg loss 0 -> 100 (both 0 -> 50).
    First value at index n.
  * True range and ATR(n): Wilder (1978): TR_i = max(high_i - low_i, |high_i - close_{i-1}|, |low_i - close_{i-1}|)
    for i >= 1; first ATR at index n = mean(TR_1..TR_n), then Wilder smoothing as for RSI.
  * Bollinger Bands (20, 2): John Bollinger, "Bollinger on Bollinger Bands" (2001): middle = SMA(20), upper/lower =
    middle +/- 2 x the POPULATION standard deviation of the same 20 closes; BandWidth = (upper - lower) / middle.
  * Donchian channel(n): Richard Donchian: highest high / lowest low of the n bars BEFORE today (prior channel,
    so "close above the channel" is a breakout of the previous n days; Turtle rules, Faith 2007 "Way of the Turtle").
  * prior_max / prior_min / prior_mean: the same "previous n bars, today excluded" windows for closes and volume.
"""
from __future__ import annotations

import math
import sys
from collections import deque
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

from market_engine import ema as _ema  # noqa: E402


def sma(v: list, n: int) -> list:
    out, s = [None] * len(v), 0.0
    for i, x in enumerate(v):
        s += x
        if i >= n:
            s -= v[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(v: list, n: int) -> list:
    return _ema(list(v), n)


def _wilder(series_first_index: int, values: list, n: int) -> list:
    """Wilder smoothing of values[series_first_index:]; first output at series_first_index + n - 1."""
    out = [None] * len(values)
    start = series_first_index
    if len(values) - start < n:
        return out
    avg = sum(values[start:start + n]) / n
    out[start + n - 1] = avg
    for i in range(start + n, len(values)):
        avg = (avg * (n - 1) + values[i]) / n
        out[i] = avg
    return out


def rsi(close: list, n: int) -> list:
    if len(close) <= n:
        return [None] * len(close)
    gains = [0.0] + [max(close[i] - close[i - 1], 0.0) for i in range(1, len(close))]
    losses = [0.0] + [max(close[i - 1] - close[i], 0.0) for i in range(1, len(close))]
    ag, al = _wilder(1, gains, n), _wilder(1, losses, n)
    out = [None] * len(close)
    for i in range(len(close)):
        g, lo = ag[i], al[i]
        if g is None or lo is None:
            continue
        if lo == 0:
            out[i] = 50.0 if g == 0 else 100.0
        else:
            out[i] = 100.0 - 100.0 / (1.0 + g / lo)
    return out


def true_range(high: list, low: list, close: list) -> list:
    tr = [None] * len(close)
    for i in range(1, len(close)):
        pc = close[i - 1]
        tr[i] = max(high[i] - low[i], abs(high[i] - pc), abs(low[i] - pc))
    return tr


def atr(high: list, low: list, close: list, n: int) -> list:
    tr = true_range(high, low, close)
    if len(close) <= n:
        return [None] * len(close)
    return _wilder(1, [0.0] + tr[1:], n)


def bollinger(close: list, n: int = 20, k: float = 2.0) -> tuple[list, list, list, list]:
    """-> (middle, upper, lower, bandwidth); population standard deviation (Bollinger 2001)."""
    mid, up, lo, bw = ([None] * len(close) for _ in range(4))
    s = q = 0.0
    for i, x in enumerate(close):
        s += x
        q += x * x
        if i >= n:
            s -= close[i - n]
            q -= close[i - n] ** 2
        if i >= n - 1:
            m = s / n
            sd = math.sqrt(max(q / n - m * m, 0.0))
            mid[i], up[i], lo[i] = m, m + k * sd, m - k * sd
            bw[i] = (2 * k * sd) / m if m else None
    return mid, up, lo, bw


def _prior_extreme(v: list, n: int, better) -> list:
    """Max (better = >=) or min of v[i-n .. i-1] with a monotonic deque; None until n prior values exist."""
    out, dq = [None] * len(v), deque()
    for i in range(len(v)):
        while dq and dq[0] < i - n:
            dq.popleft()
        if i >= n:
            out[i] = v[dq[0]]
        x = v[i]
        while dq and better(x, v[dq[-1]]):
            dq.pop()
        dq.append(i)
    return out


def prior_max(v: list, n: int) -> list:
    return _prior_extreme(v, n, lambda a, b: a >= b)


def prior_min(v: list, n: int) -> list:
    return _prior_extreme(v, n, lambda a, b: a <= b)


def prior_mean(v: list, n: int) -> list:
    out, s = [None] * len(v), 0.0
    for i in range(len(v)):
        if i >= n:
            out[i] = s / n
        s += v[i]
        if i >= n:
            s -= v[i - n]
    return out


def donchian(high: list, low: list, n: int) -> tuple[list, list]:
    """(upper, lower) = highest high / lowest low of the n bars before today."""
    return prior_max(high, n), prior_min(low, n)


def ret(close: list, n: int) -> list:
    """n-session simple return close_i / close_{i-n} - 1."""
    return [None if i < n else close[i] / close[i - n] - 1.0 for i in range(len(close))]
