"""Daily headline feeds (engine/news/feeds.py, 9 Dec 2026). Offline only: SYNTHETIC RSS fixtures in
engine/tests/fixtures/news_feeds/ (every title starts "SYNTHETIC:"), never the network."""
from __future__ import annotations

import datetime as dt
import json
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
                                                   for d in cfg["dropped_feeds"]]}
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
        "https://www.thehindubusinessline.com/markets/feeder/default.rss", "https://www.ft.com/markets?format=rss",
        "https://news.google.com/rss/search?q=site:business-standard.com+when:1d&hl=en-IN&gl=IN&ceid=IN:en",
        "https://news.google.com/rss/search?q=site:financialexpress.com+when:1d&hl=en-IN&gl=IN&ceid=IN:en",
        "https://news.google.com/rss/search?q=site:moneycontrol.com+when:1d&hl=en-IN&gl=IN&ceid=IN:en",
    }
    assert {f["url"] for f in cfg["feeds"]} == proven
    assert cfg["asof"] == "2026-12-16"
    for f in cfg["feeds"]:
        assert f["proven_by"] == ("probe run 49745143629 2026-12-16" if f["id"] == "gnews_mc"
                                  else "probe run 48233071849 2026-12-09")
        assert f["route"] in ("direct", "google_news")
        # BS and FE are blocked from GitHub (403): only through Google News site search
        assert ("business-standard.com" not in f["url"] and "financialexpress.com" not in f["url"]) or \
            (f["route"] == "google_news" and f["url"].startswith("https://news.google.com/"))
    labels = {f["publisher"] for f in cfg["feeds"] if f["route"] == "google_news"}
    assert labels == {"BS via Google News", "FE via Google News", "Moneycontrol via Google News"}


def test_config_has_no_stale_feed(cfg):
    """NF-3 (G023, D103): the two Moneycontrol direct feeds (HTTP 200 but stale 9-12 Dec 2026) are gone from the
    config and from the weekly probe; Moneycontrol comes through Google News site search, which the probe checks."""
    dead = {"https://www.moneycontrol.com/rss/latestnews.xml", "https://www.moneycontrol.com/rss/marketreports.xml"}
    assert not dead & {f["url"] for f in cfg["feeds"]}
    assert dead == {d["url"] for d in cfg["dropped_feeds"]} and all(d["why"] and d["dropped"] for d in cfg["dropped_feeds"])
    probe = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "probe_sources.yml").read_text(encoding="utf-8")
    assert not any(u in probe for u in dead)
    assert "probe GNEWS_MC_1D \"https://news.google.com/rss/search?q=site:moneycontrol.com+when:1d" in probe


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
    ft = next(f for f in doc["feeds"] if f["id"] == "ft_markets")
    assert ft["status"] == "failed" and "not XML" in ft["error"]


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


# ---------------------------------------------------------------- google news
def test_google_news_label_suffix_link_and_site_filter(doc):
    bs = [i for i in doc["items"] if i["source"] == "BS via Google News"]
    assert len(bs) == 2
    assert all(not i["title"].endswith("Business Standard") for i in bs)
    beta = next(i for i in bs if "Beta Power" in i["title"])
    assert beta["link"].startswith("https://www.business-standard.com/")       # original article link found
    delta = next(i for i in bs if "Delta Finance" in i["title"])
    assert delta["link"].startswith("https://news.google.com/")              # no original link: Google's
    g = next(f for f in doc["feeds"] if f["id"] == "gnews_bs")
    assert g["skipped"] == {"dropped": 1}                                    # off-site item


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
             for s, f in (("ET", "et_markets"), ("Mint", "mint_markets"), ("BS via Google News", "gnews_bs"))]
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
