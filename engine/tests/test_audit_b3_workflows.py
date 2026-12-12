"""Audit batch 3 (9 Dec 2026), workflows: WEB-03 (no data/log branch may start a Vercel build), OPS-09 (log pushes
are appended with retries and never make a run red), OPS-20 (least privilege, one pypdf pin).

The workflows cannot run here, so they are pinned as text (CI has no PyYAML), and the one shared shell script
(.github/scripts/push_log.sh) is run for real against a local bare git repository."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import nodeploy  # noqa: E402

REPO = ENGINE.parent
WF = REPO / ".github" / "workflows"
PUSH_LOG = REPO / ".github" / "scripts" / "push_log.sh"
TEXT = {p.name: p.read_text(encoding="utf-8") for p in sorted(WF.glob("*.yml"))}
DAILY, CI, MD, PROBE = (TEXT[n] for n in ("daily_run.yml", "ci.yml", "market_data.yml", "probe_sources.yml"))
MARK = """echo '{"git":{"deploymentEnabled":false}}' >"""


def steps(text: str) -> list[str]:
    """The workflow text cut at every step start (`      - name:` / `      - uses:`)."""
    return re.split(r"\n(?=      - (?:name|uses):)", text)


def step(text: str, name: str) -> str:
    found = [s for s in steps(text) if s.lstrip().startswith(f"- name: {name}")]
    assert len(found) == 1, f"step {name!r}: found {len(found)}"
    return found[0]


def code_lines(block: str) -> list[str]:
    return [ln for ln in block.splitlines() if not ln.lstrip().startswith("#")]


# ---------------------------------------------------------------- WEB-03: the marker itself
def test_marker_is_the_documented_vercel_setting_and_main_still_deploys():
    assert json.loads(nodeploy.VERCEL_TEXT) == {"git": {"deploymentEnabled": False}}
    assert nodeploy.VERCEL_PATH == "website/vercel.json" and nodeploy.SHELL_ECHO == MARK
    # the shell form writes exactly the same bytes as the Python form
    out = subprocess.run(["bash", "-c", MARK + " /dev/stdout"], capture_output=True, text=True).stdout
    assert out == nodeploy.VERCEL_TEXT
    main = json.loads((REPO / "website" / "vercel.json").read_text(encoding="utf-8"))
    assert main["git"]["deploymentEnabled"] == {"*": False, "main": True}          # main: unchanged, still deploys
    assert "main" not in nodeploy.NO_DEPLOY_BRANCHES


def test_nodeploy_write_is_idempotent(tmp_path):
    p = nodeploy.write(tmp_path)
    assert p == tmp_path / "website" / "vercel.json" and p.read_text() == nodeploy.VERCEL_TEXT
    before = p.stat().st_mtime_ns
    assert nodeploy.write(tmp_path) == p and p.stat().st_mtime_ns == before       # unchanged bytes: not rewritten
    p.write_text("{}")
    nodeploy.write(tmp_path)
    assert p.read_text() == nodeploy.VERCEL_TEXT
    assert [str(x.relative_to(tmp_path)) for x in sorted(tmp_path.rglob("*")) if x.is_file()] == ["website/vercel.json"]


# ---------------------------------------------------------------- WEB-03: every workflow push step
# Pushes that need no marker of their own, with the reason.
NO_MARKER_NEEDED = (
    ("HEAD:main", "main is the branch that deploys"),
    ("HEAD:refs/heads/market-data-prev", "a copy of a market-data commit, which carries the marker"),
    ('"HEAD:refs/heads/$b"', "benchmarks_probe commits to a code branch (cut from main: it has the full "
                             "website/vercel.json, where only main deploys)"),
)


def push_lines(block: str) -> list[tuple[int, str]]:
    return [(i, ln) for i, ln in enumerate(block.splitlines())
            if re.search(r"\bgit(?:\s+-[cC]\s+\S+)*\s+push\b", ln) and not ln.lstrip().startswith("#")]


@pytest.mark.parametrize("name", sorted(TEXT))
def test_every_data_branch_push_step_writes_the_no_deploy_marker(name):
    """Each step (or the push script it writes) that pushes to a data or log branch writes website/vercel.json
    BEFORE its push line, in the same step."""
    checked = 0
    for block in steps(TEXT[name]):
        lines = block.splitlines()
        for i, ln in push_lines(block):
            if any(tok in ln for tok, _why in NO_MARKER_NEEDED):
                continue
            before = "\n".join(code_lines("\n".join(lines[:i + 1])))
            assert MARK in before and "website/vercel.json" in before, f"{name}: push without the marker: {ln.strip()}"
            checked += 1
    expected = {"market_data.yml": 1, "past_members.yml": 1, "daily_run.yml": 3, "redflag_probe.yml": 1,
                "fundamentals_probe.yml": 1, "health_check.yml": 1}         # B3 step H: health/<date>.json on daily-log
    assert checked >= expected.get(name, 0), f"{name}: expected at least {expected.get(name, 0)} marked push line(s)"


def test_no_workflow_pushes_a_data_branch_outside_the_known_steps():
    """A new push step must be added to the list above on purpose (and get the marker)."""
    counts = {n: len([1 for b in steps(t) for _ in push_lines(b)]) for n, t in TEXT.items()}
    # algo_stats.yml 1: batch B2 (BT-06) weekly push of engine/config/algo_stats.json to main
    # daily_run.yml 5: batch O added job on-failure's push of website/data/run_status.json to main (HEAD:main)
    # benchmarks_weekly.yml 1: B4-9 weekly append-only push of engine/config/benchmarks/ to main (HEAD:main)
    assert counts == {"benchmarks_probe.yml": 1, "benchmarks_weekly.yml": 1, "ci.yml": 0, "daily_run.yml": 5, "filings_headline_probe.yml": 0,
                      "fundamentals_probe.yml": 1, "health_check.yml": 1, "intraday_probe.yml": 0, "algo_stats.yml": 1, "market_data.yml": 2, "news_reader.yml": 0, "past_members.yml": 2,
                      "probe_sources.yml": 0, "redflag_probe.yml": 1}


def test_log_branches_are_written_only_through_push_log_sh():
    script = PUSH_LOG.read_text(encoding="utf-8")
    assert MARK + " website/vercel.json" in script
    assert script.index(MARK) < script.index('git push -q origin "HEAD:refs/heads/$BRANCH"')
    for text, branch, latest in ((DAILY, "daily-log", "daily_log.txt"), (CI, "ci-log", "ci_log.txt"),
                                 (PROBE, "probe-results", "probe_report.txt")):
        assert re.search(rf"bash \.github/scripts/push_log\.sh {branch} \S+ {re.escape(latest)}\n", text), branch
        assert f"--orphan {branch}" not in text and f"origin {branch}" not in text       # the old force-push is gone
    for text in (DAILY, CI, PROBE):
        assert "git push -f" not in text and "git push -qf origin" not in "\n".join(code_lines(text))


def test_store_push_script_writes_the_marker_for_both_store_branches():
    sh = MD.split("cat > /tmp/push.sh <<'EOF'")[1].split("\n          EOF")[0]
    assert 'mkdir -p "$1/website" && ' + MARK + ' "$1/website/vercel.json" || exit 1' in sh
    assert sh.index(MARK) < sh.index('cd "$1" && git add -A')
    assert MD.count("bash /tmp/push.sh store market-data ") == 2 and MD.count("bash /tmp/push.sh logdir market-data-log ") == 2


def test_past_members_push_allows_only_past_members_and_the_marker():
    sh = TEXT["past_members.yml"].split("cat > /tmp/push_pm.sh <<'EOF'")[1].split("\n          EOF")[0]
    assert "git add website/vercel.json" in sh
    m = re.search(r"grep -v -e '([^']+)' -e '([^']+)'", sh)
    assert m and m.groups() == ("^past_members/", r"^website/vercel\.json$")
    # the "nothing outside past_members/ changed" check still runs BEFORE the marker is written
    assert sh.index("refused: files outside past_members/ changed") < sh.index(MARK)


def test_news_feeds_push_whitelist_allows_only_day_files_and_the_marker():
    blk = step(DAILY, "Push headline feeds to news-feeds branch (archive; never deploys)")
    m = re.search(r"grep -qvE '([^']+)'", blk)
    assert m, "whitelist line not found"
    allow = re.compile(m.group(1))
    for ok in ("2026-12-09/news_feeds_2026-12-09.json", "website/vercel.json"):
        assert allow.search(ok), ok
    for bad in ("website/index.html", "website/vercel.json.bak", "x/website/vercel.json", "2026-12-09/article.txt",
                "news_feeds_2026-12-09.json", "website/data/latest.json", "2026-12-09/news_feeds_2026-12-09.json.pdf"):
        assert not allow.search(bad), bad
    assert blk.index(MARK) < blk.index("git add -A")


def test_no_deploy_branch_list_covers_every_branch_a_workflow_or_publisher_writes():
    written = set(re.findall(r"refs/heads/([a-z][a-z0-9-]+)", "\n".join(TEXT.values())))
    written |= {b for b in re.findall(r"push_log\.sh ([a-z-]+) ", "\n".join(TEXT.values()))}
    written |= {"market-data-log", "news-facts", "filings-facts"}       # push.sh "$2"; the two Python publishers
    written -= {"main"}
    assert written and written <= set(nodeploy.NO_DEPLOY_BRANCHES), sorted(written - set(nodeploy.NO_DEPLOY_BRANCHES))
    for src in ("news/session_mode.py", "news/filings_mode.py"):
        code = (ENGINE / src).read_text(encoding="utf-8")
        assert "nodeploy.write(wt)" in code and "nodeploy.VERCEL_PATH}" in code
        assert code.index("nodeploy.write(wt)") < code.index('_git(["add", "-A"], wt, runner)')


# ---------------------------------------------------------------- OPS-09: push_log.sh, run for real
def git(*args, cwd):
    r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def run_push(tmp_path, branch, text, latest, run_id, **env):
    src = tmp_path / f"log_{run_id}.txt"
    src.write_text(text, encoding="utf-8")
    e = {**os.environ, "LOG_REMOTE": str(tmp_path / "remote.git"), "LOG_SLEEP_S": "0", "GITHUB_RUN_ID": str(run_id),
         "GITHUB_SHA": "abc123", "GITHUB_RUN_ATTEMPT": "1", **{k: str(v) for k, v in env.items()}}
    e.pop("TOKEN", None)
    return subprocess.run(["bash", str(PUSH_LOG), branch, str(src), latest], cwd=str(tmp_path), env=e,
                          capture_output=True, text=True)


def files(tmp_path, branch):
    return git("ls-tree", "-r", "--name-only", branch, cwd=tmp_path / "remote.git").split()


@pytest.fixture()
def remote(tmp_path):
    git("init", "-q", "--bare", str(tmp_path / "remote.git"), cwd=tmp_path)
    return tmp_path


def reject_first(tmp_path, n):
    """A server-side hook that rejects the first n pushes (what GitHub did to run 48229317599)."""
    hook = tmp_path / "remote.git" / "hooks" / "pre-receive"
    counter = tmp_path / "rejects"
    hook.write_text(f'#!/bin/sh\nn=$(cat "{counter}" 2>/dev/null || echo 0)\n'
                    f'if [ "$n" -lt {n} ]; then echo $((n+1)) > "{counter}"; echo rejected >&2; exit 1; fi\nexit 0\n')
    hook.chmod(0o755)


def test_push_log_appends_to_the_existing_orphan_branch_and_keeps_the_latest_name(remote):
    seed = remote / "seed"                          # the branch as it is today: one orphan commit, one file
    git("init", "-q", str(seed), cwd=remote)
    git("symbolic-ref", "HEAD", "refs/heads/daily-log", cwd=seed)
    (seed / "daily_log.txt").write_text("old run\n")
    git("add", "-A", cwd=seed)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "daily log old", cwd=seed)
    git("-c", "push.negotiate=false", "push", "-q", str(remote / "remote.git"), "HEAD:refs/heads/daily-log", cwd=seed)
    assert run_push(remote, "daily-log", "run one\n", "daily_log.txt", 101).returncode == 0
    r = run_push(remote, "daily-log", "run two\n", "daily_log.txt", 102)
    assert r.returncode == 0 and "2 log file(s) kept" in r.stdout
    fs = files(remote, "daily-log")
    day = [f for f in fs if f.startswith("logs/")]
    assert len(day) == 2 and day[0].endswith("_101.txt") and day[1].endswith("_102.txt")
    assert re.fullmatch(r"logs/\d{4}-\d{2}-\d{2}_101\.txt", day[0])
    assert sorted(set(fs) - set(day)) == ["daily_log.txt", "website/vercel.json"]
    show = lambda path: git("show", f"daily-log:{path}", cwd=remote / "remote.git")      # noqa: E731
    assert show("daily_log.txt") == "run two\n" and show(day[0]) == "run one\n"
    assert show("website/vercel.json") == nodeploy.VERCEL_TEXT
    assert len(git("log", "--oneline", "daily-log", cwd=remote / "remote.git").splitlines()) == 3   # appended, no force


def test_push_log_creates_a_missing_branch(remote):
    assert run_push(remote, "ci-log", "first\n", "ci_log.txt", 7).returncode == 0
    fs = files(remote, "ci-log")
    assert "ci_log.txt" in fs and "website/vercel.json" in fs and len([f for f in fs if f.startswith("logs/")]) == 1


def test_push_log_retries_a_rejected_push(remote):
    assert run_push(remote, "daily-log", "a\n", "daily_log.txt", 1).returncode == 0
    reject_first(remote, 2)
    r = run_push(remote, "daily-log", "b\n", "daily_log.txt", 2)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "try 1 of 5 for daily-log failed" in r.stdout and "try 2 of 5 for daily-log failed" in r.stdout
    assert any(f.endswith("_2.txt") for f in files(remote, "daily-log"))


def test_push_log_gives_up_with_a_warning_and_exit_1_and_changes_nothing(remote):
    assert run_push(remote, "daily-log", "a\n", "daily_log.txt", 1).returncode == 0
    head = git("rev-parse", "daily-log", cwd=remote / "remote.git")
    reject_first(remote, 99)
    r = run_push(remote, "daily-log", "b\n", "daily_log.txt", 2, LOG_TRIES=3)
    assert r.returncode == 1 and "::warning::push_log.sh: daily-log not updated after 3 tries" in r.stdout
    assert git("rev-parse", "daily-log", cwd=remote / "remote.git") == head


def test_push_log_keeps_only_the_newest_files(remote):
    for i in range(201, 206):
        assert run_push(remote, "daily-log", f"run {i}\n", "daily_log.txt", i, LOG_KEEP=3).returncode == 0
    logs = [f for f in files(remote, "daily-log") if f.startswith("logs/")]
    assert [f.rsplit("_", 1)[1] for f in logs] == ["203.txt", "204.txt", "205.txt"]
    r = run_push(remote, "daily-log", "again\n", "daily_log.txt", 205, GITHUB_RUN_ATTEMPT=2, LOG_KEEP=60)
    assert r.returncode == 0 and any(f.endswith("_205_a2.txt") for f in files(remote, "daily-log"))


@pytest.mark.parametrize("branch,latest,code", [("main", "x.txt", 2), ("market-data", "x.txt", 2),
                                                ("paper-ledger", "x.txt", 2), ("daily-log", "../x.txt", 2),
                                                ("daily-log", "", 2)])
def test_push_log_refuses_other_branches_and_bad_names(remote, branch, latest, code):
    r = run_push(remote, branch, "x\n", latest, 1)
    assert r.returncode == code and "::error::" in r.stdout
    assert git("for-each-ref", cwd=remote / "remote.git") == ""


def test_push_log_never_prints_the_remote_url(remote):
    reject_first(remote, 99)
    r = run_push(remote, "daily-log", "x\n", "daily_log.txt", 1, LOG_TRIES=1)
    assert str(remote / "remote.git") not in r.stdout + r.stderr       # on GitHub the URL carries the token


def test_log_steps_cannot_make_a_run_red_and_run_always():
    blk = step(DAILY, "Publish log to daily-log branch")
    assert "if: always()" in blk and "continue-on-error: true" in blk and "TOKEN: ${{ github.token }}" in blk
    assert blk.rstrip().endswith("bash .github/scripts/push_log.sh daily-log /tmp/daily_log.txt daily_log.txt")
    blk = step(CI, "Publish log to ci-log branch")
    assert "continue-on-error: true" in blk and "bash .github/scripts/push_log.sh ci-log /tmp/ci_log.txt ci_log.txt" in blk
    blk = step(PROBE, "Save report to probe-results branch")
    assert "continue-on-error: true" in blk
    # the daily log is the LAST step, after the ledger and latest.json are out
    assert steps(DAILY)[-1].lstrip().startswith("- name: Publish log to daily-log branch")


# ---------------------------------------------------------------- OPS-20: least privilege, one pypdf pin
def job(text: str, name: str) -> str:
    return re.split(r"\n  [a-z-]+:\n", text.split(f"\n  {name}:\n", 1)[1], maxsplit=1)[0]


def test_daily_run_only_the_run_job_can_write():
    top = DAILY.split("\njobs:\n")[0]
    assert re.search(r"\npermissions:\n  contents: read\n", top) and "contents: write" not in "\n".join(code_lines(top))
    gate, run = job(DAILY, "gate"), job(DAILY, "run")
    assert "    permissions:\n      contents: read\n      actions: read" in gate and "contents: write" not in gate
    assert "    permissions:\n      contents: write" in run
    assert "git push" not in gate


def test_ci_gives_a_write_token_only_to_the_log_job_never_on_a_pull_request():
    top = CI.split("\njobs:\n")[0]
    assert re.search(r"\npermissions:\n  contents: read\n", top)
    test, log = job(CI, "test"), job(CI, "log")
    assert "    permissions:\n      contents: read" in test and "contents: write" not in test
    assert "python -m pytest -q > pytest.txt" in test and "push_log.sh" not in test and "git push" not in test
    assert "log_b64: ${{ steps.log.outputs.b64 }}" in test and 'echo "b64=$(base64 -w0 /tmp/ci_log.txt)" >> "$GITHUB_OUTPUT"' in test
    assert "    needs: test\n    if: always() && github.event_name != 'pull_request'\n" in log
    assert "    permissions:\n      contents: write" in log and "LOG_B64: ${{ needs.test.outputs.log_b64 }}" in log
    assert "pytest" not in "\n".join(code_lines(log)).replace("no log text from job test", "")
    for other in ("website", "live-check"):
        assert "contents: write" not in job(CI + "\n  end:\n", other)


def test_ci_log_round_trip_through_a_job_output(tmp_path):
    """The log text travels from job test to job log as one base64 line; decode it the way the log job does."""
    text = "ci success | commit abc | run 1\n--- pytest (last 25 lines)\n1190 passed, 1 skipped in 212.15s\n=\n"
    (tmp_path / "ci_log.txt").write_text(text)
    b64 = subprocess.run(["bash", "-c", f"base64 -w0 {tmp_path / 'ci_log.txt'}"], capture_output=True, text=True).stdout
    assert "\n" not in b64 and b64
    out = subprocess.run(["bash", "-c", 'echo "$LOG_B64" | base64 -d'], env={**os.environ, "LOG_B64": b64},
                         capture_output=True, text=True).stdout
    assert out == text


def test_pypdf_is_pinned_to_one_version_everywhere():
    pins = {n: re.findall(r"pip install[^\n]*\bpypdf(\S*)", t) for n, t in TEXT.items()}
    pins = {n: v for n, v in pins.items() if v}
    assert set(pins) == {"ci.yml", "daily_run.yml", "news_reader.yml", "probe_sources.yml"}
    assert {x for v in pins.values() for x in v} == {"==7.3.0"}, pins


def test_ci_skips_heavy_jobs_for_documents_only_changes_g116():
    """G116 (step 7, Sir's yes 13 Dec 2026): documents-only changes skip test / website / live-check to save Actions
    minutes, but job `changes` still runs the secret scan (one green check per PR); docs tests read stay 'code'."""
    ch = job(CI, "changes")
    assert "python3 engine/ops/secret_scan.py" in ch and "code: ${{ steps.diff.outputs.code }}" in ch
    assert "    permissions:\n      contents: read" in ch and "contents: write" not in ch
    pattern = re.search(r"grep -Evq '(\^\([^']*\))'", ch).group(1)
    assert pattern == r"^(plan/|requirements/|CLAUDE\.md$|README\.md$)"
    for doc in ("plan/Gaps_list.md", "CLAUDE.md", "README.md", "requirements/COMPLETE_REQUIREMENTS_REGISTER.csv"):
        assert re.match(pattern, doc), doc
    for code in ("PROJECT_MASTER.md", "RESEARCH_UPGRADE_SPEC.md", "engine/run_daily.py", "website/index.html",
                 ".github/workflows/ci.yml", "plan.py"):
        assert not re.match(pattern, code), code
    test = job(CI, "test")
    assert test.startswith("\n  test:\n    needs: changes\n    if: needs.changes.outputs.code == 'true'\n") or \
        "    needs: changes\n    if: needs.changes.outputs.code == 'true'\n" in test
    assert "python engine/ops/secret_scan.py" in test               # the full test job still scans too
    assert "    needs: changes\n    if: needs.changes.outputs.code == 'true'\n" in job(CI + "\n  end:\n", "website")
    assert "if: github.event_name == 'pull_request' && needs.changes.outputs.code == 'true'" in job(CI + "\n  end:\n", "live-check")
    assert 'base="" ;;' in ch and "code=true" in ch                 # unknown base = run everything
