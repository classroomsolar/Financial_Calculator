"""G275 (AR-D40, D139 (2), D44): the model's trial inventory counts every algo run of algo_stats.json - each strategy x
each fill variant AND each BUY strategy's 'half at 1R' comparison run (RN-3). Offline; reads the committed
engine/config/algo_stats.json (read only, never rewritten here)."""
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from research import backtest_evidence as be  # noqa: E402

STATS = ENGINE / "config" / "algo_stats.json"


def test_algo_runs_count_the_scale_out_comparison_runs_on_the_committed_file():
    doc = json.loads(STATS.read_text(encoding="utf-8"))
    want = doc["evidence"]["trials"]["algo_runs_in_this_file"]
    assert want == 56 and doc["evidence"]["trials"]["scale_out_compare_runs"] == 16
    with_s, without, note = be.algo_runs(doc)
    assert len(with_s) + without == 56                       # 40 strategy x fill runs + 16 comparison runs
    assert len(with_s) == 34                                 # the BUY runs with a monthly series (in the variance)
    assert "16" in note and "half at 1R" in note


def test_trial_inventory_n_trials_algo_is_56_on_the_committed_file():
    doc = json.loads(STATS.read_text(encoding="utf-8"))
    rep = {"benchmarks": {}, "variants": {}}
    t = be.trial_inventory(rep, algo_stats=doc)
    assert t["n_trials_algo"] == 56
    row = next(e for e in t["earlier"] if e["id"] == "algo_strategies_w5")
    assert row["runs"] + row["runs_with_series"] == 56 and row["scale_out_compare_runs"] == 16


def test_a_stats_file_without_comparison_runs_counts_as_before():
    """A strategy with no scale_out_compare block (or an empty one) adds nothing: the count is strategies x variants."""
    s = {"a": {"side": "BUY", "next_open": {"monthly_return_post_tax": {"2024-01": 0.01, "2024-02": -0.01}},
               "vwap": {"monthly_return_post_tax": {"2024-01": 0.02, "2024-02": 0.0}}, "scale_out_compare": {}},
         "b": {"side": "BUY", "next_open": {"monthly_return_post_tax": {"2024-01": 0.0, "2024-02": 0.01}},
               "vwap": {"monthly_return_post_tax": {"2024-01": 0.01, "2024-02": 0.01}},
               "scale_out_compare": {"fill": "next_open", "whole_exit": {}, "half_at_1r": {}}}}
    with_s, without, _note = be.algo_runs({"run_date": "x", "strategies": s})
    assert len(with_s) == 4 and without == 1                 # 2 x 2 runs + b's comparison run
