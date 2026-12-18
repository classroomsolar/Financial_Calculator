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
