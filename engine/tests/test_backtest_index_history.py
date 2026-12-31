"""Point-in-time index membership (engine/index_history.py + engine/config/index_membership_history.json).

The rebuild runs backwards from today's official lists; these tests prove it is self-consistent, that a
forward replay reproduces today's lists exactly, that known releases land on the right dates, and that a
list is never used before its launch. Plus an optional check on the real market-data store (skipped when
.data/market-data is absent, e.g. in CI)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import index_history as ih
from tests import backtest_fixtures as fx

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def m():
    return ih.build()


def test_history_file_is_sourced():
    doc = ih.load_history()
    assert doc["schema"] == "index-membership-history-1.0"
    for e in doc["events"]:
        assert e["index"] in ih.INDEX_KEYS
        if e["kind"] == "release":
            assert e["source_url"].startswith(("https://www.niftyindices.com/", "https://niftyindices.com/",
                                               "https://nsearchives.nseindia.com/"))
            assert e["release_date"] <= e["effective_date"]
        else:
            assert e["kind"] == "inferred" and "VERIFY" in e["basis"]
    assert "VERIFY" in doc["verify_note"]


def test_forward_replay_reproduces_todays_lists_exactly(m):
    fwd = m.forward_replay()
    for k in ih.INDEX_KEYS:
        assert fwd[k] == m.today[k], k


def test_no_unexplained_anomalies(m):
    assert m.anomalies == []


def test_today_sets_are_the_official_snapshots(m):
    assert len(m.today["nifty500"]) == 500 and len(m.today["nifty500_quality50"]) == 50
    # G300: NSE's review of 31 Dec 2026 (ind_prs11122026) took HEGAM out and DHOOTTRANS in; the day before has the old list
    before, after = m.members("nifty500", "2026-12-30"), m.members("nifty500", "2026-12-31")
    assert after == m.today["nifty500"] and before - after == {"HEGAM"} and after - before == {"DHOOTTRANS"}
    old = ih.UNIVERSE_ROOT / "lists_2026-12-16" / "ind_nifty500list.csv"
    assert before == m.members("nifty500", "2026-12-04") == {m.canon(s) for s in ih._syms(old)}
    for k, name in ih.SNAPSHOT_FILES.items():
        assert m.members(k, "2026-12-30") == {m.canon(s) for s in ih._syms(ih.QUALITY_ROOT / "2026-12-08" / name)}, k


def test_known_release_dates(m):
    # Feb 2024 review (ind_prs28022024) as amended by ind_prs19032024: IREDA's inclusion revoked, BSE to Midcap 150
    assert "IREDA" not in m.members("nifty500", "2024-06-03")
    assert "IREDA" in m.members("nifty500", "2024-09-30")            # ind_prs23082024
    assert "BSE" in m.members("midcap150", "2024-04-01")
    # Sep 2024 review amended by ind_prs25092024: IDEA's exclusion revoked
    assert "IDEA" in m.members("nifty500", "2024-10-01")
    # interim: ISEC out of Nifty500 Quality 50 on 2025-03-21 (ind_prs17032025)
    assert "ISEC" in m.members("nifty500_quality50", "2025-03-20")
    assert "ISEC" not in m.members("nifty500_quality50", "2025-03-21")
    # Dec 2025 quality review: TCS into Nifty500 Quality 50 from 2025-12-31
    assert "TCS" not in m.members("nifty500_quality50", "2025-12-30")
    assert "TCS" in m.members("nifty500_quality50", "2025-12-31")
    # renames are canonical (today's symbols)
    assert "GMRAIRPORT" in m.members("nifty200", "2024-04-01")


def test_lists_not_used_before_launch(m):
    assert m.members("nifty500_quality50", "2024-12-19") is None
    assert m.members("nifty500_quality50", "2024-12-20") is not None
    assert m.members("smallcap250_quality50", "2023-03-14") is None
    assert m.members("midcap150_quality50", "2022-12-01") is not None


def test_sizes_close_to_index_size(m):
    for k, tl in m.sizes().items():
        for d, n in tl:
            assert abs(n - ih.EXPECTED_SIZE[k]) <= 2, (k, d, n)


def test_ever_members_spans(m):
    ever = m.ever_members("nifty500", "2022-12-16", "2026-12-04")
    assert ever["ISEC"] == [["2022-12-16", "2025-03-21"]] or ever["ISEC"][-1][1] == "2025-03-21"
    assert ever["TCS"] == [["2022-12-16", ""]]
    gone = [s for s in ever if s not in m.today["nifty500"]]
    assert len(gone) > 100 and "HDFC" in gone


def test_backward_rebuild_and_anomaly_detection_synthetic():
    syms = fx.symbols(8)
    cur = {k: set() for k in ih.INDEX_KEYS}
    cur["nifty500"] = set(syms[:6])
    ev = [{"id": "r1", "index": "nifty500", "effective_date": "2025-01-01", "excluded": ["SYN006"], "included": ["SYN000"]},
          {"id": "r2", "index": "nifty500", "effective_date": "2025-06-01", "excluded": ["SYN007"], "included": ["SYN001"]}]
    mm = ih.Membership(fx.membership_doc(ev), cur, "2026-01-01")
    assert mm.members("nifty500", "2024-12-31") == frozenset(syms[2:8])
    assert mm.members("nifty500", "2025-01-01") == frozenset(syms[:1] + syms[2:6] + syms[7:8])
    assert mm.members("nifty500", "2025-06-01") == frozenset(syms[:6])
    assert mm.anomalies == [] and mm.forward_replay()["nifty500"] == frozenset(syms[:6])
    bad = ih.Membership(fx.membership_doc([{"id": "x", "index": "nifty500", "effective_date": "2025-01-01",
                                            "excluded": ["SYN001"], "included": ["SYN009"]}]), cur, "2026-01-01")
    assert bad.anomalies and bad.anomalies[0]["included_but_not_member_after"] == ["SYN009"]
    assert bad.anomalies[0]["excluded_but_still_member_after"] == ["SYN001"]
    with pytest.raises(ValueError):
        ih.Membership(fx.membership_doc(ev), cur, "2025-03-01")


STORE = ROOT / ".data" / "market-data"


@pytest.mark.skipif(not (STORE / "manifest.json").exists(), reason="real market-data checkout not present")
def test_real_store_ranking_agrees_with_live_engine():
    import backtest as bt
    import scoring
    eng = bt.build_engine(STORE, None)
    day = eng.weekly_days[-1]
    st = bt.default_settings(eng.model)
    rows = eng.rows(day, st)
    stocks = [{"symbol": s, "quality": {"score": rows["q"][s]}, "closes": eng.d.closes_upto(s, day),
               "news": {"feed_available": True, "events": []}} for s in rows["feats"]]
    live = scoring.rank_universe(stocks, regime={"state": "RISK_ON"}, weights=scoring.WEIGHT_VARIANTS["default_50q_50m"],
                                 cfg={"quality_source": "nse_quality_lists", "rank_method": "percentile"})
    assert [r["symbol"] for r in live if r["rank"]] == rows["order"]
    assert len(rows["order"]) > 300
    json.dumps(rows["qasof"])


# ---------------------------------------------------------------- 03-4: old lists are never used silently
def test_membership_after_the_next_review_date_is_flagged_stale(m):
    """03-4: before, members() answered for June 2027 with the December 2026 lists and nothing said so."""
    assert m.asof == "2026-12-31" and ih.next_review(m.asof) == "2027-03-31"
    assert ih.stale_flag(m.asof, "2027-03-30") is None
    assert ih.stale_flag(m.asof, "2027-03-31") == ih.stale_flag(m.asof, "2027-06-01") == "MEMBERSHIP_STALE:2026-12-31"
    assert ih.next_review("2026-12-08") == "2026-12-31" and ih.stale_flag("2027-01-04", "2027-02-26") is None
    assert ih.stale_flag("2026-12-08", "2026-12-30") is None
    assert ih.stale_flag("2026-12-08", "2026-12-31") == "MEMBERSHIP_STALE:2026-12-08"
    assert ih.stale_flag(None, "2027-06-01") is None


def test_the_newest_reviewed_folder_is_used_only_when_the_history_explains_it():
    """03-4: a December folder merged without its press release would put its members into the past -> the older folder
    stays in use (and the run is flagged stale); with the release in the history file it is picked by itself."""
    old, new = {"A", "B", "C"}, {"A", "B", "D"}
    ev = {"id": "r1", "index": "nifty500", "effective_date": "2026-12-31", "included": ["D"], "excluded": ["C"]}
    folders = [("2026-12-07", {"nifty500": old}), ("2026-12-16", {"nifty500": old}), ("2027-01-04", {"nifty500": new})]
    assert ih.newest_explained({"events": []}, folders) == 1
    assert ih.newest_explained({"events": [ev]}, folders) == 2
    assert ih.newest_explained({"events": [ev], "renames": {"B": {"to": "B2"}}},
                               folders[:2] + [("2027-01-04", {"nifty500": {"A", "B2", "D"}})]) == 2
    # a quality-only release (December) needs the new quality folder alone; the older Nifty 500 list is no error
    cur = {k: set() for k in ih.INDEX_KEYS}
    cur["nifty200_quality30"] = new
    q = fx.membership_doc([{**ev, "index": "nifty200_quality30"}])
    mm = ih.Membership(q, cur, "2026-12-16", {"nifty500": "2026-12-16", "nifty200_quality30": "2027-01-04"})
    assert mm.members("nifty200_quality30", "2026-12-30") == frozenset(old)
    with pytest.raises(ValueError):
        ih.Membership(q, cur, "2026-12-16")
    assert ih.NIFTY500_TODAY.parent.name == "lists_2026-12-31" and ih.QUALITY_SNAPSHOT.name == "2026-12-31"


def test_price_coverage_counts_missing_bars_inside_the_span():
    """03-7: a hole inside a stock's first-to-last bar is a member-day without a price too; both numbers are shown."""
    class M:
        def members(self, idx, day):
            return frozenset({"A", "B"})
    days = ["2023-12-28", "2023-12-29", "2024-01-01", "2024-01-02"]
    bars = {"A": {"2023-12-28", "2024-01-02"}, "B": {"2024-01-01": {}, "2024-01-02": {}}}
    have = {"A": ("2023-12-28", "2024-01-02"), "B": ("2024-01-01", "2024-01-02")}
    cov = ih.price_coverage(M(), "nifty500", days, have, bars=bars)
    assert cov["member_days_without_prices"] == 2                                  # B before its first bar, as before
    assert cov["without_a_bar"] == {"member_days": 4, "share": 0.5, "share_by_year": {"2023": 0.75, "2024": 0.25}}
    assert "without_a_bar" not in ih.price_coverage(M(), "nifty500", days, have)
