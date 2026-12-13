"""Batch O, step O.1 (D41, 10 Dec 2026): the outside timer (Google Apps Script) + GitHub's own crons as the idempotent
fallback. Two triggers for one slot -> one run; the reader's dispatch is never blocked; a late slot skips.
Offline: the GitHub Actions API answer and the market-data manifest are given as data."""
import datetime as dt
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import schedule_guard as g  # noqa: E402

WF = REPO / ".github" / "workflows"
DAILY = (WF / "daily_run.yml").read_text(encoding="utf-8")
MD = (WF / "market_data.yml").read_text(encoding="utf-8")
MASTER = (REPO / "PROJECT_MASTER.md").read_text(encoding="utf-8")
IST = g.IST


def T(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


def utc(day, h, m=0):
    return T(day, h, m).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(i, mode, created, conclusion="success", event="workflow_dispatch"):
    return {"id": i, "display_title": f"daily-run mode {mode} trigger timer attempt 1", "conclusion": conclusion,
            "event": event, "created_at": created, "run_started_at": created}


def crons(text):
    return re.findall(r'^\s*- cron: "([^"]+)"', text, flags=re.M)


def cron_ist(cron):
    m, h = (int(x) for x in cron.split()[:2])
    t = dt.datetime(2026, 12, 10, h, m, tzinfo=dt.timezone.utc).astimezone(IST)
    return t.hour * 60 + t.minute


# ---------------------------------------------------------------- (c) odd-minute crons AFTER the timer's slots
def test_github_crons_are_odd_minutes_about_20_minutes_after_the_timer():
    slots = {g.CRON_MD_MAIN: "19:05", g.CRON_MD_BACKUP: "22:05", g.CRON_MORNING_BACKUP: "10:45", g.CRON_WEEKLY: "09:05"}
    assert sorted(crons(MD)) == sorted(g.MD_CRONS) and sorted(crons(DAILY)) == sorted(g.DAILY_CRONS)
    for cron, timer in slots.items():
        minute = int(cron.split()[0])
        assert minute % 2 == 1 and minute not in (0, 30), cron                 # odd, never :00 / :30
        hh, mm = (int(x) for x in timer.split(":"))
        gap = cron_ist(cron) - (hh * 60 + mm)
        assert 16 <= gap <= 30, (cron, timer, gap)       # after the +-15 min Apps Script window, same slot
    assert g.CRON_MD_MAIN == "57 13 * * 1-5" and g.CRON_MD_BACKUP == "57 16 * * 1-5"     # 19:27 / 22:27 IST
    assert g.CRON_MORNING_BACKUP == "37 5 * * 1-5" and g.CRON_WEEKLY == "57 3 * * 6"      # 11:07 / Sat 09:27 IST
    # the run-name still names the mode for the skip checks
    run_name = next(ln for ln in DAILY.splitlines() if ln.startswith("run-name:"))
    assert "github.event.schedule == '37 5 * * 1-5' && 'morning'" in run_name
    assert "github.event.schedule == '57 3 * * 6' && 'weekly'" in run_name
    assert "trigger ${{ github.event_name == 'workflow_dispatch' && inputs.trigger || github.event_name }}" in run_name
    assert g.run_mode({"display_title": "daily-run mode morning trigger timer attempt 1"}) == "morning"


# ---------------------------------------------------------------- (b) workflow_dispatch inputs
def test_dispatch_inputs_trigger_and_attempt():
    on = DAILY.split("\non:\n")[1].split("\npermissions:")[0]
    assert "trigger:" in on and "options: [manual, reader, timer, retry]" in on and "default: manual" in on
    assert "attempt:" in on and 'options: ["1", "2"]' in on and 'default: "1"' in on
    md_on = MD.split("\non:\n")[1].split("\npermissions:")[0]
    assert "trigger:" in md_on and "options: [manual, timer]" in md_on and "default: manual" in md_on
    gate = DAILY.split("\n  gate:\n")[1].split("\n  on-failure:")[0]
    assert '--trigger "$TRIGGER" --attempt "${ATTEMPT:-1}"' in gate
    assert "TRIGGER: ${{ inputs.trigger }}" in gate and "ATTEMPT: ${{ inputs.attempt }}" in gate


@pytest.mark.parametrize("trig", ["", "manual", "reader"])
def test_reader_and_manual_dispatch_are_never_blocked(trig):
    """D36: the reader's mode=morning dispatch (with or without trigger=reader) always runs - even when a morning
    run already succeeded and even outside the window."""
    runs = [run(1, "morning", utc("2026-12-10", 10, 31))]
    for now in (T("2026-12-10", 10, 46), T("2026-12-10", 0, 28), T("2026-12-10", 17, 0)):
        gate = g.daily_gate("workflow_dispatch", "", "morning", 99, runs, "", now, trigger=trig)
        assert gate["run"] is True and gate["trigger"] == (trig or "manual")
    assert g.needs_evidence("daily", "workflow_dispatch", "", trig, "morning") is False


def test_timer_morning_dispatch_is_gated_like_the_backup_cron():
    done = [run(1, "morning", utc("2026-12-10", 10, 31))]
    timer = g.daily_gate("workflow_dispatch", "", "morning", 99, done, "", T("2026-12-10", 10, 46), trigger="timer")
    assert timer["run"] is False and timer["reason"].startswith("SKIP") and timer["trigger"] == "timer"
    assert g.daily_gate("workflow_dispatch", "", "morning", 99, [], "", T("2026-12-10", 10, 46),
                        trigger="timer")["run"] is True
    # the late-slot skip of batch 4 applies to timer dispatches too (with or without the API)
    for runs in ([], None):
        late = g.daily_gate("workflow_dispatch", "", "morning", 99, runs, "", T("2026-12-11", 0, 40), trigger="timer")
        assert late["run"] is False and "late slot" in late["reason"]
    assert g.needs_evidence("daily", "workflow_dispatch", "", "timer", "morning") is True


def test_two_triggers_for_one_morning_slot_do_the_work_once():
    """Timer 10:45 dispatch succeeds -> GitHub's 11:07 cron (queued behind it by concurrency group daily-run) skips."""
    first = g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", T("2026-12-10", 10, 46), trigger="timer")
    assert first["run"] is True
    runs = [run(1, "morning", utc("2026-12-10", 10, 46))]
    second = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 2, runs, "", T("2026-12-10", 11, 9))
    assert second["run"] is False and second["reason"].startswith("SKIP")
    # and the other way round (GitHub on time, timer late): the timer's dispatch skips
    runs = [run(2, "morning", utc("2026-12-10", 11, 8), event="schedule")]
    third = g.daily_gate("workflow_dispatch", "", "morning", 3, runs, "", T("2026-12-10", 11, 20), trigger="timer")
    assert third["run"] is False


def test_two_triggers_for_one_weekly_slot_do_the_work_once():
    sat = "2026-12-12"
    assert g.daily_gate("workflow_dispatch", "", "weekly", 1, [], "", T(sat, 9, 6), trigger="timer")["run"] is True
    runs = [run(1, "weekly", utc(sat, 9, 6))]
    cron = g.daily_gate("schedule", g.CRON_WEEKLY, "", 2, runs, "", T(sat, 9, 28))
    assert cron["mode"] == "weekly" and cron["run"] is False and cron["reason"].startswith("SKIP")
    # last Saturday's weekly run does not count; a failed one does not count; Sir's manual weekly always runs
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 2, [run(1, "weekly", utc("2026-12-05", 9, 6))], "",
                        T(sat, 9, 28))["run"] is True
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 2, [run(1, "weekly", utc(sat, 9, 6), conclusion="failure")],
                        "", T(sat, 9, 28))["run"] is True
    assert g.daily_gate("workflow_dispatch", "", "weekly", 2, runs, "", T(sat, 9, 28))["run"] is True
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 2, None, "", T(sat, 9, 28))["run"] is True   # fail open


def test_timer_never_dispatches_evening_and_bad_inputs_are_red():
    with pytest.raises(g.GuardError):
        g.daily_gate("workflow_dispatch", "", "evening", 1, [], "", T("2026-12-10", 19, 6), trigger="timer")
    with pytest.raises(g.GuardError):
        g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", T("2026-12-10", 10, 46), trigger="cron")
    with pytest.raises(g.GuardError):
        g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", T("2026-12-10", 10, 46), attempt="3")
    with pytest.raises(g.GuardError):
        g.market_data_gate("workflow_dispatch", "", {}, "", T("2026-12-10", 19, 6), trigger="reader")
    assert g.main(["daily-gate", "--event", "workflow_dispatch", "--input-mode", "morning", "--trigger", "x"]) == 2


# ---------------------------------------------------------------- market-data: two triggers per slot -> one run
def man(target, pending=()):
    return {"target_session": target, "pending": list(pending)}


@pytest.mark.parametrize("event,schedule,trigger", [("schedule", g.CRON_MD_MAIN, ""), ("schedule", g.CRON_MD_BACKUP, ""),
                                                    ("workflow_dispatch", "", "timer")])
def test_market_data_timer_and_both_crons_skip_when_published(event, schedule, trigger):
    published = g.market_data_gate(event, schedule, man("2026-12-10"), "market data VERIFIED-OK run 5",
                                   T("2026-12-10", 19, 28), trigger=trigger)
    assert published["run"] is False and published["reason"].startswith("SKIP")
    behind = g.market_data_gate(event, schedule, man("2026-12-09"), "market data VERIFIED-OK run 5",
                                T("2026-12-10", 19, 6), trigger=trigger)
    assert behind["run"] is True
    assert g.needs_evidence("market-data", event, schedule, trigger) is True


@pytest.mark.parametrize("event,trigger", [("workflow_dispatch", ""), ("workflow_dispatch", "manual"),
                                           ("pull_request", "")])
def test_market_data_manual_and_pull_request_always_run(event, trigger):
    gate = g.market_data_gate(event, "", man("2026-12-10"), "market data VERIFIED-OK", T("2026-12-10", 19, 28),
                              trigger=trigger)
    assert gate["run"] is True and "always runs" in gate["reason"]
    assert g.needs_evidence("market-data", event, "", trigger) is False


def test_cli_needs_evidence_and_trigger(capsys):
    assert g.main(["needs-evidence", "--workflow", "market-data", "--event", "workflow_dispatch",
                   "--trigger", "timer"]) == 0
    assert capsys.readouterr().out.strip() == "yes"
    assert g.main(["needs-evidence", "--workflow", "daily", "--event", "workflow_dispatch", "--trigger", "reader",
                   "--input-mode", "morning"]) == 0
    assert capsys.readouterr().out.strip() == "no"
    assert g.main(["daily-gate", "--event", "workflow_dispatch", "--input-mode", "morning", "--trigger", "timer",
                   "--now", T("2026-12-10", 10, 46).isoformat()]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "trigger=timer" in out and "attempt=1" in out and "run=true" in out   # no run list given: fail open


# ---------------------------------------------------------------- (a) concurrency: the second waits, never doubles
def test_concurrency_groups_queue_the_second_trigger_instead_of_running_twice():
    assert "concurrency:\n  group: daily-run\n  cancel-in-progress: false" in DAILY
    md = MD.split("\nconcurrency:\n")[1].split("\njobs:")[0]
    assert "'market-data'" in md and "cancel-in-progress: ${{ !(github.event_name != 'pull_request'" in md
    # the gate job runs first and the work job only when it says run=true (a skip is a green run)
    assert "\n  data:\n    needs: gate\n    if: needs.gate.outputs.run == 'true'" in MD
    assert "    needs: gate\n    if: needs.gate.outputs.run == 'true'" in DAILY.split("\n  run:\n")[1]


# ---------------------------------------------------------------- (d) the Apps Script text in section 5
def apps_script():
    m = re.search(r"```javascript\n(// MarketMind outside timer.*?)```", MASTER, flags=re.S)
    assert m, "the Apps Script text must be in PROJECT_MASTER.md section 5"
    return m.group(1)


def test_apps_script_in_section_5_dispatches_the_four_slots_through_the_gates():
    js = apps_script()
    sec5 = MASTER.split("\n## 5. How to run things")[1].split("\n## 6. ")[0]
    assert js in sec5
    assert "PropertiesService.getScriptProperties().getProperty('GH_TOKEN')" in js
    assert not re.search(r"(ghp_|github_pat_|gho_)[A-Za-z0-9_]{10,}", js)            # never a token in the code
    assert "UrlFetchApp.fetch" in js and "muteHttpExceptions: true" in js
    assert "https://api.github.com/repos/classroomsolar/financial_calculator/actions/workflows/" in js
    assert "/dispatches" in js and "ref: 'main'" in js
    assert "Asia/Kolkata" in js and ".atHour(" in js and ".nearMinute(" in js and ".everyDays(1)" in js
    assert "getResponseCode()" in js and "Logger.log" in js
    # the four slots, each sending trigger=timer (so the gates apply)
    for wf, hhmm, inputs in (("market_data.yml", "19:05", "{ trigger: 'timer' }"),
                             ("market_data.yml", "22:05", "{ trigger: 'timer' }"),
                             ("daily_run.yml", "10:45", "{ mode: 'morning', trigger: 'timer' }"),
                             ("daily_run.yml", "09:05", "{ mode: 'weekly', trigger: 'timer' }")):
        assert f"'{wf}'" in js and inputs in js, (wf, hhmm)
    for h, m in ((19, 5), (22, 5), (10, 45), (9, 5)):
        assert f".atHour({h}).nearMinute({m})" in js
    # weekday checks: Mon-Fri for three slots, Saturday for the weekly one
    assert "day >= 1 && day <= 5" in js and "day === 6" in js
    for p in ("Fine-grained", "Actions", "Read and write", "Script Properties", "GH_TOKEN"):
        assert p in sec5


def test_r1_read_only_probes_in_the_same_script():
    """Lead's addition (batch R.1 / plan C2): two read-only probes Sir runs once by hand. The six feed URLs are exactly
    the config's; no ASM/GSM URL is invented (the repo names none); the probes never call GitHub or read the token."""
    import json as _json
    js = apps_script()
    feeds = _json.loads((ENGINE / "config" / "nse_filings_feeds.json").read_text(encoding="utf-8"))
    for f in feeds["feeds"]:
        assert f"['{f['name']}', '{f['url']}']" in js
    assert f"var NSE_UA = '{feeds['user_agent']}'" in js
    probes = js.split("function probeNseFilingsRss()")[1].split("// Run once by hand: (re)creates")[0]
    assert "muteHttpExceptions: true" in probes and "lastBuildDate" in probes and "getResponseCode()" in probes
    assert "GH_TOKEN" not in probes and "api.github.com" not in probes and "API +" not in probes
    assert "var NSE_SURVEILLANCE_LISTS = [];" in js and "not configured" in js
    assert not re.search(r"https?://[^'\s]*(asm|gsm)", js, flags=re.I)
    install = js.split("function install()")[1]
    assert "probeNse" not in install                                  # never on a trigger
    assert "Step R.1 probe" in MASTER.split("\n## 5. How to run things")[1].split("\n## 6. ")[0]


def test_weekly_slot_wording_matches_the_weekend_window():
    """G099 (B2-2): the workflow text says the weekly slot skips when a weekly run succeeded THIS WEEKEND (AUD-B-07),
    never "today" (fails on main)."""
    assert "skips if a weekly run succeeded today" not in DAILY
    assert "this weekend (Sat 00:00 - Mon 09:00 IST)" in DAILY
    assert "A weekend\n#                      run publishes no list" in DAILY
