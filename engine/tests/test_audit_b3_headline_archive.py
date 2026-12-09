"""Audit batch 3 (9 Dec 2026), OPS-11: the headline archive is one file per date, and the evening run used to
overwrite the morning run's file. The day file now holds the whole day: a later run merges by canonical link.
Offline: SYNTHETIC RSS fixtures (engine/tests/fixtures/news_feeds/), never the network."""
from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path

import pytest

from news import feeds

FIX = Path(__file__).resolve().parent / "fixtures" / "news_feeds"
UNI = FIX / "universe_SYNTHETIC.csv"
IST = feeds.IST
MORNING = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)
EVENING = dt.datetime(2026, 12, 9, 19, 30, tzinfo=IST)
DATE = dt.date(2026, 12, 9)
NO_HOLIDAYS = {"dates": {}, "years": {2026}}
DAILY = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def cfg():
    return {**feeds.load_config(), "pause_between_feeds_s": 0}


@pytest.fixture(scope="module")
def mapper():
    return feeds.HeadlineMapper.from_files(UNI)


@pytest.fixture()
def morning(cfg, mapper):
    return feeds.run(cfg, date=DATE, now=MORNING, holidays=NO_HOLIDAYS, mapper=mapper, get=feeds._fixture_get(FIX))


def evening_doc(cfg, mapper, items):
    """The evening fetch: the feeds have rolled on and list only `items` (SYNTHETIC)."""
    first = cfg["feeds"][0]

    def get(feed):
        if feed["id"] != first["id"]:
            return feeds.synthetic_rss([])
        return feeds.synthetic_rss(items)
    return feeds.run(cfg, date=DATE, now=EVENING, holidays=NO_HOLIDAYS, mapper=mapper, get=get)


def test_evening_run_keeps_the_morning_headlines(tmp_path, cfg, mapper, morning):
    """Before: the evening file replaced the morning file; every morning headline the feeds no longer listed,
    and any SUSPECTED flag it carried, was gone."""
    p = feeds.write(morning, tmp_path, merge_existing=True)
    n_morning = len(morning["items"])
    assert n_morning > 3 and json.loads(p.read_text())["items"] == morning["items"]
    new = ("SYNTHETIC: evening headline that the morning never saw", "https://example.invalid/evening-1",
           EVENING - dt.timedelta(hours=1))
    eve = evening_doc(cfg, mapper, [new])
    assert len(eve["items"]) == 1
    feeds.write(eve, tmp_path, merge_existing=True)
    day = json.loads(p.read_text(encoding="utf-8"))
    assert feeds.validate_doc(day) == [] and feeds.load_day(tmp_path, "2026-12-09")[0] is not None
    titles = [i["title"] for i in day["items"]]
    assert len(day["items"]) == n_morning + 1 and titles[0] == new[0]              # newest first
    assert {i["title"] for i in morning["items"]} <= set(titles)
    assert day["counts"]["items"] == n_morning + 1 and day["counts"]["kept_from_earlier_runs"] == n_morning
    assert day["window"]["from_ist"] == morning["window"]["from_ist"] and day["window"]["to_ist"] == eve["window"]["to_ist"]
    assert day["generated_at_ist"] == eve["generated_at_ist"]
    assert [r["generated_at_ist"] for r in day["runs"]] == [morning["generated_at_ist"], eve["generated_at_ist"]]
    # the red-flag headlines of the morning are still there for the 7-day lookback
    assert feeds.redflag_items([day]) == feeds.redflag_items([morning]) or \
        {(x["symbol"], x["type"]) for x in feeds.redflag_items([morning])} <= {(x["symbol"], x["type"]) for x in feeds.redflag_items([day])}


def test_same_story_again_is_one_item_with_all_source_tags(tmp_path, cfg, mapper, morning):
    feeds.write(morning, tmp_path, merge_existing=True)
    old = morning["items"][0]
    tracked = old["link"] + ("&" if "?" in old["link"] else "?") + "utm_source=rss"     # same canonical link
    eve = evening_doc(cfg, mapper, [(old["title"], tracked, EVENING - dt.timedelta(hours=1))])
    eve["items"][0]["sources"] = ["SYNTHETIC-OTHER"]
    feeds.write(eve, tmp_path, merge_existing=True)
    day = json.loads((tmp_path / "news_feeds_2026-12-09.json").read_text(encoding="utf-8"))
    same = [i for i in day["items"] if feeds.canonical_url(i["link"]) == feeds.canonical_url(old["link"])]
    assert len(same) == 1 and len(day["items"]) == len(morning["items"])
    assert same[0]["link"] == tracked                                  # this run's copy wins
    assert set(same[0]["sources"]) >= set(old["sources"]) | {"SYNTHETIC-OTHER"}
    assert set(same[0]["feed_ids"]) >= set(old["feed_ids"])
    assert day["counts"]["kept_from_earlier_runs"] == len(morning["items"]) - 1


def test_a_failed_evening_fetch_does_not_wipe_the_morning(tmp_path, cfg, mapper, morning):
    feeds.write(morning, tmp_path, merge_existing=True)
    dead = feeds.run(cfg, date=DATE, now=EVENING, holidays=NO_HOLIDAYS, mapper=mapper,
                     get=feeds._fixture_get(tmp_path / "no_fixtures"))
    assert dead["status"] == "MISSING" and dead["items"] == []
    feeds.write(dead, tmp_path, merge_existing=True)
    day, err = feeds.load_day(tmp_path, "2026-12-09")
    assert err is None and day["status"] == "partial" and len(day["items"]) == len(morning["items"])
    st = feeds.status_entry(day, None, "2026-12-09")
    assert st["status"] == "ok" and f"{len(cfg['feeds'])} of {len(cfg['feeds'])} feeds failed" in st["error"]
    assert day["runs"][-1]["status"] == "MISSING"                      # the failed fetch stays on record


@pytest.mark.parametrize("old", [None, [], "text", {"kind": "something"}, {"date": "2026-12-08"}])
def test_merge_ignores_an_existing_file_that_is_not_a_valid_day_document(morning, old):
    assert feeds.merge_with_existing(morning, old) is morning


def test_merge_never_mixes_other_dates_or_synthetic_with_real(morning):
    other = copy.deepcopy(morning)
    other["date"] = "2026-12-08"
    assert feeds.merge_with_existing(morning, other) is morning
    syn = copy.deepcopy(morning)
    syn["synthetic"] = True
    assert feeds.merge_with_existing(morning, syn) is morning          # a real file never absorbs SYNTHETIC items
    assert feeds.merge_with_existing(syn, morning) is syn


def test_unreadable_day_file_is_replaced_not_a_crash(tmp_path, morning):
    (tmp_path / "news_feeds_2026-12-09.json").write_text("{cut")
    p = feeds.write(morning, tmp_path, merge_existing=True)
    assert json.loads(p.read_text())["items"] == morning["items"]


def test_plain_write_still_replaces(tmp_path, cfg, mapper, morning):
    feeds.write(morning, tmp_path)
    eve = evening_doc(cfg, mapper, [("SYNTHETIC: only this", "https://example.invalid/only", EVENING - dt.timedelta(hours=1))])
    feeds.write(eve, tmp_path)                                          # the dry run's own SYNTHETIC folder: no merge
    assert len(json.loads((tmp_path / "news_feeds_2026-12-09.json").read_text())["items"]) == 1


def test_cli_fetch_merges_with_the_file_in_the_checkout(tmp_path, capsys):
    args = ["fetch", "--out", str(tmp_path), "--date", "2026-12-09", "--fixtures", str(FIX), "--universe", str(UNI)]
    assert feeds.main(args + ["--now", "2026-12-09T10:30:00+05:30"]) == 0
    first = json.loads((tmp_path / "news_feeds_2026-12-09.json").read_text(encoding="utf-8"))
    capsys.readouterr()
    assert feeds.main(args + ["--now", "2026-12-09T19:30:00+05:30"]) == 0          # the same fixtures, later
    second = json.loads((tmp_path / "news_feeds_2026-12-09.json").read_text(encoding="utf-8"))
    assert len(second["runs"]) == 2 and {i["link"] for i in first["items"]} <= {i["link"] for i in second["items"]}
    assert second["window"]["to_ist"] == "2026-12-09T19:30:00+05:30"
    assert "news feeds" in capsys.readouterr().out
    # the workflow fetches into the checked-out branch folder, so the earlier file of the day is there to merge
    assert 'python engine/news/feeds.py fetch --out ".data/news-feeds/$D" --date "$D"' in DAILY
    assert DAILY.index("for b in market-data news-facts filings-facts paper-ledger news-feeds") < DAILY.index(
        "python engine/news/feeds.py fetch")
