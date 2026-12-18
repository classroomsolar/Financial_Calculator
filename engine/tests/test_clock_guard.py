"""G214 / G220 guard: tests must not read the real clock through a function whose time argument defaults to it.

`ff.run(...)` (engine/news/filings_fetch.py) falls back to datetime.now(IST) when `now=` is missing; that made
test_window_flags_stale_failed_and_empty go red on 17 Dec 2026 with no code change (#135). Every test call must pass
`now=`. Checked with the AST so multi-line calls count. Jay, 17 Dec 2026.

G220 (MB-1, 18 Dec 2026): widened from the one alias `ff.run` to MODULE-qualified names - a call counts whatever
alias the test file imports the module under (`import x as y`, `from pkg import x as y`) or when the function itself
is imported (`from x import f`). The listed defaults: filings_fetch.run (now), backtest_evidence.verdict_file
(reviewed_on, G220), costs_tax.harvest_value (on), universe constituents.fetch_all / universe_status (now),
quality_lists.fetch_all / refresh (now), quality_lists.load_snapshot / select_snapshot (today), gemini_import.convert
(now). A positional argument in the time argument's place counts as pinned. costs_tax.fy_tax is not listed: its
default is the year's last sale date (the clock only when there is no sale and so no tax). The algo_backtest half of
G220 (run_date) is RN-3's.
"""
import ast
import pathlib

TESTS = pathlib.Path(__file__).parent
# (module basename, function) -> (time keyword, its 0-based position among the positional arguments or None)
CLOCK_DEFAULT_CALLS = {
    ("filings_fetch", "run"): ("now", None),
    ("backtest_evidence", "verdict_file"): ("reviewed_on", None),
    ("costs_tax", "harvest_value"): ("on", None),
    ("constituents", "fetch_all"): ("now", 3),
    ("constituents", "universe_status"): ("now", 3),
    ("quality_lists", "fetch_all"): ("now", 3),
    ("quality_lists", "load_snapshot"): ("today", 2),
    ("quality_lists", "select_snapshot"): ("today", 1),
    ("quality_lists", "refresh"): ("now", None),
    ("gemini_import", "convert"): ("now", None),
}
MODULES = {m for m, _ in CLOCK_DEFAULT_CALLS}


def _aliases(tree):
    """-> ({alias: module basename}, {local function name: (module basename, function)})."""
    mods, funcs = {}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                base = a.name.rsplit(".", 1)[-1]
                if base in MODULES and (a.asname or "." not in a.name):
                    mods[a.asname or a.name] = base             # import x [as y]; import pkg.x as y
        elif isinstance(n, ast.ImportFrom):
            src = (n.module or "").rsplit(".", 1)[-1]
            for a in n.names:
                if a.name in MODULES:                       # from pkg import module [as x]
                    mods[a.asname or a.name] = a.name
                elif src in MODULES and (src, a.name) in CLOCK_DEFAULT_CALLS:   # from module import func [as g]
                    funcs[a.asname or a.name] = (src, a.name)
    mods.setdefault("ff", "filings_fetch")                  # the historic alias (G214), even without an import line
    return mods, funcs


def _unpinned(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods, funcs = _aliases(tree)
    bad = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        key = None
        if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id in mods:
            key = (mods[n.func.value.id], n.func.attr)
        elif isinstance(n.func, ast.Name) and n.func.id in funcs:
            key = funcs[n.func.id]
        if key not in CLOCK_DEFAULT_CALLS:
            continue
        kw, pos = CLOCK_DEFAULT_CALLS[key]
        if any(k.arg in (kw, None) for k in n.keywords):    # **kwargs counted as pinned-by-caller
            continue
        if pos is not None and (len(n.args) > pos or any(isinstance(a, ast.Starred) for a in n.args)):
            continue
        bad.append(f"{path.name}:{n.lineno} {key[0]}.{key[1]} without {kw}=")
    return bad


def test_no_clock_default_call_without_its_time_argument():
    bad = []
    for p in sorted(TESTS.glob("test_*.py")):
        bad += _unpinned(p)
    assert not bad, "calls that read the real clock: " + ", ".join(bad)


def test_guard_detects_an_unpinned_call(tmp_path):
    f = tmp_path / "t.py"
    f.write_text("ff.run('2026-12-10', s, c,\n       opener=o)\nff.run('d', s, c, now=n)\n")
    assert _unpinned(f) == ["t.py:1 filings_fetch.run without now="]


def test_guard_follows_module_aliases_and_imported_functions(tmp_path):
    f = tmp_path / "t.py"
    f.write_text("from research import backtest_evidence as be\nimport costs_tax\nfrom costs_tax import harvest_value as hv\n"
                 "import quality_lists as ql\n"
                 "be.verdict_file(r, d, 'n', 'l')\nbe.verdict_file(r, d, 'n', 'l', reviewed_on='2026-12-18')\n"
                 "costs_tax.harvest_value(1, 'STCG')\nhv(1, 'STCG', on='2026-12-18')\n"
                 "ql.load_snapshot(p, c)\nql.load_snapshot(p, c, day)\n")
    assert _unpinned(f) == ["t.py:5 backtest_evidence.verdict_file without reviewed_on=",
                            "t.py:7 costs_tax.harvest_value without on=",
                            "t.py:9 quality_lists.load_snapshot without today="]
