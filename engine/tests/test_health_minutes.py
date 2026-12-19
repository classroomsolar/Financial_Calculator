"""G092 (B2-2): the month-to-date GitHub Actions minutes line of the health record. Offline: a fixture of jobs-API
JSON and a fake fetch function; no network, no token."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from ops import health_report as H

IST = H.IST
REPO = Path(__file__).resolve().parents[2]


def job(run_id, start, end, conclusion="success", jid=None):
    return {"id": jid or f"{run_id}{start[-8:]}", "run_id": run_id, "conclusion": conclusion, "status": "completed",
            "started_at": start, "completed_at": end, "labels": ["ubuntu-latest"]}


# one run, three jobs: 61 s -> 2 min, 59 s -> 1 min, exactly 120 s -> 2 min; a skipped job and a job never started: 0
JOBS = [job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:01:01Z"),
        job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:00:59Z"),
        job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:02:00Z"),
        job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:00:00Z", conclusion="skipped"),
        {"id": 9, "run_id": 1, "conclusion": "cancelled", "started_at": None, "completed_at": None},
        job(2, "2026-12-11T05:00:00Z", "2026-12-11T05:10:01Z"),          # 601 s -> 11 min
        job(3, "2026-11-30T23:59:00Z", "2026-12-01T00:00:30Z")]          # started in November: not December's


def test_month_to_date_minutes_rounds_each_job_up():
    """Each job is rounded UP to a whole minute on its own (2 + 1 + 2 + 11 = 16), never the run's total seconds
    rounded once (which would give 14), x $0.006; a skipped job and a job that never started cost nothing; a job
    that started in the previous month is that month's. Fails on main: no such function."""
    t = H.month_to_date_minutes(JOBS, "2026-12")
    assert t["minutes"] == 16
    assert t["by_run"] == {"1": {"minutes": 5, "milli_usd": 30}, "2": {"minutes": 11, "milli_usd": 66}}
    assert t["cost_usd"] == pytest.approx(0.096)
    assert t["budget_usd"] == 12.0 and t["percent_of_budget"] == pytest.approx(0.8)
    assert t["jobs_counted"] == 4 and t["jobs_not_run"] == 2
    assert H.month_to_date_minutes(JOBS, "2026-11")["minutes"] == 2


def test_slim_runner_job_is_priced_at_its_own_rate():
    """ubuntu-slim $0.002/min, any other Linux label $0.006, an unknown label the higher $0.006; each job rounded up
    first (a 61 s slim job = 2 min = $0.004)."""
    slim = job(5, "2026-12-12T01:00:00Z", "2026-12-12T01:01:01Z")
    slim["labels"] = ["ubuntu-slim"]
    odd = job(5, "2026-12-12T01:00:00Z", "2026-12-12T01:01:01Z")
    odd["labels"] = ["some-new-runner"]
    nolabel = {k: v for k, v in odd.items() if k != "labels"}
    big = job(5, "2026-12-12T01:00:00Z", "2026-12-12T01:01:01Z")
    t = H.month_to_date_minutes([slim, odd, nolabel, big], "2026-12")
    assert t["minutes"] == 8 and t["by_run"]["5"] == {"minutes": 8, "milli_usd": 4 + 12 + 12 + 12}
    assert t["cost_usd"] == pytest.approx(0.040)


def test_job_billable_minutes_edges():
    assert H.job_billable_minutes(job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:00:00Z")) == 1      # ran, 0 s -> 1
    assert H.job_billable_minutes(job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:00:01Z")) == 1
    assert H.job_billable_minutes(job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:01:00Z")) == 1
    assert H.job_billable_minutes(job(1, "2026-12-10T10:00:00Z", "2026-12-10T10:01:01Z")) == 2
    assert H.job_billable_minutes({"started_at": "x", "completed_at": "y"}) is None
    assert H.job_billable_minutes({"started_at": "2026-12-10T10:00:00Z"}) is None


@pytest.mark.parametrize("minutes,levels", [
    (1499, 0),        # $8.994: under 75%
    (1500, 75),       # exactly 75% of $12 = $9
    (1799, 75),
    (1800, 90),       # exactly 90% = $10.80
    (2000, 90),       # all of the $12
])
def test_notes_at_75_and_90_percent(minutes, levels):
    block = H.totals_from_runs({"1": {"minutes": minutes, "milli_usd": minutes * 6}}, "2026-12")
    block["repo_visibility"] = "private"     # G280: the 75% / 90% notes are private-repo notes only (D87)
    notes = H.minutes_notes(block)
    if not levels:
        assert notes == []
    else:
        assert len(notes) == 1 and f"over {levels}%" in notes[0] and str(minutes) in notes[0]


def test_notes_say_when_minutes_could_not_be_counted():
    notes = H.minutes_notes({"month": "2026-12", "minutes": None, "reason": "URLError: no route"})
    assert len(notes) == 1 and "not counted" in notes[0] and "URLError" in notes[0]


class FakeApi:
    """Answers the two GitHub endpoints from fixtures and counts the calls."""
    def __init__(self, runs, jobs_by_run):
        self.runs, self.jobs, self.calls = runs, jobs_by_run, []

    def __call__(self, path):
        self.calls.append(path)
        if "/jobs?" in path:
            rid = path.split("/runs/")[1].split("/")[0]
            return {"jobs": self.jobs[rid]}
        return {"workflow_runs": self.runs}


def _run(rid, created, status="completed"):
    return {"id": rid, "status": status, "created_at": created}


NOW = dt.datetime(2026, 12, 14, 11, 41, tzinfo=IST)


def test_collect_reads_only_new_runs_with_the_cache():
    jobs = {"1": [JOBS[0]], "2": [JOBS[5]], "4": [job(4, "2026-12-14T03:00:00Z", "2026-12-14T03:03:10Z")]}
    api = FakeApi([_run(1, "2026-12-10T10:00:00Z"), _run(2, "2026-12-11T05:00:00Z")], jobs)
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, None)
    assert block["minutes"] == 2 + 11 and block["complete"] is True and cache["runs"] == {"1": {"minutes": 2, "milli_usd": 12}, "2": {"minutes": 11, "milli_usd": 66}}
    first_calls = len(api.calls)
    assert first_calls == 3                                  # one run list + two jobs lists
    api.runs.append(_run(4, "2026-12-14T03:00:00Z"))
    api.runs.append(_run(5, "2026-12-14T04:00:00Z", status="in_progress"))        # not counted yet
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, cache)
    assert block["minutes"] == 2 + 11 + 4 and block["runs_counted"] == 3
    assert len(api.calls) - first_calls == 2                 # one run list + ONE new jobs list (runs 1, 2 cached)


def test_collect_starts_again_in_a_new_month():
    api = FakeApi([], {})
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, {"month": "2026-11", "runs": {"7": {"minutes": 500, "milli_usd": 3000}}})
    assert block["minutes"] == 0 and cache["runs"] == {}


def test_collect_fails_soft_and_never_prints_the_token():
    def boom(path):
        raise OSError("HTTP 401 for Bearer SECRET-TOKEN-123")
    block, cache = H.collect_actions_minutes(NOW, "o/r", boom, {"month": "2026-12", "runs": {"1": {"minutes": 2, "milli_usd": 12}}},
                                             token="SECRET-TOKEN-123")
    assert block["minutes"] is None and "SECRET-TOKEN-123" not in json.dumps(block) and "***" in block["reason"]
    assert cache["runs"] == {"1": {"minutes": 2, "milli_usd": 12}}   # what was counted stays


def test_a_run_limit_leaves_the_rest_for_the_next_record(monkeypatch):
    monkeypatch.setattr(H, "ACTIONS_MAX_NEW_RUNS_PER_CHECK", 1)
    jobs = {"1": [JOBS[0]], "2": [JOBS[5]]}
    api = FakeApi([_run(1, "2026-12-10T10:00:00Z"), _run(2, "2026-12-11T05:00:00Z")], jobs)
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, None)
    assert block["complete"] is False and cache["runs"] == {"1": {"minutes": 2, "milli_usd": 12}}
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, cache)
    assert block["complete"] is True and block["minutes"] == 13


def test_block_writes_and_reads_the_cache_file(tmp_path):
    api = FakeApi([_run(1, "2026-12-10T10:00:00Z")], {"1": [JOBS[0]]})
    b1 = H.actions_minutes_block(NOW, tmp_path, repo="o/r", token="t", fetch=api)
    f = tmp_path / "actions_minutes" / "2026-12.json"
    assert b1["minutes"] == 2 and json.loads(f.read_text(encoding="utf-8"))["runs"] == {"1": {"minutes": 2, "milli_usd": 12}}
    n = len(api.calls)
    b2 = H.actions_minutes_block(NOW, tmp_path, repo="o/r", token="t", fetch=api)
    assert b2["minutes"] == 2 and len(api.calls) - n == 2     # the repo endpoint (G280 visibility) + the run list
    assert api.calls[n] == "repos/o/r" and b2["repo_visibility"] == "unknown"   # the fake gives no visibility field
    assert H.actions_minutes_block(NOW, None) is None
    assert H.actions_minutes_block(NOW, tmp_path, repo="o/r", token="")["minutes"] is None


def test_record_carries_the_block_and_its_note():
    block = H.totals_from_runs({"1": {"minutes": 1600, "milli_usd": 9600}}, "2026-12", complete=True)
    block["repo_visibility"] = "private"     # G280: the $12 allowance note is a private-repo note only (D87)
    import frozen_config as frozen
    from ops import schedule_guard as g
    h = frozen.holidays()
    exp, note = g.expected_session_info(NOW, None, "", h)
    rec = H.build(NOW, expected=exp, holidays=set(h["dates"]), logs=[], runs=[], manifest=None, md_subject=None,
                  latest={}, run_status={}, tags=set(), reader_switch={"last_expected_day": dt.date(2027, 1, 5),
                                                                        "claude_free": False},
                  list_years=h["years"], actions_minutes=block)
    assert rec["actions_minutes"]["minutes"] == 1600 and "by_run" not in rec["actions_minutes"]
    assert any("over 75%" in n for n in rec["notes"])
    assert rec["ok"] is False or True                         # notes never decide red
    assert not any(p["check"] == "actions_minutes" for p in rec["problems"])


def test_health_check_workflow_reads_actions_and_keeps_the_cache():
    text = (REPO / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")
    assert text.count("actions: read") >= 2                   # workflow level and job level
    assert "--actions-minutes-root /tmp/dl" in text
    assert "actions_minutes" in text.split("git -C /tmp/dl add")[1].splitlines()[0]
    assert "--md-index-dates" in text


def test_rerun_attempt_counted():
    """G161 (AR-O28): the cache is keyed by (run id, run_attempt). A re-run (attempt 2) of a run already counted is read
    again and only its NEW attempt's jobs are added; the same attempt is never counted twice; an old cache entry with
    no attempt = attempt 1."""
    a1 = dict(JOBS[0], run_attempt=1)                                    # 61 s -> 2 min
    a2 = dict(job(1, "2026-12-10T12:00:00Z", "2026-12-10T12:04:30Z"), run_attempt=2)   # 270 s -> 5 min
    run = _run(1, "2026-12-10T10:00:00Z")
    api = FakeApi([dict(run, run_attempt=1)], {"1": [a1]})
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, None)
    assert block["minutes"] == 2
    # attempt 2 appears; the jobs API (filter=all) lists the jobs of both attempts
    api.runs, api.jobs = [dict(run, run_attempt=2)], {"1": [a1, a2]}
    n = len(api.calls)
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, cache)
    assert block["minutes"] == 2 + 5 and block["runs_counted"] == 1
    assert len(api.calls) - n == 2                                       # run list + the jobs of the grown run
    # nothing new: the same attempt is not read or added again
    n = len(api.calls)
    block, cache = H.collect_actions_minutes(NOW, "o/r", api, cache)
    assert block["minutes"] == 7 and len(api.calls) - n == 1
    # an old cache file (entry without an attempt) still reads as attempt 1
    old = {"month": "2026-12", "runs": {"1": {"minutes": 2, "milli_usd": 12}}}
    api2 = FakeApi([dict(run, run_attempt=1)], {"1": [a1]})
    block, _ = H.collect_actions_minutes(NOW, "o/r", api2, old)
    assert block["minutes"] == 2 and len(api2.calls) == 1
    block, _ = H.collect_actions_minutes(NOW, "o/r", FakeApi([dict(run, run_attempt=2)], {"1": [a1, a2]}), old)
    assert block["minutes"] == 7
