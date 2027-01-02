"""Quality from NSE Indices quality lists (Jay's decision 8 Dec 2026) and the scorer's lists mode.

Offline. Unit tests use SYNTHETIC lists in tmp dirs; the integration tests read the committed
snapshot engine/config/quality_lists/2026-12-08 (exact bytes fetched by GitHub run 47993552449).
"""
import csv
import datetime as dt
import json
import math
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import quality_lists as ql  # noqa: E402
import scoring  # noqa: E402
from universe import constituents  # noqa: E402

CFG = ql.load_config()
SNAP = ENGINE / "config" / "quality_lists" / "2026-12-08"
TODAY = dt.date(2026, 12, 8)
NON_ZERO = 108                 # committed snapshot 2026-12-08, 450 eligible symbols
HEAD = "Company Name,Industry,Symbol,Series,ISIN Code\n"


def _csv(symbols):
    lines = [f"SYNTHETIC {s} Ltd.,Capital Goods,{s},EQ,INE{i:09d}" for i, s in enumerate(symbols, start=1)]
    return (HEAD + "\n".join(lines) + "\n").encode()


def _small_config(n=4):
    """SYNTHETIC copy of the real config with small expected row counts."""
    cfg = json.loads(json.dumps(CFG))
    for spec in cfg["lists"].values():
        spec["expected_rows"] = None
    return cfg


SYN = {  # SYNTHETIC memberships
    "nifty500_quality50": ["AAA", "BBB", "DDD"],
    "nifty200_quality30": ["AAA"],
    "midcap150_quality50": ["BBB"],
    "smallcap250_quality50": ["FFF"],
    "nifty200": ["AAA", "CCC", "BBB"],
    "midcap150": ["BBB", "DDD"],
    "smallcap250": ["EEE", "FFF"],
}


def _fake_request(cfg, memberships):
    by_url = {spec["url"]: _csv(memberships[k]) for k, spec in cfg["lists"].items()}

    def request(url):
        return 200, by_url[url]
    return request


def _snapshot(tmp_path, cfg, memberships=SYN, date="2026-12-08"):
    src = tmp_path / "dl"
    log = ql.fetch_all(src, cfg, request=_fake_request(cfg, memberships),
                       now=dt.datetime(2026, 12, 8, 10, 0, tzinfo=ql.IST))
    assert all(e["status"] == "ok" for e in log["lists"].values())
    return ql.make_snapshot(src, date, "SYNTHETIC test", run_id="0", config=cfg, root=tmp_path / "snaps")


# ---------------------------------------------------------------- module
def test_score_rule_applicable_lists_and_fraction(tmp_path):
    cfg = _small_config()
    d = _snapshot(tmp_path, cfg)
    snap = ql.load_snapshot(d, cfg, TODAY)
    assert snap["status"] == "ok"
    sc = ql.score(["AAA", "BBB", "CCC", "DDD", "EEE"], snap, cfg)
    assert sc["AAA"]["applicable"] == ["nifty500_quality50", "nifty200_quality30"]
    assert sc["AAA"]["score"] == 1.0
    # BBB: in Nifty 200 and Midcap 150 -> 3 applicable lists; member of N500Q50 + Midcap150Q50
    assert len(sc["BBB"]["applicable"]) == 3 and sc["BBB"]["score"] == pytest.approx(2 / 3, abs=1e-6)
    assert sc["CCC"]["score"] == 0.0 and sc["CCC"]["members"] == []          # applicable but member of none
    assert sc["DDD"]["score"] == 0.5                                         # midcap: N500Q50 yes, M150Q50 no
    assert sc["EEE"]["applicable"] == ["nifty500_quality50", "smallcap250_quality50"] and sc["EEE"]["score"] == 0
    assert sc["AAA"]["effective_from"] == "2026-12-08" and sc["AAA"]["asof"] == "2026-12-08"


def test_score_source_names_the_snapshot_repo_relative_never_a_runner_path(tmp_path):
    """OH-4 A / G082 (1): latest.json published '/home/runner/work/...' in quality_source on every row (897 times).
    The snapshot folder is shown relative to the repo; a folder outside the repo shows only its own name."""
    sc = ql.score(["AAA"], ql.load_snapshot(SNAP, None, TODAY))
    assert sc["AAA"]["source"].endswith("(engine/config/quality_lists/2026-12-08)")
    assert str(ENGINE.parent) not in sc["AAA"]["source"]
    cfg = _small_config()
    d = _snapshot(tmp_path, cfg)                                   # a snapshot under pytest's temp folder (outside the repo)
    src = ql.score(["AAA"], ql.load_snapshot(d, cfg, TODAY), cfg)["AAA"]["source"]
    assert str(tmp_path) not in src and "/tmp" not in src and src.endswith("(2026-12-08)")


def test_member_outside_current_parent_is_counted_non_member_is_not(tmp_path):
    cfg = _small_config()
    syn = {**SYN, "midcap150_quality50": ["BBB", "GGG"]}        # GGG: member, but not in Midcap 150 (SYNTHETIC)
    d = _snapshot(tmp_path, cfg, syn)
    sc = ql.score(["GGG", "HHH"], ql.load_snapshot(d, cfg, TODAY), cfg)
    # member outside the current parent -> list applies and counts
    assert sc["GGG"]["applicable"] == ["nifty500_quality50", "midcap150_quality50"]
    assert sc["GGG"]["members"] == ["midcap150_quality50"] and sc["GGG"]["score"] == 0.5
    # non-member outside every parent -> only the all-stock list applies
    assert sc["HHH"]["applicable"] == ["nifty500_quality50"] and sc["HHH"]["score"] == 0.0


def test_stale_snapshot_gives_no_score(tmp_path):
    cfg = _small_config()
    d = _snapshot(tmp_path, cfg, date="2026-05-01")
    snap = ql.load_snapshot(d, cfg, TODAY)
    assert snap["status"] == "QUALITY_LISTS_STALE" and "months old" in snap["error"]
    sc = ql.score(["AAA"], snap, cfg)
    assert sc["AAA"]["score"] is None and sc["AAA"]["status"] == "QUALITY_LISTS_STALE"
    # just inside 7 months is still fine
    assert ql.load_snapshot(d, cfg, dt.date(2026, 11, 30))["status"] == "ok"


def test_missing_or_tampered_snapshot_gives_no_score(tmp_path):
    cfg = _small_config()
    assert ql.load_snapshot(None, cfg, TODAY)["status"] == "QUALITY_LISTS_MISSING"
    d = _snapshot(tmp_path, cfg)
    f = d / ql.file_name(cfg["lists"]["nifty200"])
    f.write_bytes(f.read_bytes() + b"SYNTHETIC X Ltd.,Capital Goods,XXX,EQ,INE999999999\n")
    snap = ql.load_snapshot(d, cfg, TODAY)
    assert snap["status"] == "QUALITY_LISTS_MISSING" and "sha256 differs" in snap["error"]
    assert ql.score(["AAA"], snap, cfg)["AAA"]["score"] is None


def test_snapshot_refused_when_a_list_fails_or_is_missing(tmp_path):
    cfg = json.loads(json.dumps(CFG))                           # real expected counts: 3 rows is not 50
    src = tmp_path / "dl"
    log = ql.fetch_all(src, cfg, request=_fake_request(cfg, SYN), now=ql.dt.datetime(2026, 12, 18, 10, 0, tzinfo=ql.IST))
    assert log["lists"]["nifty500_quality50"]["status"] == "failed"
    with pytest.raises(ValueError, match="snapshot refused"):
        ql.make_snapshot(src, "2026-12-08", "SYNTHETIC", config=cfg, root=tmp_path / "s")


def test_html_reply_is_refused():
    syms, problems = ql.check_list(b"<!DOCTYPE html><html>blocked</html>", CFG["lists"]["nifty200"])
    assert syms == set() and problems and "HTML" in problems[0]


def test_config_urls_are_niftyindices_constituent_files():
    for key, spec in CFG["lists"].items():
        assert spec["url"].startswith("https://www.niftyindices.com/IndexConstituent/"), key
        assert spec["page_url"].startswith("https://www.niftyindices.com/indices/equity/"), key
        assert spec["role"] in ("quality", "parent")
        if spec["role"] == "quality":
            assert spec["applies"] == "all" or spec["applies"].split(":", 1)[1] in CFG["lists"]


# ---------------------------------------------------------------- committed snapshot (real, public)
def test_committed_snapshot_is_valid_and_matches_its_manifest():
    man = json.loads((SNAP / "manifest.json").read_text(encoding="utf-8"))
    assert man["github_run_id"] == "47993552449" and man["effective_from"] == "2026-12-08"
    assert "look-ahead" in man["effective_from_basis"]
    flog = json.loads((SNAP / "fetch_log.json").read_text(encoding="utf-8"))
    for key, ent in man["lists"].items():
        data = (SNAP / ent["file"]).read_bytes()
        assert constituents.sha256(data) == ent["sha256"] == flog["lists"][key]["sha256"]
        assert ent["rows"] == CFG["lists"][key]["expected_rows"]
    assert ql.load_snapshot(SNAP, today=TODAY)["status"] == "ok"
    assert ql.load_snapshot(SNAP, today=dt.date(2027, 7, 20))["status"] == "QUALITY_LISTS_STALE"


def test_the_newest_committed_snapshot_is_the_december_review():
    """G300: the lists of NSE's review of 31 Dec 2026, the exact bytes of market-data run 52973370377."""
    new = max(d for d in (ENGINE / "config" / "quality_lists").glob("????-??-??"))
    man = json.loads((new / "manifest.json").read_text(encoding="utf-8"))
    assert new.name == man["effective_from"] == "2026-12-31" and man["github_run_id"] == "52973370377"
    for key, ent in man["lists"].items():
        assert constituents.sha256((new / ent["file"]).read_bytes()) == ent["sha256"], key
        assert ent["rows"] == CFG["lists"][key]["expected_rows"], key
    res = ql.select_snapshot(CFG, dt.date(2027, 1, 1))
    assert (res["status"], Path(res["dir"]), res["unreviewed"]) == ("ok", new, False)
    uni = [r["symbol"] for r in csv.DictReader(open(ENGINE / "config/universe/nifty500.csv", encoding="utf-8"))]
    assert ql.members_without_row(uni, res) == []


def test_committed_snapshot_coverage_of_the_eligible_universe():
    # the Nifty 500 of the same days as the snapshot and the screen (G300: nifty500.csv moves on with every review)
    uni = [r["symbol"] for r in constituents.parse((ENGINE / "config/universe/lists_2026-12-07/ind_nifty500list.csv").read_bytes())]
    keep = {r["symbol"] for r in csv.DictReader(open(ENGINE / "config/universe/liquidity_2026-12-04.csv",
                                                     encoding="utf-8")) if r["status"] == "KEEP"}
    sc = ql.score_universe(uni, today=TODAY, snap_dir=SNAP)
    cov = ql.coverage(sc, keep)
    assert cov["symbols"] == 450 and cov["scored"] == 450 and cov["non_zero"] == NON_ZERO
    for e in sc.values():
        assert 2 <= len(e["applicable"]) <= 4 and e["applicable"][0] == "nifty500_quality50"
    # members of a quality list whose current parent list does not hold them keep their credit
    for sym, lst in [("KPITTECH", "nifty200_quality30"), ("TATAELXSI", "nifty200_quality30"),
                     ("BSE", "midcap150_quality50"), ("HONAUT", "midcap150_quality50"),
                     ("POLYCAB", "midcap150_quality50"), ("POWERINDIA", "midcap150_quality50")]:
        assert lst in sc[sym]["applicable"] and lst in sc[sym]["members"], (sym, lst)


# ---------------------------------------------------------------- scorer, lists mode
def _closes(drift, n=300, wiggle=0.004):
    out, p = [], 100.0
    for i in range(n):
        p *= math.exp(drift + wiggle * math.sin(i * 1.7))
        out.append(round(p, 4))
    return out


LISTS = {"quality_source": "nse_quality_lists", "min_peer_group": 5, "financials_model": True}


def _stock(sym, q, drift=0.001, fin=False, status="ok", events=None, fundamentals=None):
    return {"symbol": sym, "is_financial": fin, "closes": _closes(drift),
            "quality": {"score": q, "status": status, "members": [], "applicable": ["nifty500_quality50"],
                        "source": "SYNTHETIC", "asof": "2026-12-08"},
            "fundamentals": fundamentals or {},
            "news": {"feed_available": True, "events": events or []}}


def test_lists_mode_needs_no_fundamentals_or_pledge_and_scores_lenders_alike():
    stocks = [_stock("Q1", 1.0), _stock("Q0", 0.0), _stock("BANK1", 1.0, fin=True), _stock("NBFC0", 0.0, fin=True)]
    rows = {r["symbol"]: r for r in scoring.rank_universe(stocks, regime={"state": "RISK_ON"}, cfg=LISTS)}
    assert all(r["rank"] is not None for r in rows.values())              # no 80%/pledge gate, no peer-size gate
    assert "promoter_pledge_pct" not in sum((r["missing"] for r in rows.values()), [])
    assert rows["BANK1"]["components"]["peer_group"] == "all"
    assert rows["Q1"]["rank"] < rows["Q0"]["rank"] and rows["BANK1"]["rank"] < rows["NBFC0"]["rank"]
    assert rows["Q1"]["components"]["quality_z"] == pytest.approx(1.0)       # z across the universe
    assert rows["Q0"]["components"]["quality_z"] == pytest.approx(-1.0)


def test_lists_mode_quality_z_matches_momentum_treatment():
    stocks = [_stock(f"S{i}", q, drift=0.001) for i, q in enumerate([0, 0, 0.5, 1.0, 1 / 3])]
    rows = {r["symbol"]: r for r in scoring.rank_universe(stocks, cfg=LISTS)}
    expect = scoring._zscores({f"S{i}": q for i, q in enumerate([0, 0, 0.5, 1.0, 1 / 3])}, 3.0)
    for s, z in expect.items():
        assert rows[s]["components"]["quality_z"] == pytest.approx(round(z, 4))


@pytest.mark.parametrize("status,reason", [("QUALITY_LISTS_STALE", "QUALITY_LISTS_STALE"),
                                           ("QUALITY_LISTS_MISSING", "QUALITY_LISTS_MISSING"),
                                           (None, "QUALITY_LISTS_MISSING")])
def test_lists_mode_missing_score_is_insufficient_data(status, reason):
    s = _stock("X", None, status=status)
    r = scoring.rank_universe([s, _stock("Y", 1.0)], cfg=LISTS)
    x = next(r_ for r_ in r if r_["symbol"] == "X")
    assert x["decision"] == "INSUFFICIENT_DATA" and x["rank"] is None
    assert x["reasons"] == ["COMPLETENESS_GATE", reason] and "quality_score" in x["missing"]


def test_lists_mode_out_of_range_score_is_refused():
    r = scoring.rank_universe([_stock("X", 1.5), _stock("Y", 1.0)], cfg=LISTS)
    assert next(x for x in r if x["symbol"] == "X")["decision"] == "INSUFFICIENT_DATA"


def test_lists_mode_keeps_price_ema_news_regime_gates():
    short = _stock("SHORT", 1.0)
    short["closes"] = short["closes"][:200]                              # < 253 sessions
    falling = _stock("FALL", 1.0, drift=-0.002)                           # below own 200-EMA
    flagged = _stock("FLAG", 1.0, events=[{"type": "pledge_increase"}])   # pledge now arrives as a red flag
    good = _stock("GOOD", 1.0)
    rows = {r["symbol"]: r for r in scoring.rank_universe([short, falling, flagged, good],
                                                          regime={"state": "RISK_ON"}, cfg=LISTS)}
    assert rows["SHORT"]["decision"] == "INSUFFICIENT_DATA" and "price_history_sessions" in rows["SHORT"]["missing"]
    assert rows["FALL"]["decision"] != "BUY" and "BELOW_OWN_EMA200" in rows["FALL"]["reasons"]
    assert rows["FLAG"]["decision"] == "HOLD" and "NEWS_VETO_REVIEW_REQUIRED" in rows["FLAG"]["reasons"]
    assert "ADVERSE_EVENT:pledge_increase" in rows["FLAG"]["flags"]
    assert rows["GOOD"]["decision"] == "BUY"
    off = {r["symbol"]: r for r in scoring.rank_universe([good], regime={"state": "RISK_OFF"}, cfg=LISTS)}
    assert off["GOOD"]["decision"] == "HOLD" and "REGIME_NO_NEW_BUYS" in off["GOOD"]["reasons"]


def test_lists_mode_supplied_pledge_number_still_avoids():
    r = scoring.rank_universe([_stock("P", 1.0, fundamentals={"promoter_pledge_pct": 12.0}), _stock("Y", 1.0)],
                              cfg=LISTS)
    p = next(x for x in r if x["symbol"] == "P")
    assert p["decision"] == "AVOID" and p["reasons"] == ["PLEDGE_GATE"]


def test_unknown_quality_source_is_an_error():
    with pytest.raises(ValueError):
        scoring.rank_universe([_stock("A", 1.0)], cfg={"quality_source": "screener"})


def test_model_json_selects_lists_mode_and_library_default_stays_legacy():
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    assert model["quality_source"] in ("nse_quality_lists", "own_score")             # the switch of point 6
    assert scoring.DEFAULTS["quality_source"] == "fundamentals"
