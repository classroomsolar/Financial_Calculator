"""The price check after the open (audit 1, P2-6; D244): a list from before 09:15 IST gets its live prices at `open_check` of
day_times.json, by the rule of the morning run; nothing else of it changes. SYNTHETIC lists and quotes, no network."""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
from types import SimpleNamespace as NS

import pytest
import yaml

import decision_helpers as H
import run_daily
import validate_latest_json as V
from decision import case_against, live_quotes
from decision import todays_list as tl
from ops import day_times, open_check as oc, schedule_guard as g

EARLY = dt.datetime(2026, 12, 7, 8, 40, tzinfo=H.IST)            # Monday, a weekly-check morning list from before the open
OPEN = dt.datetime(2026, 12, 7, 9, 20, 30, tzinfo=H.IST)
WF = (H.ENGINE.parent / ".github" / "workflows" / "open_check.yml").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def early(tmp_path_factory):
    doc = H.run(H.env(tmp_path_factory.mktemp("open"), now=EARLY), now=EARLY, mode="morning")["doc"]
    run_daily.check_prices(doc, EARLY.isoformat(timespec="seconds"))       # as the morning run does it
    doc.pop("synthetic", None)
    assert doc["todays_list"]["valid_reason"] == "PRE_OPEN" and len(doc["todays_list"]["buy"]) >= 3
    return doc


def close_of(doc):
    """Every Buy and Watch row with its close, and every SELL / TRIM of the list (100 when the list has no close of it)."""
    sells = {a["symbol"]: 100.0 for a in doc["actions"] if a["action"] in ("SELL", "TRIM")}
    return sells | {r["symbol"]: r["close"] for r in doc["todays_list"]["buy"] + doc["todays_list"]["watch"]}


def quotes(doc, moves=None, ts="2026-12-07 09:19:40"):
    return {s: {"ltp": round(c * (1 + (moves or {}).get(s, 0.4) / 100), 2), "prev_close_quote": c, "quote_ts": ts,
                "upper_band": None, "series": "EQ", "error": None, "tool": "cm_get_equity_stocks"}
            for s, c in close_of(doc).items()}


def source(monkeypatch, q):
    monkeypatch.setattr(live_quotes, "fetch_bulk", lambda syms, cfg: {"quotes": {s: q[s] for s in syms if s in q}, "missing": {},
                                                                      "calls": 1, "error": None})
    monkeypatch.setattr(live_quotes, "fetch", lambda syms, cfg: {})


def test_the_morning_run_leaves_the_prices_open(early):
    assert early["todays_list"]["live_guard"]["status"] == "NOT_APPLICABLE" and early["live_prices"]["prices"] == {}
    assert oc.needed(early, EARLY)[0] and oc.needed(early, OPEN)[0]
    assert oc.wait_seconds(EARLY) == 40 * 60 and oc.wait_seconds(OPEN) == 0


def test_a_buy_that_moved_too_far_goes_under_watch_and_nothing_else_changes(early, monkeypatch):
    up, down = [r["symbol"] for r in early["todays_list"]["buy"][:2]]
    source(monkeypatch, quotes(early, {up: 4.0, down: -6.0}))
    new = oc.check(early, lambda: OPEN)
    t, old = new["todays_list"], early["todays_list"]
    moved = {r["symbol"] for r in t["watch"] if r["blocked_by"] == [tl.PRICE_MOVED_CODE]}
    assert moved == {up, down} and t["live_guard"]["status"] == "CHECKED"
    assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in old["buy"] if r["symbol"] not in moved]
    assert t["valid_reason"] == "PRE_OPEN" and t["published_ist"] == old["published_ist"] and t["list_hash"] != old["list_hash"]
    assert new["live_prices"]["prices"][up]["ltp"] and new["generated_at_ist"] == early["generated_at_ist"]
    same = [k for k in early if k not in ("todays_list", "live_prices", "pipeline_status")]
    assert all(new[k] == early[k] for k in same)
    assert not [e for e in V.validate({**new, "synthetic": True}, require_version="2.1")]
    assert not oc.needed(new, OPEN)[0]                              # done once
    assert early["todays_list"]["live_guard"]["status"] == "NOT_APPLICABLE"      # the old document is not touched


def test_no_price_is_asked_again_and_then_said(early, monkeypatch):
    calls, naps = [], []
    monkeypatch.setattr(live_quotes, "fetch_bulk", lambda syms, cfg: calls.append(1) or {"quotes": {}, "missing": {}, "calls": 1,
                                                                                         "error": "not reachable"})
    monkeypatch.setattr(live_quotes, "fetch", lambda syms, cfg: {s: {"error": "down"} for s in syms})
    new = oc.check(early, lambda: OPEN, sleep=naps.append)
    assert len(calls) == oc.TRIES and naps == [oc.PAUSE_S] * (oc.TRIES - 1)
    assert new["todays_list"]["live_guard"]["status"] == "NOT_CHECKED"
    assert [r["symbol"] for r in new["todays_list"]["buy"]] == [r["symbol"] for r in early["todays_list"]["buy"]]
    assert not V.validate({**new, "synthetic": True}, require_version="2.1")


def test_the_validator_refuses_live_prices_from_before_the_open_or_another_day(early, monkeypatch):
    source(monkeypatch, quotes(early))
    good = oc.check(early, lambda: OPEN)
    for when in ("2026-12-07T09:10:00+05:30", "2026-12-07T15:31:00+05:30", "2026-12-08T09:20:00+05:30"):
        assert not tl.prices_checkable(good["todays_list"], when)
        bad = copy.deepcopy({**good, "synthetic": True})
        bad["todays_list"]["live_guard"]["checked_ist"] = bad["live_prices"]["checked_ist"] = when
        errors = V.validate(bad, require_version="2.1")
        assert any("live_guard: live quotes on a list published PRE_OPEN" in e for e in errors), when
        assert any(e.startswith("FAIL live_prices: live prices on a morning list") for e in errors), when


@pytest.mark.parametrize("change, now, why", [
    ({"built_by_mode": "evening"}, OPEN, "not this morning's"), ({"valid_from": "2026-12-08"}, OPEN, "not this morning's"),
    ({}, OPEN.replace(hour=15, minute=31), "closed")])
def test_other_lists_are_left_alone(early, change, now, why):
    doc = {**early, "todays_list": {**early["todays_list"], **change}}
    todo, reason = oc.needed(doc, now)
    assert not todo and why in reason
    assert not oc.needed({**early, "sample": True}, OPEN)[0] and not oc.needed({}, OPEN)[0]


def test_the_command_writes_only_a_good_list(early, tmp_path, monkeypatch, capsys):
    f = tmp_path / "latest.json"
    f.write_text(json.dumps(early))
    before = f.read_bytes()
    source(monkeypatch, quotes(early))
    assert oc.main(["wait", "--file", str(f), "--now", EARLY.isoformat()]) == 0
    assert capsys.readouterr().out.startswith("todo=true\nseconds=2400\n")
    assert oc.main(["run", "--file", str(f), "--now", EARLY.isoformat()]) == 1 and f.read_bytes() == before      # too early
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: (["FAIL x"], []))
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat(), "--store", str(tmp_path / "no")]) == 1
    assert f.read_bytes() == before
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: ([], []))
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat(), "--store", str(tmp_path / "no")]) == 0
    assert "changed=true" in capsys.readouterr().out
    assert json.loads(f.read_text())["todays_list"]["live_guard"]["status"] == "CHECKED"
    assert oc.main(["run", "--file", str(f), "--now", OPEN.isoformat()]) == 0
    assert "changed=false" in capsys.readouterr().out


def test_the_job_starts_from_every_morning_run_and_only_on_the_newest_main():
    assert "workflows: [daily-run]" in WF and "'mode morning'" in WF and "refs/heads/main" in WF
    assert "git fetch -q origin main && git checkout -q --detach FETCH_HEAD" in WF and "--force" not in WF and "push -f" not in WF
    assert re.search(r"cancel-in-progress: true", WF) and "website/data/latest\\.json$" in WF
    longest = (day_times.T["open_check"].hour * 60 + day_times.T["open_check"].minute) - (
        g.READER_RUN_FROM.hour * 60 + g.READER_RUN_FROM.minute)
    assert longest + 15 <= int(re.search(r"timeout-minutes: (\d+)", WF).group(1))
    for name in ("early", "old"):
        assert dt.time(9, 15) < day_times.load(name=name)["open_check"] < dt.time(9, 30)


# ---------------- audit 1, P12-5: a list from before the open on an older close ----------------
STALE, STALE_OPEN = EARLY + dt.timedelta(days=1), OPEN + dt.timedelta(days=1)      # Tuesday 08:40, the close of Monday did not come


def test_a_list_on_an_older_close_gets_its_prices_too(tmp_path, monkeypatch):
    doc = H.run(H.env(tmp_path, now=EARLY), now=STALE, mode="morning")["doc"]
    run_daily.check_prices(doc, STALE.isoformat(timespec="seconds"))
    doc.pop("synthetic", None)
    t = doc["todays_list"]
    assert (t["valid_reason"], t["valid_from"], t["buy"]) == ("AFTER_CLOSE", "2026-12-08", []) and doc["live_prices"]["prices"] == {}
    assert oc.needed(doc, STALE_OPEN) == (True, "a list without live prices")
    syms = [w["symbol"] for w in doc["watchlist"]]
    source(monkeypatch, {s: {"ltp": 90.0, "prev_close_quote": 100.0, "quote_ts": "2026-12-08 09:19:40", "upper_band": None,
                             "series": "EQ", "error": None, "tool": "cm_get_equity_stocks"} for s in syms})
    new = oc.check(doc, lambda: STALE_OPEN)
    assert new["live_prices"]["status"] == "CHECKED" and set(new["live_prices"]["prices"]) >= set(syms)
    assert new["todays_list"]["buy"] == [] and new["todays_list"]["watch"] == t["watch"] and new["actions"] == doc["actions"]
    assert not V.validate({**new, "synthetic": True}, require_version="2.1") and not oc.needed(new, STALE_OPEN)[0]


@pytest.mark.parametrize("made, day, before", [
    ("2026-12-08T08:40:00+05:30", "2026-12-08", True), ("2026-12-08T03:44:59+00:00", "2026-12-08", True),
    ("2026-12-07T19:20:00+05:30", "2026-12-08", True), ("2026-12-08T09:15:00+05:30", "2026-12-08", False),
    ("2026-12-08T08:40:00", "2026-12-08", False), (None, "2026-12-08", False), ("2026-12-08T08:40:00+05:30", None, False)])
def test_before_the_open_is_a_question_of_the_time(made, day, before):
    assert tl.made_before_session({"published_ist": made, "valid_from": day}) is before


# ---------------- audit 1, P8-8: which starts may end the waiting check ----------------
def _value(expression: str, github: NS):
    """The part of GitHub's expression language this file uses, worked out in Python."""
    e = re.sub(r"\s+", " ", expression.strip().removeprefix("${{").removesuffix("}}"))
    e = e.replace("&&", " and ").replace("||", " or ").replace("format('open-check-{0}', github.run_id)", "'open-check-{0}'.format(github.run_id)")
    return eval(e, {"__builtins__": {}}, {"github": github, "contains": lambda a, b: b.lower() in (a or "").lower()})   # noqa: S307


def _start(event, conclusion="success", branch="main", title="daily-run mode morning trigger reader attempt 1"):
    run = NS(conclusion=conclusion, head_branch=branch, display_title=title)
    return NS(event_name=event, run_id=77, event=NS(workflow_run=run if event == "workflow_run" else None))


@pytest.mark.parametrize("start, works", [
    (_start("workflow_run"), True), (_start("schedule"), True), (_start("workflow_dispatch"), True),
    (_start("workflow_run", "failure"), False), (_start("workflow_run", "cancelled"), False), (_start("workflow_run", "timed_out"), False),
    (_start("workflow_run", title="daily-run mode evening trigger timer attempt 1"), False), (_start("workflow_run", branch="all-companies"), False)])
def test_only_a_start_with_work_to_do_ends_the_waiting_one(start, works):
    doc = yaml.safe_load(WF)
    assert doc["concurrency"]["cancel-in-progress"] is True and "concurrency" not in doc["jobs"]["check"]
    assert bool(_value(doc["jobs"]["check"]["if"], start)) is works
    assert _value(doc["concurrency"]["group"], start) == ("open-check" if works else "open-check-77")


# ---------------- last audit 1, LA02-1 and LA02-2: done when every row of the list has its price ----------------
def at(hh, mm):
    return lambda: OPEN.replace(hour=hh, minute=mm, second=30)


def ts(hh, mm):
    return f"2026-12-07 {hh:02d}:{mm:02d}:00"


def only(q, syms):
    return {s: x for s, x in q.items() if s in syms}


def buys(doc):
    return [r["symbol"] for r in doc["todays_list"]["buy"]]


def good(doc):
    errors = V.validate({**doc, "synthetic": True}, require_version="2.1")
    print("\n".join(errors))
    return not errors


def quiet(_):
    return None


def test_a_buy_without_a_price_is_asked_again(early, monkeypatch):
    other = next(r["symbol"] for r in early["todays_list"]["watch"])
    source(monkeypatch, only(quotes(early), {other}))               # one price of all, and not one of a Buy
    new = oc.check(early, lambda: OPEN, sleep=quiet)
    assert new["live_prices"]["status"] == "PARTIAL" and new["todays_list"]["live_guard"]["status"] == "NOT_CHECKED"
    todo, why = oc.needed(new, at(9, 26)())
    assert todo and buys(new)[0] in why and good(new)


def test_a_sell_without_a_price_is_asked_again(early, monkeypatch):
    sells = {a["symbol"] for a in early["actions"] if a["action"] in ("SELL", "TRIM")}
    assert sells
    q = quotes(early)
    source(monkeypatch, {s: x for s, x in q.items() if s not in sells})
    new = oc.check(early, lambda: OPEN, sleep=quiet)
    assert new["todays_list"]["live_guard"]["status"] == "CHECKED" and oc.unpriced(new) and set(oc.unpriced(new)) <= sells
    source(monkeypatch, q)
    assert not oc.needed(oc.check(new, at(9, 25), sleep=quiet), at(9, 26)())[0]


def test_what_came_stays_and_the_rest_is_asked_for(early, monkeypatch):
    a, b, c = buys(early)[:3]
    source(monkeypatch, only(quotes(early, {a: 4.0}), {a, b}))
    one = oc.check(early, lambda: OPEN, sleep=quiet)
    assert a not in buys(one) and oc.news_in(one, early) and good(one)
    source(monkeypatch, {})                                         # NSE is silent: nothing is lost, and no newer list is written
    two = oc.check(one, at(9, 41), sleep=quiet)
    assert buys(two) == buys(one) and not oc.news_in(two, one) and good(two)
    rec = two["todays_list"]["live_guard"]["quotes"]
    assert rec[a]["state"] == "FAIL" and rec[a]["checked_ist"].startswith("2026-12-07T09:20") and rec[c]["state"] == "NOT_CHECKED"
    assert two["live_prices"]["prices"][b]["checked_ist"].startswith("2026-12-07T09:20")
    source(monkeypatch, quotes(early, {a: 1.0, c: -6.0}, ts=ts(9, 45)))         # a newer price speaks for every row, also for the one taken away
    three = oc.check(two, at(9, 46), sleep=quiet)
    assert a in buys(three) and c not in buys(three) and not oc.needed(three, at(9, 47)())[0] and good(three)
    assert not any("checked_ist" in q for q in three["todays_list"]["live_guard"]["quotes"].values())


def test_the_list_before_the_check_comes_back_exactly(early, monkeypatch):
    a, b = buys(early)[:2]
    source(monkeypatch, quotes(early, {a: 4.0, b: -7.0}))
    new = oc.check(early, lambda: OPEN)
    was = {k: v for k, v in early["todays_list"].items() if k != "live_guard"}
    assert tl.undo_live_guard(new)["todays_list"] == was and len(buys(new)) == len(buys(early)) - 2


@pytest.fixture(scope="module")
def late(early, tmp_path_factory):
    """The last list of that morning, finished at 09:28, as the run leaves it before it asks for its own prices."""
    now = EARLY.replace(hour=9, minute=28)
    doc = H.run(H.env(tmp_path_factory.mktemp("late"), now=now), now=now, mode="morning")["doc"]
    doc.pop("synthetic", None)
    assert doc["todays_list"]["valid_reason"] == "MARKET_HOURS" and buys(doc) == buys(early)
    return doc


def own_prices(late, earlier=None, when="09:28:10"):
    doc = copy.deepcopy(late)
    run_daily.check_prices(doc, f"2026-12-07T{when}+05:30", earlier=earlier)
    return doc


def test_a_list_made_after_the_open_without_prices_is_asked_again(late, monkeypatch):
    source(monkeypatch, {})
    doc = own_prices(late)
    assert doc["todays_list"]["live_guard"]["status"] == "NOT_CHECKED" and good(doc)
    for now in (at(9, 30), at(9, 40), at(9, 59)):
        assert oc.needed(doc, now())[0]
    source(monkeypatch, quotes(late, ts=ts(9, 27)))
    assert not oc.needed(own_prices(late), at(9, 30)())[0]          # with its own prices there is nothing to do


def test_a_buy_that_was_taken_away_does_not_come_back_with_the_next_list(early, late, monkeypatch):
    a = buys(early)[0]
    source(monkeypatch, quotes(early, {a: 8.0}))
    first = oc.check(early, lambda: OPEN)
    source(monkeypatch, {})
    second = own_prices(late, first)
    assert a not in buys(second) and buys(second) == buys(first) and good(second)
    for change in ({"signal_close": "2026-12-03"}, {"valid_from": "2026-12-04"}, {"built_by_mode": "evening"}):        # no other list may speak for it
        assert a in buys(own_prices(late, {**first, "todays_list": {**first["todays_list"], **change}}))
    source(monkeypatch, quotes(late, {a: 2.0}, ts=ts(9, 27)))
    assert a in buys(own_prices(late, first))                       # a newer price says otherwise


@pytest.mark.parametrize("when", ["2026-12-07T09:25:00+05:30", "2026-12-07T09:10:00+05:30", "2026-12-04T09:20:00+05:30", "x", None])
def test_the_validator_refuses_a_kept_price_of_no_earlier_check(early, monkeypatch, when):
    source(monkeypatch, quotes(early))
    doc = oc.check(early, lambda: OPEN)
    a = buys(doc)[0]
    doc["todays_list"]["live_guard"]["quotes"][a]["checked_ist"] = when
    doc["live_prices"]["prices"][a]["checked_ist"] = when
    bad = V.validate({**doc, "synthetic": True}, require_version="2.1")
    assert len([e for e in bad if "earlier check of the same morning" in e or "contract" in e]) >= 2


def test_the_command_publishes_what_came_and_goes_on(early, tmp_path, monkeypatch, capsys):
    f = tmp_path / "latest.json"
    f.write_text(json.dumps(early))
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: ([], []))
    monkeypatch.setattr(oc, "PAUSE_S", 0)

    def run(now):
        assert oc.main(["run", "--file", str(f), "--now", now().isoformat(), "--store", str(tmp_path / "no")]) == 0
        out = capsys.readouterr().out
        return ("again=true" in out.splitlines(), "changed=true" in out.splitlines())
    source(monkeypatch, {})
    assert run(at(9, 20)) == (True, False)
    source(monkeypatch, only(quotes(early), set(buys(early)[:2])))
    assert run(at(9, 25)) == (True, True) and len(oc.unpriced(json.loads(f.read_text()))) >= 1
    source(monkeypatch, {})
    assert run(at(9, 30)) == (True, False)
    assert run(at(10, 0)) == (False, True)                          # the time is over: the rows say so
    source(monkeypatch, quotes(early, ts=ts(10, 4)))
    assert run(at(10, 5)) == (False, True) and oc.unpriced(json.loads(f.read_text())) == []
    assert run(at(10, 6)) == (False, False)


def test_the_workflow_publishes_and_then_asks_again():
    step = WF[WF.index("- name: Take the prices and publish"):]
    assert step.index("changed=true") < step.index("git push -q origin HEAD:main") < step.index("again=true") < step.index("sleep \"$(sed")


# ---------------- last audit 1, LA02-6 ----------------
def test_the_crowded_sector_is_counted_again_after_the_check(early, monkeypatch):
    doc = copy.deepcopy(early)
    rows = doc["todays_list"]["buy"][:4]
    for r in doc["todays_list"]["buy"]:
        r["sector"] = "Own " + r["symbol"]
    for r in rows:
        r["sector"] = "Healthcare"
    case_against.recount_sectors(doc["todays_list"]["buy"], doc["todays_list"]["buy"], doc)

    def crowd(d):
        return {r["symbol"]: [x["number"] for x in r["case_against"] if x["code"] == "SECTOR_CROWDED"] for r in d["todays_list"]["buy"] if r["sector"] == "Healthcare"}
    names = [r["symbol"] for r in rows]
    assert crowd(doc) == {s: [4] for s in names}
    source(monkeypatch, quotes(doc, {names[0]: 8.0}))
    three = oc.check(doc, lambda: OPEN)
    assert crowd(three) == {s: [3] for s in names[1:]}
    source(monkeypatch, quotes(doc, {names[0]: 8.0, names[1]: 8.0}))
    two = oc.check(doc, lambda: OPEN)
    assert crowd(two) == {s: [] for s in names[2:]} and all(r["case_against"] for r in two["todays_list"]["buy"])
    for d in (three, two):
        assert not [e for e in V.validate({**d, "synthetic": True}, require_version="2.1") if "case_against" in e]
