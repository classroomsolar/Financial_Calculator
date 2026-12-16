"""RN-2 (G167, Jay's addition S17, D85): family 8 - the setup-grade history replay (research only).

The live grade (engine/decision/setup_grade.py, plan item F4-6 / DH) has five fixed checks. Only the price-only ones
can be replayed on the store's history:
  (1) trend clean    - research/trend_filter.trend_state of the monthly closes is not LONG_DOWNTREND AND the close is
                       above its 200-day simple average (SHORT_HISTORY / fewer than 200 closes -> MISSING);
  (3) not stretched  - G145 line 3 (engine/decision/case_against.py check 3): close / SMA(50) - 1 in the top 5% of the
                       stock's own store history (at most 1,260 sessions, at least 250) -> WEAK;
  (5) volatility     - G145 line 4 (check 4): ATR(14) / close in the top fifth of the universe that day -> WEAK.
NOT replayed: (2) sector aligned - needs the NSE sectoral index history of G166 (not in the store yet); (4) results /
board meeting within 5 sessions - no history of results dates in the store. So the replay grades on the three
price-only checks: A+ = all PASS; B = exactly one WEAK or MISSING (a MISSING check is never a PASS); two or more =
WATCH. It is labelled "price-only grade" and is never the live grade. The thresholds are case_against.SETTINGS (the
same registered values, read, not copied); the arithmetic equals case_against.price_stats (parity test).

The split scorecard (A+ vs B vs WATCH) uses closed round trips of a backtest run, after all costs: net return =
(sell values - sell charges) / (buy value + buy charges) - 1; "too few trades" below 30 per grade (D85).
"""
from __future__ import annotations

import bisect
import statistics

CHECKS = ("trend", "stretch", "volatility")
NOT_REPLAYED = {"sector": "check (2) not replayed - no NSE sectoral index history in the store (G166 not built)",
                "results": "check (4) not replayed - no history of results dates in the store"}
LABEL = ("price-only grade over checks (1) trend, (3) stretch, (5) volatility; checks (2) sector and (4) results not "
         "replayed - never the live grade")
PARTIAL_EXITS = ("trim", "scale_out_1r")


def price_grade(checks: dict) -> str:
    n = sum(1 for k in CHECKS if checks.get(k) != "PASS")
    return "A+" if n == 0 else ("B" if n == 1 else "WATCH")


class Universe:
    """Cached per-symbol series of a backtest Data object (no look-ahead: every value uses bars up to the day)."""

    def __init__(self, data):
        from decision import case_against as ca
        self.d, self.ca = data, ca
        self.S = ca.SETTINGS
        self._dist: dict = {}

    def _dist_series(self, s):
        if s not in self._dist:
            c, ma = self.d.adj_close[s], self.S["stretch_ma"]
            out, run = [], 0.0
            for i, x in enumerate(c):
                run += x
                if i >= ma:
                    run -= c[i - ma]
                out.append(x / (run / ma) - 1.0 if i >= ma - 1 else None)
            self._dist[s] = out
        return self._dist[s]

    def _idx(self, s, day):
        k = bisect.bisect_right(self.d.adj_dates[s], day)
        return k - 1 if k and self.d.adj_dates[s][k - 1] == day else None

    def stretch(self, s, day):
        """(pct, p95) rounded like case_against.price_stats, or None (MISSING)."""
        e = self._idx(s, day)
        if e is None:
            return None
        ds = self._dist_series(s)
        lo = max(self.S["stretch_ma"] - 1, e + 1 - self.S["stretch_history_max"])
        hist = ds[lo:e + 1]
        if len(hist) < self.S["stretch_history_min"]:
            return None
        return round(hist[-1] * 100, 2), round(self.ca._rank_value(hist, self.S["stretch_top_share"]) * 100, 2)

    def atr_pct(self, s, day):
        e = self._idx(s, day)
        if e is None or e < self.S["atr_n"]:
            return None
        a = self.d.atr(s, day, self.S["atr_n"])
        return round(a / self.d.adj_close[s][e] * 100, 2) if a is not None else None

    def atr_cut(self, symbols, day):
        vals = [v for v in (self.atr_pct(s, day) for s in symbols) if v is not None]
        if len(vals) < self.S["atr_universe_min"]:
            return None
        return self.ca._rank_value(vals, self.S["atr_top_share"])

    def checks(self, s, day, cut):
        from research import trend_filter
        out = {}
        st = trend_filter.trend_state(self.d.monthly_closes(s, day), 0.10)
        closes = self.d.closes_upto(s, day)
        if st == "SHORT_HISTORY" or len(closes) < 200:
            out["trend"] = "MISSING"
        else:
            out["trend"] = "WEAK" if st == "LONG_DOWNTREND" or closes[-1] <= statistics.fmean(closes[-200:]) else "PASS"
        sp = self.stretch(s, day)
        out["stretch"] = "MISSING" if sp is None else ("WEAK" if sp[0] > 0 and sp[0] >= sp[1] else "PASS")
        a = self.atr_pct(s, day)
        out["volatility"] = "MISSING" if a is None or cut is None else ("WEAK" if a >= cut else "PASS")
        return out


def replay(eng, st, trades: list[dict]) -> dict:
    """Grade every BUY of a backtest run on its signal date. -> {(symbol, signal_date): {grade, checks}}."""
    u = Universe(eng.d)
    out, cuts = {}, {}
    for t in trades:
        if t.get("side") != "buy":
            continue
        day = t["signal_date"]
        if day not in cuts:
            cuts[day] = u.atr_cut(list(eng.rows(day, st)["feats"]), day)
        ck = u.checks(t["symbol"], day, cuts[day])
        out[(t["symbol"], day)] = {"grade": price_grade(ck), "checks": ck}
    return out


MIN_BUY_INR = 1000.0


def split(trades: list[dict], grades: dict, *, min_trades: int = 30, min_buy_inr: float = MIN_BUY_INR) -> dict:
    """Closed round trips per grade, after all costs. grades: {(symbol, signal_date): grade}. A buy below
    `min_buy_inr` (leftover cash in a Rs 10 lakh book, not a pick: its charges swamp the return) is left out and
    counted in dust_excluded."""
    buys = {(t["symbol"], t["trade_date"]): t for t in trades if t.get("side") == "buy"}
    legs: dict = {}
    for t in trades:
        if t.get("side") == "sell":
            legs.setdefault((t["symbol"], t.get("buy_date")), []).append(t)
    res = {g: {"rets": [], "gains": [], "open": 0, "dust": 0} for g in ("A+", "B", "WATCH", "UNGRADED")}
    for key, b in sorted(buys.items()):
        g = grades.get((b["symbol"], b.get("signal_date")), "UNGRADED")
        g = g["grade"] if isinstance(g, dict) else g
        if float(b["value_inr"]) < min_buy_inr:
            res[g]["dust"] += 1
            continue
        ls = legs.get(key) or []
        if not any(lg.get("exit_reason") not in PARTIAL_EXITS for lg in ls):
            res[g]["open"] += 1
            continue
        paid = float(b["value_inr"]) + float(b["cost_inr"])
        got = sum(float(lg["value_inr"]) - float(lg["cost_inr"]) for lg in ls)
        res[g]["rets"].append(got / paid - 1.0)
        res[g]["gains"].append(got - paid)
    out = {}
    for g, r in res.items():
        n = len(r["rets"])
        wins = sum(x for x in r["gains"] if x > 0)
        losses = -sum(x for x in r["gains"] if x < 0)
        out[g] = {"trades": n, "open": r["open"], "dust_excluded": r["dust"],
                  "win_rate": round(sum(1 for x in r["rets"] if x > 0) / n, 6) if n else None,
                  "avg_net_return_pct": round(100 * statistics.fmean(r["rets"]), 6) if n else None,
                  "profit_factor": round(wins / losses, 6) if losses > 0 else None,
                  "too_few_trades": n < min_trades}
    return out
