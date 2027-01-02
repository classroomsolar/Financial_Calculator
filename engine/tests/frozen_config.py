"""Audit B (AUD-B-01, AUD-B-02): a FROZEN copy of the hand-kept config files, for tests.

Why: tests that pinned the LIVE config's current entries (the PPF rate ends 2026-12-31, "no 2027 holiday list",
the benchmark files end 2026-12-08 ...) turned CI red the day Jay added a routine new dated entry (runbook 5.2 C),
and a red CI says "do not merge" - so a constant could never be renewed. Now:
  * tests of BEHAVIOUR (expiry, notes, blocking) read this frozen copy - the files exactly as on main 298ca24
    (11 Dec 2026), never edited: engine/tests/fixtures/frozen_config_2026-12-11/;
  * tests of the LIVE files check RULES only (the newest entry of every dated key has an end date; effective_from is
    strictly ascending with one entry per date, so any date resolves to exactly one in-force entry - the latest
    effective_from on or before it - and a superseded entry's own end date is ignored once the next entry starts;
    a holiday is a weekday of its own year; every numeric constant lies inside engine/config/plausibility.json ...),
    engine/tests/test_audit_b_f1_config_rules.py, which also proves that a future-dated new entry (obvious
    PLACEHOLDER values, never a real rate or date) keeps the suite green;
  * the frozen folder itself is pinned file by file (sha256, engine/tests/fixtures/frozen_config_2026-12-11.sha256.json,
    OH-4 A / G100): an edited fixture fails test_frozen_fixture_sha256 - restore it from git, never re-pin it.

use(monkeypatch) points every loader a dry run touches at the frozen folder: costs_tax.CONFIG_PATH (and so the
T-bill history file next to it), expiry.report's default config folder (holiday list, benchmark manifest,
quality-list manifest) and run_daily's holiday file. Nothing in engine/ changes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ENGINE = TESTS.parent
FROZEN = TESTS / "fixtures" / "frozen_config_2026-12-11"
FROZEN_DAY = "2026-12-11"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))


def doc(name: str, folder: Path = FROZEN) -> dict:
    return json.loads((Path(folder) / name).read_text(encoding="utf-8"))


def costs(folder: Path = FROZEN) -> dict:
    return doc("costs_tax.json", folder)


def holidays(folder: Path = FROZEN) -> dict:
    from decision import calendar as cal
    return cal.load_holidays(Path(folder) / "nse_holidays.json")


def entries_until(entries: list[dict], day: str = "2026-12-30") -> list[dict]:
    """The dated entries that start on or before `day`: a test of what a committed entry says (its source, its printed
    price) reads these only, so a renewal by the runbook (README.md 5.2 C, five fields and no more) stays free (P8-1)."""
    return [e for e in entries if e["effective_from"] <= day]


def use(monkeypatch, folder: Path = FROZEN) -> Path:
    """Point the engine's config loaders at `folder` for one test (monkeypatch undoes it)."""
    import costs_tax
    import run_daily
    from decision import calendar as cal
    from ops import expiry
    folder = Path(folder)
    monkeypatch.setattr(costs_tax, "CONFIG_PATH", folder / "costs_tax.json")
    monkeypatch.setattr(costs_tax, "_HISTORY_CACHE", {})
    monkeypatch.setattr(expiry.report, "__defaults__", (folder, None, None))
    monkeypatch.setattr(run_daily, "load_holidays",
                        lambda path=None: cal.load_holidays(folder / "nse_holidays.json"))
    return folder
