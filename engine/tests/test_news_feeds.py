"""Daily headline feeds (engine/news/feeds.py, 9 Dec 2026). Offline only: SYNTHETIC RSS fixtures in
engine/tests/fixtures/news_feeds/ (every title starts "SYNTHETIC:"), never the network."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from news import feeds
from redflags import rules

FIX = Path(__file__).resolve().parent / "fixtures" / "news_feeds"
UNI = FIX / "universe_SYNTHETIC.csv"
IST = feeds.IST
NOW = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)
DATE = dt.date(2026, 12, 9)
NO_HOLIDAYS = {"dates": {}, "years": {2026}}


@pytest.fixture(scope="module")
def cfg():
    return {**feeds.load_config(), "pause_between_feeds_s": 0}


@pytest.fixture(scope="module")
def mapper():
    return feeds.HeadlineMapper.from_files(UNI)


@pytest.fixture(scope="module")
def doc(cfg, mapper):
    # the recorded fixture feeds of 9 Dec 2026 include moneycontrol_latest (dropped from the live config in NF-3,
    # G023): it stays in this test run as a fixture-only feed so the parser cases it carries are still covered
    fixture_cfg = {**cfg, "feeds": cfg["feeds"] + [{"id": d["id"], "publisher": "Moneycontrol", "url": d["url"],
                                                    "route": "direct", "proven_by": "fixture only"}
                                                   for d in cfg["dropped_feeds"] if d["id"].startswith("moneycontrol_")]}
    return feeds.run(fixture_cfg, date=DATE, now=NOW, holidays=NO_HOLIDAYS, mapper=mapper,
                     get=feeds._fixture_get(FIX))


def _by_title(doc, start):
    return [i for i in doc["items"] if i["title"].startswith(start)]


# ---------------------------------------------------------------- config
def test_config_lists_only_the_probed_feeds_with_proof(cfg):
    proven = {
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
        "https://economictimes.indiatimes.com/rssfeedsdefault.cms",
        "https://www.livemint.com/rss/markets", "https://www.livemint.com/rss/companies",
        "https://www.cnbctv18.com/commonfeeds/v1/cne/rss/market.xml",
        "https://www.cnbctv18.com/commonfeeds/v1/cne/rss/latest.xml",
        "https://www.thehindubusinessline.com/markets/feeder/default.rss",
    }
    rss = [f for f in cfg["feeds"] if f["id"] != "gdelt_india"]         # D261 (6): GDELT's index has its own tests below
    assert {f["url"] for f in rss} == proven and len(cfg["feeds"]) == len(rss) + 1
    assert cfg["asof"] == "2027-01-01"
    for f in rss:
        assert f["proven_by"] == "probe run 48233071849 2026-12-09"
        assert f["route"] == "direct"
        # BS and FE block GitHub (HTTP 403) and their Google News route was dropped (G255 (a), D144): no feed
        assert not any(h in f["url"] for h in ("business-standard.com", "financialexpress.com", "moneycontrol.com"))


def test_config_has_no_stale_feed(cfg):
    """NF-3 (G023, D103): the two Moneycontrol direct feeds (HTTP 200 but stale 9-12 Dec 2026) are gone from the
    config and from the weekly probe. G255 (a) (D144, 19 Dec 2026): its Google News route is dropped too, and the
    weekly probe no longer asks Google News (robots.txt disallows /rss/search)."""
    dead = {"https://www.moneycontrol.com/rss/latestnews.xml", "https://www.moneycontrol.com/rss/marketreports.xml"}
    assert not dead & {f["url"] for f in cfg["feeds"]}
    assert dead <= {d["url"] for d in cfg["dropped_feeds"]} and all(d["why"] and d["dropped"] for d in cfg["dropped_feeds"])
    probe = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "probe_sources.yml").read_text(encoding="utf-8")
    assert not any(u in probe for u in dead)
    assert "GNEWS_" not in probe and "news.google.com/rss" not in probe


def test_ft_is_out_everywhere(cfg):
    """D239 (Jay, 29 Dec 2026): a British newspaper is no source. Dropped on record, so its id cannot come back (G278)."""
    assert "ft_markets" in {d["id"] for d in cfg["dropped_feeds"]}
    assert not [f["id"] for f in cfg["feeds"] if "ft.com" in f["url"] or f["publisher"] == "FT"]
    sites = json.loads((REPO / "engine" / "config" / "web_sources.json").read_text(encoding="utf-8"))["sites"]
    assert not [s["id"] for s in sites if s["host"].endswith("ft.com")]
    for p in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        assert "ft.com" not in p.read_text(encoding="utf-8"), p.name


# ---------------------------------------------------------------- parse
def test_parse_rss_reads_items_and_cdata():
    items = feeds.parse_rss((FIX / "et_markets.xml").read_bytes())
    assert len(items) == 6
    assert items[0]["title"].startswith("SYNTHETIC: Synthetic Alpha Industries auditor resigns")
    assert items[0]["link"].startswith("https://economictimes.indiatimes.com/")
    assert items[4]["pubdate"] == ""


def test_iso_8859_1_feed_is_decoded():
    items = feeds.parse_rss((FIX / "moneycontrol_latest.xml").read_bytes())
    assert "café" in items[0]["title"] and "£" in items[0]["title"]


def test_html_block_page_is_a_failed_feed(doc):
    blocked = next(f for f in doc["feeds"] if f["id"] == "cnbctv18_market")
    assert blocked["status"] == "failed" and "not XML" in blocked["error"]


@pytest.mark.parametrize("raw, expect", [
    ("Tue, 08 Dec 2026 16:05:00 +0530", "2026-12-08T16:05:00+05:30"),
    ("Wed, 09 Dec 2026 03:50:00 GMT", "2026-12-09T09:20:00+05:30"),
    ("Wed, 09 Dec 2026 09:00:00 IST", "2026-12-09T09:00:00+05:30"),
    ("2026-12-09T04:00:00Z", "2026-12-09T09:30:00+05:30"),
])
def test_pubdate_normalised_to_ist(raw, expect):
    assert feeds.parse_pubdate(raw).isoformat() == expect


def test_unreadable_pubdate_is_none():
    assert feeds.parse_pubdate("sometime yesterday") is None
    assert feeds.parse_pubdate("") is None


# ---------------------------------------------------------------- window
def test_window_starts_at_the_previous_session_close():
    w = feeds.window(DATE, NOW, NO_HOLIDAYS)
    assert (w["from_ist"], w["to_ist"], w["previous_session"]) == \
        ("2026-12-08T15:30:00+05:30", "2026-12-09T10:30:00+05:30", "2026-12-08")


def test_window_skips_weekend_and_holiday():
    hol = {"dates": {dt.date(2026, 12, 4): "SYNTHETIC holiday"}, "years": {2026}}
    w = feeds.window(dt.date(2026, 12, 7), dt.datetime(2026, 12, 7, 10, 30, tzinfo=IST), hol)
    assert w["previous_session"] == "2026-12-03" and w["from_ist"] == "2026-12-03T15:30:00+05:30"


def test_items_outside_the_window_or_undated_are_dropped(doc):
    et = next(f for f in doc["feeds"] if f["id"] == "et_markets")
    assert et["items_parsed"] == 6 and et["items_in_window"] == 3
    assert et["skipped"] == {"no_date": 1, "outside_window": 2}
    titles = " ".join(i["title"] for i in doc["items"])
    assert "old headline" not in titles and "future" not in titles and "no date" not in titles
    lo, hi = (dt.datetime.fromisoformat(doc["window"][k]) for k in ("from_ist", "to_ist"))
    for it in doc["items"]:
        t = dt.datetime.fromisoformat(it["published_ist"])
        assert lo <= t <= hi and t.utcoffset() == dt.timedelta(hours=5, minutes=30)


# ---------------------------------------------------------------- dedupe
def test_same_link_in_two_feeds_is_one_item(doc):
    alpha = _by_title(doc, "SYNTHETIC: Synthetic Alpha Industries auditor")
    assert len(alpha) == 1 and alpha[0]["feed_ids"] == ["et_markets", "et_stocks"]


def test_near_identical_titles_across_publishers_merge_with_all_tags(doc):
    opens = [i for i in doc["items"] if "open flat" in i["title"]]
    assert len(opens) == 1
    assert opens[0]["sources"] == ["ET", "Mint"] and opens[0]["feed_ids"] == ["et_markets", "mint_markets"]
    assert doc["counts"]["items_in_window"] == 9 and doc["counts"]["items"] == 7


# ---------------------------------------------------------------- symbols
def test_symbol_mapping_is_conservative(doc, mapper):
    assert _by_title(doc, "SYNTHETIC: Synthetic Alpha Industries auditor")[0]["symbol"] == "SYNALPHA"
    assert _by_title(doc, "SYNTHETIC: Synthetic Gamma Motors and")[0]["symbol"] is None   # two companies
    assert _by_title(doc, "SYNTHETIC: Synthetic Epsilon")[0]["symbol"] == "SYNEPS"
    assert mapper.map("SYNTHETIC: Synthetic Alpha Industries arm Foo Private Limited defaults")[0] is None
    assert mapper.map("SYNTHETIC: subsidiary of Synthetic Alpha Industries in news")[0] is None


def test_real_master_aliases_and_ambiguity():
    m = feeds.HeadlineMapper.from_files()          # engine/config/universe/nifty500.csv + aliases + ambiguous
    assert m.map("SYNTHETIC: Infosys shares rise after deal win")[0] == "INFY"
    assert m.map("SYNTHETIC: L&T bags order")[0] == "LT"
    assert m.map("SYNTHETIC: Tata Motors shares slip")[0] is None                # AMBIGUOUS (TMCV / TMPV)
    assert m.map("SYNTHETIC: BSE Sensex ends higher")[0] is None                  # AMBIGUOUS (exchange)
    assert m.map("SYNTHETIC: infosys in lower case is not a name")[0] is None
    assert m.map("SYNTHETIC: CRISIL downgrades Infosys outlook")[0] == "INFY"     # rating agency is the actor


# ---------------------------------------------------------------- red flags
def test_red_flag_types_and_negation(doc):
    assert _by_title(doc, "SYNTHETIC: Synthetic Alpha Industries auditor")[0]["redflag_type"] == "auditor_resignation"
    assert _by_title(doc, "SYNTHETIC: Synthetic Beta Power denies")[0]["redflag_type"] is None     # negated
    assert _by_title(doc, "SYNTHETIC: Synthetic Epsilon")[0]["redflag_type"] is None               # "no pledge"
    assert _by_title(doc, "SYNTHETIC: Synthetic Delta")[0]["redflag_type"] == "debt_default_or_downgrade"
    assert feeds.redflag_type("SYNTHETIC: SEBI probe into manipulation in the scrip of X") is None


def test_headlines_are_suspected_only_never_confirmed():
    def resolve(**kw):
        return {"symbols": [kw["symbol"]], "status": "resolved", "how": "test"} if kw.get("symbol") else \
            {"symbols": [], "status": "unresolved", "how": "test"}
    t = "SYNTHETIC: Synthetic Alpha Industries auditor resigns"
    heads = [{"symbol": "SYNALPHA", "type": "auditor_resignation", "title": t, "source": s, "feed_id": f,
              "link": f"https://example.invalid/{f}", "published_ist": "2026-12-09T09:00:00+05:30"}
             for s, f in (("ET", "et_markets"), ("Mint", "mint_markets"), ("BusinessLine", "businessline_markets"))]
    res = rules.evaluate([], [], resolve, now=NOW, headline_items=heads)
    (g,) = res["groups"]
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False      # auditor resignation, yet never hard
    assert any("headline only" in r for r in g["reasons"])
    # a headline plus one newspaper is still one paper: SUSPECTED
    fact = {**rules.NEWSPAPER_FACT_EXAMPLE, "symbol": "SYNALPHA", "type": "guidance_cut",
            "summary": "SYNTHETIC: guidance cut reported.", "hard_event": False, "edition_date": "2026-12-09"}
    res = rules.evaluate([], [fact], resolve, now=NOW, headline_items=[{**heads[0], "type": "guidance_cut",
                                                                         "title": "SYNTHETIC: X cuts guidance"}])
    assert [g["level"] for g in res["groups"]] == [rules.SUSPECTED]
    # a headline next to a non-hard exchange filing (W6) does not lift the flag to CONFIRMED
    filing = {"type": "pledge_increase", "symbol": "SYNALPHA", "title": "SYNTHETIC: promoter pledge created",
              "link": "https://example.invalid/filing", "published_ist": "2026-12-09T09:00:00+05:30"}
    res = rules.evaluate([], [], resolve, now=NOW, filing_items=[filing],
                         headline_items=[{**heads[0], "type": "pledge_increase",
                                          "title": "SYNTHETIC: Synthetic Alpha promoter pledge rises"}])
    assert [g["level"] for g in res["groups"]] == [rules.SUSPECTED]
    assert {e["source_kind"] for e in res["groups"][0]["evidence"]} == {"official", "headline"}
    # a negated headline is ignored even if the file says otherwise (code decides)
    res = rules.evaluate([], [], resolve, now=NOW, headline_items=[{**heads[0], "title": "SYNTHETIC: auditor has not resigned"}])
    assert res["groups"] == [] and res["ignored"]


# ---------------------------------------------------------------- output safety
def test_no_description_or_body_is_stored(doc, tmp_path):
    p = feeds.write(doc, tmp_path)
    text = p.read_text(encoding="utf-8")
    assert "must never be stored" not in text and "description" not in text
    for it in json.loads(text)["items"]:
        assert set(it) <= set(feeds.ITEM_KEYS) and len(it["title"]) <= 200
    assert feeds.validate_doc(json.loads(text)) == []


def test_long_titles_are_cut_to_200_characters():
    assert len(feeds.clean_title("SYNTHETIC: " + "x" * 400)) == 200


def test_all_feeds_failed_is_missing_with_no_items(cfg, mapper, tmp_path):
    d = feeds.run(cfg, date=DATE, now=NOW, holidays=NO_HOLIDAYS, mapper=mapper, get=feeds._fixture_get(tmp_path))
    assert d["status"] == "MISSING" and d["items"] == [] and d["counts"]["failed"] == len(cfg["feeds"])
    st = feeds.status_entry(d, None, DATE.isoformat())
    assert st["status"] == "failed" and st["error"].startswith("MISSING")


def test_cli_fixture_mode_writes_the_dated_file(tmp_path):
    rc = feeds.main(["fetch", "--out", str(tmp_path), "--date", "2026-12-09", "--now", "2026-12-09T10:30:00+05:30",
                     "--fixtures", str(FIX), "--universe", str(UNI)])
    out = tmp_path / "news_feeds_2026-12-09.json"
    assert rc == 0 and out.exists()
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["schema_version"] == "news-feeds-1.0" and d["status"] == "partial" and d["synthetic"] is False


def test_engine_loader_refuses_missing_malformed_and_synthetic(tmp_path, doc):
    assert feeds.load_day(tmp_path, "2026-12-09")[1].startswith("MISSING")
    (tmp_path / "news_feeds_2026-12-09.json").write_text(json.dumps({**doc, "items": [{"title": "x", "body": "y"}]}))
    assert "rejected" in feeds.load_day(tmp_path, "2026-12-09")[1]
    (tmp_path / "2026-12-09").mkdir()
    (tmp_path / "2026-12-09" / "news_feeds_2026-12-09.json").write_text(json.dumps({**doc, "synthetic": True}))
    assert "SYNTHETIC" in feeds.load_day(tmp_path, "2026-12-09")[1]
    assert feeds.load_day(tmp_path, "2026-12-09", allow_synthetic=True)[0] is not None


def test_news_rows_show_source_time_link_and_suspected_level(doc):
    rows = feeds.news_rows(doc)
    assert len(rows) == len(doc["items"])
    for r in rows:
        assert r["kind"] == "headline" and r["source"] and r["link"] and r["published_ist"].endswith("+05:30")
    flagged = [r for r in rows if r.get("type")]
    assert flagged and all(r["redflag_level"] == "SUSPECTED" and r["symbol"] for r in flagged)
    assert {i["symbol"] for i in feeds.redflag_items([doc])} == {"SYNALPHA", "SYNBETA", "SYNDELTA"}


# ---------------------------------------------------------------- G255 (a): the Google News feeds are dropped
REPO = Path(__file__).resolve().parents[2]
GNEWS_IDS = {"gnews_bs", "gnews_fe", "gnews_mc"}


def test_g255_no_feed_on_google_news_and_the_three_are_in_dropped_feeds(cfg):
    """G255 (a), register D144 (19 Dec 2026): news.google.com/robots.txt disallows /rss/search for every bot and
    Google's terms forbid automated access against robots.txt, so the three feeds are dropped, with the verdict kept."""
    assert cfg["asof"] == "2027-01-01"
    assert not [f["id"] for f in cfg["feeds"] if feeds._host(f["url"]) == "news.google.com"]
    assert not GNEWS_IDS & {f["id"] for f in cfg["feeds"]}
    dropped = {d["id"]: d for d in cfg["dropped_feeds"]}
    assert GNEWS_IDS <= set(dropped)
    for i in GNEWS_IDS:
        d = dropped[i]
        assert d["dropped"] == "2026-12-19" and d["decision"] == "G255 (a), register D144"
        assert d["url"].startswith("https://news.google.com/rss/search?q=site:")
        assert "robots.txt" in d["why"] and "50200208220" in d["why"] and "Terms" in d["why"]
        assert d["terms"]["verdict"] == "FORBIDS"                   # the verdict stays on record
    for k in ("_note", "google_news_note", "terms_note"):
        assert "G255 (a)" in cfg[k], k
        assert not re.search(r"(come|comes|read|kept|stay)\b[^.]{0,40}(via|through) (the same )?Google News", cfg[k]), k


@pytest.mark.parametrize("bad, why", [
    ({"route": "direct", "url": "https://news.google.com/rss/search?q=site:example.invalid"}, "news.google.com"),
    ({"route": "direct", "url": "https://NEWS.google.com/rss/x"}, "news.google.com"),
    ({"route": "google_news", "url": "https://example.invalid/rss"}, "route"),
])
def test_g255_loader_refuses_a_google_news_feed_fail_closed(tmp_path, bad, why):
    good = {"id": "syn", "publisher": "SYNTHETIC", "url": "https://example.invalid/ok", "route": "direct",
            "proven_by": "fixture only"}
    p = tmp_path / "news_feeds.json"
    p.write_text(json.dumps({"feeds": [good, {**good, "id": "syn_bad", **bad}]}), encoding="utf-8")
    with pytest.raises(ValueError, match=why):
        feeds.load_config(p)


def test_g255_guard_is_host_and_route_based_so_mint_stays(cfg):
    """Mint's direct feeds carry verdict FORBIDS (site-wide robots / scraper clause; feed use itself not explicitly
    forbidden, kept by D32 as an open question). The guard therefore keys on the host and the route, not on the
    verdict: the real config still loads with both Mint feeds."""
    mint = {f["id"]: f["terms"]["verdict"] for f in cfg["feeds"] if f["publisher"] == "Mint"}
    assert mint == {"mint_markets": "FORBIDS", "mint_companies": "FORBIDS"}
    assert feeds.ROUTES == ("direct",)
    assert not hasattr(feeds, "google_news_item")              # the dead route code is gone (git history keeps it)
    assert "via Google News" not in feeds.__doc__


def test_g255_no_workflow_reads_news_google_com():
    for p in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        text = p.read_text(encoding="utf-8")
        assert "news.google.com" not in text, p.name
        assert "via Google News" not in text, p.name


def test_g255_web_sources_and_site_subtitle_tell_the_truth():
    ws = json.loads((REPO / "engine" / "config" / "web_sources.json").read_text(encoding="utf-8"))
    sites = {s["id"]: s for s in ws["sites"]}
    for sid in ("bs", "fe", "moneycontrol"):
        assert sites[sid]["rss_feed_ids"] == [], sid
    assert "via Google News" not in sites["bs"]["terms"]["feeds_clause"]
    gn = next(h for h in ws["feed_hosts"] if h["id"] == "gnews")
    assert gn["terms"]["verdict"] == "FORBIDS" and gn["robots"]["probe_run"] == "50200208220"
    assert "dropped 19 Dec 2026" in gn["terms"]["note"] and "G255 (a)" in gn["terms"]["note"] and "D144" in gn["terms"]["note"]
    html_text = (REPO / "website" / "index.html").read_text(encoding="utf-8")
    sub = re.search(r'data-term="headline_feeds">Today\'s headlines</span> <small>([^<]*)</small>', html_text).group(1)
    assert sub == "ET · Mint · CNBC-TV18 · BusinessLine"
    assert {f["publisher"] for f in feeds.load_config()["feeds"]} == {"ET", "Mint", "CNBC-TV18", "BusinessLine", "GDELT"}
    assert '<a href="https://www.gdeltproject.org/"' in html_text                       # its one condition: named, with a link (D261 (6))


# ---------------------------------------------------------------- 05-20 (audit 22 Dec 2026): headlines on the wrong company
@pytest.fixture(scope="module")
def real_mapper():
    return feeds.HeadlineMapper.from_files()


@pytest.mark.parametrize("title", [
    "India U-19 women win Asia Cup, refuse to receive champions trophy from ACC chief Naqvi",
    "ACC probes match-fixing fraud in U-19 Asia Cup",
    "LCC Projects shares rally 9% after bagging Rs 565 crore orders from Adani Cement and Ambuja Cements",
    "Stocks To Buy: Newly listed healthcare name falls even as JM Financial projects 35% upside",
    "HAL, BEML top defence stock picks ahead of Budget; 20 Tejas deliveries possible: Elara",
    "Analysts favour Astra Micro, HDFC AMC, Apar Industries, FACT & Emcure Pharma",
    "₹5 dividend, 3:1 bonus issue, 5:1 stock split: GAIL, Bosch, Bambino Agro among stocks to watch this week"])
def test_a_headline_about_something_else_or_several_companies_is_not_mapped(real_mapper, title):
    assert real_mapper.map(title)[0] is None, real_mapper.map(title)


@pytest.mark.parametrize("title,symbol", [
    ("ACC shares fall 4% as cement prices soften", "ACC"), ("Fire at ACC cement plant halts output", "ACC"),
    ("PTC Industries wins HAL order for aerospace-grade titanium alloy materials", "PTCIL"),
    ("BEML bags ₹284-crore Defence Ministry order for military vehicles", "BEML"),
    ("JM Financial shares slide after SEBI order", "JMFINANCIL"),
    ("Ambuja Cements wins Rs 500 crore order from NHAI", "AMBUJACEM")])
def test_a_headline_about_one_company_is_still_mapped(real_mapper, title, symbol):
    assert real_mapper.map(title)[0] == symbol, real_mapper.map(title)


# ---------------------------------------------------------------- D261 (6): GDELT's index of headlines (SYNTHETIC answers)
GDELT = {"articles": [
    {"url": "https://www.thehindubusinessline.com/a", "title": "Petronet issues fresh force majeure , shares fall 24 . 36 % to \u20b9 3 , 400", "seendate": "20261208T031500Z", "domain": "thehindubusinessline.com"},
    {"url": "https://www.businesstoday.in/b", "title": "Cupid expects Q3 revenue ( FY27 ) to rise", "seendate": "20261208T030000Z", "domain": "www.businesstoday.in"},
    {"url": "https://example.invalid/c", "title": "Infosys wins order", "seendate": "20261208T030000Z", "domain": "example.invalid"},
    {"url": "https://www.livemint.com/d", "title": "Infosys wins order", "seendate": "yesterday", "domain": "livemint.com"}, None]}


@pytest.fixture()
def gdelt(cfg):
    return next(f for f in cfg["feeds"] if f["id"] == "gdelt_india")


def test_gdelt_rows_are_read_cleaned_and_only_from_known_newsrooms(gdelt):
    rows = feeds.parse_gdelt(json.dumps(GDELT).encode(), gdelt["domains"])
    assert [(r["publisher"], r["title"]) for r in rows] == [
        ("BusinessLine", "Petronet issues fresh force majeure, shares fall 24.36% to \u20b93,400"), ("Business Today", "Cupid expects Q3 revenue (FY27) to rise"),
        ("Mint", "Infosys wins order")]
    assert feeds.parse_pubdate(rows[0]["pubdate"]).isoformat() == "2026-12-08T08:45:00+05:30" and rows[2]["pubdate"] == ""
    assert feeds.parse_gdelt(b"{}", gdelt["domains"]) == []
    for bad in (b"Please limit requests to one every 5 seconds", b"<html>", b'{"x": 1}'):
        with pytest.raises(feeds.FeedError):
            feeds.parse_gdelt(bad, gdelt["domains"])
    assert gdelt["terms"]["verdict"] == "ALLOWS" and gdelt["extra"] is True


def test_gdelt_in_a_run_names_the_newsroom_and_its_silence_is_no_fault(cfg, gdelt):
    now = dt.datetime(2026, 12, 8, 10, 0, tzinfo=feeds.IST)
    rss = feeds.synthetic_rss([("Infosys results today", "https://example.invalid/x", now)])

    def run(answer, other=rss):
        def get(f):
            x = answer if f["id"] == "gdelt_india" else other
            if isinstance(x, Exception):
                raise x
            return x
        return feeds.run({**cfg, "pause_between_feeds_s": 0}, date=now.date(), now=now, holidays=feeds.load_holidays(), mapper=feeds.HeadlineMapper.from_files(), get=get)
    d = run(json.dumps(GDELT).encode())
    assert feeds.validate_doc(d) == [] and d["status"] == "ok" and {"BusinessLine", "Business Today"} <= {s for i in d["items"] for s in i["sources"]}
    down = run(feeds.FeedError("HTTP 429"))
    assert down["status"] == "ok" and down["counts"]["failed"] == 1 and "HTTP 429" in down["feeds"][-1]["error"]
    assert run(json.dumps(GDELT).encode(), feeds.FeedError("down"))["status"] == "partial"
    assert run(feeds.FeedError("x"), feeds.FeedError("down"))["status"] == "MISSING"


@pytest.mark.parametrize("change", [{"format": "xml"}, {"domains": {}}, {"format": None}])
def test_a_feed_of_another_kind_is_refused(tmp_path, cfg, gdelt, change):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({**cfg, "feeds": [{**gdelt, **change}]}))
    with pytest.raises(ValueError, match="format"):
        feeds.load_config(p)
