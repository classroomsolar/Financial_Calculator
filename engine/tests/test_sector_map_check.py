"""G182 (DH-4): the one-time constituents check of engine/config/sector_index_map.json. Recorded fixtures: the
niftyindices constituent files the runner fetched on 16 Dec 2026 (engine/config/universe/lists_2026-12-16/,
fetch_log.json gives URL, HTTP 200 and sha256) for Nifty Bank, Nifty PSU Bank, Nifty Private Bank and Nifty Cement;
every other index answers 404 here (its derived URL is to be verified on the runner). Offline; never edits the map."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from decision import sector_trend
from research import sector_map_check as smc

ENGINE = Path(__file__).resolve().parents[1]
REC = ENGINE / "config" / "universe" / "lists_2026-12-16"
LOG = json.loads((REC / "fetch_log.json").read_text(encoding="utf-8"))


def recorded_fetch(calls):
    by_url = {v["url"]: REC / v["file"] for v in LOG["lists"].values() if v.get("status") == "ok"}

    def fetch(url):
        calls.append(url)
        if url not in by_url:
            raise RuntimeError(f"{url}: HTTP 404")
        data = by_url[url].read_bytes()
        assert hashlib.sha256(data).hexdigest() == next(v["sha256"] for v in LOG["lists"].values() if v["url"] == url)
        return 200, data
    return fetch


def test_probe_record_lists_every_mapped_index_with_its_share():
    m = sector_trend.load_map()
    before = sector_trend.MAP_FILE.read_bytes()
    rows = smc.universe_rows(ENGINE / "config" / "universe" / "nifty500.csv")
    calls = []
    rec = smc.check(m, rows, recorded_fetch(calls), today="2026-12-17")
    assert sector_trend.MAP_FILE.read_bytes() == before                      # never edits the map
    assert set(rec["indices"]) == {g["index"] for g in smc.groups(m, rows)}
    assert {"Nifty PSU Bank", "Nifty Private Bank", "Nifty Bank", "Nifty Cement"} <= set(rec["indices"])
    # the known URLs come from sources.json (read from the index pages); the rest are derived and say so
    psu = rec["indices"]["Nifty PSU Bank"]
    assert psu["status"] == "ok" and psu["url"].endswith("ind_niftypsubanklist.csv") and "sources.json" in psu["url_basis"]
    metal = rec["indices"]["Nifty Metal"]          # G246 (D133): Nifty Auto left the map (PROXY); a derived URL
    assert metal["url"] == "https://www.niftyindices.com/IndexConstituent/ind_niftymetallist.csv"
    assert metal["status"] == "URL_NOT_FOUND" and "to verify on the runner" in metal["url_basis"]
    g = {x["group"]: x for x in rec["groups"]}
    pub = g["Financial Services / Public Sector Bank"]
    want_in = [r["symbol"] for r in rows if r["bank"] and r["basic_industry"] == "Public Sector Bank"]
    assert pub["nifty500_members"] == len(want_in) and pub["status"] == "ok"
    assert pub["share"] == round(pub["in_index"] / pub["nifty500_members"], 4)
    assert (pub["verdict"] == "-> PROXY candidate") == (pub["share"] < 0.5)
    assert g["Metals & Mining"]["status"] == "URL_NOT_FOUND" and "Automobile and Auto Components" not in g
    assert "Nifty Metal" in rec["not_read"] and "Nifty Cement" not in rec["not_read"]
    assert any("SECTOR_MAP_CHECK | Financial Services / Public Sector Bank -> Nifty PSU Bank | share" in x
               for x in smc.lines(rec))


def test_share_under_half_is_a_proxy_candidate_known_answer():
    m = {"schema": "sector-index-map-1.0", "map": {"Sector A": {"index": "Nifty Syn", "basis": "b"},
                                                   "Sector B": {"index": "Nifty Other", "basis": "b"}}}
    rows = [{"symbol": s, "sector": "Sector A", "basic_industry": None, "bank": False} for s in ("A1", "A2", "A3", "A4")] + \
           [{"symbol": "B1", "sector": "Sector B", "basic_industry": None, "bank": False}]
    csv_a = "Company Name,Industry,Symbol,Series,ISIN Code\nA1 Ltd,X,A1,EQ,INE000000001\nB1 Ltd,X,B1,EQ,INE000000002\n"
    csv_b = "Company Name,Industry,Symbol,Series,ISIN Code\nB1 Ltd,X,B1,EQ,INE000000002\n"
    files = {smc.derived_url("Nifty Syn"): csv_a.encode(), smc.derived_url("Nifty Other"): csv_b.encode()}
    rec = smc.check(m, rows, lambda u: (200, files[u]), known={}, today="2026-12-17")
    a = {x["group"]: x for x in rec["groups"]}["Sector A"]
    assert (a["in_index"], a["share"], a["purity"]) == (1, 0.25, 0.5) and a["verdict"] == "-> PROXY candidate"
    assert a["not_in_index"] == ["A2", "A3", "A4"] and a["index_members_from_other_groups"] == ["B1"]
    b = {x["group"]: x for x in rec["groups"]}["Sector B"]
    assert b["share"] == 1.0 and b["verdict"] == "keep the index" and rec["proxy_candidates"] == ["Sector A"]
    # an HTML page instead of the CSV: URL_NOT_FOUND, nothing concluded
    rec2 = smc.check(m, rows, lambda u: (200, b"<!DOCTYPE html><html></html>"), known={}, today="2026-12-17")
    assert all(x["status"] == "URL_NOT_FOUND" for x in rec2["groups"]) and rec2["proxy_candidates"] == []


def test_probe_runs_only_by_hand_from_the_probe_workflow():
    wf = yaml.safe_load((ENGINE.parent / ".github" / "workflows" / "probe_sources.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert on["workflow_dispatch"]["inputs"]["sector_map_check"]["default"] is False
    step = next(s for s in wf["jobs"]["probe"]["steps"] if "sector_map_check.py" in str(s.get("run")))
    assert step["if"] == "github.event_name == 'workflow_dispatch' && inputs.sector_map_check"


def test_g246_the_seven_indices_use_the_links_read_from_their_pages():
    """G246: the 7 indices not found under the derived pattern use the 'Index Constituent' link read from each
    index's own niftyindices page on 17 Dec 2026; every mapped index has a URL with its basis said."""
    m = sector_trend.load_map()
    rows = smc.universe_rows(ENGINE / "config" / "universe" / "nifty500.csv")
    names = {g["index"] for g in smc.groups(m, rows)}
    seven = {"Nifty Capital Goods", "Nifty Chemicals", "Nifty Construction", "Nifty Consumer Services",
             "Nifty Financial Services", "Nifty Power", "Nifty Telecommunications"}
    assert {n.lower() for n in seven} == set(smc.PAGE_READ)
    assert seven - {"Nifty Financial Services"} <= names     # Financial Services left the map after the check (D133)
    for n in seven:
        url, basis = smc.url_for(n, smc.known_urls())
        assert url.startswith(smc.BASE) and url.endswith(".csv") and url != smc.derived_url(n)
        assert "niftyindices page" in basis and smc.PAGE_READ_ON in basis and smc.page_url(n) in basis
    assert smc.url_for("Nifty Power", {})[0] == smc.BASE + "ind_niftyPower_list.csv"
    assert smc.url_for("Nifty Financial Services", {})[0] == smc.BASE + "ind_niftyfinancelist.csv"
    assert smc.page_url("Nifty Auto") is None


def test_g246_page_fallback_reads_the_current_link_once():
    m = {"schema": "sector-index-map-1.0", "map": {"Power": {"index": "Nifty Power", "basis": "b"}}}
    rows = [{"symbol": s, "sector": "Power", "basic_industry": None, "bank": False} for s in ("P1", "P2")]
    good = b"Company Name,Industry,Symbol,Series,ISIN Code\nP1 Ltd,Power,P1,EQ,INE000000001\n"
    moved = smc.BASE + "ind_niftyPowerNew_list.csv"
    page = ('<a href="#">csv</a><a href="' + moved + '">Index Constituent</a>').encode()
    calls = []

    def fetch(u):
        calls.append(u)
        if u == smc.page_url("Nifty Power"):
            return 200, page
        if u == moved:
            return 200, good
        return 200, b"<!DOCTYPE html><html></html>"           # the listed link now answers with an HTML page
    rec = smc.check(m, rows, fetch, known={}, today="2026-12-17")
    p = rec["indices"]["Nifty Power"]
    assert p["status"] == "ok" and p["url"] == moved and "read on the runner from" in p["url_basis"]
    assert calls == [smc.BASE + "ind_niftyPower_list.csv", smc.page_url("Nifty Power"), moved]
    g = rec["groups"][0]
    assert (g["in_index"], g["share"], g["verdict"]) == (1, 0.5, "keep the index")
    # page without a link (or unreachable): the first error is kept, nothing concluded, never a guess
    for pg in (lambda: (200, b"<html>no link</html>"), None):
        def f2(u, pg=pg):
            if u == smc.page_url("Nifty Power"):
                if pg is None:
                    raise RuntimeError(f"{u}: HTTP 404")
                return pg()
            return 200, b"<!DOCTYPE html><html></html>"
        r2 = smc.check(m, rows, f2, known={}, today="2026-12-17")
        assert r2["indices"]["Nifty Power"]["status"] == "URL_NOT_FOUND" and "HTML page" in r2["indices"]["Nifty Power"]["error"]
        assert r2["indices"]["Nifty Power"]["url"] == smc.BASE + "ind_niftyPower_list.csv" and r2["proxy_candidates"] == []
