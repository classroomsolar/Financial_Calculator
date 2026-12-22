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
TIMER_FILE = REPO / ".github" / "scripts" / "outside_timer.gs"     # G108: the Apps Script is a real file (OH-2)
TIMER = TIMER_FILE.read_text(encoding="utf-8") if TIMER_FILE.exists() else ""
HEALTH_WF = (WF / "health_check.yml").read_text(encoding="utf-8")
FILINGS_WF = (WF / "filings_fetch.yml").read_text(encoding="utf-8")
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
    """D36: the reader's mode=morning dispatch (with or without trigger=reader) runs even when a morning run already
    succeeded. Outside a session morning only Jay's own (manual) dispatch runs: 05-12, test_schedule_guard 2c."""
    runs = [run(1, "morning", utc("2026-12-10", 10, 31))]
    for now in (T("2026-12-10", 10, 46), T("2026-12-10", 0, 28), T("2026-12-10", 17, 0))[:1 if trig == "reader" else 3]:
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
    # last Saturday's weekly run does not count; a failed one does not count; Jay's manual weekly always runs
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
    # audit finding 08-14: with GitHub's default queue a third run replaces the one that waits (the timer's 10:45 run, or
    # an evening run behind a late cron); queue: max keeps every waiting run
    assert "concurrency:\n  group: daily-run\n  cancel-in-progress: false\n  queue: max" in DAILY
    md = MD.split("\nconcurrency:\n")[1].split("\njobs:")[0]
    assert "'market-data'" in md and "cancel-in-progress: ${{ !(github.event_name != 'pull_request'" in md
    # the gate job runs first and the work job only when it says run=true (a skip is a green run)
    assert "\n  data:\n    needs: gate\n    if: needs.gate.outputs.run == 'true'" in MD
    assert "    needs: gate\n    if: needs.gate.outputs.run == 'true'" in DAILY.split("\n  run:\n")[1]


# ---------------------------------------------------------------- (d) the Apps Script file (G108, OH-2)
def apps_script():
    assert TIMER_FILE.exists(), "G108: the outside timer must be the real file .github/scripts/outside_timer.gs"
    return TIMER


def fn(js, name):
    """The body of `function name(...) { ... }`: a one-line function, or a block ending with a line that is exactly '}'."""
    m = re.search(r"^function " + re.escape(name) + r"\([^)]*\) \{(.*)\}$", js, flags=re.M)        # one line
    m = m or re.search(r"^function " + re.escape(name) + r"\([^)]*\)\s*\{\n(.*?)^\}", js, flags=re.S | re.M)
    assert m, f"function {name}() missing from outside_timer.gs"
    return m.group(1)


def test_apps_script_file_matches_rules():
    """G108: the script is a real code file next to push_log.sh (GitHub never runs it); its setup steps are the file's
    header comment; no token is ever in it; the dispatch reads the token from Script Properties."""
    js = apps_script()
    assert js.startswith("// MarketMind outside timer")
    header = js.split("\nvar API")[0]
    for p in ("Fine-grained", "Actions", "Read and write", "Script Properties", "GH_TOKEN", "MarketMind timer",
              "install", "checkSetup", "Triggers", "Asia/Kolkata"):
        assert p in header, p
    assert "PropertiesService.getScriptProperties().getProperty('GH_TOKEN')" in js
    assert not re.search(r"(ghp_|github_pat_|gho_|AIza)[A-Za-z0-9_-]{10,}", js)      # never a token / key in the code
    assert "GEMINI" not in js.upper().replace("GEMINI READER", "")                 # D93: the reader is another project
    assert "UrlFetchApp.fetch" in js and "muteHttpExceptions: true" in js
    assert "var API = 'https://api.github.com/repos/classroomsolar/financial_calculator/actions/workflows/';" in js
    assert "/dispatches" in js and "ref: 'main'" in js
    assert "var TZ = 'Asia/Kolkata';" in js and ".atHour(" in js and ".nearMinute(" in js and ".everyDays(1)" in js
    assert "getResponseCode()" in js and "Logger.log" in js
    # every timer slot sends trigger=timer (so the gates apply and the run titles show it, G085)
    for wf, inputs in (("market_data.yml", "{ trigger: 'timer' }"),
                       ("daily_run.yml", "{ mode: 'morning', trigger: 'timer' }"),
                       ("daily_run.yml", "{ mode: 'weekly', trigger: 'timer' }"),
                       ("health_check.yml", "{ trigger: 'timer', slot: 'daily' }"),
                       ("health_check.yml", "{ trigger: 'timer', slot: 'reader_1030' }"),
                       ("filings_fetch.yml", "{ trigger: 'timer' }")):
        assert f"dispatch_('{wf}', {inputs})" in js, (wf, inputs)
    for h, m in ((19, 5), (22, 5), (10, 45), (9, 5), (11, 45), (23, 15)):
        assert f".atHour({h}).nearMinute({m})" in js
    assert "day >= 1 && day <= 5" in js and "day === 6" in js


def test_no_test_reads_project_master_for_the_timer():
    """G108: the tests read the .gs file; no test reads PROJECT_MASTER.md (it is an old record to be trimmed, D49)."""
    me = Path(__file__).name
    for f in sorted((ENGINE / "tests").glob("test_*.py")):
        text = f.read_text(encoding="utf-8")
        if f.name == me:
            text = text.split("def test_no_test_reads_project_master_for_the_timer")[0]
        code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
        assert not re.search(r"""["']PROJECT_MASTER\.md["']\s*\)\s*\.read_text""", code), f.name


def test_dispatch_accepts_200_and_204():
    """G118: GitHub's REST docs now answer a workflow dispatch with 200 (with the run id); 204 is the older answer.
    Both count as accepted; the function says so with its return value."""
    body = fn(apps_script(), "dispatch_")
    assert "code === 200 || code === 204" in body
    assert "return true" in body and "return false" in body
    assert "204 = GitHub accepted" not in apps_script()                      # the old one-code comment is gone
    assert "200 or 204" in apps_script()


def test_non_2xx_dispatch_emails_sir_once_a_day():
    """G135 (name kept from the gap row; the owner is Jay): any other answer e-mails Jay ONCE a day (MailApp, under his
    own Google login, to the script owner's address - no address in the repo), naming the workflow and the HTTP code;
    401 = the token expired. The once-a-day flag lives in Script Properties under its own key."""
    js = apps_script()
    disp = fn(js, "dispatch_")
    assert "mailOnce_(" in disp
    mail = fn(js, "mailOnce_") + fn(js, "mailOnceA_")            # 08-10: the sending part, one flag per kind of mail
    assert "MailApp.sendEmail(" in mail and "Session.getEffectiveUser().getEmail()" in mail
    assert "'TIMER_MAIL_DAY'" in mail and "today_()" in mail
    assert "getProperty(flag) === day" in mail
    assert mail.index("MailApp.sendEmail(") < mail.index("setProperty(flag, day)")       # marked only after it was sent
    assert "workflow" in mail and "code" in mail and "401" in mail
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", js)                       # no e-mail address in the code
    # a missing token is also mailed (the timer would otherwise do nothing, silently)
    assert "mailOnce_(" in disp.split("if (!token)")[1].split("}")[0]


def test_health_check_slots_send_trigger_timer():
    """G085: healthCheck sends trigger=timer so its run title shows the timer."""
    hc = fn(apps_script(), "healthCheck")
    assert "isWeekday_()" in hc and "dispatch_('health_check.yml', { trigger: 'timer', slot: 'daily' })" in hc


def test_reader_alert_one_daily_trigger_and_a_one_off_at_1031():
    """G008 + lead ruling (17 Dec 2026, D99 (9): the Gemini reader may use ~70 of the ~90 daily trigger-runtime
    minutes): NO 5-minute trigger. readerAlert runs once a day (atHour(10).nearMinute(15), about 10:00-10:30 IST); before
    10:31 it creates ONE one-off trigger readerAlertFire with after(ms until 10:31) and returns; at or after 10:31 it
    dispatches at once. Weekdays only; a per-date flag means a re-run never dispatches twice."""
    js = apps_script()
    assert "everyMinutes" not in js
    ra = fn(js, "readerAlert")
    assert "if (!isWeekday_()) return;" in ra
    assert "if (alertDone_()) return;" in ra
    assert "minutesIst_() >= at" in ra and "var at = alertMinute_();" in ra and "fireReaderAlert_();" in ra
    assert "10 * 60 + 31" in fn(js, "alertMinute_")                       # 10-9: Jay's time is the default
    assert "deleteReaderAlertFire_();" in ra                              # never two one-offs pending
    assert "ScriptApp.newTrigger('readerAlertFire').timeBased().after(ms).create();" in ra
    assert "(at - minutesIst_()) * 60000" in ra and "secondsIst_() * 1000" in ra
    rf = fn(js, "readerAlertFire")
    assert rf.index("deleteReaderAlertFire_();") < rf.index("fireReaderAlert_();")   # cleans up its own trigger first
    assert "if (!isWeekday_()) return;" in rf
    fire = fn(js, "fireReaderAlert_")
    assert "if (alertDone_()) return;" in fire
    assert "if (dispatch_('health_check.yml', { trigger: 'timer', slot: 'reader_1030' }))" in fire
    assert "setProperty('READER_ALERT_DAY', today_())" in fire.split("if (dispatch_(")[1]
    assert "getProperty('READER_ALERT_DAY') === today_()" in fn(js, "alertDone_")
    cleanup = fn(js, "deleteReaderAlertFire_")
    assert "getHandlerFunction() === 'readerAlertFire'" in cleanup and "ScriptApp.deleteTrigger(t)" in cleanup


def test_install_creates_its_triggers_and_never_touches_another_project():
    """Nine daily triggers (limit 20 per user per script); on a weekday readerAlert adds one short-lived one-off
    (readerAlertFire) between about 10:00 and 10:31. install() deletes only this project's triggers whose handler is one
    of the script's own (getProjectTriggers is per project), so the Gemini reader's triggers, in its own Apps Script
    project (D93), are never touched."""
    js = apps_script()
    inst = fn(js, "install")
    names = re.findall(r"newTrigger\('(\w+)'\)", inst)
    assert names == ["marketDataMain", "marketDataRetry", "morningBackup", "morningWatch", "weeklySaturday", "healthCheck",
                     "readerAlert", "filingsNight", "filingsLate"]
    assert "function filingsEvening" not in js                              # Jay, 22 Dec 2026 (10b): three fetches a weekday
    assert "var OLD_HANDLERS = ['filingsEvening'];" in js                   # but install() still removes its trigger
    assert ".newTrigger('readerAlert').timeBased().atHour(10).nearMinute(15).everyDays(1).inTimezone(TZ).create()" in inst
    assert "HANDLERS.concat(OLD_HANDLERS).indexOf(t.getHandlerFunction()) >= 0" in inst and "ScriptApp.deleteTrigger(t)" in inst
    m = re.search(r"^var HANDLERS = \[([^\]]*)\];", js, flags=re.M)
    assert m and re.findall(r"'(\w+)'", m.group(1)) == names + ["readerAlertFire"]
    assert inst.count(".inTimezone(TZ)") == len(names)
    header = js.split("\nvar API")[0]
    assert f"{len(names)} triggers" in header and "readerAlertFire" in header and f"({len(names)} expected)" in inst
    assert "7 triggers" not in header
    for name in names + ["readerAlertFire"]:
        assert re.search(r"^function " + name + r"\(\)", js, flags=re.M), name
    assert "probeNse" not in inst                                          # the probes are never on a trigger


def test_filings_dispatches_and_the_workflow_takes_the_trigger():
    """D108 (3), audit findings 08-2 / 10-1, Jay's 10b: the outside timer dispatches filings_fetch.yml at about 21:30 and
    23:15 IST (the last one on Saturday and Sunday too: NSE's feed keeps only the current day), whatever the price job
    does; every window ends before midnight; the workflow shows the trigger in its run title and a cron run skips when a
    timer run has just succeeded."""
    js = apps_script()
    for name, weekdays_only in (("filingsNight", True), ("filingsLate", False)):
        f = fn(js, name)
        assert "dispatch_('filings_fetch.yml', { trigger: 'timer' })" in f and ("isWeekday_()" in f) is weekdays_only
    for h, m, name in ((21, 30, "filingsNight"), (23, 15, "filingsLate")):
        assert f"newTrigger('{name}').timeBased().atHour({h}).nearMinute({m})" in js and h * 60 + m + 15 < 24 * 60
    on = FILINGS_WF.split("\non:\n")[1].split("\npermissions:")[0]
    assert "workflow_dispatch:\n    inputs:\n      trigger:" in on and "options: [manual, timer]" in on
    assert "default: manual" in on
    rn = next(ln for ln in FILINGS_WF.splitlines() if ln.startswith("run-name:"))
    assert "trigger ${{ github.event_name == 'workflow_dispatch' && inputs.trigger || github.event_name }}" in rn
    gate = FILINGS_WF.split("- name: Skip the cron when the timer's late fetch already ran")[1].split("\n      - ")[0]
    assert "if: github.event_name == 'schedule'" in gate
    assert "trigger timer" in gate and "success" in gate and "skip=yes" in gate
    assert "fail open" in gate.lower()
    for step in ("Install the NSE equity symbol master", "Fetch, build and publish the NSE filings facts"):
        blk = FILINGS_WF.split(step)[1].split("\n      - ")[0]
        assert "if: steps.gate.outputs.skip != 'yes'" in blk, step


def filings_gate(tmp_path, monkeypatch, now, answer):
    """Runs the gate step's own Python at `now` with a stubbed API answer (a list of runs, or None = no network)."""
    import io
    import json as _json
    import urllib.request
    gate = FILINGS_WF.split("- name: Skip the cron when the timer's late fetch already ran")[1].split("\n      - ")[0]
    py = "\n".join(ln[10:] for ln in gate.split("<<'PY'\n")[1].split("\n          PY")[0].splitlines())

    def fake(req, timeout=0):
        if answer is None:
            raise OSError("no network")
        return io.BytesIO(_json.dumps({"workflow_runs": answer}).encode())
    out = tmp_path / "out"
    out.write_text("")
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    for k, v in (("GITHUB_REPOSITORY", "o/r"), ("GH_TOKEN", "x"), ("GITHUB_OUTPUT", str(out)), ("GATE_NOW", now.isoformat())):
        monkeypatch.setenv(k, v)
    exec(compile(py, "filings_fetch gate", "exec"), {})
    return out.read_text()


@pytest.mark.parametrize("h,m,expect", [(0, 5, "yes"), (3, 36, "yes"), (13, 33, "yes"), (19, 40, "yes"), (20, 59, "yes"),
                                        (21, 0, "no"), (21, 53, "no"), (23, 59, "no")])
def test_filings_cron_fetches_only_between_2100_and_midnight(tmp_path, monkeypatch, h, m, expect):
    """08-2: a cron that comes after midnight finds the evening's filings gone; one before 21:00 is too early
    (Jay's 10b: 21:30, 23:15 and the morning, nothing earlier)."""
    for answer in ([], None):
        assert filings_gate(tmp_path, monkeypatch, T("2026-12-17", h, m), answer) == f"skip={expect}\n"


@pytest.mark.parametrize("minutes", list(range(0, 24 * 60, 7)) + [5 * 60 + 52, 3 * 60 + 53, 3 * 60 + 46, 24 * 60 - 1])
def test_a_filings_cron_lands_before_midnight_whatever_its_delay(minutes):
    """GitHub delivered the 23:43 IST cron 3h46 to 5h52 late (17-19 Dec 2026), always after midnight."""
    landed = []
    for cron in crons(FILINGS_WF):
        mi, ho = cron.split()[:2]
        assert cron.split()[2:] == ["*", "*", "*"]
        for h in ho.split(","):
            t = dt.datetime(2026, 12, 15, int(h), int(mi), tzinfo=dt.timezone.utc).astimezone(IST) \
                + dt.timedelta(minutes=minutes)
            landed.append(t.strftime("%H:%M") >= "21:00")
    assert any(landed)


@pytest.mark.parametrize("title,ago_h,conclusion,expect", [
    ("filings-fetch slot late trigger timer", 1, "success", "yes"),
    ("filings-fetch slot late trigger timer", 2, "success", "no"),       # 08-2: that was the slot before
    ("filings-fetch slot late trigger timer", 4, "success", "no"),
    ("filings-fetch slot late trigger manual", 1, "success", "no"),      # a manual run does not stand in
    ("filings-fetch slot late trigger timer", 1, "failure", "no"),
    (None, 0, None, "no"),                                               # API fault: fail open
])
def test_filings_cron_gate_skips_only_after_a_recent_timer_success(tmp_path, monkeypatch, title, ago_h, conclusion,
                                                                     expect):
    """The gate step's own Python (run here with a stubbed API answer): inside the evening window skip=yes only for a
    successful timer run of the last 100 minutes (each timer slot has its own cron, 08-2); anything else, including any
    fault, gives skip=no (the fetch runs)."""
    now = T("2026-12-17", 23, 40)
    run_ = {"id": 7, "display_title": title, "conclusion": conclusion,
            "created_at": (now - dt.timedelta(hours=ago_h)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    assert filings_gate(tmp_path, monkeypatch, now, None if title is None else [run_]) == f"skip={expect}\n"


def test_market_data_run_name_shows_trigger():
    """G085: every market-data run title names its trigger (timer / manual / schedule), so a weekday timer run of each
    slot is visible in the Actions list and to the health check's timer_slots check."""
    rn = next(ln for ln in MD.splitlines() if ln.startswith("run-name:"))
    assert "trigger ${{ github.event_name == 'workflow_dispatch' && inputs.trigger || github.event_name }}" in rn
    assert rn.startswith('run-name: "market-data trigger ')


def test_health_check_inputs_trigger_and_slot():
    on = HEALTH_WF.split("\non:\n")[1].split("\npermissions:")[0]
    assert "trigger:" in on and "options: [manual, timer]" in on and "default: manual" in on
    assert "slot:" in on and "options: [daily, reader_1030]" in on and "default: daily" in on
    rn = next(ln for ln in HEALTH_WF.splitlines() if ln.startswith("run-name:"))
    assert "trigger ${{ github.event_name == 'workflow_dispatch' && inputs.trigger || github.event_name }}" in rn
    assert "slot ${{ github.event_name == 'workflow_dispatch' && inputs.slot || 'daily' }}" in rn
    # the reader slot is never cancelled by a pending daily record: its own concurrency group
    conc = HEALTH_WF.split("\nconcurrency:\n")[1].split("\njobs:")[0]
    assert "inputs.slot" in conc and "health-check" in conc
    assert '--slot "$SLOT"' in HEALTH_WF and "--timer-slots" in HEALTH_WF


def test_r1_read_only_probes_in_the_same_script():
    """Lead's addition (batch R.1 / plan C2): two read-only probes Jay runs once by hand. The six feed URLs are exactly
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
    assert "Step R.1 probe" in js


def test_weekly_slot_wording_matches_the_weekend_window():
    """G099 (B2-2): the workflow text says the weekly slot skips when a weekly run succeeded THIS WEEKEND (AUD-B-07),
    never "today" (fails on main)."""
    assert "skips if a weekly run succeeded today" not in DAILY
    assert "this weekend (Sat 00:00 - Mon 09:00 IST)" in DAILY
    assert "A weekend\n#                      run publishes no list" in DAILY


def test_health_check_slot_windows_match_the_script_install_times():
    """The health check's timer_slots windows (engine/ops/health_report.py) and the script's triggers cannot drift: every
    nearMinute slot's time +/-15 minutes lies inside its window, on the same workflow; readerAlert's window starts at
    10:30; and schedule_guard's slot list names the same times."""
    from ops import health_report as H
    inst = fn(apps_script(), "install")
    times = {n: (int(h), int(m)) for n, h, m in re.findall(r"newTrigger\('(\w+)'\).*?atHour\((\d+)\)\.nearMinute\((\d+)\)", inst)}
    assert len(times) == 9 and times["morningWatch"] == (11, 20)       # 08-8: reads GitHub, no slot of its own
    names = {"market_data_main": "marketDataMain", "market_data_retry": "marketDataRetry",
             "morning_backup": "morningBackup", "weekly_saturday": "weeklySaturday", "health_check": "healthCheck",
             "filings_night": "filingsNight", "filings_late": "filingsLate"}
    assert {s[0] for s in H.TIMER_SLOTS} == set(names) | {"reader_alert"}
    for slot, wf, _marker, _days, (h1, m1), (h2, m2) in H.TIMER_SLOTS:
        if slot == "reader_alert":                     # daily 10:15 +/-15, then a one-off at 10:31
            assert times["readerAlert"] == (10, 15) and (h1, m1) == (10, 30) and wf == "health_check.yml"
            continue
        h, m = times[names[slot]]
        t = h * 60 + m
        assert h1 * 60 + m1 <= t - 15 and t + 15 <= h2 * 60 + m2, slot
        assert f"function {names[slot]}()" in apps_script() and f"dispatch_('{wf}'" in fn(apps_script(), names[slot])
    sg = {f"{h:02d}:{m:02d}" for n, (h, m) in times.items() if n in ("marketDataMain", "marketDataRetry",
                                                                     "morningBackup", "weeklySaturday")}
    assert sg == {s[1] for v in g.TIMER_SLOTS.values() for s in v}


def test_dispatch_catches_a_fetch_exception_and_mails_once():
    """Q1b audit M6: UrlFetchApp.fetch can throw (DNS, timeout, quota): dispatch_ must mail and return false. The
    request sits in fetchRetry_ since 08-10; test_outside_timer_run.py runs both."""
    pre, post = fn(apps_script(), "fetchRetry_").split("UrlFetchApp.fetch", 1)
    assert "try {" in pre and "catch (e)" in post and "code: 'exception'" in post.split("catch (e)", 1)[1]
    body = fn(apps_script(), "dispatch_")
    assert "fetchRetry_(" in body and body.rstrip().endswith("return false;") and "mailOnce_(workflow, code," in body
