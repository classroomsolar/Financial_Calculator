"""Step 3 stage 2: newspaper facts (branch news-facts) + official red flags into the 07:30 run.
SYNTHETIC facts and feeds only; never market evidence."""
import copy
import datetime as dt
import json
import re

import pytest

from decision_helpers import ENGINE, NOW, RF_CFG, env, run
from sources.nse_mcp import IST
import loaders as bl  # OH-3: load_red_flags moved from build_latest
from decision import calendar as cal, latest21, newsfeed, redfeed, scorecard, synthetic
from news import validate as news_validate


@pytest.fixture(scope="module")
def syn(tmp_path_factory):
    return env(tmp_path_factory.mktemp("news"))


def test_synthetic_facts_files_pass_the_2b_schema():
    for doc in (synthetic.facts_doc("2026-12-07"), synthetic.facts_doc("2026-12-01", older=True)):
        assert news_validate.validate_def(doc, "facts_file") == []


def test_newspapers_section_counts_items_and_names_papers(syn):
    doc, rep, err = newsfeed.load_day(syn["news"], "2026-12-07")
    assert err is None
    s = newsfeed.newspapers_section("2026-12-07", doc, rep, err)
    assert [p["paper"] for p in s["papers"]] == ["FE", "ET", "Mint", "BS"]
    by = {p["paper"]: p for p in s["papers"]}
    assert by["Mint"]["status"] == "PARTIAL" and by["FE"]["name"] == "Financial Express"
    assert by["ET"]["items_extracted"] == 4 and by["FE"]["items_extracted"] == 4      # red flag, call, view, market


def test_missing_facts_file_is_not_run_never_a_crash(tmp_path, syn):
    doc, rep, err = newsfeed.load_day(syn["news"], "2026-12-08")
    assert doc is None and "no facts file for 2026-12-08" in err
    s = newsfeed.newspapers_section("2026-12-08", doc, rep, err)
    assert {p["status"] for p in s["papers"]} == {"NOT_RUN"} and not newsfeed.any_paper_read(s)
    assert newsfeed.status_entry("2026-12-08", doc, rep, err)["status"] == "failed"
    doc, rep, err = newsfeed.load_day(None, "2026-12-08")                   # branch not checked out at all
    assert doc is None and "not available" in err


def test_report_without_facts_shows_the_readers_statuses(tmp_path):
    day = "2026-12-07"
    d = tmp_path / day
    d.mkdir()
    papers = [{"paper": p, "status": st, "pages_total": None, "pages_read": 0, "pages_unconfirmed": [], "note": None}
              for p, st in (("FE", "MISSING"), ("ET", "FAILED"), ("Mint", "MISSING"), ("BS", "READ"))]
    (d / f"run_report_{day}.json").write_text(json.dumps({"papers": papers}))
    doc, rep, err = newsfeed.load_day(tmp_path, day)
    s = newsfeed.newspapers_section(day, doc, rep, err)
    assert [p["status"] for p in s["papers"]] == ["MISSING", "FAILED", "MISSING", "FAILED"]   # READ without facts


def test_wrong_kind_or_date_is_rejected(tmp_path):
    day = "2026-12-07"
    synthetic.write_facts(tmp_path, day, {**synthetic.facts_doc(day), "date": "2026-12-06"})
    doc, rep, err = newsfeed.load_day(tmp_path, day)
    assert doc is None and "not a news-facts-1.0 facts file" in err


def test_views_map_to_the_contract(syn):
    doc, _, _ = newsfeed.load_day(syn["news"], "2026-12-07")
    v = {x["id"]: x for x in newsfeed.views_for_day(doc, HOL)}
    c = v["ET-p5-call-1"]
    assert (c["kind"], c["symbol"], c["resolved"], c["call"], c["target"], c["stop_loss"]) == \
        ("STOCK_CALL", "SYN012", True, "SELL", 90.0, 140.0)
    # G251: published 07:05 on Mon 7 Dec -> the 09:15 open that day is after publication
    assert c["tracked_from"] == "VWAP of 2026-12-07, the first session after publication" and c["source_id"] == "b-example--example-securities"
    u = v["Mint-p7-call-1"]
    assert u["symbol"] is None and u["resolved"] is False and u["tracked_from"] is None   # never guessed
    assert v["FE-p3-view-1"]["kind"] == "SECTOR_VIEW" and v["BS-p2-macro-1"]["kind"] == "MACRO"
    assert v["BS-p4-news-1"]["symbol"] == "SYN033"
    assert not any(x["kind"] == "RED_FLAG" for x in v.values())               # red flags go to red_flags (C4)
    assert all(len(x["summary"].split()) <= 40 for x in v.values())


def test_call_enum_mapping_keeps_the_original():
    doc = copy.deepcopy(synthetic.facts_doc("2026-12-07"))
    doc["items"]["stock_calls"][0]["fact"]["action"] = "ADD"
    doc["items"]["stock_calls"][1]["fact"]["action"] = "AVOID"
    v = newsfeed.views_for_day(doc, HOL)
    assert (v[0]["call"], v[0]["call_text"]) == ("ACCUMULATE", "ADD")
    assert (v[1]["call"], v[1]["call_text"]) == (None, "AVOID")
    calls = newsfeed.calls_from([("2026-12-07", doc)])
    assert [c["direction"] for c in calls] == [1, -1, 1]


@pytest.mark.parametrize("stances,expect", [(["BULLISH"], "POSITIVE"), (["BEARISH", "NEUTRAL"], "NEGATIVE"),
                                            (["BULLISH", "BEARISH"], "CAUTIOUS"), (["MIXED"], "CAUTIOUS"),
                                            (["NEUTRAL", "NOT_STATED"], "NEUTRAL")])
def test_market_outlook_rule(stances, expect):
    doc = copy.deepcopy(synthetic.facts_doc("2026-12-07"))
    tmpl = doc["items"]["market_views"][0]
    doc["items"]["market_views"] = [dict(tmpl, fact=dict(tmpl["fact"], stance=s)) for s in stances]
    mo = newsfeed.market_outlook(doc)
    assert mo["stance"] == expect and len(mo["summary"].split()) <= 40 and mo["papers"] == ["FE"]
    assert newsfeed.market_outlook({"items": {"market_views": []}}) is None


def test_market_outlook_summary_ends_at_a_sentence_end():
    """Audit 9 Dec 2026 (WEB-14): with 13 long market views the old summary was cut at 40 words in the middle of its
    closing sentence ("... on Sensex. Context"). It is now whole sentences within 40 words and 320 characters, the
    views left out counted as "and N more"; latest21.sanitize therefore never clips it."""
    doc = copy.deepcopy(synthetic.facts_doc("2026-12-07"))
    tmpl = doc["items"]["market_views"][0]
    texts = ["Indian equities - largecaps and midcaps versus smallcaps", "Indian equities (FII flows, large caps)",
             "US stocks (S&P 500, Nasdaq)", "Sensex", "Nifty"] + [f"market number {i}" for i in range(8)]
    doc["items"]["market_views"] = [dict(tmpl, fact=dict(tmpl["fact"], market_text=t)) for t in texts]
    s = newsfeed.market_outlook(doc)["summary"]
    assert s.startswith("13 market view(s) today: ") and s.endswith(". Context only (D19).")
    assert len(s.split()) <= newsfeed.MAX_WORDS and len(s) <= newsfeed.OUTLOOK_SUMMARY_CHARS == latest21.TEXT_LIMITS["summary"]
    assert re.search(r"; and \d+ more\. Context only \(D19\)\.$", s)             # the views left out are counted
    assert latest21.sanitize({"summary": s}, latest21.TEXT_LIMITS)["summary"] == s   # not clipped again
    # one very long phrase: the views are dropped rather than cut
    doc["items"]["market_views"] = [dict(tmpl, fact=dict(tmpl["fact"], market_text="word " * 60))]
    assert newsfeed.market_outlook(doc)["summary"] == "1 market view(s) today. Context only (D19)."
    # a short list is unchanged in wording
    doc["items"]["market_views"] = [dict(tmpl, fact=dict(tmpl["fact"], market_text="Sensex", stance="BULLISH"))]
    assert newsfeed.market_outlook(doc)["summary"] == "1 market view(s) today: FE bullish on Sensex. Context only (D19)."


def test_market_outlook_reason_says_why_there_is_none():
    assert "the reader has not published them" in latest21.market_outlook_reason("2026-12-07", False)
    assert latest21.market_outlook_reason("2026-12-07", True) == \
        "No market view in the papers of 2026-12-07: the reader extracted no market view item."
    for txt in (latest21.market_outlook_reason("2026-12-07", f) for f in (True, False)):
        assert len(txt) <= 300 and latest21.sanitize(txt) == txt


def test_sector_views_expire_after_60_sessions():
    doc = synthetic.facts_doc("2026-12-07")
    sv = newsfeed.sector_views([("2026-12-07", doc)], 60, lambda d: 0)
    assert {(x["sector"], x["industry"], x["view"]) for x in sv} == \
        {("Financial Services", "Banks", "NEGATIVE"), ("Information Technology", None, "POSITIVE")}
    assert newsfeed.sector_views([("2026-12-07", doc)], 60, lambda d: 60) == []


def _rf(syn, docs, fail=(), now=NOW):
    return redfeed.build(RF_CFG, now=now, universe_csv=syn["universe"], facts_docs=docs,
                         http=synthetic.official_http(now, fail=fail))


def test_newspaper_only_flags_reach_the_loader_and_block_buys(syn, tmp_path):
    docs = [d for _, d in newsfeed.load_window(syn["news"], "2026-12-07", 31)]
    assert len(docs) == 2                                                    # today + 6 days ago (lookback 30)
    doc, summary = _rf(syn, docs)
    assert doc["newspaper_link_mode"] == "nse_quote" and doc["newspaper_only"] == []
    rows = {(r["symbol"], r["type"]): r for r in redfeed.rows_for_latest(doc)}
    flag = rows[("SYNFLAG", "auditor_resignation")]
    assert flag["level"] == "CONFIRMED" and flag["evidence"][0]["paper"] == "ET"       # hard event, one paper
    assert flag["link"] == "https://www.nseindia.com/get-quotes/equity?symbol=SYNFLAG"
    assert rows[("SYNSUSP", "pledge_increase")]["level"] == "SUSPECTED"                 # 6-day-old BS item still counts
    assert rows[("SYN099", "sebi_or_regulator_order")]["level"] == "CONFIRMED"         # official interim order
    assert rows[("SYN105", "sebi_or_regulator_order")]["level"] == "SUSPECTED"         # RBI monetary penalty (minor)
    assert rows[("SYN100", "guidance_cut")]["level"] == "SUSPECTED"
    p = tmp_path / "rf.json"
    p.write_text(json.dumps(doc))
    events, news, st = bl.load_red_flags(p, NOW, 96)
    assert st["status"] == "ok" and {"SYNFLAG", "SYNSUSP", "SYN099", "SYN105", "SYN100"} <= set(events)
    assert summary["official_ok"] == ["sebi_rss", "rbi_press_releases", "ibbi_public_announcements"]


def test_two_papers_on_different_days_confirm(syn):
    d1, d2 = synthetic.facts_doc("2026-12-03", older=True), synthetic.facts_doc("2026-12-07", older=True)
    d2["items"]["red_flags"][0]["source"]["paper"] = "FE"
    d2["items"]["red_flags"][0]["id"] = "FE-p6-flag-1"
    doc, _ = _rf(syn, [d1, d2])
    r = {(x["symbol"], x["type"]): x for x in redfeed.rows_for_latest(doc)}[("SYNSUSP", "pledge_increase")]
    assert r["level"] == "CONFIRMED" and "BS, FE" in r["reasons"][0]


def test_official_source_down_is_a_status_not_a_crash(syn):
    doc, summary = _rf(syn, [], fail=("sebi_rss", "rbi_press_releases", "ibbi_public_announcements"))
    assert summary["official_ok"] == [] and doc["items"] == []
    st = redfeed.pipeline_entries(doc, summary)
    assert st["red_flags_official"]["status"] == "failed" and st["red_flags_sebi_rss"]["status"] == "failed"
    assert "SYNTHETIC outage" in st["red_flags_sebi_rss"]["error"]


def test_old_flag_leaves_the_lookback(syn):
    old = (NOW.date() - dt.timedelta(days=40)).isoformat()
    doc, _ = _rf(syn, [synthetic.facts_doc(old, older=True)])
    assert not any(r["symbol"] == "SYNSUSP" for r in redfeed.rows_for_latest(doc))


def test_rows_for_latest_follow_contract_c3(syn):
    doc, _ = _rf(syn, [synthetic.facts_doc("2026-12-07")])
    for r in redfeed.rows_for_latest(doc):
        assert r["evidence"] and all(e["source_kind"] in ("official", "newspaper") and e["source"]
                                     for e in r["evidence"])
        assert "sources" not in r and r["level"] in ("SUSPECTED", "CONFIRMED") and r["effect"]
    contract = json.loads((ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text())
    assert set(contract["properties"]["red_flags"]["items"]["properties"]["type"]["enum"]) >= \
        {r["type"] for r in redfeed.rows_for_latest(doc)}


def test_reader_status_entry_levels():
    doc = synthetic.facts_doc("2026-12-07")
    assert newsfeed.status_entry("2026-12-07", doc, None, None)["status"] == "stale"          # Mint PARTIAL
    allread = dict(doc, papers=[dict(p, status="READ") for p in doc["papers"]])
    assert newsfeed.status_entry("2026-12-07", allread, None, None)["status"] == "ok"
    none = dict(doc, papers=[dict(p, status="NOT_RUN") for p in doc["papers"]])
    assert newsfeed.status_entry("2026-12-07", none, None, None)["status"] == "failed"


# ---------------------------------------------------------------- B2-4, G028: Saturday's facts are the edition
SAT = dt.datetime(2026, 12, 12, 12, 23, tzinfo=IST)        # the real run that ignored Saturday's papers (run 48931440147)
FRI_ASOF = dt.date(2026, 12, 11)


def _sat_env(tmp_path, days=("2026-12-11", "2026-12-12")):
    """SYNTHETIC facts for the given days. The flag in the newest day is the stand-in for the real YES Bank item
    (the synthetic universe has no YESBANK, so the stand-in symbol is SYNFLAG; nothing here is market evidence)."""
    e = env(tmp_path, now=SAT, asof=FRI_ASOF, facts=False)
    for d in days:
        synthetic.write_facts(e["news"], d, synthetic.facts_doc(d))
    return e


def test_saturday_facts_are_the_edition(tmp_path):
    """G028: facts for Fri 11 and Sat 12 Dec exist; the Saturday 12:23 run reads Saturday's, not Friday's."""
    e = _sat_env(tmp_path)
    res = run(e, now=SAT, mode="morning")
    doc = res["doc"]
    assert doc["pipeline_status"]["sources"]["newspaper_reader"]["asof"] == "2026-12-12"     # the edition
    flags = [r for r in doc["red_flags"] if r["symbol"] == "SYNFLAG"]          # stand-in for the YES Bank flag
    assert flags and flags[0]["evidence"][0]["edition_date"] == "2026-12-12"


def test_weekday_holiday_uses_the_newest_edition_on_or_before_it():
    """G028 (Step 12): "weekday" reads "NSE session day". Fri 25 Dec 2026 is an NSE holiday (frozen list):
    no file for it -> Thursday's edition; a hand-started file for it -> its own day. A session day with no file
    is today (news MISSING, honest); a Saturday with no list given keeps the old Friday rule."""
    from decision_helpers import HOLIDAYS
    assert cal.edition_date("2026-12-25", ["2026-12-23", "2026-12-24"], HOLIDAYS) == dt.date(2026, 12, 24)
    assert cal.edition_date("2026-12-25", ["2026-12-24", "2026-12-25"], HOLIDAYS) == dt.date(2026, 12, 25)
    assert cal.edition_date("2026-12-25", [], HOLIDAYS) == dt.date(2026, 12, 24)                # nothing: Thursday
    assert cal.edition_date("2026-12-28", ["2026-12-24"], HOLIDAYS) == dt.date(2026, 12, 28)    # session day, no file
    assert cal.edition_date("2026-12-12", ["2026-12-11", "2026-12-12"], HOLIDAYS) == dt.date(2026, 12, 12)
    assert cal.edition_date("2026-12-13", ["2026-12-11", "2026-12-12"], HOLIDAYS) == dt.date(2026, 12, 12)
    assert cal.edition_date("2026-12-12") == dt.date(2026, 12, 11)                              # unchanged default


def test_non_session_day_never_reads_an_older_edition_than_the_last_session():
    """G028 review: if Friday's reader failed, Saturday must not read Thursday's papers as current. Only editions from
    the last session day up to today count; otherwise the last session day itself (news MISSING if it has no file)."""
    from decision_helpers import HOLIDAYS
    assert cal.edition_date("2026-12-12", ["2026-12-10"], HOLIDAYS) == dt.date(2026, 12, 11)    # Friday, not Thursday
    assert cal.edition_date("2026-12-13", ["2026-12-10"], HOLIDAYS) == dt.date(2026, 12, 11)
    assert cal.edition_date("2026-12-12", ["2026-12-10", "2026-12-11"], HOLIDAYS) == dt.date(2026, 12, 11)
    assert cal.edition_date("2026-12-25", ["2026-12-23"], HOLIDAYS) == dt.date(2026, 12, 24)    # holiday Friday


HOL = {"status": "ok", "years": [2026], "dates": {dt.date(2026, 12, 25): "Christmas"}}   # load_holidays keys are dates


def _call_doc(published):
    doc = copy.deepcopy(synthetic.facts_doc("2026-12-07"))
    doc["generated_at_ist"] = published
    return doc


def test_g251_tracked_from_names_the_scorecard_session_never_next_open():
    """G251 (Dec10, D109, D132): tracked_from names the session scorecard.first_session_after_publication picks."""
    cases = [("2026-12-07T10:03:00+05:30", "2026-12-08"),        # read at 10:03 -> T+1
             ("2026-12-07T09:14:59+05:30", "2026-12-07"),        # before the 09:15 open -> the edition day
             ("2026-12-07T09:15:00+05:30", "2026-12-08"),        # at the open is not before it
             ("2026-12-24T10:00:00+05:30", "2026-12-28"),        # skips the 25 Dec holiday and the weekend
             ("2026-12-07T04:33:00+00:00", "2026-12-08"),        # 10:03 IST written in UTC
             (None, "2026-12-08"),                               # no time -> the session after the edition date
             ("not a time", "2026-12-08")]
    for pub, want in cases:
        doc = _call_doc(pub)
        if pub and pub.startswith("2026-12-24"):
            doc["date"] = "2026-12-24"
        rows = [r for r in newsfeed.views_for_day(doc, HOL) if r["kind"] == "STOCK_CALL" and r["symbol"]]
        assert rows, pub
        for r in rows:
            assert r["tracked_from"] == f"VWAP of {want}, the first session after publication", (pub, r)
            assert "next open" not in r["tracked_from"]
        cal = [d for d in ("2026-12-07", "2026-12-08", "2026-12-24", "2026-12-28")]
        assert scorecard.first_session_after_publication(cal, doc["date"], pub) == want, pub


def test_g251_unresolved_or_directionless_calls_stay_untracked():
    v = {x["id"]: x for x in newsfeed.views_for_day(_call_doc("2026-12-07T10:03:00+05:30"), HOL)}
    assert v["Mint-p7-call-1"]["tracked_from"] is None                   # unresolved: never guessed


def test_g251_views_for_day_rejects_the_old_next_open_argument():
    import pytest
    with pytest.raises(TypeError):
        newsfeed.views_for_day(_call_doc(None), "2026-12-07")


def test_one_of_three_official_feeds_is_partial_not_read():
    """Audit 02-5: SEBI and RBI down, IBBI read. Rule S7 still lets the run buy, but the list must not say 'READ' or
    'Red flags: clear' for a check that was not done."""
    from decision import todays_list as tl
    doc = {"sources": {k: {"status": s, "items": 0} for k, s in (("sebi_rss", "failed"), ("rbi_press_releases", "failed"),
                                                                 ("ibbi_public_announcements", "ok"))}, "counts": {}}
    summary = {"official_enabled": list(doc["sources"]), "official_ok": ["ibbi_public_announcements"], "newspaper_files": 1,
               "filings": {"state": "OK", "latest": "2026-12-21"}, "archive": {"state": "OK"}}
    e = redfeed.pipeline_entries(doc, summary)
    assert e["red_flags_official"]["status"] == "ok" and e["red_flags_official"]["failed_feeds"] == ["SEBI", "RBI"]
    ns = tl.news_status({"date": "2026-12-21", "papers": []}, None, e["red_flags_nse_filings_facts"], e["red_flags_official"])
    assert next(x for x in ns["sources"] if x["source"] == "OFFICIAL_RED_FLAGS")["status"] == "PARTIAL"
    assert ns["official_failed_feeds"] == ["SEBI", "RBI"] and "not read today: SEBI, RBI." in ns["note"]
    inp = tl.check_inputs({"watchlist": [{"symbol": "X", "rank": 1}], "pipeline_status": {"sources": e}}, "X", ns)
    pill = next(p for p in tl.checks_passed(inp)["pills"] if p["id"] == "RED_FLAGS")
    assert pill == {"id": "RED_FLAGS", "state": "NOT_CHECKED",
                    "text": "Red flags: none found, but not checked today at SEBI, RBI"}
    # a flag that WAS found keeps its own pill; every feed read = as before
    assert next(p for p in tl.checks_passed({**inp, "red_flag": "SUSPECTED"})["pills"] if p["id"] == "RED_FLAGS")["state"] == "WARN"
    summary["official_ok"] = summary["official_enabled"]
    e = redfeed.pipeline_entries(doc, summary)
    ns = tl.news_status({"date": "2026-12-21", "papers": []}, None, e["red_flags_nse_filings_facts"], e["red_flags_official"])
    assert ns["official_failed_feeds"] == [] and "official_failed" not in tl.check_inputs({"watchlist": []}, "X", ns)
    # no source answered at all (papers were read, so S7 does not block): not checked, all three named
    ns = tl.news_status({"date": "2026-12-21", "papers": []}, None, {"state": "OK"}, {"status": "failed"})
    assert ns["official_failed_feeds"] == ["SEBI", "RBI", "IBBI"]
