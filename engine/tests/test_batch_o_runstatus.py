"""Batch O, step O.2 (decision 18): a failed or killed morning run -> website/data/run_status.json names the failed
step and the retry time; ONE automatic retry (attempt 2) that can never loop; the 11:07 fallback still runs when no
morning run succeeded. Includes the "killed run" fault test: a step failure is simulated through the workflow's own
recorder script, the helper writes the status file, and the website's pure function renders the banner from it."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import run_status as rs  # noqa: E402
from ops import schedule_guard as g  # noqa: E402

DAILY = (REPO / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
IST = rs.IST


def T(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


def job(name):
    """The job's text without comment lines (a comment above the next job belongs to that job)."""
    text = re.split(r"\n  [a-z-]+:\n", DAILY.split(f"\n  {name}:\n", 1)[1], maxsplit=1)[0]
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


# ---------------------------------------------------------------- the helper
def test_first_failure_gets_one_retry_five_minutes_later():
    doc, retry = rs.failure_status("morning", "Build latest.json (real sources, schema 2.1)", "failure", "1",
                                   T("2026-12-11", 10, 36))
    assert retry is True
    assert doc == {"schema": "run_status 1", "status": "FAILED", "mode": "morning",
                   "failed_step": "Build latest.json (real sources, schema 2.1)",
                   "failed_at_ist": "2026-12-11T10:36+05:30", "retry_at_ist": "2026-12-11T10:41+05:30",
                   "attempt": 1, "max_attempts": 2, "note": doc["note"]}
    assert "10:41 IST" in doc["note"]


def test_the_retry_never_loops():
    doc, retry = rs.failure_status("morning", "Mode", "failure", "2", T("2026-12-11", 10, 46))
    assert retry is False and doc["retry_at_ist"] is None and doc["attempt"] == 2
    assert "no more automatic retries" in doc["note"] and "09:06 IST" in doc["note"]
    with pytest.raises(rs.StatusError):
        rs.failure_status("morning", "Mode", "failure", "3", T("2026-12-11", 10, 46))
    # and the gate refuses an attempt 3 dispatch outright
    with pytest.raises(g.GuardError):
        g.norm_attempt("3")


@pytest.mark.parametrize("h,m", [(15, 27), (16, 0), (7, 54), (23, 58)])
def test_no_retry_outside_the_morning_window(h, m):
    doc, retry = rs.failure_status("morning", "Mode", "failure", "1", T("2026-12-11", h, m))
    assert retry is False and doc["retry_at_ist"] is None and "outside the morning window" in doc["note"]


def test_killed_run_without_a_step_name_and_unknown_failures():
    assert rs.failure_status("morning", "", "cancelled", "1", T("2026-12-11", 10, 36))[0]["failed_step"] == rs.KILLED
    assert rs.failure_status("morning", None, "failure", "1", T("2026-12-11", 10, 36))[0]["failed_step"] == rs.UNKNOWN


def test_only_a_morning_run_writes_the_status():
    for mode in ("evening", "weekly", ""):
        with pytest.raises(rs.StatusError):
            rs.failure_status(mode, "Mode", "failure", "1", T("2026-12-11", 10, 36))


def test_the_status_file_is_public_safe():
    doc, _ = rs.failure_status("morning", "Build <script>x</script> ABCDE1234F 9876543210 a@b.co " + "x" * 200,
                               "failure", "1", T("2026-12-11", 10, 36))
    assert set(doc) == set(rs.ALLOWED_KEYS)
    assert len(doc["failed_step"]) <= rs.STEP_MAX and "<" not in doc["failed_step"] and "@" not in doc["failed_step"]
    assert "9876543210" not in doc["failed_step"]
    with pytest.raises(rs.StatusError):
        rs.check_public_safe({**doc, "holdings": []})
    with pytest.raises(rs.StatusError):
        rs.check_public_safe({**doc, "note": "PAN ABCDE1234F"})
    committed = json.loads((REPO / "website" / "data" / "run_status.json").read_text(encoding="utf-8"))
    rs.check_public_safe(committed)
    # audit finding 08-3: the first real failed morning run, or the PF-1 rehearsal, leaves a FAILED record on main; that
    # must not turn CI red for every later pull request
    assert committed["status"] in ("NONE", "FAILED")


def test_cli_prints_github_output_lines(tmp_path, capsys):
    out = tmp_path / "run_status.json"
    assert rs.main(["failure", "--mode", "morning", "--failed-step", "Push paper ledger", "--result", "failure",
                    "--attempt", "1", "--now", T("2026-12-11", 10, 36).isoformat(), "--out", str(out)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "retry=true" in lines and "retry_wait_s=300" in lines and "retry_at_ist=2026-12-11T10:41+05:30" in lines
    assert json.loads(out.read_text())["failed_step"] == "Push paper ledger"
    assert rs.main(["failure", "--mode", "evening", "--out", str(out)]) == 2


# ---------------------------------------------------------------- the retry goes through the gate
def test_retry_dispatch_is_gated_like_the_backup_and_the_backup_still_runs_after_a_failure():
    failed = [{"id": 1, "display_title": "daily-run mode morning trigger reader attempt 1", "conclusion": "failure",
               "created_at": "2026-12-11T05:00:00Z", "event": "workflow_dispatch"}]
    retry = g.daily_gate("workflow_dispatch", "", "morning", 2, failed, "", T("2026-12-11", 10, 41),
                         trigger="retry", attempt="2")
    assert retry["run"] is True and retry["attempt"] == 2 and retry["trigger"] == "retry"
    # the 10:45 timer / 11:07 cron still run when no morning run succeeded (a failed one does not count)
    assert g.daily_gate("workflow_dispatch", "", "morning", 3, failed, "", T("2026-12-11", 10, 46),
                        trigger="timer")["run"] is True
    assert g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 3, failed, "", T("2026-12-11", 11, 8))["run"] is True
    # a retry that finds a morning run succeeded meanwhile skips
    ok = failed + [{"id": 5, "display_title": "daily-run mode morning trigger timer attempt 1", "conclusion": "success",
                    "created_at": "2026-12-11T05:16:00Z", "event": "workflow_dispatch"}]
    assert g.daily_gate("workflow_dispatch", "", "morning", 6, ok, "", T("2026-12-11", 10, 50),
                        trigger="retry", attempt="2")["run"] is False
    with pytest.raises(g.GuardError):
        g.daily_gate("workflow_dispatch", "", "evening", 6, ok, "", T("2026-12-11", 10, 50), trigger="retry")


# ---------------------------------------------------------------- the workflow wiring
def test_on_failure_job_wiring():
    j = job("on-failure")
    assert "needs: [gate, run]" in j
    assert "always() && needs.gate.outputs.mode == 'morning'" in j
    assert "(needs.run.result == 'failure' || needs.run.result == 'cancelled')" in j      # killed runs too
    assert "      contents: write" in j and "      actions: write" in j
    assert "python engine/ops/run_status.py failure --mode morning" in j
    assert "git add website/data/run_status.json" in j and "git push -q origin HEAD:main" in j
    assert "if: steps.st.outputs.retry == 'true'" in j
    assert "gh workflow run daily_run.yml" in j and "-f trigger=retry -f attempt=2" in j
    assert "GH_TOKEN: ${{ github.token }}" in j and "secrets." not in j
    # only this job and job run may write; the gate reads only
    gate = job("gate")
    assert "actions: write" not in gate and "contents: write" not in gate
    run = job("run")
    assert "actions: write" not in run
    assert "failed_step: ${{ steps.failed.outputs.step }}" in run


def recorder_script():
    blk = DAILY.split("      - name: Record the failed step\n")[1].split("\n      # OPS-09")[0]
    body = blk.split("        run: |\n")[1]
    return "\n".join(ln[10:] for ln in body.splitlines())


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_killed_run_fault_test_end_to_end(tmp_path):
    """Fault test: the Build step goes red (outcomes as GitHub would pass them) -> the recorder names it -> the helper
    writes run_status.json -> the website's runStatusView shows the banner with the step and the retry time."""
    out_file = tmp_path / "gh_output"
    env = {**os.environ, "GITHUB_OUTPUT": str(out_file), "O_CHECKOUT": "success", "O_PYTHON": "success",
           "O_MODE": "success", "O_SMOKE": "success", "O_BRANCHES": "success", "O_BUILD": "failure",
           "O_VALIDATE": "", "O_LEDGER": "", "O_COMMIT": ""}
    r = subprocess.run(["bash", "-e", "-c", recorder_script()], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    step = out_file.read_text().strip().split("step=", 1)[1]
    assert step == "Build latest.json (real sources, schema 2.1)"
    status = tmp_path / "run_status.json"
    assert rs.main(["failure", "--mode", "morning", "--failed-step", step, "--result", "failure", "--attempt", "1",
                    "--now", T("2026-12-11", 10, 36).isoformat(), "--out", str(status)]) == 0
    doc = json.loads(status.read_text())
    assert doc["failed_step"] == step and doc["retry_at_ist"] == "2026-12-11T10:41+05:30"
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available for the website half")
    js = ("const W = require(process.argv[1]); const rs = JSON.parse(process.argv[2]);"
          "const v = W.runStatusView(rs, {generated_at_ist: '2026-12-10T19:40:00+05:30'}, '2026-12-11');"
          "console.log(JSON.stringify(v));")
    r = subprocess.run([node, "-e", js, str(REPO / "website" / "assets" / "wealth_core.js"), json.dumps(doc)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    v = json.loads(r.stdout)
    assert v["show"] is True and "Failed step: Build latest.json" in v["text"] and "Automatic retry at 10:41 IST" in v["text"]
    # a killed run (timeout): the recorder never ran, so the step is empty and the result is cancelled
    assert rs.main(["failure", "--mode", "morning", "--failed-step", "", "--result", "cancelled", "--attempt", "2",
                    "--now", T("2026-12-11", 10, 50).isoformat(), "--out", str(status)]) == 0
    r = subprocess.run([node, "-e", js, str(REPO / "website" / "assets" / "wealth_core.js"), status.read_text()],
                       capture_output=True, text=True)
    v = json.loads(r.stdout)
    assert v["show"] is True and "run killed or cancelled" in v["text"] and "No automatic retry left" in v["text"]


def test_today_page_reads_the_status_file_and_shows_the_banner():
    app = (REPO / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "getJson('data/run_status.json')" in app
    assert "W.runStatusView(S.runStatus, S.real, todayIst())" in app and 'id="runStatusBanner"' in app
    assert "tm('run_status_failed')" in app
    gl = json.loads((REPO / "website" / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    assert "run_status_failed" in gl and "code_constant_out_of_date" in gl and "code_session_check" in gl


# ---------------------------------------------------------------- PF-1 (G091): the planted failure for the rehearsal
def _gate(event="workflow_dispatch", trigger="manual", attempt="1", mode="morning", simulate="true", schedule=""):
    return g.daily_gate(event, schedule, mode if event == "workflow_dispatch" else "", 7, [], "",
                        T("2026-12-18", 9, 20), trigger=trigger, attempt=attempt, simulate_failure=simulate)


def test_simulate_failure_honoured_for_a_manual_first_attempt_morning_run():
    r = _gate()
    assert r["simulate"] is True and r["run"] is True and r["mode"] == "morning"
    assert "planted failure" in r["simulate_note"].lower()
    # off by default / when the input is false or empty
    for off in ("", "false", "False", None):
        assert _gate(simulate=off)["simulate"] is False


def test_simulate_failure_refused_for_timer_reader_schedule():
    for trig in ("timer", "reader"):
        r = _gate(trigger=trig)
        assert r["simulate"] is False and "refused" in r["simulate_note"].lower() and trig in r["simulate_note"]
    r = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 7, [], "", T("2026-12-18", 11, 8), simulate_failure="true")
    assert r["simulate"] is False and "refused" in r["simulate_note"].lower()
    r = g.daily_gate("workflow_run", "", "", 7, [], "", T("2026-12-17", 19, 40), simulate_failure="true")
    assert r["simulate"] is False
    # only the morning run has the banner path: evening / weekly refuse too
    for mode in ("evening", "weekly"):
        assert _gate(mode=mode)["simulate"] is False
    # the workflow wires the input with default false and the refusal comes from the gate
    assert re.search(r"simulate_failure:\n(?:        .*\n)*?        type: boolean\n        default: false", DAILY)
    assert "SIMULATE: ${{ inputs.simulate_failure }}" in job("gate")


def test_simulate_failure_ignored_on_retry_attempt_2():
    r = _gate(trigger="retry", attempt="2")
    assert r["simulate"] is False and r["run"] is True and "attempt 2" in r["simulate_note"]
    # a manual dispatch that claims attempt 2 is ignored too: only attempt 1 is ever planted
    assert _gate(trigger="manual", attempt="2")["simulate"] is False
    # the automatic retry is dispatched with explicit inputs and no simulate input
    assert "-f mode=morning -f trigger=retry -f attempt=2" in job("on-failure")
    assert "simulate_failure" not in job("on-failure")


def test_simulate_failure_step_is_first_and_before_any_write():
    run = job("run")
    steps = re.split(r"\n      - ", run.split("    steps:\n", 1)[1])
    assert steps[0].lstrip(" -").startswith("name: Planted failure (PF-1 rehearsal)")
    first = steps[0]
    assert "if: needs.gate.outputs.simulate == 'true'" in first and "exit 1" in first
    assert "git push" not in first and "secrets." not in first
    assert "simulate: ${{ steps.gate.outputs.simulate }}" in job("gate")
    # the failed-step recorder names it, so run_status.json and the banner say what failed
    assert "O_SIMULATE: ${{ steps.planted.outcome }}" in DAILY and "O_SIMULATE:Planted failure (PF-1 rehearsal)" in DAILY


def test_planted_failure_flows_into_the_banner_and_the_retry():
    doc, retry = rs.failure_status("morning", "Planted failure (PF-1 rehearsal)", "failure", "1", T("2026-12-18", 9, 21))
    assert retry is True and doc["failed_step"] == "Planted failure (PF-1 rehearsal)" and doc["attempt"] == 1
    assert doc["retry_at_ist"] == "2026-12-18T09:26+05:30"
    rs.check_public_safe(doc)
    # the retry (attempt 2, trigger retry) goes through the gate and is never a planted failure
    r = g.daily_gate("workflow_dispatch", "", "morning", 8, [], "", T("2026-12-18", 9, 26), trigger="retry", attempt="2")
    assert r["run"] is True and r["simulate"] is False
