"""The W5 strategy library: traditional algorithmic trading rules on daily NSE bars (Jay, 9 Dec 2026: "real,
traditional algorithmic trading - the same strategies, signals and rules algo traders use - run by code; the only
difference: no order is sent, each signal becomes an order ticket Jay places himself").

Every strategy is a pair of plain functions on one symbol's precomputed indicator arrays:
  entry(x, ind, i, ctx, p) -> None or {"strength", "stop", "target", "reasons"}   (signal at the CLOSE of bar i)
  reversal(x, ind, i, ctx, p, pos) -> None or a reason text                     (signal-reversal exit at close i)
p = the strategy's "params" from engine/config/algo.json; the stop/target/trailing/time rules are generic
(stop_level, target_level, exit_check below) and also come from algo.json. Nothing here reads a future bar.

Published definitions used (indicators in engine/algo/indicators.py):
  * moving-average crossovers 20/50 and 50/200 ("golden cross"): e.g. Murphy, "Technical Analysis of the
    Financial Markets" (1999), ch. 9; Brock, Lakonishok & LeBaron, J. Finance 47(5) 1992 (MA rules).
  * price above a rising 200-day EMA: Murphy (1999) ch. 9 (trend filter).
  * relative strength vs the index (3/6/12 months): Jegadeesh & Titman, J. Finance 48(1) 1993 (momentum);
    O'Neil, "How to Make Money in Stocks" (relative strength vs the market).
  * 52-week-high breakout: George & Hwang, J. Finance 59(5) 2004; Donchian 55-day breakout with the 20-day exit
    and the 2N stop: Turtle rules (Faith, "Way of the Turtle", 2007); volume above its 50-day average as
    confirmation (O'Neil).
  * RSI(2) below 10 above the 200-day average, exit above the 5-day average: Connors & Alvarez, "Short Term
    Trading Strategies That Work" (2008). RSI(14) 30/70: Wilder (1978).
  * Bollinger Band re-entry and the BandWidth squeeze: Bollinger, "Bollinger on Bollinger Bands" (2001).
  * pullback to the 50-day EMA inside an uptrend (EMA50 > EMA200): Murphy (1999) ch. 9 / Elder, "Trading for a
    Living" (1993) (trade with the trend, buy the pullback).
  * volume surge (5x the 20-day average) on an up day: O'Neil (volume confirmation); gap up/down above 4% that is
    not filled for 3 sessions: Bulkowski, "Encyclopedia of Chart Patterns" (2005), gaps.
  * sector rotation by relative strength of sector medians: Moskowitz & Grinblatt, J. Finance 54(4) 1999
    (industry momentum).
  * exit / avoid: 52-week-low breakdown (Donchian 252-day low), trend break (close below a falling 200-EMA, or the
    50-day SMA crossing below the 200-day SMA, "death cross").
"""
from __future__ import annotations

from . import indicators as I


# ===================================================================== indicator bundle (one symbol, all bars)
def build_indicators(x) -> dict:
    c, h, lo, v = x.c, x.h, x.l, x.v
    mid, up, low_b, bw = I.bollinger(c, 20, 2.0)
    bw_filled = [float("inf") if b is None else b for b in bw]
    # audit #2 B11: "lowest in 126 sessions" needs 126 real values, not the empty first bars of a young stock
    first_bw = next((k for k, b in enumerate(bw) if b is not None), len(bw))
    bw_min = [m if k - 126 >= first_bw else None for k, m in enumerate(I.prior_min(bw_filled, 126))]
    return {
        "sma5": I.sma(c, 5), "sma20": I.sma(c, 20), "sma50": I.sma(c, 50), "sma200": I.sma(c, 200),
        "ema50": I.ema(c, 50), "ema200": I.ema(c, 200),
        "rsi2": I.rsi(c, 2), "rsi14": I.rsi(c, 14), "atr14": I.atr(h, lo, c, 14),
        "bb_mid": mid, "bb_up": up, "bb_low": low_b, "bb_bw": bw,
        "bw_prior_min126": bw_min,
        "don_high55": I.prior_max(h, 55), "don_high50": I.prior_max(h, 50), "don_low20": I.prior_min(lo, 20),
        "close_prior_max252": I.prior_max(c, 252), "close_prior_min252": I.prior_min(c, 252),
        "vol_avg20": I.prior_mean(v, 20), "vol_avg50": I.prior_mean(v, 50),
        "ret63": I.ret(c, 63), "ret126": I.ret(c, 126), "ret252": I.ret(c, 252),
    }


def build_exit_indicators(x) -> dict:
    """04-2: only what the falling exits read (the payout check of signals.cash_view; the full bundle twice would double
    the memory of the weekly job)."""
    c = x.c
    return {"sma20": I.sma(c, 20), "sma50": I.sma(c, 50), "sma200": I.sma(c, 200), "ema200": I.ema(c, 200),
            "don_low20": I.prior_min(x.l, 20), "close_prior_min252": I.prior_min(c, 252)}


def _ok(*vals) -> bool:
    return all(isinstance(q, (int, float)) for q in vals)


def _f(x, n=2):
    return f"{x:,.{n}f}"


def _strength(ind, i) -> float:
    r = ind["ret126"][i]
    return r if r is not None else 0.0


# ===================================================================== stops and targets (generic, algo.json)
def stop_level(rule: dict, x, ind, i):
    """Initial stop-loss price at the close of bar i (a stated level for the order ticket)."""
    c = x.c[i]
    t = rule.get("type")
    if t == "atr":
        a = ind["atr14"][i]
        return None if a is None else c - float(rule["mult"]) * a
    if t == "swing_low":
        n = int(rule.get("lookback", 5))
        if i < n - 1:
            return None
        return min(x.l[i - n + 1: i + 1])
    if t == "day_low":
        return x.l[i]
    if t == "gap_fill":
        return None          # set by the entry function (the close before the gap)
    if t == "channel_low":   # G164 (S13): the prior N-day low (today excluded) - the level that really ends the trade
        n = int(rule.get("lookback", 20))
        key = f"don_low{n}"
        if key not in ind:
            raise ValueError(f"channel_low lookback {n} has no indicator {key}")
        return ind[key][i]
    if t == "max_of":        # G164 (S13 'with hard stop'): the HIGHER of several stop levels (the nearer one ends it)
        lv = [stop_level(r, x, ind, i) for r in rule.get("rules") or ()]
        return None if not lv or any(v is None for v in lv) else max(lv)
    raise ValueError(f"unknown stop type {t}")


def target_level(rule: dict | None, close: float, stop: float):
    if not rule:
        return None
    if rule.get("type") == "r_multiple":
        return close + float(rule["r"]) * (close - stop)
    raise ValueError(f"unknown target type {rule.get('type')}")


# ===================================================================== entries (signal at the close of bar i)
def e_ma_cross(fast, slow):
    def f(x, ind, i, ctx, p):
        a, b = ind[fast], ind[slow]
        if i < 1 or not _ok(a[i], b[i], a[i - 1], b[i - 1]):
            return None
        if a[i] > b[i] and a[i - 1] <= b[i - 1]:
            return {"strength": _strength(ind, i),
                    "reasons": [f"{fast.upper()} {_f(a[i])} crossed above {slow.upper()} {_f(b[i])}"]}
        return None
    return f


def r_ma_cross(fast, slow):
    def f(x, ind, i, ctx, p, pos):
        a, b = ind[fast][i], ind[slow][i]
        if _ok(a, b) and a < b:
            return f"{fast.upper()} {_f(a)} fell below {slow.upper()} {_f(b)}"
        return None
    return f


def e_ema200_rising(x, ind, i, ctx, p):
    e, c = ind["ema200"], x.c
    lb = int(p.get("rising_lookback", 20))
    if i < lb or not _ok(e[i], e[i - 1], e[i - lb]):
        return None
    if c[i] > e[i] and c[i - 1] <= e[i - 1] and e[i] > e[i - lb]:
        return {"strength": _strength(ind, i),
                "reasons": [f"close {_f(c[i])} crossed above the 200-EMA {_f(e[i])}",
                            f"200-EMA rising: {_f(e[i])} vs {_f(e[i - lb])} {lb} sessions ago"]}
    return None


def r_below_ema200(x, ind, i, ctx, p, pos):
    e = ind["ema200"][i]
    if _ok(e) and x.c[i] < e:
        return f"close {_f(x.c[i])} below the 200-EMA {_f(e)}"
    return None


def e_rs_momentum(x, ind, i, ctx, p):
    if not ctx.get("is_month_first"):
        return None
    ref = ctx.get("rs_ref") or {}
    ex = []
    for k in (63, 126, 252):
        r, b = ind[f"ret{k}"][i], ref.get(k)
        if r is None or b is None:
            return None
        ex.append(r - b)
    if all(e > 0 for e in ex):
        src = ctx.get("rs_ref_source", "Nifty 500")
        return {"strength": sum(ex) / 3,
                "reasons": [f"return beat {src} over 3/6/12 months by {100 * ex[0]:.1f} / {100 * ex[1]:.1f} / "
                            f"{100 * ex[2]:.1f} percentage points"]}
    return None


def r_rs_momentum(x, ind, i, ctx, p, pos):
    if not ctx.get("is_month_first"):
        return None
    ref = ctx.get("rs_ref") or {}
    for k in (63, 126, 252):
        r, b = ind[f"ret{k}"][i], ref.get(k)
        if r is not None and b is not None and r - b <= 0:
            return f"{k}-session return no longer beats {ctx.get('rs_ref_source', 'Nifty 500')}"
    return None


def e_breakout_52w(x, ind, i, ctx, p):
    hi, va = ind["close_prior_max252"][i], ind["vol_avg50"][i]
    if not _ok(hi, va) or va <= 0:
        return None
    if x.c[i] > hi and x.v[i] > va:
        return {"strength": x.v[i] / va,
                "reasons": [f"close {_f(x.c[i])} above the 52-week closing high {_f(hi)}",
                            f"volume {x.v[i] / va:.1f}x its 50-day average"]}
    return None


def e_donchian(x, ind, i, ctx, p):
    """Donchian breakout. params (G164, S13): entry_lookback (55 default; 50 = Jay's Turtle 50/20), volume_filter
    (true default: volume above its 50-day average). Defaults keep donchian_55 exactly as before."""
    n = int(p.get("entry_lookback", 55))
    hi = ind[f"don_high{n}"][i]
    if not p.get("volume_filter", True):
        if not _ok(hi):
            return None
        if x.c[i] > hi:
            return {"strength": x.c[i] / hi - 1,
                    "reasons": [f"close {_f(x.c[i])} above the {n}-day Donchian high {_f(hi)} (no volume filter)"]}
        return None
    va = ind["vol_avg50"][i]
    if not _ok(hi, va) or va <= 0:
        return None
    if x.c[i] > hi and x.v[i] > va:
        return {"strength": x.v[i] / va,
                "reasons": [f"close {_f(x.c[i])} above the {n}-day Donchian high {_f(hi)}",
                            f"volume {x.v[i] / va:.1f}x its 50-day average"]}
    return None


def r_donchian(x, ind, i, ctx, p, pos):
    n = int(p.get("exit_lookback", 20))
    lo = ind[f"don_low{n}"][i]
    if _ok(lo) and x.c[i] < lo:
        return f"close {_f(x.c[i])} below the {n}-day Donchian low {_f(lo)}"
    return None


def e_rsi2(x, ind, i, ctx, p):
    r, s = ind["rsi2"][i], ind["sma200"][i]
    if not _ok(r, s):
        return None
    if x.c[i] > s and r < float(p.get("rsi_below", 10)):
        return {"strength": -r, "reasons": [f"RSI(2) {r:.1f} below {p.get('rsi_below', 10)}",
                                            f"close {_f(x.c[i])} above the 200-day SMA {_f(s)}"]}
    return None


def r_rsi2(x, ind, i, ctx, p, pos):
    s = ind["sma5"][i]
    if _ok(s) and x.c[i] > s:
        return f"close {_f(x.c[i])} above the 5-day SMA {_f(s)}"
    return None


def e_rsi14(x, ind, i, ctx, p):
    r, s = ind["rsi14"], ind["sma200"][i]
    lvl = float(p.get("oversold", 30))
    if i < 1 or not _ok(r[i], r[i - 1], s):
        return None
    if x.c[i] > s and r[i - 1] < lvl <= r[i]:
        return {"strength": -r[i - 1], "reasons": [f"RSI(14) rose from {r[i - 1]:.1f} to {r[i]:.1f} through {lvl:g}",
                                                   f"close {_f(x.c[i])} above the 200-day SMA {_f(s)}"]}
    return None


def r_rsi14(x, ind, i, ctx, p, pos):
    r = ind["rsi14"][i]
    if _ok(r) and r > float(p.get("overbought", 70)):
        return f"RSI(14) {r:.1f} above {p.get('overbought', 70)}"
    return None


def e_bollinger(x, ind, i, ctx, p):
    lo, s = ind["bb_low"], ind["sma200"][i]
    if i < 1 or not _ok(lo[i], lo[i - 1], s):
        return None
    if x.c[i] > s and x.c[i - 1] < lo[i - 1] and x.c[i] > lo[i]:
        return {"strength": _strength(ind, i),
                "reasons": [f"close {_f(x.c[i - 1])} was below the lower Bollinger band {_f(lo[i - 1])}; "
                            f"today {_f(x.c[i])} is back above {_f(lo[i])}",
                            f"close above the 200-day SMA {_f(s)}"]}
    return None


def r_bollinger(x, ind, i, ctx, p, pos):
    m = ind["bb_mid"][i]
    if _ok(m) and x.c[i] >= m:
        return f"close {_f(x.c[i])} reached the middle band {_f(m)}"
    return None


def e_pullback_ema50(x, ind, i, ctx, p):
    e50, e200 = ind["ema50"], ind["ema200"]
    lb = int(p.get("above_lookback", 5))
    if i < lb or not _ok(e50[i], e200[i], e50[i - lb]):
        return None
    if e50[i] > e200[i] and x.c[i] > e200[i] and x.l[i] <= e50[i] < x.c[i] and x.c[i - lb] > e50[i - lb]:
        return {"strength": _strength(ind, i),
                "reasons": [f"low {_f(x.l[i])} touched the 50-EMA {_f(e50[i])}, close {_f(x.c[i])} above it",
                            f"uptrend: 50-EMA {_f(e50[i])} above 200-EMA {_f(e200[i])}"]}
    return None


def e_squeeze(x, ind, i, ctx, p):
    bw, mn, up = ind["bb_bw"], ind["bw_prior_min126"], ind["bb_up"]
    if i < 1 or not _ok(bw[i - 1], mn[i - 1] if mn[i - 1] != float("inf") else None, up[i]):
        return None
    if bw[i - 1] <= mn[i - 1] and x.c[i] > up[i]:
        return {"strength": _strength(ind, i),
                "reasons": [f"Bollinger BandWidth {bw[i - 1]:.4f} was its lowest in 126 sessions (squeeze)",
                            f"close {_f(x.c[i])} broke above the upper band {_f(up[i])}"]}
    return None


def e_volume_surge(x, ind, i, ctx, p):
    va = ind["vol_avg20"][i]
    k = float(p.get("multiple", 5))
    if i < 1 or not _ok(va) or va <= 0:
        return None
    if x.v[i] >= k * va and x.c[i] > x.c[i - 1]:
        return {"strength": x.v[i] / va,
                "reasons": [f"volume {x.v[i] / va:.1f}x its 20-day average (rule {k:g}x)",
                            f"up day: close {_f(x.c[i])} vs {_f(x.c[i - 1])}"]}
    return None


def _gap(x, i, p, up: bool):
    """Gap day G = i - (hold - 1): open beyond prev close by >= pct, not filled through bar i."""
    hold, pct = int(p.get("hold_sessions", 3)), float(p.get("gap_pct", 4)) / 100
    g = i - (hold - 1)
    if g < 1:
        return None
    pc = x.c[g - 1]
    if up and x.o[g] >= pc * (1 + pct) and min(x.l[g: i + 1]) > pc:
        return g, pc
    if not up and x.o[g] <= pc * (1 - pct) and max(x.h[g: i + 1]) < pc:
        return g, pc
    return None


def e_gap_up(x, ind, i, ctx, p):
    r = _gap(x, i, p, True)
    if not r:
        return None
    g, pc = r
    return {"strength": x.o[g] / pc - 1, "stop": pc,
            "reasons": [f"gap up {100 * (x.o[g] / pc - 1):.1f}% on {x.dates[g]} (open {_f(x.o[g])} vs close {_f(pc)})",
                        f"not filled for {p.get('hold_sessions', 3)} sessions (lowest low {_f(min(x.l[g:i + 1]))})"]}


def e_gap_down(x, ind, i, ctx, p):
    r = _gap(x, i, p, False)
    if not r:
        return None
    g, pc = r
    return {"strength": 1 - x.o[g] / pc,
            "reasons": [f"gap down {100 * (1 - x.o[g] / pc):.1f}% on {x.dates[g]} (open {_f(x.o[g])} vs close {_f(pc)})",
                        f"not filled for {p.get('hold_sessions', 3)} sessions (highest high {_f(max(x.h[g:i + 1]))})"]}


def e_sector_rotation(x, ind, i, ctx, p):
    if not ctx.get("is_week_first"):
        return None
    sec = ctx.get("sector_of", {}).get(x.sym)
    now, prev = ctx.get("sector_rank") or {}, ctx.get("sector_rank_prev") or {}
    if not sec or sec not in now or sec not in prev:
        return None
    top, jump = int(p.get("top_sectors", 3)), int(p.get("rank_improvement", 3))
    if not (now[sec] <= top and prev[sec] - now[sec] >= jump):
        return None
    leaders = (ctx.get("sector_leaders") or {}).get(sec) or []
    s50 = ind["sma50"][i]
    if x.sym not in leaders[: int(p.get("stocks_per_sector", 2))] or not _ok(s50) or x.c[i] <= s50:
        return None
    return {"strength": ind["ret63"][i] or 0.0,
            "reasons": [f"sector {sec} median 3-month return rank {now[sec]} of {ctx.get('n_sectors')}, "
                        f"up from {prev[sec]} four weeks ago",
                        f"one of the sector's {p.get('stocks_per_sector', 2)} strongest 3-month returns, "
                        f"close above its 50-day SMA {_f(s50)}"]}


def r_sector_rotation(x, ind, i, ctx, p, pos):
    if not ctx.get("is_week_first"):
        return None
    sec = ctx.get("sector_of", {}).get(x.sym)
    now, n = ctx.get("sector_rank") or {}, ctx.get("n_sectors") or 0
    if sec in now and n and now[sec] > n / 2:
        return f"sector {sec} fell to rank {now[sec]} of {n} (bottom half)"
    return None


def e_low52(x, ind, i, ctx, p):
    lo = ind["close_prior_min252"][i]
    if _ok(lo) and x.c[i] < lo:
        return {"strength": lo / x.c[i] - 1, "reasons": [f"close {_f(x.c[i])} below the 52-week closing low {_f(lo)}"]}
    return None


def e_trend_break(x, ind, i, ctx, p):
    e, s50, s200 = ind["ema200"], ind["sma50"], ind["sma200"]
    lb = int(p.get("falling_lookback", 20))
    out = []
    if i >= lb and _ok(e[i], e[i - 1], e[i - lb]) and x.c[i] < e[i] and x.c[i - 1] >= e[i - 1] and e[i] < e[i - lb]:
        out.append(f"close {_f(x.c[i])} fell below a falling 200-EMA {_f(e[i])}")
    if i >= 1 and _ok(s50[i], s200[i], s50[i - 1], s200[i - 1]) and s50[i] < s200[i] and s50[i - 1] >= s200[i - 1]:
        out.append(f"50-day SMA {_f(s50[i])} crossed below the 200-day SMA {_f(s200[i])} (death cross)")
    return {"strength": 0.0, "reasons": out} if out else None


ENTRY = {
    "ma_cross_20_50": (e_ma_cross("sma20", "sma50"), r_ma_cross("sma20", "sma50")),
    "ma_cross_50_200": (e_ma_cross("sma50", "sma200"), r_ma_cross("sma50", "sma200")),
    "ema200_rising": (e_ema200_rising, r_below_ema200),
    "rs_momentum": (e_rs_momentum, r_rs_momentum),
    "breakout_52w": (e_breakout_52w, None),
    "donchian_55": (e_donchian, r_donchian),
    # G164 (S13) and G165 (S14): research settings of the built Donchian rule (algo.json "research": true)
    "turtle_50_20": (e_donchian, r_donchian),
    "turtle_50_20_stop": (e_donchian, r_donchian),
    "donchian_55_half_1r": (e_donchian, r_donchian),
    "rsi2_pullback": (e_rsi2, r_rsi2),
    "rsi14_oversold": (e_rsi14, r_rsi14),
    "bollinger_reentry": (e_bollinger, r_bollinger),
    "pullback_ema50": (e_pullback_ema50, None),
    "squeeze_breakout": (e_squeeze, None),
    "volume_surge": (e_volume_surge, None),
    "gap_up_hold": (e_gap_up, None),
    "sector_rotation": (e_sector_rotation, r_sector_rotation),
    "low52_breakdown": (e_low52, None),
    "trend_break": (e_trend_break, None),
    "gap_down_hold": (e_gap_down, None),
}


def entry_signal(strat: dict, x, ind, i, ctx) -> dict | None:
    """Full signal for one strategy, symbol and bar: entry condition + stated stop / target levels.
    None when the condition is false or the stop is not below the close (no defined risk)."""
    fn = ENTRY[strat["id"]][0]
    sig = fn(x, ind, i, ctx, strat.get("params") or {})
    if sig is None:
        return None
    if strat["side"] != "BUY":
        return {**sig, "stop": None, "target": None}
    stop = sig.get("stop")
    if stop is None:
        stop = stop_level(strat["stop"], x, ind, i)
    c = x.c[i]
    if stop is None or not (0 < stop < c):
        return None
    return {**sig, "stop": stop, "target": target_level(strat.get("target"), c, stop)}


def scale_out_trigger(strat: dict, pos: dict):
    """G165 (S14): the close at or above which part of the position is sold = entry + at_r x (entry - initial stop).
    None when the strategy has no scale_out block, the position already scaled out, or entry / initial stop are
    unknown (an open signal before its reference entry)."""
    so = strat.get("scale_out")
    e, s0 = pos.get("entry_price"), pos.get("stop0", pos.get("stop"))
    if not so or pos.get("scaled") or not isinstance(e, (int, float)) or not isinstance(s0, (int, float)) or e <= s0:
        return None
    return e + float(so.get("at_r", 1.0)) * (e - s0)


# reversal rules a payout alone can set off: the stock's own price falling through an average or a channel. The others
# exit on a rise, or compare the stock with other stocks and stay price-only (NSE's index method)
FALLING_REVERSALS = (r_below_ema200, r_donchian)
FALLING_REVERSAL_IDS = tuple(k for k, (_e, r) in ENTRY.items() if r in FALLING_REVERSALS or k.startswith("ma_cross_"))


def exit_check(strat: dict, x, ind, i, ctx, pos: dict, cash_view=None) -> tuple[str, str] | None:
    """Exit rules at the close of bar i for an open position/signal pos {stop, target, high_close, sessions}:
    (state, reason) with state STOPPED | TARGET_HIT | EXITED | EXPIRED | SCALE_OUT, else None. Order: stop (initial
    or trailing) -> target -> signal reversal -> time exit -> scale-out. Trailing stop = highest close since entry -
    mult x ATR(14) today, never below the initial stop.
    G165 (S14, algo research only - Jay, D126): a strategy with a "scale_out" block {at_r, fraction, trail} sells
    `fraction` of the position (state SCALE_OUT, at the next fill like every exit) on the first close at or above
    entry + at_r x (entry - initial stop) when no whole exit fires that close; pos needs entry_price (and stop0 = the
    initial stop when pos["stop"] can move). Once pos["scaled"] is set (by the caller, after the partial fill) the
    stop of the rest = max(previous stop, entry price, highest close since entry - trail.mult x ATR(14)), recomputed
    at every close and never lowered (written back to pos["stop"]).
    cash_view (04-2): callable -> (series, indicators) with the read dividend payouts added back, or None. A reversal
    on the stock's own price counts only when it is also there: a payout alone never ends a trade."""
    c = x.c[i]
    so = strat.get("scale_out")
    if so and pos.get("scaled"):
        lv = [pos["stop"]]
        if isinstance(pos.get("entry_price"), (int, float)):
            lv.append(pos["entry_price"])
        tr2 = so.get("trail") or {}
        a = ind["atr14"][i]
        if tr2.get("type") == "atr_from_highest_close" and a is not None and pos.get("high_close") is not None:
            lv.append(pos["high_close"] - float(tr2["mult"]) * a)
        pos["stop"] = max(lv)                         # ratchet: never lowered
    eff, kind = pos["stop"], ("raised stop after the partial sale" if so and pos.get("scaled") else "initial stop")
    tr = strat.get("trailing")
    if tr and tr.get("type") == "atr_from_highest_close":
        a = ind["atr14"][i]
        if a is not None and pos.get("high_close") is not None:
            t = pos["high_close"] - float(tr["mult"]) * a
            if t > eff:
                eff, kind = t, "trailing stop"
    pos["effective_stop"] = eff
    if c <= eff:
        return "STOPPED", f"close {_f(c)} at or below the {kind} {_f(eff)}"
    if pos.get("target") is not None and c >= pos["target"]:
        return "TARGET_HIT", f"close {_f(c)} reached the target {_f(pos['target'])}"
    rev = ENTRY[strat["id"]][1]
    if rev is not None:
        why = rev(x, ind, i, ctx, strat.get("params") or {}, pos)
        cv = cash_view() if why and cash_view is not None and strat["id"] in FALLING_REVERSAL_IDS else None
        if cv is not None and not rev(cv[0], cv[1], i, ctx, strat.get("params") or {}, pos):
            why = None
        if why:
            return "EXITED", why
    n = strat.get("time_exit_sessions")
    if n and pos.get("sessions", 0) >= int(n):
        return "EXPIRED", f"time exit after {pos['sessions']} sessions (rule {n})"
    trig = scale_out_trigger(strat, pos)
    if trig is not None and c >= trig:
        return "SCALE_OUT", (f"close {_f(c)} reached {so.get('at_r', 1.0):g}R ({_f(trig)} = entry {_f(pos['entry_price'])}"
                             f" + {so.get('at_r', 1.0):g} x risk): sell {100 * float(so.get('fraction', 0.5)):g}% at the "
                             "next fill, then trail the rest")
    return None
