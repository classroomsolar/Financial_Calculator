"""W3.3 benchmarks (niftyindices.com): offline tests with the first rows of real replies recorded by GitHub
run 48223779689 on 9 Dec 2026 (fixtures/benchmarks_2026_12_09/replies.json). Other rows are SYNTHETIC test
values (labelled) and are never quoted as index levels."""
import csv
import datetime as dt
import gzip
import json
import re
from pathlib import Path

import pytest

import benchmarks as bm

FIX = json.loads((Path(__file__).parent / "fixtures" / "benchmarks_2026_12_09" / "replies.json").read_text(encoding="utf-8"))
COMMITTED = Path(bm.__file__).resolve().parent / "config" / "benchmarks"


def body(obj):
    return json.dumps(obj).encode()


def test_discovery_picks_only_the_two_data_methods_named_in_the_site_script():
    m = bm.find_methods(FIX["script_strings"], "IISLComponet.js")
    assert bm.pick(m, "tri") == ["https://www.niftyindices.com/BackPage/getTotalReturnIndexString"]
    assert bm.pick(m, "price") == ["https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString"]
    assert bm.MAPPING_RE.findall(FIX["script_strings"]) == ["https://liveindexsa.niftyindices.com/assets/json/IndexMapping.json"]


def test_scripts_kept_on_the_site_only_and_jquery_skipped():
    html = ('<script src="/assets/js/jquery-3.7.1.min.js"></script><script src="https://liveindexsa.niftyindices.com/a.js">'
            '</script><script src="https://cdn.example.invalid/x.js"></script>')
    assert bm.find_scripts(html) == ["https://liveindexsa.niftyindices.com/a.js"]


def test_request_body_matches_the_site_script():
    b = json.loads(bm.cinfo_body("NIFTY200 MOMENTUM 30", dt.date(2021, 12, 1), dt.date(2021, 12, 31), "NIFTY200 MOMENTUM 30"))
    assert b == {"cinfo": "{'name':'NIFTY200 MOMENTUM 30','startDate':'01-Dec-2021','endDate':'31-Dec-2021',"
                          "'indexName':'NIFTY200 MOMENTUM 30'}"}


def test_name_mapping_like_the_site():
    mp = [{"Index_long_name": "Nifty200 Momentum 30", "Trading_Index_Name": "NIFTY200 MOMENTUM 30"},
          {"Index_long_name": "Nifty 50", "Trading_Index_Name": "Nifty 50"}]
    assert bm.map_name(mp, "NIFTY 50")["name"] == "NIFTY 50"
    assert bm.map_name(mp, "nifty200momentum30")["name"] == "NIFTY200 MOMENTUM 30"
    with pytest.raises(bm.BenchmarkError):
        bm.map_name(mp, "NIFTY200 QUALITY 30")


def test_year_chunks_cover_the_range_without_gaps():
    ch = bm.year_chunks("2021-12-01", "2026-12-09")
    assert ch[0] == (dt.date(2021, 12, 1), dt.date(2021, 12, 31)) and ch[-1][1] == dt.date(2026, 12, 9)
    assert all(b + dt.timedelta(days=1) == c for (_, b), (c, _) in zip(ch, ch[1:]))


def test_recorded_tri_reply_parses():
    rows = bm.reply_rows(body(FIX["nifty50_tri_reply"]))
    bars, mapping = bm.normalise(rows, "tri", "NIFTY 50")
    assert bars == [{"date": "2021-12-30", "tri": 24693.25}, {"date": "2021-12-31", "tri": 24908.71}]
    assert mapping["tri"] == "TotalReturnsIndex" and mapping["date"] == "Date"


def test_recorded_price_reply_parses_and_checks_index_name():
    bars, mapping = bm.normalise(bm.reply_rows(body(FIX["nifty50_price_reply"])), "price", "NIFTY 50")
    assert bars[0] == {"date": "2024-12-31", "open": 23560.6, "high": 23689.85, "low": 23460.45, "close": 23644.8}
    assert mapping["close"] == "CLOSE" and mapping["date"] == "HistoricalDate"
    with pytest.raises(bm.BenchmarkError):                       # a reply for another index is refused
        bm.normalise(bm.reply_rows(body(FIX["momentum_tri_reply"])), "tri", "NIFTY200 QUALITY 30")


def test_aspnet_d_wrapper_and_html_are_handled():
    wrapped = body({"d": json.dumps(FIX["nifty50_tri_reply"])})
    assert len(bm.reply_rows(wrapped)) == 2
    assert bm.reply_rows(body({"d": ""})) == []
    with pytest.raises(bm.BenchmarkError):
        bm.reply_rows(b"<html>blocked</html>")


class FakeHttp(bm.Http):
    """SYNTHETIC replies per (url, start) for fetch_series; records requests like Http."""

    def __init__(self, replies):
        super().__init__(sleep=lambda s: None)
        self.replies = replies

    def request(self, url, data=None, headers=None, note=""):
        cinfo = json.loads(data)["cinfo"] if data else ""
        start = cinfo.split("'startDate':'")[1][:11] if cinfo else ""
        self.log.append({"url": url, "note": note, "body": cinfo})
        return 200, body(self.replies.get((url, start), []))


def synth_tri(dates, name="Nifty 50"):
    return [{"Index Name": name, "Date": dt.date.fromisoformat(d).strftime("%d %b %Y"), "TotalReturnsIndex": f"{1000 + i}.5"}
            for i, d in enumerate(dates)]


def test_fetch_series_joins_yearly_chunks_and_records_each_request():
    u = "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
    rep = {(u, "01-Dec-2021"): synth_tri(["2021-12-01", "2021-12-31"]),
           (u, "01-Jan-2022"): synth_tri(["2022-01-03", "2022-12-30"]),
           (u, "01-Jan-2023"): synth_tri(["2023-01-02"])}
    http = FakeHttp(rep)
    r = bm.fetch_series(http, [u], "nifty50_tri", "2023-06-30", sleep=lambda s: None,
                        names={"name": "NIFTY 50", "indexName": "NIFTY 50"})
    assert [b["date"] for b in r["bars"]] == ["2021-12-01", "2021-12-31", "2022-01-03", "2022-12-30", "2023-01-02"]
    assert [c["from"] for c in r["chunks"]] == ["2021-12-01", "2022-01-01", "2023-01-01"]
    assert all(c["reply_sha256"] and c["http"] == 200 for c in r["chunks"])
    assert "'endDate':'30-Jun-2023'" in http.log[-1]["body"]


def test_fetch_series_without_discovered_method_fails_loudly():
    with pytest.raises(bm.BenchmarkError, match="discovery found no tri method"):
        bm.fetch_series(FakeHttp({}), [], "nifty50_tri", "2022-01-31", sleep=lambda s: None)


# B0b, gap G143 (GitHub run 49025905432, 13 Dec 2026): cmd_fetch loops over SERIES + OPTIONAL_SERIES, but
# fetch_series looked the key up in SERIES only -> KeyError for the optional key killed the whole fetch
def test_fetch_series_accepts_optional_series_key():
    u = "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
    name = bm.OPTIONAL_SERIES["nifty_alpha_lowvol30_tri"][0]
    http = FakeHttp({(u, "01-Dec-2021"): synth_tri(["2021-12-01", "2021-12-31"], name=name)})
    r = bm.fetch_series(http, [u], "nifty_alpha_lowvol30_tri", "2022-01-31", sleep=lambda s: None)
    assert [b["date"] for b in r["bars"]] == ["2021-12-01", "2021-12-31"]
    assert r["url"] == u


class NamedFakeHttp(FakeHttp):
    """SYNTHETIC replies per (index 'name' in the request, start) - one method URL serves several indices."""

    def request(self, url, data=None, headers=None, note=""):
        cinfo = json.loads(data)["cinfo"] if data else ""
        name = cinfo.split("'name':'")[1].split("'")[0] if cinfo else ""
        start = cinfo.split("'startDate':'")[1][:11] if cinfo else ""
        self.log.append({"url": url, "note": note, "body": cinfo})
        return 200, body(self.replies.get((name, start), []))


def test_cmd_fetch_optional_series_failure_keeps_required_files(tmp_path):
    ut = "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
    up = "https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString"
    rep = {}
    for key, (name, kind, start) in bm.SERIES.items():
        s = dt.date.fromisoformat(start).strftime("%d-%b-%Y")
        if kind == "tri":
            rep[(name.upper(), s)] = synth_tri([start, "2021-12-31"], name=name)
        else:
            rep[(name.upper(), s)] = [{"INDEX_NAME": name, "HistoricalDate": "01 Jan 2021", "OPEN": "100", "HIGH": "102",
                                       "LOW": "99", "CLOSE": "101"}]
    # the optional series answers with no rows at all -> BenchmarkError "every chunk empty" (never a crash)
    disc = {"picked": {"tri": [ut], "price": [up]}, "mapping_urls": []}
    out = tmp_path / "bench"
    man = bm.cmd_fetch(out, disc, "2022-01-31", http=NamedFakeHttp(rep), sleep=lambda s: None)
    assert set(man["files"]) == {f"{k}.csv" for k in bm.SERIES}
    for k in bm.SERIES:
        assert (out / f"{k}.csv").exists(), k
    assert set(man["failures"]) == {"nifty_alpha_lowvol30_tri"}
    assert man["failures"]["nifty_alpha_lowvol30_tri"].endswith("(optional series: not required)")
    assert (out / "manifest.json").exists()


def test_check_series_rules():
    good = [{"date": "2023-11-10", "close": 100.0}, {"date": "2023-11-12", "close": 101.0}, {"date": "2023-11-13", "close": 100.5}]
    p, wk = bm.check_series(good, "close", "2023-11-10")
    assert p == [] and wk == ["2023-11-12"]                    # a weekend special session with its own value is kept
    copy = [{"date": "2023-11-10", "close": 100.0}, {"date": "2023-11-11", "close": 100.0}]
    assert any("repeats the previous row" in x for x in bm.check_series(copy, "close", "2023-11-10")[0])
    dup = [{"date": "2023-11-10", "close": 1.0}, {"date": "2023-11-10", "close": 1.0}]
    assert any("duplicate" in x for x in bm.check_series(dup, "close", "2023-11-10")[0])
    jump = [{"date": "2023-11-09", "close": 100.0}, {"date": "2023-11-10", "close": 130.0}]
    assert any("20%" in x for x in bm.check_series(jump, "close", "2023-11-09")[0])
    late = [{"date": "2023-12-01", "close": 1.0}]
    assert any("more than a week" in x for x in bm.check_series(late, "close", "2023-11-01")[0])


def test_tri_vs_price_and_mcp_checks():
    price = [{"date": "2024-10-07", "close": 100.0}, {"date": "2024-10-08", "close": 101.0}]
    assert bm.check_tri_vs_price([{"date": "2024-10-07", "tri": 140.0}, {"date": "2024-10-08", "tri": 141.5}], price)["ok"]
    assert not bm.check_tri_vs_price([{"date": "2024-10-07", "tri": 99.0}], price)["ok"]          # TRI below price
    assert not bm.check_tri_vs_price([{"date": "2024-10-07", "tri": 140.0}, {"date": "2024-10-08", "tri": 139.0}], price)["ok"]
    mcp = [{"date": "2024-10-07", "close": 100.0}, {"date": "2024-10-08", "close": 101.02}]
    r = bm.check_vs_mcp(price, mcp)
    assert not r["ok"] and r["mismatch_count"] == 1                                              # 0.0198% > 0.01%
    assert bm.check_vs_mcp(price, [{"date": "2024-10-07", "close": 100.005}])["ok"]              # 0.005% <= 0.01%


@pytest.mark.skipif(not (COMMITTED / "manifest.json").exists(), reason="benchmarks not committed yet")
def test_committed_files_match_their_manifest_and_pass_checks():
    man = json.loads((COMMITTED / "manifest.json").read_text(encoding="utf-8"))
    assert not man.get("failures"), man.get("failures")
    # MB-4b: the 5-year set is exact; any other file is a long-history file merged by `merge-long`
    five = {n for n in man["files"] if not n.endswith(bm.LONG_SUFFIX + ".csv")}
    assert five == {f"{k}.csv" for k in bm.SERIES}
    for n in set(man["files"]) - five:
        # MB-1: a probe-only series (PROBE_ONLY_SERIES, e.g. the MQVLv 50 TRI) merged by a `--only` long fetch counts
        assert n in {bm.long_name(k) for k in bm.long_series(list(bm.all_series()))} and man["files"][n]["history"] == "long", n
        assert n in man["long_history"]["files"], n
    for name, e in man["files"].items():
        data = (COMMITTED / name).read_bytes()
        assert bm.sha256(data) == e["sha256"], name
        rows = list(csv.DictReader(data.decode().splitlines()))
        assert len(rows) == e["rows"] and rows[0]["date"] == e["first_date"] and rows[-1]["date"] == e["last_date"]
        assert e["source_url"].startswith("https://www.niftyindices.com/BackPage/")
    res = bm.validate_dir(COMMITTED)
    assert res["ok"], json.dumps(res)[:800]
    assert man["validation"]["nifty50_price_vs_nse_mcp"]["ok"] and man["validation"]["nifty50_price_vs_nse_mcp"]["mismatch_count"] == 0


def test_read_gz_csv_roundtrip(tmp_path):
    p = tmp_path / "x.csv.gz"
    with gzip.open(p, "wt", encoding="utf-8") as fh:
        fh.write("date,open,high,low,close,volume,turnover_cr\n2024-10-07,1,2,0.5,1.5,,\n")
    assert bm.read_gz_csv(p) == [{"date": "2024-10-07", "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
                                  "volume": None, "turnover_cr": None}]


@pytest.mark.skipif(not (COMMITTED / "manifest.json").exists(), reason="benchmarks not committed yet")
def test_manifest_sha_matches():
    """G051 (MB-4, lock-in): every file in engine/config/benchmarks/ (the long-history TRI files too, when they
    come) is listed in manifest.json with its niftyindices source URL, its retrieval date and a sha256 equal to the
    file's bytes; every listed file exists. A file dropped in without its manifest row fails here."""
    man = json.loads((COMMITTED / "manifest.json").read_text(encoding="utf-8"))
    on_disk = {p.name for p in COMMITTED.iterdir() if p.suffix == ".csv"}
    assert on_disk == set(man["files"]), (on_disk ^ set(man["files"]))
    assert man["source"].startswith("niftyindices.com")
    for name, e in man["files"].items():
        assert bm.sha256((COMMITTED / name).read_bytes()) == e["sha256"], name
        assert e["source_url"].startswith("https://www.niftyindices.com/"), name
        assert dt.datetime.fromisoformat(e["retrieved_at_ist"]).utcoffset() == dt.timedelta(hours=5, minutes=30), name
        assert e["first_date"] <= e["last_date"] and e["rows"] > 0, name


# ---------------------------------------------------------------- MB-4b (G051 files): opt-in long-history TRI fetch
# Replies below are SYNTHETIC test values (labelled), shaped like the recorded replies above; never index levels.
UT = "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
UP = "https://www.niftyindices.com/BackPage/getHistoricaldatatabletoString"
DISC = {"picked": {"tri": [UT], "price": [UP]}, "mapping_urls": []}
TRI_KEYS = [k for k, v in bm.SERIES.items() if v[1] == "tri"]


def _ni(d):
    return dt.date.fromisoformat(d).strftime("%d-%b-%Y")


class WindowHttp(bm.Http):
    """SYNTHETIC: one row list per (index name, kind); every request gets the rows inside its startDate..endDate."""

    def __init__(self, rows_by_name):
        super().__init__(sleep=lambda s: None)
        self.rows = rows_by_name

    def request(self, url, data=None, headers=None, note=""):
        cinfo = json.loads(data)["cinfo"] if data else ""
        if not cinfo:
            return 200, b"<html></html>"
        name = cinfo.split("'name':'")[1].split("'")[0]
        a = dt.datetime.strptime(cinfo.split("'startDate':'")[1][:11], "%d-%b-%Y").date()
        z = dt.datetime.strptime(cinfo.split("'endDate':'")[1][:11], "%d-%b-%Y").date()
        self.log.append({"url": url, "note": note, "body": cinfo})
        rows = self.rows.get((name, "tri" if url == UT else "price"), [])
        return 200, body([{k: v for k, v in r.items() if k != "_d"} for r in rows if a <= r["_d"] <= z])


def _rows(name, kind, dates, scale=1.0):
    out = []
    for i, d in enumerate(dates):
        if kind == "tri":
            out.append({"_d": d, "Index Name": name, "Date": d.strftime("%d %b %Y"),
                        "TotalReturnsIndex": f"{1000.0 * (1 + 0.0001 * i) * scale:.2f}"})
        else:
            out.append({"_d": d, "INDEX_NAME": name, "HistoricalDate": d.strftime("%d %b %Y"), "OPEN": "100",
                        "HIGH": "102", "LOW": "99", "CLOSE": "101"})
    return out


def synthetic_rows(first_year=2019, scale=1.0):
    """SYNTHETIC: every TRI series has a row on every weekday from 1 Jan `first_year` to 31 Dec 2021 (slowly rising
    test values); `scale` changes every TRI value (an overlap that disagrees); NIFTY 50 price has one row on
    2021-01-01. Both the 5-year and the long fetch read these rows, so their common dates agree unless scaled."""
    d, tri_dates = dt.date(first_year, 1, 1), []
    while d <= dt.date(2021, 12, 31):
        if d.weekday() < 5:
            tri_dates.append(d)
        d += dt.timedelta(days=1)
    out = {}
    for _key, (name, kind, _start) in {**bm.SERIES, **bm.OPTIONAL_SERIES}.items():
        out[(name.upper(), kind)] = (_rows(name, "tri", tri_dates, scale) if kind == "tri"
                                     else _rows(name, "price", [dt.date(2021, 1, 1)]))
    return out


def make_five_year_dir(tmp_path):
    d = tmp_path / "stored"
    man = bm.cmd_fetch(d, DISC, "2022-01-31", http=WindowHttp(synthetic_rows()), sleep=lambda s: None)
    man["validation"] = {"ok": True}
    (d / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return d


def make_long_dir(tmp_path, start="2019-01-01", **kw):
    d = tmp_path / "fetched"
    man = bm.cmd_fetch(d, DISC, "2022-01-31", http=WindowHttp(synthetic_rows(**kw)), sleep=lambda s: None, start=start)
    return d, man


def test_default_fetch_is_unchanged_by_the_long_option(tmp_path):
    """Without a start the fetch asks every series from its fixed start and writes only the 5-year names."""
    http = WindowHttp(synthetic_rows())
    man = bm.cmd_fetch(tmp_path / "o", DISC, "2022-01-31", http=http, sleep=lambda s: None)
    assert set(man["files"]) == {f"{k}.csv" for k in bm.SERIES} | {"nifty_alpha_lowvol30_tri.csv"}
    assert "long_history" not in man and not any("_long" in f for f in man["files"])
    firsts = {e["requested_from"] for e in man["files"].values()}
    assert firsts == {"2021-12-01", "2021-01-01"}


def test_long_fetch_writes_new_long_files_for_the_tri_series_only(tmp_path):
    d, man = make_long_dir(tmp_path)
    assert set(man["files"]) == {f"{k}_long.csv" for k in TRI_KEYS} | {"nifty_alpha_lowvol30_tri_long.csv"}
    assert not any((d / f"{k}.csv").exists() for k in bm.SERIES)                 # never a 5-year name
    for name, e in man["files"].items():
        assert e["history"] == "long" and e["requested_from"] == "2019-01-01", name
        assert e["chunks"][0]["from"] == "2019-01-01" and e["chunks"][-1]["to"] == "2022-01-31"
        assert e["first_date"] < "2021-12-01" and e["published_from"] == e["first_date"]
        assert bm.sha256((d / name).read_bytes()) == e["sha256"]
    assert man["long_history"]["requested_from"] == "2019-01-01"
    assert not man["failures"]


def test_long_fetch_reports_a_later_first_date_as_the_published_start(tmp_path):
    """Asked from 2015, the site has rows only from 2019: the file is kept and published_from says 2019 - the
    real start of the published history, not an error (validate agrees)."""
    d, man = make_long_dir(tmp_path, start="2015-01-01", first_year=2019)
    e = man["files"]["nifty50_tri_long.csv"]
    assert e["requested_from"] == "2015-01-01" and e["published_from"].startswith("2019-")
    res = bm.validate_dir(d, long_from="2015-01-01")
    assert res["ok"], json.dumps(res)[:600]
    assert res["nifty50_tri_long"]["published_from"].startswith("2019-")
    assert "published history starts" in res["nifty50_tri_long"]["note"]


def test_long_check_series_rules():
    # a first date later than requested is not a problem; one that is not before the 5-year start is
    ok = [{"date": "2019-01-01", "tri": 1.0}, {"date": "2019-01-08", "tri": 1.01}]
    assert bm.check_series(ok, "tri", "2021-12-01", long_from="2005-04-01")[0] == []
    late = [{"date": "2021-12-01", "tri": 1.0}, {"date": "2021-12-02", "tri": 1.01}]
    assert any("adds no history" in x for x in bm.check_series(late, "tri", "2021-12-01", long_from="2005-04-01")[0])
    # a hole inside the history (e.g. a lost yearly chunk) is a problem
    hole = [{"date": "2019-01-01", "tri": 1.0}, {"date": "2020-01-02", "tri": 1.01}]
    assert any("gap of" in x for x in bm.check_series(hole, "tri", "2021-12-01", long_from="2005-04-01")[0])
    # the default rule is unchanged: a first date more than a week after start is a problem
    assert any("more than a week" in x for x in bm.check_series(ok, "tri", "2018-01-01")[0])


def test_long_validate_reads_only_long_files_and_fails_on_a_missing_required_one(tmp_path):
    d, _ = make_long_dir(tmp_path)
    (d / "nifty200_quality30_tri_long.csv").unlink()
    res = bm.validate_dir(d, long_from="2019-01-01")
    assert not res["ok"] and res["nifty200_quality30_tri_long"]["problems"] == ["file missing"]
    assert "nifty50_tri" not in res and "tri_vs_price" not in res


def test_long_start_must_be_a_date_before_the_five_year_start(tmp_path):
    import argparse
    assert bm.long_start("1995-01-01") == "1995-01-01" and bm.long_start("2021-11-30") == "2021-11-30"
    (tmp_path / "d.json").write_text(json.dumps(DISC))
    for bad in ("2021-12-01", "2023-01-01", "1999-13-01", "yesterday"):
        with pytest.raises(argparse.ArgumentTypeError):
            bm.long_start(bad)
        with pytest.raises(SystemExit):
            bm.main(["fetch", "--out", str(tmp_path / "o"), "--discovery", str(tmp_path / "d.json"), "--start", bad])
        with pytest.raises(SystemExit):
            bm.main(["validate", "--dir", str(tmp_path / "o"), "--start", bad])


def test_merge_long_adds_new_files_and_keeps_the_committed_ones(tmp_path):
    stored = make_five_year_dir(tmp_path)
    before = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
    before_bytes = {p.name: p.read_bytes() for p in stored.glob("*.csv")}
    fetched, _ = make_long_dir(tmp_path)
    man = bm.merge_long(stored, fetched, validation={"ok": True}, run_id="123")
    after = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
    assert after == man
    for k, v in before.items():                                                 # every committed field kept
        if k != "files":
            assert after[k] == v, k
    for name, e in before["files"].items():
        assert after["files"][name] == e and (stored / name).read_bytes() == before_bytes[name]
    new = set(after["files"]) - set(before["files"])
    assert new == {f"{k}_long.csv" for k in TRI_KEYS} | {"nifty_alpha_lowvol30_tri_long.csv"}
    for name in new:
        assert bm.sha256((stored / name).read_bytes()) == after["files"][name]["sha256"]
    assert after["long_history"]["github_run_id"] == "123" and after["long_history"]["validation"] == {"ok": True}
    # MB-2's reader joins the two files of one index (D110 (9)) without a problem
    from algo.data import load_benchmark_dir
    res = load_benchmark_dir(stored)
    assert res["problems"] == []
    book = res["TRI"]["NIFTY 50"]
    assert [f["file"] for f in book["files"]] == ["nifty50_tri.csv", "nifty50_tri_long.csv"]
    assert min(book["points"]) < "2021-12-01" and max(book["points"]) == "2021-12-31"


def test_long_file_names_sort_after_the_five_year_files(tmp_path):
    """latest21, paper_clock and mf_tracking take the FIRST sorted manifest match for an index: the 5-year file
    (the one the weekly refresh extends) must stay first, so the long file only adds history through MB-2's merge."""
    for k in TRI_KEYS + ["nifty_alpha_lowvol30_tri"]:
        assert sorted([f"{k}_long.csv", f"{k}.csv"])[0] == f"{k}.csv"
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    bm.merge_long(stored, fetched, validation={"ok": True})
    from decision import latest21
    assert latest21.benchmark_tri(stored)["file"].endswith("/nifty50_tri.csv")


def test_merge_long_never_overwrites(tmp_path):
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    bm.merge_long(stored, fetched, validation={"ok": True})
    snap = {p.name: p.read_bytes() for p in stored.iterdir()}
    with pytest.raises(bm.BenchmarkError, match="never overwritten"):
        bm.merge_long(stored, fetched, validation={"ok": True})
    assert {p.name: p.read_bytes() for p in stored.iterdir()} == snap


def test_merge_long_refuses_an_overlap_that_disagrees(tmp_path):
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path, scale=1.0002)                       # 0.02% off on the common dates
    snap = {p.name: p.read_bytes() for p in stored.iterdir()}
    with pytest.raises(bm.BenchmarkError, match="disagrees"):
        bm.merge_long(stored, fetched, validation={"ok": True})
    assert {p.name: p.read_bytes() for p in stored.iterdir()} == snap


def test_merge_long_refuses_bad_inputs(tmp_path):
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    with pytest.raises(bm.BenchmarkError, match="validate"):
        bm.merge_long(stored, fetched, validation={"ok": False})
    (fetched / "nifty50_tri_long.csv").write_bytes(b"date,tri\n2019-01-01,1\n")
    with pytest.raises(bm.BenchmarkError, match="sha256"):
        bm.merge_long(stored, fetched, validation={"ok": True})
    with pytest.raises(bm.BenchmarkError, match="long-history fetch"):
        bm.merge_long(stored, stored, validation={"ok": True})               # a 5-year fetch is not merged here


def test_merge_long_cli_exit_codes(tmp_path):
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    (tmp_path / "v.json").write_text(json.dumps({"ok": True}))
    args = ["merge-long", "--stored", str(stored), "--fetched", str(fetched), "--validation", str(tmp_path / "v.json")]
    assert bm.main(args) == 0
    assert bm.main(args) == 5                                                # second time: refused, nothing written


WF_PROBE = (Path(bm.__file__).resolve().parents[1] / ".github" / "workflows" / "benchmarks_probe.yml").read_text(encoding="utf-8")


def test_probe_workflow_has_an_opt_in_start_input():
    assert re.search(r"\n      start:\n(?:        .*\n)*?        default: \"\"\n", WF_PROBE)
    assert "START: ${{ inputs.start }}" in WF_PROBE
    code = "\n".join(ln for ln in WF_PROBE.split("\njobs:")[1].splitlines() if not ln.lstrip().startswith("#"))
    assert "${{ inputs.start }}" not in code.replace("START: ${{ inputs.start }}", "")   # reaches the shell as env only
    assert '--start "$START"' in code and "merge-long" in code
    # empty start = the 5-year fetch, validate and renew (the long files stay, LA04-2)
    assert "python engine/benchmarks.py fetch --out /tmp/bm/out --discovery /tmp/bm/discovery.json" in code
    assert "benchmarks.py renew --stored engine/config/benchmarks --fetched /tmp/bm/out" in code and "/tmp/bm/out/*.csv" not in code
    assert "schedule:" not in WF_PROBE


def test_loader_refused_long_file_drops_itself_refused_five_year_file_drops_the_index(tmp_path):
    """MB-4b (algo.data.load_benchmark_dir): a long file that fails its sha256 only drops itself (the 5-year file stays
    in use); a 5-year file that fails drops its index - the long file never stands in for it alone."""
    from algo.data import load_benchmark_dir
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    bm.merge_long(stored, fetched, validation={"ok": True})
    clean = load_benchmark_dir(stored)
    p = stored / "nifty50_tri_long.csv"
    p.write_bytes(p.read_bytes() + b"2099-01-01,1\n")                       # SYNTHETIC edit
    r = load_benchmark_dir(stored)
    assert [f["file"] for f in r["TRI"]["NIFTY 50"]["files"]] == ["nifty50_tri.csv"]
    assert any("nifty50_tri_long.csv" in x and "sha256" in x for x in r["problems"])
    assert min(r["TRI"]["NIFTY 50"]["points"]) == "2021-12-01"
    p.write_bytes(p.read_bytes()[: -len(b"2099-01-01,1\n")])                # restored
    q = stored / "nifty200_quality30_tri.csv"
    q.write_bytes(q.read_bytes() + b"2099-01-01,1\n")                       # SYNTHETIC edit of a 5-year file
    r2 = load_benchmark_dir(stored)
    assert "NIFTY200 QUALITY 30" not in r2["TRI"] and "NIFTY 50" in r2["TRI"]
    assert any("NIFTY200 QUALITY 30: its 5-year file was refused" in x for x in r2["problems"])
    assert clean["problems"] == []


def test_a_second_long_merge_keeps_the_first_record(tmp_path):
    """MB-1: merging one more long file (a `--only` fetch) lists every long file and keeps the first record."""
    stored = make_five_year_dir(tmp_path)
    fetched, _ = make_long_dir(tmp_path)
    keep = fetched / "nifty_alpha_lowvol30_tri_long.csv"
    second = tmp_path / "second"
    second.mkdir()
    fman = json.loads((fetched / "manifest.json").read_text(encoding="utf-8"))
    (second / keep.name).write_bytes(keep.read_bytes())
    keep.unlink()
    one = dict(fman, files={keep.name: fman["files"].pop(keep.name)})
    (fetched / "manifest.json").write_text(json.dumps(fman), encoding="utf-8")
    (second / "manifest.json").write_text(json.dumps(one), encoding="utf-8")
    first = bm.merge_long(stored, fetched, validation={"ok": True}, run_id="1")["long_history"]
    lh = bm.merge_long(stored, second, validation={"ok": True}, run_id="2")["long_history"]
    assert lh["fetched_files"] == [keep.name] and set(lh["files"]) == set(first["files"]) | {keep.name}
    assert lh["earlier"] == [first] and lh["github_run_id"] == "2"
