"""Audit B, batch F2 "ops" (12 Dec 2026): each finding's planted case is a test here.

AUD-B-04  a "Re-run failed jobs" of an evening run inside NSE market hours keeps the gate's publish_latest=true; the
          commit step now asks the market-hours rule again with the commit's own clock and fails closed.
AUD-B-05  in a year the VERIFIED holiday list does not cover, an unlisted holiday looked like a session (false red,
          market-data re-runs); the NSE MCP's evidence in the store manifest now decides, and a missing morning on
          such a day is UNCONFIRMED_SESSION (a note).
AUD-B-07  a weekly slot delivered on a weekday ran and published in market hours; the weekly slot now belongs to its
          own weekend (Saturday 00:00 to Monday 09:00 IST) and the market-hours rule covers weekly runs.
AUD-B-03  the outside timer now also starts the health check (healthCheck, Mon-Fri; script in .github/scripts/outside_timer.gs since OH-2).
Fixtures only: no network, no git. Holidays come from the frozen copy (AUD-B-01), never invented."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

import textwrap

import pytest

import frozen_config as frozen
from decision.calendar import load_holidays
from ops import health_report as H
from ops import schedule_guard as g

IST = g.IST
REPO = Path(__file__).resolve().parents[2]
WF = REPO / ".github" / "workflows"
GUARD = REPO / "engine" / "ops" / "schedule_guard.py"


def T(day: str, h: int, m: int = 0) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


def run(rid, mode, created_ist: dt.datetime, conclusion="success", event="schedule"):
    return {"id": rid, "conclusion": conclusion, "display_title": f"daily-run mode {mode}", "event": event,
            "created_at": created_ist.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")}


# ---------------------------------------------------------------- AUD-B-07: the weekly slot keeps to its weekend
SAT_RUN = [run(1, "weekly", T("2026-12-12", 9, 6), event="workflow_dispatch")]


def test_auditor_case_weekly_cron_on_monday_in_market_hours_skips(tmp_path, capsys):
    """Auditor: daily-gate --schedule "57 3 * * 6" --now 2026-12-14T11:30+05:30 (weekly succeeded Saturday) gave
    run=true publish_latest=true. Now: run=false."""
    runs = tmp_path / "runs.json"
    runs.write_text(json.dumps({"workflow_runs": SAT_RUN}), encoding="utf-8")
    assert g.main(["daily-gate", "--event", "schedule", "--schedule", "57 3 * * 6", "--run-id", "9",
                   "--runs", str(runs), "--now", "2026-12-14T11:30+05:30"]) == 0
    out = dict(ln.split("=", 1) for ln in capsys.readouterr().out.splitlines() if "=" in ln)
    assert out["mode"] == "weekly" and out["run"] == "false" and out["reason"].startswith("SKIP")


@pytest.mark.parametrize("now,runs,expect,why", [
    (T("2026-12-12", 9, 5), [], True, "Saturday timer slot, nothing ran yet"),
    (T("2026-12-12", 9, 27), SAT_RUN, False, "the 09:27 cron of the same Saturday"),
    (T("2026-12-13", 2, 0), SAT_RUN, False, "a late delivery on Sunday after Saturday's run"),
    (T("2026-12-14", 7, 30), [], True, "late, but inside the window and the weekly work was not done"),
    (T("2026-12-14", 7, 30), SAT_RUN, False, "Monday before morning_from after Saturday's run"),
    (T("2026-12-14", 8, 1), [], False, "Monday 08:01: outside the window even though nothing ran"),
    (T("2026-12-14", 16, 0), [], False, "Monday after the close: still a weekday"),
    (T("2026-12-18", 22, 0), [], False, "Friday night: the previous week's slot is long gone"),
])
def test_weekly_cron_window(now, runs, expect, why):
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 9, runs, "", now)["run"] is expect, why


def test_weekly_window_needs_no_api():
    """Outside the window the slot skips even when the run list cannot be read (fail-open path not reached)."""
    gate = g.daily_gate("schedule", g.CRON_WEEKLY, "", 9, None, "", T("2026-12-15", 20, 0))
    assert gate["run"] is False and "AUD-B-07" in gate["reason"]


def test_timer_weekly_on_a_weekday_skips_and_manual_weekly_keeps_the_list():
    assert g.daily_gate("workflow_dispatch", "", "weekly", 9, [], "", T("2026-12-16", 12, 0),
                        trigger="timer")["run"] is False
    gate = g.daily_gate("workflow_dispatch", "", "weekly", 9, SAT_RUN, "", T("2026-12-14", 11, 30), trigger="manual")
    assert gate["run"] is True and gate["publish_latest"] is False
    after = g.daily_gate("workflow_dispatch", "", "weekly", 9, SAT_RUN, "", T("2026-12-14", 16, 0), trigger="manual")
    assert after["run"] is True and after["publish_latest"] is True


# ---------------------------------------------------------------- AUD-B-04: the commit step asks again
@pytest.mark.parametrize("mode,now,publish", [
    ("evening", T("2026-12-14", 11, 30), False),      # re-run of an evening job in market hours
    ("weekly", T("2026-12-14", 11, 30), False),
    ("evening", T("2026-12-14", 15, 31), True),       # Monday after the close: Tuesday is a session (G029)
    ("evening", T("2026-12-15", 7, 59), True),        # Tuesday before the morning list's time, Monday was a session
    ("evening", T("2026-12-15", 8, 0), False),        # D215: from morning_from on only the morning list publishes
    ("evening", T("2026-12-14", 7, 59), False),       # G029: Monday before morning_from still belongs to the weekend
    ("evening", T("2026-12-12", 11, 30), False),      # G029 / D62: Saturday never replaces Friday's list
    ("evening", T("2026-12-11", 19, 30), False),      # G029: Friday after the close (the week's last session)
    ("weekly", T("2026-12-12", 9, 13), False),        # G029: the Saturday weekly run publishes nothing
    ("weekly", T("2026-12-13", 10, 5), False),        # Sunday
    ("morning", T("2026-12-13", 10, 5), False),       # G029 / G095: Sunday morning run keeps Friday's list
    ("morning", T("2026-12-14", 10, 40), True),       # the morning list publishes in market hours by design
    ("morning", T("2026-12-14", 8, 0), True),         # D215: on the site by 09:00
    ("morning", T("2026-12-14", 15, 30), True),
    ("morning", T("2026-12-14", 15, 31), False),      # G095: after the close the list is kept
    ("morning", T("2026-12-14", 7, 29), False),       # G095: before the reader can have sent facts it is kept too
    ("morning", T("2026-12-14", 7, 47), True),        # last audit 1, LA09-13: all papers were in Drive at 07:30
    ("evening", T("2026-12-10", 19, 30), True),       # Thursday evening: Friday is a session (G029 must not block)
    ("evening", T("2026-12-24", 19, 30), False),      # Thursday before the listed Friday holiday 25 Dec: long weekend
    ("evening", T("2026-12-25", 11, 30), False),      # the listed holiday 25 Dec joins the weekend
    ("evening", T("2026-11-09", 19, 30), True),       # Monday before the lone Tuesday holiday 10 Nov: no weekend
    ("evening", T("2026-11-10", 11, 30), True),       # the lone holiday itself: no session, no weekend (as before)
    ("morning", T("2026-11-10", 10, 40), False),      # G095: a morning run on a holiday keeps the list
])
def test_publish_check(mode, now, publish):
    assert g.publish_check(mode, now, holidays=set(str(d) for d in frozen.holidays()["dates"]))["publish"] is publish


def test_morning_commit_after_close_or_on_saturday_keeps_list():
    """G095: a morning list publishes only inside 09:00-15:30 IST on a session day (fails on main: True)."""
    hol = set(str(d) for d in frozen.holidays()["dates"])
    assert g.publish_check("morning", T("2026-12-14", 19, 0), holidays=hol)["publish"] is False
    assert g.publish_check("morning", T("2026-12-12", 10, 5), holidays=hol)["publish"] is False
    assert g.publish_check("morning", T("2026-12-14", 10, 5), holidays=hol)["publish"] is True


@pytest.mark.parametrize("live_status,live_close,new_close,publish", [
    ("FINAL", "2026-12-14", "2026-12-14", False),     # same close as the FINAL list already live: keep it
    ("FINAL", "2026-12-11", "2026-12-14", True),      # a newer close replaces it
    ("PROVISIONAL", "2026-12-14", "2026-12-14", True),  # only a FINAL list is protected
    (None, None, "2026-12-14", True),                 # live status unknown (file read, no status): other rules decide
])
def test_evening_with_the_close_of_a_live_final_list_keeps_it(live_status, live_close, new_close, publish):
    """G029: an evening list never replaces a FINAL list built on the same close."""
    hol = set(str(d) for d in frozen.holidays()["dates"])
    r = g.publish_check("evening", T("2026-12-14", 19, 30), holidays=hol, live_status=live_status,
                        live_close=live_close, new_close=new_close)
    assert r["publish"] is publish, r


def test_evening_close_defaults_to_the_last_closed_session():
    """With no new_close given, the close is the last session closed at `now` (Monday 19:30 -> Monday)."""
    hol = set(str(d) for d in frozen.holidays()["dates"])
    assert g.publish_check("evening", T("2026-12-14", 19, 30), holidays=hol, live_status="FINAL",
                           live_close="2026-12-14")["publish"] is False
    assert g.publish_check("evening", T("2026-12-14", 19, 30), holidays=hol, live_status="FINAL",
                           live_close="2026-12-11")["publish"] is True


def test_publish_check_cli_and_bad_mode(capsys):
    assert g.main(["publish-check", "--mode", "evening", "--now", "2026-12-14T11:30+05:30"]) == 0
    assert "publish=false" in capsys.readouterr().out.splitlines()
    assert g.main(["publish-check", "--mode", "nightly", "--now", "2026-12-14T11:30+05:30"]) == 2


def _commit_step() -> str:
    """The `run: |` block of daily_run.yml's step "Commit latest.json only" (plain text: CI installs no YAML
    library, only pytest)."""
    lines = (WF / "daily_run.yml").read_text(encoding="utf-8").splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.strip() == "- name: Commit latest.json only")
    r = next(n for n in range(i, len(lines)) if lines[n].strip() == "run: |")
    key_indent = len(lines[r]) - len(lines[r].lstrip())
    body = []
    for ln in lines[r + 1:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) <= key_indent:
            break
        body.append(ln)
    return textwrap.dedent("\n".join(body)) + "\n"


def test_commit_step_rechecks_before_it_stages_latest_json():
    body = _commit_step()
    assert "schedule_guard.py publish-check --mode \"$MODE\"" in body
    assert body.index("publish-check") < body.index("bash .github/scripts/publish_main.sh")


def _recheck_snippet() -> str:
    body = _commit_step()
    start = body.index("PC=$(")
    end = body.index("git config user.name")
    return body[start:end] + "echo CONTINUE\n"


@pytest.mark.parametrize("stub,continues", [
    ("echo publish=true; echo 'reason=ok'", True),
    ("echo publish=false; echo 'reason=inside market hours'", False),
    ("echo 'Traceback: boom' >&2; exit 1", False),       # the guard itself fails -> fail closed
    ("echo 'publish=truey'", False),                       # anything but the exact line keeps latest.json
])
def test_commit_recheck_fails_closed(tmp_path, stub, continues):
    """Runs the workflow's own lines with a stub `python` on PATH: only an exact publish=true lets the commit go on."""
    (tmp_path / "python").write_text("#!/bin/bash\n" + stub + "\n", encoding="utf-8")
    (tmp_path / "python").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "MODE": "evening"}
    res = subprocess.run(["bash", "-e", "-c", _recheck_snippet()], env=env, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert ("CONTINUE" in res.stdout) is continues
    if not continues:
        assert "::notice::latest.json kept" in res.stdout


# ---------------------------------------------------------------- AUD-B-05: a year the holiday list does not cover
def holidays_without(year: int) -> dict:
    """The frozen VERIFIED list with one year taken out: the state of the file before NSE's circular for that year
    is copied in. No date is invented."""
    doc = frozen.doc("nse_holidays.json")
    doc["years"].pop(str(year))
    doc.get("valid_until", {}).pop(str(year), None)
    doc.get("special_sessions", {}).pop(str(year), None)
    return doc


@pytest.fixture
def hol_2026_missing(tmp_path):
    f = tmp_path / "nse_holidays.json"
    f.write_text(json.dumps(holidays_without(2026)), encoding="utf-8")
    h = load_holidays(f)
    assert h["status"] == "ok" and 2026 not in h["years"]
    return h


SUBJ = "market data VERIFIED-OK run 101"


def manifest(target: str, started: str) -> dict:
    return {"target_session": target, "run_started_at_ist": started, "pending": [], "no_bar_for_target": [],
            "no_bar_limit": 15}


def test_mcp_evidence_moves_the_expected_session_back_over_an_unlisted_holiday(hol_2026_missing):
    # 25 Dec 2026 (a Friday; in NSE's 2026 circular, taken out here). A store run that started on 26 Dec (the 22:27
    # slot delivered after midnight; G096: next-day start) asked the MCP again: 24 Dec.
    exp, note = g.expected_session_info(T("2026-12-26", 3, 0), manifest("2026-12-24", "2026-12-26T00:40:10+05:30"),
                                        SUBJ, hol_2026_missing)
    assert exp == dt.date(2026, 12, 24) and "NSE MCP" in note
    # Saturday morning, same store
    assert g.expected_session_info(T("2026-12-26", 11, 41), manifest("2026-12-24", "2026-12-26T00:40:10+05:30"),
                                   SUBJ, hol_2026_missing)[0] == dt.date(2026, 12, 24)
    # G096: the same evening's run (22:05 on 25 Dec) is not enough
    assert g.expected_session_info(T("2026-12-25", 22, 30), manifest("2026-12-24", "2026-12-25T22:05:10+05:30"),
                                   SUBJ, hol_2026_missing)[0] == dt.date(2026, 12, 25)


@pytest.mark.parametrize("man,subj,why", [
    (manifest("2026-12-24", "2026-12-25T19:05:00+05:30"), SUBJ, "the 19:05 answer is asked once more at 22:05"),
    (manifest("2026-12-24", "2026-12-24T19:05:00+05:30"), SUBJ, "yesterday's run says nothing about today"),
    (manifest("2026-12-24", "2026-12-25T22:05:00+05:30"), "market data FAILED run 101", "store not VERIFIED-OK"),
    (manifest("2026-12-10", "2026-12-25T22:05:00+05:30"), SUBJ, "more than 7 days back: the MCP is broken, not closed"),
    (None, SUBJ, "no manifest"),
    ({"target_session": "2026-12-24"}, SUBJ, "no run time"),
])
def test_no_evidence_keeps_the_day_expected(hol_2026_missing, man, subj, why):
    exp, note = g.expected_session_info(T("2026-12-25", 22, 30), man, subj, hol_2026_missing)
    assert exp == dt.date(2026, 12, 25), why
    assert "no VERIFIED NSE holiday list for 2026" in note


def test_a_covered_year_trusts_the_list_not_the_mcp():
    h = frozen.holidays()
    # 24 Dec 2026 is a listed session: a store saying 23 Dec does not make it a holiday
    exp, note = g.expected_session_info(T("2026-12-24", 22, 30), manifest("2026-12-23", "2026-12-24T22:05:00+05:30"),
                                        SUBJ, h)
    assert exp == dt.date(2026, 12, 24) and note is None


def test_evidence_refused_when_a_listed_session_lies_in_the_gap(tmp_path):
    """New year: 1 Jan 2027 (year not covered) with a store saying 30 Dec 2026 - 31 Dec 2026 is a listed session the
    MCP skipped, so this is a data gap, not a holiday."""
    h = frozen.holidays()
    assert 2027 not in h["years"]
    assert g.mcp_no_session_evidence(dt.date(2027, 1, 1), manifest("2026-12-30", "2027-01-02T00:30:00+05:30"),
                                     SUBJ, h["years"], set(h["dates"])) is None
    ok = g.mcp_no_session_evidence(dt.date(2027, 1, 1), manifest("2026-12-31", "2027-01-02T00:30:00+05:30"),
                                   SUBJ, h["years"], set(h["dates"]))
    assert ok and ok[0] == dt.date(2026, 12, 31)


def test_market_data_slots_do_not_rerun_after_the_mcp_answered(hol_2026_missing, monkeypatch):
    monkeypatch.setattr(g, "expected_session_info",
                        lambda now, m=None, s="", holidays=None, _f=g.expected_session_info: _f(now, m, s, hol_2026_missing))
    monkeypatch.setattr(g, "market_hours_now", lambda now, holidays=None: None)
    m19 = manifest("2026-12-24", "2026-12-25T19:05:00+05:30")
    m22 = manifest("2026-12-24", "2026-12-25T22:05:00+05:30")
    mnext = manifest("2026-12-24", "2026-12-26T00:40:00+05:30")
    # 22:05 timer: the 19:05 run's answer is asked once more
    assert g.market_data_gate("workflow_dispatch", "", m19, SUBJ, T("2026-12-25", 22, 5), trigger="timer")["run"] is True
    # G096: 22:27 cron after the 22:05 run said 24 Dec: the same evening proves nothing, the slot may run again
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, m22, SUBJ, T("2026-12-25", 22, 27))
    assert gate["run"] is True and gate["expected_session"] == "2026-12-25"
    # the late slot delivered on 26 Dec after midnight confirms it: skip
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, mnext, SUBJ, T("2026-12-26", 0, 50))
    assert gate["run"] is False and gate["expected_session"] == "2026-12-24" and "NSE MCP" in gate["session_note"]


LOGS = [{"date": "2026-12-24", "run_id": "1", "file": "a", "status": "success", "mode": "evening",
         "data_asof": "2026-12-24"},
        {"date": "2026-12-24", "run_id": "2", "file": "b", "status": "success", "mode": "morning",
         "data_asof": "2026-12-23"}]
LATEST = {"generated_at_ist": "2026-12-24T23:10:00+05:30", "data_asof": "2026-12-24",
          "todays_list": {"built_by_mode": "evening", "published_ist": "2026-12-24T23:10:00+05:30"},
          "pipeline_status": {"sources": {"constants_expiry": {"expired": []}}}}


def health(now, hol, man, years, subj=SUBJ, logs=LOGS, tags=frozenset({"ledger-2026-12-24"})):
    exp, note = g.expected_session_info(now, man, subj, hol)
    return H.build(now, expected=exp, holidays=set(hol["dates"]), logs=logs, runs=[], manifest=man, md_subject=subj,
                   latest=LATEST, run_status={"status": "NONE"}, tags=set(tags), trigger="test",
                   filings=[], reader_switch={"last_expected_day": dt.date(2027, 1, 5), "claude_free": False},
                   list_years=years, session_note=note)


def ops(rec):
    return sorted(p["check"] for p in rec["problems"] if p["class"] == "OPERATIONAL")


def test_auditor_case_25_dec_morning_is_not_red(hol_2026_missing):
    """Auditor: "12-25 11:41 RED [OPERATIONAL morning_run]". With the 2026 list not in the file, now a note."""
    rec = health(T("2026-12-25", 11, 41), hol_2026_missing, manifest("2026-12-24", "2026-12-24T19:05:00+05:30"),
                 hol_2026_missing["years"])
    assert ops(rec) == [] and rec["ok"] is True
    assert rec["checks"]["morning_run"]["state"] == "UNCONFIRMED_SESSION"
    assert rec["checks"]["reader"]["state"] == "UNCONFIRMED_SESSION"
    assert any("AUD-B-05" in n for n in rec["notes"])


def test_auditor_case_26_dec_market_data_and_evening_are_not_red(hol_2026_missing):
    """Auditor: "12-26 11:41 RED [OPERATIONAL market_data, evening_run]". Now green: the MCP said 24 Dec at 22:05."""
    rec = health(T("2026-12-26", 11, 41), hol_2026_missing, manifest("2026-12-24", "2026-12-26T00:40:10+05:30"),
                 hol_2026_missing["years"])
    assert ops(rec) == [] and rec["expected_session"] == "2026-12-24"
    assert rec["checks"]["market_data"]["state"] == "OK" and rec["checks"]["evening_run"]["state"] == "OK"


def test_a_real_failure_on_such_a_day_stays_red(hol_2026_missing):
    """The 25 Dec market-data run failed (head not VERIFIED-OK): no MCP evidence, so 25 Dec stays expected and the
    missing store is OPERATIONAL after its due time."""
    rec = health(T("2026-12-26", 11, 41), hol_2026_missing, manifest("2026-12-24", "2026-12-25T22:05:10+05:30"),
                 hol_2026_missing["years"], subj="market data FAILED run 102")
    assert "market_data" in ops(rec)


def test_a_covered_year_still_goes_red_on_a_missing_morning():
    h = frozen.holidays()
    rec = health(T("2026-12-24", 11, 41), h, manifest("2026-12-23", "2026-12-23T19:05:00+05:30"), h["years"],
                 logs=[], tags=set())
    assert "morning_run" in ops(rec)


def test_health_cli_uses_the_mcp_evidence(tmp_path, monkeypatch, hol_2026_missing, capsys):
    from decision import calendar as cal
    monkeypatch.setattr(cal, "load_holidays", lambda path=None: hol_2026_missing)
    (tmp_path / "dl").mkdir()
    (tmp_path / "m.json").write_text(json.dumps(manifest("2026-12-24", "2026-12-26T00:40:10+05:30")), encoding="utf-8")
    (tmp_path / "s.txt").write_text(SUBJ, encoding="utf-8")
    rc = H.main(["--daily-log", str(tmp_path / "dl"), "--md-manifest", str(tmp_path / "m.json"),
                 "--md-subject", str(tmp_path / "s.txt"), "--now", "2026-12-26T11:41:00+05:30",
                 "--append-to", str(tmp_path / "out")])
    rec = json.loads((tmp_path / "out" / "health" / "2026-12-26.json").read_text(encoding="utf-8"))["records"][-1]
    assert rec["expected_session"] == "2026-12-24" and rec["checks"]["market_data"]["state"] == "OK"
    assert rc in (0, 1)          # other checks (no logs in this bare folder) may still be red; market data is not


# ---------------------------------------------------------------- AUD-B-03: the timer starts the health check
def _timer() -> str:
    """G108 (OH-2): the outside timer is the real file .github/scripts/outside_timer.gs (no longer PROJECT_MASTER)."""
    return (REPO / ".github" / "scripts" / "outside_timer.gs").read_text(encoding="utf-8")


def test_health_check_can_be_dispatched_and_keeps_its_github_catch_all():
    text = (WF / "health_check.yml").read_text(encoding="utf-8")
    on = text[text.index("\non:"):text.index("\npermissions:")]
    assert "\n  workflow_dispatch:" in on and '- cron: "11 6 * * 1-5"' in on


def test_apps_script_dispatches_the_health_check_on_weekdays():
    text = _timer()
    m = re.search(r"^function healthCheck\(\) \{(.*)\}$", text, re.M)
    assert m, "healthCheck() missing from .github/scripts/outside_timer.gs"
    body = m.group(1)
    assert "health_check.yml" in body and "isWeekday" in body and "trigger: 'timer'" in body
    inst = re.search(r"function install\(\)\s*\{(.*?)\n\}", text, re.S).group(1)
    assert "'morningPlan'" in inst and "healthCheck: 'health_check'" in text        # D215: a one-off at the time of day_times.json
    assert f"{inst.count('newTrigger(')} triggers" in text


# ---------------------------------------------------------------- B2-2: G087 / G088 / G096 (health check fails closed)
def test_unreadable_holiday_list_keeps_missing_morning_red(tmp_path, monkeypatch):
    """G087: with no readable holiday file every weekday looks covered (list_years None), so a missing morning run on
    Monday 14 Dec 11:41 is OPERATIONAL, not the UNCONFIRMED_SESSION note (main passed an empty set: fail open)."""
    from decision import calendar as cal
    monkeypatch.setattr(cal, "load_holidays", lambda path=None: {"status": "unreadable"})
    (tmp_path / "dl").mkdir()
    (tmp_path / "m.json").write_text(json.dumps(manifest("2026-12-11", "2026-12-11T19:05:00+05:30")), encoding="utf-8")
    (tmp_path / "s.txt").write_text(SUBJ, encoding="utf-8")
    H.main(["--daily-log", str(tmp_path / "dl"), "--md-manifest", str(tmp_path / "m.json"),
            "--md-subject", str(tmp_path / "s.txt"), "--now", "2026-12-14T11:41:00+05:30",
            "--append-to", str(tmp_path / "out")])
    rec = json.loads((tmp_path / "out" / "health" / "2026-12-14.json").read_text(encoding="utf-8"))["records"][-1]
    assert "morning_run" in ops(rec), rec["problems"]
    assert rec["checks"]["morning_run"]["state"] == "PROBLEM"


def _store_2027(target: str, started: str) -> dict:
    return manifest(target, started)


def test_unlisted_year_missing_morning_turns_red_next_day():
    """G088: 2027 is not in the VERIFIED list. Monday 4 Jan 2027 was a session in the store (target_session 01-04),
    nobody published its morning list: the next day's record (Tue 5 Jan 11:41) is OPERATIONAL 'previous_session'."""
    h = frozen.holidays()
    assert 2027 not in h["years"]
    man = _store_2027("2027-01-04", "2027-01-04T19:05:00+05:30")
    logs = [{"date": "2027-01-04", "run_id": "1", "file": "a", "status": "success", "mode": "evening",
             "data_asof": "2027-01-04"}]
    rec = health(T("2027-01-05", 11, 41), h, man, h["years"], logs=logs, tags={"ledger-2027-01-04"})
    assert "previous_session" in ops(rec), rec["problems"]
    assert rec["checks"]["previous_session"]["state"] == "PROBLEM"
    assert rec["checks"]["previous_session"]["date"] == "2027-01-04"


def test_previous_session_with_its_morning_run_is_not_red():
    h = frozen.holidays()
    man = _store_2027("2027-01-04", "2027-01-04T19:05:00+05:30")
    logs = [{"date": "2027-01-04", "run_id": "1", "file": "a", "status": "success", "mode": "evening",
             "data_asof": "2027-01-04"},
            {"date": "2027-01-04", "run_id": "2", "file": "b", "status": "success", "mode": "morning",
             "data_asof": "2027-01-01"}]
    rec = health(T("2027-01-05", 11, 41), h, man, h["years"], logs=logs, tags={"ledger-2027-01-04"})
    assert "previous_session" not in ops(rec)
    assert rec["checks"]["previous_session"]["state"] == "OK"


def test_previous_weekday_the_store_skipped_is_not_a_session():
    """The store's latest session is 2027-01-01: 01-04 never had a bar there, so no morning list is owed."""
    h = frozen.holidays()
    man = _store_2027("2027-01-01", "2027-01-04T19:05:00+05:30")
    rec = health(T("2027-01-05", 11, 41), h, man, h["years"], logs=[], tags=set())
    assert "previous_session" not in ops(rec)
    assert rec["checks"]["previous_session"]["state"] in ("NOT_A_SESSION", "UNCONFIRMED_SESSION")


def test_a_covered_year_has_no_previous_session_check_beyond_todays():
    h = frozen.holidays()
    rec = health(T("2026-12-24", 11, 41), h, manifest("2026-12-23", "2026-12-23T19:05:00+05:30"), h["years"],
                 logs=[], tags=set())
    assert rec["checks"]["previous_session"]["state"] == "NOT_APPLICABLE"


def test_same_evening_mcp_lag_is_not_a_holiday():
    """G096: the 22:05 slot of Monday 4 Jan 2027 found the MCP still at 1 Jan (a slow feed): that is not evidence of
    a holiday on 4 Jan. Fails on main: it answered (2027-01-01, ...)."""
    h = frozen.holidays()
    assert g.mcp_no_session_evidence(dt.date(2027, 1, 4), manifest("2027-01-01", "2027-01-04T22:10:00+05:30"),
                                     SUBJ, h["years"], set(h["dates"])) is None


def test_unlisted_holiday_confirmed_next_evening():
    """G096: D = Mon 2027-01-04. A store run that STARTED on D+1 holds a session after D (target 2027-01-05) and the
    NIFTY 50 index file has no bar dated D: D was a holiday. (The index list is the store's own file, read by the
    health workflow.) Without the index dates the same manifest proves nothing."""
    h = frozen.holidays()
    man = manifest("2027-01-05", "2027-01-05T19:05:00+05:30")
    dates = {"2026-12-31", "2027-01-01", "2027-01-05"}
    ev = g.mcp_no_session_evidence(dt.date(2027, 1, 4), man, SUBJ, h["years"], set(h["dates"]), index_dates=dates)
    assert ev is not None and ev[0] == dt.date(2027, 1, 1) and "no NIFTY 50 index bar" in ev[1]
    assert g.mcp_no_session_evidence(dt.date(2027, 1, 4), man, SUBJ, h["years"], set(h["dates"])) is None
    assert g.mcp_no_session_evidence(dt.date(2027, 1, 4), man, SUBJ, h["years"], set(h["dates"]),
                                     index_dates=dates | {"2027-01-04"}) is None


def test_next_morning_start_confirms_the_old_rule_case():
    """G096: the old evidence (store target before D) now needs a run that started on D+1 or later, e.g. the 22:27
    cron of D delivered after midnight."""
    h = frozen.holidays()
    ev = g.mcp_no_session_evidence(dt.date(2027, 1, 4), manifest("2027-01-01", "2027-01-05T00:40:00+05:30"),
                                   SUBJ, h["years"], set(h["dates"]))
    assert ev is not None and ev[0] == dt.date(2027, 1, 1)


# ---------------------------------------------------------------- G029: the commit step hands the live list to the check
def test_commit_step_passes_the_live_and_new_list_to_publish_check():
    body = _commit_step()
    assert "publish-check --mode \"$MODE\" --live-latest /tmp/live_latest.json --new-latest website/data/latest.json" in body
    assert body.index("FETCH_HEAD:website/data/latest.json") < body.index("publish-check")


def test_publish_check_cli_reads_the_live_and_new_files(tmp_path, capsys):
    def doc(status, close):
        return {"data_asof": close, "todays_list": {"status": status, "signal_close": close}}
    live, new = tmp_path / "live.json", tmp_path / "new.json"
    live.write_text(json.dumps(doc("FINAL", "2026-12-14")), encoding="utf-8")
    new.write_text(json.dumps(doc("PROVISIONAL", "2026-12-14")), encoding="utf-8")
    args = ["publish-check", "--mode", "evening", "--now", "2026-12-14T19:30+05:30", "--live-latest", str(live),
            "--new-latest", str(new)]
    assert g.main(args) == 0
    assert "publish=false" in capsys.readouterr().out.splitlines()
    # a newer close: the other rules decide
    new.write_text(json.dumps(doc("PROVISIONAL", "2026-12-15")), encoding="utf-8")
    assert g.main(args) == 0 and "publish=true" in capsys.readouterr().out.splitlines()
    # G162 (changed on purpose): a missing live copy now fails closed (see test_unreadable_live_copy_blocks_evening_publish)
    assert g.main(args[:-4] + ["--live-latest", str(tmp_path / "missing.json")]) == 0
    assert "publish=false" in capsys.readouterr().out.splitlines()
    assert g.latest_list_facts(None) == (None, None) and g.latest_list_facts({"data_asof": "2026-12-14"}) == (None, "2026-12-14")


# ---------------------------------------------------------------- G162 (AR-O29): an unreadable live copy fails closed
@pytest.mark.parametrize("mode", ["evening", "weekly"])
def test_unreadable_live_copy_blocks_evening_publish(mode, tmp_path, capsys):
    """G162: the workflow removes the live copy when the fetch of main fails. Evening / weekly then treat it as a FINAL
    list on the same close (publish=false, LIVE_COPY_UNREADABLE); a morning run keeps its own rule."""
    hol = set(str(d) for d in frozen.holidays()["dates"])
    r = g.publish_check(mode, T("2026-12-14", 19, 30), holidays=hol, live_unreadable=True, new_close="2026-12-14")
    assert r["publish"] is False and "LIVE_COPY_UNREADABLE" in r["reason"], r
    assert g.publish_check("morning", T("2026-12-14", 10, 5), holidays=hol, live_unreadable=True)["publish"] is True
    # the command line: a --live-latest path that is missing or not JSON = unreadable
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    for path in (tmp_path / "missing.json", bad):
        args = ["publish-check", "--mode", mode, "--now", "2026-12-14T19:30+05:30", "--live-latest", str(path)]
        assert g.main(args) == 0
        out = capsys.readouterr().out.splitlines()
        assert "publish=false" in out and any("LIVE_COPY_UNREADABLE" in x for x in out), out
    # no live copy asked for at all (no --live-latest): the old rules decide
    assert g.main(["publish-check", "--mode", mode, "--now", "2026-12-14T19:30+05:30"]) == 0
    assert "publish=true" in capsys.readouterr().out.splitlines()
