"""W3.3 benchmarks (niftyindices.com): offline tests with the first rows of real replies recorded by GitHub
run 48223779689 on 9 Dec 2026 (fixtures/benchmarks_2026_12_09/replies.json). Other rows are SYNTHETIC test
values (labelled) and are never quoted as index levels."""
import csv
import datetime as dt
import gzip
import json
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
    assert set(man["files"]) == {f"{k}.csv" for k in bm.SERIES}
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
