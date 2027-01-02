"""Audit A fixes, live/ops part (12 Dec 2026; PROJECT_MASTER 10.17): AUD-A-01, -02, -03, -04, -07, -13.
Fixtures only: no network (a local bare git repo for the publisher)."""
from __future__ import annotations

import copy
import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from decision import redfeed
from decision import todays_list as tl
from news import filings_mode
from ops import health_report as H
from redflags import filings as rf_filings
import validate_latest_json as V
from test_w6_news_engine import DATE, NOW, branch_files, filing, repo, write_in  # noqa: F401 (fixture)

REPO = Path(__file__).resolve().parents[2]
IST = rf_filings.IST
FAILED2 = {"Announcements": "ok", "Board Meetings": "empty", "Corporate Actions": "ok", "Financial Results": "failed",
           "Insider Trading": "empty", "Reason For Encumbrance": "failed"}


# ============================================================================ AUD-A-01 PARTIAL filings
def test_a01_run_status_partial_when_any_feed_failed():
    assert rf_filings.run_status(FAILED2, []) == "PARTIAL"
    assert rf_filings.run_status({"Announcements": "ok", "Board Meetings": "empty"}, []) == "OK"
    assert rf_filings.run_status({"A": "failed", "B": "failed"}, []) == "FAILED"
    assert rf_filings.run_status(None, []) == "OK"
    assert rf_filings.failed_feeds(FAILED2) == ["Financial Results", "Reason For Encumbrance"]


def test_a01_check_doc_accepts_partial_and_needs_the_failed_names():
    doc = rf_filings.build_doc(DATE, [], FAILED2, NOW)
    assert doc["status"] == "PARTIAL" and rf_filings.check_doc(doc) == []
    bad = {**doc, "feeds": {"Announcements": "ok"}}
    assert any("PARTIAL" in e for e in rf_filings.check_doc(bad))


def _write_day(root: Path, day: str, feeds: dict, status: str | None = None, items=()):
    doc = rf_filings.build_doc(day, list(items), feeds, dt.datetime.fromisoformat(day + "T09:37:00+05:30"))
    if status:
        doc["status"] = status                          # a file published before the fix said OK
    (root / day).mkdir(parents=True, exist_ok=True)
    rf_filings.file_path(root, day).write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize("legacy", [False, True])
def test_a01_load_window_today_partial_keeps_items_and_names(tmp_path, legacy):
    it = filing(published_ist=DATE + "T08:00:00+05:30")
    _write_day(tmp_path, DATE, FAILED2, status="OK" if legacy else None, items=[it])
    now = dt.datetime.fromisoformat(DATE + "T10:35:00+05:30")
    docs, st = rf_filings.load_window(tmp_path, now, 30)
    assert st["state"] == "PARTIAL" and st["failed_feeds"] == ["Financial Results", "Reason For Encumbrance"]
    assert "Reason For Encumbrance" in st["error"] and len(rf_filings.items_from(docs)) == 1
    # the next day it is simply an earlier day's file (STALE), never OK
    st2 = rf_filings.load_window(tmp_path, now + dt.timedelta(days=1), 30)[1]
    assert st2["state"] == "STALE" and st2["failed_feeds"] == []


def test_a01_pipeline_entry_and_news_status_carry_partial():
    fs = {"state": "PARTIAL", "latest": DATE, "files": 1, "items": 0, "bad": [],
          "failed_feeds": ["Financial Results", "Reason For Encumbrance"], "error": "x"}
    entry = redfeed.filings_status({"filings": fs})
    assert entry["status"] == "failed" and entry["state"] == "PARTIAL"
    assert entry["failed_feeds"] == ["Financial Results", "Reason For Encumbrance"]
    ns = tl.news_status({"date": DATE, "papers": [{"paper": "FE", "status": "READ"}]}, {"extra_sources": []}, entry,
                        {"status": "ok"})
    assert ns["filings_state"] == "PARTIAL" and ns["filings_failed_feeds"] == entry["failed_feeds"]
    assert ns["filings_published"] is True and ns["claude_free"] is False
    assert "partly checked today: Financial Results, Reason For Encumbrance failed" in ns["note"]
    row = next(r for r in ns["sources"] if r["source"] == "NSE_FILINGS")
    assert row["status"] == "PARTIAL" and row["reader_status"] == "PARTIAL"


def test_a01_pills_never_pass_or_say_clear_on_a_partial_day():
    base = next(v for v in json.loads((REPO / "website/data/test_vectors.json").read_text())["checks_passed"]
                if v["id"] == "CP1")["inputs"]
    ok = tl.checks_passed(base)
    part = tl.checks_passed({**base, "filings": "PARTIAL", "filings_failed": ["Reason For Encumbrance"]})
    p = {x["id"]: x for x in part["pills"]}
    assert p["NSE_FILINGS"]["state"] == "WARN"
    assert p["NSE_FILINGS"]["text"] == "NSE filings partly checked: Reason For Encumbrance failed"
    assert "clear" not in p["RED_FLAGS"]["text"] and part["passed"] == ok["passed"] - 1
    for st in ("STALE", "FAILED", "MISSING"):
        rf = {x["id"]: x for x in tl.checks_passed({**base, "filings": st})["pills"]}["RED_FLAGS"]
        assert rf["text"] == "Red flags: none found (NSE filings not checked today)"
    assert {x["id"]: x for x in ok["pills"]}["RED_FLAGS"]["text"] == "Red flags: clear"


def test_a01_validator_rules_on_news_status():
    s = json.loads((REPO / "website/data/sample_latest_2_1.json").read_text(encoding="utf-8"))
    assert V.validate(s, "2.1") == []

    def with_partial(names_ns, names_src, status="failed"):
        d = copy.deepcopy(s)
        d["pipeline_status"]["sources"]["red_flags_nse_filings_facts"] = {
            "status": status, "state": "PARTIAL", "failed_feeds": names_src, "error": "x",
            "asof": s["generated_at_ist"][:10]}
        t = d["todays_list"]
        t["news_status"].update(filings_state="PARTIAL", filings_failed_feeds=names_ns)
        for r in t["buy"] + t["watch"]:
            r["checks"] = tl.checks_passed(tl.check_inputs(d, r["symbol"], t["news_status"]))
        t["counts"] = tl.list_counts(t["buy"], t["watch"])
        t["list_hash"] = tl.recompute_hash(t)
        return [e for e in V.validate(d, "2.1") if "filings" in e or "PARTIAL" in e]
    assert with_partial(["Financial Results"], ["Financial Results"]) == []
    assert any("must name the failed feeds" in e for e in with_partial([], []))
    assert any("!= pipeline_status" in e for e in with_partial(["Financial Results"], ["Insider Trading"]))
    assert any("can not be status ok" in e for e in with_partial(["Financial Results"], ["Financial Results"], "ok"))


def test_a01_publish_writes_partial_and_names_the_failed_feeds_in_runs_log(tmp_path, repo):  # noqa: F811
    remote, clone = repo
    f = write_in(tmp_path, [], feeds=FAILED2)
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None) == 0
    doc = json.loads(subprocess.run(["git", "show", f"filings-facts:{DATE}/filings_{DATE}.json"], cwd=str(remote),
                                    capture_output=True, text=True).stdout)
    assert doc["status"] == "PARTIAL"
    log = subprocess.run(["git", "show", "filings-facts:runs.log"], cwd=str(remote), capture_output=True,
                         text=True).stdout
    assert log.startswith(f"{DATE} PARTIAL claude_digest items=0 ")
    assert log.rstrip().endswith("failed=Financial Results|Reason For Encumbrance")
    # the health check reads exactly this line (AUD-A-07)
    assert H.filings_runs(log) == [{"date": DATE, "status": "PARTIAL",
                                    "failed": ["Financial Results", "Reason For Encumbrance"]}]


@pytest.mark.parametrize("tail", [" session=cse_01AbC", " run=123", " slot=morning run=123", ""])
def test_as20_a_field_after_failed_is_not_part_of_the_feed_name(tail):
    """AS-20: filings_mode.publish writes session=<id> after failed=...; the last feed name swallowed it."""
    log = (f"{DATE} PARTIAL claude_digest items=0 2026-12-11T09:37:52+05:30 "
           f"failed=Financial Results|Announcements on 2026-12-10{tail}\n")
    assert H.filings_runs(log) == [{"date": DATE, "status": "PARTIAL",
                                    "failed": ["Financial Results", "Announcements on 2026-12-10"]}]


def test_as20_the_line_publish_writes_with_a_session_id(tmp_path, repo):  # noqa: F811
    remote, clone = repo
    f = write_in(tmp_path, [], feeds=FAILED2)
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None, session="cse_01AbC") == 0
    log = subprocess.run(["git", "show", "filings-facts:runs.log"], cwd=str(remote), capture_output=True,
                         text=True).stdout
    assert log.rstrip().endswith("|Reason For Encumbrance session=cse_01AbC")
    assert H.filings_runs(log)[-1]["failed"] == ["Financial Results", "Reason For Encumbrance"]


def test_a01_js_twin_has_the_same_partial_rule():
    js = (REPO / "website/assets/wealth_core.js").read_text(encoding="utf-8")
    assert "'NSE filings partly checked: ' + filingsFailedText(i.filings_failed) + ' failed'" in js
    assert "(NSE filings partly checked)" in js and "(NSE filings not checked today)" in js
    vec = json.loads((REPO / "website/data/test_vectors.json").read_text())
    ids = {v["id"] for v in vec["checks_passed"]} | {v["id"] for v in vec["check_inputs"]}
    assert {"CP25", "CP26", "CP27", "CI11", "CI12"} <= ids


# ============================================================================ AUD-A-07 health reads runs.log
def _hb(now, **kw):
    args = dict(expected=dt.date(2026, 12, 10), holidays=set(), logs=[], runs=[], manifest=None, md_subject=None,
                latest={"todays_list": {"news_status": {"filings_state": "MISSING"}}}, run_status=None, tags=set())
    args.update(kw)
    return H.build(now, **args)


def test_a07_health_uses_todays_filings_line_not_latest_json():
    now = dt.datetime(2026, 12, 11, 19, 48, tzinfo=IST)
    runs = H.filings_runs("2026-12-10 OK claude_digest items=0 2026-12-10T09:40:00+05:30\n"
                          "2026-12-11 OK claude_digest items=0 2026-12-11T09:37:52+05:30\n")
    rec = _hb(now, filings=runs)
    c = rec["checks"]["nse_filings"]
    assert c["state"] == "OK" and c["list_filings_state"] == "MISSING"
    assert not [p for p in rec["problems"] if p["check"] == "nse_filings"]
    part = H.filings_runs("2026-12-11 PARTIAL claude_digest items=0 2026-12-11T09:37:52+05:30 "
                          "failed=Financial Results|Reason For Encumbrance\n")
    rec = _hb(now, filings=part)
    assert rec["checks"]["nse_filings"]["failed_feeds"] == ["Financial Results", "Reason For Encumbrance"]
    p = [p for p in rec["problems"] if p["check"] == "nse_filings"][0]
    assert p["class"] == "DEV_GAP" and "PARTIAL" in p["text"] and "Reason For Encumbrance" in p["text"]
    # no line today: MISSING after the reader's due time, PENDING before, NOT_A_SESSION on a weekend
    assert _hb(now, filings=[])["checks"]["nse_filings"]["state"] == "MISSING"
    assert _hb(now.replace(hour=8), filings=[])["checks"]["nse_filings"]["state"] == "PENDING"
    sat = dt.datetime(2026, 12, 12, 12, 0, tzinfo=IST)
    assert _hb(sat, filings=None)["checks"]["nse_filings"]["state"] == "NOT_A_SESSION"
    assert _hb(now, filings=None)["checks"]["nse_filings"]["source"] == "filings-facts runs.log not readable"


def test_a07_workflow_clones_filings_facts_read_only():
    wf = (REPO / ".github/workflows/health_check.yml").read_text(encoding="utf-8")
    assert "--branch filings-facts" in wf and "--filings-runs /tmp/h/filings_runs.log" in wf
    assert "git -C /tmp/ff push" not in wf and "contents: write" in wf


# ============================================================================ AUD-A-02 second evening run
def test_a02_second_evening_run_without_events_keeps_the_anchor(tmp_path):
    from decision import ledger as led
    from test_audit_b3_ledger import FRIDAY, T, env, orders_of, persist, run, valid
    e = env(tmp_path)
    first = run(e, now=T(FRIDAY, 20, 0), mode="evening", persist=True)
    persist(e, first)
    anchor = (Path(e["ledger"]) / led.ANCHOR).read_text()
    again = run(e, now=T(FRIDAY, 21, 5), mode="evening", persist=True)
    assert orders_of(again) == [] and again["ledger_events"] == []
    assert led.ANCHOR not in again["side_files"]                     # nothing rewritten
    valid(again)
    assert any(str(n).startswith("PAPER_LEDGER_ANCHOR_KEPT") for n in again["notes"])     # the run log says so
    persist(e, again)
    assert (Path(e["ledger"]) / led.ANCHOR).read_text() == anchor
    # a first run of another mode on the same close still records its line
    mor = run(e, now=T("2026-12-07", 7, 30), mode="morning", persist=True)
    assert led.ANCHOR in mor["side_files"]


def _sh(cwd, *args):
    import os
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_a02_ledger_tag_skips_a_later_commit_with_the_same_ledger(tmp_path):
    from ops import ledger_tag as lt
    origin, work = tmp_path / "o.git", tmp_path / "w"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    _sh(work, "remote", "add", "origin", str(origin))
    _sh(work, "checkout", "-q", "-b", "paper-ledger")
    a = {"schema": 1, "events": 3, "head_sha": "cd" * 32, "data_asof": "2026-12-11", "nav_inr": 1000123.45,
         "written_ist": "2026-12-11T20:00:00+05:30", "runs": [{"mode": "evening"}]}

    def commit(anchor, ledger_text="l1\nl2\nl3\n", extra=None):
        (work / "ledger.jsonl").write_text(ledger_text)
        (work / "ledger_anchor.json").write_text(json.dumps(anchor))
        if extra:
            (work / "ranks.json").write_text(extra)
        _sh(work, "add", "-A")
        _sh(work, "commit", "-q", "-m", "paper ledger evening")
        _sh(work, "push", "-q", "origin", "HEAD:refs/heads/paper-ledger")
    commit(a)
    assert lt.tag(work, push=True)["status"] == "created"
    # the second evening run: new time, an extra runs row, another side file - same ledger, same anchor values
    commit({**a, "written_ist": "2026-12-11T21:05:00+05:30", "runs": [{"mode": "evening"}, {"mode": "evening"}]},
           extra="{}")
    fresh = tmp_path / "fresh"                                     # the workflow's depth-1 clone
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "paper-ledger", f"file://{origin}", str(fresh)],
                   check=True)
    out = lt.tag(fresh, push=True)
    assert out["status"] == "exists-same-ledger" and out["commit"] != out["head"]
    assert lt.main(["tag", "--repo", str(fresh), "--push"]) == 0
    # a changed ledger file with the same anchor values is still refused loudly
    commit({**a, "written_ist": "x"}, ledger_text="l1\nl2\nlX\n")
    with pytest.raises(lt.TagError, match="OTHER content"):
        lt.tag(work, push=True)


# ============================================================================ AUD-A-03 market-hours guard
def _T(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


MAN = {"target_session": "2026-12-09", "pending": [], "no_bar_for_target": [], "no_bar_limit": 15}


def test_a03_market_data_gated_triggers_skip_in_market_hours():
    from ops import schedule_guard as g
    for event, sched, trig in (("schedule", g.CRON_MD_MAIN, ""), ("schedule", g.CRON_MD_BACKUP, ""),
                               ("workflow_dispatch", "", "timer")):
        for h, m in ((8, 0), (9, 0), (11, 7), (15, 30)):          # from morning_from on (D215)
            gate = g.market_data_gate(event, sched, MAN, "x", _T("2026-12-10", h, m), trigger=trig)   # Thursday
            assert gate["run"] is False and "market hours" in gate["reason"] and "AUD-A-03" in gate["reason"]
        # outside the hours the old check decides (store behind -> run)
        assert g.market_data_gate(event, sched, MAN, "x", _T("2026-12-10", 7, 59), trigger=trig)["run"] is True
        assert g.market_data_gate(event, sched, MAN, "x", _T("2026-12-10", 15, 31), trigger=trig)["run"] is True
    # Jay's manual dispatch always runs; a weekend or an NSE holiday is not a session
    assert g.market_data_gate("workflow_dispatch", "", MAN, "x", _T("2026-12-10", 11, 0))["run"] is True
    assert g.market_data_gated("schedule", g.CRON_MD_MAIN) and g.market_data_gate(
        "schedule", g.CRON_MD_MAIN, MAN, "x", _T("2026-12-12", 11, 0))["run"] is True
    assert g.market_hours_now(_T("2026-12-10", 11, 0), holidays={"2026-12-10"}) is None


def test_a03_evening_chain_skips_in_market_hours_and_manual_keeps_the_list():
    from ops import schedule_guard as g
    gate = g.daily_gate("workflow_run", "", "", 7, [], "2026-12-10T03:00:00Z", _T("2026-12-10", 11, 0))
    assert gate["run"] is False and "market hours" in gate["reason"]
    assert gate["publish_latest"] is True
    eve = g.daily_gate("workflow_run", "", "", 7, [], "2026-12-10T14:00:00Z", _T("2026-12-10", 19, 40))
    assert eve["run"] is True and eve["publish_latest"] is True
    man = g.daily_gate("workflow_dispatch", "", "evening", 7, None, "", _T("2026-12-10", 11, 0))
    assert man["run"] is True and man["publish_latest"] is False and "NOT replaced" in man["reason"]
    assert g.daily_gate("workflow_dispatch", "", "evening", 7, None, "", _T("2026-12-10", 20, 0))["publish_latest"] is True
    # the morning run is meant for market hours: untouched
    mor = g.daily_gate("workflow_dispatch", "", "morning", 7, None, "", _T("2026-12-10", 10, 35), trigger="reader")
    assert mor["run"] is True and mor["publish_latest"] is True


def test_a03_workflow_keeps_latest_json_when_the_gate_says_so():
    wf = (REPO / ".github/workflows/daily_run.yml").read_text(encoding="utf-8")
    assert "publish_latest: ${{ steps.gate.outputs.publish_latest }}" in wf
    assert "PUBLISH_LATEST: ${{ needs.gate.outputs.publish_latest }}" in wf
    blk = wf[wf.index("- name: Commit latest.json only"):].split("\n      - name:")[0]
    assert blk.index('if [ "$PUBLISH_LATEST" = false ]') < blk.index("bash .github/scripts/publish_main.sh")


# ============================================================================ AUD-A-13 CI timeout
def test_a13_ci_test_job_has_time_enough():
    ci = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    head = ci[ci.index("\n  test:\n"):].split("steps:")[0]          # the test job's own settings
    assert "timeout-minutes: 60" in head


# ============================================================================ AUD-A-04 sell limit (JS rule; config + vectors)
def test_a04_sell_limit_config_and_vectors():
    cfg = json.loads((REPO / "engine/config/live_guard.json").read_text(encoding="utf-8"))["limit_price"]
    assert cfg["sell_live_factor"] == 0.995 and cfg["basis"] == "judgement" and "AUD-A-04" in cfg["sell_rule"]
    vec = {v["id"]: v for v in json.loads((REPO / "website/data/test_vectors.json").read_text())["safe_limit"]}
    assert vec["SL6"]["expect"]["price"] is None and "check the live price" in vec["SL6"]["expect"]["text"]
    assert vec["SL7"]["expect"]["price"] <= vec["SL7"]["live"]            # never above the live price after a gap
    js = (REPO / "website/assets/wealth_core.js").read_text(encoding="utf-8")
    assert "Math.max(a, b)" not in js                                     # the old previous-close floor is gone


# ============================================================================ AUD-A-02b evening guard vs store pushes
def test_a02b_evening_skip_uses_the_last_verified_store_commit(tmp_path, capsys):
    from ops import schedule_guard as g
    log = ("2026-12-11T21:40:00+05:30\tpast_members pass 3 run 99; live store files unchanged from abc (VERIFIED-OK)\n"
           "2026-12-11T20:10:00+05:30\tpast_members pass 2 run 99; live store files unchanged from abc (VERIFIED-OK)\n"
           "2026-12-11T19:20:00+05:30\tmarket data VERIFIED-OK run 48809360451\n")
    t, why = g.store_time_from_log(log)
    assert t == "2026-12-11T19:20:00+05:30" and "last verified store commit" in why
    runs = [{"id": 5, "conclusion": "success", "display_title": "daily-run mode evening",
             "run_started_at": "2026-12-11T14:00:00Z", "created_at": "2026-12-11T14:00:00Z"}]     # 19:30 IST
    now = dt.datetime(2026, 12, 11, 21, 45, tzinfo=IST)
    head = g.daily_gate("workflow_run", "", "", 6, runs, "2026-12-11T21:40:00+05:30", now)
    assert head["run"] is True                                     # the old rule: head time -> runs again
    assert g.daily_gate("workflow_run", "", "", 6, runs, t, now)["run"] is False
    # no verified commit in the log (e.g. an orphan 'market data pass N' head with new data): head time, runs
    assert g.store_time_from_log("2026-12-11T21:00:00+05:30\tmarket data pass 2 run 7\n")[0] == "2026-12-11T21:00:00+05:30"
    assert g.store_time_from_log("") == ("", "market-data log not readable")
    # the CLI: --store-log decides over --store-commit-time
    f = tmp_path / "md_log.txt"
    f.write_text(log)
    rj = tmp_path / "runs.json"
    rj.write_text(json.dumps({"workflow_runs": runs}))
    assert g.main(["daily-gate", "--event", "workflow_run", "--run-id", "6", "--runs", str(rj), "--store-commit-time",
                   "2026-12-11T21:40:00+05:30", "--store-log", str(f), "--now", now.isoformat()]) == 0
    out = capsys.readouterr().out
    assert "run=false" in out and "store_time_source=last verified store commit" in out
    wf = (REPO / ".github/workflows/daily_run.yml").read_text(encoding="utf-8")
    assert "--format='%cI%x09%s' > /tmp/md_log.txt" in wf and "--store-log /tmp/md_log.txt" in wf
