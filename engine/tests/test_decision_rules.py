"""Step 3 stage 3: decision rules D20-D24 (+D26 kill switch), paper ledger, expert scorecard (D18).
Hand-built SYNTHETIC bars; every expected number is worked out in the test."""
import datetime as dt
import json

import pytest

from decision_helpers import COSTS, HOLIDAYS, MODEL
from decision import calendar as cal
from decision import ledger as led
from decision import rules, scorecard

ASOF = "2026-12-04"
EX = "2026-12-07"
SR = MODEL["sell_rules"]


def sessions(n, end=ASOF):
    out, d = [], dt.date.fromisoformat(end)
    while len(out) < n:
        if cal.is_session(d, HOLIDAYS):
            out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out[::-1]


S = sessions(400)


class FakeStore:
    def __init__(self, series):            # {sym: [(date, open, close), ...]}
        self.s = {k: [{"date": d, "open": o, "close": c, "adj_factor": 1.0} for d, o, c in v] for k, v in series.items()}

    def adj(self, sym):
        return self.s.get(sym, [])

    def raw(self, sym):
        return self.s.get(sym, [])


def flat(n_back, path):
    """Bars from S[-n_back] to the end: open = close = path(i)."""
    out = []
    for i, d in enumerate(S[-n_back:]):
        c = path(i, n_back)
        out.append((d, c, c))
    return out


def pos(entry_back, invested=50_000.0, fraction=1.0):
    return {"entry_date": S[-entry_back], "invested_inr": invested, "fraction": fraction, "order_id": "x",
            "raw_open": None, "sector": None}


def row(sym, rank, decision=None, sector="Power", above=True, prev=None):
    d = decision or ("BUY" if rank and rank <= 20 else "HOLD" if rank and rank <= 40 else "AVOID")
    return {"symbol": sym, "name": f"{sym} Ltd", "rank": rank, "prev_rank": prev, "decision": d, "sector": sector,
            "industry": None, "reasons": [], "flags": [],
            "components": {"price": {"close": 100.0, "ema200": 90.0, "above_ema200": above}, "quality_z": 0.1,
                           "momentum_z": 0.2}}


def ctx(**kw):
    base = {"asof": ASOF, "execute_at": EX, "weekly": True, "paused": False, "no_new_buys": False, "rows": {},
            "flags": {}, "state": {"cash": 500_000.0, "positions": {}, "pending": []}, "ps": FakeStore({}),
            "sell_rules": SR, "start_value": 1_000_000.0, "costs": COSTS, "label": "SYNTHETIC_TEST_ONLY",
            "sector_views": [], "calls": {}, "profit_review": MODEL["profit_review"]}
    base.update(kw)
    return base


def decide_one(sym, series, position, r=None, **kw):
    acts, orders = rules.decide(ctx(ps=FakeStore({sym: series}), rows={sym: r} if r else {},
                                    state={"cash": 500_000.0, "positions": {sym: position}, "pending": []}, **kw))
    return {a["symbol"]: a for a in acts}.get(sym), orders


# ---------------- stop-loss D22b (boundary = the browser's unrounded rule) ----------------
@pytest.mark.parametrize("last,hit", [(82.0, True), (82.01, False)])
def test_entry_stop_18pct_boundary(last, hit):
    series = flat(50, lambda i, n: 100.0 if i < n - 1 else last)
    a, orders = decide_one("AAA", series, pos(50), row("AAA", 10), weekly=False)
    assert (a is not None and a["action"] == "SELL" and a["rule"] == "D22b") == hit
    if hit:
        assert orders[0]["side"] == "SELL" and orders[0]["execute_date"] == EX and orders[0]["signal_date"] == ASOF
        assert "18.0% below the entry 100.00" in a["reason"]


@pytest.mark.parametrize("last,hit", [(160.0, True), (160.01, False)])
def test_trailing_stop_20pct_from_highest_close_since_entry(last, hit):
    series = flat(60, lambda i, n: 100.0 if i == 0 else (200.0 if i < n - 1 else last))
    a, _ = decide_one("AAA", series, pos(60), row("AAA", 5), weekly=False)
    assert (a is not None and a["rule"] == "D22b") == hit


def test_confirmed_red_flag_sells_whatever_the_rank_and_suspected_only_watches():
    series = flat(30, lambda i, n: 100.0)
    conf = [{"symbol": "AAA", "type": "auditor_resignation", "level": "CONFIRMED",
             "evidence": [{"source_kind": "newspaper", "source": "Economic Times", "source_ref": "ET 2026-12-04 p.2",
                           "published_ist": "2026-12-04T00:00:00+05:30"}]}]
    a, orders = decide_one("AAA", series, pos(30), row("AAA", 1), flags={"AAA": conf})
    assert (a["action"], a["rule"]) == ("SELL", "D22c") and orders[0]["side"] == "SELL"
    assert a["evidence"][0]["kind"] == "NEWSPAPER"
    susp = [dict(conf[0], level="SUSPECTED")]
    a, orders = decide_one("AAA", series, pos(30), row("AAA", 1), flags={"AAA": susp})
    assert (a["action"], a["rule"], a["blocked_by"]) == ("WATCH", "D20", ["SUSPECTED_RED_FLAG"]) and orders == []


# ---------------- weekly rank exit D22a + tax-aware delay D22f ----------------
def test_rank_exit_only_at_the_weekly_check():
    series = flat(100, lambda i, n: 100.0)
    a, _ = decide_one("AAA", series, pos(100), row("AAA", 55), weekly=False)
    assert a is None
    a, orders = decide_one("AAA", series, pos(100), row("AAA", 55))
    assert (a["action"], a["rule"]) == ("SELL", "D22a") and "rank 55 is worse than 40" in a["reason"]
    a, _ = decide_one("AAA", series, pos(100), row("AAA", 40))
    assert a is None                                                          # 40 is inside the buffer


def test_ltcg_delay_for_rank_41_to_50_within_30_days_of_12_months():
    # entry 2025-12-15 -> long-term from 2026-12-16 (held MORE than 12 months); execute 2026-12-07 -> 9 days
    entry = "2025-12-15"
    back = len(S) - S.index(entry)
    series = flat(back, lambda i, n: 100.0)
    a, orders = decide_one("AAA", series, pos(back), row("AAA", 45))
    assert (a["action"], a["rule"]) == ("WATCH", "D22f") and orders == []
    assert "2026-12-16 (9 days)" in a["reason"]
    a, _ = decide_one("AAA", series, pos(back), row("AAA", 51))
    assert a["rule"] == "D22a"                                                # outside 41-50: no delay
    later = sessions(1, "2025-11-03")[0]                                      # 44 days to long-term: no delay
    back2 = len(S) - S.index(later)
    a, _ = decide_one("AAA", flat(back2, lambda i, n: 100.0), pos(back2), row("AAA", 45))
    assert a["rule"] == "D22a"


def test_ltcg_delay_never_for_a_stop_loss():
    entry = "2025-12-15"
    back = len(S) - S.index(entry)
    series = flat(back, lambda i, n: 100.0 if i < n - 1 else 70.0)
    a, _ = decide_one("AAA", series, pos(back), row("AAA", 45))
    assert (a["action"], a["rule"]) == ("SELL", "D22b")


def test_left_universe_exits_but_insufficient_data_does_not():
    series = flat(50, lambda i, n: 100.0)
    a, _ = decide_one("AAA", series, pos(50), None)
    assert a["rule"] == "D22a" and "no longer in the ranked universe" in a["reason"]
    a, _ = decide_one("AAA", series, pos(50), dict(row("AAA", None), decision="AVOID", reasons=["LIQUIDITY_BOTTOM_10PCT"]))
    assert a["rule"] == "D22a" and "LIQUIDITY_BOTTOM_10PCT" in a["reason"]
    a, _ = decide_one("AAA", series, pos(50), dict(row("AAA", None), decision="INSUFFICIENT_DATA"))
    assert (a["action"], a["rule"]) == ("WATCH", "DATA")         # G033: never a silent skip, never a rank exit


# ---------------- trim D22d ----------------
def test_trim_back_to_ten_percent():
    """TR-1 (D125, Jay 17 Dec 2026): a holding above 10% of the model portfolio is trimmed back to 10%, not 5%.
    Both numbers are read from model.json (never typed in the rule); 15% -> sell one third of the position."""
    assert (SR["trim_above_weight_pct"], SR["trim_to_weight_pct"]) == (10, 10)
    series = flat(50, lambda i, n: 100.0 if i < n - 1 else 300.0)            # 50,000 -> 150,000
    state = {"cash": 850_000.0, "positions": {"AAA": pos(50)}, "pending": []}  # value 1,000,000 -> 15%
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": series}), rows={"AAA": row("AAA", 3)}, state=state,
                                    weekly=False))
    a = acts[0]
    assert (a["action"], a["rule"]) == ("TRIM", "D22d") and "15.0%" in a["reason"]
    assert "trim back to 10%" in a["reason"] and "5%" not in a["reason"].replace("15.0%", "")
    assert orders[0]["side"] == "TRIM" and orders[0]["fraction"] == pytest.approx(1 - 10 / 15, abs=1e-6)


def test_trim_below_one_share_is_watch_not_an_order():
    """TR-1 churn guard: with 'back to 10%' a holding that drifts just above 10% would be trimmed by a sliver again
    and again. A trim worth less than one share (at the close) gives a WATCH row and NO order; the same holding at
    12.4% still gets its order. Rs 5,000 a share: 10.04% of Rs 10 lakh = 20 shares, the trim is 0.4% = Rs 400."""
    def run(invested):
        series = flat(50, lambda i, n: 5000.0)
        state = {"cash": 1_000_000.0 - invested, "positions": {"AAA": pos(50, invested=invested)}, "pending": []}
        return rules.decide(ctx(ps=FakeStore({"AAA": series}), rows={"AAA": row("AAA", 3)}, state=state, weekly=False))
    acts, orders = run(100_400.0)                                             # 10.04%: trim Rs 400 < one share
    assert orders == [] and [(a["action"], a["rule"]) for a in acts] == [("WATCH", "D22d")]
    assert "less than one share" in acts[0]["reason"] and "10.0" in acts[0]["reason"]
    acts, orders = run(124_000.0)                                             # 12.4%: trim Rs 24,000 = 4.8 shares
    assert [(a["action"], a["rule"]) for a in acts] == [("TRIM", "D22d")]
    assert orders[0]["fraction"] == pytest.approx(1 - 10 / 12.4, abs=1e-6)


# ---------------- unadjusted demerger (G001 phase 1, B1-1): fail closed, never a false rank exit ----------------
DEM_EX = "2026-04-30"                         # inside the 253-session window ending ASOF (2026-12-04)


class FlagStore(FakeStore):
    """FakeStore with a manifest entry: flags {sym: [manifest flags]} (e.g. 'DEMERGER_UNADJUSTED <ex-date>')."""

    def __init__(self, series, flags=None):
        super().__init__(series)
        self.flags = flags or {}

    def entry(self, sym):
        return {"status": "ok", "flags": list(self.flags.get(sym, []))}


def dem_series(n_back=300, ex=DEM_EX, before=100.0, after=40.0):
    """SYNTHETIC: flat `before`, then the false fall of an unadjusted demerger to `after` from the ex-date on."""
    return [(d, before if d < ex else after, before if d < ex else after) for d in S[-n_back:]]


@pytest.mark.parametrize("r,store_flag", [
    (row("AAA", 399, "AVOID"), True),                                         # the issue's case: rank 399 / AVOID
    (dict(row("AAA", None, "INSUFFICIENT_DATA"), reasons=["DEMERGER_UNADJUSTED_REVIEW"],
          flags=[f"DEMERGER_UNADJUSTED_REVIEW {DEM_EX}"]), True),             # the row the prices gate now gives
    (dict(row("AAA", 399, "AVOID"), flags=[f"DEMERGER_UNADJUSTED_REVIEW {DEM_EX}"]), False),   # keyed on the row too
], ids=["avoid_399_store_flag", "insufficient_data_row", "row_flag_only"])
def test_unadjusted_demerger_never_gives_rank_exit_sell(r, store_flag):
    ps = FlagStore({"AAA": dem_series()}, {"AAA": [f"DEMERGER_UNADJUSTED {DEM_EX}"]} if store_flag else {})
    acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": r}, weekly=True,
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(250)}, "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")]   # main: SELL D22a at the next open
    assert mine[0]["reason"].lower().startswith(f"rank exit not checked: unadjusted demerger {DEM_EX}")
    assert len(mine[0]["reason"]) <= 240 and mine[0]["blocked_by"] == []
    assert not any(a["rule"] in ("D22a", "D22b", "D22d") for a in acts)
    assert orders == []                                                       # no ledger SELL order


def test_post_ex_entry_still_gets_stop_loss():
    """Lock-in (Step 12 change, G001): a position bought AFTER the unadjusted ex-date compares prices that are all
    after the demerger, so its stop-loss (D22b) is still checked - also at the weekly check."""
    entry_back = len(S) - S.index("2026-06-01")                               # bought a month after DEM_EX
    series = [(d, o, c) for d, o, c in dem_series()]
    series[-1] = (S[-1], 30.0, 30.0)                                          # 40 -> 30: 25% below the entry open
    ps = FlagStore({"AAA": series}, {"AAA": [f"DEMERGER_UNADJUSTED {DEM_EX}"]})
    for weekly in (False, True):
        acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": row("AAA", 399, "AVOID")}, weekly=weekly,
                                        state={"cash": 950_000.0, "positions": {"AAA": pos(entry_back)}, "pending": []}))
        assert [(a["action"], a["rule"]) for a in acts if a["symbol"] == "AAA"] == [("SELL", "D22b")], weekly
        assert [o["side"] for o in orders] == ["SELL"]


# ---------------- buys D21: weekly, slots, sector cap, gates ----------------
def _universe(n=30, sector=lambda i: "Power" if i <= 6 else f"S{i}"):
    rows = {f"B{i:02d}": row(f"B{i:02d}", i, sector=sector(i)) for i in range(1, n + 1)}
    return rows


def test_buys_fill_free_slots_in_rank_order_with_the_sector_cap():
    rows = _universe()
    acts, orders = rules.decide(ctx(rows=rows, state={"cash": 1_000_000.0, "positions": {}, "pending": []}))
    buys = [a["symbol"] for a in acts if a["action"] == "BUY"]
    capped = [a for a in acts if a["action"] == "WATCH" and a["blocked_by"] == ["SECTOR_CAP"]]
    assert buys[:5] == ["B01", "B02", "B03", "B04", "B05"] and "B06" not in buys       # 6th Power stock > 25%
    assert [a["symbol"] for a in capped] == ["B06"]
    assert len(buys) == 19                                                    # top-20 BUY decisions minus B06
    assert all(o["value_inr"] == 50_000.0 and o["side"] == "BUY" for o in orders)       # 5% of 10 lakh
    assert all(a["execute_at"] == f"next open {EX}" and a["signal_at"] == f"close {ASOF}" for a in acts)


def test_no_buys_when_not_weekly_or_no_new_buys_or_paused():
    rows = _universe()
    for kw in ({"weekly": False}, {"no_new_buys": True}, {"paused": True}):
        acts, orders = rules.decide(ctx(rows=rows, **kw))
        assert not any(a["action"] == "BUY" for a in acts) and orders == []


def test_slots_count_held_positions_and_pending_buys():
    rows = _universe()
    held = {f"H{i}": pos(30) for i in range(18)}
    rows.update({k: row(k, 25, sector=f"X{k}") for k in held})               # held, rank 25: kept
    ps = FakeStore({k: flat(30, lambda i, n: 100.0) for k in held})
    pending = [{"symbol": "P1", "side": "BUY", "order_id": "p"}]
    acts, _ = rules.decide(ctx(rows=rows, ps=ps, state={"cash": 100_000.0, "positions": held, "pending": pending}))
    assert [a["symbol"] for a in acts if a["action"] == "BUY"] == ["B01"]       # 20 - 18 held - 1 pending


def test_red_flagged_top_20_stock_is_watch_not_buy():
    rows = _universe()
    fl = {"B02": [{"symbol": "B02", "type": "guidance_cut", "level": "SUSPECTED", "evidence": [
        {"source_kind": "newspaper", "source": "Financial Express", "source_ref": "FE 2026-12-04 p.3"}]}]}
    rows["B02"]["decision"] = "HOLD"                    # the scorer's news veto already removed the BUY label
    acts, _ = rules.decide(ctx(rows=rows, flags=fl))
    a = {x["symbol"]: x for x in acts}["B02"]
    assert (a["action"], a["rule"], a["blocked_by"]) == ("WATCH", "D20", ["SUSPECTED_RED_FLAG"])


def test_kill_switch_turns_sells_into_watch_and_records_nothing():
    series = flat(50, lambda i, n: 100.0 if i < n - 1 else 70.0)
    a, orders = decide_one("AAA", series, pos(50), row("AAA", 10), paused=True)
    assert (a["action"], a["rule"], a["blocked_by"]) == ("WATCH", "D22b", ["PAUSED"]) and orders == []
    assert a["reason"].startswith("Paused (kill switch): would be SELL")


def test_every_action_has_reason_evidence_and_no_trading_flag():
    rows = _universe()
    acts, _ = rules.decide(ctx(rows=rows))
    for a in acts:
        assert a["rule"] and a["reason"] and len(a["reason"]) <= 240 and a["evidence"]
        assert a["real_trading_authorized"] is False
        assert all(set(e) == {"kind", "text", "source", "asof"} for e in a["evidence"])


# ---------------- paper ledger ----------------
def test_ledger_is_append_only_and_tamper_evident(tmp_path):
    lg = led.Ledger(tmp_path)
    lg.append([{"event": "ORDER", "order_id": "a"}, {"event": "CANCEL", "order_id": "a", "reason": "t"}])
    lg2 = led.Ledger(tmp_path)
    assert [e["seq"] for e in lg2.events] == [1, 2] and lg2.events[1]["prev"] == lg2.events[0]["sha"]
    lines = (tmp_path / led.FILE).read_text().splitlines()
    (tmp_path / led.FILE).write_text(lines[0].replace('"a"', '"b"') + "\n" + lines[1] + "\n")
    with pytest.raises(led.LedgerError):
        led.Ledger(tmp_path)
    (tmp_path / led.FILE).write_text(lines[1] + "\n")                              # first line deleted
    with pytest.raises(led.LedgerError):
        led.Ledger(tmp_path)
    (tmp_path / led.FILE).write_text("\n".join(lines) + "\n")
    lg3 = led.Ledger(tmp_path)
    (tmp_path / led.FILE).write_text("\n".join(lines) + "\n" + lines[1] + "\n")    # changed under the writer
    with pytest.raises(led.LedgerError):
        lg3.append([{"event": "CANCEL", "order_id": "z", "reason": "t"}])


def test_fills_at_the_next_open_sells_before_buys_and_no_look_ahead():
    ps = FakeStore({"OLD": [(S[-3], 100.0, 100.0), (S[-2], 100.0, 100.0), (S[-1], 120.0, 125.0)],
                    "NEW": [(S[-2], 50.0, 50.0), (S[-1], 55.0, 56.0)]})
    evs = [{"event": "FILL", "order_id": "o0", "symbol": "OLD", "side": "BUY", "date": S[-3], "raw_open": 100.0,
            "adj_open": 100.0, "value_inr": 50_000.0, "cost_inr": 0.0, "fraction": 1.0},
           {"event": "ORDER", "order_id": "o1", "side": "SELL", "symbol": "OLD", "signal_date": S[-2],
            "execute_date": S[-1], "fraction": 1.0},
           {"event": "ORDER", "order_id": "o2", "side": "BUY", "symbol": "NEW", "signal_date": S[-2],
            "execute_date": S[-1], "value_inr": 50_000.0, "fraction": 1.0},
           {"event": "ORDER", "order_id": "o3", "side": "BUY", "symbol": "NEW", "signal_date": S[-1],
            "execute_date": EX, "value_inr": 50_000.0, "fraction": 1.0}]
    fills = rules.process_fills(evs, ps, ASOF, HOLIDAYS, start_value=100_000.0, liq_rank={}, costs=COSTS)
    assert [f["order_id"] for f in fills] == ["o1", "o2"]                     # o3 executes after asof: not filled
    sell, buy = fills
    assert sell["value_inr"] == 60_000.0 and sell["adj_open"] == 120.0      # 50,000 x 120/100 at the open
    assert buy["date"] == S[-1] and buy["value_inr"] == 50_000.0 and buy["cost_inr"] > 0
    st = led.replay(evs + fills, 100_000.0)
    assert set(st["positions"]) == {"NEW"} and [o["order_id"] for o in st["pending"]] == ["o3"]
    assert st["cash"] == pytest.approx(100_000 - 50_000 + 60_000 - sell["cost_inr"] - 50_000 - buy["cost_inr"])


def test_unfillable_sell_is_cancelled_after_5_sessions():
    evs = [{"event": "ORDER", "order_id": "o1", "side": "SELL", "symbol": "GONE", "signal_date": S[-8],
            "execute_date": S[-7], "fraction": 1.0}]
    f = rules.process_fills(evs, FakeStore({}), ASOF, HOLIDAYS, start_value=1e5, liq_rank={}, costs=COSTS)
    assert f[0]["event"] == "CANCEL" and "within 5 sessions" in f[0]["reason"]
    evs[0]["execute_date"] = S[-2]
    assert rules.process_fills(evs, FakeStore({}), ASOF, HOLIDAYS, start_value=1e5, liq_rank={}, costs=COSTS) == []


@pytest.mark.parametrize("bars", [[], [(S[-1], 50.0, 50.0)], [(S[-2], None, 50.0), (S[-1], 50.0, 50.0)]])
def test_a_buy_without_a_price_on_its_fill_day_is_cancelled(bars):
    """D161 (Jay's 2a, 22 Dec 2026; finding 01-7): no bar, or no open, on the fill day = CANCEL that same evening, as in
    the backtest (W3a-1); never filled at a later day's open."""
    evs = [_buy("GONE", 1, S[-2], S[-3])]
    for asof in (S[-2], S[-1]):                               # the evening of the fill day, or one that runs late
        ps = FakeStore({"GONE": [b for b in bars if b[0] <= asof]})
        f = _fills(evs, ps, 1e5, asof=asof)
        assert [(x["event"], x["symbol"]) for x in f] == [("CANCEL", "GONE")]
        assert "fill day" in f[0]["reason"] and S[-2] in f[0]["reason"]
    assert _fills(evs, FakeStore({}), 1e5, asof=S[-3]) == []                  # before the fill day it only waits


def test_a_day_the_whole_market_was_closed_is_not_a_fill_day():
    """An NSE holiday the list does not know (after 6 Jan nobody keeps it): no stock has a bar that day, so the BUYs of the
    week are not cancelled; they fill on the next session the price store has seen."""
    seen = [d for d in S if d != S[-2]]
    ps = FakeStore({"AAA": [(S[-3], 50.0, 50.0), (S[-1], 51.0, 51.0)]})
    evs = [_buy("AAA", 1, S[-2], S[-3])]
    f = rules.process_fills(evs, ps, ASOF, HOLIDAYS, start_value=1e5, liq_rank={}, costs=COSTS, calendar=seen)
    assert [(x["event"], x["date"]) for x in f] == [("FILL", S[-1])]


def test_trim_fill_keeps_the_rest_of_the_position():
    ps = FakeStore({"AAA": [(S[-3], 100.0, 100.0), (S[-1], 200.0, 200.0)]})
    evs = [{"event": "FILL", "order_id": "b", "symbol": "AAA", "side": "BUY", "date": S[-3], "raw_open": 100.0,
            "adj_open": 100.0, "value_inr": 50_000.0, "cost_inr": 0.0, "fraction": 1.0},
           {"event": "ORDER", "order_id": "t", "side": "TRIM", "symbol": "AAA", "signal_date": S[-2],
            "execute_date": S[-1], "fraction": 0.5}]
    f = rules.process_fills(evs, ps, ASOF, HOLIDAYS, start_value=1e5, liq_rank={}, costs=COSTS)
    assert f[0]["value_inr"] == 50_000.0                                     # half of 100,000 at the 200 open
    st = led.replay(evs + f, 1e5)
    assert st["positions"]["AAA"]["fraction"] == 0.5


# ---------------- scorecard D18 (pricing Dec10 / ST7-3, G030; hit-rate gate R9, G031; tilt step ST7-4, G037) --------
IDX = [{"date": d, "open": 1000.0, "high": 1000.0, "low": 1000.0, "close": 1000.0} for d in S[-60:]]


def call(direction=1, day=None, target=None, stop=None, sid="x--y", sym="AAA", published=None):
    c = {"id": "FE-p1-call-1", "edition_date": day or S[-40], "paper": "FE", "symbol": sym, "direction": direction,
         "action": "BUY" if direction > 0 else "SELL", "source_id": sid, "expert": "X", "firm": "Y",
         "target": target, "stop_loss": stop}
    if published is not None:
        c["published_ist"] = published
    return c


def bars(path):
    """open = high = low = close = path(i); traded value / volume = path(i) (session VWAP = the price)."""
    return [{"date": d, "open": path(i), "high": path(i), "low": path(i), "close": path(i), "volume": 1000.0,
             "traded_value": 1000.0 * path(i), "adj_factor": 1.0} for i, d in enumerate(S[-60:])]


def test_call_priced_from_next_session_vwap_and_resolved_at_expiry():
    b = bars(lambda i: 100.0 + i)                                            # +1 a session
    r = scorecard.price_call(call(), b, IDX, S, ASOF, 30)
    i0 = S[-60:].index(S[-40]) + 1                                           # no publication time -> next session
    assert r["state"] == "RESOLVED" and r["entry_date"] == S[-60:][i0] and r["exit_date"] == S[-60:][i0 + 29]
    assert r["entry_basis"] == "VWAP"
    assert r["raw_excess_pct"] == pytest.approx(100 * ((100 + i0 + 29) / (100 + i0) - 1))


def test_target_and_stop_resolve_early_and_sell_calls_invert():
    b = bars(lambda i: 100.0 + i)
    i0 = S[-60:].index(S[-40]) + 1
    r = scorecard.price_call(call(target=100 + i0 + 5), b, IDX, S, ASOF, 30)
    assert r["exit_date"] == S[-60:][i0 + 5]
    r = scorecard.price_call(call(direction=-1, stop=100 + i0 + 3), b, IDX, S, ASOF, 30)
    assert r["exit_date"] == S[-60:][i0 + 3] and r["raw_excess_pct"] < 0     # sell call against a rising stock
    assert scorecard.price_call(call(day=S[-5]), b, IDX, S, ASOF, 30)["state"] == "OPEN"
    assert scorecard.price_call(call(), [], IDX, S, ASOF, 30)["state"] == "UNPRICED"


def test_a_level_already_passed_at_entry_does_not_resolve_the_call():
    """Audit 02-6: JM Financial's ADD on PHOENIXLTD (target 2,065) was priced at 2,270.54 - 'target hit' on day one with
    a loss. A target or stop already passed at the entry price is NOT_SCORED with the reason, BUY and SELL alike."""
    b = bars(lambda i: 100.0 + i)
    e = 100 + S[-60:].index(S[-40]) + 1
    for kw in ({"target": e - 5}, {"stop": e + 5}, {"target": e}, {"direction": -1, "target": e + 5},
               {"direction": -1, "stop": e - 5}):
        r = scorecard.price_call(call(**kw), b, IDX, S, ASOF, 30)
        assert r["state"] == "NOT_SCORED" and "already passed at the entry price" in r["reason"], (kw, r)
    assert scorecard.price_call(call(target=e + 5, stop=e - 5), b, IDX, S, ASOF, 30)["state"] == "RESOLVED"
    cfg = MODEL["scorecard"]
    calls = [call(sym="A", target=e - 5), call(sym="B")]
    sc = scorecard.build(calls, bars_adj=lambda s: b, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)
    r = sc["rows"][0]
    assert (r["calls_total"], r["calls_resolved"], r["calls_not_scored"]) == (2, 1, 1) and r["hits"] <= 1
    assert "1 call(s) not scored (A: target" in r["reason"] and sc["active"] == []


def _t(day, hhmm):
    return f"{day}T{hhmm}:00+05:30"


def test_scorecard_entry_is_vwap_after_publication():
    """G030 (Dec10): bar open 100, traded value / volume 103, facts published 10:03 on the edition day -> entry 103
    on T+1 (the first session that STARTS after publication), not the edition day's open."""
    day = S[-40]
    b = bars(lambda i: 100.0)
    nxt = S[S.index(day) + 1]
    for x in b:
        if x["date"] == nxt:
            x.update(open=100.0, traded_value=103_000.0, volume=1000.0, high=104.0, low=99.0, close=101.0)
    r = scorecard.price_call(call(day=day, published=_t(day, "10:03")), b, IDX, S, ASOF, 30)
    assert r["entry_date"] == nxt and r["entry_price"] == pytest.approx(103.0) and r["entry_basis"] == "VWAP"
    # published before the 09:15 open: the edition day's own session is after publication
    r = scorecard.price_call(call(day=day, published=_t(day, "08:40")), b, IDX, S, ASOF, 30)
    assert r["entry_date"] == day
    # published on a later day (a late paper): the first session after that time
    r = scorecard.price_call(call(day=day, published=_t(nxt, "11:00")), b, IDX, S, ASOF, 30)
    assert r["entry_date"] == S[S.index(day) + 2]
    # no publication time -> the next session after the edition date
    assert scorecard.price_call(call(day=day), b, IDX, S, ASOF, 30)["entry_date"] == nxt


def test_scorecard_vwap_uses_adj_factor():
    """ST7-3 (Step 12): VWAP = traded value / RAW volume x the bar's adj_factor, so it stays right when a reviewed
    demerger factor (G044) scales the prices but not the volume."""
    day = S[-40]
    nxt = S[S.index(day) + 1]
    adj, raw = bars(lambda i: 50.0), bars(lambda i: 100.0)
    for x in adj:
        if x["date"] == nxt:                    # adjusted bar: prices x 0.5, volume NOT scaled (G044 demerger path)
            x.update(adj_factor=0.5, volume=1000.0, traded_value=206_000.0)
    for x in raw:
        if x["date"] == nxt:
            x.update(volume=1000.0, traded_value=206_000.0)
    r = scorecard.price_call(call(day=day), adj, IDX, S, ASOF, 30, bars_raw=raw)
    assert r["entry_price"] == pytest.approx(103.0)                        # 206 x 0.5, not 206_000 / 1000 = 206


def test_scorecard_vwap_zero_volume():
    day = S[-40]
    nxt = S[S.index(day) + 1]
    b = bars(lambda i: 100.0)
    for x in b:
        if x["date"] == nxt:
            x.update(volume=0.0, traded_value=0.0, high=110.0, low=95.0, close=105.0)
    r = scorecard.price_call(call(day=day), b, IDX, S, ASOF, 30)
    assert r["entry_price"] == pytest.approx((110 + 95 + 105) / 3) and r["entry_basis"] == "TYPICAL_PRICE"
    assert "volume" in r["entry_note"]


def test_index_leg_uses_the_typical_price_of_the_entry_session():
    day = S[-40]
    nxt = S[S.index(day) + 1]
    idx = [dict(x) for x in IDX]
    for x in idx:
        if x["date"] == nxt:
            x.update(open=900.0, high=1030.0, low=970.0, close=1000.0)    # typical 1000, open 900
    r = scorecard.price_call(call(day=day), bars(lambda i: 100.0), idx, S, ASOF, 30)
    assert r["index_entry"] == pytest.approx(1000.0) and r["index_return_pct"] == pytest.approx(0.0)


def test_shrunk_hit_rate_gate_and_repeat_calls_counted_once():
    cfg = MODEL["scorecard"]
    up = bars(lambda i: 100.0 + i)
    calls = []
    for k in range(30):                                                       # 30 different stocks, all up
        calls.append(call(sym=f"S{k}", day=S[-60]))
    calls.append(call(sym="S0", day=S[-59]))                                  # repeat while S0 is still open
    sc = scorecard.build(calls, bars_adj=lambda s: up, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)
    r = sc["rows"][0]
    assert r["calls_total"] == 30 and r["calls_resolved"] == 30 and r["hits"] == 30
    assert r["hit_rate_shrunk_pct"] == pytest.approx(100 * 40 / 50) and r["eligible_for_weight"] is True
    sc29 = scorecard.build(calls[:29], bars_adj=lambda s: up, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)
    assert sc29["rows"][0]["eligible_for_weight"] is False and "fewer than 30" in sc29["rows"][0]["reason"]
    flat_ = bars(lambda i: 100.0)                                             # 0 return - 0.22% cost -> all misses
    scf = scorecard.build(calls, bars_adj=lambda s: flat_, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)
    assert scf["rows"][0]["avg_excess_return_pct"] == pytest.approx(-0.22) and not scf["rows"][0]["eligible_for_weight"]


def test_hit_rate_hidden_below_20_resolved():
    """R9 (G031): both hit rates are null with a note while fewer than 20 calls are resolved; from 20 on, numbers."""
    cfg = MODEL["scorecard"]
    assert cfg["min_calls_to_show"] == 20
    up = bars(lambda i: 100.0 + i)
    calls = [call(sym=f"S{k}", day=S[-60]) for k in range(20)]
    r19 = scorecard.build(calls[:19], bars_adj=lambda s: up, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)["rows"][0]
    assert r19["calls_resolved"] == 19
    assert r19["hit_rate_raw_pct"] is None and r19["hit_rate_shrunk_pct"] is None
    assert r19["hit_rate_note"] == "too few calls (19 of 20)"
    sc20 = scorecard.build(calls, bars_adj=lambda s: up, index_bars=IDX, calendar=S, asof=ASOF, cfg=cfg)
    r20 = sc20["rows"][0]
    assert r20["hit_rate_raw_pct"] == 100.0 and r20["hit_rate_shrunk_pct"] == pytest.approx(100 * 30 / 40)
    assert r20.get("hit_rate_note") is None
    assert sc20["rules"]["min_calls_to_show"] == 20


def test_rank_tilt_only_for_eligible_sources_inside_the_band():
    sc = {"rows": [{"source_id": "good", "eligible_for_weight": True, "hit_rate_shrunk_pct": 70.0},
                   {"source_id": "new", "eligible_for_weight": False, "hit_rate_shrunk_pct": None}],
          "active": [{"source_id": "good", "symbol": "A", "direction": 1}, {"source_id": "good", "symbol": "B", "direction": -1},
                     {"source_id": "good", "symbol": "C", "direction": 1}, {"source_id": "new", "symbol": "D", "direction": 1}]}
    t = scorecard.rank_tilts(sc, {"A": 30, "B": 10, "C": 61, "D": 5}, MODEL["scorecard"])
    assert t == {"A": 5, "B": -5}                                             # C outside 1-60, D not eligible


def test_tilt_scales_with_evidence():
    """ST7-4 (G037): step = direction x round(5 x min(1, (shrunk - 50) / 10)), summed over sources, capped +/-5."""
    def sc(sources, direction=1):
        return {"rows": [{"source_id": s, "eligible_for_weight": True, "hit_rate_shrunk_pct": h} for s, h in sources],
                "active": [{"source_id": s, "symbol": "A", "direction": direction} for s, _ in sources]}
    cfg = MODEL["scorecard"]
    assert scorecard.rank_tilts(sc([("p", 56.0)]), {"A": 10}, cfg) == {"A": 3}
    assert scorecard.rank_tilts(sc([("p", 60.0), ("q", 60.0)]), {"A": 10}, cfg) == {"A": 5}       # 10 -> cap 5
    assert scorecard.rank_tilts(sc([("p", 56.0)], -1), {"A": 10}, cfg) == {"A": -3}               # SELL call: down
    assert scorecard.rank_tilts(sc([("p", 60.0), ("q", 60.0)], -1), {"A": 10}, cfg) == {"A": -5}
    assert scorecard.rank_tilts(sc([("p", 55.0)]), {"A": 10}, cfg) == {"A": 3}                    # 2.5 rounds half up
    assert scorecard.rank_tilts(sc([("p", 50.4)]), {"A": 10}, cfg) == {}                          # step 0: no move
    mixed = {"rows": [{"source_id": "p", "eligible_for_weight": True, "hit_rate_shrunk_pct": 60.0},
                      {"source_id": "q", "eligible_for_weight": True, "hit_rate_shrunk_pct": 57.0}],
             "active": [{"source_id": "p", "symbol": "A", "direction": 1}, {"source_id": "q", "symbol": "A", "direction": -1}]}
    assert scorecard.rank_tilts(mixed, {"A": 10}, cfg) == {"A": 1}                                # +5 (60%) - 4 (57%: 3.5 up)


# ---------------- G032 (B2-3): a holding the engine cannot value ----------------
def test_unvalued_holding_is_never_trimmed():
    """Lock-in (G032 review point REJECTED, step 12): a position with no close since its entry never reaches the
    TRIM branch - it gets WATCH DATA and nothing else, whatever its ledger size."""
    state = {"cash": 100_000.0, "positions": {"ZZZ": pos(30, invested=900_000.0)}, "pending": []}
    for weekly in (False, True):
        acts, orders = rules.decide(ctx(ps=FakeStore({}), rows={"ZZZ": row("ZZZ", 5)}, state=state, weekly=weekly))
        mine = [(a["action"], a["rule"]) for a in acts if a["symbol"] == "ZZZ"]
        assert mine == [("WATCH", "DATA")], weekly
        assert not any(o["side"] == "TRIM" for o in orders)


def test_unvalued_holding_does_not_silently_skip_buys():
    """G032: one held position with no bars at a weekly check. Either the buys run on a total that values it at its
    ledger cost (PARTLY_ESTIMATED, the buy evidence says so), or WATCH DATA says the weekly buys were not run.
    main: the total is unknown, every BUY is skipped and no row or note says why."""
    series = flat(300, lambda i, n: 100.0)
    state = {"cash": 950_000.0, "positions": {"ZZZ": pos(30, invested=50_000.0)}, "pending": []}
    notes = []
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": series}), rows={"AAA": row("AAA", 1), "ZZZ": row("ZZZ", 30)},
                                    state=state, weekly=True, notes=notes))
    buys = [a for a in acts if a["action"] == "BUY"]
    skipped = [a for a in acts if a["rule"] == "DATA" and "weekly buys" in a["reason"].lower()]
    assert buys or skipped
    assert [a["symbol"] for a in buys] == ["AAA"]                     # one estimated position, 5% of the total
    assert any("PARTLY_ESTIMATED" in e["text"] and "ZZZ" in e["text"] for e in buys[0]["evidence"])
    assert buys[0]["evidence"] and orders[0]["value_inr"] == pytest.approx(0.05 * 1_000_000.0)
    assert any("ZZZ" in n and "ledger cost" in n for n in notes)


def test_two_unvalued_holdings_skip_buys_with_a_watch_data_note():
    """G032: more than one estimated position (or more than 10% of the total) -> no TRIM / BUY on a guessed total;
    the WATCH DATA rows say 'weekly buys and trims not run: <symbols> cannot be valued'."""
    series = flat(300, lambda i, n: 100.0)
    state = {"cash": 900_000.0, "positions": {"YYY": pos(30), "ZZZ": pos(30)}, "pending": []}
    notes = []
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": series}), rows={"AAA": row("AAA", 1)}, state=state,
                                    weekly=True, notes=notes))
    assert not [a for a in acts if a["action"] == "BUY"] and orders == []
    data = [a for a in acts if a["rule"] == "DATA"]
    assert {a["symbol"] for a in data} == {"YYY", "ZZZ"}
    assert all("weekly buys and trims not run: YYY, ZZZ cannot be valued" in a["reason"] for a in data)
    assert any("weekly buys and trims not run" in n for n in notes)


# ---------------- G033 (B2-3): a held INSUFFICIENT_DATA stock at the weekly check ----------------
def _gap_row(reasons=("QUALITY_LISTS_STALE",)):
    return dict(row("AAA", None, "INSUFFICIENT_DATA"), reasons=list(reasons))


def test_insufficient_data_holding_gets_watch_row():
    """G033 (Jay's choice #4 (a), D82): weekly check, held stock whose decision is INSUFFICIENT_DATA -> ONE WATCH DATA
    row 'data gap - rank exit not checked (<reason>)' with a weekly counter; never an automatic exit.
    main: no row at all."""
    series = flat(300, lambda i, n: 100.0)
    gaps = []
    a, orders = decide_one("AAA", series, pos(50), _gap_row(), data_gap_weeks={}, data_gaps=gaps)
    assert (a["action"], a["rule"]) == ("WATCH", "DATA") and orders == []
    assert a["reason"].lower().startswith("data gap - rank exit not checked (quality_lists_stale)")
    assert "weekly check 1 " in a["reason"].lower() and "review by hand" not in a["reason"]
    assert gaps == [{"symbol": "AAA", "weekly_checks": 1, "reasons": ["QUALITY_LISTS_STALE"]}]
    a, _ = decide_one("AAA", series, pos(50), _gap_row(), data_gap_weeks={"AAA": 3})
    assert "weekly check 4 " in a["reason"].lower() and "review by hand" not in a["reason"]
    a, orders = decide_one("AAA", series, pos(50), _gap_row(), data_gap_weeks={"AAA": 4})
    assert "weekly check 5 " in a["reason"].lower() and "review by hand" in a["reason"].lower() and orders == []
    a, _ = decide_one("AAA", series, pos(50), _gap_row(), weekly=False)
    assert a is None                                             # the rank exit is a weekly rule only


def test_demerger_gated_holding_never_rank_exits_after_n_weeks():
    """G033 / G001: however many weekly checks a demerger-gated holding has been flagged (here the 11th), it gets
    WATCH DATA with 'review by hand', never a SELL (option (b) of choice #4 never applies to the demerger gate)."""
    ps = FlagStore({"AAA": dem_series()}, {"AAA": [f"DEMERGER_UNADJUSTED {DEM_EX}"]})
    r = dict(row("AAA", None, "INSUFFICIENT_DATA"), reasons=["DEMERGER_UNADJUSTED_REVIEW"],
             flags=[f"DEMERGER_UNADJUSTED_REVIEW {DEM_EX}"])
    gaps = []
    acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": r}, weekly=True, data_gap_weeks={"AAA": 10}, data_gaps=gaps,
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(250)}, "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")] and orders == []
    assert "weekly check 11 " in mine[0]["reason"].lower() and "review by hand" in mine[0]["reason"].lower()
    assert len(mine[0]["reason"]) <= 240
    assert gaps and gaps[0]["symbol"] == "AAA" and gaps[0]["weekly_checks"] == 11


def test_one_watch_row_per_holding_gap_and_demerger():
    """G160 (AR-E18): weekly check, a held stock whose row is INSUFFICIENT_DATA (G033 gap row) AND that has an
    unadjusted demerger after its entry but OUTSIDE the rank window (no rank guard) -> ONE WATCH DATA row that says
    both (the gap and the demerger), one data_gaps entry, no trim. main: the gap row and then a second demerger row."""
    ex = S[-300]                                              # outside the 253 lookback and the 260 history
    ps = FlagStore({"AAA": dem_series(n_back=360, ex=ex)}, {"AAA": [f"DEMERGER_UNADJUSTED {ex}"]})
    gaps = []
    acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": _gap_row()}, weekly=True, data_gap_weeks={}, data_gaps=gaps,
                                    state={"cash": 10_000.0, "positions": {"AAA": pos(350, invested=500_000.0)},
                                           "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")] and orders == []
    r = mine[0]["reason"]
    assert r.lower().startswith("data gap - rank exit not checked (quality_lists_stale)")
    assert f"demerger {ex}" in r.lower() and len(r) <= 240
    assert [g["symbol"] for g in gaps] == ["AAA"]


def test_rank_guard_in_published_span_says_price_history_not_lookback():
    """G159 review M1: the row flag DEMERGER_UNADJUSTED_REVIEW is published for 260 sessions; a held stock ranked 45
    whose ex-date is 256 sessions back (outside the 253-session lookback) keeps the conservative WATCH DATA in place of
    the weekly rank exit - never SELL D22a - and the reason says it is the price-history span, not the lookback."""
    ex = S[-256]
    ps = FlagStore({"AAA": dem_series(n_back=300, ex=ex)}, {"AAA": [f"DEMERGER_UNADJUSTED {ex}"]})
    r = dict(row("AAA", 45, "AVOID"), flags=[f"DEMERGER_UNADJUSTED_REVIEW {ex}"])
    acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": r}, weekly=True,
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(280)}, "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")] and orders == []
    txt = mine[0]["reason"]
    assert txt.lower().startswith(f"rank exit not checked: unadjusted demerger {ex}") and len(txt) <= 240
    assert "253-session rank lookback" not in txt and "price history" in txt.lower()
    ev = " ".join(e["text"] for e in mine[0]["evidence"])
    assert "price history" in ev.lower()


def test_merged_gap_row_keeps_the_demerger_sentence_and_the_counter():
    """G160 review M5: long gap reasons + a demerger outside the rank window + a 5th weekly check -> the one WATCH DATA
    row keeps the whole demerger sentence and the weekly counter within 240 characters (the gap reasons are cut)."""
    ex = S[-300]
    ps = FlagStore({"AAA": dem_series(n_back=360, ex=ex)}, {"AAA": [f"DEMERGER_UNADJUSTED {ex}"]})
    reasons = ["QUALITY_LISTS_STALE", "PRICE_GAPS_IN_LOOKBACK", "LIQUIDITY_DATA_MISSING", "LENDER_TYPE_UNRESOLVED",
               "FUNDAMENTALS_STALE", "CORPORATE_ACTIONS_UNVERIFIED", "STALE_PRICES"]
    acts, _ = rules.decide(ctx(ps=ps, rows={"AAA": _gap_row(reasons)}, weekly=True, data_gap_weeks={"AAA": 4},
                               state={"cash": 950_000.0, "positions": {"AAA": pos(350)}, "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")]
    txt = mine[0]["reason"]
    assert len(txt) <= 240 and txt.lower().startswith("data gap - rank exit not checked (quality_lists_stale")
    assert f"Demerger {ex}: stop-loss and trim not checked across it - check the cost basis." in txt
    assert "Weekly check 5 with this gap - review by hand." in txt


def test_data_gap_counter_reads_the_weekly_files(tmp_path):
    """G033: the counter = 1 + the consecutive earlier weekly files (paper-ledger weekly/<date>.json) that list the
    stock in data_gap_list; a week without it restarts the count."""
    from decision import pipeline
    w = tmp_path / "weekly"
    w.mkdir()
    for d, syms in (("2026-11-13", ["AAA"]), ("2026-11-20", ["BBB"]), ("2026-11-27", ["AAA", "BBB"]),
                    ("2026-12-04", ["AAA", "BBB"]), ("2026-12-11", ["CCC"])):
        (w / f"{d}.json").write_text(json.dumps({"data_gap_list": [{"symbol": s} for s in syms]}), encoding="utf-8")
    assert pipeline.data_gap_weeks(tmp_path, "2026-12-11") == {"AAA": 2, "BBB": 3}
    assert pipeline.data_gap_weeks(None, "2026-12-11") == {}


# ---------------- G140 / G034 (B2-3): stop-loss and peak not checked across an unadjusted event ----------------
class CAStore(FakeStore):
    """FakeStore with a manifest entry holding flags and NSE dividend rows (corporate_actions.dividend_events)."""

    def __init__(self, series, flags=None, dividends=None):
        super().__init__(series)
        self.flags, self.divs = flags or {}, dividends or {}

    def entry(self, sym):
        return {"status": "ok", "flags": list(self.flags.get(sym, [])),
                "corporate_actions": {"status": "ok", "dividend_events": list(self.divs.get(sym, [])),
                                      "other_events": []}}


def test_large_special_dividend_is_adjusted_not_a_stop():
    """G140 -> G158 (AR-E17, D83: ADJUST, don't gate): a special dividend of Rs 25 on a Rs 100 stock lowers the series
    25% with no loss to the holder. Its amount is read from NSE's text, so the entry and the peak are adjusted
    (factor 1 - 25 / 100 = 0.75): no SELL and no WATCH row. A small ordinary dividend (1%) in a falling market keeps
    the stop on. (Changed on purpose in D86 step 2: the old G140 test expected WATCH DATA here.)"""
    ex = S[-10]
    series = [(d, 100.0 if d < ex else 75.0, 100.0 if d < ex else 75.0) for d in S[-60:]]
    div = {"AAA": [{"exDate": ex, "actionType": "DIVIDEND", "purpose": "Special Dividend - Rs 25 Per Share"}]}
    for weekly in (False, True):
        acts, orders = rules.decide(ctx(ps=CAStore({"AAA": series}, dividends=div), rows={"AAA": row("AAA", 5)},
                                        weekly=weekly,
                                        state={"cash": 950_000.0, "positions": {"AAA": pos(60)}, "pending": []}))
        assert [a for a in acts if a["symbol"] == "AAA"] == [] and orders == [], weekly
    # a small ordinary dividend (1%) in a falling market never switches the stop off
    small = {"AAA": [{"exDate": ex, "actionType": "DIVIDEND", "purpose": "Final Dividend - Rs 1 Per Share"}]}
    acts, orders = rules.decide(ctx(ps=CAStore({"AAA": series}, dividends=small), rows={"AAA": row("AAA", 5)},
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(60)}, "pending": []}))
    assert [(a["action"], a["rule"]) for a in acts if a["symbol"] == "AAA"] == [("SELL", "D22b")]


def _one(series, divs, entry_back=60, weekly=False, r=None, **kw):
    acts, orders = rules.decide(ctx(ps=CAStore({"AAA": series}, dividends={"AAA": divs}),
                                    rows={"AAA": r or row("AAA", 5)}, weekly=weekly,
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(entry_back)}, "pending": []},
                                    **kw))
    return [a for a in acts if a["symbol"] == "AAA"], orders


def test_ordinary_dividend_does_not_switch_off_stop_loss():
    """G158 (AR-E17): a 2.5% ordinary dividend (amount read) after the entry, then the close falls 50% below the entry
    -> SELL D22b on the dividend-adjusted entry (100 x 0.975 x 0.82 = 79.95). main: WATCH DATA - the 2% gate switched
    the stop-loss off for good."""
    ex = S[-30]
    series = [(d, 100.0, 100.0) if d < ex else (d, 97.5, 97.5) for d in S[-60:]]
    series[-1] = (S[-1], 50.0, 50.0)
    divs = [{"exDate": ex, "actionType": "DIVIDEND", "purpose": "Final Dividend - Rs 2.50 Per Share"}]
    for weekly in (False, True):
        mine, orders = _one(series, divs, weekly=weekly)
        assert [(a["action"], a["rule"]) for a in mine] == [("SELL", "D22b")], (weekly, mine)
        assert [o["side"] for o in orders] == ["SELL"]
        ev = " ".join(e["text"] for e in mine[0]["evidence"])
        assert "dividend / rights adjusted (G158)" in ev and ex in ev and "0.975" in ev


def test_dividend_drop_alone_is_not_a_stop_loss():
    """G158: a large read special dividend (22% of the T-1 close) after the entry and the price falls only by that
    amount -> no D22b SELL (entry 100 x 0.78 = 78 -> stop 63.96; the pre-ex peak 100 x 0.78 = 78 -> trail 62.40) and
    no WATCH row. A real fall below the adjusted stop afterwards still sells."""
    ex = S[-10]
    series = [(d, 100.0, 100.0) if d < ex else (d, 78.0, 78.0) for d in S[-60:]]
    divs = [{"exDate": ex, "actionType": "DIVIDEND", "purpose": "Special Dividend - Rs 22 Per Share"}]
    for weekly in (False, True):
        mine, orders = _one(series, divs, weekly=weekly)
        assert mine == [] and orders == [], (weekly, mine)
    series[-1] = (S[-1], 63.0, 63.0)                         # 63 <= 63.96: a real loss below the adjusted stop
    mine, orders = _one(series, divs)
    assert [(a["action"], a["rule"]) for a in mine] == [("SELL", "D22b")] and "entry" in mine[0]["reason"]
    # the trailing peak is adjusted too: a peak of 120 before the ex-date counts as 120 x 0.78 = 93.6 (trail 74.88)
    series2 = [(d, 100.0, 100.0) for d in S[-60:-20]] + [(d, 120.0, 120.0) for d in S[-20:-10]] + \
              [(d, 93.6, 93.6) for d in S[-10:]]
    assert series2[-10][0] == ex
    mine, _ = _one(series2, divs)
    assert mine == []                                        # 93.6 vs an unadjusted peak 120 = -22%: no false trail
    series2[-1] = (S[-1], 74.0, 74.0)
    mine, _ = _one(series2, divs)
    assert [(a["action"], a["rule"]) for a in mine] == [("SELL", "D22b")] and "highest close" in mine[0]["reason"]


@pytest.mark.parametrize("purpose", ["Interim Dividend", "Distribution - Rs 2.5 Per Unit"])
def test_unread_cash_amount_watch_is_time_limited(purpose):
    """G158: an amount NSE's text does not give (no 'Rs n Per Share') -> WATCH DATA "amount not read" while the
    ex-date is within the last 20 sessions (model.json cash_event_unread_watch_sessions); 21+ sessions later the
    stop-loss is checked again on the unadjusted series (a 50% fall -> SELL). main: WATCH DATA for ever."""
    def case(back):
        ex = S[-back]
        series = [(d, 100.0, 100.0) if d < ex else (d, 50.0, 50.0) for d in S[-60:]]
        return _one(series, [{"exDate": ex, "actionType": "DIVIDEND", "purpose": purpose}],
                    cash_event_unread_watch_sessions=20)
    for back in (1, 20):
        mine, orders = case(back)
        assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")] and orders == [], back
        assert "amount not read" in mine[0]["reason"]
    for back in (21, 40):
        mine, orders = case(back)
        assert [(a["action"], a["rule"]) for a in mine] == [("SELL", "D22b")], back


def test_residual_flag_after_entry_switches_the_stop_off():
    """G034: the store's CA_RESIDUAL_ABOVE_12PCT <date> after the entry -> stop-loss and trim not compared across it."""
    ex = S[-10]
    series = [(d, 100.0 if d < ex else 70.0, 100.0 if d < ex else 70.0) for d in S[-60:]]
    ps = CAStore({"AAA": series}, flags={"AAA": [f"CA_RESIDUAL_ABOVE_12PCT {ex}"]})
    acts, orders = rules.decide(ctx(ps=ps, rows={"AAA": row("AAA", 5)}, weekly=False,
                                    state={"cash": 950_000.0, "positions": {"AAA": pos(60)}, "pending": []}))
    mine = [a for a in acts if a["symbol"] == "AAA"]
    assert [(a["action"], a["rule"]) for a in mine] == [("WATCH", "DATA")] and orders == []
    assert "residual" in mine[0]["reason"].lower()


def test_unexplained_halving_is_watch_data_never_a_stop_loss_sell():
    """07-2: a held stock halves and the store flags UNEXPLAINED_MOVE (a split or bonus NSE's list leaves out) -> WATCH
    DATA that says what to check. Without the flag (cleared as a real fall) the stop-loss sells again."""
    ex = S[-10]
    series = [(d, 100.0 if d < ex else 50.0, 100.0 if d < ex else 50.0) for d in S[-60:]]
    for flags, want in (([f"UNEXPLAINED_MOVE {ex}"], ("WATCH", "DATA")), ([], ("SELL", "D22b"))):
        for weekly in (False, True):
            acts, orders = rules.decide(ctx(ps=CAStore({"AAA": series}, flags={"AAA": flags}), rows={"AAA": row("AAA", 5)},
                                            weekly=weekly, state={"cash": 950_000.0, "positions": {"AAA": pos(60)}, "pending": []}))
            mine = [a for a in acts if a["symbol"] == "AAA"]
            assert [(a["action"], a["rule"]) for a in mine] == [want], (flags, weekly)
            assert bool(orders) is (want[0] == "SELL")
            if flags:
                assert "split or bonus" in mine[0]["reason"] and ex in mine[0]["reason"] and "is not a loss" not in mine[0]["reason"]
                assert len(mine[0]["reason"]) <= 240
    # as the pipeline sees it at the weekly check: the row has no rank (CA_RESIDUAL_REVIEW)
    gated = dict(row("AAA", None, "INSUFFICIENT_DATA"), reasons=["CA_RESIDUAL_REVIEW"], missing=["reviewed_corporate_action_row"])
    acts, orders = rules.decide(ctx(ps=CAStore({"AAA": series}, flags={"AAA": [f"UNEXPLAINED_MOVE {ex}"]}), rows={"AAA": gated},
                                    weekly=True, state={"cash": 950_000.0, "positions": {"AAA": pos(60)}, "pending": []}))
    assert [(a["action"], a["rule"]) for a in acts] == [("WATCH", "DATA")] and orders == []
    assert "check for a split or bonus" in acts[0]["reason"]


# ---------------- G141 (B2-3): a stock NSE removed from the fresh Nifty 500 list ----------------
def test_stock_removed_from_fresh_nifty500_gets_no_buy():
    """G141: while universe_status is 'changed', a stock in its removed list gets no new BUY - WATCH 'left the Nifty
    500 - review' (blocked UNIVERSE_REMOVED_PENDING_REVIEW) until the reviewed config change merges; another top-20
    stock still buys. main: BUY."""
    series = flat(300, lambda i, n: 100.0)
    rows = {"AAA": row("AAA", 1), "BBB": row("BBB", 2, sector="IT")}
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": series, "BBB": series}), rows=rows,
                                    universe_removed={"AAA": "2026-12-03"}))
    by = {a["symbol"]: a for a in acts}
    assert (by["AAA"]["action"], by["AAA"]["blocked_by"]) == ("WATCH", ["UNIVERSE_REMOVED_PENDING_REVIEW"])
    assert "left the nifty 500" in by["AAA"]["reason"].lower() and "2026-12-03" in by["AAA"]["reason"]
    assert by["BBB"]["action"] == "BUY" and [o["symbol"] for o in orders] == ["BBB"]
    # the pipeline turns the row's BUY into HOLD with the reason: the WATCH row still shows (keyed on the reason)
    held = dict(row("AAA", 1, "HOLD"), reasons=["UNIVERSE_REMOVED_PENDING_REVIEW"])
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": series}), rows={"AAA": held}))
    assert [(a["action"], a["blocked_by"]) for a in acts] == [("WATCH", ["UNIVERSE_REMOVED_PENDING_REVIEW"])]
    assert orders == []


def test_universe_removed_reads_the_store_status_and_fails_closed_on_a_short_list():
    """G141: prices.universe_removed -> {symbol: date} while the status is 'changed', and on an evening without a download ('stale', last audit 1, LA07-1); a removed list shorter
    than removed_count (an older manifest that named only 25) cannot say which stocks left -> every stock (None key)."""
    from decision import prices
    ch = {"status": "changed", "removed": ["AAA"], "removed_count": 1, "checked_at_ist": "2026-12-03T19:05:00+05:30"}
    assert prices.universe_removed(ch) == {"AAA": "2026-12-03"}
    assert prices.universe_removed(dict(ch, status="ok")) == {}
    assert prices.universe_removed(dict(ch, status="stale", checked_at_ist="2026-12-04T19:05:00+05:30",
                                        last_ok_fetch_ist="2026-12-03T19:05:00+05:30")) == {"AAA": "2026-12-03"}
    assert prices.universe_removed(None) == {}
    assert prices.universe_removed(dict(ch, removed_count=30)) == {"AAA": "2026-12-03", None: "2026-12-03"}


# ---------------- D22e profit sell-review (ST7-8, G035): WATCH only, weekly check only, never an order ----------------
def _gain_series(n_back, last):
    return flat(n_back, lambda i, n: 100.0 if i < n - 1 else last)


def _gain_one(last, weekly, cash=950_000.0):
    """One model holding of Rs 50,000 bought 60 sessions ago, the rest cash (weight about 6%: no trim)."""
    acts, orders = rules.decide(ctx(ps=FakeStore({"AAA": _gain_series(60, last)}), rows={"AAA": row("AAA", 5)},
                                    state={"cash": cash, "positions": {"AAA": pos(60)}, "pending": []}, weekly=weekly))
    return {a["symbol"]: a for a in acts}.get("AAA"), orders


def test_profit_review_watch_row():
    """A model holding +30% after about 60 sessions beats Jay's compound 0.033%/day goal after costs and tax ->
    WATCH D22e 'review this profit', no order (D22e: no forced sale)."""
    a, orders = _gain_one(130.0, True)
    assert (a["action"], a["rule"]) == ("WATCH", "D22e")
    assert orders == []
    assert "no forced sale" in a["reason"].lower()
    rule_ev = [e["text"] for e in a["evidence"] if e["kind"] == "RULE"]
    assert rule_ev and "0.033%" in rule_ev[0]
    money = [e["text"] for e in a["evidence"] if e["kind"] == "PRICE"]
    assert money and "tax" in money[0] and "sell costs" in money[0]
    assert a["real_trading_authorized"] is False and a["blocked_by"] == []


def test_profit_review_only_at_the_weekly_check():
    a, _ = _gain_one(130.0, False)
    assert a is None                                     # no D22e row on a non-weekly day


def test_profit_review_not_when_the_goal_is_not_met():
    # +0.5% before costs and tax after about 60 sessions: below the compound goal once costs and tax are taken off
    a, _ = _gain_one(100.5, True)
    assert a is None


def test_profit_review_the_numbers():
    a, _ = _gain_one(130.0, True)
    assert a["rule"] == "D22e"
    import costs_tax
    entry, value, cost = S[-60], 65_000.0, 50_000.0
    # no liquidity rank in the context -> the rank_101_200 slippage bucket (the conservative one, rules.liquidity_bucket)
    buy = costs_tax.trade_cost("buy", cost, entry, liquidity_bucket="rank_101_200", constants=COSTS)["total_inr"]
    sell = costs_tax.trade_cost("sell", value, EX, liquidity_bucket="rank_101_200", constants=COSTS)["total_inr"]
    rate = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"], EX)[0]
    cess = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["health_education_cess"], EX)[0]
    net = 15_000.0 - buy - sell - 15_000.0 * rate * (1 + cess)
    days = (dt.date.fromisoformat(ASOF) - dt.date.fromisoformat(entry)).days
    goal = 100 * ((1 + 0.033 / 100) ** days - 1)
    assert f"{100 * net / cost:.2f}%" in a["reason"] and f"{goal:.2f}%" in a["reason"]


def test_profit_review_never_with_a_sell_or_trim():
    # +200% -> the position is above 10% of the model: TRIM D22d comes first and no D22e row is added
    acts, _ = rules.decide(ctx(ps=FakeStore({"AAA": _gain_series(60, 300.0)}), rows={"AAA": row("AAA", 5)},
                               state={"cash": 850_000.0, "positions": {"AAA": pos(60)}, "pending": []}, weekly=True))
    assert [(x["action"], x["rule"]) for x in acts] == [("TRIM", "D22d")]


# ---------------- validator / contract: rule D22e, hit_rate_note, mf_navs[].tracks (SW-1) ----------------
def _sample():
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "website" / "data" / "sample_latest_2_1.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _d22e_action():
    return {"symbol": "SMPL_A", "name": None, "action": "WATCH", "rule": "D22e", "reason": "Profit review.",
            "evidence": [{"kind": "RULE", "text": "D22e", "source": "x", "asof": None}], "rank": 3,
            "signal_at": "close 2026-12-04", "execute_at": "next open 2026-12-07", "blocked_by": [],
            "real_trading_authorized": False}


def test_validator_accepts_a_d22e_watch_row_at_the_weekly_check():
    import validate_latest_json as V
    doc = _sample()
    row = next(w for w in doc["watchlist"] if w["symbol"] == "SMPL_ARC")       # rank and name are its watchlist row's
    doc["actions"].append({**_d22e_action(), "symbol": row["symbol"], "name": row["name"], "sector": row["sector"],
                           "rank": row["rank"]})
    assert V.validate(doc, "2.1") == []


def test_validator_refuses_d22e_as_an_order_or_on_a_non_weekly_day():
    import validate_latest_json as V
    doc = _sample()
    doc["actions"].append(dict(_d22e_action(), action="SELL"))
    assert any("D22e" in e and "only a WATCH" in e for e in V.validate(doc, "2.1"))
    doc = _sample()
    doc["actions"].append(_d22e_action())
    doc["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] = False
    assert any("D22e" in e and "weekly check" in e for e in V.validate(doc, "2.1"))


def test_validator_refuses_a_hit_rate_below_the_gate_once_the_engine_writes_it():
    import validate_latest_json as V
    doc = _sample()
    doc["scorecard_rules"]["min_calls_to_show"] = 20
    low = next(r for r in doc["scorecard"] if r["calls_resolved"] < 20)   # SW-3a: the SAMPLE already hides it (R9)
    low.update(hit_rate_raw_pct=50.0, hit_rate_shrunk_pct=50.0)
    low.pop("hit_rate_note", None)
    errs = V.validate(doc, "2.1")
    assert any("hit rate" in e and "20" in e for e in errs)
    for r in doc["scorecard"]:
        if r["calls_resolved"] < 20:
            r.update(hit_rate_raw_pct=None, hit_rate_shrunk_pct=None,
                     hit_rate_note=f"too few calls ({r['calls_resolved']} of 20)")
    assert V.validate(doc, "2.1") == []


def test_validator_rechecks_the_fund_name_against_tracks():
    import validate_latest_json as V
    doc = _sample()
    doc.pop("mf_review", None)        # RN-5: the SAMPLE block names the SAMPLE funds this test replaces
    doc["mf_navs"] = [{"scheme_code": "148703", "scheme_name": "UTI Nifty 200 Momentum 30 Index Fund - Direct Plan - "
                       "Growth", "nav": 10.0, "nav_date": "2026-12-04", "source": "SYNTHETIC_TEST_ONLY amfi_navall",
                       "tracks": "NIFTY200 Momentum 30"}]
    assert V.validate(doc, "2.1") == []
    doc["mf_navs"][0]["scheme_name"] = "UTI Nifty 50 Index Fund - Direct Plan - Growth"
    assert any("NAME_MISMATCH" in e for e in V.validate(doc, "2.1"))


# ---------------- 01-5 (audit 22 Dec 2026): an exit already ordered is shown, and its slot is refilled ----------------
def test_pending_sell_is_shown_once_and_frees_its_slot_at_the_weekly_check():
    """A red-flag SELL the morning run recorded: the evening list (and the next morning's) said nothing about the stock,
    and the weekly check kept its slot closed for another week. Now one WATCH row, no second order, and the slot is
    free - the same result as when the flag is first seen this evening."""
    held = {f"H{i:02d}": pos(30) for i in range(20)}
    rows = {**{k: row(k, 25, sector="X" + k) for k in held}, "NEW": row("NEW", 1, sector="N")}
    fl = {"H00": [{"type": "fraud_or_forensic", "level": "CONFIRMED", "evidence": []}]}
    sell = {"event": "ORDER", "order_id": S[-2] + ":SELL:H00", "symbol": "H00", "side": "SELL", "rule": "D22c",
            "reason": "Confirmed red flag (fraud_or_forensic): sell at the next open, whatever the rank.",
            "signal_date": S[-2], "execute_date": EX}
    ps = FakeStore({k: flat(30, lambda i, n: 100.0) for k in held})
    acts, orders = rules.decide(ctx(rows=rows, flags=fl, ps=ps, state={"cash": 0.0, "positions": held,
                                                                       "pending": [sell]}))
    mine = [a for a in acts if a["symbol"] == "H00"]
    assert [(a["action"], a["rule"], a["blocked_by"]) for a in mine] == [("WATCH", "D22c", [])]
    assert "already ordered" in mine[0]["reason"] and S[-2] in mine[0]["reason"] and EX in mine[0]["reason"]
    assert mine[0]["evidence"] and len(mine[0]["reason"]) <= 240
    assert [(o["side"], o["symbol"]) for o in orders] == [("BUY", "NEW")]
    # not the weekly check: the row is still there, and nothing is ordered
    acts, orders = rules.decide(ctx(rows=rows, flags=fl, ps=ps, weekly=False,
                                    state={"cash": 0.0, "positions": held, "pending": [sell]}))
    assert [a["symbol"] for a in acts] == ["H00"] and orders == []


# ---------------- 01-6 (audit 22 Dec 2026): a SUSPECTED flag is never hidden; the gap counter counts a missing close ----
SUSP = [{"type": "fraud_or_forensic", "level": "SUSPECTED", "evidence": [
    {"source_kind": "newspaper", "source": "Economic Times", "source_ref": "ET 2026-12-04 p.2",
     "published_ist": "2026-12-04T00:00:00+05:30"}]}]


def _flag_text(a):
    return [e["text"] for e in a["evidence"] if "fraud_or_forensic (SUSPECTED)" in e["text"]]


def test_suspected_flag_shown_when_the_held_stock_has_no_close():
    gaps = []
    a, orders = decide_one("AAA", flat(30, lambda i, n: 100.0)[:-1], pos(30), row("AAA", 5), flags={"AAA": SUSP},
                           data_gaps=gaps, data_gap_weeks={"AAA": 1})
    assert (a["action"], a["rule"], a["blocked_by"]) == ("WATCH", "DATA", ["SUSPECTED_RED_FLAG"]) and orders == []
    assert _flag_text(a) and "rank exit" in a["reason"]
    # G033: a stock without a close at the weekly check is a data gap too (it was never counted)
    assert gaps == [{"symbol": "AAA", "weekly_checks": 2, "reasons": ["STALE_PRICES"]}] and "Weekly check 2" in a["reason"]
    gaps = []
    a, _ = decide_one("AAA", flat(30, lambda i, n: 100.0)[:-1], pos(30), row("AAA", 5), weekly=False, data_gaps=gaps)
    assert gaps == [] and a["blocked_by"] == [] and "rank exit" not in a["reason"]


def test_missing_close_asks_for_a_review_by_hand_after_four_weekly_checks():
    a, _ = decide_one("AAA", flat(30, lambda i, n: 100.0)[:-1], pos(30), row("AAA", 5), data_gaps=[],
                      data_gap_weeks={"AAA": 4})
    assert "Weekly check 5 with this gap - review by hand." in a["reason"] and len(a["reason"]) <= 240


def test_suspected_flag_shown_beside_a_trim():
    big = flat(50, lambda i, n: 100.0 if i < n - 1 else 300.0)
    acts, orders = rules.decide(ctx(rows={"AAA": row("AAA", 5)}, weekly=False, flags={"AAA": SUSP},
                                    ps=FakeStore({"AAA": big}),
                                    state={"cash": 850_000.0, "positions": {"AAA": pos(50)}, "pending": []}))
    by = {(a["action"], a["rule"]): a for a in acts}
    assert set(by) == {("TRIM", "D22d"), ("WATCH", "D20")} and [o["side"] for o in orders] == ["TRIM"]
    assert _flag_text(by[("TRIM", "D22d")]) and by[("TRIM", "D22d")]["blocked_by"] == []      # the trim itself is not blocked
    assert by[("WATCH", "D20")]["blocked_by"] == ["SUSPECTED_RED_FLAG"]


def test_suspected_flag_shown_while_the_rank_exit_waits_for_ltcg():
    entry = next(i for i in range(len(S)) if S[i] >= "2025-12-15")
    n = len(S) - entry
    a, orders = decide_one("AAA", flat(n, lambda i, k: 100.0), pos(n), row("AAA", 45), flags={"AAA": SUSP})
    assert (a["action"], a["rule"], a["blocked_by"]) == ("WATCH", "D22f", ["SUSPECTED_RED_FLAG"]) and orders == []
    assert _flag_text(a)


# ---------------- 01-8 (audit 22 Dec 2026): short cash cuts the worst rank, never the last letter ----------------
def _buy(sym, rank=None, execute=S[-1], signal=S[-2], sector=None, value=50_000.0):
    return {"event": "ORDER", "order_id": f"{signal}:BUY:{sym}", "side": "BUY", "symbol": sym, "signal_date": signal,
            "execute_date": execute, "value_inr": value, "fraction": 1.0, "sector": sector,
            **({"rank": rank} if rank is not None else {})}


def _fills(evs, ps, start, asof=ASOF):
    return rules.process_fills(evs, ps, asof, HOLIDAYS, start_value=start, liq_rank={}, costs=COSTS)


@pytest.mark.parametrize("ranks", [(1, 2, 3), (None, None, None)])
def test_when_cash_is_short_the_worst_rank_is_cut(ranks):
    """Three BUYs and cash for two: ZZZ (rank 1) and MMM (rank 2) fill, AAA (rank 3) is cut. Orders written before the
    rank was stored are taken in the order they were recorded (the rank order of their list)."""
    ps = FakeStore({k: [(S[-2], 50.0, 50.0), (S[-1], 50.0, 50.0)] for k in ("AAA", "MMM", "ZZZ")})
    f = _fills([_buy(s, r) for s, r in zip(("ZZZ", "MMM", "AAA"), ranks)], ps, 100_500.0)
    assert [(x["event"], x["symbol"]) for x in f] == [("FILL", "ZZZ"), ("FILL", "MMM"), ("CANCEL", "AAA")]
    if ranks[0]:                                              # with the rank stored, the ledger's order does not matter
        f = _fills([_buy(s, r) for s, r in (("AAA", 3), ("ZZZ", 1), ("MMM", 2))], ps, 100_500.0)
        assert [(x["event"], x["symbol"]) for x in f] == [("FILL", "ZZZ"), ("FILL", "MMM"), ("CANCEL", "AAA")]


def test_a_buy_order_carries_its_rank():
    _, orders = rules.decide(ctx(rows={"B1": row("B1", 7)}))
    assert [(o["symbol"], o["rank"]) for o in orders] == [("B1", 7)]


# ---------------- 01-9 (audit 22 Dec 2026): a BUY waits when the SELL that frees its slot has not filled ----------------
def _full_model(n=20, last=None, sector=lambda s: "X" + s):
    """n positions bought on S[-9]; `last` {symbol: last date with a bar} = suspended from the next session on."""
    held = [f"H{i:02d}" for i in range(n)]
    ser = {s: [(d, 100.0, 100.0) for d in S[-9:] if d <= (last or {}).get(s, ASOF)] for s in held}
    evs = [{"event": "FILL", "order_id": s, "symbol": s, "side": "BUY", "date": S[-9], "raw_open": 100.0,
            "adj_open": 100.0, "value_inr": 40_000.0, "cost_inr": 0.0, "fraction": 1.0, "sector": sector(s)}
           for s in held]
    return ser, evs


def _sell(sym, execute):
    return {"event": "ORDER", "order_id": f"x:SELL:{sym}", "side": "SELL", "symbol": sym, "signal_date": S[-6],
            "execute_date": execute, "fraction": 1.0}


def test_a_buy_waits_for_the_sell_that_frees_its_slot():
    """H00 is suspended on the fill day (S[-5]) and trades again on S[-3]. The best-ranked BUY takes the slot of the SELL
    that filled; the other waits and fills on S[-3], never at the earlier open it had to skip. Never 21 positions."""
    ser, evs = _full_model()
    ser["H00"] = [b for b in ser["H00"] if b[0] not in (S[-5], S[-4])]
    ser.update({"NEW1": [(d, 50.0 + i, 50.0) for i, d in enumerate(S[-6:])],
                "NEW2": [(d, 60.0 + i, 60.0) for i, d in enumerate(S[-6:])]})
    evs += [_sell("H00", S[-5]), _sell("H01", S[-5]), _buy("NEW2", 2, S[-5], S[-6]), _buy("NEW1", 1, S[-5], S[-6])]
    ps = FakeStore(ser)
    done = []
    for day, want, n in ((S[-5], ["H01", "NEW1"], 20), (S[-4], [], 20), (S[-3], ["H00", "NEW2"], 20)):
        f = _fills(evs + done, ps, 1_000_000.0, asof=day)
        assert [x["symbol"] for x in f] == want and all(x["event"] == "FILL" and x["date"] == day for x in f)
        done += f
        assert len(led.replay(evs + done, 1_000_000.0)["positions"]) == n
    assert done[-1]["adj_open"] == 63.0
    # one later run that sees all the days at once books the same fills
    assert [(x["symbol"], x["date"]) for x in _fills(evs, ps, 1_000_000.0, asof=S[-3])] == \
        [("H00", S[-3]), ("H01", S[-5]), ("NEW1", S[-5]), ("NEW2", S[-3])]


def test_a_waiting_buy_is_cancelled_when_the_sell_never_fills():
    ser, evs = _full_model(last={"H00": S[-6]})
    ser["NEW"] = [(d, 50.0, 50.0) for d in S[-6:]]
    evs += [_sell("H00", S[-5]), _buy("NEW", 1, S[-5], S[-6])]
    f = _fills(evs, FakeStore(ser), 1_000_000.0)
    assert [(x["event"], x["symbol"]) for x in f] == [("CANCEL", "H00"), ("CANCEL", "NEW")]
    assert "slot" in f[1]["reason"] and "5 sessions" in f[1]["reason"]


def test_a_buy_waits_while_the_unfilled_sell_keeps_its_sector_full():
    """18 positions, 5 in Power; H00 (Power) is ordered out but suspended: the Power BUY would make six."""
    sec = lambda s: "Power" if s in ("H00", "H01", "H02", "H03", "H04") else "X" + s     # noqa: E731
    ser, evs = _full_model(18, last={"H00": S[-2]}, sector=sec)
    ser.update({k: [(d, 50.0, 50.0) for d in S[-3:]] for k in ("PWR", "OTH")})
    evs += [_sell("H00", S[-1]), _buy("PWR", 1, sector="Power"), _buy("OTH", 2, sector="IT")]
    assert [x["symbol"] for x in _fills(evs, FakeStore(ser), 1_000_000.0)] == ["OTH"]


def test_the_sector_buy_is_cancelled_with_the_sell_that_never_filled():
    """As above, but the SELL is cancelled after 5 sessions: the Power BUY was then filled the same evening, dated back to
    the open of 5 sessions earlier, as the sixth Power stock."""
    sec = lambda s: "Power" if s in ("H00", "H01", "H02", "H03", "H04") else "X" + s     # noqa: E731
    ser, evs = _full_model(18, last={"H00": S[-6]}, sector=sec)
    ser["PWR"] = [(d, 50.0, 50.0) for d in S[-6:]]
    evs += [_sell("H00", S[-5]), _buy("PWR", 1, S[-5], S[-6], sector="Power")]
    f = _fills(evs, FakeStore(ser), 1_000_000.0)
    assert [(x["event"], x["symbol"]) for x in f] == [("CANCEL", "H00"), ("CANCEL", "PWR")]
