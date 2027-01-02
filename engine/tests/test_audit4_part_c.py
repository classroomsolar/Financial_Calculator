"""Audit 0 (AI Studio audit #4 of 29 Dec 2026), part C: workflows, operations, price store, quality lists. One test or more per
finding, and the neighbours that must stay as they are. All data is SYNTHETIC; no network; shell steps run in temporary repositories."""
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import quality_lists as ql  # noqa: E402
import test_b3_health_report as th  # noqa: E402
import test_quality_lists_refresh as tq  # noqa: E402
import test_weekend_retry as tw  # noqa: E402
from ops import health_report, schedule_guard, secret_scan  # noqa: E402
from universe import classify, store  # noqa: E402

env = tq.env                                                             # the SYNTHETIC quality-list store of that file
WF = REPO / ".github" / "workflows"
PAN = "abcde" + "1234f"
IST = schedule_guard.IST
CLOSES, NAVS = "website/data/nse_closes.json", "website/data/fund_navs.json"


def T(x):
    return dt.datetime.fromisoformat(x).replace(tzinfo=IST)


def wf(name):
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


def step(job, name):
    return next(s for s in job["steps"] if name in s.get("name", ""))


def sh(script, cwd, **extra):
    """One workflow step as GitHub runs it (bash -e)."""
    e = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", **{k: str(v) for k, v in extra.items()}}
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


def git(cwd, *a):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


# ---------------------------------------------------------------- C1, C6: own_prices.yml
@pytest.fixture
def remote(tmp_path):
    """A bare 'GitHub' with main (the two price files) and a feature branch with an unreviewed file."""
    bare, work = tmp_path / "gh.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    git(tmp_path, "clone", "-q", str(bare), str(work))
    git(work, "checkout", "-q", "-B", "main")
    (work / "website/data").mkdir(parents=True)
    for f in (CLOSES, NAVS, "website/data/latest.json"):
        (work / f).write_text('{"asof":"2026-12-28"}\n')
    git(work, "add", "-A")
    git(work, "commit", "-qm", "main")
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "-b", "feat/test")
    (work / "experimental.py").write_text("x = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "not reviewed")
    git(work, "push", "-q", "origin", "feat/test")
    return tmp_path, bare


def checkout(tmp, bare, name="job"):
    git(tmp, "clone", "-q", "--depth", "1", "--branch", "main", "file://" + str(bare), str(tmp / name))
    return tmp / name


def test_c1_c6_only_the_commit_job_may_write_and_only_on_main():
    w = wf("own_prices.yml")
    prices, commit = w["jobs"]["prices"], w["jobs"]["commit"]
    assert w["permissions"] == {"contents": "read"} and prices["permissions"] == {"contents": "read"}
    assert commit["permissions"] == {"contents": "write"} and commit["needs"] == "prices"
    assert "github.event_name != 'pull_request'" in commit["if"] and "github.ref == 'refs/heads/main'" in commit["if"]
    assert "always()" not in commit["if"]                                  # a failed fetch commits nothing
    src, dst = (next(s for s in j["steps"] if s.get("uses", "").startswith("actions/checkout@")) for j in (prices, commit))
    assert "'main'" in src["with"]["ref"] and src["with"]["persist-credentials"] is False and dst["with"]["ref"] == "main"
    assert "git push" not in json.dumps(prices)
    assert next(s for s in prices["steps"] if "upload-artifact" in s.get("uses", ""))["if"] == "github.event_name != 'pull_request'"


@pytest.mark.parametrize("event,ref,ok", [
    ("workflow_dispatch", "refs/heads/feat/test", False), ("workflow_dispatch", "refs/heads/main", True),
    ("schedule", "refs/heads/main", True), ("pull_request", "refs/pull/9/merge", True)])
def test_c1_a_manual_start_on_another_branch_is_refused(tmp_path, event, ref, ok):
    first = wf("own_prices.yml")["jobs"]["prices"]["steps"][0]
    assert "Guard" in first["name"]
    assert (sh(first["run"], tmp_path, GITHUB_EVENT_NAME=event, GITHUB_REF=ref).returncode == 0) is ok


@pytest.mark.parametrize("ref,ok", [("refs/heads/feat/test", False), ("refs/heads/main", True)])
def test_c1_the_daily_run_starts_only_on_main_too(tmp_path, ref, ok):
    jobs = wf("daily_run.yml")["jobs"]
    first = jobs["gate"]["steps"][0]
    assert "Guard" in first["name"] and (sh(first["run"], tmp_path, GITHUB_REF=ref).returncode == 0) is ok
    for name, job in jobs.items():                                          # every other job stops with the gate
        assert name == "gate" or "gate" in job["needs"], name
    assert "needs.gate.outputs.run == 'true'" in jobs["run"]["if"] and "needs.gate.outputs.run == 'true'" in jobs["on-failure"]["if"]


def test_c1_the_commit_holds_the_two_files_and_nothing_else(remote):
    tmp, bare = remote
    job, own = checkout(tmp, bare), tmp / "own"
    own.mkdir()
    (own / "nse_closes.json").write_text('{"asof":"2026-12-29"}\n')
    (own / "fund_navs.json").write_text('{"asof":"2026-12-29"}\n')
    (own / "latest.json").write_text("not ours\n")                         # a third file in the artifact is never taken
    other = checkout(tmp, bare, "other")                                    # main moves while the job runs
    (other / "readme.txt").write_text("x\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "somebody else")
    git(other, "push", "-q", "origin", "main")
    run = step(wf("own_prices.yml")["jobs"]["commit"], "Commit")["run"]
    assert "python3 engine/sources/own_prices.py hand-over" in run
    run = run.replace("python3 engine/", f"python3 {REPO}/engine/")        # the little repository of this test has no program
    r = sh(run, job, OWN=own)
    assert r.returncode == 0, r.stdout + r.stderr
    assert git(bare, "show", "--name-only", "--format=%an|%s", "main").split("\n")[2:] == [NAVS, CLOSES]
    assert git(bare, "log", "-1", "--format=%an %s", "main").startswith("own-prices-bot data: own prices ")
    assert git(bare, "ls-tree", "-r", "--name-only", "main").split() == ["readme.txt", NAVS, "website/data/latest.json", CLOSES]
    r = sh(run, job, OWN=own)                                               # the same files again: no commit
    assert r.returncode == 0 and "unchanged" in r.stdout and git(bare, "rev-list", "--count", "main") == "3"
    (job / "x.py").write_text("x\n")
    r = sh(run, job, OWN=own)
    assert r.returncode == 1 and "refused" in r.stdout


def test_c1_one_silent_source_still_commits_the_good_file_and_turns_red_after_it():
    w = wf("own_prices.yml")
    prices, commit = w["jobs"]["prices"], w["jobs"]["commit"]
    assert '"$rc" = 0 ] || [ "$rc" = 3 ]' in step(prices, "Fetch the closes")["run"]
    assert prices["outputs"]["rc"] == "${{ steps.fetch.outputs.rc }}"
    names = [s.get("name", "") for s in commit["steps"]]
    red = step(commit, "Red when")
    assert names.index(red["name"]) > names.index(step(commit, "Commit")["name"])
    assert red["if"] == "needs.prices.outputs.rc == '3'" and "exit 1" in red["run"]
    pr = step(prices, "Red when")                                           # a pull request has no commit job: red there
    assert "github.event_name == 'pull_request'" in pr["if"] and "'3'" in pr["if"]


# ---------------------------------------------------------------- C2: the weekly run after a weekend recovery
FRI = "2027-01-01"
MAN = {"target_session": FRI, "pending": [], "no_bar_for_target": [], "no_bar_limit": 15}


def weekly(when, i, trigger="timer"):
    return {"id": i, "conclusion": "success", "display_title": f"daily-run mode weekly trigger {trigger} attempt 1",
            "event": "schedule" if trigger == "schedule" else "workflow_dispatch", "created_at": T(when).isoformat()}


def follow(when, runs):
    return schedule_guard.weekly_followup(T(when), MAN, f"{T('2027-01-02T09:20').isoformat()}\t{tw.OK}\n", runs)


def test_c2_a_weekly_run_that_only_skipped_did_not_use_the_store():
    ran, skipped = weekly("2027-01-02T09:05", 1), weekly("2027-01-02T09:27", 2, "schedule")
    assert follow("2027-01-03T18:57", [skipped, ran])["dispatch"] is True              # newest first, as the API gives them
    assert follow("2027-01-03T18:57", [ran, weekly("2027-01-02T21:40", 3, "schedule")])["dispatch"] is True


def test_c2_a_weekly_run_that_worked_on_the_store_ends_it():
    old, new = weekly("2027-01-02T09:05", 1), weekly("2027-01-03T19:02", 3, "manual")  # the follow-up's own start is "manual"
    assert follow("2027-01-04T07:33", [new, old])["dispatch"] is False
    assert follow("2027-01-03T18:57", [weekly("2027-01-02T09:27", 2, "schedule")])["dispatch"] is False   # the only one: it worked
    failed = {**weekly("2027-01-02T09:05", 1), "conclusion": "failure"}
    assert follow("2027-01-03T18:57", [weekly("2027-01-02T09:27", 2, "schedule"), failed])["dispatch"] is False
    # last weekend's run does not make this weekend's a skipped one
    assert follow("2027-01-03T18:57", [weekly("2027-01-02T09:27", 2, "schedule"), weekly("2026-12-26T09:05", 0)])["dispatch"] is False


# ---------------------------------------------------------------- C3: two quality-list snapshots of one day
def _config_snapshot(env, day, members, hour):
    src = env["tmp"] / f"cfg_{day}_{hour}"
    ql.fetch_all(src, env["cfg"], request=tq._request(env["cfg"], members), now=tq._t(day, hour, 0))
    ql.make_snapshot(src, day, "SYNTHETIC reviewed", run_id="2", config=env["cfg"], root=env["config_root"])


def test_c3_the_evening_lists_of_the_day_of_a_reviewed_snapshot_wait_and_are_then_used(env):
    _config_snapshot(env, "2026-12-31", tq.SYN, 10)
    assert tq._refresh(env, "2026-12-31", tq.CHANGED, run_id="5")["status"] == "NEW_SNAPSHOT"
    r = tq._select(env, "2026-12-31")
    assert r["location"] == "config" and r["pending_review"]["snapshot"] == "store/2026-12-31"
    assert r["pending_review"]["changed_lists"] == ["nifty500_quality50"]
    assert tq._select(env, "2027-01-15")["unreviewed"] is False            # no later download matched it yet (D163)
    assert tq._refresh(env, "2027-01-01", tq.CHANGED, run_id="6")["status"] == "UNCHANGED"
    for day in ("2027-01-01", "2027-01-04", "2027-01-06"):
        r = tq._select(env, day)
        assert r["location"] == "config" and r["note"]["code"] == ql.PENDING_REVIEW_CODE, day
    for day in ("2027-01-07", "2027-01-15"):
        r = tq._select(env, day)
        assert (r["location"], r["unreviewed"], r["status"]) == ("store", True, "ok"), day


def test_c3_the_same_content_or_an_older_one_never_waits(env):
    # the review itself: the store's snapshot copied into engine/config, and a later look with the same bytes
    assert tq._refresh(env, "2026-12-31", tq.CHANGED, run_id="5")["status"] == "NEW_SNAPSHOT"
    _config_snapshot(env, "2026-12-31", tq.CHANGED, 10)                    # same bytes, an earlier hour
    assert tq._refresh(env, "2027-01-01", tq.CHANGED, run_id="6")["status"] == "UNCHANGED"
    r = tq._select(env, "2027-01-08")
    assert r["pending_review"] is None and r["note"] is None and r["unreviewed"] is False
    assert r["manifest"]["snapshot_date"] == "2026-12-31"


def test_c3_a_reviewed_snapshot_fetched_later_the_same_day_wins(env):
    assert tq._refresh(env, "2026-12-31", tq.CHANGED, run_id="5")["status"] == "NEW_SNAPSHOT"        # 19:05
    _config_snapshot(env, "2026-12-31", {**tq.SYN, "nifty200_quality30": ["CCC"]}, 22)
    r = tq._select(env, "2027-01-08")
    assert r["location"] == "config" and r["pending_review"] is None and r["unreviewed"] is False


# ---------------------------------------------------------------- C4: what may hold the prices back
def _end_step(tmp_path, **rc):
    codes = {"RUN_RC": 0, "VERIFY_RC": 0, "LIQUIDITY_RC": 0, "CLASSIFY_RC": 0, "QL_RC": 0, "QL_CARRY_RC": 0, **rc}
    return sh(step(wf("market_data.yml")["jobs"]["data"], "Fail the job on any error")["run"], tmp_path, **codes)


def test_c4_a_liquidity_file_nobody_reads_does_not_stop_the_evening_run(tmp_path):
    r = _end_step(tmp_path, LIQUIDITY_RC=2)
    assert r.returncode == 0 and "::warning::liquidity screen exit 2" in r.stdout
    readers = [p for p in ENGINE.rglob("*.py") if "tests" not in p.parts and "liquidity_screen.json" in p.read_text(encoding="utf-8")]
    assert [p.name for p in readers] == ["store.py"]                      # its docstring; the engine works the screen out itself


@pytest.mark.parametrize("vrc,lrc,tag", [(0, 0, "VERIFIED-OK"), (0, 2, "VERIFIED-OK"), (4, 0, "VERIFY-FAILED exit 4")])
def test_c4_the_step_tags_the_prices_and_drops_an_old_liquidity_file(tmp_path, vrc, lrc, tag):
    (tmp_path / "store" / "quality_lists").mkdir(parents=True)
    (tmp_path / "logdir").mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "store" / "liquidity_screen.json").write_text("yesterday")
    fake = tmp_path / "bin" / "python"                                      # stands for the programs the step starts
    fake.write_text(f'#!/bin/bash\ncase "$*" in *"backfill.py verify"*) exit {vrc};; *liquidity.py*) exit {lrc};; *manifest*) echo x.csv;; esac\n')
    fake.chmod(0o755)
    (tmp_path / "push.sh").write_text('echo "PUSH $3"\n')
    (tmp_path / "ql_before.txt").write_text("")
    run = step(wf("market_data.yml")["jobs"]["data"], "Verify store")["run"].replace("/tmp/", f"{tmp_path}/")
    r = sh(run, tmp_path, PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}", UNIVERSE="u.csv", PUBLISH="true", GITHUB_ENV=tmp_path / "env",
           GITHUB_RUN_ID=7, GITHUB_RUN_ATTEMPT=1)
    assert r.returncode == 0 and f"PUSH market data {tag} run 7" in r.stdout, r.stdout + r.stderr
    assert (tmp_path / "store" / "liquidity_screen.json").exists() is (lrc == 0)
    assert f"LIQUIDITY_RC={lrc}\n" in (tmp_path / "env").read_text()


@pytest.mark.parametrize("rc", [{"RUN_RC": 3}, {"VERIFY_RC": 4}, {"QL_RC": 1}, {"QL_CARRY_RC": 1}, {"VERIFY_RC": "missing"}])
def test_c4_the_other_faults_stay_red(tmp_path, rc):
    assert _end_step(tmp_path, **rc).returncode == 1


def test_c4_verified_prices_stay_verified_when_only_a_quality_list_fails():
    """No fault: VERIFIED-OK speaks of the prices. With VERIFY-FAILED every list would fall back to the prices of the day before
    for as long as the list store is broken; so the next slot skips, ends green, and the evening run starts on tonight's prices."""
    verify = step(wf("market_data.yml")["jobs"]["data"], "Verify store")["run"]
    assert 'if [ "$vrc" -eq 0 ]; then tag="VERIFIED-OK"' in verify
    got = schedule_guard.market_data_gate("schedule", schedule_guard.CRON_MD_BACKUP, {**MAN, "target_session": "2026-12-31"}, tw.OK,
                                          T("2026-12-31T22:27"))
    assert got["run"] is False


# ---------------------------------------------------------------- C5: the two price files of My money
def _own(day, closes, navs="same", expected=None, holidays=frozenset({dt.date(2027, 1, 26)})):
    now = T(day)
    exp = dt.date.fromisoformat(expected) if expected else schedule_guard.expected_session(now)
    return health_report.own_prices_check({"closes": closes, "navs": closes if navs == "same" else navs}, exp, now.date(), set(holidays))


@pytest.mark.parametrize("now,asof", [
    ("2026-12-29T11:45", "2026-12-28"), ("2026-12-29T19:30", "2026-12-28"), ("2027-01-02T11:45", "2027-01-01"),
    ("2027-01-03T18:57", "2027-01-01"), ("2027-01-04T11:45", "2027-01-01"), ("2027-01-04T20:00", "2027-01-01"),
    ("2027-01-27T11:45", "2027-01-25"),                                    # Tue 26 Jan is a holiday
    ("2026-12-30T11:45", "2026-12-28")])                                   # one night missed: the next run brings it
def test_c5_the_price_files_are_calm_on_normal_days_weekends_and_holidays(now, asof):
    got, notes = _own(now, asof)
    assert got["state"] == "OK" and notes == []


@pytest.mark.parametrize("now,asof,behind", [("2026-12-31T11:45", "2026-12-28", 2), ("2027-01-04T20:00", "2026-12-31", 2),
                                             ("2027-01-08T11:45", "2026-12-28", 8)])
def test_c5_old_price_files_are_a_note_never_red(now, asof, behind):
    got, notes = _own(now, asof)
    assert got["state"] == "AMBER" and got["closes_behind"] == got["navs_behind"] == behind
    assert len(notes) == 2 and asof in notes[0] and "own-prices" in notes[0]
    rec = th.build(th.at(11, 11, 30), own_prices={"closes": "2026-12-01", "navs": "2026-12-10"})
    assert rec["ok"] and rec["checks"]["own_prices"]["state"] == "AMBER" and rec["checks"]["own_prices"]["navs_behind"] == 0
    assert sum("own-prices" in n for n in rec["notes"]) == 1


@pytest.mark.parametrize("bad", [None, "", "soon", "2027-02-30", "2027-06-01", 20261228])
def test_c5_a_file_without_a_good_date_is_a_note(bad):
    got, notes = _own("2026-12-29T11:45", bad, "2026-12-28")
    assert got["state"] == "AMBER" and got["closes_behind"] is None and len(notes) == 1


def test_c5_not_asked_for_is_no_check_and_the_workflow_asks():
    assert "own_prices" not in th.build(th.at(11, 11, 30))["checks"]
    run = step(wf("health_check.yml")["jobs"]["health"], "Health report")["run"]
    assert f"--own-closes {CLOSES} --own-navs {NAVS}" in run


def test_c5_the_command_line_reads_the_two_files(tmp_path, capsys):
    (tmp_path / "c.json").write_text('{"asof":"2026-12-28","stocks":{}}')
    argv = ["--now", "2027-01-04T12:00:00+05:30", "--append-to", str(tmp_path), "--own-closes", str(tmp_path / "c.json"),
            "--own-navs", str(tmp_path / "none.json")]
    health_report.main(argv)
    out = capsys.readouterr().out
    assert "own_prices: state=AMBER" in out and "the closes of all NSE shares are of 2026-12-28" in out and "not readable" in out


@pytest.mark.parametrize("now,asof,keep", [
    ("2026-12-29T23:43", "2026-12-29", True), ("2026-12-30T06:43", "2026-12-29", True),
    ("2026-12-30T11:20", "2026-12-29", True),                              # a late cron in market hours that brought last night's closes
    ("2026-12-30T11:20", "2026-12-30", False), ("2026-12-30T15:45", "2026-12-30", False),       # today's session is not over
    ("2026-12-30T18:05", "2026-12-30", True), ("2026-12-30T11:20", "2026-12-31", False), ("2026-12-30T11:20", None, True)])
def test_c5_a_price_of_an_open_market_is_never_kept_as_a_close(now, asof, keep):
    assert schedule_guard.own_closes_check({"asof": asof, "stocks": {}}, T(now))["keep"] is keep


def test_c5_the_step_puts_the_old_file_back(remote):
    tmp, bare = remote
    job = checkout(tmp, bare)
    run = step(wf("own_prices.yml")["jobs"]["prices"], "session that is not over")["run"].replace("python engine/", f"{sys.executable} {ENGINE}/")
    today = dt.datetime.now(IST).date()
    for asof, kept in ((today + dt.timedelta(days=1), False), (today - dt.timedelta(days=1), True)):
        (job / CLOSES).write_text(json.dumps({"asof": asof.isoformat()}))
        (job / NAVS).write_text('{"asof":"new"}')
        r = sh(run, job)
        assert r.returncode == 0, r.stderr
        assert (json.loads((job / CLOSES).read_text())["asof"] == asof.isoformat()) is kept and ("::warning::" in r.stdout) is not kept
        assert (job / NAVS).read_text() == '{"asof":"new"}'                # the NAVs carry their own dates: always kept
    (job / CLOSES).write_text("{broken")
    assert sh(run, job).returncode == 0 and json.loads((job / CLOSES).read_text())["asof"] == "2026-12-28"


# ---------------------------------------------------------------- C7: a pull request's verify run is not the price job
def test_c7_the_health_check_ignores_pull_request_runs():
    cond = wf("health_check.yml")["jobs"]["health"]["if"]
    assert "github.event.workflow_run.head_branch == 'main' && github.event.workflow_run.event != 'pull_request'" in " ".join(cond.split())
    assert cond.startswith("github.event_name != 'workflow_run' || ")


# ---------------------------------------------------------------- C8: a regulator's link in disguise
def _scan(text, rel="website/data/latest.json"):
    return [x["rule"] for x in secret_scan.scan_text(rel, text) if x["rule"] != "EMAIL"]


@pytest.mark.parametrize("text", [
    '{"link": "https://@www.sebi.gov.in/orders/%s.pdf"}', '{"link": "https://user:pw@www.sebi.gov.in/orders/%s.pdf"}',
    '{"link": "https://www.sebi.gov.in%%2e/orders/%s.pdf"}', '{"link": "https://www.sebi.gov.in%%2E/orders/%s.pdf"}',
    '{"link": "https://www%%2Esebi%%2egov.in/orders/%s.pdf"}',
    "https://news.example/a;https://www.sebi.gov.in/orders/%s.pdf", "https://news.example/a|https://rbi.org.in/%s.pdf",
    '{"link": "https://news.example/go?to=https://ibbi.gov.in/%s.pdf"}'])
def test_c8_a_regulators_link_is_searched_however_it_is_dressed(text):
    assert _scan(text % PAN) == ["PAN_ANY_CASE"] and _scan(text % PAN, "engine/config/some.json") == ["PAN_ANY_CASE"]


@pytest.mark.parametrize("text", ['{"link": "https://news.example/defaulter-%s-in-the-matter_1.html"}', "https://news.example/sebi-gov-in/%s.html",
                                  "https://news.example/a;v=1/%s.html", '{"a": "https:\\/\\/news.example\\/%s"}', "backtest_2026-12-11_%s_84e73b67_g252.json"])
def test_c8_a_news_link_is_no_false_alarm(text):
    assert _scan(text % PAN) == []


# ---------------------------------------------------------------- C9: the compare pages
def _direct_push():
    spec = importlib.util.spec_from_file_location("direct_push_check", REPO / ".github" / "scripts" / "direct_push_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("paged,total,listed,note", [(False, 300, 250, True), (True, 300, 300, False), (True, 101, 101, False), (False, 240, 240, False),
                                                     (True, 1200, 1000, True)])
def test_c9_every_commit_once_whether_github_pages_or_not(paged, total, listed, note):
    shas = [f"{i:040x}" for i in range(1, total + 1)]
    calls = []

    def api(path):
        calls.append(path)
        if "/compare/" not in path:
            return [{"number": 1, "merged_at": "x"}]
        page = int(path.rsplit("page=", 1)[1])
        got = shas[(page - 1) * 100:page * 100] if paged else shas[:250]
        return {"status": "ahead", "total_commits": total, "commits": [{"sha": s} for s in got]}
    res = _direct_push().check(api, "o/r", "a" * 40, shas[-1], "false", "jay", sleep=lambda s: None)
    want = shas[:listed] + ([shas[-1]] if listed < total else [])
    assert res["checked"] == want and res["ok"]
    assert sum("/pulls" in c for c in calls) == len(want)
    assert any(f"push of {total} commits: only the first {listed}" in n for n in res["notes"]) is note


# ---------------------------------------------------------------- C10: a rights price in two parts
@pytest.mark.parametrize("text", ["Rights 1:4 @ Rs 10/- (incl. face value) + Premium Rs 190/-", "Rights 1:4 @ Rs 10/- (including GST) plus premium of Rs 190",
                                  "Rights 1:4 @ Rs 10 incl. face value and a premium of Rs 190", "Rights 1:4 @ Rs 10/- + Premium Rs 190/-"])
def test_c10_the_face_value_alone_is_not_the_issue_price(text):
    assert not store.rights_issue_exact(text) and store.rights_price_effect(text, 300.0) is None
    assert store.rights_terms(text)["issue_price"] is None


@pytest.mark.parametrize("text", ["Rights 1:4 @ Rs 200/- (incl. premium of Rs 190)", "Rights 1:4 @ Rs 200 including a premium of Rs 190/-",
                                  "Rights 1:4 @ Rs 200/- (Including Share Premium Rs 190/-)", "Rights 1:4 @ Rs 200 inclusive of premium Rs 190",
                                  "Rights 1:4 @ Rs 200/-"])
def test_c10_a_price_that_includes_the_premium_is_whole(text):
    assert store.rights_issue_exact(text) and store.rights_terms(text)["issue_price"] == 200.0
    assert store.rights_price_effect(text, 300.0) == pytest.approx(100 / 1500)


# ---------------------------------------------------------------- C11: a symbol that stands more than once
@pytest.mark.parametrize("n,kept", [(1, ["ALPHABANK"]), (2, []), (3, []), (4, [])])
def test_c11_every_row_of_a_repeated_override_is_rejected(tmp_path, n, kept):
    p = tmp_path / "ov.csv"
    rows = "".join(f"{s},Banks,,bank,Annual Report FY2025-26 p.{i},Jay,2026-12-0{i}\n" for i in range(1, n + 1) for s in ["ALPHABANK" if i % 2 else "alphabank"])
    p.write_text(",".join(classify.OVERRIDE_COLUMNS) + "\n" + rows + "BETA,Banks,,bank,Annual Report p.9,Jay,2026-12-09\n", encoding="utf-8")
    ov, problems = classify.load_overrides(p, classify.load_structure(), {"ALPHABANK", "BETA"})
    assert sorted(ov) == sorted(kept + ["BETA"]) and len(problems) == n - 1
    assert all("duplicate symbol" in x for x in problems)
