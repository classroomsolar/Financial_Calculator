"""RN-5 (G155, Jay's S12; G071 page, G132): the fund check of the factor index funds - rolling 3- / 5-year returns,
the fall-by-fall comparison with Nifty 50 (fall capture) and the index constituent lists used for overlap (a).
Every series here is SYNTHETIC; the known answers are worked out by hand in each test."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from research import fund_check  # noqa: E402


def _days(start, n, step=1):
    d0 = dt.date.fromisoformat(start)
    return [(d0 + dt.timedelta(days=i * step)).isoformat() for i in range(n)]


# ---- rolling returns ----
def test_rolling_3y_known_answer():
    # fund doubles in a straight line of daily compounding over 4 years (1461 days); the index grows a bit faster
    days = _days("2021-01-01", 1462)
    g_f, g_i = 2.0 ** (1 / 1461), 2.1 ** (1 / 1461)
    fund = {d: 10.0 * g_f ** k for k, d in enumerate(days)}
    idx = {d: 1000.0 * g_i ** k for k, d in enumerate(days)}
    r = fund_check.rolling_returns(fund, 3, idx)
    assert r["status"] == "OK" and r["years"] == 3
    # every window: start = same calendar day 3 years earlier (always present here: daily data)
    first_end = "2024-01-01"
    assert r["first_end"] == first_end and r["last_end"] == days[-1]
    assert r["windows"] == days.index(days[-1]) - days.index(first_end) + 1
    # constant growth: CAGR over n days = g^n ^ (365/n) - 1 = g^365 - 1, the same for every window
    cagr = 100 * (g_f ** 365 - 1)
    assert r["min_pct"] == pytest.approx(round(cagr, 2)) and r["max_pct"] == pytest.approx(round(cagr, 2))
    assert r["median_pct"] == pytest.approx(round(cagr, 2))
    assert r["compared"] == r["windows"] and r["beat_index_share_pct"] == 0.0
    assert r["median_diff_pct"] == pytest.approx(round(cagr - 100 * (g_i ** 365 - 1), 2))
    assert r["index"]["median_pct"] == pytest.approx(round(100 * (g_i ** 365 - 1), 2))
    assert r["index"]["same_windows"] is True


def test_rolling_window_start_gap_and_no_index_pair():
    # weekly data: the start is the newest date on or before the target, at most 7 days before it
    days = _days("2020-01-06", 260, step=7)
    fund = {d: 10.0 + k for k, d in enumerate(days)}
    r = fund_check.rolling_returns(fund, 3, None)
    assert r["status"] == "OK" and r["compared"] == 0 and r["beat_index_share_pct"] is None
    assert r["index"] is None
    # a 30-day hole in the data: the windows whose start would fall in the hole are skipped, never stretched
    holed = {d: v for d, v in fund.items() if not ("2021-03-01" <= d <= "2021-04-10")}
    r2 = fund_check.rolling_returns(holed, 3, None)
    assert r2["windows"] < r["windows"]


def test_young_fund_index_line_only_over_the_funds_own_windows():
    """Lead ruling I1: the index line is worked out ONLY over the fund's own windows (same start and end dates); a fund
    younger than N years has no window, so no index line - never the TRI's history from before the fund existed."""
    days = _days("2024-06-03", 600)
    fund = {d: 10.0 for d in days}
    idx_days = _days("2015-01-01", 4400)
    idx = {d: 1000.0 * (1.0003 ** k) for k, d in enumerate(idx_days)}
    r = fund_check.rolling_returns(fund, 3, idx)
    assert r["status"] == "NEW_FUND_LT_3Y"
    assert r["min_pct"] is None and r["median_pct"] is None and r["max_pct"] is None and r["windows"] == 0
    assert r["index"] is None and r["compared"] == 0 and r["first_start"] is None
    assert "own windows" in r["index_note"]


def test_index_windows_equal_the_fund_windows_with_their_dates():
    # 4 years of fund NAVs inside 10 years of index history: the index line covers exactly the fund's windows
    idx_days = _days("2016-01-01", 3700)
    idx = {d: 1000.0 * (1.0003 ** k) for k, d in enumerate(idx_days)}
    fund = {d: v / 100 for d, v in idx.items() if d >= "2022-01-03"}
    r = fund_check.rolling_returns(fund, 3, idx)
    assert r["status"] == "OK" and r["first_start"] == "2022-01-03"
    i = r["index"]
    assert i["same_windows"] is True and i["windows"] == r["windows"] == r["compared"]
    assert (i["first_start"], i["last_end"]) == (r["first_start"], r["last_end"])
    assert i["first_start"] >= min(fund)                       # never before the fund's first NAV


def test_rolling_no_data():
    r = fund_check.rolling_returns({}, 5, None)
    assert r["status"] == "NO_DATA" and r["median_pct"] is None


# ---- fall capture ----
def test_fall_capture_known_answer():
    # Nifty: 100 -> 120 (peak k=10) -> 96 (-20%, trough k=20) -> back above 120 at k=29 (122.1, recovered) -> 125
    #        then a 5% dip (not a fall) and a new fall of 12.5% still going at the end
    days = _days("2024-01-01", 60)
    nifty, fund, index = {}, {}, {}
    for k, d in enumerate(days):
        if k <= 10:
            n = 100 + 2 * k                      # 100 .. 120
        elif k <= 20:
            n = 120 - 2.4 * (k - 10)             # 120 .. 96
        elif k <= 30:
            n = 96 + 2.9 * (k - 20)              # 96 .. 125
        elif k <= 35:
            n = 125 - 1.25 * (k - 30)            # dip to 118.75 (-5%)
        elif k <= 40:
            n = 118.75 + 2.25 * (k - 35)         # 130 (new peak, k=40)
        else:
            n = 130 - (130 * 0.125) * min(k - 40, 10) / 10   # down to 113.75 (-12.5%), flat after
        nifty[d] = n
        fund[d] = n / 10 * (1.1 if 11 <= k <= 20 and k > 10 else 1.0)   # fund at the trough 10% higher than Nifty/10
        index[d] = n * 2
    r = fund_check.fall_capture(fund, nifty, index, min_fall_pct=10)
    assert r["status"] == "OK" and r["episodes_total"] == 2
    e1, e2 = r["episodes"]
    assert (e1["peak"], e1["trough"], e1["recovered"]) == (days[10], days[20], days[29]) and e1["ongoing"] is False
    assert e1["nifty_fall_pct"] == pytest.approx(-20.0)
    # fund: 12.0 at the peak, 9.6 x 1.1 = 10.56 at the trough -> -12%
    assert e1["fund_fall_pct"] == pytest.approx(-12.0) and e1["capture_pct"] == pytest.approx(60.0)
    assert e1["index_fall_pct"] == pytest.approx(-20.0)
    assert (e2["peak"], e2["trough"], e2["recovered"]) == (days[40], days[50], None) and e2["ongoing"] is True
    assert e2["nifty_fall_pct"] == pytest.approx(-12.5) and e2["capture_pct"] == pytest.approx(100.0)


def test_fall_capture_counts_only_falls_after_the_fund_started_and_no_fall():
    days = _days("2024-01-01", 40)
    nifty = {d: (100 - k if k < 20 else 80 + k - 20) for k, d in enumerate(days)}     # -20% fall (k=20), then up
    fund_late = {d: 10.0 for d in days[25:]}                                         # starts after the fall
    r = fund_check.fall_capture(fund_late, nifty, None)
    assert r["status"] == "NO_FALL" and r["episodes"] == [] and r["since"] == days[25]
    assert fund_check.fall_capture({}, nifty, None)["status"] == "NO_DATA"


def test_fall_capture_missing_fund_nav_near_a_date_is_null_not_guessed():
    days = _days("2024-01-01", 40)
    nifty = {d: (100 if k < 12 else 85) for k, d in enumerate(days)}
    fund = {d: 10.0 for d in days[:3]}                    # nothing within 7 days of the peak (k=11) or trough (k=12)
    fund[days[39]] = 9.0
    r = fund_check.fall_capture(fund, nifty, None)
    e = r["episodes"][0]
    assert e["fund_fall_pct"] is None and e["capture_pct"] is None and e["index_fall_pct"] is None
    assert "no fund NAV" in e["note"]


# ---- index lists for overlap (a) ----
def _snapshot(tmp_path, bad_sha=False):
    snap = tmp_path / "2026-12-08"
    snap.mkdir()
    data = ("Company Name,Industry,Symbol,Series,ISIN Code\nAlpha Ltd.,X,SMPLA,EQ,INE000A01011\n"
            "Beta Ltd.,Y,SMPLB,EQ,INE000B01012\n").encode()
    (snap / "ind_q30.csv").write_bytes(data)
    man = {"snapshot_date": "2026-12-08", "lists": {"nifty200_quality30": {
        "index": "NIFTY200 Quality 30", "file": "ind_q30.csv",
        "source_url": "https://www.niftyindices.com/IndexConstituent/ind_nifty200Quality30_list.csv",
        "sha256": "0" * 64 if bad_sha else hashlib.sha256(data).hexdigest(), "rows": 2}}}
    (snap / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return snap


def test_index_lists_from_the_committed_snapshot(tmp_path):
    snap = _snapshot(tmp_path)
    out = fund_check.index_lists(["NIFTY200 Quality 30", "NIFTY 50"], snap, extra_dirs=[])
    q = out["NIFTY200 Quality 30"]
    assert q["status"] == "OK" and q["asof"] == "2026-12-08" and q["file"] == "2026-12-08/ind_q30.csv"
    assert q["members"] == [{"symbol": "SMPLA", "isin": "INE000A01011"}, {"symbol": "SMPLB", "isin": "INE000B01012"}]
    assert q["weights"] is None and "weight" in q["note"]
    n = out["NIFTY 50"]
    assert n["status"] == "MISSING" and n["members"] == [] and "no committed constituent list" in n["reason"]


def test_index_list_with_a_bad_sha_is_not_used(tmp_path):
    out = fund_check.index_lists(["NIFTY200 Quality 30"], _snapshot(tmp_path, bad_sha=True))
    assert out["NIFTY200 Quality 30"]["status"] == "FAILED" and out["NIFTY200 Quality 30"]["members"] == []
    assert fund_check.index_lists(["NIFTY200 Quality 30"], None)["NIFTY200 Quality 30"]["status"] == "MISSING"


def test_committed_nifty50_and_momentum30_lists_give_the_overlap():
    """MB-1 (G227, G240): the niftyindices lists fetched by benchmarks-probe (run 50247108488) sit in
    engine/config/index_lists/<date>/, sha256-checked, outside the quality half."""
    snap = fund_check.latest_index_lists_dir()
    assert snap is not None and snap.parent.name == "index_lists"
    out = fund_check.index_lists(["NIFTY 50", "NIFTY200 Momentum 30"], None)
    assert out["NIFTY 50"]["status"] == "OK" and len(out["NIFTY 50"]["members"]) == 50
    assert out["NIFTY200 Momentum 30"]["status"] == "OK" and len(out["NIFTY200 Momentum 30"]["members"]) == 30
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    assert man["github_run_id"] and all("niftyindices.com/IndexConstituent/" in v["source_url"]
                                        for v in man["lists"].values())
    q = json.loads((fund_check.Path(fund_check.__file__).resolve().parents[1] / "config" / "quality_lists.json")
                   .read_text(encoding="utf-8"))
    assert not any("momentum" in k.lower() or "nifty50" == k for k in q["lists"])     # never in the quality half


# ---- latest.json mf_review: validator + publish gate (optional display block) ----
import copy  # noqa: E402

import validate_latest_json as vlj  # noqa: E402


def _review_doc():
    ok_roll = {"status": "OK", "years": 3, "windows": 10, "first_start": "2023-01-01", "first_end": "2026-01-01",
               "last_end": "2026-12-18",
               "min_pct": 10.0, "median_pct": 12.0, "max_pct": 15.0, "compared": 10, "beat_index_share_pct": 0.0,
               "median_diff_pct": -0.4, "index": {"same_windows": True, "label": "x", "windows": 10,
                                                  "first_start": "2023-01-01", "last_end": "2026-12-18",
                                                  "min_pct": 10.5, "median_pct": 12.4, "max_pct": 15.5}}
    young = {"status": "NEW_FUND_LT_5Y", "years": 5, "windows": 0, "first_start": None, "first_end": None, "last_end": None,
             "min_pct": None, "median_pct": None, "max_pct": None, "compared": 0, "beat_index_share_pct": None,
             "median_diff_pct": None, "index": None}
    falls = {"status": "OK", "min_fall_pct": 10.0, "since": "2021-03-01", "to": "2026-12-18", "episodes_total": 1,
             "episodes": [{"peak": "2024-09-26", "trough": "2025-03-03", "recovered": None, "ongoing": True,
                           "nifty_fall_pct": -15.0, "fund_fall_pct": -30.0, "index_fall_pct": -29.5,
                           "capture_pct": 200.0, "note": None}]}
    blk = {"schema": "mf-review-1", "status": "OK", "computed_on": "2026-12-19", "stale": False, "reason": None,
           "source": "s", "core_indices": ["NIFTY200 Momentum 30", "NIFTY200 Quality 30"], "core_basis": "D66",
           "rules": {"rolling": "r", "fall_capture": "f", "overlap": "o", "guidance": "g"},
           "funds": {"148703": {"tracks": "NIFTY200 Momentum 30", "computed_on": "2026-12-19", "rolling_3y": ok_roll,
                                "rolling_5y": young, "fall_capture": falls}},
           "index_lists": {"NIFTY200 Momentum 30": {"status": "MISSING", "asof": None, "file": None, "source_url": None,
                                                    "sha256": None, "members": [], "weights": None, "note": "n",
                                                    "reason": "no list"}}}
    navs = [{"scheme_code": "148703", "scheme_name": "UTI Nifty 200 Momentum 30 Index Fund", "nav": 1.0,
             "nav_date": "2026-12-18", "source": "amfi_navall", "tracks": "NIFTY200 Momentum 30"}]
    return {"mf_navs": navs, "mf_review": blk}


def test_validator_accepts_a_good_mf_review_and_no_block():
    assert vlj.check_mf_review(_review_doc()) == []
    assert vlj.check_mf_review({"mf_navs": []}) == []


@pytest.mark.parametrize("break_it, word", [
    (lambda d: d["mf_review"].update(schema="x"), "schema"),
    (lambda d: d["mf_review"]["funds"].update({"999": d["mf_review"]["funds"]["148703"]}), "not a published"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_5y"].update(median_pct=9.0), "no number"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_3y"].update(min_pct=20.0), "min <= median <= max"),
    (lambda d: d["mf_review"]["funds"]["148703"]["fall_capture"]["episodes"][0].update(nifty_fall_pct=-5.0), "fall"),
    (lambda d: d["mf_review"]["funds"]["148703"]["fall_capture"]["episodes"][0].update(recovered="2025-06-01"),
     "ongoing"),
    (lambda d: d["mf_review"]["index_lists"]["NIFTY200 Momentum 30"].update(members=[{"symbol": "X", "isin": ""}]),
     "members"),
    (lambda d: d["mf_review"].update(status="NOT_COMPUTED", reason=None), "NOT_COMPUTED"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_3y"]["index"].update(min_pct=20.0), "index"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_3y"]["index"].update(windows=11), "index"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_3y"]["index"].update(same_windows=False), "index"),
    (lambda d: d["mf_review"]["funds"]["148703"]["rolling_5y"].update(
        index={"same_windows": True, "windows": 1, "min_pct": 1, "median_pct": 1, "max_pct": 1}), "index"),
    (lambda d: d["mf_review"]["funds"]["148703"].update(computed_on="19-12-2026"), "computed_on"),
])
def test_validator_rejects_a_bad_mf_review(break_it, word):
    d = copy.deepcopy(_review_doc())
    break_it(d)
    errs = vlj.check_mf_review(d)
    assert errs and all(e.startswith("FAIL mf_review") for e in errs) and any(word in e for e in errs), errs


def test_publish_gate_drops_a_bad_mf_review_not_the_list():
    import run_daily
    assert run_daily.display_field_of("FAIL mf_review funds 999: not a published mf_navs row") == "mf_review"
    d = _review_doc()
    d["pipeline_status"] = {"sources": {"mf_review": {"status": "ok", "asof": "2026-12-19"}}}
    run_daily._drop_display_field(d, "mf_review", "FAIL mf_review x")
    assert "mf_review" not in d and d["pipeline_status"]["sources"]["mf_review"]["status"] == "failed"


def test_pipeline_publishes_the_block_and_never_stops_on_a_fault(tmp_path, monkeypatch):
    from decision import pipeline
    from sources import mf_tracking
    navs = [{"scheme_code": "152859", "tracks": "NIFTY200 Quality 30"}]
    doc, status, notes = {}, {}, []
    now = dt.datetime(2027, 1, 4, 10, 30)                         # after the newest committed snapshot (G300)
    pipeline._mf_review(doc, navs, None, tmp_path, now, status, notes)
    blk = doc["mf_review"]
    assert blk["status"] == "NOT_COMPUTED" and status["mf_review"]["status"] == "stale"
    q = blk["index_lists"]["NIFTY200 Quality 30"]                 # the committed niftyindices snapshot
    assert q["status"] == "OK" and len(q["members"]) == 30 and q["asof"] >= "2026-12-31"
    assert vlj.check_mf_review({"mf_navs": [{**navs[0], "scheme_name": "x"}], "mf_review": blk}) == []
    pipeline._mf_review(doc2 := {}, [{"scheme_code": "1", "tracks": None}], None, tmp_path, now, status2 := {}, notes)
    assert doc2 == {} and status2 == {}                           # nothing tracked: no block
    monkeypatch.setattr(mf_tracking, "review_block", lambda *a, **k: 1 / 0)
    pipeline._mf_review(doc, navs, None, tmp_path, now, status, notes)
    assert "mf_review" not in doc and status["mf_review"]["status"] == "failed" and notes[-1].startswith("MF_REVIEW_FAILED")


def test_a_fault_in_the_fund_check_keeps_the_tracking_difference(tmp_path, monkeypatch):
    from sources import mf_tracking
    monkeypatch.setattr(mf_tracking, "fund_check_of", lambda *a: 1 / 0)
    days = _days("2025-12-01", 380)
    data = ("date,tri\n" + "".join(f"{d},{1000 + k}\n" for k, d in enumerate(days))).encode()
    (tmp_path / "m.csv").write_bytes(data)
    (tmp_path / "manifest.json").write_text(json.dumps({"files": {"m.csv": {
        "index_name": "NIFTY200 MOMENTUM 30", "kind": "total return index (TRI)",
        "sha256": hashlib.sha256(data).hexdigest()}}}), encoding="utf-8")
    hist = json.dumps({"meta": {"scheme_code": 148703, "scheme_name": "UTI Nifty 200 Momentum 30 Index Fund - Direct Plan - Growth"}, "status": "SUCCESS",
                       "data": [{"date": dt.date.fromisoformat(d).strftime("%d-%m-%Y"), "nav": str(10 + k / 100)}
                                for k, d in enumerate(days)][::-1]})
    w = {"scheme_code": "148703", "label": "x", "tracks": "NIFTY200 Momentum 30",
         "expect": "NIFTY200 Momentum 30 Index Fund", "plan": "Direct Plan", "option": "Growth"}
    f = mf_tracking.compute([w], tmp_path, get=lambda url: hist)["funds"]["148703"]
    assert f["status"] == "OK" and "fund_check" not in f and "ZeroDivisionError" in f["note"]


def test_young_fund_proxy_is_index_tri_less_ter_and_labelled():
    """G231 (MB-1): SYNTHETIC TRI growing 10% a year exactly; TER 0.5% -> each 3-year window about
    (1.10 x 0.995) - 1 a year; without a sourced TER the proxy is MISSING with its reason, never guessed."""
    import datetime as _dt
    start = _dt.date(2018, 1, 1)
    tri = {(start + _dt.timedelta(days=i)).isoformat(): 100 * 1.10 ** (i / 365) for i in range(0, 365 * 5, 7)}
    p = fund_check.proxy_rolling(tri, 3, 0.5, "TEST")
    assert p["status"] == "PROXY" and p["label"].startswith("PROXY") and p["windows"] > 50
    assert p["median_pct"] == pytest.approx(100 * (1.10 * 0.995 - 1), abs=0.05)
    m = fund_check.proxy_rolling(tri, 3, None)
    assert m["status"] == "MISSING" and "no dated, sourced expense ratio" in m["reason"] and m["median_pct"] is None


def test_the_committed_weekly_file_gives_a_block_the_privacy_scan_accepts():
    """21 Dec 2026: ter_source names a GitHub run ('benchmarks-probe run <11 digits>'); the validator read it as an
    account number and the publish gate dropped mf_review from both lists of the day. REAL committed file."""
    import validate_latest_json as vlj
    from sources import mf_tracking
    doc = mf_tracking.load(ENGINE / "config" / "benchmarks" / mf_tracking.FILE)
    navs = [{"scheme_code": c, "tracks": f["tracks"]} for c, f in doc["funds"].items() if f.get("tracks")]
    blk = mf_tracking.review_block(navs, doc, today=dt.date(2026, 12, 21))
    assert blk["status"] == "OK" and blk["funds"]
    text = json.dumps(blk, ensure_ascii=False)
    for name, rx in vlj.PATTERNS.items():
        assert not rx.search(text), name
    assert "benchmarks-probe run ..." in text              # the source is still named, shortened
    assert "benchmarks-probe run ..." not in json.dumps(doc)   # the weekly file itself is not changed
