"""Batch O, step O.8: the daily annotated tag ledger-<date> on the paper-ledger commit (chain head, date, events,
NAV). Idempotent: same content -> skip; other content -> fail loudly, never overwrite. Tmp git repos only."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import ledger_tag as lt  # noqa: E402

SHA = "ab" * 32
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def sh(cwd, *args):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def commit_anchor(work, **kw):
    a = {"schema": 1, "events": 12, "head_sha": SHA, "data_asof": "2026-12-10", "nav_inr": 1003456.78, **kw}
    (work / "ledger_anchor.json").write_text(json.dumps(a))
    sh(work, "add", "-A")
    sh(work, "commit", "-q", "-m", f"paper ledger evening {kw}")
    sh(work, "push", "-q", "origin", "HEAD:refs/heads/paper-ledger")


@pytest.fixture()
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    sh(work, "remote", "add", "origin", str(origin))
    sh(work, "checkout", "-q", "-b", "paper-ledger")
    commit_anchor(work)
    return {"work": work, "origin": origin}


def test_message_holds_head_date_events_and_nav():
    m = lt.message({"data_asof": "2026-12-10", "events": 12, "head_sha": SHA, "nav_inr": 1003456.78})
    assert m.splitlines()[1:] == ["date 2026-12-10", "events 12", f"head_sha {SHA}", "nav_inr 1003456.78"]
    assert "nav_inr unknown" in lt.message({"data_asof": "2026-12-10", "events": 0, "head_sha": "", "nav_inr": None})
    with pytest.raises(lt.TagError):
        lt.message({"data_asof": "10-12-2026", "head_sha": SHA})


def test_tag_is_created_pushed_and_annotated(repo):
    out = lt.tag(repo["work"], push=True)
    assert out == {"tag": "ledger-2026-12-10", "status": "created", "commit": sh(repo["work"], "rev-parse", "HEAD"),
                   "pushed": True}
    assert sh(repo["origin"], "cat-file", "-t", "refs/tags/ledger-2026-12-10") == "tag"
    body = sh(repo["origin"], "for-each-ref", "--format=%(contents)", "refs/tags/ledger-2026-12-10")
    assert f"head_sha {SHA}" in body and "date 2026-12-10" in body and "nav_inr 1003456.78" in body


def test_same_content_again_is_skipped(repo):
    lt.tag(repo["work"], push=True)
    again = lt.tag(repo["work"], push=True)
    assert again["status"] == "exists-same"
    # also from a fresh clone that has no local tag yet (the next workflow run)
    fresh = repo["work"].parent / "fresh"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "paper-ledger", str(repo["origin"]), str(fresh)],
                   check=True, env=ENV)
    assert lt.tag(fresh, push=True)["status"] == "exists-same"


def test_other_content_fails_loudly_and_never_overwrites(repo, capsys):
    lt.tag(repo["work"], push=True)
    before = sh(repo["origin"], "rev-parse", "refs/tags/ledger-2026-12-10")
    commit_anchor(repo["work"], events=13, nav_inr=999.0)          # the ledger changed after the tag, same date
    with pytest.raises(lt.TagError, match="OTHER content"):
        lt.tag(repo["work"], push=True)
    assert sh(repo["origin"], "rev-parse", "refs/tags/ledger-2026-12-10") == before
    assert lt.main(["tag", "--repo", str(repo["work"]), "--push"]) == 1
    assert "::error::ledger tag" in capsys.readouterr().out
    # a new close date gets its own tag
    commit_anchor(repo["work"], data_asof="2026-12-11")
    assert lt.tag(repo["work"], push=True)["tag"] == "ledger-2026-12-11"


def test_workflow_tags_after_the_ledger_push_on_evening_runs_only():
    daily = (ENGINE.parent / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
    i_ledger = daily.index("- name: Push paper ledger (evening, morning, weekly)")
    i_tag = daily.index("- name: Tag the paper ledger (evening)")
    assert i_ledger < i_tag
    blk = daily[i_tag:].split("\n      - name:")[0]
    assert "if: env.MODE == 'evening'" in blk and "python engine/ops/ledger_tag.py tag --repo .data/paper-ledger --push" in blk
    assert "git tag -f" not in daily and "push -f" not in daily.split("Tag the paper ledger")[1].split("- name:")[0]
    src = (ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert '"nav_inr": round(nav_now, 2) if nav_now is not None else None' in src
