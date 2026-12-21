"""Batch O, step O.5: repo size report and the history-rotation policy, tested ONLY on a tmp repo fixture (a bare
'origin' and a clone). The rotation keeps the head tree byte-for-byte, refuses excluded branches (paper-ledger),
and never pushes without --apply AND the confirmation variable."""
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import repo_size as rsz  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)


def sh(cwd, *args, env=None):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", **(env or {})})
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture(scope="module")
def _template(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("rotation")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    sh(work, "remote", "add", "origin", str(origin))
    for branch in ("daily-log", "paper-ledger", "redflag-archive"):
        sh(work, "checkout", "-q", "--orphan", branch)
        sh(work, "rm", "-rq", "--cached", ".", "--ignore-unmatch")
        for f in work.glob("*.txt"):
            f.unlink()
        for i in range(120, -1, -10):                      # one commit every 10 days, 120 days back to today
            day = NOW - dt.timedelta(days=i)
            (work / f"log_{i:03d}.txt").write_text(f"{branch} {day.date()}\n")
            sh(work, "add", "-A")
            stamp = day.strftime("%Y-%m-%dT%H:%M:%S+00:00")
            sh(work, "commit", "-q", "-m", f"{branch} {day.date()}",
               env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
        sh(work, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    sh(work, "fetch", "-q", "origin")
    return tmp_path


@pytest.fixture()
def repo(_template, tmp_path):
    """A fresh copy of the template (bare origin + clone) per test; the clone's origin URL points at the copy."""
    import shutil
    shutil.copytree(_template / "origin.git", tmp_path / "origin.git")
    shutil.copytree(_template / "work", tmp_path / "work")
    sh(tmp_path / "work", "remote", "set-url", "origin", str(tmp_path / "origin.git"))
    return {"work": tmp_path / "work", "origin": tmp_path / "origin.git"}


def remote_head(repo, b):
    return sh(repo["origin"], "rev-parse", f"refs/heads/{b}")


def test_report_counts_each_branch(repo):
    rep = rsz.report(repo["work"], ("daily-log", "paper-ledger", "news-facts"))
    by = {b["branch"]: b for b in rep["branches"]}
    assert by["daily-log"]["commits"] == 13 and by["daily-log"]["disk_bytes"] > 0 and by["daily-log"]["objects"] > 13
    assert by["daily-log"]["policy_keep_days"] == 90 and by["paper-ledger"]["excluded"]
    assert by["news-facts"] == {"branch": "news-facts", "present": False}
    assert "count" in rep["count_objects"] and rep["github_size_kb"] is None


def test_dry_run_builds_the_chain_but_changes_nothing(repo):
    before = remote_head(repo, "daily-log")
    out = rsz.rotate(repo["work"], "daily-log", now=NOW)
    assert out["applied"] is False and out["pushed"] is False and out["new_head"]
    assert out["commits_before"] == 13 and out["commits_after"] == 1 + 10    # days 90..0 kept (11 commits), 120..100 squashed
    assert remote_head(repo, "daily-log") == before
    new = out["new_head"]
    assert sh(repo["work"], "rev-parse", new + "^{tree}") == sh(repo["work"], "rev-parse", before + "^{tree}")
    assert sh(repo["work"], "rev-parse", "refs/rotation/daily-log") == new
    assert sh(repo["work"], "rev-list", "--count", new) == "11"


def test_apply_needs_the_confirmation_variable(repo):
    before = remote_head(repo, "daily-log")
    with pytest.raises(rsz.RotateError, match="ROTATE_CONFIRM"):
        rsz.rotate(repo["work"], "daily-log", now=NOW, apply=True, env={})
    with pytest.raises(rsz.RotateError):
        rsz.rotate(repo["work"], "daily-log", now=NOW, apply=True, env={"ROTATE_CONFIRM": "rotate ci-log"})
    assert remote_head(repo, "daily-log") == before
    out = rsz.rotate(repo["work"], "daily-log", now=NOW, apply=True, env={"ROTATE_CONFIRM": "rotate daily-log"})
    assert out["pushed"] is True
    after = remote_head(repo, "daily-log")
    assert after != before
    assert sh(repo["origin"], "rev-parse", after + "^{tree}") == sh(repo["origin"], "rev-parse", before + "^{tree}")
    # the kept commits keep their messages and dates
    assert sh(repo["origin"], "log", "-1", "--format=%s %cI", after) == sh(repo["origin"], "log", "-1",
                                                                            "--format=%s %cI", before)


def test_paper_ledger_and_other_excluded_branches_are_refused(repo):
    for b in ("paper-ledger", "backtest-log", "main", "market-data"):
        with pytest.raises(rsz.RotateError, match="excluded"):
            rsz.rotate(repo["work"], b, now=NOW, apply=True, env={"ROTATE_CONFIRM": f"rotate {b}"})
    with pytest.raises(rsz.RotateError, match="no rotation policy"):
        rsz.rotate(repo["work"], "some-branch", now=NOW)


def test_redflag_archive_keeps_at_least_its_30_days(repo):
    with pytest.raises(rsz.RotateError, match="at least 30 days"):
        rsz.rotate(repo["work"], "redflag-archive", keep_days=20, now=NOW)
    out = rsz.rotate(repo["work"], "redflag-archive", now=NOW)
    assert out["commits_after"] == 1 + 4                                   # days 30, 20, 10, 0 kept
    files = sh(repo["work"], "ls-tree", "--name-only", out["new_head"]).split()
    assert len(files) == 13                                                 # every day file is still in the tree


def test_cli_refuses_without_confirmation(repo, capsys):
    assert rsz.main(["rotate", "--repo", str(repo["work"]), "--branch", "daily-log", "--now", NOW.isoformat(),
                     "--apply"]) == 3
    assert "REFUSED" in capsys.readouterr().err


def test_never_run_by_a_workflow():
    wf = ENGINE.parent / ".github" / "workflows"
    for p in wf.glob("*.yml"):
        assert "repo_size.py rotate" not in p.read_text(encoding="utf-8"), p.name


def test_every_data_branch_is_in_the_size_report():
    """Audit finding 08-15: history-log and web-facts were missing; the list now follows the no-deploy list."""
    from ops import nodeploy
    assert set(rsz.DATA_BRANCHES) == set(nodeploy.NO_DEPLOY_BRANCHES) and {"history-log", "web-facts"} <= set(rsz.DATA_BRANCHES)
    r = subprocess.run([sys.executable, str(ENGINE / "ops" / "repo_size.py"), "--help"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
