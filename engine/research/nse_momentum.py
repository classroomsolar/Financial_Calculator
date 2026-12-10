"""NSE Normalised Momentum Score and rebalance buffer (Batch 6, research variant 6.10a and 6.10b).

Read from the primary source on 10 Dec 2026 IST:
  NSE Indices, "Methodology Document for Equity Indices", February 2022 (ref 20220215), section
  NIFTY200 Momentum 30 (copy hosted by AMFI:
  https://www.amfiindia.com/Themes/Theme1/downloads/circulars/SEBI/14a.%20Method_NIFTY_Equity_Indices.pdf)
    * 12-month return = Price(M-1) / Price(M-13) - 1; 6-month return = Price(M-1) / Price(M-7) - 1,
      prices on the LAST TRADING DAY of months M-1, M-7, M-13; M = rebalance month.
      -> The window ends at the latest completed month-end. It does NOT skip a month the way the
         academic "12-1" momentum does. (The 10 Dec research report said it skips the latest
         month; the methodology text does not support that.)
    * sigma = annualised standard deviation of lognormal daily returns over 1 year.
    * Momentum Ratio = return / sigma (12m and 6m separately); each Z-scored across the eligible
      universe; weighted Z = 0.5 * Z12 + 0.5 * Z6.
    * Normalised Momentum Score = 1 + Z if Z >= 0, else 1 / (1 - Z).
    * Top 30. Buffer: "top 15 ranked stocks ... are compulsorily included"; "existing stocks in the
      index whose rank goes beyond 45 are compulsorily excluded".
    * Weight = free-float market cap x score, capped at the lower of 5% or 5 x the free-float weight.
    * Semi-annual, June and December.
NOT stated in the text and therefore choices of this module (flagged in the output):
  * how existing members ranked 16-45 are handled -> kept, best rank first, then the best
    non-members fill the remaining places (the usual reading of an NSE buffer);
  * population vs sample standard deviation in the Z-score -> population (choice);
  * the exact 1-year daily window for sigma -> the 252 sessions ending on the M-1 month-end (choice).
Newer 2026 eligibility (NSE momentum white paper, April 2026, Exhibit 1): non-F&O stocks hitting a
circuit on >= 20% of days excluded; promoter pledge > 20% ineligible (Nifty500 Momentum 50); bottom
10% by 6-month average turnover ineligible. Eligibility is the caller's job: pass only eligible symbols.
"""
from __future__ import annotations

import math
import statistics
from datetime import date

CHOICES = {
    "buffer_fill": "existing members ranked within must_out kept by rank, then best non-members",
    "zscore_sd": "population",
    "sigma_window": "252 sessions ending at the M-1 month-end",
    "skip_month": False,
}


def _d(x):
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def _month_index(d):
    return d.year * 12 + (d.month - 1)


def month_end_closes(dated_closes):
    """[(date, close), ...] sorted or not -> {month_index: (last trading date, close)}."""
    out = {}
    for d, c in dated_closes:
        d = _d(d)
        k = _month_index(d)
        if k not in out or d > out[k][0]:
            out[k] = (d, float(c))
    return out


def momentum_inputs(dated_closes, rebalance_year, rebalance_month, sessions=252):
    """Return 12m and 6m returns and sigma for one stock at rebalance month M, or None with a reason.

    Returns ({"r12","r6","sigma","asof"}, None) or (None, reason).
    """
    rows = sorted((_d(d), float(c)) for d, c in dated_closes)
    me = month_end_closes(rows)
    m = rebalance_year * 12 + (rebalance_month - 1)
    need = {1: m - 1, 7: m - 7, 13: m - 13}
    if any(need[k] not in me for k in need):
        return None, "MISSING_MONTH_END"
    asof, p1 = me[m - 1]
    p7, p13 = me[m - 7][1], me[m - 13][1]
    if p7 <= 0 or p13 <= 0 or p1 <= 0:
        return None, "NON_POSITIVE_PRICE"
    upto = [c for d, c in rows if d <= asof]
    if len(upto) < sessions + 1:
        return None, "SHORT_HISTORY"
    window = upto[-(sessions + 1):]
    logs = [math.log(window[i] / window[i - 1]) for i in range(1, len(window))]
    sd = statistics.stdev(logs)
    if sd == 0:
        return None, "ZERO_VOLATILITY"
    sigma = sd * math.sqrt(252)
    return {"r12": p1 / p13 - 1.0, "r6": p1 / p7 - 1.0, "sigma": sigma, "asof": asof.isoformat()}, None


def _z(values):
    mu = statistics.fmean(values)
    sd = statistics.pstdev(values)
    if sd == 0:
        return [0.0 for _ in values]
    return [(v - mu) / sd for v in values]


def normalise(z):
    """NSE: 1 + Z if Z >= 0, else (1 - Z) ** -1. Always > 0, continuous at Z = 0."""
    return 1.0 + z if z >= 0 else 1.0 / (1.0 - z)


def scores(inputs):
    """inputs: {symbol: {"r12","r6","sigma"}} for the ELIGIBLE universe only.
    Returns {symbol: {"mr12","mr6","z12","z6","z","score","rank"}}; rank 1 = best."""
    syms = sorted(inputs)
    if len(syms) < 2:
        raise ValueError("need at least 2 eligible stocks to Z-score")
    mr12 = [inputs[s]["r12"] / inputs[s]["sigma"] for s in syms]
    mr6 = [inputs[s]["r6"] / inputs[s]["sigma"] for s in syms]
    z12, z6 = _z(mr12), _z(mr6)
    out = {}
    for i, s in enumerate(syms):
        z = 0.5 * z12[i] + 0.5 * z6[i]
        out[s] = {"mr12": mr12[i], "mr6": mr6[i], "z12": z12[i], "z6": z6[i], "z": z,
                  "score": normalise(z)}
    ordered = sorted(syms, key=lambda s: (-out[s]["score"], s))  # ties: symbol, for determinism
    for r, s in enumerate(ordered, 1):
        out[s]["rank"] = r
    return out


def select_with_buffer(ranked, current, n=30, must_in=15, must_out=45):
    """Apply NSE's rank buffer. ranked: {symbol: rank}; current: set of present members.

    1. ranks 1..must_in are always in;
    2. present members ranked must_in+1..must_out are kept, best rank first, while places remain;
    3. remaining places go to the best-ranked non-members;
    4. present members ranked beyond must_out (or missing from `ranked`) are always out.
    Returns {"members": [...by rank], "added": [...], "dropped": [...]}.
    """
    if not (0 < must_in <= n <= must_out):
        raise ValueError("need 0 < must_in <= n <= must_out")
    by_rank = sorted(ranked, key=lambda s: (ranked[s], s))
    chosen = [s for s in by_rank if ranked[s] <= must_in][:n]
    keep = [s for s in by_rank if s in current and must_in < ranked[s] <= must_out]
    for s in keep:
        if len(chosen) >= n:
            break
        chosen.append(s)
    for s in by_rank:
        if len(chosen) >= n:
            break
        if s not in chosen and s not in current:
            chosen.append(s)
    chosen_set = set(chosen)
    members = sorted(chosen, key=lambda s: (ranked[s], s))
    return {"members": members,
            "added": sorted((s for s in members if s not in current), key=lambda s: ranked[s]),
            "dropped": sorted(s for s in current if s not in chosen_set)}


def nse_weights(score, ff_mcap, cap=0.05, mult=5.0, max_iter=100):
    """Weight = ff_mcap x score, each capped at min(cap, mult x plain free-float weight).
    Excess over a cap is spread over the uncapped stocks in proportion; repeated until stable.
    The tool itself weights equally; this exists so the variant can copy NSE exactly if Sir wants."""
    syms = sorted(score)
    tot_ff = sum(ff_mcap[s] for s in syms)
    limit = {s: min(cap, mult * ff_mcap[s] / tot_ff) for s in syms}
    raw = {s: ff_mcap[s] * score[s] for s in syms}
    if sum(limit.values()) < 1.0 - 1e-12:
        raise ValueError("caps too tight: they sum to less than 100%")
    w = {s: raw[s] / sum(raw.values()) for s in syms}
    fixed = set()
    for _ in range(max_iter):
        over = [s for s in syms if s not in fixed and w[s] > limit[s] + 1e-15]
        if not over:
            break
        for s in over:
            w[s] = limit[s]
            fixed.add(s)
        free = [s for s in syms if s not in fixed]
        rest = 1.0 - sum(w[s] for s in fixed)
        base = sum(raw[s] for s in free)
        for s in free:
            w[s] = rest * raw[s] / base if base else 0.0
    return w


# ---------------------------------------------------------------- related inputs from the research
def nearness_to_52w_high(dated_highs_closes, sessions=252):
    """close / highest high of the last `sessions` sessions (incl. today); 1.0 = at the high.
    dated_highs_closes: [(date, high, close), ...]. Research A3: an INPUT/tie-breaker, not a trigger."""
    rows = sorted((_d(d), float(h), float(c)) for d, h, c in dated_highs_closes)
    if len(rows) < sessions:
        return None
    win = rows[-sessions:]
    hi = max(h for _, h, _ in win)
    return win[-1][2] / hi if hi > 0 else None


def circuit_hit_share(ohlc, sessions=252, bands=(0.02, 0.05, 0.10, 0.20), tol=0.0015):
    """Approximate share of sessions locked at a price band (research step 6.12, information only).

    A session counts when high == low (no trade range) AND the move vs the previous close is within
    `tol` of a band (2/5/10/20%). The exact NSE price-band file is not used (not verified), so this
    is an approximation and must be labelled as one.
    ohlc: [(date, open, high, low, close), ...]."""
    rows = sorted((_d(r[0]),) + tuple(float(v) for v in r[1:5]) for r in ohlc)
    if len(rows) < 2:
        return None
    rows = rows[-(sessions + 1):]
    hits = 0
    for i in range(1, len(rows)):
        _, _, h, l, c = rows[i]
        pc = rows[i - 1][4]
        if pc <= 0 or h != l:
            continue
        mv = abs(c / pc - 1.0)
        if any(abs(mv - b) <= tol for b in bands):
            hits += 1
    return hits / (len(rows) - 1)
