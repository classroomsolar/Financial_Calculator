"""Last Audit 1, Block 6 (2 Jan 2027, D273): the algo signals of a marked holding, their weekly test, the paper books and the paper portfolio.
LA05-1 to 4, LA05-6 to 12, LA03-3, LA03-6 to 9. SYNTHETIC prices and made-up files only; the real data was compared by hand
(plan/Audit_report.md 19.9). The browser half: website/tests/test_wealth_core.mjs."""
import copy
import json
import random
import subprocess
from pathlib import Path

import pytest

import test_audit_b3_ledger as tl3
import test_decision_rules as td
import run_daily
import validate_latest_json as vlj
from algo import algo_backtest as ab, live, subledger as SL
from algo.signals import SignalEngine
from decision import ledger as led, pipeline, rules, todays_list as tl
from ops import store_verify
from test_algo import CFG, STRATS, data_for, fx  # noqa: F401
from test_audit_1_part_05 import STATS, build
from test_audit_1_step_6 import _in_series
from test_audit_1_step_7 import FRI, HELD, THU, TUE, WED, book, close_of, go, mine, runs, set_closes
from universe import store

REPO = Path(__file__).resolve().parents[2]
MON = "2026-12-07"


def js(expr):
    r = subprocess.run(["node", "-e", f"const W=require({json.dumps(str(REPO / 'website/assets/wealth_core.js'))});console.log(JSON.stringify({expr}))"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


def sells(pos, algo, asof="2027-01-01"):
    """The SELL codes of a marked row, by the engine's mirror and by the page; both must say the same."""
    eng = [a["code"] for a in tl.algo_position_alerts(pos, algo, asof) if a["algo_position"]]
    page = js(f"W.algoPositionAlerts({json.dumps(pos)},{json.dumps(algo)},'{asof}').filter(a=>a.algo_position).map(a=>a.code)")
    assert eng == page
    return eng


def not_checked(pos, algo):
    return js(f"W.algoNotCheckedAlerts({json.dumps(pos)},{json.dumps(algo)}).map(a=>[a.severity,a.text])")


def two_days(monkeypatch, fx, strategy="breakout_52w", stop=(0.5, 0.6)):  # noqa: F811
    """A strategy that signals SYN000 on each of the last two closes, each time with a stop of its own."""
    cal, real = fx["cal"], SignalEngine.signals_on

    def on(self, day, ids=None):
        rows = [h for h in real(self, day, ids) if h["strategy"] != strategy]
        if day in cal[-2:] and (ids is None or strategy in ids):
            x = self.d.series["SYN000"]
            i = x.pos[day]
            rows.append({"strategy": strategy, "symbol": "SYN000", "i": i, "close": x.c[i], "stop": x.c[i] * stop[cal[-2:].index(day)],
                         "target": None, "strength": 1.0, "reasons": ["made up"]})
        return rows
    monkeypatch.setattr(SignalEngine, "signals_on", on)


def of(sec_or_doc, key, sid="breakout_52w", sym="SYN000"):
    return [q for q in sec_or_doc[key] if q["symbol"] == sym and q["strategy"] == sid]


# ================================================================ LA05-1: each signal has its own stop
def test_la05_1_a_second_signal_has_its_own_stop(fx, monkeypatch):  # noqa: F811
    cal = fx["cal"]
    two_days(monkeypatch, fx)
    _, s0, _ = build(fx, asof=cal[-2])
    sec, s1, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE])
    rows = of(s1[live.OPEN_FILE], "open")
    assert [q["signal_at"] for q in rows] == cal[-2:] and rows[0]["stop_loss"] < rows[1]["stop_loss"]
    act = {(s["symbol"], s["strategy"]) for s in sec["signals"] if s["side"] == "BUY" and s["actionable"]}
    assert act and act == {(q["symbol"], q["strategy"]) for q in s1[live.OPEN_FILE]["open"] if q["signal_at"] == cal[-1]}       # the help text is true now
    again, s2, _ = build(fx, open_doc=s1[live.OPEN_FILE], subledger_doc=s1[live.SUBLEDGER_FILE])
    assert s2[live.OPEN_FILE]["open"] == s1[live.OPEN_FILE]["open"]                                   # the same close again: nothing twice


ACUTAAS = [{"symbol": "ACUTAAS", "strategy": "donchian_55", "state": "VALID", "signal_at": "2026-12-15", "since": "2026-12-15"},
           {"symbol": "ACUTAAS", "strategy": "donchian_55", "state": "STOPPED", "signal_at": "2026-12-23", "since": "2026-12-30"}]


@pytest.mark.parametrize("bought,want", [("2026-12-24", ["ALGO_STOPPED"]), ("2026-12-16", []), ("2026-12-23", []),       # 23 Dec: bought before that close
                                         ("2026-12-30", ["ALGO_STOPPED"]), ("2026-12-31", []), (None, [])])
def test_la05_1_the_newest_signal_from_before_the_buying_day_counts(bought, want):
    """ACUTAAS of the lists of December 2026: bought on the signal of 23 Dec (stop 4,242.55), closed below it on 30 Dec."""
    pos = {"id": "ACUTAAS", "buy_date": bought, "algo_strategy": "donchian_55"}
    for part in ({"open_signals": ACUTAAS}, {"open_signals": ACUTAAS[:1], "closed_signals": ACUTAAS[1:]}, {"open_signals": ACUTAAS[::-1]}):
        assert sells(pos, {"status": "OK", "signals": [], **part}) == want


def test_la05_1_a_signal_of_the_buying_day_counts_when_there_is_no_older_one():
    pos = {"id": "ACUTAAS", "buy_date": "2026-12-23", "algo_strategy": "donchian_55"}
    assert sells(pos, {"status": "OK", "signals": [], "open_signals": ACUTAAS[1:]}) == ["ALGO_STOPPED"]
    assert sells({**pos, "algo_strategy": "gap_up_hold"}, {"status": "OK", "signals": [], "open_signals": ACUTAAS}) == []


def test_la05_1_the_final_check_refuses_one_signal_twice():
    q = {"symbol": "A", "strategy": "s", "signal_at": "2026-12-23", "state": "STOPPED"}
    say = lambda rows: [e for e in vlj._check_algo({"algo": {"open_signals": rows}}, set(), False, False, "RISK_ON") if "twice" in e]  # noqa: E731
    assert say([q, q]) and not say([q, {**q, "signal_at": "2026-12-24"}])


# ================================================================ LA05-2: the SELL of an exit rule stays
def exit_on(monkeypatch, day, sym="SYN001", sid="trend_break"):
    real = SignalEngine.signals_on

    def on(self, q, ids=None):
        rows = [h for h in real(self, q, ids) if STRATS[h["strategy"]]["side"] == "BUY"]
        if q == day and (ids is None or sid in ids):
            rows.append({"strategy": sid, "symbol": sym, "i": self.d.series[sym].pos[q], "close": self.d.series[sym].c[-1], "stop": None, "target": None,
                         "strength": 1.0, "reasons": ["made up"]})
        return rows
    monkeypatch.setattr(SignalEngine, "signals_on", on)


def test_la05_2_the_sell_of_an_exit_rule_stays(fx, monkeypatch):  # noqa: F811
    cal = fx["cal"]
    exit_on(monkeypatch, cal[-2])
    first, s0, _ = build(fx, asof=cal[-2])
    sec, s1, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE])
    want = [{"symbol": "SYN001", "strategy": "trend_break", "since": cal[-2]}]
    assert first["exit_signals"] == want == sec["exit_signals"] == s1[live.OPEN_FILE]["exits"]
    pos = {"id": "SYN001", "buy_date": cal[-5], "algo_strategy": "ma_cross_20_50"}
    assert sells(pos, first, cal[-2]) == ["ALGO_EXIT"] == sells(pos, sec, cal[-1])                    # not sold yet: the next list still says it
    for other in ({**pos, "buy_date": cal[-1]}, {**pos, "algo_strategy": None}, {**pos, "id": "SYN002"}, {**pos, "buy_date": None}):
        assert sells(other, sec, cal[-1]) == [], other
    morning, side, _ = build(fx, open_doc=s1[live.OPEN_FILE], subledger_doc=s1[live.SUBLEDGER_FILE], mode="morning")
    assert morning["exit_signals"] == want and side == {}


def test_la05_2_the_newest_exit_of_a_stock_is_kept_for_250_sessions():
    cal = [f"d{i:04d}" for i in range(400)]
    row = lambda d, sym="A", sid="trend_break", **k: {"symbol": sym, "strategy": sid, "signal_at": d, "side": "EXIT", "status": "ACTIVE", **k}  # noqa: E731
    got = live.kept_exits([{"symbol": "A", "strategy": "gap_down_hold", "since": cal[300]}, {"symbol": "B", "strategy": "trend_break", "since": cal[149]}],
                          [row(cal[390]), row(cal[380]), row(cal[399], "C", status="INFORMATION_ONLY"), row(cal[399], "D", side="BUY")], cal, cal[399])
    assert got == [{"symbol": "A", "strategy": "trend_break", "since": cal[390]}]                     # B is 251 sessions old
    assert live.kept_exits([{"symbol": "B", "strategy": "trend_break", "since": cal[150]}], [], cal, cal[399])


def test_la05_2_the_exits_outside_the_screen_are_kept_too_and_a_damaged_file_says_nothing(fx):  # noqa: F811
    cal = fx["cal"]
    sec, side, _ = build(fx)
    out = {"symbol": "ZZZ", "strategy": "trend_break", "signal_at": cal[-1], "side": "EXIT", "status": "ACTIVE", "outside_screen": True}
    live.add_exits(sec, side, [out], cal)
    assert {"symbol": "ZZZ", "strategy": "trend_break", "since": cal[-1]} in sec["exit_signals"] == side[live.OPEN_FILE]["exits"]
    sec, side, _ = build(fx, open_error="open_signals.json not readable")
    live.add_exits(sec, side, [out], cal)
    assert sec["exit_signals"] == [] and live.OPEN_FILE not in side


def test_la05_2_a_renamed_stock_keeps_its_exit(fx):  # noqa: F811
    cal = fx["cal"]
    doc = {"asof": cal[-2], "open": [], "closed": [], "exits": [{"symbol": "OLDNAME", "strategy": "trend_break", "since": cal[-9]}]}
    sec, _, _ = build(fx, open_doc=doc, renames={"OLDNAME": "SYN003"})
    assert {x["symbol"]: x["since"] for x in sec["exit_signals"]}["SYN003"] >= cal[-9] and "OLDNAME" not in str(sec["exit_signals"])


# ================================================================ LA05-3: a signal only the morning list showed
def test_la05_3_a_signal_of_the_morning_list_is_tracked(fx, monkeypatch):  # noqa: F811
    cal = fx["cal"]
    two_days(monkeypatch, fx)
    old = {**STATS, "data_window": {"to": "2020-01-01"}}                                               # the evening: old statistics, nothing actionable
    evening, s0, _ = build(fx, asof=cal[-2])
    assert of(evening, "open_signals")
    real = live.build
    monkeypatch.setattr(live, "build", lambda **kw: real(**{**kw, "stats": old}) if kw["mode"] == "evening" and kw["asof"] == cal[-2] else real(**kw))
    evening, s0, _ = build(fx, asof=cal[-2])
    assert s0[live.OPEN_FILE]["open"] == [] and not any(s["actionable"] for s in evening["signals"] if s["side"] == "BUY")
    morning, _, _ = build(fx, asof=cal[-2], open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE], mode="morning")
    shown = [s for s in morning["signals"] if s["side"] == "BUY" and s["actionable"]]
    _, s1, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE], prev_algo=morning)
    doc = s1[live.OPEN_FILE]
    got = {(q["symbol"], q["strategy"]) for q in doc["open"] + doc["closed"] if q["signal_at"] == cal[-2]}
    assert shown and got == {(s["symbol"], s["strategy"]) for s in shown}
    one = of(doc, "open")[0]
    x = data_for(fx["store"], fx).series["SYN000"]
    assert one["stop_loss"] == x.c[x.pos[cal[-2]]] * 0.5 and one["entry_date"] == cal[-1] and "late" not in one           # the full stop, the real entry
    # without that list, or with one that did not work, nothing is made up; and what is tracked already is not tracked twice
    for none in (None, {"status": "NOT_AVAILABLE", "signals": morning["signals"]}):
        _, s2, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE], prev_algo=none)
        assert not [q for q in s2[live.OPEN_FILE]["open"] if q["signal_at"] == cal[-2]]
    _, s3, _ = build(fx, open_doc=doc, subledger_doc=s1[live.SUBLEDGER_FILE], prev_algo=morning)
    assert s3[live.OPEN_FILE]["open"] == doc["open"]


def test_la05_3_a_split_between_the_list_and_the_evening_takes_the_list_s_own_stop(fx, monkeypatch):  # noqa: F811
    cal = fx["cal"]
    two_days(monkeypatch, fx)
    _, s0, _ = build(fx, asof=cal[-3])
    morning, _, _ = build(fx, asof=cal[-2], mode="morning")
    for s in morning["signals"]:
        s["reference_close"] *= 2                                                                     # the list's prices are of another basis
    _, s1, _ = build(fx, open_doc={**s0[live.OPEN_FILE], "asof": cal[-2]}, prev_algo=morning)
    q = [q for q in of(s1[live.OPEN_FILE], "open") if q["signal_at"] == cal[-2]][0]
    assert q["stop_loss"] == [s["stop_loss"] for s in of(morning, "signals")][0] and "data_check" in q                     # never a stop on a changed basis


def test_la05_3_the_daily_run_hands_the_list_before_it_over(monkeypatch, tmp_path):
    import decision_helpers as H
    seen = {}
    monkeypatch.setattr(live, "build", lambda **kw: seen.update(kw) or live.not_available(kw["asof"], "x"))
    H.run(H.env(tmp_path), mode="evening", prev_doc={"algo": {"status": "OK", "mark": 1}})
    assert seen["prev_algo"]["mark"] == 1


def test_la05_3_a_marked_row_without_a_tracker_says_so():
    pos = {"id": "A", "buy_date": "2026-12-28", "algo_strategy": "gap_up_hold"}
    ok = {"status": "OK", "signals": [], "open_signals": [], "open_signals_status": {"status": "ok", "error": None}}
    own = {"symbol": "A", "strategy": "gap_up_hold", "state": "VALID", "signal_at": "2026-12-24", "since": "2026-12-24", "blocked_by": []}
    new = {"symbol": "A", "strategy": "gap_up_hold", "side": "BUY", "actionable": True, "signal_at": "2026-12-24"}
    assert not_checked(pos, ok)[0][0] == "WATCH" and "No stop, target or time limit is watched" in not_checked(pos, ok)[0][1]
    assert not_checked(pos, {**ok, "open_signals": [own]}) == [] == not_checked(pos, {**ok, "closed_signals": [{**own, "state": "STOPPED", "since": "2026-12-30"}]})
    assert not_checked(pos, {**ok, "signals": [new]}) == []                                            # on this very list: tracked from the evening on
    assert not_checked(pos, {**ok, "signals": [{**new, "actionable": False}]}) != []
    assert "no buying date" in not_checked({**pos, "buy_date": None}, {**ok, "open_signals": [own]})[0][1]
    assert not_checked({**pos, "algo_strategy": None}, ok) == [] and not_checked(pos, None) == []
    assert "missing on this list" in not_checked(pos, {"status": "NOT_AVAILABLE", "open_signals": []})[0][1]                # silent before, too


# ================================================================ LA05-4: bank interest passes no strategy
def test_la05_4_the_mark_leaves_the_bank_interest_out():
    """Jay, 2 Jan 2027 (D273). ma_cross_20_50 on that day: +0.01% with the interest, -1.88% without it."""
    curve = [["2026-01-01", 1000.0], ["2026-06-01", 990.0], ["2027-01-01", 1005.0]]
    got = ab.last12_without_interest({"curve": [["2025-06-01", 500.0], *curve], "interest_rows": [("2025-07-01", 99.0), ("2026-01-01", 7.0), ("2026-06-01", 12.0),
                                                                                                 ("2027-01-01", 8.0)]}, "2026-01-01", "2027-01-01")
    assert got == {"cash_interest_inr": 20.0, "net_return_without_interest_pct": -1.5}                # interest up to the first day is in its value
    assert ab.last12_without_interest({"curve": curve[:1]}, "2026-01-01", "2027-01-01")["net_return_without_interest_pct"] is None
    good = {"expectancy_inr": 1.0, "profit_factor": 1.3, "trades": 60, "max_drawdown_pct_post_tax": -1.0}
    say = lambda w, n: ab.activation({**good, "last_12m": {"net_return_pct": w, "net_return_without_interest_pct": n}}, CFG["activation"], "BUY")  # noqa: E731
    assert say(0.0124, -1.88) == ("INFORMATION_ONLY", ["LAST_12M_NOT_POSITIVE"]) and say(0.0, 0.1) == ("ACTIVE", [])


def test_la05_4_the_interest_of_the_test_is_counted_to_the_rupee(fx):  # noqa: F811
    d = data_for(fx["store"], fx)
    eng, days = SignalEngine(d, CFG), d.calendar[-300:]
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=ab.costs_tax.load_constants(), max_wait=5, regime=None, pay_tax=False)
    r = ab.simulate(eng, STRATS["ma_cross_20_50"], days, {}, cash_rate=lambda _d: 0.06, **kw)
    assert abs(sum(g for _, g in r["interest_rows"]) - r["cash_interest_inr"]) < 0.01 and r["cash_interest_inr"] > 0
    got = ab.last12_without_interest(r, ab.last12_start(days[-1]), days[-1])                          # no trade at all: nothing but interest
    assert abs(got["net_return_without_interest_pct"]) < 1e-4 and got["cash_interest_inr"] > 0


def test_la05_4_the_basis_names_the_interest():
    assert "without the interest" in live.BASIS["last_12m_without_interest_pct"] and "interest" in live.BASIS["last_12m_return_pct"]
    assert "without the interest on idle cash" in CFG["activation"]["rule"]
    v = live._stats_view({"next_open": {"last_12m": {"net_return_pct": 0.01, "net_return_without_interest_pct": -1.88}}}, "next_open", "BUY")
    assert (v["last_12m_return_pct"], v["last_12m_without_interest_pct"]) == (0.01, -1.88)
    terms = json.loads((REPO / "website/data/glossary.json").read_text(encoding="utf-8"))["terms"]
    assert "without that interest" in terms["algo_last_12m"]["definition"]
    assert "last_12m_without_interest_pct" in (REPO / "website/assets/app.js").read_text(encoding="utf-8")


def test_la05_4_the_stored_statistics_were_judged_by_this_mark():
    doc = json.loads(ab.STATS.read_text(encoding="utf-8"))
    for sid, r in doc["strategies"].items():
        if r["side"] == "BUY":
            n = r["next_open"]["last_12m"]["net_return_without_interest_pct"]
            assert isinstance(n, float) and (r["status"] != "ACTIVE" or n > 0), sid


# ================================================================ LA05-6: a missed evening reads the series of its day
@pytest.mark.parametrize("be_day,today_blocked,ordered", [(-2, False, False), (None, True, True), (None, False, True)])
def test_la05_6_a_missed_evening_reads_the_series_of_its_day(fx, monkeypatch, be_day, today_blocked, ordered):  # noqa: F811
    """PATANJALI: series BE on 31 Oct 2023, EQ on 1 Nov; four paper books ordered it after a missed evening."""
    cal = fx["cal"]
    _, s0, _ = build(fx, asof=cal[-3])
    two_days(monkeypatch, fx)
    d = data_for(fx["store"], fx)
    if be_day:
        _in_series(d, "SYN000", {cal[be_day]})
    extra = {"SYN000": ["SURVEILLANCE_SERIES"]} if today_blocked else {}
    _, s1, _ = build(fx, d, open_doc=s0[live.OPEN_FILE], subledger_doc=s0[live.SUBLEDGER_FILE], extra_blocks=extra)
    ev = s1[live.SUBLEDGER_FILE]["books"]["breakout_52w"]["events"]
    assert any(e["event"] == "ORDER" and e["symbol"] == "SYN000" and e["signal_date"] == cal[-2] for e in ev) is ordered


# ================================================================ LA05-7, LA05-12: the random runs
def test_la05_7_random_runs_obey_the_exit_rule(fx):  # noqa: F811
    d = data_for(fx["store"], fx)
    day, eng, st = fx["cal"][-10], SignalEngine(d, CFG), STRATS["ma_cross_20_50"]
    elig = sorted(d.eligible(day))
    barred = set(elig[: len(elig) // 2])
    draw = lambda **kw: {h["symbol"] for k in range(40) for h in ab.placebo_signals(eng, st, [day], {day: [{"symbol": elig[-1]}]}, random.Random(k), **kw)[day]}  # noqa: E731
    assert draw() & barred and not draw(avoid={day: barred}) & barred
    assert ab.PLACEBO_VERSION >= 6                                                                    # the stored random runs are made again


def _algo(*shares, status="ACTIVE", runs_=100):
    return {"stats_window": {"to": "2027-01-01"}, "strategies": [{"side": "BUY", "status": status, "evidence": {"placebo_pass_share_pct": s, "placebo_runs": runs_}}
                                                                 for s in shares]}


def test_la05_12_the_share_of_random_runs_comes_from_the_file(fx):  # noqa: F811
    line = lambda algo: tl.honesty_block(tl.load_verdict(), algo)["algo"]["line"]  # noqa: E731
    assert "screen of today's strategy in 3% of 100 runs (test to 2027-01-01)" in line(_algo(3.0))
    assert "screen of today's strategies in 3 to 8% of 100 runs" in line(_algo(8.0, 3.0))
    for none in (None, {}, _algo(None), _algo(3.0, status="INFORMATION_ONLY"), {"strategies": [{"side": "BUY", "status": "ACTIVE", "evidence": None}]}):
        assert "Random entries" not in line(none)                                                     # no figure of an old day in its place
    assert "random_entry_pass_share_pct" not in json.loads((REPO / "engine/config/backtest_verdict.json").read_text(encoding="utf-8"))["algo"]
    # the weekly run counts them: here every run passes, or none
    d = data_for(fx["store"], fx)
    eng, days = SignalEngine(d, CFG), d.calendar[-60:]
    sig = {days[5]: [{"symbol": "SYN000"}]}
    kw = dict(variant="next_open", capital=1e6, sizing=CFG["sizing"], costs=ab.costs_tax.load_constants(), max_wait=5, regime=None, cash_rate=None)
    for low, want in ((True, 100.0), (False, 0.0)):
        rule = {**CFG["activation"], **({"min_expectancy_inr": -1e9, "min_profit_factor": -1, "min_trades": 0, "max_drawdown_pct": 1e9,
                                         "min_last_12m_return_pct": -1e9} if low else {})}
        got = ab.run_placebos(eng, {"ma_cross_20_50": STRATS["ma_cross_20_50"]}, days, {"ma_cross_20_50": sig}, kw, n=3, workers=1, rule=rule)["ma_cross_20_50"]
        assert len(got["values"]) <= 3 and (got["pass_share_pct"] == 0.0 if not low else got["pass_share_pct"] in (0.0, 33.3, 66.7, want))


def test_la05_12_the_stored_statistics_carry_the_share():
    doc = json.loads(ab.STATS.read_text(encoding="utf-8"))
    for sid, r in doc["strategies"].items():
        s = r["evidence"]["placebo_pass_share_pct"]
        assert s is None if r["side"] != "BUY" else 0 <= s <= 100, sid
    got = ab.cached_placebos(ab.STATS, doc["evidence"]["placebos"]["cache_key"])
    assert got and all(len(v["values"]) == 100 for v in got.values())


# ================================================================ LA05-8: a lost record is no first run
def test_la05_8_one_file_gone_is_no_first_run(tmp_path):
    (tmp_path / "algo").mkdir()
    a, b = tmp_path / live.OPEN_FILE, tmp_path / live.SUBLEDGER_FILE
    assert live.load_ledger_files(tmp_path) == (None, None, None, None)                                # a real first run
    a.write_text(json.dumps({"schema": live.OPEN_SCHEMA, "open": []}))
    o, o_why, s, s_why = live.load_ledger_files(tmp_path)
    assert o and o_why is None and s is None and "subledgers.json is gone" in s_why
    b.write_text(json.dumps({"schema": SL.SCHEMA, "books": {}}))
    assert live.load_ledger_files(tmp_path)[1::2] == (None, None)
    a.unlink()
    assert "open_signals.json is gone" in live.load_ledger_files(tmp_path)[1] and live.tracked_symbols(tmp_path)[1]
    b.write_text("{")
    assert all(live.load_ledger_files(tmp_path)[1::2])                                                 # one gone, one damaged: neither starts again


@pytest.mark.parametrize("name", [live.OPEN_FILE, live.SUBLEDGER_FILE])
def test_la05_8_the_daily_run_names_the_file_that_is_gone_and_does_not_start_again(tmp_path, name):
    import decision_helpers as H
    e = H.env(tmp_path)
    res = H.run(e, mode="evening", persist=True)
    (Path(e["ledger"]) / "algo").mkdir(parents=True, exist_ok=True)
    for rel in (live.OPEN_FILE, live.SUBLEDGER_FILE):
        if rel != name:
            (Path(e["ledger"]) / rel).write_text(json.dumps(res["side_files"][rel]), encoding="utf-8")
    r = H.run(e, mode="evening", persist=True)
    assert name not in r["side_files"] and r["doc"]["pipeline_status"]["sources"]["algo_engine"]["status"] == "failed"
    assert any("ALGO_FILE_DAMAGED" in n and "is gone" in n for n in r["notes"]) and vlj.validate(r["doc"], require_version="2.1") == []


def test_la05_8_one_book_gone_is_not_started_again(fx):  # noqa: F811
    cal = fx["cal"]
    _, s0, _ = build(fx, asof=cal[-2])
    doc = s0[live.SUBLEDGER_FILE]
    assert doc["strategies"] == sorted(doc["books"])
    lost = {**doc, "books": {k: v for k, v in doc["books"].items() if k != "donchian_55"}}
    sec, s1, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=lost)
    assert live.SUBLEDGER_FILE not in s1 and "donchian_55 is gone" in sec["subledgers_status"]["error"]
    # a strategy that is new in algo.json has never had a book: it starts; a file from before this list of names goes on
    new = {**lost, "strategies": [k for k in doc["strategies"] if k != "donchian_55"]}
    for ok in (new, {k: v for k, v in lost.items() if k != "strategies"}):
        sec, s1, _ = build(fx, open_doc=s0[live.OPEN_FILE], subledger_doc=ok)
        assert sec["subledgers_status"]["status"] == "ok" and s1[live.SUBLEDGER_FILE]["books"]["donchian_55"]["started"] == cal[-1]
        assert "donchian_55" in s1[live.SUBLEDGER_FILE]["strategies"]


# ================================================================ LA05-9: statistics without a date are old
@pytest.mark.parametrize("window,stale", [({}, True), (None, True), ({"to": None}, True), ({"to": "soon"}, True), ({"to": "2027-12-20"}, True),
                                          ({"to": "2026-12-31"}, False), ({"to": "2026-12-21"}, False), ({"to": "2026-12-20"}, True), ({"to": "2027-01-01"}, False)])
def test_la05_9_statistics_without_a_date_are_old(window, stale):
    got = live.stats_staleness({"data_window": window, "strategies": {}}, "2026-12-31")
    assert got["stale"] is stale and bool(got["label"]) is stale
    assert live.stats_staleness(None, "2026-12-31")["stale"] is False                                  # no file at all: the section says so itself


def test_la05_9_then_no_strategy_is_active(fx):  # noqa: F811
    real = live.build
    try:
        live.build = lambda **kw: real(**{**kw, "stats": {k: v for k, v in kw["stats"].items() if k != "data_window"}})
        sec, side, _ = build(fx)
    finally:
        live.build = real
    assert not [s for s in sec["strategies"] if s["status"] == "ACTIVE"] and side[live.OPEN_FILE]["open"] == []


# ================================================================ LA05-11: the text names what the key holds
def test_la05_11_the_text_names_what_the_key_holds():
    key = lambda end: ab.placebo_cache_key("c", end, "m", 100, {}, None, {})  # noqa: E731
    assert key("2026-12-30") != key("2026-12-31")
    for f in ("engine/algo/algo_backtest.py", ".github/workflows/algo_stats.yml"):
        text = (REPO / f).read_text(encoding="utf-8")
        assert "window's last day" in text and "end month" not in text, f


# ================================================================ LA03-3: a stop-loss whose price comes late
def drop_bar(e, sym, day):
    """The store as on an evening on which NSE's service had no bar of the day for this stock; -> what puts it back."""
    root, kept = Path(e["store"]), {}
    for path, cols in ((store.raw_path(root, sym), store.RAW_COLUMNS), (store.adj_path(root, sym), store.ADJ_COLUMNS)):
        kept[path] = path.read_bytes()
        store.write_gz(path, store.to_csv_bytes([b for b in store.read_bars(path) if b["date"] != day], cols))
    return lambda: [p.write_bytes(raw) for p, raw in kept.items()]


def late_price(tmp_path, asof=WED):
    e = book(tmp_path, asof, TUE)
    set_closes(e, HELD, {WED: round(close_of(e, HELD, WED) * 0.6, 2)})
    return e, drop_bar(e, HELD, WED)


def test_la03_3_a_stop_on_a_late_price_is_made_up_for(tmp_path):
    e, back = late_price(tmp_path)
    r = go(e, WED, 20, "evening")
    row = r["side_files"][led.ANCHOR]["runs"][-1]
    assert mine(r) == [] and row["no_close"] == [HELD]                                                 # the run list says who was not checked
    tl3.persist(e, r)
    back()
    m = go(e, THU, 8, "morning")
    assert mine(m) == [("SELL", WED, THU, "morning", True)]                                            # the next open, never back-dated
    o = [o for o in tl3.orders_of(m) if o["symbol"] == HELD][0]
    assert o["rule"] == "D22b" and o["catch_up"] == f"{rules.LATE_PRICE} ({WED})" and {q["symbol"] for q in tl3.orders_of(m)} == {HELD}
    note = m["doc"]["actions_valid_from"]["paper_orders_note"]
    assert f"Late price: {HELD}." in note and "no evening run recorded" not in note and len(note) <= 300
    tl3.persist(e, m)
    assert mine(go(e, THU, 9, "morning")) == []                                                        # once


def test_la03_3_the_bar_that_comes_a_day_later_still_sells(tmp_path):
    e, back = late_price(tmp_path, THU)
    gone = json.loads((Path(e["ledger"]) / led.ANCHOR).read_text())
    gone["runs"].append({"data_asof": WED, "mode": "evening", "weekly_check": False, "no_close": [HELD]})
    (Path(e["ledger"]) / led.ANCHOR).write_text(json.dumps(gone))
    assert mine(go(e, THU, 20, "evening")) == []                                                       # still not there: nothing is guessed
    back()
    r = go(e, THU, 20, "evening")
    assert mine(r) == [("SELL", WED, FRI, "evening", True)]
    a = [a for a in r["doc"]["actions"] if a["symbol"] == HELD][0]
    assert f"This was on {WED}; {rules.LATE_PRICE}" in a["reason"]
    assert "No evening run was recorded" not in r["doc"]["actions_valid_from"]["paper_orders_note"]    # that run was there


def test_la03_3_which_closes_count_as_late():
    lg = type("L", (), {"events": [], "renames": {"OLD": "NEW"}, "anchor": None})()

    def late(asof, *rows):
        lg.anchor = runs(*rows)
        return pipeline.late_prices(lg, asof)
    gone = {"no_close": ["A", "OLD"]}
    assert late(THU, (WED, "evening", gone)) == {WED: {"A", "NEW"}}
    assert late(THU, (WED, "evening", gone), (WED, "evening", {"no_close": ["A"]})) == {WED: {"A"}}   # a later run of that evening had it
    assert late(THU, (WED, "evening", gone), (WED, "evening", {})) == {} == late(TUE, (WED, "evening", gone))
    assert late(THU, (WED, "morning", gone)) == {} and late(THU, (WED, "morning", {**gone, "catch_up": True})) != {}
    lg.anchor = None
    assert pipeline.late_prices(lg, THU) == {} == pipeline.late_prices(None, THU)


def test_la03_3_only_the_stock_whose_price_was_late_is_looked_at_again():
    """A stop that did not fire for another stock because an evening run looked at it is not asked again."""
    day = td.S[-2]
    dip = td.flat(50, lambda i, n: 81.0 if i == n - 2 else 95.0 if i > n - 2 else 100.0)
    c = td.ctx(ps=td.FakeStore({"AAA": dip, "BBB": dip}), rows={}, weekly=False, state={"cash": 0.0, "positions": {"AAA": td.pos(50), "BBB": td.pos(50)}, "pending": []})
    got = rules.missed_stops(c, [], {day: {"BBB"}})
    assert set(got) == {"BBB"} and got["BBB"]["why"] == rules.LATE_PRICE
    assert rules.missed_stops(c, [day], {day: {"BBB"}})["AAA"]["why"] == rules.NO_RUN


# ================================================================ LA03-6, LA03-7: what counts as a weekly check
def test_la03_7_a_check_without_ranks_keeps_the_sells_before_it(tmp_path):
    e = book(tmp_path, FRI, THU)
    before = "2026-11-27"
    ranks = Path(e["ledger"]) / "ranks"
    ranks.mkdir(exist_ok=True)
    (ranks / f"{before}.json").write_text(json.dumps({"asof": before, "ranks": {HELD: 77}, "no_rank": []}))
    r = go(e, FRI, 20, "evening", quality="missing")                                                  # NSE's quality lists are not there: no ranks
    doc, t = r["doc"], r["doc"]["todays_list"]
    assert f"ranks/{FRI}.json" not in r["side_files"] and any(n.startswith("WEEKLY_CHECK_NOT_MADE") for n in r["notes"])
    assert doc["weekly_ranks"]["date"] == before and doc["weekly_ranks"]["ranks"][HELD] == 77          # his Sell of the week before stays
    assert t["weekly_check"] is False and t["weekly_check_missed"] == FRI and "too few stocks could be ranked" in t["weekly_check_text"]
    assert r["side_files"][led.ANCHOR]["runs"][-1]["weekly_check"] is False
    tl3.persist(e, r)
    # the Saturday run without ranks writes no weekly file either (LA03-6); on Monday the ranks are back and the morning run makes the check
    sat = go(e, "2026-12-05", 9, "weekly", quality="missing")
    assert not [k for k in sat["side_files"] if k.startswith(("weekly/", "ranks/"))]
    mon = go(e, MON, 8, "morning")
    assert mon["doc"]["todays_list"]["weekly_check"] is True and f"ranks/{FRI}.json" in mon["side_files"]
    assert "made no weekly check" in str([o.get("catch_up") for o in tl3.orders_of(mon)]) and "made no weekly check" in mon["doc"]["actions_valid_from"]["paper_orders_note"]


def test_la03_6_no_weekly_file_without_a_weekly_check(tmp_path):
    e = book(tmp_path, THU, WED)                                                                       # Saturday, and Friday's closes never came
    r = go(e, "2026-12-05", 9, "weekly")
    assert not [k for k in r["side_files"] if k.startswith("weekly/")] and any("no weekly check was made" in n for n in r["notes"])
    (tmp_path / "ok").mkdir()
    full = go(book(tmp_path / "ok", FRI, FRI), "2026-12-05", 9, "weekly")
    assert f"weekly/{FRI}.json" in full["side_files"]


def test_la03_7_the_text_names_ranks_that_are_older_than_the_last_check():
    row = lambda d, m, **k: {"data_asof": d, "mode": m, **k}  # noqa: E731
    made = [row("2026-12-17", "evening"), row("2026-12-18", "evening")]
    t = tl.weekly_check_text("2026-12-21", "2026-12-22", made, "2026-12-11")
    assert tl.missed_weekly_check(t) == "2026-12-18" and tl.RANK_SELLS_MISSED in t and "2026-12-11" in t
    assert tl.missed_weekly_check(tl.weekly_check_text("2026-12-21", "2026-12-22", made, "2026-12-18")) is None
    assert tl.missed_weekly_check(tl.weekly_check_text("2026-12-21", "2026-12-22", None, None)) is None


# ================================================================ LA03-9: weekly buys that were blocked are said to be lost
def test_la03_9_lost_weekly_buys_are_said(tmp_path):
    e = book(tmp_path, FRI, THU)
    blocked = go(e, FRI, 20, "evening", store_check=store_verify.engine_view({"state": "NOT_VERIFIED", "reason": "test"}))
    assert blocked["side_files"][led.ANCHOR]["runs"][-1]["buys_blocked"] == ["STORE_NOT_VERIFIED"]
    assert not [o for o in tl3.orders_of(blocked) if o["side"] == "BUY"]
    tl3.persist(e, blocked)
    mon = go(e, MON, 8, "morning")
    note = mon["doc"]["actions_valid_from"]["paper_orders_note"]
    assert [a for a in mon["doc"]["actions"] if a["action"] == "BUY"] and not [o for o in tl3.orders_of(mon) if o["side"] == "BUY"]
    assert note.startswith("The paper portfolio buys nothing this week") and FRI in note and "no verified copy" in note and len(note) <= 300
    (tmp_path / "ok").mkdir()
    e = book(tmp_path / "ok", FRI, THU)                                                                # an open evening: nothing is lost, nothing is said
    fine = go(e, FRI, 20, "evening")
    assert "buys_blocked" not in fine["side_files"][led.ANCHOR]["runs"][-1]
    tl3.persist(e, fine)
    assert "buys nothing this week" not in go(e, MON, 8, "morning")["doc"]["actions_valid_from"]["paper_orders_note"]


# ================================================================ LA03-8: what the list says twice must agree
@pytest.fixture(scope="module")
def monday(tmp_path_factory):
    e = book(tmp_path_factory.mktemp("la03_8"), MON, FRI)
    ranks = Path(e["ledger"]) / "ranks"
    ranks.mkdir(exist_ok=True)
    (ranks / f"{FRI}.json").write_text(json.dumps({"asof": FRI, "ranks": {HELD: 1}, "no_rank": []}))
    return go(e, MON, 20, "evening")["doc"]


def _far(d):
    return next(w for w in d["watchlist"] if w["rank"] and w["rank"] > 45)


CASES = {
    "momentum percentile": (lambda d: _far(d)["components"].update(momentum_pct=0.99 if _far(d)["components"]["momentum_pct"] < 0.5 else 0.01), "is not 0.5 x quality_pct"),
    "triage rank": (lambda d: _far(d)["triage_inputs"].update(rank=400), "triage_inputs.rank 400"),
    "triage average": (lambda d: _far(d)["triage_inputs"].update(below_200dma=not _far(d)["triage_inputs"]["below_200dma"]), "triage_inputs.below_200dma"),
    "weekly ranks gone": (lambda d: d.pop("weekly_ranks"), "weekly_ranks is not in the file"),
    "older weekly check": (lambda d: d["weekly_ranks"].update(date="2026-11-27", sale_day="2026-11-30"), "is older than the last weekly check"),
    "planned session": (lambda d: d["actions_valid_from"].update(planned_session="2026-12-15"), "is not the session after the signal close")}


@pytest.mark.parametrize("name", CASES)
def test_la03_8_two_copies_of_one_number_must_agree(monday, name):
    change, say = CASES[name]
    assert vlj.validate(monday, require_version="2.1") == []
    d = copy.deepcopy(monday)
    change(d)
    assert any(say in e for e in vlj.validate(d, require_version="2.1")), name


def test_la03_8_the_publish_gate_still_gives_a_list_when_the_weekly_ranks_are_gone(monday):
    d = copy.deepcopy(monday)
    d.pop("weekly_ranks")
    errors, lines = run_daily.publish_gate(d)
    assert errors == [] and any("weekly_ranks" in ln for ln in lines)

