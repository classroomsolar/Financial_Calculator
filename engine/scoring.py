"""Cross-sectional stock ranking: Quality + volatility-adjusted Momentum, NSE-index style.

Standard library only. Design follows RESEARCH_UPGRADE_SPEC.md (Dec 2026):

* Default weights: 50% Quality, 50% Momentum, 0% news (news is a VETO, not a score).
  Allowed variants for the backtest: 50/40/10-low-volatility and the original
  50/40/10-news. Weights are a parameter so all three run on identical code.
* Momentum = the NSE Nifty200 Momentum 30 idea, in its own form (G039, words only): the 6-month and
  the 12-month price return, each divided by that window's own annualised volatility (own-window
  volatility; NSE's index uses one 1-year volatility for both windows and month-end prices), turned
  into z-scores across the universe, then averaged 50/50. Research item R3 decides any change.
* Quality (Jay's decision 8 Dec 2026, amends AD11/D16/D3; cfg quality_source="nse_quality_lists",
  which engine/config/model.json sets for the daily job): the stock's quality_score from engine/quality_lists.py = share of the NSE Indices
  quality lists that apply to it in which it is a member (0..1). With cfg rank_method "percentile"
  (model.json, current) it becomes a percentile rank across the eligible universe like momentum;
  "zscore" z-scores it (kept for comparison). Lenders and insurers are scored the same
  way. A missing or stale score (QUALITY_LISTS_STALE / QUALITY_LISTS_MISSING) -> INSUFFICIENT_DATA.
  Promoter pledge is no longer a required input: a reported pledge creation/increase arrives as
  the red-flag type pledge_increase (news veto; D20 levels). A pledge NUMBER, if a caller ever
  supplies one, still gives AVOID above max_pledge_pct.
* Own quality score (cfg quality_source="own_score"; D218, D237, Batch 7): the stock's quality_score from engine/company_figures.py, 0..1 from
  profit, equity and debt. Everything else is the same as with the lists: percentile ranks, weights, gates. A company without a score
  (NO_SCORE says why) -> INSUFFICIENT_DATA.
* Legacy quality block (cfg quality_source="fundamentals" = the LIBRARY default, so callers that
  do not pass quality_source - none since OH-3 removed the legacy 2.0 builder (G098); the daily engine
  engine/decision/pipeline.py forwards model.json's value - keep their old behaviour; superseded 8 Dec 2026, kept for a future free source): z-scores of ROE, ROCE, OCF/PAT and Debt/Equity (lower is better), plus PE
  vs own 5-year median when available (lower is better), with the 80% completeness and known-
  pledge gates below.
* Banks/NBFCs in the legacy block (decision D16; only with quality_source="fundamentals" AND
  cfg financials_model=True; inactive by default since 8 Dec 2026): their quality block is ROA, ROE, gross NPA % (lower
  better), net NPA % (lower better), CRAR and P/B vs own 5-year median (lower better,
  optional). Quality z-scores are computed WITHIN each peer group (non-financials vs
  financials), so a bank is never compared on D/E or ROCE. Momentum / low-vol z-scores and
  the final ranking stay across the whole universe. A peer group with fewer than
  cfg min_peer_group eligible members cannot give a meaningful quality z: its stocks get
  INSUFFICIENT_DATA / PEER_GROUP_TOO_SMALL and are not ranked. Library defaults
  (financials_model=False, min_peer_group=1) keep the pre-D16 behaviour for old callers.
* Rank method (cfg rank_method; model.json "percentile", lead decision 8 Dec 2026, AD11 "rank-based"):
  in quality-lists mode both halves become percentile ranks across the eligible universe (0..1, ties
  share the average rank): quality_pct from quality_score, momentum_pct from the momentum composite
  above; composite = weights x percentiles; final order by composite, then momentum_pct, then symbol.
  "zscore" (library default) keeps the z-score composite; the Step 4 backtest compares the two.
  The legacy fundamentals path is z-score only.
* Labels are RANK based, not fixed score cut-offs:
      BUY   = rank 1..top_n (default 20)      and every gate passed
      HOLD  = rank top_n+1..hold_rank (40)    or a BUY blocked by a gate
      AVOID = below hold_rank, or a hard gate failed
* Gates (a failed gate can never produce BUY):
      completeness  - a quality score (lists mode) or at least 80% of quality inputs and a known
                      pledge (legacy mode), and full price history (253 sessions)
      pledge        - a supplied promoter pledge above the limit (default 0%) -> AVOID
      own 200-EMA   - stock below its own 200-EMA -> no BUY
      news veto     - adverse event -> no BUY, flag for review
      regime        - NIFTY 50 below its 200-EMA -> "no new BUY" (existing holdings are
                      NOT force-sold; that would trigger 20% STCG)

Plain words: we line the stocks up from best to worst on two things that have worked
in India over long periods (strong businesses and steady price strength), buy only
the top of the list, and refuse to buy anything with missing data or a red flag.
This is a research ranking, not an order. real_trading_authorized is always False.
"""
from __future__ import annotations

import math
import statistics

from algo.indicators import ema  # OH-3 (G098): the one EMA entry point (wraps market_engine.ema)

DEFAULTS = {
    "weights": {"quality": 0.5, "momentum": 0.5, "low_vol": 0.0, "news": 0.0},
    "window_6m": 126,
    "window_12m": 252,
    "ema_span": 200,
    "top_n": 20,
    "hold_rank": 40,
    "max_pledge_pct": 0.0,       # Jay's rule. NSE factor indices use 20%.
    "min_quality_coverage": 0.8,
    "winsor_z": 3.0,
    "quality_source": "fundamentals",   # library default for old callers; model.json: "nse_quality_lists" (8 Dec 2026)
    "rank_method": "zscore",     # library default; model.json: "percentile" (lead decision 8 Dec 2026, lists mode only)
    "financials_model": False,   # D16 lender block, legacy mode only (superseded 8 Dec 2026, kept for a future free source)
    "min_peer_group": 1,         # model.json uses 5; 1 = no peer-size gate (pre-D16 behaviour)
}

# metric -> +1 if higher is better, -1 if lower is better
SCORE_SOURCES = ("nse_quality_lists", "own_score")      # the quality half comes as one ready score 0..1 for each stock
NO_SCORE = {"nse_quality_lists": ("QUALITY_LISTS_MISSING", "QUALITY_LISTS_STALE"),
            "own_score": ("QUALITY_FIGURES_MISSING", "QUALITY_FIGURES_OLD", "QUALITY_TOO_FEW_YEARS", "QUALITY_LENDER_NOT_KNOWN")}
WEAK_QUALITY_PCT = 0.5      # own score, D260 (4): below the middle of the ranked stocks = the place comes from the price rise alone
QUALITY_METRICS = {"roe_pct": 1, "roce_pct": 1, "ocf_to_pat": 1, "debt_to_equity": -1,
                   "pe_to_5y_median": -1}
# Banks / NBFCs (D16, proposed). Debt/Equity and ROCE are meaningless for a lender.
FINANCIAL_QUALITY_METRICS = {"roa_pct": 1, "roe_pct": 1, "gnpa_pct": -1, "nnpa_pct": -1, "crar_pct": 1,
                             "pb_to_5y_median": -1}
PEER_GROUPS = {"non_financial": QUALITY_METRICS, "financial": FINANCIAL_QUALITY_METRICS}

ADVERSE_EVENT_TYPES = frozenset({
    "fraud_or_forensic", "sebi_or_regulator_order", "auditor_resignation",
    "qualified_audit_opinion", "debt_default_or_downgrade", "pledge_increase",
    "promoter_exit_or_large_sale", "insolvency_or_nclt", "plant_shutdown_or_major_accident",
    "guidance_cut",
})

WEIGHT_VARIANTS = {
    "default_50q_50m": {"quality": 0.5, "momentum": 0.5, "low_vol": 0.0, "news": 0.0},
    "variant_50q_40m_10lowvol": {"quality": 0.5, "momentum": 0.4, "low_vol": 0.1, "news": 0.0},
    "variant_50q_40m_10news": {"quality": 0.5, "momentum": 0.4, "low_vol": 0.0, "news": 0.1},
}


def momentum_only(components: dict | None):
    """The number behind case-against point MOMENTUM_ONLY (D196) or None when it does not apply. NSE lists: score 0 = in none of them.
    Own score (it carries quality_parts): a quality percentile below the middle. One function for the engine and the validator."""
    c = components or {}
    if c.get("quality_parts"):
        q = _num(c.get("quality_pct"))
        return q if q is not None and q < WEAK_QUALITY_PCT else None
    return 0 if _num(c.get("quality_score")) == 0 else None


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)) and math.isfinite(x):
        return float(x)
    return None


def vol_adjusted_return(closes: list[float], window: int) -> float | None:
    """Price return over `window` sessions divided by annualised daily volatility."""
    seg = closes[-(window + 1):]
    if len(seg) < window + 1:
        return None
    rets = [math.log(b / a) for a, b in zip(seg, seg[1:])]
    vol = statistics.pstdev(rets) * math.sqrt(252)
    if vol == 0:
        return None
    return (seg[-1] / seg[0] - 1.0) / vol


def price_features(closes, cfg=None) -> tuple[dict, list[str]]:
    cfg = cfg or DEFAULTS
    clean = [_num(c) for c in (closes or [])]
    if not clean or any(c is None or c <= 0 for c in clean):
        return {}, ["price_history_invalid_values"]
    need = max(cfg["window_12m"], cfg["ema_span"]) + 1
    if len(clean) < need:
        return {"sessions": len(clean), "required": need}, ["price_history_sessions"]
    e = ema(clean, cfg["ema_span"])[-1]
    m6 = vol_adjusted_return(clean, cfg["window_6m"])
    m12 = vol_adjusted_return(clean, cfg["window_12m"])
    seg = clean[-(cfg["window_12m"] + 1):]
    vol12 = statistics.pstdev([math.log(b / a) for a, b in zip(seg, seg[1:])]) * math.sqrt(252)
    if m6 is None or m12 is None:
        return {}, ["price_history_zero_volatility"]
    return {"close": clean[-1], "ema200": e, "above_ema200": clean[-1] >= e,
            "mom_6m": m6, "mom_12m": m12, "vol_12m": vol12}, []


def regime_state(index_closes, span=200) -> dict:
    """NIFTY 50 close vs its 200-EMA. Missing/short data -> UNKNOWN (treated as no new buys)."""
    clean = [_num(c) for c in (index_closes or [])]
    if len(clean) < span + 1 or any(c is None or c <= 0 for c in clean):
        return {"state": "UNKNOWN", "close": None, "ema200": None}
    e = ema(clean, span)[-1]
    return {"state": "RISK_ON" if clean[-1] >= e else "RISK_OFF", "close": clean[-1],
            "ema200": round(e, 4)}


def _zscores(values: dict[str, float], cap: float) -> dict[str, float]:
    if len(values) < 2:
        return {k: 0.0 for k in values}
    mu = statistics.fmean(values.values())
    sd = statistics.pstdev(values.values())
    if sd == 0:
        return {k: 0.0 for k in values}
    return {k: max(-cap, min(cap, (v - mu) / sd)) for k, v in values.items()}


def percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    """Percentile rank 0..1 across the given stocks: (average rank - 1) / (n - 1), ranks from 1 = lowest.
    Ties share the average of their ranks, so equal values always get equal percentiles. n = 1 -> 1.0."""
    n = len(values)
    if n == 0:
        return {}
    if n == 1:
        return {k: 1.0 for k in values}
    ordered = sorted(values.items(), key=lambda kv: kv[1])
    out, i = {}, 0
    while i < n:
        j = i
        while j + 1 < n and ordered[j + 1][1] == ordered[i][1]:
            j += 1
        avg = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            out[ordered[k][0]] = (avg - 1.0) / (n - 1)
        i = j + 1
    return out


COMPONENTS = ("quality", "momentum", "low_vol", "news")


def composite_order(feats: dict, quality: dict, weights: dict, method: str, *, adverse=None,
                    qtransform: str = "percentile", cap: float | None = None) -> tuple[list, dict]:
    """THE composite arithmetic (G045, MB-2): one function used by the live rank_universe and by the backtest
    (backtest.rank_eligible), so the two can never drift apart.

    feats: {symbol: {"mom_6m", "mom_12m", "vol_12m", ...}} (price_features output); quality: {symbol: score};
    weights: {quality, momentum, low_vol, news} (missing keys = 0); method "percentile" | "zscore";
    adverse: symbols with an adverse news event (news percentile 0 / z -cap; everyone else 1 / 0) - the backtest
    has no historical news, so it passes none and the news component is the same constant for every stock.
    qtransform "nonmember_neutral" (backtest member-ceiling study only, percentile): non-members (score 0) get
    quality 0.5, members 0.5 + 0.5 x their percentile among members.
    -> (ordered symbols, {symbol: {quality_z, momentum_z, low_vol_z, composite[, quality_pct, momentum_pct]}}).
    Order: percentile - composite, then momentum_pct, then symbol; zscore - composite, then symbol."""
    cap = DEFAULTS["winsor_z"] if cap is None else cap
    w = {k: float((weights or {}).get(k, 0.0)) for k in COMPONENTS}
    adverse = set(adverse or ())
    elig = sorted(feats)
    z6 = _zscores({s: feats[s]["mom_6m"] for s in elig}, cap)
    z12 = _zscores({s: feats[s]["mom_12m"] for s in elig}, cap)
    momentum = {s: 0.5 * z6[s] + 0.5 * z12[s] for s in elig}
    quality_z = _zscores({s: quality[s] for s in elig}, cap)
    lowvol = _zscores({s: -feats[s]["vol_12m"] for s in elig}, cap)
    comp = {s: {"quality_z": quality_z[s], "momentum_z": momentum[s], "low_vol_z": lowvol[s]} for s in elig}
    if method == "percentile":
        # AD11 "rank-based" (lead decision 8 Dec 2026): a near-binary quality score z-scores to about
        # +2.85 / -0.52 and swamps momentum; percentile ranks put both halves on the same 0..1 scale.
        if qtransform == "nonmember_neutral":
            pm = percentile_ranks({s: quality[s] for s in elig if quality[s] > 0})
            qp = {s: (0.5 + 0.5 * pm[s]) if s in pm else 0.5 for s in elig}
        elif qtransform == "percentile":
            qp = percentile_ranks({s: quality[s] for s in elig})
        else:
            raise ValueError(f"unknown qtransform {qtransform!r}")
        pct = {"quality": qp, "momentum": percentile_ranks(momentum),
               "low_vol": percentile_ranks({s: -feats[s]["vol_12m"] for s in elig}),
               "news": {s: (0.0 if s in adverse else 1.0) for s in elig}}
        for s in elig:
            comp[s].update(composite=round(sum(w[k] * pct[k][s] for k in COMPONENTS), 12),
                           quality_pct=pct["quality"][s], momentum_pct=pct["momentum"][s])
        return sorted(elig, key=lambda s: (-comp[s]["composite"], -comp[s]["momentum_pct"], s)), comp
    if method != "zscore":
        raise ValueError(f"unknown rank_method {method!r}")
    for s in elig:
        news = -cap if s in adverse else 0.0
        comp[s]["composite"] = (w["quality"] * quality_z[s] + w["momentum"] * momentum[s]
                                + w["low_vol"] * lowvol[s] + w["news"] * news)
    return sorted(elig, key=lambda s: (-comp[s]["composite"], s)), comp


def quality_inputs(f: dict, group: str = "non_financial", missing: list | None = None) -> dict[str, float]:
    """Quality metrics available for one stock in its peer group. Appends absent ones to `missing`.
    Only the group's own metrics are read: a bank's debt_to_equity is never looked at."""
    missing = missing if missing is not None else []
    metrics = {}
    ratio = "pe_to_5y_median" if group == "non_financial" else "pb_to_5y_median"
    for m in PEER_GROUPS[group]:
        if m == ratio:
            continue
        v = _num(f.get(m))
        if v is None:
            missing.append(m)
        else:
            metrics[m] = v
    num, den = (("pe", "pe_5y_median") if group == "non_financial" else ("pb", "pb_5y_median"))
    a, b = _num(f.get(num)), _num(f.get(den))
    if a is not None and b is not None and a > 0 and b > 0:
        metrics[ratio] = a / b
    else:
        missing.append(ratio)
    return metrics


def peer_group_quality(members: dict[str, tuple[str, dict]], cap: float) -> dict[str, float]:
    """members: {symbol: (peer_group, metrics)} -> {symbol: quality}.

    Quality = mean of the direction-adjusted z-scores of the stock's available metrics, where
    each z-score is computed only among stocks of the SAME peer group."""
    qz = {sym: [] for sym in members}
    for g, metric_dirs in PEER_GROUPS.items():
        for m, sign in metric_dirs.items():
            vals = {sym: sign * met[m] for sym, (grp, met) in members.items() if grp == g and m in met}
            for sym, z in _zscores(vals, cap).items():
                qz[sym].append(z)
    return {sym: statistics.fmean(v) if v else 0.0 for sym, v in qz.items()}


def _adverse(news) -> list[str]:
    if not news:
        return []
    return sorted({e.get("type") for e in news.get("events", [])
                   if e.get("type") in ADVERSE_EVENT_TYPES})


def rank_universe(stocks: list[dict], *, regime: dict | None = None, weights: dict | None = None,
                  cfg: dict | None = None) -> list[dict]:
    """Score and rank a universe.

    stocks: [{"symbol": str, "quality": {...}, "fundamentals": {...}, "closes": [...], "news": {...},
              "is_financial": bool}, ...]
      quality (default mode): company_figures.score_universe() entry (own_score) or quality_lists.score() entry {"score": 0..1 | None, "status", "members",
                         "applicable", "source", "asof"}; fundamentals then only matter for an
                         optional promoter_pledge_pct
      fundamentals keys: roe_pct, roce_pct, ocf_to_pat, debt_to_equity,
                         promoter_pledge_pct, pe, pe_5y_median (pe/median optional)
      financials (cfg financials_model=True): roa_pct, roe_pct, gnpa_pct, nnpa_pct, crar_pct,
                         promoter_pledge_pct, pb, pb_5y_median (pb/median optional)
      news: {"feed_available": bool, "events": [{"type": ...}]}
    """
    cfg = {**DEFAULTS, **(cfg or {})}
    w = {**DEFAULTS["weights"], **(weights or cfg.get("weights") or {})}
    if cfg["quality_source"] not in (*SCORE_SOURCES, "fundamentals"):
        raise ValueError(f"unknown quality_source {cfg['quality_source']!r}")
    if cfg["rank_method"] not in ("zscore", "percentile"):
        raise ValueError(f"unknown rank_method {cfg['rank_method']!r}")
    if cfg["rank_method"] == "percentile" and cfg["quality_source"] not in SCORE_SOURCES:
        raise ValueError("rank_method 'percentile' is defined only for quality_source 'nse_quality_lists' and 'own_score' "
                         "(the legacy fundamentals path stays z-score)")
    if abs(sum(w.values()) - 1.0) > 1e-9:
        raise ValueError("weights must sum to 1")
    symbols = [s["symbol"] for s in stocks]
    if len(set(symbols)) != len(symbols):
        raise ValueError("duplicate symbols in universe")

    rows, eligible = {}, []
    for s in stocks:
        sym = s["symbol"]
        f = s.get("fundamentals") or {}
        row = {"symbol": sym, "rank": None, "score": None, "decision": None, "missing": [],
               "reasons": [], "flags": [], "components": {}, "real_trading_authorized": False}
        rows[sym] = row
        pledge = _num(f.get("promoter_pledge_pct"))
        if cfg["quality_source"] in SCORE_SOURCES:
            q = s.get("quality") or {}
            qs = _num(q.get("score"))
            if qs is not None and not 0.0 <= qs <= 1.0:
                qs = None
            if qs is None:
                row["missing"].append("quality_score")
            feats, price_missing = price_features(s.get("closes"), cfg)
            row["missing"] += price_missing
            row["components"] = {"peer_group": "all", "quality_score": qs,
                                 **({"quality_parts": q.get("parts")} if cfg["quality_source"] == "own_score" else
                                    {"quality_members": list(q.get("members") or []), "quality_applicable": list(q.get("applicable") or [])}),
                                 "quality_source": q.get("source"), "quality_asof": q.get("asof"),
                                 "price": {k: (round(v, 4) if isinstance(v, float) else v)
                                           for k, v in feats.items()}}
            if qs is None or price_missing:
                row.update(decision="INSUFFICIENT_DATA")
                row["reasons"].append("COMPLETENESS_GATE")
                if qs is None:
                    st = q.get("status")
                    known = NO_SCORE[cfg["quality_source"]]
                    row["reasons"].append(st if st in known else known[0])
                continue
            metrics, group = {"quality_score": qs}, "all"
        else:
            if s.get("is_financial") and not cfg["financials_model"]:
                row.update(decision="INSUFFICIENT_DATA", reasons=["SECTOR_MODEL_MISSING"])
                continue
            group = "financial" if s.get("is_financial") else "non_financial"
            metrics = quality_inputs(f, group, row["missing"])
            coverage = len(metrics) / len(PEER_GROUPS[group])
            feats, price_missing = price_features(s.get("closes"), cfg)
            row["missing"] += price_missing
            row["components"] = {"peer_group": group, "quality_inputs": metrics,
                                 "quality_coverage": round(coverage, 3),
                                 "price": {k: (round(v, 4) if isinstance(v, float) else v)
                                           for k, v in feats.items()}}
            if pledge is None:
                row["missing"].append("promoter_pledge_pct")
            if coverage < cfg["min_quality_coverage"] or price_missing or pledge is None:
                row.update(decision="INSUFFICIENT_DATA")
                row["reasons"].append("COMPLETENESS_GATE")
                continue
        if pledge is not None and pledge > cfg["max_pledge_pct"]:
            row.update(decision="AVOID")
            row["reasons"].append("PLEDGE_GATE")
            continue
        row["_m"], row["_f"], row["_g"] = metrics, feats, group
        if not (s.get("news") or {}).get("feed_available"):
            row["flags"].append("NEWS_UNAVAILABLE")
        adverse = _adverse(s.get("news"))
        row["flags"] += ["ADVERSE_EVENT:" + a for a in adverse]
        row["_adverse"] = bool(adverse)
        eligible.append(sym)

    # peer-group size gate (legacy mode): too few peers -> quality z would be noise, so do not rank them
    sizes = {g: sum(1 for sym in eligible if rows[sym]["_g"] == g) for g in [*PEER_GROUPS, "all"]}
    for sym in list(eligible):
        g = rows[sym]["_g"]
        rows[sym]["components"]["peer_group_size"] = sizes[g]
        if g != "all" and sizes[g] < cfg["min_peer_group"]:
            rows[sym].update(decision="INSUFFICIENT_DATA")
            rows[sym]["reasons"].append("PEER_GROUP_TOO_SMALL")
            eligible.remove(sym)

    cap = cfg["winsor_z"]
    feats = {s: rows[s]["_f"] for s in eligible}
    adverse = {s for s in eligible if rows[s]["_adverse"]}
    pct = None
    if cfg["quality_source"] in SCORE_SOURCES:
        # G045 (MB-2): the one shared formula; quality = one z-score / percentile across the eligible universe
        ordered, comp = composite_order(feats, {s: rows[s]["_m"]["quality_score"] for s in eligible}, w,
                                        cfg["rank_method"], adverse=adverse, cap=cap)
        quality = {s: comp[s]["quality_z"] for s in eligible}
        momentum = {s: comp[s]["momentum_z"] for s in eligible}
        lowvol = {s: comp[s]["low_vol_z"] for s in eligible}
        composite = {s: comp[s]["composite"] for s in eligible}
        if cfg["rank_method"] == "percentile":
            pct = {"quality": {s: comp[s]["quality_pct"] for s in eligible},
                   "momentum": {s: comp[s]["momentum_pct"] for s in eligible}}
    else:
        # legacy fundamentals path (z-score only): peer-group quality, then the same momentum / low-vol / news terms
        quality = peer_group_quality({sym: (rows[sym]["_g"], rows[sym]["_m"]) for sym in eligible}, cap)
        _, comp = composite_order(feats, {s: 0.0 for s in eligible}, w, "zscore", adverse=adverse, cap=cap)
        momentum = {s: comp[s]["momentum_z"] for s in eligible}
        lowvol = {s: comp[s]["low_vol_z"] for s in eligible}
        composite = {s: w["quality"] * quality[s] + w["momentum"] * momentum[s] + w["low_vol"] * lowvol[s]
                     + w["news"] * (-cap if s in adverse else 0.0) for s in eligible}
        ordered = sorted(eligible, key=lambda s: (-composite[s], s))
    n = len(ordered)
    state = (regime or {}).get("state", "UNKNOWN")
    for i, sym in enumerate(ordered, start=1):
        row = rows[sym]
        row["rank"] = i
        row["score"] = round(100.0 * (n - i) / (n - 1), 1) if n > 1 else 100.0
        row["components"].update({"quality_z": round(quality[sym], 4),
                                  "momentum_z": round(momentum[sym], 4),
                                  "low_vol_z": round(lowvol[sym], 4),
                                  "composite": round(composite[sym], 4)})
        if pct is not None:
            row["components"].update({"rank_method": "percentile",
                                      "quality_pct": round(pct["quality"][sym], 4),
                                      "momentum_pct": round(pct["momentum"][sym], 4)})
        if i <= cfg["top_n"]:
            decision = "BUY"
        elif i <= cfg["hold_rank"]:
            decision = "HOLD"
        else:
            decision = "AVOID"
        if decision == "BUY":
            if not row["_f"]["above_ema200"]:
                decision = "HOLD"
                row["reasons"].append("BELOW_OWN_EMA200")
            if row["_adverse"]:
                decision = "HOLD"
                row["reasons"].append("NEWS_VETO_REVIEW_REQUIRED")
            if decision == "BUY" and state != "RISK_ON":
                decision = "HOLD"
                row["reasons"].append("REGIME_NO_NEW_BUYS" if state == "RISK_OFF"
                                      else "REGIME_UNKNOWN_NO_NEW_BUYS")
        row["decision"] = decision
    for row in rows.values():
        for k in ("_m", "_f", "_g", "_adverse"):
            row.pop(k, None)
    return sorted(rows.values(), key=lambda r: (r["rank"] is None, r["rank"] or 0, r["symbol"]))
