"""The repeat work of every fix runs on GitHub at each push (register D278): engine/ops/old_new.py, .github/scripts/pr_report.py
and the workflow old_new.yml. Jay's rule for such work, all three at once: no thinking, started by a push, an answer that is not late."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ops import old_new as on

REPO = Path(__file__).resolve().parents[2]
WF = (REPO / ".github" / "workflows" / "old_new.yml").read_text(encoding="utf-8")
CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
_spec = importlib.util.spec_from_file_location("pr_report", REPO / ".github" / "scripts" / "pr_report.py")
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)


def code(text):
    return "\n".join(ln.split(" #")[0] for ln in text.splitlines() if not ln.lstrip().startswith("#"))


# ------------------------------------------------------------------------------------------------ Jay's three conditions
def test_the_work_starts_with_a_push_never_by_the_clock_and_never_waits_long():
    top = code(WF).split("\njobs:\n")[0]
    assert re.search(r"\non:\n  pull_request:\n", top) and "schedule" not in top and "workflow_run" not in top
    assert int(re.search(r"timeout-minutes: (\d+)", WF).group(1)) <= 30


def test_nothing_is_written_back_and_no_key_is_used():
    assert re.findall(r"contents: (\w+)", code(WF)) == ["read"] and ": write" not in code(WF)
    assert "secrets." not in WF and "git push" not in WF and "push_log" not in WF and "persist-credentials: false" in WF
    assert "PUSH-DISABLED-old-and-new" in WF
    source = (REPO / "engine/ops/old_new.py").read_text(encoding="utf-8")
    assert "--persist" not in source and '"push"' not in source


def test_the_full_run_hands_over_its_exact_last_lines():
    assert "pytest-xdist==3.9.0" in CI and "-n 4 --dist loadfile" in CI
    step = CI.split("- name: The exact last lines as a note")[1].split("- name:")[0]
    assert "if: always()" in step and "tail -2 pytest.txt; tail -2 dry.txt" in step


# ------------------------------------------------------------------------------------------------ 1. new tests on the old code
def test_only_new_and_changed_tests_count(tmp_path):
    for who, body in (("old", "def test_a():\n    assert 1\ndef test_b():\n    assert 1\n"),
                      ("new", "def test_a():\n    assert 1  # a comment changes nothing\ndef test_b():\n    assert 2\ndef helper():\n    pass\nclass TestC:\n    def test_d(self):\n        pass\n")):
        f = tmp_path / who / "engine/tests/test_x.py"
        f.parent.mkdir(parents=True)
        f.write_text(body)
    got = on.new_tests(tmp_path / "old", tmp_path / "new", ["engine/tests/test_x.py", "engine/tests/helpers.py", "engine/tests/test_gone.py", "plan/Plan.md"])
    assert got == ["engine/tests/test_x.py::test_b", "engine/tests/test_x.py::TestC::test_d"]


def _repo(folder, files, parent=None):
    if parent is None:
        folder.mkdir()
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(folder), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(folder), *who, "commit", "-qm", "x"], check=True)


def test_a_proof_a_guard_and_a_test_that_cannot_run_there_are_told_apart(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    new = tmp_path / "new"
    _repo(new, {"rule.py": "def sell(x):\n    return True\n", "website/tests/a.txt": "", "website/data/test_vectors.json": "{}", "engine/tests/test_old.py": "def test_old():\n    pass\n"})
    subprocess.run(["git", "clone", "-q", str(new), str(tmp_path / "old")], check=True)
    _repo(new, {"rule.py": "def sell(x):\n    return x > 1\ndef why():\n    return 'x'\n",
                "engine/tests/test_new.py": "import sys, pytest\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).parents[2]))\nimport rule\n"
                                            "@pytest.mark.parametrize('x', [0, 5])\ndef test_proof(x):\n    assert rule.sell(x) == (x > 1)\n"
                                            "def test_guard():\n    assert rule.sell(9)\ndef test_new_name():\n    assert rule.why() == 'x'\n"}, parent=True)
    subprocess.run(["git", "-C", str(tmp_path / "old"), "fetch", "-q"], check=True)
    assert on.main(["tests", "--old", str(tmp_path / "old"), "--new", str(new), "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "3 tests (4 cases) are new or changed; 2 cases fail on the old code" in out
    assert "fail with a wrong answer: 1 - test_proof" in out
    assert "the old answer was not seen): 1 - test_new_name" in out
    assert "guard what must stay): 1 - test_guard" in out


def test_no_proof_at_all_is_said():
    got = on.sort_results({"test_g": [("passed", "")], "test_n": [("failure", "AttributeError: module 'x' has no attribute 'y'")], "test_s": [("skipped", "")]})
    assert got == {"fails": [], "not_there": ["test_n"], "passes": ["test_g"], "skipped": ["test_s"]}
    assert "LOOK: no test shows a wrong answer" in (REPO / "engine/ops/old_new.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------ 2. red flags
def _day(rows, **counts):
    return {"rows": rows, "counts": {"official_items": 2, "headlines": 1, **counts}}


def test_a_changed_level_is_named_with_its_days_and_a_headline_with_its_company():
    old = {"2026-12-16": _day([["flag", "AAA", "fraud", "SUSPECTED"]]), "2026-12-17": _day([["flag", "AAA", "fraud", "SUSPECTED"], ["ignored", "", "T", "PROCEDURAL"]]), "headlines": {"H": "- -"}}
    new = {"2026-12-16": _day([["flag", "AAA", "fraud", "CONFIRMED"]]), "2026-12-17": _day([["flag", "AAA", "fraud", "CONFIRMED"], ["ignored", "", "T", "PERSON"]]), "headlines": {"H": "AAA fraud"}}
    text = "\n".join(on.compare_flags(old, new))
    assert "2 stored days, 6 texts" in text and "AAA fraud: SUSPECTED -> CONFIRMED (2026-12-16 to 2026-12-17, 2 days)" in text
    assert "H | - - -> AAA fraud" in text and "T | ignored PROCEDURAL -> PERSON" in text


def test_the_same_flags_give_one_plain_line():
    day = {"2026-12-16": _day([["flag", "AAA", "fraud", "SUSPECTED"]]), "headlines": {"H": "- -"}}
    assert on.compare_flags(json.loads(json.dumps(day)), json.loads(json.dumps(day)))[1].startswith("No difference")


def test_the_flags_come_from_stored_texts_and_old_headlines_are_read_again(tmp_path):
    """A stored headline carries the company and event that the code of its own day gave it; both codes read it again."""
    now = "2026-12-16T09:00:00+05:30"
    from news import feeds
    item = {"source": "X", "sources": ["X"], "feed_id": "et_markets", "feed_ids": ["et_markets"], "title": "SEBI bars Infosys from the securities market for fraud",
            "link": "https://example.invalid/a", "published_ist": "2026-12-16T08:00:00+05:30", "symbol": None, "redflag_type": None}
    (tmp_path / "news-feeds").mkdir()
    import datetime as dt
    real = feeds.load_window
    feeds.load_window = lambda *a, **k: [{"items": [item]}]
    try:
        doc = on.build_flags(REPO, tmp_path, dt.datetime.fromisoformat(now))
    finally:
        feeds.load_window = real
    assert {(r["symbol"], r["level"]) for r in doc["items"]} == {("INFY", "SUSPECTED")}
    assert item["symbol"] is None                                    # the stored text itself stays as it is


# ------------------------------------------------------------------------------------------------ 3. the lists
def _list(**over):
    row = lambda s, n, d: {"symbol": s, "rank": n, "decision": d, "flags": []}                                # noqa: E731
    return {"data_asof": "2027-01-01", "watchlist": [row("AAA", 1, "BUY"), row("BBB", 2, "BUY"), row("CCC", None, "AVOID")], "red_flags": [], "actions": [],
            "todays_list": {"buy": [{"symbol": "AAA", "close": 10}], "watch": [], "list_hash": "sha256:1"}, **over}


def test_an_equal_list_gives_no_difference_and_the_hash_alone_is_none():
    new = _list()
    new["todays_list"]["list_hash"] = "sha256:2"
    assert on.compare_lists(_list(), new)[1:] == ["No difference in any field of the list."]


def test_a_buy_a_rank_an_action_a_flag_and_a_small_field_are_all_named():
    new = json.loads(json.dumps(_list()))
    new["todays_list"]["buy"] = [{"symbol": "BBB", "close": 5}]
    new["watchlist"][0].update(rank=2)
    new["watchlist"][1].update(rank=1, flags=["NEW_MARK"])
    new["red_flags"] = [{"symbol": "AAA", "type": "fraud", "level": "CONFIRMED"}]
    new["actions"] = [{"action": "SELL", "symbol": "AAA", "rule": "D22a"}]
    text = "\n".join(on.compare_lists(_list(), new))
    for want in ("Buy: 1 -> 1; new BBB; gone AAA", "Actions: 0 -> 1; new SELL AAA D22a", "Rank differs for 2: AAA 1 -> 2, BBB 2 -> 1", "Decision differs for 0", "Red flags differ: 1: AAA fraud None -> CONFIRMED", "watchlist: "):
        assert want in text, want


def test_one_row_more_does_not_move_all_others():
    a, b = on.flatten(_list()), on.flatten(_list(watchlist=[{"symbol": "ZZZ", "rank": 9}, *_list()["watchlist"]]))
    assert {p[1] for p in b if a.get(p) != b[p]} == {"ZZZ", "(order)"}


def test_only_a_change_of_the_engine_starts_the_two_comparisons():
    assert on.touches(["engine/decision/rules.py"], "engine/") and not on.touches(["engine/tests/test_x.py", "website/assets/app.js"], "engine/")


# ------------------------------------------------------------------------------------------------ what the chat reads
def test_the_note_keeps_its_lines(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    on.report("T", ["a 5%", "b"])
    assert "::notice title=T::a 5%25%0Ab\n" in capsys.readouterr().out and "a 5%\nb" in (tmp_path / "s.md").read_text()


def test_the_report_names_every_check_and_only_the_notes_that_have_a_title():
    runs = [{"id": 1, "name": "test", "status": "completed", "conclusion": "failure", "started_at": "2027-01-02T10:00:00Z", "completed_at": "2027-01-02T10:09:30Z"},
            {"id": 2, "name": "changes", "status": "in_progress", "conclusion": None}]
    notes = {1: [{"annotation_level": "notice", "title": "Full test run", "message": "1 failed"}, {"annotation_level": "warning", "title": "", "message": "Node 20 is old"},
                 {"annotation_level": "failure", "title": "", "message": "Process completed with exit code 1."}]}
    text = pr.text_of(runs, notes)
    assert "FAILURE      test  9.5 min" in text and "IN_PROGRESS  changes" in text and "== Full test run\n1 failed" in text and "exit code 1" in text and "Node 20" not in text


@pytest.mark.parametrize("states, code_", [(["success", "skipped"], 0), (["success", "failure"], 1), (["success", None], 2)])
def test_the_exit_code_says_green_red_or_not_finished(monkeypatch, states, code_):
    runs = [{"id": i, "name": str(i), "status": "completed" if s else "queued", "conclusion": s} for i, s in enumerate(states)]
    monkeypatch.setattr(pr, "api", lambda path: {"head": {"sha": "a" * 40}} if "/pulls/" in path else {"check_runs": runs})
    assert pr.main(["5"]) == code_


def test_waiting_ends_only_when_done_is_seen_twice(monkeypatch):
    """A job that waits for another one is not in GitHub's list yet."""
    one = [{"id": 1, "name": "changes", "status": "completed", "conclusion": "success"}]
    answers = [one, [*one, {"id": 2, "name": "test", "status": "in_progress", "conclusion": None}], *[[*one, {"id": 2, "name": "test", "status": "completed", "conclusion": "failure"}]] * 2]
    monkeypatch.setattr(pr, "api", lambda path: {"head": {"sha": "a" * 40}} if "/pulls/" in path else {"check_runs": answers.pop(0)})
    monkeypatch.setattr(pr.time, "sleep", lambda s: None)
    assert pr.main(["5", "--wait"]) == 1 and not answers


def test_the_helper_runs_alone():
    r = subprocess.run([sys.executable, str(REPO / "engine/ops/old_new.py"), "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "old-and-new" not in r.stderr
