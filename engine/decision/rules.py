"""Decision rules for the MODEL portfolio (PROJECT_MASTER section 10: D18-D24, D26).

Signals use the close of the signal session T (data_asof); every action executes at the next open (D24).
  SELL D22c  CONFIRMED red flag on a held stock                       (daily)
  SELL D22b  close <= entry x (1 - 18%) or <= highest close since entry x (1 - 20%)   (daily)
  WATCH DATA a held stock with an UNADJUSTED demerger ex-date after its entry (store manifest flag
             DEMERGER_UNADJUSTED <date>, W3a): the price drop on that date is not a loss, so D22b and D22d are
             not evaluated across it ("check the cost basis"); D22c still applies
             (audit 9 Dec 2026, CODE-03: VEDL 2026-04-30 and SIEMENS 2025-04-07 gave a false stop-loss SELL)
  WATCH DATA at the weekly check, in place of D22a: a held stock with an unadjusted demerger ex-date inside the
             253-session window ending today (the store flag, or the row's DEMERGER_UNADJUSTED_REVIEW reason/flag -
             so the guard holds whatever row is passed): "rank exit not checked: unadjusted demerger <date>", no
             order. The false fall sits in the rank lookback whether the stock was bought before or after the
             ex-date (G001 phase 1, B1-1); a position bought after it keeps its D22b check. D22c still sells.
  WATCH DATA at the weekly check, in place of D22a: a held stock whose decision is INSUFFICIENT_DATA (G033, Jay's
             choice #4 (a)): "data gap - rank exit not checked (<reasons>)", a weekly counter, "review by hand"
             after 4 weekly checks; never an automatic exit. The demerger WATCH DATA row carries the same counter.
             One row per holding (G160, AR-E18): an unadjusted demerger after the entry outside the rank window is
             said in that same row, not in a second one.
  WATCH DATA a held stock with a corporate-action residual above 12% (store flag CA_RESIDUAL_ABOVE_12PCT, G034) after
             its entry: D22b (entry and peak) and D22d are not evaluated across it until a reviewed factor row
             adjusts the series; D22c still applies. 07-2: the same for an unexplained jump (store flag UNEXPLAINED_MOVE,
             like a split or bonus NSE's list leaves out) until a CLEARED row or a factor row settles it
  D22b adj.  G158 (AR-E17, D83 replaces the G140 2% gate): a DIVIDEND / RIGHTS ex-date after the entry whose amount
             NSE's text gives is ADJUSTED - entry x F and each close before it x F (F = 1 - amount / T-1 close; rights
             TERP / P with the exact price) - so D22b and D22d stay on. An UNREAD amount gives WATCH DATA "amount not
             read" only while its ex-date is within the last model.json cash_event_unread_watch_sessions (20) of the
             stock's own sessions; after that the stop compares on the unadjusted series again
  SELL D22a  rank worse than 40 (or no rank: left the universe / liquidity screen) at the weekly check
  WATCH D22f a D22a exit for a stock ranked 41-50 that turns long-term within 30 days waits for LTCG
             (never for D22b or D22c)
  TRIM D22d  a holding above 10% of the model portfolio -> back to 10% (D125, Jay 17 Dec 2026; both numbers read
             from model.json sell_rules). Daily; not ordered again while an earlier TRIM of the same stock is still
             waiting for its fill; a trim worth less than one share (at the close) or the minimum order
             (model.json min_order_value_inr, G174) is a WATCH row, never an order (TR-1)
  BUY  D21   at the weekly check: watchlist decision BUY (top 20, every gate passed, no red flag of either
             level), a free slot of the 20, and the sector at or below 25% (5 positions x 5%) after the buy.
             A symbol with ANY row in the run's red flags (ctx flags, the same rows the SELL/WATCH logic uses)
             is never bought, whatever its watchlist label says (audit 9 Dec 2026, CODE-04)
  WATCH (the order's own rule) a held stock whose SELL an earlier run ordered and that is not filled yet: "exit already
             ordered", no second order; its slot counts as free (01-5)
  WATCH D20  a held or top-20 stock with a SUSPECTED red flag (blocks buys, never a sale)
  WATCH D21  a top-20 BUY candidate blocked by the sector cap, or one NSE's fresh Nifty 500 list no longer has while
             the universe status is 'changed' or 'stale' (G141, LA07-1: blocked_by UNIVERSE_REMOVED_PENDING_REVIEW, until the reviewed
             universe file is merged)
  WATCH D22e at the weekly check only (once per holding per week; ST7-8, G035): a held model stock with no SELL / TRIM
             whose net gain if sold at the close - after the buy and sell charges and tax on the gross gain - is at or
             above Jay's compound 0.033%/day goal since the entry (D7; model.json profit_review): "review this
             profit", never an order, never a forced sale
  No fixed take-profit (D23).
Weekly check = the last NSE session of the week (Friday close -> Saturday list -> Monday open).
Kill switch (D26): paused -> no BUY, and every SELL/TRIM is shown as WATCH with blocked_by PAUSED (hold).
Every action has rule, a one-line reason and evidence[] (contract website/data/contract_latest_2_1.json).
decide() returns the ORDER events for every rule; which of them a run records in the paper ledger (evening: all;
morning: D22c red-flag exits only; weekly: none) and the open they fill at (the next open after recording) are
decided by pipeline.orders_to_record (Jay, 9 Dec 2026).
"""
from __future__ import annotations

import datetime as dt

import costs_tax
from decision import calendar as cal
from decision import order_size
from decision import ledger as led
from decision import newsfeed
from decision import prices as price_mod

SIDE_ORDER = {"SELL": 0, "TRIM": 1, "BUY": 2}


def _ev(kind, text, source, asof):
    return {"kind": kind, "text": str(text)[:300], "source": source, "asof": asof}


def _pct(x):
    return f"{x:.1f}%"


LOOKBACK_SESSIONS = 253          # the rank model's lookback (model.json lookback_sessions; prices.symbol_prices)
PRICE_HISTORY_SESSIONS = 260     # model.json price_history_sessions: the span the row demerger flag is published (G159)
# G032 (B2-3, Claude's design choice recorded in plan/Gaps_list.md 18.1): at most ONE position without any close,
# worth at most 10% of the total at its ledger cost, may be estimated so the trims and weekly buys still run
MAX_ESTIMATED_SHARE = 0.10
REVIEW_BY_HAND_AFTER = 4         # G033 (Jay's choice #4 (a), D82): "review by hand" after 4 weekly checks


def _row_demergers(r: dict | None) -> tuple[list[str], bool]:
    """Ex-dates in a watchlist row's DEMERGER_UNADJUSTED_REVIEW flag(s) / reason, and whether a bare one (no date)
    is there (G001: the guard is keyed on the row as well as on the store flag)."""
    dates, bare = [], False
    for f in list((r or {}).get("flags") or []) + list((r or {}).get("reasons") or []):
        f = str(f)
        if f.startswith("DEMERGER_UNADJUSTED_REVIEW"):
            parts = f.split()
            if len(parts) > 1:
                dates.append(parts[1])
            else:
                bare = True
    return dates, bare


def _factor_after(read: list[dict], day: str, asof: str) -> float:
    """G158: product of the read cash-event factors whose ex-date is after `day` (and on or before asof)."""
    f = 1.0
    for c in read:
        if day < c["ex_date"] <= asof:
            f *= c["factor"]
    return f


def bars_by_date(ps, sym, asof):
    return {b["date"]: b for b in ps.adj(sym) if b["date"] <= asof}


def lost_closes(ps, sym, asof) -> list[dict]:
    entry_of = getattr(ps, "entry", None)
    return price_mod.lost_closes(ps.adj(sym), (entry_of(sym) if entry_of else None) or {}, asof)


def position_marks(pos: dict, by: dict, asof: str, lost: list[dict] = ()) -> dict | None:
    """Adjusted entry open, close on asof, highest close since entry, current value (rupees). lost: prices.lost_closes, the closes of
    days without a bar (LA14-7), for the highest close alone."""
    e = by.get(pos["entry_date"])
    if not e or not e.get("open"):
        return None
    closes = [(d, b["close"]) for d, b in sorted(by.items()) if d >= pos["entry_date"] and b.get("close")]
    if not closes:
        return None
    last_d, last_c = closes[-1]
    high = max([c for _, c in closes] + [b["close"] for b in lost if b["date"] >= pos["entry_date"]])
    value = pos["invested_inr"] * pos["fraction"] * last_c / e["open"]
    return {"entry": e["open"], "close": last_c, "close_date": last_d, "high": high, "value": value,
            "fresh": last_d == asof}


def _estimate_across_demerger(pos: dict, by: dict, m: dict, entry: dict, asof: str) -> None:
    """G126 (B2-3): a position held across an UNADJUSTED demerger ex-date (store flag DEMERGER_UNADJUSTED <date>, no
    reviewed price-factor row yet) is valued at its last close BEFORE the first such ex-date: the adjusted series
    falls there without a loss to the holder (the demerged shares are not in the series). The value stays INSIDE
    the total and the D22d weight base (never excluded - that would inflate every other weight); the mark says
    `estimated` = 'ESTIMATED_DEMERGER <ex-date>'. Once the G044 row adjusts the series the flag is gone and the
    value is exact (entry open and closes move together)."""
    dem = [d for d in price_mod.demerger_dates(entry) if pos["entry_date"] < d <= asof]
    if not dem:
        return
    pre = [b["close"] for d, b in sorted(by.items()) if pos["entry_date"] <= d < dem[0] and b.get("close")]
    if not pre:
        return
    m["value"] = pos["invested_inr"] * pos["fraction"] * pre[-1] / m["entry"]
    m["estimated"] = f"ESTIMATED_DEMERGER {dem[0]}"


def nav(state: dict, ps, asof: str) -> tuple[float | None, dict]:
    marks, total = {}, state["cash"]
    entry_of = getattr(ps, "entry", None)          # a store without a manifest has no demerger flags
    for sym, pos in state["positions"].items():
        by = bars_by_date(ps, sym, asof)
        m = position_marks(pos, by, asof, lost_closes(ps, sym, asof))
        if m is not None and entry_of is not None:
            _estimate_across_demerger(pos, by, m, entry_of(sym) or {}, asof)
        marks[sym] = m
        if m is None:
            total = None                          # one position cannot be valued -> model value unknown
        elif total is not None:
            total += m["value"]
    return total, marks


def store_income(ps, calendar, costs: dict, asof: str) -> led.Income:
    """G041: the Income source of ledger.replay from the price store (NSE MCP DIVIDEND rows in the store manifest,
    the adjusted files' adj_factor) and costs_tax.json (the 91-day T-bill yield in force, cash_yield_on: None when
    not sourced or past its date). Read lazily and cached per symbol."""
    from universe import dividends as div
    entry_of = getattr(ps, "entry", None)
    cache_d, cache_b, cache_r = {}, {}, {}

    def bars(sym):
        if sym not in cache_b:
            by = {b["date"]: b for b in ps.adj(sym)}
            cache_b[sym] = (by, sorted(by))
        return cache_b[sym]

    def dividends(sym):
        if sym not in cache_d:
            cache_d[sym] = div.dividend_events(entry_of(sym) or {}) if entry_of else \
                {"status": "MISSING", "through": None, "events": [], "unparsed": []}
        return cache_d[sym]

    def factor(sym, day):
        by, ds = bars(sym)
        return div.factor_on({d: b.get("adj_factor") for d, b in by.items() if b.get("adj_factor")}, ds, day)

    def adj_open(sym, day):
        return (bars(sym)[0].get(day) or {}).get("open")

    def cash_rate(day):
        if day not in cache_r:
            cache_r[day] = costs_tax.cash_yield_on(day, costs)[0]
        return cache_r[day]
    return led.Income(asof=asof, sessions=[d for d in calendar or [] if d <= asof], dividends=dividends,
                      factor=factor, adj_open=adj_open, cash_rate=cash_rate)


def liquidity_bucket(rank):
    return "top_100" if isinstance(rank, int) and rank <= 100 else "rank_101_200"


def process_fills(events: list[dict], ps, asof: str, holidays, *, start_value: float, liq_rank: dict,
                  costs: dict, max_wait_sessions: int = 5, income: led.Income | None = None,
                  min_order: float | None = None, sell_rules: dict | None = None,
                  calendar: list[str] | None = None) -> list[dict]:
    """Fill every pending ORDER whose execution open is in the store (date <= asof): open of the first bar on
    or after execute_date. A SELL or TRIM without a bar waits, at most max_wait_sessions sessions -> CANCEL. A BUY
    without an open on its fill day is cancelled at once, as in the backtest (D161, Jay's 2a of 22 Dec 2026; W3a-1):
    a later price belongs to an old signal. Fill day = the first session on or after execute_date in `calendar` (the
    sessions the price store has seen, so a market holiday missing from the list cancels nothing), else by the
    holiday list. Sells fill before buys, buys in rank order (01-8).
    income (G041): the replay's derived dividends and idle-cash interest are in the cash a BUY may use.
    01-9 (D21): a BUY whose slot (one of the 20, or of its sector's 5) is still held by a stock whose SELL has not filled
    waits for that fill and takes the first open from that day on; no slot within max_wait_sessions -> CANCEL.
    G156: an exit of a holding with an UNADJUSTED demerger ex-date after its entry (store flag DEMERGER_UNADJUSTED,
    no reviewed price-factor row yet) is valued on the pre-ex basis - its last close before the first such ex-date,
    the same value rules.nav gives it (G126) - and marked value_status ESTIMATED_DEMERGER <ex-date>: the post-ex open
    of the unadjusted series would book the demerged part as a false realised loss."""
    new = []
    min_inr = order_size.min_order_inr() if min_order is None else float(min_order)     # G174 (MB-1)
    state = led.replay(events, start_value, income=income)
    # 01-8: BUYs fill in rank order, so short cash cuts the worst rank, not the last letter. An order without a rank
    # (written before 22 Dec 2026) keeps the order it was recorded in, which is the rank order of its list
    place = {o["order_id"]: i for i, o in enumerate(state["pending"])}

    def fill_order(o):
        buy = o["side"] == "BUY"
        return (o["execute_date"], SIDE_ORDER[o["side"]], (o.get("rank") or 10 ** 6) if buy else 0,
                place[o["order_id"]] if buy else 0, o["symbol"])
    max_pos, max_sector = order_size.position_limits(sell_rules)

    def buys_after(day):
        """The days after `day` on which this run has filled a better-ranked BUY that waited for its slot."""
        return sorted({e["date"] for e in new if e["event"] == "FILL" and e["side"] == "BUY" and e["date"] > day})

    def has_slot(o, day):
        """01-9: is there room for this BUY at the open of `day`? An exit filled after that day still held its slot.
        audit #4 A6: a BUY filled after that day held none yet; but its slot is kept, so there must be room on its day too."""
        return all(_room(o, d) for d in [day, *buys_after(day)])

    def _room(o, day):
        done = [e for e in events + new if not (e["event"] == "FILL" and str(e.get("date") or "") > day)]
        st = led.replay(done, start_value)
        if len(st["positions"]) >= max_pos:
            return False
        sec = o.get("sector")
        full = [s for s, p in st["positions"].items() if sec and p.get("sector") == sec]
        # audit #2 A-F5: a full sector is full, whether its SELL still waits or was cancelled days ago (a sixth stock was
        # bought the run after the cancel); a SELL that filled is no position any more
        return len(full) < max_sector

    def state_at(day):
        """audit #3 A4: the state a BUY at the open of `day` may use: no fill and no income dated after that day. After a
        skipped day one run fills orders of two days, and Monday's buy must not spend Tuesday's sale or dividend."""
        done = [e for e in events + new if not (e["event"] == "FILL" and str(e.get("date") or "") > day)]
        inc = None if income is None else led.Income(
            asof=min(day, income.asof), sessions=[d for d in income.sessions if d <= day], dividends=income.dividends,
            factor=income.factor, adj_open=income.adj_open, cash_rate=income.cash_rate)
        return led.replay(done, start_value, income=inc)

    def fill_day(start):
        if calendar is not None:
            return next((x for x in calendar if start <= x <= asof), None)
        d = dt.date.fromisoformat(start)
        while d.isoformat() <= asof:
            if cal.is_session(d, holidays):
                return d.isoformat()
            d += dt.timedelta(days=1)
        return None
    for o in sorted(state["pending"], key=fill_order):
        if o["execute_date"] > asof:
            continue
        adj = [b for b in ps.adj(o["symbol"]) if b["date"] >= o["execute_date"]]
        day = fill_day(o["execute_date"]) if o["side"] == "BUY" else None
        if day is not None and not (adj and adj[0]["date"] <= day and adj[0].get("open")):
            new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                        "reason": f"no open price on its fill day {day}: a BUY is not carried to a later day (D161)"})
            continue
        b = adj[0] if adj and adj[0]["date"] <= asof and adj[0].get("open") else None
        no_slot = False
        if b is not None and o["side"] == "BUY" and o["symbol"] not in \
                led.replay(events + new, start_value)["positions"] and not has_slot(o, b["date"]):
            no_slot = True
            b = next((x for x in adj[1:] if x["date"] <= asof and x.get("open") and has_slot(o, x["date"])), None)
        if b is None:
            waited, d = 0, dt.date.fromisoformat(o["execute_date"])
            while d.isoformat() <= asof:
                if cal.is_session(d, holidays):
                    waited += 1
                d += dt.timedelta(days=1)
            if waited >= max_wait_sessions:
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                            "reason": ("no free slot (the SELL that frees it did not fill)" if no_slot else
                                       "no open price") + f" within {max_wait_sessions} sessions of {o['execute_date']}"})
            continue
        raw = next((r for r in ps.raw(o["symbol"]) if r["date"] == b["date"]), {})
        st = state_at(b["date"]) if o["side"] == "BUY" else led.replay(events + new, start_value, income=income)
        fill = {"event": "FILL", "order_id": o["order_id"], "symbol": o["symbol"], "side": o["side"],
                "date": b["date"], "raw_open": raw.get("open"), "adj_open": round(b["open"], 6),
                "sector": o.get("sector"),
                # DH-4 (G167): a BUY fill carries its order's setup-grade tag (additive; older orders have none)
                **({"setup_grade": o["setup_grade"]} if o["side"] == "BUY" and o.get("setup_grade") else {})}
        bucket = liquidity_bucket(liq_rank.get(o["symbol"]))
        if o["side"] == "BUY":
            if o["symbol"] in st["positions"]:
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                            "reason": "already held"})
                continue
            # audit #4 A6: the money a better-ranked BUY has used on a later day of this run is not free on this day
            free = min([st["cash"], *(state_at(d)["cash"] for d in buys_after(b["date"]))])
            want = min(float(o["value_inr"]), free)
            if want <= 0:
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"], "reason": "no cash"})
                continue
            tc = costs_tax.trade_cost("buy", want, b["date"], liquidity_bucket=bucket, constants=costs)
            if _expired_cost(tc):
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                            "reason": _expired_cost(tc)})
                continue
            c = tc["total_inr"]
            invest = want - c if want + c > free else want
            small = order_size.too_small(invest, raw.get("open"), min_inr)
            if small:
                # G174 (MB-1): a leftover-cash buy no investor would make (RN-2: Rs 0.41 with Rs 15 of charges);
                # the cash stays cash - the same rule as the backtest
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                            "reason": f"below the minimum order: {small}"})
                continue
            c = costs_tax.trade_cost("buy", invest, b["date"], liquidity_bucket=bucket, constants=costs)["total_inr"]
            new.append({**fill, "value_inr": round(invest, 2), "cost_inr": round(c, 2), "fraction": 1.0})
        else:
            pos = st["positions"].get(o["symbol"])
            by = {x["date"]: x for x in ps.adj(o["symbol"])}
            e = (by.get(pos["entry_date"]) or {}).get("open") if pos else None
            if not pos or not e:
                new.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"],
                            "reason": "position not held or entry price missing"})
                continue
            frac = float(o.get("fraction") or 1.0)
            value = pos["invested_inr"] * pos["fraction"] * frac * b["open"] / e
            est = _pre_ex_exit_price(ps, o["symbol"], pos, by, b["date"])
            if est is not None:
                value = pos["invested_inr"] * pos["fraction"] * frac * est[0] / e
            tc = costs_tax.trade_cost("sell", value, b["date"], liquidity_bucket=bucket, constants=costs)
            row = {**fill, "value_inr": round(value, 2), "cost_inr": round(tc["total_inr"], 2), "fraction": frac}
            if est is not None:
                row.update(value_status=f"ESTIMATED_DEMERGER {est[1]}",
                           value_note=(f"valued at the last close before the unadjusted demerger ex-date {est[1]} "
                                       f"({est[0]:g}), not the post-ex open {b['open']:g}: the demerged shares are "
                                       "not in the series; ESTIMATED until a reviewed price-factor row (G156)"))
            stale = _expired_cost(tc)
            if stale:
                # AUD-B-08 (Audit B, 12 Dec 2026): an exit (stop-loss, red flag, rank exit, trim) always fills - a
                # dated fee must never keep the MODEL in a position its rules sold. The cost is booked with the last
                # value in force and marked OUT_OF_DATE on the fill; only a BUY is cancelled.
                row.update(cost_status="OUT_OF_DATE",
                           cost_note=stale.replace("no fill at an out-of-date cost",
                                                   "exit filled; cost booked with the last value in force (AUD-B-08)"))
            new.append(row)
    return new


def cancel_blocked_buys(pending: list[dict], flags_by: dict, paused: bool, finished: dt.datetime) -> list[dict]:
    """Last Audit 1 (LA12-5, D267): CANCEL events for the waiting BUYs that the morning list of their fill day blocks by a red flag of either
    level (D20: it blocks new buys) or by the pause (D26). Only before the 09:15 open of that day: a later run never takes back a buy with
    news that the open did not know. Sales that wait are not touched."""
    out = []
    for o in pending:
        if o["side"] != "BUY" or finished >= dt.datetime.fromisoformat(f"{o['execute_date']}T09:15:00+05:30"):
            continue
        flags = flags_by.get(o["symbol"]) or []
        if flags:
            what = ", ".join(sorted({f"{f.get('type')} ({f.get('level')})" for f in flags}))
            why = f"red flag known before the open: {what}; a flag blocks new buys (D20)"
        elif paused:
            why = "buying is paused (kill switch, D26)"
        else:
            continue
        out.append({"event": "CANCEL", "order_id": o["order_id"], "symbol": o["symbol"], "reason": why[:300]})
    return out


def _pre_ex_exit_price(ps, sym: str, pos: dict, by: dict, fill_date: str):
    """G156: (last adjusted close before the first unadjusted demerger ex-date after the entry, that ex-date) when the
    fill date is on or after it; else None (no flag, or a reviewed factor row already adjusted the series)."""
    entry_of = getattr(ps, "entry", None)
    if entry_of is None:
        return None
    dem = [d for d in price_mod.demerger_dates(entry_of(sym) or {}) if pos["entry_date"] < d <= fill_date]
    if not dem:
        return None
    pre = [x["close"] for d, x in sorted(by.items()) if pos["entry_date"] <= d < dem[0] and x.get("close")]
    return (pre[-1], dem[0]) if pre else None


def _expired_cost(tc: dict) -> str | None:
    """Batch O (O.4): a BUY whose cost uses an out-of-date constant (valid_until / review_by passed) is not booked
    with the old value: the order is cancelled with this reason. An exit fills and carries this text as its
    cost_note (AUD-B-08)."""
    bad = [f.split(":", 2)[1:] for f in tc.get("flags") or [] if f.startswith("EXPIRED_RATE:")]
    if not bad:
        return None
    return "CONSTANT_OUT_OF_DATE " + ", ".join(f"{k} since {d}" for k, d in bad) + \
        " (engine/config/costs_tax.json): no fill at an out-of-date cost"


def _term(entry_date: str, execute_at: str, costs: dict) -> dict:
    months, _ = costs_tax.rate_on(costs["capital_gains_listed_equity_and_equity_mf"]
                                  ["long_term_if_held_more_than_months"], execute_at)
    lt_from = costs_tax.add_months(dt.date.fromisoformat(entry_date), int(months)) + dt.timedelta(days=1)
    lt, flags = costs_tax.is_long_term_info(entry_date, execute_at, costs)
    # AUD-B-09: an out-of-date holding-period constant is shown, and the tax-aware delay (D22f) is not applied on it
    return {"short_term": not lt, "long_term_from": lt_from.isoformat(),
            "days_to_long_term": (lt_from - dt.date.fromisoformat(execute_at)).days, "out_of_date": flags}


def profit_review(pos: dict, m: dict, asof: str, execute_at: str, costs: dict, cfg: dict,
                  bucket: str) -> dict | None:
    """D22e (ST7-8, G035): the browser's after-cost check (wealth_core.js afterCostCheck) on a MODEL holding.
    net = gain - buy charges - sell charges - tax, tax = max(0, gain) x (STCG or LTCG rate) x (1 + cess) (costs are
    not deducted from the taxable gain and no LTCG exemption is assumed: conservative, as in the browser); goal =
    (1 + goal_daily_pct / 100) ^ calendar days since entry - 1. -> the numbers, or None when a constant is out of
    date (never computed on one: AUD-B-09). Price gain only (dividends come with G041)."""
    goal_daily = cfg.get("goal_daily_pct")
    if not isinstance(goal_daily, (int, float)) or goal_daily <= 0:
        return None
    cost = pos["invested_inr"] * pos["fraction"]
    value = m["value"]
    if not (cost > 0 and value > 0):
        return None
    buy = costs_tax.trade_cost("buy", cost, pos["entry_date"], liquidity_bucket=bucket, constants=costs)
    sell = costs_tax.trade_cost("sell", value, execute_at, liquidity_bucket=bucket, constants=costs)
    lt, lt_flags = costs_tax.is_long_term_info(pos["entry_date"], execute_at, costs)
    cg = costs["capital_gains_listed_equity_and_equity_mf"]
    rate, r_info = costs_tax.rate_on(cg["ltcg_rate" if lt else "stcg_rate"], execute_at)
    cess, c_info = costs_tax.rate_on(cg["health_education_cess"], execute_at)
    if _expired_cost(buy) or _expired_cost(sell) or lt_flags or r_info.get("expired") or c_info.get("expired"):
        return {"out_of_date": True}
    gain = value - cost
    tax = max(0.0, gain) * float(rate) * (1 + float(cess))
    net = gain - buy["total_inr"] - sell["total_inr"] - tax
    days = (dt.date.fromisoformat(asof) - dt.date.fromisoformat(pos["entry_date"])).days
    goal = 100 * ((1 + goal_daily / 100) ** days - 1)
    net_pct = 100 * net / cost
    return {"out_of_date": False, "cost": cost, "value": value, "gain": gain, "buy_cost": buy["total_inr"],
            "sell_cost": sell["total_inr"], "tax": tax, "term": "LTCG" if lt else "STCG", "rate": float(rate),
            "cess": float(cess), "net": net, "net_pct": net_pct, "days": days, "goal_pct": goal,
            "goal_daily_pct": goal_daily, "meets": net > 0 and net_pct >= goal}


def without_close(state: dict, ps, asof: str) -> list[str]:
    """LA03-3: the held stocks whose close of `asof` the store does not have: no run can check their stop-loss on it."""
    out = []
    for sym, pos in state["positions"].items():
        m = position_marks(pos, bars_by_date(ps, sym, asof), asof)
        if pos["entry_date"] <= asof and not (m and m["fresh"]):
            out.append(sym)
    return sorted(out)


NO_RUN, LATE_PRICE = "no evening run recorded that close", "the price of that day was not there in the evening"


def made_up_for(why: str, day: str) -> str:
    """The `catch_up` text of an order that comes late: which close, and why."""
    return f"no evening run recorded on the {day} close" if why == NO_RUN else f"{LATE_PRICE} ({day})"


def missed_stops(ctx: dict, closes: list[str], late: dict | None = None) -> dict:
    """Audit 1, P12-1 (D250): the stop-losses (D22b) that fired on `closes`, the closes on which no run recorded paper orders
    (pipeline.missed_closes) -> {symbol: {"date", "reason", "evidence", "why"}}, the first such close of each stock held now.
    late {close: symbols} (LA03-3, pipeline.late_prices): the closes of single stocks that the evening run of that day did not have.
    decide() itself is asked again for each of these closes, with the stocks held on that day, so the rule and all its gates
    (demerger, dividend, price jump) stand in one place. Only the stop: ranks and red flags of a past day are not kept, and a
    trim depends on today's weight. A stock with an exit already waiting is left alone."""
    out: dict = {}
    waiting = {o["symbol"] for o in ctx["state"]["pending"] if o["side"] == "SELL"}
    late = late or {}
    for day in sorted({*closes, *late}):
        held = {s: p for s, p in ctx["state"]["positions"].items()
                if s not in out and s not in waiting and p["entry_date"] <= day and (day in closes or s in late[day])}
        if not held:
            continue
        acts, _ = decide({**ctx, "asof": day, "weekly": False, "paused": False, "no_new_buys": True, "flags": {}, "notes": [],
                          "data_gaps": [], "missed_stops": {}, "state": {**ctx["state"], "positions": held, "pending": []}})
        for a in acts:
            if a["action"] == "SELL" and a["rule"] == "D22b":
                out[a["symbol"]] = {"date": day, "reason": a["reason"], "evidence": a["evidence"], "why": NO_RUN if day in closes else LATE_PRICE}
    return out


def decide(ctx: dict) -> tuple[list[dict], list[dict]]:
    """-> (actions for latest.json, ORDER events for the ledger). See module docstring.

    ctx keys: asof, execute_at, weekly, paused, no_new_buys, rows (symbol -> watchlist row), flags (symbol ->
    red-flag rows), state (ledger.replay), ps, sell_rules, start_value, costs, label, sector_views, calls
    (symbol -> today's STOCK_CALL newspaper_views), missed_stops (optional; missed_stops() above)."""
    asof, ex, sr, label = ctx["asof"], ctx["execute_at"], ctx["sell_rules"], ctx["label"]
    rows, flags, state, ps = ctx["rows"], ctx["flags"], ctx["state"], ctx["ps"]
    src = f"{label} engine"
    base = {"signal_at": f"close {asof}", "execute_at": f"next open {ex}", "real_trading_authorized": False}
    actions, orders = [], []
    total, marks = nav(state, ps, asof)
    pending = {(o["symbol"], o["side"]) for o in state["pending"]}
    notes = ctx["notes"] if isinstance(ctx.get("notes"), list) else []
    for sym, m in sorted(marks.items()):
        if m and m.get("estimated"):
            notes.append(f"{m['estimated']}: {sym} is valued at its last close before the unadjusted demerger "
                         f"{m['estimated'].split()[-1]}, inside the model value (G126)")
    # G032 (B2-3): a position with no close since its entry (no mark at all) is counted at its ledger cost so the
    # weekly buys and the trims are not skipped without a word. One such position at most MAX_ESTIMATED_SHARE of
    # the total: the total is PARTLY_ESTIMATED and the rules run on it (the BUY evidence says so); more than one,
    # or a larger share: no TRIM / BUY on a guessed total, and the WATCH DATA rows say so.
    estimated, skip_text = {}, None
    if total is None:
        est = {s: p["invested_inr"] * p["fraction"] for s, p in state["positions"].items() if marks.get(s) is None}
        part = state["cash"] + sum(m["value"] for m in marks.values() if m) + sum(est.values())
        if len(est) == 1 and part > 0 and sum(est.values()) / part <= MAX_ESTIMATED_SHARE:
            total, estimated = part, est
            notes.append("PARTLY_ESTIMATED: the model value counts " + ", ".join(
                f"{s} at its ledger cost Rs {v:,.0f}" for s, v in est.items()) + " (no close since its entry); trims "
                "and weekly buys run on that total (G032)")
        else:
            skip_text = "weekly buys and trims not run: " + ", ".join(sorted(est)) + " cannot be valued"
            notes.append(f"{skip_text} (no close since entry; G032)")

    def meta(sym):
        r = rows.get(sym) or (ctx.get("outside") or {}).get(sym) or {}          # 01-1: held, no longer in the list
        return {"symbol": sym, "name": r.get("name"), "rank": r.get("rank"), "prev_rank": r.get("prev_rank"),
                "sector": r.get("sector"), "industry": r.get("industry")}

    def sector_ev(sym):
        r = rows.get(sym) or {}
        out = []
        for v in ctx.get("sector_views") or []:
            if v["sector"] == r.get("sector") and (v.get("industry") in (None, r.get("industry"))):
                out.append(_ev("SECTOR", f"{', '.join(v['papers'])}: {v['view']} view on {v['sector']}"
                               f"{' / ' + v['industry'] if v.get('industry') else ''} (context only, D19).",
                               v.get("source_ref") or "newspapers", v.get("edition_date")))
        return out[:2]

    def call_ev(sym):
        return [_ev("NEWSPAPER", f"{c['paper']} {c.get('page_label') or 'p.' + str(c.get('page'))}: "
                                 f"{c.get('call_text') or c.get('call')} call{newsfeed.futures_text(c)}"
                                 f"{' by ' + c['expert'] if c.get('expert') else ''} (shown for context; no rank "
                                 "weight until the scorecard qualifies, D18).", f"{c['paper']} newspaper", None)
                for c in (ctx.get("calls") or {}).get(sym, [])][:2]

    def flag_ev(fl):
        out = []
        for f in fl:
            for e in f.get("evidence", [])[:3]:
                kind = "OFFICIAL" if e.get("source_kind") == "official" else "NEWSPAPER"
                txt = e.get("title") or e.get("source_ref") or e.get("source")
                pub = (e.get("published_ist") or "")[:10] or None
                out.append(_ev(kind, f"{f['type']} ({f['level']}): {txt}", e.get("source") or "red flag", pub))
        return out

    def emit(sym, action, rule, reason, evidence, blocked=(), order=None, signal=None):
        """signal (P12-1): the earlier close a caught-up stop-loss fired on; else the close of this run."""
        a = {**meta(sym), "action": action, "rule": rule, "reason": reason[:240], "evidence": evidence,
             **base, **({"signal_at": f"close {signal}"} if signal else {}), "blocked_by": list(blocked)}
        if ctx["paused"] and action in ("SELL", "TRIM"):
            a.update(action="WATCH", blocked_by=["PAUSED"],
                     reason=f"Paused (kill switch): would be {action} - {reason}"[:240])
            order = None
        actions.append(a)
        if order:
            orders.append({"event": "ORDER", "order_id": led.order_id(signal or asof, order["side"], sym), "symbol": sym,
                           "rule": rule, "reason": reason[:240], "signal_date": signal or asof, "execute_date": ex,
                           "sector": (rows.get(sym) or {}).get("sector"), **order})

    selling = set()
    hold_rank = int(sr["hold_rank"])
    # G033: weekly checks in a row with a data gap (WATCH DATA in place of the rank exit) = the earlier consecutive
    # weekly files that list the stock (pipeline.data_gap_weeks) + this one; decide() reports this week's in data_gaps
    gap_weeks = ctx.get("data_gap_weeks") or {}
    data_gaps = ctx["data_gaps"] if isinstance(ctx.get("data_gaps"), list) else []

    def weekly_count(sym):
        return int(gap_weeks.get(sym) or 0) + 1

    def suspected_row(sym, susp, watched):
        if susp and not watched:                    # a WATCH DATA row above already carries the flag
            emit(sym, "WATCH", "D20", "Suspected red flag (" + ", ".join(sorted({f["type"] for f in susp})) +
                 "): held, no forced sale; no new buys until it is confirmed or cleared.",
                 flag_ev(susp) + [_ev("RULE", "SUSPECTED blocks new buys; CONFIRMED needs an official item, two "
                                              "papers or a hard event (D20).", src, asof)],
                 blocked=["SUSPECTED_RED_FLAG"])

    late_stops = ctx.get("missed_stops") or {}

    def late_stop(sym):
        """P12-1: sell on the stop-loss of a close that no run recorded, or whose price came late (LA03-3); the order says which close
        and why it comes late."""
        s = late_stops[sym]
        emit(sym, "SELL", "D22b", f"{s['reason']} This was on {s['date']}; {s['why']}, so it sells at the "
             "next open.", s["evidence"], signal=s["date"],
             order={"side": "SELL", "fraction": 1.0, "catch_up": made_up_for(s["why"], s["date"])})
        selling.add(sym)

    for sym, pos in sorted(state["positions"].items()):
        if (sym, "SELL") in pending:
            # 01-5: an exit ordered by an earlier run and not filled yet is shown (never a second order) and its slot
            # counts as free, as when the same flag is found this evening (the BUY waits for the fill: process_fills)
            o = next(o for o in state["pending"] if (o["symbol"], o["side"]) == (sym, "SELL"))
            rule = o.get("rule") or "DATA"
            emit(sym, "WATCH", rule, f"Exit already ordered by the model (rule {rule}, close of "
                 f"{o.get('signal_date') or 'an earlier day'}): it sells at the first open from {o.get('execute_date') or ex}"
                 ". No second order.",
                 [_ev("RULE", o.get("reason") or "SELL order waiting for its fill in the paper ledger.", src,
                      o.get("signal_date"))] + flag_ev(flags.get(sym, [])))
            selling.add(sym)
            continue
        m, r, fl = marks.get(sym), rows.get(sym), flags.get(sym, [])
        conf = [f for f in fl if f["level"] == "CONFIRMED"]
        susp = [f for f in fl if f["level"] != "CONFIRMED"]
        if conf:
            emit(sym, "SELL", "D22c", "Confirmed red flag (" + ", ".join(sorted({f["type"] for f in conf})) +
                 "): sell at the next open, whatever the rank.",
                 flag_ev(conf) + [_ev("RULE", "A CONFIRMED red flag is a sell at the next open (D20, D22c).", src, asof)],
                 order={"side": "SELL", "fraction": 1.0})
            selling.add(sym)
            continue
        if (m is None or not m["fresh"]) and sym in late_stops:
            late_stop(sym)
            continue
        if m is None or not m["fresh"]:
            # 01-6: the row carries a SUSPECTED flag, and at the weekly check the missing close counts as a data gap (G033)
            gap_txt = ""
            if ctx["weekly"]:
                n_week = weekly_count(sym)
                data_gaps.append({"symbol": sym, "weekly_checks": n_week, "reasons": ["STALE_PRICES"]})
                gap_txt = (f" Weekly check {n_week} with this gap"
                           + (" - review by hand." if n_week > REVIEW_BY_HAND_AFTER else "."))
            left = r is None and sym in (ctx.get("outside") or {})
            emit(sym, "WATCH", "DATA", (f"No price for {sym} on {asof} and it is no longer in the Nifty 500 list: stop-loss, "
                                        "trim and rank exit cannot be checked. Check this stock by hand" if left else
                                        f"No close for {sym} on {asof}: stop-loss"
                                        + (", trim and rank exit" if ctx["weekly"] else " and trim")
                                        + " not checked today")
                 + (f"; {skip_text}"[:120] + "." if skip_text and m is None else ".") + gap_txt,
                 [_ev("DATA", "Last stored close " + (m["close_date"] if m else "none") + "."
                      + (" Counted at its ledger cost in the model value (PARTLY_ESTIMATED, G032)." if sym in estimated
                         else ""), src, asof)] + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
            continue
        # an unadjusted demerger between the entry and today: the adjusted series falls on the ex-date without a
        # loss to the holder (W3a). Fail closed means no invented SELL: the stop-loss is not checked across it.
        entry_of = getattr(ps, "entry", None)      # a store without a manifest has no demerger flags
        store_dem = price_mod.demerger_dates(entry_of(sym) if entry_of else {})
        row_dem, row_bare = _row_demergers(r)
        dem = sorted({d for d in store_dem + row_dem if pos["entry_date"] < d <= asof})
        # G001 phase 1: an ex-date inside the 253-session window ending today puts the false fall into the rank
        # lookback (bought before or after it): the weekly rank exit is not checked (WATCH DATA, no order)
        own = sorted(bars_by_date(ps, sym, asof))
        lb = int(ctx.get("lookback_sessions") or LOOKBACK_SESSIONS)
        w_from = own[-lb] if len(own) >= lb else (own[0] if own else "")
        rank_dem = sorted({d for d in store_dem if w_from <= d <= asof} | {d for d in row_dem if d <= asof})
        rank_guard = bool(ctx["weekly"] and (rank_dem or row_bare))
        # G034 (B2-3): a corporate-action residual above 12% after the entry gates the stop-loss, the peak and the trim
        # until a reviewed row clears it. G158 (AR-E17, D83: ADJUST, don't gate): a DIVIDEND / RIGHTS amount NSE's text
        # gives is adjusted (entry and peak x its factor); only an UNREAD amount gates, and only while its ex-date is
        # within the last cash_event_unread_watch_sessions of the stock's own bars - then the stop compares again
        entry_of_sym = entry_of(sym) if entry_of else {}
        cadj = price_mod.cash_adjustments(ps, sym, entry_of_sym)
        n_unread = int(ctx.get("cash_event_unread_watch_sessions")
                       or price_mod.CASH_EVENT_UNREAD_WATCH_SESSIONS_DEFAULT)
        u_from = own[-n_unread] if len(own) >= n_unread else (own[0] if own else "")
        jumps = set(price_mod.unexplained_dates(entry_of_sym))          # 07-2: no listed event explains the jump
        other_ev = [(d, "unexplained jump" if d in jumps else "corporate-action residual")
                    for d in price_mod.residual_dates(entry_of_sym)
                    if pos["entry_date"] < d <= asof and d not in dem]
        other_ev += [(c["ex_date"], ("dividend" if c["kind"] == "DIVIDEND" else "rights issue") + " (amount not read)")
                     for c in cadj["unread"] if pos["entry_date"] < c["ex_date"] <= asof and c["ex_date"] >= u_from
                     and c["ex_date"] not in dem]
        other_ev.sort()
        ev_txt = "; ".join(f"{lab} {d}" for d, lab in other_ev)
        jumped = any(lab == "unexplained jump" for _, lab in other_ev)
        read = [c for c in cadj["read"] if pos["entry_date"] < c["ex_date"] <= asof]
        f_all = 1.0
        for c in read:
            f_all *= c["factor"]
        entry_adj = m["entry"] * f_all
        high_adj = m["high"]
        if read:
            # the peak since entry: each close x the factors of the read ex-dates after it (up to today)
            high_adj = max(b["close"] * _factor_after(read, b["date"], asof)
                           for b in [*bars_by_date(ps, sym, asof).values(), *lost_closes(ps, sym, asof)]
                           if b["date"] >= pos["entry_date"] and b.get("close"))
        adj_txt = ("; ".join(f"{c['ex_date']} {c['kind']} x{c['factor']:.6f}" for c in read) if read else "")
        e_stop = entry_adj * (1 - sr["stop_loss_from_entry_pct"] / 100)
        t_stop = high_adj * (1 - sr["stop_loss_from_high_pct"] / 100)
        if not dem and not other_ev and (m["close"] <= e_stop + 1e-9 or m["close"] <= t_stop + 1e-9):
            which = ("entry" if m["close"] <= e_stop + 1e-9 else "high")
            if which == "entry":
                reason = (f"Close {m['close']:.2f} is {_pct(100 * (1 - m['close'] / entry_adj))} below the entry "
                          f"{entry_adj:.2f}" + (f" (dividend / rights adjusted x{f_all:.6f})" if read else "")
                          + f" (stop {sr['stop_loss_from_entry_pct']}%).")
            else:
                reason = (f"Close {m['close']:.2f} is {_pct(100 * (1 - m['close'] / high_adj))} below the highest "
                          f"close since entry {high_adj:.2f}" + (" (dividend / rights adjusted)" if read else "")
                          + f" (trailing stop {sr['stop_loss_from_high_pct']}%).")
            emit(sym, "SELL", "D22b", reason,
                 [_ev("PRICE", f"Entry open {m['entry']:.2f} on {pos['entry_date']}, highest close {m['high']:.2f}, "
                               f"close {m['close']:.2f} (split/bonus adjusted).", src, asof)]
                 + ([_ev("PRICE", f"dividend / rights adjusted (G158): {adj_txt}; entry {entry_adj:.2f}, highest "
                                  f"close {high_adj:.2f} (factor 1 - amount / previous close, from NSE's "
                                  f"corporate-action text).", src, asof)] if read else [])
                 + [_ev("RULE", "Stop-loss: 18% below entry or 20% below the highest close since entry; sell at the "
                                "next open. The LTCG delay never applies.", src, asof)],
                 order={"side": "SELL", "fraction": 1.0})
            selling.add(sym)
            continue
        if sym in late_stops:
            late_stop(sym)
            continue
        delayed = False
        if ctx["weekly"] and not rank_guard:
            rank = (r or {}).get("rank")
            if r is None or (r.get("decision") != "INSUFFICIENT_DATA" and (rank is None or rank > hold_rank)):
                why = ("it is no longer in the ranked universe" if r is None else
                       f"rank {rank} is worse than {hold_rank}" if rank is not None else
                       "it has no rank (" + ", ".join(r.get("reasons") or ["gate failed"]) + ")")
                term = _term(pos["entry_date"], ex, ctx["costs"])
                band = sr["ltcg_delay_rank_band"]
                if rank is not None and band[0] <= rank <= band[1] and term["short_term"] and \
                        not term["out_of_date"] and 0 < term["days_to_long_term"] <= sr["ltcg_delay_days"]:
                    gap = "; ".join(([f"demerger {dem[-1]}"] if dem else []) + ([ev_txt] if ev_txt else []))
                    emit(sym, "WATCH", "D22f", f"Rank {rank} (worse than {hold_rank}) but the holding turns long-term "
                         f"on {term['long_term_from']} ({term['days_to_long_term']} days): the rank exit waits for LTCG."
                         # last audit 1 (LA02-8): this row ends the work on the stock, so it says what was not looked at
                         + (f" Stop-loss and trim not checked across {gap}"[:110] + "." if gap else ""),
                         [_ev("RANK", f"Rank {rank} at the weekly check.", src, asof),
                          _ev("RULE", "Tax-aware delay only for rank exits ranked 41-50 within 30 days of 12 months; "
                                      "never for stop-loss or red flags.", src, asof)]
                         + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
                    if dem or other_ev:
                        continue
                    delayed = True                  # audit 1 (P2-7): only the rank exit waits; the trim below goes ahead (D22d)
                else:
                    emit(sym, "SELL", "D22a", f"Weekly check: {why}; sell at the next open.",
                         [_ev("RANK", f"Rank {rank if rank is not None else 'none'} (previous "
                                      f"{(r or {}).get('prev_rank') or 'not recorded'}), hold buffer {hold_rank}.", src, asof),
                          _ev("RULE", "Rank exit at the weekly check: rank worse than 40 (D22a).", src, asof)]
                         + sector_ev(sym), order={"side": "SELL", "fraction": 1.0})
                    selling.add(sym)
                    continue
        watched = delayed
        gap_reasons = None
        if ctx["weekly"] and not rank_guard and r is not None and r.get("decision") == "INSUFFICIENT_DATA":
            gap_reasons = [str(x) for x in r.get("reasons") or []] or ["no reason given"]
        if rank_guard or gap_reasons:
            n_week = weekly_count(sym)
            week_txt = f" Weekly check {n_week} with this gap" + (" - review by hand." if n_week > REVIEW_BY_HAND_AFTER
                                                                  else ".")
        if gap_reasons:
            # G033 (B2-3; Jay's choice #4 (a), D82): never a silent skip and never an automatic exit
            # G160 (AR-E18): an unadjusted demerger after the entry (outside the rank window) goes into this ONE row
            dem_txt = (f" Demerger {dem[-1]}: stop-loss and trim not checked across it - check the cost basis."
                       if dem else "")
            # G160 review M5: the demerger sentence and the weekly counter come first in the 240-character budget;
            # the gap reasons are cut to fit
            gap_cap = max(60, min(150, 240 - 1 - len(dem_txt) - len(week_txt)))
            emit(sym, "WATCH", "DATA", f"Data gap - rank exit not checked ({', '.join(gap_reasons)})"[:gap_cap] + "."
                 + dem_txt + week_txt
                 + ((f" Unexplained jump {other_ev[-1][0]}: check for a split or bonus." if jumped else
                     f" Stop-loss and trim not checked across {ev_txt}"[:80] + ".") if other_ev else ""),
                 [_ev("DATA", f"Decision INSUFFICIENT_DATA at the weekly check ({', '.join(gap_reasons)}); missing "
                              f"{', '.join(r.get('missing') or []) or 'not listed'}.", src, asof)]
                 + ([_ev("DATA", f"Store flag DEMERGER_UNADJUSTED {', '.join(dem)} (NSE gives no demerger ratio): the "
                                 "stop-loss (D22b) and trim (D22d) are not checked across it (G001, G160).", src, asof)]
                    if dem else [])
                 + [_ev("RULE", "The weekly rank exit (D22a) needs a rank: not checked while the data gap lasts, never "
                                f"an automatic exit; after {REVIEW_BY_HAND_AFTER} weekly checks review it by hand. "
                                "Stop-loss, trim and a confirmed red flag still apply (G033).", src, asof)]
                 + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
            data_gaps.append({"symbol": sym, "weekly_checks": n_week, "reasons": gap_reasons})
            watched = True
            if other_ev or dem:
                continue                            # G034 / G158 / G160: no trim (and no second row) across the event
        if rank_guard:
            when = ", ".join(rank_dem) or "under review"
            data_gaps.append({"symbol": sym, "weekly_checks": n_week, "reasons": ["DEMERGER_UNADJUSTED_REVIEW"]})
            # G159 review M1: the row flag is published for the price-history span (260), a little longer than the
            # rank lookback (253); the conservative WATCH stays for those sessions, and the text says which span
            ph_n = int(ctx.get("price_history_sessions") or PRICE_HISTORY_SESSIONS)
            span_txt = (f"in the {lb}-session rank lookback" if all(d >= w_from for d in rank_dem) else
                        f"in the price history span: rank lookback {lb} / published {ph_n} sessions")
            emit(sym, "WATCH", "DATA", f"Rank exit not checked: unadjusted demerger {when} ({span_txt}, D22a not "
                 f"applied)"
                 + ("; stop-loss and trim not checked across it - check the cost basis." if dem else
                    "; held until the price series is corrected.") + week_txt,
                 [_ev("DATA", f"Demerger {when} not adjusted in the price series (store flag DEMERGER_UNADJUSTED / "
                              f"row reason DEMERGER_UNADJUSTED_REVIEW; NSE gives no demerger ratio); rank "
                              f"{(r or {}).get('rank') if (r or {}).get('rank') is not None else 'none'}, decision "
                              f"{(r or {}).get('decision') or 'no row'} at the weekly check.", src, asof),
                  _ev("RULE", "Weekly rank exit (D22a) not checked while an unadjusted demerger is inside the rank "
                              f"lookback or the published price history ({span_txt}); stop-loss (D22b) and trim "
                              "(D22d) not checked across the ex-date. A confirmed red flag (D22c) still sells (G001, "
                              "G159).", src, asof)]
                 + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
            if dem or other_ev:
                continue
            watched = True                          # bought after the ex-date: the trim below is still valid
        elif dem:
            emit(sym, "WATCH", "DATA", f"Demerger on {dem[-1]}: the stop-loss cannot be checked across it; check "
                 f"the cost basis. The price series is not adjusted for the demerger, so the fall on that date is "
                 f"not a loss.",
                 [_ev("DATA", f"Store flag DEMERGER_UNADJUSTED {', '.join(dem)} (NSE gives no demerger ratio); entry "
                              f"open {m['entry']:.2f} on {pos['entry_date']}, close {m['close']:.2f} on {asof} are on "
                              f"different sides of it.", src, asof),
                  _ev("RULE", "Stop-loss (D22b) and trim (D22d) compare prices from before and after the demerger: "
                              "not checked until the cost basis is corrected. A confirmed red flag (D22c) still "
                              "applies; the weekly rank exit (D22a) is not checked while the demerger is inside the "
                              "rank lookback (G001).", src, asof)]
                 + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
            continue
        elif other_ev:
            emit(sym, "WATCH", "DATA", f"Stop-loss and trim not checked across {ev_txt}"[:150 if jumped else 170] + (
                 ": check for a split or bonus NSE's list leaves out before you sell." if jumped else
                 ": the price series is not adjusted for it, so the drop on that date is not a loss."),
                 [_ev("DATA", f"Unadjusted event after the entry ({ev_txt}); entry open {m['entry']:.2f} on "
                              f"{pos['entry_date']}, highest close {m['high']:.2f}, close {m['close']:.2f}; only splits "
                              "and bonuses are adjusted in the series.", src, asof),
                  _ev("RULE", "Stop-loss (D22b), the 20%-from-high peak and trim (D22d) are not compared across a "
                              "corporate-action residual above 12% until a reviewed factor row adjusts the series, nor "
                              f"across a dividend / rights amount NSE's text does not give for {n_unread} sessions; a "
                              "read amount is adjusted automatically. A confirmed red flag (D22c) still sells "
                              "(G034, G158).", src, asof)]
                 + flag_ev(susp), blocked=["SUSPECTED_RED_FLAG"] if susp else ())
            continue
        if total is not None and total > 0:
            w = 100 * m["value"] / total
            # a TRIM already ordered and not yet filled is not ordered again (audit 9 Dec 2026, CODE-14: a trim
            # whose fill day had no open price was ordered a second time the next day). A pending TRIM never
            # hides a SELL: the red-flag, stop-loss and rank-exit checks above have already run.
            if w > sr["trim_above_weight_pct"] and (sym, "TRIM") not in pending:
                frac = 1 - sr["trim_to_weight_pct"] / w
                min_inr = ctx["min_order_inr"] if ctx.get("min_order_inr") is not None else order_size.min_order_inr()
                small = order_size.too_small(m["value"] * frac, m["close"], min_inr)
                if small:
                    # TR-1 churn guard + G174 (MB-1): back to 10% a holding just above the line would be trimmed by a
                    # sliver over and over. Below one share or the minimum order -> information only
                    emit(sym, "WATCH", "D22d", f"The position is {_pct(w)} of the model portfolio, above "
                         f"{sr['trim_above_weight_pct']}%, but the trim back to {sr['trim_to_weight_pct']}% is too small "
                         "(less than one share or the minimum order): no order.",
                         [_ev("RULE", f"Trim above {sr['trim_above_weight_pct']}% (weight {_pct(w)} at the close): "
                                      f"worth Rs {m['value'] * frac:,.0f}, one share is {m['close']:.2f}; {small}.",
                              src, asof)])
                else:
                    emit(sym, "TRIM", "D22d", f"The position is {_pct(w)} of the model portfolio, above "
                         f"{sr['trim_above_weight_pct']}%: trim back to {sr['trim_to_weight_pct']}%.",
                         [_ev("RULE", f"Trim above {sr['trim_above_weight_pct']}% (weight {_pct(w)} at the close).", src, asof),
                          _ev("RANK", f"Rank {(r or {}).get('rank')}: the trim is about risk, not a weaker view.", src, asof)]
                         + flag_ev(susp), order={"side": "TRIM", "fraction": round(frac, 6)})
                    suspected_row(sym, susp, watched)       # 01-6: the trim goes ahead, the flag keeps its own row
                    continue
        if ctx["weekly"] and not delayed and isinstance(ctx.get("profit_review"), dict):
            # D22e (ST7-8, G035): weekly profit sell-review; never an order. SELL / TRIM rows above `continue` first
            pr = profit_review(pos, m, asof, ex, ctx["costs"], ctx["profit_review"],
                               liquidity_bucket((ctx.get("liq_rank") or {}).get(sym)))
            if pr and pr["out_of_date"]:
                notes.append(f"D22e profit review not checked for {sym}: a cost or tax constant is out of date "
                             "(costs_tax.json)")
            elif pr and pr["meets"]:
                emit(sym, "WATCH", "D22e", f"Profit review, no forced sale: net {pr['net_pct']:.2f}% after costs and "
                     f"tax if sold at the close, at or above the {pr['goal_daily_pct']}%/day goal since entry ({pr['goal_pct']:.2f}% "
                     f"over {pr['days']} days). Your call: keep or book.",
                     [_ev("PRICE", f"Model holding since {pos['entry_date']}: cost Rs {pr['cost']:,.0f}, value Rs "
                                   f"{pr['value']:,.0f} at the close {m['close']:.2f}; gain {pr['gain']:,.0f} - buy "
                                   f"charges {pr['buy_cost']:,.0f} - sell costs {pr['sell_cost']:,.0f} - tax "
                                   f"{pr['tax']:,.0f} ({pr['term']} {100 * pr['rate']:g}% x {1 + pr['cess']:g} on the "
                                   f"gross gain, no exemption assumed) = net {pr['net']:,.0f}.", src, asof),
                      _ev("RULE", f"D22e: a holding ahead of your compound {pr['goal_daily_pct']}%/day goal (D7) after "
                                  "costs and tax is shown for review at the weekly check; never an order, no fixed "
                                  "take-profit (D23). Dividends not counted (price gain only).", src, asof)])
        suspected_row(sym, susp, watched)

    held_after = {s for s in state["positions"] if s not in selling}
    pend_buys = [o for o in state["pending"] if o["side"] == "BUY"]
    # G141 (B2-3): stocks NSE's fresh Nifty 500 list no longer has (prices.universe_removed;
    # the key None = the removed list was not complete, so every stock) or whose row carries the pipeline's reason
    removed = ctx.get("universe_removed") or {}

    def left_universe(sym, r):
        if "UNIVERSE_REMOVED_PENDING_REVIEW" in [str(x) for x in (r.get("reasons") or []) + (r.get("flags") or [])]:
            return removed.get(sym) or removed.get(None) or "the last check"
        if sym in removed or None in removed:
            return removed.get(sym) or removed.get(None) or "the last check"
        return None
    # top-20 stocks with a red flag: WATCH (not held)
    for sym, r in sorted(rows.items(), key=lambda kv: kv[1].get("rank") or 10 ** 6):
        if r.get("rank") is None or r["rank"] > int(sr["buy_top_n"]) or sym in state["positions"]:
            continue
        fl = flags.get(sym, [])
        if fl:
            lvl = "CONFIRMED" if any(f["level"] == "CONFIRMED" for f in fl) else "SUSPECTED"
            emit(sym, "WATCH", "D20", f"{lvl.title()} red flag (" + ", ".join(sorted({f['type'] for f in fl})) +
                 f"): rank {r['rank']} but no new buy until it is cleared.",
                 flag_ev(fl) + [_ev("RULE", "Any red flag (SUSPECTED or CONFIRMED) blocks new buys (D20).", src, asof)],
                 blocked=[f"{lvl}_RED_FLAG"])
        elif left_universe(sym, r):
            day = left_universe(sym, r)
            whole = sym not in removed and None in removed
            emit(sym, "WATCH", "D21", f"Rank {r['rank']} but " + ("NSE's fresh Nifty 500 list changed and the removed "
                 "stocks are not all named" if whole else f"it left the Nifty 500 in NSE's list of {day}")
                 + " - review: no new buy until the reviewed universe file is merged.",
                 [_ev("DATA", f"niftyindices Nifty 500 list read {day}, against the committed "
                              "engine/config/universe/nifty500.csv.", src, asof),
                  _ev("RULE", "The model's universe is the Nifty 500 (D12, AD11): a stock NSE has removed gets no new "
                              "BUY until the reviewed config change merges; a held stock keeps its sell rules (G141).",
                      src, asof)], blocked=["UNIVERSE_REMOVED_PENDING_REVIEW"])
    if ctx["weekly"] and not ctx["paused"] and not ctx["no_new_buys"] and total is not None:
        cap_n = order_size.position_limits(sr)[1]
        sectors = {}
        # audit #3 A10: a waiting BUY of a stock that is in no row any more still counts in the sector its order names
        for s, own in [(s, state["positions"].get(s)) for s in held_after] + [(o["symbol"], o) for o in pend_buys]:
            sec = (rows.get(s) or {}).get("sector") or (own or {}).get("sector")
            sectors[sec] = sectors.get(sec, 0) + 1
        free = int(sr["positions"]) - len(held_after) - len(pend_buys)
        value = round(total * sr["position_weight_pct"] / 100, 2)
        for sym, r in sorted(rows.items(), key=lambda kv: kv[1].get("rank") or 10 ** 6):
            if free <= 0:
                break
            if r.get("decision") != "BUY" or sym in state["positions"] or (sym, "BUY") in pending:
                continue
            if flags.get(sym):
                continue        # any red-flag row (SUSPECTED or CONFIRMED) blocks the buy; WATCH D20 was emitted above
            if left_universe(sym, r):
                continue        # G141: WATCH D21 UNIVERSE_REMOVED_PENDING_REVIEW was emitted above
            sec = r.get("sector")
            if sec is None or sectors.get(sec, 0) + 1 > cap_n:
                emit(sym, "WATCH", "D21", f"Rank {r['rank']} but {sec or 'its sector'} already has "
                     f"{sectors.get(sec, 0)} of the model's 20 positions ({sr['sector_cap_pct']}% cap).",
                     [_ev("SECTOR", f"Sector cap {sr['sector_cap_pct']}% = {cap_n} positions of "
                                    f"{sr['position_weight_pct']}%.", src, asof)], blocked=["SECTOR_CAP"])
                continue
            p = (r.get("components") or {}).get("price") or {}
            emit(sym, "BUY", "D21", f"Rank {r['rank']} (top {sr['buy_top_n']}) at the weekly check; every gate "
                 f"passes; {sec} at {sectors.get(sec, 0) + 1} of {cap_n} positions after the buy.",
                 [_ev("RANK", f"Rank {r['rank']} (previous {r.get('prev_rank') or 'not recorded'}); quality "
                              + (f"score {(r.get('components') or {}).get('quality_score')} "
                                 + ("(own score from profit, equity and debt), " if (r.get('components') or {}).get('quality_parts') else
                                    f"({len((r.get('components') or {}).get('quality_members') or [])} of "
                                    f"{len((r.get('components') or {}).get('quality_applicable') or [])} NSE quality lists), ")
                                 if (r.get('components') or {}).get('quality_score') is not None else "")
                              + (f"quality percentile {(r.get('components') or {}).get('quality_pct')}, momentum "
                                 f"percentile {(r.get('components') or {}).get('momentum_pct')}."
                                 if (r.get('components') or {}).get('rank_method') == "percentile" else
                                 f"quality z {(r.get('components') or {}).get('quality_z')}, momentum z "
                                 f"{(r.get('components') or {}).get('momentum_z')}."), src, asof),
                  _ev("PRICE", f"Close {p.get('close')} above its own 200-day EMA {round(p.get('ema200') or 0, 2)}.",
                      src, asof),
                  _ev("RULE", f"Regime RISK_ON, data fresh, no red flag, {free} free slot(s) of "
                              f"{sr['positions']}; {sr['position_weight_pct']}% of the model portfolio.", src, asof)]
                 + ([_ev("DATA", "Model value PARTLY_ESTIMATED: " + ", ".join(sorted(estimated)) + " counted at its "
                         "ledger cost (no close since its entry); the position size uses that total (G032).", src,
                         asof)] if estimated else [])
                 + sector_ev(sym) + call_ev(sym), order={"side": "BUY", "value_inr": value, "fraction": 1.0,
                                                           "rank": r["rank"]})
            sectors[sec] = sectors.get(sec, 0) + 1
            free -= 1
    order_rank = {"SELL": 0, "TRIM": 1, "BUY": 2, "WATCH": 3}
    actions.sort(key=lambda a: (order_rank[a["action"]], a["rank"] if a["rank"] is not None else 10 ** 6, a["symbol"]))
    return actions, orders
