"""Evidence bar for MarketMind strategies (Batch 7, step 7.1 / 7.2). Python standard library only.

Every function takes plain lists of floats (period returns or period EXCESS returns vs the matching
TRI, after costs and tax) so it can sit beside engine/backtest.py without new dependencies.

Sources (method references, not numbers for the engine):
  * t-statistic hurdle 3.0 ............ Harvey, Liu & Zhu, Review of Financial Studies 29(1), 2016
  * PSR / DSR / MinTRL ................ Bailey & Lopez de Prado, J. Portfolio Management 40(5), 2014
                                         and J. Risk 15(2), 2012 (Sharpe ratio efficient frontier)
  * moving-block bootstrap ............ Kunsch, Annals of Statistics 17(3), 1989; circular (wrap-around) blocks:
                                         Politis & Romano, 1992 (G254, MB-1b)
Thresholds in DEFAULT_BAR are the research proposal (decision R1, Jay's choice, OFF until he says yes).
Batch 6A.6 (review C1 #7, D38): no publication-decay multiplier is applied or printed any more; the realistic range
of the edge is the 90% moving-block bootstrap range of the yearly excess (evaluate()["bootstrap_range_yearly_excess"]).
"""
from __future__ import annotations

import math
import random
import statistics
from statistics import NormalDist

_N = NormalDist()
EULER_GAMMA = 0.5772156649015329

# Decision R1 (pending Jay): research proposal of 10 Dec 2026. Judgment-call items are marked.
DEFAULT_BAR = {
    "t_min": 3.0,                    # Harvey-Liu-Zhu
    "t_min_published_rule": 2.0,     # owner decision: exact copy of a published NSE rule
    "dsr_min": 0.95,                 # Bailey & Lopez de Prado
    "placebo_pct_min": 95.0,         # judgment call
    "bootstrap_level": 0.90,         # judgment call
    "min_years": 10.0,               # judgment call
    "years_beaten_share_min": 0.60,  # judgment call
    "max_single_year_share": 0.50,   # judgment call
}


# ---------------------------------------------------------------- basic moments
def _check(xs, n_min=2):
    xs = [float(x) for x in xs]
    if len(xs) < n_min:
        raise ValueError(f"need at least {n_min} observations, got {len(xs)}")
    if any(math.isnan(x) or math.isinf(x) for x in xs):
        raise ValueError("returns contain NaN or inf")
    return xs


def t_stat(xs):
    """t-statistic of the mean (H0: mean = 0). Sample standard deviation (n-1)."""
    xs = _check(xs)
    sd = statistics.stdev(xs)
    if sd == 0:
        m = statistics.fmean(xs)
        return math.inf if m > 0 else (-math.inf if m < 0 else 0.0)
    return statistics.fmean(xs) / (sd / math.sqrt(len(xs)))


def sharpe(xs):
    """Per-period Sharpe ratio of (excess) returns: mean / sample sd. Not annualised."""
    xs = _check(xs)
    sd = statistics.stdev(xs)
    if sd == 0:
        raise ValueError("zero volatility: Sharpe undefined")
    return statistics.fmean(xs) / sd


def skew_kurt(xs):
    """Sample skewness and RAW (non-excess) kurtosis, population moments (as in Bailey & LdP)."""
    xs = _check(xs, 3)
    n = len(xs)
    m = statistics.fmean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 == 0:
        return 0.0, 3.0
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m3 / m2 ** 1.5, m4 / m2 ** 2


# ---------------------------------------------------------------- PSR / DSR / MinTRL
def _sr_denominator(sr, skew, kurt):
    v = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if v <= 0:
        raise ValueError("non-positive variance term in PSR (check skew/kurtosis)")
    return math.sqrt(v)


def probabilistic_sharpe(sr, n, skew=0.0, kurt=3.0, sr_star=0.0):
    """P(true SR > sr_star) given an observed per-period SR over n periods (Bailey & LdP 2012)."""
    if n < 2:
        raise ValueError("n must be >= 2")
    z = (sr - sr_star) * math.sqrt(n - 1) / _sr_denominator(sr, skew, kurt)
    return _N.cdf(z)


def expected_max_sharpe(n_trials, var_trial_sr):
    """Expected maximum per-period SR among n_trials unskilled variants (False Strategy Theorem).

    var_trial_sr = variance of the per-period Sharpe ratios across the trials actually run.
    Returns 0 for a single trial.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1")
    if n_trials == 1 or var_trial_sr <= 0:
        return 0.0
    a = _N.inv_cdf(1.0 - 1.0 / n_trials)
    b = _N.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    return math.sqrt(var_trial_sr) * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b)


def deflated_sharpe(xs, n_trials, var_trial_sr):
    """Deflated Sharpe Ratio: PSR against the SR a lucky best-of-n_trials would show by chance."""
    xs = _check(xs, 3)
    sr = sharpe(xs)
    sk, ku = skew_kurt(xs)
    sr0 = expected_max_sharpe(n_trials, var_trial_sr)
    return {"sr": sr, "sr0": sr0, "skew": sk, "kurt": ku, "n": len(xs),
            "dsr": probabilistic_sharpe(sr, len(xs), sk, ku, sr0)}


def min_track_record_length(sr, skew=0.0, kurt=3.0, sr_star=0.0, prob=0.95):
    """Periods needed before PSR(sr_star) reaches `prob` (Bailey & LdP 2012). inf if sr <= sr_star."""
    if sr <= sr_star:
        return math.inf
    z = _N.inv_cdf(prob)
    return 1.0 + (1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr) * (z / (sr - sr_star)) ** 2


# ---------------------------------------------------------------- placebo and bootstrap
def placebo_percentile(stat, placebo_stats):
    """Share (0-100) of random-entry placebo runs whose statistic is strictly below `stat`.
    Ties count half, so a strategy identical to every placebo scores 50."""
    ps = [float(p) for p in placebo_stats]
    if not ps:
        raise ValueError("no placebo runs")
    below = sum(1 for p in ps if p < stat)
    ties = sum(1 for p in ps if p == stat)
    return 100.0 * (below + 0.5 * ties) / len(ps)


def quantile_positions(n_boot: int, level: float) -> tuple[int, int]:
    """0-based positions of the two ends of a `level` range in n_boot sorted values: (1 - level) / 2 x n_boot values
    below the low end and as many above the high end (2,000 at 90% -> 100 and 1,899). The products are rounded to 9
    places first, so a float like 99.99999999999999 is not floored to 99 (G254 (c))."""
    lo_q, hi_q = (1 - level) / 2, 1 - (1 - level) / 2
    lo = min(n_boot - 1, max(0, int(math.floor(round(lo_q * n_boot, 9)))))
    hi = min(n_boot - 1, max(0, int(math.ceil(round(hi_q * n_boot, 9))) - 1))
    return lo, hi


def block_bootstrap_ci(xs, periods_per_year, level=0.90, block=None, n_boot=2000, seed=20261210, wrap=True):
    """Block bootstrap interval for the ANNUALISED mean of xs (e.g. weekly excess returns).

    block defaults to round(n ** (1/3)) (a common rule of thumb; the block length is a choice, so
    the result records it). Seeded, so reruns give the same interval.
    G254 (c), MB-1b (G250 audit, 18 Dec 2026): blocks WRAP around the end of the series (circular block bootstrap,
    Politis & Romano 1992), so every period is drawn equally often - the plain moving-block draw (wrap=False, the
    method before MB-1b) under-draws the first and last block-1 periods, which moved the centre of the G250 range
    (0.0243 against an observed 0.0138). The quantile positions are worked out on rounded products, so the 5% end of
    2,000 sorted means is position 100 (0-based; 100 values below it), not 99 from a float rounding.
    """
    xs = _check(xs, 4)
    n = len(xs)
    if block is None:
        block = max(2, round(n ** (1.0 / 3.0)))
    block = min(block, n)
    rng = random.Random(seed)
    starts = n if wrap else n - block + 1
    k = math.ceil(n / block)
    ring = xs + xs[:block - 1] if wrap else xs
    means = []
    for _ in range(n_boot):
        sample = []
        for _ in range(k):
            s = rng.randrange(starts)
            sample.extend(ring[s:s + block])
        means.append(statistics.fmean(sample[:n]) * periods_per_year)
    means.sort()
    i_lo, i_hi = quantile_positions(n_boot, level)
    lo, hi = means[i_lo], means[i_hi]
    return {"mean_annual": statistics.fmean(xs) * periods_per_year, "lo": lo, "hi": hi,
            "level": level, "block": block, "n_boot": n_boot, "seed": seed,
            "method": "circular block bootstrap (blocks wrap around the end)" if wrap else "moving-block bootstrap"}


# ---------------------------------------------------------------- per-year consistency
YEAR_EDGE_DAYS = 7      # judgement (Audit A, AUD-A-10): data from Jan 1-7 to Dec 25-31 covers a calendar year


def per_year_table(dated_excess, span=None):
    """dated_excess: iterable of (date_or_iso_string, period_excess_return).
    Returns per-calendar-year compounded excess plus the two consistency checks of the bar.

    Audit A (AUD-A-10): a year that the data does not cover from start to end is shown with partial = True, but it is
    NOT a year in the "share of years beaten" count (years_beaten and years_beaten_share use full years only; no full
    year -> share 0.0, the test fails closed). Partial = fewer than 12 calendar months with data, or (first / last
    year) the data starts after 7 Jan / ends before 25 Dec. span = (first date, last date) of the underlying daily
    curve (a monthly series 'YYYY-MM' has no day: the 1-month Dec 2022 stub and an unfinished current year are found
    from it); without span the dated items' own first and last full dates are used. The best-year share still uses
    every year's excess."""
    years, months, dates = {}, {}, []
    for d, x in dated_excess:
        ds = str(d)
        y = int(ds[:4])
        years.setdefault(y, []).append(float(x))
        months.setdefault(y, set()).add(ds[5:7])
        if len(ds) >= 10:
            dates.append(ds[:10])
    if span:
        first, last = str(span[0])[:10], str(span[1])[:10]
    else:
        first, last = (min(dates), max(dates)) if dates else (None, None)
    rows = []
    for y in sorted(years):
        comp = 1.0
        for x in years[y]:
            comp *= 1.0 + x
        n_m = len(months[y])
        partial = n_m < 12
        if first and int(first[:4]) == y and first > f"{y}-01-{YEAR_EDGE_DAYS:02d}":
            partial = True
        if last and int(last[:4]) == y and last < f"{y}-12-{31 - YEAR_EDGE_DAYS + 1:02d}":
            partial = True
        rows.append({"year": y, "excess": comp - 1.0, "periods": len(years[y]), "months": n_m,
                     "partial": partial})
    if not rows:
        raise ValueError("no data")
    full = [r for r in rows if not r["partial"]]
    beaten = sum(1 for r in full if r["excess"] > 0)
    pos_total = sum(r["excess"] for r in rows if r["excess"] > 0)
    total = sum(r["excess"] for r in rows)
    top = max(r["excess"] for r in rows)
    # Share of the total excess coming from the single best year; inf-safe when total <= 0.
    top_share = (top / total) if total > 0 else math.inf
    return {"rows": rows, "years": len(rows), "full_years": len(full),
            "partial_years": [r["year"] for r in rows if r["partial"]],
            "years_beaten": beaten, "years_beaten_share": (beaten / len(full)) if full else 0.0,
            "years_beaten_basis": "full calendar years only (12 months of data); partial years shown, not counted",
            "years_beaten_including_partial": sum(1 for r in rows if r["excess"] > 0),
            "sum_excess": total, "sum_positive_excess": pos_total, "max_single_year_share": top_share}


# ---------------------------------------------------------------- the bar itself
def evaluate(excess, dated, periods_per_year, n_trials, var_trial_sr, placebo_stats,
             published_rule=False, bar=None, span=None):
    """Run every test of the evidence bar on one strategy's period EXCESS returns (after costs/tax).

    excess        list of period excess returns (strategy minus matching TRI)
    dated         list of (date, excess) pairs, same data, for the per-year table
    placebo_stats the same statistic (here: annualised mean excess) from random-entry portfolios
    Returns every number plus a label:
      "Actionable (passed evidence bar)" - passed every test
      "Insufficient history"             - shorter than min_years (whatever else it shows)
      "Information only"                 - failed at least one of tests 1-6
    """
    b = dict(DEFAULT_BAR)
    b.update(bar or {})
    years = len(excess) / periods_per_year
    t = t_stat(excess)
    d = deflated_sharpe(excess, n_trials, var_trial_sr)
    mean_ann = statistics.fmean(excess) * periods_per_year
    pp = placebo_percentile(mean_ann, placebo_stats)
    bs = block_bootstrap_ci(excess, periods_per_year, level=b["bootstrap_level"])
    py = per_year_table(dated, span)
    t_need = b["t_min_published_rule"] if published_rule else b["t_min"]
    tests = {
        "t_stat": t >= t_need,
        "deflated_sharpe": d["dsr"] >= b["dsr_min"],
        "placebo": pp >= b["placebo_pct_min"],
        "bootstrap_lower_bound": bs["lo"] > 0,
        "length": years >= b["min_years"],
        "per_year": (py["years_beaten_share"] >= b["years_beaten_share_min"]
                     and py["max_single_year_share"] <= b["max_single_year_share"]),
    }
    if all(tests.values()):
        label = "Actionable (passed evidence bar)"
    elif not tests["length"]:
        label = "Insufficient history"
    else:
        label = "Information only"
    mintrl = min_track_record_length(d["sr"], d["skew"], d["kurt"], d["sr0"])
    return {"label": label, "tests": tests, "t_stat": t, "t_needed": t_need, "years": years,
            "dsr": d, "placebo_percentile": pp, "bootstrap": bs, "per_year": py,
            "mean_excess_annual": mean_ann,
            "bootstrap_range_yearly_excess": {"lo": bs["lo"], "hi": bs["hi"], "level": bs["level"]},
            "min_track_record_periods": mintrl,
            "min_track_record_years": mintrl / periods_per_year, "bar": b}
