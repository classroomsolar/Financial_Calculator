"""Batch O, step O.3: sessions confirmed from the NSE MCP data the engine already has (store calendar + the MCP's
own latest session), with engine/config/nse_holidays.json as the cross-check. Fixtures: a holiday, a listed special
(Muhurat-type weekend) session, an unlisted weekend session, a listed session the MCP skipped, an uncovered year.
A mismatch on the day being published fails closed (no publish)."""
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
import build_latest as bl  # noqa: E402
import run_daily  # noqa: E402
from decision import calendar as cal  # noqa: E402

HOL = {"status": "ok", "years": {2026}, "dates": {dt.date(2026, 12, 25): "Christmas"},
       "special": {dt.date(2026, 11, 8): "Muhurat trading (fixture)"}}


def days(*xs):
    return [dt.date.fromisoformat(x).isoformat() for x in xs]


def weekdays(a, b, skip=()):
    d, out = dt.date.fromisoformat(a), []
    while d <= dt.date.fromisoformat(b):
        if d.weekday() < 5 and d.isoformat() not in skip:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def test_normal_week_agrees():
    r = cal.session_check("2026-12-10", weekdays("2026-11-30", "2026-12-10"), "2026-12-10", HOL)
    assert r["status"] == "ok" and r["blocking"] is False and r["mismatches"] == []


def test_a_listed_holiday_without_bars_is_fine():
    """Christmas (Friday 25 Dec 2026): no bars that day; the store goes 24 Dec -> 28 Dec."""
    store = weekdays("2026-12-17", "2026-12-28", skip=("2026-12-25",))
    r = cal.session_check("2026-12-28", store, "2026-12-28", HOL)
    assert r["status"] == "ok" and r["mismatches"] == []


def test_a_listed_special_session_on_a_sunday_is_a_session():
    store = weekdays("2026-11-01", "2026-11-10") + ["2026-11-08"]
    r = cal.session_check("2026-11-10", store, "2026-11-10", HOL)
    assert r["status"] == "ok" and r["blocking"] is False
    assert r["special_sessions_seen"] == [{"date": "2026-11-08", "description": "Muhurat trading (fixture)"}]
    # the engine's own calendar still treats it as a non-session for signals and fills
    assert cal.is_session("2026-11-08", HOL) is False


def test_an_unlisted_weekend_session_is_a_mismatch_and_fails_closed_on_the_day_published():
    store = weekdays("2026-11-02", "2026-11-13") + ["2026-11-14"]          # bars on Saturday 14 Nov, not listed
    past = cal.session_check("2026-11-13", store, "2026-11-13", HOL)        # Friday's list: the Saturday is later
    assert past["status"] == "ok"                                           # outside asof..mcp window
    r = cal.session_check("2026-11-16", store + ["2026-11-16"], "2026-11-16", HOL)
    assert r["status"] == "mismatch" and r["blocking"] is False            # logged; Monday's list is right
    assert r["mismatches"][0]["kind"] == "MCP_SESSION_ON_CLOSED_DAY" and r["mismatches"][0]["date"] == "2026-11-14"
    # Christmas evening: the holiday list makes the engine publish 24 Dec, but the MCP has bars on 25 Dec (a
    # listed holiday): the day being published is the wrong one -> blocking (fail closed)
    r = cal.session_check("2026-12-24", weekdays("2026-12-14", "2026-12-25"), "2026-12-25", HOL, upto="2026-12-25")
    assert r["blocking"] is True and r["mismatches"][-1]["date"] == "2026-12-25" and "fail closed" in r["text"]
    # a run for an earlier day never looks at later bars (CODE-13): the same store seen on 24 Dec is fine
    early = cal.session_check("2026-12-24", weekdays("2026-12-14", "2026-12-25"), "2026-12-25", HOL, upto="2026-12-24")
    assert early["status"] == "ok" and early["mcp_session"] is None


def test_a_listed_session_the_mcp_skipped_is_logged():
    store = weekdays("2026-12-01", "2026-12-10", skip=("2026-12-08",))    # Tuesday 8 Dec: no bars
    r = cal.session_check("2026-12-10", store, "2026-12-10", HOL)
    assert r["status"] == "mismatch" and r["blocking"] is False
    assert r["mismatches"] == [{"date": "2026-12-08", "kind": "LIST_SESSION_MISSING_IN_MCP",
                                "text": r["mismatches"][0]["text"]}]


def test_a_year_without_a_list_is_unchecked_never_guessed():
    store = weekdays("2026-12-28", "2027-01-08")
    r = cal.session_check("2027-01-08", store, "2027-01-08", HOL)
    assert r["status"] == "unchecked" and r["blocking"] is False and r["unchecked_years"] == [2027]
    assert r["mismatches"] == []
    off = cal.session_check("2026-12-10", weekdays("2026-12-01", "2026-12-10"), "2026-12-10", {"status": "disabled"})
    assert off["status"] == "unchecked"


def test_the_committed_list_has_the_special_session_and_no_2027_dates():
    # AUD-B-01: the FROZEN copy of 11 Dec 2026 (the live file may gain the 2027 list from NSE's own circular;
    # its rules are in test_audit_b_f1_config_rules.py)
    import frozen_config
    doc = frozen_config.doc("nse_holidays.json")
    assert set(doc["years"]) == {"2026"} and "2027" not in doc.get("special_sessions", {})   # never invented
    assert doc["valid_until"] == {"2026": "2026-12-31"}
    h = frozen_config.holidays()
    assert h["status"] == "ok" and dt.date(2026, 11, 8) in h["special"] and dt.date(2026, 11, 8) not in h["dates"]


def test_pipeline_and_run_daily_wiring():
    src = (ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert "cal.session_check(asof, calendar, ps.target_session(), holidays, upto=naive)" in src
    assert 'nnb.append("SESSION_MISMATCH")' in src and 'status["session_check"]' in src


def test_run_daily_fails_closed_on_a_blocking_mismatch(tmp_path, monkeypatch):
    out = tmp_path / "latest.json"
    doc = {"pipeline_status": {"sources": {"session_check": {"status": "failed", "blocking": True,
                                                             "error": "fixture mismatch"}}}}
    monkeypatch.setattr(run_daily.pipeline, "run", lambda **kw: {"doc": doc, "ledger_events": [], "side_files": {},
                                                                   "notes": []})
    rc = run_daily.main(["--mode", "morning", "--out", str(out), "--store", str(tmp_path),
                         "--ledger", str(tmp_path / "ledger"), "--now", "2026-12-25T10:30:00+05:30"])
    assert rc == 5 and not out.exists() and not (tmp_path / "ledger").exists()


def test_dry_run_reports_the_session_check(tmp_path):
    out = tmp_path / "dry.json"
    assert run_daily.main(["--dry-run", "--out", str(out)]) == 0
    sc = json.loads(out.read_text())["pipeline_status"]["sources"]["session_check"]
    assert sc["state"] in ("ok", "unchecked") and sc["blocking"] is False and sc["status"] in ("ok", "stale")
