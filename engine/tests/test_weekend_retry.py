"""07-1 part 2 (audit 22 Dec 2026): when the week's last session could not be verified in its own evening, the price job
tries again on Saturday, Sunday and early Monday; the evening run follows a recovered store and, when the Saturday weekly
run used an older store, one more weekly run. A good Friday changes nothing. Offline: gate decisions and workflow text."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import schedule_guard as g  # noqa: E402

MD = (ENGINE.parent / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
IST = g.IST
FRI = "2026-12-18"
MAN = {"target_session": FRI, "pending": [], "no_bar_for_target": [], "no_bar_limit": 15}
BAD, OK = "market data VERIFY-FAILED exit 4 run 1", "market data VERIFIED-OK run 2"
SLOTS = {g.CRON_MD_SAT: "2026-12-19T08:03", g.CRON_MD_SUN: "2026-12-20T18:57", g.CRON_MD_MON: "2026-12-21T07:33"}


def T(x):
    return dt.datetime.fromisoformat(x).replace(tzinfo=IST)


def md(cron, when, subject, man=MAN):
    return g.market_data_gate("schedule", cron, man, subject, T(when))


def weekly_run(when, i=9, conclusion="success"):
    return {"id": i, "conclusion": conclusion, "display_title": "daily-run mode weekly trigger timer attempt 1",
            "created_at": T(when).isoformat()}


def follow(when, verified_at, runs, man=MAN, subject=OK):
    return g.weekly_followup(T(when), man, f"{T(verified_at).isoformat()}\t{subject}\n", runs)


def test_the_weekend_crons_are_known_and_fire_at_the_named_times():
    crons = re.findall(r'^\s*- cron: "([^"]+)"', MD, flags=re.M)
    assert sorted(crons) == sorted(g.MD_CRONS) and set(SLOTS) == set(g.MD_WEEKEND_CRONS) <= set(crons)
    for cron, when in SLOTS.items():
        m, h, _, _, dow = cron.split()
        t = T(when).astimezone(dt.timezone.utc)
        assert (t.minute, t.hour, (t.weekday() + 1) % 7) == (int(m), int(h), int(dow))
        assert g.market_data_gated("schedule", cron) and g.needs_evidence("market-data", "schedule", cron)


@pytest.mark.parametrize("cron", list(SLOTS))
def test_a_bad_friday_is_tried_again_and_a_good_one_is_left_alone(cron):
    assert md(cron, SLOTS[cron], BAD)["run"] is True
    assert md(cron, SLOTS[cron], "market data pass 3 run 1")["run"] is True
    assert md(cron, SLOTS[cron], OK)["run"] is False                        # also: the second of two doubled slots
    assert md(cron, SLOTS[cron], BAD, {**MAN, "target_session": "2026-12-17"})["run"] is True     # Friday never fetched


@pytest.mark.parametrize("cron,when,runs", [
    (g.CRON_MD_SAT, "2026-12-19T20:15", True),      # 12 hours late: still the weekend
    (g.CRON_MD_SUN, "2026-12-21T06:50", True),      # 12 hours late: before Monday's open
    (g.CRON_MD_MON, "2026-12-21T09:20", False),     # in market hours
    (g.CRON_MD_MON, "2026-12-21T16:10", False),     # after Monday's close, before NSE's day file: Monday's own slots do it
    (g.CRON_MD_SAT, "2026-12-22T19:40", False),     # days late
])
def test_a_late_weekend_slot_is_harmless(cron, when, runs):
    assert md(cron, when, BAD)["run"] is runs


def test_a_weekday_slot_delivered_on_the_weekend_still_works_and_the_weekday_slots_are_unchanged():
    assert md(g.CRON_MD_BACKUP, "2026-12-19T03:10", BAD)["run"] is True
    assert md(g.CRON_MD_MAIN, "2026-12-21T19:27", OK)["run"] is True        # Monday evening expects Monday
    # a Monday holiday (list given as data): the slot still belongs to the weekend span
    assert g._weekend_gap(T("2027-01-25T07:33"), {"2027-01-25"}) is not None


def test_after_a_recovery_the_evening_run_goes_and_fridays_list_stays_live():
    """D62 holds in both cases; the orders carry their real recording time and fill at Monday's open."""
    for when in ("2026-12-19T08:25", "2026-12-20T19:20", "2026-12-21T07:55"):
        now = T(when)
        store_time = (now - dt.timedelta(minutes=2)).isoformat()
        assert g.daily_gate("workflow_run", "", "", "5", [], store_time, now)["run"] is True
        assert g.publish_check("evening", now)["publish"] is False
        assert g.publish_check("weekly", now)["publish"] is False
        from decision import pipeline
        from decision.calendar import load_holidays

        class Ledger:
            events = []

            @staticmethod
            def has_order(_):
                return False
        out = pipeline.orders_to_record("evening", [{"order_id": "x", "rule": "BUY", "signal_date": "2026-12-18",
                                                    "execute_date": "2026-12-21"}],
                                        Ledger, now, load_holidays())
        assert out[0]["execute_date"] == "2026-12-21" and out[0]["recorded_ist"] == now.isoformat(timespec="seconds")
    done = {"id": 1, "conclusion": "success", "display_title": "daily-run mode evening trigger workflow_run",
            "created_at": T("2026-12-18T19:40").isoformat()}
    # good Friday: the evening run is not repeated by the weekend slots' (skipped, green) runs
    assert g.daily_gate("workflow_run", "", "", "5", [done], T("2026-12-18T19:25").isoformat(), T("2026-12-19T08:10"))["run"] is False


# ---------------------------------------------------------------- the weekly run after a recovery
def test_weekly_follows_only_when_it_ran_on_an_older_store():
    sat = [weekly_run("2026-12-19T09:06")]
    assert follow("2026-12-20T19:20", "2026-12-20T19:18", sat)["dispatch"] is True          # recovered on Sunday
    assert follow("2026-12-19T12:20", "2026-12-19T12:18", sat)["dispatch"] is True          # late Saturday slot
    assert follow("2026-12-21T07:50", "2026-12-20T19:18", sat + [weekly_run("2026-12-20T19:21")])["dispatch"] is False
    # recovered at 08:20 on Saturday: the 09:05 / 09:27 weekly slots follow by themselves
    assert follow("2026-12-19T08:22", "2026-12-19T08:20", [])["dispatch"] is False
    # ... but when they never came (or failed), the next slot sees it
    assert follow("2026-12-20T18:58", "2026-12-19T08:20", [weekly_run("2026-12-19T09:06", conclusion="failure")])["dispatch"] is True


def test_a_good_friday_never_starts_an_extra_weekly_run():
    ok_fri = "2026-12-18T19:24"
    assert follow("2026-12-18T19:26", ok_fri, [weekly_run("2026-12-12T09:05")])["dispatch"] is False
    assert follow("2026-12-19T08:05", ok_fri, [weekly_run("2026-12-12T09:05")])["dispatch"] is False
    for when in ("2026-12-19T12:00", "2026-12-20T18:58", "2026-12-21T07:34"):
        assert follow(when, ok_fri, [weekly_run("2026-12-19T09:06")])["dispatch"] is False


@pytest.mark.parametrize("kw", [
    {"subject": BAD}, {"subject": "market data pass 2 run 7"}, {"man": None},
    {"man": {**MAN, "target_session": "2026-12-17"}}, {"runs": None}, {"when": "2026-12-21T16:10"},
])
def test_no_weekly_run_without_proof(kw):
    a = {"when": "2026-12-20T19:20", "verified_at": "2026-12-20T19:18", "runs": [weekly_run("2026-12-19T09:06")], **kw}
    assert follow(**a)["dispatch"] is False


def test_a_past_members_commit_on_top_does_not_hide_the_verified_store():
    log = (f"{T('2026-12-20T19:30').isoformat()}\tpast_members pass 1 run 8; live store files unchanged from abc (VERIFIED-OK)\n"
           f"{T('2026-12-20T19:18').isoformat()}\t{OK}\n")
    assert g.weekly_followup(T("2026-12-21T07:40"), MAN, log, [weekly_run("2026-12-20T19:25")])["dispatch"] is False
    assert g.weekly_followup(T("2026-12-21T07:40"), MAN, log, [weekly_run("2026-12-19T09:05")])["dispatch"] is True


def test_cli_prints_the_decision(tmp_path, capsys):
    (tmp_path / "m.json").write_text(json.dumps(MAN))
    (tmp_path / "log.txt").write_text(f"{T('2026-12-20T19:18').isoformat()}\t{OK}\n")
    (tmp_path / "runs.json").write_text(json.dumps({"workflow_runs": [weekly_run("2026-12-19T09:06")]}))
    assert g.main(["weekly-followup", "--manifest", str(tmp_path / "m.json"), "--store-log", str(tmp_path / "log.txt"),
                   "--runs", str(tmp_path / "runs.json"), "--now", "2026-12-20T19:20:00+05:30"]) == 0
    assert "dispatch=true" in capsys.readouterr().out
    assert g.main(["market-data-gate", "--event", "schedule", "--schedule", g.CRON_MD_SAT, "--now",
                   "2026-12-19T08:03:00+05:30"]) == 0
    assert "weekend=true" in capsys.readouterr().out


def test_workflow_job_can_never_turn_the_price_job_red_or_run_on_a_pull_request():
    yaml = pytest.importorskip("yaml")
    job = yaml.safe_load(MD)["jobs"]["weekly-followup"]
    assert job["continue-on-error"] is True and job["needs"] == ["gate", "data", "all-companies"]
    assert job["permissions"] == {"contents": "read", "actions": "write"}
    for part in ("github.event_name != 'pull_request'", "github.ref == 'refs/heads/main'",
                 "needs.gate.outputs.weekend == 'true'", "needs.data.result == 'success' || needs.data.result == 'skipped'"):
        assert part in job["if"], part
    sh = "\n".join(s.get("run", "") for s in job["steps"])
    assert "gh workflow run daily_run.yml" in sh and "-f mode=weekly -f trigger=manual" in sh and "git push" not in sh
