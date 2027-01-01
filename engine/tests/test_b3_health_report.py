"""Batch B3 step H: the daily health check (engine/ops/health_report.py, .github/workflows/health_check.yml).
Fixtures only: no network, no git."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from ops import health_report as H

IST = H.IST
REPO = Path(__file__).resolve().parents[2]
S = dt.date(2026, 12, 10)                      # Thursday: the session whose close is checked
MAN = {"target_session": "2026-12-10", "pending": [], "no_bar_for_target": [], "no_bar_limit": 15}
SUBJ = "market data VERIFIED-OK run 48656626142"


def at(day, h, m=0):
    return dt.datetime(2026, 12, day, h, m, tzinfo=IST)


def log(date, status, mode, asof, rid="1"):
    return {"date": date, "run_id": rid, "file": f"{date}_{rid}.txt", "status": status, "mode": mode, "data_asof": asof}


def latest(mode="morning", published="2026-12-11T10:38:00+05:30", generated=None, filings="MISSING", expired=()):
    return {"generated_at_ist": generated or published, "data_asof": "2026-12-10",
            "red_flags": [{"symbol": "X"}],
            "todays_list": {"built_by_mode": mode, "published_ist": published, "status": "FINAL",
                            "counts": {"buy": 3, "watch": 17}, "list_hash": "sha256:" + "a" * 64,
                            "news_status": {"filings_state": filings}, "live_guard": {"status": "CHECKED"}},
            "pipeline_status": {"sources": {"constants_expiry": {"expired": [{"key": k} for k in expired]}}}}


GOOD_LOGS = [log("2026-12-11", "success", "evening", "2026-12-10", "10"),
             log("2026-12-11", "success", "morning", "2026-12-10", "11")]
GOOD_RUNS = [{"date": "2026-12-11", "status": "PARTIAL", "kind": "claude_session", "at": "x"}]


def build(now, **kw):
    args = dict(expected=S, holidays=set(), logs=GOOD_LOGS, runs=GOOD_RUNS, manifest=MAN, md_subject=SUBJ,
                latest=latest(), run_status={"status": "NONE"}, tags={"ledger-2026-12-10"}, trigger="test")
    args.update(kw)
    return H.build(now, **args)


def classes(rec):
    return sorted((p["class"], p["check"]) for p in rec["problems"])


def test_a_good_day_is_green_and_filings_is_a_dev_gap():
    rec = build(at(11, 11, 30))
    assert rec["ok"] and rec["operational"] == 0
    assert classes(rec) == [("DEV_GAP", "nse_filings")]
    c = rec["checks"]
    assert c["market_data"]["state"] == c["evening_run"]["state"] == c["ledger_tag"]["state"] == "OK"
    assert c["reader"]["state"] == "OK" and c["morning_run"]["state"] == "OK" and c["morning_run"]["list_published"]
    assert c["latest"] == {"generated_at_ist": "2026-12-11T10:38:00+05:30", "data_asof": "2026-12-10", "list_mode": "morning",
                           "list_status": "FINAL", "buy": 3, "watch": 17, "list_hash": "sha256:" + "a" * 64,
                           "live_guard": "CHECKED", "red_flags": 1}


def test_filings_ok_is_no_problem():
    # AUD-A-07: today's line in filings-facts runs.log decides, not latest.json
    assert classes(build(at(11, 11, 30), filings=[{"date": "2026-12-11", "status": "OK", "failed": []}])) == []


def test_before_the_due_times_everything_is_pending_not_red():
    rec = build(at(11, 7, 59), logs=[], runs=[], manifest={"target_session": "2026-12-09"}, tags=set(), latest=None)
    c = rec["checks"]
    assert c["market_data"]["state"] == c["evening_run"]["state"] == c["ledger_tag"]["state"] == "PENDING"
    assert c["reader"]["state"] == "PENDING" and c["morning_run"]["state"] == "PENDING"
    assert classes(rec) == [("OPERATIONAL", "latest")]     # only the unreadable file (filings PENDING, AUD-A-07)
    assert c["nse_filings"]["state"] == "PENDING"


@pytest.mark.parametrize("change,check", [
    (dict(manifest={"target_session": "2026-12-09", "pending": []}), "market_data"),
    (dict(md_subject="market data run 1 (verify failed)"), "market_data"),
    (dict(logs=[log("2026-12-11", "failure", "evening", None, "9"), GOOD_LOGS[1]]), "evening_run"),
    (dict(tags=set()), "ledger_tag"),
    (dict(runs=[]), "reader"),
    (dict(runs=[{"date": "2026-12-11", "status": "FAILED", "kind": "claude_session", "at": "x"}]), "reader"),
    (dict(logs=[GOOD_LOGS[0], log("2026-12-11", "failure", "morning", None, "12")]), "morning_run"),
    (dict(latest=latest(mode="evening", published="2026-12-11T03:27:00+05:30")), "morning_run"),
    (dict(latest=latest(expired=["stt_sell_rate"])), "constants"),
])
def test_operational_problems_turn_the_job_red(change, check):
    rec = build(at(11, 11, 30), **change)
    assert not rec["ok"]
    assert ("OPERATIONAL", check) in classes(rec), rec["problems"]


def test_failed_evening_counts_once_and_the_tag_is_upstream():
    rec = build(at(11, 11, 30), logs=[GOOD_LOGS[1]], tags=set())
    assert ("OPERATIONAL", "evening_run") in classes(rec) and ("OPERATIONAL", "ledger_tag") not in classes(rec)
    assert rec["checks"]["ledger_tag"]["state"] == "PROBLEM_UPSTREAM"


def test_no_papers_is_a_note_not_red():
    rec = build(at(11, 11, 30), runs=[{"date": "2026-12-11", "status": "NO_PAPERS", "kind": "claude_session", "at": "x"}])
    assert rec["ok"] and rec["checks"]["reader"]["state"] == "NO_PAPERS" and "NO_PAPERS" in rec["notes"][0]


def test_the_evening_list_after_a_good_morning_is_fine():
    later = latest(mode="evening", published="2026-12-12T03:20:00+05:30")
    rec = build(at(11, 23, 50), latest=later)
    assert rec["checks"]["morning_run"]["state"] == "OK" and rec["checks"]["morning_run"]["replaced_by_a_later_list"]


def test_weekend_and_holiday_have_no_morning_checks():
    sat = build(dt.datetime(2026, 12, 12, 12, 0, tzinfo=IST), logs=GOOD_LOGS[:1], runs=[])
    assert sat["checks"]["reader"]["state"] == sat["checks"]["morning_run"]["state"] == "NOT_A_SESSION"
    hol = build(at(11, 12, 0), holidays={dt.date(2026, 12, 11)}, logs=GOOD_LOGS[:1], runs=[])
    assert hol["checks"]["morning_run"]["state"] == "NOT_A_SESSION" and hol["ok"]


def test_run_status_banner_state():
    rs = {"status": "FAILED", "failed_step": "Build latest.json", "failed_at_ist": "2026-12-11T10:36+05:30"}
    rec = build(at(11, 11, 0), run_status=rs, logs=GOOD_LOGS[:1], latest=latest(mode="evening", published="2026-12-11T03:20:00+05:30"))
    assert rec["checks"]["run_status"]["banner_showing"] is True


def test_readers_parse_the_real_formats(tmp_path):
    d = tmp_path / "logs"
    d.mkdir()
    (d / "2026-12-11_48656829507.txt").write_text(
        "daily-run success | mode evening | event workflow_run | commit 1cf | run 48656829507 | 2026-12-10T21:57:35Z\n"
        "--- run_daily\nmode evening\ndata_asof 2026-12-10 (expected session 2026-12-10), regime RISK_ON\n", encoding="utf-8")
    (d / "notes.txt").write_text("not a run log", encoding="utf-8")
    assert H.daily_logs(tmp_path) == [{"date": "2026-12-11", "run_id": "48656829507", "file": "2026-12-11_48656829507.txt",
                                       "status": "success", "mode": "evening", "data_asof": "2026-12-10",
                                       "at": "2026-12-10T21:57:35Z"}]
    runs = H.reader_runs("2026-12-07 SECRETS_MISSING run 47779767249 (pull_request)\n"
                         "2026-12-10 NO_PAPERS claude_session 2026-12-10T10:20:25+05:30\n\ngarbage\n")
    assert [r["status"] for r in runs] == ["SECRETS_MISSING", "NO_PAPERS"] and runs[1]["kind"] == "claude_session"
    assert H.daily_logs(None) == [] and H.read_json(tmp_path / "missing.json") is None


def test_cli_appends_one_record_per_trigger_and_exits_red_on_a_problem(tmp_path, capsys):
    (tmp_path / "man.json").write_text(json.dumps(MAN), encoding="utf-8")
    (tmp_path / "subj.txt").write_text(SUBJ + "\n", encoding="utf-8")
    (tmp_path / "latest.json").write_text(json.dumps(latest()), encoding="utf-8")
    (tmp_path / "tags.txt").write_text("abc\trefs/tags/ledger-2026-12-10\nabd\trefs/tags/ledger-2026-12-10^{}\n", encoding="utf-8")
    logs = tmp_path / "dl" / "logs"
    logs.mkdir(parents=True)
    for x in GOOD_LOGS:
        logs.joinpath(x["file"]).write_text(f"daily-run success | mode {x['mode']} | event e\ndata_asof {x['data_asof']} (x)\n",
                                            encoding="utf-8")
    (tmp_path / "runs.log").write_text("2026-12-11 PARTIAL claude_session 2026-12-11T10:26:39+05:30\n", encoding="utf-8")
    args = ["--daily-log", str(tmp_path / "dl"), "--news-facts-runs", str(tmp_path / "runs.log"),
            "--md-manifest", str(tmp_path / "man.json"), "--md-subject", str(tmp_path / "subj.txt"),
            "--latest", str(tmp_path / "latest.json"), "--run-status", str(tmp_path / "none.json"),
            "--tags", str(tmp_path / "tags.txt"), "--now", "2026-12-11T11:30:00+05:30", "--append-to", str(tmp_path / "out")]
    assert H.main(args + ["--trigger", "first"]) == 0
    assert "HEALTH OK" in capsys.readouterr().out
    (tmp_path / "tags.txt").write_text("", encoding="utf-8")
    assert H.main(args + ["--trigger", "second"]) == 1
    doc = json.loads((tmp_path / "out" / "health" / "2026-12-11.json").read_text(encoding="utf-8"))
    assert doc["date"] == "2026-12-11" and [r["trigger"] for r in doc["records"]] == ["first", "second"]
    assert doc["records"][1]["problems"][0]["class"] in ("OPERATIONAL", "DEV_GAP")
    assert "OPERATIONAL ledger_tag" in capsys.readouterr().out


def test_the_record_is_public_safe():
    rec = build(at(11, 11, 30))
    text = json.dumps(rec)
    for bad in ("holding", "avg_cost", "quantity", "profile", "pan", "@"):
        assert bad not in text.lower()


def test_workflow_triggers_permissions_and_branch():
    wf = (REPO / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")
    assert "workflows: [market-data, daily-run]" in wf and "types: [completed]" in wf and "workflow_dispatch" in wf
    assert "permissions:\n  contents: read" in wf and "contents: write" in wf
    assert "HEAD:refs/heads/daily-log" in wf and "refs/heads/main" not in wf.replace("head_branch == 'main'", "")
    assert "deploymentEnabled" in wf and "concurrency:" in wf
    assert "gh workflow run" not in wf and "dispatches" not in wf          # it starts no other workflow


def _with_demerger(ex, held=True):
    doc = latest()
    doc["watchlist"] = [{"symbol": "SYNDEM", "rank": None, "decision": "INSUFFICIENT_DATA",
                         "reasons": ["DEMERGER_UNADJUSTED_REVIEW"], "flags": [f"DEMERGER_UNADJUSTED_REVIEW {ex}"]},
                        {"symbol": "SYNOTHER", "rank": 7, "decision": "BUY", "reasons": [], "flags": []}]
    doc["actions"] = [{"symbol": "SYNDEM", "action": "WATCH", "rule": "DATA",
                       "reason": f"Rank exit not checked: unadjusted demerger {ex}"}] if held else []
    return doc


def test_held_stock_demerger_flag_amber_after_4_weekly_checks():
    """G001 phase 1 (6): a model holding that carries DEMERGER_UNADJUSTED_REVIEW for more than 4 weekly checks (week-
    end sessions from the ex-date to data_asof 2026-12-10) is an amber note - the cure (a reviewed price-factor row,
    B2-3 G044) is overdue. A note only, never OPERATIONAL; a flagged stock the model does not hold is no note."""
    rec = build(at(11, 11, 30), latest=_with_demerger("2026-11-05"))     # Nov 6, 13, 20, 27, Dec 4 = 5 checks
    c = rec["checks"]["demerger_flags"]
    assert c["state"] == "AMBER" and c["held"] == [{"symbol": "SYNDEM", "ex_date": "2026-11-05", "weekly_checks": 5}]
    assert any("SYNDEM" in n and "2026-11-05" in n and "5 weekly checks" in n for n in rec["notes"])
    assert rec["ok"] and ("OPERATIONAL", "demerger_flags") not in classes(rec)
    rec = build(at(11, 11, 30), latest=_with_demerger("2026-11-12"))     # 4 checks: not more than 4
    assert rec["checks"]["demerger_flags"]["state"] == "OK"
    assert rec["checks"]["demerger_flags"]["held"][0]["weekly_checks"] == 4
    assert not any("demerger" in n.lower() for n in rec["notes"])
    rec = build(at(11, 11, 30), latest=_with_demerger("2026-11-05", held=False))
    assert rec["checks"]["demerger_flags"] == {"state": "OK", "held": []}


# ---------------------------------------------------------------- NF-1 G012: filings route switch (dated)
ROUTE = {"ok": True, "routes": [{"name": "claude_filings_step", "first_day": dt.date(2026, 12, 17),
                                 "last_expected_day": dt.date(2027, 1, 5)}], "note": None}


def fbuild(now, filings, route=ROUTE):
    return build(now, filings=filings, filings_route=route)


def test_filings_partial_is_operational_when_expected():
    """G012: while the Claude filings step is expected (17 Dec 2026 - 5 Jan 2027), a PARTIAL, FAILED or MISSING
    filings day is OPERATIONAL (red). With G006 a quiet feed is no longer 'failed', so red means a real fault."""
    day = dt.datetime(2026, 12, 18, 11, 30, tzinfo=IST)
    for status in ("PARTIAL", "FAILED"):
        rec = fbuild(day, [{"date": "2026-12-18", "status": status, "failed": ["Announcements"]}])
        p = [x for x in rec["problems"] if x["check"] == "nse_filings"]
        assert [x["class"] for x in p] == ["OPERATIONAL"], status
        assert "pending" not in p[0]["text"] and rec["checks"]["nse_filings"]["route_expected"] is True
    miss = fbuild(day, [])
    assert [x["class"] for x in miss["problems"] if x["check"] == "nse_filings"] == ["OPERATIONAL"]
    ok = fbuild(day, [{"date": "2026-12-18", "status": "OK", "failed": []}])
    assert not [x for x in ok["problems"] if x["check"] == "nse_filings"]


def test_the_morning_fetch_is_not_missed_before_the_morning():
    """G402: the facts file of a day is started the evening before, so after midnight it says "morning fetch" is missing
    until the morning run has made it. A health check at 00:47 (29 Dec 2026) called that a fault and mailed Jay. Only
    that one gap waits, and only until the morning list is due; every other gap is red at any hour."""
    line = lambda failed: [{"date": "2026-12-29", "status": "PARTIAL", "failed": failed}]
    at_ = lambda h, m: dt.datetime(2026, 12, 29, h, m, tzinfo=IST)
    red = lambda rec: [x["class"] for x in rec["problems"] if x["check"] == "nse_filings"]
    for now in (at_(0, 47), at_(8, 30), at_(9, 4)):
        rec = fbuild(now, line(["morning fetch"]))
        assert red(rec) == [] and rec["checks"]["nse_filings"]["state"] == "PENDING", now
        assert rec["checks"]["nse_filings"]["failed_feeds"] == ["morning fetch"]
    assert red(fbuild(at_(9, 5), line(["morning fetch"]))) == ["OPERATIONAL"]
    for failed in (["late fetch", "morning fetch"], ["Announcements"], ["Announcements", "morning fetch"], []):
        assert red(fbuild(at_(0, 47), line(failed))) == ["OPERATIONAL"], failed


def test_filings_dev_gap_outside_every_route():
    """Before the first expected day and after the last one (no runner route yet: RU-2 adds its start date) a
    filings fault is only a DEV_GAP note."""
    for day in (dt.datetime(2026, 12, 16, 11, 30, tzinfo=IST), dt.datetime(2027, 1, 6, 11, 30, tzinfo=IST)):
        rec = fbuild(day, [])
        p = [x for x in rec["problems"] if x["check"] == "nse_filings"]
        assert [x["class"] for x in p] == ["DEV_GAP"] and rec["checks"]["nse_filings"]["route_expected"] is False
        assert "no filings route is expected" in p[0]["text"]


def test_filings_route_file_unreadable_fails_safe(tmp_path):
    """A missing or broken route block never hides a fault: filings stay expected (OPERATIONAL) and a note says so."""
    bad = tmp_path / "feeds.json"
    bad.write_text('{"feeds": []}')
    sw = H.load_filings_route(bad)
    assert sw["ok"] is False and "failing safe" in sw["note"]
    rec = fbuild(dt.datetime(2027, 3, 1, 11, 30, tzinfo=IST), [], route=sw)
    assert [x["class"] for x in rec["problems"] if x["check"] == "nse_filings"] == ["OPERATIONAL"]
    assert any("failing safe" in n for n in rec["notes"])


def test_repo_route_block_matches_the_plan():
    """The repo's block (RU-3, D160): the Claude filings step from 17 Dec 2026 to its last run on Wed 23 Dec 2026; the
    GitHub runner from Thu 24 Dec 2026 with no end. No weekday is left without a route."""
    sw = H.load_filings_route()
    assert sw["ok"] and sw["note"] is None
    by = {r["name"]: r for r in sw["routes"]}
    assert by["claude_filings_step"]["first_day"] == dt.date(2026, 12, 17)
    assert by["claude_filings_step"]["last_expected_day"] == dt.date(2026, 12, 23)
    assert by["github_runner"]["first_day"] == dt.date(2026, 12, 24) and by["github_runner"]["last_expected_day"] is None
    for day in (dt.date(2026, 12, 23), dt.date(2026, 12, 24), dt.date(2030, 6, 4)):
        rec = fbuild(dt.datetime.combine(day, dt.time(11, 30), IST), [], route=sw)
        assert [x["class"] for x in rec["problems"] if x["check"] == "nse_filings"] == ["OPERATIONAL"], day


def test_filings_missing_on_an_unconfirmed_weekday_is_a_note():
    """AUD-B-05 applies to filings too: on a weekday of a year the VERIFIED holiday list does not cover (25 Dec 2026
    with the 2026 list missing), a missing filings day may be an unlisted holiday - a note, never OPERATIONAL. A
    published PARTIAL is still a real fault."""
    day = dt.datetime(2026, 12, 25, 11, 41, tzinfo=IST)
    rec = build(day, filings=[], filings_route=ROUTE, list_years={2027})
    assert not [x for x in rec["problems"] if x["check"] == "nse_filings"]
    assert rec["checks"]["nse_filings"]["state"] == "UNCONFIRMED_SESSION"
    assert any("NSE filings facts of 2026-12-25 not published" in n for n in rec["notes"])
    part = build(day, filings=[{"date": "2026-12-25", "status": "PARTIAL", "failed": ["Announcements"]}],
                 filings_route=ROUTE, list_years={2027})
    assert [x["class"] for x in part["problems"] if x["check"] == "nse_filings"] == ["OPERATIONAL"]


def test_out_of_date_paper_fills_are_an_amber_note():
    """G063: exits booked at an out-of-date cost constant (latest.json pipeline_status.sources.paper_ledger.
    out_of_date_fills) -> amber note with the count and last date; a note, never OPERATIONAL."""
    doc = latest()
    doc["pipeline_status"]["sources"]["paper_ledger"] = {"status": "ok",
                                                          "out_of_date_fills": {"count": 2, "last_date": "2026-12-09"}}
    rec = build(at(11, 11, 30), latest=doc)
    assert rec["checks"]["paper_ledger"] == {"state": "AMBER", "out_of_date_fills": 2, "last_date": "2026-12-09"}
    assert any("2 paper-ledger exit" in n and "2026-12-09" in n for n in rec["notes"]) and rec["ok"]
    rec = build(at(11, 11, 30))
    assert rec["checks"]["paper_ledger"]["state"] == "OK"


# ============================================================================ OH-2 G008: the 10:30 reader slot
def slot(now, runs, **kw):
    args = dict(runs=runs, holidays=set(), trigger="workflow_dispatch timer")
    args.update(kw)
    return H.build_reader_slot(now, **args)


CLAUDE_LINE = {"date": "2026-12-11", "status": "READ", "kind": "claude_session", "at": "2026-12-11T10:12:00+05:30"}
GEMINI_LINE = {"date": "2026-12-11", "status": "PARTIAL", "kind": "gemini_script", "at": "2026-12-11T10:21:00+05:30"}


def test_reader_slot_1030_red_when_no_line():
    """D64 item 7: no news-facts line for today by reader_alert -> OPERATIONAL (red: GitHub e-mails Jay). Yesterday's
    line does not count. The text says the reader may still be reading, and that the list comes again with the facts."""
    yesterday = dict(CLAUDE_LINE, date="2026-12-10")
    rec = slot(at(11, 10, 31), [yesterday])
    assert rec["slot"] == "reader_1030" and rec["ok"] is False and rec["operational"] == 1
    assert classes(rec) == [("OPERATIONAL", "reader_1030")]
    c = rec["checks"]["reader_1030"]
    assert c["state"] == "PROBLEM" and c["date"] == "2026-12-11" and c["last_status"] is None
    text = rec["problems"][0]["text"]
    assert "no news facts by 08:55" in text and "(D64)" in text
    assert "the reader may still be reading" in text and "again when they come" in text
    assert set(rec["checks"]) == {"reader_1030"}              # slot mode checks only the reader line


@pytest.mark.parametrize("line,reader", [(CLAUDE_LINE, "claude"), (GEMINI_LINE, "gemini")])
def test_reader_slot_ok_with_either_readers_line(line, reader):
    """After GR-4 the Gemini reader writes the edition's runs.log line (kind gemini_script); before it the Claude task
    does (claude_session). Either one is fine."""
    rec = slot(at(11, 10, 31), [line])
    assert rec["ok"] and rec["problems"] == []
    c = rec["checks"]["reader_1030"]
    assert c["state"] == "OK" and c["reader"] == reader and c["last_status"] == line["status"]


def test_reader_slot_failed_line_is_red_and_no_papers_is_a_note():
    failed = slot(at(11, 10, 31), [dict(CLAUDE_LINE, status="FAILED")])
    assert classes(failed) == [("OPERATIONAL", "reader_1030")] and "last status FAILED" in failed["problems"][0]["text"]
    nop = slot(at(11, 10, 31), [dict(CLAUDE_LINE, status="NO_PAPERS")])
    assert nop["ok"] and nop["problems"] == [] and nop["checks"]["reader_1030"]["state"] == "NO_PAPERS"
    assert any("NO_PAPERS" in n for n in nop["notes"])


def test_reader_slot_before_1030_weekend_holiday_and_claude_free():
    assert slot(at(11, 8, 49), [])["checks"]["reader_1030"]["state"] == "PENDING"
    assert slot(at(11, 8, 49), [])["ok"]
    sat = slot(at(12, 10, 31), [])
    assert sat["ok"] and sat["checks"]["reader_1030"]["state"] == "NOT_A_SESSION"
    hol = slot(at(11, 10, 31), [], holidays={dt.date(2026, 12, 11)})
    assert hol["ok"] and hol["checks"]["reader_1030"]["state"] == "NOT_A_SESSION"
    cf = slot(at(11, 10, 31), [], reader_switch={"ok": True, "last_expected_day": dt.date(2026, 12, 10),
                                                 "claude_free": False, "note": None})
    assert cf["ok"] and cf["checks"]["reader_1030"]["state"] == "CLAUDE_FREE"
    unc = slot(at(11, 10, 31), [], list_years={2025})
    assert unc["ok"] and unc["checks"]["reader_1030"]["state"] == "UNCONFIRMED_SESSION"


def test_reader_slot_cli_reads_only_the_runs_log(tmp_path, capsys):
    (tmp_path / "runs.log").write_text("2026-12-10 READ claude_session 2026-12-10T10:05:00+05:30\n", encoding="utf-8")
    args = ["--slot", "reader_1030", "--news-facts-runs", str(tmp_path / "runs.log"),
            "--now", "2026-12-11T10:33:00+05:30", "--append-to", str(tmp_path / "out"), "--trigger", "t"]
    assert H.main(args) == 1
    out = capsys.readouterr().out
    assert "HEALTH RED" in out and "slot reader_1030" in out and "OPERATIONAL reader_1030" in out
    doc = json.loads((tmp_path / "out" / "health" / "2026-12-11.json").read_text(encoding="utf-8"))
    assert doc["records"][-1]["slot"] == "reader_1030"
    (tmp_path / "runs.log").write_text("2026-12-11 READ gemini_script 2026-12-11T10:20:00+05:30 reader=gemini\n",
                                       encoding="utf-8")
    assert H.main(args) == 0
    with pytest.raises(SystemExit):
        H.main(args[:1] + ["no_such_slot"] + args[2:])


# ============================================================================ OH-2 G085: the timer slots
def trun(i, path, title, ist_day, h, m):
    created = dt.datetime(2026, 12, ist_day, h, m, tzinfo=IST).astimezone(dt.timezone.utc)
    return {"id": i, "path": f".github/workflows/{path}", "display_title": title, "event": "workflow_dispatch",
            "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}


TIMER_DAY = [trun(1, "daily_run.yml", "daily-run mode morning trigger timer attempt 1", 11, 8, 50),
             trun(2, "health_check.yml", "health-check trigger timer slot reader_1030", 11, 8, 55),
             trun(3, "health_check.yml", "health-check trigger timer slot daily", 11, 9, 45),
             trun(4, "market_data.yml", "market-data trigger timer", 10, 19, 9),
             trun(5, "market_data.yml", "market-data trigger timer", 10, 22, 1),
             trun(10, "market_data.yml", "market-data trigger timer", 11, 6, 21),              # P12-3
             trun(6, "filings_fetch.yml", "filings-fetch trigger timer", 10, 23, 24),
             trun(9, "filings_fetch.yml", "filings-fetch trigger timer", 10, 21, 28),
             trun(7, "daily_run.yml", "daily-run mode morning trigger reader attempt 1", 11, 8, 40)]


def test_timer_slots_each_slot_seen_once_in_its_window():
    """G085: for each slot, its latest occurrence (on its own days) whose window has closed needs a run titled
    '... trigger timer' of its workflow inside the window. 12:30 on Fri 11 Dec: the morning, reader and health slots
    are today's; the evening slots are Thursday's; last Saturday is older than 3 days: not checked."""
    chk, notes = H.timer_slots_check(at(11, 12, 30), TIMER_DAY)
    s = {x["slot"]: x for x in chk["slots"]}
    assert chk["state"] == "OK" and notes == []
    assert {k: (v["state"], v["date"], v["run_id"]) for k, v in s.items()} == {
        "market_data_main": ("OK", "2026-12-10", 4), "market_data_retry": ("OK", "2026-12-10", 5),
        "market_data_early": ("OK", "2026-12-11", 10),
        "morning_backup": ("OK", "2026-12-11", 1), "weekly_saturday": ("NOT_RECENT", "2026-12-05", None),
        "health_check": ("OK", "2026-12-11", 3), "reader_alert": ("OK", "2026-12-11", 2),
        "filings_night": ("OK", "2026-12-10", 9),
        "filings_late": ("OK", "2026-12-10", 6)}


def test_a_missing_timer_slot_is_a_note_never_red():
    runs = [r for r in TIMER_DAY if r["id"] != 3]                       # no timer health-check run today
    chk, notes = H.timer_slots_check(at(11, 12, 30), runs)
    assert chk["state"] == "AMBER" and [x["state"] for x in chk["slots"] if x["slot"] == "health_check"] == ["MISSING"]
    assert len(notes) == 1 and "health_check" in notes[0] and "MarketMind timer" in notes[0] and "G085" in notes[0]
    rec = build(at(11, 12, 30), timer_runs=runs)
    assert rec["checks"]["timer_slots"]["state"] == "AMBER" and notes[0] in rec["notes"]
    assert not any(p["check"] == "timer_slots" for p in rec["problems"])
    # a run outside the window, or a manual run, does not count
    late = [trun(3, "health_check.yml", "health-check trigger timer slot daily", 11, 10, 20)]
    manual = [trun(3, "health_check.yml", "health-check trigger manual slot daily", 11, 9, 50)]
    for r in (late, manual):
        c, _ = H.timer_slots_check(at(11, 12, 30), r)
        assert [x["state"] for x in c["slots"] if x["slot"] == "health_check"] == ["MISSING"]


def test_timer_slots_before_a_window_closes_and_at_the_weekend():
    c, _ = H.timer_slots_check(at(11, 9, 30), [])
    s = {x["slot"]: x for x in c["slots"]}
    assert s["health_check"]["date"] == "2026-12-10" and s["health_check"]["state"] == "MISSING"   # health_check not closed
    assert s["reader_alert"]["date"] == "2026-12-11" and s["reader_alert"]["state"] == "MISSING"   # closed
    sat, _ = H.timer_slots_check(at(12, 9, 50), [trun(9, "daily_run.yml",
                                                      "daily-run mode weekly trigger timer attempt 1", 12, 9, 12)])
    w = {x["slot"]: x for x in sat["slots"]}
    assert w["weekly_saturday"]["state"] == "OK" and w["weekly_saturday"]["date"] == "2026-12-12"
    assert w["morning_backup"]["date"] == "2026-12-11"                  # no slot on Saturday: Friday's
    sun, _ = H.timer_slots_check(at(13, 12, 0), [])
    z = {x["slot"]: x for x in sun["slots"]}
    assert z["weekly_saturday"]["date"] == "2026-12-12" and z["market_data_main"]["date"] == "2026-12-11"
    mon, _ = H.timer_slots_check(at(14, 9, 0), [])                      # Monday morning: Friday's late slots
    assert {x["slot"]: x["date"] for x in mon["slots"]}["filings_late"] == "2026-12-11"


def test_timer_slots_not_checked_without_the_api(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    rc = H.main(["--now", "2026-12-12T12:00:00+05:30", "--append-to", str(tmp_path / "out"), "--timer-slots"])
    rec = json.loads((tmp_path / "out" / "health" / "2026-12-12.json").read_text(encoding="utf-8"))["records"][-1]
    assert rec["checks"]["timer_slots"]["state"] == "NOT_CHECKED" and rc in (0, 1)
    assert any("timer slots not checked" in n for n in rec["notes"])
    # with a fetcher the API answer is read (one call, workflow_dispatch runs of the last 4 days)
    calls = []

    def fetch(path):
        calls.append(path)
        return {"workflow_runs": TIMER_DAY}
    runs, why = H.collect_timer_runs(at(11, 12, 30), "o/r", fetch)
    assert runs == TIMER_DAY and why is None and len(calls) == 1
    assert "event=workflow_dispatch" in calls[0] and "created=%3E%3D2026-12-07" in calls[0]

    def broken(path):
        raise OSError("down")
    runs, why = H.collect_timer_runs(at(11, 12, 30), "o/r", broken)
    assert runs is None and "OSError" in why


def test_collect_timer_runs_pages_until_older_than_the_window():
    """Q1b audit M9: more than 100 workflow_dispatch runs in the window must not drop the older ones."""
    page1 = [{"id": i} for i in range(100)]
    page2 = [{"id": 100 + i} for i in range(7)]
    calls = []

    def fetch(path):
        calls.append(path)
        return {"workflow_runs": page1 if "page=2" not in path else page2}
    runs, why = H.collect_timer_runs(at(11, 12, 30), "o/r", fetch)
    assert why is None and len(runs) == 107 and len(calls) == 2 and "page=2" in calls[1]

    def endless(path):
        calls.append(path)
        return {"workflow_runs": page1}
    calls.clear()
    runs, why = H.collect_timer_runs(at(11, 12, 30), "o/r", endless)
    assert why is None and len(calls) <= 5          # capped


def test_timer_slot_comment_names_the_one_offs_not_every_5_minutes():
    src = (REPO / "engine" / "ops" / "health_report.py").read_text(encoding="utf-8")
    assert "ticks every 5 minutes" not in src and "one-off" in src.split("TIMER_SLOTS = (")[0][-900:]


def test_workflow_passes_slot_trigger_and_timer_slots():
    wf = (REPO / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")
    step = wf.split("- name: Health report")[1]
    assert '--slot "$SLOT"' in step and "--timer-slots" in step
    assert "SLOT: ${{ github.event_name == 'workflow_dispatch' && inputs.slot || 'daily' }}" in step
    assert "inputs.trigger" in step.split("TRIGGER:")[1].splitlines()[0]


# ============================================================================ audit finding 08-1: a late list says so
def test_a_morning_list_published_late_is_named_late():
    rec = build(at(11, 13, 0), latest=latest(published="2026-12-11T12:41:00+05:30"))
    m = rec["checks"]["morning_run"]
    assert m["state"] == "OK" and m["published_late"] is True and rec["ok"]
    assert any("LATE" in n and "12:41" in n and "09:05" in n for n in rec["notes"])
    on_time = build(at(11, 13, 0), latest=latest(published="2026-12-11T08:52:00+05:30"))
    assert on_time["checks"]["morning_run"]["published_late"] is False and not any("LATE" in n for n in on_time["notes"])


def test_a_list_without_its_prices_after_the_open_is_named():
    """audit 1 (P2-6): the list from before the open gets its live prices at 09:20; when that did not happen the health check says so."""
    def rec(at_, prices="NOT_APPLICABLE", **t):
        doc = latest(published="2026-12-11T08:52:00+05:30")
        doc["todays_list"].update({"built_by_mode": "morning", "valid_from": "2026-12-11", "valid_reason": "PRE_OPEN",
                                    "live_guard": {"status": "NOT_APPLICABLE"}, **t})
        doc["live_prices"] = {"status": prices, "prices": {}}
        r = build(at_, latest=doc)
        said = any("open-check" in n for n in r["notes"])
        assert r["checks"]["morning_run"]["prices_after_open_missing"] is said and r["ok"]
        return said
    assert rec(at(11, 10, 10)) is True and rec(at(11, 9, 45)) is rec(at(11, 9, 30)) is False           # until 10:00 they are asked for again (D261)
    buy = [{"symbol": "AAA"}, {"symbol": "BBB"}]
    got = lambda *states: {"status": "PARTIAL", "quotes": {s: {"state": x} for s, x in zip(("AAA", "BBB"), states)}}
    assert rec(at(11, 10, 10), "PARTIAL", buy=buy, live_guard=got("PASS", "PASS")) is False
    # last audit 1 (LA02-1, LA02-2): one price of 500 is not enough, and a list made after the open needs them too
    assert rec(at(11, 10, 10), "PARTIAL", buy=buy, live_guard=got("PASS", "NOT_CHECKED")) is True
    assert rec(at(11, 10, 10), "NOT_CHECKED", valid_reason="MARKET_HOURS", published_ist="2026-12-11T09:18:00+05:30") is True
    assert rec(at(11, 10, 10), valid_reason="AFTER_CLOSE") is True        # P12-5: a list of 08:52 on an older close


def test_the_last_list_made_after_the_nine_o_clock_stop_is_not_called_late():
    """D236: a second good morning run (facts sent at 09:00) publishes until 09:30; that is the plan, not a fault."""
    two = lambda at_: build(at(11, 13, 0), latest=latest(published=f"2026-12-11T{at_}:00+05:30"), logs=GOOD_LOGS + [log("2026-12-11", "success", "morning", "2026-12-10", "12")])
    assert two("09:14")["checks"]["morning_run"]["published_late"] is False
    late = two("09:41")
    assert late["checks"]["morning_run"]["published_late"] is True and any("due by 09:30" in n for n in late["notes"])


# ============================================================================ audit finding 08-6: the store proves today was a session
def test_unlisted_year_a_missing_list_is_red_once_the_store_shows_the_day_was_a_session():
    """Fri 1 Jan 2027, 20:29 IST, no 2027 holiday list: the verified store holds that day's close, so 'maybe an unlisted
    holiday' is disproved the same evening."""
    day, now = dt.date(2027, 1, 1), dt.datetime(2027, 1, 1, 20, 29, tzinfo=IST)
    man = dict(MAN, target_session="2027-01-01")
    kw = dict(expected=day, logs=[], runs=[], filings=[], filings_route=ROUTE, list_years={2026})
    rec = build(now, manifest=man, **kw)
    assert ("OPERATIONAL", "morning_run") in classes(rec) and not rec["ok"]
    assert ("OPERATIONAL", "reader") in classes(rec) and ("OPERATIONAL", "nse_filings") in classes(rec)
    # a NIFTY 50 index bar of the day proves it too
    old = dict(MAN, target_session="2026-12-31")
    assert ("OPERATIONAL", "morning_run") in classes(build(now, manifest=old, index_dates={"2027-01-01"}, **kw))
    # no proof (store of the day before, or not verified): still only a note
    for k in (dict(manifest=old), dict(manifest=man, md_subject="market data VERIFY-FAILED exit 4 run 1")):
        rec = build(now, **{**kw, **k})
        assert rec["checks"]["morning_run"]["state"] == "UNCONFIRMED_SESSION"
        assert not {c for _, c in classes(rec)} & {"morning_run", "reader"}


# ============================================================================ audit finding 08-9: a failing price job is said at once
PENDING_STORE = dict(expected=dt.date(2026, 12, 11), logs=GOOD_LOGS, tags={"ledger-2026-12-10"})


@pytest.mark.parametrize("change,red", [
    (dict(trigger="workflow_run market-data failure run 50238617698"), True),
    (dict(trigger="workflow_run market-data timed_out run 50238617698"), True),
    (dict(manifest=dict(MAN, target_session="2026-12-11"), md_subject="market data VERIFY-FAILED exit 4 run 1"), True),
    (dict(md_subject="market data VERIFY-FAILED exit 4 run 1"), False),        # the failed head is of an older session
    (dict(trigger="workflow_run market-data success run 1"), False),
    (dict(trigger="workflow_run daily-run failure run 1"), False),
    (dict(trigger="workflow_dispatch timer"), False),
])
def test_a_failed_price_job_is_operational_the_same_evening(change, red):
    """Fri 18 Dec 2026: the price job failed at 19:01, 22:00, 00:00 and 02:26 IST and eight health records after it said
    OK, because the check waited until 09:00 the next day."""
    rec = build(at(11, 22, 2), **{**PENDING_STORE, **change})
    assert (("OPERATIONAL", "market_data") in classes(rec)) is red
    assert rec["checks"]["market_data"]["state"] == ("PROBLEM" if red else "PENDING")
    # a run that failed after the session was already published is no problem of the data
    done = build(at(11, 11, 30), trigger="workflow_run market-data failure run 2")
    assert done["checks"]["market_data"]["state"] == "OK"


# ============================================================================ audit finding 08-13: a copy GitHub did not give
def test_an_unread_copy_is_not_checked_never_a_problem():
    day = dt.datetime(2026, 12, 18, 11, 30, tzinfo=IST)
    good = dict(expected=dt.date(2026, 12, 17), manifest=dict(MAN, target_session="2026-12-17"), filings_route=ROUTE,
                logs=[log("2026-12-18", "success", "evening", "2026-12-17"), log("2026-12-18", "success", "morning", "2026-12-17")],
                latest=latest(published="2026-12-18T10:38:00+05:30"), tags={"ledger-2026-12-17"},
                runs=[dict(GOOD_RUNS[0], date="2026-12-18")], filings=[{"date": "2026-12-18", "status": "OK", "failed": []}])
    assert classes(build(day, **good)) == []
    for what, check, lost in (("tags", "ledger_tag", dict(tags=set())), ("news-facts", "reader", dict(runs=[])),
                              ("filings-facts", "nse_filings", dict(filings=None)),
                              ("market-data", "market_data", dict(manifest=None, md_subject=None))):
        rec = build(day, **{**good, **lost}, unread={what})
        assert rec["ok"] and rec["checks"][check]["state"] == "NOT_CHECKED", what
        assert any(what in n and "not checked" in n for n in rec["notes"]), what
        # the copy was read and the thing is really missing: still red
        assert ("OPERATIONAL", check) in classes(build(day, **{**good, **lost})), what


def test_a_failed_price_job_is_red_even_when_the_store_could_not_be_read():
    rec = build(at(11, 22, 2), **{**PENDING_STORE, "manifest": None, "md_subject": None}, unread={"market-data"},
                trigger="workflow_run market-data failure run 7")
    assert ("OPERATIONAL", "market_data") in classes(rec)


def test_cli_a_missing_copy_is_not_checked_and_an_empty_one_is_a_problem(tmp_path, capsys):
    from ops import health_report as hr
    (tmp_path / "dl" / "logs").mkdir(parents=True)
    x = GOOD_LOGS[0]
    (tmp_path / "dl" / "logs" / x["file"]).write_text(f"daily-run success | mode evening | event e\ndata_asof {x['data_asof']} (x)\n")
    args = ["--daily-log", str(tmp_path / "dl"), "--tags", str(tmp_path / "tags.txt"), "--now", "2026-12-11T11:30:00+05:30",
            "--append-to", str(tmp_path / "out")]
    hr.main(args)
    out = capsys.readouterr().out
    assert "ledger_tag: state=NOT_CHECKED" in out and "OPERATIONAL ledger_tag" not in out
    (tmp_path / "tags.txt").write_text("")
    hr.main(args)
    assert "OPERATIONAL ledger_tag" in capsys.readouterr().out
    # the 10:31 slot: an unread runs.log is no "no newspaper facts" alarm
    assert hr.main(["--slot", "reader_1030", "--news-facts-runs", str(tmp_path / "none.log"), "--now",
                    "2026-12-11T10:33:00+05:30", "--append-to", str(tmp_path / "o2")]) == 0
    assert "NOT_CHECKED" in capsys.readouterr().out


@pytest.mark.parametrize("fails,read", [(0, True), (2, True), (3, False)])
def test_the_workflow_reads_each_copy_three_times(tmp_path, fails, read):
    """Runs the workflow's own step with a git that fails the first `fails` calls for each branch."""
    import os
    import shutil
    import subprocess
    import textwrap
    if shutil.which("bash") is None:
        pytest.skip("bash not available")
    wf = (REPO / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")
    body = wf.split("- name: Read-only copies of the branches and tags")[1].split("        run: |\n")[1].split("\n      - name:")[0]
    script = textwrap.dedent(body).replace("/tmp/", f"{tmp_path}/t/")
    (tmp_path / "t").mkdir()
    (tmp_path / "bin").mkdir()
    git = tmp_path / "bin" / "git"
    git.write_text(f"""#!/bin/bash
key=$(printf '%s' "$*" | grep -oE 'branch [a-z-]+|ls-remote' | tr ' ' '_'); f={tmp_path}/n_$key
if [ -n "$key" ]; then n=$(cat "$f" 2>/dev/null || echo 0); echo $((n+1)) > "$f"; [ "$n" -ge {fails} ] || exit 128; fi
case "$*" in
  *ls-remote*) echo "abc refs/tags/ledger-2026-12-10";;
  *clone*) d="${{@: -1}}"; mkdir -p "$d"; echo "2026-12-11 READ" > "$d/runs.log";;
  *manifest.json*) echo '{{}}';;
  *"log -1"*) echo "market data VERIFIED-OK run 1";;
  *) exit 1;;
esac
""")
    (tmp_path / "bin" / "sleep").write_text("#!/bin/bash\n")
    for f in (tmp_path / "bin").iterdir():
        f.chmod(0o755)
    r = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "TOKEN": "x", "GITHUB_REPOSITORY": "o/r"})
    assert r.returncode == 0, r.stderr
    got = {p.name for p in (tmp_path / "t" / "h").iterdir()}
    want = {"tags.txt", "runs.log", "filings_runs.log", "md_subject.txt", "md_manifest.json"}
    assert (want <= got) if read else not (want & got), got
