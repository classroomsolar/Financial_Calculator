"""B4-8 (D37): the health check's reader line in Claude-free mode (engine/ops/health_report.py with the dated switch
news_reader.json "reader_expected"). Fixtures only: no network, no git."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from ops import health_report as H

IST = H.IST
CFG = Path(__file__).resolve().parents[1] / "config" / "news_reader.json"


def switch(last="2027-01-05", claude_free=False):
    return {"ok": True, "last_expected_day": dt.date.fromisoformat(last), "claude_free": claude_free, "note": None}


ON_TIME = switch()                                          # the dated switch of the Claude reader (D37)
# news_reader.json mode -> the last day its reader is expected: the Claude reader ends with the paid plan, the Gemini
# reader (from GR-4, D93) has no end (G226: the last date there is)
LAST_DAY = {"claude_session": "2027-01-05", "gemini_script": "9999-12-31"}


# the Claude filings step's own dates (until RU-3): these tests are about the reader line, not the runner's filings route
ROUTE = {"ok": True, "note": None, "routes": [{"name": "claude_filings_step", "first_day": dt.date(2026, 12, 17),
                                                 "last_expected_day": dt.date(2027, 1, 5)}]}


def rec_for(today: dt.date, prev: dt.date, runs, reader_switch, h=11, m=30, filings=None):
    """A full record at today h:m IST where every other check is good (store, evening run, tag, morning list).
    filings: filings-facts runs.log lines (default none: MISSING - red inside the NF-1 G012 filings route)."""
    P, T = prev.isoformat(), today.isoformat()
    logs = [{"date": T, "run_id": "10", "file": f"{T}_10.txt", "status": "success", "mode": "evening", "data_asof": P},
            {"date": T, "run_id": "11", "file": f"{T}_11.txt", "status": "success", "mode": "morning", "data_asof": P}]
    latest = {"generated_at_ist": f"{T}T10:38:00+05:30", "data_asof": P, "red_flags": [],
              "todays_list": {"built_by_mode": "morning", "published_ist": f"{T}T10:38:00+05:30", "status": "FINAL",
                              "counts": {"buy": 1, "watch": 2}, "news_status": {"filings_state": "MISSING"}},
              "pipeline_status": {"sources": {"constants_expiry": {"expired": []}}}}
    now = dt.datetime.combine(today, dt.time(h, m), IST)
    return H.build(now, expected=prev, holidays=set(), logs=logs, runs=runs,
                   manifest={"target_session": P, "pending": [], "no_bar_for_target": [], "no_bar_limit": 15},
                   md_subject="market data VERIFIED-OK run 1", latest=latest, run_status={"status": "NONE"},
                   tags={f"ledger-{P}"}, trigger="test", filings=filings or [], filings_route=ROUTE,
                   reader_switch=reader_switch)


def run(day: dt.date, status: str):
    return [{"date": day.isoformat(), "status": status, "kind": "claude_session", "at": "x"}]


def reader_ops(rec):
    return [p for p in rec["problems"] if p["check"] == "reader"]


D_LAST, D_PREV_LAST = dt.date(2027, 1, 5), dt.date(2027, 1, 4)      # Tue (last expected day), Mon
D_JAN6, D_JAN5 = dt.date(2027, 1, 6), dt.date(2027, 1, 5)           # Wed, its expected session Tue
D_FEB1, D_JAN29 = dt.date(2027, 2, 1), dt.date(2027, 1, 29)         # Mon, its expected session Fri


def test_repo_switch_is_dated_sourced_and_off_by_default():
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    assert cfg["mode"] == "gemini_script"                    # GR-4 (D93, D142): the evening of Wed 23 Dec 2026
    blk = cfg["reader_expected"]
    assert blk["last_expected_day"] == LAST_DAY[cfg["mode"]] and blk["claude_free"] is False      # mode and end move together
    assert "D37" in blk["source"] and "B4-8" in blk["source"] and blk["why"]
    assert H.load_reader_switch(CFG) == switch(last=LAST_DAY[cfg["mode"]])


@pytest.mark.parametrize("day,prev", [(D_JAN6, D_JAN5), (D_FEB1, D_JAN29), (dt.date(2030, 6, 4), dt.date(2030, 6, 3))])
def test_g226_the_gemini_reader_is_expected_with_no_end_date(day, prev):
    """After GR-4 a weekday without a news-facts line stays RED for ever: at the 10:45 check and at the 10:31 alert."""
    sw = switch(last=LAST_DAY["gemini_script"])
    rec = rec_for(day, prev, [], sw)
    assert not rec["ok"] and [p["class"] for p in reader_ops(rec)] == ["OPERATIONAL"]
    slot = H.build_reader_slot(dt.datetime.combine(day, dt.time(10, 31), IST), runs=[], holidays=set(), reader_switch=sw,
                               list_years={day.year})
    assert slot["operational"] == 1
    gemini = [{"date": day.isoformat(), "status": "PARTIAL", "kind": "gemini_script", "at": f"{day}T10:21:00+05:30"}]
    assert rec_for(day, prev, gemini, sw)["ok"]


@pytest.mark.parametrize("day,prev", [(dt.date(2026, 12, 11), dt.date(2026, 12, 10)), (D_LAST, D_PREV_LAST)])
@pytest.mark.parametrize("runs", ["missing", "FAILED"])
def test_on_or_before_the_last_day_a_missing_reader_is_operational_as_today(day, prev, runs):
    rec = rec_for(day, prev, [] if runs == "missing" else run(day, "FAILED"), ON_TIME)
    assert not rec["ok"] and [p["class"] for p in reader_ops(rec)] == ["OPERATIONAL"]
    assert rec["checks"]["reader"]["state"] == "PROBLEM" and rec["checks"]["reader"]["claude_free"] is False
    assert not any("Claude-free" in n for n in rec["notes"])


def test_before_the_last_day_pending_and_no_papers_unchanged():
    assert rec_for(D_LAST, D_PREV_LAST, [], ON_TIME, h=10, m=0)["checks"]["reader"]["state"] == "PENDING"
    filed = [{"date": D_LAST.isoformat(), "status": "OK", "failed": []}]   # 5 Jan is inside the filings route (G012)
    rec = rec_for(D_LAST, D_PREV_LAST, run(D_LAST, "NO_PAPERS"), ON_TIME, filings=filed)
    assert rec["ok"] and rec["checks"]["reader"]["state"] == "NO_PAPERS" and "NO_PAPERS" in rec["notes"][0]


@pytest.mark.parametrize("day,prev", [(D_JAN6, D_JAN5), (D_FEB1, D_JAN29)])
@pytest.mark.parametrize("status", [None, "FAILED", "NO_PAPERS"])
def test_after_the_last_day_a_missing_or_failed_reader_is_a_note_only(day, prev, status):
    rec = rec_for(day, prev, run(day, status) if status else [], ON_TIME)
    assert rec["ok"] and rec["operational"] == 0 and not reader_ops(rec)
    r = rec["checks"]["reader"]
    assert r["state"] == "CLAUDE_FREE" and r["claude_free"] is True and r["last_expected_day"] == "2027-01-05"
    note = [n for n in rec["notes"] if "Claude-free mode (D37)" in n]
    assert len(note) == 1 and "newspapers MISSING, expected" in note[0] and day.isoformat() in note[0]
    if status:
        assert f"last status {status}" in note[0]


def test_after_the_last_day_before_the_due_time_is_claude_free_not_pending():
    rec = rec_for(D_JAN6, D_JAN5, [], ON_TIME, h=9, m=0)
    assert rec["ok"] and rec["checks"]["reader"]["state"] == "CLAUDE_FREE"


@pytest.mark.parametrize("status", ["READ", "OK", "PARTIAL"])
def test_a_successful_reader_after_the_date_is_reported_ok(status):
    rec = rec_for(D_FEB1, D_JAN29, run(D_FEB1, status), ON_TIME)
    assert rec["ok"] and rec["checks"]["reader"]["state"] == "OK" and rec["checks"]["reader"]["last_status"] == status
    assert not any("Claude-free" in n for n in rec["notes"])


def test_claude_free_switch_on_earlier_gives_a_note():
    day, prev = dt.date(2026, 12, 11), dt.date(2026, 12, 10)
    rec = rec_for(day, prev, [], switch(claude_free=True))
    assert rec["ok"] and rec["checks"]["reader"]["state"] == "CLAUDE_FREE"
    assert any("Claude-free mode (D37)" in n and "claude_free switch on" in n for n in rec["notes"])


def test_moving_the_date_later_keeps_the_reader_expected():
    rec = rec_for(D_FEB1, D_JAN29, [], switch(last="2027-03-31"))
    assert not rec["ok"] and rec["checks"]["reader"]["state"] == "PROBLEM"


@pytest.mark.parametrize("content", [None, "{not json", json.dumps({"mode": "claude_session"}),
                                     json.dumps({"reader_expected": {"last_expected_day": "6 Jan"}}),
                                     json.dumps({"reader_expected": {"last_expected_day": "2027-01-05",
                                                                     "claude_free": "yes"}})])
def test_missing_or_unreadable_switch_fails_safe_to_todays_behaviour(tmp_path, content):
    p = tmp_path / "news_reader.json"
    if content is not None:
        p.write_text(content, encoding="utf-8")
    sw = H.load_reader_switch(p)
    assert sw["ok"] is False and "failing safe" in sw["note"]
    for day, prev in ((D_JAN6, D_JAN5), (D_FEB1, D_JAN29)):          # even after the date: the reader stays expected
        rec = rec_for(day, prev, [], sw)
        assert not rec["ok"] and [p["class"] for p in reader_ops(rec)] == ["OPERATIONAL"]
        assert rec["checks"]["reader"]["state"] == "PROBLEM" and rec["checks"]["reader"]["claude_free"] is False
        assert any("failing safe" in n for n in rec["notes"])


def test_other_checks_are_untouched_in_claude_free_mode():
    good = rec_for(D_FEB1, D_JAN29, run(D_FEB1, "READ"), ON_TIME)
    free = rec_for(D_FEB1, D_JAN29, [], ON_TIME)
    for k in ("market_data", "evening_run", "ledger_tag", "morning_run", "nse_filings", "latest", "run_status",
              "constants"):
        assert good["checks"][k] == free["checks"][k], k
    assert [p for p in free["problems"] if p["check"] == "nse_filings"][0]["class"] == "DEV_GAP"


def test_non_session_day_is_unchanged():
    rec = rec_for(dt.date(2027, 1, 9), dt.date(2027, 1, 8), [], ON_TIME)       # Saturday
    assert rec["checks"]["reader"] == {"state": "NOT_A_SESSION", "date": "2027-01-09"}


def test_cli_reads_the_reader_config(tmp_path, capsys):
    cfg = tmp_path / "news_reader.json"
    cfg.write_text(json.dumps({"reader_expected": {"last_expected_day": "2027-01-05", "claude_free": True}}),
                   encoding="utf-8")
    code = H.main(["--now", "2026-12-14T12:00:00+05:30", "--reader-config", str(cfg), "--append-to", str(tmp_path)])
    out = capsys.readouterr().out
    assert "state=CLAUDE_FREE" in out and "Claude-free mode (D37)" in out
    assert "OPERATIONAL reader" not in out
    assert code == 1                                  # other inputs are absent, so other checks are red as before
