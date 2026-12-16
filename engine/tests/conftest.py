"""Batch B2 (BT-09 hygiene): every test file runs alone from any working folder.

pytest loads conftest.py files only from its rootdir downwards; with no ini file the rootdir of
`pytest engine/tests/test_x.py` run from another folder is engine/tests/, so engine/conftest.py is not read and
bare imports (`import backtest`) failed. This file puts engine/ (and engine/tests/ for shared helpers) on sys.path."""
import sys
from pathlib import Path

for p in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# NF-3 (G018, D103): tests never fetch the NSE equity symbol master from branch market-data (session_mode prepare).
import os  # noqa: E402

os.environ.setdefault("NEWS_READER_EQUITY_LIST", "off")
