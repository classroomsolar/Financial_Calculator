"""OH-2 G089 (PLAN-MON, D46 workstream B; no scheduled task, D53): the health check's review record.

Every NEW OPERATIONAL problem in a health record opens one issue in review/issues.jsonl on branch daily-log (written in
the same daily-log commit as the record). Claude closes each in its next session with investigate / fix (a PR or a
commit) / verify (a GitHub run id). Open issues older than 1 day appear as a note in every health record (a red record
= GitHub e-mail to Jay). Fixtures only: no network, no git."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from ops import health_report as H

IST = H.IST
REPO = Path(__file__).resolve().parents[2]


def at(day, h, m=0):
    return dt.datetime(2026, 12, day, h, m, tzinfo=IST)


def rec(now, problems, expected="2026-12-10", prev="2026-12-10"):
    return {"checked_ist": now.isoformat(timespec="seconds"), "expected_session": expected,
            "checks": {"previous_session": {"date": prev}}, "problems": problems, "notes": []}


def p(check, text, cls="OPERATIONAL"):
    return {"class": cls, "check": check, "text": text}


def issues(root):
    f = Path(root) / H.REVIEW_FILE
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_operational_problem_opens_issue_and_fix_closes_it(tmp_path):
    r = rec(at(11, 11, 30), [p("morning_run", "morning list of 2026-12-11 not published (no morning run)"),
                             p("nse_filings", "NSE filings facts 2026-12-11 MISSING", cls="DEV_GAP")])
    H.review_update(tmp_path, r, at(11, 11, 30), run_id="4242")
    mine = [i for i in issues(tmp_path) if not i.get("backfill")]
    assert len(mine) == 1                                       # DEV_GAP opens nothing
    i = mine[0]
    assert i["check"] == "morning_run" and i["status"] == "OPEN" and i["date"] == "2026-12-11"
    assert i["id"] == "2026-12-11-01" and i["health_run"] == "4242" and i["key"] == "morning_run 2026-12-11"
    assert i["investigate"] is None and i["fix"] is None and i["verify"] is None and i["closed_ist"] is None
    assert r["review"]["opened"] == ["2026-12-11-01"]
    # Claude's next session closes it: investigate, fix (PR or commit), verify (the run id that proves it)
    H.close_issue(tmp_path, "2026-12-11-01", investigate="the 09:30 reader did not run; no dispatch",
                  fix="PR #160", verify="run 48812345678 morning list published", now=at(12, 9, 0))
    i = [x for x in issues(tmp_path) if x["id"] == "2026-12-11-01"][0]
    assert i["status"] == "CLOSED" and i["fix"] == "PR #160" and i["closed_ist"].startswith("2026-12-12T09:00")
    assert i["verify"] == "run 48812345678 morning list published"


def test_the_same_problem_in_later_records_opens_one_issue(tmp_path):
    for h in (11, 12, 13):
        H.review_update(tmp_path, rec(at(11, h), [p("morning_run", f"text at {h}")]), at(11, h))
    assert [i["key"] for i in issues(tmp_path) if not i.get("backfill")] == ["morning_run 2026-12-11"]
    # a session-bound check is keyed by the session it is about, so the next day's problem is a new issue
    H.review_update(tmp_path, rec(at(11, 9, 30), [p("market_data", "x")], expected="2026-12-10"), at(11, 9, 30))
    H.review_update(tmp_path, rec(at(12, 9, 30), [p("market_data", "x")], expected="2026-12-11"), at(12, 9, 30))
    keys = [i["key"] for i in issues(tmp_path) if not i.get("backfill")]
    assert keys == ["morning_run 2026-12-11", "market_data 2026-12-10", "market_data 2026-12-11"]
    ids = [i["id"] for i in issues(tmp_path) if not i.get("backfill")]
    assert ids == ["2026-12-11-01", "2026-12-11-02", "2026-12-12-01"]
    # a constant is keyed by its own text (CONSTANT_OUT_OF_DATE_<KEY>), so it stays one issue across days
    c = "CONSTANT_OUT_OF_DATE_PPF_RATE: a hand-kept constant is past its date"
    H.review_update(tmp_path, rec(at(12, 9, 31), [p("constants", c)]), at(12, 9, 31))
    H.review_update(tmp_path, rec(at(13, 9, 31), [p("constants", c)]), at(13, 9, 31))
    assert sum(1 for i in issues(tmp_path) if i["check"] == "constants") == 1
    # a closed issue is not opened again for the same key (the red record itself keeps e-mailing)
    H.close_issue(tmp_path, "2026-12-11-01", investigate="i", fix="abc1234", verify="run 48800000001", now=at(12, 10))
    H.review_update(tmp_path, rec(at(11, 15), [p("morning_run", "again")]), at(12, 10, 5))
    assert sum(1 for i in issues(tmp_path) if i["key"] == "morning_run 2026-12-11") == 1


def test_the_1030_slot_and_the_daily_reader_check_share_one_issue(tmp_path):
    """The 10:30 slot (reader_1030) and the daily record's reader check (due 10:45) report the same missing newspaper
    facts: one issue for the day, not two."""
    H.review_update(tmp_path, rec(at(11, 10, 33), [p("reader_1030", "no news facts by 10:30")]), at(11, 10, 33))
    H.review_update(tmp_path, rec(at(11, 11, 46), [p("reader", "newspaper reader 2026-12-11: no run")]), at(11, 11, 46))
    mine = [i for i in issues(tmp_path) if not i.get("backfill")]
    assert [(i["key"], i["check"]) for i in mine] == [("reader 2026-12-11", "reader_1030")]


def test_open_issues_older_than_one_day_are_a_note_in_every_record(tmp_path):
    H.review_update(tmp_path, rec(at(11, 11, 30), [p("ledger_tag", "tag ledger-2026-12-10 missing")]), at(11, 11, 30))
    same_day = rec(at(11, 18, 0), [])
    H.review_update(tmp_path, same_day, at(11, 18, 0))
    assert not any("open for more than 1 day" in n and "2026-12-11-01" in n for n in same_day["notes"])
    later = rec(at(12, 12, 0), [])
    H.review_update(tmp_path, later, at(12, 12, 0))
    note = [n for n in later["notes"] if "2026-12-11-01" in n]
    assert len(note) == 1 and "open for more than 1 day" in note[0] and "G089" in note[0]
    assert later["review"]["open"] >= 1 and "2026-12-11-01" in later["review"]["open_over_1_day"]
    assert later["problems"] == []                              # a note only: never red by itself


def test_backfill_of_11_dec_is_seeded_once_with_only_recorded_facts(tmp_path):
    """G089: the 11 Dec failures are backfilled once, when the file is created: the ledger-tag red runs (fixed by PR #54)
    and the missing morning run (cause: the reader did not run, G005). No verify run id is known, so both stay OPEN
    until Claude closes them with one."""
    H.review_update(tmp_path, rec(at(17, 11, 30), []), at(17, 11, 30))
    b = [i for i in issues(tmp_path) if i.get("backfill")]
    assert [i["check"] for i in b] == ["ledger_tag", "morning_run"] and all(i["date"] == "2026-12-11" for i in b)
    assert all(i["status"] == "OPEN" and i["verify"] is None for i in b)
    assert "48809360451" in b[0]["text"] and "48816482014" in b[0]["text"] and b[0]["fix"] == "PR #54"
    assert "G005" in b[1]["investigate"] and b[1]["fix"] is None
    H.review_update(tmp_path, rec(at(17, 12, 0), []), at(17, 12, 0))
    assert len([i for i in issues(tmp_path) if i.get("backfill")]) == 2          # seeded once


@pytest.mark.parametrize("fix,verify", [("", "run 48800000001"), ("PR #54", ""), ("PR #54", "looks fine"),
                                        ("fixed it", "run 48800000001"), ("PR #54", "run 12")])
def test_close_needs_investigate_a_pr_or_commit_and_a_run_id(tmp_path, fix, verify):
    H.review_update(tmp_path, rec(at(11, 11, 30), [p("morning_run", "x")]), at(11, 11, 30))
    with pytest.raises(ValueError):
        H.close_issue(tmp_path, "2026-12-11-01", investigate="why", fix=fix, verify=verify, now=at(12, 9))
    with pytest.raises(ValueError):
        H.close_issue(tmp_path, "2026-12-11-01", investigate=" ", fix="PR #54", verify="run 48800000001", now=at(12, 9))
    with pytest.raises(KeyError):
        H.close_issue(tmp_path, "no-such-id", investigate="a", fix="PR #54", verify="run 48800000001", now=at(12, 9))
    assert [i["status"] for i in issues(tmp_path) if i["id"] == "2026-12-11-01"] == ["OPEN"]


def test_a_broken_line_is_kept_and_never_lost(tmp_path):
    f = tmp_path / H.REVIEW_FILE
    f.parent.mkdir(parents=True)
    f.write_text('{"id": "x", "key": "k", "status": "OPEN", "opened_ist": "2026-12-10T10:00:00+05:30"}\nnot json\n',
                 encoding="utf-8")
    H.review_update(tmp_path, rec(at(11, 11, 30), [p("latest", "website/data/latest.json not readable on main")]),
                    at(11, 11, 30))
    lines = f.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith('{"id": "x"') and lines[1] == "not json" and len(lines) == 3
    assert not any(json.loads(x).get("backfill") for x in lines if x.startswith("{"))   # file existed: no seeding


def test_cli_records_and_closes(tmp_path, capsys):
    (tmp_path / "runs.log").write_text("", encoding="utf-8")
    args = ["--slot", "reader_1030", "--news-facts-runs", str(tmp_path / "runs.log"),
            "--now", "2026-12-11T10:33:00+05:30", "--append-to", str(tmp_path / "dl")]
    assert H.main(args) == 1
    opened = [i for i in issues(tmp_path / "dl") if not i.get("backfill")]
    assert [i["key"] for i in opened] == ["reader 2026-12-11"] and opened[0]["check"] == "reader_1030"
    rc = H.main(["close-issue", "--root", str(tmp_path / "dl"), "--id", opened[0]["id"],
                 "--investigate", "reader usage limit", "--fix", "abcdef1", "--verify", "run 48800000002",
                 "--now", "2026-12-12T09:00:00+05:30"])
    assert rc == 0 and "closed 2026-12-11-01" in capsys.readouterr().out
    assert H.main(["close-issue", "--root", str(tmp_path / "dl"), "--id", opened[0]["id"], "--investigate", "a",
                   "--fix", "nope", "--verify", "run 48800000002"]) == 2


def test_workflow_commits_the_review_file_in_the_same_daily_log_commit():
    wf = (REPO / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")
    add = wf.split("git -C /tmp/dl add")[1].splitlines()[0]
    assert "review" in add and "health" in add
    before = wf.split("git -C /tmp/dl add")[0].rstrip().splitlines()[-1]
    assert before.strip() == "mkdir -p /tmp/dl/actions_minutes /tmp/dl/review"   # a missing path would stage nothing
    assert wf.count("HEAD:refs/heads/daily-log") == 1                     # the one existing push, with its retries
    assert '--run-id "$GITHUB_RUN_ID"' in wf.split("- name: Health report")[1]


# ---------------------------------------------------------------- audit finding 08-7: one alert per problem per day
def finish(root, day, h, m, problems, *, slot="daily", states=None, run_id=None, actor="classroomsolar", monkeypatch=None):
    """One health run's last step (record, review, exit code) with the given problems."""
    monkeypatch.setenv("GITHUB_ACTOR", actor)
    monkeypatch.setenv("GITHUB_TRIGGERING_ACTOR", actor)
    now = at(day, h, m)
    ops = [x for x in problems if x["class"] == "OPERATIONAL"]
    r = {**rec(now, problems), "slot": slot, "operational": len(ops), "dev_gaps": 0, "ok": not ops}
    r["checks"].update({k: {"state": v} for k, v in (states or {}).items()})
    a = type("A", (), {"append_to": str(root), "run_id": run_id or f"{day}{h:02d}{m:02d}"})()
    return H._finish(a, now, r)


def test_the_same_open_problem_is_red_once_a_day(tmp_path, monkeypatch, capsys):
    """Fri 18 - Mon 21 Dec 2026: one failure gave six red mails, and every health run stays red while anything is open."""
    import functools
    run = functools.partial(finish, tmp_path, monkeypatch=monkeypatch)
    md = p("market_data", "the price job for 2026-12-10 failed (a later slot may still repair it): verify failed run 111")
    assert run(11, 19, 2, [md]) == 1
    again = p("market_data", "the price job for 2026-12-10 failed (a later slot may still repair it): verify failed run 222")
    assert run(11, 22, 1, [again]) == 0                                     # only a run number differs: the same problem
    assert "HEALTH RED" in capsys.readouterr().out                          # the record itself never says OK
    # a NEW fault beside it is red at once; then both are known
    assert run(11, 22, 30, [again, p("evening_run", "no successful evening run (it did not run)")]) == 1
    assert run(11, 22, 40, [again, p("evening_run", "no successful evening run (it did not run)")]) == 0
    # the same check with another cause is a change, so it is red again
    assert run(11, 23, 0, [again, p("evening_run", "no successful evening run (1 failed run(s))")]) == 1
    # repaired and broken again on the same day: red again
    assert run(11, 23, 10, [], states={"market_data": "OK", "evening_run": "OK"}) == 0
    assert run(11, 23, 20, [again]) == 1
    # still open on the next day: one red run that day
    assert run(12, 0, 30, [again]) == 1 and run(12, 9, 14, [again]) == 0


def test_an_alert_nobody_got_is_not_counted_as_told(tmp_path, monkeypatch):
    """GitHub mails the person whose run went red; after GR-4 its bot starts runs too (08-8)."""
    m = [p("morning_run", "morning list of 2026-12-11 not published (1 failed run(s))")]
    assert finish(tmp_path, 11, 11, 21, m, actor="github-actions[bot]", monkeypatch=monkeypatch) == 1
    assert finish(tmp_path, 11, 11, 46, m, monkeypatch=monkeypatch) == 1       # Jay's own (timer) run: the mail he gets
    assert finish(tmp_path, 11, 12, 30, m, monkeypatch=monkeypatch) == 0
    # a record pushed twice by the same run (a push that failed late) does not silence that run
    q = [p("ledger_tag", "tag ledger-2026-12-10 missing")]
    assert finish(tmp_path, 11, 13, 0, q, run_id="77", monkeypatch=monkeypatch) == 1
    assert finish(tmp_path, 11, 13, 1, q, run_id="77", monkeypatch=monkeypatch) == 1


def test_the_1031_slot_and_the_1145_reader_check_are_one_alert(tmp_path, monkeypatch):
    s = [p("reader_1030", "no news facts by 10:30 (D64): news-facts runs.log has no line for 2026-12-11; if papers ...")]
    d = [p("reader", "newspaper reader 2026-12-11: no run recorded in news-facts runs.log")]
    assert finish(tmp_path, 11, 10, 31, s, slot="reader_1030", monkeypatch=monkeypatch) == 1
    assert finish(tmp_path, 11, 10, 40, [], states={"reader": "PENDING"}, monkeypatch=monkeypatch) == 0
    assert finish(tmp_path, 11, 11, 46, d, states={"reader": "PROBLEM"}, monkeypatch=monkeypatch) == 0
    failed = [p("reader", "newspaper reader 2026-12-11: last status FAILED")]
    assert finish(tmp_path, 11, 12, 30, failed, monkeypatch=monkeypatch) == 1        # changed: it ran and failed


# ---------------------------------------------------------------- audit finding 08-12: a constant's end is said 14 days before
def _row(key, end, family="tax_rates"):
    return {"family": family, "key": key, "end": end, "kind": "valid_until", "expired": False,
            "source_file": "engine/config/costs_tax.json"}


ROWS = [_row("ltcg_rate", "2027-03-31"), _row("stcg_rate", "2027-03-31"), _row("tick_size", "2027-06-17"),
        {**_row("nse_holidays_2027", "2027-12-31", "holiday_list")}]


def _ending(day, rows=ROWS):
    now = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(11, 45), IST)
    return now, H.constants_ending(rows, now.date())


def test_a_constant_that_ends_in_14_days_is_one_problem_naming_all_keys():
    assert _ending("2027-03-16") [1] == ([], [])                                      # 15 days before: nothing yet
    probs, notes = _ending("2027-03-17")[1]
    assert len(probs) == 1 and probs[0]["class"] == "OPERATIONAL" and probs[0]["check"] == "constants_ending"
    assert "renew by 31 Mar 2027" in probs[0]["text"] and "ltcg_rate, stcg_rate" in probs[0]["text"] and notes == []
    assert "engine/config/costs_tax.json" in probs[0]["text"]
    assert _ending("2027-03-31")[1][0] and _ending("2027-04-01", [{**ROWS[0], "expired": True}])[1] == ([], [])
    # the NSE holiday list is never OPERATIONAL (B4-7): a note, and only while the next year's list is missing
    probs, notes = _ending("2027-12-20")[1]
    assert probs == [] and len(notes) == 1 and "2028" in notes[0] and "holiday" in notes[0]
    assert _ending("2027-12-20", ROWS + [_row("nse_holidays_2028", "2028-12-31", "holiday_list")])[1] == ([], [])


def test_the_end_of_a_constant_mails_at_14_days_and_at_3_days_only(tmp_path, monkeypatch):
    red = []
    for k in range(20):
        day = (dt.date(2027, 3, 13) + dt.timedelta(days=k)).isoformat()
        now, (probs, notes) = _ending(day)
        monkeypatch.setenv("GITHUB_ACTOR", "classroomsolar")
        monkeypatch.setenv("GITHUB_TRIGGERING_ACTOR", "classroomsolar")
        r = {**rec(now, probs), "slot": "daily", "operational": len(probs), "dev_gaps": 0, "ok": not probs}
        a = type("A", (), {"append_to": str(tmp_path), "run_id": str(k)})()
        if H._finish(a, now, r):
            red.append(day)
        elif "2027-03-17" < day <= "2027-03-31":
            assert r["ok"] and any("renew by 31 Mar 2027" in n for n in r["notes"]), day      # told: a note, not red
    assert red == ["2027-03-17", "2027-03-28"]


def test_the_health_check_reads_the_config_dates_not_latest_json(tmp_path, monkeypatch, capsys):
    from ops import expiry
    monkeypatch.setattr(expiry, "report", lambda day, *a, **k: [_row("ppf_rate", "2026-12-31", "other_rates")])
    H.main(["--now", "2026-12-22T11:45:00+05:30", "--append-to", str(tmp_path)])
    assert "OPERATIONAL constants_ending: renew by 31 Dec 2026: ppf_rate" in capsys.readouterr().out
