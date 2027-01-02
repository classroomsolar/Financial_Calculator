"""Step 2D readers, company mapping and probe. Offline: recorded replies (fixtures/redflags, recorded by
the redflag-probe workflow on GitHub Actions, run 47777927010, 7 Dec 2026) and SYNTHETIC inputs."""
import datetime as dt
import json
from pathlib import Path

import pytest

from redflags import company_map, probe, sources
from sources import net

ENGINE = Path(__file__).resolve().parents[1]
FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
SRC = {s["id"]: s for s in CFG["sources"]}
IST = sources.IST


def _read(name):
    return (FIX / name).read_text(encoding="utf-8")


# ---------- config ----------
def test_config_sources_are_official_https_and_not_bse():
    for s in CFG["sources"] + CFG["mcp_endpoints"]:
        assert s["url"].startswith("https://")
        assert "bse" not in s["url"].lower()
        assert s.get("verified_from")
    for s in CFG["sources"]:
        assert s["kind"] == "official"
        assert s["format"] in sources.PARSERS
        if not s["enabled"]:
            assert s["status_note"]          # a disabled source says why


def test_config_enabled_matches_probe_result_of_7_dec():
    assert SRC["sebi_rss"]["enabled"] and SRC["rbi_press_releases"]["enabled"] and SRC["ibbi_public_announcements"]["enabled"]
    assert not SRC["nse_rss_announcements"]["enabled"] and not SRC["nse_rss_encumbrance"]["enabled"]


# ---------- recorded replies ----------
def test_sebi_recorded_feed():
    items, counts = sources.parse(_read("sebi_rss_2026-12-07.xml"), SRC["sebi_rss"])
    assert counts == {"items_total": 9, "bad_date": 0, "bad_link": 0, "no_title": 0}
    assert all(i["link"].startswith("https://www.sebi.gov.in/") for i in items)
    assert not any("https://www.sebi.gov.in/https" in i["link"] for i in items)       # doubled prefix repaired
    assert all(i["date_only"] and i["published_ist"].endswith("+05:30") for i in items)
    cats = {i["category"] for i in items}
    assert {"enforcement/orders", "enforcement/recovery-proceedings", "legal/circulars"} <= cats
    centum = next(i for i in items if "Centum" in i["title"])
    assert centum["published_ist"] == "2026-12-03T00:00:00+05:30"


def test_rbi_recorded_page():
    items, counts = sources.parse(_read("rbi_press_releases_2027-01-02.html"), SRC["rbi_press_releases"])
    assert counts == {"items_total": 7, "bad_date": 0, "bad_link": 0, "no_title": 0} and len(items) == 7
    assert items[3] == {"source": "rbi_press_releases", "source_name": SRC["rbi_press_releases"]["name"], "source_kind": "official", "raw_text": "",
                        "title": "Reserve Bank of India imposes monetary penalty on The Karnataka Bank Limited", "category": None, "subject": None,
                        "link": "https://www.rbi.org.in/press-releases/reserve-bank-india-imposes-monetary-penalty-karnataka-bank-limited-645821",
                        "published_ist": "2027-01-01T00:00:00+05:30", "date_only": True}
    # the words that stand there only for screen readers ("January to March 2027") are not in the title
    assert items[1]["title"].endswith("Union Territories for the Quarter January – March 2027")
    assert items[2]["title"].startswith("Rate of Interest on Floating Rate Savings Bond, 2020 (Taxable) – FRSB 2020(T)")
    # three of the 50 rows of that page had no page of their own: two without any link, one that is a PDF
    page = "https://www.rbi.org.in/press-releases"
    assert [(i["published_ist"][:10], i["title"], i["link"]) for i in items[4:]] == [
        ("2026-12-30", "91-Day, 182-Day and 364-Day T-Bill Auction Result: Cut-off", page),
        ("2026-12-30", "Result of the 14-day Variable Rate Repo (VRR) auction held on December 30, 2026", page),
        ("2026-12-30", "Treasury Bills: Full Auction Result", "https://media.rbi.org.in/press-releases/2026-12/pr180925b22ff0ea824037855dcbd63e76fd92.pdf")]


def test_ibbi_recorded_table():
    items, counts = sources.parse(_read("ibbi_public_announcements_2026-12-07.html"), SRC["ibbi_public_announcements"])
    assert counts["items_total"] == 4 and len(items) == 4
    intamu = next(i for i in items if i["subject"] == "INTERNATIONAL AMUSEMENT LIMITED")
    assert intamu["category"] == "public announcement of corporate insolvency resolution process"
    assert intamu["published_ist"] == "2026-12-03T00:00:00+05:30"
    assert intamu["link"].startswith("https://ibbi.gov.in/uploads/") and "//uploads" not in intamu["link"]
    assert all("[name removed]" not in i["raw_text"] for i in items)   # applicant names are never stored


def test_ibbi_changed_layout_is_a_reader_error():
    with pytest.raises(sources.ReaderError):
        sources.parse("<table><tr><th>Something else</th></tr></table>", SRC["ibbi_public_announcements"])


# ---------- parsing helpers ----------
@pytest.mark.parametrize("text,expect,date_only", [
    ("04 Dec, 2026 +0530", "2026-12-04T00:00:00+05:30", True),
    ("07 Dec 2026 10:00:04", "2026-12-07T10:00:04+05:30", False),
    ("Mon, 07 Dec 2026 11:40:00", "2026-12-07T11:40:00+05:30", False),
    ("Mon, 07 Dec 2026 06:10:00 GMT", "2026-12-07T11:40:00+05:30", False),
    ("Mon, 07 Dec 2026 11:40:00 +0530", "2026-12-07T11:40:00+05:30", False),
    ("04-12-2026", "2026-12-04T00:00:00+05:30", True),
    ("2026-12-07T06:10:00Z", "2026-12-07T11:40:00+05:30", False),
])
def test_parse_date_formats(text, expect, date_only):
    t, d = sources.parse_date(text)
    assert t.isoformat() == expect and d is date_only


def test_parse_date_rejects_unknown_and_naive_when_not_allowed():
    with pytest.raises(ValueError):
        sources.parse_date("yesterday")
    with pytest.raises(ValueError):
        sources.parse_date("Mon, 07 Dec 2026 11:40:00", naive_is_ist=False)


def test_clean_link():
    hosts = ["www.sebi.gov.in"]
    assert sources.clean_link("http://www.sebi.gov.in/a//b.html", hosts) == "https://www.sebi.gov.in/a/b.html"
    with pytest.raises(ValueError):
        sources.clean_link("https://evil.example/x", hosts)
    with pytest.raises(ValueError):
        sources.clean_link("javascript:alert(1)", hosts)


def test_pan_like_codes_are_removed():
    assert "ABCDE1234F" not in sources.short("Order against X (PAN: ABCDE1234F)", 300)


@pytest.mark.parametrize("pan", ["abcde1234f", "Abcde1234F", "ABCDE1234f"])          # SYNTHETIC
def test_as81_a_pan_in_any_case_is_removed_and_the_item_is_kept(pan):
    body = ('<rss version="2.0"><channel><title>x</title><item>'
            f'<title>Recovery Certificate against SYNTHETIC Person (PAN: {pan}) in the matter of Synthalpha Ltd</title>'
            f'<description>PAN_{pan}</description><link>https://www.sebi.gov.in/x/pan-{pan}-in_1.html</link>'
            '<pubDate>04 Dec, 2026 +0530</pubDate></item></channel></rss>')
    (item,), _ = sources.parse_rss(body, SRC["sebi_rss"])
    assert item["title"].endswith("(PAN: [PAN removed]) in the matter of Synthalpha Ltd")
    assert item["raw_text"] == "PAN_[PAN removed]"
    assert item["link"] == f"https://www.sebi.gov.in/x/pan-{pan}-in_1.html"          # SEBI's own address still opens
    assert sources.redact("ABCDEF1234G ABCD1234F FY2026 abcde12345") == "ABCDEF1234G ABCD1234F FY2026 abcde12345"


def test_atom_feed_is_read():   # SYNTHETIC Atom document
    body = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>SYNTHETIC entry</title>'
            '<link href="https://www.sebi.gov.in/x.html"/><updated>2026-12-07T05:00:00Z</updated></entry></feed>')
    items, _ = sources.parse_rss(body, SRC["sebi_rss"])
    assert items[0]["published_ist"] == "2026-12-07T10:30:00+05:30"


def test_rss_with_bad_items_counts_them():   # SYNTHETIC
    body = ('<rss><channel><item><title>ok</title><link>https://www.sebi.gov.in/a</link><pubDate>04 Dec, 2026 +0530</pubDate></item>'
            '<item><title>bad date</title><link>https://www.sebi.gov.in/b</link><pubDate>soon</pubDate></item>'
            '<item><title>bad link</title><link>https://elsewhere.example/c</link><pubDate>04 Dec, 2026 +0530</pubDate></item>'
            '</channel></rss>')
    items, counts = sources.parse_rss(body, SRC["sebi_rss"])
    assert len(items) == 1 and counts["bad_date"] == 1 and counts["bad_link"] == 1


def test_not_xml_is_reader_error():
    with pytest.raises(sources.ReaderError):
        sources.parse_rss("<html>Access denied", SRC["sebi_rss"])
    with pytest.raises(sources.ReaderError):
        sources.parse_rss("Access denied", SRC["sebi_rss"])


# ---------- read_source (fetch + parse, never raises) ----------
def test_read_source_ok_failed_disabled():
    body = _read("sebi_rss_2026-12-07.xml")
    items, st = sources.read_source(SRC["sebi_rss"], http=lambda url: (200, {}, body))
    assert st["status"] == "ok" and st["items"] == 9 and st["newest_ist"] == "2026-12-04T00:00:00+05:30"

    def boom(url):
        raise net.HttpError(f"{url}: HTTP 403")
    items, st = sources.read_source(SRC["sebi_rss"], http=boom)
    assert items == [] and st["status"] == "failed" and "403" in st["error"]
    items, st = sources.read_source(SRC["sebi_rss"], http=lambda url: (200, {}, "<html>maintenance</html>"))
    assert st["status"] == "failed"
    items, st = sources.read_source(SRC["nse_rss_announcements"], http=lambda url: pytest.fail("disabled source fetched"))
    assert st["status"] == "disabled" and "BLOCKED" in st["error"]


# ---------- company mapping ----------
@pytest.fixture(scope="module")
def uni():
    return company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")


def test_full_name_in_text(uni):
    assert uni.find_in_text("Exemption Order in the matter of Centum Electronics Limited") == ["SYN_CENTUM"]
    assert uni.find_in_text("SEBI vs. Four Season Farms Ltd. and Others") == ["SYN_FOURS"]
    assert uni.find_in_text("Fire at Synthdelta Motors and Engines Ltd plant") == ["SYN_DELTA"]


def test_name_inside_a_longer_name_does_not_match(uni):
    # "Industries Limited" is a (SYNTHETIC) universe name; it must not match inside Kirloskar Ferrous Industries Limited
    assert uni.find_in_text("Exemption Order in the matter of Kirloskar Ferrous Industries Limited") == ["SYN_KIRLFER"]
    assert uni.find_in_text("Order on Acme Industries Limited") == []


def test_private_limited_is_not_the_listed_company(uni):
    assert uni.find_in_text("CIRP against Synthgamma Power Private Limited") == []


def test_resolve_paths(uni):
    r = company_map.resolve
    assert r(uni, symbol="syn_alpha")["symbols"] == ["SYN_ALPHA"]
    assert r(uni, symbol="NOTINUNI")["status"] == "unresolved"
    assert r(uni, symbol="NOTINUNI", company="Synthalpha Steel Ltd")["symbols"] == ["SYN_ALPHA"]
    assert r(uni, company="Synthalpha Steel")["symbols"] == ["SYN_ALPHA"]          # without the Limited suffix
    assert r(uni, subject="INTERNATIONAL AMUSEMENT LIMITED")["symbols"] == ["SYN_INTAMU"]
    assert r(uni, subject="BHARANI PROPERTIES AND DEVELOPERS PRIVATE LIMITED")["status"] == "unresolved"
    assert r(uni, company="Synthtwin Limited")["status"] == "unresolved"          # two symbols, one name: ambiguous
    assert r(None, text="anything")["status"] == "no_universe"


def test_universe_missing_file_and_bad_columns(tmp_path):
    assert company_map.Universe.load(tmp_path / "none.csv") is None
    bad = tmp_path / "bad.csv"
    bad.write_text("ticker,name\nA,B\n", encoding="utf-8")
    with pytest.raises(ValueError):
        company_map.Universe.load(bad)


# ---------- probe ----------
def _fake_fetch(url, proto):
    if "sebi" in url:
        return {"http": "200", "protocol": "2" if proto == "http2" else "1.1", "bytes": 10, "elapsed_s": 0.1,
                "curl_exit": 0, "error": None, "body": _read("sebi_rss_2026-12-07.xml")}
    return {"http": "000", "protocol": "0", "bytes": 0, "elapsed_s": 30.0, "curl_exit": 28,
            "error": "curl: (28) timed out", "body": ""}


def _fake_mcp(ep):
    return {"id": ep["id"], "url": ep["url"], "http": "200", "tools": ["get_bulk_quote", "get_corporate_actions"],
            "filings_like_tools": [], "ok": True, "error": None, "elapsed_s": 0.2}


def test_probe_records_every_source_and_protocol(monkeypatch):
    monkeypatch.setattr(probe.time, "sleep", lambda s: None)
    run, samples = probe.run_probe(CFG, fetch=_fake_fetch, mcp=_fake_mcp)
    assert len(run["rows"]) == sum(len(s["probe"]) for s in CFG["sources"])
    sebi = [r for r in run["rows"] if r["source"] == "sebi_rss"]
    assert all(r["parse_ok"] and r["items"] == 9 for r in sebi)
    nse = [r for r in run["rows"] if r["source"].startswith("nse_rss")]
    assert all(not r["parse_ok"] and r["parse_error"] == "no 2xx reply" for r in nse)
    assert set(samples) == {"sebi_rss"}
    for key in ("http", "protocol", "bytes", "items", "newest_ist", "parse_ok", "elapsed_s"):
        assert key in run["rows"][0]


_orig_run_probe = probe.run_probe


def test_probe_history_is_cumulative(monkeypatch, tmp_path):
    monkeypatch.setattr(probe.time, "sleep", lambda s: None)
    monkeypatch.setattr(probe, "run_probe", lambda cfg: _orig_run_probe(cfg, fetch=_fake_fetch, mcp=_fake_mcp))
    out = tmp_path / "out"
    assert probe.main(["--out-dir", str(out)]) == 0
    assert probe.main(["--out-dir", str(out), "--history", str(out / "probe_history.json")]) == 0
    hist = json.loads((out / "probe_history.json").read_text(encoding="utf-8"))
    assert len(hist["runs"]) == 2
    table = (out / "probe_table.txt").read_text(encoding="utf-8")
    assert "2 run(s)" in table and "sebi_rss                     http2   2/2" in table
    assert "nse_rss_announcements        http1.1 0/2" in table
    assert (out / "samples" / "sebi_rss.txt").exists()


def test_probe_samples_carry_no_personal_data():
    ibbi = probe.sample_text(_read("ibbi_public_announcements_2026-12-07.html"), SRC["ibbi_public_announcements"])
    rows = [json.loads(line) for line in ibbi.splitlines()]
    assert len(rows) == 4 and set(rows[0]) == {"title", "link", "published_ist", "subject"}
    assert "[name removed]" not in ibbi                      # applicant / professional columns are not kept
    rss = probe.sample_text('<rss><!-- 77, Some Street --><x>mail a.b@example.com PAN ABCDE1234F</x></rss>', SRC["sebi_rss"])
    assert "Some Street" not in rss and "@" not in rss and "ABCDE1234F" not in rss


# ---------- SHOULD-FIX 4 (review 8 Dec 2026): free-text resolution must not pin a related party's event ----------
def test_free_text_with_relation_cue_or_other_company_stays_unresolved():
    from redflags import company_map
    uni = company_map.Universe.load(Path(__file__).resolve().parent / "fixtures" / "redflags" / "SYNTHETIC_universe.csv")
    m = company_map.resolve(uni, text="Corporate Insolvency of NTPC Ltd. vendor XYZ Private Limited")
    assert m["status"] == "unresolved" and m["how"].split(":")[0] in ("RELATED_PARTY_CUE", "OTHER_COMPANY_NAMED")
    m = company_map.resolve(uni, text="SEBI order against Adani Enterprises Ltd. arm over disclosure lapses")
    assert m["status"] == "unresolved" and m["how"].startswith("RELATED_PARTY_CUE")
    m = company_map.resolve(uni, text="Corporate Insolvency Resolution Process of Synthunlisted Traders Pvt. Ltd., "
                                      "supplier to NTPC Limited")
    assert m["status"] == "unresolved"
    m = company_map.resolve(uni, text="Order in the matter of Synthalpha Steel Limited and Synthomega Traders Limited")
    assert (m["status"], m["symbols"], m["joint"]) == ("resolved", ["SYN_ALPHA"], True)          # last audit 1 (LA01-13): on both, SUSPECTED
    m = company_map.resolve(uni, text="Order in the matter of Synthomega Traders Limited on a loan of Synthalpha Steel Limited")
    assert m["status"] == "unresolved" and m["how"].startswith("OTHER_COMPANY_NAMED")
    # a plain listed-company title still resolves
    m = company_map.resolve(uni, text="Interim Order in the matter of NTPC Limited")
    assert m == {"symbols": ["SYN_NTPC"], "status": "resolved", "how": "full name in text",
                 "names": {"SYN_NTPC": "NTPC Limited"}}
    m = company_map.resolve(uni, text="SEBI vs. Four Season Farms Ltd. and Others (SEBI Spl Case No. 428/ 2014)")
    assert m["symbols"] == ["SYN_FOURS"]
    # IBBI's structured subject path is unchanged
    m = company_map.resolve(uni, text="vendor of NTPC Limited", subject="NTPC Limited")
    assert m["symbols"] == ["SYN_NTPC"] and m["how"] == "exact subject name"
