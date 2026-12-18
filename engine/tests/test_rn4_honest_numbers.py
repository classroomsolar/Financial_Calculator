"""RN-4 "Honest numbers" (F2-4; G177, G179, G144). SYNTHETIC data only - no index level, cost or rate is invented:
the TRI rows here are made-up test numbers in temporary folders, and every cost comes from costs_tax.trade_cost.

* G177: the published `performance.reason` points to `performance.paper_clock` (the after-tax line, MB-3) and no longer
  says the comparison 'is built in Step 4/6'; the note of backtest `long_history_benchmarks` no longer says the long
  files 'are fetched in plan item MB-4' (they are on main since #127).
* G179: the three live benchmark readers (latest21.benchmark_tri, paper_clock.load_levels, mf_tracking.tri_series)
  skip manifest entries with history 'long' - a manifest without the 5-year entry gives MISSING, never the long file
  (the long file is never refreshed and stops at its probe date; D117 (3), D110 (9)).
* G144: every published return is net of all costs and says so (`costs: "net"` + `slippage_status` from
  costs_tax.json), and a yearly cost-drag line (total costs / average capital).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import backtest as bt
from decision import latest21
from decision import paper_clock as pc
from sources import mf_tracking

ENGINE = Path(__file__).resolve().parents[1]


def _bench_with_only_long(tmp_path: Path, index_name: str, stem: str) -> Path:
    """A benchmarks folder whose manifest lists ONLY the long-history TRI file for `index_name` (the 5-year entry
    is missing). The long file itself is present and matches its sha256 - so only the history rule can refuse it."""
    d = tmp_path / "bench"
    d.mkdir()
    body = b"date,tri\n2015-01-01,100.0\n2015-01-02,101.0\n2015-01-05,102.0\n"
    name = f"{stem}_tri_long.csv"
    (d / name).write_bytes(body)
    man = {"review_by": "2099-12-31", "source": "niftyindices.com",
           "files": {name: {"index_name": index_name, "kind": "total return index (TRI)", "history": "long",
                            "sha256": hashlib.sha256(body).hexdigest()}}}
    (d / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return d


def _bench_with_both(tmp_path: Path, index_name: str, stem: str) -> Path:
    """Both files listed; the long one sorts FIRST by name (an 'a_' prefix) - the reader must still take the 5-year
    file."""
    d = tmp_path / "both"
    d.mkdir()
    five = b"date,tri\n2026-12-14,200.0\n2026-12-15,202.0\n"
    long_ = b"date,tri\n2015-01-01,100.0\n2015-01-02,101.0\n"
    (d / f"{stem}_tri.csv").write_bytes(five)
    (d / f"a_{stem}_tri_long.csv").write_bytes(long_)
    man = {"review_by": "2099-12-31", "source": "niftyindices.com",
           "files": {f"a_{stem}_tri_long.csv": {"index_name": index_name, "kind": "total return index (TRI)",
                                                "history": "long", "sha256": hashlib.sha256(long_).hexdigest()},
                     f"{stem}_tri.csv": {"index_name": index_name, "kind": "total return index (TRI)",
                                         "sha256": hashlib.sha256(five).hexdigest()}}}
    (d / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return d


# ---------------------------------------------------------------- G177
def test_performance_reason_points_to_the_paper_clock_and_names_no_old_step():
    b = latest21.benchmark_tri(ENGINE / "config" / "benchmarks")
    assert b["status"] == "ok"
    for block in (latest21.performance_block(b), latest21.performance_block(b, None, None),
                  latest21.performance_block({"status": "ok", "error": None})):
        r = block["reason"]
        assert "Step 4/6" not in r and "is built in" not in r
        assert "performance.paper_clock" in r


def test_long_history_note_does_not_say_the_files_are_still_to_come():
    out = bt.long_history_benchmarks({"TRI": {}}, 0.0)
    assert "fetched in plan item MB-4" not in out["note"]
    assert "information only" in out["note"] and "long-history" in out["note"]


# ---------------------------------------------------------------- G179
def test_benchmark_tri_never_reads_the_long_file_alone(tmp_path):
    b = latest21.benchmark_tri(_bench_with_only_long(tmp_path, "NIFTY 50", "nifty50"))
    assert b["status"] == "missing" and b["file"] is None
    assert "no total-return file for NIFTY 50" in b["error"]
    assert latest21.performance_block(b)["status"] == "NOT_AVAILABLE"


def test_benchmark_tri_takes_the_five_year_file_even_when_the_long_one_sorts_first(tmp_path):
    b = latest21.benchmark_tri(_bench_with_both(tmp_path, "NIFTY 50", "nifty50"))
    assert b["status"] == "ok" and b["file"].endswith("/nifty50_tri.csv") and b["first_date"] == "2026-12-14"


def test_paper_clock_never_reads_the_long_file_alone(tmp_path):
    key = next(k for k, v in pc.load_config()["lines"].items()
               if str(v.get("manifest_index_name", "")).upper() == "NIFTY 50")
    spec = {key: pc.load_config()["lines"][key]}
    lv, notes = pc.load_levels(_bench_with_only_long(tmp_path, "NIFTY 50", "nifty50"), spec, "2026-12-15")
    assert lv[key] == {} and "no total-return file for NIFTY 50" in notes[key]
    lv2, notes2 = pc.load_levels(_bench_with_both(tmp_path, "NIFTY 50", "nifty50"), spec, "2026-12-15")
    assert notes2[key].startswith("nifty50_tri.csv ") and sorted(lv2[key]) == ["2026-12-14", "2026-12-15"]


def test_mf_tracking_never_reads_the_long_file_alone(tmp_path):
    series, info = mf_tracking.tri_series(_bench_with_only_long(tmp_path, "NIFTY200 MOMENTUM 30",
                                                                "nifty200_momentum30"), "NIFTY200 Momentum 30")
    assert series is None and info["status"] == "missing" and "lists no TRI file" in info["error"]
    series2, info2 = mf_tracking.tri_series(_bench_with_both(tmp_path, "NIFTY200 MOMENTUM 30",
                                                             "nifty200_momentum30"), "NIFTY200 Momentum 30")
    assert info2["status"] == "ok" and info2["file"] == "nifty200_momentum30_tri.csv"
    assert sorted(series2) == ["2026-12-14", "2026-12-15"]
