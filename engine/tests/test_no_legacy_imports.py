"""OH-3 (G098, D57): the legacy schema 2.0 builder engine/build_latest.py and the retired 6-stock list
engine/config/watchlist.csv are gone, and nothing imports or reads them.

The live helpers that used to sit in build_latest.py now live in:
  * engine/decision/calendar.py  load_holidays, session_dates, HOLIDAYS_FILE (NSE session arithmetic)
  * engine/loaders.py            load_model, load_fundamentals_files, load_red_flags, news_section,
                                 ALL_FUND_FIELDS, BLOCKED_FROM_CI, DISCLAIMER
and scoring.py takes its EMA from engine/algo/indicators.py (the same market_engine.ema, one entry point).
Both removed files are restorable from git history (D57).
"""
import ast
import re
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".data", ".venv"}


def _py_files():
    for p in sorted(REPO.rglob("*.py")):
        if not SKIP_DIRS.intersection(p.relative_to(REPO).parts):
            yield p


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module)
    return out


def _tracked(rel: str) -> bool:
    try:
        r = subprocess.run(["git", "ls-files", rel], cwd=REPO, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return (REPO / rel).exists()
    return bool(r.stdout.strip()) if r.returncode == 0 else (REPO / rel).exists()


def test_no_module_imports_the_legacy_builder():
    """AST scan of every Python file in the repo (engine, tests, scripts): no `import build_latest` and no
    `from build_latest import ...` (main had 5 live modules and 14 test modules doing it)."""
    bad = []
    for p in _py_files():
        mods = _imported_modules(p)
        if any(m == "build_latest" or m.endswith(".build_latest") for m in mods):
            bad.append(str(p.relative_to(REPO)))
    assert bad == [], f"still importing the legacy 2.0 builder: {bad}"


def test_legacy_builder_file_removed():
    assert not _tracked("engine/build_latest.py")
    assert not (ENGINE / "build_latest.py").exists()


def test_retired_watchlist_absent():
    """The retired 6-stock list is deleted and no code, test or workflow reads it (mf_watchlist.csv and the
    SYNTHETIC_ONLY_watchlist.csv sample are different files)."""
    assert not _tracked("engine/config/watchlist.csv")
    assert not (ENGINE / "config" / "watchlist.csv").exists()
    pat = re.compile(r"(?<![A-Za-z0-9_])watchlist\.csv")
    me = Path(__file__).resolve()
    files = [p for p in _py_files() if p.resolve() != me]
    files += sorted((REPO / ".github").rglob("*.yml"))
    hits = []
    for p in files:
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                hits.append(f"{p.relative_to(REPO)}:{i}")
    assert hits == [], f"code still names the retired watchlist.csv: {hits}"


def test_fundamentals_check_no_longer_defaults_to_the_retired_list(tmp_path):
    import fundamentals
    seen = {}

    def spy(files, wl, require_all=False, **k):
        seen["wl"] = wl
        return 0
    real = fundamentals.check
    fundamentals.check = spy
    try:
        assert fundamentals.main(["check"]) == 0
    finally:
        fundamentals.check = real
    assert seen["wl"] is None


def test_scoring_takes_its_ema_from_algo_indicators():
    """G098 also named scoring.py's direct `from market_engine import ema`: the live rank model now uses the one
    indicator entry point (algo/indicators.ema wraps the same market_engine.ema, so the numbers are identical)."""
    assert "market_engine" not in _imported_modules(ENGINE / "scoring.py")
    import scoring
    from algo import indicators
    from market_engine import ema as raw_ema
    assert scoring.ema is indicators.ema
    v = [float(x) for x in range(1, 260)]
    assert scoring.ema(v, 200) == raw_ema(v, 200)


def test_moved_helpers_live_in_their_new_homes():
    import loaders
    from decision import calendar as cal
    for name in ("load_model", "load_fundamentals_files", "load_red_flags", "news_section",
                 "ALL_FUND_FIELDS", "BLOCKED_FROM_CI", "DISCLAIMER"):
        assert hasattr(loaders, name), name
    for name in ("load_holidays", "session_dates", "HOLIDAYS_FILE"):
        assert hasattr(cal, name), name
    assert cal.HOLIDAYS_FILE == ENGINE / "config" / "nse_holidays.json"
    h = cal.load_holidays()
    assert h["status"] == "ok" and all(d.weekday() < 5 for d in h["dates"])
