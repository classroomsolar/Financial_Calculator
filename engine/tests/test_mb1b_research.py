"""MB-1b research follow-ups (G079 rest, G253, G254, G229, G050 rest): offline tests, SYNTHETIC data only."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import benchmarks as bm  # noqa: E402
from sources import amfi_ter, net  # noqa: E402


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.log = routes, []

    def request(self, url, data=None, headers=None, note=""):
        self.log.append({"url": url, "note": note})
        r = self.routes.get(url)
        if r is None:
            raise net.HttpError(f"{url}: HTTP 404")
        return 200, r


# ---------------------------------------------------------------- G079: the 6.11 factor TRIs (probe route)
FACTOR_KEYS = ("nifty100_lowvol30_tri", "nifty_lowvol50_tri", "nifty500_multicap_mq50_tri", "nifty500_momentum50_tri")


def test_factor_tris_are_probe_only_series():
    for k in FACTOR_KEYS:
        assert k in bm.PROBE_ONLY_SERIES and bm.PROBE_ONLY_SERIES[k][1] == "tri"
        assert k not in bm.long_series()                       # a plain long fetch / the weekly refresh never asks
    assert bm.parse_only(",".join(FACTOR_KEYS)) == list(FACTOR_KEYS)


def test_resolve_names_tries_the_aliases_in_order_and_never_guesses():
    mapping = [{"Index_long_name": "Nifty100 Low Vol 30", "Trading_Index_Name": "NIFTY100 LOWVOL30"},
               {"Index_long_name": "Nifty Low Volatility 50", "Trading_Index_Name": "NIFTY LOW VOL 50"}]
    got = bm.resolve_names(mapping, "nifty100_lowvol30_tri", "NIFTY100 LOW VOLATILITY 30")
    assert got["name"] == "NIFTY100 LOWVOL30" and got["indexName"] == "NIFTY100 LOW VOL 30"
    assert bm.resolve_names(mapping, "nifty_lowvol50_tri", "NIFTY LOW VOLATILITY 50")["name"] == "NIFTY LOW VOL 50"
    with pytest.raises(bm.BenchmarkError) as e:            # no spelling matches exactly: refused with every try listed
        bm.resolve_names(mapping, "nifty500_momentum50_tri", "NIFTY500 MOMENTUM 50")
    assert "NIFTY500 MOM 50" in str(e.value)


def test_normalise_accepts_the_names_the_site_map_gave_for_the_request():
    rows = [{"Index Name": "Nifty100 Low Vol 30", "Date": "01 Apr 2005", "TotalReturnsIndex": "1000"}]
    with pytest.raises(bm.BenchmarkError):
        bm.normalise(rows, "tri", "NIFTY100 LOW VOLATILITY 30")
    bars, _ = bm.normalise(rows, "tri", "NIFTY100 LOW VOLATILITY 30", also=["Nifty100 Low Vol 30", None])
    assert bars == [{"date": "2005-04-01", "tri": 1000.0}]
    with pytest.raises(bm.BenchmarkError):                 # still never a row of another index
        bm.normalise([{**rows[0], "Index Name": "Nifty 50"}], "tri", "NIFTY100 LOW VOLATILITY 30",
                     also=["Nifty100 Low Vol 30"])


# ---------------------------------------------------------------- G050: AMFI TER rows (paging, category, latest)
MONTHS = b'[{"MonthYear":"December-2026","MonthNumber":"12-2026"}]'


def _page(rows, meta=None):
    return json.dumps([{"data": {"data": rows, **({"meta": meta} if meta is not None else {})}}]).encode()


def test_amfi_rows_page_past_the_server_cap_and_keep_the_newest_ter_date():
    """As served on 18 Dec 2026 (run 50265735051): pageSize=500 asked, 100 rows served, one row per scheme per date.
    The old reader stopped after page 1 (100 < 500); now it reads on until a shorter page."""
    fill = [{"Scheme_Name": f"Other Fund {i}", "NSDLSchemeCode": f"X{i}", "TER_Date": "2026-12-01"} for i in range(99)]
    uti = {"Scheme_Name": "UTI Nifty200 Momentum 30 Index Fund", "NSDLSchemeCode": "UTI/1", "D_TER": "0.4500"}
    p1 = fill + [{**uti, "TER_Date": "2026-12-01T00:00:00.000Z"}]
    p2 = [{**uti, "TER_Date": "2026-12-15T00:00:00.000Z", "D_TER": "0.4600"},
          {"Scheme_Name": "Kotak Nifty 200 Quality 30 Index Fund", "NSDLSchemeCode": "K/2",
           "TER_Date": "2026-12-03T00:00:00.000Z", "D_TER": "0.3000"}]
    base = amfi_ter.SITE + "/api/populate-te-rdata-revised?MF_ID=All&Month=12-2026&strCat=-1&strType=-1"
    routes = {amfi_ter.SITE + "/api/populate-ter-month?year=2026-2027": MONTHS,
              base + "&page=1&pageSize=500": _page(p1), base + "&page=2&pageSize=500": _page(p2)}
    rep = amfi_ter.ter_rows(FakeHttp(routes), sleep=lambda s: None)
    assert rep["rows_total"] == 102 and rep["complete"] is True
    assert [(r["NSDLSchemeCode"], r["D_TER"]) for r in rep["latest"]] == [("K/2", "0.3000"), ("UTI/1", "0.4600")]


def test_amfi_rows_use_the_index_fund_category_and_the_meta_total():
    cats = b'[{"data":[{"SchemeCat_Id":7,"SchemeCat_Desc":"Other Scheme"}]}]'
    subs = b'[{"data":[{"SchemeCat_Id":41,"SubCat_Desc":"Index Funds"},{"SchemeCat_Id":42,"SubCat_Desc":"ETFs"}]}]'
    rows = [{"Scheme_Name": "SBI Nifty200 Quality 30 Index Fund", "NSDLSchemeCode": "S/1", "TER_Date": "2026-12-01"}]
    base = amfi_ter.SITE + "/api/populate-te-rdata-revised?MF_ID=All&Month=12-2026&strCat=41&strType=-1"
    routes = {amfi_ter.SITE + "/api/populate-ter-month?year=2026-2027": MONTHS,
              amfi_ter.SITE + "/api/populate-sub-category?type=1": cats,
              amfi_ter.SITE + "/api/populate-sub-category?category=Other%20Scheme": subs,
              base + "&page=1&pageSize=500": _page(rows, {"total": 1, "page": 1})}
    rep = amfi_ter.ter_rows(FakeHttp(routes), sleep=lambda s: None)
    assert rep["categories"]["ids"] == ["41"] and rep["combo_used"] == ["41", "-1"]
    assert rep["complete"] is True and rep["latest"] == rows


# ---------------------------------------------------------------- G254: labels and the bootstrap method
def test_bootstrap_wraps_and_takes_the_right_quantile_positions():
    from research import evidence as ev
    assert ev.quantile_positions(2000, 0.90) == (100, 1899)            # was 99 from 99.99999999999997 floored
    assert ev.quantile_positions(20, 0.90) == (1, 18)
    xs = [0.0] * 59 + [1.0]                                             # SYNTHETIC: one spike in the LAST period
    obs = sum(xs) / len(xs) * 12
    w = ev.block_bootstrap_ci(xs, 12, block=6)
    nw = ev.block_bootstrap_ci(xs, 12, block=6, wrap=False)
    assert w["method"].startswith("circular") and nw["method"] == "moving-block bootstrap"
    # the plain draw reaches the last period only through the one last block start; the circular draw as often as
    # any other period, so only its range reaches above the observed mean (seeded, so the same every run)
    assert nw["hi"] <= obs < w["hi"]
    c = ev.block_bootstrap_ci([0.001] * 52, 52)
    assert c["lo"] == pytest.approx(0.052) and c["hi"] == pytest.approx(0.052)


def test_family8_block_names_what_each_count_counts_and_the_note_says_proxy():
    import backtest as bt
    row = {"post_tax_cagr": 0.1, "post_tax_cagr_minus_model": 0.0, "sector_against_buys": 7, "label": "x"}
    fam = {"model_row": {"post_tax_cagr": 0.1}, "table": {"f8_sector_half": dict(row), "f8_sector_skip": dict(row, sector_against_buys=21)}}
    b = bt.family8_block(fam)
    assert b["variants"]["half"]["sector_against_buys_at_half_size"] == 7
    assert b["variants"]["skip"]["sector_against_candidates_skipped"] == 21
    assert "sector_against_buys" not in b["variants"]["skip"] and "PROXY" in b["note"]
    assert "no buy is 'against' then" not in b["note"]


# ---------------------------------------------------------------- G079: regime series, 6.10 table, risk controls
def test_regime_series_change_points_follow_the_backtest_rule():
    import backtest as bt
    from research import backtest_evidence as be
    days = [(dt.date(2023, 1, 2) + dt.timedelta(days=i)).isoformat() for i in range(420)]
    pts = {d: 100.0 + (i if i < 300 else 600 - i) for i, d in enumerate(days)}    # SYNTHETIC: rises, then falls
    ser = bt.regime_series_from_points(pts, days, days[-1])
    assert ser[0] == [days[0], "UNKNOWN"] and ser[1] == [days[200], "RISK_ON"] and ser[-1][1] == "RISK_OFF"
    assert all(a[1] != b[1] for a, b in zip(ser, ser[1:]))             # change points only
    cut = bt.regime_series_from_points({**pts, **{d: 1.0 for d in days[350:]}}, days[:350], days[349])
    assert cut == bt.regime_series_from_points(pts, days[:350], days[349])   # nothing after `end` is read
    curve = [[d, 100.0 + i] for i, d in enumerate(days)]
    full = [[d, lab] for d in days for lab in [next(v for x, v in reversed(ser) if x <= d)]]
    assert be.per_regime(curve, ser, curve) == be.per_regime(curve, full, curve)


def test_rebuilt_regime_series_is_used_only_when_it_matches_the_report(monkeypatch):
    import backtest as bt
    from algo import data as algo_data
    from research import backtest_evidence as be
    days = [(dt.date(2023, 1, 2) + dt.timedelta(days=i)).isoformat() for i in range(420)]
    pts = {d: 100.0 + (i if i < 300 else 600 - i) for i, d in enumerate(days)}
    monkeypatch.setattr(algo_data, "load_benchmark_dir", lambda d: {"PRICE": {"NIFTY 50": {"points": pts}},
                                                                     "manifest_sha256": "ab" * 32})
    win = days[250:]
    ser = bt.regime_series_from_points(pts, win, days[-1])
    on = sum(1 for d in win if next(v for x, v in reversed(ser) if x <= d) == "RISK_ON")
    rd = {"changes_on_check_days": [c for c in ser], "risk_on_share_of_sessions": round(on / len(win), 6),
          "closes": 420, "closes_from_store": 0}
    rep = {"config": {"end": days[-1], "regime_detail": rd}}
    ok = be.rebuild_regime_series(rep, win, "x")
    assert ok["status"] == "ok" and ok["series"] == ser and "matches the report's regime_detail" in ok["source"]
    bad = be.rebuild_regime_series({"config": {"end": days[-1], "regime_detail": {**rd, "closes": 419}}}, win, "x")
    assert bad["status"] == "MISSING" and "disagrees" in bad["reason"]
    store = be.rebuild_regime_series({"config": {"end": days[-1], "regime_detail": {**rd, "closes_from_store": 3}}},
                                     win, "x")
    assert store["status"] == "MISSING" and "store closes" in store["reason"]


def test_backtest_report_carries_the_regime_series(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import backtest as bt
    from test_backtest import make_engine
    eng, info = make_engine(tmp_path, name="regser", n_sessions=420)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    ser, cfg = rep["config"]["regime_series"], rep["config"]
    assert ser and ser[0][0] == cfg["start"] and cfg["regime_series_basis"] == bt.REGIME_SERIES_BASIS
    days = [d for d in eng.cal if cfg["start"] <= d <= cfg["end"]]
    for d in days:                                                      # the label on every window session
        assert next(v for x, v in reversed(ser) if x <= d) == eng.regime(d, "nifty50_ema200")


def _families_report():
    def row(c, dd, fam, label):
        return {"post_tax_cagr": c, "post_tax_cagr_minus_model": round(c - 0.10, 6), "post_tax_max_drawdown": dd,
                "post_tax_sharpe": 0.4, "family": fam, "label": label, "buys": 10}
    on = {"model_row": {"post_tax_cagr": 0.10, "post_tax_max_drawdown": -0.20, "post_tax_sharpe": 0.4, "label": "PIT"},
          "table": {"f3_no_stop": row(0.12, -0.30, 3, "family 3: no fixed stop-loss"),
                    "f2_monthly_15_45": row(0.09, -0.18, 2, "family 2"),
                    "f8_sector_half": row(0.11, -0.2, 8, "family 8 half")},
          "rule": "r", "trials": 3, "not_run": {}}
    off = {"model_row": {"post_tax_cagr": 0.095, "post_tax_max_drawdown": -0.26, "post_tax_sharpe": 0.3}, "table": {}}
    return {"studies": {"verdict_config": {"families": on}, "DIAGNOSTIC_NOT_FOR_VERDICT_regime_off": {"families": off}},
            "variants": {"default_50q_50m": {"metrics": {"buys": 99}}}}


def test_variant_table_and_risk_control_labels_known_answer():
    from research import backtest_evidence as be
    rep = _families_report()
    vt = be.variant_table(rep)
    assert [r["key"] for r in vt["rows"]] == ["model", "f2_monthly_15_45", "f3_no_stop", "s610d_regime_off"]
    assert vt["rows"][0]["buys"] == 99 and vt["rows"][-1]["post_tax_cagr_minus_model"] == pytest.approx(-0.005)
    assert "in-sample" in vt["label"] and vt["family8"].startswith("in its own block")
    rc = be.risk_controls(rep)["controls"]
    assert rc["stop_loss"]["label"] == "risk control, not an edge"          # no stop: +2 points, 10 points deeper fall
    assert rc["stop_loss"]["cagr_points_from_the_control"] == pytest.approx(-2.0)
    assert rc["stop_loss"]["drawdown_points_saved_by_the_control"] == pytest.approx(10.0)
    assert rc["regime_filter"]["label"].startswith("risk control - it also added return")   # off: 9.5% < 10%
    assert be.variant_table({"studies": {}})["status"] == "MISSING"
    assert be.risk_controls({"studies": {}})["status"] == "MISSING"


def test_family8_site_block_reads_old_and_new_count_names():
    from research import backtest_evidence as be
    old = {"research_rn2": {"family8_sector_against": {"status": "ok", "rule": "r", "variants": {
        "ignore": {"post_tax_cagr": 0.1}, "half": {"post_tax_cagr": 0.11, "sector_against_buys": 54},
        "skip": {"post_tax_cagr": 0.09, "sector_against_buys": 221}}}},
        "variants": {"default_50q_50m": {"metrics": {"buys": 205}}}}
    b = be.family8_site(old)
    assert b["variants"]["skip"]["sector_against_candidates_skipped"] == 221
    assert b["variants"]["half"]["sector_against_buys_at_half_size"] == 54
    assert b["variants"]["ignore"]["buys"] == 205 and "in-sample" in b["label"] and "PROXY" in b["note"]
    assert be.family8_site({})["status"] == "MISSING"


def _tri_dir(tmp_path, series):
    files = {}
    for name, idx, pts in series:
        data = ("date,tri\n" + "".join(f"{d},{v:.4f}\n" for d, v in pts)).encode()
        (tmp_path / name).write_bytes(data)
        files[name] = {"index_name": idx, "kind": "total return index (TRI)",
                       "sha256": __import__("hashlib").sha256(data).hexdigest()}
    (tmp_path / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    return tmp_path


def test_factor_tris_beside_the_model_known_answer(tmp_path):
    from research import backtest_evidence as be
    days = [(dt.date(2023, 1, 2) + dt.timedelta(days=i)).isoformat() for i in range(731)]
    up = [(d, 100.0 * 1.1 ** (i / 365.25)) for i, d in enumerate(days)]          # SYNTHETIC: +10% a year
    short = up[400:]
    b = _tri_dir(tmp_path, [("nifty500_momentum50_tri_long.csv", "NIFTY500 MOMENTUM 50", up),
                            ("nifty_lowvol50_tri_long.csv", "NIFTY LOW VOLATILITY 50", short)])
    out = be.factor_tris(b, {"from": days[0], "to": days[-1]})
    rows = {r["index"]: r for r in out["rows"]}
    assert rows["NIFTY500 MOMENTUM 50"]["cagr"] == pytest.approx(0.10, abs=1e-6)
    assert rows["NIFTY500 MOMENTUM 50"]["max_drawdown"] == 0.0
    assert rows["NIFTY LOW VOLATILITY 50"]["status"] == "MISSING" and "does not cover" in rows["NIFTY LOW VOLATILITY 50"]["reason"]
    assert rows["NIFTY100 LOW VOLATILITY 30"]["status"] == "MISSING"            # no file: never invented
    assert out["status"] == "ok" and "no costs, no tax" in out["label"]


def test_committed_manifest_lists_the_611_tris():
    m = json.loads((ENGINE / "config" / "benchmarks" / "manifest.json").read_text(encoding="utf-8"))
    names = {f.get("index_name") for f in m["files"].values()}
    for k in FACTOR_KEYS:
        assert bm.long_name(k) in m["files"] and bm.PROBE_ONLY_SERIES[k][0] in names
        assert m["files"][bm.long_name(k)]["source_url"].startswith("https://www.niftyindices.com/")


def test_reuse_refuses_another_reports_evidence(tmp_path):
    from research import backtest_evidence as be
    rp, ep = tmp_path / "r.json", tmp_path / "e.json"
    rp.write_text(json.dumps({"report_sha256": "a" * 64, "variants": {}}))
    ep.write_text(json.dumps({"report_sha256": "b" * 64}))
    assert be.main(["--report", str(rp), "--reuse-evidence", str(ep), "--out", str(tmp_path)]) == 2


# ---------------------------------------------------------------- G079: scorecard TRI-relative 3 / 6 / 12 months
def _sessions(n):
    out, d = [], dt.date(2025, 1, 1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def test_scorecard_tri_relative_horizons_known_answer_and_minimum_sample():
    from decision import scorecard
    cal = _sessions(200)
    bars = [{"date": d, "open": 100 * 1.001 ** i, "high": 100 * 1.001 ** i, "low": 100 * 1.001 ** i,
             "close": 100 * 1.001 ** i, "traded_value": 100 * 1.001 ** i * 1000, "volume": 1000, "adj_factor": 1.0}
            for i, d in enumerate(cal)]
    idx = [{"date": d, "high": 1000, "low": 1000, "close": 1000} for d in cal]
    tri = {d: 1000.0 * 1.0005 ** i for i, d in enumerate(cal)}               # SYNTHETIC
    calls = [{"id": f"c{k}", "source_id": "S", "edition_date": cal[k], "symbol": f"X{k}", "direction": 1}
             for k in range(3)]
    cfg = {"min_calls_to_show": 20, "cost_pct": 0.22}
    sc = scorecard.build(calls, bars_adj=lambda s: bars, index_bars=idx, calendar=cal, asof=cal[-1], cfg=cfg, tri=tri)
    hz = sc["rows"][0]["tri_relative"]
    assert hz["3m"]["calls"] == 3 and hz["3m"]["mean_excess_vs_tri_pct"] is None
    assert hz["3m"]["note"] == "too few calls (3 of 20)" and hz["12m"]["calls"] == 0
    sc2 = scorecard.build(calls, bars_adj=lambda s: bars, index_bars=idx, calendar=cal, asof=cal[-1],
                          cfg={**cfg, "horizon_min_calls": 3}, tri=tri)
    want = 100 * ((1.001 ** 63 - 1) - (1.0005 ** 63 - 1)) - 0.22             # entry VWAP = that day's close here
    assert sc2["rows"][0]["tri_relative"]["3m"]["mean_excess_vs_tri_pct"] == pytest.approx(want, abs=1e-3)
    assert sc2["rules"]["tri_relative"]["horizons_sessions"] == {"3m": 63, "6m": 126, "12m": 252}
    none = scorecard.build(calls, bars_adj=lambda s: bars, index_bars=idx, calendar=cal, asof=cal[-1], cfg=cfg, tri={})
    assert none["rules"]["tri_relative"]["status"] == "MISSING" and none["rows"][0]["tri_relative"]["3m"]["calls"] == 0


# ---------------------------------------------------------------- G229: the MF review reads the ranker's snapshot
def _qsnap(root, date):
    snap = root / date
    snap.mkdir(parents=True)
    data = b"Company Name,Industry,Symbol,Series,ISIN Code\nA Ltd.,X,SMPLA,EQ,INE000A01011\n"
    (snap / "q.csv").write_bytes(data)
    (snap / "manifest.json").write_text(json.dumps({"snapshot_date": date, "lists": {"q": {
        "index": "NIFTY200 Quality 30", "file": "q.csv", "source_url": "https://www.niftyindices.com/x.csv",
        "sha256": __import__("hashlib").sha256(data).hexdigest()}}}), encoding="utf-8")
    return snap


def test_mf_review_expires_a_stale_quality_snapshot_with_a_reason(tmp_path):
    from sources import mf_tracking
    snap = _qsnap(tmp_path, "2026-12-08")
    navs = [{"scheme_code": "152859", "tracks": "NIFTY200 Quality 30"}, {"scheme_code": "120716", "tracks": "NIFTY 50"}]
    stale = {"status": "QUALITY_LISTS_STALE", "dir": str(snap), "manifest": {"snapshot_date": "2026-12-08"},
             "location": "config", "verified_on": None, "error": "snapshot 2026-12-08 is 7.4 months old (> 7)"}
    blk = mf_tracking.review_block(navs, None, today=dt.date(2027, 7, 20), snapshot=stale)
    q = blk["index_lists"]["NIFTY200 Quality 30"]
    assert q["status"] == "MISSING" and q["members"] == [] and q["reason"].startswith("list out of date")
    assert blk["lists_snapshot"]["status"] == "OUT_OF_DATE" and blk["lists_snapshot"]["asof"] == "2026-12-08"
    n50 = blk["index_lists"]["NIFTY 50"]                    # engine/config/index_lists 2026-12-18: 7.1 months old
    assert n50["status"] == "MISSING" and "months old" in n50["reason"]
    ok = dict(stale, status="ok", error=None)
    fresh = mf_tracking.review_block(navs, None, today=dt.date(2026, 12, 21), snapshot=ok)
    assert fresh["index_lists"]["NIFTY200 Quality 30"]["status"] == "OK"
    assert fresh["lists_snapshot"] == {"status": "OK", "asof": "2026-12-08", "verified_on": None, "location": "config",
                                       "unreviewed": False, "reason": None}


@pytest.mark.parametrize("q_status, today, n50_status", [
    ("ok", dt.date(2027, 7, 20), "MISSING"),                      # verified again, but the NIFTY 50 list is too old
    ("QUALITY_LISTS_STALE", dt.date(2026, 12, 21), "OK"),         # the other way round
])
def test_as29_two_list_folders_of_one_date_each_keep_their_own_rule(tmp_path, q_status, today, n50_status):
    """AS-29: engine/config/index_lists/<D>/ and quality_lists/<D>/ can carry the same date. A NIFTY 50 list of the first
    was judged by the state of the second, because only the folder name <D> was compared."""
    from research import fund_check
    from sources import mf_tracking
    day = fund_check.latest_index_lists_dir().name                # the committed index_lists folder
    snap = _qsnap(tmp_path, day)
    sel = {"status": q_status, "dir": str(snap), "manifest": {"snapshot_date": day}, "location": "config",
           "verified_on": None, "error": None if q_status == "ok" else "SYNTHETIC stale"}
    navs = [{"scheme_code": "152859", "tracks": "NIFTY200 Quality 30"}, {"scheme_code": "120716", "tracks": "NIFTY 50"}]
    lists = mf_tracking.review_block(navs, None, today=today, snapshot=sel)["index_lists"]
    assert lists["NIFTY 50"]["file"].startswith(day + "/") and lists["NIFTY200 Quality 30"]["file"].startswith(day + "/")
    assert lists["NIFTY200 Quality 30"]["status"] == ("OK" if q_status == "ok" else "MISSING")
    assert lists["NIFTY 50"]["status"] == n50_status and bool(lists["NIFTY 50"]["members"]) == (n50_status == "OK")


def test_mf_review_selects_the_snapshot_like_the_ranker(tmp_path):
    """No snapshot given: quality_lists.select_snapshot over the folder snap_dir sits in (the newest VALID one)."""
    import quality_lists
    from sources import mf_tracking
    snap = _qsnap(tmp_path, "2026-12-08")
    got = mf_tracking.lists_snapshot(dt.date(2026, 12, 21), snap_dir=snap)
    want = quality_lists.select_snapshot(today=dt.date(2026, 12, 21), config_root=tmp_path)
    assert got["status"] == ("OK" if want["status"] == "ok" else "MISSING") and got["dir"] == want["dir"]


# ---------------------------------------------------------------- G050 rest + G231: sourced TERs and the PROXY line
def test_costs_tax_scheme_ters_are_sourced_and_the_shadow_uses_one_of_them():
    c = json.loads((ENGINE / "config" / "costs_tax.json").read_text(encoding="utf-8"))
    sh = c["index_fund_tax_shadow"]
    watch = [l.split(",")[0] for l in (ENGINE / "config" / "mf_watchlist.csv").read_text().splitlines()[1:]]
    assert set(sh["scheme_ter"]) - {"_about"} == set(watch)
    for code, e in sh["scheme_ter"].items():
        if code == "_about":
            continue
        if e["status"] == "VERIFIED":
            assert 0 < e["value"] < 2.5 and e["effective_from"] <= e["checked_on"], code
            own_page = code in ("148703", "152859")                         # G050: the two UTI funds are not in AMFI's list
            assert ("https://www.utimf.com/mutual-funds/" if own_page else "amfiindia.com") in e["source"], code
        else:
            assert e["value"] is None                                   # not read: missing, never guessed
    for idx, f in sh["funds"].items():
        er = f["expense_ratio_pct"]
        if er["value"] is not None:
            code = er["shadow_fund"].split("scheme code ")[1].rstrip(")")
            assert er["value"] == sh["scheme_ter"][code]["value"] and er["status"] == "VERIFIED"
        el = f["exit_load_pct"]                                         # G267: from the scheme's SID, or missing
        assert el["value"] is None or (el["status"] == "VERIFIED" and el["source_text"]
                                       and "Scheme Information Document" in el["source"])


def test_young_fund_gets_the_proxy_line_only_with_a_sourced_ter():
    from sources import mf_tracking
    days = [(dt.date(2019, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(2600)]
    idx = {d: 1000.0 * 1.0004 ** i for i, d in enumerate(days)}
    rows = [{"date": d, "nav": 10.0} for d in days[-500:]]                    # SYNTHETIC: a fund under 2 years old
    with_ter = mf_tracking.fund_check_of(rows, "NIFTY200 Momentum 30", {"NIFTY200 MOMENTUM 30": idx},
                                         ter=(0.5, "TEST"))
    p3 = with_ter["rolling_3y"]["proxy"]
    assert with_ter["rolling_3y"]["status"] == "NEW_FUND_LT_3Y" and p3["status"] == "PROXY" and p3["ter_pct"] == 0.5
    assert with_ter["rolling_5y"]["proxy"]["status"] == "PROXY"
    no_ter = mf_tracking.fund_check_of(rows, "NIFTY200 Momentum 30", {"NIFTY200 MOMENTUM 30": idx})
    assert no_ter["rolling_3y"]["proxy"]["status"] == "MISSING"
    on = dt.date(2026, 12, 30)                                               # before the check date of the charges (P8-1)
    v, src = mf_tracking.scheme_ter("151781", today=on)
    assert v is not None and "amfiindia.com" in src
    v, src = mf_tracking.scheme_ter("148703", today=on)                                # UTI Momentum 30: the fund house's own page
    assert v is not None and "utimf.com" in src
    assert mf_tracking.scheme_ter("000000")[0] is None                       # an unknown fund: missing, never guessed


def test_g229_live_run_passes_the_store_to_the_mf_review(monkeypatch, tmp_path):
    """G229 live wiring (lead review): the run's mf_review uses the ranker's snapshot choice - the market-data store
    copy (store_dir/quality_lists) is handed to review_block, not only the committed folder."""
    import datetime as _dt
    from decision import pipeline
    seen = {}

    def fake(navs, doc, **kw):
        seen.update(kw)
        raise RuntimeError("stop here")
    monkeypatch.setattr(pipeline.mf_tracking, "review_block", fake)
    status, notes = {}, []
    pipeline._mf_review({}, [{"tracks": "NIFTY 50"}], None, tmp_path, _dt.datetime(2026, 12, 21, 18, 0),
                        status, notes, tmp_path / "store")
    assert seen["store_root"] == tmp_path / "store" / pipeline.quality_lists.STORE_SUBDIR
    assert status["mf_review"]["status"] == "failed"
