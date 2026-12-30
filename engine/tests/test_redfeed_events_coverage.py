"""AR-N36 (Check 2, 16 Dec 2026; register D118 (9), gap G173): the case against's check 2 (RESULTS_SOON) may say
'no notice' (checked and clear) only after 60 days (30 until audit 1, P2-2) of a gap-free NSE board-meeting record. A day counts as read ONLY
when the file's Board Meetings feed state is `ok` or `quiet` AND the file carries an `events` list. A frozen feed
(`stale_source`), a failed / missing / unknown state, or a pre-NR-2 runner file without `events` (the live 17 Dec
2026 file was fetched at 19:21, before NR-2 merged) is not a read day - missing is never shown as clear.
SYNTHETIC files only (engine/decision/redfeed.py load_events)."""
from __future__ import annotations

import datetime as dt
import json

import pytest

import decision_helpers as H
from decision import case_against as ca
from decision import redfeed

NOW = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
ASOF = "2026-12-04"
NXT = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


def _file(root, day, *, bm_state="ok", events=True):
    """A runner file (proof route). events=False -> a pre-NR-2 file: no `events` / `events_skipped` keys at all."""
    p = root / "runner" / day / f"filings_{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema_version": "filings-facts-1.0", "kind": "nse_filing_facts", "date": day,
           "generated_at_ist": f"{day}T10:30:00+05:30", "mode": "runner_rss", "synthetic": False, "status": "OK",
           "feeds": {"Board Meetings": bm_state}, "items": [], "note": "SYNTHETIC test file"}
    if events:
        doc.update(events=[], events_skipped=[])
    p.write_text(json.dumps(doc), encoding="utf-8")


def _sessions():
    """Every NSE session in the 60 calendar days up to NOW (2026-10-08 .. 2026-12-07)."""
    out, d = [], dt.date(2026, 10, 8)
    while d <= NOW.date():
        if d.weekday() < 5 and d not in H.HOLIDAYS["dates"]:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def _check2(ev, note):
    row = {"symbol": "SYNA", "sector": "Capital Goods", "close": 1000.0, "close_asof": ASOF,
           "stop_reference": 820.0, "label": "BUY"}
    ctx = {"asof": ASOF, "red_flags": {}, "stock_news": {}, "news_overall": "READ", "edition": ASOF,
           "events": ev, "events_note": note, "next_sessions": NXT,
           "regime": {"state": "RISK_ON", "close": 25900.0, "ema200": 24000.0, "source": "NSE MCP index",
                      "asof": ASOF},
           "sector_counts": {"Capital Goods": 1}, "watchlist": {}, "stats": None, "stop_pct": 18.0}
    d = ca.case_against_detail(row, ctx)
    return [x["code"] for x in d["lines"]], {x["code"]: x["reason"] for x in d["skipped"]}


def test_stale_source_days_are_never_read_as_checked_and_clear(tmp_path):
    # the auditor's scratch case: every session with Board Meetings `stale_source` and `events: []`
    days = [(NOW.date() - dt.timedelta(days=i)).isoformat() for i in range(30)]    # 30 files, one per calendar day
    for day in days:
        _file(tmp_path, day, bm_state="stale_source")
    ev, info = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info["files"] == 30
    assert info["complete"] is False
    assert info["note"] and "stale_source" in info["note"]
    lines, skipped = _check2(ev, info["note"])
    assert "RESULTS_SOON" not in lines
    assert skipped.get("RESULTS_SOON") == info["note"]            # shown as not checked, never 'checked and clear'


@pytest.mark.parametrize("state", ["failed", "unknown_state", None])
def test_failed_missing_or_unknown_board_meetings_state_is_not_a_read_day(tmp_path, state):
    days = _sessions()
    for day in days:
        _file(tmp_path, day)
    p = tmp_path / "runner" / days[-1] / f"filings_{days[-1]}.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    if state is None:
        doc["feeds"] = {}
    else:
        doc["feeds"]["Board Meetings"] = state
    p.write_text(json.dumps(doc), encoding="utf-8")
    _ev, info = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info["complete"] is False and days[-1] in info["note"]


def test_a_pre_nr2_file_without_events_is_not_counted(tmp_path):
    # Board Meetings `ok` but no `events` key (the live 17 Dec 2026 runner file, fetched before NR-2 merged)
    days = _sessions()
    for day in days:
        _file(tmp_path, day, events=False)
    ev, info = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info["complete"] is False and info["cover_from"] is None
    assert "no events list" in info["note"]
    assert "RESULTS_SOON" in _check2(ev, info["note"])[1]
    # 29 sessions with events and the latest one pre-NR-2: still not complete, the gap day is named
    for day in days[:-1]:
        _file(tmp_path, day)
    _ev2, info2 = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info2["complete"] is False and days[-1] in info2["note"]
    # the gap in the middle of the record: the record runs only from the day after it
    _file(tmp_path, days[-1])
    _file(tmp_path, days[5], events=False)
    _ev3, info3 = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info3["complete"] is False and info3["cover_from"] == days[6]
    assert days[5] in info3["note"] and "no events list" in info3["note"]


def test_ok_and_quiet_days_with_an_events_list_still_count(tmp_path):
    # unchanged behaviour: `ok` + events [] and `quiet` + events [] are read days -> 'no notice' is checked and clear
    for i, day in enumerate(_sessions()):
        _file(tmp_path, day, bm_state="quiet" if i % 2 else "ok")
    ev, info = redfeed.load_events(tmp_path, NOW, mode="proof", holidays=H.HOLIDAYS)
    assert info["complete"] is True and info["note"] is None and ev == {}
    lines, skipped = _check2(ev, info["note"])
    assert "RESULTS_SOON" not in lines and "RESULTS_SOON" not in skipped
