"""Every GitHub workflow file must be valid YAML with at least one trigger (lesson of 9 Dec 2026: a
hand edit left an orphan `paths:` block and GitHub failed the run). Needs PyYAML: CI installs a pinned pyyaml
(G117 / G101), so when the environment variable CI is "true" a missing PyYAML FAILS this file; elsewhere it skips."""
import csv
import io
import os
import re
from pathlib import Path

import pytest

try:
    import yaml
except ImportError:
    if os.environ.get("CI", "").lower() == "true":
        pytest.fail("PyYAML is missing in CI: install the pinned pyyaml (ci.yml, G117) - the workflow-file tests must run",
                    pytrace=False)
    pytest.skip("PyYAML not installed (local run)", allow_module_level=True)
WF = Path(__file__).resolve().parents[2] / ".github" / "workflows"


@pytest.mark.parametrize("path", sorted(WF.glob("*.yml")), ids=lambda p: p.name)
def test_workflow_is_valid_yaml_with_triggers_and_jobs(path):
    doc = yaml.safe_load(path.read_text())
    on = doc.get(True, doc.get("on"))  # PyYAML reads the bare key `on` as True
    assert on, f"{path.name}: no triggers"
    assert isinstance(on, (dict, list, str)), f"{path.name}: bad 'on' block"
    if isinstance(on, dict):
        for trig, cfg in on.items():
            assert cfg is None or isinstance(cfg, (dict, list)), f"{path.name}: trigger {trig} malformed"
    assert doc.get("jobs"), f"{path.name}: no jobs"


def test_filings_fetch_workflow_parses_as_the_light_evening_fetch():
    """RU-2 (G013, step 12), audit finding 08-2: the evening fetches are their own light workflow - ubuntu-slim, 5
    minutes, fetch + build + publish to filings-facts only, GitHub's crons plus workflow_dispatch, never after the
    price job (no workflow_run); the job alone may write."""
    doc = yaml.safe_load((WF / "filings_fetch.yml").read_text())
    on = doc.get(True, doc.get("on"))
    assert [c["cron"] for c in on["schedule"]] == ["23 16 * * *", "7 18 * * *", "3 0,3,6,9,12,15,21 * * *"]
    assert set(on) == {"schedule", "workflow_dispatch"}
    assert doc["permissions"] == {"contents": "read"}
    # rbi: audit 1 (P1-12), test_audit_1_part_03.py; headlines: last audit 1 (LA09-3), test_last_audit_1_block_1.py
    assert set(doc["jobs"]) == {"fetch", "rbi", "headlines"}
    assert doc["jobs"]["rbi"]["permissions"] == {"contents": "write"}
    job = doc["jobs"]["fetch"]
    assert job["runs-on"] == "ubuntu-slim" and job["timeout-minutes"] == 5
    # OH-2: actions: read only for the cron's gate (it reads this workflow's recent runs); never actions: write
    assert job["permissions"] == {"contents": "write", "actions": "read"}
    runs = [s.get("run", "") for s in job["steps"]]
    assert any('filings_build.py run --slot "$SLOT" --publish' in r for r in runs)
    assert "Guard - main only" in job["steps"][0]["name"]               # audit 1 (P8-5), test_audit_1_step_5.py
    assert job["steps"][1]["id"] == "gate" and job["steps"][1]["if"] == "github.event_name == 'schedule'"
    assert all(s.get("if") == "steps.gate.outputs.skip != 'yes'" for s in job["steps"][2:])
    assert on["workflow_dispatch"]["inputs"]["trigger"]["options"] == ["manual", "timer"]


def test_ci_has_pr_check_on_push():
    """OH-1 (G102, AD16), moved by G279 (AR-O32): GitHub Free cannot block a direct push to main, so the workflow
    direct_push_check.yml (its own workflow, never cancelled; was the last step of ci.yml job `changes`) asks the API
    which merged pull requests contain each pushed commit; none, and the actor is not github-actions[bot] -> red run.
    Detail tests: test_g279_direct_push_check.py."""
    doc = yaml.safe_load((WF / "direct_push_check.yml").read_text())
    assert doc.get(True, doc.get("on")) == {"push": {"branches": ["main"]}}
    assert doc["permissions"] == {"contents": "read", "pull-requests": "read"}
    script = (WF.parent / "scripts" / "direct_push_check.py").read_text()
    assert "/commits/{sha}/pulls" in script and '"github-actions[bot]"' in script
    assert "direct push to main without a PR (AD16)" in script and "::warning::" in script
    ci = yaml.safe_load((WF / "ci.yml").read_text())
    assert not any("direct push" in s.get("name", "").lower() for s in ci["jobs"]["changes"]["steps"])


def test_website_job_installs_the_pinned_axe_package_without_running_it():
    """OH-1 (G076 install line only): the axe pass itself is OH-4; installing the package changes nothing today."""
    doc = yaml.safe_load((WF / "ci.yml").read_text())
    runs = [s.get("run", "") for s in doc["jobs"]["website"]["steps"]]
    assert any("pip install -q playwright==1.63.0 axe-playwright-python==0.1.10" in r for r in runs)
    assert not any("Axe(" in r or "axe_" in r for r in runs), "no axe run in CI yet (OH-4)"


def test_every_job_needing_changes_uses_not_cancelled():
    """OH-1: the direct-push step (G102) can turn job `changes` red; test / website / live-check must still run then
    (an untested direct push is the worst case). Outputs of earlier steps of a failed job stay readable."""
    doc = yaml.safe_load((WF / "ci.yml").read_text())
    users = {n: j for n, j in doc["jobs"].items()
             if "changes" in ([j["needs"]] if isinstance(j.get("needs"), str) else j.get("needs", []))}
    assert {"test", "website", "live-check", "log"} <= set(users)
    for name, job in users.items():
        cond = str(job["if"])
        assert "!cancelled()" in cond or "always()" in cond, f"job {name}: needs changes but would be skipped when it is red"


def test_ci_live_check_validates_with_strict_size_and_the_daily_run_does_not():
    """Audit Q1B M2: the 5.0 MB ceiling is enforced in CI (live-check validate line); the daily run never uses the
    flag (an oversize file only warns, it never stops Jay's list)."""
    ci = (WF / "ci.yml").read_text()
    lines = [ln for ln in ci.splitlines() if "validate_latest_json.py" in ln and "--require 2.1" in ln and "python " in ln]
    assert any("--strict-size" in ln for ln in lines), lines
    assert "--strict-size" not in (WF / "daily_run.yml").read_text()


def test_as8_every_daily_run_step_that_can_fail_is_named_by_the_recorder():
    """AS-8: a red store check gave "unknown step" in run_status.json. Every step before the recorder that can turn the
    job red has an id, its outcome is in the recorder's env, and the shell loop reads the same names in step order."""
    steps = yaml.safe_load((WF / "daily_run.yml").read_text())["jobs"]["run"]["steps"]
    at = next(i for i, s in enumerate(steps) if s.get("id") == "failed")
    can_fail = [s for s in steps[:at] if not s.get("continue-on-error")]
    assert [s.get("name") or s.get("uses") for s in can_fail if not s.get("id")] == []
    env, script = steps[at]["env"], steps[at]["run"]
    assert list(env.values()) == ["${{ steps.%s.outcome }}" % s["id"] for s in can_fail]
    pairs = re.findall(r'"(O_[A-Z_]+):([^"]+)"', script)
    assert [p[0] for p in pairs] == list(env)
    assert dict(pairs)[next(k for k, v in env.items() if "steps.storecheck." in v)] == "Use only a verified market-data store"


def test_as79_comments_and_the_requirements_register_say_what_is_true():
    """AS-79: dependabot.yml sent the reader to ci.yml for a check that G279 moved, and the register's evidence column
    still said NSE blocks GitHub, newspapers need Claude after 6 Jan and built features are not built."""
    dep = (WF.parent / "dependabot.yml").read_text()
    named = re.search(r"direct-push check \((\S+?)[,)]", dep.replace("\n# ", " ")).group(1)
    assert "direct_push_check.py" in (WF / named).read_text()
    raw = (WF.parents[1] / "requirements" / "COMPLETE_REQUIREMENTS_REGISTER.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbfID,") and b"\r" not in raw
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    assert len(rows) == 141 and {len(r) for r in rows} == {9}
    false_now = ("NSE blocks them", "is Jay's decision R.4", "dormant after 6 Jan", "newspapers MISSING", "GitHub's free minutes",
                 "sub-ledgers cut", "still to come", "status in PROJECT_MASTER", "+ PROJECT_MASTER.md", "is not built", "225 tests")
    assert [(r[0], t) for r in rows for t in false_now if t in r[7]] == []
