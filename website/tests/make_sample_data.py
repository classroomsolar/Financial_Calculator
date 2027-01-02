"""Builds the SAMPLE files the website shows for any section the real latest.json does not have.

Usage (from the repo root):  python website/tests/make_sample_data.py

Writes:
  website/data/sample_latest_2_1.json        SAMPLE DATA - not real (fictional SMPL_* companies)
  website/data/sample_holdings_SYNTHETIC.csv SYNTHETIC holdings for the "load sample files" button
  website/data/sample_profile_SYNTHETIC.json SYNTHETIC planner profile (rates are EXAMPLE ONLY)

Since Step 3 the engine writes latest.json 2.1 itself; the SAMPLE file stays as the fallback for
missing sections, the "Sample only" preview and the browser tests. It uses the engine's own codes
(reasons, flags, rules, quality-list fields, call_text) so the site is tested on what the engine writes.
Everything here is invented for layout and test purposes except `tax_constants`, which is
copied (resolved for one date) from engine/config/costs_tax.json by `tax_constants_for()`.
engine/tests/test_website_v4.py re-runs that function to make sure the copy never drifts.
Today's list (audit batch 5): the SAMPLE todays_list, stock_news and experts_themes are built by the ENGINE'S OWN
functions (engine/decision/todays_list.py) from the sample document, so the sample always has the exact shape,
rules and codes the engine writes - nothing about the list is typed here except the fictional news items.
Stdlib only. Deterministic (fixed random seed), so re-running gives identical files.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# TR-1 (D125): the trim numbers come from the live model file, never typed here
_SR = json.loads((ROOT / "engine" / "config" / "model.json").read_text())["sell_rules"]
TRIM_ABOVE, TRIM_TO = _SR["trim_above_weight_pct"], _SR["trim_to_weight_pct"]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))
from decision import setup_grade  # noqa: E402  (DH-4, G167)
from decision import todays_list as tl  # noqa: E402

DATA = ROOT / "website" / "data"
COSTS = ROOT / "engine" / "config" / "costs_tax.json"

SAMPLE_LABEL = "SAMPLE DATA - not real"
ASOF = "2026-12-04"          # sample session date (a Friday)
GENERATED = "2026-12-07T07:42:00+05:30"
NEXT_OPEN = "2026-12-07"
SETTINGS_DAY = "2026-12-30"  # the sample reads the settings of this day: a later entry (a renewal by README.md 5.2 C) changes nothing in it
GUARD_DATES = {"as_of": "2026-12-11", "review_by": "2027-06-11"}   # of live_guard.json on that day (its dates are renewed in place)
CA_CHECKED_FROM = "2021-12-06"   # sample corporate-action window start (covers every sample buy date)
TRI_NOT_AVAILABLE = ("The NSE MCP endpoint has no Nifty 50 TRI; the engine needs the official Nifty 50 TRI file "
                     "(niftyindices) before it can compare the model with a Nifty 50 index fund after costs and tax.")

# Keys the website reads from latest.json tax_constants (Step 3: the engine writes the same block).
OPTIONAL_KEYS = ("nse_tick_size", "ltcg_grandfathering_acquired_before", "stt_equity_fund_redemption_rate", "brokerage_min_inr", "brokerage_max_inr")   # = latest21.OPTIONAL_TAX_KEYS
TAX_KEYS = {
    "trading_costs_equity_delivery_nse": [
        "brokerage_rate", "brokerage_min_inr", "brokerage_max_inr", "stt_buy_rate", "stt_sell_rate", "exchange_txn_rate", "sebi_fee_rate",
        "stamp_duty_buy_rate", "gst_rate", "dp_charge_per_scrip_sell_inr", "slippage_rate_assumption",
        "nse_tick_size"],
    "capital_gains_listed_equity_and_equity_mf": [
        "long_term_if_held_more_than_months", "stcg_rate", "ltcg_rate", "ltcg_annual_exemption_inr",
        "health_education_cess", "surcharge_cap_on_these_gains", "rebate_87a_applies_to_special_rate_gains",
        "loss_carry_forward_years", "ltcg_grandfathering_acquired_before"],
    "other_instruments": ["ppf_rate", "fd_tds_threshold_inr", "stt_equity_fund_redemption_rate"],
}
# G263: keys published with all their dated periods (= engine/decision/latest21.py DATED_TAX_KEYS, checked by a test)
DATED_TAX_KEYS = {"trading_costs_equity_delivery_nse": ["exchange_txn_rate", "ipft_contribution_rate"]}


def sample_costs() -> dict:
    """costs_tax.json as it stood on SETTINGS_DAY: every dated entry that starts later is left out (audit 1, P8-1)."""
    def cut(o):
        if isinstance(o, dict):
            return {k: cut(v) for k, v in o.items()}
        if isinstance(o, list):
            return [e for e in o if not (isinstance(e, dict) and str(e.get("effective_from") or "") > SETTINGS_DAY)]
        return o
    return cut(json.loads(COSTS.read_text(encoding="utf-8")))


def sample_guard_cfg() -> dict:
    from decision import live_quotes
    return {**live_quotes.load_cfg(), **GUARD_DATES}


def tax_constants_for(day: str, costs: dict | None = None, order_day: str | None = None) -> dict:
    """Resolve every website tax/cost key in force on `day` from costs_tax.json (no other source); nse_tick_size on
    order_day when given (same rule as engine/decision/latest21.py, DH-2b I2)."""
    costs = costs or json.loads(COSTS.read_text(encoding="utf-8"))
    values = {}
    for section, keys in TAX_KEYS.items():
        for key in keys:
            # same rule as engine/decision/latest21.py OPTIONAL_TAX_KEYS (DH-2b): an optional key the file lacks is left out
            kday = order_day if (order_day and key == "nse_tick_size") else day
            if key in OPTIONAL_KEYS and not any(e["effective_from"] <= kday for e in (costs.get(section) or {}).get(key) or []):
                continue      # optional: absent when the file has no entry in force on day (never the earliest)
            entries = sorted(costs[section][key], key=lambda e: e["effective_from"])
            chosen = [e for e in entries if e["effective_from"] <= kday] or entries[:1]
            e = chosen[-1]
            values[key] = {"value": e["value"], "effective_from": e["effective_from"],
                           "status": e.get("status"), "source": e.get("source")}
            # same rule as engine/decision/latest21.py (CODE-15 + batch O, O.4): an entry with an end date says so, and says when it has run
            # out - valid_until (the source's own end) or review_by (judgement date); expired = resolved_for after it,
            # the same test as costs_tax.rate_on. The value is still the last known one, never a guess; the website
            # blocks an expired value (wealth_core.js tcv -> null).
            for end_key in ("valid_until", "review_by"):
                if e.get(end_key):
                    values[key][end_key] = e[end_key]
            if kday != day:
                values[key]["resolved_for"] = kday
            ends = [e[k] for k in ("valid_until", "review_by") if e.get(k)]
            if ends:
                values[key]["expired"] = kday > min(ends)
    sm = costs.get("section_map_1961_to_2025", {})
    out = {"source_file": "engine/config/costs_tax.json", "reviewed_on": costs.get("_reviewed_on"),
           "resolved_for": day, "values": values,
           "section_map": {k: v for k, v in sm.items() if not k.startswith("_")},
           "section_map_status": sm.get("_status")}
    # G263: same rule as engine/decision/latest21.py dated_periods_for - every dated period copied from the file,
    # effective_to = the day before the next period (null for the last); no block when the file lacks any of the keys
    dated = {}
    for section, keys in DATED_TAX_KEYS.items():
        for key in keys:
            entries = sorted((costs.get(section) or {}).get(key) or [], key=lambda e: e["effective_from"])
            periods = []
            for i, e in enumerate(entries):
                nxt = entries[i + 1]["effective_from"] if i + 1 < len(entries) else None
                p = {"value": e["value"], "effective_from": e["effective_from"],
                     "effective_to": (dt.date.fromisoformat(nxt) - dt.timedelta(days=1)).isoformat() if nxt else None,
                     "status": e.get("status"), "source": e.get("source")}
                for end_key in ("valid_until", "review_by", "verified_until"):
                    if e.get(end_key):
                        p[end_key] = e[end_key]
                periods.append(p)
            dated[key] = periods
    if dated and all(dated.values()):
        out["dated_periods"] = dated
    return out


def weekdays_back(end: str, n: int) -> list[str]:
    d, out = dt.date.fromisoformat(end), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out[::-1]


# symbol, fictional name, sector, industry, rank, decision, close, 12m return %, below 200dma
STOCKS = [
    ("SMPL_ALPHA", "Sample Alpha Ltd (fictional)", "Information Technology", "IT - Software", 1, "BUY", 1840.0, 38.2, False),
    ("SMPL_BETA", "Sample Beta Ltd (fictional)", "Capital Goods", "Electrical Equipment", 2, "BUY", 612.5, 41.0, False),
    ("SMPL_GAMMA", "Sample Gamma Ltd (fictional)", "Healthcare", "Pharmaceuticals", 3, "BUY", 955.0, 33.4, False),
    ("SMPL_ARC", "Sample Arc Ltd (fictional)", "Automobile and Auto Components", "Auto Components", 5, "BUY", 410.2, 29.9, False),
    ("SMPL_ZETA", "Sample Zeta Ltd (fictional)", "Financial Services", "Private Sector Bank", 7, "BUY", 1222.0, 27.1, False),
    ("SMPL_DELTA", "Sample Delta Ltd (fictional)", "Consumer Durables", "Consumer Electronics", 9, "BUY", 328.0, 18.5, False),
    ("SMPL_BAY", "Sample Bay Ltd (fictional)", "Fast Moving Consumer Goods", "Packaged Foods", 11, "BUY", 2210.0, 22.6, False),
    ("SMPL_EPSILON", "Sample Epsilon Ltd (fictional)", "Power", "Power Generation", 12, "BUY", 188.4, 24.0, False),
    ("SMPL_COVE", "Sample Cove Ltd (fictional)", "Financial Services", "Non Banking Financial Company (NBFC)", 14, "BUY", 765.0, 19.8, False),
    ("SMPL_ETA", "Sample Eta Ltd (fictional)", "Metals & Mining", "Aluminium", 15, "BUY", 142.7, 21.3, False),
    ("SMPL_DUNE", "Sample Dune Ltd (fictional)", "Capital Goods", "Heavy Electrical Equipment", 17, "BUY", 3120.0, 17.6, False),
    ("SMPL_THETA", "Sample Theta Ltd (fictional)", "Oil Gas & Consumable Fuels", "Refineries & Marketing", 18, "HOLD", 455.0, 16.2, False),
    ("SMPL_ELM", "Sample Elm Ltd (fictional)", "Healthcare", "Hospital", 20, "BUY", 1490.0, 15.9, False),
    ("SMPL_IOTA", "Sample Iota Ltd (fictional)", "Information Technology", "IT - Services", 22, "HOLD", 702.0, 12.0, False),
    ("SMPL_KAPPA", "Sample Kappa Ltd (fictional)", "Fast Moving Consumer Goods", "Personal Care", 25, "HOLD", 2650.0, 10.4, False),
    ("SMPL_FERN", "Sample Fern Ltd (fictional)", "Chemicals", "Specialty Chemicals", 26, "HOLD", 540.0, 9.7, False),
    ("SMPL_LAMBDA", "Sample Lambda Ltd (fictional)", "Financial Services", "Life Insurance", 28, "HOLD", 615.0, 8.8, False),
    ("SMPL_MU", "Sample Mu Ltd (fictional)", "Construction", "Civil Construction", 31, "HOLD", 233.0, 6.1, False),
    ("SMPL_NU", "Sample Nu Ltd (fictional)", "Automobile and Auto Components", "Passenger Cars & Utility Vehicles", 34, "HOLD", 980.0, 4.9, True),
    ("SMPL_XI", "Sample Xi Ltd (fictional)", "Telecommunication", "Telecom - Cellular & Fixed line services", 38, "HOLD", 1460.0, 3.2, False),
    ("SMPL_OMICRON", "Sample Omicron Ltd (fictional)", "Realty", "Residential, Commercial Projects", 41, "AVOID", 512.0, 1.4, True),
    ("SMPL_PI", "Sample Pi Ltd (fictional)", "Textiles", "Garments & Apparels", 44, "AVOID", 96.5, -2.0, True),
    ("SMPL_RHO", "Sample Rho Ltd (fictional)", "Information Technology", "Software Products", 45, "AVOID", 830.0, -3.5, True),
    ("SMPL_SIGMA", "Sample Sigma Ltd (fictional)", "Financial Services", "Non Banking Financial Company (NBFC)", 47, "AVOID", 156.0, -21.0, True),
    ("SMPL_TAU", "Sample Tau Ltd (fictional)", "Metals & Mining", "Iron & Steel", 52, "AVOID", 118.0, -15.0, True),
    ("SMPL_UPSILON", "Sample Upsilon Ltd (fictional)", "Media Entertainment & Publication", "Media & Entertainment", 60, "AVOID", 74.0, -9.0, True),
    ("SMPL_PHI", "Sample Phi Ltd (fictional)", "Consumer Services", "Speciality Retail", 75, "AVOID", 1320.0, -12.5, True),
    ("SMPL_CHI", "Sample Chi Ltd (fictional)", "Capital Goods", "Industrial Products", None, "AVOID", 288.0, 7.0, False),
    ("SMPL_PSI", "Sample Psi Ltd (fictional)", "Financial Services", "Public Sector Bank", None, "INSUFFICIENT_DATA", 99.0, 11.0, False),
    ("SMPL_OMEGA", "Sample Omega Ltd (fictional)", "Diversified", "Diversified", None, "INSUFFICIENT_DATA", 640.0, -4.0, True),
]
FIN_INDUSTRIES = {"Private Sector Bank", "Public Sector Bank", "Non Banking Financial Company (NBFC)"}
QUALITY_SOURCE = "SAMPLE (fictional) membership of NSE Indices quality lists"
QUALITY_ASOF = "2026-11-28"
# Fictional quality-list memberships: (members, applicable). The engine's score = members / applicable.
QUALITY = {"SMPL_ALPHA": (["nifty500_quality50", "nifty200_quality30"], ["nifty500_quality50", "nifty200_quality30"]),
           "SMPL_BETA": (["nifty500_quality50"], ["nifty500_quality50", "midcap150_quality50"]),
           "SMPL_GAMMA": (["nifty500_quality50", "midcap150_quality50"], ["nifty500_quality50", "midcap150_quality50"]),
           "SMPL_ZETA": (["nifty500_quality50"], ["nifty500_quality50", "nifty200_quality30"]),
           "SMPL_BAY": (["nifty500_quality50", "nifty200_quality30"], ["nifty500_quality50", "nifty200_quality30"]),
           "SMPL_DUNE": (["smallcap250_quality50"], ["nifty500_quality50", "smallcap250_quality50"]),
           # BL-2 (D196): a stock in no quality list is not good enough; these two keep the SAMPLE Buy list at a few rows
           "SMPL_EPSILON": (["nifty200_quality30"], ["nifty500_quality50", "nifty200_quality30"]),
           "SMPL_COVE": (["nifty500_quality50"], ["nifty500_quality50", "midcap150_quality50"]),
           "SMPL_KAPPA": (["nifty500_quality50"], ["nifty500_quality50", "nifty200_quality30"])}
DEFAULT_APPLICABLE = ["nifty500_quality50", "midcap150_quality50"]


def price_series(rng: random.Random, last: float, ret_12m: float, n: int) -> list[float]:
    """Random walk that ends exactly at `last` and roughly matches the 12-month return."""
    drift = math.log(1 + ret_12m / 100) / 250
    xs, v = [], 0.0
    for _ in range(n):
        v += drift + rng.gauss(0, 0.014)
        xs.append(v)
    shift = math.log(last) - xs[-1]
    return [round(math.exp(x + shift), 2) for x in xs]


def build() -> dict:
    rng = random.Random(20261207)
    dates = weekdays_back(ASOF, 260)
    watch, closes = [], {}
    for sym, name, sector, industry, rank, decision, close, r12, below in STOCKS:
        series = price_series(rng, close, r12, len(dates))
        if sym == "SMPL_DELTA":            # a fall from a recent high, so the stop-loss example triggers
            peak = len(series) - 60
            series = [round(p * (1.0 if i < peak else max(0.78, 1 - (i - peak) * 0.004)), 2) for i, p in enumerate(series)]
            series[-1] = close
        closes[sym] = series
        ema = series[0]
        for p in series[1:]:
            ema = p * (2 / 201) + ema * (1 - 2 / 201)
        # Engine codes only (engine/scoring.py, engine/decision/pipeline.py, engine/decision/prices.py):
        # a plain BUY / HOLD / AVOID-by-rank row has no reason code.
        missing, reasons, flags = [], [], []
        if sym == "SMPL_PSI":
            missing, reasons = ["financial_type"], ["LENDER_TYPE_UNRESOLVED"]
        if sym == "SMPL_OMEGA":
            missing, reasons, flags = ["price_history_gaps"], ["PRICE_GAPS_IN_LOOKBACK"], ["PRICE_GAPS_12_OF_253"]
        if sym == "SMPL_CHI":      # dropped by the liquidity screen (D12): still listed, rank null, AVOID
            reasons, flags = ["LIQUIDITY_BOTTOM_10PCT"], ["LIQUIDITY_RANK_455"]
        if sym == "SMPL_SIGMA":
            flags = ["ADVERSE_EVENT:auditor_resignation"]
        if sym == "SMPL_PHI":
            flags = ["ADVERSE_EVENT:sebi_or_regulator_order"]
        if sym == "SMPL_THETA":    # top-20 rank, but an adverse event vetoes the BUY (HOLD)
            reasons, flags = ["NEWS_VETO_REVIEW_REQUIRED"], ["ADVERSE_EVENT:pledge_increase"]
        if sym == "SMPL_DUNE":     # an unadjusted demerger in the lookback: no BUY until reviewed
            decision, reasons, flags = "HOLD", ["DEMERGER_UNADJUSTED_REVIEW"], ["DEMERGER_UNADJUSTED_REVIEW 2026-10-08"]
        if sym == "SMPL_ELM":      # batch 6A.7: the latest bar is in series BE (trade-to-trade): no BUY
            decision, reasons, flags = "HOLD", ["SURVEILLANCE_SERIES"], ["SURVEILLANCE_SERIES BE"]
        if sym == "SMPL_BAY":      # a qualified expert source moved it up (D18)
            flags = ["SCORECARD_TILT_+5"]
        if sym == "SMPL_NU":
            reasons = ["BELOW_OWN_EMA200"] if rank is not None and rank <= 20 else []
        ranked = rank is not None
        q = None if not ranked else round(rng.uniform(-1.2, 1.8) if rank <= 20 else rng.uniform(-1.5, 0.9), 3)
        m = None if not ranked else round(rng.uniform(0.6, 2.2) if rank <= 20 else rng.uniform(-1.8, 0.7), 3)
        score = None if rank is None else round(100 - rank * 1.1, 2)
        prev = None if rank is None else max(1, rank + rng.choice([-6, -3, -1, 0, 1, 2, 4, 8]))
        if sym == "SMPL_GAMMA":
            prev = 24
        if sym == "SMPL_TAU":
            prev = 38
        members, applicable = QUALITY.get(sym, ([], DEFAULT_APPLICABLE))
        price = {"close": close, "ema200": round(ema, 2), "above_ema200": close > ema,
                 "mom_6m": None if m is None else round(m * 0.9, 4),
                 "mom_12m": None if m is None else round(m * 1.1, 4),
                 "vol_12m": round(rng.uniform(0.18, 0.42), 4)}
        if sym == "SMPL_CHI":      # the engine publishes liquidity-dropped rows with empty components
            components = {}
        elif decision == "INSUFFICIENT_DATA":   # excluded before scoring (engine/decision/pipeline.py _excluded)
            components = {}
        else:
            components = {"peer_group": "all", "quality_score": round(len(members) / len(applicable), 4),
                          "quality_members": members, "quality_applicable": applicable,
                          "quality_source": QUALITY_SOURCE, "quality_asof": QUALITY_ASOF, "price": price}
            if ranked:
                components.update(quality_z=q, momentum_z=m, rank_method="percentile")
        watch.append({
            "symbol": sym, "name": name, "sector": sector, "industry": industry,
            "rank": rank, "prev_rank": prev, "score": score, "decision": decision,
            "missing": missing, "reasons": reasons, "flags": flags,
            "components": components,
            "real_trading_authorized": False,
            "triage_inputs": {"rank": rank, "below_200dma": below, "return_12m_pct": r12,
                              "red_flags": ["auditor_resignation"] if sym == "SMPL_SIGMA" else []},
            "source": "SAMPLE (fictional)", "asof": ASOF,
            "fundamentals_source": None if decision == "INSUFFICIENT_DATA" else "SAMPLE (fictional)",
            "fundamentals_asof": None if decision == "INSUFFICIENT_DATA" else "2026-09-30",
            "corporate_actions_applied": [],
            # 2.1: every split/bonus in a window that covers the sample holdings' buy dates (one fictional split).
            "corporate_actions": {"checked_from": CA_CHECKED_FROM, "checked_to": ASOF,
                                  "events": [{"ex_date": "2026-05-15", "kind": "SPLIT", "factor": 0.2}] if sym == "SMPL_KAPPA" else []},
        })

    # Percentile ranks across the ranked rows (engine/scoring.py percentile_ranks: 0..1, ties share the
    # average rank). The SAMPLE ranks are hand-picked for layout, so these numbers only show the format.
    def pct(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        out, i = [0.0] * len(values), 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            r = (i + j) / 2 / max(1, len(values) - 1)
            for k in range(i, j + 1):
                out[order[k]] = round(r, 4)
            i = j + 1
        return out
    ranked_rows = [w for w in watch if w["rank"] is not None]
    qp = pct([w["components"]["quality_score"] for w in ranked_rows])
    mp = pct([w["components"]["momentum_z"] for w in ranked_rows])
    for w, a, b in zip(ranked_rows, qp, mp):
        w["components"].update(quality_pct=a, momentum_pct=b, composite=round(0.5 * a + 0.5 * b, 4))

    def ev(kind, text, source="SAMPLE engine", asof=ASOF):
        return {"kind": kind, "text": text, "source": source, "asof": asof}

    def act(sym, action, rule, reason, evidence, blocked=None):
        w = next(x for x in watch if x["symbol"] == sym)
        return {"symbol": sym, "name": w["name"], "action": action, "rule": rule, "reason": reason,
                "evidence": evidence, "rank": w["rank"], "prev_rank": w["prev_rank"],
                "sector": w["sector"], "industry": w["industry"],
                "signal_at": "close " + ASOF, "execute_at": "next open " + NEXT_OPEN,
                "blocked_by": blocked or [], "real_trading_authorized": False}

    actions = [
        act("SMPL_SIGMA", "SELL", "D22c", "Confirmed red flag: the statutory auditor resigned (exchange filing, reported by two papers).",
            [ev("OFFICIAL", "Exchange filing: auditor resignation (sample).", "SAMPLE official filing"),
             ev("NEWSPAPER", "FE p.7 and ET p.3 report the resignation (sample).", "SAMPLE FE/ET"),
             ev("RULE", "A confirmed red flag is a sell at the next open, whatever the rank.")]),
        act("SMPL_TAU", "SELL", "D22a", "Rank fell to 52, worse than the hold buffer of 40, at the weekly check.",
            [ev("RANK", "Rank 38 last week, 52 this week (sample)."),
             ev("PRICE", "Below its own 200-day EMA; 12-month return -15% (sample)."),
             ev("RULE", "Rank exits wait for LTCG only for ranks 41-50 within 30 days of 12 months; not this case.")]),
        act("SMPL_DELTA", "SELL", "D22b", "Close is more than 20% below the highest close since entry (trailing stop-loss).",
            [ev("PRICE", "Highest close since entry vs today's close (sample series)."),
             ev("RULE", "Stop-loss: 18% below entry or 20% below the highest close since entry; sell at the next open.")]),
        act("SMPL_ALPHA", "TRIM", "D22d", f"The position grew above {TRIM_ABOVE}% of the model portfolio; trim back to {TRIM_TO}%.",
            [ev("RULE", f"Trim when a holding is above {TRIM_ABOVE}% of the portfolio (sample weight 11.4%)."),
             ev("RANK", "Still rank 1: the trim is about risk, not a weaker view.")]),
        act("SMPL_GAMMA", "BUY", "D21", "Entered the top 20 (rank 3, up from 24); all gates pass; sector below the 25% cap.",
            [ev("RANK", "Rank 24 -> 3 (sample)."),
             ev("PRICE", "Above its own 200-day EMA (sample)."),
             ev("NEWSPAPER", "Mint p.9: a broker call to buy (shown for context; earns no rank weight yet).", "SAMPLE Mint"),
             ev("RULE", "Regime RISK_ON, data fresh, no red flag, sector Healthcare at 10% of the model portfolio.")]),
        act("SMPL_ZETA", "BUY", "D21", "Rank 7 with a free slot after today's sells; bank peer-group quality and momentum both strong.",
            [ev("RANK", "Rank 7 (sample); banks scored only against banks (D16)."),
             ev("SECTOR", "Financial Services would be 20% of the model portfolio, below the 25% cap.")]),
        act("SMPL_THETA", "WATCH", "D20", "Suspected red flag (one paper reports a rise in promoter pledge): no new buys until checked.",
            [ev("NEWSPAPER", "BS p.11: promoter pledge reportedly up (sample; one paper only).", "SAMPLE BS"),
             ev("RULE", "SUSPECTED blocks new buys; CONFIRMED needs an official item or two papers.")],
            blocked=["SUSPECTED_RED_FLAG"]),
        act("SMPL_IOTA", "WATCH", "DATA", "No close for SMPL_IOTA on " + ASOF + ": stop-loss and trim not checked today.",
            [ev("DATA", "Last stored close 2026-12-03 (sample).")]),
        act("SMPL_RHO", "WATCH", "D22f", "Rank 45 (worse than 40) but the holding turns long-term within 30 days: the rank exit waits for LTCG.",
            [ev("RANK", "Rank 45 (sample)."),
             ev("RULE", "Tax-aware delay applies only to rank exits ranked 41-50, never to stop-loss or red flags.")]),
    ]

    newspapers = {"date": NEXT_OPEN, "papers": [
        {"paper": "FE", "name": "Financial Express", "status": "READ", "pages_read": 24, "pages_total": 24, "uploaded_at_ist": "2026-12-07T06:58:00+05:30", "items_extracted": 41},
        {"paper": "ET", "name": "Economic Times", "status": "READ", "pages_read": 32, "pages_total": 32, "uploaded_at_ist": "2026-12-07T07:01:00+05:30", "items_extracted": 57},
        {"paper": "Mint", "name": "Mint", "status": "PARTIAL", "pages_read": 18, "pages_total": 20, "uploaded_at_ist": "2026-12-07T07:05:00+05:30", "items_extracted": 29, "note": "2 scanned pages unreadable (sample)"},
        {"paper": "BS", "name": "Business Standard", "status": "MISSING", "pages_read": 0, "pages_total": None, "uploaded_at_ist": None, "items_extracted": 0, "note": "not uploaded by 07:30 (sample)"},
    ]}

    views = [
        {"id": "v1", "paper": "Mint", "page": 9, "kind": "STOCK_CALL", "symbol": "SMPL_GAMMA", "resolved": True, "company_text": "Sample Gamma",
         "call": "BUY", "entry": 950.0, "target": 1100.0, "stop_loss": 880.0, "horizon": "3 months",
         "expert": "Sample Analyst A (fictional)", "firm": "Sample Securities (fictional)", "source_id": "s1",
         "summary": "Analyst sees steady export growth and new launches; suggests buying near current levels (sample, own words).", "tracked_from": "VWAP of " + NEXT_OPEN + ", the first session after publication"},
        {"id": "v2", "paper": "ET", "page": 14, "kind": "STOCK_CALL", "symbol": "SMPL_TAU", "resolved": True, "company_text": "Sample Tau",
         "call": "SELL", "entry": 118.0, "target": 100.0, "stop_loss": 126.0, "horizon": "1 month",
         "expert": "Sample Analyst B (fictional)", "firm": "Sample Broking (fictional)", "source_id": "s2",
         "summary": "Weak steel prices and rising debt; analyst prefers to exit on bounces (sample, own words).", "tracked_from": "VWAP of " + NEXT_OPEN + ", the first session after publication"},
        {"id": "v3", "paper": "FE", "page": 5, "kind": "STOCK_CALL", "symbol": None, "resolved": False, "company_text": "Fictional Widgets",
         "call": "BUY", "entry": None, "target": None, "stop_loss": None, "horizon": None,
         "expert": "Sample Analyst C (fictional)", "firm": None, "source_id": "s3",
         "summary": "Company name could not be matched to an NSE symbol; shown as unresolved, never guessed (sample).", "tracked_from": None},
        {"id": "v6", "paper": "ET", "page": 15, "kind": "STOCK_CALL", "symbol": "SMPL_PHI", "resolved": True, "company_text": "Sample Phi",
         "call": None, "call_text": "AVOID", "entry": None, "target": None, "stop_loss": None, "horizon": None,
         "expert": "Sample Analyst B (fictional)", "firm": "Sample Broking (fictional)", "source_id": "s2",
         "summary": "Analyst suggests staying away until the regulator's order is clear (sample, own words).", "tracked_from": "VWAP of " + NEXT_OPEN + ", the first session after publication"},
        {"id": "v7", "paper": "FE", "page": 6, "kind": "STOCK_CALL", "symbol": "SMPL_KAPPA", "resolved": True, "company_text": "Sample Kappa",
         "call": "ACCUMULATE", "call_text": "ADD", "entry": 2600.0, "target": 2950.0, "stop_loss": 2450.0, "horizon": "6 months",
         "expert": "Sample Analyst D (fictional)", "firm": "Sample Capital (fictional)", "source_id": "s4",
         "summary": "Analyst would add on dips; rural demand seen recovering (sample, own words).", "tracked_from": "VWAP of " + NEXT_OPEN + ", the first session after publication"},
        {"id": "v4", "paper": "ET", "page": 1, "kind": "MARKET_VIEW", "symbol": None, "resolved": True, "company_text": None,
         "call": None, "entry": None, "target": None, "stop_loss": None, "horizon": None, "expert": None, "firm": None, "source_id": None,
         "summary": "Foreign selling eased this week; domestic funds kept buying. Most strategists expect a range-bound market (sample, own words).", "tracked_from": None},
        {"id": "v5", "paper": "FE", "page": 2, "kind": "MACRO", "symbol": None, "resolved": True, "company_text": None,
         "call": None, "entry": None, "target": None, "stop_loss": None, "horizon": None, "expert": None, "firm": None, "source_id": None,
         "summary": "Sample macro item: the central bank policy meeting is due next week; papers expect no change (sample, own words).", "tracked_from": None},
    ]

    scorecard = [
        {"source_id": "s1", "expert": "Sample Analyst A (fictional)", "firm": "Sample Securities (fictional)", "calls_total": 15, "calls_resolved": 12, "hits": 9,
         "hit_rate_raw_pct": None, "hit_rate_shrunk_pct": None, "avg_excess_return_pct": 1.8,
         "eligible_for_weight": False, "reason": "Fewer than 30 resolved calls", "window": "calls since 2026-09-01 (sample)",
         "hit_rate_note": "too few calls (12 of 20)"},
        {"source_id": "s2", "expert": "Sample Analyst B (fictional)", "firm": "Sample Broking (fictional)", "calls_total": 40, "calls_resolved": 34, "hits": 21,
         "hit_rate_raw_pct": round(21 / 34 * 100, 2), "hit_rate_shrunk_pct": round((21 + 10) / (34 + 20) * 100, 2), "avg_excess_return_pct": 0.9,
         "eligible_for_weight": True, "reason": "30+ resolved, positive excess after 0.22% costs, shrunk hit rate above 50%", "window": "calls since 2026-06-01 (sample)"},
        {"source_id": "s4", "expert": "Sample Analyst D (fictional)", "firm": "Sample Capital (fictional)", "calls_total": 48, "calls_resolved": 41, "hits": 19,
         "hit_rate_raw_pct": round(19 / 41 * 100, 2), "hit_rate_shrunk_pct": round((19 + 10) / (41 + 20) * 100, 2), "avg_excess_return_pct": -0.6,
         "eligible_for_weight": False, "reason": "Average excess return is negative; shrunk hit rate below 50%", "window": "calls since 2026-06-01 (sample)"},
        {"source_id": "s3", "expert": "Sample Analyst C (fictional)", "firm": None, "calls_total": 9, "calls_resolved": 8, "hits": 3,
         "hit_rate_raw_pct": None, "hit_rate_shrunk_pct": None, "avg_excess_return_pct": -2.1,
         "eligible_for_weight": False, "reason": "Fewer than 30 resolved calls", "window": "calls since 2026-09-01 (sample)",
         "hit_rate_note": "too few calls (8 of 20)"},
    ]

    # G266 (G079 7.7): fictional 3 / 6 / 12-month TRI-relative means per source, null below 20 calls (scorecard.py rule)
    TRI_REL = {"s1": ((12, None), (8, None), (3, None)), "s2": ((30, 1.2), (22, 0.6), (9, None)),
               "s4": ((38, -0.8), (27, -1.1), (12, None)), "s3": ((8, None), (5, None), (2, None))}
    for row in scorecard:
        row["tri_relative"] = {lab: ({"calls": n, "mean_excess_vs_tri_pct": v} if v is not None else
                                     {"calls": n, "mean_excess_vs_tri_pct": None, "note": f"too few calls ({n} of 20)"})
                               for lab, (n, v) in zip(("3m", "6m", "12m"), TRI_REL[row["source_id"]])}

    # D25 needs the official Nifty 50 TRI file (not on the NSE MCP endpoint): no SAMPLE result is shown as if real.
    performance = {"status": "NOT_AVAILABLE", "reason": TRI_NOT_AVAILABLE, "asof": None}
    performance["paper_clock"] = sample_paper_clock(dates)     # G178 (SW-3a)

    return {
        "schema_version": "2.1",
        "sample": True, "sample_label": SAMPLE_LABEL, "synthetic": True,
        "model": {"name": "50Q/50M rank (accepted 6 Dec 2026)", "weights": {"quality": 0.5, "momentum": 0.5, "low_vol": 0.0, "news": 0.0},
                  "top_n": 20, "hold_rank": 40, "min_universe_for_buy": 100, "universe": "SAMPLE: a 30-row extract of a fictional Nifty 500 universe",
                  "ema_span": 200, "quality_source": "nse_quality_lists", "rank_method": "percentile",
                  "financials_model": True, "min_peer_group": 5, "ranked_count": 452},
        "generated_at_ist": GENERATED, "data_asof": ASOF,
        "paused": False, "paused_reason": None,
        "freshness": {"expected_session": ASOF, "data_asof": ASOF, "is_stale": False, "stale_reasons": [],
                      "no_new_buys": False, "no_new_buys_reasons": []},
        "regime": {"state": "RISK_ON", "close": 10000.0, "ema200": 9500.0, "index": "Nifty 50", "source": "SAMPLE (fictional numbers)", "asof": ASOF, "sessions": 491},
        "market_outlook": {"stance": "NEUTRAL", "summary": "Papers mostly expect a range-bound week: foreign selling eased, domestic flows steady, policy meeting ahead (sample, own words).",
                           "drivers": ["foreign flows", "policy meeting", "quarterly results season over"], "papers": ["ET", "FE", "Mint"]},
        "market_outlook_reason": None,     # a reason is written only when market_outlook is null (always-present key, WEB-05)
        "sector_views": [
            {"sector": "Information Technology", "view": "POSITIVE", "summary": "Deal wins and a weaker rupee seen helping exporters (sample).", "papers": ["ET", "Mint"], "expires_after_sessions": 60,
             "edition_date": NEXT_OPEN, "source_ref": "ET " + NEXT_OPEN + " p.9"},
            {"sector": "Metals & Mining", "view": "NEGATIVE", "summary": "Global steel prices soft; margins under pressure (sample).", "papers": ["FE"], "expires_after_sessions": 60,
             "edition_date": NEXT_OPEN, "source_ref": "FE " + NEXT_OPEN + " p.4"},
            {"sector": "Financial Services", "view": "NEUTRAL", "summary": "Credit growth steady; unsecured lending still watched (sample).", "papers": ["ET", "FE", "Mint"], "expires_after_sessions": 60,
             "edition_date": "2026-12-04", "source_ref": "Mint 2026-12-04 p.2"},
        ],
        "red_flags": [   # contract C3 shape (Step 2D red_flags.json rows)
            {"symbol": "SMPL_SIGMA", "type": "auditor_resignation", "level": "CONFIRMED", "hard_event": True,
             "reasons": ["official filing", "two papers"], "summary": "Statutory auditor resigned (sample).",
             "evidence": [
                 {"source_kind": "official", "source": "Exchange filing (sample)", "title": "Resignation of statutory auditor (sample)",
                  "published_ist": ASOF + "T18:05:00+05:30", "hard": True},
                 {"source_kind": "newspaper", "source": "Financial Express", "paper": "FE", "page": 7, "edition_date": NEXT_OPEN,
                  "source_ref": "FE " + NEXT_OPEN + " p.7"},
                 {"source_kind": "newspaper", "source": "Economic Times", "paper": "ET", "page": 3, "edition_date": NEXT_OPEN,
                  "source_ref": "ET " + NEXT_OPEN + " p.3"}],
             "source_ref": ["FE " + NEXT_OPEN + " p.7", "ET " + NEXT_OPEN + " p.3"],
             "source": "Exchange filing (sample)", "published_ist": ASOF + "T18:05:00+05:30",
             "effect": "SELL at the next open (D20, D22c)"},
            # CONFIRMED on a stock the model portfolio does not hold (no SELL action) and the SAMPLE holdings
            # do not contain: the site shows "Avoid new buys; if you hold it: sell at the next open (D22c)".
            {"symbol": "SMPL_PHI", "type": "sebi_or_regulator_order", "level": "CONFIRMED", "hard_event": True,
             "reasons": ["official item: regulator interim order (sample)"], "summary": "Regulator interim order against the company (sample).",
             "evidence": [{"source_kind": "official", "source": "Regulator press release (sample)",
                           "title": "Interim order in the matter of Sample Phi Ltd (sample)",
                           "published_ist": ASOF + "T19:30:00+05:30", "hard": True}],
             "source": "Regulator press release (sample)", "published_ist": ASOF + "T19:30:00+05:30",
             "effect": "SELL at the next open (D20, D22c)"},
            {"symbol": "SMPL_THETA", "type": "pledge_increase", "level": "SUSPECTED", "hard_event": False,
             "reasons": ["one paper only"], "summary": "One paper reports a rise in promoter pledge (sample).",
             "evidence": [{"source_kind": "newspaper", "source": "Business Standard", "paper": "BS", "page": 11,
                           "edition_date": NEXT_OPEN, "source_ref": "BS " + NEXT_OPEN + " p.11"}],
             "source_ref": ["BS " + NEXT_OPEN + " p.11"], "link": None,
             "effect": "No new buys until confirmed or cleared (D20)"},
        ],
        "actions": actions,
        "algo": algo_sample(),
        "newspapers": newspapers,
        "newspaper_views": views,
        "scorecard": scorecard,
        "scorecard_rules": {"min_resolved_calls": 30, "min_calls_to_show": 20, "cost_pct": 0.22, "prior": "Beta(10,10)", "max_rank_move": 5, "eligible_rank_band": [1, 60], "expiry_trading_days": 30,
                            # G266 (G079 7.7): the shape engine/decision/scorecard.py writes; SAMPLE text, fictional TRI date
                            "tri_relative": {"horizons_sessions": {"3m": 63, "6m": 126, "12m": 252}, "min_calls": 20,
                                             "benchmark": "NIFTY 50 TRI (SAMPLE - fictional)", "tri_last_date": ASOF,
                                             "status": "ok", "reason": None,
                                             "basis": "SAMPLE: fixed horizons after the entry session, apart from the target / stop / 30-session resolution; display only, no rank weight"}},
        "performance": performance,
        "sell_rules": {"hold_rank": 40, "buy_top_n": 20, "stop_loss_from_entry_pct": 18, "stop_loss_from_high_pct": 20,
                       "trim_above_weight_pct": TRIM_ABOVE, "trim_to_weight_pct": TRIM_TO, "ltcg_delay_rank_band": [41, 50], "ltcg_delay_days": 30,
                       "positions": 20, "position_weight_pct": 5, "sector_cap_pct": 25, "source": "PROJECT_MASTER.md D21-D22",
                       "profit_review_goal_daily_pct": json.loads((ROOT / "engine" / "config" / "model.json").read_text())["profit_review"]["goal_daily_pct"],
                       "min_order_value_inr": json.loads((ROOT / "engine" / "config" / "model.json").read_text())["min_order_value_inr"]["value"]},
        "tax_constants": tax_constants_for(ASOF, sample_costs()),
        "watchlist": watch,
        "price_history": {"dates": dates, "closes": closes, "note": "SAMPLE random walks for fictional symbols"},
        "mf_navs": sample_mf_navs(),
        "news": [],
        "pipeline_status": {"expected_session": ASOF, "market_open": True, "sources": {
            "nse_mcp_prices": {"status": "ok", "error": None, "asof": ASOF},
            "newspaper_reader": {"status": "ok", "error": None, "asof": NEXT_OPEN},
            "red_flags_official": {"status": "ok", "error": None, "asof": ASOF},
            # D40: the sample close is a Friday (the week's last session), so its Monday-morning list is a weekly check
            "engine_mode": {"status": "ok", "error": None, "mode": "morning", "weekly_check": True}}},
        "disclaimer": SAMPLE_LABEL + ". Fictional companies and numbers for layout only. Research output only; no orders are placed.",
    }



def sample_paper_clock(dates: list) -> dict:
    """G178 (SW-3a): a SAMPLE performance.paper_clock block built by the ENGINE'S OWN builder (decision.paper_clock
    .build) on fictional index levels and a fictional model value over the sample's last 60 sessions, so Sample-only
    mode shows the clock table. Clearly labelled SAMPLE; the research variants stay MISSING (no store)."""
    import copy
    import tempfile
    from decision import paper_clock as pc
    cal = list(dates[-60:])
    cfg = copy.deepcopy(pc.load_config())
    cfg["start_not_before"] = cal[0]
    lv = {pc.N50_KEY: {}, pc.MOM_KEY: {}, pc.QUAL_KEY: {}}
    for i, d in enumerate(cal):
        lv[pc.N50_KEY][d] = 24000.0 * (1 + 0.0004 * i)
        lv[pc.MOM_KEY][d] = 38000.0 * (1 + 0.0006 * i)
        lv[pc.QUAL_KEY][d] = 30000.0 * (1 + 0.0003 * i)
    costs = sample_costs()
    kw = dict(calendar=cal, persist=True, costs=costs, bench_dir=None, events=[], config=cfg, levels=lv,
              level_notes={}, nav_at=lambda d: 1_000_000.0 * (1 + 0.0005 * cal.index(d)) if d in cal else None,
              now=dt.datetime.fromisoformat(GENERATED))
    with tempfile.TemporaryDirectory() as tmp:
        first = pc.build(ledger_dir=tmp, asof=cal[0], **kw)
        (Path(tmp) / pc.FILE).write_text(json.dumps(first["side"]), encoding="utf-8")
        pub = pc.build(ledger_dir=tmp, asof=cal[-1], **kw)["public"]
    pub["note"] = "SAMPLE (fictional levels and model value, not real) - " + (pub.get("note") or "")
    return pub

def news_sections(doc: dict) -> dict:
    """SAMPLE stock_news, experts_themes and todays_list, built with the engine's own functions (fictional items).
    Returns the three sections; the list is the engine's builder run on the sample document itself."""
    from decision import todays_list as tl
    sc = {r["source_id"]: r for r in doc["scorecard"]}
    rows = {w["symbol"]: w for w in doc["watchlist"]}
    names = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}

    def slot():
        return {"in_universe": True, "expert_calls": [], "company_news": [], "red_flags": [], "filings": [],
                "news_balance": {"POSITIVE": 0, "NEGATIVE": 0, "NEUTRAL": 0}}
    syms: dict = {}
    experts = []
    for v in doc["newspaper_views"]:
        if v["kind"] != "STOCK_CALL":
            continue
        rec = sc.get(v.get("source_id"))
        call = {"id": v["id"], "action": v.get("call_text") or v.get("call"), "call": v.get("call"), "expert": v.get("expert"),
                "firm": v.get("firm"), "source_id": v.get("source_id"), "target": v.get("target"), "stop_loss": v.get("stop_loss"),
                "paper": v["paper"], "paper_name": names[v["paper"]], "page": v["page"], "page_label": f"p.{v['page']}",
                "date": NEXT_OPEN, "summary": v["summary"],
                "scorecard": ({k: rec.get(k) for k in ("calls_total", "calls_resolved", "hit_rate_shrunk_pct",
                                                       "avg_excess_return_pct", "eligible_for_weight")} if rec else None)}
        w = rows.get(v.get("symbol")) or {}
        comp = w.get("components") or {}
        experts.append({**call, "symbol": v.get("symbol"), "resolved": v.get("resolved") and bool(v.get("symbol")),
                        "company_text": v.get("company_text"),
                        "engine": {"rank": w.get("rank"), "decision": w.get("decision"), "quality_pct": comp.get("quality_pct"),
                                   "momentum_pct": comp.get("momentum_pct"),
                                   "algo": [{"strategy": x["strategy"], "side": x["side"], "status": x["status"]}
                                            for x in doc["algo"]["signals"] if x["symbol"] == v.get("symbol")]}})
        if v.get("symbol"):
            syms.setdefault(v["symbol"], slot())["expert_calls"].append(call)
    news = [("SMPL_ALPHA", "ORDER_WIN", "POSITIVE", "N1 keep reader sentiment (ORDER_WIN, POSITIVE)", "ET", 11,
             "Sample company won a large export order, the paper reports (sample, own words)."),
            ("SMPL_ZETA", "RESULTS", "NEGATIVE", "N1 keep reader sentiment (RESULTS, NEGATIVE)", "FE", 8,
             "Sample company reported a fall in quarterly profit on higher input costs (sample, own words)."),
            ("SMPL_BETA", "MANAGEMENT_CHANGE", "NEUTRAL", "N2 MANAGEMENT_CHANGE is never positive by itself (MANAGEMENT_CHANGE, POSITIVE -> NEUTRAL)",
             "Mint", 4, "Sample company named a new finance head from inside the firm (sample, own words).")]
    for i, (sym, cat, pol, rule, paper, page, text) in enumerate(news, start=1):
        r = syms.setdefault(sym, slot())
        r["company_news"].append({"id": f"n{i}", "category": cat, "polarity": pol, "rule": rule, "paper": paper,
                                  "paper_name": names[paper], "page": page, "page_label": f"p.{page}", "date": NEXT_OPEN,
                                  "summary": text})
        r["news_balance"][pol] += 1
    for f in doc["red_flags"]:
        syms.setdefault(f["symbol"], slot())["red_flags"].append({"type": f["type"], "level": f["level"]})
    for r in syms.values():
        r["counts"] = {k: len(r[k]) for k in ("expert_calls", "company_news", "red_flags", "filings")}
    layer = {"asof": NEXT_OPEN, "sessions": [NEXT_OPEN], "symbols": syms, "unresolved": {"stock_calls": 1, "company_news": 0},
             "rules": {"red_flags": "D20 unchanged (SAMPLE)"},
             "note": SAMPLE_LABEL + ". Evidence only: no decision is made or changed here (D18, D19, D20)."}
    stock_news = tl.stock_news_section(layer, status="OK", mode="morning", edition=NEXT_OPEN)
    themes = [{"theme": "copper", "label": "Copper", "group": "metals", "direction": "BULLISH", "kind": "COMMODITY",
               "subject_text": "Copper prices (sample)", "paper": "Mint", "paper_name": "Mint", "page": 12, "page_label": "p.12",
               "date": NEXT_OPEN, "summary": "A sample view expects copper prices to stay firm on supply cuts (sample, own words).",
               "expert": None, "firm": None,
               "stocks": [{"symbol": "SMPL_EPSILON", "rank": 12, "match": "EXACT"}, {"symbol": "SMPL_PI", "rank": 44, "match": "NAME"}]},
              {"theme": "it_services", "label": "IT services exports", "group": "services", "direction": "BULLISH", "kind": "SECTOR",
               "subject_text": "IT services (sample)", "paper": "ET", "paper_name": "Economic Times", "page": 9, "page_label": "p.9",
               "date": NEXT_OPEN, "summary": "Deal wins and a weaker rupee seen helping exporters (sample, own words).",
               "expert": None, "firm": None,
               "stocks": [{"symbol": "SMPL_ALPHA", "rank": 1, "match": "EXACT"}, {"symbol": "SMPL_COVE", "rank": 14, "match": "EXACT"}]}]
    analysis = {"experts": experts, "themes": themes, "algo_status": "ok",
                "counts": {"expert_calls": len(experts), "expert_stocks": len({e["symbol"] for e in experts if e["symbol"]}),
                           "theme_mentions": len(themes), "themes": len(themes)},
                "note": SAMPLE_LABEL + ". Evidence only (D18, D19)."}
    experts_themes = tl.experts_themes_section(analysis, status="OK", mode="morning", edition=NEXT_OPEN, sessions=[NEXT_OPEN])
    src = doc["pipeline_status"]["sources"]
    status = tl.news_status(doc["newspapers"], {}, {"state": "MISSING"}, src.get("red_flags_official"))
    todays = tl.build({**doc, "stock_news": stock_news, "experts_themes": experts_themes}, mode="morning",
                      finished_ist=GENERATED, stock_news=stock_news,
                      themes_by_symbol=tl.theme_index(analysis), news=status, verdict=tl.load_verdict(),
                      sector_trends=sample_sector_trends(doc), order_data=sample_order_data(doc),
                      case_stats=sample_case_stats(doc), case_events=SAMPLE_EVENTS, case_sessions=SAMPLE_SESSIONS,
                      grade_config=setup_grade.load_config(), prev_doc=SAMPLE_PREVIOUS)
    sample_incomplete_grade(todays)              # DH-4 (G167): one INCOMPLETE example for the layout
    # batch B3 (L.2): the morning run's live-price guard; this SAMPLE list is published before the open (PRE_OPEN),
    # so the guard records NOT_APPLICABLE and asks for no quote (no live price is ever made up here)
    todays = tl.publish_guard({**doc, "stock_news": stock_news, "todays_list": todays}, cfg=sample_guard_cfg(),
                              checked_ist=GENERATED, fetch=None)
    todays["note"] = SAMPLE_LABEL + ". " + todays["note"]
    return {"stock_news": stock_news, "experts_themes": experts_themes, "todays_list": todays}


def _sample_bars(doc, sym) -> list[dict]:
    """SAMPLE daily bars from the sample price_history closes: made-up high / low 1.2% around each close (labelled
    SAMPLE; the sample has no store), so the engine's own functions can run on them."""
    ph = doc["price_history"]
    return [{"date": d, "high": round(c * 1.012, 2), "low": round(c * 0.988, 2), "close": c}
            for d, c in zip(ph["dates"], ph["closes"].get(sym) or []) if c is not None]


def sample_order_data(doc) -> dict:
    """DH-2b (G149, G150): SAMPLE lows_10 / atr14 / nse_tick for the buy-band rows, worked out by the ENGINE'S OWN
    functions (prices.lows_and_atr, prices.tick_basis, costs_tax.nse_tick_for) from the sample bars and the live
    costs_tax.json tick table. The order day is NEXT_OPEN; the tick basis is the sample's last November close."""
    import costs_tax
    from decision import prices
    top = doc["model"]["top_n"]
    table, info = costs_tax.nse_tick_table_on(NEXT_OPEN, sample_costs())
    cal = doc["price_history"]["dates"]
    out = {}
    for w in doc["watchlist"]:
        if not isinstance(w.get("rank"), int) or w["rank"] > top:
            continue
        bars = _sample_bars(doc, w["symbol"])
        r = prices.lows_and_atr(bars, ASOF)
        basis, why = prices.tick_basis(bars, cal, ASOF, NEXT_OPEN) if table else (None, info["reason"])
        if basis is None:
            r["skipped"]["nse_tick"] = why
        else:
            r["nse_tick"] = {"tick": costs_tax.nse_tick_for(basis[1], table), "basis_close": basis[1],
                             "basis_date": basis[0], "source": info["source"], "effective_from": info["effective_from"],
                             "for_month": NEXT_OPEN[:7]}
        out[w["symbol"]] = r
    return out


def sample_month_end(doc) -> dict:
    """G146 (DH-2b): SAMPLE month_end_closes for the list's BUY rows by the engine's own functions; the sample has
    only about a year of closes, so fewer than 60 months (the real store has 5 years)."""
    from decision import latest21, prices
    st = {"symbols": {}, "skipped": {}}
    for r in doc["todays_list"]["buy"]:
        s = prices.month_end_series(_sample_bars(doc, r["symbol"]), ASOF, latest21.MONTH_END_MONTHS)
        if s:
            st["symbols"][r["symbol"]] = s
        else:
            st["skipped"][r["symbol"]] = "PRICE_SOURCE_FAILED: no sample closes"
    blk = latest21.month_end_block(st, ASOF)
    blk["source"] = SAMPLE_LABEL + " - " + blk["source"]
    return blk


# DH-4 (G167): SAMPLE results / board-meeting record for case-against check 2 (made-up, labelled): one dated
# notice inside the next five sample sessions, so one row shows the results check weak.
SAMPLE_SESSIONS = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
SAMPLE_EVENTS = {"SMPL_ETA": [{"kind": "RESULTS", "date": "2026-12-09", "source": SAMPLE_LABEL + " (made-up notice)"}]}


# BL-2 (D195): the made-up Buy list of the trading day before (the list that was for Friday, this sample's signal close), so
# the SAMPLE page shows the New mark on the names that were not on it.
SAMPLE_PREVIOUS = {"todays_list": {"valid_from": ASOF, "signal_close": "2026-12-03", "status": "FINAL",
                                   "buy": [{"symbol": s} for s in ("SMPL_ALPHA", "SMPL_ZETA", "SMPL_TAU")],
                                   "previous_list": {"state": "FIRST_LIST"}}}


def sample_case_stats(doc) -> dict:
    """DH-4 (G167): SAMPLE price statistics for case-against checks 3 / 4 and the grade's trend check, worked out by
    the engine's own case_against.price_stats from the sample bars. The sample publishes about a year of closes and
    check 3 needs 250 sessions of history after the 50-day average, so 120 made-up flat sessions (the first sample
    close, labelled) are put before them for these statistics only."""
    from decision import case_against
    out = {}
    for w in doc["watchlist"]:
        bars = _sample_bars(doc, w["symbol"])
        if not bars:
            continue
        d0, pre = dt.date.fromisoformat(bars[0]["date"]), []
        while len(pre) < 120:
            d0 -= dt.timedelta(days=1)
            if d0.weekday() < 5:
                pre.append({"date": d0.isoformat(), "high": bars[0]["high"], "low": bars[0]["low"],
                            "close": bars[0]["close"]})
        out[w["symbol"]] = pre[::-1] + bars
    return case_against.price_stats(out, ASOF, source=SAMPLE_LABEL + " (sample closes + 120 made-up flat sessions)")


def sample_incomplete_grade(todays) -> None:
    """DH-4 (G167): the first BUY row with no sector trend shows how a list-wide sector outage looks - graded again by
    the engine's own setup_grade.grade with that outage (labelled SAMPLE); the list hash is worked out again."""
    for r in todays["buy"]:
        g = r.get("setup_grade") or {}
        if (g.get("checks") or {}).get("sector", {}).get("state") == "MISSING":
            chk = {k: v for k, v in g["checks"].items()}
            r["setup_grade"] = setup_grade.grade(r, {
                "trend": {"state": chk["trend"].get("trend_state"), "close": chk["trend"].get("close"),
                          "sma200": chk["trend"].get("sma200")} if chk["trend"]["state"] != "MISSING" else None,
                "case_against": {"applied": [setup_grade.CA_CODE[k] for k in setup_grade.CA_CODE
                                             if chk[k]["state"] == "WEAK"],
                                 "skipped": [{"code": setup_grade.CA_CODE[k], "reason": chk[k]["reason"]}
                                             for k in setup_grade.CA_CODE if chk[k]["state"] == "MISSING"]},
                "numbers": {k: {kk: chk[k][kk] for kk in ("pct", "p95", "cut") if kk in chk[k]}
                            for k in ("stretch", "volatility")},
                "outages": {"sector": SAMPLE_LABEL + ": shows how a list-wide sector-data outage looks"}})
            break
    todays["list_hash"] = tl.recompute_hash(todays)


def sample_sector_trends(doc) -> dict:
    """DH-3 (G166): SAMPLE sector trends for the layout - made-up index levels, labelled SAMPLE, run through the
    engine's own sector_trend.build so the shape is exactly what the engine writes. Sectors in name order take turns:
    FALLING (tag 'against'), UP, SHORT_HISTORY."""
    from decision import sector_trend as st_
    asof = doc["data_asof"]
    secs = sorted({w["sector"] for w in doc.get("watchlist") or [] if w.get("sector")})
    d0, days_ = dt.date.fromisoformat(asof), []
    while len(days_) < 70:
        if d0.weekday() < 5:
            days_.append(d0.isoformat())
        d0 -= dt.timedelta(days=1)
    days_ = days_[::-1]
    shapes = ([120.0] * 20 + [100.0] * 49 + [90.0], [80.0] * 20 + [100.0] * 49 + [110.0], [100.0] * 30)
    idx, rows = {}, {}
    for i, sec in enumerate(secs):
        name = f"SAMPLE {sec} index"
        closes = shapes[i % 3]
        idx[name] = [{"date": d, "close": c} for d, c in zip(days_[-len(closes):], closes)]
        rows[sec] = {"index": name, "basis": SAMPLE_LABEL}
    return st_.build(idx, {sec: [] for sec in secs}, {}, asof, {"map": rows},
                     source=SAMPLE_LABEL + " (made-up index levels)")


def algo_sample() -> dict:
    """SAMPLE latest.json `algo` (W5) for the layout: fictional SMPL_ symbols and made-up backtest figures, labelled.
    Rules come from engine/config/algo.json (engine/algo/live.rules_summary); nothing here is a real result."""
    import sys
    eng = Path(__file__).resolve().parents[2] / "engine"
    if str(eng) not in sys.path:
        sys.path.insert(0, str(eng))
    from algo import live as L
    cfg = json.loads((eng / "config" / "algo.json").read_text(encoding="utf-8"))
    active = {"ma_cross_20_50", "gap_up_hold", "trend_break", "gap_down_hold"}
    strategies = []
    for i, st in enumerate(cfg["strategies"]):
        buy = st["side"] == "BUY"
        on = st["id"] in active
        if buy:
            stats = {"trades": 100 + 20 * i, "win_rate_pct": 40.0 + i, "avg_win_pct": 9.0, "avg_loss_pct": -5.0,
                     "profit_factor": 1.3 if on else 0.95, "expectancy_inr": 1200.0 if on else -150.0,
                     "expectancy_pct": 1.2 if on else -0.15, "trades_per_year": 25.0 + i, "exposure_pct": 60.0,
                     "cagr_pct_pre_tax": 10.0 if on else -1.0, "cagr_pct_post_tax": 8.5 if on else -1.5,
                     "max_drawdown_pct_post_tax": -20.0 if on else -38.0, "tax_paid_inr": 50000.0 if on else 0.0,
                     "last_12m_return_pct": 5.0 if on else -3.0, "last_12m_without_interest_pct": 3.5 if on else -4.5,
                     "vs_benchmark": {"index": "Nifty 50 TRI", "kind": "TRI", "from": "2022-12-22", "to": ASOF,
                                      "strategy_return_pct": 40.0, "index_return_pct": 35.0, "excess_return_pct": 5.0},
                     "vs_nifty500_price": {"index": "Nifty 500", "kind": "PRICE", "from": "2024-10-07", "to": ASOF,
                                           "strategy_return_pct": 9.0, "index_return_pct": 5.0, "excess_return_pct": 4.0},
                     "excess_return_pct_post_tax": 2.5 if on else -1.0,
                     "excess_post_tax_source": "SAMPLE (fictional numbers)", "basis": dict(L.BASIS_VIEW_BUY)}
        else:
            few = st["id"] == "gap_down_hold"     # an exit strategy with too few events in the last 12 months
            stats = {"events": 800 + i, "mean_fwd_return_pct": 0.2, "mean_universe_pct": 0.8,
                     "mean_excess_pct": -0.6 if on else 0.1, "share_below_universe_pct": 55.0, "horizon_sessions": 20,
                     "last_12m_mean_excess_pct": -0.5 if on else 0.2, "last_12m_events": 41 if few else 300 + i,
                     "min_events": 60, "enough_events": True, "last_12m_enough_events": not few,
                     "basis": L.BASIS["exit"]}
        if buy:                               # RN-3 (G153): the backtest's losing-streak figures (fictional)
            stats = {**stats, "losing_streak": {"trades": stats["trades"], "losses": stats["trades"] // 2,
                                                "max_losing_streak": 9, "p95_losing_streak": 7, "draws": 1000,
                                                "seed": "SAMPLE", "method": "SAMPLE (fictional numbers)"}}
        research = bool(st.get("research"))
        reasons = [] if on else (["PROFIT_FACTOR_BELOW_1.2", "LAST_12M_NOT_POSITIVE"] if buy
                                 else ["NO_UNDERPERFORMANCE_AFTER_SIGNAL"])
        row = {"id": st["id"], "name": st["name"], "family": st["family"], "side": st["side"],
               "status": "ACTIVE" if on and not research else "INFORMATION_ONLY",
               "status_reasons": (["RESEARCH_SETTING"] + reasons) if research else reasons,
               "rules_summary": L.rules_summary(st), "stats": stats, "stats_vwap": stats, "research": research}
        if st["id"] == "ma_cross_20_50":     # RN-3 (G165): whole exit vs half at 1R, side by side (fictional)
            cmp_keys = ("trades", "profit_factor", "avg_r_multiple", "cagr_pct_post_tax", "max_drawdown_pct_post_tax",
                        "tax_paid_inr", "expectancy_inr", "win_rate_pct")
            row["scale_out_compare"] = {
                "setting": {k: cfg["research"]["scale_out_compare"][k] for k in ("at_r", "fraction", "trail")},
                "fill": "next_open",
                "whole_exit": {k: ({**stats, "avg_r_multiple": 0.45}).get(k) for k in cmp_keys},
                "half_at_1r": {"trades": stats["trades"], "profit_factor": 1.22, "avg_r_multiple": 0.31,
                               "cagr_pct_post_tax": 7.9, "max_drawdown_pct_post_tax": -17.5, "tax_paid_inr": 61000.0,
                               "expectancy_inr": 950.0, "win_rate_pct": 48.0},
                "half_at_1r_trades_scaled": 41, "basis": "SAMPLE (fictional numbers)",
                "effect": "research only (Jay, D126: not a core rule; the core keeps 'no fixed take-profit'); never "
                          "changes the strategy's status"}
        strategies.append(row)
    name = {s["id"]: s["name"] for s in cfg["strategies"]}
    src = "SAMPLE (fictional numbers) market-data store, split/bonus-adjusted close of " + ASOF
    ref = "engine/config/algo_stats.json strategies.{}.next_open (run SAMPLE)"

    def buy(sym, sid, close, stop, status, blocked, reasons, target=None, trailing=None):
        return {"symbol": sym, "strategy": sid, "strategy_name": name[sid], "side": "BUY", "status": status,
                "signal_at": ASOF, "reference_close": close, "entry_rule": "at next open", "entry_price": None,
                "reasons": reasons, "stats_ref": ref.format(sid), "source": src, "real_trading_authorized": False,
                "stop_loss": stop, "target": target, "trailing_rule": trailing, "risk_per_share": round(close - stop, 2),
                "risk_pct_of_close": round(100 * (close - stop) / close, 3),
                "sizing_rule": "quantity = floor(capital x risk % / risk_per_share), capped at max position weight; computed in your browser from your private profile",
                "regime_ok": True, "red_flag_block": any(b.startswith("RED_FLAG_") for b in blocked),
                "blocked_by": blocked, "actionable": status == "ACTIVE" and not blocked}

    def exit_(sym, sid, close, status, reasons):
        return {"symbol": sym, "strategy": sid, "strategy_name": name[sid], "side": "EXIT", "status": status,
                "signal_at": ASOF, "reference_close": close, "entry_rule": "at next open", "entry_price": None,
                "reasons": reasons, "stats_ref": ref.format(sid), "source": src, "real_trading_authorized": False,
                "stop_loss": None, "target": None, "trailing_rule": None, "risk_per_share": None, "risk_pct_of_close": None,
                "sizing_rule": None, "regime_ok": None, "red_flag_block": False, "blocked_by": [], "actionable": status == "ACTIVE"}
    signals = [
        buy("SMPL_ALPHA", "ma_cross_20_50", 1480.0, 1420.5, "ACTIVE", [], ["SMA20 1,452.10 crossed above SMA50 1,449.80 (sample)"],
            trailing="exit: 20-day SMA closes below the 50-day SMA (signal reversal) or the close hits the stop"),
        buy("SMPL_GAMMA", "gap_up_hold", 960.0, 905.0, "ACTIVE", [], ["gap up 4.6% (sample)", "not filled for 3 sessions (sample)"],
            trailing="trailing stop = highest close since entry - 3.0 x ATR(14); time exit after 20 sessions"),
        buy("SMPL_THETA", "gap_up_hold", 330.0, 312.0, "ACTIVE", ["RED_FLAG_SUSPECTED"], ["gap up 5.1% (sample)"],
            trailing="trailing stop = highest close since entry - 3.0 x ATR(14); time exit after 20 sessions"),
        buy("SMPL_BETA", "rsi2_pullback", 610.0, 571.0, "INFORMATION_ONLY", [], ["RSI(2) 6.1 below 10 (sample)"],
            trailing="time exit after 10 sessions; exit: close above the 5-day SMA, or 10 sessions, or the stop"),
        exit_("SMPL_DELTA", "trend_break", 328.0, "ACTIVE", ["close 328.00 fell below a falling 200-EMA 341.20 (sample)"]),
        exit_("SMPL_PSI", "low52_breakdown", 41.0, "INFORMATION_ONLY", ["close 41.00 below the 52-week low 42.10 (sample)"])
        | {"outside_screen": True},
    ]
    open_signals = [{"symbol": "SMPL_RHO", "strategy": "ma_cross_20_50", "side": "BUY", "state": "VALID", "since": "2026-11-27",
                     "signal_at": "2026-11-27", "entry_ref": 860.0, "entry_date": "2026-11-30", "stop_loss": 820.0,
                     "effective_stop": 820.0, "target": None, "last_close": 905.0, "last_date": ASOF, "sessions": 6,
                     "state_reason": "signal at the close; reference entry = next open", "red_flag_block": False, "blocked_by": []},
                    {"symbol": "SMPL_TAU", "strategy": "gap_up_hold", "side": "BUY", "state": "STOPPED", "since": "2026-12-03",
                     "signal_at": "2026-11-24", "entry_ref": 150.0, "entry_date": "2026-11-25", "stop_loss": 141.0,
                     "effective_stop": 141.0, "target": None, "last_close": 139.5, "last_date": "2026-12-03", "sessions": 7,
                     "state_reason": "close 139.50 at or below the initial stop 141.00 (sample)", "red_flag_block": False, "blocked_by": []}]
    return {"status": "OK", "reason": None, "asof": ASOF, "stats_run_date": ASOF,
            "stats_window": {"from": "2022-12-22", "to": ASOF},
            "stats_labels": ["SAMPLE: fictional backtest figures for the layout", "SURVIVORSHIP_BIASED (sample label)"],
            "stats_source": "engine/config/algo_stats.json (engine/algo/algo_backtest.py)",
            "sizing": {k: cfg["sizing"][k] for k in ("risk_per_trade_pct", "max_position_weight_pct", "rule")},
            "activation_rule": cfg["activation"]["rule"], "fill_variants": cfg["execution"]["fill_variants"],
            "strategies": strategies, "signals": signals, "open_signals": open_signals,
            "open_signals_source": "branch paper-ledger algo/open_signals.json (written by the evening run)",
            "counts": {"signals": len(signals), "buy": 4, "exit": 2, "actionable_buy": 2,
                       "active_strategies": len(active), "open_valid": 1},
            "exit_signals": [{"symbol": "SMPL_TAU", "strategy": "trend_break", "since": "2026-12-02"}],
            "exit_not_checked": [{"symbol": "SMPL_OMEGA", "reasons": ["PRICE_GAPS_IN_LOOKBACK"]}],
            "status_labels": dict(L.STATUS_LABELS),
            "subledgers": subledgers_sample(cfg),
            "subledgers_source": "branch paper-ledger algo/subledgers.json (written by the evening run; paper, model only)",
            "subledgers_status": {"status": "ok", "error": None},
            "streak_alarms": [{"code": "STRATEGY_STREAK", "level": "AMBER", "strategy": "rsi2_pullback",
                               "current_losing_streak": 8, "backtest_p95_losing_streak": 7,
                               "backtest_max_losing_streak": 9,
                               "text": "RSI(2) oversold in an uptrend (Connors): 8 losing paper trades in a row, above "
                                       "the backtest's normal (p95) streak of 7 - watch it; the strategy's status is "
                                       "unchanged (Jay decides). (sample)",
                               "effect": "watch only: never changes the strategy's status"}],
            "note": "SAMPLE. Research only (not proven): not part of Today's list. Signals use the close of " + ASOF
                    + ". The tool never places an order."}


def subledgers_sample(cfg: dict) -> list[dict]:
    """SAMPLE latest.json algo.subledgers (RN-3, G068 / G153): fictional paper sub-ledger summaries, one per BUY
    strategy; rsi2_pullback carries an AMBER losing streak (8 > p95 7), the research rows are not started yet."""
    from algo import subledger as SL
    out = []
    for i, st in enumerate(x for x in cfg["strategies"] if x["side"] == "BUY"):
        if st.get("research"):
            out.append({"strategy": st["id"], "status": "NOT_STARTED", "research": True,
                        "reason": "no paper sub-ledger yet: the first evening run after RN-3 starts it",
                        "backtest_p95_losing_streak": None, "backtest_max_losing_streak": None, "streak_level": None,
                        "basis": SL.BASIS})
            continue
        cur = 8 if st["id"] == "rsi2_pullback" else i % 3
        cash, openv = 600000.0 - 1000 * i, 410000.0 + 500 * i
        out.append({"strategy": st["id"], "status": "OK", "research": False, "reason": None, "started": "2026-12-18",
                    "last_asof": ASOF, "notional_inr": 1000000.0, "value_inr": round(cash + openv, 2),
                    "cash_inr": cash, "open_value_inr": openv, "return_pct": round(100 * ((cash + openv) / 1e6 - 1), 4),
                    "open_positions": 4, "pending_orders": 1,
                    "frozen_positions": [{"symbol": "SMPL_RHO", "code": "DATA_CHECK", "valued_at_close_of": "2026-12-01",
                                          "reason": "demerger ex-date 2026-12-02: NSE gives no ratio, so the price fall there "
                                                    "is not a loss (factor under review) (sample)"}] if i == 1 else [],
                     "closed_trades": 10 + i, "wins": 4, "losses": 6 + i,
                    "closed_net_inr": 5000.0 - 700 * i, "costs_inr": 2400.0, "cash_interest_inr": 310.0,
                    "skipped_no_cash": 0, "current_losing_streak": cur, "backtest_p95_losing_streak": 7,
                    "backtest_max_losing_streak": 9, "streak_level": "AMBER" if cur > 7 else "OK", "events": 40 + i,
                    "head_sha": "samp-le00-0000", "basis": SL.BASIS})
    return out


def holdings_csv() -> str:
    rows = [
        "type,id,name,quantity,avg_cost,buy_date",
        "STOCK,SMPL_ALPHA,Sample Alpha Ltd (fictional),120,1210,2025-05-12",
        "STOCK,SMPL_DELTA,Sample Delta Ltd (fictional),150,415,2026-07-01",
        "STOCK,SMPL_RHO,Sample Rho Ltd (fictional),60,872,2025-12-27",
        "STOCK,SMPL_SIGMA,Sample Sigma Ltd (fictional),400,200,2026-03-10",
        "STOCK,SMPL_TAU,Sample Tau Ltd (fictional),500,142,2025-01-15",
        "STOCK,SMPL_GAMMA,Sample Gamma Ltd (fictional),40,900,2026-10-20",
        "STOCK,SMPL_GAPS,Sample Gaps Ltd (fictional - not in the data),10,500,2026-02-02",
        "MF,120716,UTI Nifty 50 Index Fund - Direct Plan - Growth (SYNTHETIC units),400,150,2025-06-01",
        # RN-5: two fictional index funds (codes 9999xx are not AMFI codes) for the Planner's MF review card
        "MF,999901,Sample Momentum Fund (fictional),1000,10,2024-01-15",
        "MF,999902,Sample Quality Fund (fictional),800,12,2025-02-03",
        "MF,999903,Sample Active Flexi Cap Fund (fictional - not on the engine list),500,40,2024-07-01",
    ]
    return "\n".join(rows) + "\n"


def profile() -> dict:
    ex = "EXAMPLE ONLY - not a real quote; put your own bank/fund figure here"
    return {
        "_note": "SYNTHETIC example profile for the website's 'load sample files' button. Replace every value with your own; each rate needs its source and date.",
        "allocation": {"investable_cash": 1000000, "monthly_expenses": 50000, "emergency_months": 6, "emergency_fund_existing": 100000,
                       "short_term_need": {"amount": 200000, "months": 9}, "ppf_planned_this_fy": 150000, "ppf_contributed_this_fy": 50000,
                       "nps_planned_this_fy": 50000, "equity_split": {"index_pct": 70, "flexi_pct": 20, "satellite_pct": 10},
                       "gains_available_this_fy": "STCG", "tax_regime": "new"},
        "rates": {"FD": {"value": 7.0, "source": ex, "asof": "2026-12-01"},
                  "LIQUID": {"value": 6.5, "source": ex, "asof": "2026-12-01"},
                  "ARBITRAGE": {"value": 7.0, "source": ex, "asof": "2026-12-01"},
                  "PPF": {"value": 7.1, "source": ex + " (quarterly small-savings notification)", "asof": "2026-10-01"}},
        "tax": {"slabRatePct": 30, "ltcgExemptionRemaining": 125000, "ppfAnnualCap": 150000,
                "source": "EXAMPLE ONLY - your own slab and what remains of this FY's LTCG exemption", "asof": "2026-12-01",
                # RN-6 (G077): optional, for the Feb-Mar harvest preview (SYNTHETIC example figures)
                "surchargePct": 0,
                "realised_this_fy": {"stcg": 30000, "ltcg": 20000, "stcl": 0, "ltcl": 0,
                                     "_note": "SYNTHETIC example - your own gains and losses booked since 1 April, from your broker's tax P&L"},
                "carried_forward": {"stcl": 0, "ltcl": 0, "_note": "SYNTHETIC example - losses carried forward in your earlier returns"}},
        "broker": {"dp_charge_inr": None,
                   "_note": "Your own broker's DP charge per scrip per sell day, in rupees, from your broker's tariff page. Left empty here on purpose: the order ticket then says 'DP charge not set' and leaves it out (never guessed)."},
        "algo": {"capital_inr": 500000, "risk_per_trade_pct": 1.0, "max_position_weight_pct": 10.0,
                 "_note": "EXAMPLE ONLY - the rupee amount you assign to algo trades; the site sizes order tickets from it in this tab only"},
        # DH-5 (G152, G180; D119 (4)-(5)): optional; null = not set (the Portfolio check says so)
        "caps": {"max_stock_pct": None, "max_sector_pct": None,
                 "_note": "Optional: your own limits in % - max_stock_pct per stock, max_sector_pct per NSE sector (warnings on Today's Portfolio check; max_stock_pct also caps each risk-sized ticket). null = not set; 0 or text = invalid, said so."},
        "free_cash": None,
        "_free_cash_note": "Optional: \"free_cash\": {\"inr\": <the cash you have for new buys>, \"asof\": \"YYYY-MM-DD\"}. The BUY tickets together never pass it; without a date it is not used and the tickets show no quantity.",
    }


# RN-5 (G155, G071 page, G132): fictional index funds + the mf_review block, built by the ENGINE'S OWN functions
# (engine/research/fund_check.py through sources.mf_tracking.review_block) from SAMPLE series - never real numbers.
SAMPLE_MF = (("999901", "Sample Momentum NIFTY200 Momentum 30 Index Fund - Direct Plan - Growth (fictional)",
              "NIFTY200 Momentum 30", 12.3456, 0.00052, -0.62),
             ("999902", "Sample Quality NIFTY200 Quality 30 Index Fund - Direct Plan - Growth (fictional)",
              "NIFTY200 Quality 30", 13.2100, 0.00045, -0.48))


def sample_mf_navs() -> list:
    return [{"scheme_code": c, "scheme_name": n, "nav": nav, "nav_date": ASOF, "source": "SAMPLE (fictional)",
             "stale": False, "tracks": tr,
             "tracking_diff_1y": {"status": "OK", "pct": td, "fund_return_pct": None, "tri_return_pct": None,
                                  "from": "2025-12-04", "to": ASOF, "tri_file": "SAMPLE", "computed_on": ASOF,
                                  "stale": False, "reason": None, "note": "SAMPLE (fictional)", "source": "SAMPLE"}}
            for c, n, tr, nav, _g, td in SAMPLE_MF]


def sample_mf_review(doc: dict) -> dict:
    import hashlib
    import tempfile
    from research import fund_check
    from sources import mf_tracking
    rnd = random.Random(20261217)
    d0 = dt.date(2019, 1, 1)
    days = [(d0 + dt.timedelta(days=i)).isoformat() for i in range((dt.date.fromisoformat(ASOF) - d0).days + 1)]
    nifty, lvl = {}, 1000.0
    for i, d in enumerate(days):                          # a SAMPLE walk with two deep falls
        drift = -0.004 if 400 <= i < 460 or 1300 <= i < 1340 else 0.0006
        lvl *= 1 + drift + rnd.uniform(-0.004, 0.004)
        nifty[d] = round(lvl, 2)
    funds = {}
    for code, _n, tr, _nav, g, _td in SAMPLE_MF:
        start = "2021-03-01" if code == "999901" else "2023-06-01"
        idx = {d: round(v * (1 + g) ** i / 1.0006 ** i, 2) for i, (d, v) in enumerate(nifty.items())}
        navs = {d: round(v / 100 * 0.99995 ** i, 4) for i, (d, v) in enumerate(idx.items()) if d >= start}
        funds[code] = {"tracks": tr, "computed_on": ASOF, "status": "OK",
                       "fund_check": {"rolling_3y": fund_check.rolling_returns(navs, 3, idx),
                                      "rolling_5y": fund_check.rolling_returns(navs, 5, idx),
                                      "fall_capture": fund_check.fall_capture(navs, nifty, idx)}}
        # G266 (G231): a window the fund is too young for carries the engine's own PROXY (fund_check.proxy_rolling, the
        # same step as mf_tracking.fund_check_of), here with a fictional SAMPLE TER and source text
        for key, yrs in (("rolling_3y", 3), ("rolling_5y", 5)):
            if funds[code]["fund_check"][key].get("status") == f"NEW_FUND_LT_{yrs}Y":
                funds[code]["fund_check"][key]["proxy"] = fund_check.proxy_rolling(
                    idx, yrs, 0.35, "SAMPLE TER (fictional) - the engine reads costs_tax.json index_fund_tax_shadow.scheme_ter")
    tdoc = {"schema": mf_tracking.SCHEMA, "computed_at_ist": ASOF + "T11:13:00+05:30", "funds": funds}
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / ASOF
        snap.mkdir()
        data = ("Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(
            f"Sample {s[5:].title()} Ltd (fictional),X,{s},EQ,INE{9000 + i:04d}SMP0{i % 10}\n"
            for i, s in enumerate(["SMPL_ALPHA", "SMPL_BETA", "SMPL_GAMMA", "SMPL_ZETA", "SMPL_BAY"]))).encode()
        (snap / "q.csv").write_bytes(data)
        (snap / "manifest.json").write_text(json.dumps({"snapshot_date": ASOF, "lists": {"q": {
            "index": "NIFTY200 Quality 30", "file": "q.csv", "source_url": "SAMPLE (fictional list)",
            "sha256": hashlib.sha256(data).hexdigest()}}}), encoding="utf-8")
        # G229 (MB-1b): the engine passes the ranker's quality_lists.select_snapshot result; the SAMPLE passes its own
        # fictional snapshot as that result (status ok), so the card shows the date line and the member list
        sel = {"status": "ok", "dir": str(snap), "manifest": {"snapshot_date": ASOF}, "location": "config",
               "verified_on": ASOF, "unreviewed": False}
        blk = mf_tracking.review_block(doc["mf_navs"], tdoc, today=dt.date.fromisoformat(ASOF), snapshot=sel)
    blk["source"] = "SAMPLE (fictional series) - " + blk["source"]
    return blk


def sample_market_context(doc: dict) -> dict:
    """MG-2 (G114): SAMPLE market_context built by the ENGINE'S OWN builder (engine/sources/market_context.py) from the
    NSE MCP replies recorded by the MG-2 probe (engine/tests/fixtures/recorded_2026_12_18_mg2), every date moved back
    13 days onto this sample's calendar (data date 2026-12-17 -> the sample's 2026-12-04); labelled SAMPLE."""
    import re
    from sources import market_context as mc
    rec = ROOT / "engine" / "tests" / "fixtures" / "recorded_2026_12_18_mg2"

    def call(tool, args):
        body = json.loads((rec / f"mcp_{tool}.txt").read_text(encoding="utf-8").split("BODY ", 1)[1])
        text = re.sub(r"\d{4}-\d{2}-\d{2}", lambda m: (dt.date.fromisoformat(m.group(0))
                                                        - dt.timedelta(days=13)).isoformat(),
                      body["result"]["content"][0]["text"])
        return json.loads(text)
    blk = mc.build(call, signal_close=doc["data_asof"], checked_ist=GENERATED)
    blk["source"] = ("SAMPLE DATA - not real - " + blk["source"] + " (numbers copied from the reply recorded by the "
                     "MG-2 probe on 18 Dec 2026, dates moved to this sample's calendar)")
    return blk


def sw2_sections(doc: dict) -> dict:
    """SW-2 (B4-2) blocks, built by the ENGINE'S OWN functions from the sample document: peak_staircase over the
    sample price_history (G073; the sample has no dividend factors), switch_on from a SAMPLE evidence block with no
    paper clock (G070: NOT_MET, the planner default stays the factor index funds) and live_prices as the engine writes
    it for a list not published in market hours (G074: NOT_APPLICABLE, no prices). DH-2b: also month_end_closes
    (G146) for the list's BUY rows."""
    from decision import latest21, live_quotes, prices
    ph = doc["price_history"]
    st = {"symbols": {}, "skipped": {}}
    for sym, row in sorted(ph["closes"].items()):
        series = [(d, c) for d, c in zip(ph["dates"], row) if c is not None]
        if series:
            st["symbols"][sym] = {"from": series[0][0], "points": prices.staircase(series)}
    evidence = {"schema": "performance-evidence-1.0", "report": "SAMPLE report (not real)",
                "window": {"from": "2022-12-05", "to": ASOF},
                "switch_on_test1": {"status": "NOT_MET", "parts": {"beats_nifty50_tri": True, "beats_blend": False}}}
    lp, _ = live_quotes.live_prices(doc, sample_guard_cfg(), GENERATED)
    return {"peak_staircase": latest21.peak_staircase_block(st, ASOF),
            "switch_on": latest21.switch_on_block(evidence, None, ASOF), "live_prices": lp,
            "month_end_closes": sample_month_end(doc),         # DH-2b (G146), after the list
            "mf_review": sample_mf_review(doc),                # RN-5 (G155, G071 page, G132)
            "market_context": sample_market_context(doc)}      # MG-2 (G114): display only


def main() -> None:
    doc = build()
    doc.update(news_sections(doc))
    doc.update(sw2_sections(doc))
    (DATA / "sample_latest_2_1.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    (DATA / "sample_holdings_SYNTHETIC.csv").write_text(holdings_csv(), encoding="utf-8")
    (DATA / "sample_profile_SYNTHETIC.json").write_text(json.dumps(profile(), indent=1) + "\n", encoding="utf-8")
    print("wrote sample_latest_2_1.json, sample_holdings_SYNTHETIC.csv, sample_profile_SYNTHETIC.json")


if __name__ == "__main__":
    main()
