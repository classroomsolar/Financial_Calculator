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
