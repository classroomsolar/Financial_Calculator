"""Audit 1, step 5 (30 Dec 2026): P8-2, P9-3, P8-3, P8-5, P8-6, P12-4. A copy that fails, an import that brings less than the one before it,
a closed Buy nobody explains, a job started on the wrong branch, a red evening run and a pause that holds up the next run. All papers and
facts are SYNTHETIC; no network; the shell steps are the workflows' own, run word for word in temporary folders."""
import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import test_b3_health_report as th
import test_gemini_import as tg
from news import gemini_import as gi
from ops import health_report as H, run_status as rs

yaml = pytest.importorskip("yaml")
ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"
IST = H.IST
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
BRANCHES = ["market-data", "news-facts", "filings-facts", "paper-ledger", "news-feeds", "redflag-archive"]


def jobs(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))["jobs"]


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=cwd, check=True, capture_output=True,
                          text=True, env=GIT_ENV).stdout.strip()


# ---------------------------------------------------------------- P8-2: a data branch whose copy breaks off
@pytest.fixture
def data_branches(tmp_path):
    git(tmp_path, "init", "-q", "--bare", "gh.git")
    git(tmp_path, "init", "-q", "w")
    (tmp_path / "w/f").write_text("1")
    git(tmp_path / "w", "add", "-A"), git(tmp_path / "w", "commit", "-qm", "market data VERIFIED-OK run 1")
    for b in BRANCHES:
        git(tmp_path / "w", "push", "-q", str(tmp_path / "gh.git"), f"HEAD:refs/heads/{b}")
    return tmp_path


def copy_step(tmp, broken, times):
    """The step of daily_run.yml with a git whose clone of `broken` fails the first `times` times and leaves half a folder behind."""
    run = next(s for s in jobs("daily_run.yml")["run"]["steps"] if s.get("id") == "branches")["run"]
    run = run.replace("https://x-access-token:${TOKEN}@github.com/${GITHUB_REPOSITORY}.git", str(tmp / "gh.git"))
    (tmp / "bin").mkdir(), (tmp / "job").mkdir()
    (tmp / "job/.github").symlink_to(ROOT / ".github")
    (tmp / "bin/git").write_text(
        f'#!/bin/bash\nif [ "$1" = clone ] && [[ " $* " == *" --branch {broken} "* ]]; then\n  n=$(cat {tmp}/n 2>/dev/null || echo 0)\n'
        f'  if [ "$n" -lt {times} ]; then echo $((n+1)) > {tmp}/n; mkdir -p "${{@: -1}}/half"; echo "fatal: Recv failure" >&2; exit 128; fi\nfi\n'
        f'exec {shutil.which("git")} "$@"\n')
    (tmp / "bin/git").chmod(0o755)
    return subprocess.run(["bash", "-e", "-c", run], cwd=tmp / "job", capture_output=True, text=True,
                          env={**GIT_ENV, "PATH": f"{tmp}/bin:{os.environ['PATH']}", "TOKEN": "x", "GITHUB_REPOSITORY": "a/b", "BRANCH_SLEEP_S": "0"})


@pytest.mark.parametrize("branch", BRANCHES)
def test_p8_2_a_branch_that_cannot_be_copied_stops_the_run(data_branches, branch):
    r = copy_step(data_branches, branch, 99)
    assert r.returncode == 1 and f"::error::branch {branch} " in r.stdout
    assert (data_branches / "n").read_text().strip() == "3"                            # three tries, then red


@pytest.mark.parametrize("branch", ["market-data", "news-facts", "paper-ledger"])
def test_p8_2_a_copy_that_works_at_the_second_try_is_used(data_branches, branch):
    r = copy_step(data_branches, branch, 1)
    assert r.returncode == 0, r.stdout + r.stderr
    for b in BRANCHES:
        assert (data_branches / "job/.data" / b / "f").read_text() == "1" and not (data_branches / "job/.data" / b / "half").exists()


def test_p8_2_a_branch_that_does_not_exist_yet_is_no_fault(data_branches):
    git(data_branches / "gh.git", "update-ref", "-d", "refs/heads/news-feeds"), git(data_branches / "gh.git", "update-ref", "-d", "refs/heads/news-facts")
    r = copy_step(data_branches, "none", 0)
    assert r.returncode == 0 and "::warning::branch news-facts not found" in r.stdout and "news-feeds: new (first run)" in r.stdout


# ---------------------------------------------------------------- P9-3: the second import of a morning brings less than the first
BS, ET, FE, ET2 = tg.FID["BS"], tg.FID["ET"], tg.FID["FE"], tg.FID["BS2"]
FRAUD = "SYNTHETIC: the regulator alleges accounting fraud at the company."


def bs(total=12, pages=12, **kw):
    ch = tg.chunk(page_notes=tg.notes(1, pages), red_flags=[tg.flag(5, "Marico", typ="fraud_or_forensic", summary=FRAUD)])
    return tg.paper_doc("BS", total=total, ch=ch, status="READ" if pages == total else "PARTIAL", **kw)


class Mornings:
    """One remote; every call is one import of the same morning. papers = [(facts document, file ID)], broken = IDs Drive does not give."""
    def __init__(self, tmp_path, repo):
        self.tmp, (self.remote, self.clone), self.n = tmp_path, repo, 0

    def run(self, papers, broken=(), minute=0):
        self.n += 1
        out = self.tmp / f"out{self.n}"
        docs = {fid: d for d, fid in papers if fid not in broken}
        code, _, _ = gi.convert_and_write(tg.manifest(papers), docs, tg.DATE, tg.SWITCHED, out, now=tg.NOW + dt.timedelta(minutes=minute))
        return code, gi.publish(out, tg.DATE, tg.SWITCHED, repo=self.clone, sleep=lambda s: None)

    def show(self, name):
        return subprocess.run(["git", "show", f"news-facts:{name}"], cwd=self.remote, capture_output=True, text=True, check=True).stdout

    def edition(self):
        d = json.loads(self.show(f"{tg.DATE}/facts_{tg.DATE}.json"))
        assert not gi.validate.validate_def(d, "facts_file")
        return d

    def papers(self):
        d = self.edition()
        return {p["paper"]: p for p in d["papers"] + d["extra_sources"]}

    def flags(self):
        return [i["derived"]["resolution"]["nse_symbol"] for i in self.edition()["items"]["red_flags"]]


repo = tg.repo
no_waiting = tg.no_waiting


@pytest.fixture
def morning(tmp_path, repo):
    return Mornings(tmp_path, repo)


def test_p9_3_a_paper_that_could_not_be_downloaded_again_stays_as_it_was_read(morning):
    fe = tg.paper_doc("FE")
    assert morning.run([(bs(), BS)]) == (0, 0) and morning.flags() == ["MARICO"]
    assert morning.run([(bs(), BS), (fe, FE)], broken=[BS], minute=25) == (0, 0)
    p = morning.papers()
    assert morning.flags() == ["MARICO"] and p["BS"]["status"] == "READ" and p["BS"]["pages_read"] == 12
    assert "10:22" in p["BS"]["note"] and "not downloaded" in p["BS"]["note"]           # which import, and why the later one was not used
    assert p["FE"]["status"] == "READ" and [i["source"]["paper"] for i in morning.edition()["items"]["macro_figures"]] == ["FE"]
    rep = json.loads(morning.show(f"{tg.DATE}/run_report_{tg.DATE}.json"))
    assert rep["status"] == morning.edition()["status"] == "PARTIAL" and rep["pages_read"] == 24 and rep["items_kept"]["red_flags"] == 1
    assert rep["papers"] == morning.edition()["papers"] and len(rep["kept_from_before"]) == 1


def test_p9_3_a_third_import_still_knows_the_first_one(morning):
    fe = tg.paper_doc("FE")
    morning.run([(bs(), BS)])
    morning.run([(bs(), BS), (fe, FE)], broken=[BS], minute=25)
    assert morning.run([(bs(), BS), (fe, FE)], broken=[BS, FE], minute=40)[0] == 1       # nothing readable: red, nothing published
    assert morning.flags() == ["MARICO"] and morning.papers()["FE"]["status"] == "READ"
    morning.run([(bs(), BS), (fe, FE)], broken=[FE], minute=50)
    p = morning.papers()
    assert p["BS"]["note"] is None and p["FE"]["status"] == "READ" and "10:47" in p["FE"]["note"]


def test_p9_3_an_import_that_could_read_nothing_leaves_the_edition_alone(morning):
    morning.run([(bs(), BS)])
    before = git(morning.remote, "rev-parse", "news-facts")
    assert morning.run([(bs(), BS)], broken=[BS], minute=25) == (1, 0)
    assert git(morning.remote, "rev-parse", "news-facts") == before                       # and runs.log does not call the day FAILED


def test_p9_3_fewer_pages_never_replace_more(morning):
    morning.run([(bs(total=24, pages=24), BS)])
    part = tg.paper_doc("BS", total=24, status="PARTIAL", ch=tg.chunk(page_notes=tg.notes(1, 4)))
    morning.run([(part, BS)], minute=25)
    assert morning.papers()["BS"]["pages_read"] == 24 and morning.flags() == ["MARICO"]
    assert "4 of 24 pages" in morning.papers()["BS"]["note"]
    morning.run([], minute=40)                                                            # the paper is gone from the day's list
    assert morning.papers()["BS"]["status"] == "READ" and morning.edition()["status"] == "PARTIAL"


def test_p9_3_a_better_or_equal_import_replaces_the_old_one(morning):
    morning.run([(bs(total=24, pages=12), BS)])
    assert morning.papers()["BS"]["status"] == "PARTIAL"
    full = tg.paper_doc("BS", total=24, ch=tg.chunk(page_notes=tg.notes(1, 24), red_flags=[tg.flag(20, "Infosys")]))
    morning.run([(full, BS)], minute=25)
    assert morning.papers()["BS"]["pages_read"] == 24 and morning.papers()["BS"]["note"] is None and morning.flags() == ["INFY"]


def test_p9_3_another_file_read_in_full_wins_with_fewer_pages(morning):
    """The wrong PDF of 24 pages was replaced by the right one of 12: every page of it was read, so it is the paper of the day."""
    morning.run([(bs(total=24, pages=24), BS)])
    morning.run([(tg.paper_doc("BS", total=12), BS)], minute=25)
    assert morning.papers()["BS"]["pages_total"] == 12 and morning.flags() == []


def test_p9_3_facts_of_another_day_are_not_kept(morning):
    """The first import could not know it; the second one reads the date of an earlier day on the pages."""
    morning.run([(bs(name="Business Standard.pdf"), BS)])
    old = {**bs(name="Business Standard.pdf"), "edition_dates": ["2026-12-14"]}
    morning.run([(old, BS)], minute=25)
    assert morning.papers()["BS"]["status"] == "MISSING" and morning.flags() == []


def test_p9_3_a_supplement_with_more_pages_does_not_hide_the_lost_main_paper(morning):
    """Mondays: ET in two files. The main paper of 12 pages is refused by Drive while the supplement brings 20."""
    main = tg.paper_doc("ET", ch=tg.chunk(page_notes=tg.notes(1, 12), red_flags=[tg.flag(5, "Marico", typ="fraud_or_forensic", summary=FRAUD)]))
    wealth = tg.paper_doc("ET", file_index=2, total=20, name="ET Wealth SYNTHETIC 16-12-2026.pdf")
    morning.run([(main, ET)])
    morning.run([(main, ET), (wealth, ET2)], broken=[ET], minute=25)
    assert morning.flags() == ["MARICO"] and morning.papers()["ET"]["pages_read"] == 12
    morning.run([(main, ET), (wealth, ET2)], minute=40)
    assert morning.flags() == ["MARICO"] and morning.papers()["ET"]["pages_read"] == 32


def test_p9_3_a_magazine_is_kept_too(morning):
    mag = tg.paper_doc("MAG1", name="Capital Market SYNTHETIC 16-12-2026.pdf")
    morning.run([(bs(), BS), (mag, tg.FID["MAG1"])])
    morning.run([(bs(), BS), (mag, tg.FID["MAG1"])], broken=[tg.FID["MAG1"]], minute=25)
    assert morning.papers()["MAG1"]["status"] == "READ" and morning.papers()["BS"]["note"] is None


@pytest.mark.parametrize("text", ["{broken", "[]", json.dumps({"date": "2026-12-15"})])
def test_p9_3_a_stored_file_that_cannot_be_used_is_replaced(morning, text):
    morning.run([(bs(), BS)])
    git(morning.clone, "fetch", "-q", "origin", "news-facts"), git(morning.clone, "checkout", "-q", "--detach", "FETCH_HEAD")
    (morning.clone / f"{tg.DATE}/facts_{tg.DATE}.json").write_text(text)
    git(morning.clone, "commit", "-qam", "damaged"), git(morning.clone, "push", "-q", "origin", "HEAD:refs/heads/news-facts")
    fe = tg.paper_doc("FE")
    assert morning.run([(fe, FE)], minute=25) == (0, 0) and morning.papers()["FE"]["status"] == "READ"


# ---------------------------------------------------------------- P8-3: why Buy is closed, and papers that are not in the list
def morning_list(published="2026-12-11T08:38:42+05:30", made="2026-12-11T08:38:26+05:30", blocks=(), mode="morning", **news):
    d = th.latest(mode=mode, published=published, generated=made)
    t = d["todays_list"]
    t.update(buy_status="BLOCKED" if blocks else "OPEN", buy_blocked_reasons=list(blocks),
             buy_blocked_text="No new buys today: SYNTHETIC reason. Every candidate is listed under WATCH with its blocking codes." if blocks else None)
    t["news_status"].update({"edition": "2026-12-11", "reader_published": True, **news})
    return d


def read_at(hm, status="PARTIAL"):
    return {"date": "2026-12-11", "status": status, "kind": "gemini_script", "at": f"2026-12-11T{hm}:00+05:30"}


FILINGS_OK = [{"date": "2026-12-11", "status": "OK", "failed": []}]


def health(h, m, **kw):
    kw.setdefault("runs", [read_at("08:37")])
    return th.build(th.at(11, h, m), filings=FILINGS_OK, **kw)


@pytest.mark.parametrize("code", ["RED_FLAG_CHECK_INCOMPLETE", "STORE_NOT_VERIFIED", "QUALITY_LISTS_MISSING", "REGIME_UNKNOWN", "UNIVERSE_TOO_SMALL", "A_CODE_OF_TOMORROW"])
def test_p8_3_a_fault_that_closes_buy_is_red_at_the_look_of_the_whole_chain(code):
    r = health(9, 45, latest=morning_list(blocks=[code]))
    assert th.classes(r) == [("OPERATIONAL", "buy_closed")] and code in r["problems"][0]["text"] and "SYNTHETIC reason" in r["problems"][0]["text"]
    assert r["checks"]["buy_closed"] == {"state": "PROBLEM", "reasons": [code]}


def test_p8_3_the_market_brake_is_a_rule_and_the_pause_is_jays_own():
    r = health(9, 45, latest=morning_list(blocks=["REGIME_RISK_OFF"]))
    assert r["ok"] and r["checks"]["buy_closed"] == {"state": "OK", "reasons": ["REGIME_RISK_OFF"]} and not any("Buy is closed" in n for n in r["notes"])
    r = health(9, 45, latest=morning_list(blocks=["REGIME_RISK_OFF", "PAUSED"]))
    assert r["ok"] and any("Buy is closed" in n and "PAUSED" in n for n in r["notes"])
    assert health(9, 45, latest=morning_list())["checks"]["buy_closed"] == {"state": "OK", "reasons": []}


def test_p8_3_before_the_last_list_is_due_and_on_an_evening_list_it_is_a_note():
    early = health(8, 50, latest=morning_list(blocks=["RED_FLAG_CHECK_INCOMPLETE"]))         # the list with the papers can still open it
    assert early["ok"] and any("RED_FLAG_CHECK_INCOMPLETE" in n for n in early["notes"])
    eve = health(19, 40, latest=morning_list("2026-12-11T19:30:00+05:30", "2026-12-11T19:29:00+05:30", ["STORE_NOT_VERIFIED"], "evening"))
    assert eve["checks"]["buy_closed"]["state"] == "NOTED" and ("OPERATIONAL", "buy_closed") not in th.classes(eve)
    late = health(18, 58, latest=morning_list(blocks=["STORE_NOT_VERIFIED"]))                 # real, 21 Dec 2026: the trading day is over
    assert late["checks"]["buy_closed"]["state"] == "NOTED" and ("OPERATIONAL", "buy_closed") not in th.classes(late)


def test_p8_3_old_prices_are_one_problem_not_two():
    late = dict(manifest={"target_session": "2026-12-09", "pending": []}, tags=set(), logs=[th.log("2026-12-11", "success", "morning", "2026-12-09", "11")])
    r = health(9, 45, latest=morning_list(blocks=["STALE_DATA", "STORE_INCOMPLETE"]), **late)
    assert ("OPERATIONAL", "market_data") in th.classes(r) and ("OPERATIONAL", "buy_closed") not in th.classes(r)
    assert r["checks"]["buy_closed"]["state"] == "PROBLEM_UPSTREAM"
    r = health(9, 45, latest=morning_list(blocks=["STALE_DATA", "LEDGER_INVALID"]), **late)
    assert ("OPERATIONAL", "buy_closed") in th.classes(r)


def test_p8_3_papers_read_after_the_list_on_the_site_are_named():
    r = health(9, 45, latest=morning_list(), runs=[read_at("08:37", "NO_PAPERS"), read_at("08:52", "READ")])
    assert th.classes(r) == [("OPERATIONAL", "papers_in_list")]
    assert "08:52" in r["problems"][0]["text"] and "08:38" in r["problems"][0]["text"]


@pytest.mark.parametrize("news", [{"reader_published": False}, {"edition": "2026-12-10"}])
def test_p8_3_a_list_made_after_the_papers_but_without_them_is_named(news):
    assert th.classes(health(9, 45, latest=morning_list(**news))) == [("OPERATIONAL", "papers_in_list")]


@pytest.mark.parametrize("h,m,kw,state", [
    (9, 45, dict(latest=morning_list()), "OK"),
    (9, 20, dict(latest=morning_list(), runs=[read_at("08:52")]), "PENDING"),                     # the last list is due at 09:30
    (11, 0, dict(latest=morning_list(), runs=[read_at("10:45")]), "PENDING"),                     # half an hour for the run it starts
    (11, 20, dict(latest=morning_list(), runs=[read_at("10:45")]), "PROBLEM"),
    (15, 0, dict(latest=morning_list(), runs=[read_at("08:37"), read_at("14:05")]), "OK"),        # from 13:30 on they are for the evening
    (15, 45, dict(latest=morning_list(), runs=[read_at("08:52")]), "NOT_APPLICABLE"),             # the evening list has them
    (9, 45, dict(latest=morning_list(), runs=[read_at("08:52", "NO_PAPERS")]), "NOT_APPLICABLE"),
    (9, 45, dict(latest=morning_list(), runs=th.GOOD_RUNS), "NOT_APPLICABLE"),                    # a line without a time proves nothing
    (19, 40, dict(latest=morning_list("2026-12-11T19:30:00+05:30", "2026-12-11T19:29:00+05:30", mode="evening"), runs=[read_at("08:52")]), "NOT_APPLICABLE")])
def test_p8_3_no_false_alarm_about_the_papers(h, m, kw, state):
    r = health(h, m, **kw)
    assert r["checks"]["papers_in_list"]["state"] == state and (("OPERATIONAL", "papers_in_list") in th.classes(r)) is (state == "PROBLEM")


def test_p8_3_the_last_time_for_facts_is_the_imports_own():
    assert H.PAPERS_FOR_THE_MORNING_UNTIL == gi.MORNING_UNTIL


def test_p8_3_a_gate_that_dies_gets_the_banner_and_the_second_try():
    j = jobs("daily_run.yml")["on-failure"]
    cond = " ".join(j["if"].split())
    assert cond.endswith("|| always() && needs.gate.result == 'failure' && github.event_name == 'workflow_dispatch' && inputs.mode == 'morning' && github.ref == 'refs/heads/main'")
    env = next(s for s in j["steps"] if s.get("id") == "st")["env"]
    assert "needs.gate.result == 'failure' && 'Mode and skip check'" in env["FAILED_STEP"] and "|| inputs.attempt" in env["ATTEMPT"]


# ---------------------------------------------------------------- P8-5: started by hand on another branch
@pytest.mark.parametrize("name", ["past_members.yml", "filings_fetch.yml", "gemini_import.yml"])
def test_p8_5_every_job_that_writes_live_data_starts_only_on_main(tmp_path, name):
    for key, job in jobs(name).items():
        first = job["steps"][0]
        assert "Guard" in first["name"] and "if" not in first and not first.get("continue-on-error"), key
        for ref, ok in (("refs/heads/all-companies", False), ("refs/heads/main", True)):
            r = subprocess.run(["bash", "-e", "-c", first["run"]], cwd=tmp_path, capture_output=True, text=True,
                               env={**os.environ, "GITHUB_REF": ref, "GITHUB_EVENT_NAME": "workflow_dispatch"})
            assert (r.returncode == 0) is ok and ("::error::" in r.stdout) is (not ok), key


# ---------------------------------------------------------------- P8-6: a red evening run is said the same evening
RED = "workflow_run daily-run mode evening trigger workflow_run attempt 1 failure run 2"


def evening(h, m, logs, **kw):
    args = dict(expected=dt.date(2026, 12, 11), manifest={**th.MAN, "target_session": "2026-12-11"}, tags=set(), filings=FILINGS_OK,
                latest=morning_list(), runs=[read_at("08:37")])
    return th.build(th.at(11, h, m), logs=logs, **{**args, **kw})


def ran(status, mode, asof, at, date="2026-12-11"):
    return {**th.log(date, status, mode, asof), "at": f"2026-12-{at}+05:30"}


MORNING = ran("success", "morning", "2026-12-10", "11T08:39:00")


@pytest.mark.parametrize("logs,trigger", [([MORNING, ran("failure", "evening", "2026-12-11", "11T19:22:00")], RED),
                                          ([MORNING, ran("failure", "evening", None, "11T19:22:00")], "schedule"),
                                          ([MORNING], RED), ([MORNING], RED.replace("failure", "timed_out"))])          # killed before it could write its log
def test_p8_6_a_red_evening_run_is_a_problem_at_once(logs, trigger):
    r = evening(19, 23, logs, trigger=trigger)
    assert r["checks"]["evening_run"]["state"] == "PROBLEM" and ("OPERATIONAL", "evening_run") in th.classes(r)
    assert "may still repair it" in next(p["text"] for p in r["problems"] if p["check"] == "evening_run")


@pytest.mark.parametrize("logs,trigger,state", [
    ([MORNING], "test", "PENDING"),
    ([MORNING, ran("failure", "evening", None, "11T19:22:00"), ran("success", "evening", "2026-12-11", "11T23:41:00")], "test", "OK"),
    ([MORNING, ran("failure", "evening", None, "11T02:40:00")], "workflow_run market-data trigger timer success run 5", "PENDING"),   # it was yesterday's
    ([MORNING], RED.replace("failure", "cancelled"), "PENDING"), ([MORNING], RED.replace("evening", "morning"), "PENDING")])
def test_p8_6_no_red_evening_without_a_failed_run_on_this_close(logs, trigger, state):
    r = evening(19, 25, logs, trigger=trigger)
    assert r["checks"]["evening_run"]["state"] == state and (("OPERATIONAL", "evening_run") in th.classes(r)) is False


def test_p8_6_the_time_of_a_run_comes_from_its_log(tmp_path):
    (tmp_path / "logs").mkdir()
    for n, head in ((1, "daily-run failure | mode evening | event workflow_run | commit 1cf | run 1 | 2026-12-28T13:53:10Z"), (2, "daily-run failure | mode evening")):
        (tmp_path / f"logs/2026-12-28_{n}.txt").write_text(head + "\n--- run_daily\n", encoding="utf-8")
    assert [x["at"] for x in H.daily_logs(tmp_path)] == ["2026-12-28T13:53:10Z", None]


# ---------------------------------------------------------------- P12-4: a run that waits already is the second try
def waits(i=7, title="daily-run mode morning trigger reader attempt 1", status="pending", branch="main"):
    return {"id": i, "display_title": title, "status": status, "head_branch": branch}


@pytest.mark.parametrize("run,found", [
    (waits(), "7"), (waits(status="queued"), "7"), (waits(title="daily-run mode morning trigger timer attempt 1"), "7"),
    (waits(title="daily-run mode morning trigger manual attempt 1"), "7"),
    (waits(status="completed"), None), (waits(status="in_progress"), None), (waits(i=1), None), (waits(branch="all-companies"), None),
    (waits(title="daily-run mode evening trigger workflow_run attempt 1"), None),
    (waits(title="daily-run mode morning trigger schedule attempt 1"), None),                     # GitHub's late clock may skip: no second try
    (waits(title="daily-run mode morning trigger retry attempt 2"), None), ({}, None), ("x", None)])
def test_p12_4_which_waiting_run_counts(run, found):
    assert rs.waiting_run({"workflow_runs": [run]}, "1") == found and rs.waiting_run(None, "1") is None and rs.waiting_run([run], "1") is None


def test_p12_4_the_pause_ends_when_a_run_waits():
    answers, slept, clock = [{"workflow_runs": []}, OSError("no answer"), {"workflow_runs": [waits()]}], [], [0.0]

    def fetch(path):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    def sleep(s):
        slept.append(s)
        clock[0] += s
    assert rs.wait_for_retry(300, "1", "a/b", fetch, sleep=sleep, clock=lambda: clock[0]) == "7" and sum(slept) == 2 * rs.LOOK_EVERY_S


def test_p12_4_without_another_run_the_pause_is_as_long_as_before():
    clock = [0.0]
    assert rs.wait_for_retry(300, "1", "a/b", lambda p: {"workflow_runs": []}, sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0]) is None
    assert clock[0] == 300


def test_p12_4_the_page_names_the_run_that_waits():
    at = dt.datetime(2026, 12, 31, 8, 49, tzinfo=IST)
    doc, retry = rs.failure_status("morning", "Build latest.json", "failure", "1", at, waiting="7")
    assert retry is False and doc["retry_at_ist"] == "2026-12-31T08:49+05:30" and "already waiting" in doc["note"]
    rs.check_public_safe(doc)
    doc, _ = rs.failure_status("morning", "Build latest.json", "failure", "2", at, waiting="7")   # the failed one was itself the retry
    assert doc["retry_at_ist"] == "2026-12-31T08:49+05:30" and "already waiting" in doc["note"]
    late = dt.datetime(2026, 12, 31, 15, 40, tzinfo=IST)                                          # its gate will send the waiting one away
    assert rs.failure_status("morning", "x", "failure", "1", late, waiting="7")[0]["retry_at_ist"] is None


def dispatch(tmp_path, answer):
    """The last step of job on-failure with a python that answers for run_status.py and a gh that writes down what it was asked."""
    step = next(s for s in jobs("daily_run.yml")["on-failure"]["steps"] if "Dispatch" in s.get("name", ""))
    for name, body in (("python", answer), ("gh", f'echo "$*" >> {tmp_path}/gh.txt'), ("sleep", f'echo "$1" >> {tmp_path}/sleep.txt')):
        (tmp_path / name).write_text("#!/bin/sh\n" + body + "\n"), (tmp_path / name).chmod(0o755)
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "a/b", "GITHUB_RUN_ID": "1", "WAIT_S": "300"})
    assert r.returncode == 0, r.stderr
    read = lambda f: (tmp_path / f).read_text() if (tmp_path / f).exists() else ""  # noqa: E731
    return read("gh.txt"), read("sleep.txt"), r.stdout


def test_p12_4_the_step_starts_no_second_try_behind_a_waiting_run(tmp_path):
    gh, _, out = dispatch(tmp_path, "echo 7")
    assert gh == "" and "run 7" in out


@pytest.mark.parametrize("answer,slept", [("exit 0", ""), ("exit 1", "300\n")])                    # nobody waits; the helper itself broke
def test_p12_4_the_step_starts_the_retry_when_nobody_waits(tmp_path, answer, slept):
    gh, sleep, _ = dispatch(tmp_path, answer)
    assert "trigger=retry -f attempt=2" in gh and sleep == slept


def test_p12_4_cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(rs, "github_runs", lambda repo, fetch=None: {"workflow_runs": [waits()]})
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    out = tmp_path / "s.json"
    assert rs.main(["failure", "--mode", "morning", "--now", "2026-12-31T08:49:00+05:30", "--run-id", "1", "--out", str(out)]) == 0
    assert "retry=false" in capsys.readouterr().out.splitlines() and "already waiting" in json.loads(out.read_text())["note"]
    assert rs.main(["wait", "--seconds", "300", "--run-id", "1"]) == 0 and capsys.readouterr().out == "7\n"
