"""W5 algo trading engine tests (engine/algo/). SYNTHETIC data only - never real prices or performance.

Covers: indicator worked examples against hand calculations (SMA, EMA, Wilder RSI and ATR, Bollinger 20/2,
Donchian), strategy entry rules, stop / target / trailing arithmetic, the shared sizing vectors (same as the
browser), look-ahead (changing data after T leaves every signal up to T unchanged), determinism (same inputs ->
same stats hash), the W3a gap rules and demerger windows, the hard rules on latest.json `algo` (regime, no new
buys, paused, red flags), the validator, and the fault path (no stats file -> NOT_AVAILABLE, run still PASS).
"""
import copy
import datetime as dt
import json
import math
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest_fixtures as bf  # noqa: E402
import validate_latest_json as v  # noqa: E402
from algo import algo_backtest as ab  # noqa: E402
from algo import indicators as I  # noqa: E402
from algo import live  # noqa: E402
from algo import strategies as S  # noqa: E402
from algo.data import AlgoData, Series, trading_calendar  # noqa: E402
from algo.signals import SignalEngine  # noqa: E402
from algo.sizing import quantity  # noqa: E402
from universe import store  # noqa: E402

import decision_helpers as H  # noqa: E402

CFG = ab.load_cfg()
MODEL = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
BCFG = json.loads((ENGINE / "config" / "backtest.json").read_text(encoding="utf-8"))
VECTORS = json.loads((ENGINE.parent / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))


def approx(a, b, tol=1e-9):
    return a is not None and abs(a - b) <= tol


# ============================================================================ indicators: hand-worked examples
def test_sma_and_ema_worked_example():
    v = [1, 2, 3, 4, 5]
    assert I.sma(v, 3) == [None, None, 2.0, 3.0, 4.0]
    # EMA(3): seed = SMA of the first 3 = 2 at index 2; k = 2/(3+1) = 0.5; 4 -> (4-2)x0.5+2 = 3; 5 -> 4
    assert I.ema(v, 3) == [None, None, 2.0, 3.0, 4.0]
    e = I.ema([10, 11, 12, 13, 20], 3)          # seed 11; 13 -> 12; 20 -> (20-12)x0.5+12 = 16
    assert e[2:] == [11.0, 12.0, 16.0]


def test_wilder_rsi_worked_example():
    # closes 10, 11, 10.5, 11.5, 11 -> changes +1, -0.5, +1, -0.5
    # RSI(2): first avg gain (1+0)/2 = 0.5, avg loss (0+0.5)/2 = 0.25 -> RS 2 -> RSI 66.667 (index 2)
    # index 3: gain (0.5x1 + 1)/2 = 0.75, loss (0.25x1 + 0)/2 = 0.125 -> RS 6 -> 85.714
    # index 4: gain 0.375, loss (0.125 + 0.5)/2 = 0.3125 -> RS 1.2 -> 54.545
    r = I.rsi([10, 11, 10.5, 11.5, 11], 2)
    assert r[:2] == [None, None]
    assert approx(r[2], 100 - 100 / 3, 1e-9) and approx(r[3], 100 - 100 / 7, 1e-9) and approx(r[4], 100 - 100 / 2.2, 1e-9)
    assert I.rsi([5, 6, 7, 8], 2)[3] == 100.0       # no loss -> 100
    assert I.rsi([5, 5, 5, 5], 2)[3] == 50.0        # no move at all -> 50


def test_wilder_atr_worked_example():
    h, lo, c = [10, 12, 11.5, 13], [8, 9, 10, 10.5], [9, 11, 10.5, 12.5]
    # TR1 = max(12-9, |12-9|, |9-9|) = 3; TR2 = max(1.5, |11.5-11|, |10-11|) = 1.5; TR3 = max(2.5, |13-10.5|, 0) = 2.5
    assert I.true_range(h, lo, c) == [None, 3, 1.5, 2.5]
    a = I.atr(h, lo, c, 2)
    assert a[:2] == [None, None] and approx(a[2], 2.25) and approx(a[3], (2.25 * 1 + 2.5) / 2)


def test_bollinger_20_2_population_sd_worked_example():
    mid, up, low, bw = I.bollinger([1, 2, 3], 3, 2.0)
    sd = math.sqrt(2 / 3)                         # population sd of 1, 2, 3
    assert mid[2] == 2.0 and approx(up[2], 2 + 2 * sd) and approx(low[2], 2 - 2 * sd) and approx(bw[2], 4 * sd / 2)
    m20, *_ = I.bollinger(list(range(1, 21)), 20, 2.0)
    assert m20[18] is None and m20[19] == 10.5


def test_donchian_and_prior_windows_exclude_today():
    hi, lo = I.donchian([5, 6, 4, 7, 3], [1, 2, 0, 3, 4], 3)
    assert hi == [None, None, None, 6, 7] and lo == [None, None, None, 0, 0]
    assert I.prior_mean([1, 2, 3, 4], 2) == [None, None, 1.5, 2.5]
    assert I.ret([100, 110, 121], 2)[2] == pytest.approx(0.21)


# ============================================================================ strategy rules on tiny series
def mk_series(closes, *, opens=None, highs=None, lows=None, vols=None, sym="SYNA", start="2024-01-01"):
    n = len(closes)
    dates = bf.sessions(start, n)
    opens = opens or closes
    highs = highs or [max(o, c) for o, c in zip(opens, closes)]
    lows = lows or [min(o, c) for o, c in zip(opens, closes)]
    vols = vols or [1000.0] * n
    bars = [{"date": d, "series": "EQ", "open": o, "high": h, "low": lo, "close": c, "prev_close": c, "volume": vv,
             "traded_value": c * vv, "adj_factor": 1.0}
            for d, o, h, lo, c, vv in zip(dates, opens, highs, lows, closes, vols)]
    return Series(sym, bars, [{k: b[k] for k in store.RAW_COLUMNS} for b in bars], {"status": "ok"})


def strat(sid):
    return next(s for s in CFG["strategies"] if s["id"] == sid)


def test_ma_cross_20_50_fires_on_the_cross_day_only_and_stop_is_2_atr():
    closes = [100.0] * 60 + [100.0 + 2 * k for k in range(1, 15)]
    x = mk_series(closes)
    ind = S.build_indicators(x)
    st = strat("ma_cross_20_50")
    hits = [i for i in range(len(closes)) if S.entry_signal(st, x, ind, i, {})]
    assert len(hits) == 1
    i = hits[0]
    assert ind["sma20"][i] > ind["sma50"][i] and ind["sma20"][i - 1] <= ind["sma50"][i - 1]
    sig = S.entry_signal(st, x, ind, i, {})
    assert approx(sig["stop"], closes[i] - 2.0 * ind["atr14"][i]) and sig["target"] is None


def test_gap_up_hold_rule_and_gap_fill_stop():
    p = {"gap_pct": 4, "hold_sessions": 3}
    closes = [100, 100, 100, 106, 107, 108]
    opens = [100, 100, 100, 105, 106, 107]          # day 3 opens 5% above the 100 close
    lows = [99, 99, 99, 104, 103, 101]              # never back to 100 -> gap holds
    x = mk_series(closes, opens=opens, lows=lows, highs=[c + 1 for c in closes])
    st = {**strat("gap_up_hold"), "params": p}
    sig = S.entry_signal(st, x, S.build_indicators(x), 5, {})
    assert sig and sig["stop"] == 100 and "gap up 5.0%" in sig["reasons"][0]
    lows2 = lows[:5] + [100]                         # touches the pre-gap close on day 3 of the hold: filled
    x2 = mk_series(closes, opens=opens, lows=lows2, highs=[c + 1 for c in closes])
    assert S.entry_signal(st, x2, S.build_indicators(x2), 5, {}) is None
    opens3 = opens[:3] + [103.9] + opens[4:]         # 3.9% < 4%: not a gap
    x3 = mk_series(closes, opens=opens3, lows=lows, highs=[c + 1 for c in closes])
    assert S.entry_signal(st, x3, S.build_indicators(x3), 5, {}) is None


def test_volume_surge_needs_5x_and_an_up_day():
    closes = [100.0] * 25 + [101.0]
    vols = [1000.0] * 25 + [5000.0]
    x = mk_series(closes, vols=vols, lows=[99.0] * 26)
    st = strat("volume_surge")
    sig = S.entry_signal(st, x, S.build_indicators(x), 25, {})
    assert sig and sig["stop"] == 99.0                # stop = the surge day's low
    x2 = mk_series(closes, vols=[1000.0] * 25 + [4999.0])
    assert S.entry_signal(st, x2, S.build_indicators(x2), 25, {}) is None
    x3 = mk_series([100.0] * 25 + [99.5], vols=vols)
    assert S.entry_signal(st, x3, S.build_indicators(x3), 25, {}) is None


def test_rsi2_needs_uptrend_and_exit_above_sma5():
    up = [100 + 0.5 * k for k in range(220)]
    closes = up + [up[-1] - 3, up[-1] - 6]           # two sharp down days above the 200-SMA
    x = mk_series(closes)
    ind = S.build_indicators(x)
    st = strat("rsi2_pullback")
    i = len(closes) - 1
    assert ind["rsi2"][i] < 10 and closes[i] > ind["sma200"][i]
    sig = S.entry_signal(st, x, ind, i, {})
    assert sig is not None
    pos = {"stop": sig["stop"], "target": None, "high_close": closes[i], "sessions": 1}
    assert S.exit_check(st, x, ind, i, {}, pos) is None
    # 10-session time exit
    pos10 = dict(pos, sessions=10)
    assert S.exit_check(st, x, ind, i, {}, pos10)[0] == "EXPIRED"


def test_stop_target_and_trailing_arithmetic():
    x = mk_series([100.0] * 30, lows=[97.0] * 29 + [96.0])
    ind = S.build_indicators(x)
    assert S.stop_level({"type": "swing_low", "lookback": 5}, x, ind, 29) == 96.0
    assert S.stop_level({"type": "day_low"}, x, ind, 29) == 96.0
    assert S.target_level({"type": "r_multiple", "r": 2.0}, 100.0, 96.0) == 108.0
    st = {**strat("breakout_52w")}
    a = ind["atr14"][29]
    pos = {"stop": 90.0, "target": None, "high_close": 120.0, "sessions": 5}
    res = S.exit_check(st, x, ind, 29, {}, pos)         # trailing = 120 - 3 x ATR > close 100 -> stopped
    assert pos["effective_stop"] == pytest.approx(120 - 3 * a)
    assert res[0] == "STOPPED" and "trailing stop" in res[1]
    pos2 = {"stop": 90.0, "target": 99.0, "high_close": 100.0, "sessions": 1}
    assert S.exit_check(strat("pullback_ema50"), x, ind, 29, {}, pos2)[0] == "TARGET_HIT"


def test_every_configured_strategy_has_code_and_complete_rules():
    for st in CFG["strategies"]:
        assert st["id"] in S.ENTRY, st["id"]
        for k in ("name", "family", "side", "entry", "exit", "price_rule"):
            assert st.get(k), (st["id"], k)
        if st["side"] == "BUY":
            assert st["stop"] and st["max_positions"], st["id"]
    fam = {s["family"] for s in CFG["strategies"]}
    assert fam >= {"trend_following", "momentum", "breakout", "mean_reversion", "pullback", "volatility", "volume",
                   "gap", "relative_strength", "exit_avoid"}
    assert CFG["activation"]["decided"] == "design choice 9 Dec 2026, W5"


# ============================================================================ sizing (shared with the browser)
def test_as40_every_buy_strategy_states_its_stop_rule():
    """AS-40: rules_summary.stop was null for the two Turtle settings (stop types channel_low and max_of, G164). The text
    names the level stop_level() works out - the one the tracker, the sub-ledger and the backtest use; EXIT rows have none."""
    from algo import live as L
    txt = {s["id"]: L.rules_summary(s)["stop"] for s in CFG["strategies"]}
    assert {sid for sid, t in txt.items() if not t} == {s["id"] for s in CFG["strategies"] if s["side"] == "EXIT"}
    assert txt["turtle_50_20"] == "lowest low of the 20 sessions before the signal day"
    assert txt["turtle_50_20_stop"] == \
        "the higher of: lowest low of the 20 sessions before the signal day; close - 2.0 x ATR(14)"
    assert txt["donchian_55"] == "close - 2.0 x ATR(14)"                                          # unchanged
    x, _ = _turtle_series()                                       # the text against the number, on the SYNTHETIC series
    ind = S.build_indicators(x)
    low20, atr2 = min(x.l[40:60]), x.c[60] - 2 * ind["atr14"][60]
    assert S.entry_signal(strat("turtle_50_20"), x, ind, 60, {})["stop"] == pytest.approx(low20)
    assert S.entry_signal(strat("turtle_50_20_stop"), x, ind, 60, {})["stop"] == pytest.approx(max(low20, atr2))


def test_sizing_vectors_shared_with_the_browser():
    assert len(VECTORS["algo_sizing"]) >= 8
    for vec in VECTORS["algo_sizing"]:
        q = quantity(vec["capital"], vec["risk_pct"], vec["risk_per_share"], vec["max_weight_pct"], vec["price"])
        if vec["expect"] is None:
            assert q is None, vec["id"]
        else:
            assert {k: q[k] for k in vec["expect"]} == vec["expect"], vec["id"]
    # hand check AS1: 10,00,000 x 1% / 20 = 500 by risk; 10,00,000 x 10% / 400 = 250 by weight -> 250
    assert quantity(1000000, 1.0, 20.0, 10.0, 400.0)["quantity"] == 250


# ============================================================================ store fixtures
@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    root = tmp_path_factory.mktemp("algo_store")
    info = bf.write_store(root / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    return {"root": root, "store": root / "a", "syms": syms, "sectors": sectors, "cal": info["sessions"]}


def data_for(path, fx, **kw):
    return AlgoData.from_store(path, sectors=fx["sectors"], fixed_universe=fx["syms"], model=MODEL, bcfg=BCFG, **kw)


def test_calendar_matches_the_store_rule(fx):
    d = data_for(fx["store"], fx)
    assert d.calendar == store.trading_calendar(fx["store"], fx["syms"])
    assert trading_calendar({"A": ["2024-01-01", "2024-01-02"], "B": ["2024-01-02"]}) == ["2024-01-01", "2024-01-02"]


def test_look_ahead_changing_data_after_T_leaves_every_signal_up_to_T_unchanged(fx, tmp_path):
    cal = fx["cal"]
    T = cal[350]
    bf.write_store(tmp_path / "b", n_syms=24, n_sessions=420, seed=11, change_after=T, change_factor=1.7,
                   tv_change_after=T)
    da, db = data_for(fx["store"], fx), data_for(tmp_path / "b", fx)
    ea, eb = SignalEngine(da, CFG), SignalEngine(db, CFG)
    checked = 0
    for day in cal[260:351]:
        sa = [(s["strategy"], s["symbol"], round(s["stop"] or 0, 9)) for s in ea.signals_on(day)]
        sb = [(s["strategy"], s["symbol"], round(s["stop"] or 0, 9)) for s in eb.signals_on(day)]
        assert sa == sb, day
        checked += len(sa)
    assert checked > 0
    # and the data really differs after T
    assert ea.signals_on(cal[400]) != eb.signals_on(cal[400]) or da.series["SYN000"].c[400] != db.series["SYN000"].c[400]


def test_backtest_is_deterministic_and_reports_both_fill_variants(fx):
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date="2026-12-09")
    a = ab.run(fx["store"], **kw)
    b = ab.run(fx["store"], **kw)
    assert a["stats_hash"] == b["stats_hash"] and a["strategies"] == b["strategies"]
    rec = a["strategies"]["ma_cross_20_50"]
    for var in ("next_open", "vwap"):
        for k in ("trades", "cagr_pct_post_tax", "max_drawdown_pct_post_tax", "win_rate_pct", "profit_factor",
                  "expectancy_inr", "trades_per_year", "exposure_pct", "last_12m", "vs_benchmark", "avg_win_pct",
                  "avg_loss_pct"):
            assert k in rec[var], (var, k)
    assert rec["status"] in ("ACTIVE", "INFORMATION_ONLY")
    assert any("SURVIVORSHIP_BIASED" in x for x in a["labels"])
    assert a["strategies"]["trend_break"]["next_open"]["horizon_sessions"] == 20


def test_activation_rule_names_every_failed_criterion():
    rule = CFG["activation"]
    good = {"expectancy_inr": 10.0, "profit_factor": 1.3, "trades": 60, "max_drawdown_pct_post_tax": -35.0,
            "last_12m": {"net_return_pct": -9.0, "net_return_without_interest_pct": 0.1}}
    assert ab.activation(good, rule, "BUY") == ("ACTIVE", [])
    bad = {"expectancy_inr": 0.0, "profit_factor": 1.19, "trades": 59, "max_drawdown_pct_post_tax": -35.01,
           "last_12m": {"net_return_pct": 9.0, "net_return_without_interest_pct": 0.0}}
    st, why = ab.activation(bad, rule, "BUY")
    assert st == "INFORMATION_ONLY" and len(why) == 5
    assert ab.activation(None, rule, "BUY") == ("INFORMATION_ONLY", ["NO_STATS"])
    ex = {"events": 60, "mean_excess_pct": -0.1, "last_12m": {"mean_excess_pct": -0.2}}
    assert ab.activation(ex, rule, "EXIT")[0] == "ACTIVE"
    assert ab.activation({**ex, "events": 59}, rule, "EXIT")[0] == "INFORMATION_ONLY"


# ============================================================================ gaps and demerger windows (W3a)
def test_s4_gap_gate_and_demerger_window_exclude_a_stock(fx, tmp_path):
    cal = fx["cal"]
    drop = {"SYN001": set(cal[300:307])}             # 7 sessions without a bar > S4 limit 5
    flags = {"SYN002": [f"DEMERGER_UNADJUSTED {cal[330]}"]}
    bf.write_store(tmp_path / "g", n_syms=24, n_sessions=420, seed=11, drop=drop, flags=flags)
    d = data_for(tmp_path / "g", fx)
    assert "SYN001" not in d.eligible(cal[310]) and d.gaps_in_lookback("SYN001", cal[310]) == 7
    assert "SYN002" not in d.eligible(cal[330 - 20]) and "SYN002" not in d.eligible(cal[330 + 20])
    assert "SYN002" in d.eligible(cal[330 - 21])
    assert "SYN002" not in d.eligible(cal[330 + 21]) and "SYN002" not in d.eligible(cal[419])   # audit #2 B1: 253 sessions


def test_a_buy_into_a_session_without_a_bar_is_cancelled(fx, tmp_path):
    cal = fx["cal"]
    d = data_for(fx["store"], fx)
    eng = SignalEngine(d, CFG)
    st = strat("ma_cross_20_50")
    days = cal[300:320]
    sym = "SYN003"
    fake = {days[0]: [{"symbol": sym, "stop": d.series[sym].c[300] * 0.9, "target": None, "strength": 1.0}]}
    # same store with the fill day removed for that symbol
    bf.write_store(tmp_path / "c", n_syms=24, n_sessions=420, seed=11, drop={sym: {days[1]}})
    d2 = data_for(tmp_path / "c", fx)
    eng2 = SignalEngine(d2, CFG)
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=ab.costs_tax.load_constants(),
              pay_tax=False, max_wait=5, regime=None)
    r1 = ab.simulate(eng, st, days, fake, **kw)
    r2 = ab.simulate(eng2, st, days, fake, **kw)
    assert r1["cancelled"]["no_bar"] == 0 and (r1["open_at_end"] + len(r1["trades"])) == 1
    assert r2["cancelled"]["no_bar"] == 1 and r2["open_at_end"] == 0 and r2["trades"] == []


def test_vwap_is_traded_value_over_volume_on_the_adjusted_scale():
    bars = [{"date": "2024-01-01", "series": "EQ", "open": 50.0, "high": 55.0, "low": 49.0, "close": 52.0,
             "prev_close": 50.0, "volume": 2000.0, "traded_value": 104000.0, "adj_factor": 1.0},
            {"date": "2024-01-02", "series": "EQ", "open": 50.0, "high": 55.0, "low": 49.0, "close": 52.0,
             "prev_close": 50.0, "volume": 2000.0, "traded_value": 104000.0, "adj_factor": 1.0}]
    raw = [dict(b, open=100.0, high=110.0, low=98.0, close=104.0, volume=1000.0, traded_value=103000.0)
           for b in bars]
    adj = [dict(b, adj_factor=0.5) for b in bars]
    x = Series("SYNV", adj, raw, {"status": "ok"})
    assert x.vwap == [51.5, 51.5]                        # raw VWAP 103 x factor 0.5


# ============================================================================ live section: hard rules
def live_build(fx, *, regime="RISK_ON", nnb=False, paused=False, flags=None, stats="active", open_doc=None,
               mode="morning", persist=False):
    d = data_for(fx["store"], fx)
    asof = d.calendar[-1]
    st = None
    if stats == "active":
        st = {"run_date": "2026-12-09", "data_window": {"from": "x", "to": asof}, "labels": ["SYNTHETIC"],
              "strategies": {s["id"]: {"status": "ACTIVE", "status_reasons": [], "next_open": {}, "vwap": {}}
                             for s in CFG["strategies"]}}
    return live.build(data=d, asof=asof, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL, bcfg=BCFG,
                      regime_state=regime, no_new_buys=nnb, paused=paused, red_flags=flags or {},
                      open_doc=open_doc, mode=mode, persist=persist, label="SYNTHETIC_TEST_ONLY", stats=st)


def buys(sec):
    return [s for s in sec["signals"] if s["side"] == "BUY"]


def test_hard_rules_block_active_buys(fx):
    ok, _, _ = live_build(fx)
    assert buys(ok) and any(s["actionable"] for s in buys(ok))
    sym = buys(ok)[0]["symbol"]
    for kw, code in ((dict(regime="RISK_OFF"), "REGIME_RISK_OFF"), (dict(regime="UNKNOWN"), "REGIME_UNKNOWN"),
                     (dict(nnb=True), "NO_NEW_BUYS"), (dict(paused=True), "PAUSED")):
        sec, _, _ = live_build(fx, **kw)
        assert buys(sec) and not any(s["actionable"] for s in buys(sec)), kw
        assert all(code in s["blocked_by"] and s["status"] == "ACTIVE" for s in buys(sec)), kw
    for lvl in ("SUSPECTED", "CONFIRMED"):
        sec, _, _ = live_build(fx, flags={sym: lvl})
        rows = [s for s in buys(sec) if s["symbol"] == sym]
        assert rows and all(not s["actionable"] and f"RED_FLAG_{lvl}" in s["blocked_by"] and s["red_flag_block"]
                            for s in rows)


def test_information_only_strategies_are_never_actionable_and_no_quantity_is_published(fx):
    sec, _, pst = live_build(fx, stats=None)
    assert sec["status"] == "NOT_AVAILABLE" and pst["status"] == "failed"
    assert sec["signals"] and all(s["status"] == "INFORMATION_ONLY" and not s["actionable"] for s in sec["signals"])
    txt = json.dumps(sec)
    assert '"quantity"' not in txt and '"qty"' not in txt


def test_open_signals_tracked_by_the_evening_run_only_and_idempotent(fx):
    sec, side, _ = live_build(fx, mode="evening", persist=True)
    doc = side[live.OPEN_FILE]
    assert doc["open"] and all(o["state"] == "VALID" for o in doc["open"])
    assert {(o["strategy"], o["symbol"]) for o in doc["open"]} == \
        {(s["strategy"], s["symbol"]) for s in buys(sec) if s["actionable"]}
    again, side2, _ = live_build(fx, mode="evening", persist=True, open_doc=doc)
    assert side2[live.OPEN_FILE]["open"] == doc["open"]                    # same close: nothing changes
    mor, side3, _ = live_build(fx, mode="morning", persist=True, open_doc=doc)
    assert side3 == {}                                                     # the morning run never writes it
    sym = doc["open"][0]["symbol"]
    flagged, _, _ = live_build(fx, mode="morning", open_doc=doc, flags={sym: "SUSPECTED"})
    o = [r for r in flagged["open_signals"] if r["symbol"] == sym]
    assert o and all("RED_FLAG_SUSPECTED" in r["blocked_by"] for r in o)


def test_open_signal_walks_forward_to_a_stop(fx):
    d = data_for(fx["store"], fx)
    eng = SignalEngine(d, CFG)
    cal = d.calendar
    x = d.series["SYN004"]
    i0 = x.pos[cal[-10]]
    x.o[i0 + 1] = x.c[i0] * 11                                  # AS-46: entered above the stop, else it is no trade
    o = {"symbol": "SYN004", "strategy": "ma_cross_20_50", "side": "BUY", "state": "VALID", "signal_at": cal[-10],
         "since": cal[-10], "entry_ref": None, "entry_date": None, "stop_loss": x.c[i0] * 10, "target": None,
         "last_close": x.c[i0], "last_date": cal[-10], "high_close": None, "sessions": 0}
    keep, closed = live.update_open([o], eng, {s["id"]: s for s in CFG["strategies"]}, cal[-1])
    assert keep == [] and closed[0]["state"] == "STOPPED" and closed[0]["since"] == cal[-9]
    assert closed[0]["entry_ref"] == round(x.o[i0 + 1], 4)                 # reference entry = next open


def test_open_signal_across_unadjusted_demerger_not_stopped(fx, tmp_path):
    """G125 (B1-1): a tracked signal whose window crosses an unadjusted demerger ex-date is closed with state_reason
    DEMERGER_UNADJUSTED on that date - never STOPPED on the false fall of the adjusted series. Control: the same
    SYNTHETIC fall without the store flag is a price exit (stop or reversal) on the ex-date."""
    cal = fx["cal"]
    ex = cal[-5]

    def walk(flagged):
        d = data_for(fx["store"], fx) if not flagged else AlgoData.from_store(
            _flagged_store(tmp_path, fx, {"SYN000": [f"DEMERGER_UNADJUSTED {ex}"]}), sectors=fx["sectors"],
            fixed_universe=fx["syms"], model=MODEL, bcfg=BCFG)
        x = d.series["SYN000"]
        for i in range(x.pos[ex], len(x.c)):                 # SYNTHETIC false fall: -62% from the ex-date on
            x.o[i], x.c[i] = x.o[i] * 0.38, x.c[i] * 0.38
        i0 = x.pos[cal[-10]]
        o = {"symbol": "SYN000", "strategy": "ma_cross_20_50", "side": "BUY", "state": "VALID", "signal_at": cal[-10],
             "since": cal[-10], "entry_ref": None, "entry_date": None, "stop_loss": x.c[i0] * 0.8, "target": None,
             "last_close": x.c[i0], "last_date": cal[-10], "high_close": None, "sessions": 0}
        return live.update_open([o], SignalEngine(d, CFG), {s["id"]: s for s in CFG["strategies"]}, cal[-1])

    keep, closed = walk(flagged=False)
    # control: the false fall closes it on the ex-date (this strategy's reversal rule fires first: EXITED)
    assert keep == [] and closed[0]["state"] in ("STOPPED", "EXITED") and closed[0]["since"] == ex
    keep, closed = walk(flagged=True)
    assert keep == [] and len(closed) == 1
    c = closed[0]
    assert c["state"] not in ("STOPPED", "EXITED") and c["since"] == ex                        # main: a price exit
    assert c["state"] == "DEMERGER_UNADJUSTED" and c["state_reason"].startswith(f"DEMERGER_UNADJUSTED {ex}")


def test_as46_an_open_at_or_below_the_stop_is_never_a_tracked_trade(fx):
    """AS-46: the next open is already at or below the signal's own stop -> CANCELLED / AT_OR_BELOW_STOP, as the paper
    sub-ledger and the backtest (at_or_below_stop); before, it was entered there and 'STOPPED' the same evening."""
    d = data_for(fx["store"], fx)
    eng, cal, x = SignalEngine(d, CFG), d.calendar, d.series["SYN004"]
    strats = {s["id"]: s for s in CFG["strategies"]}
    i = x.pos[cal[-9]]
    o = {"symbol": "SYN004", "strategy": "breakout_52w", "side": "BUY", "state": "VALID", "signal_at": cal[-10],
         "since": cal[-10], "entry_ref": None, "entry_date": None, "target": None, "last_close": x.c[i - 1],
         "last_date": cal[-10], "high_close": None, "sessions": 0}
    x.o[i] = round(x.o[i], 2)                                               # SYNTHETIC: an open on the paisa
    keep, closed = live.update_open([{**o, "stop_loss": x.o[i]}], eng, strats, cal[-1])
    c = closed[0]
    assert keep == [] and (c["state"], c["since"], c["entry_ref"], c["entry_date"], c["sessions"]) == \
        ("CANCELLED", cal[-9], None, None, 0) and c["state_reason"].startswith("AT_OR_BELOW_STOP: ")
    keep, closed = live.update_open([{**o, "stop_loss": round(x.o[i] - 0.01, 2)}], eng, strats, cal[-9])     # one paisa lower
    assert (keep + closed)[0]["entry_ref"] == round(x.o[i], 4) and (keep + closed)[0]["sessions"] == 1
    # recorded in the evening file as CANCELLED; the published row says STOPPED with the reason, so that a holding bought
    # on that day and marked with the strategy still gets its SELL alert (todays_list ALGO_STOPPED)
    sec, side, _ = live_build(fx, mode="evening", persist=True, open_doc={
        "asof": cal[-2], "open": [{**o, "signal_at": cal[-2], "since": cal[-2], "last_date": cal[-2],
                                   "last_close": x.c[x.pos[cal[-2]]], "stop_loss": 10 * x.c[x.pos[cal[-2]]]}], "closed": []})
    assert [q["state"] for q in side[live.OPEN_FILE]["closed"]] == ["CANCELLED"]
    row = [q for q in sec["open_signals"] if q["signal_at"] == cal[-2]]
    assert [q["state"] for q in row] == ["STOPPED"] and row[0]["state_reason"].startswith("AT_OR_BELOW_STOP: ")


def _flagged_store(tmp_path, fx, flags):
    """A copy of the module store whose manifest carries `flags` (prices unchanged)."""
    import shutil
    dst = tmp_path / "flagged"
    if not dst.exists():
        shutil.copytree(fx["store"], dst)
    man = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
    for s, fl in flags.items():
        man["symbols"][s]["flags"] = list(fl)
    (dst / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return dst


# ============================================================================ 04-1: a split / bonus re-bases the store
def _split_fx(fx, *, f=0.5, ex=None, recorded=True, flags=()):
    """The module data after a split of SYN000 on `ex`: the store re-bases the WHOLE adjusted series by f and records
    the event (recorded=False: a jump nobody explains)."""
    d = data_for(fx["store"], fx)
    x = d.series["SYN000"]
    for k in ("o", "h", "l", "c"):
        setattr(x, k, [q * f for q in getattr(x, k)])
    x.entry = {**x.entry, "flags": list(flags),
               "corporate_actions": {"status": "ok", "applied": [{"exDate": ex, "actionType": "BONUS", "factor": f}]
                                     if recorded else []}}
    return d


def _tracked(fx, x, day, *, stop=0.9, **kw):
    i = x.pos[day]
    return {"symbol": "SYN000", "strategy": "breakout_52w", "side": "BUY", "state": "VALID", "signal_at": day,
            "since": day, "entry_ref": None, "entry_date": None, "stop_loss": round(x.c[i] * stop, 2),
            "effective_stop": round(x.c[i] * stop, 2), "target": round(x.c[i] * 3, 2), "last_close": round(x.c[i], 4),
            "last_date": day, "high_close": None, "sessions": 0, "state_reason": "signal at the close"} | kw


STRATS = {s["id"]: s for s in CFG["strategies"]}


def test_open_signal_across_split_is_rebased_not_stopped(fx):
    """04-1 (critical): stop, target, entry and highest close follow the store's re-base on a 1:1 bonus. Before: the
    old stop met the halved price -> STOPPED -> a false SELL on a marked holding."""
    cal, ex = fx["cal"], fx["cal"][-2]
    st = {**STRATS, "breakout_52w": {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": None}}
    before = data_for(fx["store"], fx)
    o = _tracked(fx, before.series["SYN000"], cal[-6], stop=0.5)
    keep, closed = live.update_open([o], SignalEngine(before, CFG), st, cal[-3])
    assert len(keep) == 1 and closed == []
    want, _ = live.update_open(keep, SignalEngine(before, CFG), st, cal[-1])           # control: no split at all
    after = _split_fx(fx, ex=ex)
    got, closed = live.update_open(keep, SignalEngine(after, CFG), st, cal[-1])
    assert closed == [] and got[0]["state"] == "VALID" and "data_check" not in got[0]
    for k in ("stop_loss", "effective_stop", "target", "entry_ref", "high_close", "last_close"):
        assert got[0][k] == pytest.approx(want[0][k] * 0.5, abs=0.011), k
    assert f"split / bonus ex-date {ex}" in got[0]["state_reason"]
    again, _ = live.update_open(got, SignalEngine(after, CFG), st, cal[-1])            # a re-run changes nothing
    assert again == got


@pytest.mark.parametrize("case", ["unexplained", "residual", "no_series"])
def test_open_signal_with_an_unknown_factor_is_data_never_stopped(fx, case):
    """04-1 (lead's rule): a factor nobody recorded, a residual the factor does not explain, or a withheld adjusted
    series (NSE factor contradicted by the prices) -> DATA, no stop or exit decided; walked again next evening."""
    cal, ex = fx["cal"], fx["cal"][-2]
    o = _tracked(fx, data_for(fx["store"], fx).series["SYN000"], cal[-3])
    if case == "unexplained":
        d = _split_fx(fx, recorded=False)
    elif case == "residual":
        d = _split_fx(fx, f=1.0, ex=ex, recorded=False, flags=[f"CA_RESIDUAL_ABOVE_12PCT {ex}"])
        x = d.series["SYN000"]
        for i in range(x.pos[ex], len(x.c)):
            x.c[i] *= 0.4
    else:
        d = data_for(fx["store"], fx)
        del d.series["SYN000"]
    keep, closed = live.update_open([o], SignalEngine(d, CFG), STRATS, cal[-1])
    assert closed == [] and keep[0]["state"] == "VALID" and keep[0]["data_check"]
    assert keep[0]["stop_loss"] == o["stop_loss"] and keep[0]["last_date"] < ex
    row = live.open_row(keep[0], [])
    assert row["blocked_by"] == ["DATA_CHECK"] and row["state_reason"].startswith("DATA: ")
    keep, _ = live.update_open(keep, SignalEngine(data_for(fx["store"], fx), CFG), STRATS, cal[-3])   # explained again
    assert "data_check" not in keep[0]


# ============================================================================ validator + pipeline
def doc_with(sec, *, regime="RISK_ON", nnb=False, paused=False, red=()):
    return {"schema_version": "2.1", "data_asof": sec["asof"], "regime": {"state": regime},
            "freshness": {"no_new_buys": nnb, "no_new_buys_reasons": ["PAUSED"] if paused else []}, "paused": paused,
            "red_flags": [{"symbol": s, "level": "SUSPECTED"} for s in red], "algo": sec}


def test_validator_algo_invariants(fx):
    sec, _, _ = live_build(fx)
    flagged, paused, nnb, state = set(), False, False, "RISK_ON"
    assert v._check_algo(doc_with(sec), flagged, paused, nnb, state) == []
    act = next(s for s in buys(sec) if s["actionable"])
    assert any("actionable BUY despite" in e for e in v._check_algo(doc_with(sec), {act["symbol"]}, False, False, "RISK_ON"))
    assert any("actionable BUY despite" in e for e in v._check_algo(doc_with(sec), set(), False, False, "RISK_OFF"))
    bad = copy.deepcopy(sec)
    b = next(s for s in buys(bad) if s["actionable"])
    b["actionable"], b["blocked_by"] = False, []
    assert any("without blocked_by" in e for e in v._check_algo(doc_with(bad), set(), True, True, "RISK_ON"))
    bad2 = copy.deepcopy(sec)
    sid = bad2["signals"][0]["strategy"]
    next(x for x in bad2["strategies"] if x["id"] == sid)["status"] = "INFORMATION_ONLY"
    assert any("differs from its strategy" in e for e in v._check_algo(doc_with(bad2), set(), False, False, "RISK_ON"))
    bad3 = copy.deepcopy(sec)
    bad3["status"] = "NOT_AVAILABLE"
    assert any("NOT_AVAILABLE" in e for e in v._check_algo(doc_with(bad3), set(), False, False, "RISK_ON"))
    bad4 = copy.deepcopy(sec)
    next(s for s in buys(bad4))["risk_per_share"] = 1e6
    assert any("risk_per_share" in e for e in v._check_algo(doc_with(bad4), set(), False, False, "RISK_ON"))


def test_pipeline_publishes_algo_and_a_missing_stats_file_is_not_available_but_pass(tmp_path):
    e = H.env(tmp_path)
    res = H.run(e, mode="evening", persist=True)
    doc = res["doc"]
    assert v.validate(doc, require_version="2.1") == []
    assert doc["algo"]["asof"] == doc["data_asof"] and doc["pipeline_status"]["sources"]["algo_engine"]["status"] in ("ok", "failed")
    res2 = H.run(e, mode="morning", algo_stats_file=tmp_path / "no_such_algo_stats.json")
    d2 = res2["doc"]
    assert d2["algo"]["status"] == "NOT_AVAILABLE" and "missing" in d2["algo"]["reason"]
    assert not any(s["actionable"] and s["side"] == "BUY" for s in d2["algo"]["signals"])
    assert d2["pipeline_status"]["sources"]["algo_engine"]["status"] == "failed"
    assert v.validate(d2, require_version="2.1") == []


def test_as41_no_actionable_algo_buy_on_a_stock_that_left_the_index(tmp_path):
    """AS-41 (G141): while NSE's fresh Nifty 500 list has lost a stock and the reviewed file is not merged, an algo BUY on
    it is blocked as a rank BUY is; an incomplete removed list blocks every algo BUY. EXIT rows stay (D152 (5))."""
    e = H.env(tmp_path)
    stats = tmp_path / "stats_SYNTHETIC.json"
    stats.write_text(json.dumps({"run_date": "2026-12-09", "data_window": {"to": "2026-12-03"}, "labels": ["SYNTHETIC"], "strategies": {
        s["id"]: {"status": "ACTIVE", "status_reasons": [], "next_open": {}, "vwap": {}} for s in CFG["strategies"]
        if not s.get("research")}}), encoding="utf-8")

    def algo(universe=None):
        mp = Path(e["store"]) / "manifest.json"
        man = json.loads(mp.read_text(encoding="utf-8"))
        man.pop("universe", None)
        mp.write_text(json.dumps({**man, **({"universe": universe} if universe else {})}), encoding="utf-8")
        doc = H.run(e, mode="evening", algo_stats_file=stats)["doc"]
        assert v.validate(doc, require_version="2.1") == []
        return doc["algo"]

    base = algo()
    sym = next(s["symbol"] for s in buys(base) if s["actionable"])
    gone = {"status": "changed", "removed": [sym], "removed_count": 1, "checked_at_ist": "2026-12-03T19:00:00+05:30"}
    code = "UNIVERSE_REMOVED_PENDING_REVIEW"
    a = algo(gone)
    mine = [s for s in buys(a) if s["symbol"] == sym]
    assert mine and all(not s["actionable"] and code in s["blocked_by"] for s in mine)
    assert all(code not in s["blocked_by"] for s in a["signals"] if s["symbol"] != sym)
    exits = lambda q: [(s["symbol"], s["strategy"], s["actionable"]) for s in q["signals"] if s["side"] == "EXIT"]  # noqa: E731
    assert exits(a) == exits(base)
    short = algo({**gone, "removed_count": 2})
    assert not any(s["actionable"] for s in buys(short)) and all(code in s["blocked_by"] for s in buys(short))
    assert exits(short) == exits(base)


def test_algo_engine_error_never_stops_the_run(tmp_path, monkeypatch):
    from algo import live as L
    monkeypatch.setattr(L, "build", lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    e = H.env(tmp_path)
    doc = H.run(e, mode="morning")["doc"]
    assert doc["algo"]["status"] == "NOT_AVAILABLE" and "boom" in doc["algo"]["reason"]
    assert v.validate(doc, require_version="2.1") == []


def test_committed_algo_stats_file_is_labelled_and_complete():
    p = ENGINE / "config" / "algo_stats.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    # RN-3: research settings (algo.json "research": true) may be missing until the weekly algo-stats job runs
    # (shown NO_STATS, Information only); every other strategy must be in the file
    research = {x["id"] for x in CFG["strategies"] if x.get("research")}
    assert {x["id"] for x in CFG["strategies"]} - research <= set(s["strategies"]) <= {x["id"] for x in CFG["strategies"]}
    assert s["run_date"] and s["engine_sha"] and s["data_window"]["from"] and s["data_window"]["to"]
    labels = " ".join(s["labels"])
    assert "SURVIVORSHIP_BIASED" in labels or s["data_window"]["past_members_loaded"] > 0
    assert "BENCHMARK" in labels
    for sid, r in s["strategies"].items():
        assert r["status"] in ("ACTIVE", "INFORMATION_ONLY")
        # 03-4, 04-3: a data problem of the run can only take a passed strategy down, never up
        down = {"SECTOR_HISTORY_MISSING", "MEMBERSHIP_STALE"} & set(r["status_reasons"])
        want = "INFORMATION_ONLY" if down else ab.activation(r["next_open"], s["activation"], r["side"],
                                                             research=sid in research)[0]
        assert r["status"] == want, sid
        assert set(("next_open", "vwap")) <= set(r)


# ============================================================================ W3b inputs: benchmarks, past members, cash
def test_benchmark_dir_loads_the_w3b_niftyindices_files_and_refuses_a_changed_file(tmp_path):
    from algo.data import load_benchmark_dir, merge_benchmarks
    real = ENGINE / "config" / "benchmarks"
    b = load_benchmark_dir(real)
    assert b["problems"] == []
    assert b["TRI"]["NIFTY 50"]["points"] and b["PRICE"]["NIFTY 50"]["points"]
    assert min(b["PRICE"]["NIFTY 50"]["points"]) <= "2021-01-04" and len(b["weekend_sessions"]) >= 7   # AUD-B-02
    idx = merge_benchmarks({"Nifty 50": {"dates": [], "close": []}}, b)
    assert idx["Nifty 50 TRI"]["kind"] == "TRI" and idx["Nifty 50"]["dates"][0] <= "2021-01-04"
    import shutil
    shutil.copytree(real, tmp_path / "bm")
    p = tmp_path / "bm" / "nifty50_tri.csv"
    p.write_text(p.read_text(encoding="utf-8").replace("24632.06", "24632.07"), encoding="utf-8")
    b2 = load_benchmark_dir(tmp_path / "bm")
    assert "NIFTY 50" not in b2["TRI"] and any("sha256" in x for x in b2["problems"])


def test_past_members_load_ok_and_partial_and_skip_without_adj(fx, tmp_path):
    import shutil
    root = tmp_path / "pm_store"
    shutil.copytree(fx["store"], root)
    pm = root / "past_members"
    (pm / "raw").mkdir(parents=True)
    (pm / "adj").mkdir()
    src = fx["store"]
    for sym, st in (("SYN000", "OK"), ("SYN001", "PARTIAL"), ("SYN002", "OK")):
        name = "OLD" + sym[3:]
        shutil.copy(store.raw_path(src, sym), pm / "raw" / f"{name}.csv.gz")
        if sym != "SYN002":                                   # SYN002's copy has no adj file -> skipped
            shutil.copy(store.adj_path(src, sym), pm / "adj" / f"{name}.csv.gz")
    (pm / "manifest.json").write_text(json.dumps({"symbols": {
        "OLD000": {"status": "OK", "flags": []}, "OLD001": {"status": "PARTIAL", "flags": [],
                                                           "series_unresolved_dates": [fx["cal"][5]]},
        "OLD002": {"status": "OK", "flags": []}}}), encoding="utf-8")
    d = AlgoData.from_store(root, sectors=fx["sectors"], fixed_universe=fx["syms"] + ["OLD000", "OLD001", "OLD002"],
                            model=MODEL, bcfg=BCFG)
    assert d.past_members_found and {"OLD000", "OLD001"} <= set(d.series) and "OLD002" not in d.series
    assert d.series["OLD001"].entry["past_member_status"] == "PARTIAL" and d.series["OLD001"].entry["status"] == "ok"
    assert d.past_members_skipped == [{"symbol": "OLD002", "reason": "no adj file (corporate actions unverified)"}]
    assert "OLD000" in d.eligible(fx["cal"][300])
    assert d.calendar == data_for(fx["store"], fx).calendar        # past members never change the calendar


def test_idle_cash_earns_the_point_in_time_yield(fx):
    d = data_for(fx["store"], fx)
    eng = SignalEngine(d, CFG)
    days = d.calendar[300:320]
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=ab.costs_tax.load_constants(),
              pay_tax=False, max_wait=5, regime=None)
    flat = ab.simulate(eng, strat("ma_cross_20_50"), days, {}, **kw)
    paid = ab.simulate(eng, strat("ma_cross_20_50"), days, {}, cash_rate=lambda day: 0.0365, **kw)
    cal_days = (dt.date.fromisoformat(days[-1]) - dt.date.fromisoformat(days[0])).days
    assert flat["curve"][-1][1] == 1e6 and flat["cash_interest_inr"] == 0
    # simple interest per calendar day on a growing balance: about 1e6 x 0.0365 x days / 365 (compounding per session)
    assert paid["cash_interest_inr"] == pytest.approx(1e6 * 0.0001 * cal_days, rel=0.01)


def test_regime_gate_blocks_new_entries_only(fx):
    d = data_for(fx["store"], fx)
    eng = SignalEngine(d, CFG)
    days = d.calendar[300:330]
    sym = "SYN003"
    sig = {days[0]: [{"symbol": sym, "stop": d.series[sym].c[300] * 0.5, "target": None, "strength": 1.0}],
           days[5]: [{"symbol": "SYN004", "stop": d.series["SYN004"].c[305] * 0.5, "target": None, "strength": 1.0}]}

    class Gate:
        def state(self, day):
            return "RISK_ON" if day <= days[2] else "RISK_OFF"
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=ab.costs_tax.load_constants(),
              pay_tax=False, max_wait=5)
    st = {**strat("ma_cross_20_50"), "time_exit_sessions": 8}       # force an exit while RISK_OFF
    r = ab.simulate(eng, st, days, sig, regime=Gate(), **kw)
    assert r["cancelled"]["regime"] == 1                               # the RISK_OFF day's signal
    assert [t["symbol"] for t in r["trades"]] == [sym]
    assert r["trades"][0]["exit_date"] > days[2]                       # the exit was not blocked by RISK_OFF


# ============================================================================ G067 (OH-5): R1 evidence per strategy
R1_LABELS = ("Insufficient history", "Information only", "Actionable (passed evidence bar)")


def test_stats_carry_r1_evidence(fx, tmp_path):
    """SYNTHETIC store. Every strategy record carries the R1 bar (evidence.t_stat / dsr / placebo_percentile / label)
    on its post-tax next_open monthly excess vs the NIFTY 50 TRI (EXIT: the edge after the signal vs the universe);
    every BUY variant keeps its post-tax monthly series; the label is information only (the activation is the
    algo.json rule, unchanged); placebos are reused from the cache when the key matches and do not depend on the
    number of workers."""
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date="2026-12-09")
    out = tmp_path / "stats.json"
    a = ab.run(fx["store"], out_path=out, placebos=5, workers=1, **kw)
    ev_ = a["evidence"]
    assert ev_["bar"]["t_min"] == 3.0 and ev_["bar"]["dsr_min"] == 0.95 and ev_["bar"]["placebo_pct_min"] == 95.0
    mt = ev_["trials"]["model"]
    assert mt["status"] == "OK" and mt["source"] == "website/data/performance_evidence.json"
    # RN-3: + one 'half at 1R' comparison run per BUY strategy without its own scale_out block (G165)
    n_cmp = sum(1 for x in CFG["strategies"] if x["side"] == "BUY" and not x.get("scale_out"))
    assert ev_["trials"]["scale_out_compare_runs"] == n_cmp
    assert ev_["trials"]["algo_runs_in_this_file"] == len(CFG["strategies"]) * 2 + n_cmp
    assert ev_["trials"]["n_trials"] == mt["n_trials"] - mt["algo_rows"] + len(CFG["strategies"]) * 2 + n_cmp
    assert ev_["placebos"]["n"] == 5 and ev_["placebos"]["reused_from_cache"] is False
    computed = 0
    for sid, rec in a["strategies"].items():
        e = rec["evidence"]
        for k in ("t_stat", "dsr", "placebo_percentile", "label"):
            assert k in e, (sid, k)
        assert e["label"] in R1_LABELS and e["effect"].startswith("information only")
        assert e["n_trials"] == ev_["trials"]["n_trials"]
        assert rec["status"] == ab.activation(rec["next_open"], a["activation"], rec["side"],
                                             research=rec["research"])[0], sid
        if rec["side"] == "BUY":
            for var in ("next_open", "vwap"):
                m = rec[var]["monthly_return_post_tax"]
                assert m and all(len(k) == 7 for k in m), (sid, var)
        if e["status"] == "OK":
            computed += 1
            assert e["label"] == "Insufficient history" and e["tests"]["length"] is False   # < 10 years: honest
            assert isinstance(e["t_stat"], float) and e["placebo_runs"] == len(e["placebo_values"]) > 0
            assert 0 <= e["placebo_percentile"] <= 100
            assert e["tier"] in ("PROVISIONAL_LT_10Y_NOT_PASSED", "PROVISIONAL_LT_10Y_PASSED")
            assert e["bootstrap_range_yearly_excess"]["level"] == 0.9 and e["per_year"]
    assert computed >= 3
    # latest.json algo.strategies[].evidence: the numbers without the placebo values; None for an older stats file
    for sid, rec in a["strategies"].items():
        lv = live._evidence_view(rec, a)
        assert lv["label"] == rec["evidence"]["label"] and lv["t_stat"] == rec["evidence"]["t_stat"]
        assert lv["placebo_percentile"] == rec["evidence"]["placebo_percentile"] and "placebo_values" not in lv
        assert lv["effect"].startswith("information only") and "algo_stats.json" in lv["source"]
    assert live._evidence_view({"next_open": {}}, a) is None
    # the file on disk = the result; a second run with the same key reuses the placebo values (no re-run)
    assert json.loads(out.read_text(encoding="utf-8"))["stats_hash"] == a["stats_hash"]
    b = ab.run(fx["store"], out_path=out, placebos=5, workers=2, **kw)
    assert b["evidence"]["placebos"]["reused_from_cache"] is True and b["strategies"] == a["strategies"]
    # a fresh run with 2 workers gives the same placebo values as 1 worker (seeded per strategy and run)
    c = ab.run(fx["store"], out_path=tmp_path / "other.json", placebos=5, workers=2, **kw)
    assert c["evidence"]["placebos"]["reused_from_cache"] is False and c["strategies"] == a["strategies"]
    # without placebos: the placebo number is missing and its test never passed by default
    d = ab.run(fx["store"], placebos=0, **kw)
    for rec in d["strategies"].values():
        e = rec["evidence"]
        assert e["placebo_percentile"] is None and e["placebo_values"] is None
        if e["status"] == "OK":
            assert e["tests"]["placebo"] is False


def test_as43_placebo_cache_key_follows_the_costs(fx, tmp_path, monkeypatch):
    """AS-43: placebo runs pay costs_tax.json's costs and tax, so a changed figure there (here the slippage assumption,
    SYNTHETIC) is a new key: old placebo values are not reused against a run at the new costs."""
    import costs_tax
    old = costs_tax.load_constants()
    new = copy.deepcopy(old)
    new["trading_costs_equity_delivery_nse"]["slippage_rate_assumption"][-1]["value"]["top_100"] *= 2
    cfg = {**CFG, "strategies": [strat("ma_cross_20_50")]}
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date="2026-12-09", cfg=cfg, placebos=2,
              out_path=tmp_path / "stats.json")
    pl = lambda: ab.run(fx["store"], **kw)["evidence"]["placebos"]  # noqa: E731
    first, again = pl(), pl()
    assert again["reused_from_cache"] is True and again["cache_key"] == first["cache_key"]
    monkeypatch.setattr(costs_tax, "load_constants", lambda path=None: new)
    changed = pl()
    assert changed["reused_from_cache"] is False and changed["cache_key"] != first["cache_key"]


def _bench(folder, bump: float = 0.0):
    """SYNTHETIC benchmark folder in the W3b manifest format: one NIFTY 50 price file."""
    import hashlib
    folder.mkdir(parents=True, exist_ok=True)
    days = [dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(30)]
    body = "date,close\n" + "".join(f"{d.isoformat()},{20000 + i + (bump if i == 29 else 0)}\n" for i, d in enumerate(days))
    (folder / "nifty50_price.csv").write_text(body, encoding="utf-8")
    sha = hashlib.sha256((folder / "nifty50_price.csv").read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps({"page": "SYNTHETIC", "files": {
        "nifty50_price.csv": {"index_name": "Nifty 50", "kind": "PRICE", "sha256": sha}}}), encoding="utf-8")
    return folder


def test_g360_placebo_cache_key_follows_the_benchmark_files(fx, tmp_path, monkeypatch):
    """G360: the placebo runs use the benchmark files (the regime gate reads NIFTY 50 from them), so another file is a new
    key; a file that is refused (its sha256 is not the manifest's) is another key too; the same files keep the key."""
    cfg = {**CFG, "strategies": [strat("ma_cross_20_50")]}
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date="2026-12-09", cfg=cfg, placebos=2,
              out_path=tmp_path / "stats.json", bench_dir=tmp_path / "bench")
    pl = lambda: ab.run(fx["store"], **kw)["evidence"]["placebos"]  # noqa: E731
    monkeypatch.setattr(ab, "REPO", tmp_path)             # G129: a benchmark folder outside the repository is refused
    _bench(tmp_path / "bench")
    first, again = pl(), pl()
    assert again["reused_from_cache"] is True and again["cache_key"] == first["cache_key"]
    _bench(tmp_path / "bench", bump=5.0)
    changed = pl()
    assert changed["reused_from_cache"] is False and changed["cache_key"] != first["cache_key"]
    with open(tmp_path / "bench" / "nifty50_price.csv", "a", encoding="utf-8") as fh:
        fh.write("2024-02-15,20100\n")
    refused = pl()
    assert refused["cache_key"] not in (first["cache_key"], changed["cache_key"])


def test_r1_placebo_of_a_strategy_identical_to_its_placebo_scores_50(tmp_path):
    """Known answer: when every stock has the SAME prices, a random-entry run is the real run with other names, so
    every placebo statistic ties with the real one and the percentile is exactly 50 (ties count half)."""
    import shutil
    info = bf.write_store(tmp_path / "s", n_syms=12, n_sessions=420, seed=11)
    syms = info["symbols"]
    src = syms[0]
    for kind in (store.raw_path, store.adj_path):
        for sy in syms[1:]:
            shutil.copyfile(kind(tmp_path / "s", src), kind(tmp_path / "s", sy))
    res = ab.run(tmp_path / "s", fixed_universe=syms, sectors={s: "Synthetic" for s in syms}, warmup=260,
                 run_date="2026-12-09", placebos=4)
    seen = 0
    for sid, rec in res["strategies"].items():
        e = rec["evidence"]
        if e["status"] == "OK" and e["placebo_values"]:
            seen += 1
            assert e["placebo_percentile"] == 50.0, (sid, e["placebo_values"], e["mean_excess_annual"])
    assert seen >= 2


def test_r1_evidence_that_cannot_be_computed_is_shown_not_a_crash(monkeypatch):
    """A statistic the evidence kit refuses (e.g. a non-positive PSR variance term) makes that strategy NOT_COMPUTED
    with the reason; the weekly job goes on."""
    from research import evidence as ev_
    def boom(*a, **k):
        raise ValueError("non-positive variance term in PSR (check skew/kurtosis)")
    monkeypatch.setattr(ev_, "evaluate", boom)
    xs = [("2024-0%d" % m, 0.01 * (-1) ** m) for m in range(1, 9)]
    e = ab.strategy_evidence(xs, None, n_trials=40, var_trial_sr=0.01, placebo_values=[0.0, 0.1], n50_curve=[],
                             basis="SYNTHETIC")
    assert e["status"] == "NOT_COMPUTED" and "non-positive variance" in e["reason"]
    assert e["label"] == "Insufficient history" and e["dsr"] is None and e["placebo_runs"] == 2
    few = ab.strategy_evidence(xs[:3], None, n_trials=40, var_trial_sr=0.01, placebo_values=None, n50_curve=[],
                               basis="SYNTHETIC")
    assert few["status"] == "NOT_COMPUTED" and few["t_stat"] is None


# ============================================================================ RN-3: G164 Turtle 50/20, G165 scale-out,
# ============================================================================ G153 losing streaks, research rows, G220
def _turtle_series():
    """SYNTHETIC: 60 flat bars (high 101, low 99), a breakout close 105 (bar 60), 25 bars at 110 (high 111, low 109),
    a close 108 below the prior 20-day low 109 (bar 86), then a climb to 115 (bar 90, a new 50-day high)."""
    closes = [100.0] * 60 + [105.0] + [110.0] * 25 + [108.0] + [109.0, 110.0, 111.0] + [115.0]
    highs = [c + 1 for c in closes]
    lows = [c - 1 for c in closes]
    return mk_series(closes, highs=highs, lows=lows, opens=closes), closes


def test_turtle_50_20_entry_and_exit_known_answer():
    x, closes = _turtle_series()
    ind = S.build_indicators(x)
    t = strat("turtle_50_20")
    assert t["research"] is True and t["params"] == {"entry_lookback": 50, "volume_filter": False, "exit_lookback": 20}
    hits = [i for i in range(len(closes)) if S.entry_signal(t, x, ind, i, {})]
    assert hits[0] == 60                                   # close 105 > prior 50-day high 101, flat volume allowed
    sig = S.entry_signal(t, x, ind, 60, {})
    assert sig["stop"] == 99.0                             # Jay's exact rule: sizing on the prior 20-day low
    assert S.entry_signal(strat("donchian_55"), x, ind, 60, {}) is None     # volume filter: flat volume -> no signal
    # the hard-stop setting sizes on the HIGHER of the 20-day low and close - 2 x ATR(14)
    sig_b = S.entry_signal(strat("turtle_50_20_stop"), x, ind, 60, {})
    assert sig_b["stop"] == pytest.approx(max(99.0, 105.0 - 2 * ind["atr14"][60]))
    # exit: close 108 below the prior 20-day low 109 -> the whole position (EXITED), never a partial
    pos = {"stop": 99.0, "target": None, "high_close": 110.0, "sessions": 26, "entry_price": 106.0}
    assert S.exit_check(t, x, ind, 85, {}, dict(pos)) is None
    res = S.exit_check(t, x, ind, 86, {}, dict(pos))
    assert res[0] == "EXITED" and "20-day Donchian low 109.00" in res[1]


def test_turtle_reentry_on_next_50_day_high():
    x, closes = _turtle_series()
    ind = S.build_indicators(x)
    t = strat("turtle_50_20")
    assert S.entry_signal(t, x, ind, 90, {}) is not None   # 115 > prior 50-day high 111: a new signal, no cool-down
    assert S.entry_signal(t, x, ind, 89, {}) is None       # 111 is not above the prior high 111


def test_donchian_55_unchanged_by_params(fx):
    d = data_for(fx["store"], fx)
    base = strat("donchian_55")
    explicit = {**base, "params": {"entry_lookback": 55, "volume_filter": True, "exit_lookback": 20}}
    n = 0
    for sym in fx["syms"][:8]:
        x, ind = d.series[sym], S.build_indicators(d.series[sym])
        for i in range(len(x.c)):
            a, b = S.entry_signal(base, x, ind, i, {}), S.entry_signal(explicit, x, ind, i, {})
            assert a == b
            n += a is not None
            pos = {"stop": x.c[i] * 0.5, "target": None, "high_close": x.c[i], "sessions": 1}
            assert S.exit_check(base, x, ind, i, {}, dict(pos)) == S.exit_check(explicit, x, ind, i, {}, dict(pos))
    assert n > 0


def test_scale_out_sells_half_at_1r_known_answer():
    x = mk_series([100.0] * 30 + [109.0, 110.0, 111.0], highs=[101.0] * 30 + [110.0, 111.0, 112.0],
                  lows=[99.0] * 30 + [108.0, 109.0, 110.0])
    ind = S.build_indicators(x)
    h = strat("donchian_55_half_1r")
    assert h["scale_out"] == {"at_r": 1.0, "fraction": 0.5, "trail": {"type": "atr_from_highest_close", "mult": 2.0}}
    pos = {"stop": 90.0, "stop0": 90.0, "target": None, "high_close": 109.0, "sessions": 1, "entry_price": 100.0}
    assert S.scale_out_trigger(h, pos) == 110.0            # entry 100 + 1 x (100 - 90)
    assert S.exit_check(h, x, ind, 30, {}, dict(pos)) is None          # close 109 < 110
    res = S.exit_check(h, x, ind, 31, {}, dict(pos, high_close=110.0))
    assert res[0] == "SCALE_OUT" and "sell 50%" in res[1]
    # whole-exit rules win over the partial on the same close (stop first)
    assert S.exit_check(h, x, ind, 31, {}, dict(pos, stop=110.5, high_close=110.0))[0] == "STOPPED"
    # a strategy without the block never scales out
    assert S.exit_check(strat("donchian_55"), x, ind, 31, {}, dict(pos, high_close=110.0)) is None


def test_trailing_stop_never_moves_down():
    x = mk_series([100.0] * 30 + [120.0, 112.0, 140.0, 101.0], highs=[101.0] * 30 + [121.0, 125.0, 141.0, 130.0],
                  lows=[99.0] * 30 + [110.0, 100.0, 120.0, 95.0])
    ind = S.build_indicators(x)
    h = strat("donchian_55_half_1r")
    pos = {"stop": 90.0, "stop0": 90.0, "target": None, "high_close": 120.0, "sessions": 5, "entry_price": 100.0,
           "scaled": True}
    seen = []
    for i in (30, 31, 32):
        pos["high_close"] = max(pos["high_close"], x.c[i])
        res = S.exit_check(h, x, ind, i, {}, pos)
        seen.append(pos["stop"])
        assert pos["stop"] >= max(100.0, pos["high_close"] - 2 * ind["atr14"][i]) - 1e-9
    assert seen == sorted(seen) and seen[0] >= 100.0       # never below the entry once half is sold, never lowered
    res = S.exit_check(h, x, ind, 33, {}, pos)             # close 101 below the raised stop -> the rest is sold
    assert res[0] == "STOPPED" and "raised stop" in res[1]


def test_scale_out_both_legs_pay_costs_and_tax(fx, monkeypatch):
    import costs_tax
    d = data_for(fx["store"], fx)
    eng = SignalEngine(d, CFG)
    days = d.calendar[260:]
    sigs = {}
    for day in days:
        for hh in eng.signals_on(day, ["donchian_55"]):
            sigs.setdefault(day, []).append(hh)
    calls, rows = [], []
    real_cost, real_tax = costs_tax.trade_cost, costs_tax.fy_tax

    def cost(side, *a, **k):
        calls.append(side)
        return real_cost(side, *a, **k)

    def tax(realised, **k):
        rows.extend(realised)
        return real_tax(realised, **k)
    monkeypatch.setattr(costs_tax, "trade_cost", cost)
    monkeypatch.setattr(costs_tax, "fy_tax", tax)
    half = {**strat("donchian_55"), "scale_out": CFG["research"]["scale_out_compare"]}
    kw = dict(variant="next_open", capital=1_000_000.0, sizing=CFG["sizing"], costs=costs_tax.load_constants(),
              max_wait=5, regime=None, cash_rate=None)
    res = ab.simulate(eng, half, days, sigs, pay_tax=True, **kw)
    scaled = [t for t in res["trades"] if t["scaled_out"]]
    assert scaled, "the SYNTHETIC store must give at least one trade that reached 1R"
    sells = calls.count("sell")
    # each partial leg is a separate sale with its own costs (a position still open at the end may have sold its half)
    assert len(res["trades"]) + len(scaled) <= sells <= len(res["trades"]) + len(scaled) + res["open_at_end"]
    assert len(rows) == sells                              # ... and its own realised row for the FY tax
    whole = ab.simulate(eng, strat("donchian_55"), days, sigs, pay_tax=True, **kw)
    assert not any(t["scaled_out"] for t in whole["trades"])


def test_losing_streak_known_answer():
    assert ab.max_losing_streak([5, -1, -2, 0, 3, -4, -1]) == 3        # a scratch (0) counts as a loss
    assert ab.max_losing_streak([]) == 0
    tr = [{"symbol": f"S{k}", "exit_date": f"2025-01-{k + 1:02d}", "net_pnl_inr": v}
          for k, v in enumerate([5, -1, -2, -3, 4, -1, -1])]
    a = ab.losing_streak_stats(tr, key="x:next_open", draws=200)
    b = ab.losing_streak_stats(list(reversed(tr)), key="x:next_open", draws=200)
    assert a == b                                          # exit order is rebuilt from the dates; seeded draws
    assert a["max_losing_streak"] == 3 and a["losses"] == 5 and 1 <= a["p95_losing_streak"] <= 5
    allloss = ab.losing_streak_stats([dict(t, net_pnl_inr=-1) for t in tr], key="y", draws=50)
    assert allloss["max_losing_streak"] == allloss["p95_losing_streak"] == 7
    assert ab.losing_streak_stats([], key="z")["p95_losing_streak"] is None


def test_backtest_writes_streaks_compare_and_research_rows(fx):
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date="2026-12-09")
    a = ab.run(fx["store"], **kw)
    for sid, rec in a["strategies"].items():
        assert rec["research"] == bool(strat(sid).get("research"))
        if rec["side"] != "BUY":
            continue
        ls = rec["next_open"]["losing_streak"]
        assert ls["trades"] == rec["next_open"]["trades"] and isinstance(ls["max_losing_streak"], int)
        if strat(sid).get("scale_out"):
            assert "scale_out_compare" not in rec
        else:
            c = rec["scale_out_compare"]
            assert c["whole_exit"]["cagr_pct_post_tax"] == rec["next_open"]["cagr_pct_post_tax"]
            assert set(c["half_at_1r"]) >= {"cagr_pct_post_tax", "max_drawdown_pct_post_tax", "profit_factor",
                                            "avg_r_multiple", "tax_paid_inr"}
            assert c["effect"].startswith("research only")
        if rec["research"]:
            assert rec["status"] == "INFORMATION_ONLY" and rec["status_reasons"][0] == "RESEARCH_SETTING"


def test_research_setting_is_never_active():
    rule = CFG["activation"]
    good = {"expectancy_inr": 10.0, "profit_factor": 1.3, "trades": 60, "max_drawdown_pct_post_tax": -35.0,
            "last_12m": {"net_return_pct": -9.0, "net_return_without_interest_pct": 0.1}}
    assert ab.activation(good, rule, "BUY", research=True) == ("INFORMATION_ONLY", ["RESEARCH_SETTING"])
    assert ab.activation(None, rule, "BUY", research=True) == ("INFORMATION_ONLY", ["RESEARCH_SETTING", "NO_STATS"])


def test_live_research_rows_information_only_even_if_the_stats_file_says_active(fx):
    sec, _, _ = live_build(fx)                             # the helper's stats mark EVERY strategy ACTIVE
    rows = {r["id"]: r for r in sec["strategies"]}
    for sid in ("turtle_50_20", "turtle_50_20_stop", "donchian_55_half_1r"):
        assert rows[sid]["status"] == "INFORMATION_ONLY" and rows[sid]["research"] is True
        assert rows[sid]["status_reasons"][0] == "RESEARCH_SETTING"
    assert not any(s["actionable"] for s in sec["signals"] if rows[s["strategy"]]["research"])
    assert v._check_algo(doc_with(sec), set(), False, False, "RISK_ON") == []
    bad = copy.deepcopy(sec)
    next(r for r in bad["strategies"] if r["id"] == "turtle_50_20")["status"] = "ACTIVE"
    assert any("research setting" in e for e in v._check_algo(doc_with(bad), set(), False, False, "RISK_ON"))


# ---------------------------------------------------------------------------- G220 (algo half): no clock default
def test_algo_backtest_run_needs_a_run_date_and_the_cli_date_is_ist(fx):
    with pytest.raises(ValueError, match="run_date is required"):
        ab.run(fx["store"], fixed_universe=fx["syms"], sectors=fx["sectors"], warmup=260, run_date=None)
    utc = dt.timezone.utc
    assert ab.today_ist(dt.datetime(2026, 12, 18, 20, 0, tzinfo=utc)) == "2026-12-19"   # 01:30 IST next day
    assert ab.today_ist(dt.datetime(2026, 12, 18, 18, 29, tzinfo=utc)) == "2026-12-18"  # 23:59 IST


ALGO_CLOCK_CALLS = {("ab", "run"): "run_date", ("algo_backtest", "run"): "run_date"}


def _unpinned_algo(path):
    import ast
    bad = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                and (n.func.value.id, n.func.attr) in ALGO_CLOCK_CALLS):
            if not any(k.arg in (ALGO_CLOCK_CALLS[(n.func.value.id, n.func.attr)], None) for k in n.keywords):
                bad.append(f"{path.name}:{n.lineno}")
    return bad


def test_no_algo_backtest_run_call_without_run_date(tmp_path):
    """G220 guard, algo side: every test call of algo_backtest.run passes run_date= (or **kw that carries it)."""
    bad = []
    for p in sorted(Path(__file__).parent.glob("test_*.py")):
        bad += _unpinned_algo(p)
    assert not bad, "ab.run( without run_date=: " + ", ".join(bad)
    f = tmp_path / "t.py"
    f.write_text("ab.run(s,\n  warmup=1)\nab.run(s, run_date='2026-12-09')\nab.run(s, **kw)\n")
    assert _unpinned_algo(f) == ["t.py:1"]


# ============================================================================ 04-2: a dividend ex-date is no stop
def _payout_fx(fx, *, ex, share=0.2, text=None, sym="SYN000"):
    """The module data with a dividend of `share` x the T-1 close on `ex`: every price from the ex-date falls by it."""
    d = data_for(fx["store"], fx)
    x = d.series[sym]
    i = x.pos[ex]
    amt = round(share * x.raw_pc[[b["date"] for b in x.raw_pc].index(ex) - 1]["close"], 2)
    for k in ("o", "h", "l", "c"):
        v = getattr(x, k)
        setattr(x, k, v[:i] + [q * (1 - share) for q in v[i:]])
    x.entry = {**x.entry, "ca_checked_through": fx["cal"][-1], "corporate_actions": {
        "status": "ok", "applied": [], "dividend_lookup": {"status": "ok"},
        "dividend_events": [{"exDate": ex, "actionType": "DIVIDEND",
                             "purpose": text or f"Special Dividend - Rs {amt} Per Share"}]}}
    return d


@pytest.mark.parametrize("sid", ["breakout_52w", "donchian_55"])
def test_special_dividend_ex_date_is_not_a_stop(fx, sid):
    """04-2: the levels fall by the payout (G158), and a channel exit that is only the payout is no exit. Before:
    STOPPED / EXITED -> a false SELL on a marked holding."""
    cal, ex = fx["cal"], fx["cal"][-2]
    st = {**STRATS, sid: {**STRATS[sid], "time_exit_sessions": None}}
    plain = data_for(fx["store"], fx)
    o = _tracked(fx, plain.series["SYN000"], cal[-4], stop=0.9, strategy=sid)
    if live.update_open([o], SignalEngine(plain, CFG), st, cal[-1])[1]:
        pytest.skip("the SYNTHETIC control itself exits")
    keep, closed = live.update_open([o], SignalEngine(_payout_fx(fx, ex=ex), CFG), st, cal[-1])
    assert closed == [] and keep[0]["stop_loss"] == pytest.approx(0.8 * o["stop_loss"], abs=0.02)
    assert f"dividend ex-date {ex}" in keep[0]["state_reason"] and live.open_row(keep[0], [])["blocked_by"] == []
    d = _payout_fx(fx, ex=ex)                       # control: a real fall on top of the payout is still a stop
    d.series["SYN000"].c[-1] *= 0.7
    _, closed = live.update_open([o], SignalEngine(d, CFG), st, cal[-1])
    assert closed[0]["state"] in ("STOPPED", "EXITED") and closed[0]["since"] == cal[-1]


def test_a_payout_without_an_amount_pauses_the_exits_only_for_the_watch_sessions(fx):
    """04-2 (ST13-B2-6): an unread amount -> DATA for model.json cash_event_unread_watch_sessions sessions, then the
    rules compare again."""
    cal, n = fx["cal"], int(MODEL["cash_event_unread_watch_sessions"])
    ex = cal[-n - 3]
    eng = SignalEngine(_payout_fx(fx, ex=ex, text="Distribution Per Unit"), CFG)
    o = _tracked(fx, data_for(fx["store"], fx).series["SYN000"], cal[-n - 5], stop=0.9)
    keep, closed = live.update_open([o], eng, STRATS, cal[-6])
    assert closed == [] and keep[0]["last_date"] == cal[-6] and "no amount" in keep[0]["data_check"]
    again, _ = live.update_open(keep, eng, STRATS, cal[-6])
    assert again == keep                                                  # the morning run says the same
    _, closed = live.update_open(keep, eng, STRATS, cal[-1])
    assert closed and closed[0]["since"] > cal[-6]


def test_payout_alone_is_no_exit_signal(fx):
    """04-2: a 52-week low that exists only because of the payout is no EXIT ('avoid') signal."""
    ex = fx["cal"][-2]
    d0 = data_for(fx["store"], fx)
    sym = min(SignalEngine(d0, CFG).eligible(ex))
    x0 = d0.series[sym]
    share = 1 - 0.97 * min(x0.c) / x0.c[x0.pos[ex]]            # deep enough for a 52-week low on the raw prices
    st = STRATS["low52_breakdown"]
    eng = SignalEngine(_payout_fx(fx, ex=ex, share=share, sym=sym), {**CFG, "strategies": [st]})
    x, i = eng.d.series[sym], eng.d.series[sym].pos[ex]
    assert sym in eng.eligible(ex) and S.entry_signal(st, x, eng.ind(sym), i, {})
    assert sym not in {h["symbol"] for h in eng.signals_on(ex)}
    x.entry = {**x.entry, "corporate_actions": {"status": "ok", "dividend_events": []}}       # control: a real fall
    assert sym in {h["symbol"] for h in SignalEngine(eng.d, {**CFG, "strategies": [st]}).signals_on(ex)}


def test_simulate_credits_dividends(fx):
    """04-2 (rule 6C-M1): the holder of the previous close gets the dividend on the ex-date, the stop falls by it, and
    the post-tax account pays the slab tax on it."""
    cal = fx["cal"]
    days, ex = cal[-12:], cal[-6]
    d = _payout_fx(fx, ex=ex, share=0.2)
    x = d.series["SYN000"]
    st = {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": None, "target": None}
    sig = {days[0]: [{"symbol": "SYN000", "stop": 0.85 * x.c[x.pos[days[0]]], "target": None}]}
    import costs_tax
    costs = costs_tax.load_constants()
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=costs, max_wait=5, regime=None)
    pre = ab.simulate(SignalEngine(d, CFG), st, days, sig, pay_tax=False, **kw)
    post = ab.simulate(SignalEngine(d, CFG), st, days, sig, pay_tax=True, **kw)
    assert pre["trades"] == [] and pre["open_at_end"] == 1                         # before: STOPPED on the ex-date
    buy = x.o[x.pos[days[1]]]
    value = min(1e6 * 0.01 / (buy - sig[days[0]][0]["stop"]) * buy, 1e5)
    want = value / buy * x.c[x.pos[ex] - 1] * 0.2
    assert pre["dividends_inr"] == pytest.approx(want, rel=1e-3)
    import backtest as bt
    paid = pre["curve"][-1][1] - post["curve"][-1][1]
    assert paid == pytest.approx(want * bt.slab_tax_rate(ex, costs), rel=1e-3) and sum(post["tax_by_fy"].values()) > 0


# ============================================================================ 04-3: sectors of past members
def test_sector_rotation_not_active_when_eligible_members_have_no_sector(fx, monkeypatch):
    """04-3: before, the ACTIVE verdict of sector_rotation was read off today's survivors and no label said so."""
    monkeypatch.setattr(ab, "activation", lambda *a, **k: ("ACTIVE", []))
    kw = dict(fixed_universe=fx["syms"], run_date="2026-01-01", warmup=300,
              cfg={**CFG, "strategies": [STRATS["sector_rotation"]]})
    few = {s: v for s, v in fx["sectors"].items() if s not in fx["syms"][:3]}
    doc = ab.run(fx["store"], sectors=few, **kw)
    r = doc["strategies"]["sector_rotation"]
    assert r["status"] == "INFORMATION_ONLY" and r["status_reasons"] == ["SECTOR_HISTORY_MISSING"]
    assert r["sector_coverage"]["without_sector_pct"] > 2 and any("SECTOR_SURVIVORSHIP_BIASED" in q for q in doc["labels"])
    doc = ab.run(fx["store"], sectors=fx["sectors"], **kw)
    assert doc["strategies"]["sector_rotation"]["status"] == "ACTIVE"
    assert not any("SECTOR_SURVIVORSHIP" in q for q in doc["labels"])


def test_past_members_get_their_sector_from_the_total_market_list():
    """04-3: a dated NSE Indices list already in the repo names the industry of the past members still listed there."""
    got, today = ab.load_sectors(), ab.load_sectors(past_path=None)
    assert {k: got[k] for k in today} == today and len(today) == 500
    past = json.loads((ENGINE / "config" / "universe" / "past_members_2026-12-04.json").read_text(encoding="utf-8"))
    named = [q for q in past["symbols"] if q in got]
    assert len(named) == 93 and not set(named) & set(today)
    assert "Oil Gas & Consumable Fuels" not in got.values()              # one spelling per sector


# ============================================================================ 04-5: BUY and ACTIVE EXIT on one stock
def _exit_too(monkeypatch, sym):
    """An extra trend_break EXIT signal on `sym` at every close where it has a BUY signal."""
    real = SignalEngine.signals_on

    def both(self, day, ids=None):
        out = real(self, day, ids)
        if any(h["symbol"] == sym and self.strats[h["strategy"]]["side"] == "BUY" for h in out):
            x = self.d.series[sym]
            out = [h for h in out if (h["strategy"], h["symbol"]) != ("trend_break", sym)] + [
                {"strategy": "trend_break", "symbol": sym, "i": x.pos[day], "close": x.c[x.pos[day]],
                 "strength": 0.0, "reasons": ["SYNTHETIC exit"]}]
        return out
    monkeypatch.setattr(SignalEngine, "signals_on", both)


def test_active_exit_blocks_buy_on_the_same_stock(fx, monkeypatch):
    """04-5 (Dec25): before, one stock could be an actionable BUY and an ACTIVE EXIT on the same close."""
    sym = next(s["symbol"] for s in buys(live_build(fx)[0]) if s["actionable"])
    _exit_too(monkeypatch, sym)
    sec, side, _ = live_build(fx, mode="evening", persist=True)
    rows = [s for s in buys(sec) if s["symbol"] == sym]
    assert rows and all(not s["actionable"] and "ALGO_EXIT_ACTIVE" in s["blocked_by"] for s in rows)
    assert all("exit signal of trend_break" in s["reasons"][-1] for s in rows)
    assert any(s["actionable"] for s in buys(sec) if s["symbol"] != sym)
    assert sym not in {o["symbol"] for o in side[live.OPEN_FILE]["open"]}
    books = side[live.SUBLEDGER_FILE]["books"].values()
    assert sym not in {o["symbol"] for b in books for o in b["pending"]}


def test_backtest_uses_the_same_active_exit_rule(fx, monkeypatch):
    """04-5: the statistics describe the rule used - blocked only while the EXIT strategy is ACTIVE."""
    cfg = {**CFG, "strategies": [STRATS["breakout_52w"], STRATS["trend_break"]]}
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], run_date="2026-01-01", warmup=300, cfg=cfg)
    sym = next(h["symbol"] for day in fx["cal"][300:] for h in SignalEngine(data_for(fx["store"], fx), cfg).signals_on(day)
               if h["strategy"] == "breakout_52w")
    _exit_too(monkeypatch, sym)
    for status in ("ACTIVE", "INFORMATION_ONLY"):
        monkeypatch.setattr(ab, "activation", lambda *a, _s=status, **k: (_s, []))
        r = ab.run(fx["store"], **kw)["strategies"]
        assert list(r) == ["breakout_52w", "trend_break"]
        assert (r["breakout_52w"]["signals_blocked_by_active_exit"] > 0) == (status == "ACTIVE")


# ============================================================================ 04-8: tax larger than the free cash
def test_fy_tax_overdraft_pays_interest_and_is_published(fx, monkeypatch):
    """04-8 (G055 / ST7-6, the model backtest's rule): a tax bill larger than the cash is no free loan."""
    import costs_tax
    cal = fx["cal"]
    k = next(i for i in range(300, len(cal) - 5)
             if costs_tax.financial_year(cal[i]) != costs_tax.financial_year(cal[i + 1]))
    days, d = cal[k - 3:k + 4], data_for(fx["store"], fx)
    st = {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": None, "target": None}
    x = d.series["SYN000"]
    sig = {days[0]: [{"symbol": "SYN000", "stop": 0.5 * x.c[x.pos[days[0]]], "target": None}]}
    monkeypatch.setattr(costs_tax, "fy_tax", lambda rows, **k_: {"tax_inr": 2e6, "flags": [], "carry_forward_stcl": 0.0,
                                                                  "carry_forward_ltcl": 0.0})
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=costs_tax.load_constants(), max_wait=5,
              regime=None, pay_tax=True, cash_rate=lambda day: 0.10)
    monkeypatch.setattr(ab.costs_tax, "financial_year", lambda q: "A" if str(q) <= days[3] else "B")
    exit_day = days[2]
    monkeypatch.setattr(SignalEngine, "exit_on", lambda self, sid, s, day, pos, strat=None:
                        ("STOPPED", "t") if day == days[1] else None)
    r = ab.simulate(SignalEngine(d, CFG), st, days, sig, **kw)
    assert len(r["trades"]) == 1 and r["trades"][0]["exit_date"] == exit_day
    gap = (dt.date.fromisoformat(days[4]) - dt.date.fromisoformat(days[3])).days
    assert r["min_cash_inr"] < -900_000 and r["overdraft_interest_inr"] < 0
    lost = r["curve"][3][1] - r["curve"][4][1]                       # one step of the overdraft at 10% a year
    assert lost == pytest.approx(-r["curve"][3][1] * 0.10 * gap / 365, abs=0.02)


# ============================================================================ 04-10: --end hides later bars
def test_end_date_hides_later_bars_from_the_exit_study(fx, tmp_path):
    """04-10: a replay as of a past date counted exit events whose 20-session outcome lies after that date."""
    cal = fx["cal"]
    end = cal[-15]
    kw = dict(fixed_universe=fx["syms"], sectors=fx["sectors"], run_date="2026-01-01", warmup=300, end=end, placebos=3,
              cfg={**CFG, "strategies": [s for s in CFG["strategies"] if s["side"] != "BUY"]})
    cut = tmp_path / "cut"
    import shutil
    shutil.copytree(fx["store"], cut)                                      # the store as it was on `end`
    for p in list(cut.rglob("*.csv.gz")):
        bars = [b for b in store.read_bars(p) if b["date"] <= end]
        store.write_gz(p, store.to_csv_bytes(bars, list(bars[0])))
    late, asof = ab.run(fx["store"], **kw)["strategies"], ab.run(cut, **kw)["strategies"]
    assert any(r["next_open"]["events"] for r in asof.values())
    for sid in asof:
        assert late[sid]["next_open"] == asof[sid]["next_open"], sid
        assert late[sid]["evidence"]["placebo_values"] == asof[sid]["evidence"]["placebo_values"], sid


def test_stale_membership_makes_buy_strategies_information_only(fx, monkeypatch):
    """03-4: the weekly statistics say so when new sessions are judged on lists from before their review; an EXIT warning
    keeps its status (fewer warnings would be the less safe side)."""
    class M:
        asof = "2024-01-01"

        def members(self, idx, day):
            return frozenset(fx["syms"])
    monkeypatch.setattr(ab, "activation", lambda *a, **k: ("ACTIVE", []))
    doc = ab.run(fx["store"], membership=M(), sectors=fx["sectors"], run_date="2026-01-01", warmup=300,
                 cfg={**CFG, "strategies": [STRATS["breakout_52w"], STRATS["trend_break"]]})
    s = doc["strategies"]
    assert s["breakout_52w"]["status"] == "INFORMATION_ONLY" and s["breakout_52w"]["status_reasons"] == ["MEMBERSHIP_STALE"]
    assert s["trend_break"]["status"] == "ACTIVE" and any(q.startswith("MEMBERSHIP_STALE:2024-01-01") for q in doc["labels"])


# ============================================================================ 07-2: an unexplained jump (UNEXPLAINED_MOVE)
def _jump_fx(fx, day, *, sym="SYN000", f=0.5, flag=True):
    """The module data with a fall of `sym` on `day` that no listed corporate action explains (store flag 07-2)."""
    d = data_for(fx["store"], fx)
    x = d.series[sym]
    i = x.pos[day]
    for k in ("o", "h", "l", "c"):
        v = getattr(x, k)
        setattr(x, k, v[:i] + [q * f for q in v[i:]])
    series = {**d.series}
    x.entry = {**x.entry, "flags": [f"UNEXPLAINED_MOVE {day}"] if flag else []}
    return AlgoData(series, d.manifest, sectors=fx["sectors"], fixed_universe=fx["syms"], model=MODEL, bcfg=BCFG)


def test_unexplained_jump_is_a_data_gap_not_a_stop_in_the_tracker(fx):
    """07-2: the tracker decides no stop, target or exit across it and says it is no corporate-action date."""
    cal, day = fx["cal"], fx["cal"][-2]
    o = _tracked(fx, data_for(fx["store"], fx).series["SYN000"], cal[-4])
    keep, closed = live.update_open([o], SignalEngine(_jump_fx(fx, day), CFG), STRATS, cal[-1])
    assert closed == [] and keep[0]["state"] == "VALID" and keep[0]["last_date"] == cal[-3]
    row = live.open_row(keep[0], [])
    assert row["blocked_by"] == ["DATA_CHECK"] and f"jump on {day}" in row["state_reason"]
    _, closed = live.update_open([o], SignalEngine(_jump_fx(fx, day, flag=False), CFG), STRATS, cal[-1])
    assert closed[0]["state"] == "STOPPED"                                              # control: without the flag


def test_no_new_entry_while_an_unexplained_jump_is_in_the_lookback(fx):
    """07-2: averages, channels and returns read the false fall, so the stock is out of the screen, as on the live list
    (reason CA_RESIDUAL_REVIEW) - from the jump's own close, not before (no look-ahead)."""
    cal = fx["cal"]
    d0 = data_for(fx["store"], fx)
    sym = min(set(d0.eligible(cal[-1])) & set(d0.eligible(cal[-8])))
    d = _jump_fx(fx, cal[-7], sym=sym)
    assert sym in d.eligible(cal[-8]) and sym not in d.eligible(cal[-7]) and sym not in d.eligible(cal[-1])
    assert sym in _jump_fx(fx, cal[-7], sym=sym, flag=False).eligible(cal[-1])


def test_a_reviewed_jump_is_a_real_move(fx, tmp_path, monkeypatch):
    """07-2 / 03-5: a CLEARED row of series_review.json takes the flag away in the weekly statistics too."""
    from universe import ca_overrides
    cal = fx["cal"]
    root = _flagged_store(tmp_path, fx, {"SYN001": [f"UNEXPLAINED_MOVE {cal[-7]}"]})
    d = data_for(root, fx)
    assert d.jump_dates["SYN001"] == [cal[-7]] and "SYN001" not in d.eligible(cal[-1])
    monkeypatch.setattr(ca_overrides, "cleared_moves", lambda *a: {("SYN001", cal[-7])})
    assert data_for(root, fx).jump_dates["SYN001"] == []


def test_simulate_sells_at_the_open_after_an_unexplained_jump(fx):
    """07-2, audit #3 B3: the jump is known only at its own close. No stop is read off it; the position is sold at the next
    open with costs (as backtest.py, AR-D30), never at the close before the jump. An order whose fill day is the jump fills
    at that open and is sold at the next one."""
    import costs_tax
    cal = fx["cal"]
    days, day = cal[-12:], cal[-6]
    st = {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": None, "target": None}
    d = _jump_fx(fx, day)
    x = d.series["SYN000"]
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=costs_tax.load_constants(), max_wait=5,
              regime=None, pay_tax=False)
    sig = lambda q: {q: [{"symbol": "SYN000", "stop": 0.8 * x.c[x.pos[q]], "target": None}]}  # noqa: E731
    r = ab.simulate(SignalEngine(d, CFG), st, days, sig(days[0]), **kw)
    t = r["trades"][0]
    after = cal[cal.index(day) + 1]
    assert (t["exit_reason"], t["exit_date"]) == ("PRICE_JUMP_UNEXPLAINED", after) and r["open_at_end"] == 0
    assert t["net_return"] == pytest.approx(x.o[x.pos[after]] / x.o[x.pos[days[1]]] - 1, abs=0.01)
    r = ab.simulate(SignalEngine(d, CFG), st, days, sig(cal[-7]), **kw)
    assert r["trades"] == [] and r["open_at_end"] == 0 and r["cancelled"]["at_or_below_stop"] == 1
