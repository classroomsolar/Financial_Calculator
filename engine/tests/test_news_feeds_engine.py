"""Headline feeds in the daily engine (9 Dec 2026): news[] rows, SUSPECTED-only red flags, MISSING status.
Offline: run_daily --dry-run (SYNTHETIC store) with a SYNTHETIC news-feeds folder."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import run_daily
import validate_latest_json
from news import feeds

NOW = "2026-12-09T10:30:00+05:30"
WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "daily_run.yml"


def _run(tmp_path, name, news_feeds_dir=None):
    out = tmp_path / f"{name}.json"
    argv = ["--dry-run", "--out", str(out), "--now", NOW]
    if news_feeds_dir is not None:
        argv += ["--news-feeds", str(news_feeds_dir)]
    assert run_daily.main(argv) == 0
    return json.loads(out.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("base"), "base")


def _feeds_doc(symbol, title, link="https://example.invalid/synthetic-flag"):
    item = {"source": "ET", "sources": ["ET", "Mint"], "feed_id": "et_markets", "feed_ids": ["et_markets", "mint_markets"],
            "title": title, "link": link, "published_ist": "2026-12-09T09:00:00+05:30", "symbol": symbol,
            "redflag_type": "auditor_resignation"}
    return {"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "date": "2026-12-09",
            "generated_at_ist": "2026-12-09T10:20:00+05:30", "status": "ok", "synthetic": True,
            "window": {"from_ist": "2026-12-08T15:30:00+05:30", "to_ist": "2026-12-09T10:20:00+05:30",
                       "previous_session": "2026-12-08", "rule": "test"},
            "feeds": [{"id": "et_markets", "publisher": "ET", "route": "direct", "url": "https://example.invalid/",
                       "proven_by": "test", "status": "ok", "error": None, "items_parsed": 1, "items_in_window": 1}],
            "counts": {}, "items": [item], "note": "SYNTHETIC"}


def test_dry_run_shows_synthetic_headlines_and_feed_status(baseline):
    heads = [n for n in baseline["news"] if n.get("kind") == "headline"]
    assert heads and all(h["title"].startswith("SYNTHETIC:") for h in heads)
    assert all(h["source"] and h["link"] and h["published_ist"].endswith("+05:30") for h in heads)
    st = baseline["pipeline_status"]["sources"]["news_feeds"]
    assert st["status"] == "ok" and st["items"] == len(heads)
    assert set(st["feeds"]) == {f["id"] for f in feeds.load_config()["feeds"]}
    assert not set(st["feeds"]) & {"gnews_bs", "gnews_fe", "gnews_mc"}          # G255 (a): dropped 19 Dec 2026


def test_g255_business_standard_status_no_longer_claims_a_google_news_route(baseline):
    err = baseline["pipeline_status"]["sources"]["rss_business_standard"]["error"]
    assert "HTTP 403" in err and "G255 (a)" in err and "D144" in err and "dropped" in err
    assert "come via Google News" not in err and "gnews_bs)" not in err


def test_headline_red_flag_blocks_the_buy_as_suspected_only(baseline, tmp_path):
    buy = next(w["symbol"] for w in baseline["watchlist"] if w["decision"] == "BUY")
    d = tmp_path / "nf"
    feeds.write(_feeds_doc(buy, f"SYNTHETIC: {buy} auditor resigns citing missing information"), d)
    doc = _run(tmp_path, "flag", d)
    rows = [r for r in doc["red_flags"] if r["symbol"] == buy]
    assert len(rows) == 1 and rows[0]["level"] == "SUSPECTED" and rows[0]["type"] == "auditor_resignation"
    assert rows[0]["hard_event"] is False and rows[0]["link"] == "https://example.invalid/synthetic-flag"
    assert {e["source_kind"] for e in rows[0]["evidence"]} == {"headline"}
    w = next(x for x in doc["watchlist"] if x["symbol"] == buy)
    assert w["decision"] != "BUY"
    assert not any(a["symbol"] == buy and a["action"] in ("BUY", "SELL") for a in doc["actions"])
    head = next(n for n in doc["news"] if n.get("kind") == "headline" and n["symbol"] == buy)
    assert head["redflag_level"] == "SUSPECTED" and head["also_reported_by"] == ["ET", "Mint"]
    assert validate_latest_json.validate(doc, require_version="2.1") == []


# ---------------------------------------------------------------- AS-45: private-looking text in one news link
PRIVATE = {"email": "jane.roe@example.org", "pan": "ABCDE1234F", "upi": "shop.one@paytm",        # made up
           # G361: the same with the @ written as %40, as links do (once and twice encoded)
           "email_40": "jane.roe%40example.org", "email_2540": "jane.roe%2540example.org", "upi_40": "shop.one%40paytm"}


@pytest.mark.parametrize("kind", sorted(PRIVATE))
def test_as45_a_bad_news_link_drops_the_item_never_the_list_or_the_red_flag(baseline, tmp_path, kind):
    buy = next(w["symbol"] for w in baseline["watchlist"] if w["decision"] == "BUY")
    nf = _feeds_doc(buy, f"SYNTHETIC: {buy} auditor resigns citing missing information",
                    link=f"https://example.invalid/story/{PRIVATE[kind]}/a")
    nf["items"].append({**nf["items"][0], "title": "SYNTHETIC: another headline", "symbol": None, "redflag_type": None,
                        "link": "https://example.invalid/good"})
    d = tmp_path / "nf"
    feeds.write(nf, d)
    doc = _run(tmp_path, "bad_link", d)                            # was: exit 1, no list that day
    assert validate_latest_json.validate(doc, require_version="2.1") == []
    assert PRIVATE[kind] not in json.dumps(doc)
    t = doc["todays_list"]
    assert t["buy"] or t["watch"]
    assert [n["link"] for n in doc["news"] if n.get("kind") == "headline"] == ["https://example.invalid/good"]
    assert not any(n["symbol"] == buy for n in doc["news"])
    # counted, with the reason, in the source's own status entry
    st = doc["pipeline_status"]["sources"]
    assert st["news_feeds"]["status"] == "ok" and st["news_feeds"]["rows_left_out"] == 1
    assert "1 headline(s) left out" in st["news_feeds"]["error"]
    before = baseline["pipeline_status"]["sources"]["red_flags_loader"]["cleaned"]["links_removed"]      # RBI's inner pages
    assert st["red_flags_loader"]["cleaned"]["links_removed"] == before + 2          # the flag's own link and its evidence link
    # the flag itself stays and still blocks the buy; only its link is gone
    row = next(r for r in doc["red_flags"] if r["symbol"] == buy and r["type"] == "auditor_resignation")
    assert row["level"] == "SUSPECTED" and row["link"] is None and row["evidence"][0].get("link") is None
    assert row["title"].startswith("SYNTHETIC:") and row["evidence"][0]["source"] == "ET"
    w = next(x for x in doc["watchlist"] if x["symbol"] == buy)
    assert w["decision"] != "BUY" and "auditor_resignation" in w["triage_inputs"]["red_flags"]
    assert any(a["symbol"] == buy and a["action"] == "WATCH" for a in doc["actions"])


def test_as45_a_title_that_starts_with_a_link_is_redacted(baseline, tmp_path):
    """sanitize() left every text that starts with https:// alone, so such a title still stopped the list."""
    buy = next(w["symbol"] for w in baseline["watchlist"] if w["decision"] == "BUY")
    d = tmp_path / "nf"
    feeds.write(_feeds_doc(buy, f"https://example.invalid/a {PRIVATE['email']} auditor resigns"), d)
    doc = _run(tmp_path, "bad_title", d)
    assert PRIVATE["email"] not in json.dumps(doc)
    head = next(n for n in doc["news"] if n.get("kind") == "headline" and n["symbol"] == buy)
    assert head["title"] == "https://example.invalid/a [removed] auditor resigns"
    assert "rows_left_out" not in doc["pipeline_status"]["sources"]["news_feeds"]


@pytest.mark.parametrize("text,want", [
    ("https://example.invalid/a?u=jane.roe%40example.org auditor resigns", "https://example.invalid/a?u=[removed] auditor resigns"),
    ("See https://example.invalid/a?u=jane.roe%2540example.org now", "See https://example.invalid/a?u=[removed] now")])
def test_g361_an_encoded_address_in_a_text_is_redacted_so_the_list_still_goes_out(text, want):
    """G361: what the check now refuses in a text (never under `link`) must be taken out before, or one title stops the list."""
    from decision import latest21
    assert latest21.sanitize({"title": text})["title"] == want
    assert not latest21.refused_text(want)


def test_g361_ordinary_percent_signs_and_encoded_links_stay_as_they_are():
    from decision import latest21
    for text in ("Profit up 12%40 bps", "GST at 5%, 12% and 18%", "https://example.invalid/%40channel/story-1", "Up 5%20 and 7%25",
                 "https://example.invalid/a%20b?x=%E2%82%B9500&id=1234567890123", "https://example.invalid/S%26P-500?at=10%3A30"):
        assert not latest21.refused_text(text), text
        assert latest21.sanitize({"title": text, "link": text}) == {"title": text, "link": text}


def test_as45_a_bad_filing_link_goes_and_the_confirmed_flag_stays(baseline, tmp_path):
    """The NSE filing's own link enters red_flags, stock_news.filings and filing_ref: the link goes, no row does."""
    import datetime as dt
    from redflags import filings as rf_filings
    buy = next(w["symbol"] for w in baseline["watchlist"] if w["decision"] == "BUY")
    link = f"https://nsearchives.nseindia.com/corporate/{PRIVATE['pan']}.pdf"
    item = {"symbol": buy, "company": f"{buy} Limited", "type": "auditor_resignation", "link": link,
            "title": f"{buy} - resignation of statutory auditor", "published_ist": "2026-12-09T09:10:00+05:30",
            "summary": "The statutory auditor resigned (SYNTHETIC).", "source": "NSE-RSS Announcements"}
    ff = tmp_path / "ff" / "2026-12-09"
    ff.mkdir(parents=True)
    (ff / "filings_2026-12-09.json").write_text(json.dumps(rf_filings.build_doc(
        "2026-12-09", [item], {"Announcements": "ok"}, dt.datetime.fromisoformat(NOW))), encoding="utf-8")
    d = tmp_path / "nf"
    feeds.write(_feeds_doc(buy, f"SYNTHETIC: {buy} auditor resigns citing missing information"), d)
    out = tmp_path / "filing.json"
    assert run_daily.main(["--dry-run", "--out", str(out), "--now", NOW, "--news-feeds", str(d),
                           "--filings-facts", str(tmp_path / "ff")]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert validate_latest_json.validate(doc, require_version="2.1") == [] and PRIVATE["pan"] not in json.dumps(doc)
    row = next(r for r in doc["red_flags"] if r["symbol"] == buy and r["type"] == "auditor_resignation")
    assert row["level"] == "CONFIRMED" and row["link"] is None
    assert [e.get("link") for e in row["evidence"] if e["source_kind"] == "headline"] == \
        ["https://example.invalid/synthetic-flag"]                             # a good link beside it is kept
    assert row["filing_match"] == "NONE" and row["filing_match_reason"] == "LINKER_FAILED"
    filings = doc["stock_news"]["symbols"][buy]["filings"]
    assert len(filings) == 1 and filings[0]["link"] is None and filings[0]["title"].startswith(buy)
    assert doc["pipeline_status"]["sources"]["filings_link"]["status"] == "ok"


@pytest.mark.parametrize("kind", sorted(PRIVATE))
def test_as45_the_privacy_check_itself_is_not_looser(baseline, kind):
    """Private-looking text that is already in the document still fails the validator and the publish gate."""
    import copy
    bad = PRIVATE[kind]
    places = {"disclaimer": lambda d: d.update(disclaimer=f"Ask {bad} for more"),
              "watchlist": lambda d: d["watchlist"][0].update(name=f"Name {bad}"),
              "red flag link": lambda d: d["red_flags"][0].update(link=f"https://example.invalid/{bad}"),
              "news link": lambda d: d["news"][0].update(link=f"https://example.invalid/{bad}"),
              "view": lambda d: d["newspaper_views"][0].update(summary=f"Said {bad}")}
    for place, put in places.items():
        doc = copy.deepcopy(baseline)
        put(doc)
        assert any("value at" in e for e in validate_latest_json.validate(doc, require_version="2.1")), place
        assert run_daily.publish_gate(doc)[0], place


def test_missing_feeds_are_shown_missing_and_the_run_passes(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    doc = _run(tmp_path, "missing", empty)
    st = doc["pipeline_status"]["sources"]["news_feeds"]
    assert st["status"] == "failed" and st["error"].startswith("MISSING")
    assert not [n for n in doc["news"] if n.get("kind") == "headline"]


def test_workflow_fetches_feeds_without_failing_the_run_and_archives_them():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "engine/news/feeds.py fetch" in text
    assert "--news-feeds .data/news-feeds" in text
    assert "refs/heads/news-feeds" in text
    fetch = text[text.index("name: Fetch daily headline feeds"):]
    fetch = fetch[:fetch.index("- name:", 10)]
    assert "continue-on-error: true" in fetch
