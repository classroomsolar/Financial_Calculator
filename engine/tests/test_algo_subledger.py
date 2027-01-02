"""RN-3 (G068, G153, G164, G165): per-strategy paper sub-ledgers (engine/algo/subledger.py). SYNTHETIC data only.

Covers: a stop books exactly one exit fill at the next open with costs_tax.trade_cost; an entry without free cash is
SKIPPED_NO_CASH (never leveraged) and max_positions caps the orders; a re-run on the same close changes nothing; the
morning run never writes the file; a partial (scale-out) fill is booked once; the Turtle book is net of costs; a broken
hash chain stops that book (fail closed); the streak alarm (AMBER above p95, RED above the max) never changes a status;
the validator's RN-3 checks; the pipeline writes the file in a persisted evening run.
"""
import copy
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest_fixtures as bf  # noqa: E402
import costs_tax  # noqa: E402
import validate_latest_json as v  # noqa: E402
from algo import algo_backtest as ab  # noqa: E402
from algo import live  # noqa: E402
from algo import strategies as S  # noqa: E402
from algo import subledger as SL  # noqa: E402
from algo.data import AlgoData  # noqa: E402
from algo.signals import SignalEngine  # noqa: E402

import decision_helpers as H  # noqa: E402

CFG = ab.load_cfg()
MODEL = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
BCFG = json.loads((ENGINE / "config" / "backtest.json").read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
NOTIONAL = float(MODEL["paper_ledger"]["start_value_inr"])


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    root = tmp_path_factory.mktemp("subledger_store")
    info = bf.write_store(root / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    d = AlgoData.from_store(root / "a", sectors=sectors, fixed_universe=syms, model=MODEL, bcfg=BCFG)
    return {"store": root / "a", "syms": syms, "sectors": sectors, "data": d}


def strat(sid):
    return next(s for s in CFG["strategies"] if s["id"] == sid)


def one(cfg_strat):
    """A config with one BUY strategy (the book under test) and the shared sizing."""
    return {**CFG, "strategies": [cfg_strat]}


def adv(doc, fx, cfg, asof, hits=None):
    eng = SignalEngine(fx["data"], cfg)
    return SL.advance(doc, eng=eng, cfg=cfg, asof=asof, hits=hits or {}, costs=COSTS, notional=NOTIONAL)


def events(doc, sid, kind=None):
    return [e for e in doc["books"][sid]["events"] if kind is None or e["event"] == kind]


def _stop_day(fx):
    """A (symbol, k) where the session after k closes below 99.9% of its own open (the stop will be hit)."""
    d = fx["data"]
    cal = d.calendar
    for k in range(300, len(cal) - 3):
        for sym in fx["syms"]:
            x = d.series[sym]
            i = x.pos.get(cal[k + 1])
            if i is not None and x.pos.get(cal[k + 2]) is not None and x.c[i] < 0.998 * x.o[i]:
                return sym, k
    raise AssertionError("no SYNTHETIC stop day")


def test_stop_books_exactly_one_exit_fill_at_next_open_with_costs(fx):
    d, cal = fx["data"], fx["data"].calendar
    sym, k = _stop_day(fx)
    x = d.series[sym]
    st = strat("ma_cross_20_50")
    cfg = one(st)
    stop = 0.999 * x.o[x.pos[cal[k + 1]]]
    doc = adv(None, fx, cfg, cal[k], {st["id"]: [{"symbol": sym, "stop": stop, "target": None, "reasons": ["t"]}]})
    assert [e["event"] for e in events(doc, st["id"])] == ["ORDER"]
    doc = adv(doc, fx, cfg, cal[k + 2])
    fills = events(doc, st["id"], "FILL")
    assert [f["side"] for f in fills] == ["BUY", "SELL"]
    sell = fills[1]
    i2 = x.pos[cal[k + 2]]
    assert sell["date"] == cal[k + 2] and sell["adj_open"] == round(x.o[i2], 4)          # the next open
    buy_value = fills[0]["value_inr"]
    want = costs_tax.trade_cost("sell", sell["value_inr"], cal[k + 2],
                                liquidity_bucket=d.liquidity_bucket(sym, cal[k + 1]), constants=COSTS)["total_inr"]
    assert sell["cost_inr"] == round(want, 2) and buy_value > 0
    sells = [e for e in events(doc, st["id"], "ORDER") if e["side"] == "SELL"]
    assert len(sells) == 1 and sells[0]["rule"] == "STOPPED"
    book = doc["books"][st["id"]]
    assert book["positions"] == {} and len(book["closed"]) == 1 and book["closed"][0]["exit_reason"] == "STOPPED"
    assert SL.chain_ok(book["events"]) is None


def _tight_hits(fx, k, n):
    d, cal = fx["data"], fx["data"].calendar
    out = []
    for sym in fx["syms"]:
        x = d.series[sym]
        i = x.pos.get(cal[k + 1])
        if i is not None and x.pos.get(cal[k]) is not None:
            out.append({"symbol": sym, "stop": 0.995 * x.o[i], "target": None, "reasons": ["t"]})
        if len(out) == n:
            return out
    raise AssertionError("not enough symbols")


def test_twelve_signals_on_ten_lakh_stop_at_cash_and_max_positions(fx):
    cal = fx["data"].calendar
    k = 320
    # max_positions 10 (the config): only 10 of 12 signals become orders (free slots, as the backtest)
    st = strat("ma_cross_20_50")
    doc = adv(None, fx, one(st), cal[k], {st["id"]: _tight_hits(fx, k, 12)})
    assert len(events(doc, st["id"], "ORDER")) == 10
    # 12 slots: risk 0.5% of price -> each buy capped at 10% of Rs 10 lakh; the cash runs out -> SKIPPED_NO_CASH
    st12 = {**st, "max_positions": 12}
    doc = adv(None, fx, one(st12), cal[k], {st["id"]: _tight_hits(fx, k, 12)})
    doc = adv(doc, fx, one(st12), cal[k + 1])
    book = doc["books"][st["id"]]
    fills = events(doc, st["id"], "FILL")
    skipped = [e for e in events(doc, st["id"], "CANCEL") if e["reason"] == "SKIPPED_NO_CASH"]
    assert len(fills) + len(skipped) == 12 and len(skipped) >= 1 and book["skipped_no_cash"] == len(skipped)
    assert all(f["value_inr"] <= 0.10 * NOTIONAL + 0.01 for f in fills)
    assert book["cash_inr"] >= 0                                                         # never leveraged
    assert sum(f["value_inr"] + f["cost_inr"] for f in fills) <= NOTIONAL + 0.01


def test_rerun_is_idempotent(fx):
    cal = fx["data"].calendar
    st = strat("ma_cross_20_50")
    doc = adv(None, fx, one(st), cal[330], {st["id"]: _tight_hits(fx, 330, 3)})
    doc = adv(doc, fx, one(st), cal[335])
    again = adv(doc, fx, one(st), cal[335], {st["id"]: _tight_hits(fx, 335, 3)})
    assert again["books"] == doc["books"]                   # same close: nothing changes, no new orders
    older = adv(doc, fx, one(st), cal[333])
    assert older["books"] == doc["books"]                   # an older close never rewinds a book


def test_partial_fill_booked_once(fx):
    d, cal = fx["data"], fx["data"].calendar
    st = strat("donchian_55_half_1r")
    eng = SignalEngine(d, one(st))
    for k in range(300, 380):
        found = None
        for sym in fx["syms"]:
            x = d.series[sym]
            i = x.pos.get(cal[k])
            if i is None or x.pos.get(cal[k + 1]) is None:
                continue
            entry = x.c[i] / 1.05
            chk = {"stop": entry * 0.97, "stop0": entry * 0.97, "target": None, "high_close": x.c[i], "sessions": 1,
                   "entry_price": entry}
            if (S.exit_check(st, x, eng.ind(sym), i, eng.context(cal[k]), dict(chk)) or ("",))[0] == "SCALE_OUT":
                found = (sym, i, entry)
                break
        if found:
            break
    assert found, "no SYNTHETIC scale-out day"
    sym, i, entry = found
    doc = SL.new_doc()
    b = doc["books"][st["id"]] = SL.new_book(st["id"], NOTIONAL, cal[k - 1])
    b["last_asof"] = cal[k - 1]
    b["cash_inr"] = NOTIONAL - 100_000
    b["positions"][sym] = {"entry_date": cal[k - 1], "entry_price": entry, "entry_value_inr": 100_000.0, "left": 1.0,
                           "basis_inr": 100_100.0, "basis0_inr": 100_100.0, "stop": entry * 0.97, "stop0": entry * 0.97,
                           "target": None, "high_close": None, "sessions": 0, "last_close": entry, "scaled": False,
                           "legs_net_inr": 0.0, "legs_r": 0.0, "signal_date": cal[k - 2]}
    doc = SL.advance(doc, eng=eng, cfg=one(st), asof=cal[k + 20], hits={}, costs=COSTS, notional=NOTIONAL)
    partial = [e for e in events(doc, st["id"], "FILL") if e.get("scale_out")]
    assert len(partial) == 1 and partial[0]["fraction"] == 0.5 and partial[0]["date"] == cal[k + 1]
    assert partial[0]["cost_inr"] > 0                       # the partial leg pays its own costs
    orders = [e for e in events(doc, st["id"], "ORDER") if e.get("rule") == "SCALE_OUT"]
    assert len(orders) == 1


def test_turtle_subledger_net_of_costs(fx):
    cal = fx["data"].calendar
    st = strat("turtle_50_20")
    hits = _tight_hits(fx, 340, 1)
    doc = adv(None, fx, one(st), cal[340], {st["id"]: hits})
    doc = adv(doc, fx, one(st), cal[341])
    b = doc["books"][st["id"]]
    f = events(doc, st["id"], "FILL")[0]
    want = costs_tax.trade_cost("buy", f["value_inr"], cal[341],
                                liquidity_bucket=fx["data"].liquidity_bucket(hits[0]["symbol"], cal[340]),
                                constants=COSTS)["total_inr"]
    assert f["cost_inr"] == round(want, 2) and b["costs_inr"] == pytest.approx(want)
    pos = b["positions"][hits[0]["symbol"]]
    assert pos["basis_inr"] == pytest.approx(f["value_inr"] + want, abs=0.01)   # the cost is in the basis
    rows, _ = SL.view(doc, one(st), None)
    assert rows[0]["costs_inr"] == round(want, 2) and rows[0]["research"] is True


def test_broken_chain_is_shown_and_never_advanced(fx):
    cal = fx["data"].calendar
    st = strat("ma_cross_20_50")
    doc = adv(None, fx, one(st), cal[330], {st["id"]: _tight_hits(fx, 330, 2)})
    bad = copy.deepcopy(doc)
    bad["books"][st["id"]]["events"][0]["symbol"] = "EDITED"
    out = adv(bad, fx, one(st), cal[336])
    b = out["books"][st["id"]]
    assert b["status"] == "BROKEN" and "hash chain broken" in b["reason"] and b["last_asof"] == cal[330]
    rows, alarms = SL.view(out, one(st), None)
    assert rows[0]["status"] == "BROKEN" and rows[0]["streak_level"] is None and alarms == []


def _book_with_losses(n_loss, sid="ma_cross_20_50"):
    doc = SL.new_doc()
    b = doc["books"][sid] = SL.new_book(sid, NOTIONAL, "2026-01-01")
    b["last_asof"] = "2026-03-01"
    b["closed"] = [{"symbol": "W", "entry_date": "2026-01-02", "exit_date": "2026-01-05", "exit_reason": "EXITED",
                    "net_inr": 500.0, "net_return_pct": 1.0, "r_multiple": 1.0, "scaled_out": False}]
    b["closed"] += [{"symbol": f"L{j}", "entry_date": "2026-01-06", "exit_date": f"2026-02-{j + 1:02d}",
                     "exit_reason": "STOPPED", "net_inr": -100.0, "net_return_pct": -1.0, "r_multiple": -1.0,
                     "scaled_out": False} for j in range(n_loss)]
    return doc


def _stats(p95, mx, to=None):
    return {"run_date": "2026-12-09", "data_window": {"from": "x", "to": to}, "labels": ["SYNTHETIC"],
            "strategies": {s["id"]: {"status": "ACTIVE", "status_reasons": [], "vwap": {},
                                     "next_open": {"losing_streak": {"p95_losing_streak": p95,
                                                                     "max_losing_streak": mx}}}
                           for s in CFG["strategies"]}}


def test_streak_alarm_above_p95_only():
    cfg = one(strat("ma_cross_20_50"))
    for n, want in ((3, "OK"), (4, "AMBER"), (5, "AMBER"), (6, "RED")):
        rows, alarms = SL.view(_book_with_losses(n), cfg, _stats(3, 5))
        assert rows[0]["current_losing_streak"] == n and rows[0]["streak_level"] == want, n
        assert [a["level"] for a in alarms] == ([] if want == "OK" else [want])
        if alarms:
            assert alarms[0]["code"] == "STRATEGY_STREAK" and "status is unchanged" in alarms[0]["text"]
    rows, alarms = SL.view(_book_with_losses(9), cfg, None)      # no backtest figures: no level, no alarm
    assert rows[0]["streak_level"] is None and alarms == []
    assert SL.current_losing_streak([]) == 0 and SL.streak_level(2, None, None) is None


def test_streak_level_red_only_above_worst_and_p95_g274():
    """G274 (AR-A09): when the worst backtest streak is BELOW its p95 (10 of 17 BUY strategies in algo_stats.json,
    e.g. ma_cross_20_50 worst 14, p95 17), a streak inside the p95 range is not RED: AMBER above p95, RED only above
    max(worst, p95). The old case p95 < worst is unchanged."""
    assert SL.streak_level(15, 17, 14) == "OK"            # was RED before G274 (above the worst 14, inside p95 17)
    assert SL.streak_level(17, 17, 14) == "OK"
    assert SL.streak_level(18, 17, 14) == "RED"           # above both 14 and 17
    assert SL.streak_level(14, 17, 14) == "OK"
    # p95 < worst (the old case): AMBER above p95, RED above the worst - unchanged
    assert [SL.streak_level(n, 3, 5) for n in (3, 4, 5, 6)] == ["OK", "AMBER", "AMBER", "RED"]
    # p95 == worst: nothing between them, so straight from OK to RED
    assert [SL.streak_level(n, 4, 4) for n in (4, 5)] == ["OK", "RED"]
    # no worst figure: RED never shows, AMBER above p95
    assert [SL.streak_level(n, 3, None) for n in (3, 4, 40)] == ["OK", "AMBER", "AMBER"]


def test_streak_alarm_worst_below_p95_g274():
    """G274 through the sub-ledger view: worst 14 < p95 17 - 15 losses in a row give no alarm, 18 give RED; the RED
    text names both yardsticks."""
    cfg = one(strat("ma_cross_20_50"))
    rows, alarms = SL.view(_book_with_losses(15), cfg, _stats(17, 14))
    assert rows[0]["current_losing_streak"] == 15 and rows[0]["streak_level"] == "OK" and alarms == []
    rows, alarms = SL.view(_book_with_losses(18), cfg, _stats(17, 14))
    assert rows[0]["streak_level"] == "RED" and [a["level"] for a in alarms] == ["RED"]
    assert "14" in alarms[0]["text"] and "17" in alarms[0]["text"] and "status is unchanged" in alarms[0]["text"]


def test_streak_level_g274_never_changes_status(fx):
    """G274: the level is a watch note only - a RED streak with worst < p95 leaves the strategy ACTIVE."""
    d = fx["data"]
    sec, _side, _ = live.build(data=d, asof=d.calendar[-1], eligible=set(fx["syms"]), sectors=fx["sectors"],
                               model=MODEL, bcfg=BCFG, regime_state="RISK_ON", no_new_buys=False, paused=False,
                               red_flags={}, open_doc=None, mode="morning", persist=True, label="SYNTHETIC_TEST_ONLY",
                               stats=_stats(17, 14, d.calendar[-1]), subledger_doc=_book_with_losses(18))
    assert next(r for r in sec["strategies"] if r["id"] == "ma_cross_20_50")["status"] == "ACTIVE"


def test_alarm_never_changes_status(fx):
    d = fx["data"]
    asof = d.calendar[-1]
    sec, side, _ = live.build(data=d, asof=asof, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL,
                              bcfg=BCFG, regime_state="RISK_ON", no_new_buys=False, paused=False, red_flags={},
                              open_doc=None, mode="morning", persist=True, label="SYNTHETIC_TEST_ONLY",
                              stats=_stats(3, 5, asof), subledger_doc=_book_with_losses(6))
    row = next(r for r in sec["strategies"] if r["id"] == "ma_cross_20_50")
    assert row["status"] == "ACTIVE"                                         # RED streak, status unchanged
    assert [(a["strategy"], a["level"]) for a in sec["streak_alarms"]] == [("ma_cross_20_50", "RED")]
    assert side == {}                                                         # the morning run never writes
    doc = {"schema_version": "2.1", "data_asof": asof, "regime": {"state": "RISK_ON"}, "algo": sec,
           "freshness": {"no_new_buys": False}, "paused": False, "red_flags": []}
    assert v._check_algo(doc, set(), False, False, "RISK_ON") == []
    bad = copy.deepcopy(doc)
    bad["algo"]["streak_alarms"] = []
    assert any("without its STRATEGY_STREAK alarm" in e for e in v._check_algo(bad, set(), False, False, "RISK_ON"))
    bad2 = copy.deepcopy(doc)
    r2 = next(r for r in bad2["algo"]["subledgers"] if r["strategy"] == "ma_cross_20_50")
    r2["value_inr"] += 5
    assert any("value_inr" in e for e in v._check_algo(bad2, set(), False, False, "RISK_ON"))
    # G359: more frozen positions than open ones, or one named twice, can not be right
    fz = {"symbol": "SYNA", "code": "DATA_CHECK", "reason": "SYNTHETIC", "valued_at_close_of": "2026-12-01"}
    for n_open, frozen, ok in ((1, [fz], True), (0, [fz], False), (2, [fz, fz], False)):
        bad3 = copy.deepcopy(doc)
        next(r for r in bad3["algo"]["subledgers"] if r["strategy"] == "ma_cross_20_50").update(open_positions=n_open, frozen_positions=frozen)
        assert any("frozen_positions" in e for e in v._check_algo(bad3, set(), False, False, "RISK_ON")) != ok
    txt = json.dumps(sec["subledgers"])
    assert '"quantity"' not in txt and '"qty"' not in txt and '"units"' not in txt


def test_morning_run_never_writes_and_evening_persist_does(fx):
    d = fx["data"]
    asof = d.calendar[-1]
    kw = dict(data=d, asof=asof, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL, bcfg=BCFG,
              regime_state="RISK_ON", no_new_buys=False, paused=False, red_flags={}, open_doc=None,
              label="SYNTHETIC_TEST_ONLY", stats=_stats(3, 5))
    _, side_m, _ = live.build(mode="morning", persist=True, **kw)
    assert live.SUBLEDGER_FILE not in side_m
    sec_e, side_e, _ = live.build(mode="evening", persist=True, **kw)
    doc = side_e[live.SUBLEDGER_FILE]
    assert doc["written_by"] == "evening" and doc["last_asof"] == asof
    buy_ids = {s["id"] for s in CFG["strategies"] if s["side"] == "BUY"}
    assert set(doc["books"]) == buy_ids and {r["strategy"] for r in sec_e["subledgers"]} == buy_ids
    _, side_np, _ = live.build(mode="evening", persist=False, **kw)
    assert live.SUBLEDGER_FILE not in side_np                                 # shown, not written
    sec_m, _, _ = live.build(mode="morning", persist=False, subledger_doc=doc, **kw)
    assert [r["events"] for r in sec_m["subledgers"]] == [r["events"] for r in sec_e["subledgers"]]


def test_subledger_error_never_stops_the_algo_section(fx, monkeypatch):
    d = fx["data"]
    monkeypatch.setattr(SL, "advance", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    sec, side, pst = live.build(data=d, asof=d.calendar[-1], eligible=set(fx["syms"]), sectors=fx["sectors"],
                                model=MODEL, bcfg=BCFG, regime_state="RISK_ON", no_new_buys=False, paused=False,
                                red_flags={}, open_doc=None, mode="evening", persist=True, label="SYNTHETIC_TEST_ONLY",
                                stats=_stats(3, 5))
    assert sec["status"] == "OK" and sec["subledgers"] == [] and sec["subledgers_status"]["status"] == "failed"
    assert live.SUBLEDGER_FILE not in side


def test_pipeline_evening_persist_writes_the_subledger_file(tmp_path):
    e = H.env(tmp_path)
    res = H.run(e, mode="evening", persist=True)
    doc = res["doc"]
    assert v.validate(doc, require_version="2.1") == []
    assert doc["algo"]["status"] == "OK" and doc["algo"]["subledgers_status"]["status"] == "ok"
    assert live.SUBLEDGER_FILE in res["side_files"] and doc["algo"]["subledgers"]
    res2 = H.run(e, mode="morning", persist=True)
    assert live.SUBLEDGER_FILE not in res2["side_files"]


def test_validator_streak_level_matches_g274_rule(fx):
    """G274 lead fix: the validator recomputes streak_level with the SAME rule as subledger.streak_level - worst 14 <
    p95 17: 15 losses = OK (no alarm), 18 = RED; the old validator rule (RED above the worst alone) failed the 15 case."""
    d = fx["data"]
    asof = d.calendar[-1]
    for n, want in ((15, "OK"), (18, "RED")):
        sec, _side, _ = live.build(data=d, asof=asof, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL,
                                   bcfg=BCFG, regime_state="RISK_ON", no_new_buys=False, paused=False, red_flags={},
                                   open_doc=None, mode="morning", persist=True, label="SYNTHETIC_TEST_ONLY",
                                   stats=_stats(17, 14), subledger_doc=_book_with_losses(n))
        row = next(r for r in sec["subledgers"] if r["strategy"] == "ma_cross_20_50")
        assert row["streak_level"] == want
        doc = {"schema_version": "2.1", "data_asof": asof, "regime": {"state": "RISK_ON"}, "algo": sec,
               "freshness": {"no_new_buys": False}, "paused": False, "red_flags": []}
        assert v._check_algo(doc, set(), False, False, "RISK_ON") == [], n


# ============================================================================ 04-1: a split / bonus re-bases the store
def _rebased(fx, sym, f, ex, *, recorded=True):
    """A copy of the module data after a split of `sym` on `ex`: the whole adjusted series x f, event recorded."""
    d = copy.copy(fx["data"])
    d.series = dict(d.series)
    x = d.series[sym] = copy.copy(d.series[sym])
    for k in ("o", "h", "l", "c"):
        setattr(x, k, [q * f for q in getattr(x, k)])
    x.entry = {**x.entry, "corporate_actions": {
        "status": "ok", "applied": [{"exDate": ex, "actionType": "BONUS", "factor": f}] if recorded else []}}
    return {**fx, "data": d}


HOLD = {**strat("breakout_52w"), "trailing": None, "time_exit_sessions": None, "target": None}


def test_position_across_bonus_keeps_its_value(fx):
    """04-1 (critical): before, a 1:1 bonus booked a false -50% trade in the paper account."""
    cal, k, sym = fx["data"].calendar, 330, fx["syms"][0]
    x, cfg, sid = fx["data"].series[sym], one(HOLD), HOLD["id"]
    hit = {sid: [{"symbol": sym, "stop": 0.5 * x.c[x.pos[cal[k]]], "target": 9 * x.c[x.pos[cal[k]]], "reasons": ["t"]}]}
    day2 = adv(adv(None, fx, cfg, cal[k], hit), fx, cfg, cal[k + 2])
    want = adv(day2, fx, cfg, cal[k + 4])["books"][sid]
    fx2 = _rebased(fx, sym, 0.5, cal[k + 3])
    got = adv(day2, fx2, cfg, cal[k + 4])["books"][sid]
    assert got["nav_prev_inr"] == pytest.approx(want["nav_prev_inr"]) and got["closed"] == []
    p, q = got["positions"][sym], want["positions"][sym]
    for f in ("entry_price", "stop", "stop0", "target", "high_close", "last_close"):
        assert p[f] == pytest.approx(0.5 * q[f]), f
    ev = [e for e in got["events"] if e["event"] == "REBASE"]
    assert len(ev) == 1 and ev[0]["factor"] == 0.5 and SL.chain_ok(got["events"]) is None


def test_pending_buy_across_bonus_is_filled_not_cancelled(fx):
    """04-1: the pending order's stop follows the bonus (before: AT_OR_BELOW_STOP); also for an order stored before the
    reference close was kept."""
    cal, k, sym = fx["data"].calendar, 330, fx["syms"][0]
    x, cfg, sid = fx["data"].series[sym], one(HOLD), HOLD["id"]
    stop = 0.9 * x.c[x.pos[cal[k]]]
    doc = adv(None, fx, cfg, cal[k], {sid: [{"symbol": sym, "stop": stop, "target": None, "reasons": ["t"]}]})
    old = copy.deepcopy(doc)
    old["books"][sid]["pending"][0].pop("ref_close")
    for d0 in (doc, old):
        b = adv(d0, _rebased(fx, sym, 0.5, cal[k + 1]), cfg, cal[k + 1])["books"][sid]
        assert b["positions"][sym]["stop0"] == pytest.approx(0.5 * stop)


def test_position_with_an_unknown_factor_is_frozen_never_sold(fx):
    """04-1 (lead's rule): an unexplained jump is DATA: value kept at the last known close, no exit, no fill; a pending
    BUY is cancelled with the reason."""
    cal, k, sym = fx["data"].calendar, 330, fx["syms"][0]
    x, cfg, sid = fx["data"].series[sym], one(HOLD), HOLD["id"]
    hit = {sid: [{"symbol": sym, "stop": 0.8 * x.c[x.pos[cal[k]]], "target": None, "reasons": ["t"]}]}
    day0 = adv(None, fx, cfg, cal[k], hit)
    day2 = adv(day0, fx, cfg, cal[k + 2])
    bad = _rebased(fx, sym, 0.5, cal[k + 3], recorded=False)
    b = adv(day2, bad, cfg, cal[k + 4])["books"][sid]
    assert b["nav_prev_inr"] == pytest.approx(day2["books"][sid]["nav_prev_inr"])
    assert b["pending"] == [] and b["closed"] == [] and "no recorded split" in b["positions"][sym]["data_check"]
    b = adv(day0, bad, cfg, cal[k + 1])["books"][sid]
    assert [e["reason"] for e in b["events"] if e["event"] == "CANCEL"] == ["DATA_CHECK"] and b["positions"] == {}


# ============================================================================ 04-2: a dividend ex-date is no stop
def test_dividend_is_credited_and_never_a_stop(fx):
    """04-2: before, the paper account booked a payout as a stop-loss and never got the dividend."""
    cal, k, sym = fx["data"].calendar, 330, fx["syms"][0]
    d = copy.copy(fx["data"])
    d.series = dict(d.series)
    x = d.series[sym] = copy.copy(d.series[sym])
    i, raw = x.pos[cal[k + 3]], {b["date"]: b["close"] for b in x.raw_pc}
    for f in ("o", "h", "l", "c"):
        v = getattr(x, f)
        setattr(x, f, v[:i] + [q * 0.8 for q in v[i:]])
    x.entry = {**x.entry, "corporate_actions": {"status": "ok", "dividend_events": [
        {"exDate": cal[k + 3], "actionType": "DIVIDEND",
         "purpose": f"Special Dividend - Rs {0.2 * raw[cal[k + 2]]:.4f} Per Share"}]}}
    cfg, sid = one(HOLD), HOLD["id"]
    hit = {sid: [{"symbol": sym, "stop": 0.85 * x.c[x.pos[cal[k]]], "target": None, "reasons": ["t"]}]}
    want = adv(adv(None, fx, cfg, cal[k], hit), fx, cfg, cal[k + 3])["books"][sid]
    b = adv(adv(None, {**fx, "data": d}, cfg, cal[k], hit), {**fx, "data": d}, cfg, cal[k + 3])["books"][sid]
    assert b["pending"] == [] and b["closed"] == [] and sym in b["positions"]
    ev = events({"books": {sid: b}}, sid, "DIVIDEND")
    assert len(ev) == 1 and ev[0]["credited_inr"] == round(b["dividends_inr"], 2) > 0
    # value = the same account without a payout, less 20% of the ex-day move (the cash part no longer moves)
    assert b["nav_prev_inr"] == pytest.approx(want["nav_prev_inr"], rel=2e-3) and SL.chain_ok(b["events"]) is None


# ============================================================================ 04-4: an evening that did not run
def _evening(fx, asof, prev=None, **kw):
    """One persisted evening run of the whole algo section at `asof` (all strategies ACTIVE)."""
    st = {"run_date": "2026-12-09", "data_window": {"from": "x", "to": asof}, "labels": ["SYNTHETIC"],
          "strategies": {s["id"]: {"status": "ACTIVE", "status_reasons": [], "next_open": {}, "vwap": {}}
                         for s in CFG["strategies"] if s["side"] == "BUY"}}
    a = dict(data=fx["data"], asof=asof, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL, bcfg=BCFG,
             regime_state="RISK_ON", no_new_buys=False, paused=False, red_flags={}, mode="evening", persist=True,
             open_doc=(prev or {}).get(live.OPEN_FILE), subledger_doc=(prev or {}).get(live.SUBLEDGER_FILE),
             label="SYNTHETIC_TEST_ONLY", stats=st)
    sec, side, _ = live.build(**(a | kw))
    return sec, side


def test_missed_evening_signals_are_caught_up_or_recorded(fx, monkeypatch):
    """04-4: the evening of T+1 did not run. Before, its signals were lost from the tracker and every sub-ledger without
    a word. Now the run of T+2 works them out from the stored closes, marked late, never as an entry."""
    monkeypatch.setattr(live, "regime_on", lambda data, day, span=200: "RISK_ON")
    cal = fx["data"].calendar
    k = next(k for k in range(340, 400) if any(h["strategy"] == "breakout_52w" for h in
                                               SignalEngine(fx["data"], CFG).signals_on(cal[k])))
    _, e0 = _evening(fx, cal[k - 1])
    _, e1 = _evening(fx, cal[k], e0)
    _, want = _evening(fx, cal[k + 1], e1)                            # every evening ran
    sec, got = _evening(fx, cal[k + 1], e0)                           # the evening of cal[k] did not
    key = lambda o: (o["strategy"], o["symbol"], o["signal_at"], o["state"])  # noqa: E731
    f = live.OPEN_FILE
    assert [key(o) for o in got[f]["open"]] == [key(o) for o in want[f]["open"]]
    assert {key(o) for o in got[f]["closed"]} == {key(o) for o in want[f]["closed"]}
    late = [o for o in got[f]["open"] if o.get("late")]
    assert late and all(o["signal_at"] == cal[k] for o in late)
    rows = [r for r in sec["open_signals"] if r["signal_at"] == cal[k] and r["state"] == "VALID"]
    assert rows and all("LATE_SIGNAL" in r["blocked_by"] and r["state_reason"].startswith("LATE: ") for r in rows)
    assert not any(s["signal_at"] == cal[k] for s in sec["signals"])                      # never an actionable row
    a, b = got[live.SUBLEDGER_FILE]["books"], want[live.SUBLEDGER_FILE]["books"]
    assert {s: x["nav_prev_inr"] for s, x in a.items()} == {s: x["nav_prev_inr"] for s, x in b.items()}
    marked = [e for x in a.values() for e in x["events"] if e.get("late")]
    assert marked and all(e["event"] == "ORDER" and e["signal_date"] == cal[k] for e in marked)
    # a missed evening with the index below its 200-EMA (or unknown) gives no late entry
    monkeypatch.setattr(live, "regime_on", lambda data, day, span=200: "UNKNOWN")
    _, got = _evening(fx, cal[k + 1], e0)
    assert not any(o.get("late") for o in got[f]["open"])


def test_regime_of_a_past_session_is_read_from_the_stored_index(fx):
    """04-4: NIFTY 50 close vs its 200-EMA on that session; no index bar that day = UNKNOWN (no entry)."""
    d = copy.copy(fx["data"])
    days = d.calendar[:260]
    for last, want in ((90.0, "RISK_OFF"), (110.0, "RISK_ON")):
        d.index = {"Nifty 50": {"dates": days, "close": [100.0] * 258 + [last, 100.0]}}
        assert live.regime_on(d, days[258]) == want
    assert live.regime_on(d, d.calendar[261]) == "UNKNOWN"


def test_unexplained_jump_freezes_the_position_and_says_so(fx):
    """07-2: no exit and no loss is read off a jump no listed event explains."""
    cal, k, sym = fx["data"].calendar, 330, fx["syms"][0]
    cfg, sid = one(HOLD), HOLD["id"]
    d = copy.copy(fx["data"])
    d.series = dict(d.series)
    x = d.series[sym] = copy.copy(d.series[sym])
    i = x.pos[cal[k + 3]]
    for f in ("o", "h", "l", "c"):
        v = getattr(x, f)
        setattr(x, f, v[:i] + [q * 0.5 for q in v[i:]])
    x.entry = {**x.entry, "flags": [f"UNEXPLAINED_MOVE {cal[k + 3]}"]}
    hit = {sid: [{"symbol": sym, "stop": 0.8 * x.c[x.pos[cal[k]]], "target": None, "reasons": ["t"]}]}
    day2 = adv(adv(None, {**fx, "data": d}, cfg, cal[k], hit), {**fx, "data": d}, cfg, cal[k + 2])
    b = adv(day2, {**fx, "data": d}, cfg, cal[k + 5])["books"][sid]
    assert b["closed"] == [] and b["pending"] == [] and f"jump on {cal[k + 3]}" in b["positions"][sym]["data_check"]
    assert b["nav_prev_inr"] == pytest.approx(day2["books"][sid]["nav_prev_inr"])


# ============================================================================ AS-39: a demerger ex-date (SYNTHETIC)
def _demerged(fx, sym, ex, *, f=0.612, flags=None):
    """A copy of the module data in which value left `sym` on `ex`: the bars from ex on x f, the ones before it
    unchanged (NSE gives no ratio: store flag DEMERGER_UNADJUSTED)."""
    d = copy.copy(fx["data"])
    d.series = dict(d.series)
    x = d.series[sym] = copy.copy(d.series[sym])
    i = x.pos[ex]
    for k in ("o", "h", "l", "c"):
        v = getattr(x, k)
        setattr(x, k, v[:i] + [q * f for q in v[i:]])
    x.entry = {**x.entry, "flags": [f"DEMERGER_UNADJUSTED {ex}"] if flags is None else flags}
    return {**fx, "data": d}


def _demerger_factor(fx, sym, ex, f=0.612):
    """The same store after the reviewed price-factor row: the bars before ex x f too, flag DEMERGER_ADJUSTED."""
    out = _rebased(fx, sym, f, ex, recorded=False)
    x = out["data"].series[sym]
    x.entry = {**x.entry, "flags": [f"DEMERGER_ADJUSTED {ex}"], "corporate_actions": {
        "status": "ok", "applied": [], "price_factors": [{"exDate": ex, "actionType": "DEMERGER_PRICE_FACTOR", "factor": f}]}}
    return out


def _evenings(doc, fx, cfg, days):
    for day in days:
        doc = adv(doc, fx, cfg, day)
    return doc


def _hit(fx, sym, day, stop=0.8):
    x = fx["data"].series[sym]
    return {HOLD["id"]: [{"symbol": sym, "stop": stop * x.c[x.pos[day]], "target": None, "reasons": ["t"]}]}


@pytest.mark.parametrize("both", [False, True])
@pytest.mark.parametrize("case", ["held", "sell_waiting"])
def test_as39_demerger_ex_date_books_no_trade_and_no_loss(fx, case, both):
    """AS-39 (D154 (1)): the fall of an unadjusted demerger is no loss and decides nothing: the position is frozen at its
    last close before the ex-date, also with a SELL waiting for that open. `both`: a fall above 12% also carries the
    store's residual flag (as SIEMENS, NMDC): before, the SELL waited one session and then booked the false loss."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    ex = cal[k + 3]
    cfg = one({**HOLD, "time_exit_sessions": 2} if case == "sell_waiting" else HOLD)
    day2 = _evenings(adv(None, fx, cfg, cal[k], _hit(fx, sym, cal[k])), fx, cfg, cal[k + 1:k + 3])
    assert len(day2["books"][sid]["pending"]) == (case == "sell_waiting")
    dem = _demerged(fx, sym, ex, flags=[f"DEMERGER_UNADJUSTED {ex}"] + [f"CA_RESIDUAL_ABOVE_12PCT {ex}"] * both)
    for doc in (_evenings(day2, dem, cfg, cal[k + 3:k + 7]), adv(day2, dem, cfg, cal[k + 6])):
        b, was = doc["books"][sid], day2["books"][sid]
        assert b["closed"] == [] and [e["side"] for e in b["events"] if e["event"] == "FILL"] == ["BUY"]
        assert b["nav_prev_inr"] == pytest.approx(was["nav_prev_inr"]) and b["cash_inr"] == was["cash_inr"]
        p = b["positions"][sym]
        assert p["last_date"] == cal[k + 2] and f"demerger ex-date {ex}" in p["data_check"]
        assert len(b["pending"]) == len(was["pending"]) and SL.chain_ok(b["events"]) is None


def test_g359_the_published_row_names_a_frozen_position_and_why(fx):
    """G359: latest.json says which paper positions are frozen (DATA_CHECK), the reason and the day of the price they are
    valued at; without one the list is empty, and it goes when the factor is known."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    cfg, ex = one(HOLD), cal[k + 3]
    row = lambda doc: next(r for r in SL.view(doc, cfg, None)[0] if r["strategy"] == sid)  # noqa: E731
    day2 = _evenings(adv(None, fx, cfg, cal[k], _hit(fx, sym, cal[k], stop=0.5)), fx, cfg, cal[k + 1:k + 3])
    assert row(day2)["frozen_positions"] == []
    frozen = _evenings(day2, _demerged(fx, sym, ex), cfg, cal[k + 3:k + 5])
    f = row(frozen)["frozen_positions"]
    assert [(x["symbol"], x["code"], x["valued_at_close_of"]) for x in f] == [(sym, "DATA_CHECK", cal[k + 2])]
    assert f"demerger ex-date {ex}" in f[0]["reason"] and "quantity" not in f[0]
    assert row(adv(frozen, _demerger_factor(fx, sym, ex), cfg, cal[k + 5]))["frozen_positions"] == []


def test_as39_buy_waiting_for_a_demerger_ex_date_is_cancelled(fx):
    """AS-39: before, it was bought at the ex-date's open and closed the same day as a trade of 0 days."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    dem = _demerged(fx, sym, cal[k + 1])
    b = adv(adv(None, fx, one(HOLD), cal[k], _hit(fx, sym, cal[k], stop=0.4)), dem, one(HOLD), cal[k + 2])["books"][sid]
    assert [(e["event"], e.get("reason")) for e in b["events"] if e["event"] != "ORDER"] == [("CANCEL", "DATA_CHECK")]
    assert b["positions"] == {} and b["closed"] == [] and b["cash_inr"] == NOTIONAL and b["costs_inr"] == 0


def test_as39_reviewed_factor_rebases_the_demerger_like_a_split(fx):
    """AS-39: with a reviewed factor the levels move by it (REBASE) and the account equals the one without a demerger;
    a position frozen until the review goes on from there."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    cfg, ex = one(HOLD), cal[k + 3]
    day2 = _evenings(adv(None, fx, cfg, cal[k], _hit(fx, sym, cal[k], stop=0.5)), fx, cfg, cal[k + 1:k + 3])
    want = _evenings(day2, fx, cfg, cal[k + 3:k + 6])["books"][sid]
    fac = _demerger_factor(fx, sym, ex)
    frozen = _evenings(day2, _demerged(fx, sym, ex), cfg, cal[k + 3:k + 5])
    for doc in (_evenings(day2, fac, cfg, cal[k + 3:k + 6]), adv(frozen, fac, cfg, cal[k + 5])):
        b = doc["books"][sid]
        assert b["nav_prev_inr"] == pytest.approx(want["nav_prev_inr"]) and b["closed"] == []
        assert b["positions"][sym]["stop"] == pytest.approx(0.612 * want["positions"][sym]["stop"])
        assert "data_check" not in b["positions"][sym]
        assert [e["factor"] for e in b["events"] if e["event"] == "REBASE"] == [0.612]


def test_as39_a_real_fall_on_another_day_still_hits_the_stop(fx):
    """AS-39: only the ex-date is protected: the same fall after an older demerger is a stop-loss."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    fall = _demerged(fx, sym, cal[k + 3], flags=[f"DEMERGER_UNADJUSTED {cal[k - 5]}"])
    b = _evenings(adv(None, fall, one(HOLD), cal[k], _hit(fx, sym, cal[k])), fall, one(HOLD), cal[k + 1:k + 5])["books"][sid]
    assert [t["exit_reason"] for t in b["closed"]] == ["STOPPED"] and b["closed"][0]["net_return_pct"] < -30


@pytest.mark.parametrize("flag", ["DEMERGER_UNADJUSTED", "UNEXPLAINED_MOVE"])
def test_as39_a_frozen_position_is_not_credited_a_dividend_every_evening(fx, flag):
    """AS-39: a frozen position keeps the date it was frozen on, so a later dividend was credited (and the stop lowered)
    again on every evening. Nothing is decided or credited until the date is cleared."""
    cal, k, sym, sid = fx["data"].calendar, 330, fx["syms"][0], HOLD["id"]
    dem = _demerged(fx, sym, cal[k + 3], flags=[f"{flag} {cal[k + 3]}"])
    x = dem["data"].series[sym]
    x.entry["corporate_actions"] = {"status": "ok", "dividend_events": [
        {"exDate": cal[k + 4], "actionType": "DIVIDEND", "purpose": "Dividend - Rs 1 Per Share"}]}
    day2 = _evenings(adv(None, fx, one(HOLD), cal[k], _hit(fx, sym, cal[k])), fx, one(HOLD), cal[k + 1:k + 3])
    b = _evenings(day2, dem, one(HOLD), cal[k + 3:k + 8])["books"][sid]
    assert events({"books": {sid: b}}, sid, "DIVIDEND") == [] and b["dividends_inr"] == 0
    assert b["positions"][sym]["stop"] == day2["books"][sid]["positions"][sym]["stop"]
