"""G214 guard: tests must not read the real clock through filings_fetch.run.

`ff.run(...)` (engine/news/filings_fetch.py) falls back to datetime.now(IST) when `now=` is missing; that made
test_window_flags_stale_failed_and_empty go red on 17 Dec 2026 with no code change (#135). Every test call must pass
`now=`. Checked with the AST so multi-line calls count. Jay, 17 Dec 2026.
"""
import ast
import pathlib

TESTS = pathlib.Path(__file__).parent
CLOCK_DEFAULT_CALLS = {("ff", "run")}   # (module alias, function) whose `now` defaults to the real clock


def _unpinned(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bad = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                and (n.func.value.id, n.func.attr) in CLOCK_DEFAULT_CALLS):
            if not any(k.arg in ("now", None) for k in n.keywords):   # **kwargs counted as pinned-by-caller
                bad.append(f"{path.name}:{n.lineno}")
    return bad


def test_no_filings_run_call_without_now():
    bad = []
    for p in sorted(TESTS.glob("test_*.py")):
        bad += _unpinned(p)
    assert not bad, "ff.run( without now= reads the real clock: " + ", ".join(bad)


def test_guard_detects_an_unpinned_call(tmp_path):
    f = tmp_path / "t.py"
    f.write_text("ff.run('2026-12-10', s, c,\n       opener=o)\nff.run('d', s, c, now=n)\n")
    assert _unpinned(f) == ["t.py:1"]
