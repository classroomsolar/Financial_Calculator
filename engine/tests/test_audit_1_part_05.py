"""Audit 1, Part 05, step 2 (P5-1, P5-2, P5-3, P5-5, P5-7): the tracked algo signals and the paper books. SYNTHETIC prices."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402
import validate_latest_json as v  # noqa: E402
from algo import live, subledger as SL  # noqa: E402
from algo.signals import SignalEngine  # noqa: E402
from decision import ledger as led, pipeline, todays_list as tl  # noqa: E402
from test_algo import BCFG, CFG, MODEL, STRATS, _tracked, buys, data_for, fx, live_build  # noqa: E402,F401
from test_audit_01_held_stock import _ledger  # noqa: E402
from universe import backfill  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
STATS = {"run_date": "2026-12-09", "labels": ["SYNTHETIC"], "strategies": {
    s["id"]: {"status": "ACTIVE", "status_reasons": [], "next_open": {}, "vwap": {}} for s in CFG["strategies"] if not s.get("research")}}


def build(fx, d=None, **kw):
    d = d or data_for(fx["store"], fx)
    kw = {"open_doc": None, "mode": "evening", "persist": True, "asof": d.calendar[-1], **kw}
    return live.build(data=d, eligible=set(fx["syms"]), sectors=fx["sectors"], model=MODEL, bcfg=BCFG, regime_state="RISK_ON",
                      no_new_buys=False, paused=False, red_flags={}, label="SYNTHETIC_TEST_ONLY",
                      stats={**STATS, "data_window": {"to": kw["asof"]}}, **kw)


def without(d, sym, days):
    """The store without the bars of `sym` on these days."""
    x = d.series[sym]
    at = {x.pos[q] for q in days}
    for k in type(x).__slots__:
        col = getattr(x, k, None)
        if isinstance(col, list) and len(col) == len(x.pos):
            setattr(x, k, [q for i, q in enumerate(col) if i not in at])
    x.pos = {q: i for i, q in enumerate(q for q in x.pos if q not in days)}
    return d


# ---------------------------------------------------------------- P5-1: prices and new name of a tracked share
def test_p5_1_the_price_job_fetches_the_shares_of_the_tracker_and_of_the_paper_books(tmp_path, capsys):
    _ledger(tmp_path)
    (tmp_path / "algo").mkdir()
    book = {"positions": {"HELD": {}}, "pending": [{"symbol": "ORDERED", "side": "BUY"}]}
    (tmp_path / live.OPEN_FILE).write_text(json.dumps({"schema": live.OPEN_SCHEMA, "asof": "2026-12-04", "closed": [{"symbol": "OVER"}],
                                                       "open": [{"symbol": "TRACKED"}, {"symbol": "INLIST"}, {"symbol": "LTIM"}]}))
    (tmp_path / live.SUBLEDGER_FILE).write_text(json.dumps({"schema": SL.SCHEMA, "last_asof": "2026-12-04", "books": {"a": book}}))
    want = ["ETERNAL", "HELD", "LEFT", "LTM", "ORDERED", "TRACKED", "WAITING"]
    assert backfill.held_model_symbols(tmp_path, ["INLIST"]) == want
    (tmp_path / led.FILE).write_text("{broken\n", encoding="utf-8")                 # one broken file never costs the others
    assert backfill.held_model_symbols(tmp_path, ["INLIST"]) == ["HELD", "LTM", "ORDERED", "TRACKED"]
    (tmp_path / live.OPEN_FILE).write_text('{"schema": "algo-open')
    assert backfill.held_model_symbols(tmp_path, ["INLIST"]) == ["HELD", "ORDERED"]
    assert "::warning::" in capsys.readouterr().out


def test_p5_1_a_tracked_share_without_a_price_of_the_day_says_so(fx):
    cal = fx["cal"]
    full = data_for(fx["store"], fx)
    o = _tracked(fx, full.series["SYN000"], cal[-4], stop=0.5)
    cut = without(data_for(fx["store"], fx), "SYN000", cal[-2:])
    keep, closed = live.update_open([o], SignalEngine(cut, CFG), STRATS, cal[-1])
    assert closed == [] and keep[0]["last_date"] == cal[-3]
    row = live.open_row(keep[0], [])
    assert row["blocked_by"] == ["DATA_CHECK"] and cal[-1] in row["state_reason"] and cal[-3] in row["state_reason"]
    again, _ = live.update_open(keep, SignalEngine(full, CFG), STRATS, cal[-1])      # the price came later: judged as ever
    assert "data_check" not in again[0] and again[0]["last_date"] == cal[-1]


def _book(fx, sym, day, d):
    x = d.series[sym]
    b = SL.new_book("breakout_52w", 1e6, day)
    px = x.c[x.pos[day]]
    b["positions"][sym] = {"entry_date": day, "entry_price": px, "entry_value_inr": 1e5, "left": 1.0, "basis_inr": 1e5, "basis0_inr": 1e5,
                           "stop": px * 0.5, "stop0": px * 0.5, "target": None, "high_close": px, "sessions": 1, "last_close": px,
                           "last_date": day, "scaled": False, "legs_net_inr": 0.0, "legs_r": 0.0, "signal_date": day}
    b["cash_inr"], b["last_asof"] = 9e5, day
    SL._append(b, {"event": "FILL", "strategy": "breakout_52w", "symbol": sym})
    return {**SL.new_doc(), "last_asof": day, "books": {"breakout_52w": b}}


def test_p5_1_a_paper_position_without_a_price_of_the_day_says_so(fx):
    cal = fx["cal"]
    doc = _book(fx, "SYN000", cal[-4], data_for(fx["store"], fx))
    cut = without(data_for(fx["store"], fx), "SYN000", cal[-2:])
    sec, side, _ = build(fx, cut, subledger_doc=doc)
    r = next(q for q in sec["subledgers"] if q["strategy"] == "breakout_52w")
    assert [f["symbol"] for f in r["frozen_positions"]] == ["SYN000"] and r["frozen_positions"][0]["valued_at_close_of"] == cal[-3]
    assert cal[-1] in r["frozen_positions"][0]["reason"]
    sec, _, _ = build(fx, subledger_doc=side[live.SUBLEDGER_FILE], mode="evening")
    # the same evening again: the book is already at this close, nothing is judged twice
    assert next(q for q in sec["subledgers"] if q["strategy"] == "breakout_52w")["events"] == r["events"]


def test_p5_1_tracked_signals_and_paper_books_follow_a_new_symbol(fx):
    cal = fx["cal"]
    d = data_for(fx["store"], fx)
    o = {**_tracked(fx, d.series["SYN000"], cal[-3], stop=0.5), "symbol": "OLDNAME"}
    done = {**o, "state": "STOPPED", "since": cal[-3]}
    doc = _book(fx, "SYN000", cal[-3], d)
    b = doc["books"]["breakout_52w"]
    b["positions"]["OLDNAME"] = b["positions"].pop("SYN000")
    b["pending"] = [{"order_id": "x", "side": "SELL", "symbol": "OLDNAME", "signal_date": cal[-3], "reason": "EXITED", "fraction": 1.0,
                     "bucket": d.liquidity_bucket("SYN000", cal[-3])}]
    before = copy.deepcopy(b["events"])
    opened = {"asof": cal[-3], "open": [o], "closed": [done]}
    sec, side, _ = build(fx, open_doc=opened, subledger_doc=doc, renames={"OLDNAME": "SYN000"})
    mine = [r for r in sec["open_signals"] if r["signal_at"] == cal[-3]]
    assert {r["symbol"] for r in mine} == {"SYN000"} and [r["last_date"] for r in mine if r["state"] == "VALID"] == [cal[-1]]
    nb = side[live.SUBLEDGER_FILE]["books"]["breakout_52w"]
    assert "OLDNAME" not in nb["positions"] and nb["closed"][0]["symbol"] == "SYN000" and nb["closed"][0]["exit_date"] == cal[-2]
    assert nb["events"][:len(before)] == before and SL.chain_ok(nb["events"]) is None       # the history is never rewritten
    ren = [e for e in nb["events"] if e["event"] == "RENAME"]
    assert [(e["symbol"], e["new_symbol"]) for e in ren] == [("OLDNAME", "SYN000")]
    assert opened["open"][0]["symbol"] == "OLDNAME"                                         # the caller's file is not touched


def test_p5_1_both_names_held_in_one_book_are_never_melted_together(fx):
    cal = fx["cal"]
    doc = _book(fx, "SYN000", cal[-3], data_for(fx["store"], fx))
    pos = doc["books"]["breakout_52w"]["positions"]
    pos["OLDNAME"] = copy.deepcopy(pos["SYN000"])
    _, side, _ = build(fx, subledger_doc=doc, renames={"OLDNAME": "SYN000"})
    got = side[live.SUBLEDGER_FILE]["books"]["breakout_52w"]["positions"]
    assert set(got) >= {"OLDNAME", "SYN000"} and got["OLDNAME"]["data_check"]


def test_p5_1_the_daily_run_hands_the_reviewed_renames_over(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(live, "build", lambda **kw: seen.update(kw) or live.not_available(kw["asof"], "x"))
    e = H.env(tmp_path)
    H.run(e, mode="evening")
    assert seen["renames"]["ZOMATO"] == "ETERNAL"


# ---------------------------------------------------------------- P5-2: a closed signal stays until a year has passed
def _closed(sym, since, signal, **kw):
    return {"symbol": sym, "strategy": "ma_cross_20_50", "side": "BUY", "state": "STOPPED", "since": since, "signal_at": signal,
            "stop_loss": 1.0, "last_close": 1.0, "last_date": since, "sessions": 1, "state_reason": "x"} | kw


def test_p5_2_a_closed_signal_is_published_for_250_sessions(fx):
    cal = fx["cal"]
    rows = [_closed("AAA", cal[-10], cal[-12]), _closed("BBB", cal[-11], cal[-12]), _closed("CCC", cal[-250], cal[-251]),
            _closed("DDD", cal[-251], cal[-252]), _closed("EEE", cal[-30], cal[-31], state="CANCELLED"),
            _closed("FFF", cal[-30], cal[-31], state="DEMERGER_UNADJUSTED")]
    sec, side, _ = build(fx, open_doc={"asof": cal[-2], "open": [], "closed": rows})
    recent = {r["symbol"] for r in sec["open_signals"] if r["state"] != "VALID"}
    assert recent == {"AAA"}                                                                  # the page lists the last 10 sessions, as before
    assert sec["closed_signals"] == [
        {"symbol": "BBB", "strategy": "ma_cross_20_50", "state": "STOPPED", "signal_at": cal[-12], "since": cal[-11]},
        {"symbol": "EEE", "strategy": "ma_cross_20_50", "state": "STOPPED", "signal_at": cal[-31], "since": cal[-30]},
        {"symbol": "CCC", "strategy": "ma_cross_20_50", "state": "STOPPED", "signal_at": cal[-251], "since": cal[-250]}]
    kept = side[live.OPEN_FILE]["closed"]
    assert {r["symbol"] for r in kept} == {"AAA", "BBB", "CCC", "EEE"} and next(r for r in kept if r["symbol"] == "EEE")["state"] == "CANCELLED"
    assert set(next(r for r in kept if r["symbol"] == "BBB")) == {"symbol", "strategy", "state", "signal_at", "since"}
    again, side2, _ = build(fx, open_doc=side[live.OPEN_FILE])
    assert again["closed_signals"] == sec["closed_signals"] and side2[live.OPEN_FILE]["closed"] == kept


def js(expr):
    r = subprocess.run(["node", "-e", f"const W=require({json.dumps(str(REPO / 'website/assets/wealth_core.js'))});"
                        f"console.log(JSON.stringify({expr}))"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


def test_p5_2_a_marked_holding_keeps_its_sell_on_page_and_engine():
    pos = {"id": "CUB", "buy_date": "2026-09-18", "algo_strategy": "ma_cross_20_50"}
    algo = {"status": "OK", "signals": [], "open_signals": [], "closed_signals": [
        {"symbol": "CUB", "strategy": "ma_cross_20_50", "state": "STOPPED", "signal_at": "2026-09-17", "since": "2026-09-28"}]}
    want = [("ALGO_STOPPED", "SELL", True)]
    assert [(a["code"], a["severity"], a["algo_position"]) for a in tl.algo_position_alerts(pos, algo, "2026-12-29")] == want
    got = js(f"W.algoPositionAlerts({json.dumps(pos)},{json.dumps(algo)},'2026-12-29')")
    assert [(a["code"], a["severity"], a["algo_position"]) for a in got] == want
    # a holding that was never marked, or bought on something else, hears nothing of a signal closed long ago
    for other in ({**pos, "algo_strategy": None}, {**pos, "buy_date": "2026-11-02"}, {**pos, "algo_strategy": "gap_up_hold"}):
        assert tl.algo_position_alerts(other, algo, "2026-12-29") == [] == js(f"W.algoPositionAlerts({json.dumps(other)},{json.dumps(algo)},'x')")


# ---------------------------------------------------------------- P5-3: a damaged file is no empty file
def _damage(tmp_path, name, text):
    e = H.env(tmp_path)
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps(STATS), encoding="utf-8")
    res = H.run(e, mode="evening", persist=True, algo_stats_file=stats)
    folder = Path(e["ledger"]) / "algo"
    folder.mkdir(parents=True, exist_ok=True)
    for rel in (live.OPEN_FILE, live.SUBLEDGER_FILE):
        (Path(e["ledger"]) / rel).write_text(json.dumps(res["side_files"][rel]), encoding="utf-8")
    good = (Path(e["ledger"]) / name).read_text(encoding="utf-8")
    (Path(e["ledger"]) / name).write_text(text(good), encoding="utf-8")
    return H.run(e, mode="evening", persist=True, algo_stats_file=stats)


BAD = {"cut in half": lambda s: s[:len(s) // 2], "other schema": lambda s: s.replace('"schema": "algo-', '"schema": "x-'), "a list": lambda s: "[]",
       "empty": lambda s: ""}


@pytest.mark.parametrize("how", BAD)
def test_p5_3_a_damaged_paper_book_file_is_never_written_over(tmp_path, how):
    res = _damage(tmp_path, live.SUBLEDGER_FILE, BAD[how])
    a = res["doc"]["algo"]
    assert live.SUBLEDGER_FILE not in res["side_files"] and a["subledgers"] == [] and a["subledgers_status"]["status"] == "failed"
    assert live.OPEN_FILE in res["side_files"] and a["open_signals_status"] == {"status": "ok", "error": None}        # the healthy file goes on
    st = res["doc"]["pipeline_status"]["sources"]["algo_engine"]
    assert "subledgers.json" in st["error"] and any("ALGO_FILE_DAMAGED" in n for n in res["notes"])
    assert v.validate(res["doc"], require_version="2.1") == []


@pytest.mark.parametrize("how", BAD)
def test_p5_3_a_damaged_tracker_file_is_never_written_over(tmp_path, how):
    res = _damage(tmp_path, live.OPEN_FILE, BAD[how])
    a = res["doc"]["algo"]
    assert live.OPEN_FILE not in res["side_files"] and a["open_signals"] == [] and a["open_signals_status"]["status"] == "failed"
    assert live.SUBLEDGER_FILE in res["side_files"] and a["subledgers_status"]["status"] == "ok"
    assert v.validate(res["doc"], require_version="2.1") == []


def test_p5_3_no_file_yet_still_starts_new_books_and_lost_books_do_not(fx):
    sec, side, _ = build(fx)
    assert sec["subledgers_status"]["status"] == "ok" and side[live.SUBLEDGER_FILE]["books"]
    lost = {**side[live.SUBLEDGER_FILE], "books": {}}
    sec, side, _ = build(fx, subledger_doc=lost)
    assert sec["subledgers_status"]["status"] == "failed" and live.SUBLEDGER_FILE not in side


def test_p5_3_a_marked_holding_is_told_that_its_signal_could_not_be_checked():
    ok = {"status": "OK", "signals": [], "open_signals": [], "exit_not_checked": [], "open_signals_status": {"status": "ok", "error": None}}
    dam = {**ok, "open_signals_status": {"status": "failed", "error": "open_signals.json not readable"}}
    row = {"symbol": "CUB", "strategy": "ma_cross_20_50", "state": "VALID", "signal_at": "2026-09-17", "since": "2026-09-17",
           "blocked_by": ["DATA_CHECK"], "state_reason": "DATA: no price of 2026-12-29"}
    pos = {"id": "CUB", "algo_strategy": "ma_cross_20_50", "buy_date": "2026-09-18"}

    def codes(p, algo):
        return js(f"W.algoNotCheckedAlerts({json.dumps(p)},{json.dumps(algo)}).map(a=>[a.code,a.severity])")
    assert codes(pos, {**ok, "open_signals": [{**row, "blocked_by": []}]}) == [] and codes(pos, dam) == [["ALGO_EXIT_NOT_CHECKED", "WATCH"]]
    assert codes(pos, {**ok, "open_signals": [row]}) == [["ALGO_EXIT_NOT_CHECKED", "WATCH"]]
    assert codes({"id": "CUB"}, dam) == [] == codes({"id": "CUB"}, {**ok, "open_signals": [row]})
    # last audit 1 (LA05-3): a marked row without a tracked signal of its own hears that nothing is watched, no longer silence
    assert codes({**pos, "algo_strategy": "gap_up_hold"}, {**ok, "open_signals": [row]}) == [["ALGO_EXIT_NOT_CHECKED", "WATCH"]]


# ---------------------------------------------------------------- P5-5: the review day counts in the daily run too
def test_p5_5_old_index_lists_make_every_buy_strategy_information_only(fx):
    ok, _, _ = build(fx)
    assert any(s["actionable"] for s in buys(ok))
    sec, side, _ = build(fx, lists_flag="MEMBERSHIP_STALE:2026-12-08")
    st = {r["id"]: r for r in sec["strategies"]}
    for s in CFG["strategies"]:
        if s.get("research"):
            continue
        r = st[s["id"]]
        assert (r["status"], "MEMBERSHIP_STALE" in r["status_reasons"]) == (("INFORMATION_ONLY", True) if s["side"] == "BUY" else ("ACTIVE", False))
    assert not any(s["actionable"] for s in buys(sec)) and side[live.OPEN_FILE]["open"] == []
    assert any(q.startswith("MEMBERSHIP_STALE:2026-12-08") for q in sec["stats_labels"])


def test_p5_5_the_daily_run_asks_the_rule_of_the_weekly_test(monkeypatch):
    import index_history
    monkeypatch.setattr(index_history, "current_sets", lambda: ({}, "2026-12-08"))
    assert pipeline._lists_flag("2026-12-30") is None and pipeline._lists_flag("2026-12-31") == "MEMBERSHIP_STALE:2026-12-08"
    monkeypatch.setattr(index_history, "current_sets", lambda: (_ for _ in ()).throw(OSError("gone")))
    assert pipeline._lists_flag("2026-12-30") == "MEMBERSHIP_STALE:not readable"                  # not known = not current


# ---------------------------------------------------------------- P5-7: the tracker keeps the full stop, the page rounds it
def test_p5_7_stop_and_target_are_kept_in_full(fx):
    d = data_for(fx["store"], fx)
    hits = {(h["strategy"], h["symbol"]): h for h in SignalEngine(d, CFG).signals_on(d.calendar[-1])}
    sec, side, _ = build(fx)
    kept = side[live.OPEN_FILE]["open"]
    assert kept and all(o["stop_loss"] == hits[(o["strategy"], o["symbol"])]["stop"] == o["effective_stop"] for o in kept)
    assert all(o["target"] == hits[(o["strategy"], o["symbol"])].get("target") for o in kept)
    assert any(o["stop_loss"] != round(o["stop_loss"], 2) for o in kept)
    for r in sec["open_signals"]:
        for k in ("stop_loss", "effective_stop", "target"):
            assert r[k] is None or r[k] == round(r[k], 2)


def test_p5_7_a_close_between_the_full_and_the_rounded_stop_is_no_stop(fx):
    cal = fx["cal"]
    d = data_for(fx["store"], fx)
    x = d.series["SYN000"]
    i = x.pos[cal[-1]]
    x.o[i] = x.c[i] + 1
    x.c[i] = 57.654
    st = {**STRATS, "breakout_52w": {**STRATS["breakout_52w"], "trailing": None, "time_exit_sessions": None}}
    o = _tracked(fx, x, cal[-2], stop=1) | {"stop_loss": 57.6512, "effective_stop": 57.6512}
    keep, closed = live.update_open([o], SignalEngine(d, CFG), st, cal[-1])
    assert closed == [] and keep[0]["stop_loss"] == 57.6512                       # rounded to 57.65 it held too; the other side:
    x.c[i] = 57.6505
    assert live.update_open([o], SignalEngine(d, CFG), st, cal[-1])[1][0]["state"] == "STOPPED"
