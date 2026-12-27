"""RN-2 (G167, Jay's addition S17, D85): family 8 - the setup-grade history replay (research only).

The live grade (engine/decision/setup_grade.py, plan item DH-4) has five fixed checks. Four can be replayed on the
store's history:
  (1) trend clean    - research/trend_filter.trend_state of the monthly closes is not LONG_DOWNTREND AND the close is
                       above its 200-day simple average (case_against.trend_stat, the live arithmetic; SHORT_HISTORY /
                       fewer than 200 closes -> MISSING);
  (2) sector aligned - DH-4 (G166 part 5): the SAME rule and the SAME map as the live tag (decision/sector_trend.build
                       with engine/config/sector_index_map.json and its bank_sub_map) on the store's sectoral index
                       history, with NO look-ahead: build() reads only index (and PROXY member) bars dated on or before
                       the signal day. A PROXY sector is the average of the index members OF THAT DAY and a stock without
                       a known industry has no reading, both as live (G374). UP / FLAT = PASS, FALLING = WEAK,
                       SHORT_HISTORY / NO_DATA / no industry = MISSING. A day on
                       which no sector has a usable trend (before the evening job's back-fill reaches back that far) is
                       a list-wide outage: the buy's 4-check grade is INCOMPLETE, as the live list does (D85 choice 2);
  (3) not stretched  - G145 line 3 (engine/decision/case_against.py check 3): close / SMA(50) - 1 in the top 5% of the
                       stock's own store history (at most 1,260 sessions, at least 250) -> WEAK;
  (5) volatility     - G145 line 4 (check 4): ATR(14) / close in the top fifth of the universe that day -> WEAK. The
                       universe = every index member of the day with a bar, ranked or not, as live (G374).
NOT replayed: (4) results / board meeting within 5 sessions - no history of results dates in the store.
G225 (DH-4): checks (1), (3) and (5) start on prices.series_cut (an unadjusted demerger / corporate-action residual,
G001) exactly as the live price_stats does; with no cut the arithmetic is unchanged (parity test).

Two grades per buy: `grade` over checks (1), (2), (3), (5) (INCOMPLETE on a sector-outage day) and `grade_price_only`
over (1), (3), (5) - the RN-2 grade, kept so the 16 Dec 2026 result stays comparable. A+ = all PASS; B = exactly one
WEAK or MISSING (a MISSING check is never a PASS); two or more = WATCH. Never the live grade. The thresholds are
case_against.SETTINGS (the same registered values, read, not copied).

The split scorecard (A+ vs B vs WATCH) uses closed round trips of a backtest run, after all costs: net return =
(sell values - sell charges) / (buy value + buy charges) - 1; "too few trades" below 30 per grade (D85).

G252 (b) (19 Dec 2026, register D144): a buy whose check (2) sector reading is MISSING (each sectoral index's history in the
store starts on its own date - the first ones 7 Oct 2024, five of them only 15 Jun 2026 - so the left-out buys come
mostly from a few sectors, not from one early period; independent audit of 19 Dec 2026) still counts as weak, exactly as before - grade4 is unchanged and it never becomes
INCOMPLETE. In plain words, the split can now ALSO be worked out for only some of the buys: split(..., include=f) keeps
a buy only when f(its grade record) is true. sector_checked is that filter for "buys that had a real sector check"
(check (2) PASS or WEAK); a buy with no grade record (UNGRADED) is left out of a filtered split. With no filter the
split is exactly what it was. Research and display only - never a rule, a rank or a quantity input.
"""
from __future__ import annotations

import bisect
import statistics

CHECKS = ("trend", "sector", "stretch", "volatility")
PRICE_CHECKS = ("trend", "stretch", "volatility")
NOT_REPLAYED = {"results": "check (4) not replayed - no history of results dates in the store"}
LABEL = ("grade over checks (1) trend, (2) sector (the live sector_trend rule and map on the store's sectoral index "
         "history, no look-ahead; a sector without an index = the average of the index members of that day; no known "
         "industry = no reading), (3) stretch, (5) volatility (against every index member of that day); check (4) "
         "results not replayed; grade_price_only = "
         "checks (1), (3), (5) as in RN-2 - never the live grade")
MEMBERS_OF_THE_DAY = "index members of the day (the live rule)"
MEMBERS_FIXED = "one fixed member list for every day (not the live rule: a PROXY sector can hold past and later members)"
PARTIAL_EXITS = ("trim", "scale_out_1r")
SECTOR_CHECKED_LABEL = ("the same A+ / B / WATCH split for only the buys whose sector check (2) had a real reading - "
                        "PASS or WEAK; buys with no sector reading (MISSING, counted as weak in the main split) left "
                        "out - research and display only")


def sector_checked(rec) -> bool:
    """G252 (b) filter for split(include=): the buy's check (2) had a real reading (PASS or WEAK), not MISSING."""
    return isinstance(rec, dict) and (rec.get("checks") or {}).get("sector") in ("PASS", "WEAK")


def price_grade(checks: dict) -> str:
    """RN-2 price-only grade over checks (1), (3), (5)."""
    n = sum(1 for k in PRICE_CHECKS if checks.get(k) != "PASS")
    return "A+" if n == 0 else ("B" if n == 1 else "WATCH")


def grade4(checks: dict, sector_outage: bool = False) -> str:
    """DH-4 replay grade over checks (1), (2), (3), (5); INCOMPLETE when the sector check is MISSING for a list-wide
    outage on that day (D85 choice 2: an outage never makes WATCH by itself)."""
    if sector_outage and checks.get("sector") == "MISSING":
        return "INCOMPLETE"
    n = sum(1 for k in CHECKS if checks.get(k) != "PASS")
    return "A+" if n == 0 else ("B" if n == 1 else "WATCH")


class SectorReplay:
    """The live sector_trend.build on the store's history, one signal day at a time (no look-ahead: build() keeps only
    bars dated on or before the day). index_bars = {index name: [{date, close}]} (store index/ folder); member_bars =
    {symbol: [{date, close}]} adjusted (only PROXY sectors read them); banks = sector_trend.bank_sub_classes of the
    universe file; m = the map (default engine/config/sector_index_map.json).
    G374: members_on = function day -> [symbols], the index members of that day (backtest Engine.members): the sectors and
    their members are built from it each day, as the live run does from its universe file. Without it (None) `members` =
    {sector: [symbols]} is used for every day; `membership` says which of the two this object uses. A stock whose industry
    is not known (backtest.UNCLASSIFIED_PAST_MEMBER) belongs to no sector: its check is MISSING."""

    def __init__(self, index_bars: dict, members: dict, member_bars: dict, sector_of: dict, m: dict | None = None,
                 banks: dict | None = None, members_on=None, breaks: dict | None = None):
        from backtest import UNCLASSIFIED_PAST_MEMBER as unknown
        from decision import sector_trend
        self.st = sector_trend
        self.m = m if m is not None else sector_trend.load_map()
        self.idx, self.mb, self.banks = index_bars, member_bars, banks or {}
        self.members = {sec: syms for sec, syms in members.items() if sec != unknown}
        self.sector_of = {s: sec for s, sec in sector_of.items() if sec and sec != unknown}
        self.members_on = members_on
        self.breaks = breaks or {}                              # audit #3 A6: as the live run (prices.break_dates)
        self.membership = MEMBERS_OF_THE_DAY if members_on is not None else MEMBERS_FIXED
        self._day: dict = {}

    @classmethod
    def from_data(cls, d, m: dict | None = None, universe_csv=None, members_on=None):
        """From a backtest Data object: the map's index files from the store, the adjusted closes of PROXY members.
        members_on = Engine.members for the live rule; without it every stock ever loaded is a member on every day, and a
        warning line says so."""
        from backtest import UNCLASSIFIED_PAST_MEMBER as unknown
        from decision import prices, sector_trend
        from universe import store
        if members_on is None:
            print("::warning::sector replay without members_on (the index members of the day): PROXY sectors are the "
                  "average of every stock ever loaded, not the live rule (G374)")
        m = m if m is not None else sector_trend.load_map()
        rows = m.get("map") or {}
        members: dict = {}
        for s in d.symbols:
            sec = d.sector.get(s)
            if sec and sec != unknown:
                members.setdefault(sec, []).append(s)
        names = sorted({(rows.get(sec) or {}).get("index") for sec in members} - {None})
        banks, _ = sector_trend.bank_sub_classes(universe_csv or getattr(d, "universe_csv", None), set(d.symbols))
        if banks:
            names += [n for n in sector_trend.bank_index_names(m) if n not in names]
        idx = {}
        for n in names:
            bars = [b for b in store.read_bars(store.index_path(d.root, n)) if b.get("date") and b.get("close")]
            idx[n] = [{"date": b["date"], "close": float(b["close"])} for b in bars]
        proxy = [sec for sec in members if not (rows.get(sec) or {}).get("index")]
        mb = {s: [{"date": x, "close": c} for x, c in zip(d.adj_dates[s], d.adj_close[s])]
              for sec in proxy for s in members[sec]}
        breaks = {s: prices.break_dates(prices.without_cleared(s, (getattr(d, "entry", None) or {}).get(s))) for s in mb}
        return cls(idx, members, mb, dict(d.sector), m, banks, members_on, breaks)

    def members_by_sector(self, day: str) -> dict:
        if self.members_on is None:
            return self.members
        out: dict = {}
        for s in self.members_on(day):
            if s in self.sector_of:
                out.setdefault(self.sector_of[s], []).append(s)
        return out

    def trends(self, day: str) -> dict:
        if day not in self._day:
            self._day[day] = self.st.build(self.idx, self.members_by_sector(day), self.mb, day, self.m,
                                           source="market-data store index/ (history replay)", banks=self.banks,
                                           breaks=self.breaks)
        return self._day[day]

    def view(self, sym: str, day: str) -> dict | None:
        return self.st.row_view(self.sector_of.get(sym), self.trends(day), sym)

    def outage(self, day: str) -> bool:
        tr = self.trends(day)
        vs = list((tr.get("sectors") or {}).values()) + list((tr.get("groups") or {}).values())
        return not any(isinstance(v, dict) and v.get("state") in ("UP", "FLAT", "FALLING") for v in vs)

    def check(self, sym: str, day: str) -> str:
        v = self.view(sym, day)
        st = (v or {}).get("state")
        return "PASS" if st in ("UP", "FLAT") else ("WEAK" if st == "FALLING" else "MISSING")

    def against(self, sym: str, day: str) -> bool:
        """family 8 'sector against' on the signal day: the stock's sector view is FALLING (tag 'against')."""
        return (self.view(sym, day) or {}).get("tag") == self.st.TAG


class Universe:
    """Cached per-symbol series of a backtest Data object (no look-ahead: every value uses bars up to the day).
    G225: a series_cut on or before the day starts checks (1), (3), (5) there (the live price_stats rule)."""

    def __init__(self, data, sectors: SectorReplay | None = None):
        from decision import case_against as ca
        self.d, self.ca = data, ca
        self.S = ca.SETTINGS
        self.sectors = sectors
        self._dist: dict = {}
        self._entry: dict = {}

    def cut(self, s, day):
        from decision import prices
        if s not in self._entry:            # audit #3 B4: a jump the review CLEARED cuts nothing, as in the live store
            self._entry[s] = prices.without_cleared(s, (getattr(self.d, "entry", None) or {}).get(s))
        return prices.series_cut(self._entry[s], day)

    def _dist_series(self, s, start=None):
        key = (s, start)
        if key not in self._dist:
            c, ma = self.d.adj_close[s], self.S["stretch_ma"]
            k0 = bisect.bisect_left(self.d.adj_dates[s], start) if start else 0
            out, run = [None] * k0, 0.0
            for i in range(k0, len(c)):
                x = c[i]
                run += x
                if i - k0 >= ma:
                    run -= c[i - ma]
                out.append(x / (run / ma) - 1.0 if i - k0 >= ma - 1 else None)
            self._dist[key] = out
        return self._dist[key]

    def _idx(self, s, day):
        k = bisect.bisect_right(self.d.adj_dates[s], day)
        return k - 1 if k and self.d.adj_dates[s][k - 1] == day else None

    def stretch(self, s, day):
        """(pct, p95) rounded like case_against.price_stats, or None (MISSING)."""
        e = self._idx(s, day)
        if e is None:
            return None
        start = self.cut(s, day)
        k0 = bisect.bisect_left(self.d.adj_dates[s], start) if start else 0
        ds = self._dist_series(s, start)
        lo = max(k0 + self.S["stretch_ma"] - 1, e + 1 - self.S["stretch_history_max"])
        hist = ds[lo:e + 1]
        if len(hist) < self.S["stretch_history_min"]:
            return None
        return round(hist[-1] * 100, 2), round(self.ca._rank_value(hist, self.S["stretch_top_share"]) * 100, 2)

    def atr_pct(self, s, day):
        e = self._idx(s, day)
        if e is None or e < self.S["atr_n"]:
            return None
        start = self.cut(s, day)
        if start:
            # G225: the live rule after a cut - prices.atr_window over the bars on / after the cut only
            from decision import prices
            k0 = bisect.bisect_left(self.d.adj_dates[s], start)
            use = [{"date": self.d.adj_dates[s][i], "high": self.d.adj_high[s][i], "low": self.d.adj_low[s][i],
                    "close": self.d.adj_close[s][i]} for i in range(k0, e + 1)]
            a, why = prices.atr_window(use, start, self.S["atr_n"])
            return round(a / self.d.adj_close[s][e] * 100, 2) if why is None else None
        a = self.d.atr(s, day, self.S["atr_n"])
        return round(a / self.d.adj_close[s][e] * 100, 2) if a is not None else None

    def atr_cut(self, symbols, day):
        """symbols = the index members of the day (G374: every one with a bar, ranked or not, as the live run)."""
        vals = [v for v in (self.atr_pct(s, day) for s in symbols if s in self.d.adj_dates) if v is not None]
        if len(vals) < self.S["atr_universe_min"]:
            return None
        return self.ca._rank_value(vals, self.S["atr_top_share"])

    def trend(self, s, day):
        """Check (1) by the live arithmetic (case_against.trend_stat -> setup_grade.trend_check)."""
        from decision import setup_grade
        k = bisect.bisect_right(self.d.adj_dates[s], day)
        start = self.cut(s, day)
        k0 = bisect.bisect_left(self.d.adj_dates[s], start) if start else 0
        st = self.ca.trend_stat(self.d.adj_dates[s][k0:k], self.d.adj_close[s][k0:k], day, start)
        return setup_grade.trend_check(st)["state"]

    def checks(self, s, day, cut):
        out = {"trend": self.trend(s, day)}
        out["sector"] = self.sectors.check(s, day) if self.sectors is not None else "MISSING"
        sp = self.stretch(s, day)
        out["stretch"] = "MISSING" if sp is None else ("WEAK" if sp[0] > 0 and sp[0] >= sp[1] else "PASS")
        a = self.atr_pct(s, day)
        out["volatility"] = "MISSING" if a is None or cut is None else ("WEAK" if a >= cut else "PASS")
        return out


def replay(eng, st, trades: list[dict], sectors: SectorReplay | None = None) -> dict:
    """Grade every BUY of a backtest run on its signal date. -> {(symbol, signal_date): {grade, grade_price_only,
    checks, sector_outage}}. sectors None -> SectorReplay.from_data with the engine's members of the day (a fault there
    -> the sector check MISSING as a list-wide outage, with a warning line). G374: the volatility cut and the PROXY
    sectors read eng.members(day), as the live run; an engine without it is refused, never replaced by a guess."""
    if not callable(getattr(eng, "members", None)):
        raise TypeError("grade_replay.replay needs an engine with members(day): the live definitions read the index "
                        "members of the day (G374)")

    def members_on(day):
        return eng.members(day, st.get("past_members", True))
    if sectors is None:
        try:
            sectors = SectorReplay.from_data(eng.d, members_on=members_on)
        except Exception as e:  # noqa: BLE001 - research only: the price-only grade still runs
            print(f"::warning::sector replay not built ({type(e).__name__}: {e}); check (2) is MISSING (outage)")
            sectors = None
    u = Universe(eng.d, sectors)
    out, cuts = {}, {}
    for t in trades:
        if t.get("side") != "buy":
            continue
        day = t["signal_date"]
        if day not in cuts:
            cuts[day] = u.atr_cut(members_on(day), day)
        ck = u.checks(t["symbol"], day, cuts[day])
        outage = sectors is None or sectors.outage(day)
        out[(t["symbol"], day)] = {"grade": grade4(ck, outage), "grade_price_only": price_grade(ck), "checks": ck,
                                   "sector_outage": outage}
    return out


MIN_BUY_INR = 1000.0


def split(trades: list[dict], grades: dict, *, min_trades: int = 30, min_buy_inr: float = MIN_BUY_INR,
          key: str = "grade", include=None) -> dict:
    """Closed round trips per grade, after all costs. grades: {(symbol, signal_date): grade or {key: grade}}. A buy below
    `min_buy_inr` (leftover cash in a Rs 10 lakh book, not a pick: its charges swamp the return) is left out and
    counted in dust_excluded. include (G252 (b)): None = every buy (unchanged); else a function of the grade record -
    a buy is kept only when it is true, and a buy with no grade record is left out (e.g. include=sector_checked)."""
    buys = {(t["symbol"], t["trade_date"]): t for t in trades if t.get("side") == "buy"}
    legs: dict = {}
    for t in trades:
        if t.get("side") == "sell":
            legs.setdefault((t["symbol"], t.get("buy_date")), []).append(t)
    res = {g: {"rets": [], "gains": [], "open": 0, "dust": 0} for g in ("A+", "B", "WATCH", "INCOMPLETE", "UNGRADED")}
    for _k, b in sorted(buys.items()):
        rec = grades.get((b["symbol"], b.get("signal_date")))
        if include is not None and (rec is None or not include(rec)):
            continue
        g = "UNGRADED" if rec is None else rec
        g = g.get(key, "UNGRADED") if isinstance(g, dict) else g
        if float(b["value_inr"]) < min_buy_inr:
            res[g]["dust"] += 1
            continue
        ls = legs.get(_k) or []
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
