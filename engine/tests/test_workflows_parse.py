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
