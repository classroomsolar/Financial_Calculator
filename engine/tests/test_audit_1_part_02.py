"""Audit 1, Part 02 (30 Dec 2026): findings P2-1 to P2-8. SYNTHETIC data, no network."""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

import decision_helpers as H
import test_decision_rules as T
import validate_latest_json as V
from algo import live
from decision import calendar as cal
from decision import case_against as ca
from decision import newsfeed
from decision import pipeline as pl
from decision import redfeed, rules
from decision import todays_list as tl

HOL = cal.load_holidays()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


# ---------------------------------------------------------------- P2-1, P2-2: the results meeting
def _event(sym, meeting, feed):
    return {"symbol": sym, "company": sym, "kind": "RESULTS", "meeting_date": meeting, "date_text": meeting,
            "link": f"https://nsearchives.nseindia.com/corporate/{sym}.xml", "feed_date": f"{feed}T18:00:00+05:30",
            "source": "NSE-RSS Board Meetings", "summary": "SYNTHETIC"}


def _record(root, first, last, events=(), skipped=()):
    d = dt.date.fromisoformat(first)
    while d <= dt.date.fromisoformat(last):
        if cal.is_session(d, HOL):
            day = d.isoformat()
            p = root / day / f"filings_{day}.json"
            p.parent.mkdir(parents=True)
            p.write_text(json.dumps({
                "schema_version": "filings-facts-1.0", "kind": "nse_filing_facts", "date": day, "generated_at_ist": f"{day}T19:00:00+05:30",
                "mode": "runner_rss", "synthetic": False, "status": "OK", "feeds": {"Board Meetings": "ok"}, "items": [], "note": "SYNTHETIC",
                "events": [e for e in events if e["feed_date"][:10] == day], "events_skipped": [s for s in skipped if s["feed_date"][:10] == day]}),
                encoding="utf-8")
        d += dt.timedelta(days=1)
    return root


def _check(root, sym, asof):
    """Check 2 on the list made from the close of `asof` -> (lines, skipped reasons, info)."""
    now = dt.datetime.fromisoformat(cal.next_session(asof, HOL).isoformat() + "T08:50:00+05:30")
    ev, info = redfeed.load_events(root, now, mode="source", holidays=HOL)
    out, sk = [], []
    ca._check2(sym, {}, {"events": ev, "next_sessions": pl._case_sessions(asof, HOL), "events_note": info["note"], "asof": asof}, out, sk)
    return out, [x["reason"] for x in sk], info


@pytest.mark.parametrize("asof,session", [("2027-01-14", 2), ("2027-01-15", 1), ("2027-01-11", 5), ("2027-01-08", None), ("2027-01-18", None)])
def test_a_meeting_on_a_saturday_counts(tmp_path, asof, session):
    """Sat 16 Jan 2027 (HDFC Bank): the price can first move on Mon 18 Jan, and that session gives the number."""
    root = _record(tmp_path, "2026-12-17", "2027-01-20", [_event("HDFCBANK", "2027-01-16", "2026-12-22")])
    out, _sk, _info = _check(root, "HDFCBANK", asof)
    if session is None:
        assert out == []
    else:
        assert out[0]["code"] == "RESULTS_SOON" and out[0]["number"] == session and "2027-01-16" in out[0]["text"]


def test_a_meeting_on_a_holiday_counts(tmp_path):
    hol = next(d for d in sorted(HOL["dates"]) if str(d).startswith("2027") and dt.date.fromisoformat(str(d)).weekday() < 5)
    hol = dt.date.fromisoformat(str(hol))
    before = hol - dt.timedelta(days=1)
    while not cal.is_session(before, HOL):
        before -= dt.timedelta(days=1)
    first = hol - dt.timedelta(days=20)
    while not cal.is_session(first, HOL):
        first += dt.timedelta(days=1)
    root = _record(tmp_path, first.isoformat(), cal.next_session(before, HOL).isoformat(), [_event("ABC", hol.isoformat(), first.isoformat())])
    assert _check(root, "ABC", before.isoformat())[0][0]["number"] == 1


@pytest.mark.parametrize("sym,notice,meeting,asof", [
    ("LALPATHLAB", "2026-12-24", "2027-02-02", "2027-02-01"), ("CIPLA", "2026-12-21", "2027-01-22", "2027-01-21"),
    ("HINDALCO", "2026-12-22", "2027-02-12", "2027-02-11")])
def test_a_notice_is_kept_until_its_meeting(tmp_path, sym, notice, meeting, asof):
    root = _record(tmp_path, "2026-12-17", meeting, [_event(sym, meeting, notice)])
    out, _sk, _info = _check(root, sym, asof)
    assert [x["code"] for x in out] == ["RESULTS_SOON"] and out[0]["number"] == 1


def test_no_notice_is_clear_only_after_a_record_as_long_as_the_earliest_notices(tmp_path):
    assert ca.SETTINGS["events_cover_days"] >= 52                       # Hindalco: 22 Dec 2026 for 12 Feb 2027
    root = _record(tmp_path, "2026-12-17", "2027-03-01")
    assert _check(root, "ABC", "2027-01-29")[1] and not _check(root, "ABC", "2027-01-29")[2]["complete"]
    assert _check(root, "ABC", "2027-02-25")[1] == [] and _check(root, "ABC", "2027-02-25")[2]["complete"]


def test_an_undated_notice_is_named_as_long_as_the_record_must_reach(tmp_path):
    s = {"symbol": "ABC", "company": "ABC Limited", "reason": "NO_DATE_IN_TEXT", "feed_date": "2026-12-22T18:00:00+05:30", "link": "https://nsearchives.nseindia.com/corporate/x.pdf"}
    root = _record(tmp_path, "2026-12-17", "2027-03-01", skipped=[s])
    assert "no meeting date" in _check(root, "ABC", "2027-01-08")[1][0]
    assert _check(root, "ABC", "2027-02-25")[1] == []


# ---------------------------------------------------------------- the whole engine on made-up data
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return H.run(H.env(tmp_path_factory.mktemp("p02")))["doc"]


def _list(doc):
    t = doc["todays_list"]
    return tl.build(doc, mode="morning", finished_ist=t["published_ist"], stock_news=doc.get("stock_news"), themes_by_symbol={},
                    news=t["news_status"], verdict=tl.load_verdict())


# ---------------------------------------------------------------- P2-3: the algo engine failed
def test_a_buy_row_names_the_exit_signals_that_nobody_checked(built):
    d = copy.deepcopy(built)
    d["algo"], _, d["pipeline_status"]["sources"]["algo_engine"] = live.not_available(d["data_asof"], "algo engine error: ValueError: x")
    d["todays_list"] = {**d["todays_list"], **_list(d)}
    rows = d["todays_list"]["buy"] + [r for r in d["todays_list"]["watch"] if r.get("not_good_enough")]
    assert d["todays_list"]["buy"] and all("ALGO_EXIT" in [k["code"] for k in r["case_against_skipped"]] for r in rows)
    assert not [e for e in V.validate(d, "2.1") if "algo" in e.lower() or "case_against" in e]
    d["todays_list"]["buy"][0]["case_against_skipped"] = [k for k in d["todays_list"]["buy"][0]["case_against_skipped"] if k["code"] != "ALGO_EXIT"]
    assert any("does not name ALGO_EXIT" in e for e in V.validate(d, "2.1"))


def test_nothing_is_named_when_the_algo_engine_worked(built):
    d = copy.deepcopy(built)
    d["algo"]["status"] = "OK"
    assert all("ALGO_EXIT" not in [k["code"] for k in r.get("case_against_skipped") or []] for r in _list(d)["buy"])


# ---------------------------------------------------------------- P2-5: a paper without a facts file was not read
@pytest.mark.parametrize("status", ["READ", "PARTIAL"])
def test_a_paper_without_a_facts_file_is_failed(status):
    rep = {"papers": [{"paper": "BS", "status": status, "pages_read": 10, "pages_total": 20}]}
    s = newsfeed.newspapers_section("2026-12-30", None, rep, "facts file failed its check")
    assert s["papers"][[p["paper"] for p in s["papers"]].index("BS")]["status"] == "FAILED" and not newsfeed.any_paper_read(s)


# ---------------------------------------------------------------- P2-7: the tax delay holds back the rank exit only
@pytest.mark.parametrize("price,weekly,want", [(240.0, True, [("WATCH", "D22f"), ("TRIM", "D22d")]), (240.0, False, [("TRIM", "D22d")]),
                                                (130.0, True, [("WATCH", "D22f")])])
def test_the_trim_goes_ahead_beside_the_tax_delay(price, weekly, want):
    entry = next(d for d in T.S if d >= "2025-12-20")
    ps = T.FakeStore({"AAA": T.flat(len(T.S) - T.S.index(entry), lambda i, k: 100.0 if i == 0 else price)})
    st = {"cash": 880000.0, "pending": [], "positions": {"AAA": {"entry_date": entry, "invested_inr": 50000.0, "fraction": 1.0, "order_id": "x",
                                                                "raw_open": None, "sector": "Power"}}}
    a, o = rules.decide(T.ctx(ps=ps, rows={"AAA": T.row("AAA", 45)}, state=st, weekly=weekly))
    assert sorted((x["action"], x["rule"]) for x in a) == sorted(want) and [x["side"] for x in o] == [x for x, _ in want if x == "TRIM"]
