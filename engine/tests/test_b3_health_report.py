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
    rec = build(at(11, 8, 0), logs=[], runs=[], manifest={"target_session": "2026-12-09"}, tags=set(), latest=None)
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
                                       "status": "success", "mode": "evening", "data_asof": "2026-12-10"}]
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
    """The repo's block: the Claude filings step from 17 Dec 2026 (first reader run on the NF-1 feed states) to
    5 Jan 2027 (same last day as news_reader.json reader_expected); the runner route has no start date until RU-2."""
    sw = H.load_filings_route()
    assert sw["ok"] and sw["note"] is None
    by = {r["name"]: r for r in sw["routes"]}
    assert by["claude_filings_step"]["first_day"] == dt.date(2026, 12, 17)
    assert by["claude_filings_step"]["last_expected_day"] == H.load_reader_switch()["last_expected_day"]
    assert by["github_runner"]["first_day"] is None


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
