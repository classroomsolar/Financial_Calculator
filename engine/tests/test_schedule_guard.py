"""W2 reliable scheduling (Jay, 9 Dec 2026): trigger -> mode, the three "already ran" skip checks, and the
workflow wiring that uses them (.github/workflows/daily_run.yml, market_data.yml). Offline: the GitHub Actions
API answer and the market-data manifest are given as data."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import schedule_guard as g  # noqa: E402

WF = ENGINE.parent / ".github" / "workflows"
DAILY = (WF / "daily_run.yml").read_text(encoding="utf-8")
MD = (WF / "market_data.yml").read_text(encoding="utf-8")
CI = (WF / "ci.yml").read_text(encoding="utf-8")
IST = g.IST


def T(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


def utc(day, h, m=0):
    """An Actions API timestamp ("...Z") for an IST wall-clock time."""
    return T(day, h, m).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(i, mode, created, conclusion="success", started=None, event="workflow_dispatch"):
    return {"id": i, "display_title": f"daily-run mode {mode}", "conclusion": conclusion, "event": event,
            "created_at": created, "run_started_at": started or created}


def crons(text):
    return re.findall(r'^\s*- cron: "([^"]+)"', text, flags=re.M)


# ---------------------------------------------------------------- 1. mode per trigger
@pytest.mark.parametrize("event,schedule,inp,mode", [
    ("workflow_run", "", "", "evening"),                 # market-data completed -> evening
    ("schedule", "25 3 * * 1-5", "", "morning"),         # 08:55 IST fallback of the timer's backup (batch O, D215)
    ("schedule", "23,37 5 * * 1-5", "", "morning"),      # 10:53, 11:07 IST
    ("schedule", "57 3 * * 6", "", "weekly"),            # Saturday 09:27 IST fallback of the timer's 09:05
    ("workflow_dispatch", "", "morning", "morning"),     # the 09:30 reader's dispatch
    ("workflow_dispatch", "", "evening", "evening"),
    ("workflow_dispatch", "", "weekly", "weekly"),
])
def test_mode_per_trigger(event, schedule, inp, mode):
    assert g.resolve_mode(event, schedule, inp) == mode


@pytest.mark.parametrize("event,schedule,inp", [
    ("schedule", "0 2 * * 1-5", ""),                     # the removed 07:30 IST cron
    ("schedule", "0 18 * * 1-5", ""),                    # the removed 23:30 IST cron
    ("schedule", "15 5 * * 1-5", ""), ("schedule", "30 3 * * 6", ""),   # the crons moved in batch O
    ("workflow_dispatch", "", ""), ("workflow_dispatch", "", "Morning"), ("push", "", ""),
])
def test_unknown_triggers_are_errors_never_a_guess(event, schedule, inp):
    with pytest.raises(g.GuardError):
        g.resolve_mode(event, schedule, inp)


def test_every_daily_cron_in_the_workflow_has_a_mode_and_the_run_name_agrees():
    assert sorted(crons(DAILY)) == sorted(g.DAILY_CRONS)
    run_name = next(ln for ln in DAILY.splitlines() if ln.startswith("run-name:"))
    for cron, mode in g.DAILY_CRONS.items():
        assert f"github.event.schedule == '{cron}' && '{mode}'" in run_name
    assert "github.event_name == 'workflow_dispatch' && inputs.mode" in run_name
    assert "github.event_name == 'workflow_run' && 'evening'" in run_name
    assert g.run_mode({"display_title": "daily-run mode morning"}) == "morning"
    assert g.run_mode({"display_title": "daily-run"}) is None           # runs from before W2 never count


def test_only_backup_slots_check_for_an_earlier_run():
    assert g.skip_check_for("schedule", g.CRON_MORNING_BACKUP) == "morning"
    assert g.skip_check_for("workflow_run") == "evening"
    assert g.skip_check_for("schedule", g.CRON_WEEKLY) == "weekly"      # batch O: timer + cron -> one weekly run
    assert g.skip_check_for("workflow_dispatch") is None                # the reader's / Jay's dispatch always runs


# ---------------------------------------------------------------- 2. morning backup
NOW = T("2026-12-10", 10, 46)


def test_backup_skips_when_the_readers_morning_run_succeeded_today():
    runs = [run(1, "morning", utc("2026-12-10", 10, 31)), run(2, "evening", utc("2026-12-09", 19, 40))]
    gate = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 99, runs, "", NOW)
    assert gate["mode"] == "morning" and gate["run"] is False and gate["reason"].startswith("SKIP")


@pytest.mark.parametrize("runs,why", [
    ([], "no runs"),
    ([run(1, "morning", utc("2026-12-10", 10, 31), conclusion="failure")], "the reader's run failed"),
    ([run(1, "morning", utc("2026-12-09", 10, 31))], "yesterday's morning run"),
    ([run(1, "morning", utc("2026-12-10", 2, 5), event="schedule")], "a late slot delivered at 02:05 IST"),
    ([run(1, "evening", utc("2026-12-10", 9, 40))], "an evening run"),
    ([run(99, "morning", utc("2026-12-10", 10, 46), event="schedule")], "this run itself"),
    ([{"id": 1, "display_title": "daily-run", "conclusion": "success", "created_at": utc("2026-12-10", 10, 0)}],
     "a run without a mode in its name"),
])
def test_backup_runs_when_no_morning_run_succeeded_today(runs, why):
    gate = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 99, runs, "", NOW)
    assert gate["run"] is True and gate["reason"].startswith("RUN"), why


@pytest.mark.parametrize("hh,mm,day", [(0, 28, "2026-12-10"), (2, 5, "2026-12-10"), (7, 59, "2026-12-10"),
                                       (15, 31, "2026-12-10"), (23, 50, "2026-12-10")])
def test_backup_slot_delivered_outside_its_market_day_window_skips(hh, mm, day):
    """Real case, 9 Dec 2026: GitHub delivered the 10:45 IST slot at 00:28 IST on 10 Dec; it ran as a morning run
    and published a file for a day whose papers were not read yet. A late slot skips - with or without the API."""
    late = T(day, hh, mm)
    for runs in ([], None, [run(1, "morning", utc("2026-12-09", 11, 21))]):
        gate = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 99, runs, "", late)
        assert gate["mode"] == "morning" and gate["run"] is False and gate["reason"].startswith("SKIP"), (hh, runs)
        assert "late slot" in gate["reason"]


@pytest.mark.parametrize("hh,mm", [(8, 45), (8, 52), (10, 46), (13, 0), (15, 30)])
def test_backup_slot_inside_its_window_still_runs_when_nothing_ran(hh, mm):
    gate = g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 99, [], "", T("2026-12-10", hh, mm))
    assert gate["run"] is True and gate["reason"].startswith("RUN")


# ---------------------------------------------------------------- 2b. audit finding 08-1: GitHub's crons as a real fallback
# The 7 real deliveries of the 11:07 IST cron, 12-21 Dec 2026 (Actions API; findings/08.json 08-1), as (hours, minutes)
# after the slot's own time.
REAL_DELAYS = [(16, 42), (17, 37), (19, 52), (10, 39), (6, 15), (5, 57), (7, 50)]


def cron_times(cron, day):
    """Every IST start time of `cron` (UTC, plain minute / hour lists, a weekday range) on UTC date `day`."""
    mi, ho, _dom, _mon, dow = cron.split()
    lo, _, hi = dow.partition("-")
    if not int(lo) <= day.isoweekday() % 7 <= int(hi or lo):
        return []
    return [dt.datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=dt.timezone.utc).astimezone(IST)
            for h in ho.split(",") for m in mi.split(",")]


def morning_cron_runs(day, delay):
    """The schedule runs the gate lets through on IST date `day` when every morning cron comes `delay` late."""
    out = []
    for cron, mode in g.DAILY_CRONS.items():
        for back in range(3):
            for t in cron_times(cron, day - dt.timedelta(days=back)) if mode == "morning" else ():
                got = t + delay
                if got.date() == day and g.daily_gate("schedule", cron, "", 1, [], "", got)["run"]:
                    out.append(got)
    return sorted(out)


@pytest.mark.parametrize("delay", [dt.timedelta(hours=h, minutes=m) for h, m in REAL_DELAYS]
                         + [dt.timedelta(minutes=20 * k) for k in range(73)])
def test_a_github_cron_lands_in_the_morning_window_whatever_its_delay(delay):
    """Without the outside timer and its token a list must still be built: for every measured delay, and any delay from
    none to 24 hours, at least one cron of each weekday (Monday too) arrives in cron_from-15:30 IST."""
    for day in (dt.date(2026, 12, 14), dt.date(2026, 12, 15), dt.date(2026, 12, 18)):
        assert morning_cron_runs(day, delay), (day, delay)


def test_no_fallback_cron_runs_before_the_reader_or_at_the_weekend():
    for cron in [c for c, m in g.DAILY_CRONS.items() if m == "morning"]:
        for runs in ([], None):
            early = g.daily_gate("schedule", cron, "", 1, runs, "", T("2026-12-10", 8, 44))
            assert early["run"] is False and early["reason"].startswith("SKIP"), cron
            for day in ("2026-12-12", "2026-12-13"):
                assert g.daily_gate("schedule", cron, "", 1, runs, "", T(day, 11, 0))["run"] is False, (cron, day)
        assert g.needs_evidence("daily", "schedule", cron) is True
        done = [run(1, "morning", utc("2026-12-10", 10, 46))]
        assert g.daily_gate("schedule", cron, "", 9, done, "", T("2026-12-10", 11, 30))["run"] is False, cron
    # the timer and the retry may start from morning_from on
    assert g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", T("2026-12-10", 8, 0), trigger="retry",
                        attempt="2")["run"] is True


def test_a_cron_that_skipped_too_early_never_counts_as_the_mornings_list():
    """A gate-skipped run ends green with the same title. A fallback cron delivered at 08:33 IST skips (before cron_from);
    it must not make the timer's run, the retry and every later fallback believe that the list is out."""
    skipped = [run(1, "morning", utc("2026-12-10", 8, 33), event="schedule")]
    for ev, cron, trig in (("workflow_dispatch", "", "timer"), ("workflow_dispatch", "", "retry"),
                           ("schedule", g.CRON_MORNING_BACKUP, "")):
        gate = g.daily_gate(ev, cron, "morning" if not cron else "", 9, skipped, "", T("2026-12-10", 8, 46), trigger=trig)
        assert gate["run"] is True, (ev, trig)
    # a cron of cron_from or later that ended green did build the list, and a reader's or timer's run of 08:33 counts
    for done in (run(1, "morning", utc("2026-12-10", 8, 45), event="schedule"), run(1, "morning", utc("2026-12-10", 8, 33))):
        assert g.daily_gate("workflow_dispatch", "", "morning", 9, [done], "", T("2026-12-10", 10, 46), trigger="timer")["run"] is False


# ---------------------------------------------------------------- 2c. 05-12: the morning lock
@pytest.mark.parametrize("day,h,m,why", [("2026-12-24", 18, 5, "after the close"), ("2026-12-26", 10, 35, "Saturday"),
                                         ("2026-12-25", 10, 35, "a listed NSE holiday"), ("2026-12-24", 7, 29, "before the reader starts")])
def test_no_automatic_morning_run_outside_a_session_morning(day, h, m, why):
    """A morning run writes the paper ledger, so a reader's restart at 18:05, at the weekend or on a holiday must start
    nothing. gemini_import.py asks the same first; this is the second lock. Jay's own dispatch always runs."""
    now = T(day, h, m)
    for trig in ("reader", "timer", "retry"):
        for runs in ([], None):
            gate = g.daily_gate("workflow_dispatch", "", "morning", 9, runs, "", now, trigger=trig)
            assert gate["run"] is False and gate["reason"].startswith("SKIP"), (why, trig)
    assert g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 9, [], "", now)["run"] is False, why
    assert g.daily_gate("workflow_dispatch", "", "morning", 9, [], "", now, trigger="manual")["run"] is True


def test_reader_and_timer_run_in_one_morning():
    """One group (daily-run), so never at the same time. Reader first: the timer's run skips. Timer first (the papers came
    late): the reader's run follows, because only it has the day's news."""
    reader = [run(1, "morning", utc("2026-12-24", 10, 22))]
    assert g.daily_gate("workflow_dispatch", "", "morning", 9, reader, "", T("2026-12-24", 10, 46), trigger="timer")["run"] is False
    assert g.daily_gate("workflow_dispatch", "", "morning", 9, reader, "", T("2026-12-24", 10, 55), trigger="reader")["run"] is True


@pytest.mark.parametrize("mode,now", [("morning", T("2026-12-24", 11, 30)), ("evening", T("2026-12-23", 19, 40))])
def test_a_list_on_an_older_close_never_replaces_a_newer_one(mode, now):
    """A run that fell back to the last verified store (G272) can hold an older close than the live list."""
    def pub(live, new, status="FINAL"):
        return g.publish_check(mode, now, holidays=set(), live_status=status, live_close=live, new_close=new)
    for status in ("FINAL", "PROVISIONAL", None):
        r = pub("2026-12-23", "2026-12-22", status)
        assert r["publish"] is False and "older close" in r["reason"]
    assert pub("2026-12-22", "2026-12-23")["publish"] is True
    # nothing to compare with: the other rules decide, as before
    assert pub(None, "2026-12-23", None)["publish"] is True and pub("2026-12-22", None)["publish"] is True


def test_fallback_slots_between_1050_and_1230():
    slots = sorted(t.strftime("%H:%M") for c, m in g.DAILY_CRONS.items() if m == "morning"
                   for t in cron_times(c, dt.date(2026, 12, 15)) if t.date() == dt.date(2026, 12, 15))
    day = [t for t in slots if "10:50" <= t <= "12:30"]
    assert len(day) >= 4 and day[0] <= "11:00" and day[-1] >= "12:20", slots


def test_a_late_slot_never_blocks_the_reader_or_sir():
    late = T("2026-12-10", 0, 28)
    assert g.daily_gate("workflow_dispatch", "", "morning", 99, [], "", late)["run"] is True
    # AUD-B-07 (Audit B, 12 Dec 2026): a weekly slot delivered on a weekday (Thursday 00:28) belongs to no weekend
    # and skips; before, it ran and could publish over the morning list
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 99, [], "", late)["run"] is False


def test_api_not_readable_fails_open():
    assert g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 99, None, "", NOW)["run"] is True
    # an evening run after the close (10:46 is market hours: skipped since AUD-A-03, without any API)
    assert g.daily_gate("workflow_run", "", "", 99, None, "2026-12-10T14:00:00Z", T("2026-12-10", 20, 0))["run"] is True


def test_dispatch_never_skips_and_weekly_runs_when_no_weekly_ran_today():
    runs = [run(1, "morning", utc("2026-12-10", 10, 31))]
    assert g.daily_gate("workflow_dispatch", "", "morning", 99, runs, "", NOW)["run"] is True
    assert g.daily_gate("schedule", g.CRON_WEEKLY, "", 99, runs, "", T("2026-12-12", 9, 5))["run"] is True


# ---------------------------------------------------------------- 3. evening dedup (same store = same data_asof)
STORE_HEAD = utc("2026-12-10", 19, 20)          # the 19:00 run's VERIFIED-OK push


def test_second_evening_on_the_same_store_skips():
    """19:00 market-data -> evening run 1 succeeds; the 22:00 slot finds nothing to do (no push) but still completes
    with success -> evening run 2 must skip."""
    runs = [run(1, "evening", utc("2026-12-10", 19, 25), event="workflow_run")]
    gate = g.daily_gate("workflow_run", "", "", 2, runs, STORE_HEAD, T("2026-12-10", 22, 6))
    assert gate["mode"] == "evening" and gate["run"] is False and gate["reason"].startswith("SKIP")


@pytest.mark.parametrize("runs,why", [
    ([run(1, "evening", utc("2026-12-09", 19, 25))], "the last evening run used yesterday's store"),
    ([run(1, "evening", utc("2026-12-10", 19, 25), conclusion="failure")], "the first evening run failed"),
    ([run(1, "morning", utc("2026-12-10", 19, 25))], "a morning run is not an evening run"),
])
def test_evening_runs_when_the_store_is_new_or_the_last_one_failed(runs, why):
    gate = g.daily_gate("workflow_run", "", "", 2, runs, STORE_HEAD, T("2026-12-10", 22, 6))
    assert gate["run"] is True, why


def test_evening_unknown_store_head_runs():
    runs = [run(1, "evening", utc("2026-12-10", 19, 25))]
    assert g.daily_gate("workflow_run", "", "", 2, runs, "", T("2026-12-10", 22, 6))["run"] is True


def test_a_rerun_evening_records_nothing_twice():
    """Idempotence the dedup relies on when it fails open: test_step4a_pipeline::
    test_evening_orders_fill_at_the_next_open_and_never_earlier re-runs an evening run on the same store and
    asserts ledger_events == [] (order ids = signal date + side + symbol; fills only for pending orders)."""
    src = (ENGINE / "tests" / "test_step4a_pipeline.py").read_text(encoding="utf-8")
    assert 'again = run(e, now=T("2026-12-07", 21, 0), mode="evening", persist=True)' in src
    assert 'assert again["ledger_events"] == []' in src


# ---------------------------------------------------------------- 4. market-data 22:00 backup
def man(target, pending=()):
    return {"target_session": target, "pending": list(pending)}


def test_expected_session_is_holiday_aware():
    assert g.expected_session(T("2026-12-10", 22, 0)) == dt.date(2026, 12, 10)       # Thursday session
    assert g.expected_session(T("2026-12-25", 22, 0)) == dt.date(2026, 12, 24)       # Christmas: NSE holiday
    assert g.expected_session(T("2026-12-11", 2, 0)) == dt.date(2026, 12, 10)        # before data time: previous


def test_md_backup_skips_when_today_is_published():
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, man("2026-12-10"),
                              "market data VERIFIED-OK run 123", T("2026-12-10", 22, 3))
    assert gate["run"] is False and gate["expected_session"] == "2026-12-10"


def test_md_backup_on_a_holiday_skips_because_the_previous_session_is_published():
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, man("2026-12-24"),
                              "market data VERIFIED-OK run 123", T("2026-12-25", 22, 3))
    assert gate["run"] is False and gate["expected_session"] == "2026-12-24"


@pytest.mark.parametrize("manifest,subject,why", [
    (man("2026-12-09"), "market data VERIFIED-OK run 1", "the 19:00 run was missed: store still yesterday"),
    (man("2026-12-10"), "market data VERIFY-FAILED exit 4 run 1", "verify failed"),
    (man("2026-12-10"), "market data pass 3 run 1", "the 19:00 run stopped mid-way"),
    (man("2026-12-10", ["NTPC", "PFC"]), "market data VERIFIED-OK run 1", "symbols still pending"),
    (None, "market data VERIFIED-OK run 1", "manifest not readable"),
    ({}, "", "no store at all"),
])
def test_md_backup_runs_unless_today_is_fully_published(manifest, subject, why):
    gate = g.market_data_gate("schedule", g.CRON_MD_BACKUP, manifest, subject, T("2026-12-10", 22, 3))
    assert gate["run"] is True and gate["reason"].startswith("RUN"), why


@pytest.mark.parametrize("event,schedule", [("workflow_dispatch", ""), ("pull_request", "")])
def test_md_other_triggers_always_run(event, schedule):
    gate = g.market_data_gate(event, schedule, man("2026-12-10"), "market data VERIFIED-OK", T("2026-12-10", 19, 5))
    assert gate["run"] is True


def test_cli_emits_github_output_lines(tmp_path, capsys):
    p = tmp_path / "runs.json"
    p.write_text(json.dumps({"workflow_runs": [run(1, "morning", utc("2026-12-10", 10, 31))]}))
    assert g.main(["daily-gate", "--event", "schedule", "--schedule", g.CRON_MORNING_BACKUP, "--run-id", "9",
                   "--runs", str(p), "--now", NOW.isoformat()]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "mode=morning" in out and "run=false" in out and any(x.startswith("reason=SKIP") for x in out)
    assert g.main(["daily-gate", "--event", "schedule", "--schedule", "0 2 * * 1-5"]) == 2      # red, never a guess
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps(man("2026-12-10")))
    assert g.main(["market-data-gate", "--event", "schedule", "--schedule", g.CRON_MD_BACKUP, "--manifest", str(m),
                   "--head-subject", "market data VERIFIED-OK run 5", "--now", T("2026-12-10", 22, 1).isoformat()]) == 0
    assert "run=false" in capsys.readouterr().out.splitlines()


# ---------------------------------------------------------------- 5. workflow wiring
def test_daily_run_triggers():
    on = DAILY.split("\non:\n")[1].split("\npermissions:")[0]
    assert "workflow_run:\n    workflows: [market-data]\n    types: [completed]\n    branches: [main]" in on
    # 03:25 UTC = 08:55 IST weekdays; Sat 09:27 IST; the other morning fallbacks: audit finding 08-1
    assert sorted(crons(on)) == sorted(["25 3 * * 1-5", "57 3 * * 6", "23,37 5 * * 1-5", "7,37,57 6 * * 1-5",
                                        "27 2 * * 1-5", "27 8,11,14,17,20,23 * * 0-4"])
    assert "0 2 * * 1-5" not in crons(DAILY) and "0 18 * * 1-5" not in crons(DAILY)
    assert "workflow_dispatch:" in on and "options: [morning, evening, weekly]" in on
    assert "options: [manual, reader, timer, retry]" in on and "default: manual" in on
    assert "name: market-data\n" in MD                                    # the workflow_run target name exists


def test_evening_only_after_a_successful_market_data_run_on_main():
    gate = DAILY.split("\n  gate:\n")[1].split("\n    runs-on:")[0]
    assert "github.event.workflow_run.conclusion == 'success'" in gate
    assert "github.event.workflow_run.head_branch == 'main'" in gate
    assert "github.event.workflow_run.event != 'pull_request'" in gate
    assert "needs: gate\n    if: needs.gate.outputs.run == 'true'" in DAILY
    assert "actions: read" in DAILY and 'actions/workflows/daily_run.yml/runs?per_page=100' in DAILY
    assert "--run-id \"$GITHUB_RUN_ID\"" in DAILY


def test_market_data_backup_cron_and_skip_job():
    # 19:27 and 22:27 IST weekdays; since 07-1 also Sat 08:03, Sun 18:57, Mon 07:33 IST (test_weekend_retry.py)
    assert sorted(crons(MD)) == sorted([g.CRON_MD_MAIN, g.CRON_MD_BACKUP, *g.MD_WEEKEND_CRONS])
    gate = MD.split("\n  gate:\n")[1].split("\n  data:\n")[0]
    assert 'python engine/ops/schedule_guard.py market-data-gate --event "$EVENT" --schedule "$SCHED"' in gate
    assert "needs-evidence --workflow market-data" in gate and "--filter=blob:none" in gate
    assert '--trigger "$TRIGGER"' in gate and "TRIGGER: ${{ inputs.trigger }}" in gate
    assert "git push" not in gate and "contents: read" in gate               # the gate never writes
    assert "\n  data:\n    needs: gate\n    if: needs.gate.outputs.run == 'true'" in MD
    # the Step 4A weekly quality-list refresh and the publish guards stay in the data job
    data = MD.split("\n  data:\n")[1]
    assert "- name: Quality lists weekly refresh" in data and "PUBLISH:" in data


def test_skip_strings_in_the_workflows_match_the_guard():
    # batch O: the workflows ask the guard itself which triggers need evidence (no cron string typed twice)
    assert "schedule_guard.py needs-evidence --workflow daily" in DAILY
    assert "schedule_guard.py needs-evidence --workflow market-data" in MD
    for cron in g.DAILY_CRONS:
        assert f'- cron: "{cron}"' in DAILY
    for cron in g.MD_CRONS:
        assert f'- cron: "{cron}"' in MD


def test_failures_stay_red():
    """No `|| true` on a real step: a failed run is red, so GitHub sends its failure notification."""
    for text in (DAILY,):
        for ln in text.splitlines():
            if "|| true" in ln and not ln.lstrip().startswith("#"):
                pytest.fail(f"|| true in daily_run.yml: {ln}")
    for step in ("python -m pytest -q $SMOKE_TESTS", "python engine/run_daily.py --dry-run"):
        i = DAILY.index(step)
        assert 'test "${PIPESTATUS[0]}" -eq 0' in DAILY[i:i + 200], step
    assert "exit $rc" in DAILY.split("- name: Build latest.json")[1].split("- name:")[0]
    for wf in (DAILY, MD):                                                  # gate output via a file, not a pipe
        assert "> /tmp/gate.txt" in wf and "| tee -a \"$GITHUB_OUTPUT\"" not in wf


def test_daily_smoke_subset_exists_and_full_suite_stays_in_ci():
    smoke = DAILY.split("SMOKE_TESTS: >-")[1].split("    steps:")[0].split()
    assert smoke and all((ENGINE.parent / f).is_file() for f in smoke)
    assert "engine/tests/test_schedule_guard.py" in smoke and "engine/tests/test_decision_latest21.py" in smoke
    assert "python -m pytest -q -rsfE -n 4 --dist loadfile > pytest.txt" in CI and "pull_request: {}" in CI and "branches: [main]" in CI


def test_stale_morning_data_shows_the_no_new_buys_banner():
    """Item 4 of W2, as corrected by the audit of 9 Dec 2026 (WEB-02): the "Stale data - no new buys" banner is
    decided by the pure function wealth_core.js freshnessView (node tests + shared vectors `freshness`). A file is
    stale when the engine says so, when its closes are older than the expected session, or when it is at least one
    session behind; "not generated today" alone is NOT stale (it was wrong every morning until the run landed, all
    weekend, and for a Saturday weekly file read on Monday). When the day's morning run has not landed, the evening
    file is shown with a calm note (awaiting_morning_run). The engine side (a store behind the expected session ->
    freshness.no_new_buys STALE_DATA) is test_decision_faults::test_stale_store_means_no_new_buys."""
    js = (ENGINE.parent / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    core = (ENGINE.parent / "website" / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    fresh = js.split("function freshness()")[1].split("function noNewBuys()")[0]
    assert "W.freshnessView(S.real, nowIst(), { loadError: S.realErr, times: S.times })" in fresh          # 09-11: the clock, not only the day
    view = core.split("function freshnessView(latest, nowIst, opts)")[1].split("function papersSummary")[0]
    assert "asof < ps.expected_session" in view                               # closes older than expected
    assert "f && f.is_stale" in view                                          # engine says stale
    assert "older than the last completed session" in view                    # at least one session behind
    assert "vf.session_date >= today" in view and "out.awaiting_morning_run" in view
    assert "if (f.stale) r.push('STALE_DATA');" in js                          # no new buys
    assert "Stale data - no new buys</b>" in js
    faults = (ENGINE / "tests" / "test_decision_faults.py").read_text(encoding="utf-8")
    assert "def test_stale_store_means_no_new_buys" in faults
