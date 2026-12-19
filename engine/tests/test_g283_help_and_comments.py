"""G283 website parts (D46, rule 10; Check 3 of 19 Dec 2026):
* AR-W24 (D144 (3), G252): the 'i' help of setup_grade_split no longer says the sector-index history starts on
  7 Oct 2024 - each sector index starts on its own date (most on 7 Oct 2024, some only in 2025-2026). glossary.json is
  regenerated from make_glossary.py (never hand-edited), so both must say it.
* AR-W25 (D129 (3), G245): two wealth_core.js comments matched the code again - the SELL / TRIM limit is rounded DOWN
  (floor2 / floorTo), and since G245 a live sell limit is rounded down on the stock's NSE tick when the list has it."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "website"
GLOSSARY = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
GEN = (SITE / "tests" / "make_glossary.py").read_text(encoding="utf-8")
CORE = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")


def test_setup_grade_split_help_names_each_sector_start():
    d = GLOSSARY["setup_grade_split"]["definition"]
    assert "history starts 7 Oct 2024" not in d
    assert "each sector index starts on its own date" in d
    for x in ("most on 7 Oct 2024", "Chemicals 11 Mar 2025", "Cement 17 Feb 2026", "15 Jun 2026"):
        assert x in d, x
    assert "each sector index starts on its own date" in GEN and "history starts 7 Oct 2024" not in GEN   # generated


def test_wealth_core_comments_match_the_code():
    assert "(BUY down, SELL up)" not in CORE
    assert "so the sell limit stays in paise, rounded down (safeLimit)" not in CORE
    assert "Holdings carry no\n  // row tick" not in CORE
    assert "BUY and SELL limits both rounded DOWN to paise" in CORE
    assert "rounded DOWN on the stock's own NSE tick" in CORE
