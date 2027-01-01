"""Last Audit 1, Part 12 (fixed 2 Jan 2027, register D267): a red flag before the open cancels a waiting paper BUY (LA12-5), and a lost branch
paper-ledger is never taken for a first day (LA12-8). The website half (LA12-1, LA12-4, LA12-6, LA12-7) is tested in
website/tests/test_wealth_core.mjs and in the browser check. LA12-2, LA12-3 and LA12-9 were fixed with Part 02. SYNTHETIC data, no network."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402
import run_daily  # noqa: E402
import test_audit_b3_ledger as tl3  # noqa: E402
import test_b3_health_report as hb  # noqa: E402
from decision import ledger as led, rules  # noqa: E402
from test_audit_1_step_5 import copy_step, data_branches, git  # noqa: E402,F401

T = tl3.T
FRI, MON = "2026-12-04", "2026-12-07"
FLAGGED, CLEAN = "SYN099", "SYN001"                                     # SYN099: a SEBI order of the synthetic official feed


# ---------------- LA12-5: a flag known before the open cancels the waiting BUY ----------------
def waiting(tmp, *symbols, execute=MON):
    """The synthetic book on Friday's close with a BUY of the weekly check waiting for Monday's open."""
    e = tl3.env(tmp, now=T(FRI, 20, 0), asof=dt.date.fromisoformat(FRI))
    led.Ledger(Path(e["ledger"]), allow_synthetic=True).append([{
        "event": "ORDER", "order_id": led.order_id(FRI, "BUY", s), "symbol": s, "side": "BUY", "rule": "D21", "reason": "x", "rank": 1, "sector": None,
        "signal_date": FRI, "execute_date": execute, "value_inr": 50_000.0, "synthetic": True} for s in symbols])
    (Path(e["ledger"]) / led.ANCHOR).unlink(missing_ok=True)
    return e


def cancels(r):
    return {x["symbol"]: x["reason"] for x in r["ledger_events"] if x["event"] == "CANCEL"}


def test_a_flag_known_before_the_open_cancels_the_waiting_buy(tmp_path):
    e = waiting(tmp_path, FLAGGED, CLEAN)
    r = tl3.run(e, now=T(MON, 8, 40), mode="morning", persist=True, model=tl3.ON)
    assert any(f["symbol"] == FLAGGED for f in r["doc"]["red_flags"])
    assert set(cancels(r)) == {FLAGGED} and "red flag" in cancels(r)[FLAGGED] and "D20" in cancels(r)[FLAGGED]
    note = r["doc"]["actions_valid_from"]["paper_orders_note"]
    assert f"Cancelled before the open: BUY {FLAGGED}" in note and len(note) <= 300
    assert run_daily.publish_gate(r["doc"])[0] == []
    tl3.persist(e, r)
    again = tl3.run(e, now=T(MON, 8, 50), mode="morning", persist=True, model=tl3.ON)
    assert cancels(again) == {}                                          # once
    left = {o["symbol"] for o in led.replay(led.Ledger(Path(e["ledger"]), allow_synthetic=True).events, 1e6)["pending"]}
    assert CLEAN in left and FLAGGED not in left


@pytest.mark.parametrize("now, mode, persist", [
    (T(MON, 9, 15), "morning", True),                                    # the open has passed: nothing is taken back with what came later
    (T(MON, 8, 40), "morning", False),
    (T(FRI, 21, 0), "evening", True)])                                   # the morning run of the day decides, it knows the night's news too
def test_it_is_cancelled_only_by_the_morning_run_before_the_open(tmp_path, now, mode, persist):
    assert cancels(tl3.run(waiting(tmp_path, FLAGGED), now=now, mode=mode, persist=persist, model=tl3.ON)) == {}


def test_the_rule_on_suspected_flags_the_pause_and_other_orders():
    buy = {"event": "ORDER", "order_id": "b", "symbol": "AAA", "side": "BUY", "execute_date": MON}
    sell = {**buy, "order_id": "s", "side": "SELL"}
    ask = lambda flags, paused=False, at=T(MON, 8, 40), orders=(buy, sell): [(x["order_id"], x["reason"]) for x in rules.cancel_blocked_buys(list(orders), flags, paused, at)]  # noqa: E731
    for level in ("SUSPECTED", "CONFIRMED"):
        (oid, why), = ask({"AAA": [{"type": "pledge_increase", "level": level}]})
        assert oid == "b" and level in why and "pledge_increase" in why
    assert ask({}) == [] and ask({"AAA": []}) == [] and ask({"BBB": [{"type": "x", "level": "CONFIRMED"}]}) == []
    (oid, why), = ask({}, paused=True)                                   # the kill switch (D26): no buy; a sale that waits is not touched
    assert oid == "b" and "paused" in why
    assert ask({}, paused=True, at=T(MON, 9, 15)) == []


# ---------------- LA12-8: a lost book is not a first day ----------------
def lose(tmp, branch):
    git(tmp / "gh.git", "update-ref", "-d", f"refs/heads/{branch}")


def test_no_branch_paper_ledger_but_ledger_tags_is_red(data_branches):
    for day in ("2026-12-31", "2027-01-01"):
        git(data_branches / "gh.git", "tag", f"ledger-{day}", "refs/heads/paper-ledger")
    lose(data_branches, "paper-ledger")
    r = copy_step(data_branches, "none", 0)
    assert r.returncode == 1 and "::error::branch paper-ledger is gone" in r.stdout and "ledger-2027-01-01" in r.stdout
    assert "new (first run)" not in r.stdout


def test_a_real_first_day_still_starts_and_an_unread_tag_list_does_not(data_branches, tmp_path):
    lose(data_branches, "paper-ledger")
    r = copy_step(data_branches, "none", 0)
    assert r.returncode == 0 and "paper-ledger: new (first run)" in r.stdout


def test_a_tag_list_that_does_not_come_stops_the_run(data_branches):
    lose(data_branches, "paper-ledger")
    real = copy_step.__globals__["shutil"].which("git")
    (data_branches / "first").mkdir()
    (data_branches / "first/git").write_text(f'#!/bin/bash\n[[ " $* " == *" --tags "* ]] && exit 128\nexec {real} "$@"\n')
    (data_branches / "first/git").chmod(0o755)
    import os
    old = os.environ["PATH"]
    os.environ["PATH"] = f"{data_branches}/first:{old}"
    try:
        r = copy_step(data_branches, "none", 0)
    finally:
        os.environ["PATH"] = old
    assert r.returncode == 1 and "new (first run)" not in r.stdout


def test_the_list_says_that_the_ranks_of_the_weekly_check_are_not_there(tmp_path):
    e = tl3.env(tmp_path, now=T("2026-12-08", 8, 40), asof=dt.date(2026, 12, 7))
    doc = tl3.run(e, now=T("2026-12-08", 8, 40), mode="morning", model=tl3.ON)["doc"]
    assert doc["pipeline_status"]["sources"]["weekly_ranks"]["status"] == "disabled"
    note, = [n for n in doc["freshness"]["notes"] if n["code"] == "WEEKLY_RANKS_MISSING"]
    assert "weekly check" in note["text"] and "/" not in note["text"]    # in view on Today, not among the notes for the builder
    assert run_daily.publish_gate(doc)[0] == []


def test_no_such_note_on_the_weekly_check_itself(tmp_path):
    doc = tl3.run(tl3.env(tmp_path, now=T(MON, 8, 40), asof=H.ASOF), now=T(MON, 8, 40), mode="morning", model=tl3.ON)["doc"]
    assert not [n for n in doc["freshness"]["notes"] if n["code"] == "WEEKLY_RANKS_MISSING"]


@pytest.mark.parametrize("status, bad", [("disabled", True), ("failed", True), ("ok", False), (None, False)])
def test_the_health_check_names_it(status, bad):
    d = hb.latest()
    if status:
        d["pipeline_status"]["sources"]["weekly_ranks"] = {"status": status, "error": "no ranks of a weekly check are stored yet"}
    rec = hb.build(hb.at(11, 11, 30), latest=d)
    assert (("OPERATIONAL", "weekly_ranks") in hb.classes(rec)) == bad
    assert not bad or any("weekly check" in p["text"] and "paper-ledger" in p["text"] for p in rec["problems"])
