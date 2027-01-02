"""Per-strategy paper sub-ledgers (RN-3: G068 PLAN-5 / O035, G153 Jay S10, G164 / G165 research settings).

Plain words: every BUY strategy of engine/config/algo.json (every status, the research settings included) gets its
own paper account on a Rs 10 lakh notional (model.json paper_ledger.start_value_inr, as the backtest). The EVENING
run walks it forward on each new close with exactly the backtest's rules (engine/algo/algo_backtest.simulate):
  1. paper orders from an earlier close fill at the next session's open: exits first (a SCALE_OUT order sells its
     fraction, G165), then buys in signal-strength order. A buy is sized so that its stop loses 1% of the account's
     value at the previous close, capped at 10% of it (algo.json sizing) and by free cash; less than Rs 1,000 free
     -> SKIPPED_NO_CASH (never leveraged, step 12 F2-3). A buy whose open is at or below its stop, or with no bar,
     is cancelled. Costs: costs_tax.trade_cost on every fill (engine/config/costs_tax.json; slippage = assumption).
  2. the close marks every position; the strategy's own exits (stop, trailing stop, target, signal reversal, time
     exit, scale-out) are checked on the close and become paper orders for the next open (algo.json exit_checks).
  3. today's entry signals of the strategy (not blocked by regime, pause, no-new-buys or a red flag - the live hard
     rules) become paper BUY orders, as many as the free position slots (max_positions) allow.
A split or bonus re-bases the whole adjusted series: positions and pending orders are multiplied by the store's own
factor first (event REBASE, 04-1). A factor that is not known freezes the position (data_check: valued at its last known
close, no exit, no fill) and cancels a pending BUY (DATA_CHECK) - never a stop read off a changed price basis. The same
for a demerger ex-date without a reviewed factor (AS-39); with one the levels are re-based like a split.
On a dividend or rights ex-date the stop, target and highest close fall by the payout (G158, 04-2) and a position held at
the close before it is credited the dividend in cash (backtest rule 6C-M1; event DIVIDEND; rights are not credited).
Idle cash earns the point-in-time 91-day T-bill yield from costs_tax.json (costs_tax.cash_yield_on), as the backtest.
Pre-tax: tax is not deducted here (the backtest's trade metrics are pre-tax too).

Storage: branch paper-ledger algo/subledgers.json (one JSON side file, written by the evening run only - the morning
run reads it and never writes it). Each strategy's book keeps a state snapshot (cash, positions, pending orders,
closed trades) and an append-only event list hash-chained exactly like the model ledger (engine/decision/ledger.py:
{seq, prev, event, ..., sha = sha256(prev + canonical body)}). A broken chain marks that book BROKEN: shown, never
advanced again until repaired (fail closed). A re-run on a close already processed changes nothing (idempotent).

Streak alarm (G153, Jay S10): the current losing streak (closed paper trades with net <= 0 after costs, newest
first) against the backtest's losing-streak figures of the same strategy (algo_stats.json next_open.losing_streak):
above p95 -> AMBER, above the maximum and the p95 -> RED (G274). A watch note only: it never changes a strategy's status (Jay decides).

MODEL only: these are paper results of a rule, never Jay's holdings; latest.json carries only the summary (no
quantity). No order is ever sent (AD8).
"""
from __future__ import annotations

import copy
import datetime as dt
import math

from . import rebase as RB

FILE = "algo/subledgers.json"
SCHEMA = "algo-subledgers-1.0"
MIN_VALUE_INR = 1000.0          # as algo_backtest.simulate: less than Rs 1,000 free = no position
EVENTS = ("ORDER", "FILL", "CANCEL", "REBASE", "DIVIDEND", "RENAME")
BASIS = ("paper, model only (never Jay's holdings); after costs (costs_tax.trade_cost) and with dividends, "
         "pre-tax; fills at the next open after the signal close; algo.json sizing on the notional")


# ============================================================================ hash chain (engine/decision/ledger.py)
def _led():
    from decision import ledger as led          # engine/ on sys.path in every caller (pipeline, tests, CLI)
    return led


def chain_ok(events: list[dict]) -> str | None:
    """None when the event list is an unbroken chain, else the reason."""
    led, prev = _led(), ""
    for n, rec in enumerate(events, start=1):
        body = {k: v for k, v in rec.items() if k != "sha"}
        if rec.get("seq") != n or rec.get("prev") != prev or rec.get("sha") != led._sha(prev, body):
            return f"event {n}: hash chain broken (edited, deleted or reordered)"
        prev = rec["sha"]
    return None


def _append(book: dict, ev: dict) -> dict:
    led = _led()
    prev = book["events"][-1]["sha"] if book["events"] else ""
    body = {"seq": len(book["events"]) + 1, "prev": prev, **ev}
    rec = {**body, "sha": led._sha(prev, body)}
    book["events"].append(rec)
    return rec


# ============================================================================ books
def new_doc() -> dict:
    return {"schema": SCHEMA, "last_asof": None, "written_by": None, "strategies": [], "books": {},
            "note": "Per-strategy PAPER sub-ledgers of the algo engine (engine/algo/subledger.py): model results of "
                    "each rule on a notional account, never Jay's holdings. Written by the evening run only."}


def new_book(sid: str, notional: float, started: str) -> dict:
    return {"strategy": sid, "status": "OK", "reason": None, "started": started, "last_asof": None,
            "notional_inr": float(notional), "cash_inr": float(notional), "nav_prev_inr": float(notional),
            "interest_inr": 0.0, "costs_inr": 0.0, "dividends_inr": 0.0, "positions": {}, "pending": [], "closed": [],
            "skipped_no_cash": 0, "events": []}


def symbols(doc: dict | None) -> set[str]:
    """Every share a book holds or has an order for, under the name in the file."""
    out = set()
    for b in ((doc or {}).get("books") or {}).values():
        out |= set((b or {}).get("positions") or {}) | {o.get("symbol") for o in (b or {}).get("pending") or []}
    return out - {None}


def load_checked(doc: dict | None) -> dict:
    """A deep copy of the stored document with every book's chain checked (a broken book -> status BROKEN). None = no file
    yet: new books. ValueError (audit 1, P5-3) for anything else that is not this file: books that ran are never started again."""
    if doc is not None and (not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("books"), dict)):
        raise ValueError(f"the stored paper books are not a {SCHEMA} file")
    if doc is not None and doc.get("last_asof") and not doc["books"]:
        raise ValueError(f"the stored file ran until {doc['last_asof']} but holds no paper book")
    gone = sorted(set((doc or {}).get("strategies") or []) - set((doc or {}).get("books") or {}))
    if gone:                                          # LA05-8: a book that ran is never started again at Rs 10 lakh
        raise ValueError(f"the paper book of {', '.join(gone)} is gone from the stored file")
    out = copy.deepcopy(doc) if doc is not None else new_doc()
    for sid, b in (out.get("books") or {}).items():
        why = chain_ok(b.get("events") or [])
        if why:
            b["status"], b["reason"] = "BROKEN", f"{why}; this sub-ledger is not advanced until repaired"
    return out


# ============================================================================ helpers
def _cost(side, value, day, bucket, costs):
    import costs_tax
    c = costs_tax.trade_cost(side, value, day, liquidity_bucket=bucket, constants=costs)
    return c, [f for f in c["flags"] if f.startswith("EXPIRED_RATE:")]


def _worth(p: dict, close: float) -> float:
    return p["entry_value_inr"] * p["left"] * close / p["entry_price"]


def _demerger_ex(x, after: str, upto: str) -> str | None:
    """G125 rule (live.update_open): an unadjusted demerger ex-date in (after, upto] - the adjusted series falls
    there without a loss, so nothing is decided across it. A reviewed factor takes the flag away and the series
    re-bases like a split (_rebase)."""
    for f in (x.entry.get("flags") or []) if x is not None else []:
        if f.startswith("DEMERGER_UNADJUSTED ") and len(f.split()) > 1 and after < f.split()[1] <= upto:
            return f.split()[1]
    return None


def _unknown(x, after: str, upto: str) -> str | None:
    """D154 (1): why no price across (after, upto] can be compared with the stored levels - an unadjusted demerger
    (AS-39) or a move nothing recorded explains (04-1, 07-2); None = nothing."""
    ex = _demerger_ex(x, after, upto)
    if ex:
        return f"demerger ex-date {ex}: NSE gives no ratio, so the price fall there is not a loss (factor under review)"
    res_ex = RB.residual_between(x, after, upto) if x is not None else None
    return RB.residual_text(x, res_ex) if res_ex else None


def current_losing_streak(closed: list[dict]) -> int:
    n = 0
    for t in sorted(closed, key=lambda t: (t["exit_date"], t["symbol"]), reverse=True):
        if t["net_inr"] > 0:
            break
        n += 1
    return n


def streak_level(current: int, p95, mx) -> str | None:
    """G153 / G274 (AR-A09): AMBER above the backtest's p95 streak; RED only above BOTH the backtest maximum and the
    p95 (max(worst, p95)) - so when the worst real-order streak is below the p95 (10 of 17 BUY strategies in
    algo_stats.json), a streak inside the p95 range is not RED. Else OK; None without a p95 figure. A watch note
    only: it never changes a strategy's status."""
    if not isinstance(p95, int):
        return None
    if isinstance(mx, int) and current > max(mx, p95):
        return "RED"
    return "AMBER" if current > p95 else "OK"


LEVELS = ("entry_price", "stop", "stop0", "target", "high_close", "last_close", "effective_stop")


def _rename(book: dict, renames: dict, day: str) -> None:
    """audit 1 (P5-1): a held or ordered share goes on under its new symbol. The event list says so and keeps the old name in
    its old lines. A book that holds both names keeps them apart: the old one has no prices and stays frozen."""
    for old in sorted(symbols({"books": {"b": book}}) & set(renames)):
        new = renames[old]
        if new in symbols({"books": {"b": book}}):
            continue
        if old in book["positions"]:
            book["positions"][new] = book["positions"].pop(old)
        for o in book["pending"]:
            if o["symbol"] == old:
                o["symbol"] = new
        _append(book, {"event": "RENAME", "strategy": book["strategy"], "symbol": old, "new_symbol": new, "date": day})


def _rebase(book: dict, d, day: str) -> None:
    """04-1: move the stored levels of the book onto today's price basis before anything is compared with a price."""
    asof = book["last_asof"]
    for sym in sorted(book["positions"]):
        p, x = book["positions"][sym], d.series.get(sym)
        p.pop("data_check", None)                     # judged again on every run
        # a book written before last_date was kept: the recorded factors after its last session alone
        k, note = RB.factor(x, p["last_date"], p["last_close"]) if p.get("last_date") else RB.factor(x, asof, None)
        if k is None:
            p["data_check"] = note
        elif k != 1.0:
            for f in LEVELS:
                if p.get(f) is not None:
                    p[f] *= k
            _append(book, {"event": "REBASE", "strategy": book["strategy"], "symbol": sym, "date": day,
                           "factor": round(k, 8), "reason": note})
    keep = []
    for o in book["pending"]:
        if o["side"] != "BUY":
            keep.append(o)
            continue
        k, note = RB.factor(d.series.get(o["symbol"]), o["signal_date"], o.get("ref_close"))
        if k is None:
            _append(book, {"event": "CANCEL", "strategy": book["strategy"], "order_id": o["order_id"],
                           "symbol": o["symbol"], "date": day, "reason": "DATA_CHECK", "note": note})
            continue
        if k != 1.0:
            for f in ("stop", "target", "ref_close"):
                if o.get(f) is not None:
                    o[f] *= k
            _append(book, {"event": "REBASE", "strategy": book["strategy"], "order_id": o["order_id"],
                           "symbol": o["symbol"], "date": day, "factor": round(k, 8), "reason": note})
        keep.append(o)
    book["pending"] = keep


def _payouts(book: dict, d, day: str, prev_day: str | None) -> None:
    """04-2: dividend / rights ex-dates up to this session, before its fills (a buy at today's open is ex-dividend, a
    sale at today's open still had the shares). entry_price / stop0 keep the money really paid and risked; cash_k carries
    the payouts for the exit rules."""
    for sym in sorted(book["positions"]):
        p, x = book["positions"][sym], d.series.get(sym)
        if x is None or p.get("data_check") or x.pos.get(day) is None:
            continue
        after = p.get("last_date") or prev_day or p["entry_date"]
        for c in RB.cash_between(x, after, day):
            if c["kind"] == "DIVIDEND":
                cr = _worth(p, p["last_close"]) * c["share"]
                book["cash_inr"] += cr
                book["dividends_inr"] = book.get("dividends_inr", 0.0) + cr
                p["legs_net_inr"] += cr
                p["legs_r"] += p["left"] * p["last_close"] * c["share"] / (p["entry_price"] - p["stop0"])
                _append(book, {"event": "DIVIDEND", "strategy": book["strategy"], "symbol": sym, "date": day,
                               "ex_date": c["ex_date"], "share_of_close": c["share"], "credited_inr": round(cr, 2)})
            for f in ("stop", "target", "high_close"):
                if p.get(f) is not None:
                    p[f] *= c["factor"]
            p["cash_k"] = p.get("cash_k", 1.0) * c["factor"]
    for o in book["pending"]:
        x = d.series.get(o["symbol"])
        if o["side"] == "BUY" and o["signal_date"] < day and x is not None:
            for c in RB.cash_between(x, o["signal_date"], day):
                for f in ("stop", "target"):
                    if o.get(f) is not None:
                        o[f] *= c["factor"]


# ============================================================================ one strategy, one session
def _session(book: dict, st: dict, eng, day: str, prev_day: str | None, *, sizing: dict, costs: dict,
             cash_rate, hits: list[dict] | None, late: bool = False) -> None:
    d = eng.d
    sid = st["id"]
    maxpos = int(st.get("max_positions") or 10)
    risk = float(sizing["risk_per_trade_pct"]) / 100
    maxw = float(sizing["max_position_weight_pct"]) / 100
    pos, pend = book["positions"], book["pending"]
    # 0. idle cash earns the sourced yield in force on the previous session (0 where not sourced)
    if prev_day and book["cash_inr"] > 0 and cash_rate is not None:
        y = cash_rate(prev_day) or 0.0
        if y:
            g = book["cash_inr"] * y * (dt.date.fromisoformat(day) - dt.date.fromisoformat(prev_day)).days / 365.0
            book["cash_inr"] += g
            book["interest_inr"] += g
    # AS-39: a position across such a date is frozen before any payout, fill, mark or exit of this session
    for sym, p in pos.items():
        why = None if p.get("data_check") else _unknown(d.series.get(sym), p.get("last_date") or prev_day or p["entry_date"], day)
        if why:
            p["data_check"] = why
    _payouts(book, d, day, prev_day)
    # 1. fills at this session's open: exits first, then buys (in the order recorded = signal strength)
    keep = []
    for o in [q for q in pend if q["side"] == "SELL"] + [q for q in pend if q["side"] == "BUY"]:
        if o["signal_date"] >= day:
            keep.append(o)
            continue
        x = d.series.get(o["symbol"])
        i = x.pos.get(day) if x is not None else None
        px = x.o[i] if i is not None else None
        if o["side"] == "SELL":
            p = pos.get(o["symbol"])
            if p is None:                             # nothing left to sell (already closed): drop the order
                continue
            if not px or p.get("data_check") or RB.residual_between(x, p.get("last_date") or p["entry_date"], day):
                # no bar, or (04-1) no fill on a price basis that is not known
                o["waited"] = int(o.get("waited") or 0) + 1
                keep.append(o)
                continue
            frac = float(o.get("fraction") or 1.0)
            value = _worth(p, px) * frac
            c, fl = _cost("sell", value, day, o["bucket"], costs)
            book["cash_inr"] += value - c["total_inr"]
            book["costs_inr"] += c["total_inr"]
            gain = value - c["total_inr"] - p["basis_inr"] * frac
            p["legs_net_inr"] += gain
            p["legs_r"] += p["left"] * frac * (px - p["entry_price"]) / (p["entry_price"] - p["stop0"])
            ev = {"event": "FILL", "strategy": sid, "order_id": o["order_id"], "side": "SELL", "symbol": o["symbol"],
                  "date": day, "adj_open": round(px, 4), "fraction": frac, "value_inr": round(value, 2),
                  "cost_inr": round(c["total_inr"], 2), "leg_net_inr": round(gain, 2)}
            if fl:
                ev["cost_status"], ev["cost_flags"] = "OUT_OF_DATE", fl
            if frac < 1.0:
                p["basis_inr"] *= 1 - frac
                p["left"] *= 1 - frac
                p["scaled"] = True
                ev["scale_out"] = True
            else:
                del pos[o["symbol"]]
                t = {"symbol": o["symbol"], "entry_date": p["entry_date"], "exit_date": day, "exit_reason": o["reason"],
                     "net_inr": round(p["legs_net_inr"], 2), "net_return_pct": round(100 * p["legs_net_inr"] / p["basis0_inr"], 4),
                     "r_multiple": round(p["legs_r"], 4), "scaled_out": bool(p.get("scaled"))}
                book["closed"].append(t)
                ev["trade_net_inr"], ev["trade_r_multiple"] = t["net_inr"], t["r_multiple"]
            _append(book, ev)
            continue
        # BUY
        if o["symbol"] in pos:
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "ALREADY_HELD"})
            continue
        if len(pos) >= maxpos:
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "MAX_POSITIONS"})
            continue
        if not px:
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "NO_BAR"})
            continue
        why = _unknown(x, o["signal_date"], day)
        if why:
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "DATA_CHECK", "note": why})
            continue
        if px <= o["stop"]:
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "AT_OR_BELOW_STOP", "adj_open": round(px, 4)})
            continue
        nav = book["nav_prev_inr"]
        value = min(nav * risk / (px - o["stop"]) * px, nav * maxw)
        c, fl = _cost("buy", value, day, o["bucket"], costs) if value > 0 else ({"total_inr": 0.0}, [])
        if value + c["total_inr"] > book["cash_inr"]:
            value = book["cash_inr"] - c["total_inr"]
            if value > 0:
                c, fl = _cost("buy", value, day, o["bucket"], costs)
        if value <= MIN_VALUE_INR:                    # never leveraged (P2, step 12 F2-3)
            book["skipped_no_cash"] += 1
            _append(book, {"event": "CANCEL", "strategy": sid, "order_id": o["order_id"], "symbol": o["symbol"],
                           "date": day, "reason": "SKIPPED_NO_CASH",
                           "cash_inr": round(book["cash_inr"], 2)})
            continue
        book["cash_inr"] -= value + c["total_inr"]
        book["costs_inr"] += c["total_inr"]
        pos[o["symbol"]] = {"entry_date": day, "entry_price": px, "entry_value_inr": value, "left": 1.0,
                            "basis_inr": value + c["total_inr"], "basis0_inr": value + c["total_inr"],
                            "stop": o["stop"], "stop0": o["stop"], "target": o.get("target"), "high_close": None,
                            "sessions": 0, "last_close": px, "scaled": False, "legs_net_inr": 0.0, "legs_r": 0.0,
                            "signal_date": o["signal_date"]}
        ev = {"event": "FILL", "strategy": sid, "order_id": o["order_id"], "side": "BUY", "symbol": o["symbol"],
              "date": day, "adj_open": round(px, 4), "value_inr": round(value, 2), "cost_inr": round(c["total_inr"], 2),
              "stop": round(o["stop"], 4)}
        if fl:
            ev["cost_status"], ev["cost_flags"] = "OUT_OF_DATE", fl
        _append(book, ev)
    book["pending"] = pend = keep
    # 2. marks at the close, then the exit rules on the close (orders for the next open)
    selling = {o["symbol"] for o in pend if o["side"] == "SELL"}
    for sym in sorted(pos):
        p = pos[sym]
        x = d.series.get(sym)
        i = x.pos.get(day) if x is not None else None
        if i is None or p.get("data_check"):
            continue
        p["last_close"], p["last_date"] = x.c[i], day
        p["high_close"] = x.c[i] if p["high_close"] is None else max(p["high_close"], x.c[i])
        p["sessions"] += 1
        if sym in selling:
            continue
        ck = p.get("cash_k", 1.0)
        chk = {"stop": p["stop"], "stop0": p["stop0"] * ck, "target": p.get("target"), "high_close": p["high_close"],
               "sessions": p["sessions"], "entry_price": p["entry_price"] * ck, "scaled": p["scaled"]}
        if RB.unread_cash(eng, x, p["signal_date"], day):       # a payout without an amount: no exit decided yet
            continue
        res = eng.exit_on(sid, sym, day, chk, strat=st)
        p["stop"] = chk["stop"]                       # a raised stop after a partial sale never moves down
        p["effective_stop"] = chk.get("effective_stop")
        if res:
            frac = float((st.get("scale_out") or {}).get("fraction", 0.5)) if res[0] == "SCALE_OUT" else 1.0
            o = {"order_id": f"{sid}:SELL:{sym}:{day}", "side": "SELL", "symbol": sym, "signal_date": day,
                 "reason": res[0], "fraction": frac, "bucket": d.liquidity_bucket(sym, day)}
            pend.append(o)
            _append(book, {"event": "ORDER", "strategy": sid, "order_id": o["order_id"], "side": "SELL", "symbol": sym,
                           "signal_date": day, "rule": res[0], "reason": res[1], "fraction": frac})
    # 3. today's entry signals -> paper BUY orders for the next open (free slots only, as the backtest)
    if hits:
        slots = maxpos - len(pos) - sum(1 for o in pend if o["side"] == "BUY") \
            + sum(1 for o in pend if o["side"] == "SELL" and float(o.get("fraction") or 1.0) >= 1.0)
        held = set(pos) | {o["symbol"] for o in pend}
        for h in hits:
            if slots <= 0:
                break
            if h["symbol"] in held:
                continue
            o = {"order_id": f"{sid}:BUY:{h['symbol']}:{day}", "side": "BUY", "symbol": h["symbol"], "signal_date": day,
                 "stop": h["stop"], "target": h.get("target"), "ref_close": d.series[h["symbol"]].c[d.series[h["symbol"]].pos[day]],
                 "bucket": d.liquidity_bucket(h["symbol"], day)}
            if late:
                o["late"] = True
            pend.append(o)
            held.add(h["symbol"])
            slots -= 1
            _append(book, {"event": "ORDER", "strategy": sid, "order_id": o["order_id"], "side": "BUY",
                           "symbol": h["symbol"], "signal_date": day, "stop": round(h["stop"], 4),
                           "target": None if h.get("target") is None else round(h["target"], 4),
                           "reasons": [str(r) for r in h.get("reasons") or []][:3]} | ({"late": True} if late else {}))
    # 4. the account's value at this close (the next session's sizing base)
    book["nav_prev_inr"] = book["cash_inr"] + sum(_worth(p, p["last_close"]) for p in pos.values())


# ============================================================================ the evening step
def advance(doc: dict | None, *, eng, cfg: dict, asof: str, hits: dict, costs: dict, notional: float,
            cash_rate=None, mode: str = "evening", late_hits: dict | None = None, renames: dict | None = None) -> dict:
    """Walk every BUY strategy's book forward through each store session after its last close up to `asof`.
    hits: {strategy id: [entry signals at the close of asof, not blocked by the live hard rules, strongest first,
    each {symbol, stop, target, reasons}]}; late_hits {day: the same} = the signals of evenings whose own run never
    happened (04-4): ordered at that close and filled at its next open like any other, marked late. A book already at `asof` is not touched (idempotent); a BROKEN book is
    never advanced. Only the evening run calls this (live.build); returns a new document."""
    out = load_checked(doc)
    cal = eng.d.calendar
    for st in cfg["strategies"]:
        if st["side"] != "BUY":
            continue
        sid = st["id"]
        b = out["books"].get(sid)
        if b is None:
            b = out["books"][sid] = new_book(sid, notional, asof)
        if b["status"] != "OK" or (b["last_asof"] and b["last_asof"] >= asof):
            continue
        days = [x for x in cal if (b["last_asof"] or "") < x <= asof] if b["last_asof"] else \
            ([asof] if asof in eng.d.cal_pos else [])
        prev = b["last_asof"]
        if days and prev:
            _rename(b, renames or {}, days[0])
            _rebase(b, eng.d, days[0])
        for day in days:
            _session(b, st, eng, day, prev, sizing=cfg["sizing"], costs=costs, cash_rate=cash_rate,
                     hits=(hits if day == asof else (late_hits or {}).get(day) or {}).get(sid) or [], late=day != asof)
            prev = day
        if days:
            b["last_asof"] = days[-1]
            for p in b["positions"].values():             # P5-1: said on the page; judged again by the next run (_rebase)
                last = p.get("last_date") or p["entry_date"]
                if last < days[-1]:
                    p.setdefault("data_check", f"the store has no price of {days[-1]} for this stock, the last one is of {last}")
    out["last_asof"] = asof
    out["written_by"] = mode
    out["strategies"] = sorted(out["books"])          # LA05-8: every strategy that has a book here, also one that left algo.json
    return out


# ============================================================================ latest.json view (no quantity)
def _frozen(book: dict) -> list[dict]:
    """G359: the frozen positions of a book with the reason, so the page can say why nothing happens to them."""
    return [{"symbol": sym, "code": "DATA_CHECK", "reason": p["data_check"],
             "valued_at_close_of": p.get("last_date") or p["entry_date"]}
            for sym, p in sorted(book["positions"].items()) if p.get("data_check")]


def view(doc: dict | None, cfg: dict, stats: dict | None) -> tuple[list[dict], list[dict]]:
    """-> (algo.subledgers rows, algo.streak_alarms rows) for latest.json. Rupee summaries only."""
    doc = load_checked(doc)
    srec = (stats or {}).get("strategies") or {}
    rows, alarms = [], []
    for st in cfg["strategies"]:
        if st["side"] != "BUY":
            continue
        sid = st["id"]
        b = (doc.get("books") or {}).get(sid)
        ls = ((srec.get(sid) or {}).get("next_open") or {}).get("losing_streak") or {}
        p95, mx = ls.get("p95_losing_streak"), ls.get("max_losing_streak")
        if b is None:
            rows.append({"strategy": sid, "status": "NOT_STARTED", "research": bool(st.get("research")),
                         "reason": "no paper sub-ledger yet: the first evening run after RN-3 starts it",
                         "backtest_p95_losing_streak": p95, "backtest_max_losing_streak": mx, "streak_level": None,
                         "basis": BASIS})
            continue
        open_value = sum(_worth(p, p["last_close"]) for p in b["positions"].values())
        value = b["cash_inr"] + open_value
        closed = b["closed"]
        cur = current_losing_streak(closed)
        lvl = streak_level(cur, p95, mx) if b["status"] == "OK" else None
        last = b["events"][-1]["sha"] if b["events"] else ""
        rows.append({"strategy": sid, "status": b["status"], "research": bool(st.get("research")),
                     "reason": b.get("reason"), "started": b["started"], "last_asof": b["last_asof"],
                     "notional_inr": round(b["notional_inr"], 2), "value_inr": round(value, 2),
                     "cash_inr": round(b["cash_inr"], 2), "open_value_inr": round(open_value, 2),
                     "return_pct": round(100 * (value / b["notional_inr"] - 1), 4),
                     "open_positions": len(b["positions"]), "frozen_positions": _frozen(b),
                     "pending_orders": len(b["pending"]),
                     "closed_trades": len(closed), "wins": sum(1 for t in closed if t["net_inr"] > 0),
                     "losses": sum(1 for t in closed if t["net_inr"] <= 0),
                     "closed_net_inr": round(sum(t["net_inr"] for t in closed), 2),
                     "costs_inr": round(b["costs_inr"], 2), "cash_interest_inr": round(b["interest_inr"], 2),
                     "skipped_no_cash": b["skipped_no_cash"],
                     "current_losing_streak": cur, "backtest_p95_losing_streak": p95, "backtest_max_losing_streak": mx,
                     "streak_level": lvl, "events": len(b["events"]),
                     "head_sha": _led().grouped(last) or None, "basis": BASIS})
        if lvl in ("AMBER", "RED"):
            alarms.append({"code": "STRATEGY_STREAK", "level": lvl, "strategy": sid, "current_losing_streak": cur,
                           "backtest_p95_losing_streak": p95, "backtest_max_losing_streak": mx,
                           "text": (f"{st['name']}: {cur} losing paper trades in a row, "
                                    + (f"above the backtest's longest streak of {mx} and its normal (p95) "
                                       f"streak of {p95}" if lvl == "RED" else
                                       f"above the backtest's normal (p95) streak of {p95}")
                                    + " - watch it; the strategy's status is unchanged (Jay decides)."),
                           "effect": "watch only: never changes the strategy's status"})
    return rows, alarms
