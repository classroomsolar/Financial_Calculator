"""Audit 1, Part 02 (30 Dec 2026): findings P2-1 to P2-8. SYNTHETIC data, no network."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from decision import calendar as cal
from decision import case_against as ca
from decision import pipeline as pl
from decision import redfeed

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
