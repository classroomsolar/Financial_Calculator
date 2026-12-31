"""Batch B2 (old 6D.3): honest evidence statistics for one backtest report, as JSON. Standard library only.

Plain words: the backtest says what the model WOULD have earned. This file asks how sure we can be that it was skill
and not luck, with the tests of the evidence bar (RESEARCH_UPGRADE_SPEC 13.5, engine/research/evidence.py):
  * t-statistic of the monthly excess return (model after costs and tax minus the NIFTY 50 TRI);
  * deflated Sharpe ratio with EVERY trial ever run counted (trial_inventory() lists them);
  * placebo percentile against 1,000 random-entry portfolios (seeded) run through the SAME engine and rules;
  * 90% moving-block bootstrap range of the yearly excess (no publication-decay multiplier anywhere, D38);
  * minimum track record length; per-calendar-year table;
  * the PROVISIONAL < 10Y tier (D45) and switch-on test 1 of D39 (MET / NOT MET with every number);
  * the comparison table: model vs NIFTY 50 TRI, Momentum 30 TRI, Quality 30 TRI, the 50/50 blend and the
    index-fund tax shadow (NOT_COMPUTED while its inputs are null in costs_tax.json).
It also writes the verdict file of decision 28 (schema backtest-verdict-1.0, as engine/config/backtest_verdict.json)
from the report's own fields, and a small public-safe JSON for the Performance page.

CLI:
  python engine/research/backtest_evidence.py --report engine/reports/backtest_<run>.json \
      --store <market-data checkout> --benchmarks engine/config/benchmarks --out engine/reports/ \
      [--placebos 1000] [--workers 2] [--site-json website/data/performance_evidence.json]
      [--trial-history <folder of earlier reports, e.g. a backtest-log checkout>]   (AR-D31)
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import random
import re
import statistics
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from research import evidence as ev  # noqa: E402

MODEL_KEY = "default_50q_50m"
N50, MOM, QUAL = "NIFTY 50 TRI", "NIFTY200 MOMENTUM 30 TRI", "NIFTY200 QUALITY 30 TRI"
BLEND = "BLEND 50/50 MOMENTUM 30 + QUALITY 30 TRI"
PERIODS = 12                       # monthly excess returns (B2 design choice B2-5)
PLACEBO_SEED = 20261211
TIER = {"min_years": 4.0, "max_years": 10.0, "up_leg_min": 0.15, "fall_min": 0.15}   # D45 (B2-6)
SWITCH_DD_SLACK = 0.05             # D39 test 1: max drawdown no worse than the blend's + 5 points
# Trials run before this report that are not inside it (counted in the deflated Sharpe ratio, D44 "every trial").
# AR-D31 (Check 2): the Step 4 report's floor is 111 - the distinct runs its file on backtest-log holds (the 8 Dec
# evidence file counted exactly 111 from it); the old 54 (the W4 grid size) understated it. With --trial-history
# the file itself is counted (no floor on top); the floor applies only when that file is not given.
STEP4_REPORT = "backtest_2026-12-04_6f83063c5c_f5a2065b.json"
STEP4_FLOOR = 111
EARLIER_TRIALS = [
    {"id": "step4_report_2026-12-04", "runs": None,
     "note": f"Step 4 report {STEP4_REPORT} (backtest-log): its runs are counted when the file is given (--trial-history "
             f"or --earlier-report); otherwise this row counts the {STEP4_FLOOR} distinct runs that file holds as a floor"},
    {"id": "algo_strategies_w5", "runs": 17, "note": "17 algo strategies screened on the same window (W5, algo_stats.json)"},
]
ALGO_STATS = ENGINE / "config" / "algo_stats.json"
COSTS_FILE = ENGINE / "config" / "costs_tax.json"
# G144 (RN-4, Jay's S1, D85): what each published return is after. "net" = after every trading cost of
# costs_tax.trade_cost (brokerage, STT, exchange charge, SEBI fee, stamp duty, GST, DP charge, slippage);
# "index" = an index TRI line (an index pays no trading costs); "fund" = the index fund shadow (expense ratio and tax).
COSTS_KINDS = ("net", "index", "fund")
COSTS_LABEL = ("after all costs - brokerage, STT, exchange charge, SEBI fee, stamp duty, GST, DP charge and slippage "
               "(engine/config/costs_tax.json); slippage = {status}")


def slippage_status(path: Path = COSTS_FILE) -> str:
    """The status of the newest slippage entry in costs_tax.json (ASSUMPTION today); UNKNOWN if unreadable."""
    try:
        t = json.loads(Path(path).read_text(encoding="utf-8"))["trading_costs_equity_delivery_nse"]
        return str(t["slippage_rate_assumption"][-1].get("status") or "UNKNOWN")
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "UNKNOWN"


def costs_block() -> dict:
    st = slippage_status()
    return {"costs": "net", "slippage_status": st, "label": COSTS_LABEL.format(status=st.lower()),
            "source": "engine/config/costs_tax.json trading_costs_equity_delivery_nse"}


def part_year(y: int, first: str, last: str) -> bool:
    """AUD-A-10: the first / last year of a window is a part-year by the evidence bar's own rule (data starts after 7 Jan / ends
    before 25 Dec)."""
    edge = getattr(ev, "YEAR_EDGE_DAYS", 7)
    return bool((int(first[:4]) == y and first > f"{y}-01-{edge:02d}") or (int(last[:4]) == y and last < f"{y}-12-{31 - edge + 1:02d}"))


def cost_drag(trades: list, curve: list) -> dict:
    """G144: the yearly cost-drag line = the calendar year's trade costs (sum of cost_inr of the run's fills) / the
    year's average capital (mean of the run's curve values that year), in percent. A year without curve points has
    no row (no made-up capital); no trades or no curve -> MISSING. partial (P4-9) = a part-year: the costs of its days only."""
    caps: dict[int, list[float]] = {}
    for d, v in curve or []:
        caps.setdefault(int(str(d)[:4]), []).append(float(v))
    costs: dict[int, float] = {}
    for t in trades or []:
        d = t.get("trade_date") or t.get("date")
        if d and t.get("cost_inr") is not None:
            costs[int(str(d)[:4])] = costs.get(int(str(d)[:4]), 0.0) + float(t["cost_inr"])
    rows = []
    for y in sorted(caps):
        avg = statistics.fmean(caps[y])
        if avg > 0:
            rows.append({"year": y, "costs_inr": round(costs.get(y, 0.0), 2), "avg_capital_inr": round(avg, 2),
                         "partial": part_year(y, str(curve[0][0])[:10], str(curve[-1][0])[:10]),
                         "cost_drag_pct": 100.0 * costs.get(y, 0.0) / avg})
    basis = ("yearly cost drag = the calendar year's trade costs (costs_tax.trade_cost on every fill) / the year's "
             "average capital (mean of the model's after-tax curve values that year), percent")
    if not rows or not trades:
        return {"status": "MISSING", "basis": basis, "rows": [], "reason": "no trades or no curve in the report"}
    return {"status": "ok", "basis": basis, "rows": rows}


def load_algo_stats(path=ALGO_STATS) -> dict | None:
    """G067 (OH-5): the algo stats file whose runs replace the flat algo row of the inventory (None if unreadable)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("strategies"), dict) else None


def scale_out_compare_runs(algo_stats: dict | None) -> int:
    """G275 (AR-D40, D139 (2)): the BUY strategies' 'half at 1R' comparison runs of RN-3 - one per strategy with a
    non-empty scale_out_compare block. Each is a trial (D44 'every trial'); the file keeps no monthly series for
    them, so they count in n_trials only (never in the variance)."""
    strats = (algo_stats or {}).get("strategies") or {}
    return sum(1 for rec in strats.values() if isinstance((rec or {}).get("scale_out_compare"), dict)
               and rec["scale_out_compare"])


def algo_runs(algo_stats: dict | None) -> tuple[list[dict], int, str] | None:
    """G067: every run of an algo_stats.json written since OH-5 -> (runs WITH a monthly post-tax series [{label,
    monthly}], number of runs without one (EXIT event studies and, G275, the 'half at 1R' comparison runs), note).
    None when the file holds no monthly series (written before OH-5): the flat row of EARLIER_TRIALS stays."""
    strats = (algo_stats or {}).get("strategies") or {}
    with_s, without = [], 0
    for sid, rec in sorted(strats.items()):
        for var in ("next_open", "vwap"):
            if var not in (rec or {}):
                continue
            m = (rec.get(var) or {}).get("monthly_return_post_tax")
            if isinstance(m, dict) and m:
                with_s.append({"label": f"algo:{sid}:{var}", "monthly": m})
            else:
                without += 1
    if not with_s:
        return None
    n_cmp = scale_out_compare_runs(algo_stats)
    events = without
    without += n_cmp
    note = (f"every algo run of algo_stats.json (run {algo_stats.get('run_date')}, stats_hash "
            f"{str(algo_stats.get('stats_hash') or '')[:12]}): {len(with_s)} with a monthly post-tax series (in the "
            f"variance), {events} event studies without one and {n_cmp} 'half at 1R' comparison runs (RN-3, D139 (2)) "
            f"- both in n_trials only")
    return with_s, without, note
TRIAL_HISTORY_NOT_GIVEN = "TRIAL_HISTORY_NOT_GIVEN"


# ------------------------------------------------------------------ curves -> returns
def month_end_values(curve: list) -> list[tuple[str, float]]:
    """[[date, value], ...] -> [(YYYY-MM, last value of that month)] (first point kept as the start)."""
    out: list[tuple[str, float]] = []
    for d, v in curve:
        m = str(d)[:7]
        if out and out[-1][0] == m:
            out[-1] = (m, float(v))
        else:
            out.append((m, float(v)))
    return out


def monthly_returns(curve: list, start_value: float | None = None) -> dict[str, float]:
    """Calendar-month returns of an equity curve; the first month is measured from the curve's first point."""
    pts = month_end_values(curve)
    if not pts:
        return {}
    prev = float(start_value if start_value is not None else curve[0][1])
    out = {}
    for m, v in pts:
        out[m] = v / prev - 1.0
        prev = v
    return out


def month_finished(day: str) -> bool:
    """03-9: is `day` on (or after) the last NSE session of its month? The last weekday that is not an NSE holiday
    (engine/config/nse_holidays.json; a year without a list: the last weekday, so a doubtful month is left out)."""
    from decision import calendar as cal, prices
    global _HOLIDAYS
    if _HOLIDAYS is None:
        _HOLIDAYS = cal.load_holidays()
    return str(day)[:10] >= prices._last_session(str(day)[:7], _HOLIDAYS)


_HOLIDAYS = None


def full_months(curve: list) -> set[str]:
    """03-10: the calendar months a daily curve covers from the month's first NSE session to its last one. A stub month
    at either end (the window starts on the 16th, ends on the 11th) is not a month's return."""
    from decision import calendar as cal
    months = {str(d)[:7] for d, _ in curve or []}
    if not months:
        return months
    first, last = str(curve[0][0])[:10], str(curve[-1][0])[:10]
    if not month_finished(last):
        months.discard(last[:7])
    d = dt.date.fromisoformat(first[:7] + "-01")
    while not cal.is_session(d, _HOLIDAYS):
        d += dt.timedelta(days=1)
    if first > d.isoformat():
        months.discard(first[:7])
    return months


def _month_points(curve: list) -> dict[str, tuple[str, float]]:
    """{YYYY-MM: (date, value)} - the LAST point of each calendar month; a last month the curve does not finish is
    left out (03-9: it is no month end)."""
    out: dict[str, tuple[str, float]] = {}
    for d, v in curve or []:
        out[str(d)[:7]] = (str(d), float(v))
    if out and not month_finished(max(out.values())[0]):
        del out[max(out)]
    return out


def _add_months_key(m: str, n: int) -> str:
    y, mm = int(m[:4]), int(m[5:7]) - 1 + n
    return f"{y + mm // 12:04d}-{mm % 12 + 1:02d}"


def worst_rolling_gap(model: list, tri: list, years: int = 5) -> dict:
    """G079 (PLAN-7 7.5): the worst rolling `years`-year gap of the model against the TRI - for every month-end start
    with a month-end exactly years x 12 months later on BOTH curves, the yearly growth of the model minus that of
    the TRI (percentage points a year); the most negative window is reported. MISSING while the model curve is
    shorter than `years` years (today about 4 years) - never a shorter window passed off as a 5-year one."""
    mp, tp = _month_points(model), _month_points(tri)
    basis = (f"rolling {years}-year windows between month ends; gap = model yearly growth - TRI yearly growth "
             "(percentage points a year)")
    span = len(mp) - 1 if mp else 0
    out = {"status": "MISSING", "years": years, "basis": basis, "worst_gap_pp_a_year": None, "worst_window": None,
           "median_gap_pp_a_year": None, "windows": 0}
    if span < 12 * years:
        out["reason"] = f"needs {years} years of model history (the curve has {span} months)"
        return out
    worst, gaps = None, []
    for m in sorted(mp):
        e = _add_months_key(m, 12 * years)
        if e not in mp or m not in tp or e not in tp:
            continue
        (d0, a0), (d1, a1) = mp[m], mp[e]
        b0, b1 = tp[m][1], tp[e][1]
        if min(a0, a1, b0, b1) <= 0:
            continue
        gap = 100.0 * ((a1 / a0) ** (1.0 / years) - (b1 / b0) ** (1.0 / years))
        out["windows"] += 1
        gaps.append(gap)
        if worst is None or gap < worst[0]:
            worst = (gap, d0, d1)
    if worst is None:
        out["reason"] = "no window with both curves at its two ends"
        return out
    out.update(status="ok", worst_gap_pp_a_year=worst[0], worst_window={"from": worst[1], "to": worst[2]},
               median_gap_pp_a_year=statistics.median(gaps))
    return out


def per_regime(curve: list, regime: list, tri: list | None = None) -> dict:
    """G079 (PLAN-7 7.1): month-to-month returns of the model (and the TRI when given) grouped by the regime that
    governed the month - the label at the end of the month BEFORE (the regime the month's buys saw; no look-ahead).
    regime = [[date, "RISK_ON" | "RISK_OFF" | ...], ...] (any order). MISSING without a regime series."""
    basis = ("calendar-month returns grouped by the regime at the end of the previous month (NIFTY 50 vs its "
             "200-EMA); mean monthly return in percent")
    reg = sorted((str(d), str(v)) for d, v in regime or [])
    mp = sorted(_month_points(curve).values())
    if not reg or len(mp) < 2:
        return {"status": "MISSING", "basis": basis, "reason": "no regime series or fewer than 2 month ends"}
    tp = _month_points(tri) if tri else {}
    groups: dict[str, dict[str, list[float]]] = {}
    j = -1
    for (d0, v0), (d1, v1) in zip(mp, mp[1:]):
        while j + 1 < len(reg) and reg[j + 1][0] <= d0:
            j += 1
        if j < 0 or v0 <= 0:
            continue
        g = groups.setdefault(reg[j][1], {"model": [], "tri": [], "gap": []})
        r = v1 / v0 - 1.0
        g["model"].append(r)
        t0, t1 = tp.get(d0[:7]), tp.get(d1[:7])
        if t0 and t1 and t0[1] > 0:
            rt = t1[1] / t0[1] - 1.0
            g["tri"].append(rt)
            g["gap"].append(r - rt)
    out = {"status": "ok", "basis": basis}
    for lab, g in sorted(groups.items()):
        out[lab] = {"months": len(g["model"]),
                    "model_mean_month_pct": 100.0 * statistics.fmean(g["model"]),
                    "tri_mean_month_pct": 100.0 * statistics.fmean(g["tri"]) if g["tri"] else None,
                    "gap_pp_a_month": 100.0 * statistics.fmean(g["gap"]) if g["gap"] else None}
    return out


def excess_series(model_curve: list, bench_curve: list, stubs: bool = False) -> list[tuple[str, float]]:
    """Monthly (model return - benchmark return) on the full calendar months both curves cover (03-10: no stub month).
    stubs=True keeps them: only for the per-year table, which shows a part-year as partial (AUD-A-10)."""
    a = monthly_returns(model_curve)
    b = monthly_returns(bench_curve)
    use = set(a) & set(b) if stubs else full_months(model_curve) & full_months(bench_curve)
    return [(m, a[m] - b[m]) for m in sorted(use)]


def cagr(curve: list) -> float | None:
    if len(curve) < 2:
        return None
    d0, d1 = dt.date.fromisoformat(curve[0][0]), dt.date.fromisoformat(curve[-1][0])
    yrs = (d1 - d0).days / 365.25
    v0, v1 = float(curve[0][1]), float(curve[-1][1])
    return (v1 / v0) ** (1 / yrs) - 1 if yrs > 0 and v0 > 0 and v1 > 0 else None


def max_drawdown(curve: list) -> float | None:
    peak, worst = None, 0.0
    for _, v in curve:
        v = float(v)
        peak = v if peak is None or v > peak else peak
        worst = min(worst, v / peak - 1.0)
    return worst if curve else None


def legs(curve: list) -> dict:
    """Largest fall (peak to later trough) and largest up-leg (trough to later peak) of a curve, with dates."""
    best_up, worst_dn = (0.0, None, None), (0.0, None, None)
    lo = hi = None
    for d, v in curve:
        v = float(v)
        if lo is None or v < lo[1]:
            lo = (d, v)
        if hi is None or v > hi[1]:
            hi = (d, v)
        up, dn = v / lo[1] - 1.0, v / hi[1] - 1.0
        if up > best_up[0]:
            best_up = (up, lo[0], d)
        if dn < worst_dn[0]:
            worst_dn = (dn, hi[0], d)
    return {"largest_up_leg": {"pct": round(best_up[0], 6), "from": best_up[1], "to": best_up[2]},
            "largest_fall": {"pct": round(worst_dn[0], 6), "from": worst_dn[1], "to": worst_dn[2]}}


# ------------------------------------------------------------------ MB-4: Performance page blocks (G048, G049)
YOUR_EXECUTION_LABEL = ("fills at the day's average price (T+1 VWAP) - closest to how you order from the morning list")


def your_execution(report: dict) -> dict:
    """G048 (D76): the T+1 VWAP run of the verdict variant, copied from the report - information only; the verdict
    basis stays the next open (B8). Missing in the report -> MISSING with the reason, never a stand-in."""
    ev_ = (report.get("execution_variants") or {})
    blk = ev_.get("default_50q_50m_post_tax") or {}
    v, o = blk.get("t1_vwap") or {}, blk.get("next_open") or {}
    if not isinstance(v.get("cagr"), (int, float)):
        return {"status": "MISSING", "basis": "t1_vwap", "label": YOUR_EXECUTION_LABEL,
                "reason": "the report has no T+1 VWAP execution variant (execution_variants.default_50q_50m_post_tax)"}
    keep = ("cagr", "max_drawdown", "sharpe", "costs_inr", "buys", "trade_win_rate")
    return {"status": "ok", "basis": "t1_vwap", "label": YOUR_EXECUTION_LABEL,
            **{k: v.get(k) for k in keep},
            "next_open": {k: o.get(k) for k in keep},
            "vwap_minus_open_cagr": blk.get("vwap_minus_open_cagr"),
            "verdict_information_only": ((ev_.get("t1_vwap") or {}).get("verdict_information_only") or {}).get("result"),
            "verdict_basis": "next open (B8, D24): the published verdict fills at the next session's open",
            "source": "report execution_variants.default_50q_50m_post_tax.t1_vwap"}


def year_rows(model_curve: list, n50_curve: list, blend_curve: list) -> dict:
    """G049 (B2-10, AUD-A-10): calendar-year returns of the model (after costs and tax), the NIFTY 50 TRI and the
    50/50 blend. Each year runs from the last point of the year before (the curve's first point for the first year)
    to the year's last point, so the years of one line multiply back to its whole-window return. First / last year
    PARTIAL by the evidence bar's own rule (data starts after 7 Jan / ends before 25 Dec). A line without a point
    in a year (or at the start) gives null for that year and for its total - never filled in."""
    edge = getattr(ev, "YEAR_EDGE_DAYS", 7)

    def ends(curve):
        out = {}
        for d, v in curve:
            out[int(str(d)[:4])] = (str(d)[:10], float(v))
        return out
    lines = {"model_post_tax": model_curve, "nifty50_tri": n50_curve, "blend": blend_curve}
    e = {k: ends(c) for k, c in lines.items()}
    first, last = model_curve[0][0][:10], model_curve[-1][0][:10]
    years = sorted(e["model_post_tax"])
    rows, base = [], {k: (c[0][0][:10], float(c[0][1])) if c else None for k, c in lines.items()}
    for y in years:
        frm, to = base["model_post_tax"][0], e["model_post_tax"][y][0]
        row = {"year": y, "from": frm, "to": to}
        row["partial"] = part_year(y, first, last)
        for k in lines:
            b, end = base[k], e[k].get(y)
            ok = b is not None and end is not None and b[1] > 0 and b[0] == frm and end[0] == to
            row[k] = end[1] / b[1] - 1.0 if ok else None
            base[k] = end if ok else None
        row["excess_vs_nifty50_points"] = (row["model_post_tax"] - row["nifty50_tri"]
                                           if row["nifty50_tri"] is not None else None)
        rows.append(row)
    total, check = {}, True
    for k, c in lines.items():
        if c and all(r[k] is not None for r in rows):
            tot = float(c[-1][1]) / float(c[0][1]) - 1.0
            prod = 1.0
            for r in rows:
                prod *= 1.0 + r[k]
            check = check and abs(prod - 1.0 - tot) < 1e-9
            total[k] = tot
        else:
            total[k] = None
    return {"rows": rows, "total": total, "compounds_to_total": check,
            "basis": "calendar years; each year from the last close of the year before (the window's first close "
                     "for the first year); model after costs and tax, indices total return (no costs, no tax); "
                     "excess = model minus NIFTY 50 TRI, in percentage points of that year",
            "partial_rule": f"first / last year PARTIAL when the data starts after {edge} Jan / ends before "
                            f"{31 - edge + 1} Dec (AUD-A-10)"}


def last_12_months(report: dict) -> dict:
    """BA-3 (G056): the last 12 months of the window are IN-SAMPLE (seen while the rules were chosen). Reads the
    report's `last_12_months_in_sample` (MB-2) or the older key `in_sample_vs_oos` (same numbers, old name)."""
    import backtest
    var = report["variants"][MODEL_KEY]
    new, old = var.get("last_12_months_in_sample"), var.get("in_sample_vs_oos")
    out = {"caveat": backtest.LAST_12M_CAVEAT,
           "last_12_months_from": (new or {}).get("last_12_months_from") or (report.get("config") or {}).get("oos_start")}
    for side in ("post_tax", "pre_tax"):
        if new:
            s = new.get(side) or {}
            a, b = (s.get("before_last_12_months") or {}).get("cagr"), (s.get("last_12_months") or {}).get("cagr")
        else:
            s = (old or {}).get(side) or {}
            a, b = (s.get("in_sample") or {}).get("cagr"), (s.get("out_of_sample") or {}).get("cagr")
        out[side] = {"before_last_12_months": a, "last_12_months": b}
    out["source"] = ("report variants.default_50q_50m.last_12_months_in_sample" if new else
                     "report variants.default_50q_50m.in_sample_vs_oos (older name of the same split; both halves "
                     "in-sample)" if old else "not in the report")
    return out


def long_history(report: dict) -> dict:
    """G051 page line: the report's benchmarks_long_history (MB-2) or MISSING with the reason."""
    lh = report.get("benchmarks_long_history")
    if not isinstance(lh, dict):
        return {"status": "MISSING", "reason": "this report has no long-history benchmark block (backtest.py writes it "
                                               "from MB-2 on); the long TRI files are not fetched yet (G051)"}
    lines = {k: v for k, v in lh.items() if isinstance(v, dict)}
    return {"status": "ok", "note": lh.get("note"), "lines": lines}


# ------------------------------------------------------------------ trials (deflated Sharpe)
def _runs_in(obj, path="", out=None, parent=None):
    """Every run in a report: a dict with post_tax {cagr, sharpe} (variants' metrics, grid rows, studies), with its
    calendar-month post-tax returns when the report holds them: the row's own `monthly_return_post_tax` (studies,
    grid rows; backtest.py since Audit A) or the parent variant's `equity_curve_post_tax` (variants)."""
    out = [] if out is None else out
    if isinstance(obj, dict):
        pt = obj.get("post_tax")
        if isinstance(pt, dict) and isinstance(pt.get("sharpe"), (int, float)) and isinstance(pt.get("cagr"), (int, float)):
            monthly = obj.get("monthly_return_post_tax")
            if not isinstance(monthly, dict) and isinstance(parent, dict) and parent.get("equity_curve_post_tax"):
                monthly = monthly_returns(parent["equity_curve_post_tax"])
            out.append({"path": path, "cagr": pt["cagr"], "sharpe_annual": pt["sharpe"], "label": obj.get("label"),
                        "monthly": monthly if isinstance(monthly, dict) else None})
        for k, v in obj.items():
            if k in ("equity_curve_post_tax", "equity_curve_pre_tax", "trades", "equity_curve",
                     "monthly_return_post_tax"):
                continue
            _runs_in(v, f"{path}/{k}", out, obj)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _runs_in(v, f"{path}[{i}]", out, obj)
    return out


def excess_sharpe_per_month(monthly: dict | None, bench_monthly: dict) -> float | None:
    """Per-month Sharpe ratio of (run's monthly return - NIFTY 50 TRI monthly return) on the months both hold: the
    SAME basis as the observed model statistic (excess_series + evidence.sharpe). None when fewer than 3 common
    months, a missing month value or zero spread (no number is made up)."""
    if not isinstance(monthly, dict) or not bench_monthly:
        return None
    xs = []
    for m in sorted(set(monthly) & set(bench_monthly)):
        a = monthly[m]
        if not isinstance(a, (int, float)) or not math.isfinite(a):
            return None
        xs.append(float(a) - bench_monthly[m])
    if len(xs) < 3:
        return None
    sd = statistics.stdev(xs)
    return statistics.fmean(xs) / sd if sd > 0 else None


def load_trial_history(folder) -> list[dict]:
    """AR-D31: every earlier backtest report JSON in `folder` (e.g. a checkout of branch backtest-log), sorted by file
    name -> [{"name", "sha256", "report"}]. Files that are not backtest reports (evidence_*, placebo_*, logs: no
    "variants" key) are skipped."""
    out = []
    for p in sorted(Path(folder).glob("*.json")):
        raw = p.read_bytes()
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("variants"), dict):
            out.append({"name": p.name, "sha256": hashlib.sha256(raw).hexdigest(), "report": doc})
    return out


def _trial_keys(rep: dict, r: dict) -> list:
    """AR-D31: one distinct trial = one monthly post-tax return series (identical series count once, in any report).
    The same run also appears without its series (a variant repeated as a grid row, older reports), so a run is a
    duplicate when EITHER key was seen: its series, or its report window + post-tax CAGR (8 d.p.) + Sharpe (6 d.p.)."""
    cfg = rep.get("config") or {}
    keys = [("cagr_sharpe", cfg.get("start"), cfg.get("end"), round(r["cagr"], 8), round(r["sharpe_annual"], 6))]
    m = r.get("monthly")
    if isinstance(m, dict) and m:
        keys.append(("monthly", tuple((k, round(float(v), 10)) for k, v in sorted(m.items()))))
    return keys


def trial_inventory(report: dict, earlier_report: dict | None = None, history: list[dict] | None = None,
                    algo_stats: dict | None = None) -> dict:
    """Every distinct run of the report + every distinct run of the earlier reports (AR-D31: `history`, the reports on
    backtest-log from load_trial_history; or the Step 4 report alone as `earlier_report`) + the 17 algo strategies.
    A run counts once: identical monthly return series are one trial wherever they appear (_trial_keys). Without the
    Step 4 file its floor (STEP4_FLOOR) is added; without any history the inventory is flagged TRIAL_HISTORY_NOT_GIVEN.

    Audit A (AUD-A-06): the variance of trial Sharpe ratios is taken on the observed statistic's own basis - the
    per-month Sharpe ratio of the monthly EXCESS return vs the NIFTY 50 TRI (of the report the run belongs to) -
    computed from each run's monthly series. A run without a monthly series (older reports, the Step 4 report, the
    algo strategies) counts in n_trials but is left out of the variance (counted in runs_without_monthly_series);
    absolute post-tax Sharpe ratios are never mixed in. Fewer than 2 runs with a series -> variance None (the
    deflated Sharpe test then fails closed).

    G067 (OH-5): with `algo_stats` (an algo_stats.json written since OH-5) the flat algo row is replaced by every
    algo run of that file - each strategy x fill variant; the BUY runs' monthly post-tax series join the variance on
    the same basis (excess vs this report's NIFTY 50 TRI), the EXIT event studies count in n_trials only."""
    sources = [("this_report", None, None, report)]
    if earlier_report:
        sources.append(("step4_report", STEP4_REPORT, None, earlier_report))
    for h in history or []:
        src = "step4_report" if h["name"] == STEP4_REPORT else "history"
        sources.append((src, h["name"], h.get("sha256"), h["report"]))
    seen, rows, files = set(), [], []
    for src, name, sha, rep in sources:
        if not rep:
            continue
        bc = ((rep.get("benchmarks") or {}).get(N50) or {}).get("equity_curve") or []
        bm = {m: v for m, v in monthly_returns(bc).items() if m in full_months(bc)}
        found = new = 0
        for r in _runs_in({k: v for k, v in rep.items() if k in ("variants", "studies", "execution_variants")}):
            found += 1
            keys = _trial_keys(rep, r)
            dup = any(k in seen for k in keys)
            seen.update(keys)
            if dup:
                continue
            new += 1
            sr = excess_sharpe_per_month(r.pop("monthly"), bm)
            rows.append({"source": src, **({"file": name} if name else {}), **r, "sharpe_excess_per_month": sr})
        if name:
            files.append({"name": name, "sha256": sha, "runs": found, "new_distinct_runs": new})
    n_report = sum(1 for r in rows if r["source"] == "this_report")
    n_hist = len(rows) - n_report
    ar = algo_runs(algo_stats)
    if ar:
        bc = ((report.get("benchmarks") or {}).get(N50) or {}).get("equity_curve") or []
        bm = {m: v for m, v in monthly_returns(bc).items() if m in full_months(bc)}
        for a in ar[0]:
            rows.append({"source": "algo_stats", "label": a["label"],
                         "sharpe_excess_per_month": excess_sharpe_per_month(a["monthly"], bm)})
    step4_given = any(src == "step4_report" for src, _n, _s, rep in sources if rep)
    extra = [dict(t) for t in EARLIER_TRIALS]
    if ar:
        extra[1].update(runs=ar[1], runs_with_series=len(ar[0]), note=ar[2],
                        scale_out_compare_runs=scale_out_compare_runs(algo_stats))     # G275: inside `runs`
    elif algo_stats is not None:
        extra[1]["note"] += " (the given algo_stats.json has no monthly series: written before OH-5; flat row kept)"
    n_algo = (len(ar[0]) + ar[1]) if ar else int(extra[1]["runs"])
    extra[0]["runs"] = 0 if step4_given else STEP4_FLOOR
    extra[0]["floor_used"] = not step4_given
    if step4_given:
        extra[0]["counted_in"] = "history files (distinct runs of the file itself)"
    n_total = len(rows) + sum(int(t["runs"]) for t in extra)
    srs = [r["sharpe_excess_per_month"] for r in rows if r["sharpe_excess_per_month"] is not None]
    var = statistics.pvariance(srs) if len(srs) > 1 else None
    without_total = (len(rows) - len(srs)) + sum(int(t["runs"]) for t in extra)
    given = bool(history)
    return {"n_trials": n_total, "runs_in_this_report": n_report,
            "runs_from_history": n_hist, "n_trials_algo": n_algo, "earlier": extra,
            "history": {"given": given, "files": files,
                        "flag": None if given else TRIAL_HISTORY_NOT_GIVEN,
                        "rule": "D44 'every trial' (AR-D31): every report on backtest-log counts; a run counts once - "
                                "a duplicate is an identical monthly return series or the same window + post-tax CAGR "
                                "+ Sharpe; the Step 4 floor applies only when its file is not given"},
            "var_trial_sharpe_per_month": var,
            "runs_in_variance": len(srs), "runs_without_monthly_series": without_total,
            "var_basis": "variance of the per-month Sharpe ratios of the monthly EXCESS return vs the NIFTY 50 TRI "
                         "(the observed statistic's basis), one per run with a monthly series; runs without one (and "
                         "the algo strategies) count in n_trials only (Audit A, AUD-A-06)",
            # audit #4 B1: the report keeps this inventory without `runs`; these two are what with_algo_runs needs of them
            "without_algo": _without_algo(rows),
            "runs": [{k: r.get(k) for k in ("source", "file", "path", "label", "cagr", "sharpe_annual",
                                            "sharpe_excess_per_month")} for r in rows]}


def _without_algo(rows: list[dict]) -> dict:
    """The runs that are not algo runs: how many, and the monthly Sharpe ratio of each one that has a monthly series."""
    own = [r for r in rows if r.get("source") != "algo_stats"]
    return {"runs": len(own), "sharpes_per_month": [r["sharpe_excess_per_month"] for r in own if r.get("sharpe_excess_per_month") is not None]}


def with_algo_runs(rec: dict, report: dict, algo_stats: dict | None) -> dict:
    """audit #3 B15: a recorded trial inventory with its algo runs taken from `algo_stats` instead. Without algo_stats, or
    with a file that has no monthly series, the inventory as recorded. audit #4 B1: a stored report has no `runs` list, only
    `without_algo`; one written before that has neither, and then nothing is guessed: the reports' folder must be given."""
    ar = algo_runs(algo_stats)
    if not ar:
        return dict(rec)
    bc = ((report.get("benchmarks") or {}).get(N50) or {}).get("equity_curve") or []
    bm = {m: v for m, v in monthly_returns(bc).items() if m in full_months(bc)}
    cols = ("source", "file", "path", "label", "cagr", "sharpe_annual", "sharpe_excess_per_month")
    own = _without_algo(rec["runs"]) if "runs" in rec else rec.get("without_algo")
    if own is None:
        raise ValueError("the trial inventory recorded in this report does not hold its single runs (written before 29 Dec 2026), so "
                         "the algo runs of --algo-stats cannot be counted in it: give the earlier reports with --trial-history "
                         "(branch backtest-log), or leave --algo-stats out")
    new = [{**dict.fromkeys(cols), "source": "algo_stats", "label": a["label"],
              "sharpe_excess_per_month": excess_sharpe_per_month(a["monthly"], bm)} for a in ar[0]]
    extra = [dict(t) for t in rec["earlier"]]
    for t in extra:
        if t.get("id") == EARLIER_TRIALS[1]["id"]:
            t.update(runs=ar[1], runs_with_series=len(ar[0]), note=ar[2], scale_out_compare_runs=scale_out_compare_runs(algo_stats))
    srs = own["sharpes_per_month"] + [r["sharpe_excess_per_month"] for r in new if r["sharpe_excess_per_month"] is not None]
    more, n = sum(int(t["runs"]) for t in extra), own["runs"] + len(new)
    runs = {"runs": [r for r in rec["runs"] if r.get("source") != "algo_stats"] + new} if "runs" in rec else {}
    return {**rec, "n_trials": n + more, "n_trials_algo": len(ar[0]) + ar[1], "earlier": extra, **runs,
            "var_trial_sharpe_per_month": statistics.pvariance(srs) if len(srs) > 1 else None,
            "runs_in_variance": len(srs), "runs_without_monthly_series": n - len(srs) + more}


# ------------------------------------------------------------------ placebo (same engine, random entries)
def placebo_engine_class():
    import backtest

    class PlaceboEngine(backtest.Engine):
        """The real Engine with one change: the rank order is a seeded random order, fixed per stock for the whole
        run (a random but persistent 'rank'), so entries are random among the stocks that pass every screen and
        every other rule (regime, stops, trims, sector cap, rank exit, costs, tax) is the model's own (B2-7)."""
        placebo_seed = 0

        def rows(self, day, st):
            r = super().rows(day, st)
            seed = self.placebo_seed

            def score(s):
                return hashlib.sha256(f"{seed}:{s}".encode()).hexdigest()
            order = sorted(r["order"], key=score)
            return {**r, "order": order, "rank": {s: i for i, s in enumerate(order, start=1)}}
    return PlaceboEngine


_PL = {}


def _placebo_worker(seeds):
    import backtest
    eng, st, n50 = _PL["eng"], _PL["st"], _PL["n50"]
    out = []
    for k in seeds:
        eng.placebo_seed = k
        res = eng.simulate(st, pay_tax=True, record_trades=False)
        ex = excess_series(res["curve"], n50)
        out.append((k, statistics.fmean([x for _, x in ex]) * PERIODS if ex else None, cagr(res["curve"])))
    return out


def run_placebos(store: Path, bench_dir: Path, start: str, end: str, n: int, workers: int = 1, log=print) -> dict:
    import backtest
    Pl = placebo_engine_class()
    base = backtest.build_engine(store, bench_dir)
    eng = Pl(base.d, base.m, base.model, base.bcfg, base.costs, base.bench, start_value=base.start_value,
             today_sets=base.today_sets)
    eng.set_window(start, end)
    st = backtest.Settings({**backtest.default_settings(eng.model), **eng.overrides})
    n50_bench, _ = backtest.bench_section(eng, start, end, eng.rf_rate)
    _PL.update(eng=eng, st=st, n50=n50_bench[N50]["equity_curve"])
    seeds = [PLACEBO_SEED + i for i in range(n)]
    if workers > 1:
        import multiprocessing as mp
        ctx = mp.get_context("fork")
        chunks = [seeds[i::workers] for i in range(workers)]
        with ctx.Pool(workers) as pool:
            parts = pool.map(_placebo_worker, chunks)
        res = sorted(x for p in parts for x in p)
    else:
        res = _placebo_worker(seeds)
    log(f"placebos: {len(res)} runs")
    return {"n": len(res), "seed_first": seeds[0] if seeds else None, "statistic": "annualised mean monthly excess "
            "return vs the NIFTY 50 TRI, after costs and tax (the same statistic as the model's)",
            "rule": "B2-7: random order fixed per stock for the whole run (sha256(seed:symbol)); every other rule "
                    "is the model's own (engine/backtest.py Engine, post-tax)",
            "values": [round(v, 8) for _, v, _ in res if v is not None],
            "cagr_values": [round(c, 8) for _, _, c in res if c is not None]}


# ------------------------------------------------------------------ the evidence document
def tier_check(years: float, n50_curve: list, bar_tests: dict) -> dict:
    lg = legs(n50_curve)
    up, fall = lg["largest_up_leg"]["pct"], -lg["largest_fall"]["pct"]
    need = ("t_stat", "deflated_sharpe", "placebo", "bootstrap_lower_bound", "per_year")
    parts = {"length_at_least_4y": years >= TIER["min_years"], "up_leg_15pct": up >= TIER["up_leg_min"],
             "fall_15pct": fall >= TIER["fall_min"], **{f"bar_{k}": bool(bar_tests.get(k)) for k in need}}
    if years >= TIER["max_years"]:
        tier = "FULL_10Y"
    elif all(parts.values()):
        tier = "PROVISIONAL_LT_10Y_PASSED"
    else:
        tier = "PROVISIONAL_LT_10Y_NOT_PASSED"
    return {"rule": "D45 (B2-6): 4 to 10 years of data covering an up-leg and a fall of the NIFTY 50 TRI of 15% or "
                    "more each, and tests 1-4 and 6 of the evidence bar passed; 10 years or more = full certification",
            "years": round(years, 4), "nifty50_tri_legs": lg, "parts": parts, "tier": tier,
            "passed": tier in ("PROVISIONAL_LT_10Y_PASSED",) or (tier == "FULL_10Y" and all(bar_tests.values()))}


def all_tax_block(report: dict, store=None, bench_dir=None) -> dict:
    """03-1: the model after EVERY tax (backtest.after_all_tax), from the report; for a report written before the block
    existed, from a re-run of the verdict variant on the report's own store - used only when that run's curve is the
    report's curve, point for point. Else MISSING with the reason."""
    var = report["variants"][MODEL_KEY]
    blk = var.get("after_all_tax")
    if isinstance(blk, dict):
        return {**blk, "source": f"report variants.{MODEL_KEY}.after_all_tax"}
    if store is None:
        return {"status": "MISSING", "reason": "this report was written before the slab tax was worked out (03-1); give "
                                               "--all-tax-store <the report's own market-data store>"}
    import backtest as bt
    eng = bt.build_engine(Path(store), Path(bench_dir) if bench_dir else None)
    eng.set_window(report["config"]["start"], report["config"]["end"])
    run = eng.simulate(bt.Settings({**bt.default_settings(eng.model), **eng.overrides}))
    if [list(p) for p in run["curve"]] != [list(p) for p in var["equity_curve_post_tax"]]:
        return {"status": "MISSING", "reason": "a re-run on the given store does not reproduce the report's curve"}
    return {**run["after_all_tax"], "source": "re-run of the verdict variant on the report's own store: its curve equals "
                                              "the report's, point for point"}


def switch_on_test1(model: dict, n50: dict, blend: dict, tier: dict, all_tax: dict | None = None) -> dict:
    """all_tax (03-1): the model after every tax; D39 says 'after all costs and Indian tax', so the test reads it. While
    it is missing, a figure that fails before the slab tax fails (the tax only lowers it); one that passes is not
    evaluated - never 'met' on a figure with tax still to pay."""
    ok = (all_tax or {}).get("status") == "ok"
    src = all_tax if ok else model
    sold = (all_tax or {}).get("if_sold") if ok else None      # P4-5: every holding sold on the last day, as the index-fund line
    if sold:
        src = {**all_tax, "cagr": sold["cagr"]}
    mc, nc, bc = src.get("cagr"), n50.get("cagr"), blend.get("cagr")
    md, bd = src.get("max_drawdown"), blend.get("max_drawdown")

    def above(line):
        if mc is None or line is None:
            return None
        return (mc > line) if ok or mc <= line else None
    parts = {
        "beats_nifty50_tri": {"model_cagr": mc, "nifty50_tri_cagr": nc, "met": above(nc)},
        "beats_blend": {"model_cagr": mc, "blend_cagr": bc, "met": above(bc)},
        "drawdown_within_blend_plus_5": {"model_max_drawdown": md, "blend_max_drawdown": bd,
                                         "limit": None if bd is None else round(bd - SWITCH_DD_SLACK, 6),
                                         "met": None if md is None or bd is None else md >= bd - SWITCH_DD_SLACK},
        "provisional_tier": {"tier": tier["tier"], "met": bool(tier["passed"])},
    }
    vals = [p["met"] for p in parts.values()]
    status = "MET" if all(v is True for v in vals) else "NOT_MET" if any(v is False for v in vals) else "NOT_EVALUATED"
    return {"rule": "D39 test 1: the repaired backtest, after all costs and Indian tax, beats the NIFTY 50 TRI and the "
                    "50/50 Momentum 30 + Quality 30 TRI blend, has a max drawdown no worse than the blend's + 5 "
                    "points, and passes the PROVISIONAL < 10Y tier (D45)", "parts": parts, "status": status,
            "model_basis": "after costs and all tax (capital gains, dividends, interest), every share sold on the last day" if sold else
                           "after costs and all tax (capital gains, dividends, interest)" if ok else
                           "after costs and capital-gains tax only: slab tax on dividends and interest not worked out"}


def build(report: dict, placebo: dict | None, earlier_report: dict | None = None, *, report_name: str = "",
          w4: dict | None = None, history: list[dict] | None = None, algo_stats: dict | None = None,
          bench_dir=None, all_tax_store=None) -> dict:
    var = report["variants"][MODEL_KEY]
    mcurve = var["equity_curve_post_tax"]
    bench = report["benchmarks"]
    n50c = (bench.get(N50) or {}).get("equity_curve") or []
    if not n50c:
        raise ValueError("the report has no NIFTY 50 TRI curve: no evidence statistics (BENCHMARK_MISSING)")
    ex = excess_series(mcurve, n50c)
    xs = [x for _, x in ex]
    rec = report.get("trial_inventory")
    if history is None and earlier_report is None and isinstance(rec, dict) and (rec.get("history") or {}).get("given"):
        # AR-D31: the cumulative inventory backtest.py --trial-history recorded in the report; audit #3 B15: a newer
        # algo_stats.json given here replaces its algo part (it was left out without a word)
        trials = with_algo_runs(rec, report, algo_stats)
    else:
        trials = trial_inventory(report, earlier_report, history, algo_stats)
    pl_vals = (placebo or {}).get("values") or []
    var_t = trials["var_trial_sharpe_per_month"]
    res = ev.evaluate(xs, excess_series(mcurve, n50c, stubs=True), PERIODS, trials["n_trials"], var_t if var_t is not None else 0.0,
                      pl_vals if pl_vals else [math.inf], span=(mcurve[0][0], mcurve[-1][0]))
    if not pl_vals:   # placebo not run: every other number, the placebo test NOT RUN (never passed by default)
        res["placebo_percentile"] = None
        res["tests"]["placebo"] = False
    if var_t is None:  # AUD-A-06: no same-basis trial variance -> no deflated Sharpe ratio, the test fails closed
        res["dsr"] = {**res["dsr"], "dsr": None, "sr0": None,
                      "note": "NOT_COMPUTED: fewer than 2 trials with a monthly excess series (same basis as the "
                              "observed statistic); never passed by default"}
        res["tests"]["deflated_sharpe"] = False
    if not all(res["tests"].values()) and res["label"].startswith("Actionable"):
        res["label"] = "Insufficient history" if not res["tests"]["length"] else "Information only"
    years = (dt.date.fromisoformat(mcurve[-1][0]) - dt.date.fromisoformat(mcurve[0][0])).days / 365.25
    tier = tier_check(years, n50c, res["tests"])
    model = {"cagr": var["metrics"]["post_tax"]["cagr"], "max_drawdown": var["metrics"]["post_tax"]["max_drawdown"]}
    pre = var["metrics"].get("pre_tax") or {}
    all_tax = all_tax_block(report, all_tax_store, bench_dir)
    rows = {"model_after_costs_and_tax": {**model, "status": "ok", "costs": "net"},
            "model_after_costs_before_tax": {"cagr": pre.get("cagr"), "max_drawdown": pre.get("max_drawdown"),
                                             "status": "ok" if pre.get("cagr") is not None else "MISSING",
                                             "costs": "net"},
            "model_after_all_tax": _all_tax_row(all_tax), **_sold_row(all_tax)}
    for k in (N50, MOM, QUAL, BLEND):
        b = bench.get(k) or {}
        rows[k] = {"cagr": b.get("cagr"), "max_drawdown": b.get("max_drawdown"), "status": b.get("status", "MISSING"),
                   "costs": "index"}
    shadows = fund_shadows(report)
    rows.update(_shadow_rows(shadows))
    sw = switch_on_test1(model, rows[N50], rows[BLEND], tier, all_tax)
    bs = res["bootstrap_range_yearly_excess"]
    doc = {
        "schema": "backtest-evidence-1.0",
        "report": report_name, "report_sha256": report.get("report_sha256"), "run_id": report.get("run_id"),
        "window": {"from": mcurve[0][0], "to": mcurve[-1][0], "years": round(years, 4)},
        "basis": "monthly excess return = model (post-tax default_50q_50m) minus NIFTY 50 TRI, full calendar months only "
                 "(a stub month at the start or end of the window is left out)",
        "excess_months": len(xs),
        "flags": report.get("flags") or [],
        "t_stat": res["t_stat"], "t_needed": res["t_needed"],
        "deflated_sharpe": res["dsr"], "trials": trials,
        "placebo": {"percentile": res["placebo_percentile"], "n": len(pl_vals),
                    **{k: v for k, v in (placebo or {}).items() if k not in ("values", "cagr_values")},
                    "placebo_cagr_median": statistics.median((placebo or {}).get("cagr_values") or [math.nan])
                    if (placebo or {}).get("cagr_values") else None,
                    "status": "ok" if pl_vals else "NOT_RUN"},
        "bootstrap_range_yearly_excess": bs, "bootstrap_detail": res["bootstrap"],
        "mean_excess_annual": res["mean_excess_annual"],
        "min_track_record": {"months": res["min_track_record_periods"], "years": res["min_track_record_years"],
                             "note": None if math.isfinite(res["min_track_record_periods"]) else
                             "infinite: the excess Sharpe ratio is not above the luck threshold, so no length of record "
                             "at this rate would prove an edge"},
        "per_year": res["per_year"],
        "evidence_bar": {"tests": res["tests"], "label": res["label"], "bar": res["bar"]},
        "provisional_tier": tier,
        "comparison": rows,
        "model_risk_adjusted": {"sharpe": var["metrics"]["post_tax"].get("sharpe"),
                                "sortino": var["metrics"]["post_tax"].get("sortino"),
                                "basis": "post-tax daily returns, backtest.curve_metrics (G057)"},
        "after_all_tax": all_tax,
        "switch_on_test1": sw,
        "no_decay_multiplier": "none applied or printed (D38 / 6A.6)",
        "verdict": {"result": (report.get("verdict") or {}).get("result"),
                    "failed_criteria": [f"C{c}" for c in (report.get("verdict") or {}).get("failed_criteria") or []],
                    "basis": "next_open", "basis_note": "the published verdict fills at the next open (B8, D24)"},
        "your_execution": your_execution(report),
        "per_year_returns": year_rows(mcurve, n50c, (bench.get(BLEND) or {}).get("equity_curve") or []),
        "last_12_months_in_sample": last_12_months(report),
        "long_history": long_history(report),
        **report_blocks(report, bench_dir),     # costs, cost drag, rolling gaps, per regime, 6.10 / 6.11, family 8
    }
    doc["setup_grade_split"] = grade_split_block(report)
    if w4:
        doc["vs_w4"] = compare_w4(report, w4)
    return doc


def fund_shadows(report: dict) -> dict:
    """03-2: the index-fund shadows worked out from the report's own TRI curves with TODAY's costs_tax.json
    (backtest.index_fund_shadow) - the copy stored in a report goes stale when a missing fund input is filled later."""
    import backtest as bt
    import costs_tax
    costs, out = costs_tax.load_constants(), {}
    for k in (N50, MOM, QUAL):
        curve = ((report.get("benchmarks") or {}).get(k) or {}).get("equity_curve") or []
        if len(curve) < 2:
            out[k] = {"status": "NOT_COMPUTED", "reason": f"no {k} curve in the report"}
            continue
        sh = bt.index_fund_shadow(curve, index_key=k, costs=costs, start_value=float(curve[0][1]))
        out[k] = {f: v for f, v in sh.items() if f != "equity_curve"}
    return out


def _shadow_rows(shadows: dict) -> dict:
    return {f"index fund shadow ({k})": {"cagr": sh.get("cagr_after_tax"), "max_drawdown": None,
                                         "status": sh.get("status"), "reason": sh.get("reason"), "costs": "fund"}
            for k, sh in shadows.items()}


def _all_tax_row(b: dict) -> dict:
    ok = b.get("status") == "ok"
    return {"cagr": b.get("cagr") if ok else None, "max_drawdown": b.get("max_drawdown") if ok else None,
            "status": b.get("status"), "reason": None if ok else b.get("reason"), "costs": "net"}


def _sold_row(b: dict) -> dict:
    """P4-5: the line 'every share sold on the last day', when the report carries it (its largest fall is the line above's)."""
    x = b.get("if_sold") if b.get("status") == "ok" else None
    return {"model_after_all_tax_if_sold": {"cagr": x["cagr"], "max_drawdown": None, "status": "ok", "reason": None, "costs": "net"}} if x else {}


def _per_regime_of(report: dict, mcurve: list, n50c: list, bench_dir=None) -> dict:
    """G079: the per-regime table from the report's regime series by session (config.regime_series, change points
    [[date, label]], written by backtest.py since MB-1b). A report written before that: the series is REBUILT from the
    committed niftyindices NIFTY 50 PRICE file with the backtest's own rule (backtest.regime_series_from_points) and
    used only when it matches the report's own regime_detail exactly; otherwise MISSING with the reason."""
    cfg = report.get("config") or {}
    series = cfg.get("regime_series") or report.get("regime_series") or []
    source = "the report's config.regime_series"
    if not series:
        if bench_dir is None:
            return {"status": "MISSING", "reason": "the backtest report does not carry the regime by session "
                                                   "(only its counts, config.regime_detail)"}
        reb = rebuild_regime_series(report, [d for d, _ in mcurve], bench_dir)
        if reb["status"] != "ok":
            return {"status": "MISSING", "reason": reb["reason"]}
        series, source = reb["series"], reb["source"]
    out = per_regime(mcurve, series, n50c)
    out["series_source"] = source
    return out


def rebuild_regime_series(report: dict, days: list[str], bench_dir) -> dict:
    """G079 (MB-1b): the regime label on each session of an older report, rebuilt from the NIFTY 50 PRICE file in
    `bench_dir` with the backtest's own rule. Refused (status MISSING + reason) when the report's regime used store
    closes (not in the repo), the file ends before the report's end, or the rebuilt labels differ from the report's
    regime_detail in any check-day change, the RISK_ON share of sessions or the number of closes."""
    import backtest as bt
    from algo.data import load_benchmark_dir
    cfg = report.get("config") or {}
    rd, end = cfg.get("regime_detail") or {}, cfg.get("end")
    if not rd or not end or not days:
        return {"status": "MISSING", "reason": "the report has no regime_detail / end date to check a rebuild against"}
    if rd.get("closes_from_store"):
        return {"status": "MISSING", "reason": f"the report's regime used {rd['closes_from_store']} store closes, "
                                               "which are not in the repo: no rebuild"}
    res = load_benchmark_dir(bench_dir)
    pts = ((res.get("PRICE") or {}).get("NIFTY 50") or {}).get("points") or {}
    if not pts or max(pts) < end:
        return {"status": "MISSING", "reason": f"the NIFTY 50 PRICE file does not reach the report's end {end}"}
    series = bt.regime_series_from_points(pts, days, end)
    lab = lambda d: next((v for x, v in reversed(series) if x <= d), None)     # noqa: E731
    bad = [c for c in rd.get("changes_on_check_days") or [] if lab(c[0]) != c[1]]
    on = sum(1 for d in days if d <= end and lab(d) == "RISK_ON")
    n = sum(1 for d in days if d <= end)
    share = round(on / n, 6) if n else None
    closes = sum(1 for d in pts if d <= end)
    problems = []
    if bad:
        problems.append(f"{len(bad)} check-day changes differ (first {bad[0]})")
    if rd.get("risk_on_share_of_sessions") is not None and share != rd["risk_on_share_of_sessions"]:
        problems.append(f"RISK_ON share {share} vs the report's {rd['risk_on_share_of_sessions']}")
    if rd.get("closes") is not None and closes != rd["closes"]:
        problems.append(f"{closes} closes vs the report's {rd['closes']}")
    if problems:
        return {"status": "MISSING", "reason": "the rebuilt regime series disagrees with the report's regime_detail: "
                                               + "; ".join(problems)}
    man = res.get("manifest_sha256")
    return {"status": "ok", "series": series,
            "source": (f"rebuilt from engine/config/benchmarks (NIFTY 50 PRICE, manifest sha256 {str(man)[:12]}) with "
                       "backtest.regime_series_from_points - the report predates config.regime_series; it matches the "
                       f"report's regime_detail ({len(rd.get('changes_on_check_days') or [])} check-day changes, "
                       f"RISK_ON share of sessions {share}, {closes} closes)")}


# ------------------------------------------------------------------ MB-1b: 6.10 variant table, risk controls, family 8
VARIANT_LABEL = ("research only, in-sample: the whole window was seen while the rules were chosen; every run is counted "
                 "in the deflated Sharpe; nothing is adopted without Jay's decision (D44, D85)")
VARIANT_FIELDS = ("label", "family", "post_tax_cagr", "post_tax_cagr_minus_model", "post_tax_max_drawdown",
                  "post_tax_sharpe", "annual_turnover", "buys")


def _families(report: dict, section: str = "verdict_config") -> dict | None:
    f = (((report.get("studies") or {}).get(section) or {}).get("families"))
    return f if isinstance(f, dict) and isinstance(f.get("table"), dict) and isinstance(f.get("model_row"), dict) else None


def variant_table(report: dict) -> dict:
    """G079 (PLAN-7 7.6): the 6.10 variant table - the model and every D44 family setting of the verdict section (regime
    on), plus the model with the regime filter off (6.10d, the diagnostic section), post-tax. Family 8 has its own
    block (family8_site). MISSING without a families study."""
    fam = _families(report)
    if fam is None:
        return {"status": "MISSING", "reason": "this report has no families study (run backtest.py --families)"}
    m = {**fam["model_row"]}
    m.setdefault("buys", (((report.get("variants") or {}).get(MODEL_KEY) or {}).get("metrics") or {}).get("buys"))
    rows = [{"key": "model", "label": f"the model: {m.get('label')}", "family": None,
             **{k: m.get(k) for k in VARIANT_FIELDS if k not in ("label", "family")}, "post_tax_cagr_minus_model": 0.0}]
    t = fam["table"]
    for k in sorted(t, key=lambda k: (str(t[k].get("family") or "~"), k)):
        if t[k].get("family") == 8:
            continue
        rows.append({"key": k, **{f: t[k].get(f) for f in VARIANT_FIELDS}})
    off = _families(report, "DIAGNOSTIC_NOT_FOR_VERDICT_regime_off")
    if off is not None:
        o = off["model_row"]
        mc, oc = m.get("post_tax_cagr"), o.get("post_tax_cagr")
        rows.append({"key": "s610d_regime_off", "family": None,
                     "label": "setting 6.10d: the model with the regime filter off (diagnostic section)",
                     **{k: o.get(k) for k in VARIANT_FIELDS if k not in ("label", "family")},
                     "post_tax_cagr_minus_model": None if mc is None or oc is None else round(oc - mc, 6)})
    return {"status": "ok", "label": VARIANT_LABEL, "rule": fam.get("rule"), "trials": fam.get("trials"),
            "basis": "post-tax, next open, all costs and Indian tax, the verdict window", "rows": rows,
            "not_run": fam.get("not_run") or {}, "family8": "in its own block (family8)"}


RISK_CONTROL_LABEL = "risk control, not an edge"


def risk_controls(report: dict) -> dict:
    """G079 (PLAN-7 7.10): the stop-loss and the regime filter against the same model without them (family 3 'no fixed
    stop-loss'; the regime-off section), post-tax. A control whose removal does not lower the return is labelled
    'risk control, not an edge'; one whose removal lowers it is still a risk control - an in-sample gain is no
    evidence of an edge (never adopted or dropped here)."""
    fam, off = _families(report), _families(report, "DIAGNOSTIC_NOT_FOR_VERDICT_regime_off")
    if fam is None:
        return {"status": "MISSING", "reason": "this report has no families study (run backtest.py --families)"}
    m = fam["model_row"]
    pairs = {"stop_loss": ("the model's fixed stop-loss (sell rules, engine/config/model.json)",
                           fam["table"].get("f3_no_stop"), "family 3: no fixed stop-loss"),
             "regime_filter": ("no new buys while NIFTY 50 is below its 200-session EMA",
                               (off or {}).get("model_row"), "the model with the regime filter off (diagnostic section)")}
    out = {"status": "ok", "basis": "post-tax, the verdict window, in-sample (6.10 runs of this report)", "controls": {}}
    for k, (what, wo, wo_label) in pairs.items():
        if not isinstance(wo, dict) or wo.get("post_tax_cagr") is None or m.get("post_tax_cagr") is None:
            out["controls"][k] = {"control": what, "status": "MISSING", "reason": f"no '{wo_label}' run in this report"}
            continue
        dc = m["post_tax_cagr"] - wo["post_tax_cagr"]
        dd = (None if m.get("post_tax_max_drawdown") is None or wo.get("post_tax_max_drawdown") is None
              else m["post_tax_max_drawdown"] - wo["post_tax_max_drawdown"])
        out["controls"][k] = {
            "control": what, "status": "ok", "without": wo_label,
            "with": {f: m.get(f) for f in ("post_tax_cagr", "post_tax_max_drawdown", "post_tax_sharpe")},
            "without_numbers": {f: wo.get(f) for f in ("post_tax_cagr", "post_tax_max_drawdown", "post_tax_sharpe")},
            "cagr_points_from_the_control": round(100 * dc, 4),
            "drawdown_points_saved_by_the_control": None if dd is None else round(100 * dd, 4),
            "label": RISK_CONTROL_LABEL if dc <= 0 else
            "risk control - it also added return in this in-sample window, which is no evidence of an edge"}
    return out


FAMILY8_FIELDS = ("label", "post_tax_cagr", "post_tax_cagr_minus_model", "post_tax_max_drawdown", "post_tax_sharpe",
                  "annual_turnover", "buys")


def family8_site(report: dict) -> dict:
    """G253 (S16): family 8 'ignore / half / skip' for the Performance page, research only and in-sample. Reads the
    report's research_rn2.family8_sector_against; a report from before G254 named the 'skip' count
    sector_against_buys although it counts skipped candidates - each variant now names what it counts."""
    import backtest as bt
    f8 = (report.get("research_rn2") or {}).get("family8_sector_against")
    if not isinstance(f8, dict) or f8.get("status") != "ok" or not isinstance(f8.get("variants"), dict):
        return {"status": "MISSING", "reason": "this report has no family 8 block (run backtest.py --families)"}
    rows = {}
    for mode in ("ignore", "half", "skip"):
        v = f8["variants"].get(mode) or {}
        rows[mode] = {k: v.get(k) for k in FAMILY8_FIELDS}
        if mode == "ignore" and rows[mode]["buys"] is None:       # the model's own run
            rows[mode]["buys"] = (((report.get("variants") or {}).get(MODEL_KEY) or {}).get("metrics") or {}).get("buys")
        if mode in bt.SECTOR_AGAINST_COUNT_FIELD:
            f = bt.SECTOR_AGAINST_COUNT_FIELD[mode]
            rows[mode][f] = v.get(f, v.get("sector_against_buys"))
    return {"status": "ok", "label": "research only, in-sample - nothing adopted (D85)", "variants": rows,
            "rule": f8.get("rule"), "note": bt.FAMILY8_NOTE,
            "counts": {"half": "buys placed at half size", "skip": "candidate entries not bought (one stock can be "
                                                                   "skipped on several check days)"}}


# ------------------------------------------------------------------ MB-1b: the 6.11 factor TRIs beside the model
FACTOR_TRIS = ("NIFTY ALPHA LOW-VOLATILITY 30", "NIFTY500 MULTIFACTOR MQVLV 50", "NIFTY100 LOW VOLATILITY 30",
               "NIFTY LOW VOLATILITY 50", "NIFTY500 MULTICAP MOMENTUM QUALITY 50", "NIFTY500 MOMENTUM 50")


def factor_tris(bench_dir, window: dict) -> dict:
    """G079 (6.11): each factor TRI's yearly growth and max drawdown over the model's window, from the committed
    niftyindices files (engine/config/benchmarks; sha256 checked by algo.data.load_benchmark_dir). An index pays no
    costs or tax and is not investable without a fund. A file missing or not covering the window -> MISSING."""
    rows = []
    if bench_dir is None:
        return {"status": "MISSING", "reason": "no benchmarks folder given", "rows": []}
    from algo.data import load_benchmark_dir
    res = load_benchmark_dir(bench_dir)
    tri = res.get("TRI") or {}
    a, z = window.get("from"), window.get("to")
    for name in FACTOR_TRIS:
        pts = (tri.get(name) or {}).get("points") or {}
        row = {"index": name, "costs": "index", "status": "MISSING", "cagr": None, "max_drawdown": None}
        curve = [(d, pts[d]) for d in sorted(pts) if a <= d <= z]
        if not pts:
            row["reason"] = "no committed TRI file for this index (benchmarks-probe route)"
        elif not curve or min(pts) > a or max(pts) < z:
            row["reason"] = f"the file ({min(pts)} to {max(pts)}) does not cover the window {a} to {z}"
        else:
            row.update(status="ok", cagr=cagr(curve), max_drawdown=max_drawdown(curve), first=curve[0][0],
                       last=curve[-1][0])
        rows.append(row)
    return {"status": "ok" if any(r["status"] == "ok" for r in rows) else "MISSING",
            "label": "factor indices (TRI, no costs, no tax) - research only, beside the model; not investable without "
                     "a fund", "source": res.get("source"), "manifest_sha256": res.get("manifest_sha256"),
            "window": {"from": a, "to": z}, "rows": rows}


REPORT_BLOCKS = ("costs", "cost_drag", "worst_rolling_gap", "rolling_3y_gap", "per_regime", "variant_table",
                 "risk_controls", "family8", "factor_tris", "model_losing_streak", "index_fund_shadow")

MODEL_STREAK_BASIS = ("each sell fill of the model backtest (default_50q_50m, post-tax run; a trim or scale-out is its "
                      "own fill) is one closed trade, in exit order (trade date, then symbol); a loss = "
                      "realised_gain_inr <= 0 (the sale's gain after the buy and sell charges except STT - the same "
                      "split as the report's trade_win_rate; a scratch counts as a loss)")


def model_losing_streak(trades: list) -> dict:
    """G153 model part (AR-A10, D139 (2)): the losing streak of the MODEL backtest's own closed trades, computed by the
    same function RN-3 uses for the algo strategies (algo_backtest.losing_streak_stats: max = the longest run of
    losing trades in exit order; p95 = the 95th percentile of the longest run over 1,000 seeded shuffles of the trade
    order). No sells, or a sell without its realised gain -> MISSING (never guessed). Information only: no rule
    reads it (the health-report amber of the spec is built elsewhere)."""
    from algo import algo_backtest as ab     # here, not at the top: algo_backtest imports this module

    sells = [t for t in trades or [] if t.get("side") == "sell"]
    base = {"basis": MODEL_STREAK_BASIS, "variant": MODEL_KEY,
            "effect": "information only: a yardstick for the model's live paper streak; never changes a rule, a rank "
                      "or a verdict"}
    miss = {"status": "MISSING", **base, "trades": len(sells), "losses": None, "max_losing_streak": None,
            "p95_losing_streak": None}
    if not sells:
        return {**miss, "reason": "no closed (sell) trades in the report"}
    if any(not isinstance(t.get("realised_gain_inr"), (int, float)) or not t.get("trade_date") for t in sells):
        return {**miss, "reason": "a sell fill without realised_gain_inr or trade_date in the report"}
    mapped = [{"symbol": str(t.get("symbol")), "exit_date": str(t["trade_date"]),
               "net_pnl_inr": float(t["realised_gain_inr"])} for t in sells]
    st = ab.losing_streak_stats(mapped, key=f"model:{MODEL_KEY}")
    return {"status": "ok", **base, **st}


def report_blocks(report: dict, bench_dir=None) -> dict:
    """The evidence blocks computed from the report alone (plus the committed benchmark files): no placebo, bootstrap
    or trial history. MB-1b: `--reuse-evidence` adds exactly these to a stored, audited evidence doc."""
    var = report["variants"][MODEL_KEY]
    mcurve = var["equity_curve_post_tax"]
    n50c = (report["benchmarks"].get(N50) or {}).get("equity_curve") or []
    return {"costs": costs_block(),                                          # G144 (S1)
            "cost_drag": cost_drag(var.get("trades") or [], mcurve),
            # G079 (PLAN-7 7.5, 7.1): worst rolling 5-year gap vs the NIFTY 50 TRI; model vs TRI by regime month
            "worst_rolling_gap": worst_rolling_gap(mcurve, n50c, years=5),
            # G057 rest (MB-1): the rolling 3-year view - worst and median 3-year gap vs the NIFTY 50 TRI
            "rolling_3y_gap": worst_rolling_gap(mcurve, n50c, years=3),
            "per_regime": _per_regime_of(report, mcurve, n50c, bench_dir),
            "variant_table": variant_table(report),                         # G079 (7.6)
            "risk_controls": risk_controls(report),                         # G079 (7.10)
            "family8": family8_site(report),                                # G253
            "factor_tris": factor_tris(bench_dir, {"from": mcurve[0][0], "to": mcurve[-1][0]}),   # G079 (6.11)
            "model_losing_streak": model_losing_streak(var.get("trades") or []),                 # G153 model part
            "index_fund_shadow": fund_shadows(report)}                                           # 03-2


SECTOR_CHECKED_BASIS = ("only buys whose sector check (2) had a real reading - PASS or WEAK; buys with no sector "
                        "reading left out")
SECTOR_CHECKED_CAVEAT = ("each sector index's history starts on its own date, so the left-out buys come mostly from a "
                         "few sectors (those whose index starts late), not from one early period: this table also has "
                         "a different sector mix, so it does not show the effect of the sector check alone")
SECTOR_CHECKED_PREDATES = "this report predates G252 (b); re-run backtest.py --families"


def grade_split_block(report: dict) -> dict:
    """DH-4 (G167, Jay's S17, D85 choice 1): the setup-grade scorecard split from the report's family 8 grade replay
    (research_rn2.grade_replay, a --families report): A+ vs B vs WATCH (and INCOMPLETE on sector-outage days) - closed
    trades, win rate, average net return, profit factor, after all costs - with the evidence bar per grade ('too few
    trades' below 30, 'information only' from 30, 'enough trades to propose' from 60). The halving line is shown only at 60+ closed trades in A+ and B, never adopted here. MISSING with the reason when the report has none.
    G252 (b): sub-block sector_checked - the same grades, built the same way, for only the buys whose check (2) had a
    real reading (PASS or WEAK), with their grade counts and the number of buys left out (sector_missing_buys); a
    report made before G252 (b) gives status MISSING with the reason, never a guess."""
    from decision import setup_grade
    gr = (report.get("research_rn2") or {}).get("grade_replay")
    if not isinstance(gr, dict) or not isinstance(gr.get("split"), dict):
        return {"status": "MISSING", "reason": "this report has no family 8 grade replay (run backtest.py --families)"}
    lo = int(gr.get("min_trades_per_grade") or setup_grade.SETTINGS["show_min_closed_trades_per_grade"])
    hi = int(gr.get("adopt_min_closed_trades_per_grade") or setup_grade.SETTINGS["adopt_min_closed_trades_per_grade"])
    def grades_of(sp: dict) -> tuple[dict, dict]:
        line = setup_grade.evidence_line(sp, show_min=lo, adopt_min=hi)
        out = {g: {k: v.get(k) for k in ("trades", "open", "win_rate", "avg_net_return_pct", "profit_factor",
                                         "too_few_trades")}
               for g, v in sp.items() if isinstance(v, dict)}
        for g, v in out.items():
            v["evidence"] = line["per_grade"].get(g, "too few trades" if (v.get("trades") or 0) < lo
                                                  else "information only")
        return out, line
    split, line = grades_of(gr["split"])
    # G252 (b): the same split for only the buys with a real sector check (2); a report made before it says MISSING
    if isinstance(gr.get("split_sector_checked"), dict):
        sc_grades, _ = grades_of(gr["split_sector_checked"])
        sector_checked = {"status": "ok", "basis": SECTOR_CHECKED_BASIS, "caveat": SECTOR_CHECKED_CAVEAT, "label": gr.get("sector_checked_label"),
                          "grades": sc_grades, "grade_counts": gr.get("grade_counts_sector_checked"),
                          "sector_missing_buys": gr.get("sector_missing_buys"), "min_trades_per_grade": lo,
                          "adopt_min_closed_trades_per_grade": hi}
    else:
        sector_checked = {"status": "MISSING", "reason": SECTOR_CHECKED_PREDATES}
    return {"status": "ok", "label": gr.get("label"), "basis": "history replay of the verdict run's buys (family 8), "
            "closed round trips after all costs, pre-tax per trade", "not_replayed": gr.get("not_replayed"),
            "grades": split, "price_only": gr.get("split_price_only"), "min_trades_per_grade": lo,
            "adopt_min_closed_trades_per_grade": hi, "halving_line": line["halving_line"],
            "proposal_ready": line["proposal_ready"], "sector_checked": sector_checked}


def compare_w4(new: dict, old: dict) -> dict:
    def g(r, *path):
        for p in path:
            r = (r or {}).get(p) if isinstance(r, dict) else None
        return r
    keys = {"model_post_tax_cagr": ("variants", MODEL_KEY, "metrics", "post_tax", "cagr"),
            "model_post_tax_max_drawdown": ("variants", MODEL_KEY, "metrics", "post_tax", "max_drawdown"),
            "model_pre_tax_cagr": ("variants", MODEL_KEY, "metrics", "pre_tax", "cagr"),
            "nifty50_tri_cagr": ("benchmarks", N50, "cagr"),
            "buys": ("variants", MODEL_KEY, "metrics", "buys"),
            "annual_turnover": ("variants", MODEL_KEY, "metrics", "annual_turnover"),
            "tax_paid_inr": ("variants", MODEL_KEY, "metrics", "tax_paid_inr"),
            "costs_inr": ("variants", MODEL_KEY, "metrics", "costs_inr")}
    out = {k: {"w4": g(old, *p), "now": g(new, *p)} for k, p in keys.items()}
    out["flags_added"] = sorted(set(new.get("flags") or []) - set(old.get("flags") or []))
    out["flags_removed"] = sorted(set(old.get("flags") or []) - set(new.get("flags") or []))
    out["window"] = {"w4": [g(old, "config", "start"), g(old, "config", "end")],
                     "now": [g(new, "config", "start"), g(new, "config", "end")]}
    return out


def verdict_file(report: dict, doc: dict, report_name: str, report_location: str, *,
                 reviewed_on: str | None = None) -> dict:
    """Decision 28: the verdict file Today's list quotes, every number copied from the report / evidence.
    reviewed_on (G220, MB-1): the review date written into the file; the CLI passes --reviewed-on or today's IST
    date, tests pin it (engine/tests/test_clock_guard.py)."""
    if reviewed_on is None:
        reviewed_on = _today()
    v, b = report["verdict"], report["benchmarks"].get(N50) or {}
    m = report["variants"][MODEL_KEY]["metrics"]["post_tax"]
    crit = [f"C{c}" for c in v.get("failed_criteria") or []]
    pct = (lambda x: None if x is None else round(100 * x, 2))
    return {
        "schema": "backtest-verdict-1.0",
        "about": "Written by engine/research/backtest_evidence.py from the report named below (decision 28; batch B2). "
                 "Every number is copied from that report or its evidence file.",
        "reviewed_on": str(dt.date.fromisoformat(str(reviewed_on))),
        "rank_model": {
            "report": report_name, "report_location": report_location,
            "engine_commit": report.get("engine_commit"), "rules_sha256": rule_code_sha(),
            **({"rules_note": doc["rules_note"]} if doc.get("rules_note") else {}),
            "report_fields": "verdict.result, verdict.failed_criteria, variants.default_50q_50m.metrics.post_tax.cagr, "
                             "benchmarks['NIFTY 50 TRI'].cagr, config.start / config.end",
            "basis": "post-tax default_50q_50m, point-in-time quality lists, percentile ranks, weekly check, regime gate on",
            "window_from": report["config"]["start"], "window_to": report["config"]["end"],
            "window_years": round(doc["window"]["years"], 2), "verdict": v["result"], "failed_criteria": crit,
            "model_return_pct_per_year_after_tax": pct(m["cagr"]),
            "model_return_basis": "after costs and capital-gains tax - the figure the pass criteria were registered on",
            "model_return_pct_per_year_after_all_tax": pct((doc.get("after_all_tax") or {}).get("cagr")),
            "model_return_pct_per_year_after_all_tax_if_sold": pct(((doc.get("after_all_tax") or {}).get("if_sold") or {}).get("cagr")),
            "after_all_tax_basis": (doc.get("after_all_tax") or {}).get("basis")
            or (doc.get("after_all_tax") or {}).get("reason"),
            "benchmark": N50,
            "benchmark_return_pct_per_year": pct(b.get("cagr")),
            "audit": "PENDING (backtest audit)",
            "audit_source": "plan v3 (D46): independent audit of the 6D.2 report",
            "reading": (f"Evidence: t-statistic {doc['t_stat']:.2f}; 90% range of the yearly excess "
                        f"{100 * doc['bootstrap_range_yearly_excess']['lo']:.1f}% to "
                        f"{100 * doc['bootstrap_range_yearly_excess']['hi']:.1f}%; switch-on test 1 "
                        f"{doc['switch_on_test1']['status'].replace('_', ' ')}."),
            "use": "A quality score to read, not a lock on your own decisions (D13).",
            "your_execution": _verdict_your_execution(doc)},
    }


def _today() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()


def _verdict_your_execution(doc: dict) -> dict:
    """G048: the T+1 VWAP line of the verdict file (percent a year, like the rest of the file); information only."""
    ye = doc.get("your_execution") or {}
    if ye.get("status") != "ok":
        return {"status": "MISSING", "reason": ye.get("reason") or "not in the report"}
    pct = (lambda x: None if x is None else round(100 * x, 2))
    return {"status": "ok", "basis": "t1_vwap", "label": ye["label"],
            "return_pct_per_year_after_tax": pct(ye.get("cagr")), "max_drawdown_pct": pct(ye.get("max_drawdown")),
            "next_open_return_pct_per_year_after_tax": pct((ye.get("next_open") or {}).get("cagr")),
            "verdict_information_only": ye.get("verdict_information_only"), "verdict_basis": ye["verdict_basis"],
            "source": ye["source"]}


# Blocks of the page file entered by hand (never computed here) that a re-run of this tool keeps: `latest_rerun` = a
# newer backtest run whose report is not on backtest-log / not audited yet, copied from the register row (MB-4).
HAND_BLOCKS = ("latest_rerun",)
# P4-1: the files that make the rules of the test. When one of them changed after the report was made, the page and the verdict line
# say so (rules_note) until a new report is published.
RULE_FILES = ("engine/backtest.py", "engine/costs_tax.py", "engine/scoring.py", "engine/config/model.json", "engine/config/costs_tax.json")
NEW_FIGURES = "new figures come with the next test run"


def _git(*args) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ENGINE.parent), *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def rules_note(commit: str | None, new_figures: str = NEW_FIGURES) -> str | None:
    """None = no file of RULE_FILES changed since `commit` (the engine_commit of the report). Else the sentence the page and
    Today's list show. A commit git cannot find (shallow clone) is said, never taken for 'unchanged'."""
    day = _git("log", "-1", "--format=%cI", str(commit)) if commit and re.fullmatch(r"[0-9a-f]{7,40}", str(commit)) else None
    changed = _git("diff", "--name-only", str(commit), "--", *RULE_FILES) if day else None
    if changed is None:
        return f"Not checked whether the rules of the test changed after this report was made; {new_figures}."
    if not changed:
        return None
    ist = dt.datetime.fromisoformat(day).astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    return (f"Made with the rules and charges of {ist.day} {ist:%b %Y}. They have changed since, so a test run now gives other figures and can fail other criteria; "
            f"{new_figures}.")


def rule_code_sha(root: Path | None = None) -> str:
    """One sha256 over the program files of RULE_FILES and the model's own test settings. Not over costs_tax.json: a yearly rate typed
    in by the runbook must never turn a test red (D249)."""
    import backtest
    root = Path(root or ENGINE.parent)
    h = hashlib.sha256()
    for f in RULE_FILES[:3]:
        h.update((root / f).read_bytes().replace(b"\r\n", b"\n"))
    model = json.loads((root / RULE_FILES[3]).read_text(encoding="utf-8"))
    h.update(json.dumps(dict(backtest.default_settings(model)), sort_keys=True, default=str).encode())
    return h.hexdigest()


def note_only(verdict_path: Path, site_path: Path, new_figures: str) -> int:
    """--note-only: the published figures stay as they are; the sentence of rules_note is written into both files or taken out."""
    v, d = (json.loads(Path(x).read_text(encoding="utf-8")) for x in (verdict_path, site_path))
    m = v["rank_model"]
    if m.get("report") != d.get("report"):
        print("--note-only: the verdict file and the page name different reports")
        return 2
    note = rules_note(m.get("engine_commit") or str(m["report"]).removesuffix(".json").split("_")[-1], new_figures)
    for x in (m, d):
        x.pop("rules_note", None)
        if note:
            x["rules_note"] = note
    for x in (d.get("cost_drag") or {}).get("rows") or []:                      # P4-9, on a page written before the mark
        x.setdefault("partial", part_year(x["year"], d["window"]["from"], d["window"]["to"]))
    for path, doc in ((verdict_path, v), (site_path, d)):
        Path(path).write_text(json.dumps(doc, indent=1, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"rules note: {note or 'none, the rules are those of the report'}")
    return 0


SITE_NAMES = {"model_after_costs_and_tax": "Model (after costs and capital-gains tax)",
              "model_after_all_tax": "Model (after costs and all tax: capital gains, dividends, interest)",
              "model_after_all_tax_if_sold": "Model (after costs and all tax, every share sold on the last day)",
              "model_after_costs_before_tax": "Model (after costs, before tax)"}


def site_json(doc: dict, report_location: str) -> dict:
    """Public-safe summary for the Performance page: model-level numbers only (no holdings, no trades)."""
    def r(x, n=4):
        return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(x, n)
    rows = []
    for k, v in doc["comparison"].items():
        rows.append({"name": SITE_NAMES.get(k, k), "cagr": r(v.get("cagr")), "max_drawdown": r(v.get("max_drawdown")),
                     "status": v.get("status"), "reason": v.get("reason"), "costs": v.get("costs")})
    cd = doc.get("cost_drag") or {"status": "MISSING", "reason": "not in the evidence doc", "rows": []}
    sw = doc["switch_on_test1"]
    return {"schema": "performance-evidence-1.0", "report": doc["report"], "report_location": report_location,
            **({"rules_note": doc["rules_note"]} if doc.get("rules_note") else {}),
            "window": doc["window"], "rows": rows,
            # G144 (S1): what the numbers are after, and the yearly cost-drag line (percent only, no rupees)
            "costs": doc.get("costs") or costs_block(),
            "worst_rolling_gap": _clean({k: (r(v) if isinstance(v, float) else v)
                                         for k, v in (doc.get("worst_rolling_gap") or
                                                      {"status": "MISSING", "reason": "not in the evidence doc"}).items()}),
            "rolling_3y_gap": _clean({k: (r(v) if isinstance(v, float) else v)
                                      for k, v in (doc.get("rolling_3y_gap") or
                                                   {"status": "MISSING", "reason": "not in the evidence doc"}).items()}),
            "per_regime": _clean({k: ({a: (r(b) if isinstance(b, float) else b) for a, b in v.items()}
                                      if isinstance(v, dict) else v)
                                  for k, v in (doc.get("per_regime") or
                                               {"status": "MISSING", "reason": "not in the evidence doc"}).items()}),
            "cost_drag": {"status": cd.get("status"), "basis": cd.get("basis"), "reason": cd.get("reason"),
                          "rows": [{"year": x["year"], "cost_drag_pct": r(x["cost_drag_pct"]), "partial": x.get("partial")}
                                   for x in cd.get("rows") or []]},
            "bootstrap_range_yearly_excess": {"lo": r(doc["bootstrap_range_yearly_excess"]["lo"]),
                                              "hi": r(doc["bootstrap_range_yearly_excess"]["hi"]),
                                              "level": doc["bootstrap_range_yearly_excess"]["level"]},
            "t_stat": r(doc["t_stat"], 3), "placebo_percentile": r(doc["placebo"]["percentile"], 1),
            "deflated_sharpe": r(doc["deflated_sharpe"]["dsr"]), "n_trials": doc["trials"]["n_trials"],
            # G067 (OH-5): the algo runs inside n_trials - engine/algo/algo_backtest.py subtracts them and adds its own
            "n_trials_algo": doc["trials"].get("n_trials_algo", EARLIER_TRIALS[1]["runs"]),
            "evidence_label": doc["evidence_bar"]["label"], "tier": doc["provisional_tier"]["tier"],
            "switch_on_test1": {"status": sw["status"],
                                "parts": {k: v["met"] for k, v in sw["parts"].items()}},
            "step5_audit": "W4 report: AUDIT_CONFIRMED (9 Dec 2026); this re-run: PENDING (backtest audit)",
            "after_all_tax": _clean({k: (r(v) if k in ("cagr", "max_drawdown") else
                                         {"cagr": r(v["cagr"]), "basis": v["basis"]} if k == "if_sold" else v)
                                     for k, v in (doc.get("after_all_tax") or
                                                  {"status": "MISSING", "reason": "not in the evidence doc"}).items()
                                     if not k.endswith("_inr") and k != "slab_tax_by_fy"}),
            "flags_dividends": [f for f in doc["flags"] if f.startswith("DIVIDEND")],
            "verdict": doc.get("verdict"),
            "your_execution": {k: (r(v) if isinstance(v, float) else
                                   {a: r(b) if isinstance(b, float) else b for a, b in v.items()}
                                   if isinstance(v, dict) else v)
                               for k, v in (doc.get("your_execution") or {}).items()},
            "model_risk_adjusted": {k: r(v) if isinstance(v, float) else v
                                    for k, v in (doc.get("model_risk_adjusted") or {}).items()},
            "per_year_returns": _round_years(doc.get("per_year_returns") or {}, r),
            "last_12_months_in_sample": {k: ({a: r(b) for a, b in v.items()} if k in ("post_tax", "pre_tax") else v)
                                         for k, v in (doc.get("last_12_months_in_sample") or {}).items()},
            "long_history": doc.get("long_history") or {"status": "MISSING", "reason": "not in the evidence doc"},
            # DH-4 (G167): the setup-grade split for the Performance page (no trades, only per-grade totals)
            "setup_grade_split": site_grade_split(doc),
            # MB-1b: the 6.10 variant table and the risk-control labels (G079), family 8 (G253), the 6.11 factor TRIs;
            # G153 model part: the model backtest's own losing streak (additive; absent in an older page = MISSING)
            **{k: site_block_or_missing(doc, k)
               for k in ("variant_table", "risk_controls", "family8", "factor_tris", "model_losing_streak")}}


def site_block_or_missing(doc: dict, key: str) -> dict:
    """A report block of the evidence doc as the page file carries it (floats rounded), or MISSING with its reason."""
    return _round_all(doc.get(key) or {"status": "MISSING", "reason": "not in the evidence doc"})


def site_grade_split(doc: dict) -> dict:
    """The setup-grade split as the Performance page file carries it: the evidence block without price_only (the
    G252 (b) sub-block sector_checked passes through)."""
    return _clean({k: v for k, v in (doc.get("setup_grade_split") or
                                     {"status": "MISSING", "reason": "not in the evidence doc"}).items()
                   if k != "price_only"})


def _round_all(o, n: int = 6):
    """Every float rounded to n places (non-finite -> None), recursively: the page file stays small and stable."""
    if isinstance(o, float):
        return round(o, n) if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _round_all(v, n) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_round_all(v, n) for v in o]
    return o


def _round_years(t: dict, r) -> dict:
    if not t:
        return {}
    rows = [{k: (r(v, 6) if isinstance(v, float) else v) for k, v in row.items()} for row in t.get("rows") or []]
    return {**t, "rows": rows, "total": {k: r(v, 6) for k, v in (t.get("total") or {}).items()}}


def _clean(o):
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


AUDITED_STATS = {"t_stat": "t-value", "placebo_percentile": "percentile", "deflated_sharpe": "deflated Sharpe", "n_trials": "number of trials",
                 "bootstrap_range_yearly_excess": "90% range", "switch_on_test1": "switch-on test 1", "reading": "reading"}


def _audit_line(old_line: str, old: dict, new: dict, day: str) -> str:
    """The hand-written audit line of the same report, kept - but when a published statistic is not the audited one any more, the
    line says which (03-1 to 03-10; P4-7: all of AUDITED_STATS, not the t-value alone): an audit never covers a number worked out
    after it. old / new = the published values as the file holds them; one the old file does not have is not compared."""
    diff = [name for k, name in AUDITED_STATS.items() if old.get(k) is not None and old[k] != new.get(k)]
    if not diff or AFTER_AUDIT in old_line:
        return old_line
    return (f"{old_line}. {AFTER_AUDIT} {day} ({', '.join(diff)}): the backtest run is the audited one, these statistics were not "
            "part of that audit")


AFTER_AUDIT = "Evidence statistics worked out again on"


def write_site_json(doc: dict, report_location: str, site_path: Path, report_name: str,
                    day: str | None = None) -> None:
    """The Performance page file from the evidence doc; keeps the hand-written audit line of the same report and the
    hand-entered blocks (HAND_BLOCKS) of another one (MB-4)."""
    sdoc = site_json(doc, report_location)
    try:     # MB-4: keep the hand-written audit line (same report) and the hand-entered blocks (latest_rerun)
        old = json.loads(site_path.read_text(encoding="utf-8"))
        if old.get("report") == report_name and old.get("step5_audit"):
            sdoc["step5_audit"] = _audit_line(old["step5_audit"], old, _clean(sdoc), day or _today())
        for k in HAND_BLOCKS:     # a hand block about THIS report is superseded by the tool's own numbers
            v = old.get(k)
            if isinstance(v, dict) and v.get("report") != report_name:
                sdoc[k] = v
    except (OSError, ValueError):
        pass
    site_path.write_text(json.dumps(_clean(sdoc), indent=1) + "\n", encoding="utf-8")


def _comparison_in_order(rows: dict) -> dict:
    """A stored evidence doc is written with sorted keys: put the comparison rows back in build()'s order (model rows,
    the index TRIs, the blend, the shadows) and give a row written before G144 its costs kind (net / index / fund)."""
    order = ["model_after_costs_and_tax", "model_after_costs_before_tax", "model_after_all_tax", "model_after_all_tax_if_sold", N50, MOM, QUAL, BLEND]
    order += [k for k in rows if k.startswith("index fund shadow")]
    order += [k for k in rows if k not in order]
    out = {}
    for k in order:
        if k in rows:
            kind = "net" if k.startswith("model_") else "fund" if k.startswith("index fund shadow") else "index"
            out[k] = {**rows[k], "costs": rows[k].get("costs") or kind}
    return out


def _reuse(a, rp: Path, report: dict) -> int:
    """MB-1b --reuse-evidence: the stored evidence doc of this report + the report-only blocks, recomputed."""
    doc = json.loads(Path(a.reuse_evidence).read_text(encoding="utf-8"))
    if doc.get("report_sha256") != report.get("report_sha256") or not report.get("report_sha256"):
        print(f"--reuse-evidence: {a.reuse_evidence} is not the evidence of {rp.name} (report_sha256 differs)")
        return 2
    doc = _clean({**doc, **report_blocks(report, Path(a.benchmarks)), "report": rp.name})
    doc["after_all_tax"] = _clean(all_tax_block(report, a.all_tax_store, a.benchmarks))
    doc["comparison"] = _comparison_in_order({**(doc.get("comparison") or {}), **_shadow_rows(doc["index_fund_shadow"]),
                                              "model_after_all_tax": _all_tax_row(doc["after_all_tax"]), **_sold_row(doc["after_all_tax"])})
    c = doc["comparison"]
    if c.get(N50) and c.get(BLEND) and doc.get("provisional_tier"):
        doc["switch_on_test1"] = switch_on_test1(c["model_after_costs_and_tax"], c[N50], c[BLEND],
                                                 doc["provisional_tier"], doc["after_all_tax"])
    doc["reused"] = {"evidence": Path(a.reuse_evidence).name, "recomputed": list(REPORT_BLOCKS) + ["after_all_tax", "switch_on_test1"],
                     "rule": "placebo, bootstrap, deflated Sharpe and trial inventory exactly as stored (audited); the "
                             "listed blocks recomputed from the report and the committed benchmark files (MB-1b)"}
    doc["rules_note"] = rules_note(report.get("engine_commit"), a.new_figures)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ep = out / f"evidence_{report.get('run_id') or rp.stem}.json"
    ep.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    if a.site_json:
        write_site_json(doc, a.report_location, Path(a.site_json), rp.name)
    print(f"evidence {ep.name}: reused {Path(a.reuse_evidence).name}; recomputed {', '.join(REPORT_BLOCKS)}")
    return 0


def placebo_stamp(report: dict) -> dict:
    """P4-7: which report the random lists belong to; written into placebo_<run>.json and compared before a file is used again."""
    return {"report_sha256": report.get("report_sha256"), "run_id": report.get("run_id"),
            "store_manifest_sha256": (report.get("inputs") or {}).get("store_manifest_sha256"),
            "engine_commit": report.get("engine_commit")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", help="the backtest report (needed for everything but --note-only)")
    ap.add_argument("--note-only", action="store_true", help="P4-1: only write the sentence 'made with the rules of ...' into --verdict-out and "
                                                            "--site-json (or take it out); no figure changes")
    ap.add_argument("--new-figures", default=NEW_FIGURES, help="P4-1: the end of that sentence, when the next figures are known")
    ap.add_argument("--store", help="market-data checkout (needed for the placebo runs)")
    ap.add_argument("--benchmarks", default=str(ENGINE / "config" / "benchmarks"))
    ap.add_argument("--out", default=str(ENGINE / "reports"))
    ap.add_argument("--placebos", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--placebo-file", help="reuse the placebo_<run>.json of an earlier call; refused when it is not of this report (P4-7)")
    ap.add_argument("--earlier-report", help="the Step 4 report (its runs count as trials)")
    ap.add_argument("--trial-history", help="AR-D31: folder of every earlier backtest report (branch backtest-log); "
                                            "all their distinct runs count as trials (D44 'every trial')")
    ap.add_argument("--w4", help="the W4 report, for the comparison block")
    ap.add_argument("--algo-stats", help="G067: an algo_stats.json written since OH-5 (e.g. engine/config/algo_stats.json): "
                                         "its every run replaces the flat 17-strategy row of the trial inventory")
    ap.add_argument("--report-location", default="branch backtest-log")
    ap.add_argument("--site-json", help="write the Performance page summary here (e.g. website/data/performance_evidence.json)")
    ap.add_argument("--verdict-out", help="write the decision-28 verdict file here (default: next to the evidence)")
    ap.add_argument("--reviewed-on", default=None, help="G220: the review date (YYYY-MM-DD); default today in IST")
    ap.add_argument("--all-tax-store", help="03-1: the market-data store of THIS report (same manifest): works out the slab "
                                            "tax of a report written before it carried variants.*.after_all_tax")
    ap.add_argument("--reuse-evidence", help="MB-1b: the stored evidence_<run>.json of THIS report (same report_sha256): "
                                             "its statistics (placebo, bootstrap, deflated Sharpe, trials) stay exactly "
                                             "as audited; only the report-only blocks (REPORT_BLOCKS) are added or "
                                             "recomputed. Writes the evidence doc and --site-json; never the verdict file")
    a = ap.parse_args(argv)
    if a.note_only:
        return note_only(Path(a.verdict_out or ENGINE / "config" / "backtest_verdict.json"),
                         Path(a.site_json or ENGINE.parent / "website" / "data" / "performance_evidence.json"), a.new_figures)
    if not a.report:
        ap.error("--report is needed")
    rp = Path(a.report)
    report = json.loads(rp.read_text(encoding="utf-8"))
    if a.reuse_evidence:
        return _reuse(a, rp, report)
    placebo = None
    if a.placebo_file:
        placebo = json.loads(Path(a.placebo_file).read_text(encoding="utf-8"))
        if placebo.get("belongs_to") != placebo_stamp(report) or not report.get("report_sha256"):
            print(f"--placebo-file: {a.placebo_file} does not say that it belongs to {rp.name} (report, store and engine commit); "
                  "run the random lists again")
            return 2
    elif a.placebos > 0:
        if not a.store:
            print("--store is needed for the placebo runs (or --placebos 0)")
            return 2
        import backtest
        have, want = backtest._sha_file(Path(a.store) / "manifest.json"), placebo_stamp(report)["store_manifest_sha256"]
        if want and have != want:
            print(f"--store: {a.store} is not the price store of {rp.name} (manifest sha256 differs)")
            return 2
        placebo = run_placebos(Path(a.store), Path(a.benchmarks), report["config"]["start"], report["config"]["end"],
                               a.placebos, a.workers)
        placebo["belongs_to"] = placebo_stamp(report)
    earlier = json.loads(Path(a.earlier_report).read_text(encoding="utf-8")) if a.earlier_report else None
    w4 = json.loads(Path(a.w4).read_text(encoding="utf-8")) if a.w4 else None
    hist = None
    if a.trial_history:     # AR-D31: the report being read is never its own history
        hist = [h for h in load_trial_history(Path(a.trial_history))
                if h["report"].get("report_sha256") != report.get("report_sha256")]
    algo = load_algo_stats(Path(a.algo_stats)) if a.algo_stats else None
    doc = _clean(build(report, placebo, earlier, report_name=rp.name, w4=w4, history=hist, algo_stats=algo,
                       bench_dir=Path(a.benchmarks), all_tax_store=a.all_tax_store))
    doc["rules_note"] = rules_note(report.get("engine_commit"), a.new_figures)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ep = out / f"evidence_{report.get('run_id') or rp.stem}.json"
    if placebo:
        (out / f"placebo_{report.get('run_id') or rp.stem}.json").write_text(json.dumps(placebo), encoding="utf-8")
    ep.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    vp = Path(a.verdict_out) if a.verdict_out else out / "backtest_verdict.json"
    vdoc = verdict_file(report, doc, rp.name, a.report_location, reviewed_on=a.reviewed_on)
    try:     # keep the blocks this tool does not write (e.g. "algo", BT-02) from the existing file
        old = json.loads(vp.read_text(encoding="utf-8"))
        vdoc.update({k: v for k, v in old.items() if k not in vdoc})
        orm = old.get("rank_model") or {}
        if orm.get("report") == rp.name:     # MB-4: the audit result is written by a person - same report keeps it
            for k in ("audit", "audit_source"):
                if k in orm:
                    vdoc["rank_model"][k] = orm[k]
            if orm.get("audit_source"):
                vdoc["rank_model"]["audit_source"] = _audit_line(orm["audit_source"], orm, vdoc["rank_model"], a.reviewed_on or _today())
            if old.get("reviewed_on"):
                vdoc["reviewed_on"] = old["reviewed_on"]
    except (OSError, ValueError):
        pass
    vp.write_text(json.dumps(_clean(vdoc), indent=1) + "\n", encoding="utf-8")
    if a.site_json:
        write_site_json(doc, a.report_location, Path(a.site_json), rp.name, a.reviewed_on)
    sw = doc["switch_on_test1"]
    dsr = doc['deflated_sharpe']['dsr']
    print(f"evidence {ep.name}: t {doc['t_stat']:.3f}  DSR {'NOT_COMPUTED' if dsr is None else f'{dsr:.4f}'} (trials "
          f"{doc['trials']['n_trials']})  placebo pct {doc['placebo']['percentile']}  bootstrap 90% "
          f"{doc['bootstrap_range_yearly_excess']['lo']:.4f}..{doc['bootstrap_range_yearly_excess']['hi']:.4f}  "
          f"tier {doc['provisional_tier']['tier']}  switch-on test 1 {sw['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
