"""G279 (AR-O32, Check 3, D145; G102, AD16): the direct-push check runs in its OWN workflow on every push to main, is
never cancelled by a later push, and checks EVERY commit of the push (github.event.before..after), not only the head.

Before G279 it was the last step of ci.yml job `changes`; ci.yml has `cancel-in-progress: true`, so a second push to
main cancelled the first run before the check (five main commits since 17 Dec were never checked), and a multi-commit
push had only its head sha checked.

Helper: .github/scripts/direct_push_check.py (stdlib; the API is injected here, so no network in these tests).
The workflow-file tests need PyYAML: CI installs the pinned pyyaml (G117), so in CI a missing PyYAML FAILS them."""
import importlib.util
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
WF = REPO / ".github" / "workflows"
NEW_WF = WF / "direct_push_check.yml"
SCRIPT = REPO / ".github" / "scripts" / "direct_push_check.py"
ZERO = "0" * 40
SHA = {k: (k * 40)[:40] for k in "abcdef"}          # aaaa..., bbbb..., ...


def _mod():
    spec = importlib.util.spec_from_file_location("direct_push_check", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _yaml():
    try:
        import yaml
    except ImportError:
        if os.environ.get("CI", "").lower() == "true":
            pytest.fail("PyYAML is missing in CI: install the pinned pyyaml (ci.yml, G117)", pytrace=False)
        pytest.skip("PyYAML not installed (local run)")
    return yaml


class Seq(list):
    """Successive answers for one path (one per call)."""


class FakeApi:
    """Answers GitHub REST paths from a dict (first matching prefix); records every call. A Seq gives one answer per
    call; an answer that is an Exception is raised."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        for key, val in self.answers.items():
            if path.startswith(key):
                val = val.pop(0) if isinstance(val, Seq) else val
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(f"unexpected API call {path}")


def merged(n):
    return [{"number": n, "merged_at": "2026-12-19T10:00:00Z", "state": "closed"}]


def compare(*shas, total=None):
    return {"status": "ahead", "total_commits": len(shas) if total is None else total,
            "commits": [{"sha": s} for s in shas]}


def run(api, before, after, forced="false", actor="jay", sleeps=None):
    m = _mod()
    slept = sleeps if sleeps is not None else []
    return m.check(api, "o/r", before, after, forced, actor, sleep=slept.append)


# ---------------------------------------------------------------- helper logic

def test_every_commit_of_a_multi_commit_push_is_checked():
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"], SHA["b"], SHA["c"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": merged(1),
                   f"/repos/o/r/commits/{SHA['b']}/pulls": merged(1),
                   f"/repos/o/r/commits/{SHA['c']}/pulls": merged(2)})
    res = run(api, SHA["f"], SHA["c"])
    assert res["ok"] is True and res["checked"] == [SHA["a"], SHA["b"], SHA["c"]]
    assert api.calls[0] == f"/repos/o/r/compare/{SHA['f']}...{SHA['c']}?per_page=100&page=1"
    assert sum("/pulls" in c for c in api.calls) == 3


def test_a_commit_with_no_pr_fails_and_is_listed_after_one_wait():
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"], SHA["b"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": merged(1),
                   f"/repos/o/r/commits/{SHA['b']}/pulls": []})
    sleeps = []
    res = run(api, SHA["f"], SHA["b"], sleeps=sleeps)
    assert res["ok"] is False and res["no_pr"] == [SHA["b"]]
    assert sleeps == [30], "M6: one 30 s wait before failing (GitHub may not have linked the commit yet)"
    assert api.calls.count(f"/repos/o/r/commits/{SHA['b']}/pulls") == 2
    assert api.calls.count(f"/repos/o/r/commits/{SHA['a']}/pulls") == 1, "a commit already in a PR is not asked again"


def test_a_commit_linked_on_the_second_ask_passes():
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": Seq([[], merged(7)])})
    res = run(api, SHA["f"], SHA["a"])
    assert res["ok"] is True and res["no_pr"] == []


def test_an_open_unmerged_pr_does_not_count():
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": [{"number": 3, "merged_at": None, "state": "open"}]})
    res = run(api, SHA["f"], SHA["a"])
    assert res["ok"] is False and res["no_pr"] == [SHA["a"]]


def test_zero_before_falls_back_to_the_head_commit_and_says_so():
    api = FakeApi({f"/repos/o/r/commits/{SHA['c']}/pulls": merged(4)})
    res = run(api, ZERO, SHA["c"])
    assert res["ok"] is True and res["checked"] == [SHA["c"]]
    assert not any("/compare/" in c for c in api.calls)
    assert any("head commit only" in n and "all zeros" in n for n in res["notes"])


def test_force_push_falls_back_to_the_head_commit_and_says_so():
    api = FakeApi({f"/repos/o/r/commits/{SHA['c']}/pulls": []})
    res = run(api, SHA["f"], SHA["c"], forced="true")
    assert res["ok"] is False and res["checked"] == [SHA["c"]] and res["no_pr"] == [SHA["c"]]
    assert not any("/compare/" in c for c in api.calls)
    assert any("head commit only" in n and "force push" in n for n in res["notes"])


def test_a_diverged_or_failed_compare_falls_back_to_the_head_commit():
    for answer in ({"status": "diverged", "total_commits": 2, "commits": [{"sha": SHA["a"]}, {"sha": SHA["c"]}]},
                   OSError("network down")):
        api = FakeApi({"/repos/o/r/compare/": Seq([answer]),
                       f"/repos/o/r/commits/{SHA['c']}/pulls": merged(5)})
        res = run(api, SHA["f"], SHA["c"])
        assert res["ok"] is True and res["checked"] == [SHA["c"]], answer
        assert any("head commit only" in n for n in res["notes"])


def test_compare_pages_are_all_read():
    shas = [f"{i:040x}" for i in range(1, 151)]
    api = FakeApi({"/repos/o/r/compare/": Seq([compare(*shas[:100], total=150), compare(*shas[100:], total=150)]),
                   "/repos/o/r/commits/": merged(9)})
    res = run(api, SHA["f"], shas[-1])
    assert res["ok"] is True and res["checked"] == shas
    assert f"/repos/o/r/compare/{SHA['f']}...{shas[-1]}?per_page=100&page=2" in api.calls


def test_the_bot_push_is_exempt_exactly_as_before_and_nothing_wider():
    # same rule as the old ci.yml step: the push ACTOR github-actions[bot] (daily-run, algo-stats and benchmarks-weekly
    # commit to main with the GITHUB_TOKEN). A human push of a commit authored by the bot is NOT exempt.
    api = FakeApi({})
    res = run(api, SHA["f"], SHA["c"], actor="github-actions[bot]")
    assert res["ok"] is True and api.calls == [] and any("github-actions[bot]" in n for n in res["notes"])
    m = _mod()
    assert m.EXEMPT_ACTORS == ("github-actions[bot]",)
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["c"]), f"/repos/o/r/commits/{SHA['c']}/pulls": []})
    assert run(api, SHA["f"], SHA["c"], actor="github-actions").get("ok") is False


def test_an_api_error_on_a_commit_is_a_warning_never_a_red_run():
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"], SHA["b"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": Seq([OSError("503")] * 2),
                   f"/repos/o/r/commits/{SHA['b']}/pulls": merged(1)})
    res = run(api, SHA["f"], SHA["b"])
    assert res["ok"] is True and res["unknown"] == [SHA["a"]] and res["no_pr"] == []


def test_bad_inputs_are_refused_not_guessed():
    m = _mod()
    with pytest.raises(ValueError):
        m.check(FakeApi({}), "o/r", SHA["f"], "not-a-sha", "false", "jay", sleep=lambda s: None)


def test_main_writes_the_error_line_with_every_sha_and_exits_1(monkeypatch, capsys, tmp_path):
    m = _mod()
    api = FakeApi({"/repos/o/r/compare/": compare(SHA["a"], SHA["b"]),
                   f"/repos/o/r/commits/{SHA['a']}/pulls": [], f"/repos/o/r/commits/{SHA['b']}/pulls": []})
    summary = tmp_path / "summary.md"
    env = {"REPO": "o/r", "BEFORE": SHA["f"], "AFTER": SHA["b"], "FORCED": "false", "ACTOR": "jay",
           "GITHUB_STEP_SUMMARY": str(summary)}
    rc = m.main(env, get_json=api, sleep=lambda s: None)
    out = capsys.readouterr().out
    assert rc == 1
    assert "::error::direct push to main without a PR (AD16)" in out and SHA["a"] in out and SHA["b"] in out
    assert SHA["a"] in summary.read_text()


def test_main_passes_quietly_when_every_commit_is_in_a_merged_pr(capsys):
    m = _mod()
    api = FakeApi({f"/repos/o/r/commits/{SHA['c']}/pulls": merged(1)})
    env = {"REPO": "o/r", "BEFORE": ZERO, "AFTER": SHA["c"], "FORCED": "false", "ACTOR": "jay"}
    assert m.main(env, get_json=api, sleep=lambda s: None) == 0
    assert "::error::" not in capsys.readouterr().out


# ---------------------------------------------------------------- the workflow files

def test_new_workflow_runs_on_every_push_to_main_and_is_never_cancelled():
    doc = _yaml().safe_load(NEW_WF.read_text())
    on = doc.get(True, doc.get("on"))
    assert on == {"push": {"branches": ["main"]}}, "push to main only (data branches never reach it)"
    # no concurrency group at all: a group keeps only ONE pending run and cancels the older pending one, so even
    # cancel-in-progress: false could drop the middle run of three quick pushes
    assert "concurrency" not in doc
    for job in doc["jobs"].values():
        assert "concurrency" not in job
    code = [ln for ln in NEW_WF.read_text().splitlines() if not ln.lstrip().startswith("#")]
    assert not any("cancel-in-progress" in ln or "concurrency" in ln for ln in code)


def test_new_workflow_has_least_permissions_and_passes_the_whole_range():
    doc = _yaml().safe_load(NEW_WF.read_text())
    assert doc["permissions"] == {"contents": "read", "pull-requests": "read"}
    (job,) = doc["jobs"].values()
    assert job.get("permissions", doc["permissions"]) == {"contents": "read", "pull-requests": "read"}
    assert job["runs-on"] == "ubuntu-slim" and job["timeout-minutes"] <= 10
    checkout = job["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@") and checkout["with"]["persist-credentials"] is False
    (st,) = [s for s in job["steps"] if "run" in s]
    assert st["run"].strip() == "python3 .github/scripts/direct_push_check.py"
    env = st["env"]
    assert env["BEFORE"] == "${{ github.event.before }}" and env["AFTER"] == "${{ github.event.after }}"
    assert env["FORCED"] == "${{ github.event.forced }}" and env["ACTOR"] == "${{ github.actor }}"
    assert env["GITHUB_TOKEN"] == "${{ github.token }}" and env["REPO"] == "${{ github.repository }}"
    assert SCRIPT.is_file()


def test_ci_no_longer_carries_the_old_cancellable_step():
    text = (WF / "ci.yml").read_text()
    doc = _yaml().safe_load(text)
    assert doc["concurrency"]["cancel-in-progress"] is True, "ci.yml itself is unchanged: still cancels old runs"
    names = [s.get("name", "") for s in doc["jobs"]["changes"]["steps"]]
    assert not any("direct push" in n.lower() for n in names)
    assert "commits/${SHA}/pulls" not in text
    assert "pull-requests" not in doc["jobs"]["changes"]["permissions"], "least privilege: nothing there lists PRs now"
