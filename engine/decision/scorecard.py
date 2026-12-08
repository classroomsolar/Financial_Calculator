"""Expert stock-call scorecard (D18, D24; TipRanks idea, AD17).

Each resolved, directional call from the newspapers is priced at the OPEN of the first NSE session on or
after its edition date (the paper is read before the 09:15 open, D24), using the split/bonus-adjusted
store series. It resolves at the first close at or beyond its stated target or stop-loss, else at the
close of the `expiry_trading_days`-th session (default 30). Benchmark: the Nifty 500 index from the same
store (a PRICE index: dividends ignored, VERIFY).

  excess = direction x (stock return - Nifty 500 return) - cost_pct      (0.22%, D18)
  hit    = excess > 0
  shrunk hit rate = (hits + a) / (resolved + a + b)   with Beta(a, b) = Beta(10, 10)
  eligible for rank weight = resolved >= 30 AND mean excess > 0 AND shrunk hit rate > 50%

A repeat of the same source's same-direction call on a stock while an earlier one is still open is
counted once. Calls on an unresolved company, or HOLD/OTHER calls, are shown but never scored.
Until a source is eligible its calls move no rank (D18); views never create a BUY (D19).
"""
from __future__ import annotations

import statistics


def _sessions_after(calendar: list[str], day: str) -> list[str]:
    return [d for d in calendar if d >= day]


def price_call(call: dict, bars_adj: list[dict], index_bars: list[dict], calendar: list[str], asof: str,
               expiry: int) -> dict:
    """-> {"state": OPEN|RESOLVED|UNPRICED, entry/exit dates, excess_pct (RESOLVED), reason}."""
    by = {b["date"]: b for b in bars_adj if b["date"] <= asof}
    ib = {b["date"]: b for b in index_bars if b["date"] <= asof}
    sess = [d for d in _sessions_after(calendar, call["edition_date"]) if d <= asof]
    if not sess:
        return {"state": "OPEN", "reason": "next open not reached yet"}
    entry_day = next((d for d in sess if by.get(d) and by[d].get("open")), None)
    if entry_day is None or not (ib.get(entry_day) and ib[entry_day].get("open")):
        return {"state": "UNPRICED", "reason": "no open price for the stock or the Nifty 500 on the entry day"}
    e, ie = by[entry_day]["open"], ib[entry_day]["open"]
    after = [d for d in sess if d >= entry_day]
    sign = call["direction"]
    # printed target / stop are rupees at the time of the call: scale them like the entry bar (split/bonus later)
    f0 = by[entry_day].get("adj_factor") or 1.0
    tgt = call["target"] * f0 if call.get("target") else None
    stp = call["stop_loss"] * f0 if call.get("stop_loss") else None
    exit_day = None
    for i, d in enumerate(after, start=1):
        c = (by.get(d) or {}).get("close")
        if c is not None:
            if tgt and ((sign > 0 and c >= tgt) or (sign < 0 and c <= tgt)):
                exit_day = d
            elif stp and ((sign > 0 and c <= stp) or (sign < 0 and c >= stp)):
                exit_day = d
        if exit_day is None and i >= expiry:
            exit_day = d
        if exit_day:
            break
    if exit_day is None:
        return {"state": "OPEN", "entry_date": entry_day, "reason": f"{len(after)} of {expiry} sessions"}
    xd = exit_day
    while xd and not ((by.get(xd) or {}).get("close") and (ib.get(xd) or {}).get("close")):
        prev = [d for d in after if d < xd]
        xd = prev[-1] if prev else None
    if not xd:
        return {"state": "UNPRICED", "reason": "no close for the stock or the Nifty 500 on the exit day"}
    r = by[xd]["close"] / e - 1.0
    ri = ib[xd]["close"] / ie - 1.0
    return {"state": "RESOLVED", "entry_date": entry_day, "exit_date": xd, "stock_return_pct": 100 * r,
            "index_return_pct": 100 * ri, "raw_excess_pct": 100 * sign * (r - ri)}


def build(calls: list[dict], *, bars_adj, index_bars: list[dict], calendar: list[str], asof: str, cfg: dict) -> dict:
    """calls: newsfeed.calls_from(...). bars_adj(symbol) -> adjusted bars. -> {"rows", "active", "rules"}."""
    expiry = int(cfg.get("expiry_trading_days", 30))
    cost = float(cfg.get("cost_pct", 0.22))
    a, b = float(cfg.get("prior_alpha", 10)), float(cfg.get("prior_beta", 10))
    need = int(cfg.get("min_resolved_calls", 30))
    per, active, open_key = {}, [], {}
    for c in sorted(calls, key=lambda c: (c["edition_date"], c["id"])):
        s = per.setdefault(c["source_id"], {"source_id": c["source_id"], "expert": c.get("expert"),
                                            "firm": c.get("firm"), "calls_total": 0, "excess": [], "hits": 0,
                                            "first": c["edition_date"], "unscored": 0})
        s["calls_total"] += 1
        if not c.get("symbol") or not c.get("direction"):
            s["unscored"] += 1
            continue
        key = (c["source_id"], c["symbol"], c["direction"])
        prev = open_key.get(key)
        if prev and (prev["state"] == "OPEN" or (prev.get("exit_date") and prev["exit_date"] >= c["edition_date"])):
            s["calls_total"] -= 1                        # repeat of a call still open: counted once
            continue
        res = price_call(c, bars_adj(c["symbol"]), index_bars, calendar, asof, expiry)
        open_key[key] = res
        if res["state"] == "RESOLVED":
            ex = res["raw_excess_pct"] - cost
            s["excess"].append(ex)
            s["hits"] += 1 if ex > 0 else 0
        elif res["state"] == "OPEN":
            active.append({**c, "entry_date": res.get("entry_date")})
    rows = []
    for s in per.values():
        n = len(s["excess"])
        raw = round(100 * s["hits"] / n, 2) if n else None
        shrunk = round(100 * (s["hits"] + a) / (n + a + b), 2)
        avg = round(statistics.fmean(s["excess"]), 3) if n else None
        reasons = []
        if n < need:
            reasons.append(f"fewer than {need} resolved calls ({n})")
        if avg is None or avg <= 0:
            reasons.append(f"average excess return after {cost}% costs not positive")
        if shrunk <= 50:
            reasons.append("shrunk hit rate not above 50%")
        eligible = not reasons
        rows.append({"source_id": s["source_id"], "expert": s["expert"], "firm": s["firm"],
                     "calls_total": s["calls_total"], "calls_resolved": n, "hits": s["hits"],
                     "hit_rate_raw_pct": raw, "hit_rate_shrunk_pct": shrunk, "avg_excess_return_pct": avg,
                     "eligible_for_weight": eligible,
                     "reason": ("eligible: 30+ resolved, positive excess after costs, shrunk hit rate above 50%"
                                if eligible else "no rank weight: " + "; ".join(reasons)),
                     "window": f"calls since {s['first']}"})
    rows.sort(key=lambda r: (not r["eligible_for_weight"], -r["calls_resolved"], r["source_id"]))
    rules = {"min_resolved_calls": need, "cost_pct": cost, "prior": cfg.get("prior", "Beta(10,10)"),
             "max_rank_move": int(cfg.get("max_rank_move", 5)), "eligible_rank_band": list(cfg.get("eligible_rank_band", [1, 60])),
             "expiry_trading_days": expiry, "benchmark": cfg.get("benchmark_index", "Nifty 500"),
             "pricing": "open of the first NSE session on/after the edition date (D24)"}
    return {"rows": rows, "active": active, "rules": rules}


def rank_tilts(scorecard: dict, ranks: dict[str, int | None], cfg: dict) -> dict[str, int]:
    """D18: {symbol: places moved up (+) or down (-)} from OPEN calls of ELIGIBLE sources, only for stocks
    ranked inside the band, capped at +/- max_rank_move. Empty until a source qualifies."""
    eligible = {r["source_id"] for r in scorecard["rows"] if r["eligible_for_weight"]}
    lo, hi = cfg.get("eligible_rank_band", [1, 60])
    cap = int(cfg.get("max_rank_move", 5))
    net = {}
    for c in scorecard["active"]:
        if c["source_id"] in eligible and c.get("symbol"):
            net[c["symbol"]] = net.get(c["symbol"], 0) + c["direction"]
    out = {}
    for sym, v in net.items():
        r = ranks.get(sym)
        if r is not None and lo <= r <= hi and v:
            out[sym] = cap if v > 0 else -cap
    return out
