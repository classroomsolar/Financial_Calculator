"""G248 (DH-4, D131): the setup-grade chip check inside website/tests/playwright_check.py, tested without a browser.
The browser run itself happens in CI job "website" (buy_row_helper_scenario reads every SAMPLE BUY row's chip)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _pwc():
    spec = importlib.util.spec_from_file_location("pwc_g248", ROOT / "website" / "tests" / "playwright_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _chip(text, cls, term="setup_grade", title="x. Information only: the grade never changes the list."):
    return {"text": text, "cls": cls, "term": term, "title": title}


def _row(grade):
    return {"symbol": "SMPL_X", "setup_grade": {"grade": grade}} if grade else {"symbol": "SMPL_X"}


def test_right_chips_pass():
    p = _pwc()
    assert p.grade_chip_problems(_chip("Grade A+", "pill setupgrade grade-aplus"), _row("A+")) == []
    assert p.grade_chip_problems(_chip("Grade B (weak: sector)", "pill setupgrade grade-b"), _row("B")) == []
    assert p.grade_chip_problems(_chip("Grade WATCH (weak: trend)", "pill setupgrade grade-watch badpill"),
                                 _row("WATCH")) == []
    assert p.grade_chip_problems(_chip("Grade INCOMPLETE - sector data missing", "pill setupgrade grade-incomplete",
                                       term="grade_incomplete"), _row("INCOMPLETE")) == []
    assert p.grade_chip_problems(None, _row(None)) == []


def test_wrong_chips_fail():
    p = _pwc()
    assert p.grade_chip_problems(None, _row("A+")) == ["lacks the grade chip for grade A+"]
    assert p.grade_chip_problems(_chip("Grade A+", "pill setupgrade grade-aplus"), _row(None))     # chip without grade
    assert p.grade_chip_problems(_chip("Grade A+", "pill setupgrade grade-aplus"), _row("B"))      # wrong label
    assert p.grade_chip_problems(_chip("Grade WATCH (weak: trend)", "pill setupgrade grade-watch"), _row("WATCH"))
    assert p.grade_chip_problems(_chip("Grade B (weak: sector)", "pill setupgrade grade-b badpill"), _row("B"))
    assert p.grade_chip_problems(_chip("Grade INCOMPLETE - x", "pill setupgrade grade-incomplete"), _row("INCOMPLETE"))
    assert p.grade_chip_problems(_chip("Grade A+", "pill setupgrade grade-aplus", title="no note"), _row("A+"))


def test_sample_rows_cover_all_four_grades():
    """The browser scenario needs every grade on a SAMPLE row, or a broken chip for that grade goes unseen. Since BL-2 (D196) a
    stock with two weak checks is no BUY: the grade WATCH stands on a "not good enough" row and the scenario puts it on a BUY row."""
    p = _pwc()
    sample = json.loads((ROOT / "website" / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    seen = {(r.get("setup_grade") or {}).get("grade") for r in sample["todays_list"]["buy"]}
    off = {(r.get("setup_grade") or {}).get("grade") for r in sample["todays_list"]["watch"]}
    assert set(p.GRADE_CHIP) <= seen | {"WATCH"} and "WATCH" in off


def test_scenario_uses_the_chip_check():
    src = (ROOT / "website" / "tests" / "playwright_check.py").read_text(encoding="utf-8")
    assert "grade_chip_problems(r.get(\"grade\"), fr)" in src and ".pill.setupgrade" in src
