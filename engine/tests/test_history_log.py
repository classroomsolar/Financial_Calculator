"""MG-1 engine part (G081 part 2, D-08): the dated latest.json history on the orphan branch history-log.

engine/ops/history_log.py is tested directly; .github/scripts/push_history.sh is run for real against a local bare
git repository (the push_log.sh pattern of test_audit_b3_workflows.py)."""
import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import history_log as hl, nodeploy  # noqa: E402

REPO = ENGINE.parent
SCRIPT = REPO / ".github" / "scripts" / "push_history.sh"
DAILY = (REPO / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")


def latest_doc(tag="x"):
    return {"schema_version": "2.1", "data_asof": "2026-12-17", "tag": tag,
            "price_history": {"RELIANCE": [[1, 2]]},
            "news": {"items": [{"summary": "long news"}]},
            "watchlist": [{"symbol": "RELIANCE", "rank": 1, "components": {"quality": 0.9}},
                          {"symbol": "TCS", "rank": 2}],
            "todays_list": {"buy": [{"symbol": "RELIANCE"}], "signal_close": "2026-12-17"}}


def read_gz(p):
    return json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))


# ---------------------------------------------------------------- trim, privacy, file name
def test_history_copy_is_trimmed_and_public_safe(tmp_path):
    doc = latest_doc()
    src = tmp_path / "latest.json"
    src.write_text(json.dumps(doc), encoding="utf-8")
    info = hl.add(src, tmp_path / "b", "morning", "2026-12-18")
    assert info["file"] == "history/2026-12-18_morning.json.gz"
    got = read_gz(tmp_path / "b" / info["file"])
    assert "price_history" not in got and "news" not in got
    assert all("components" not in r for r in got["watchlist"])
    assert got["todays_list"] == doc["todays_list"] and got["watchlist"][1] == {"symbol": "TCS", "rank": 2}
    assert hl.privacy_errors(got) == []
    assert json.loads(src.read_text())["price_history"]                 # the input file is not changed
    # the no-deploy markers: website/vercel.json (what Vercel reads, Root Directory website) and a root copy
    assert (tmp_path / "b" / nodeploy.VERCEL_PATH).read_text() == nodeploy.VERCEL_TEXT
    assert (tmp_path / "b" / "vercel.json").read_text() == nodeploy.VERCEL_TEXT


def test_real_dry_run_file_trims_and_passes_the_privacy_walk():
    p = REPO / "website" / "data" / "latest.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    small = hl.trim(doc)
    assert hl.privacy_errors(small) == []
    assert len(hl.gz_bytes(small)) < len(p.read_bytes()) / 4             # gzip + trim: a small fraction of the file


def test_private_value_is_refused_and_nothing_written(tmp_path):
    doc = latest_doc()
    doc["note"] = "client ABCDE1234F"                                   # PAN-like value
    src = tmp_path / "latest.json"
    src.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="privacy"):
        hl.add(src, tmp_path / "b", "evening", "2026-12-18")
    assert not (tmp_path / "b").exists()
    assert hl.main(["add", "--latest", str(src), "--branch-dir", str(tmp_path / "b"), "--mode", "evening",
                    "--date", "2026-12-18"]) == 3


@pytest.mark.parametrize("date,mode", [("2026-12-18", "intraday"), ("18-12-2026", "morning"), ("2026-12-18", "")])
def test_bad_mode_or_date_is_refused(date, mode):
    with pytest.raises(ValueError):
        hl.file_name(date, mode)


def test_gzip_is_deterministic():
    assert hl.gz_bytes(latest_doc()) == hl.gz_bytes(latest_doc())


def test_window_keeps_newest_by_date_then_morning_before_evening(tmp_path):
    h = tmp_path / "history"
    h.mkdir()
    for n in ("2026-12-17_evening.json.gz", "2026-12-18_evening.json.gz", "2026-12-18_morning.json.gz",
              "2026-12-16_morning.json.gz", "notes.txt"):
        (h / n).write_bytes(b"x")
    gone = hl.prune(h, keep=2)
    assert sorted(p.name for p in h.iterdir()) == ["2026-12-18_evening.json.gz", "2026-12-18_morning.json.gz"]
    assert set(gone) == {"notes.txt", "2026-12-16_morning.json.gz", "2026-12-17_evening.json.gz"}


# ---------------------------------------------------------------- push_history.sh, run for real
def git(*args, cwd):
    r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.fixture()
def remote(tmp_path):
    git("init", "-q", "--bare", str(tmp_path / "remote.git"), cwd=tmp_path)
    return tmp_path


def push(tmp_path, mode, day, month, tag="x", **env):
    src = tmp_path / "latest.json"
    src.write_text(json.dumps(latest_doc(tag)), encoding="utf-8")
    e = {**os.environ, "HISTORY_REMOTE": str(tmp_path / "remote.git"), "HISTORY_SLEEP_S": "0", "HISTORY_TRIES": "2",
         "HISTORY_DATE": day, "HISTORY_MONTH": month, "GITHUB_RUN_ID": "1", "GITHUB_SHA": "abc", "PYTHON": sys.executable,
         **{k: str(v) for k, v in env.items()}}
    e.pop("TOKEN", None)
    return subprocess.run(["bash", str(SCRIPT), str(src), mode], cwd=str(tmp_path), env=e, capture_output=True, text=True)


def tree(tmp_path):
    return git("ls-tree", "-r", "--name-only", "history-log", cwd=tmp_path / "remote.git").split()


def commits(tmp_path):
    return git("rev-list", "history-log", cwd=tmp_path / "remote.git").split()


def test_push_history_creates_the_branch_then_appends_in_the_same_month(remote):
    r = push(remote, "morning", "2026-12-18", "2026-12")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(tree(remote)) == ["history/2026-12-18_morning.json.gz", "reset_month.txt", "vercel.json",
                                    "website/vercel.json"]
    r = push(remote, "evening", "2026-12-18", "2026-12")
    assert r.returncode == 0 and "monthly reset" not in r.stdout, r.stdout
    assert len(commits(remote)) == 2 and "history/2026-12-18_evening.json.gz" in tree(remote)
    # the same list again: nothing new, no commit
    r = push(remote, "evening", "2026-12-18", "2026-12")
    assert r.returncode == 0 and "already has this copy" in r.stdout and len(commits(remote)) == 2


def test_history_reset_keeps_newest_260(remote, tmp_path):
    # a branch of the old month holding 262 files over two commits
    w = tmp_path / "seed"
    git("init", "-q", str(w), cwd=tmp_path)
    git("symbolic-ref", "HEAD", "refs/heads/history-log", cwd=w)
    (w / "history").mkdir()
    names = []
    for d in range(131):
        day = f"2026-{6 + d // 28:02d}-{1 + d % 28:02d}"
        for m in ("morning", "evening"):
            names.append(f"{day}_{m}.json.gz")
            (w / "history" / names[-1]).write_bytes(hl.gz_bytes({"d": day, "m": m}))
    (w / "reset_month.txt").write_text("2026-11\n")
    nodeploy.write(w)
    for msg in ("one", "two"):
        (w / "seed.txt").write_text(msg)
        git("add", "-A", cwd=w)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg, cwd=w)
    git("push", "-q", str(tmp_path / "remote.git"), "HEAD:refs/heads/history-log", cwd=w)
    assert len(commits(remote)) == 2

    r = push(remote, "morning", "2026-12-18", "2026-12", HISTORY_KEEP=260)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "monthly reset 2026-12" in r.stdout
    kept = sorted(n.split("/")[1] for n in tree(remote) if n.startswith("history/"))
    want = sorted(names + ["2026-12-18_morning.json.gz"], key=hl._key)[-260:]
    assert kept == sorted(want) and len(kept) == 260
    assert "history/2026-12-18_morning.json.gz" in tree(remote)
    assert len(commits(remote)) == 1                                     # one orphan commit: old history dropped
    assert git("show", "history-log:reset_month.txt", cwd=remote / "remote.git").strip() == "2026-12"
    assert git("show", "history-log:website/vercel.json", cwd=remote / "remote.git") == nodeploy.VERCEL_TEXT
    # every kept file is byte-identical to the one before the reset
    for n in want[:-1]:
        assert git("rev-parse", f"history-log:history/{n}", cwd=remote / "remote.git") == \
            subprocess.run(["git", "hash-object", str(w / "history" / n)], capture_output=True, text=True).stdout
    # next run in the same month appends normally
    r = push(remote, "evening", "2026-12-18", "2026-12")
    assert r.returncode == 0 and "monthly reset" not in r.stdout and len(commits(remote)) == 2


def test_push_history_gives_up_with_a_warning_and_never_prints_the_remote(remote, tmp_path):
    r = push(remote, "morning", "2026-12-18", "2026-12", HISTORY_REMOTE=str(tmp_path / "missing.git"))
    assert r.returncode == 1 and "::warning::push_history.sh: history-log not updated after 2 tries" in r.stdout
    assert "missing.git" not in r.stdout + r.stderr


def test_push_history_refuses_another_mode_and_a_private_copy(remote, tmp_path):
    assert push(remote, "intraday", "2026-12-19", "2026-12").returncode == 2
    src = tmp_path / "latest.json"
    doc = latest_doc()
    doc["contact"] = "someone@example.com"
    src.write_text(json.dumps(doc), encoding="utf-8")
    e = {**os.environ, "HISTORY_REMOTE": str(tmp_path / "remote.git"), "HISTORY_SLEEP_S": "0", "PYTHON": sys.executable,
         "HISTORY_DATE": "2026-12-18", "HISTORY_MONTH": "2026-12"}
    r = subprocess.run(["bash", str(SCRIPT), str(src), "morning"], env=e, capture_output=True, text=True)
    assert r.returncode == 2 and "refused" in r.stdout
    assert git("branch", "--list", cwd=tmp_path / "remote.git").strip() == ""      # nothing pushed


def test_push_history_keeps_the_weekly_copy_beside_the_same_days_morning_copy(remote):
    # G282: a weekly run pushes history/<date>_weekly.json.gz; the mode in the name keeps both copies
    assert push(remote, "morning", "2026-12-19", "2026-12", tag="m").returncode == 0
    r = push(remote, "weekly", "2026-12-19", "2026-12", tag="w")
    assert r.returncode == 0 and "history/2026-12-19_weekly.json.gz" in r.stdout, r.stdout + r.stderr
    t = tree(remote)
    assert "history/2026-12-19_weekly.json.gz" in t and "history/2026-12-19_morning.json.gz" in t
    assert len(commits(remote)) == 2


# ---------------------------------------------------------------- the workflow step
def test_daily_run_history_step_never_fails_the_run():
    blk = re.split(r"\n(?=      - (?:name|uses):)", DAILY)
    step = [b for b in blk if b.lstrip().startswith("- name: Push the dated list copy to history-log")]
    assert len(step) == 1
    s = step[0]
    assert "continue-on-error: true" in s
    assert "steps.validate.outcome == 'success'" in s and "env.MODE == 'morning' || env.MODE == 'evening'" in s
    assert "bash .github/scripts/push_history.sh website/data/latest.json \"$MODE\"" in s
    assert "TOKEN: ${{ github.token }}" in s and "secrets." not in s
    assert "history-log" in nodeploy.NO_DEPLOY_BRANCHES
    # the step comes after the list was committed and before the failed-step record
    assert DAILY.index("- name: Commit latest.json only") < DAILY.index(s) < DAILY.index("- name: Record the failed step")
