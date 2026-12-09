"""Every GitHub workflow file must be valid YAML with at least one trigger (lesson of 9 Dec 2026: a
hand edit left an orphan `paths:` block and GitHub failed the run). Needs PyYAML: CI (pytest + pypdf only)
skips it; the lead's fresh-clone check runs it before every merge."""
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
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
