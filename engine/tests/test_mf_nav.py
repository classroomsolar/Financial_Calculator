"""Offline tests for sources/mf_nav.py on AMFI/MFapi responses recorded 7 Dec 2026."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.mf_nav import (AMFI_URLS, MFAPI_BASE, NavError, fetch_navs, mfapi_history,  # noqa: E402
                            parse_mfapi, parse_navall)

REC = Path(__file__).resolve().parent / "fixtures" / "recorded_2026_12_07"
AMFI = (REC / "amfi_navall_head.txt").read_text(encoding="utf-8")
LATEST = (REC / "mfapi_latest_120716.json").read_text(encoding="utf-8")
HIST = (REC / "mfapi_history_120716.json").read_text(encoding="utf-8")


class ParseTests(unittest.TestCase):
    def test_real_amfi_rows(self):
        rows = parse_navall(AMFI)
        r = rows["135762"]
        self.assertEqual(r["scheme_name"], "Axis Children's Fund")
        self.assertEqual((r["plan"], r["option"]), ("Direct Plan", "Growth Option"))
        self.assertEqual(r["nav"], 31.6725)
        self.assertEqual(r["nav_date"], "2026-12-04")
        self.assertEqual(r["amc"], "Axis Mutual Fund")
        self.assertIn("Children", r["category"])
        self.assertEqual(rows["141545"]["nav"], 284.9553)          # ETF row with empty plan/option

    def test_na_nav_is_missing_not_zero(self):
        text = AMFI + "\n999999;INF000000000;-;Test Fund;Direct Plan;Growth;N.A.;04-Dec-2026\n"
        self.assertIsNone(parse_navall(text)["999999"]["nav"])

    def test_old_six_column_layout(self):
        text = ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date\n"
                "Some AMC\n100001;INF1;-;Old Layout Fund;12.5;03-Dec-2026\n")
        r = parse_navall(text)["100001"]
        self.assertEqual((r["nav"], r["nav_date"], r["plan"]), (12.5, "2026-12-03", None))

    def test_garbage_rejected(self):
        with self.assertRaises(NavError):
            parse_navall("<html>Access Denied</html>")

    def test_real_mfapi_latest_and_history(self):
        rows, meta = parse_mfapi(LATEST, "120716")
        self.assertEqual(rows[0], {"date": "2026-12-04", "nav": 181.0474})
        self.assertEqual(meta["scheme_name"], "UTI Nifty 50 Index Fund - Direct Plan - Growth")
        hist = mfapi_history("120716", get=lambda url: HIST)
        self.assertEqual([h["date"] for h in hist][:2], ["2026-12-04", "2026-12-03"])

    def test_mfapi_wrong_scheme_rejected(self):
        with self.assertRaises(NavError):
            parse_mfapi(LATEST, "999999")


class FetchTests(unittest.TestCase):
    def test_amfi_primary(self):
        rows, st = fetch_navs(["135762"], get=lambda url: AMFI)
        self.assertEqual(rows[0]["source"], "amfi_navall")
        self.assertEqual(st["amfi_nav"]["status"], "ok")

    def test_mfapi_fallback_when_amfi_down(self):
        def get(url):
            if url in AMFI_URLS:
                raise OSError("blocked")
            if url == f"{MFAPI_BASE}120716/latest":
                return LATEST
            raise AssertionError(url)
        rows, st = fetch_navs(["120716"], get=get)
        self.assertEqual((rows[0]["nav"], rows[0]["source"]), (181.0474, "mfapi"))
        self.assertEqual(st["amfi_nav"]["status"], "failed")
        self.assertEqual(st["mfapi"]["status"], "ok")

    def test_code_found_nowhere_is_reported(self):
        def get(url):
            if url in AMFI_URLS:
                return AMFI
            raise OSError("404")
        rows, st = fetch_navs(["135762", "555555"], get=get)
        self.assertEqual([r["scheme_code"] for r in rows], ["135762"])
        self.assertIn("555555", st["nav_missing"]["error"])


if __name__ == "__main__":
    unittest.main()


# ---------------- SW-1 (G071 NAV list, G123 name guard, G071 tracking difference) ----------------
import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402

import pytest  # noqa: E402

from sources import mf_nav, mf_tracking  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
WATCHLIST = REPO / "engine" / "config" / "mf_watchlist.csv"
HEADER = ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;"
          "Net Asset Value;Date")
# scheme codes read in AMFI NAVAll (Gaps_list 18.5, 12 Dec 2026; re-read 16 Dec 2026, NAV date 15-Dec-2026)
MOMENTUM_30 = {"148703", "150591", "152931", "152430", "150452", "151781", "149800", "153662"}
QUALITY_30 = {"152859", "153114", "153546", "153660", "153555"}


def _navall(*rows):
    """A NAVAll text in the recorded 8-column layout. Names / plans / options as AMFI printed them on 16 Dec 2026;
    the NAV figures are SYNTHETIC (test only)."""
    return "\n".join([HEADER, "", "Open Ended Schemes(Index Funds - Equity Funds)", "", "Some Mutual Fund", ""]
                     + [f"{c};INF000000000;-;{n};{p};{o};{v};15-Dec-2026" for c, n, p, o, v in rows]) + "\n"


def _w(code, tracks, expect, plan="Direct Plan", option="Growth"):
    return {"scheme_code": code, "label": "x", "tracks": tracks, "expect": expect, "plan": plan, "option": option}


def test_watchlist_has_factor_funds():
    rows = mf_nav.load_watchlist(WATCHLIST)
    codes = [r["scheme_code"] for r in rows]
    assert len(codes) == len(set(codes))
    by = {}
    for r in rows:
        by.setdefault(r["tracks"], set()).add(r["scheme_code"])
    assert by["NIFTY200 Momentum 30"] == MOMENTUM_30 and by["NIFTY200 Quality 30"] == QUALITY_30
    assert by["NIFTY 50"] == {"120716"}
    for r in rows:
        assert r["plan"] == "Direct Plan" and r["option"] == "Growth", r
        assert mf_nav.norm(r["tracks"]) in mf_nav.norm(r["expect"]), r          # the phrase names the index
        assert r["expect"].lower().endswith("index fund"), r


def test_load_watchlist_refuses_duplicates_and_missing_columns(tmp_path):
    p = tmp_path / "w.csv"
    p.write_text("scheme_code,label,tracks,expect,plan,option\n1,a,X,X Index Fund,Direct Plan,Growth\n"
                 "1,b,X,X Index Fund,Direct Plan,Growth\n", encoding="utf-8")
    with pytest.raises(ValueError):
        mf_nav.load_watchlist(p)
    p.write_text("scheme_code,label\n1,a\n", encoding="utf-8")
    rows = mf_nav.load_watchlist(p)                       # the old two-column file: no guard, no tracks
    assert rows == [{"scheme_code": "1", "label": "a", "tracks": None, "expect": None, "plan": None, "option": None}]


def test_name_mismatch_is_missing():
    """G123: a code whose NAVAll name lacks the expected index phrase is NOT published (never another fund's NAV);
    pipeline_status says NAME_MISMATCH. MFapi is not asked: the code itself is wrong, not the source."""
    text = _navall(("148703", "UTI Nifty 50 Index Fund", "Direct Plan", "Growth", "10.0"))

    def get(url):
        if url in AMFI_URLS:
            return text
        raise AssertionError(f"MFapi must not be asked for a name mismatch: {url}")
    rows, st = fetch_navs([_w("148703", "NIFTY200 Momentum 30", "NIFTY200 Momentum 30 Index Fund")], get=get)
    assert rows == []
    assert st["nav_mismatch"]["status"] == "failed"
    assert "148703" in st["nav_mismatch"]["error"] and "NAME_MISMATCH" in st["nav_mismatch"]["error"]
    assert "UTI Nifty 50 Index Fund" in st["nav_mismatch"]["error"]
    assert "nav_missing" not in st


@pytest.mark.parametrize("name,plan,option,expect,ok", [
    ("UTI Nifty 200 Momentum 30 Index Fund", "Direct Plan", "Growth", "NIFTY200 Momentum 30 Index Fund", True),
    ("BANDHAN NIFTY200 MOMENTUM 30 INDEX FUND", "Direct Plan", "Growth", "NIFTY200 Momentum 30 Index Fund", True),
    ("HDFC NIFTY200 Momentum 30 Index Fund", "Direct Plan", "Growth Option", "NIFTY200 Momentum 30 Index Fund", True),
    ("KOTAK NIFTY 200 QUALITY 30 INDEX FUND", "Direct Plan", "GROWTH", "NIFTY200 Quality 30 Index Fund", True),
    # same words, a different product: a 75:25 momentum + G-Sec fund (excluded on purpose, Gaps 18.1 G071)
    ("Mirae Asset Nifty200 Momentum 30 Plus 8-13yr G-Sec 75:25 Index Fund", "Direct Plan", "Growth",
     "NIFTY200 Momentum 30 Index Fund", False),
    ("Motilal Oswal BSE Midcap 150 Momentum 30 Index Fund", "Direct Plan", "Growth",
     "NIFTY200 Momentum 30 Index Fund", False),
    ("HDFC Nifty100 Quality 30 Index Fund", "Direct Plan", "Growth Option", "NIFTY200 Quality 30 Index Fund", False),
    ("ICICI Prudential Nifty 200 Momentum 30 Index Fund", "Regular Plan", "Growth",
     "NIFTY200 Momentum 30 Index Fund", False),
    ("KOTAK NIFTY 200 QUALITY 30 INDEX FUND", "Direct Plan", "IDCW - PAYOUT AND REINVESTMENT",
     "NIFTY200 Quality 30 Index Fund", False),
    ("UTI Nifty 500 Index Fund", "Direct Plan", "Growth", "Nifty 50 Index Fund", False),
])
def test_name_guard_on_names_as_amfi_prints_them(name, plan, option, expect, ok):
    w = _w("1", "X", expect)
    got, why = mf_nav.name_check({"scheme_name": name, "plan": plan, "option": option}, w)
    assert got is ok, why


def test_mfapi_fallback_is_name_checked_too():
    def get(url):
        if url in AMFI_URLS:
            raise OSError("blocked")
        return json.dumps({"meta": {"scheme_code": 152859, "scheme_name": "UTI Nifty 200 Quality 30 Index Fund - "
                                    "Direct Plan - Growth"}, "data": [{"date": "15-12-2026", "nav": "8.9"}],
                           "status": "SUCCESS"})
    ok_rows, _ = fetch_navs([_w("152859", "NIFTY200 Quality 30", "NIFTY200 Quality 30 Index Fund")], get=get)
    assert [r["scheme_code"] for r in ok_rows] == ["152859"] and ok_rows[0]["source"] == "mfapi"
    bad, st = fetch_navs([_w("152859", "NIFTY200 Momentum 30", "NIFTY200 Momentum 30 Index Fund")], get=get)
    assert bad == [] and "NAME_MISMATCH" in st["nav_mismatch"]["error"]


def test_published_row_carries_tracks():
    text = _navall(("152859", "UTI Nifty 200 Quality 30 Index Fund", "Direct Plan", "Growth", "8.9814"))
    rows, st = fetch_navs([_w("152859", "NIFTY200 Quality 30", "NIFTY200 Quality 30 Index Fund")],
                          get=lambda url: text)
    assert rows == [{"scheme_code": "152859", "scheme_name": "UTI Nifty 200 Quality 30 Index Fund - Direct Plan - "
                     "Growth", "nav": 8.9814, "nav_date": "2026-12-15", "source": "amfi_navall",
                     "tracks": "NIFTY200 Quality 30"}]
    assert "nav_mismatch" not in st


# ---- tracking difference (weekly, benchmarks_weekly.yml; cached in engine/config/benchmarks/mf_tracking.json) ----
def _bench(tmp_path, rows, index_name="NIFTY200 MOMENTUM 30", name="nifty200_momentum30_tri.csv", bad_sha=False):
    data = ("date,tri\n" + "".join(f"{d},{v}\n" for d, v in rows)).encode()
    (tmp_path / name).write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    man = {"files": {name: {"index_name": index_name, "kind": "total return index (TRI)",
                            "sha256": ("0" * 64 if bad_sha else sha)}}, "review_by": "2027-01-15"}
    (tmp_path / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return tmp_path


def _days(start, n):
    d0 = dt.date.fromisoformat(start)
    return [(d0 + dt.timedelta(days=i)).isoformat() for i in range(n)]


def test_tracking_diff_known_answer(tmp_path):
    days = _days("2025-12-01", 380)                       # 2025-12-01 .. 2026-12-15
    tri = [(d, 1000.0 * (1 + 0.10 * i / 379)) for i, d in enumerate(days)]
    b = _bench(tmp_path, tri)
    series, info = mf_tracking.tri_series(b, "NIFTY200 Momentum 30")
    assert info["status"] == "ok" and series[days[-1]] == pytest.approx(1100.0)
    navs = [{"date": d, "nav": 10.0 * (1 + 0.09 * i / 379)} for i, d in enumerate(days)][::-1]   # newest first
    r = mf_tracking.tracking_diff(navs, series)
    to, frm = days[-1], (dt.date.fromisoformat(days[-1]) - dt.timedelta(days=365)).isoformat()
    i_from = days.index(frm)
    fund = 100 * ((1 + 0.09) / (1 + 0.09 * i_from / 379) - 1)
    idx = 100 * ((1 + 0.10) / (1 + 0.10 * i_from / 379) - 1)
    assert r["status"] == "OK" and r["to"] == to and r["from"] == frm
    assert r["fund_return_pct"] == pytest.approx(round(fund, 2)) and r["tri_return_pct"] == pytest.approx(round(idx, 2))
    assert r["pct"] == pytest.approx(round(fund - idx, 2)) and r["pct"] < 0


def test_new_fund_under_a_year_shows_no_number(tmp_path):
    days = _days("2025-12-01", 380)
    series, _ = mf_tracking.tri_series(_bench(tmp_path, [(d, 1000.0) for d in days]), "NIFTY200 Momentum 30")
    navs = [{"date": d, "nav": 10.0} for d in days[-200:]][::-1]
    r = mf_tracking.tracking_diff(navs, series)
    assert r["status"] == "NEW_FUND_LT_1Y" and r["pct"] is None


def test_tri_file_that_does_not_match_its_manifest_is_not_used(tmp_path):
    days = _days("2025-12-01", 380)
    b = _bench(tmp_path, [(d, 1000.0) for d in days], bad_sha=True)
    series, info = mf_tracking.tri_series(b, "NIFTY200 Momentum 30")
    assert series is None and info["status"] == "failed" and "sha256" in info["error"]
    series, info = mf_tracking.tri_series(b, "NIFTY200 Quality 30")
    assert series is None and info["status"] == "missing"


def test_compute_and_attach(tmp_path):
    days = _days("2025-12-01", 380)
    b = _bench(tmp_path, [(d, 1000.0 * (1 + 0.10 * i / 379)) for i, d in enumerate(days)])
    hist = {"meta": {"scheme_code": 148703, "scheme_name": "UTI Nifty 200 Momentum 30 Index Fund - Direct Plan - "
                     "Growth"}, "status": "SUCCESS",
            "data": [{"date": dt.date.fromisoformat(d).strftime("%d-%m-%Y"), "nav": f"{10.0 * (1 + 0.09 * i / 379):.4f}"}
                     for i, d in enumerate(days)][::-1]}
    watch = [_w("148703", "NIFTY200 Momentum 30", "NIFTY200 Momentum 30 Index Fund"), _w("120716", "NIFTY 50",
             "Nifty 50 Index Fund"), {"scheme_code": "9", "label": "no tracks", "tracks": None, "expect": None,
                                      "plan": None, "option": None}]
    calls = []

    def get(url):
        calls.append(url)
        if url.endswith("/148703"):
            return json.dumps(hist)
        raise OSError("down")
    now = dt.datetime(2026, 12, 19, 11, 30, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
    doc = mf_tracking.compute(watch, b, get=get, now=now)
    assert calls == [f"{MFAPI_BASE}148703", f"{MFAPI_BASE}120716"]               # one history call per tracked fund
    f = doc["funds"]["148703"]
    assert f["status"] == "OK" and f["pct"] < 0 and f["computed_on"] == "2026-12-19"
    assert doc["funds"]["120716"]["status"] in ("FETCH_FAILED", "NO_TRI") and doc["funds"]["120716"]["pct"] is None
    # a fetch that fails next week keeps last week's number, says so, and never invents one
    later = mf_tracking.compute(watch, b, get=lambda url: (_ for _ in ()).throw(OSError("down")), previous=doc,
                                now=now + dt.timedelta(days=7))
    assert later["funds"]["148703"]["pct"] == f["pct"] and "kept from 2026-12-19" in later["funds"]["148703"]["note"]
    navs = [{"scheme_code": "148703", "scheme_name": "x", "nav": 1.0, "nav_date": "2026-12-18", "source": "amfi_navall",
             "tracks": "NIFTY200 Momentum 30"},
            {"scheme_code": "777", "scheme_name": "y", "nav": 1.0, "nav_date": "2026-12-18", "source": "amfi_navall"}]
    mf_tracking.attach(navs, doc, today=dt.date(2026, 12, 21))
    t = navs[0]["tracking_diff_1y"]
    assert t["status"] == "OK" and t["pct"] == f["pct"] and t["stale"] is False and t["computed_on"] == "2026-12-19"
    assert "tracking_diff_1y" not in navs[1]                                        # no tracks: nothing to compare
    mf_tracking.attach(navs, doc, today=dt.date(2027, 1, 20))
    assert navs[0]["tracking_diff_1y"]["stale"] is True
    mf_tracking.attach(navs, None, today=dt.date(2026, 12, 21))
    assert navs[0]["tracking_diff_1y"] == {"status": "NOT_COMPUTED", "pct": None,
                                           "reason": "no weekly tracking file yet (benchmarks-weekly)"}


def test_weekly_workflow_computes_tracking_after_the_guard_and_never_fails_on_it():
    wf = (REPO / ".github" / "workflows" / "benchmarks_weekly.yml").read_text(encoding="utf-8")
    commit = wf.split("\n  commit:\n")[1]
    guard, track, final = (commit.index("- name: Append-only guard"), commit.index("- name: MF tracking difference"),
                           commit.index("- name: Commit engine/config/benchmarks/ to main"))
    assert guard < track < final
    step = commit[track:final]
    assert ("python engine/sources/mf_tracking.py --watchlist engine/config/mf_watchlist.csv --benchmarks "
            "engine/config/benchmarks --out engine/config/benchmarks/mf_tracking.json") in step
    assert "::warning::" in step and "exit 1" not in step


# ---- RN-5 (G155 S12, G071 page, G132): the fund check rides the same weekly MFapi call; latest.json mf_review ----
def _hist_doc(code, name, days, level):
    return json.dumps({"meta": {"scheme_code": int(code), "scheme_name": name}, "status": "SUCCESS",
                       "data": [{"date": dt.date.fromisoformat(d).strftime("%d-%m-%Y"), "nav": f"{level(i):.4f}"}
                                for i, d in enumerate(days)][::-1]})


def _bench2(tmp_path, days):
    """Two TRI files (Momentum 30 + Nifty 50), SYNTHETIC levels."""
    files = {}
    for name, idx, lv in (("nifty200_momentum30_tri.csv", "NIFTY200 MOMENTUM 30", lambda i: 1000.0 * 1.0004 ** i),
                          ("nifty50_tri.csv", "NIFTY 50", lambda i: 1000.0 * (0.85 if 200 <= i < 260 else 1.0) * 1.0003 ** i)):
        data = ("date,tri\n" + "".join(f"{d},{lv(i):.4f}\n" for i, d in enumerate(days))).encode()
        (tmp_path / name).write_bytes(data)
        files[name] = {"index_name": idx, "kind": "total return index (TRI)", "sha256": hashlib.sha256(data).hexdigest()}
    (tmp_path / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    return tmp_path


def test_compute_adds_the_fund_check_without_a_second_fetch(tmp_path):
    days = [(dt.date(2021, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(1500)]
    b = _bench2(tmp_path, days)
    calls = []

    def get(url):
        calls.append(url)
        return _hist_doc("148703", "UTI Nifty 200 Momentum 30 Index Fund - Direct Plan - Growth", days,
                         lambda i: 10.0 * 1.00039 ** i)
    now = dt.datetime(2026, 12, 19, 11, 30, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
    doc = mf_tracking.compute([_w("148703", "NIFTY200 Momentum 30", "NIFTY200 Momentum 30 Index Fund")], b,
                              get=get, now=now)
    assert calls == [f"{MFAPI_BASE}148703"]                                      # still one call per fund
    fc = doc["funds"]["148703"]["fund_check"]
    assert fc["rolling_3y"]["status"] == "OK" and fc["rolling_3y"]["compared"] == fc["rolling_3y"]["windows"]
    assert fc["rolling_3y"]["beat_index_share_pct"] == 0.0                       # 0.039%/day < 0.04%/day every window
    assert fc["rolling_5y"]["status"] == "NEW_FUND_LT_5Y" and fc["rolling_5y"]["median_pct"] is None
    assert fc["fall_capture"]["status"] == "OK" and fc["fall_capture"]["episodes"][0]["nifty_fall_pct"] < -10
    assert fc["fall_capture"]["episodes"][0]["fund_fall_pct"] > 0                 # the fund kept rising: no fall
    assert doc["funds"]["148703"]["status"] == "OK"                              # the tracking difference is unchanged


def test_review_block_for_latest_json(tmp_path):
    snap = tmp_path / "2026-12-08"
    snap.mkdir()
    data = b"Company Name,Industry,Symbol,Series,ISIN Code\nA Ltd.,X,SMPLA,EQ,INE000A01011\n"
    (snap / "q.csv").write_bytes(data)
    (snap / "manifest.json").write_text(json.dumps({"snapshot_date": "2026-12-08", "lists": {"q": {
        "index": "NIFTY200 Quality 30", "file": "q.csv", "source_url": "https://www.niftyindices.com/x.csv",
        "sha256": hashlib.sha256(data).hexdigest()}}}), encoding="utf-8")
    fc = {"rolling_3y": {"status": "NO_DATA"}, "rolling_5y": {"status": "NO_DATA"}, "fall_capture": {"status": "NO_DATA"}}
    tdoc = {"schema": mf_tracking.SCHEMA, "computed_at_ist": "2026-12-19T11:30:00+05:30",
            "funds": {"152859": {"tracks": "NIFTY200 Quality 30", "computed_on": "2026-12-19", "status": "OK",
                                 "fund_check": fc},
                      "999": {"tracks": "NIFTY 50", "computed_on": "2026-12-19", "status": "OK", "fund_check": fc}}}
    # G229 (MB-1b): the lists come from the ranker's snapshot (quality_lists.select_snapshot); given here directly
    ok = {"status": "ok", "dir": str(snap), "manifest": {"snapshot_date": "2026-12-08"}, "location": "config",
          "verified_on": None}
    navs = [{"scheme_code": "152859", "tracks": "NIFTY200 Quality 30"}, {"scheme_code": "120716", "tracks": "NIFTY 50"},
            {"scheme_code": "5", "tracks": None}]
    blk = mf_tracking.review_block(navs, tdoc, today=dt.date(2026, 12, 21), snapshot=ok)
    assert blk["schema"] == "mf-review-1" and blk["status"] == "OK" and blk["stale"] is False
    assert blk["core_indices"] == ["NIFTY200 Momentum 30", "NIFTY200 Quality 30"]
    assert set(blk["funds"]) == {"152859"}                     # only published rows; 999 is not in mf_navs
    assert blk["funds"]["152859"]["rolling_3y"] == {"status": "NO_DATA"}
    assert blk["index_lists"]["NIFTY200 Quality 30"]["status"] == "OK"
    n50 = blk["index_lists"]["NIFTY 50"]              # MB-1 (G227): the committed engine/config/index_lists list
    assert n50["status"] == "OK" and len(n50["members"]) == 50
    assert set(blk["rules"]) == {"rolling", "fall_capture", "overlap", "guidance"}
    assert mf_tracking.review_block(navs, tdoc, today=dt.date(2027, 1, 20), snapshot=ok)["stale"] is True
    none = mf_tracking.review_block(navs, None, today=dt.date(2026, 12, 21), snapshot=ok)
    assert none["status"] == "NOT_COMPUTED" and none["funds"] == {} and "benchmarks-weekly" in none["reason"]
    assert none["index_lists"]["NIFTY200 Quality 30"]["status"] == "OK"      # the lists do not need the weekly file
