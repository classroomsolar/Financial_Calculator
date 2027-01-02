"""HS-1 (G287; register D147, D178): tools/apps_script/health_summary.gs, the one plain-words health e-mail a day. The real script
runs in the node harness (no network, no key): a green day, a red day, a Gemini failure, a holiday, a Saturday, a late health
check - and that it leaves the newspaper reader of the same Apps Script project alone. The records are SYNTHETIC, in the
shape engine/ops/health_report.py writes."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
from ops import health_report as hr  # noqa: E402

GS = REPO / "tools" / "apps_script" / "health_summary.gs"
READER = REPO / "tools" / "apps_script" / "gemini_reader.gs"
SRC = GS.read_text(encoding="utf-8") if GS.exists() else ""
READER_SRC = READER.read_text(encoding="utf-8")
MODEL = "synthetic-flash-lite"

RUNNER = r"""
const H = require(process.argv[1]), fs = require('fs');
const GS = fs.readFileSync(process.argv[2], 'utf8'), READER = fs.readFileSync(process.argv[3], 'utf8'), A = JSON.parse(fs.readFileSync(process.argv[4], 'utf8'));
const env = H.makeEnv({date: A.date, hhmm: A.hhmm, dow: String(A.dow), props: Object.assign({SUMMARY_MODEL: 'synthetic-flash-lite'}, A.props || {}),
  gemini: (n, i, e) => {
    if (A.gemini === 'busy') return {code: 503, body: {error: {message: 'high demand'}}};
    if (A.gemini === 'throw') throw new Error('timeout');
    if (A.gemini === 'garbage') return {code: 200, body: {candidates: [{content: {parts: [{text: 'sorry, no'}]}, finishReason: 'STOP'}]}};
    const items = JSON.parse(i.prompt.slice(i.prompt.indexOf('[')));
    return e.answer({lines: items.map(x => ({n: x.n, plain: (A.words && A.words[x.n]) || 'AI WORDS ' + 'abcdefgh'[x.n - 1] + ' about this line.'}))});
  },
  holidays: (url) => { const k = url.replace(/^.*\/(health|config|data)\//, ''); env.asked.push(url);
    const v = A.files[k]; return v === undefined ? H.response(404, 'Not Found') : v === 'ERROR' ? H.response(500, 'x') : H.response(200, typeof v === 'string' ? v : JSON.stringify(v)); }});
env.asked = [];
for (const k of A.unset || []) delete env.props[k];
if (A.triggers) env.triggers = A.triggers.map(h => ({handler: h}));
const before = JSON.stringify(env.props), ctx = H.load(A.both ? READER + '\n' + GS : GS, env);
const steps = [];
for (const s of A.run) { if (s.hhmm) env.clock.hhmm = s.hhmm; if (s.files) Object.assign(A.files, s.files); ctx[s.fn](); steps.push(env.mails.length); }
process.stdout.write(JSON.stringify({mails: env.mails, steps, triggers: env.triggers, calls: env.generateCalls.map(c => [c.model, c.parts]), prompts: env.generateCalls.map(c => c.prompt), asked: env.asked,
  props: env.props, before: JSON.parse(before), logs: env.logs, locks: env.locks, driveFiles: Object.keys(env.files).length}));
"""
HOLIDAYS = {"status": "VERIFIED", "years": {"2026": [{"date": "2026-11-24"}, {"date": "2026-12-25"}]}}


def rec(at, *, problems=(), notes=(), alerts=(), mailed=False, checks=None, slot="daily", trigger="workflow_dispatch timer", session=True, ok=None):
    c = {"market_data": {"state": "OK"}, "evening_run": {"state": "OK"}, "ledger_tag": {"state": "OK"}, "reader": {"state": "OK"}, "morning_run": {"state": "OK", "list_published": True},
         "nse_filings": {"state": "OK"}, "run_status": {"status": "NONE", "failed_at_ist": None, "banner_showing": False},
         "latest": {"generated_at_ist": at[:10] + "T10:23:10+05:30", "data_asof": "2026-12-23", "list_mode": "morning", "list_status": "FINAL", "buy": 0, "watch": 20}}
    for k, v in (checks or {}).items():
        c[k] = {**c.get(k, {}), **v}
    return {"schema": "health 1", "checked_ist": at + "+05:30", "trigger": trigger, "slot": slot, "session_today": session, "checks": c, "problems": list(problems), "notes": list(notes),
            "operational": sum(p["class"] == "OPERATIONAL" for p in problems), "ok": not problems if ok is None else ok, "alerts": list(alerts), "alert_mailed": mailed}


def prob(check, text, cls="OPERATIONAL"):
    return {"class": cls, "check": check, "text": text}


FREE = "GitHub Actions: 6120 minutes this month; public repo - standard runners are free (D87)"
FILINGS = "NSE filings facts 2026-12-24 PARTIAL (Announcements failed) (route github_runner expected)"
FILINGS_KEY = "nse_filings 2026-12-24|NSE filings facts #-#-# PARTIAL (Announcements failed) (route github_runner expected)"
NO_LIST = "morning list of 2026-12-24 not published (no morning run)"
RENEW = "renew by 31 Dec 2026: ppf_rate (engine/config/costs_tax.json); after that day the numbers they feed are blocked until a new dated entry from the official source is added"


def go(tmp_path, records, *, date="2026-12-24", dow=4, hhmm="11:50", run=None, holidays=HOLIDAYS, status=None, files=None, **more):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    f = {f"{date}.json": {"schema": "health 1", "date": date, "records": records} if records is not None else None,
         "nse_holidays.json": holidays, "run_status.json": status or {"schema": "run_status 1", "status": "NONE"}}
    f.update(files or {})
    arg = tmp_path / "a.json"
    arg.write_text(json.dumps({"date": date, "dow": dow, "hhmm": hhmm, "files": {k: v for k, v in f.items() if v is not None}, "run": run or [{"fn": "healthSummary"}], **more}), encoding="utf-8")
    r = subprocess.run([node, "-e", RUNNER, str(ENGINE / "tests" / "gs_harness" / "apps_script_env.js"), str(GS), str(READER), str(arg)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout)


# ---------------------------------------------------------------- the four cases of the plan
def test_green_day(tmp_path):
    r = go(tmp_path, [rec("2026-12-24T11:42:00", notes=[FREE])])
    m = r["mails"][0]
    assert len(r["mails"]) == 1 and m["to"] == "owner@example.invalid"
    assert m["subject"] == "MarketMind health 24 Dec 2026: all fine"
    first = m["body"].split("\n")[0]
    assert first == "Everything is fine today (Thu 24 Dec 2026)."
    assert "0 BUY" in m["body"] and "20 WATCH" in m["body"] and "10:23 IST" in m["body"]
    assert "RED" not in m["body"] and "AMBER" not in m["body"] and "6120" not in m["body"]      # a routine note is not a warning
    assert r["calls"] == []                                                                      # nothing to put into words: no request


def test_red_day(tmp_path):
    r = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("morning_run", NO_LIST), prob("nse_filings", FILINGS)], notes=[RENEW, FREE],
                          alerts=["morning_run 2026-12-24|x"], mailed=True)])
    m, body = r["mails"][0], r["mails"][0]["body"]
    assert m["subject"] == "MarketMind health 24 Dec 2026: 2 red, 1 amber"
    assert body.split("\n")[0] == "Not everything is fine today (Thu 24 Dec 2026): 2 red, 1 amber."
    assert body.index("RED") < body.index("AI WORDS a") < body.index("AI WORDS b") < body.index("AMBER") < body.index("AI WORDS c")
    assert body.count("What to do:") == 3 and "daily-run" in body and "mode morning" in body
    assert "runbook 5.2" in body.lower() and "(check: morning_run)" in body
    assert r["calls"] == [[MODEL, 1]] and "SYNTHETIC-NOT-A-KEY" not in json.dumps(r["mails"] + r["logs"])
    assert "IST" in body and not re.search(r"\b(UTC|PT|PST)\b", body)


@pytest.mark.parametrize("how", ["busy", "throw", "garbage"])
def test_gemini_failure_sends_the_same_mail_without_ai(tmp_path, how):
    recs = [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)], notes=[RENEW])]
    a, b = go(tmp_path, recs)["mails"][0], go(tmp_path, recs, gemini=how)
    m = b["mails"][0]
    assert len(b["mails"]) == 1 and m["subject"] == a["subject"] and m["body"].split("\n")[0] == a["body"].split("\n")[0]
    assert FILINGS in m["body"] and RENEW in m["body"] and "AI WORDS" not in m["body"] and "Written without AI" in m["body"]
    assert m["body"].count("What to do:") == a["body"].count("What to do:") == 2
    assert len(b["calls"]) == 1                                                                  # one request a day, never a second try


def test_nse_holiday_no_mail(tmp_path):
    r = go(tmp_path, [rec("2026-12-25T11:42:00", session=False)], date="2026-12-25", dow=5)
    assert r["mails"] == [] and r["calls"] == [] and r["triggers"] == []
    # the holiday file cannot be read: the health record itself says that it is no session day
    r = go(tmp_path, [rec("2026-12-25T11:42:00", session=False)], date="2026-12-25", dow=5, holidays="ERROR")
    assert r["mails"] == []
    assert go(tmp_path, [rec("2026-12-27T11:42:00", session=False)], date="2026-12-27", dow=0)["mails"] == []        # Sunday


# ---------------------------------------------------------------- not the same mail twice
def test_a_problem_that_was_already_mailed_today_is_not_told_as_new(tmp_path):
    recs = [rec("2026-12-24T10:51:00", problems=[prob("nse_filings", FILINGS)], alerts=[FILINGS_KEY], mailed=True),
            rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS), prob("market_data", "market data for 2026-12-23 not published by 2026-12-24 09:00 IST: x")], alerts=["market_data 2026-12-23|x"], mailed=False)]
    body = go(tmp_path, recs)["mails"][0]["body"]
    a, b = [x for x in re.split(r"\n(?=\d+\. )", body) if re.match(r"\d+\. ", x)][:2]
    assert "Already mailed today by the health check" in a and "not a second problem" in a
    assert "Already mailed" not in b
    other = [dict(recs[0], alerts=["nse_filings 2026-12-24|NSE filings facts #-#-# FAILED"]), rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])]
    assert "Already mailed" not in go(tmp_path, other)["mails"][0]["body"].split("What to do")[0]                       # another cause is news


def test_a_missing_list_points_to_the_timers_mail(tmp_path):
    body = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("morning_run", NO_LIST)], alerts=["x|y"], mailed=True)])["mails"][0]["body"]
    assert "timer mailed you" in body and "same problem" in body


def test_what_was_mailed_as_red_and_is_fine_now_is_said_once(tmp_path):
    recs = [rec("2026-12-24T10:51:00", problems=[prob("nse_filings", FILINGS)], alerts=[FILINGS_KEY], mailed=True), rec("2026-12-24T11:42:00")]
    m = go(tmp_path, recs)["mails"][0]
    assert m["subject"].endswith("all fine") and "Solved since the morning: nse_filings" in m["body"]


def test_one_mail_a_day_and_a_failed_send_does_not_count(tmp_path):
    r = go(tmp_path, [rec("2026-12-24T11:42:00")], run=[{"fn": "healthSummary"}, {"fn": "healthSummary", "hhmm": "12:02"}])
    assert r["steps"] == [1, 1] and r["props"]["HS_MAIL_DAY"] == "2026-12-24"
    assert SRC.index("MailApp.sendEmail(") < SRC.index("setProperty('HS_MAIL_DAY'")


# ---------------------------------------------------------------- the health check comes late, or not at all
def test_it_waits_for_the_health_check_and_then_sends(tmp_path):
    early = {"schema": "health 1", "date": "2026-12-24", "records": [rec("2026-12-24T10:51:00")]}
    late = {"schema": "health 1", "date": "2026-12-24", "records": [rec("2026-12-24T10:51:00"), rec("2026-12-24T11:58:00")]}
    r = go(tmp_path, None, files={"2026-12-24.json": early}, hhmm="11:40", triggers=["healthSummary", "readerTick"],
           run=[{"fn": "healthSummary"}, {"fn": "healthSummaryRetry", "hhmm": "11:59", "files": {"2026-12-24.json": late}}])
    assert r["steps"] == [0, 1] and "all fine" in r["mails"][0]["subject"]
    assert sorted(t["handler"] for t in r["triggers"]) == ["healthSummary", "readerTick"]                                  # its one-off trigger is gone again


@pytest.mark.parametrize("files, word", [({}, "no health record"), ({"2026-12-24.json": "ERROR"}, "could not be read"), ({"2026-12-24.json": "{broken"}, "could not be read"),
                                         ({"2026-12-24.json": {"records": [rec("2026-12-24T10:51:00")]}}, "last health check today was at 10:51")])
def test_no_health_check_is_a_red_line_never_all_fine_and_never_silence(tmp_path, files, word):
    run = [{"fn": "healthSummary", "hhmm": "11:50"}] + [{"fn": "healthSummaryRetry", "hhmm": h} for h in ("12:02", "12:14", "12:26", "12:38")]
    r = go(tmp_path, None, files=files, run=run)
    assert r["steps"][-1] == 1 and r["steps"][0] == 0, r["steps"]
    m = r["mails"][0]
    assert "1 red" in m["subject"] and "health-check" in m["body"] and word in go(tmp_path, None, files=files, run=run, gemini="busy")["mails"][0]["body"]
    assert not [t for t in r["triggers"] if t["handler"] == "healthSummaryRetry"]


# ---------------------------------------------------------------- Saturday
def test_saturday_reads_the_weekly_run(tmp_path):
    sat = dict(date="2026-12-26", dow=6)
    weekly = "workflow_run daily-run mode weekly trigger timer attempt 1 %s run 50439071257"
    ok = go(tmp_path, [rec("2026-12-26T09:14:00", session=False, trigger=weekly % "success")], **sat)["mails"]
    assert ok[0]["subject"] == "MarketMind health 26 Dec 2026: all fine" and "weekly run" in ok[0]["body"]
    bad = go(tmp_path, [rec("2026-12-26T09:14:00", session=False, trigger=weekly % "failure")], gemini="busy", **sat)["mails"]
    assert "1 red" in bad[0]["subject"] and "mode weekly" in bad[0]["body"]
    run = [{"fn": "healthSummary"}] + [{"fn": "healthSummaryRetry"}] * 4
    none = go(tmp_path, [rec("2026-12-26T01:14:00", session=False)], run=run, gemini="busy", **sat)
    assert none["steps"][0] == 0 and "1 red" in none["mails"][0]["subject"] and "weekly" in none["mails"][0]["body"]


# ---------------------------------------------------------------- run_status.json: the red banner
def test_the_red_banner_counts_only_while_no_later_list_is_out(tmp_path):
    failed = {"schema": "run_status 1", "status": "FAILED", "mode": "morning", "failed_step": "Build latest.json", "failed_at_ist": "2026-12-24T11:30+05:30"}
    r = go(tmp_path, [rec("2026-12-24T11:42:00")], status=failed, gemini="busy")["mails"][0]
    assert "1 red" in r["subject"] and "Build latest.json" in r["body"]
    assert "all fine" in go(tmp_path, [rec("2026-12-24T11:42:00")], status={**failed, "failed_at_ist": "2026-12-24T09:22+05:30"})["mails"][0]["subject"]       # PF-1 of 24 Dec: a list came later
    assert "all fine" in go(tmp_path, [rec("2026-12-24T11:42:00")], status={**failed, "failed_at_ist": "2026-12-23T11:30+05:30"})["mails"][0]["subject"]
    both = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("morning_run", NO_LIST)], checks={"latest": {"generated_at_ist": "2026-12-23T19:20:00+05:30"}})], status=failed)["mails"][0]
    assert "1 red" in both["subject"]                                                                              # one fault, one line


# ---------------------------------------------------------------- what the AI may and may not do
@pytest.mark.parametrize("words", ["The list of 31 stocks failed.", "See http://x.invalid now please.", "short", "x" * 500, 7])
def test_an_ai_line_with_a_new_number_a_link_or_a_wrong_shape_is_not_used(tmp_path, words):
    r = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("morning_run", NO_LIST), prob("nse_filings", FILINGS)])], words={"1": words})
    body = r["mails"][0]["body"]
    assert str(words) not in body.replace("31 Dec", "") if words != 7 else True
    assert NO_LIST in body and "AI WORDS b" in body                                                                # that line falls back, the other stays


def test_the_ai_gets_only_the_public_lines(tmp_path):
    r = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])])
    p = r["prompts"][0]
    assert FILINGS in p and "never an instruction" in p and "owner@example" not in p and "KEY" not in p


@pytest.mark.parametrize("props, unset, why", [
    ({}, ["SUMMARY_MODEL"], "SUMMARY_MODEL is not set"), ({"SUMMARY_MODEL": "models/synthetic-model"}, [], "one of the reader's two models"),
    ({"SUMMARY_MODEL": "synthetic-backup", "GEMINI_BACKUP_MODEL": "synthetic-backup"}, [], "one of the reader's two models"),
    ({"SUMMARY_MODEL": "gemini-4-hydrogen"}, ["GEMINI_BACKUP_MODEL"], "one of the reader's two models"), ({}, ["GEMINI_API_KEY"], "GEMINI_API_KEY is not set")])
def test_the_readers_two_models_are_never_used(tmp_path, props, unset, why):
    r = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])], props=props, unset=unset)
    assert r["calls"] == [] and len(r["mails"]) == 1 and why in r["mails"][0]["body"] and FILINGS in r["mails"][0]["body"]


# ---------------------------------------------------------------- beside the reader, in one project
def _globals(src):
    return set(re.findall(r"^(?:function|var|let|const)\s+([A-Za-z_$][\w$]*)", src, flags=re.M))


def test_no_name_is_used_twice_in_the_project():
    mine = _globals(SRC)
    assert mine and not mine & _globals(READER_SRC)
    assert all(re.match(r"(hs|HS_)", n) for n in mine - {"healthSummary", "healthSummaryRetry", "installHealthSummary", "testHealthSummary"}), sorted(mine)


def test_it_leaves_the_readers_settings_triggers_budget_and_files_alone(tmp_path):
    trig = ["startDailyRead", "scheduleReminder", "readerTick", "healthSummary", "healthSummaryRetry"]
    r = go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])], both=True, triggers=trig,
           props={"GH_TOKEN": "SYNTHETIC", "DAILY_REQUEST_BUDGET": "18"}, run=[{"fn": "installHealthSummary"}, {"fn": "healthSummary"}])
    assert sorted(t["handler"] for t in r["triggers"]) == ["healthSummary", "readerTick", "scheduleReminder", "startDailyRead"]
    new = next(t for t in r["triggers"] if t["handler"] == "healthSummary")
    assert (new["hour"], new["minute"]) == (9, 45)           # D215: early enough for either set; it waits for health_mail
    assert {k: v for k, v in r["props"].items() if not k.startswith("HS_") and k != "DAY_TIMES"} == r["before"] and r["locks"] == 0 and r["driveFiles"] == 0
    for word in ("DAILY_REQUEST_BUDGET", "GH_TOKEN", "DriveApp", "LockService", "readerTick", "startDailyRead", "used_by"):
        assert word not in re.sub(r"//.*", "", SRC), word
    assert "deleteProperty" not in SRC and "api.github.com" not in SRC                                           # no token, nothing started
    assert re.search(r"var DEFAULT_BACKUP_MODEL = '([\w.-]+)'", READER_SRC).group(1) == re.search(r"var HS_READER_BACKUP_DEFAULT = '([\w.-]+)'", SRC).group(1)


def test_the_test_function_sends_a_marked_mail_and_changes_nothing(tmp_path):
    r = go(tmp_path, None, date="2026-12-25", dow=5, hhmm="20:10", triggers=["healthSummary"], run=[{"fn": "testHealthSummary"}],
           files={"2026-12-24.json": {"records": [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])]}})
    m = r["mails"][0]
    assert m["subject"].startswith("[TEST] MarketMind health 24 Dec 2026") and "This is a test" in m["body"] and "AI WORDS a" in m["body"]
    assert "HS_MAIL_DAY" not in r["props"] and [t["handler"] for t in r["triggers"]] == ["healthSummary"]
    log = "\n".join(r["logs"])
    assert "HS7" in log and MODEL in log and "Gemini answered: yes" in log and "SYNTHETIC-NOT-A-KEY" not in log
    log = "\n".join(go(tmp_path, [rec("2026-12-24T11:42:00", problems=[prob("nse_filings", FILINGS)])], run=[{"fn": "testHealthSummary"}], gemini="busy")["logs"])
    assert "Gemini answered: NO" in log and "503" in log


# ---------------------------------------------------------------- every line the health check can write has plain words
def test_every_check_of_the_health_report_has_its_words_and_step():
    src = (ENGINE / "ops" / "health_report.py").read_text(encoding="utf-8")
    names = set(re.findall(r'_prob\("[A-Z_]+"(?: if [^,]+)?, "(\w+)"', src)) | set(re.findall(r'_prob\("OPERATIONAL" if route_on else "DEV_GAP", "(\w+)"', src))
    assert len(names) >= 11
    words = SRC.split("var HS_WORDS = {")[1].split("\n};")[0]
    for n in names:
        assert re.search(rf"^  {n}: \[", words, flags=re.M), n


@pytest.mark.parametrize("note, level", [
    (FREE, None), ("GitHub Actions: 4776 minutes this month ($26.51 of $12, 220.9%): over 90% of the included allowance - Actions stop when it is used up (no payment method, D81)", "AMBER"),
    (RENEW, "AMBER"), ("morning list of 2026-12-24 was LATE: published 11:41 IST, due by 11:20 IST - the outside timer or the first run did not deliver it (08-1)", "AMBER"),
    ("5 review issue(s) open for more than 1 day in daily-log review/issues.jsonl: a - Claude's next session closes each with investigate / fix (PR or commit) / verify (run id) (G089)", None),
    ("the NSE holiday list for 2027 is not in engine/config/nse_holidays.json yet; add it from NSE's own circular (08-12, G052)", "AMBER"),
    (hr.unread_note("tags"), "AMBER"), ("a note nobody has written yet", "AMBER")])
def test_notes_are_amber_except_the_routine_ones(tmp_path, note, level):
    m = go(tmp_path, [rec("2026-12-24T11:42:00", notes=[note])], gemini="busy")["mails"][0]
    assert ("1 amber" in m["subject"]) == (level == "AMBER") and (note in m["body"]) == (level == "AMBER")
    assert m["body"].startswith("Nothing is broken today" if level else "Everything is fine today")


def test_it_reads_the_real_shape_of_the_health_file(tmp_path):
    """health_report.append writes what this script reads: a record built by the engine itself, on a red morning."""
    import datetime as dt
    now = dt.datetime(2026, 12, 24, 11, 42, tzinfo=hr.IST)
    r = hr.build(now, expected=dt.date(2026, 12, 23), holidays=set(), logs=[], runs=[], manifest=None, md_subject=None, latest=None, run_status=None, tags=set(), filings=[])
    r["alerts"], r["alert_mailed"] = [hr.alert_key(p, r) for p in r["problems"]], True
    doc = hr.append(tmp_path / "h.json", r)
    m = go(tmp_path, doc["records"], gemini="busy")["mails"][0]
    assert r["problems"] and f"{len(r['problems'])} red" in m["subject"]
    for p in r["problems"]:
        assert p["text"] in m["body"] and f"(check: {p['check']})" in m["body"]


def test_the_setup_text_is_complete():
    for word in ("MarketMind Gemini reader", "SUMMARY_MODEL", "installHealthSummary", "testHealthSummary", "health_mail", "aistudio.google.com/rate-limit", "07:15 and 13:00"):
        assert word in SRC, word
    assert "gemini-3.5-flash-lite" in SRC and not re.search(r"AIza[\w-]{10}", SRC)
