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


# ---------------------------------------------------------------- G144 (S1, D85)
from research import backtest_evidence as be  # noqa: E402
import test_b2_rerun_stats as b2  # noqa: E402


def _site():
    rep = b2._report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3))
    return rep, be.build(rep, None, report_name="SYN.json")


def test_every_published_return_is_net_of_costs():
    """Every published return row says what costs it is after; the model rows are net of all costs; the page file
    carries the slippage status read from costs_tax.json (an ASSUMPTION today) - never a gross figure unlabelled."""
    _, doc = _site()
    site = be.site_json(doc, "loc")
    want = be.slippage_status()
    assert want == json.loads((ENGINE / "config" / "costs_tax.json").read_text(encoding="utf-8"))[
        "trading_costs_equity_delivery_nse"]["slippage_rate_assumption"][-1]["status"]
    assert site["costs"]["costs"] == "net" and site["costs"]["slippage_status"] == want
    assert "after all costs" in site["costs"]["label"] and "slippage" in site["costs"]["label"]
    for row in site["rows"]:
        assert row.get("costs") in be.COSTS_KINDS, row
    by = {r["name"]: r for r in site["rows"]}
    assert by["Model (after costs and capital-gains tax)"]["costs"] == "net"
    assert by["Model (after costs, before tax)"]["costs"] == "net"
    assert by[be.N50]["costs"] == "index"
    for k, v in doc["comparison"].items():                      # the evidence doc itself too
        assert v.get("costs") in be.COSTS_KINDS, k


def test_cost_drag_known_answer():
    """Yearly cost drag = the year's trade costs / the year's average capital (mean of the curve's values)."""
    curve = [["2024-01-02", 100000.0], ["2024-06-28", 110000.0], ["2024-12-31", 120000.0],
             ["2025-01-01", 120000.0], ["2025-12-31", 80000.0]]
    trades = [{"trade_date": "2024-01-02", "cost_inr": 300.0}, {"trade_date": "2024-07-01", "cost_inr": 360.0},
              {"trade_date": "2025-03-03", "cost_inr": 500.0}, {"trade_date": "2026-01-05", "cost_inr": 999.0}]
    out = be.cost_drag(trades, curve)
    rows = {r["year"]: r for r in out["rows"]}
    assert rows[2024]["cost_drag_pct"] == pytest.approx(100 * 660.0 / 110000.0)
    assert rows[2025]["cost_drag_pct"] == pytest.approx(100 * 500.0 / 100000.0)
    assert 2026 not in rows                                      # no curve point that year: no made-up capital
    assert out["status"] == "ok" and "average capital" in out["basis"]
    assert be.cost_drag([], [])["status"] == "MISSING"


def test_site_json_publishes_the_cost_drag_line_as_percent_only():
    rep, doc = _site()
    site = be.site_json(doc, "loc")
    cd = site["cost_drag"]
    assert cd["status"] in ("ok", "MISSING")
    for r in cd.get("rows") or []:
        assert set(r) == {"year", "cost_drag_pct"}               # no rupee amounts on the page


# ---------------------------------------------------------------- G079 (part: the two research statistics)
def _monthly_curve(start_year: int, months: int, growth: float, v0: float = 100.0) -> list:
    """One point per month end (28th), value x (1 + growth) each month - SYNTHETIC."""
    out, v = [], v0
    for i in range(months):
        y, m = start_year + i // 12, i % 12 + 1
        out.append([f"{y:04d}-{m:02d}-28", v])
        v *= 1 + growth
    return out


def test_worst_rolling_gap_known_answer():
    """Model flat for its first 5 years then +2% a month; TRI +1% a month throughout. The worst 5-year window is the
    first one: model 0% a year vs the TRI's (1.01^12 - 1) a year."""
    model = _monthly_curve(2010, 61, 0.0) + [[f"{2015 + i // 12:04d}-{i % 12 + 2:02d}-28", 100.0 * 1.02 ** (i + 1)]
                                             for i in range(11)]
    tri = _monthly_curve(2010, 72, 0.01)
    out = be.worst_rolling_gap(model, tri, years=5)
    assert out["status"] == "ok" and out["windows"] >= 2
    assert out["worst_gap_pp_a_year"] == pytest.approx(-100 * (1.01 ** 12 - 1), abs=1e-6)
    assert out["worst_window"] == {"from": "2010-01-28", "to": "2015-01-28"}


def test_worst_rolling_gap_too_short_is_missing():
    out = be.worst_rolling_gap(_monthly_curve(2022, 48, 0.01), _monthly_curve(2022, 48, 0.01), years=5)
    assert out["status"] == "MISSING" and "needs 5 years of model history" in out["reason"]
    assert out.get("worst_gap_pp_a_year") is None


def test_per_regime_known_answer():
    """Month returns grouped by the regime at the end of the month BEFORE (the regime that governed that month's
    buys - no look-ahead). Model +2% in RISK_ON months, -1% in RISK_OFF months; TRI +1% every month."""
    model, tri, regime, v, t = [], [], [], 100.0, 100.0
    labels = ["RISK_ON", "RISK_ON", "RISK_OFF", "RISK_ON", "RISK_OFF", "RISK_OFF", "RISK_ON"]
    for i, lab in enumerate(labels):                  # month i ends with regime lab; month i+1 is governed by it
        d = f"2024-{i + 1:02d}-{(31, 29, 31, 30, 31, 30, 31)[i]}"        # real month ends (03-9)
        model.append([d, v])
        tri.append([d, t])
        regime.append([d, lab])
        nxt = labels[i]
        v *= 1.02 if nxt == "RISK_ON" else 0.99
        t *= 1.01
    out = be.per_regime(model, regime, tri)
    assert out["status"] == "ok"
    on, off = out["RISK_ON"], out["RISK_OFF"]
    assert on["months"] == 3 and off["months"] == 3          # 6 month-to-month steps, the last label governs none
    assert on["model_mean_month_pct"] == pytest.approx(2.0) and off["model_mean_month_pct"] == pytest.approx(-1.0)
    assert on["tri_mean_month_pct"] == pytest.approx(1.0) and off["gap_pp_a_month"] == pytest.approx(-2.0)
    assert be.per_regime(model, [], tri)["status"] == "MISSING"


def test_evidence_doc_and_page_carry_the_two_statistics_or_say_missing():
    rep, doc = _site()
    wg = doc["worst_rolling_gap"]
    assert wg["status"] in ("ok", "MISSING") and (wg["status"] == "ok" or "needs 5 years" in wg["reason"])
    assert doc["per_regime"]["status"] == "MISSING" and "regime by session" in doc["per_regime"]["reason"]
    site = be.site_json(doc, "loc")
    assert site["worst_rolling_gap"]["status"] == wg["status"] and site["per_regime"]["status"] == "MISSING"
    rep["config"]["regime_series"] = [[d, "RISK_ON"] for d, _ in rep["variants"][be.MODEL_KEY]["equity_curve_post_tax"]]
    doc2 = be.build(rep, None, report_name="SYN.json")
    assert doc2["per_regime"]["status"] == "ok" and doc2["per_regime"]["RISK_ON"]["months"] > 0
    assert be.site_json(doc2, "loc")["per_regime"]["RISK_ON"]["months"] == doc2["per_regime"]["RISK_ON"]["months"]


def test_glossary_json_is_exactly_the_generator_output(tmp_path):
    """Lead review of batch B (18 Dec 2026): glossary.json is regenerated by website/tests/make_glossary.py, never
    hand-edited. OH-5 (#185) had added `algo_evidence` and reworded `algo_excess_post_tax` in the JSON only, so a
    regeneration would have dropped them. The generator, run on a copy, must reproduce the committed file exactly."""
    import shutil
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "tests").mkdir()
    (tmp_path / "data").mkdir()
    shutil.copy(root / "website" / "tests" / "make_glossary.py", tmp_path / "tests" / "make_glossary.py")
    r = subprocess.run([sys.executable, str(tmp_path / "tests" / "make_glossary.py")], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "data" / "glossary.json").read_text(encoding="utf-8")) == \
        json.loads((root / "website" / "data" / "glossary.json").read_text(encoding="utf-8"))
