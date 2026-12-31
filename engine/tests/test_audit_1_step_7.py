"""Audit 1, step 7 (31 Dec 2026, D250): P12-1 and P12-2. A lost evening run does not cost the paper portfolio its stop-loss sale, and the
rank sells of the weekly check stay on every list until the next one. SYNTHETIC data only; the browser half stands in
website/tests/test_wealth_core.mjs and in the browser check."""
import copy
import datetime as dt
import json
from pathlib import Path

import pytest

import run_daily
import test_audit_b3_ledger as tl3
import test_decision_rules as td
import validate_latest_json as vlj
from decision import ledger as led, pipeline, rules, todays_list as tl
from decision_helpers import HOLIDAYS
from universe import store

T, ON = tl3.T, tl3.ON
TUE, WED, THU, FRI = "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"
HELD = "SYN091"                                                         # a paper position of the synthetic book, no rule fires on it


def runs(*rows):
    return {"runs": [{"data_asof": d, "mode": m, **kw} for d, m, kw in rows]}


# ---------------------------------------------------------------- P12-1: which closes were lost
def test_p12_1_the_run_list_says_which_closes_no_run_recorded():
    cal_ = ["2026-11-30", TUE, WED, THU, FRI]
    lg = type("L", (), {"events": [], "anchor": None})()

    def lost(asof, *rows):
        lg.anchor = runs(*rows)
        return pipeline.missed_closes(lg, cal_, asof)
    mon = ("2026-11-30", "evening", {})
    assert lost(TUE, mon) == [] and lost(FRI, mon) == [TUE, WED, THU]
    assert lost(THU, mon, (TUE, "morning", {}), (TUE, "weekly", {})) == [TUE, WED]        # neither records sells
    assert lost(THU, mon, (TUE, "morning", {"catch_up": True})) == [WED]                  # a morning run that made up for it does
    assert lost(TUE, (WED, "evening", {})) == []                                          # an older close than the newest recorded one
    for unknown in (None, {}, {"runs": []}, {"runs": ["x", {"mode": "evening"}]}, runs((TUE, "morning", {}))):
        lg.anchor = unknown
        assert pipeline.missed_closes(lg, cal_, FRI) == [], unknown                       # not known: nothing is claimed
    assert pipeline.missed_closes(None, cal_, FRI) == []


# ---------------------------------------------------------------- P12-1: the rule on an older close
def ask(series, position, closes, r=None, **kw):
    c = td.ctx(ps=td.FakeStore({"AAA": series}), rows={"AAA": r or td.row("AAA", 10)}, weekly=False,
               state={"cash": 500_000.0, "positions": {"AAA": position}, "pending": kw.pop("pending", [])}, **kw)
    acts, orders = rules.decide({**c, "missed_stops": rules.missed_stops(c, closes)})
    return {a["symbol"]: a for a in acts}.get("AAA"), orders


def dip(at, low=81.0, last=95.0):
    """100, one close of `low` `at` sessions before the last one, then `last`."""
    return td.flat(50, lambda i, n: low if i == n - 1 - at else last if i > n - 1 - at else 100.0)


def test_p12_1_a_stop_of_a_lost_close_is_sold_at_the_next_open_and_never_back_dated():
    day = td.S[-2]
    a, orders = ask(dip(1), td.pos(50), [day])
    assert (a["action"], a["rule"], a["signal_at"]) == ("SELL", "D22b", f"close {day}")
    assert "19.0% below the entry 100.00" in a["reason"] and f"This was on {day}; no evening run" in a["reason"]
    assert [(o["order_id"], o["signal_date"], o["execute_date"], o["fraction"], o["catch_up"]) for o in orders] == [
        (f"{day}:SELL:AAA", day, td.EX, 1.0, f"no evening run recorded on the {day} close")]
    assert ask(dip(1), td.pos(50), [])[0] is None                                         # nothing was lost: today's close alone decides
    # two lost closes: the first one that hit; the highest close is the one known on that day
    three = td.flat(50, lambda i, n: {n - 4: 81.0, n - 3: 80.0}.get(i, 95.0 if i > n - 3 else 100.0))
    assert ask(three, td.pos(50), td.S[-4:-1])[1][0]["signal_date"] == td.S[-4]
    later_peak = td.flat(50, lambda i, n: 125.0 if i == n - 1 else 101.0)
    assert rules.missed_stops(td.ctx(ps=td.FakeStore({"AAA": later_peak}), state={"cash": 0.0, "positions": {"AAA": td.pos(50)}, "pending": []}), [td.S[-2]]) == {}


def test_p12_1_what_a_lost_close_never_sells():
    day = td.S[-2]
    assert ask(dip(1), td.pos(1), [day])[1] == []                                         # bought after that close
    assert ask(dip(1, low=82.01), td.pos(50), [day])[1] == []                             # not hit
    wait = {"event": "ORDER", "order_id": "w", "symbol": "AAA", "side": "SELL", "rule": "D22a", "signal_date": day, "execute_date": td.EX}
    a, orders = ask(dip(1), td.pos(50), [day], pending=[wait])
    assert orders == [] and "already ordered" in a["reason"]                              # never a second order
    a, orders = ask(dip(1), td.pos(50), [day], paused=True)
    assert orders == [] and (a["action"], a["blocked_by"]) == ("WATCH", ["PAUSED"])
    a, orders = ask(dip(1), td.pos(50), [day], r={**td.row("AAA", 10), "flags": [f"DEMERGER_UNADJUSTED_REVIEW {day}"]})
    assert orders == [] and a["rule"] == "DATA"                                           # the gates of the rule hold on that day too


def test_p12_1_the_stop_of_today_and_a_missing_price_of_today():
    day = td.S[-2]
    a, orders = ask(dip(1, last=80.0), td.pos(50), [day])
    assert orders[0]["signal_date"] == td.ASOF and "catch_up" not in orders[0]            # today's own stop is an ordinary order
    a, orders = ask(dip(1)[:-1], td.pos(50), [day])
    assert orders[0]["signal_date"] == day and a["action"] == "SELL"                      # no close today: the lost sale is still made


# ---------------------------------------------------------------- P12-1: whole runs
def set_closes(e, sym, prices):
    root = Path(e["store"])
    for path, cols in ((store.raw_path(root, sym), store.RAW_COLUMNS), (store.adj_path(root, sym), store.ADJ_COLUMNS)):
        bars = store.read_bars(path)
        for b in bars:
            if b["date"] in prices:
                b["close"] = prices[b["date"]]
                b["low"] = min(float(b["low"]), b["close"])
        store.write_gz(path, store.to_csv_bytes(bars, cols))


def close_of(e, sym, day):
    from decision import prices
    return next(b["close"] for b in prices.PriceStore(e["store"]).adj(sym) if b["date"] == day)


def book(tmp, asof, recorded):
    """The synthetic book on the close `asof`; the newest close an evening run recorded = `recorded`."""
    e = tl3.env(tmp, now=T(asof, 20, 0), asof=dt.date.fromisoformat(asof))
    p = Path(e["ledger"]) / led.ANCHOR
    p.write_text(json.dumps({**json.loads(p.read_text()), **runs((recorded, "evening", {"weekly_check": False}))}))
    return e


def go(e, day, hh, mode, **kw):
    r = tl3.run(e, now=T(day, hh, 0), mode=mode, persist=True, model=kw.pop("model", ON), **kw)
    assert not vlj.validate(r["doc"], require_version="2.1")
    return r


def mine(r, sym=HELD):
    return [(o["side"], o["signal_date"], o["execute_date"], o["recorded_by"], bool(o.get("catch_up"))) for o in tl3.orders_of(r) if o["symbol"] == sym]


def test_p12_1_the_morning_after_a_lost_evening_records_the_sells_of_that_close(tmp_path):
    e = book(tmp_path, WED, TUE)                                                          # Wednesday's evening run was lost
    set_closes(e, HELD, {WED: round(close_of(e, HELD, WED) * 0.7, 2)})
    r = go(e, THU, 8, "morning")
    assert mine(r) == [("SELL", WED, THU, "morning", True)]                               # the open the evening run would have taken
    assert {o["side"] for o in tl3.orders_of(r)} <= {"SELL", "TRIM"}                      # a buy stays with the weekly check
    row = r["side_files"][led.ANCHOR]["runs"][-1]
    assert (row["mode"], row["catch_up"], row["weekly_check"]) == ("morning", True, False)
    assert "Catch-up: no evening run recorded on this close." in r["doc"]["actions_valid_from"]["paper_orders_note"]
    tl3.persist(e, r)
    again = go(e, THU, 9, "morning")
    assert mine(again) == [] and led.ANCHOR not in again["side_files"]                    # the second morning run records nothing more


def test_p12_1_a_trim_is_made_up_for_as_well(tmp_path, monkeypatch):
    e = book(tmp_path, WED, TUE)
    real = rules.decide
    trim = {"event": "ORDER", "order_id": led.order_id(WED, "TRIM", HELD), "symbol": HELD, "rule": "D22d", "reason": "x", "signal_date": WED,
            "execute_date": THU, "sector": None, "side": "TRIM", "fraction": 0.1}
    monkeypatch.setattr(pipeline.rules, "decide", lambda c: (real(c)[0], [dict(trim)]))
    r = tl3.run(e, now=T(THU, 8, 0), mode="morning", persist=True, model=ON)
    assert mine(r) == [("TRIM", WED, THU, "morning", True)]


def test_p12_1_prices_that_come_a_day_late_the_evening_run_makes_the_sale(tmp_path):
    e = book(tmp_path, THU, TUE)                                                          # Wednesday's prices came with Thursday's
    set_closes(e, HELD, {WED: round(close_of(e, HELD, WED) * 0.7, 2)})
    r = go(e, THU, 20, "evening")
    assert mine(r) == [("SELL", WED, FRI, "evening", True)]
    note = r["doc"]["actions_valid_from"]["paper_orders_note"]
    assert f"No evening run was recorded on the close of {WED}" in note and HELD in note.split("checked now, ")[1] and note.endswith(" hit.") and len(note) <= 300
    assert any(n.startswith("LOST_EVENING_RUN") for n in r["notes"])
    assert r["doc"]["pipeline_status"]["sources"]["engine_mode"]["catch_up"] == f"no evening run recorded on the {WED} close"
    tl3.persist(e, r)
    assert mine(go(e, THU, 21, "evening")) == []
    after = go(e, FRI, 8, "morning")                                                      # and the next list still shows it
    assert mine(after) == [] and [a["reason"][:20] for a in after["doc"]["actions"] if a["symbol"] == HELD] == ["Exit already ordered"]


def test_p12_1_a_lost_evening_without_a_hit_is_said_too(tmp_path, monkeypatch):
    far = {**ON, "sell_rules": {**td.SR, "stop_loss_from_entry_pct": 99, "stop_loss_from_high_pct": 99}}
    r = go(book(tmp_path, THU, TUE), THU, 20, "evening", model=far)
    assert f"on the close of {WED}: the stop-losses of that close were checked now, none hit" in r["doc"]["actions_valid_from"]["paper_orders_note"]
    real = rules.decide
    monkeypatch.setattr(pipeline.rules, "decide", lambda c: (real(c)[0], []))
    r = tl3.run(book(tmp_path / "m", WED, TUE), now=T(THU, 8, 0), mode="morning", persist=True, model=far)
    assert f"no evening run recorded on the {WED} close, so its sells and trims were checked too; no rule fired" in r["doc"]["actions_valid_from"]["paper_orders_note"]


def test_p12_1_an_unchecked_store_and_the_switch_hold_it_back(tmp_path):
    e = book(tmp_path, WED, TUE)
    set_closes(e, HELD, {WED: round(close_of(e, HELD, WED) * 0.7, 2)})
    bad = go(e, THU, 8, "morning", store_check=tl3._check("NOT_VERIFIED"))
    assert mine(bad) == [] and "wait for a checked price store" in bad["doc"]["actions_valid_from"]["paper_orders_note"]
    tl3.persist(e, bad)
    assert mine(go(e, THU, 9, "morning", store_check=tl3._check("VERIFIED"))) == [("SELL", WED, THU, "morning", True)]      # the later run makes up for it
    # an evening run records its sells on such a store anyway, and no later run would look at Wednesday again
    e2 = book(tmp_path / "e", THU, TUE)
    set_closes(e2, HELD, {WED: round(close_of(e2, HELD, WED) * 0.7, 2)})
    assert mine(go(e2, THU, 20, "evening", store_check=tl3._check("NOT_VERIFIED"))) == [("SELL", WED, FRI, "evening", True)]
    assert mine(go(e, THU, 9, "morning", model={"ledger_catch_up_after_missed_evening": False})) == []


def test_p12_1_a_normal_day_is_as_before(tmp_path):
    for asof, now, hh, mode in ((WED, WED, 20, "evening"), (WED, THU, 8, "morning")):
        e = book(tmp_path / mode, asof, TUE if mode == "evening" else WED)
        r = go(e, now, hh, mode)
        assert not any(o.get("catch_up") for o in tl3.orders_of(r)) and "No evening run" not in r["doc"]["actions_valid_from"]["paper_orders_note"]
        assert all(o["rule"] == "D22c" for o in tl3.orders_of(r)) or mode == "evening"


def test_p12_1_the_check_of_the_list_reads_the_day_of_the_stop(tmp_path):
    e = book(tmp_path, THU, TUE)
    set_closes(e, HELD, {WED: round(close_of(e, HELD, WED) * 0.7, 2)})
    doc = go(e, THU, 20, "evening")["doc"]

    def errs(**kw):
        d = copy.deepcopy(doc)
        next(a for a in d["actions"] if a["symbol"] == HELD).update(kw)
        return [x for x in vlj.validate(d, require_version="2.1") if HELD in x]
    reason = next(a for a in doc["actions"] if a["symbol"] == HELD)["reason"]
    assert errs() == [] and errs(signal_at=f"close {THU}") and errs(signal_at=f"close {TUE}") and errs(signal_at=f"close {FRI}")
    assert errs(reason=reason.split(" This was on")[0])


# ---------------------------------------------------------------- P12-2: the ranks of the weekly check
def folder(tmp, **files):
    d = tmp / "ranks"
    d.mkdir(parents=True)
    for name, body in files.items():
        (d / (name[1:].replace("_", "-") + ".json")).write_text(body if isinstance(body, str) else json.dumps(body))
    return tmp


def test_p12_2_the_last_weekly_check_is_found(tmp_path):
    week = {"asof": "2026-11-27", "ranks": {"AAA": 45, "BBB": 1}, "no_rank": ["CCC"]}
    d = folder(tmp_path / "a", _2026_11_20={"ranks": {"AAA": 1}}, _2026_11_27=week, _2026_12_02={"ranks": {"AAA": 2}}, _2026_12_04={"ranks": {"AAA": 3}})
    got, st = pipeline.weekly_ranks(d, THU, HOLIDAYS)
    assert got == {"date": "2026-11-27", "sale_day": "2026-11-30", "ranks": {"AAA": 45, "BBB": 1}, "no_rank": ["CCC"]} and st["status"] == "ok"
    assert pipeline.weekly_ranks(d, "2026-12-07", HOLIDAYS)[0]["date"] == FRI             # also when the list itself stands on an older close
    # Friday 25 Dec 2026 is a holiday: the week ended on Thursday; a file from before D250 has no list of stocks without a rank
    got, _ = pipeline.weekly_ranks(folder(tmp_path / "b", _2026_12_24={"ranks": {"AAA": 45}}), "2026-12-29", HOLIDAYS)
    assert (got["date"], got["sale_day"], got["no_rank"]) == ("2026-12-24", "2026-12-28", [])
    # the newest check cannot be read: the one before it is not shown in its place
    got, st = pipeline.weekly_ranks(folder(tmp_path / "c", _2026_11_20=week, _2026_11_27="{", note="{}"), THU, HOLIDAYS)
    assert got is None and st["status"] == "failed" and "2026-11-27" in st["error"]
    for none in (None, tmp_path / "nothing", folder(tmp_path / "d", _2026_12_02={"ranks": {}})):
        assert pipeline.weekly_ranks(none, THU, HOLIDAYS)[0] is None


def test_p12_2_the_evening_run_of_the_last_close_keeps_the_ranks_and_monday_evening_has_them(tmp_path):
    """The finding: Friday's evening list is never on the site (D62) and Monday's morning list does not come."""
    e = tl3.env(tmp_path / "w", now=T(FRI, 20, 0), evening_ran=False)
    fri = go(e, FRI, 20, "evening")
    kept = fri["side_files"][f"ranks/{FRI}.json"]
    rows = {w["symbol"]: w for w in fri["doc"]["watchlist"]}
    assert kept["ranks"] == {s: w["rank"] for s, w in rows.items() if w["rank"]}
    assert kept["no_rank"] and all(rows[s]["decision"] == "AVOID" and rows[s]["rank"] is None for s in kept["no_rank"])
    assert all(s in kept["no_rank"] or w["rank"] or w["decision"] == "INSUFFICIENT_DATA" or w["asof"] != FRI for s, w in rows.items())
    assert "weekly_ranks" not in fri["doc"]                                               # the check itself: its own rows count
    # the next evening, on a store of Monday
    e2 = tl3.env(tmp_path / "x", now=T("2026-12-07", 20, 0), asof=dt.date(2026, 12, 7))
    (Path(e2["ledger"]) / "ranks").mkdir()
    (Path(e2["ledger"]) / "ranks" / f"{FRI}.json").write_text(json.dumps(kept))
    mon = go(e2, "2026-12-07", 20, "evening")
    assert mon["doc"]["weekly_ranks"] == {"date": FRI, "sale_day": "2026-12-07", "ranks": kept["ranks"], "no_rank": kept["no_rank"]}
    assert "ranks/2026-12-07.json" not in mon["side_files"]                               # a daily evening run still stores none
    assert not any(a["rule"] in ("D22a", "D22f") for a in mon["doc"]["actions"])          # the paper portfolio sells once, at the check
    errors, _ = run_daily.publish_gate(copy.deepcopy(mon["doc"]))
    assert errors == []


def test_p12_2_the_text_says_the_rank_sells_were_missed_only_when_they_were():
    rows = [{"data_asof": "2026-12-17", "mode": "evening"}, {"data_asof": "2026-12-18", "mode": "weekly"}, {"data_asof": "2026-12-21", "mode": "evening"}]
    for args in (("2026-12-21", "2026-12-22", rows), ("2026-12-17", "2026-12-21", None)):
        for ranks_date, said in ((None, True), ("2026-12-11", True), ("2026-12-18", False)):
            t = tl.weekly_check_text(*args, ranks_date)
            assert "The weekly check of 2026-12-18 was missed" in t and (tl.RANK_SELLS_MISSED in t) is said, (args, ranks_date)


@pytest.mark.parametrize("change", [
    {"date": THU}, {"date": "2026-12-11"}, {"date": None}, {"sale_day": FRI}, {"ranks": {"AAA": 0}}, {"ranks": {"AAA": 2, "BBB": 2}},
    {"ranks": {"AAA": 1.5}}, {"no_rank": ["AAA"], "ranks": {"AAA": 2}}, {"no_rank": ["AAA", "AAA"]}])
def test_p12_2_a_wrong_block_is_refused_and_costs_only_itself(change):
    doc = {"generated_at_ist": "2026-12-08T20:00:00+05:30", "weekly_ranks": {"date": FRI, "sale_day": "2026-12-07", "ranks": {"AAA": 45}, "no_rank": []}}
    assert vlj._check_weekly_ranks(doc) == []
    doc["weekly_ranks"].update(change)
    errs = vlj._check_weekly_ranks(doc)
    assert errs and all(run_daily.display_field_of(x) == "weekly_ranks" for x in errs)


def test_p12_2_not_on_the_weekly_check_itself():
    doc = {"generated_at_ist": "2026-12-08T20:00:00+05:30", "weekly_ranks": {"date": FRI, "sale_day": "2026-12-07", "ranks": {}, "no_rank": []},
           "pipeline_status": {"sources": {"engine_mode": {"weekly_check": True}}}}
    assert vlj._check_weekly_ranks(doc)
