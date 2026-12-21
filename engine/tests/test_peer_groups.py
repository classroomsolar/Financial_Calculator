"""D16 (PROPOSED, awaiting Jay): bank/NBFC quality block and peer-group z-scores in scoring.py.
SYNTHETIC numbers only - never market evidence."""
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))
from scoring import (FINANCIAL_QUALITY_METRICS, WEIGHT_VARIANTS, peer_group_quality,  # noqa: E402
                     quality_inputs, rank_universe)
from test_scoring_costs_tax import GOOD_FUND, RISK_ON, WEAK_FUND, stock  # noqa: E402

BANK_GOOD = {"roa_pct": 1.8, "roe_pct": 16, "gnpa_pct": 1.4, "nnpa_pct": 0.4, "crar_pct": 17.5,
             "promoter_pledge_pct": 0, "pb": 2.6, "pb_5y_median": 2.9}
BANK_WEAK = {"roa_pct": 0.6, "roe_pct": 8, "gnpa_pct": 5.0, "nnpa_pct": 1.8, "crar_pct": 13.0,
             "promoter_pledge_pct": 0, "pb": 1.0, "pb_5y_median": 0.9}
ON = {"financials_model": True, "min_peer_group": 5}


def bank(sym, fund=BANK_GOOD, drift=0.002, **kw):
    return stock(sym, fund, drift=drift, is_financial=True, **kw)


def nonfin():
    return [stock("A", drift=0.003), stock("B", drift=0.002), stock("C", WEAK_FUND, drift=0.0005),
            stock("D", WEAK_FUND, drift=-0.001), stock("E", GOOD_FUND, drift=0.001)]


def banks(n=5):
    funds = [BANK_GOOD, BANK_WEAK, BANK_GOOD, BANK_WEAK, BANK_GOOD, BANK_WEAK]
    return [bank(f"BK{i}", dict(funds[i], roa_pct=funds[i]["roa_pct"] + 0.1 * i), drift=0.0005 * (i + 1))
            for i in range(n)]


def by_sym(rows):
    return {r["symbol"]: r for r in rows}


def test_backward_compatible_defaults_keep_sector_model_missing():
    out = by_sym(rank_universe(nonfin() + [bank("BK0")], regime=RISK_ON))
    assert out["BK0"]["reasons"] == ["SECTOR_MODEL_MISSING"]
    plain = rank_universe(nonfin(), regime=RISK_ON)
    on = rank_universe(nonfin(), regime=RISK_ON, cfg=ON)                 # 5 non-financials: group big enough
    assert [(r["symbol"], r["rank"], r["components"]["composite"]) for r in plain] == \
           [(r["symbol"], r["rank"], r["components"]["composite"]) for r in on]
    assert set(WEIGHT_VARIANTS) == {"default_50q_50m", "variant_50q_40m_10lowvol", "variant_50q_40m_10news"}


def test_banks_ranked_in_their_own_peer_group():
    out = by_sym(rank_universe(nonfin() + banks(), regime=RISK_ON, cfg=ON))
    assert all(out[f"BK{i}"]["rank"] is not None for i in range(5))
    assert out["BK0"]["components"]["peer_group"] == "financial"
    assert out["BK0"]["components"]["peer_group_size"] == 5 and out["A"]["components"]["peer_group_size"] == 5
    assert sorted(r["rank"] for r in out.values()) == list(range(1, 11))   # one ranking across the universe


def test_quality_z_within_peer_group_only():
    base = by_sym(rank_universe(nonfin() + banks(), regime=RISK_ON, cfg=ON))
    u = nonfin() + banks()
    u[0]["fundamentals"]["roe_pct"] = 90                                    # change a NON-financial only
    changed = by_sym(rank_universe(u, regime=RISK_ON, cfg=ON))
    for i in range(5):
        assert changed[f"BK{i}"]["components"]["quality_z"] == base[f"BK{i}"]["components"]["quality_z"]
    assert changed["A"]["components"]["quality_z"] != base["A"]["components"]["quality_z"]


def test_peer_group_quality_matches_hand_calculation():
    members = {"X": ("financial", {"roa_pct": 1.0}), "Y": ("financial", {"roa_pct": 3.0}),
               "Z": ("non_financial", {"roe_pct": 50.0})}
    q = peer_group_quality(members, cap=3.0)
    assert q == {"X": -1.0, "Y": 1.0, "Z": 0.0}       # mean 2, pop. sd 1; Z alone in its group -> 0


def test_momentum_z_is_across_the_whole_universe():
    a = by_sym(rank_universe(nonfin() + banks(), regime=RISK_ON, cfg=ON))
    u = nonfin() + banks()
    for s in u[:5]:
        s["closes"] = [c * (1 + 0.002 * i) for i, c in enumerate(s["closes"])]   # non-financials only
    b = by_sym(rank_universe(u, regime=RISK_ON, cfg=ON))
    assert b["BK0"]["components"]["momentum_z"] != a["BK0"]["components"]["momentum_z"]


def test_bank_never_uses_debt_to_equity_or_roce():
    u1 = nonfin() + banks()
    u2 = nonfin() + banks()
    u2[5]["fundamentals"].update(debt_to_equity=45.0, roce_pct=-90.0, ocf_to_pat=-19.0, pe=999, pe_5y_median=1)
    r1, r2 = by_sym(rank_universe(u1, regime=RISK_ON, cfg=ON)), by_sym(rank_universe(u2, regime=RISK_ON, cfg=ON))
    assert r1["BK0"]["components"]["composite"] == r2["BK0"]["components"]["composite"]
    assert set(r2["BK0"]["components"]["quality_inputs"]) <= set(FINANCIAL_QUALITY_METRICS)
    missing = []
    assert "debt_to_equity" not in quality_inputs({"debt_to_equity": 1.0}, "financial", missing)
    assert "debt_to_equity" not in missing and "gnpa_pct" in missing


def test_financial_completeness_gate():
    one_missing = dict(BANK_GOOD)
    one_missing.pop("pb")                                   # 5 of 6 inputs = 83% -> scored
    two_missing = dict(BANK_GOOD)
    two_missing.pop("gnpa_pct")
    two_missing.pop("crar_pct")                             # 4 of 6 = 67% -> gate
    no_pledge = dict(BANK_GOOD)
    no_pledge.pop("promoter_pledge_pct")
    u = nonfin() + banks() + [bank("M1", one_missing), bank("M2", two_missing), bank("M3", no_pledge)]
    out = by_sym(rank_universe(u, regime=RISK_ON, cfg=ON))
    assert out["M1"]["rank"] is not None and "pb_to_5y_median" in out["M1"]["missing"]
    assert out["M2"]["decision"] == "INSUFFICIENT_DATA" and out["M2"]["reasons"] == ["COMPLETENESS_GATE"]
    assert out["M3"]["decision"] == "INSUFFICIENT_DATA" and "promoter_pledge_pct" in out["M3"]["missing"]


def test_financial_pledge_history_news_ema_and_regime_gates():
    pledged = dict(BANK_GOOD, promoter_pledge_pct=2.0)
    short = bank("SH")
    short["closes"] = short["closes"][:200]
    veto = bank("VT", drift=0.004, news={"feed_available": True, "events": [{"type": "debt_default_or_downgrade"}]})
    below = bank("BE", drift=0.004)
    below["closes"] = below["closes"][:-1] + [below["closes"][-1] * 0.5]
    u = nonfin() + banks() + [bank("PL", pledged), short, veto, below]
    out = by_sym(rank_universe(u, regime=RISK_ON, cfg=dict(ON, top_n=40)))
    assert out["PL"]["decision"] == "AVOID" and out["PL"]["reasons"] == ["PLEDGE_GATE"]
    assert out["SH"]["decision"] == "INSUFFICIENT_DATA" and "price_history_sessions" in out["SH"]["missing"]
    assert out["VT"]["decision"] == "HOLD" and "NEWS_VETO_REVIEW_REQUIRED" in out["VT"]["reasons"]
    assert out["BE"]["decision"] == "HOLD" and "BELOW_OWN_EMA200" in out["BE"]["reasons"]
    off = by_sym(rank_universe(u, regime={"state": "RISK_OFF"}, cfg=dict(ON, top_n=40)))
    assert not any(r["decision"] == "BUY" for r in off.values())


def test_small_peer_group_is_not_ranked():
    u = nonfin() + banks(2) + [bank("GATED", dict(BANK_GOOD, crar_pct=None, gnpa_pct=None))]
    out = by_sym(rank_universe(u, regime=RISK_ON, cfg=ON))
    for s in ("BK0", "BK1"):
        assert out[s]["decision"] == "INSUFFICIENT_DATA" and out[s]["reasons"] == ["PEER_GROUP_TOO_SMALL"]
        assert out[s]["rank"] is None and out[s]["components"]["peer_group_size"] == 2   # gated bank not counted
    assert sorted(out[s]["rank"] for s in "ABCDE") == [1, 2, 3, 4, 5]
    # threshold is configuration: lowering it ranks the two banks
    low = by_sym(rank_universe(u, regime=RISK_ON, cfg=dict(ON, min_peer_group=2)))
    assert low["BK0"]["rank"] is not None


def test_small_non_financial_group_also_gated():
    out = by_sym(rank_universe(nonfin()[:3] + banks(), regime=RISK_ON, cfg=ON))
    assert all(out[s]["reasons"] == ["PEER_GROUP_TOO_SMALL"] for s in "ABC")
    assert sorted(out[f"BK{i}"]["rank"] for i in range(5)) == [1, 2, 3, 4, 5]


def test_weight_variants_run_with_financials():
    for w in WEIGHT_VARIANTS.values():
        out = rank_universe(nonfin() + banks(), regime=RISK_ON, weights=w, cfg=ON)
        assert all(r["real_trading_authorized"] is False for r in out)
