"""OH-4 part B (G076): the axe pass inside website/tests/playwright_check.py - the result-filtering function and the
guarded import, tested without a browser (Chromium is not needed). The browser run itself happens in CI job "website"."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _pwc():
    spec = importlib.util.spec_from_file_location("pwc_axe", ROOT / "website" / "tests" / "playwright_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _v(vid, impact, n=1, target="#x"):
    return {"id": vid, "impact": impact, "help": f"help {vid}", "nodes": [{"target": [target]} for _ in range(n)]}


def test_serious_and_critical_are_problems_others_are_info():
    pwc = _pwc()
    resp = {"violations": [_v("color-contrast", "serious", 2, ".muted"), _v("button-name", "critical"),
                           _v("region", "moderate"), _v("tabindex", "minor"), _v("odd", None)]}
    problems, info = pwc.axe_findings(resp, "390x844 auto today")
    assert len(problems) == 2
    assert problems[0].startswith("390x844 auto today: axe color-contrast (serious) on 2 node(s)") and ".muted" in problems[0]
    assert "button-name (critical)" in problems[1]
    assert [i.split(" ")[3] for i in info] == ["region", "tabindex", "odd"]      # moderate, minor and unrated: info only


def test_clean_result_and_missing_keys():
    pwc = _pwc()
    assert pwc.axe_findings({"violations": []}, "v") == ([], [])
    assert pwc.axe_findings({}, "v") == ([], [])


def test_wcag_tags_and_summary_line():
    pwc = _pwc()
    assert pwc.AXE_OPTIONS == {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}
    assert pwc.axe_summary(0, 18, "4.14.1") == "axe: 0 serious/critical on 18 page-views; axe-core 4.14.1"
    assert pwc.axe_summary(3, 2, None).endswith("axe-core unknown")


def test_missing_package_is_a_clear_fail_not_a_crash():
    pwc = _pwc()
    saved = pwc.Axe
    pwc.Axe = None
    try:
        msg = pwc.axe_unavailable()
        assert msg and "axe-playwright-python" in msg and "not installed" in msg
    finally:
        pwc.Axe = saved
