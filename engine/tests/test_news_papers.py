"""Step 2B: the date in a file name (engine/news/papers.py; offline)."""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import papers  # noqa: E402

TODAY = dt.date(2026, 12, 7)


@pytest.mark.parametrize("name,expected", [
    ("FE_07122026.pdf", {TODAY}), ("ET 2026-12-07.pdf", {TODAY}), ("Mint 20261207.pdf", {TODAY}),
    ("BS 07.12.2026 Mumbai.pdf", {TODAY}), ("Economic Times 7 Dec 2026.pdf", {TODAY}),
    ("Mint December 7, 2026.pdf", {TODAY}), ("business standard 07-Dec-26.pdf", {TODAY}),
    ("FE.pdf", set()), ("FE 31-02-2026.pdf", set()),
])
def test_dates_in_name(name, expected):
    assert papers.dates_in_name(name) == expected
