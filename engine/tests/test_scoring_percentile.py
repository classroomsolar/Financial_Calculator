"""rank_method = "percentile" (lead decision 8 Dec 2026, AD11 rank-based) in quality-lists mode.
Hand-built SYNTHETIC price paths; the expected order is worked out in each test."""
import json
import math
import random
from pathlib import Path

import pytest

import scoring

ENGINE = Path(__file__).resolve().parents[1]
CFG = {"quality_source": "nse_quality_lists", "rank_method": "percentile", "top_n": 20, "hold_rank": 40}
RISK_ON = {"state": "RISK_ON"}


def closes(drift, n=300, wiggle_seed=1):
    """Price path: daily drift + the SAME deterministic noise for every stock (equal volatility), so momentum
    order = drift order."""
    rng = random.Random(wiggle_seed)
    p, out = 100.0, []
    for _ in range(n):
        p *= math.exp(drift + 0.01 * rng.gauss(0, 1))
        out.append(round(p, 6))
    return out


def stock(sym, q, drift, **kw):
    return {"symbol": sym, "quality": {"score": q, "status": "ok", "members": [], "applicable": []},
            "fundamentals": {}, "closes": closes(drift), "news": {"feed_available": True, "events": []}, **kw}


def ranks(stocks, cfg=CFG):
    return {r["symbol"]: r for r in scoring.rank_universe(stocks, regime=RISK_ON, cfg=cfg)}


def universe():
    """20 stocks, momentum order = drift order (M00 weakest .. M19 strongest). Members (quality 1): 5 stocks."""
    members = {"M01", "M05", "M10", "M12", "M17"}
    return [stock(f"M{i:02d}", 1.0 if f"M{i:02d}" in members else 0.0, -0.001 + 0.0002 * i) for i in range(20)]


def test_percentile_ranks_average_ties_and_range():
    p = scoring.percentile_ranks({"a": 1, "b": 2, "c": 2, "d": 5})
    assert p == {"a": 0.0, "b": 0.5, "c": 0.5, "d": 1.0}
    assert scoring.percentile_ranks({"x": 3}) == {"x": 1.0} and scoring.percentile_ranks({}) == {}


def test_a_member_with_bottom_quintile_momentum_ranks_below_top_decile_non_member():
    u = universe()
    r = ranks(u)
    # M01: member, momentum percentile 1/19 = 0.053 (bottom quintile); M19: non-member, top decile (1.0)
    assert r["M01"]["components"]["momentum_pct"] <= 0.2 and r["M19"]["components"]["momentum_pct"] >= 0.9
    assert r["M19"]["rank"] < r["M01"]["rank"]
    # quality: 5 members share ranks 16-20 -> (18-1)/19; 15 non-members share 1-15 -> (8-1)/19
    assert r["M01"]["components"]["quality_pct"] == pytest.approx(17 / 19, abs=1e-4)
    assert r["M19"]["components"]["quality_pct"] == pytest.approx(7 / 19, abs=1e-4)
    zr = ranks(u, {**CFG, "rank_method": "zscore"})                  # the old method still runs (backtest compares)
    assert zr["M01"]["components"].get("rank_method") is None and zr["M01"]["rank"] is not None


def test_b_equal_momentum_member_ranks_higher():
    u = universe() + [stock("XMEM", 1.0, 0.0005), stock("XNON", 0.0, 0.0005)]
    r = ranks(u)
    assert r["XMEM"]["components"]["momentum_pct"] == r["XNON"]["components"]["momentum_pct"]
    assert r["XMEM"]["rank"] < r["XNON"]["rank"]


def test_c_ties_are_deterministic_whatever_the_input_order():
    u = universe() + [stock("TIE_B", 0.5, 0.0003), stock("TIE_A", 0.5, 0.0003)]
    first = [(r["symbol"], r["rank"]) for r in scoring.rank_universe(u, regime=RISK_ON, cfg=CFG)]
    for seed in range(5):
        v = list(u)
        random.Random(seed).shuffle(v)
        assert [(r["symbol"], r["rank"]) for r in scoring.rank_universe(v, regime=RISK_ON, cfg=CFG)] == first
    r = dict(first)
    assert r["TIE_A"] + 1 == r["TIE_B"]                   # same composite and momentum -> symbol order


def test_composite_tie_broken_by_momentum_pct():
    # quality pct 1.0 + momentum pct 0.0 vs quality pct 0.0 + momentum pct 1.0: equal composite 0.5
    u = [stock("HIQ", 1.0, -0.001), stock("HIM", 0.0, 0.001)]
    r = ranks(u)
    assert r["HIQ"]["components"]["composite"] == r["HIM"]["components"]["composite"] == 0.5
    assert r["HIM"]["rank"] == 1 and r["HIQ"]["rank"] == 2


def test_d_gates_and_labels_unchanged_in_percentile_mode():
    u = universe()
    u[19]["news"] = {"feed_available": True, "events": [{"type": "auditor_resignation"}]}
    r = ranks(u)
    assert "NEWS_VETO_REVIEW_REQUIRED" in r["M19"]["reasons"] and r["M19"]["decision"] == "HOLD"
    below = scoring.rank_universe(universe(), regime={"state": "RISK_OFF"}, cfg=CFG)
    assert all(x["decision"] != "BUY" for x in below)
    assert all(x["real_trading_authorized"] is False for x in r.values())
    labels = {x["decision"] for x in r.values()}
    assert labels <= {"BUY", "HOLD", "AVOID"}
    gone = [stock("NOQ", None, 0.001)] + universe()
    assert ranks(gone)["NOQ"]["decision"] == "INSUFFICIENT_DATA"           # missing quality still gates


def test_legacy_fundamentals_path_is_unchanged_and_rejects_percentile():
    with pytest.raises(ValueError):
        scoring.rank_universe([], cfg={"quality_source": "fundamentals", "rank_method": "percentile"})
    with pytest.raises(ValueError):
        scoring.rank_universe([], cfg={**CFG, "rank_method": "median"})
    assert scoring.DEFAULTS["rank_method"] == "zscore"


def test_model_json_documents_rank_method():
    m = json.loads((ENGINE / "config" / "model.json").read_text())
    assert m["rank_method"] == "percentile" and "zscore" in m["rank_method_note"] and "backtest" in m["rank_method_note"]


def test_quality_source_note_matches_rank_method():
    """The quality_source_note said the quality score was "z-scored across the universe like momentum"; under
    rank_method "percentile" it is converted to percentile ranks (zscore kept only for comparison)."""
    m = json.loads((ENGINE / "config" / "model.json").read_text())
    note = m["quality_source_note"]
    assert m["rank_method"] == "percentile"
    assert "z-scored across the universe like momentum" not in note
    assert "percentile" in note and "rank_method" in note and "zscore" in note
