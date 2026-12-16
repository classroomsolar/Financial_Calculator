"""Every GitHub workflow file must be valid YAML with at least one trigger (lesson of 9 Dec 2026: a
hand edit left an orphan `paths:` block and GitHub failed the run). Needs PyYAML: CI installs a pinned pyyaml
(G117 / G101), so when the environment variable CI is "true" a missing PyYAML FAILS this file; elsewhere it skips."""
import os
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


def test_filings_fetch_workflow_parses_as_the_light_late_fetch():
    """RU-2 (G013, step 12): the ~23:40 fetch is its own light workflow - ubuntu-slim, 5 minutes, fetch + build +
    publish to filings-facts only, the 23:43 IST cron plus workflow_dispatch; the job alone may write."""
    doc = yaml.safe_load((WF / "filings_fetch.yml").read_text())
    on = doc.get(True, doc.get("on"))
    assert [c["cron"] for c in on["schedule"]] == ["13 18 * * 1-5"] and "workflow_dispatch" in on
    assert doc["permissions"] == {"contents": "read"}
    (job,) = doc["jobs"].values()
    assert job["runs-on"] == "ubuntu-slim" and job["timeout-minutes"] == 5
    assert job["permissions"] == {"contents": "write"}
    runs = [s.get("run", "") for s in job["steps"]]
    assert any("filings_build.py run --slot late --publish" in r for r in runs)
