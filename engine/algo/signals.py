"""Signals for one day from the strategy library (shared by the strategy backtest and the daily run).

Cross-sectional inputs, all from data up to the signal day only:
  * relative-strength reference: the Nifty 500 price index return over 63/126/252 sessions when the index series
    covers that window (market-data store index from 2024-10-07; a niftyindices file in engine/config/benchmarks/
    extends it); otherwise the median return of that day's eligible universe, labelled "universe median (proxy for
    Nifty 500)" and counted in the stats (design choice 9 Dec 2026, W5).
  * sector rotation: each NSE sector (engine/config/universe/nifty500.csv) with at least min_members eligible
    stocks gets the median 63-session return of its stocks; sectors ranked 1 = best; the rank 4 weekly checks ago
    is the comparison.
  * check days that need no holiday calendar and never look ahead: "first session of a new ISO week" (weekly
    rules) and "first session of a new calendar month" (monthly rules), both read off the store's own calendar.
"""
from __future__ import annotations

import bisect
import copy
import datetime as dt
import statistics

from . import strategies as S


def _week(d: str):
    return dt.date.fromisoformat(d).isocalendar()[:2]


class SignalEngine:
    def __init__(self, data, cfg: dict, *, restrict: set | None = None):
        """restrict: optional symbol set every day's eligibility is intersected with (the live run passes the rank
        model's own liquidity + S4 gap-gate survivors so both engines use the same screen)."""
        self.d, self.cfg = data, cfg
        self.restrict = restrict
        self.strats = {s["id"]: s for s in cfg["strategies"]}
        self._ind = {}
        self._cash_ind = {}
        self._ctx = {}
        self._sector_ranks = {}
        rot = (self.strats.get("sector_rotation") or {}).get("params") or {}
        self.sector_min = int(rot.get("min_members", 3))
        self.sector_weeks_back = int(rot.get("weeks_back", 4))
        self.rs_uses = {"nifty500_index": 0, "universe_median_proxy": 0}

    def ind(self, sym):
        if sym not in self._ind:
            self._ind[sym] = S.build_indicators(self.d.series[sym])
        return self._ind[sym]

    def cash_view(self, sym):
        """04-2: (series, indicators) of `sym` with every read dividend / rights payout added back (each bar before an
        ex-date x its factor, as the model's trailing peak, G158); None when the stock has none. Used ONLY to confirm an
        exit: a fall that disappears here is a payout, not a loss. Later events scale all earlier bars alike, so no
        comparison on an earlier day changes (no look-ahead). Entries and ranks stay price-only (NSE's index method)."""
        x = self.d.series[sym]
        ev = x.cash_events["read"]
        if not ev:
            return None
        got = self._cash_ind.get(sym)
        if got is None or got[0] is not x:
            y = copy.copy(x)
            f, k, fac = 1.0, len(ev) - 1, [1.0] * len(x.dates)
            for i in range(len(x.dates) - 1, -1, -1):
                while k >= 0 and ev[k]["ex_date"] > x.dates[i]:
                    f *= ev[k]["factor"]
                    k -= 1
                fac[i] = f
            for name in ("o", "h", "l", "c"):
                setattr(y, name, [v * q for v, q in zip(getattr(x, name), fac)])
            got = self._cash_ind[sym] = (x, y, S.build_exit_indicators(y))
        return got[1], got[2]

    def eligible(self, day) -> dict:
        e = self.d.eligible(day)
        if self.restrict is not None:
            e = {s: i for s, i in e.items() if s in self.restrict}
        return e

    def _first_of(self, day, key) -> bool:
        k = self.d.cal_pos.get(day)
        if not k:
            return False
        prev = self.d.calendar[k - 1]
        return key(prev) != key(day)

    def week_first_days(self, upto: str) -> list[str]:
        cal = self.d.calendar
        k = bisect.bisect_right(cal, upto)
        return [cal[j] for j in range(1, k) if _week(cal[j - 1]) != _week(cal[j])]

    def rs_ref(self, day, elig) -> tuple[dict, str]:
        ix = self.d.index.get("Nifty 500") or {}
        dates = ix.get("dates") or []
        k = bisect.bisect_right(dates, day) - 1
        if k >= 252 and dates[k] == day:
            c = ix["close"]
            self.rs_uses["nifty500_index"] += 1
            return {n: c[k] / c[k - n] - 1 for n in (63, 126, 252)}, "Nifty 500"
        out = {}
        for n in (63, 126, 252):
            vals = [self.ind(s)[f"ret{n}"][i] for s, i in elig.items() if self.ind(s)[f"ret{n}"][i] is not None]
            out[n] = statistics.median(vals) if vals else None
        self.rs_uses["universe_median_proxy"] += 1
        return out, "universe median (proxy for Nifty 500)"

    def sector_ranks(self, day) -> tuple[dict, dict, int]:
        """-> ({sector: rank}, {sector: [symbols by 63-session return desc]}, n_sectors) on `day`."""
        if day in self._sector_ranks:
            return self._sector_ranks[day]
        elig = self.eligible(day)
        by = {}
        for s, i in elig.items():
            sec = self.d.sectors.get(s)
            r = self.ind(s)["ret63"][i]
            if sec and r is not None:
                by.setdefault(sec, []).append((r, s))
        med = {sec: statistics.median(r for r, _ in v) for sec, v in by.items() if len(v) >= self.sector_min}
        order = sorted(med, key=lambda q: (-med[q], q))
        ranks = {sec: n for n, sec in enumerate(order, start=1)}
        leaders = {sec: [s for _, s in sorted(by[sec], key=lambda t: (-t[0], t[1]))] for sec in med}
        self._sector_ranks[day] = (ranks, leaders, len(order))
        return self._sector_ranks[day]

    def context(self, day) -> dict:
        if day in self._ctx:
            return self._ctx[day]
        elig = self.eligible(day)
        ctx = {"day": day, "eligible": elig,
               "is_week_first": self._first_of(day, _week),
               "is_month_first": self._first_of(day, lambda d: d[:7]),
               "sector_of": self.d.sectors}
        need = {sid for sid in self.strats}
        if "rs_momentum" in need and ctx["is_month_first"]:
            ctx["rs_ref"], ctx["rs_ref_source"] = self.rs_ref(day, elig)
        if "sector_rotation" in need and ctx["is_week_first"]:
            ranks, leaders, n = self.sector_ranks(day)
            wf = self.week_first_days(day)
            prev_day = wf[-1 - self.sector_weeks_back] if len(wf) > self.sector_weeks_back else None
            ctx.update(sector_rank=ranks, sector_leaders=leaders, n_sectors=n,
                       sector_rank_prev=self.sector_ranks(prev_day)[0] if prev_day else {},
                       sector_prev_day=prev_day)
        self._ctx[day] = ctx
        return ctx

    def signals_on(self, day, strategy_ids=None) -> list[dict]:
        """Every entry/exit signal at the close of `day`, ordered by strategy, then strength (desc), then symbol."""
        ctx = self.context(day)
        out = []
        for sid in (strategy_ids or list(self.strats)):
            st = self.strats[sid]
            hits = []
            for s, i in ctx["eligible"].items():
                x = self.d.series[s]
                sig = S.entry_signal(st, x, self.ind(s), i, ctx)
                if sig and st["side"] != "BUY":       # 04-2: a warning that is only a payout is no warning
                    cv = self.cash_view(s)
                    sig = sig if cv is None else S.entry_signal(st, cv[0], cv[1], i, ctx) and sig
                if sig:
                    hits.append({"strategy": sid, "symbol": s, "i": i, "close": x.c[i], **sig})
            hits.sort(key=lambda h: (-h["strength"], h["symbol"]))
            out += hits
        return out

    def exit_on(self, sid, sym, day, pos, strat: dict | None = None) -> tuple[str, str] | None:
        """strat: the strategy dict to use instead of the configured one (RN-3: the backtest's scale-out comparison
        runs a copy of a strategy with a scale_out block)."""
        x = self.d.series[sym]
        i = x.pos.get(day)
        if i is None:
            return None
        return S.exit_check(strat or self.strats[sid], x, self.ind(sym), i, self.context(day), pos,
                            cash_view=lambda: self.cash_view(sym))
