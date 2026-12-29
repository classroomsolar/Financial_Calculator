"""Expert stock-call scorecard (D18, Dec10; TipRanks idea, AD17).

Pricing (Jay's decision 10, 10 Dec 2026; ST7-3, G030): each resolved, directional call from the newspapers is
priced at the session VWAP of the FIRST NSE session that STARTS after the facts were published - the edition day
itself only if they were published before its 09:15 open, otherwise the next session (the first facts
leave before it since D215; those of a late paper after it, so T+1). No publication time -> the session after the edition date.
  VWAP = traded value / RAW volume x the bar's adj_factor (right also when a reviewed demerger factor scales the
         prices but not the volume, G044); volume 0 or no traded value -> the typical price (high + low + close) / 3,
         with a note
  index leg: the Nifty 500 has no VWAP, so its entry level is the same session's typical price (high + low + close) / 3
A call whose stated target or stop-loss is already passed at that entry price is NOT_SCORED, with the reason (audit
02-6): it would finish on day one and measure noise.
It resolves at the first close at or beyond its stated target or stop-loss, else at the close of the
`expiry_trading_days`-th session (default 30). Benchmark: the Nifty 500 index from the same store (a PRICE index:
dividends ignored, VERIFY).

  excess = direction x (stock return - Nifty 500 return) - cost_pct      (0.22%, D18)
  hit    = excess > 0
  shrunk hit rate = (hits + a) / (resolved + a + b)   with Beta(a, b) = Beta(10, 10)
  eligible for rank weight = resolved >= 30 AND mean excess > 0 AND shrunk hit rate > 50%
  shown (R9, G031): both hit rates are null with hit_rate_note "too few calls (n of 20)" while fewer than
  `min_calls_to_show` (20) calls are resolved - in the engine, so every reader of latest.json gets the gate
  rank tilt (D18 "at most +/-5", ST7-4, G037): each eligible source's open call moves the stock by
  direction x round_half_up(5 x min(1, (shrunk hit rate - 50) / 10)); summed over sources; capped at +/-5

A repeat of the same source's same-direction call on a stock while an earlier one is still open is
counted once. Calls on an unresolved company, or HOLD/OTHER calls, are shown but never scored.
Until a source is eligible its calls move no rank (D18); views never create a BUY (D19).

TRI-relative 3 / 6 / 12-month returns (G079, PLAN-7 7.7, MB-1b; Step 12 of 13 Dec 2026): apart from the resolution
above, every priced directional call is also measured at FIXED horizons of 63 / 126 / 252 sessions after its entry
session - direction x (stock close on that session / entry VWAP - NIFTY 50 TRI on that session / TRI on the entry
session) - cost_pct, in percent. The NIFTY 50 TRI (dividends in) is the niftyindices file in engine/config/benchmarks
(refreshed weekly). A source's mean is shown only from `horizon_min_calls` (default min_calls_to_show, 20) measured
calls; below it the mean is null with "too few calls (n of 20)". Display only: no rank weight comes from it.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import statistics
from pathlib import Path

OPEN_HHMM = (9, 15)                 # NSE equity session start (IST); a session "starts after" publication


def _sessions_after(calendar: list[str], day: str) -> list[str]:
    return [d for d in calendar if d >= day]


def first_session_after_publication(calendar: list[str], edition_date: str, published_ist: str | None) -> str | None:
    """G030: the first session (>= edition date) whose 09:15 IST open is after the publication time; no
    publication time -> the first session after the edition date."""
    if not published_ist:
        return next((d for d in calendar if d > edition_date), None)
    try:
        pub = dt.datetime.fromisoformat(str(published_ist))
    except ValueError:
        return next((d for d in calendar if d > edition_date), None)
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    pub = pub.astimezone(ist) if pub.tzinfo else pub.replace(tzinfo=ist)
    for d in calendar:
        if d < edition_date:
            continue
        start = dt.datetime.combine(dt.date.fromisoformat(d), dt.time(*OPEN_HHMM), tzinfo=ist)
        if start > pub:
            return d
    return None


def _pos(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def typical_price(bar: dict) -> float | None:
    h, lo, c = _pos(bar.get("high")), _pos(bar.get("low")), _pos(bar.get("close"))
    return (h + lo + c) / 3 if None not in (h, lo, c) else None


def entry_vwap(adj_bar: dict, raw_bar: dict | None) -> tuple[float | None, str, str | None]:
    """-> (adjusted entry price, basis VWAP | TYPICAL_PRICE, note). VWAP = traded value / RAW volume x adj_factor.
    Without the raw bar the adjusted volume stands in only when nothing was adjusted (audit #2 C2: else the factor would
    count twice); an adjusted bar then gives its typical price."""
    f = _pos(adj_bar.get("adj_factor")) or 1.0
    if raw_bar is None and f != 1.0:
        return typical_price(adj_bar), "TYPICAL_PRICE", ("no raw bar for the entry session: typical price "
                                                         "(high + low + close) / 3 used")
    raw = raw_bar if raw_bar is not None else adj_bar
    tv, vol = _pos(raw.get("traded_value")), _pos(raw.get("volume"))
    if tv is not None and vol is not None:
        return tv / vol * f, "VWAP", None
    tp = typical_price(adj_bar)
    return tp, "TYPICAL_PRICE", ("volume 0 or no traded value on the entry session: typical price "
                                 "(high + low + close) / 3 used")


def price_call(call: dict, bars_adj: list[dict], index_bars: list[dict], calendar: list[str], asof: str,
               expiry: int, bars_raw: list[dict] | None = None) -> dict:
    """-> {"state": OPEN|RESOLVED|UNPRICED|NOT_SCORED, entry/exit dates, entry_price, entry_basis, excess_pct (RESOLVED), reason}.
    bars_raw: the RAW bars of the same stock (traded value and raw volume for the VWAP); None = bars_adj."""
    by = {b["date"]: b for b in bars_adj if b["date"] <= asof}
    rb = {b["date"]: b for b in bars_raw if b["date"] <= asof} if bars_raw is not None else None
    ib = {b["date"]: b for b in index_bars if b["date"] <= asof}
    first = first_session_after_publication(calendar, call["edition_date"], call.get("published_ist"))
    sess = [d for d in _sessions_after(calendar, first) if d <= asof] if first else []
    if not sess:
        return {"state": "OPEN", "reason": "first session after publication not reached yet"}
    entry_day = e = ie = None
    basis, note = None, None
    for d in sess:                       # the first such session with a stock bar and an index bar (a suspension skips)
        if by.get(d) and ib.get(d):
            e, basis, note = entry_vwap(by[d], (rb or {}).get(d) if rb is not None else None)
            ie = typical_price(ib[d])
            if e is not None and ie is not None:
                entry_day = d
                break
    if entry_day is None:
        return {"state": "UNPRICED",
                "reason": "no VWAP / typical price for the stock or the Nifty 500 on a session after publication"}
    after = [d for d in sess if d >= entry_day]
    sign = call["direction"]
    # printed target / stop are rupees at the time of the call: scale them like the entry bar (split/bonus later)
    f0 = by[entry_day].get("adj_factor") or 1.0
    tgt = call["target"] * f0 if call.get("target") else None
    stp = call["stop_loss"] * f0 if call.get("stop_loss") else None
    for name, lvl, passed in (("target", tgt, tgt and (e >= tgt if sign > 0 else e <= tgt)),
                              ("stop-loss", stp, stp and (e <= stp if sign > 0 else e >= stp))):
        if passed:
            return {"state": "NOT_SCORED", "entry_date": entry_day, "entry_price": round(e, 6), "entry_basis": basis,
                    "reason": f"{name} {lvl:g} was already passed at the entry price {e:.2f} on {entry_day}"}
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
    base = {"entry_date": entry_day, "entry_price": round(e, 6), "entry_basis": basis, "index_entry": round(ie, 6)}
    if note:
        base["entry_note"] = note
    if exit_day is None:
        return {"state": "OPEN", **base, "reason": f"{len(after)} of {expiry} sessions"}
    xd = exit_day
    while xd and not ((by.get(xd) or {}).get("close") and (ib.get(xd) or {}).get("close")):
        prev = [d for d in after if d < xd]
        xd = prev[-1] if prev else None
    if not xd:
        return {"state": "UNPRICED", **base, "reason": "no close for the stock or the Nifty 500 on the exit day"}
    r = by[xd]["close"] / e - 1.0
    ri = ib[xd]["close"] / ie - 1.0
    return {"state": "RESOLVED", **base, "exit_date": xd, "stock_return_pct": 100 * r,
            "index_return_pct": 100 * ri, "raw_excess_pct": 100 * sign * (r - ri)}


HORIZONS = (("3m", 63), ("6m", 126), ("12m", 252))       # sessions after the entry session (G079, Step 12)
TRI_INDEX = "NIFTY 50"
BENCH_DIR = Path(__file__).resolve().parents[1] / "config" / "benchmarks"


@functools.lru_cache(maxsize=4)
def _tri_from(folder: str) -> tuple:
    """-> (points, reason or None, the manifest's review_by or None)"""
    try:
        from algo.data import load_benchmark_dir
        res = load_benchmark_dir(folder)
        man = json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))
    except Exception as e:                       # noqa: BLE001 - a missing / broken folder: horizons MISSING, no crash
        return (), f"benchmark folder not readable: {type(e).__name__}", None
    pts = ((res.get("TRI") or {}).get(TRI_INDEX) or {}).get("points") or {}
    if not pts:
        return (), f"no {TRI_INDEX} TRI in {folder}", None
    return tuple(sorted(pts.items())), None, man.get("review_by")


def default_tri(folder=None, *, asof: str | None = None) -> tuple[dict, str | None]:
    """The committed NIFTY 50 TRI ({date: level}, None) or ({}, reason). audit #4 A15: files past their review date are not
    used here either (load_benchmark_dir does not look at the date)."""
    pts, err, review_by = _tri_from(str(folder or BENCH_DIR))
    if asof and review_by and str(asof) > str(review_by):
        return {}, f"benchmark files out of date since {review_by} (manifest review_by): not used"
    return dict(pts), err


def horizon_excess(res: dict, sign: int, by: dict, sessions: list[str], tri: dict, cost: float) -> dict:
    """{label: excess % after cost, or None when the horizon is not reached / not priced} for one priced call."""
    out = {}
    e, ed = res.get("entry_price"), res.get("entry_date")
    after = [d for d in sessions if ed and d >= ed]
    t0 = tri.get(ed) if ed else None
    for lab, h in HORIZONS:
        out[lab] = None
        if not e or not t0 or len(after) <= h:
            continue
        xd = after[h]
        c, t1 = (by.get(xd) or {}).get("close"), tri.get(xd)
        if c and t1:
            out[lab] = 100 * sign * ((c / e - 1.0) - (t1 / t0 - 1.0)) - cost
    return out


def build(calls: list[dict], *, bars_adj, index_bars: list[dict], calendar: list[str], asof: str, cfg: dict,
          bars_raw=None, tri: dict | None = None) -> dict:
    """calls: newsfeed.calls_from(...) (+ published_ist from the pipeline). bars_adj(symbol) -> adjusted bars;
    bars_raw(symbol) -> raw bars (VWAP volume; None = the adjusted bars). tri (G079): {date: NIFTY 50 TRI level};
    None = the committed file in engine/config/benchmarks. -> {"rows", "active", "rules", "shrunk"}."""
    tri_err = None
    if tri is None:
        tri, tri_err = default_tri(asof=asof)
    tri = {d: v for d, v in (tri or {}).items() if d <= asof}
    hz_min = int(cfg.get("horizon_min_calls", cfg.get("min_calls_to_show", 20)))
    cal_asof = [d for d in calendar if d <= asof]
    expiry = int(cfg.get("expiry_trading_days", 30))
    cost = float(cfg.get("cost_pct", 0.22))
    a, b = float(cfg.get("prior_alpha", 10)), float(cfg.get("prior_beta", 10))
    need = int(cfg.get("min_resolved_calls", 30))
    show = int(cfg.get("min_calls_to_show", 20))
    per, active, open_key = {}, [], {}
    for c in sorted(calls, key=lambda c: (c["edition_date"], c["id"])):
        s = per.setdefault(c["source_id"], {"source_id": c["source_id"], "expert": c.get("expert"),
                                            "firm": c.get("firm"), "calls_total": 0, "excess": [], "hits": 0,
                                            "first": c["edition_date"], "unscored": 0, "typical": 0,
                                            "not_scored": [],
                                            "hz": {lab: [] for lab, _ in HORIZONS}})
        s["calls_total"] += 1
        if not c.get("symbol") or not c.get("direction"):
            s["unscored"] += 1
            continue
        key = (c["source_id"], c["symbol"], c["direction"])
        prev = open_key.get(key)
        if prev and (prev["state"] == "OPEN" or (prev.get("exit_date") and prev["exit_date"] >= c["edition_date"])):
            s["calls_total"] -= 1                        # repeat of a call still open: counted once
            continue
        res = price_call(c, bars_adj(c["symbol"]), index_bars, calendar, asof, expiry,
                         bars_raw=bars_raw(c["symbol"]) if bars_raw else None)
        open_key[key] = res
        if res["state"] in ("RESOLVED", "OPEN") and res.get("entry_date"):     # G079: fixed horizons, apart from S8
            by = {b["date"]: b for b in bars_adj(c["symbol"]) if b["date"] <= asof}
            for lab, v in horizon_excess(res, c["direction"], by, cal_asof, tri, cost).items():
                if v is not None:
                    s["hz"][lab].append(v)
        if res.get("entry_basis") == "TYPICAL_PRICE" and res["state"] in ("RESOLVED", "OPEN"):
            s["typical"] += 1
        if res["state"] == "RESOLVED":
            ex = res["raw_excess_pct"] - cost
            s["excess"].append(ex)
            s["hits"] += 1 if ex > 0 else 0
        elif res["state"] == "NOT_SCORED":
            s["not_scored"].append(f"{c['symbol']}: {res['reason']}")
        elif res["state"] == "OPEN":
            active.append({**c, "entry_date": res.get("entry_date")})
    rows, shrunk_of = [], {}
    for s in per.values():
        n = len(s["excess"])
        raw = round(100 * s["hits"] / n, 2) if n else None
        shrunk = round(100 * (s["hits"] + a) / (n + a + b), 2)
        shrunk_of[s["source_id"]] = shrunk
        avg = round(statistics.fmean(s["excess"]), 3) if n else None
        reasons = []
        if n < need:
            reasons.append(f"fewer than {need} resolved calls ({n})")
        if avg is None or avg <= 0:
            reasons.append(f"average excess return after {cost}% costs not positive")
        if shrunk <= 50:
            reasons.append("shrunk hit rate not above 50%")
        eligible = not reasons
        hidden = n < show                                # R9 (G031): no hit rate is shown below 20 resolved calls
        row = {"source_id": s["source_id"], "expert": s["expert"], "firm": s["firm"],
               "calls_total": s["calls_total"], "calls_resolved": n, "hits": s["hits"],
               "hit_rate_raw_pct": None if hidden else raw, "hit_rate_shrunk_pct": None if hidden else shrunk,
               "avg_excess_return_pct": avg, "eligible_for_weight": eligible,
               "reason": ("eligible: 30+ resolved, positive excess after costs, shrunk hit rate above 50%"
                          if eligible else "no rank weight: " + "; ".join(reasons)),
               "window": f"calls since {s['first']}"}
        if hidden:
            row["hit_rate_note"] = f"too few calls ({n} of {show})"
        hz = {}
        for lab, _ in HORIZONS:
            xs = s["hz"][lab]
            hz[lab] = {"calls": len(xs),
                       "mean_excess_vs_tri_pct": round(statistics.fmean(xs), 3) if len(xs) >= hz_min else None}
            if len(xs) < hz_min:
                hz[lab]["note"] = f"too few calls ({len(xs)} of {hz_min})"
        row["tri_relative"] = hz
        if s["typical"]:
            row["typical_price_entries"] = s["typical"]
        if s["not_scored"]:                              # audit 02-6: counted in calls_total, never in a hit rate
            row["calls_not_scored"] = len(s["not_scored"])
            row["not_scored_reason"] = "; ".join(s["not_scored"][:3])
            row["reason"] += f"; {len(s['not_scored'])} call(s) not scored ({s['not_scored'][0]})"
        rows.append(row)
    rows.sort(key=lambda r: (not r["eligible_for_weight"], -r["calls_resolved"], r["source_id"]))
    rules = {"min_resolved_calls": need, "min_calls_to_show": show, "cost_pct": cost,
             "prior": cfg.get("prior", "Beta(10,10)"),
             "max_rank_move": int(cfg.get("max_rank_move", 5)), "eligible_rank_band": list(cfg.get("eligible_rank_band", [1, 60])),
             "expiry_trading_days": expiry, "benchmark": cfg.get("benchmark_index", "Nifty 500"),
             "pricing": ("session VWAP (traded value / raw volume x adj_factor) of the first NSE session that starts "
                         "after the facts were published (in practice the next session); volume 0 -> typical price "
                         "(H+L+C)/3; Nifty 500 leg = that session's typical price (Dec10, G030)"),
             "tri_relative": {"horizons_sessions": dict(HORIZONS), "min_calls": hz_min,
                              "benchmark": f"{TRI_INDEX} TRI (niftyindices.com, engine/config/benchmarks)",
                              "tri_last_date": max(tri) if tri else None,
                              "status": "ok" if tri else "MISSING", "reason": None if tri else (tri_err or "no TRI points"),
                              "basis": ("fixed horizons after the entry session, apart from the target / stop / "
                                        "30-session resolution: direction x (close / entry VWAP - TRI return over the "
                                        "same sessions) - cost_pct; display only, no rank weight (G079)")},
             "step_rule": cfg.get("step_rule", "direction x round_half_up(5 x min(1, (shrunk hit rate - 50) / 10)), "
                                               "summed over sources, capped at +/-5")}
    return {"rows": rows, "active": active, "rules": rules, "shrunk": shrunk_of}


def tilt_step(shrunk_pct: float | None, cap: int = 5) -> int:
    """ST7-4 (G037): places one eligible source's call moves a rank: round_half_up(cap x min(1, (shrunk - 50) / 10)),
    never below 0 (a source at or under 50% is not eligible anyway)."""
    if shrunk_pct is None:
        return 0
    x = cap * min(1.0, max(0.0, (float(shrunk_pct) - 50.0) / 10.0))
    return int(math.floor(x + 0.5 + 1e-9))


def rank_tilts(scorecard: dict, ranks: dict[str, int | None], cfg: dict) -> dict[str, int]:
    """D18 / ST7-4: {symbol: places moved up (+) or down (-)} from OPEN calls of ELIGIBLE sources, only for stocks
    ranked inside the band. Each call moves the stock by direction x tilt_step(its source's shrunk hit rate); the
    moves are summed and the total capped at +/- max_rank_move. Empty until a source qualifies."""
    rows = {r["source_id"]: r for r in scorecard["rows"] if r["eligible_for_weight"]}
    shrunk = scorecard.get("shrunk") or {}
    lo, hi = cfg.get("eligible_rank_band", [1, 60])
    cap = int(cfg.get("max_rank_move", 5))
    net = {}
    for c in scorecard["active"]:
        r = rows.get(c["source_id"])
        if r is not None and c.get("symbol"):
            h = shrunk.get(c["source_id"], r.get("hit_rate_shrunk_pct"))
            net[c["symbol"]] = net.get(c["symbol"], 0) + c["direction"] * tilt_step(h, cap)
    out = {}
    for sym, v in net.items():
        rk = ranks.get(sym)
        if rk is not None and lo <= rk <= hi and v:
            out[sym] = max(-cap, min(cap, v))
    return out
