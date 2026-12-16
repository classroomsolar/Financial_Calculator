"""Strategy backtester for the W5 algo engine (each strategy backtested AS A STRATEGY, not only as an event study).

Plain words: for every strategy in engine/config/algo.json we replay the 5-year store day by day with a Rs 10 lakh
notional account. At each close we look for that strategy's entry signals among the stocks eligible ON THAT DAY
(point-in-time Nifty 500, liquidity screen, S4 gap gate, demerger windows), size each new position so that hitting
its stop loses 1% of the account, buy at the next open (or the next session's VWAP in the second variant), and exit
on the strategy's own rules (stop, trailing stop, target, signal reversal, time) checked at the close and executed
at the next fill. Costs come from costs_tax.trade_cost (the same function the Step 4 backtest uses); capital-gains
tax from costs_tax.fy_tax, paid from cash at each financial-year end (the last, partial year accrued at the end).
STT is cash cost only: the tax gain keeps it out of the basis and the sale deductions (batch 6A.1,
costs_tax.STT_TAX_RULE); a trade's net_pnl_inr is the cash result (STT included).

Outputs per strategy and fill variant: trades, win rate, average win / loss, profit factor, expectancy per trade
(after costs), trades per year, exposure, CAGR and max drawdown (pre- and post-tax), tax paid, the last-12-months
result, and the comparison with the Nifty 500 (price index from the store; TRI when engine/config/benchmarks/ has
it). EXIT / avoid strategies get an event study instead (20-session return after the signal vs the eligible universe).
The ACTIVE / INFORMATION_ONLY verdict follows algo.json activation (design choice 9 Dec 2026, W5).

Deterministic: same store + config -> same stats (stats_hash). Survivorship-biased until market-data past_members/
exists (W3.2); the label says so.

CLI:
  python engine/algo/algo_backtest.py --store .data/market-data --out engine/config/algo_stats.json
         [--benchmarks engine/config/benchmarks] [--end YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import hashlib
import json
import statistics
import sys
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

import backtest as bt  # noqa: E402  (Step 4 helpers: curve_metrics, load_benchmarks, git_commit, canon_json)
import costs_tax  # noqa: E402
import index_history  # noqa: E402
from algo.data import AlgoData, load_benchmark_dir  # noqa: E402
from algo.signals import SignalEngine  # noqa: E402

CONFIG = _ENGINE / "config" / "algo.json"
STATS = _ENGINE / "config" / "algo_stats.json"
MODEL = _ENGINE / "config" / "model.json"
BCFG = _ENGINE / "config" / "backtest.json"
UNIVERSE_CSV = _ENGINE / "config" / "universe" / "nifty500.csv"
BENCH_DIR = _ENGINE / "config" / "benchmarks"
WARMUP_SESSIONS = 260          # longest lookback (252 sessions) + a few: every strategy can fire from day one
VARIANTS = ("next_open", "vwap")


def load_cfg(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))


def load_sectors(path: Path = UNIVERSE_CSV) -> dict:
    out = {}
    if Path(path).exists():
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                s = (r.get("symbol") or "").strip().upper()
                if s and (r.get("sector") or "").strip():
                    out[s] = r["sector"].strip()
    return out


def _sha(p: Path) -> str | None:
    p = Path(p)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def fill_price(x, i: int, variant: str):
    if variant == "vwap":
        return x.vwap[i]
    return x.o[i]


# ============================================================================ regime (only when the history covers it)
class Regime:
    def __init__(self, data: AlgoData, span: int = 200):
        ix = data.index.get("Nifty 50") or {}
        self.dates, c = ix.get("dates") or [], ix.get("close") or []
        from market_engine import ema
        self.c, self.e = c, (ema(c, span) if len(c) >= span else [None] * len(c))
        self.span = span

    def covers(self, start: str) -> bool:
        k = bisect.bisect_right(self.dates, start)
        return k > self.span

    def state(self, day: str) -> str:
        k = bisect.bisect_right(self.dates, day) - 1
        if k < self.span or self.e[k] is None:
            return "UNKNOWN"
        return "RISK_ON" if self.c[k] >= self.e[k] else "RISK_OFF"


# ============================================================================ one strategy, one variant
def simulate(eng: SignalEngine, strat: dict, days: list[str], signals: dict, *, variant: str, capital: float,
             sizing: dict, costs: dict, pay_tax: bool, max_wait: int, regime: Regime | None,
             cash_rate=None) -> dict:
    """cash_rate: optional day -> annual yield (decimal) or None; idle cash earns it per calendar day between sessions
    at the rate in force on the previous session (same rule as engine/backtest.py, W3.5 / B4)."""
    d = eng.d
    sid = strat["id"]
    maxpos = int(strat.get("max_positions") or 10)
    risk = float(sizing["risk_per_trade_pct"]) / 100
    maxw = float(sizing["max_position_weight_pct"]) / 100
    cash = capital
    pos: dict[str, dict] = {}
    entries: list[dict] = []
    exits: dict[str, dict] = {}
    curve, trades, realised, tax_by_fy = [], [], [], {}
    exposure, cancelled = [], {"no_bar": 0, "at_or_below_stop": 0, "no_cash": 0, "regime": 0}
    cf_st = cf_lt = 0.0
    nav_prev = capital
    interest = 0.0
    rate_flags: set[str] = set()          # G062 (MB-2): EXPIRED_RATE flags of the tax / cost constants used

    def bucket(sym, day):
        return d.liquidity_bucket(sym, day)

    def mark(sym, day):
        x = d.series[sym]
        k = x.index_on_or_before(day)
        return pos[sym]["qty"] * x.c[k]

    def pay_fy(fy, day):
        nonlocal cash, cf_st, cf_lt
        rows = [r for r in realised if costs_tax.financial_year(r["sell_date"]) == fy]
        if not rows and not cf_st and not cf_lt:
            return
        res = costs_tax.fy_tax(rows, carried_stcl=cf_st, carried_ltcl=cf_lt, constants=costs)
        rate_flags.update(f for f in res["flags"] if f.startswith("EXPIRED_RATE:"))
        cf_st, cf_lt = res["carry_forward_stcl"], res["carry_forward_ltcl"]
        tax_by_fy[fy] = round(res["tax_inr"], 2)
        if pay_tax and res["tax_inr"] > 0:
            cash -= res["tax_inr"]

    for k, day in enumerate(days):
        # 0. idle cash earns the sourced yield in force on the previous session (0 where not sourced)
        if k and cash > 0 and cash_rate is not None:
            y = cash_rate(days[k - 1]) or 0.0
            if y:
                gain = cash * y * (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[k - 1])).days / 365.0
                cash += gain
                interest += gain
        # 1. fills at this session's open / VWAP: exits first, then entries (strongest signal first)
        for sym in sorted(exits):
            ex = exits[sym]
            x = d.series[sym]
            i = x.pos.get(day)
            px = fill_price(x, i, variant) if i is not None else None
            if px is None:
                ex["waited"] += 1
                if ex["waited"] >= max_wait:
                    ex["expired_once"] = True
                continue
            p = pos.pop(sym)
            value = p["qty"] * px
            cs = costs_tax.trade_cost("sell", value, day, liquidity_bucket=bucket(sym, ex["signal_date"]),
                                      constants=costs)
            rate_flags.update(f for f in cs["flags"] if f.startswith("EXPIRED_RATE:"))
            c = cs["total_inr"]
            cash += value - c
            gain = value - c - p["basis"]                       # net P&L of the trade (cash, STT included)
            # the tax gain keeps STT out of the basis and the sale deductions (6A.1, costs_tax.STT_TAX_RULE)
            tax_gain = value - cs["tax_deductible_inr"] - p["tax_basis"]
            realised.append({"buy_date": p["entry_date"], "sell_date": day, "gain_inr": tax_gain})
            trades.append({"symbol": sym, "entry_date": p["entry_date"], "exit_date": day, "exit_reason": ex["state"],
                           "sessions": p["sessions"], "net_pnl_inr": gain, "basis_inr": p["basis"],
                           "tax_gain_inr": tax_gain,
                           "net_return": gain / p["basis"],
                           "r_multiple": (px - p["entry_price"]) / (p["entry_price"] - p["stop"])})
            del exits[sym]
        for e in entries:
            sym = e["symbol"]
            if sym in pos or len(pos) >= maxpos:
                continue
            x = d.series[sym]
            i = x.pos.get(day)
            px = fill_price(x, i, variant) if i is not None else None
            if px is None:
                cancelled["no_bar"] += 1
                continue
            if px <= e["stop"]:
                cancelled["at_or_below_stop"] += 1
                continue
            rps = px - e["stop"]
            value = min(nav_prev * risk / rps * px, nav_prev * maxw)
            b = bucket(sym, e["signal_date"])
            cb = costs_tax.trade_cost("buy", value, day, liquidity_bucket=b, constants=costs) if value > 0 else None
            c = cb["total_inr"] if cb else 0
            if value + c > cash:
                value = cash - c
                if value > 0:
                    cb = costs_tax.trade_cost("buy", value, day, liquidity_bucket=b, constants=costs)
                    c = cb["total_inr"]
            if value <= 1000:                     # less than Rs 1,000 free: no position (cash exhausted)
                cancelled["no_cash"] += 1
                continue
            rate_flags.update(f for f in (cb or {}).get("flags") or [] if f.startswith("EXPIRED_RATE:"))
            cash -= value + c
            pos[sym] = {"qty": value / px, "entry_price": px, "entry_date": day, "basis": value + c,
                        "tax_basis": value + cb["tax_deductible_inr"],
                        "stop": e["stop"], "target": e["target"], "high_close": None, "sessions": 0}
        entries = []
        # 2. marks at the close
        invested = 0.0
        for sym, p in pos.items():
            x = d.series[sym]
            i = x.pos.get(day)
            if i is not None:
                p["high_close"] = x.c[i] if p["high_close"] is None else max(p["high_close"], x.c[i])
                p["sessions"] += 1
            invested += mark(sym, day)
        nav = cash + invested
        # 3. FY tax
        nxt = days[k + 1] if k + 1 < len(days) else None
        fy = costs_tax.financial_year(day)
        if nxt is None or costs_tax.financial_year(nxt) != fy:
            pay_fy(fy, day)
            nav = cash + invested
        curve.append([day, round(nav, 2)])
        exposure.append(invested / nav if nav > 0 else 0.0)
        nav_prev = nav
        if nxt is None:
            break
        # 4. signals at this close for the next fill
        for sym in sorted(pos):
            if sym in exits:
                continue
            p = pos[sym]
            if d.in_demerger_window(sym, nxt):
                exits[sym] = {"state": "DEMERGER_WINDOW", "signal_date": day, "waited": 0}
                continue
            if d.series[sym].pos.get(day) is None:
                continue
            res = eng.exit_on(sid, sym, day, p)
            if res:
                exits[sym] = {"state": res[0], "signal_date": day, "waited": 0}
        if regime is not None and regime.state(day) != "RISK_ON":
            if signals.get(day):
                cancelled["regime"] += len(signals[day])
            continue
        slots = maxpos - len(pos) + len(exits)
        for s in signals.get(day) or ():
            if slots <= 0:
                break
            if s["symbol"] in pos or d.in_demerger_window(s["symbol"], nxt):
                continue
            entries.append({"symbol": s["symbol"], "stop": s["stop"], "target": s["target"], "signal_date": day})
            slots -= 1
    return {"curve": curve, "trades": trades, "tax_by_fy": tax_by_fy, "open_at_end": len(pos),
            "cash_interest_inr": round(interest, 2), "rate_flags": sorted(rate_flags),
            "exposure": statistics.fmean(exposure) if exposure else 0.0, "cancelled": cancelled}


# ============================================================================ metrics
def _years(curve):
    if len(curve) < 2:
        return 0.0
    return (dt.date.fromisoformat(curve[-1][0]) - dt.date.fromisoformat(curve[0][0])).days / 365.25


def _ret(curve, start=None, end=None):
    pts = [p for p in curve if (start is None or p[0] >= start) and (end is None or p[0] <= end)]
    if len(pts) < 2 or pts[0][1] <= 0:
        return None
    return pts[-1][1] / pts[0][1] - 1


def last12_start(end: str) -> str:
    e = dt.date.fromisoformat(end)
    try:
        return e.replace(year=e.year - 1).isoformat()
    except ValueError:
        return (e - dt.timedelta(days=365)).isoformat()


def trade_metrics(trades: list[dict], years: float) -> dict:
    n = len(trades)
    wins = [t for t in trades if t["net_pnl_inr"] > 0]
    losses = [t for t in trades if t["net_pnl_inr"] <= 0]
    gw = sum(t["net_pnl_inr"] for t in wins)
    gl = -sum(t["net_pnl_inr"] for t in losses)
    reasons = {}
    for t in trades:
        reasons[t["exit_reason"]] = reasons.get(t["exit_reason"], 0) + 1
    return {
        "trades": n,
        "win_rate_pct": _r(100 * len(wins) / n, 4) if n else None,
        "avg_win_pct": _r(100 * statistics.fmean(t["net_return"] for t in wins), 4) if wins else None,
        "avg_loss_pct": _r(100 * statistics.fmean(t["net_return"] for t in losses), 4) if losses else None,
        "profit_factor": _r(gw / gl, 4) if gl > 0 else None,
        "profit_factor_note": None if gl > 0 or not n else "no losing trade: profit factor undefined",
        "expectancy_inr": _r(statistics.fmean(t["net_pnl_inr"] for t in trades), 2) if n else None,
        "expectancy_pct": _r(100 * statistics.fmean(t["net_return"] for t in trades), 4) if n else None,
        "avg_r_multiple": _r(statistics.fmean(t["r_multiple"] for t in trades), 4) if n else None,
        "avg_holding_sessions": _r(statistics.fmean(t["sessions"] for t in trades), 2) if n else None,
        "trades_per_year": _r(n / years, 2) if years > 0 else None,
        "net_pnl_inr": _r(gw - gl, 2),
        "exit_reasons": dict(sorted(reasons.items())),
    }


def bench_compare(curve: list, data: AlgoData, start: str, end: str, name: str | None = None,
                  basis: str = "pre-tax, after costs") -> dict:
    """Strategy vs an index over the part of the window the index series covers, measured on store sessions only.
    basis names the strategy curve given (batch 6A.5: every number states it - "pre-tax, after costs" for the
    pre-tax curve, "post-tax, after costs" for the post-tax one; the index return is the same either way). Default
    index: NIFTY 50 TRI (niftyindices, W3.3) when present, else the Nifty 500 price index from the store
    (dividends not included)."""
    if name is None:
        name = "Nifty 50 TRI" if (data.index.get("Nifty 50 TRI") or {}).get("dates") else "Nifty 500"
    ix = data.index.get(name) or {}
    dates = ix.get("dates") or []
    if not dates:
        return {"index": name, "kind": None, "status": "NOT_AVAILABLE", "reason": f"no {name} series"}
    a = max(start, dates[0])
    pts = {d: c for d, c in zip(dates, ix["close"]) if a <= d <= end}
    common = [p for p in curve if p[0] in pts]
    if len(common) < 2:
        return {"index": name, "kind": ix.get("kind"), "status": "NOT_AVAILABLE", "reason": "no overlap"}
    s0, s1 = common[0], common[-1]
    sr, br = s1[1] / s0[1] - 1, pts[s1[0]] / pts[s0[0]] - 1
    yrs = (dt.date.fromisoformat(s1[0]) - dt.date.fromisoformat(s0[0])).days / 365.25
    return {"index": name, "kind": ix.get("kind"), "source": ix.get("source"), "status": "OK", "basis": basis,
            "from": s0[0], "to": s1[0], "covers_whole_window": s0[0] <= start,
            "strategy_return_pct": _r(100 * sr, 4), "index_return_pct": _r(100 * br, 4),
            "excess_return_pct": _r(100 * (sr - br), 4),
            "strategy_cagr_pct": _r(100 * ((1 + sr) ** (1 / yrs) - 1), 4) if yrs >= 1 else None,
            "index_cagr_pct": _r(100 * ((1 + br) ** (1 / yrs) - 1), 4) if yrs >= 1 else None}


def variant_stats(pre: dict, post: dict, data: AlgoData, start: str, end: str) -> dict:
    years = _years(post["curve"])
    m_pre = bt.curve_metrics(pre["curve"], 0.0)
    m_post = bt.curve_metrics(post["curve"], 0.0)
    l12 = last12_start(end)
    t12 = [t for t in pre["trades"] if t["exit_date"] >= l12]
    out = {**trade_metrics(pre["trades"], years),
           "open_at_end": pre["open_at_end"],
           "exposure_pct": _r(100 * pre["exposure"], 4),
           "cagr_pct_pre_tax": _r(100 * m_pre["cagr"], 4) if m_pre["cagr"] is not None else None,
           "cagr_pct_post_tax": _r(100 * m_post["cagr"], 4) if m_post["cagr"] is not None else None,
           "max_drawdown_pct_pre_tax": _r(100 * m_pre["max_drawdown"], 4) if m_pre["max_drawdown"] is not None else None,
           "max_drawdown_pct_post_tax": _r(100 * m_post["max_drawdown"], 4) if m_post["max_drawdown"] is not None else None,
           "volatility_pct_pre_tax": _r(100 * m_pre["volatility"], 4) if m_pre["volatility"] is not None else None,
           "tax_paid_inr": _r(sum(post["tax_by_fy"].values()), 2),
           "end_value_inr_pre_tax": pre["curve"][-1][1] if pre["curve"] else None,
           "end_value_inr_post_tax": post["curve"][-1][1] if post["curve"] else None,
           "last_12m": {"from": l12, "to": end,
                        "net_return_pct": _r(100 * _ret(pre["curve"], l12, end), 4) if _ret(pre["curve"], l12, end) is not None else None,
                        "basis": "pre-tax equity curve after costs",
                        "trades_closed": len(t12),
                        "expectancy_inr": _r(statistics.fmean(t["net_pnl_inr"] for t in t12), 2) if t12 else None},
           "vs_benchmark": bench_compare(pre["curve"], data, start, end),
           "vs_benchmark_post_tax": bench_compare(post["curve"], data, start, end, basis="post-tax, after costs"),
           "vs_nifty500_price": bench_compare(pre["curve"], data, start, end, "Nifty 500"),
           "cash_interest_inr_pre_tax": pre.get("cash_interest_inr"),
           "fills_cancelled": pre["cancelled"],
           "basis": dict(BASIS_BUY),
           "note": "trade metrics after costs (pre-tax account); CAGR and drawdown pre- and post-tax"}
    out["excess_return_pct_post_tax"] = (out["vs_benchmark_post_tax"] or {}).get("excess_return_pct")
    return out


# Batch 6A.5 (review C1 #2): the basis of every number of a BUY strategy (pre-tax or post-tax), written into the
# stats file and shown on the Algo Lab page. The planning report once put a POST-tax CAGR beside an excess worked
# out on the PRE-tax curve; every strategy uses the same NIFTY 50 TRI return, so this is a labelling fix.
BASIS_BUY = {"trades, win_rate_pct, profit_factor, expectancy_inr, expectancy_pct": "after costs, pre-tax",
             "cagr_pct_pre_tax, max_drawdown_pct_pre_tax, last_12m.net_return_pct": "pre-tax, after costs",
             "cagr_pct_post_tax, max_drawdown_pct_post_tax, tax_paid_inr": "post-tax, after costs",
             "vs_benchmark.excess_return_pct": "pre-tax, after costs (strategy) vs the index total return",
             "excess_return_pct_post_tax": "post-tax, after costs (strategy) vs the index total return"}
BASIS_EXIT = ("event study on prices: forward return from the next open (or VWAP) to the close 20 sessions after the "
              "signal, minus the equal-weight eligible universe on the same dates; no costs, no tax (nothing is "
              "traded)")


def activation(stats_open: dict | None, rule: dict, side: str) -> tuple[str, list[str]]:
    """ACTIVE / INFORMATION_ONLY with every failed criterion named (algo.json activation)."""
    if not stats_open:
        return "INFORMATION_ONLY", ["NO_STATS"]
    why = []
    if side == "EXIT":
        if (stats_open.get("events") or 0) < int(rule["exit_min_events"]):
            why.append(f"EVENTS_BELOW_{rule['exit_min_events']}")
        if not (isinstance(stats_open.get("mean_excess_pct"), (int, float)) and stats_open["mean_excess_pct"] < 0):
            why.append("NO_UNDERPERFORMANCE_AFTER_SIGNAL")
        l12 = stats_open.get("last_12m") or {}
        if not (isinstance(l12.get("mean_excess_pct"), (int, float)) and l12["mean_excess_pct"] < 0):
            why.append("NO_UNDERPERFORMANCE_LAST_12M")
        return ("ACTIVE" if not why else "INFORMATION_ONLY"), why
    e, pf, n = stats_open.get("expectancy_inr"), stats_open.get("profit_factor"), stats_open.get("trades") or 0
    mdd = stats_open.get("max_drawdown_pct_post_tax")
    l12 = (stats_open.get("last_12m") or {}).get("net_return_pct")
    if not (isinstance(e, (int, float)) and e > float(rule["min_expectancy_inr"])):
        why.append("EXPECTANCY_NOT_POSITIVE")
    if not (isinstance(pf, (int, float)) and pf >= float(rule["min_profit_factor"])):
        why.append(f"PROFIT_FACTOR_BELOW_{rule['min_profit_factor']}")
    if n < int(rule["min_trades"]):
        why.append(f"TRADES_BELOW_{rule['min_trades']}")
    if not (isinstance(mdd, (int, float)) and mdd >= -float(rule["max_drawdown_pct"])):
        why.append(f"DRAWDOWN_WORSE_THAN_{rule['max_drawdown_pct']:g}PCT")
    if not (isinstance(l12, (int, float)) and l12 > float(rule["min_last_12m_return_pct"])):
        why.append("LAST_12M_NOT_POSITIVE")
    return ("ACTIVE" if not why else "INFORMATION_ONLY"), why


# ============================================================================ exit / avoid strategies: event study
def event_study(eng: SignalEngine, sid: str, days: list[str], signals: dict, *, horizon: int, variant: str,
                end: str, min_events: int | None = None) -> dict:
    d = eng.d
    last_event = {}
    rows = []
    univ_cache = {}

    def fwd(x, i):
        if i + horizon >= len(x.dates):
            return None
        p0 = fill_price(x, i + 1, variant)
        return None if not p0 else x.c[i + horizon] / p0 - 1

    def universe_mean(day):
        if day not in univ_cache:
            vals = [fwd(d.series[s], i) for s, i in eng.eligible(day).items()]
            vals = [v for v in vals if v is not None]
            univ_cache[day] = statistics.fmean(vals) if vals else None
        return univ_cache[day]

    for day in days:
        for s in signals.get(day) or ():
            x = d.series[s["symbol"]]
            i = s["i"]
            prev = last_event.get(s["symbol"])
            if prev is not None and i - prev < horizon:
                continue
            last_event[s["symbol"]] = i
            r, u = fwd(x, i), universe_mean(day)
            if r is None or u is None:
                continue
            rows.append((day, r, u))
    l12 = last12_start(end)

    def summ(rs):
        enough = None if min_events is None else len(rs) >= min_events
        if not rs:
            return {"events": 0, "mean_fwd_return_pct": None, "mean_universe_pct": None, "mean_excess_pct": None,
                    "share_below_universe_pct": None, "enough_events": enough}
        return {"events": len(rs), "mean_fwd_return_pct": _r(100 * statistics.fmean(r for _, r, _ in rs), 4),
                "mean_universe_pct": _r(100 * statistics.fmean(u for _, _, u in rs), 4),
                "mean_excess_pct": _r(100 * statistics.fmean(r - u for _, r, u in rs), 4),
                "share_below_universe_pct": _r(100 * sum(1 for _, r, u in rs if r < u) / len(rs), 4),
                "enough_events": enough}
    return {**summ(rows), "horizon_sessions": horizon, "dedupe": f"one event per symbol per {horizon} sessions",
            "min_events": min_events, "basis": BASIS_EXIT,
            "last_12m": {"from": l12, "to": end, **summ([q for q in rows if q[0] >= l12])},
            "note": f"forward return = {'open' if variant == 'next_open' else 'VWAP'} of the session after the signal "
                    f"to the close {horizon} sessions after the signal; universe = equal-weight mean of the same "
                    "return over that day's eligible stocks"}


# ============================================================================ run
def run(store_dir, *, out_path=None, bench_dir=None, end: str | None = None, cfg: dict | None = None,
        membership=None, fixed_universe=None, sectors=None, symbols=None, warmup: int = WARMUP_SESSIONS,
        run_date: str | None = None) -> dict:
    cfg = cfg or load_cfg()
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    bcfg = json.loads(BCFG.read_text(encoding="utf-8"))
    costs = costs_tax.load_constants()
    bdir = Path(bench_dir) if bench_dir else (BENCH_DIR if BENCH_DIR.exists() else None)
    bench = load_benchmark_dir(bdir) if bdir else None
    if membership is None and fixed_universe is None:
        membership = index_history.build()
    data = AlgoData.from_store(store_dir, symbols=symbols, sectors=sectors if sectors is not None else load_sectors(),
                               membership=membership, fixed_universe=fixed_universe, model=model, bcfg=bcfg, bench=bench)
    eng = SignalEngine(data, cfg)
    cal = data.calendar
    if end:
        cal = [x for x in cal if x <= end]
    if len(cal) <= warmup + 20:
        raise ValueError(f"store too short for the algo backtest ({len(cal)} sessions, warm-up {warmup})")
    days = cal[warmup:]
    start, stop_day = days[0], days[-1]
    capital = float(model["paper_ledger"]["start_value_inr"])
    regime = Regime(data)
    use_regime = regime.covers(start)
    labels = []
    pm = {x.sym: x.entry.get("past_member_status") for x in data.series.values() if x.past_member}
    partial = sorted(k for k, v in pm.items() if v == "PARTIAL")
    if not data.past_members_found:
        labels.append("SURVIVORSHIP_BIASED: market-data past_members/ not present (W3.2); stocks that left the Nifty 500 "
                      "have no prices, so results are biased upwards")
    else:
        labels.append(f"PAST_MEMBERS: {len(pm)} past Nifty 500 members loaded from market-data past_members/ (point-in-time "
                      f"membership, engine/index_history.py); {len(partial)} are PARTIAL (some member sessions missing or "
                      f"in another series; not tradable on those days): {', '.join(partial)}"
                      + (f"; {len(data.past_members_skipped)} skipped: "
                         + ", ".join(f"{x['symbol']} ({x['reason']})" for x in data.past_members_skipped)
                         if data.past_members_skipped else ""))
        gone = sorted({s for d in days[::20] for s in (membership.members("nifty500", d) or ())} - set(data.series)) \
            if membership is not None else []
        if gone:
            labels.append(f"MEMBERS_WITHOUT_PRICES: {len(gone)} point-in-time members have no usable adjusted price "
                          f"file (e.g. corporate actions unverified in the store manifest; never traded here): "
                          f"{', '.join(gone[:40])}{' ...' if len(gone) > 40 else ''}")
    bm = bench_compare([[start, 1.0], [stop_day, 1.0]], data, start, stop_day)
    if bm.get("kind") == "TRI":
        labels.append(f"BENCHMARK: NIFTY 50 TRI (niftyindices.com, engine/config/benchmarks/, from "
                      f"{(data.index.get('Nifty 50 TRI') or {}).get('dates', [None])[0]}); also vs the Nifty 500 PRICE "
                      "index (store, from 2024-10-07, dividends not included) where it exists")
    else:
        labels.append(f"BENCHMARK: {bm.get('index')} ({bm.get('kind')}); price index, dividends not included, until "
                      "engine/config/benchmarks/ has a TRI file (W3.3)")
    if not use_regime:
        labels.append("REGIME_GATE_NOT_APPLIED: NIFTY 50 history does not cover the window (store index from "
                      f"{(data.index.get('Nifty 50') or {}).get('dates', [None])[0]}); live BUY signals still need RISK_ON")
    else:
        labels.append("REGIME_GATE_APPLIED: no new entry unless NIFTY 50 closed at or above its 200-EMA on the signal day "
                      "(niftyindices NIFTY 50 price from "
                      f"{(data.index.get('Nifty 50') or {}).get('dates', [None])[0]} + store); exits are never blocked")
    ws = list((bench or {}).get("weekend_sessions") or [])
    if ws:
        labels.append(f"NIFTYINDICES_EXTRA_SESSIONS: the niftyindices files hold {len(ws)} special weekend sessions the "
                      f"store does not have ({', '.join(ws)}); the regime 200-EMA uses the niftyindices series as "
                      "published (incl. them); trades and benchmark returns use store sessions only")
    if (bench or {}).get("problems"):
        labels.append("BENCHMARK_FILE_PROBLEMS: " + "; ".join(bench["problems"]))
    first_cash = costs_tax.cash_yield_first_date(costs)
    cash_fn = lambda d: costs_tax.cash_yield_on(d, costs)[0]  # noqa: E731
    if first_cash is None:
        labels.append("CASH_EARNS_NOTHING: no sourced cash yield in costs_tax.json")
    elif first_cash > start:
        labels.append(f"CASH_YIELD_ZERO_BEFORE:{first_cash}: idle cash earns the point-in-time RBI 91-day T-bill cut-off "
                      f"yield from costs_tax.json (costs_tax.cash_yield_on) only from {first_cash}; 0 before (not sourced)")
    # signals at each close, once per strategy
    buy = [s for s in cfg["strategies"] if s["side"] == "BUY"]
    ex = [s for s in cfg["strategies"] if s["side"] != "BUY"]
    sigs = {s["id"]: {} for s in cfg["strategies"]}
    for day in days:
        for h in eng.signals_on(day):
            sigs[h["strategy"]].setdefault(day, []).append(h)
    max_wait = int(bcfg.get("max_fill_wait_sessions", 5))
    rule = cfg["activation"]
    out_s = {}
    expired: set[str] = set()                   # G062 (MB-2): EXPIRED_RATE flags of every run, kept in labels
    for st in buy:
        rec = {"name": st["name"], "family": st["family"], "side": st["side"],
               "signals_in_window": sum(len(v) for v in sigs[st["id"]].values())}
        for var in VARIANTS:
            kw = dict(variant=var, capital=capital, sizing=cfg["sizing"], costs=costs, max_wait=max_wait,
                      regime=regime if use_regime else None, cash_rate=cash_fn)
            pre = simulate(eng, st, days, sigs[st["id"]], pay_tax=False, **kw)
            post = simulate(eng, st, days, sigs[st["id"]], pay_tax=True, **kw)
            expired.update(pre["rate_flags"] + post["rate_flags"])
            rec[var] = variant_stats(pre, post, data, start, stop_day)
        rec["status"], rec["status_reasons"] = activation(rec["next_open"], rule, "BUY")
        out_s[st["id"]] = rec
    for st in ex:
        rec = {"name": st["name"], "family": st["family"], "side": st["side"],
               "signals_in_window": sum(len(v) for v in sigs[st["id"]].values())}
        for var in VARIANTS:
            rec[var] = event_study(eng, st["id"], days, sigs[st["id"]], horizon=int(rule["exit_event_horizon_sessions"]),
                                   variant=var, end=stop_day, min_events=int(rule["exit_min_events"]))
        rec["status"], rec["status_reasons"] = activation(rec["next_open"], rule, "EXIT")
        out_s[st["id"]] = rec
    labels += sorted(expired)                     # res["flags"] of fy_tax / trade_cost: never dropped (AUD-B-09)
    stats_hash = hashlib.sha256(bt.canon_json(out_s).encode()).hexdigest()
    doc = {
        "schema": "algo-stats-1.0",
        "about": "W5 strategy backtest results (engine/algo/algo_backtest.py). ACTIVE/INFORMATION_ONLY per "
                 "engine/config/algo.json activation (design choice 9 Dec 2026, W5). Rs figures are on the Rs 10 lakh "
                 "notional account; never a forecast.",
        "run_date": run_date or dt.date.today().isoformat(),
        "engine_sha": bt.git_commit(),
        "algo_config_sha256": hashlib.sha256(bt.canon_json(cfg).encode()).hexdigest(),
        "costs_tax_sha256": _sha(costs_tax.CONFIG_PATH),
        "data_window": {"from": start, "to": stop_day, "sessions": len(days), "warmup_sessions": warmup,
                        "store_first_session": cal[0], "store_target_session": data.manifest.get("target_session"),
                        "store_manifest_sha256": _sha(Path(store_dir) / "manifest.json"),
                        "symbols_loaded": len(data.series),
                        "past_members_loaded": sum(1 for x in data.series.values() if x.past_member),
                        "past_members_partial": len(partial),
                        "past_members_skipped": len(data.past_members_skipped)},
        "benchmarks": {"dir": str(bdir) if bdir else None, "manifest_sha256": (bench or {}).get("manifest_sha256"),
                       "regime_series": (data.index.get("Nifty 50") or {}).get("source"),
                       "main": bm.get("index"), "problems": list((bench or {}).get("problems") or [])},
        "cash_yield": {"source": "costs_tax.json risk_free_and_cash_yield (costs_tax.cash_yield_on, point in time)",
                       "first_sourced": first_cash},
        "labels": labels,
        "capital_inr": capital,
        "sizing": cfg["sizing"],
        "activation": rule,
        "regime_gate_applied": use_regime,
        "rs_reference_days": dict(eng.rs_uses),
        "costs": "costs_tax.trade_cost (engine/config/costs_tax.json; slippage = ASSUMPTION status) on every fill",
        "tax": "costs_tax.fy_tax per financial year, paid from cash at each FY end (post-tax runs)",
        "strategies": out_s,
        "stats_hash": stats_hash,
    }
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(doc, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="W5 algo strategy backtest -> engine/config/algo_stats.json")
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", default=str(STATS))
    ap.add_argument("--benchmarks")
    ap.add_argument("--end")
    a = ap.parse_args(argv)
    doc = run(a.store, out_path=a.out, bench_dir=a.benchmarks, end=a.end)
    print(f"algo backtest {doc['data_window']['from']}..{doc['data_window']['to']} stats_hash {doc['stats_hash'][:12]}")
    for sid, r in doc["strategies"].items():
        o = r["next_open"]
        if r["side"] == "BUY":
            print(f"{sid:20s} {r['status']:16s} trades {o['trades']:4d} PF {o['profit_factor']} "
                  f"exp {o['expectancy_inr']} CAGR {o['cagr_pct_post_tax']} MDD {o['max_drawdown_pct_post_tax']} "
                  f"L12 {o['last_12m']['net_return_pct']}")
        else:
            print(f"{sid:20s} {r['status']:16s} events {o['events']} excess {o['mean_excess_pct']}")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
