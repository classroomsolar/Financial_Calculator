"""Cross-sectional stock ranking: Quality + volatility-adjusted Momentum, NSE-index style.

Standard library only. Design follows RESEARCH_UPGRADE_SPEC.md (Dec 2026):

* Default weights: 50% Quality, 50% Momentum, 0% news (news is a VETO, not a score).
  Allowed variants for the backtest: 50/40/10-low-volatility and the original
  50/40/10-news. Weights are a parameter so all three run on identical code.
* Momentum = NSE Nifty200 Momentum 30 idea: 6-month and 12-month price return,
  each divided by annualised volatility, turned into z-scores across the universe,
  then averaged 50/50.
* Quality = z-scores across the universe of ROE, ROCE, OCF/PAT and Debt/Equity
  (lower is better), plus PE vs own 5-year median when available (lower is better).
* Labels are RANK based, not fixed score cut-offs:
      BUY   = rank 1..top_n (default 20)      and every gate passed
      HOLD  = rank top_n+1..hold_rank (40)    or a BUY blocked by a gate
      AVOID = below hold_rank, or a hard gate failed
* Gates (a failed gate can never produce BUY):
      completeness  - at least 80% of quality inputs and full price history
      pledge        - promoter pledge above the limit (default 0%) -> AVOID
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

from market_engine import ema

DEFAULTS = {
    "weights": {"quality": 0.5, "momentum": 0.5, "low_vol": 0.0, "news": 0.0},
    "window_6m": 126,
    "window_12m": 252,
    "ema_span": 200,
    "top_n": 20,
    "hold_rank": 40,
    "max_pledge_pct": 0.0,       # Sir's rule. NSE factor indices use 20%.
    "min_quality_coverage": 0.8,
    "winsor_z": 3.0,
}

# metric -> +1 if higher is better, -1 if lower is better
QUALITY_METRICS = {"roe_pct": 1, "roce_pct": 1, "ocf_to_pat": 1, "debt_to_equity": -1,
                   "pe_to_5y_median": -1}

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


def _adverse(news) -> list[str]:
    if not news:
        return []
    return sorted({e.get("type") for e in news.get("events", [])
                   if e.get("type") in ADVERSE_EVENT_TYPES})


def rank_universe(stocks: list[dict], *, regime: dict | None = None, weights: dict | None = None,
                  cfg: dict | None = None) -> list[dict]:
    """Score and rank a universe.

    stocks: [{"symbol": str, "fundamentals": {...}, "closes": [...], "news": {...},
              "is_financial": bool}, ...]
      fundamentals keys: roe_pct, roce_pct, ocf_to_pat, debt_to_equity,
                         promoter_pledge_pct, pe, pe_5y_median (pe/median optional)
      news: {"feed_available": bool, "events": [{"type": ...}]}
    """
    cfg = {**DEFAULTS, **(cfg or {})}
    w = {**DEFAULTS["weights"], **(weights or cfg.get("weights") or {})}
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
        if s.get("is_financial"):
            row.update(decision="INSUFFICIENT_DATA", reasons=["SECTOR_MODEL_MISSING"])
            continue
        metrics = {}
        for m in ("roe_pct", "roce_pct", "ocf_to_pat", "debt_to_equity"):
            v = _num(f.get(m))
            if v is None:
                row["missing"].append(m)
            else:
                metrics[m] = v
        pe, med = _num(f.get("pe")), _num(f.get("pe_5y_median"))
        if pe is not None and med is not None and pe > 0 and med > 0:
            metrics["pe_to_5y_median"] = pe / med
        else:
            row["missing"].append("pe_to_5y_median")
        coverage = len(metrics) / len(QUALITY_METRICS)
        pledge = _num(f.get("promoter_pledge_pct"))
        feats, price_missing = price_features(s.get("closes"), cfg)
        row["missing"] += price_missing
        row["components"] = {"quality_inputs": metrics, "quality_coverage": round(coverage, 3),
                             "price": {k: (round(v, 4) if isinstance(v, float) else v)
                                       for k, v in feats.items()}}
        if pledge is None:
            row["missing"].append("promoter_pledge_pct")
        if coverage < cfg["min_quality_coverage"] or price_missing or pledge is None:
            row.update(decision="INSUFFICIENT_DATA")
            row["reasons"].append("COMPLETENESS_GATE")
            continue
        if pledge > cfg["max_pledge_pct"]:
            row.update(decision="AVOID")
            row["reasons"].append("PLEDGE_GATE")
            continue
        row["_m"], row["_f"] = metrics, feats
        if not (s.get("news") or {}).get("feed_available"):
            row["flags"].append("NEWS_UNAVAILABLE")
        adverse = _adverse(s.get("news"))
        row["flags"] += ["ADVERSE_EVENT:" + a for a in adverse]
        row["_adverse"] = bool(adverse)
        eligible.append(sym)

    cap = cfg["winsor_z"]
    # quality: mean of available metric z-scores (direction-adjusted)
    qz = {sym: [] for sym in eligible}
    for m, sign in QUALITY_METRICS.items():
        vals = {sym: sign * rows[sym]["_m"][m] for sym in eligible if m in rows[sym]["_m"]}
        for sym, z in _zscores(vals, cap).items():
            qz[sym].append(z)
    quality = {sym: statistics.fmean(v) if v else 0.0 for sym, v in qz.items()}
    z6 = _zscores({s: rows[s]["_f"]["mom_6m"] for s in eligible}, cap)
    z12 = _zscores({s: rows[s]["_f"]["mom_12m"] for s in eligible}, cap)
    momentum = {s: 0.5 * z6[s] + 0.5 * z12[s] for s in eligible}
    lowvol = _zscores({s: -rows[s]["_f"]["vol_12m"] for s in eligible}, cap)
    news = {s: (-cap if rows[s]["_adverse"] else 0.0) for s in eligible}

    composite = {s: w["quality"] * quality[s] + w["momentum"] * momentum[s]
                 + w["low_vol"] * lowvol[s] + w["news"] * news[s] for s in eligible}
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
        for k in ("_m", "_f", "_adverse"):
            row.pop(k, None)
    return sorted(rows.values(), key=lambda r: (r["rank"] is None, r["rank"] or 0, r["symbol"]))
