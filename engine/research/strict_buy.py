"""BL-1 (G372; Jay's rule D196 "Buy means no but"): the stricter Buy rule against the present one. RESEARCH ONLY.

A candidate that passes every present rule is not bought when one of the case-against points of the variant applies at
the signal close. Four of the six points have history: MOMENTUM_ONLY, SECTOR_AGAINST, HIGH_VOLATILITY, STRETCHED
(NEGATIVE_NEWS and RESULTS_SOON have none before Dec 2026: not tested). The definitions are the LIVE ones of
engine/decision/case_against.py (SETTINGS read, never copied) on bars up to the signal close only:
  * the arithmetic of stretch and ATR is grade_replay.Universe (parity-tested with case_against.price_stats);
  * the ATR cut is taken over every index member with a bar, as the live run does (grade_replay: ranked stocks only);
  * PROXY sectors are the average of the index members OF THAT DAY, as the live run does (G247; grade_replay: every stock
    ever loaded); a past member without a known industry has no sector reading.
definitions="replay" uses grade_replay as it is (sensitivity run). A check that cannot be made never blocks (D198 (3)).

Hook: backtest Settings key `strict_buy` = {"points": [...], "stretch": 0.05, "definitions": "live"} or, for the chance
test, {"random": {"p": 0.2, "seed": 7}}. No key = the model, unchanged.

CLI (the pre-registered runs): python engine/research/strict_buy.py --store <market-data> --out <dir> [--placebos 200]
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import gzip
import json
import random
import statistics
import sys
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1]
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))

from research import grade_replay  # noqa: E402

POINTS = ("MOMENTUM_ONLY", "SECTOR_AGAINST", "HIGH_VOLATILITY", "STRETCHED")
NOT_TESTED = {"NEGATIVE_NEWS": "no news history before Dec 2026", "RESULTS_SOON": "no results-date history before Dec 2026"}
STRETCH_SHARES = (0.10, 0.05, 0.025)
HIT, CLEAR, MISSING = "HIT", "CLEAR", "MISSING"
_THREE = ["MOMENTUM_ONLY", "SECTOR_AGAINST", "HIGH_VOLATILITY"]
# registered in PREREGISTRATION.md (25 Dec 2026) before the first run
VARIANTS = {
    "A": {"points": []},
    "B": {"points": _THREE},
    "C10": {"points": _THREE + ["STRETCHED"], "stretch": 0.10},
    "C5": {"points": _THREE + ["STRETCHED"], "stretch": 0.05},
    "C2.5": {"points": _THREE + ["STRETCHED"], "stretch": 0.025},
    "D-MOM": {"points": ["MOMENTUM_ONLY"]},
    "D-SECTOR": {"points": ["SECTOR_AGAINST"]},
    "D-VOL": {"points": ["HIGH_VOLATILITY"]},
    "D-STR10": {"points": ["STRETCHED"], "stretch": 0.10},
    "D-STR5": {"points": ["STRETCHED"], "stretch": 0.05},
    "D-STR2.5": {"points": ["STRETCHED"], "stretch": 0.025},
}
CHANCE_VARIANTS = ("B", "C10", "C5", "C2.5")
FORWARD = (20, 60)
FORWARD_INR = 50_000.0
FORWARD_SEED = 20261225


# ---------------------------------------------------------------- the points, no look-ahead
class PitSectors(grade_replay.SectorReplay):
    """SectorReplay whose industry members on a day are the index members of that day (the live rule; G247)."""

    members_on = None        # function day -> [symbols]

    def trends(self, day):
        if day not in self._day:
            mem: dict = {}
            for s in self.members_on(day):
                sec = self.sector_of.get(s)
                if sec:
                    mem.setdefault(sec, []).append(s)
            self._day[day] = self.st.build(self.idx, mem, self.mb, day, self.m,
                                           source="market-data store index/ (history replay)", banks=self.banks)
        return self._day[day]


class Points:
    """The four points of a stock on a signal day: {code: HIT | CLEAR | MISSING}; STRETCHED once per share."""

    def __init__(self, eng, st, definitions: str = "live", sectors=None):
        import backtest as bt
        if definitions not in ("live", "replay"):
            raise ValueError(f"unknown definitions {definitions!r}")
        self.eng, self.st_, self.live = eng, st, definitions == "live"
        self.unclassified = bt.UNCLASSIFIED_PAST_MEMBER
        if sectors is None:
            sectors = (PitSectors if self.live else grade_replay.SectorReplay).from_data(eng.d)
        if isinstance(sectors, PitSectors):
            sectors.members_on = eng.members
        self.sectors = sectors
        self.u = grade_replay.Universe(eng.d, sectors)
        self._cut, self._pt = {}, {}

    def atr_symbols(self, day):
        if self.live:
            return [s for s in self.eng.members(day) if s in self.eng.d.adj_dates]
        return list(self.eng.rows(day, self.st_)["feats"])

    def atr_cut(self, day):
        if day not in self._cut:
            self._cut[day] = self.u.atr_cut(self.atr_symbols(day), day)
        return self._cut[day]

    def stretch(self, sym, day, shares=STRETCH_SHARES):
        """(pct, {share: cut}) by the arithmetic of case_against.price_stats, or None (cannot be made)."""
        u, d = self.u, self.eng.d
        e = u._idx(sym, day)
        if e is None:
            return None
        start = u.cut(sym, day)
        k0 = bisect.bisect_left(d.adj_dates[sym], start) if start else 0
        lo = max(k0 + u.S["stretch_ma"] - 1, e + 1 - u.S["stretch_history_max"])
        hist = u._dist_series(sym, start)[lo:e + 1]
        if len(hist) < u.S["stretch_history_min"]:
            return None
        v = sorted(hist)
        return round(hist[-1] * 100, 2), {x: round(u.ca._rank_value(v, x) * 100, 2) for x in shares}

    def states(self, sym, day) -> dict:
        key = (sym, day)
        if key in self._pt:
            return self._pt[key]
        q = self.eng.rows(day, self.st_)["q"].get(sym)
        out = {"MOMENTUM_ONLY": MISSING if q is None else (HIT if q == 0 else CLEAR)}
        if self.live and self.eng.d.sector.get(sym) in (None, self.unclassified):
            out["SECTOR_AGAINST"] = MISSING                     # no industry known: the check cannot be made
        else:
            out["SECTOR_AGAINST"] = {"WEAK": HIT, "PASS": CLEAR}.get(self.sectors.check(sym, day), MISSING)
        a, cut = self.u.atr_pct(sym, day), self.atr_cut(day)
        out["HIGH_VOLATILITY"] = MISSING if a is None or cut is None else (HIT if a >= cut else CLEAR)
        s = self.stretch(sym, day)
        for x in STRETCH_SHARES:
            out[f"STRETCHED@{x}"] = MISSING if s is None else (HIT if s[0] > 0 and s[0] >= s[1][x] else CLEAR)
        self._pt[key] = out
        return out

    def hits(self, sym, day, spec) -> list[str]:
        s = self.states(sym, day)
        return [p for p in POINTS if p in spec["points"]
                and s[f"STRETCHED@{spec['stretch']}" if p == "STRETCHED" else p] == HIT]


def base_settings(eng, **kw):
    import backtest as bt
    return bt.Settings({**bt.default_settings(eng.model), **eng.overrides, **kw})


def points_of(eng, definitions="live") -> Points:
    cache = eng.__dict__.setdefault("_strict_points", {})
    if definitions not in cache:
        cache[definitions] = Points(eng, base_settings(eng), definitions)
    return cache[definitions]


def blocker(eng, spec: dict):
    """The block_of(symbol, day) function of backtest.decide for one Settings['strict_buy'] value."""
    if spec.get("random"):
        p, seed = float(spec["random"]["p"]), spec["random"]["seed"]
        return lambda s, d: ["RANDOM"] if random.Random(f"{seed}|{s}|{d[:7]}").random() < p else []
    bad = set(spec["points"]) - set(POINTS)
    if bad or ("STRETCHED" in spec["points"] and spec.get("stretch") not in STRETCH_SHARES):
        raise ValueError(f"strict_buy: unknown points {sorted(bad)} or stretch {spec.get('stretch')!r}")
    if not spec["points"]:
        return lambda s, d: []
    pts = points_of(eng, spec.get("definitions", "live"))
    return lambda s, d: pts.hits(s, d, spec)


# ---------------------------------------------------------------- measures
def window_growth(curve, start=None, end=None):
    """Total growth from the last value before `start` (or the first value) to the last value on or before `end`."""
    pts = [p for p in curve if end is None or p[0] <= end]
    before = [p for p in pts if start is not None and p[0] < start]
    a = before[-1] if before else pts[0]
    return pts[-1][1] / a[1] - 1.0


def yearly(curve) -> dict:
    ys = sorted({d[:4] for d, _ in curve})
    return {y: window_growth(curve, f"{y}-01-01", f"{y}-12-31") for y in ys}


def split_growth(curve, day) -> dict:
    """Growth a year before and from `day` (365.25-day years)."""
    before = [p for p in curve if p[0] < day]
    after = [before[-1]] + [p for p in curve if p[0] >= day]

    def g(c):
        yrs = (dt.date.fromisoformat(c[-1][0]) - dt.date.fromisoformat(c[0][0])).days / 365.25
        return (c[-1][1] / c[0][1]) ** (1 / yrs) - 1
    return {"before": g(before), "from": g(after)}


def summarize(eng, res, base_curve=None, split_day=None) -> dict:
    import backtest as bt
    from research import backtest_evidence as be, evidence
    c = res["curve"]
    m = {**bt.curve_metrics(c, eng.rf_rate), **bt.trade_stats(res["trades"], c, bt._years(c)),
         "tax_paid_inr": round(sum(v["tax_inr"] for v in res["tax_by_fy"].values()), 2),
         "end_value_inr": c[-1][1], "cagr_after_all_tax": res["after_all_tax"]["cagr"], "by_year": yearly(c)}
    log, cash = res["strict_buy"]["buy_log"], res["strict_buy"]["cash"]
    m["avg_cash_share"] = statistics.fmean(x / v for (_, x), (_, v) in zip(cash, c))
    m["avg_holdings_open_end"] = res["open_positions"]
    blocked = [(r["day"], s, tuple(p)) for r in log for s, p in r["blocked"]]
    checks = eng.check_days(base_settings(eng))
    free = [r for r in log if r["free"] > 0]
    m["checks"] = {"all": len(checks), "may_buy": len(log), "with_free_slot": len(free),
                   "free_slot_but_nothing_bought": sum(1 for r in free if not r["bought"]),
                   "bought": sum(1 for r in log if r["bought"])}
    m["blocked"] = {"decisions": len(blocked), "stocks": len({s for _, s, _ in blocked}),
                    "per_point": {p: sum(1 for b in blocked if p in b[2]) for p in POINTS},
                    "only_this_point": {p: sum(1 for b in blocked if b[2] == (p,)) for p in POINTS}}
    if split_day:
        m["split"] = split_growth(c, split_day)
    if base_curve is not None:
        ex = [x for _, x in be.excess_series(c, base_curve)]
        m["vs_base_range"] = evidence.block_bootstrap_ci(ex, 12) if any(ex) else None
        m["vs_base_months"] = len(ex)
    return m


def candidate_days(eng, st, pts: Points) -> list[dict]:
    """Every session of the window with an open market filter: the top-N names that pass the present rules at that close
    (own 200-EMA, no demerger / surveillance / excluded window, a known sector), with the state of every point. Free of
    the portfolio's path: no slots, no sector cap."""
    n, checks, out = int(st["positions"]), set(eng.check_days(st)), []
    days = [d for d in eng.cal if eng.start <= d <= eng.end]
    for i, day in enumerate(days[:-1]):
        if eng.regime(day, st["regime"]) != "RISK_ON":
            continue
        rows = eng.rows(day, st)
        if rows["n_ranked"] < st["min_universe"]:
            continue
        c = []
        for s in rows["order"][:n]:
            f = rows["feats"][s]
            if not f["above_ema200"] or f["demerger"] or f.get("surveillance") or eng.d.sector.get(s) is None \
                    or eng.in_demerger_window(s, days[i + 1]) is not None:
                continue
            c.append({"symbol": s, "rank": rows["rank"][s], "liq": (rows["liq"].get(s) or {}).get("rank"),
                      "states": pts.states(s, day)})
        out.append({"day": day, "check": day in checks, "candidates": c})
    return out


def _hit(states, spec):
    return any(states[f"STRETCHED@{spec['stretch']}" if p == "STRETCHED" else p] == HIT for p in spec["points"])


def list_view(cdays: list[dict], spec: dict) -> dict:
    """What the list would show: names before, names taken away, names left, days with none left."""
    left = [sum(1 for c in r["candidates"] if not _hit(c["states"], spec)) for r in cdays]
    had = [len(r["candidates"]) for r in cdays]
    n = sum(had)
    return {"days": len(cdays), "names_a_day": statistics.fmean(had), "left_a_day": statistics.fmean(left),
            "taken_a_day": statistics.fmean(h - x for h, x in zip(had, left)),
            "taken_share": (n - sum(left)) / n if n else None,
            "days_with_none_left": sum(1 for x in left if x == 0), "days_with_3_or_fewer_left": sum(1 for x in left if x <= 3)}


def forward(eng, items: list[tuple], horizons=FORWARD) -> list[dict]:
    """items = [(symbol, signal day, liquidity rank)] -> each buy's return after costs from the next open to the close h
    sessions after the fill session. A measurement on later bars; no decision reads it."""
    import backtest as bt
    import costs_tax
    d, cal = eng.d, eng.cal
    tri = ((eng.bench.get("TRI") or {}).get("NIFTY 50") or {}).get("points") or {}
    out = []
    for s, day, liq in items:
        i = d.cal_pos[day] + 1
        rec = {"symbol": s, "signal": day, "ret": {}, "excess": {}, "left_out": {}}
        out.append(rec)
        fill = cal[i] if i < len(cal) else None
        px = bt.fill_price(d, s, fill) if fill else None
        for h in horizons:
            if px is None:
                rec["left_out"][h] = "no open on the fill day"
                continue
            if i + h >= len(cal) or cal[i + h] > eng.end:
                rec["left_out"][h] = "horizon passes the window end"
                continue
            ex = cal[i + h]
            if any(day < w["ex_date"] <= ex for w in eng.demerger_windows.get(s) or ()):
                rec["left_out"][h] = "unadjusted demerger or reviewed-out date inside"
                continue
            k = bisect.bisect_right(d.adj_dates[s], ex) - 1
            value = FORWARD_INR * d.adj_close[s][k] / px[0]
            b = bt._bucket(liq)
            cb = costs_tax.trade_cost("buy", FORWARD_INR, fill, liquidity_bucket=b, constants=eng.costs)["total_inr"]
            cs = costs_tax.trade_cost("sell", value, ex, liquidity_bucket=b, constants=eng.costs)["total_inr"]
            r = (value - cs) / (FORWARD_INR + cb) - 1
            rec["ret"][h] = r
            if tri.get(day) and tri.get(ex):
                rec["excess"][h] = r - (tri[ex] / tri[day] - 1)
    return out


def compare_groups(a: list[tuple], b: list[tuple], n_boot=2000, seed=FORWARD_SEED) -> dict | None:
    """a, b = [(signal date, value)]: mean(a) - mean(b) with a 90% range from resampling signal dates (stocks bought on
    one day move together, so the day is the unit)."""
    if not a or not b:
        return None
    days = sorted({d for d, _ in a} | {d for d, _ in b})
    ga, gb = {d: [0.0, 0] for d in days}, {d: [0.0, 0] for d in days}
    for g, xs in ((ga, a), (gb, b)):
        for d, v in xs:
            g[d][0] += v
            g[d][1] += 1
    rng, diffs = random.Random(seed), []
    for _ in range(n_boot):
        pick = rng.choices(days, k=len(days))
        na, nb = sum(ga[d][1] for d in pick), sum(gb[d][1] for d in pick)
        if na and nb:
            diffs.append(sum(ga[d][0] for d in pick) / na - sum(gb[d][0] for d in pick) / nb)
    diffs.sort()
    from research import evidence
    lo, hi = evidence.quantile_positions(len(diffs), 0.90)
    return {"diff": statistics.fmean(v for _, v in a) - statistics.fmean(v for _, v in b), "lo": diffs[lo], "hi": diffs[hi]}


def forward_table(recs: list[dict], states: list[dict]) -> dict:
    """Per point and horizon: buys with the point against buys with none of the four."""
    out = {}
    keys = [("MOMENTUM_ONLY", 0.05), ("SECTOR_AGAINST", 0.05), ("HIGH_VOLATILITY", 0.05)] + \
           [(f"STRETCHED@{x}", x) for x in STRETCH_SHARES] + [("ANY", 0.05)]
    for key, share in keys:
        spec = {"points": list(POINTS), "stretch": share}
        for h in FORWARD:
            row = {}
            for what in ("ret", "excess"):
                w = [(r["signal"], r[what][h]) for r, s in zip(recs, states) if h in r[what] and
                     (_hit(s, spec) if key == "ANY" else s[key] == HIT)]
                wo = [(r["signal"], r[what][h]) for r, s in zip(recs, states) if h in r[what] and not _hit(s, spec)]
                row[what] = {"with": len(w), "without": len(wo),
                             "mean_with": statistics.fmean(v for _, v in w) if w else None,
                             "mean_without": statistics.fmean(v for _, v in wo) if wo else None,
                             "median_with": statistics.median(v for _, v in w) if w else None,
                             "median_without": statistics.median(v for _, v in wo) if wo else None,
                             "range": compare_groups(w, wo)}
            out[f"{key}/{h}"] = row
    return out


def missing_count(state_list: list[dict]) -> dict:
    keys = ["MOMENTUM_ONLY", "SECTOR_AGAINST", "HIGH_VOLATILITY", "STRETCHED@0.05"]
    return {"looked_at": len(state_list), **{k: sum(1 for s in state_list if s[k] == MISSING) for k in keys}}


def first_index_day(eng, pts, sector="Fast Moving Consumer Goods") -> str | None:
    """The first weekly check on which a sector index that starts on 7 Oct 2024 has enough sessions for a trend."""
    for d in eng.check_days(base_settings(eng)):
        v = (pts.sectors.trends(d).get("sectors") or {}).get(sector) or {}
        if v.get("kind") == "INDEX" and v.get("state") in ("UP", "FLAT", "FALLING"):
            return d
    return None


# ---------------------------------------------------------------- the registered runs
def main(argv=None) -> int:
    import backtest as bt
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--end", default="2026-12-11")
    ap.add_argument("--placebos", type=int, default=200)
    a = ap.parse_args(argv)
    out = Path(a.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    t0 = dt.datetime.now()

    def log(x):
        print(f"[{(dt.datetime.now() - t0).seconds:5d}s] {x}", flush=True)
    eng = bt.build_engine(Path(a.store), _ENGINE / "config" / "benchmarks")
    eng.set_window(bt.first_signal_day(eng), a.end)
    st = base_settings(eng)
    pts = points_of(eng, "live")
    split_day = first_index_day(eng, pts)
    log(f"window {eng.start} .. {eng.end}; sector indices usable from {split_day}")
    model = eng.simulate(st)                                     # the model with no strict_buy key at all
    doc = {"window": [eng.start, eng.end], "store_manifest_sha256": eng.d.manifest_sha, "split_day": split_day,
           "not_tested": NOT_TESTED, "runs": {}, "variants": VARIANTS}

    def save(name, res):
        keep = {k: res[k] for k in ("curve", "trades", "tax_by_fy", "strict_buy", "dividend_credits", "cash_interest_inr")}
        with gzip.open(out / "raw" / f"{name}.json.gz", "wt", encoding="utf-8") as fh:
            json.dump(keep, fh)
    for tag, kw, defs in (("next_open", {}, "live"), ("t1_vwap", {"execution": "t1_vwap"}, "live"),
                          ("replay_definitions", {}, "replay")):
        doc["runs"][tag], base = {}, None
        for name, spec in VARIANTS.items():
            res = eng.simulate(base_settings(eng, **kw, strict_buy={**spec, "definitions": defs}))
            if name == "A":
                base = res["curve"]
                if tag == "next_open":
                    doc["base_equals_model"] = res["curve"] == model["curve"] and res["trades"] == model["trades"]
                    a_run = res
            doc["runs"][tag][name] = summarize(eng, res, None if name == "A" else base, split_day)
            save(f"{tag}_{name}", res)
            log(f"{tag} {name}: {100 * doc['runs'][tag][name]['cagr']:.4f}%")
    cd = candidate_days(eng, st, pts)
    weekly = [r for r in cd if r["check"]]
    with gzip.open(out / "raw" / "candidate_days.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(cd, fh)
    doc["list_view"] = {"daily": {n: list_view(cd, s) for n, s in VARIANTS.items()},
                        "weekly": {n: list_view(weekly, s) for n, s in VARIANTS.items()}}
    flat = [(r["day"], c) for r in weekly for c in r["candidates"]]
    doc["missing"] = {"weekly_candidates": missing_count([c["states"] for _, c in flat]),
                      "weekly_candidates_by_year": {y: missing_count([c["states"] for d, c in flat if d[:4] == y])
                                                    for y in sorted({d[:4] for d, _ in flat})}}
    log("candidate days done")
    buys = [(t["symbol"], t["signal_date"], 100 if t["liquidity_bucket"] == "top_100" else 101)
            for t in a_run["trades"] if t["side"] == "buy"]
    fb, sb = forward(eng, buys), [pts.states(s, d) for s, d, _ in buys]
    fc = forward(eng, [(c["symbol"], d, c["liq"]) for d, c in flat])
    doc["missing"]["base_buys"] = missing_count(sb)
    doc["forward"] = {"base_buys": forward_table(fb, sb), "weekly_candidates": forward_table(fc, [c["states"] for _, c in flat])}
    doc["forward_left_out"] = {k: {str(h): {w: sum(1 for r in recs if r["left_out"].get(h) == w)
                                            for w in sorted({r["left_out"][h] for r in recs if h in r["left_out"]})}
                                   for h in FORWARD} for k, recs in (("base_buys", fb), ("weekly_candidates", fc))}
    with gzip.open(out / "raw" / "forward.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"base_buys": [{**r, "states": s} for r, s in zip(fb, sb)],
                   "weekly_candidates": [{**r, "states": c["states"]} for r, (_, c) in zip(fc, flat)]}, fh)
    log("forward returns done")
    doc["chance"] = {}
    for name in CHANCE_VARIANTS:
        p, vals = doc["list_view"]["weekly"][name]["taken_share"], []
        for seed in range(a.placebos):
            c = eng.simulate(base_settings(eng, strict_buy={"random": {"p": p, "seed": seed}}), record_trades=False)["curve"]
            vals.append(bt.curve_metrics(c, 0.0)["cagr"])
        x = doc["runs"]["next_open"][name]["cagr"]
        s = sorted(vals)
        doc["chance"][name] = {"p": p, "n": len(vals), "place": sum(1 for v in vals if v < x) / len(vals) if vals else None,
                               "min": s[0], "p5": s[int(0.05 * len(s))], "median": statistics.median(s),
                               "p95": s[min(len(s) - 1, int(0.95 * len(s)))], "max": s[-1], "all": vals} if vals else {}
        log(f"chance {name} done")
    (out / "results.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    log(f"base equals the model run: {doc['base_equals_model']}; wrote {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
