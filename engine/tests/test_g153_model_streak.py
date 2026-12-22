"""G153 model-backtest part (AR-A10, D139 (2)): the losing streak of the MODEL backtest's own closed trades, with the
same function RN-3 uses for the algo strategies (algo_backtest.losing_streak_stats: max in exit order, p95 of 1,000
seeded shuffles of the trade order). SYNTHETIC trade lists only; offline."""
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from algo import algo_backtest as ab  # noqa: E402
from research import backtest_evidence as be  # noqa: E402


def _sell(day, sym, gain):
    return {"symbol": sym, "side": "sell", "signal_date": day, "trade_date": day, "value_inr": 1000.0,
            "cost_inr": 1.0, "realised_gain_inr": gain, "exit_reason": "rank_exit"}


def _buy(day, sym):
    return {"symbol": sym, "side": "buy", "signal_date": day, "trade_date": day, "value_inr": 1000.0, "cost_inr": 1.0,
            "exit_reason": None}


# SYNTHETIC: 8 closed trades; in exit order W L L W L L L W (the 0.0 scratch counts as a loss); buys are ignored
TRADES = [_buy("2023-01-02", "A"), _sell("2023-02-01", "A", 500.0), _sell("2023-03-01", "B", -10.0),
          _buy("2023-03-02", "Z"), _sell("2023-03-01", "C", -20.0), _sell("2023-04-03", "D", 30.0),
          _sell("2023-05-02", "E", 0.0), _sell("2023-05-02", "F", -5.0), _sell("2023-06-01", "G", -1.0),
          _sell("2023-07-03", "H", 9.0)]


def test_model_losing_streak_known_answer():
    b = be.model_losing_streak(TRADES)
    assert b["status"] == "ok" and b["trades"] == 8 and b["losses"] == 5
    assert b["max_losing_streak"] == 3                       # E (0.0), F, G on 2023-05-02 .. 2023-06-01
    assert b["draws"] == 1000 and b["seed"] == f"{ab.STREAK_SEED}:model:{be.MODEL_KEY}"
    assert b["p95_losing_streak"] == 5                       # pinned: seeded, so reproducible
    assert 3 <= b["p95_losing_streak"] <= 5                  # never above the number of losses
    assert "information only" in b["effect"] and "realised_gain_inr" in b["basis"]


def test_model_losing_streak_is_the_rn3_function_on_the_same_trades():
    """Same numbers as algo_backtest.losing_streak_stats called directly (one function for both, D139 (2))."""
    mapped = [{"symbol": t["symbol"], "exit_date": t["trade_date"], "net_pnl_inr": t["realised_gain_inr"]}
              for t in TRADES if t["side"] == "sell"]
    ref = ab.losing_streak_stats(mapped, key=f"model:{be.MODEL_KEY}")
    b = be.model_losing_streak(TRADES)
    for k in ("trades", "losses", "max_losing_streak", "p95_losing_streak", "draws", "seed"):
        assert b[k] == ref[k], k


def test_all_losses_and_no_losses():
    assert be.model_losing_streak([_sell("2023-01-0%d" % i, "S%d" % i, -1.0) for i in range(1, 6)])[
        "p95_losing_streak"] == 5
    b = be.model_losing_streak([_sell("2023-01-0%d" % i, "S%d" % i, 1.0) for i in range(1, 6)])
    assert b["max_losing_streak"] == 0 and b["p95_losing_streak"] == 0


def test_missing_trades_or_gain_is_missing_never_guessed():
    assert be.model_losing_streak([])["status"] == "MISSING"
    assert be.model_losing_streak([_buy("2023-01-02", "A")])["status"] == "MISSING"
    bad = [_sell("2023-02-01", "A", 5.0), {**_sell("2023-02-02", "B", 0.0), "realised_gain_inr": None}]
    b = be.model_losing_streak(bad)
    assert b["status"] == "MISSING" and b["max_losing_streak"] is None and "realised_gain_inr" in b["reason"]


def test_block_rides_the_report_blocks_and_the_page_file():
    """The evidence doc carries it among the report-only blocks (so --reuse-evidence recomputes it too) and the
    Performance page file gets it as an additive block; a doc without it gives MISSING on the page."""
    assert "model_losing_streak" in be.REPORT_BLOCKS
    rep = {"variants": {be.MODEL_KEY: {"equity_curve_post_tax": [["2023-01-02", 100.0], ["2023-07-03", 101.0]],
                                       "trades": TRADES}},
           "benchmarks": {}, "config": {}}
    blk = be.report_blocks(rep)["model_losing_streak"]
    assert blk == be.model_losing_streak(TRADES)
    page = be._round_all(blk)
    assert page["max_losing_streak"] == 3


def test_site_json_carries_or_marks_missing():
    import json
    root = ENGINE.parent
    d = json.loads((root / "website" / "data" / "performance_evidence.json").read_text(encoding="utf-8"))
    assert d["model_losing_streak"]["status"] == "ok" and d["model_losing_streak"]["max_losing_streak"] == 19    # 03-2
    assert be.site_block_or_missing({}, "model_losing_streak")["status"] == "MISSING"
    got = be.site_block_or_missing({"model_losing_streak": be.model_losing_streak(TRADES)}, "model_losing_streak")
    assert got["status"] == "ok" and got["max_losing_streak"] == 3
