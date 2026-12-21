"""MB-1 probe pieces (G051 rest, G227, G240, G050 discovery): offline tests with a fake transport."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import benchmarks as bm  # noqa: E402
from sources import amfi_ter, index_lists, net  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
HEAD = "Company Name,Industry,Symbol,Series,ISIN Code\n"


def csv_rows(n, prefix="S"):
    return (HEAD + "".join(f"Co {i},Ind,{prefix}{i},EQ,INE{i:09d}\n" for i in range(n))).encode()


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.log = routes, []

    def request(self, url, data=None, headers=None, note=""):
        self.log.append({"url": url, "note": note})
        r = self.routes.get(url)
        if r is None:
            raise net.HttpError(f"{url}: HTTP 404")
        return 200, r


# ---------------------------------------------------------------- G051 rest: --only
def test_only_selects_probe_only_series_and_plain_long_fetch_is_unchanged():
    key = "nifty500_multifactor_mqvlv50_tri"
    assert key not in bm.long_series()                     # a plain long fetch never asks for it
    assert list(bm.long_series([key])) == [key]
    assert bm.parse_only(f" {key} ") == [key] and bm.parse_only("") is None
    with pytest.raises(Exception):
        bm.parse_only("nifty50_price")                     # a price series is not a long TRI series
    assert key not in {**bm.SERIES, **bm.OPTIONAL_SERIES}  # never in the 5-year route or the weekly refresh


def test_validate_long_dir_with_only_requires_just_that_file(tmp_path):
    key = "nifty500_multifactor_mqvlv50_tri"
    rows = "date,tri\n" + "".join(f"{(dt.date(2005, 4, 1) + dt.timedelta(days=i)).isoformat()},{100 + i * 0.01:.4f}\n"
                                  for i in range(0, 60) if (dt.date(2005, 4, 1) + dt.timedelta(days=i)).weekday() < 5)
    (tmp_path / bm.long_name(key)).write_text(rows)
    res = bm.validate_long_dir(tmp_path, "2005-04-01", only=[key])
    assert res["ok"] is True and set(k for k in res if k.endswith("_long")) == {key + "_long"}
    assert bm.validate_long_dir(tmp_path, "2005-04-01")["ok"] is False       # without only: the three required


def test_map_name_failure_names_the_nearest_entries():
    mapping = [{"Index_long_name": "Nifty500 Multifactor MQVLv 50", "Trading_Index_Name": "NIFTY500 MQVLv 50"},
               {"Index_long_name": "Nifty 50", "Trading_Index_Name": "Nifty 50"}]
    with pytest.raises(bm.BenchmarkError) as e:
        bm.map_name(mapping, "NIFTY500 MULTIFACTOR MQVLV50 INDEX")
    assert "Nifty500 Multifactor MQVLv 50" in str(e.value) and "Nifty 50 |" not in str(e.value)
    assert bm.map_name(mapping, "NIFTY500 MULTIFACTOR MQVLV 50")["name"] == "NIFTY500 MQVLV 50"


# ---------------------------------------------------------------- G227, G240: constituent lists
def test_check_csv_rules():
    assert index_lists.check_csv(csv_rows(30), 30) == ([], 30)
    assert "29 rows, expected 30" in index_lists.check_csv(csv_rows(29), 30)[0][0]
    assert index_lists.check_csv(b"<html>blocked</html>", 30)[0] == ["an HTML page, not a CSV"]
    dup = HEAD + "A,I,X,EQ,1\nB,I,X,EQ,2\n"
    assert "duplicate symbols" in index_lists.check_csv(dup.encode(), 2)[0]


def test_find_link_prefers_the_matching_file_name():
    html = ('<a href="https://www.niftyindices.com/IndexConstituent/ind_other_list.csv">x</a>'
            '<a href="/IndexConstituent/ind_nifty200Momentum30_list.csv">y</a>')
    assert index_lists.find_link(html, "ind_nifty200momentum30_list.csv").endswith("/ind_nifty200Momentum30_list.csv")
    assert index_lists.find_link("<p>none</p>") is None


def test_run_writes_a_hashed_snapshot_only_of_checked_lists(tmp_path):
    t = index_lists.TARGETS
    page50, pagem = t["nifty50"]["pages"][0], t["nifty200_momentum30"]["pages"][0]
    u50 = index_lists.BASE + "ind_nifty50list.csv"
    routes = {page50: f'<a href="{u50}">Index Constituent</a>'.encode(), u50: csv_rows(50),
              pagem: b"<p>no link</p>", index_lists.BASE + t["nifty200_momentum30"]["derived"]: csv_rows(29)}
    rep = index_lists.run(tmp_path, http=FakeHttp(routes), now=dt.datetime(2026, 12, 18, 13, 0, tzinfo=IST),
                          run_id="123")
    st = {r["key"]: r for r in rep["results"]}
    assert st["nifty50"]["status"] == "OK" and "read from the index's niftyindices page" in st["nifty50"]["url_basis"]
    assert st["nifty200_momentum30"]["status"] == "FAILED" and "derived" in st["nifty200_momentum30"]["url_basis"]
    man = json.loads((tmp_path / "2026-12-18" / "manifest.json").read_text())
    assert list(man["lists"]) == ["nifty50"] and man["github_run_id"] == "123"
    assert not (tmp_path / "2026-12-18" / t["nifty200_momentum30"]["derived"]).exists()


# ---------------------------------------------------------------- G050: AMFI TER discovery (log only)
def test_amfi_discovery_logs_scripts_urls_and_hits():
    page = amfi_ter.PAGE
    js = "https://www.amfiindia.com/static/app.js"
    routes = {page: b'<html><script src="/static/app.js"></script><script src="https://cdn.x.com/a.js"></script></html>',
              js: b'fetch("/api/ter-data?month=11-2026").then(r => r.json())'}
    rep = amfi_ter.discover(FakeHttp(routes))
    assert [s["url"] for s in rep["scripts"]] == [js]          # same-site scripts only
    assert "/api/ter-data?month=11-2026" in rep["urls"]
    assert any(h["keyword"] == "fetch(" for h in rep["hits"])


def test_amfi_discovery_reads_the_page_chunk_first_and_tries_ter_api_paths():
    page = amfi_ter.PAGE
    own = "https://www.amfiindia.com/_next/static/chunks/app/ter-of-mf-schemes/page-1.js"
    other = "https://www.amfiindia.com/_next/static/chunks/1.js"
    routes = {page: f'<script src="{other}"></script><script src="{own}"></script>'.encode(),
              own: b'fetch("".concat(H.QU,"/api/ter-of-mf-schemes/list"))', other: b"x",
              "https://www.amfiindia.com/api/ter-of-mf-schemes/list": b'{"data": []}'}
    rep = amfi_ter.discover(FakeHttp(routes), max_scripts=1)
    assert [s["url"] for s in rep["scripts"]] == [own]
    assert rep["api"][0]["path"] == "/api/ter-of-mf-schemes/list"
    assert rep["auto_tried"][0]["head"] == '{"data": []}'


def test_amfi_ter_rows_keeps_only_tracked_index_funds():
    months = b'[{"data": [{"MonthYear": "Oct-2026", "MonthNumber": "10-2026"}, {"MonthYear": "Nov-2026", "MonthNumber": "11-2026"}]}]'
    rows = [{"Scheme_Name": "UTI Nifty 50 Index Fund", "TER": "0.18"}, {"Scheme_Name": "Some Flexi Cap", "TER": "0.6"}]
    data = json.dumps([{"data": rows}]).encode()
    base = amfi_ter.SITE + "/api/populate-te-rdata-revised?MF_ID=All&Month=11-2026&strCat=-1&strType=-1"
    routes = {amfi_ter.SITE + "/api/populate-ter-month?year=2026": months, base + "&page=1&pageSize=500": data}
    rep = amfi_ter.ter_rows(FakeHttp(routes))
    assert rep["month_used"]["MonthNumber"] == "11-2026" and rep["rows_total"] == 2
    assert rep["rows"] == [rows[0]] and rep["combo_used"] == ["-1", "-1"]


# ---------------------------------------------------------------- G057 rest: rolling 3-year view
def test_rolling_three_year_view_worst_and_median_known_answer():
    """SYNTHETIC: model +2% a month, TRI +1% a month, 48 month ends: 12 three-year windows, every gap equal to
    (1.02^12 - 1.01^12) x 100 points a year; a 30-month curve is MISSING (never a shorter window)."""
    sys.path.insert(0, str(ENGINE))
    from research import backtest_evidence as be

    import calendar

    def curve(months, g):
        out, v = [], 100.0
        for i in range(months):
            y, m = 2022 + i // 12, i % 12 + 1
            out.append([f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]}", v])      # real month ends (03-9)
            v *= 1 + g
        return out
    out = be.worst_rolling_gap(curve(48, 0.02), curve(48, 0.01), years=3)
    want = 100 * ((1.02 ** 12) - (1.01 ** 12))
    assert out["status"] == "ok" and out["windows"] == 12 and out["years"] == 3
    assert out["worst_gap_pp_a_year"] == pytest.approx(want, abs=1e-9)
    assert out["median_gap_pp_a_year"] == pytest.approx(want, abs=1e-9)
    short = be.worst_rolling_gap(curve(30, 0.02), curve(30, 0.01), years=3)
    assert short["status"] == "MISSING" and short["median_gap_pp_a_year"] is None


def test_amfi_month_list_as_a_bare_list_and_nested_data_rows():
    """As served on 18 Dec 2026: months = a bare list for year 2026-2027; the page reads rows from n[0].data.data."""
    months = b'[{"MonthYear":"December-2026","MonthNumber":"12-2026"},{"MonthYear":"September-2026","MonthNumber":"09-2026"}]'
    rows = [{"Scheme_Name": "UTI Nifty 50 Index Fund - Direct", "TER": "x"}]
    data = json.dumps([{"data": {"data": rows, "meta": {"total": 1}}}]).encode()
    base = amfi_ter.SITE + "/api/populate-te-rdata-revised?MF_ID=All&Month=12-2026&strCat=-1&strType=-1"
    routes = {amfi_ter.SITE + "/api/populate-ter-month?year=2026-2027": months, base + "&page=1&pageSize=500": data}
    rep = amfi_ter.ter_rows(FakeHttp(routes))
    assert rep["year_form"] == "2026-2027" and rep["month_used"]["MonthNumber"] == "12-2026"
    assert rep["rows"] == rows
