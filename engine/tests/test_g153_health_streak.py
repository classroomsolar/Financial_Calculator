"""G153 health part (AR-A10, D139 (2), plan/Future_development.md G153): the health record turns AMBER when latest.json
carries any AMBER or RED `algo.streak_alarms` row (a strategy's live paper losing streak above the backtest's p95 /
worst), naming the strategy, its streak, p95 and worst. Watch only: never a problem (never red, never a hold), never
a strategy status change. A missing block (no sub-ledger written yet - today's state) = NOT_APPLICABLE."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from ops import health_report as H

IST = H.IST
NOW = dt.datetime(2026, 12, 21, 11, 46, tzinfo=IST)
REPO = Path(__file__).resolve().parents[2]


def alarm(sid, level, cur, p95, mx):
    return {"code": "STRATEGY_STREAK", "level": level, "strategy": sid, "current_losing_streak": cur,
            "backtest_p95_losing_streak": p95, "backtest_max_losing_streak": mx, "text": "x",
            "effect": "watch only: never changes the strategy's status"}


def sub(sid, status="OK", level="OK"):
    return {"strategy": sid, "status": status, "streak_level": level}


def latest_with(alarms, subs=None, status="ok"):
    return {"algo": {"status": "OK", "subledgers": subs if subs is not None else [sub("a"), sub("b")],
                     "subledgers_status": {"status": status, "error": None if status == "ok" else "boom"},
                     "streak_alarms": alarms}}


def test_amber_and_red_alarms_turn_the_check_amber_and_name_the_numbers():
    doc = latest_with([alarm("rsi2_pullback", "AMBER", 7, 6, 9), alarm("ma_cross_20_50", "RED", 12, 8, 11)],
                      [sub("rsi2_pullback", level="AMBER"), sub("ma_cross_20_50", level="RED")])
    chk, notes = H.streak_check(doc)
    assert chk["state"] == "AMBER"
    assert chk["alarms"] == [
        {"strategy": "rsi2_pullback", "level": "AMBER", "current_losing_streak": 7,
         "backtest_p95_losing_streak": 6, "backtest_max_losing_streak": 9},
        {"strategy": "ma_cross_20_50", "level": "RED", "current_losing_streak": 12,
         "backtest_p95_losing_streak": 8, "backtest_max_losing_streak": 11}]
    assert len(notes) == 2
    n = notes[0]
    assert "rsi2_pullback" in n and "AMBER" in n and "7 losing paper trades in a row" in n
    assert "p95 6" in n and "worst 9" in n and "watch only" in n and "G153" in n
    assert "status is unchanged" in n and "no hold" in n
    assert "ma_cross_20_50" in notes[1] and "RED" in notes[1] and "worst 11" in notes[1]


def test_no_alarm_with_a_started_subledger_is_ok():
    chk, notes = H.streak_check(latest_with([]))
    assert chk["state"] == "OK" and chk["alarms"] == [] and notes == []


def test_missing_block_is_not_applicable():
    """Today's real latest.json: the algo section has no streak_alarms block (no sub-ledger written yet)."""
    for doc in ({}, None, [], {"algo": None}, {"algo": {"status": "OK"}}, {"algo": {"streak_alarms": "x"}}):
        chk, notes = H.streak_check(doc)
        assert chk["state"] == "NOT_APPLICABLE" and notes == [], doc
    # block present but no sub-ledger started yet (every row NOT_STARTED, or none)
    for subs in ([], [sub("a", status="NOT_STARTED", level=None)]):
        chk, notes = H.streak_check(latest_with([], subs))
        assert chk["state"] == "NOT_APPLICABLE" and notes == []


def test_real_latest_json_on_main_is_not_applicable():
    doc = json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))
    if "streak_alarms" not in (doc.get("algo") or {}):
        assert H.streak_check(doc)[0]["state"] == "NOT_APPLICABLE"


def test_failed_subledgers_are_not_called_ok():
    chk, notes = H.streak_check(latest_with([], status="failed"))
    assert chk["state"] == "NOT_CHECKED" and "boom" in chk["reason"]
    assert len(notes) == 1 and "not checked" in notes[0]


def test_ok_level_rows_and_foreign_codes_are_ignored():
    doc = latest_with([alarm("a", "OK", 1, 3, 5), dict(alarm("b", "AMBER", 9, 3, 5), code="OTHER"), "junk"])
    chk, notes = H.streak_check(doc)
    assert chk["state"] == "OK" and notes == []


def test_build_carries_the_check_as_a_note_never_a_problem_and_changes_no_status():
    import frozen_config as frozen
    from ops import schedule_guard as g
    h = frozen.holidays()
    exp, _ = g.expected_session_info(NOW, None, "", h)
    doc = latest_with([alarm("rsi2_pullback", "RED", 12, 8, 11)], [sub("rsi2_pullback", level="RED")])
    before = json.dumps(doc, sort_keys=True)
    rec = H.build(NOW, expected=exp, holidays=set(h["dates"]), logs=[], runs=[], manifest=None, md_subject=None,
                  latest=doc, run_status={}, tags=set(), reader_switch={"last_expected_day": dt.date(2027, 1, 5),
                                                                         "claude_free": False},
                  list_years=h["years"])
    assert rec["checks"]["strategy_streaks"]["state"] == "AMBER"
    assert any("rsi2_pullback" in n and "G153" in n for n in rec["notes"])
    assert not any(p["check"] == "strategy_streaks" for p in rec["problems"])     # never red, never a hold
    assert json.dumps(doc, sort_keys=True) == before                              # nothing in latest.json changed
    rec2 = H.build(NOW, expected=exp, holidays=set(h["dates"]), logs=[], runs=[], manifest=None, md_subject=None,
                   latest={}, run_status={}, tags=set(), reader_switch={"last_expected_day": dt.date(2027, 1, 5),
                                                                        "claude_free": False},
                   list_years=h["years"])
    assert rec2["checks"]["strategy_streaks"]["state"] == "NOT_APPLICABLE"
    assert rec["ok"] == rec2["ok"] and rec["operational"] == rec2["operational"]


def test_summary_lists_the_alarm_rows_compactly():
    doc = latest_with([alarm("rsi2_pullback", "AMBER", 7, 6, 9)], [sub("rsi2_pullback", level="AMBER")])
    chk, notes = H.streak_check(doc)
    rec = {"ok": True, "operational": 0, "dev_gaps": 0, "expected_session": "2026-12-18", "checked_ist": "x",
           "checks": {"strategy_streaks": chk}, "problems": [], "notes": notes}
    line = [x for x in H.summary(rec) if x.startswith("  strategy_streaks")][0]
    assert "state=AMBER" in line and "rsi2_pullback=AMBER 7 (p95 6, worst 9)" in line
