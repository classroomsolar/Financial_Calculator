"""Assemble website/data/latest.json (schema 2.0) from already-fetched inputs. No network here.

Contract: RESEARCH_UPGRADE_SPEC.md and the india-quant-engine latest_json_schema (2.0).
run_daily.py does the fetching and then calls build_document().

Plain words: we take the price histories, the NIFTY 50 trend, fund NAVs and any red flags,
run the existing 50 Quality / 50 Momentum rank model (scoring.py), and write only public facts:
ranks, labels, the reasons and missing fields behind each label, and the health of every
source. Nothing about Sir's holdings goes in.

Extra gates added here (on top of scoring.py):
* CORPORATE_ACTION gate - a split/bonus inside the price window, or a failed corporate-action
  lookup, makes the unadjusted series untrustworthy: INSUFFICIENT_DATA until a human-reviewed
  adjustment exists (PROJECT_MASTER.md section 5).
* NOT_CURRENT gate - a stock whose last bar is not the reported session is not ranked.
* UNIVERSE_TOO_SMALL gate - the model is "top 20 of the Nifty 200". Ranking a handful of
  symbols would label nearly all of them BUY, so BUY becomes HOLD when fewer than
  `min_universe` stocks are eligible.
"""
from __future__ import annotations

import datetime as dt

from market_engine import ema
from scoring import DEFAULTS, rank_universe

SCHEMA_VERSION = "2.0"
DISCLAIMER = "Research output only. Not investment advice. No orders are placed."
MIN_UNIVERSE = 100
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def return_pct(closes, sessions=252):
    if not closes or len(closes) < sessions + 1 or closes[-sessions - 1] <= 0:
        return None
    return round(100.0 * (closes[-1] / closes[-sessions - 1] - 1.0), 2)


def below_ema(closes, span=200):
    if not closes or len(closes) < span:
        return None
    e = ema(closes, span)[-1]
    return None if e is None else closes[-1] < e


def build_document(*, generated_at: dt.datetime, data_asof: str | None, universe_label: str,
                   regime: dict, stocks: list[dict], mf_navs: list[dict], news: list[dict],
                   sources: dict, market_open, synthetic: bool, top_n: int = DEFAULTS["top_n"],
                   hold_rank: int = DEFAULTS["hold_rank"], min_universe: int = MIN_UNIVERSE,
                   source_label: str = "nse_mcp_bhavcopy") -> dict:
    """stocks: [{symbol, closes|None, fundamentals, is_financial, red_flags:[item],
                 extra_missing:[str], extra_reasons:[str], flags:[str], asof}]"""
    weights = dict(DEFAULTS["weights"])
    model_in = []
    for s in stocks:
        rf = s.get("red_flags") or []
        news_in = {"feed_available": sources.get("red_flags_digest", {}).get("status") in ("ok", "stale"),
                   "events": [{"type": r["type"]} for r in rf]}
        model_in.append({"symbol": s["symbol"], "fundamentals": s.get("fundamentals") or {},
                         "closes": None if s.get("extra_missing") else s.get("closes"),
                         "news": news_in, "is_financial": bool(s.get("is_financial"))})
    ranked = rank_universe(model_in, regime=regime, weights=weights,
                           cfg={"top_n": top_n, "hold_rank": hold_rank})
    by = {s["symbol"]: s for s in stocks}
    eligible = sum(1 for r in ranked if r["rank"] is not None)
    rows = []
    for r in ranked:
        s = by[r["symbol"]]
        if s.get("extra_missing"):
            r["missing"] = [m for m in r["missing"] if not m.startswith("price_history")]
            r["missing"] += s["extra_missing"]
            r["reasons"] += s.get("extra_reasons") or []
            r["decision"], r["rank"], r["score"] = "INSUFFICIENT_DATA", None, None
        r["flags"] += s.get("flags") or []
        if r["decision"] == "BUY" and eligible < min_universe:
            r["decision"] = "HOLD"
            r["reasons"].append(f"UNIVERSE_TOO_SMALL_{eligible}_LT_{min_universe}")
        closes = None if s.get("extra_missing") else s.get("closes")
        r["triage_inputs"] = {"rank": r["rank"], "below_200dma": below_ema(closes),
                              "return_12m_pct": return_pct(closes),
                              "red_flags": sorted({x["type"] for x in s.get("red_flags") or []})}
        r["real_trading_authorized"] = False
        r["source"] = source_label
        r["asof"] = s.get("asof") or data_asof
        rows.append(r)
    regime_out = {"index": "NIFTY 50", "state": regime.get("state", "UNKNOWN"),
                  "close": regime.get("close"), "ema200": regime.get("ema200"),
                  "source": regime.get("source"), "asof": regime.get("asof")}
    return {
        "schema_version": SCHEMA_VERSION,
        "model": {"name": "50Q/50M rank", "weights": weights, "top_n": top_n, "hold_rank": hold_rank,
                  "universe": universe_label, "eligible_count": eligible,
                  "min_universe_for_buy": min_universe},
        "generated_at_ist": generated_at.astimezone(IST).isoformat(timespec="seconds"),
        "data_asof": data_asof,
        "synthetic": bool(synthetic),
        "regime": regime_out,
        "watchlist": rows,
        "mf_navs": [{k: n[k] for k in ("scheme_code", "scheme_name", "nav", "nav_date", "source", "stale")}
                    for n in mf_navs],
        "news": news,
        "pipeline_status": {"market_open": market_open, "sources": sources},
        "disclaimer": DISCLAIMER,
    }
