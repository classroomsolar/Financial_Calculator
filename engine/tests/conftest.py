"""Batch B2 (BT-09 hygiene): every test file runs alone from any working folder.

pytest loads conftest.py files only from its rootdir downwards; with no ini file the rootdir of
`pytest engine/tests/test_x.py` run from another folder is engine/tests/, so engine/conftest.py is not read and
bare imports (`import backtest`) failed. This file puts engine/ (and engine/tests/ for shared helpers) on sys.path.

Last audit 1 (LA08-1): the tests speak of the early set of the morning's times and name its clock times. So they take that set by
its name, whatever set is in force: turning the switch of website/data/day_times.json back to the old times must not stop the start tests
of the daily run. What the old set does is tested under its own name (test_day_times.py, test_last_audit_1_block_4.py).
The same for the pause (LA08-2): the live settings are read as if the model were not paused; a test about the pause sets it itself."""
import sys
from pathlib import Path

for p in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import loaders  # noqa: E402
from ops import day_times  # noqa: E402

day_times.T = day_times.load(name="early")          # before any module takes its copy
_load_model, LIVE_MODEL = loaders.load_model, Path(__file__).resolve().parents[1] / "config" / "model.json"


def _not_paused(path=LIVE_MODEL):
    model = _load_model(path)
    return {**model, "paused": False, "paused_reason": None} if Path(path).resolve() == LIVE_MODEL else model


loaders.load_model = _not_paused
