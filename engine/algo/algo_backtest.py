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
The last-12-months mark leaves out the interest that idle cash earned (Jay, 2 Jan 2027, D273; LA05-4): a strategy never passes on bank
interest.
G067 (OH-5): every strategy also gets the R1 evidence bar (register R1) - t-statistic, deflated Sharpe with every
trial counted (the model's inventory + every algo run here), placebo percentile against seeded random-entry runs with
the strategy's own stop / target / exit rules, 90% block-bootstrap range, per-year table and the D45 tier - on its
post-tax next_open monthly excess vs the NIFTY 50 TRI (EXIT: the edge after the signal vs the universe). Shown,
information only: it never changes the activation. Placebos are cached by algo.json + the window's last day + store
manifest + costs_tax.json + the benchmark files (evidence.placebos.cache_key) and re-run only when one changes.

Deterministic: same store + config -> same stats (stats_hash). Survivorship-biased until market-data past_members/
exists (W3.2); the label says so.

CLI:
  python engine/algo/algo_backtest.py --store .data/market-data --out engine/config/algo_stats.json
         [--benchmarks engine/config/benchmarks] [--end YYYY-MM-DD] [--placebos 100 --workers 2]
  --benchmarks must be inside the repository; benchmarks.dir is written repo-relative (G129).
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import hashlib
import json
import math
import multiprocessing
import random
import statistics
import sys
import time
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

import backtest as bt  # noqa: E402  (Step 4 helpers: curve_metrics, load_benchmarks, git_commit, canon_json)
import costs_tax  # noqa: E402
import index_history  # noqa: E402
from algo.data import AlgoData, load_benchmark_dir  # noqa: E402
from algo import rebase as RB  # noqa: E402
from algo.signals import SignalEngine  # noqa: E402
from algo import strategies as S  # noqa: E402
from research import backtest_evidence as be  # noqa: E402  (monthly excess helpers, D45 tier)
from research import evidence as ev  # noqa: E402  (the R1 bar: t-stat, DSR, placebo, bootstrap, per-year)

REPO = _ENGINE.parent
CONFIG = _ENGINE / "config" / "algo.json"
STATS = _ENGINE / "config" / "algo_stats.json"
MODEL = _ENGINE / "config" / "model.json"
BCFG = _ENGINE / "config" / "backtest.json"
UNIVERSE_CSV = _ENGINE / "config" / "universe" / "nifty500.csv"
# 04-3: NSE Indices' Nifty Total Market list (dated, fetch_log.json beside it) names the industry of the past Nifty 500
# members that are still among NSE's 750 largest; nifty500.csv names today's members only
TOTAL_MARKET_CSV = _ENGINE / "config" / "universe" / "lists_2026-12-16" / "ind_niftytotalmarket_list.csv"
MAX_NO_SECTOR_SHARE = 0.02     # more eligible stock-days without a sector: sector_rotation is Information only
BENCH_DIR = _ENGINE / "config" / "benchmarks"
WARMUP_SESSIONS = 260          # longest lookback (252 sessions) + a few: every strategy can fire from day one
VARIANTS = ("next_open", "vwap")
# G067 (OH-5): the R1 evidence bar per strategy. The model's own trial inventory is read from the committed
# Performance-page file (backtest_evidence.py --site-json); its algo row (flat 17 until it says otherwise in
# n_trials_algo) is replaced by every algo run of THIS file (each strategy x each fill variant).
MODEL_EVIDENCE = REPO / "website" / "data" / "performance_evidence.json"
MODEL_ALGO_ROWS_DEFAULT = 17
PLACEBO_SEED = 20261218
PLACEBO_VERSION = 6            # 2: dividends credited, payouts are no stop (04-2); unexplained jumps left out (07-2)
#                                3: an unexplained jump is sold at the next open with costs (audit #3 B3)
#                                4: a waiting half sale gives way to the full exit before a demerger (audit #4 B13)
#                                5: no entry in series BE / BZ (P5-4), only full, fully measured months of an exit rule (P5-6)
#                                6: no share with an exit signal of a rule that passed (LA05-7); the share of runs that pass the screen (LA05-12)
                               # bump when the placebo design changes (part of the cache key)
TIE_DP = 8                     # placebo statistic rounded to 8 dp before ranking (ties count half, evidence.py)
EVIDENCE_EFFECT = ("information only: R1 (Jay, 10 Dec 2026) - failing any test is information only; the ACTIVE / "
                   "INFORMATION_ONLY activation rule of algo.json is unchanged by these numbers")


def repo_relative(p) -> str:
    """G129 (PLAN-6): a path inside the repository as a repo-relative POSIX string ('engine/config/benchmarks'),
    whatever form it was given in (absolute, relative to the working folder, with '..'). A path outside the
    repository is refused (ValueError): no runner or sandbox path is ever written into a published file."""
    q = Path(p).resolve()
    try:
        return q.relative_to(REPO.resolve()).as_posix()
    except ValueError:
        raise ValueError(f"benchmarks folder {p} is outside the repository {REPO}: refused (G129, PLAN-6); "
                         "pass engine/config/benchmarks") from None


def load_cfg(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))


def load_sectors(path: Path = UNIVERSE_CSV, past_path: Path | None = TOTAL_MARKET_CSV) -> dict:
    """{symbol: NSE sector}: the reviewed universe file, then - for a symbol it does not have (a past member, 04-3) - the
    Industry column of the Nifty Total Market list, spelled as in the universe file. A stock in neither has none."""
    out = {}
    if Path(path).exists():
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                s = (r.get("symbol") or "").strip().upper()
                if s and (r.get("sector") or "").strip():
                    out[s] = r["sector"].strip()
    if past_path is not None and Path(past_path).exists():
        name = {v.replace(",", ""): v for v in out.values()}          # 'Oil Gas & ...' = 'Oil, Gas & ...'
        with open(past_path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                s, ind = (r.get("Symbol") or "").strip().upper(), (r.get("Industry") or "").strip()
                if s and ind and s not in out:
                    out[s] = name.get(ind.replace(",", ""), ind)
    return out


def sector_coverage(eng: SignalEngine, days: list[str]) -> dict:
    """04-3: the share of eligible stock-days whose stock has no sector (sector_rotation can neither rank nor buy it)."""
    total, missing, names = 0, 0, set()
    for day in days:
        e = eng.eligible(day)
        no = [s for s in e if not eng.d.sectors.get(s)]
        total, missing = total + len(e), missing + len(no)
        names.update(no)
    share = missing / total if total else 1.0
    return {"eligible_stock_days": total, "without_sector": missing, "without_sector_pct": _r(100 * share, 2),
            "symbols_without_sector": len(names), "limit_pct": 100 * MAX_NO_SECTOR_SHARE,
            "ok": share <= MAX_NO_SECTOR_SHARE}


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
    at the rate in force on the previous session (same rule as engine/backtest.py, W3.5 / B4).
    Dividends (04-2, backtest rule 6C-M1): a position held at the previous close is credited every dividend NSE's text
    gives, on the ex-date before that session's fills, and its stop / target / highest close fall by the payout (G158);
    the post-tax account pays the slab tax on dividends and interest at each FY end (backtest.slab_tax_rate)."""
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
    exposure, cancelled = [], {"no_bar": 0, "at_or_below_stop": 0, "no_cash": 0, "regime": 0, "surveillance_series": 0}
    cf_st = cf_lt = 0.0
    nav_prev = capital
    interest = dividends = overdraft = 0.0
    interest_rows: list[tuple[str, float]] = []      # LA05-4: the interest of each day, so that the 12-month mark can leave it out
    min_cash = capital
    income: list[tuple[str, float]] = []   # dividends and interest, taxed at the slab rate in the post-tax account
    rate_flags: set[str] = set()          # G062 (MB-2): EXPIRED_RATE flags of the tax / cost constants used

    def bucket(sym, day):
        return d.liquidity_bucket(sym, day)

    def mark(sym, day):
        x = d.series[sym]
        k = x.index_on_or_before(day)
        return pos[sym]["qty"] * x.c[k]

    def pay_fy(fy, day):
        nonlocal cash, cf_st, cf_lt
        slab = sum(g * bt.slab_tax_rate(d_, costs, rate_flags) for d_, g in income if costs_tax.financial_year(d_) == fy)
        if slab:
            tax_by_fy[fy] = round(slab, 2)
            if pay_tax:
                cash -= slab
        rows = [r for r in realised if costs_tax.financial_year(r["sell_date"]) == fy]
        if not rows and not cf_st and not cf_lt:
            return
        res = costs_tax.fy_tax(rows, carried_stcl=cf_st, carried_ltcl=cf_lt, constants=costs,
                               surcharge_rate=bt.investor_surcharge(day, costs))
        rate_flags.update(f for f in res["flags"] if f.startswith("EXPIRED_RATE:"))
        cf_st, cf_lt = res["carry_forward_stcl"], res["carry_forward_ltcl"]
        tax_by_fy[fy] = round(slab + res["tax_inr"], 2)
        if pay_tax and res["tax_inr"] > 0:
            cash -= res["tax_inr"]

    for k, day in enumerate(days):
        # 0. idle cash earns the sourced yield in force on the previous session (0 where not sourced)
        #    04-8 (G055, ST7-6, as engine/backtest.py): a negative balance after an FY tax bill pays the same rate
        if k and cash and cash_rate is not None:
            y = cash_rate(days[k - 1]) or 0.0
            if y:
                gain = cash * y * (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[k - 1])).days / 365.0
                cash += gain
                if gain > 0:
                    interest += gain
                    interest_rows.append((day, gain))
                    income.append((day, gain))
                else:
                    overdraft += gain
        # 0b. dividend / rights ex-dates since the previous session, before the fills
        if k:
            for sym, p in pos.items():
                x = d.series[sym]
                for c in RB.cash_between(x, days[k - 1], day):
                    if c["kind"] == "DIVIDEND":
                        j = x.index_on_or_before(days[k - 1])
                        cr = p["qty"] * x.c[j] * c["share"]
                        cash += cr
                        dividends += cr
                        income.append((day, cr))
                        p["legs_gain"] = p.get("legs_gain", 0.0) + cr
                        p["legs_r"] = p.get("legs_r", 0.0) + p["left"] * x.c[j] * c["share"] / (p["entry_price"] - p["stop0"])
                    for f in ("stop", "target", "high_close"):
                        if p[f] is not None:
                            p[f] *= c["factor"]
                    p["cash_k"] *= c["factor"]
            for e in entries:
                for c in RB.cash_between(d.series[e["symbol"]], e["signal_date"], day):
                    e["stop"] *= c["factor"]
                    if e["target"] is not None:
                        e["target"] *= c["factor"]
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
            # G165 (S14): SCALE_OUT sells `fraction` of the position (a partial leg); any other state sells the rest
            part = ex["state"] == "SCALE_OUT"
            p = pos[sym] if part else pos.pop(sym)
            frac = float(ex.get("fraction") or 0.5) if part else 1.0
            value = p["qty"] * frac * px
            cs = costs_tax.trade_cost("sell", value, day, liquidity_bucket=bucket(sym, ex["signal_date"]),
                                      constants=costs)
            rate_flags.update(f for f in cs["flags"] if f.startswith("EXPIRED_RATE:"))
            c = cs["total_inr"]
            cash += value - c
            gain = value - c - p["basis"] * frac                # net P&L of the leg (cash, STT included)
            # the tax gain keeps STT out of the basis and the sale deductions (6A.1, costs_tax.STT_TAX_RULE)
            tax_gain = value - cs["tax_deductible_inr"] - p["tax_basis"] * frac
            realised.append({"buy_date": p["entry_date"], "sell_date": day, "gain_inr": tax_gain})
            # one trade = the whole round trip: the legs' rupees add up; R = the legs' R weighted by the share sold
            p["legs_gain"] = p.get("legs_gain", 0.0) + gain
            p["legs_tax_gain"] = p.get("legs_tax_gain", 0.0) + tax_gain
            p["legs_r"] = p.get("legs_r", 0.0) + p["left"] * frac * (px - p["entry_price"]) / (p["entry_price"] - p["stop0"])
            del exits[sym]
            if part:
                p["qty"] *= 1 - frac
                p["basis"] *= 1 - frac
                p["tax_basis"] *= 1 - frac
                p["left"] *= 1 - frac
                p["scaled"] = True
                continue
            trades.append({"symbol": sym, "entry_date": p["entry_date"], "exit_date": day, "exit_reason": ex["state"],
                           "sessions": p["sessions"], "net_pnl_inr": p["legs_gain"], "basis_inr": p["basis0"],
                           "tax_gain_inr": p["legs_tax_gain"],
                           "net_return": p["legs_gain"] / p["basis0"],
                           "r_multiple": p["legs_r"], "scaled_out": bool(p.get("scaled"))})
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
                        "basis0": value + c, "tax_basis": value + cb["tax_deductible_inr"], "left": 1.0,
                        "stop": e["stop"], "stop0": e["stop"], "target": e["target"], "high_close": None,
                        "sessions": 0, "cash_k": 1.0, "signal_date": e["signal_date"]}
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
        min_cash = min(min_cash, cash)
        curve.append([day, round(nav, 2)])
        exposure.append(invested / nav if nav > 0 else 0.0)
        nav_prev = nav
        if nxt is None:
            break
        # 4. signals at this close for the next fill
        for sym in sorted(pos):
            p = pos[sym]
            # 07-2, audit #3 B3: a price jump nothing recorded explains is known only at this close. As in backtest.py (AR-D30,
            # D122) no stop is read off it and the stock is sold at the next open, with costs; before, it was closed at the
            # close BEFORE the jump without costs, which nobody could have done. The paper sub-ledger keeps it frozen (D154 (1))
            if RB.residual_between(d.series[sym], days[k - 1] if k else p["signal_date"], day):
                exits[sym] = {"state": "PRICE_JUMP_UNEXPLAINED", "signal_date": day, "waited": 0}
                continue
            waiting = exits.get(sym)
            # audit #4 B13 (as audit #3 B7 in backtest.py): a waiting SCALE_OUT sells a part only; the full exit takes its place
            if d.in_demerger_window(sym, nxt) and (waiting is None or waiting["state"] == "SCALE_OUT"):
                exits[sym] = {"state": "DEMERGER_WINDOW", "signal_date": day, "waited": 0}
                continue
            if waiting:
                continue
            if d.series[sym].pos.get(day) is None:
                continue
            if RB.unread_cash(eng, d.series[sym], p["signal_date"], day):     # payout without an amount: no exit yet
                continue
            chk = p if p["cash_k"] == 1.0 else {**p, "stop0": p["stop0"] * p["cash_k"],
                                                "entry_price": p["entry_price"] * p["cash_k"]}
            res = eng.exit_on(sid, sym, day, chk, strat=strat)
            p["stop"] = chk["stop"]                     # a raised stop after a partial sale (G165)
            if res:
                exits[sym] = {"state": res[0], "signal_date": day, "waited": 0,
                              "fraction": float((strat.get("scale_out") or {}).get("fraction", 0.5))
                              if res[0] == "SCALE_OUT" else 1.0}
        if regime is not None and regime.state(day) != "RISK_ON":
            if signals.get(day):
                cancelled["regime"] += len(signals[day])
            continue
        slots = maxpos - len(pos) + sum(1 for q in exits.values() if q["state"] != "SCALE_OUT")
        for s in signals.get(day) or ():
            if slots <= 0:
                break
            if s["symbol"] in pos or d.in_demerger_window(s["symbol"], nxt):
                continue
            if d.in_surveillance(s["symbol"], day):        # P5-4: the live list never buys in series BE / BZ (6A.7)
                cancelled["surveillance_series"] += 1
                continue
            entries.append({"symbol": s["symbol"], "stop": s["stop"], "target": s["target"], "signal_date": day})
            slots -= 1
    return {"curve": curve, "trades": trades, "tax_by_fy": tax_by_fy, "open_at_end": len(pos),
            "cash_interest_inr": round(interest, 2), "interest_rows": interest_rows, "dividends_inr": round(dividends, 2),
            "min_cash_inr": round(min_cash, 2), "overdraft_interest_inr": round(overdraft, 2), "rate_flags": sorted(rate_flags),
            "exposure": statistics.fmean(exposure) if exposure else 0.0, "cancelled": cancelled}


# ============================================================================ G153 (S10): losing streaks
STREAK_SEED = 20261219
STREAK_DRAWS = 1000


def max_losing_streak(outcomes) -> int:
    """Longest run of losing trades (net result <= 0 after costs; a scratch trade counts as a loss, the same split
    as trade_metrics) in the order given."""
    best = run_ = 0
    for o in outcomes:
        run_ = run_ + 1 if o <= 0 else 0
        best = max(best, run_)
    return best


def losing_streak_stats(trades: list[dict], *, key: str, draws: int = STREAK_DRAWS) -> dict:
    """G153 (Jay S10, D85): the backtest's normal losing streak. max = the longest run of losing trades in the real
    exit order (exit date, then symbol); p95 = the 95th percentile of the longest run over `draws` seeded random
    orders of the same trades (a bootstrap of the trade ORDER: same wins and losses, shuffled; seed from the
    strategy and variant, so the numbers are reproducible). The live paper sub-ledger compares its current streak
    with these (subledger.streak_level): above p95 = AMBER, above max = RED; never a change of status."""
    seq = [t["net_pnl_inr"] for t in sorted(trades, key=lambda t: (t["exit_date"], t["symbol"]))]
    out = {"trades": len(seq), "losses": sum(1 for v in seq if v <= 0), "max_losing_streak": max_losing_streak(seq),
           "p95_losing_streak": None, "draws": draws, "seed": f"{STREAK_SEED}:{key}",
           "method": "max = longest run of losing trades (net <= 0 after costs, pre-tax) in exit order; p95 = 95th "
                     "percentile of the longest run over seeded random orders of the same trades"}
    if not seq:
        return out
    rng = random.Random(out["seed"])
    xs = list(seq)
    runs = []
    for _ in range(draws):
        rng.shuffle(xs)
        runs.append(max_losing_streak(xs))
    runs.sort()
    out["p95_losing_streak"] = runs[max(0, math.ceil(0.95 * draws) - 1)]
    return out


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


def last12_without_interest(pre: dict, start: str, end: str) -> dict:
    """LA05-4 (Jay, 2 Jan 2027, D273): the 12-month result less the T-bill interest that idle cash earned in these 12 months."""
    pts = [p for p in pre["curve"] if start <= p[0] <= end]
    if len(pts) < 2 or pts[0][1] <= 0:
        return {"cash_interest_inr": None, "net_return_without_interest_pct": None}
    got = sum(g for d, g in pre.get("interest_rows") or () if pts[0][0] < d <= pts[-1][0])
    return {"cash_interest_inr": _r(got, 2), "net_return_without_interest_pct": _r(100 * ((pts[-1][1] - got) / pts[0][1] - 1), 4)}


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
           "start_value_inr_post_tax": post["curve"][0][1] if post["curve"] else None,     # G127
           "end_value_inr_post_tax": post["curve"][-1][1] if post["curve"] else None,
           "last_12m": {"from": l12, "to": end,
                        "net_return_pct": _r(100 * _ret(pre["curve"], l12, end), 4) if _ret(pre["curve"], l12, end) is not None else None,
                        **last12_without_interest(pre, l12, end),
                        "basis": "pre-tax equity curve after costs; net_return_pct holds the T-bill interest on idle cash, the mark "
                                 "reads net_return_without_interest_pct (D273)",
                        "trades_closed": len(t12),
                        "expectancy_inr": _r(statistics.fmean(t["net_pnl_inr"] for t in t12), 2) if t12 else None},
           "vs_benchmark": bench_compare(pre["curve"], data, start, end),
           "vs_benchmark_post_tax": bench_compare(post["curve"], data, start, end, basis="post-tax, after costs"),
           "vs_nifty500_price": bench_compare(pre["curve"], data, start, end, "Nifty 500"),
           "cash_interest_inr_pre_tax": pre.get("cash_interest_inr"),
           "dividends_inr_pre_tax": pre.get("dividends_inr"),
           "min_cash_inr_post_tax": post.get("min_cash_inr"),
           "overdraft_interest_inr_post_tax": post.get("overdraft_interest_inr"),
           "fills_cancelled": pre["cancelled"],
           "basis": dict(BASIS_BUY),
           "note": "trade metrics after costs (pre-tax account); CAGR and drawdown pre- and post-tax"}
    out["excess_return_pct_post_tax"] = (out["vs_benchmark_post_tax"] or {}).get("excess_return_pct")
    return out


# Batch 6A.5 (review C1 #2): the basis of every number of a BUY strategy (pre-tax or post-tax), written into the
# stats file and shown on the Algo Lab page. The planning report once put a POST-tax CAGR beside an excess worked
# out on the PRE-tax curve; every strategy uses the same NIFTY 50 TRI return, so this is a labelling fix.
BASIS_BUY = {"trades, win_rate_pct, profit_factor, expectancy_inr, expectancy_pct": "after costs, pre-tax",
             "cagr_pct_pre_tax, max_drawdown_pct_pre_tax, last_12m.net_return_pct": "pre-tax, after costs, with the interest on idle cash",
             "last_12m.net_return_without_interest_pct": "pre-tax, after costs, without the interest on idle cash (the 12-month mark)",
             "cagr_pct_post_tax, max_drawdown_pct_post_tax, tax_paid_inr": "post-tax, after costs (capital gains, and "
                                                                           "slab tax on dividends and interest)",
             "vs_benchmark.excess_return_pct": "pre-tax, after costs (strategy) vs the index total return",
             "excess_return_pct_post_tax": "post-tax, after costs (strategy) vs the index total return"}
BASIS_EXIT = ("event study on prices: forward return from the next open (or VWAP) to the close 20 sessions after the "
              "signal, minus the equal-weight eligible universe on the same dates; no costs, no tax (nothing is "
              "traded)")


def activation(stats_open: dict | None, rule: dict, side: str, research: bool = False) -> tuple[str, list[str]]:
    """ACTIVE / INFORMATION_ONLY with every failed criterion named (algo.json activation). research = the strategy is
    an algo.json research setting (RN-3, Jay D126): always INFORMATION_ONLY, reason RESEARCH_SETTING first."""
    if not stats_open:
        return "INFORMATION_ONLY", (["RESEARCH_SETTING"] if research else []) + ["NO_STATS"]
    if research:
        st, why = activation(stats_open, rule, side)
        return "INFORMATION_ONLY", ["RESEARCH_SETTING"] + why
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
    l12 = (stats_open.get("last_12m") or {}).get("net_return_without_interest_pct")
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
                end: str, min_events: int | None = None, rows_out: list | None = None) -> dict:
    d = eng.d
    last_event = {}
    rows = []
    univ_cache = {}

    def fwd(x, i):
        if i + horizon >= len(x.dates) or x.dates[i + horizon] > end:      # 04-10: not known yet on `end`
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
    if rows_out is not None:
        rows_out.extend(rows)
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


# ============================================================================ G067 (OH-5): R1 evidence per strategy
def tri_curve(data: AlgoData, curve: list) -> tuple[list, list]:
    """The strategy curve and the NIFTY 50 TRI on the store sessions both hold (same rule as bench_compare)."""
    ix = data.index.get("Nifty 50 TRI") or {}
    pts = dict(zip(ix.get("dates") or [], ix.get("close") or []))
    common = [[d, v] for d, v in curve if d in pts]
    return common, [[d, pts[d]] for d, _ in common]


def monthly_excess(data: AlgoData, curve: list) -> list[tuple[str, float]]:
    """Monthly (post-tax strategy return - NIFTY 50 TRI return), both on common sessions (backtest_evidence rule)."""
    a, b = tri_curve(data, curve)
    return be.excess_series(a, b) if len(a) >= 2 else []


def _round_monthly(m: dict) -> dict:
    return {k: round(float(v), 10) for k, v in sorted(m.items())}


def _excess_sr(xs) -> float | None:
    """Per-month Sharpe of a monthly excess series (None below 3 months or with zero spread: never made up)."""
    if len(xs) < 3:
        return None
    try:
        return ev.sharpe(xs)
    except ValueError:
        return None


def _annual_mean(xs) -> float | None:
    return round(statistics.fmean(xs) * be.PERIODS, TIE_DP) if xs else None


def placebo_signals(eng: SignalEngine, st: dict, days: list[str], signals: dict, rng: random.Random, avoid: dict | None = None) -> dict:
    """Random-entry stand-in for one strategy (G067): each real signal of a day is replaced by a seeded random
    symbol from that day's eng.eligible(day) (drawn without replacement: no symbol twice a day), with the strategy's
    own stop_level / target_level on that symbol (gap_fill: the close before the gap day, as e_gap_up) and, in
    simulate(), its own exit rules. A share in series BE / BZ is neither replaced nor drawn (P5-4: it is never
    bought), nor a share in avoid {day: symbols} (LA05-7: an exit signal of a rule that passed, 04-5: `signals` is already
    without them). A symbol without a defined risk (stop missing or not below the close) is passed over."""
    d = eng.d
    out = {}
    for day in days:
        real = [h for h in signals.get(day) or () if not d.in_surveillance(h["symbol"], day)]
        if not real:
            continue
        elig = eng.eligible(day)
        no = (avoid or {}).get(day, ())
        cands = [c for c in sorted(elig) if c not in no and not d.in_surveillance(c, day)]
        rng.shuffle(cands)                      # drawn without replacement: no symbol twice a day
        lst = []
        for sym in cands:
            if len(lst) >= len(real):
                break
            x, i = d.series[sym], elig[sym]
            if st["stop"].get("type") == "gap_fill":   # the close before the gap day G = i - (hold - 1), as e_gap_up
                g = i - (int((st.get("params") or {}).get("hold_sessions", 3)) - 1)
                stop = x.c[g - 1] if g >= 1 else None
            else:
                stop = S.stop_level(st["stop"], x, eng.ind(sym), i)
            c = x.c[i]
            if stop is None or not (0 < stop < c):
                continue                        # no defined risk on this symbol: the next random one
            lst.append({"symbol": sym, "i": i, "stop": stop, "target": S.target_level(st.get("target"), c, stop),
                        "strength": 0.0})
        out[day] = lst
    return out


def placebo_event_rows(eng: SignalEngine, days: list[str], rows: list, *, horizon: int, variant: str,
                       rng: random.Random) -> list:
    """EXIT placebo: each real event day gets one seeded random eligible symbol; its forward return vs the same
    day's universe mean (the event study's own rule)."""
    d = eng.d
    out = []
    for day, _r0, u in rows:
        elig = eng.eligible(day)
        cands = sorted(elig)
        rng.shuffle(cands)
        for sym in cands:
            x, i = d.series[sym], elig[sym]
            if i + horizon >= len(x.dates) or x.dates[i + horizon] > days[-1]:       # 04-10
                continue
            p0 = fill_price(x, i + 1, variant)
            if not p0:
                continue
            out.append((day, x.c[i + horizon] / p0 - 1, u))
            break
    return out


def exit_months(days: list[str], horizon: int) -> set[str]:
    """D154 (8) for the EXIT rules (audit 1, P5-6): the calendar months the window covers in full and whose events are all
    measured - the return of an event is known `horizon` sessions after its day."""
    return be.full_months([[d, 1.0] for d in days[:max(0, len(days) - horizon)]])


def exit_monthly_edge(rows: list, months: set[str]) -> list[tuple[str, float]]:
    """EXIT strategies (G067, step 12): per calendar month of `months` (exit_months), the mean of (universe - stock)
    forward return over the month's events - positive = the stock did worse than the universe after the exit signal (the
    exit helped)."""
    by = {}
    for day, r, u in rows:
        if day[:7] in months:
            by.setdefault(day[:7], []).append(u - r)
    return [(m, statistics.fmean(v)) for m, v in sorted(by.items())]


_PL = {}                          # fork-shared state of the placebo workers (set before the pool starts)


def _placebo_job(job):
    kind, sid, k = job
    st, eng, days, sigs, kw = _PL["st"][sid], _PL["eng"], _PL["days"], _PL["sigs"][sid], _PL["kw"]
    rng = random.Random(f"{PLACEBO_SEED}:{sid}:{k}")
    if kind == "BUY":
        ps = placebo_signals(eng, st, days, sigs, rng, _PL["avoid"])
        pre, post = (simulate(eng, st, days, ps, pay_tax=t, **kw) for t in (False, True))
        passed = activation(variant_stats(pre, post, eng.d, days[0], days[-1]), _PL["rule"], "BUY")[0] == "ACTIVE"       # LA05-12
        return sid, _annual_mean([x for _, x in monthly_excess(eng.d, post["curve"])]), passed
    rows = placebo_event_rows(eng, days, _PL["rows"][sid], horizon=_PL["horizon"], variant="next_open", rng=rng)
    return sid, _annual_mean([x for _, x in exit_monthly_edge(rows, _PL["months"])]), None


def run_placebos(eng, strategies: dict, days, sigs, kw, *, n: int, workers: int, rule: dict, avoid=None, rows=None, horizon=20) -> dict:
    """{strategy id: {"values": [annualised mean monthly excess (BUY) or edge (EXIT) of each placebo run], "pass_share_pct": how many of
    100 of these runs pass the strategy's own screen `rule` (LA05-12; None for an EXIT rule)}} - seeded per strategy and run number, so
    the values do not depend on the number of workers."""
    _PL.clear()
    _PL.update(st=strategies, eng=eng, days=days, sigs=sigs, kw=kw, rows=rows or {}, horizon=horizon,
               months=exit_months(days, horizon), rule=rule, avoid=avoid or {})
    jobs = [(st["side"] if st["side"] == "BUY" else "EXIT", sid, k) for sid, st in strategies.items() for k in range(n)]
    out, passed = {sid: [None] * n for sid in strategies}, {sid: 0 for sid in strategies}
    if workers > 1 and len(jobs) > 1 and "fork" in multiprocessing.get_all_start_methods():
        with multiprocessing.get_context("fork").Pool(workers) as pool:
            res = pool.map(_placebo_job, jobs, chunksize=max(1, len(jobs) // (workers * 8)))
    else:
        res = [_placebo_job(j) for j in jobs]
    for (kind, sid, k), (_sid, v, ok) in zip(jobs, res):
        out[sid][k] = v
        passed[sid] += bool(ok)
    _PL.clear()
    return {sid: {"values": [v for v in vals if v is not None],
                  "pass_share_pct": _r(100 * passed[sid] / n, 1) if n and strategies[sid]["side"] == "BUY" else None}
            for sid, vals in out.items()}


def strategy_evidence(series: list[tuple[str, float]], span: tuple[str, str] | None, *, n_trials: int,
                      var_trial_sr: float | None, placebo_values: list | None, n50_curve: list,
                      basis: str, placebo_statistic: str = "annualised mean monthly excess (post-tax)") -> dict:
    """R1 bar (register R1, spec 13.5; engine/research/evidence.py) on one strategy's monthly series. Every number
    is shown; the label is information only (EVIDENCE_EFFECT) - it never changes ACTIVE / INFORMATION_ONLY.
    placebo not run / no same-basis trial variance -> that number is None and its test False (never passed by
    default, the backtest_evidence rule)."""
    xs = [x for _, x in series]
    base = {"basis": basis, "months": len(xs), "effect": EVIDENCE_EFFECT,
            "n_trials": n_trials, "var_trial_sharpe_per_month": var_trial_sr,
            "placebo_runs": len(placebo_values or [])}
    if len(xs) < 4 or _excess_sr(xs) is None:
        return {**base, "status": "NOT_COMPUTED", "reason": f"{len(xs)} months of excess returns (at least 4 with a "
                "non-zero spread are needed)", "t_stat": None, "dsr": None, "deflated_sharpe": None,
                "placebo_percentile": None, "label": "Insufficient history", "tests": {}}
    try:
        res = ev.evaluate(xs, series, be.PERIODS, n_trials, var_trial_sr or 0.0,
                          placebo_values if placebo_values else [math.inf], span=span)
    except ValueError as exc:            # e.g. a non-positive PSR variance term: shown, never a crash of the job
        return {**base, "status": "NOT_COMPUTED", "reason": f"evidence statistics not computable: {exc}",
                "t_stat": None, "dsr": None, "deflated_sharpe": None, "placebo_percentile": None,
                "label": "Insufficient history", "tests": {}}
    mean_ann = _annual_mean(xs)
    pp = ev.placebo_percentile(mean_ann, placebo_values) if placebo_values else None
    res["tests"]["placebo"] = pp is not None and pp >= res["bar"]["placebo_pct_min"]
    dsr = res["dsr"]["dsr"] if var_trial_sr is not None else None
    if dsr is None:
        res["tests"]["deflated_sharpe"] = False
    label = res["label"]
    if not all(res["tests"].values()) and label.startswith("Actionable"):
        label = "Insufficient history" if not res["tests"]["length"] else "Information only"
    years = len(xs) / be.PERIODS
    tier = be.tier_check(years, n50_curve, res["tests"]) if len(n50_curve) >= 2 else None
    r = lambda v, n=6: None if v is None or not math.isfinite(v) else round(float(v), n)  # noqa: E731
    bs = res["bootstrap_range_yearly_excess"]
    py = res["per_year"]
    return {**base, "status": "OK",
            "t_stat": r(res["t_stat"], 4), "t_needed": res["t_needed"],
            "sharpe_per_month": r(res["dsr"]["sr"]), "sr0": r(res["dsr"]["sr0"]) if dsr is not None else None,
            "dsr": r(dsr, 4), "deflated_sharpe": r(dsr, 4),
            "placebo_percentile": r(pp, 2), "placebo_statistic": placebo_statistic,
            "mean_excess_annual": r(res["mean_excess_annual"]),
            "bootstrap_range_yearly_excess": {"lo": r(bs["lo"]), "hi": r(bs["hi"]), "level": bs["level"],
                                              "block": res["bootstrap"]["block"]},
            "years": r(years, 4), "min_track_record_years": r(res["min_track_record_years"], 2),
            "per_year": [{"year": q["year"], "excess": r(q["excess"]), "months": q["months"], "partial": q["partial"]}
                         for q in py["rows"]],
            "years_beaten_share": r(py["years_beaten_share"], 4),
            "max_single_year_share": r(py["max_single_year_share"], 4),
            "tests": dict(res["tests"]),
            "tier": (tier or {}).get("tier"), "label": label}


def _shown_path(p) -> str:
    """Repo-relative inside the repository, else the bare file name (no runner or sandbox path, PLAN-6)."""
    try:
        return repo_relative(p)
    except ValueError:
        return Path(p).name


def model_trials(path: Path = MODEL_EVIDENCE) -> dict:
    """The model evidence's trial count without its algo row (that row is replaced by this file's own runs)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        n = int(doc["n_trials"])
    except (OSError, ValueError, KeyError, TypeError):
        return {"source": _shown_path(path), "n_trials": None, "algo_rows": None, "without_algo": 0,
                "status": "MISSING"}
    algo = int(doc.get("n_trials_algo") or MODEL_ALGO_ROWS_DEFAULT)
    return {"source": _shown_path(path), "report": doc.get("report"), "n_trials": n, "algo_rows": algo,
            "without_algo": max(0, n - algo), "status": "OK"}


def benchmark_hashes(bench: dict | None) -> dict:
    """G360: {kind: {index: [[file name, sha256], ...]}} of the benchmark files this run really uses (load_benchmark_dir);
    a file that is missing or refused is not in it."""
    return {kind: {idx: [[f.get("file"), f.get("sha256")] for f in b.get("files") or [b]]
                   for idx, b in ((bench or {}).get(kind) or {}).items()} for kind in ("TRI", "PRICE")}


def run_input_hashes(store_dir, costs: dict) -> dict:
    """audit #3 B6: sha256 of the inputs of a placebo run that no other part of the key holds. None = no such file. audit #4 B12:
    also what AlgoData reads beside the store - model.json (gap limit, look-back, start value), backtest.json (demerger window,
    waiting days), the CLEARED rows of series_review.json, both sector lists and the Nifty 500 list the membership is rebuilt from
    (with its folder: the date counts). Not here, because no placebo reads them: corporate_action_overrides.json (it is worked into
    the store, whose manifest is in the key) and the quality snapshot (algo strategies trade every Nifty 500 member)."""
    hist = str((costs.get("risk_free_and_cash_yield") or {}).get("_history_file") or "")
    files = {"cash_yield_history": bt.COSTS.parent / hist if hist else None,
             "past_members_manifest": Path(store_dir) / bt.PAST_MEMBERS_DIR / "manifest.json", "index_membership_history": index_history.HISTORY,
             "model_config": MODEL, "backtest_config": BCFG, "series_review": bt.SERIES_REVIEW, "universe_csv": UNIVERSE_CSV,
             "total_market_csv": TOTAL_MARKET_CSV, "nifty500_list": index_history.NIFTY500_TODAY}
    out = {k: _sha(p) if p is not None and Path(p).is_file() else None for k, p in files.items()}
    return {**out, "nifty500_list_folder": Path(index_history.NIFTY500_TODAY).parent.name}


def placebo_cache_key(cfg_sha: str, end: str, manifest_sha: str | None, n: int, costs: dict, bench: dict | None,
                      inputs: dict | None = None) -> str:
    """Placebos re-run only when algo.json, the window's last day, the files of run_input_hashes, the store manifest (step 12), costs_tax.json (AS-43:
    `costs` = the loaded constants: every placebo pays its costs, slippage and tax) or a benchmark file (G360: the regime
    gate reads NIFTY 50 from them) changes."""
    costs_sha = hashlib.sha256(bt.canon_json(costs).encode()).hexdigest()
    return hashlib.sha256(bt.canon_json({"algo_config_sha256": cfg_sha, "window_end": end, "inputs_sha256": inputs or {},
                                         "store_manifest_sha256": manifest_sha, "costs_tax_sha256": costs_sha, "placebos": n,
                                         "benchmark_files_sha256": benchmark_hashes(bench),
                                         "seed": PLACEBO_SEED, "version": PLACEBO_VERSION}).encode()).hexdigest()


def cached_placebos(path, key: str) -> dict | None:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    pl = ((doc.get("evidence") or {}).get("placebos") or {})
    if pl.get("cache_key") != key:
        return None
    got = {sid: {"values": e.get("placebo_values"), "pass_share_pct": e.get("placebo_pass_share_pct")}
           for sid, e in ((sid, r.get("evidence") or {}) for sid, r in (doc.get("strategies") or {}).items())}
    return got if all(isinstance(v["values"], list) for v in got.values()) else None


# ============================================================================ G165 (S14): whole exit vs half at 1R
def scale_out_setting(cfg: dict) -> dict | None:
    so = ((cfg.get("research") or {}).get("scale_out_compare")) or None
    return {k: so[k] for k in ("at_r", "fraction", "trail")} if so else None


def _cmp_view(v: dict) -> dict:
    return {k: v.get(k) for k in ("trades", "profit_factor", "avg_r_multiple", "cagr_pct_post_tax",
                                  "max_drawdown_pct_post_tax", "tax_paid_inr", "expectancy_inr", "win_rate_pct")}


def scale_out_compare(whole: dict, half: dict, setting: dict, scaled_trades: int) -> dict:
    """Side by side (next_open fill): the strategy's own whole exit vs the same strategy with 'sell half at 1R, trail
    the rest' (post-tax CAGR, drawdown, profit factor, average R, tax paid). Research only (D126)."""
    return {"setting": dict(setting), "fill": "next_open",
            "whole_exit": _cmp_view(whole), "half_at_1r": _cmp_view(half),
            "half_at_1r_trades_scaled": scaled_trades,
            "basis": "after costs; CAGR, drawdown and tax post-tax; profit factor, expectancy and average R pre-tax "
                     "(the trade metrics' basis)",
            "effect": "research only (Jay, D126: not a core rule; the core keeps 'no fixed take-profit'); never "
                      "changes the strategy's status"}


# ============================================================================ run
def run(store_dir, *, out_path=None, bench_dir=None, end: str | None = None, cfg: dict | None = None,
        membership=None, fixed_universe=None, sectors=None, symbols=None, warmup: int = WARMUP_SESSIONS,
        run_date: str | None = None, placebos: int = 0, workers: int = 1, placebo_cache=None,
        model_evidence=MODEL_EVIDENCE) -> dict:
    """placebos: random-entry runs per strategy for the R1 placebo test (0 = not run: the placebo number is None and
    its test not passed); workers: processes for them; placebo_cache: an earlier stats file whose placebo values are
    reused when its cache key matches (default: out_path). run_date (YYYY-MM-DD) is required: no clock default
    (G220 - the CLI passes today's IST date)."""
    if not run_date:
        raise ValueError("run_date is required (G220: run() never reads the clock; the CLI passes --run-date, "
                         "default today's date in IST)")
    cfg = cfg or load_cfg()
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    bcfg = json.loads(BCFG.read_text(encoding="utf-8"))
    costs = costs_tax.load_constants()
    bdir = Path(bench_dir) if bench_dir else (BENCH_DIR if BENCH_DIR.exists() else None)
    bdir_rel = repo_relative(bdir) if bdir else None          # G129: refused before anything is read or written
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
    labels.append("DIVIDENDS_CREDITED: every dividend NSE's text gives is credited on its ex-date (rule 6C-M1); the "
                  "post-tax figures deduct slab tax on dividends and idle-cash interest (costs_tax.json "
                  "investor_income_tax_assumption, Jay's setting); rights entitlements are not credited")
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
    series: dict = {}                           # G067: (strategy, variant) -> (monthly excess, (curve, TRI) on common days)
    so_set = scale_out_setting(cfg)             # G165: the 'half at 1R' comparison setting (None = not run)
    cmp_series: list = []                       # its monthly excess series (each a trial of the deflated Sharpe)
    exit_rows: dict = {}
    expired: set[str] = set()                   # G062 (MB-2): EXPIRED_RATE flags of every run, kept in labels
    exit_recs: dict = {}
    for st in ex:
        rec = {"name": st["name"], "family": st["family"], "side": st["side"],
               "signals_in_window": sum(len(v) for v in sigs[st["id"]].values())}
        for var in VARIANTS:
            rows: list = []
            rec[var] = event_study(eng, st["id"], days, sigs[st["id"]], horizon=int(rule["exit_event_horizon_sessions"]),
                                   variant=var, end=stop_day, min_events=int(rule["exit_min_events"]), rows_out=rows)
            exit_rows[(st["id"], var)] = rows
        rec["research"] = bool(st.get("research"))
        rec["status"], rec["status_reasons"] = activation(rec["next_open"], rule, "EXIT", research=rec["research"])
        exit_recs[st["id"]] = rec
    stale = index_history.stale_flag(getattr(membership, "asof", None), stop_day)
    if stale:
        labels.append(f"{stale}: the index lists in use are from {membership.asof}, before the review of "
                      f"{index_history.next_review(membership.asof)}; sessions from that day on are judged on old members, "
                      "so every BUY strategy is Information only until the reviewed lists are added (03-4)")
    # 04-5 (Dec25, as the live rule): no entry on a stock with an EXIT signal of an ACTIVE strategy at the same close
    avoid = {}
    for st in ex:
        if exit_recs[st["id"]]["status"] == "ACTIVE":
            for day, hs in sigs[st["id"]].items():
                avoid.setdefault(day, set()).update(h["symbol"] for h in hs)
    if avoid:             # audit #2 A-F10: said, not hidden - the exit rule's screen saw the whole window
        labels.append("BUY signals on a stock with an exit signal of a rule that passed its screen are left out for the whole "
                      "window (04-5); that screen itself uses the whole window, so this part is judged with hindsight "
                      "(signals_blocked_by_active_exit gives the number)")
    blocked_n = {}
    for st in buy:
        rows_ = sigs[st["id"]]
        sigs[st["id"]] = {day: [h for h in hs if h["symbol"] not in avoid.get(day, ())] for day, hs in rows_.items()}
        blocked_n[st["id"]] = sum(len(v) for v in rows_.values()) - sum(len(v) for v in sigs[st["id"]].values())
    for st in buy:
        rec = {"name": st["name"], "family": st["family"], "side": st["side"],
               "signals_in_window": sum(len(v) for v in sigs[st["id"]].values()),
               "signals_blocked_by_active_exit": blocked_n[st["id"]]}
        for var in VARIANTS:
            kw = dict(variant=var, capital=capital, sizing=cfg["sizing"], costs=costs, max_wait=max_wait,
                      regime=regime if use_regime else None, cash_rate=cash_fn)
            pre = simulate(eng, st, days, sigs[st["id"]], pay_tax=False, **kw)
            post = simulate(eng, st, days, sigs[st["id"]], pay_tax=True, **kw)
            expired.update(pre["rate_flags"] + post["rate_flags"])
            rec[var] = variant_stats(pre, post, data, start, stop_day)
            # G067: the post-tax monthly series (so the model's trial inventory can count every algo run) and the
            # monthly excess vs the NIFTY 50 TRI that the R1 bar is computed on
            rec[var]["monthly_return_post_tax"] = _round_monthly(be.monthly_returns(post["curve"]))
            rec[var]["losing_streak"] = losing_streak_stats(pre["trades"], key=f"{st['id']}:{var}")    # G153
            series[(st["id"], var)] = (monthly_excess(data, post["curve"]), tri_curve(data, post["curve"]))
        if so_set and not st.get("scale_out"):          # G165: the same strategy with 'half at 1R' (research)
            st_h = {**st, "scale_out": so_set}
            kw = dict(variant="next_open", capital=capital, sizing=cfg["sizing"], costs=costs, max_wait=max_wait,
                      regime=regime if use_regime else None, cash_rate=cash_fn)
            pre_h = simulate(eng, st_h, days, sigs[st["id"]], pay_tax=False, **kw)
            post_h = simulate(eng, st_h, days, sigs[st["id"]], pay_tax=True, **kw)
            expired.update(pre_h["rate_flags"] + post_h["rate_flags"])
            rec["scale_out_compare"] = scale_out_compare(rec["next_open"], variant_stats(pre_h, post_h, data, start,
                                                                                         stop_day), so_set,
                                                         sum(1 for t in pre_h["trades"] if t.get("scaled_out")))
            cmp_series.append(monthly_excess(data, post_h["curve"]))
        rec["research"] = bool(st.get("research"))
        rec["status"], rec["status_reasons"] = activation(rec["next_open"], rule, "BUY", research=rec["research"])
        if stale:
            rec["status"], rec["status_reasons"] = "INFORMATION_ONLY", rec["status_reasons"] + ["MEMBERSHIP_STALE"]
        if st["id"] == "sector_rotation":
            cov = rec["sector_coverage"] = sector_coverage(eng, days)
            if not cov["ok"]:                   # 04-3: judged on survivors only -> never ACTIVE
                rec["status"] = "INFORMATION_ONLY"
                rec["status_reasons"] = rec["status_reasons"] + ["SECTOR_HISTORY_MISSING"]
                labels.append(f"SECTOR_SURVIVORSHIP_BIASED: sector_rotation cannot see {cov['without_sector_pct']}% of the "
                              f"eligible stock-days ({cov['symbols_without_sector']} past members have no sector in the "
                              "repo's NSE lists), mostly stocks that later left the index, so its result is biased "
                              f"upwards; it stays Information only above {cov['limit_pct']:g}%")
        out_s[st["id"]] = rec
    out_s.update(exit_recs)
    low = {sid: r["next_open"]["min_cash_inr_post_tax"] for sid, r in out_s.items() if r["side"] == "BUY"
           and (r["next_open"].get("min_cash_inr_post_tax") or 0) < -1}
    if low:
        w = min(low, key=low.get)
        labels.append(f"TAX_OVERDRAFT: in {len(low)} strategies the financial-year tax was larger than the free cash; the "
                      f"negative balance (largest Rs {-low[w]:,.0f}, {w}) pays the idle-cash rate until the next sale "
                      "(rule G055)")
    assumed = costs_tax.assumed_broker_rates(costs, start, stop_day)
    if assumed:
        labels.append("BROKER_CHARGES_ASSUMED: brokerage and DP charge are those of Jay's broker on the day they were read, used "
                      f"for the past years too (engine/config/costs_tax.json, D249): {', '.join(assumed)}")
    labels += sorted(expired)                     # res["flags"] of fy_tax / trade_cost: never dropped (AUD-B-09)
    # ------------------------------------------------------------------ G067: R1 evidence for every strategy
    cfg_sha = hashlib.sha256(bt.canon_json(cfg).encode()).hexdigest()
    man_sha = _sha(Path(store_dir) / "manifest.json")
    mt = model_trials(model_evidence)
    n_algo_runs = len(cfg["strategies"]) * len(VARIANTS) + len(cmp_series)    # RN-3: + each scale-out comparison
    n_trials = mt["without_algo"] + n_algo_runs
    srs_buy = [v for v in (_excess_sr([x for _, x in ex_]) for ex_, _c in series.values()) if v is not None]
    srs_buy += [v for v in (_excess_sr([x for _, x in ex_]) for ex_ in cmp_series) if v is not None]
    ex_months = exit_months(days, int(rule["exit_event_horizon_sessions"]))
    srs_exit = [v for v in (_excess_sr([x for _, x in exit_monthly_edge(r, ex_months)]) for r in exit_rows.values())
                if v is not None]
    var_buy = statistics.pvariance(srs_buy) if len(srs_buy) > 1 else None
    var_exit = statistics.pvariance(srs_exit) if len(srs_exit) > 1 else None
    pl_key = placebo_cache_key(cfg_sha, stop_day, man_sha, int(placebos), costs, bench, run_input_hashes(store_dir, costs))
    pl_vals, reused, t0 = {}, False, time.monotonic()
    if placebos > 0:
        cache_from = placebo_cache if placebo_cache is not None else out_path
        got = cached_placebos(cache_from, pl_key) if cache_from else None
        if got is not None and set(got) == set(out_s):
            pl_vals, reused = got, True
        else:
            kw_pl = dict(variant="next_open", capital=capital, sizing=cfg["sizing"], costs=costs, max_wait=max_wait,
                         regime=regime if use_regime else None, cash_rate=cash_fn)
            pl_vals = run_placebos(eng, {s_["id"]: s_ for s_ in cfg["strategies"]}, days, sigs, kw_pl,
                                   n=int(placebos), workers=int(workers), rule=rule, avoid=avoid,
                                   rows={sid: exit_rows[(sid, "next_open")] for sid, r_ in out_s.items()
                                         if r_["side"] != "BUY"},
                                   horizon=int(rule["exit_event_horizon_sessions"]))
    pl_seconds = round(time.monotonic() - t0, 1)
    for sid, rec in out_s.items():
        pl = (pl_vals.get(sid) if placebos > 0 else None) or {}
        pv = pl.get("values")
        if rec["side"] == "BUY":
            ex_, (cv, n50) = series[(sid, "next_open")]
            span = (cv[0][0], cv[-1][0]) if cv else None
            e = strategy_evidence(ex_, span, n_trials=n_trials, var_trial_sr=var_buy, placebo_values=pv,
                                  n50_curve=n50, basis="monthly excess return of the post-tax next_open curve (after "
                                  "costs and tax) vs the NIFTY 50 TRI")
        else:
            rows = exit_rows[(sid, "next_open")]
            ed = exit_monthly_edge(rows, ex_months)
            n50 = tri_curve(data, [[d_, 1.0] for d_ in days])[1]
            e = strategy_evidence(ed, (rows[0][0], rows[-1][0]) if rows else None, n_trials=n_trials,
                                  var_trial_sr=var_exit, placebo_values=pv, n50_curve=n50,
                                  basis="full calendar months only; monthly mean of (universe - stock) 20-session forward return after the exit "
                                        "signal (next open; prices, no costs, no tax): positive = the stock did worse "
                                        "than the universe",
                                  placebo_statistic="annualised mean monthly edge (universe - stock; prices, no costs, "
                                                    "no tax)")          # audit #3 B13
        e["placebo_values"] = list(pv) if pv is not None else None
        e["placebo_pass_share_pct"] = pl.get("pass_share_pct")
        rec["evidence"] = e
    evidence_doc = {
        "rule": "R1 evidence bar (register R1, Jay 10 Dec 2026; RESEARCH_UPGRADE_SPEC 13.5): t >= 3.0, deflated Sharpe "
                ">= 0.95 with every trial counted, placebo >= 95th percentile, 90% block-bootstrap lower bound > 0, "
                ">= 10 years else 'Insufficient history', beats the TRI in >= 60% of full years with no year above "
                "half the total excess; " + EVIDENCE_EFFECT,
        "bar": dict(ev.DEFAULT_BAR),
        "trials": {"n_trials": n_trials, "model": mt, "algo_runs_in_this_file": n_algo_runs,
                   "rule": "model evidence n_trials without its algo row + every algo run of this file (each "
                           "strategy x each fill variant, research settings included, + each BUY strategy's "
                           "'half at 1R' comparison run, RN-3)",
                   "scale_out_compare_runs": len(cmp_series),
                   "var_trial_sharpe_per_month_buy": var_buy, "runs_in_variance_buy": len(srs_buy),
                   "var_trial_sharpe_per_month_exit": var_exit, "runs_in_variance_exit": len(srs_exit),
                   "var_basis": "variance of the per-month Sharpe ratios of each run's monthly excess (BUY: vs the "
                                "NIFTY 50 TRI; EXIT: the monthly edge after the signal), all fill variants"},
        "placebos": {"n": int(placebos), "seed": PLACEBO_SEED, "version": PLACEBO_VERSION, "cache_key": pl_key,
                     "reused_from_cache": reused, "workers": int(workers), "seconds": pl_seconds,
                     "design": "each real signal's symbol replaced by a seeded random symbol from that day's eligible "
                               "universe (never one the strategy may not buy that day), with the strategy's own stop, target and exit rules (BUY: full post-tax "
                               "simulation, next open; EXIT: forward return vs the universe on the same days)",
                     "pass_share": "placebo_pass_share_pct of a BUY strategy: how many of 100 such runs pass the same screen (activation)",
                     "rerun_when": "algo.json, the window's last day, the store manifest or costs_tax.json changes"},
    }
    stats_hash = hashlib.sha256(bt.canon_json(out_s).encode()).hexdigest()
    doc = {
        "schema": "algo-stats-1.0",
        "about": "W5 strategy backtest results (engine/algo/algo_backtest.py). ACTIVE/INFORMATION_ONLY per "
                 "engine/config/algo.json activation (design choice 9 Dec 2026, W5). Rs figures are on the Rs 10 lakh "
                 "notional account; never a forecast.",
        "run_date": run_date,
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
        "benchmarks": {"dir": bdir_rel, "manifest_sha256": (bench or {}).get("manifest_sha256"),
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
        "costs": costs_meta(),
        "tax": "costs_tax.fy_tax per financial year, paid from cash at each FY end (post-tax runs)",
        "evidence": evidence_doc,
        "strategies": out_s,
        "stats_hash": stats_hash,
    }
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(doc, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    return doc


def costs_meta() -> dict:
    """G144 (S1, D85): what costs the numbers of algo_stats.json are after - the same block as the model's evidence."""
    return {**be.costs_block(),
            "applies_to": "BUY strategies: costs_tax.trade_cost on every fill (entries, exits and part sales)",
            "exit_rows": "SELL / EXIT signals are judged on price moves after the signal: no costs and no tax in them"}


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def today_ist(now: dt.datetime | None = None) -> str:
    """G220: the one place the algo backtest reads the clock - the CLI's default run_date, in IST (the runner's
    clock is UTC; between 00:00 and 05:30 IST its date is the day before, while the workflow gate compares IST)."""
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(IST).date().isoformat()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="W5 algo strategy backtest -> engine/config/algo_stats.json")
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", default=str(STATS))
    ap.add_argument("--benchmarks")
    ap.add_argument("--end")
    ap.add_argument("--placebos", type=int, default=0, help="random-entry runs per strategy for the R1 placebo test")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--run-date", help="YYYY-MM-DD written as run_date (default: today's date in IST, the date the "
                                       "workflow gate engine/ops/weekly_chain.py compares; G220)")
    a = ap.parse_args(argv)
    run_date = a.run_date or today_ist()
    dt.date.fromisoformat(run_date)                  # a malformed --run-date stops here
    doc = run(a.store, out_path=a.out, bench_dir=a.benchmarks, end=a.end, placebos=a.placebos, workers=a.workers,
              run_date=run_date)
    print(f"algo backtest {doc['data_window']['from']}..{doc['data_window']['to']} stats_hash {doc['stats_hash'][:12]}")
    for sid, r in doc["strategies"].items():
        o = r["next_open"]
        if r["side"] == "BUY":
            print(f"{sid:20s} {r['status']:16s} trades {o['trades']:4d} PF {o['profit_factor']} "
                  f"exp {o['expectancy_inr']} CAGR {o['cagr_pct_post_tax']} MDD {o['max_drawdown_pct_post_tax']} "
                  f"L12 {o['last_12m']['net_return_pct']} (without interest {o['last_12m']['net_return_without_interest_pct']})")
        else:
            print(f"{sid:20s} {r['status']:16s} events {o['events']} excess {o['mean_excess_pct']}")
        e = r.get("evidence") or {}
        print(f"{'':20s} R1 t {e.get('t_stat')} DSR {e.get('dsr')} placebo {e.get('placebo_percentile')} "
              f"(random runs that pass the screen {e.get('placebo_pass_share_pct')}%) -> {e.get('label')}")
    pl = doc["evidence"]["placebos"]
    print(f"placebos {pl['n']} per strategy, workers {pl['workers']}, {pl['seconds']} s"
          f"{' (reused from cache)' if pl['reused_from_cache'] else ''}; n_trials {doc['evidence']['trials']['n_trials']}")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
