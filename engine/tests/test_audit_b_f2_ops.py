"""Audit B, batch F2 "ops" (12 Dec 2026): each finding's planted case is a test here.

AUD-B-04  a "Re-run failed jobs" of an evening run inside NSE market hours keeps the gate's publish_latest=true; the
          commit step now asks the market-hours rule again with the commit's own clock and fails closed.
AUD-B-05  in a year the VERIFIED holiday list does not cover, an unlisted holiday looked like a session (false red,
          market-data re-runs); the NSE MCP's evidence in the store manifest now decides, and a missing morning on
          such a day is UNCONFIRMED_SESSION (a note).
AUD-B-07  a weekly slot delivered on a weekday ran and published in market hours; the weekly slot now belongs to its
          own weekend (Saturday 00:00 to Monday 09:00 IST) and the market-hours rule covers weekly runs.
AUD-B-03  the outside timer now also starts the health check (healthCheck, 11:45 IST Mon-Fri; PROJECT_MASTER section 5).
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
from build_latest import load_holidays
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
    (T("2026-12-14", 8, 30), [], True, "late, but inside the window and the weekly work was not done"),
    (T("2026-12-14", 8, 30), SAT_RUN, False, "Monday before 09:00 after Saturday's run"),
    (T("2026-12-14", 9, 1), [], False, "Monday 09:01: outside the window even though nothing ran"),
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
    ("evening", T("2026-12-14", 15, 31), True),
    ("evening", T("2026-12-14", 8, 59), True),
    ("evening", T("2026-12-12", 11, 30), True),       # Saturday: no session
    ("morning", T("2026-12-14", 10, 40), True),       # the morning list publishes in market hours by design
])
def test_publish_check(mode, now, publish):
    assert g.publish_check(mode, now, holidays=set(frozen.holidays()["dates"]))["publish"] is publish


def test_publish_check_on_a_listed_holiday_publishes():
    assert g.publish_check("evening", T("2026-12-25", 11, 30), holidays=set(frozen.holidays()["dates"]))["publish"]


def test_publish_check_cli_and_bad_mode(capsys):
    assert g.main(["publish-check", "--mode", "evening", "--now", "2026-12-14T11:30+05:30"]) == 0
    assert "publish=false" in capsys.readouterr().out.splitlines()
    assert g.main(["publish-check", "--mode", "nightly", "--now", "2026-12-14T11:30+05:30"]) == 2


def _commit_step() -> str:
    """The `run: |` block of daily_run.yml's step "Commit latest.json only" (plain text: CI installs no YAML
    library, only pytest and pypdf)."""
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
    assert body.index("publish-check") < body.index("git add website/data/latest.json")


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
    # 25 Dec 2026 (a Friday; in NSE's 2026 circular, taken out here). The 22:05 slot asked the MCP again: 24 Dec.
    exp, note = g.expected_session_info(T("2026-12-25", 22, 30), manifest("2026-12-24", "2026-12-25T22:05:10+05:30"),
                                        SUBJ, hol_2026_missing)
    assert exp == dt.date(2026, 12, 24) and "NSE MCP" in note
    # Saturday morning, same store
    assert g.expected_session_info(T("2026-12-26", 11, 41), manifest("2026-12-24", "2026-12-25T22:05:10+05:30"),
                                   SUBJ, hol_2026_missing)[0] == dt.date(2026, 12, 24)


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
    assert g.mcp_no_session_evidence(dt.date(2027, 1, 1), manifest("2026-12-30", "2027-01-01T22:05:00+05:30"),
                                     SUBJ, h["years"], set(h["dates"])) is None
    ok = g.mcp_no_session_evidence(dt.date(2027, 1, 1), manifest("2026-12-31", "2027-01-01T22:05:00+05:30"),
                                   SUBJ, h["years"], set(h["dates"]))
    assert ok and ok[0] == dt.date(2026, 12, 31)


def test_market_data_slots_do_not_rerun_after_the_mcp_answered(hol_2026_missing, monkeypatch):
    monkeypatch.setattr(g, "expected_session_info",
                        lambda now, m=None, s="", holidays=None, _f=g.expected_session_info: _f(now, m, s, hol_2026_missing))
    monkeypatch.setattr(g, "market_hours_now", lambda now, holidays=None: None)
    m19 = manifest("2026-12-24", "2026-12-25T19:05:00+05:30")
    m22 = manifest("2026-12-24", "2026-12-25T22:05:00+05:30")
    # 22:05 timer: the 19:05 run's answer is asked once more
    assert g.market_data_gate("workflow_dispatch", "", m19, SUBJ, T("2026-12-25", 22, 5), trigger="timer")["run"] is True
    # 22:27 cron after the 22:05 run said 24 Dec again: skip
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, m22, SUBJ, T("2026-12-25", 22, 27))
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
    rec = health(T("2026-12-26", 11, 41), hol_2026_missing, manifest("2026-12-24", "2026-12-25T22:05:10+05:30"),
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
    import build_latest
    monkeypatch.setattr(build_latest, "load_holidays", lambda path=None: hol_2026_missing)
    (tmp_path / "dl").mkdir()
    (tmp_path / "m.json").write_text(json.dumps(manifest("2026-12-24", "2026-12-25T22:05:10+05:30")), encoding="utf-8")
    (tmp_path / "s.txt").write_text(SUBJ, encoding="utf-8")
    rc = H.main(["--daily-log", str(tmp_path / "dl"), "--md-manifest", str(tmp_path / "m.json"),
                 "--md-subject", str(tmp_path / "s.txt"), "--now", "2026-12-26T11:41:00+05:30",
                 "--append-to", str(tmp_path / "out")])
    rec = json.loads((tmp_path / "out" / "health" / "2026-12-26.json").read_text(encoding="utf-8"))["records"][-1]
    assert rec["expected_session"] == "2026-12-24" and rec["checks"]["market_data"]["state"] == "OK"
    assert rc in (0, 1)          # other checks (no logs in this bare folder) may still be red; market data is not


# ---------------------------------------------------------------- AUD-B-03: the timer starts the health check
def _section5() -> str:
    return (REPO / "PROJECT_MASTER.md").read_text(encoding="utf-8")


def test_health_check_can_be_dispatched_and_keeps_its_github_catch_all():
    text = (WF / "health_check.yml").read_text(encoding="utf-8")
    on = text[text.index("\non:"):text.index("\npermissions:")]
    assert "\n  workflow_dispatch:" in on and '- cron: "11 6 * * 1-5"' in on


def test_apps_script_dispatches_the_health_check_on_weekdays():
    text = _section5()
    m = re.search(r"^function healthCheck\(\) \{(.*)\}$", text, re.M)
    assert m, "healthCheck() missing from the Apps Script in PROJECT_MASTER section 5"
    body = m.group(1)
    assert "health_check.yml" in body and "isWeekday" in body
    inst = re.search(r"function install\(\)\s*\{(.*?)\n\}", text, re.S).group(1)
    assert "'healthCheck'" in inst and "atHour(11)" in inst and "nearMinute(45)" in inst
    assert "5 triggers" in text or "five triggers" in text
