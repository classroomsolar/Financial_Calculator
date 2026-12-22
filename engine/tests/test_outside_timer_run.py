"""The outside timer (.github/scripts/outside_timer.gs) RUN in node with stubbed Google services (audit findings 08-8,
08-10, 10-9); the older tests in test_batch_o_timer.py only read its text. Offline: no request leaves the machine."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TIMER = REPO / ".github" / "scripts" / "outside_timer.gs"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8'), S = JSON.parse(process.argv[2]);
let now = 0; const W = { calls: [], mails: [], log: [], sleeps: [], threw: [], trig: [] };
const props = Object.assign({ GH_TOKEN: 'x' }, S.props || {});
const ist = () => new Date(now + 19800000);
const builder = h => { const o = { h, getHandlerFunction: () => h }, c = {};
  for (const k of ['timeBased', 'everyDays', 'inTimezone']) c[k] = () => c;
  for (const k of ['atHour', 'nearMinute', 'after']) c[k] = v => { o[k] = v; return c; };
  c.create = () => { W.trig.push(o); return o; }; return c; };
let codes = [];
const ctx = { Logger: { log: x => W.log.push(String(x)) }, encodeURIComponent, JSON, Math, Number, String,
  Date: class extends Date { constructor(...a) { a.length ? super(...a) : super(now); } },
  PropertiesService: { getScriptProperties: () => ({ getProperty: k => k in props ? props[k] : null,
                                                     setProperty: (k, v) => { props[k] = v; } }) },
  Session: { getEffectiveUser: () => ({ getEmail: () => 'owner@example.invalid' }) },
  MailApp: { sendEmail: (to, subject, body) => { if (S.mail_fails_first && !W.failed) { W.failed = 1; throw new Error('mail quota'); }
                                                 W.mails.push(subject + '\n' + body); } },
  Utilities: { sleep: ms => W.sleeps.push(ms), formatDate: (d, tz, f) => { const i = new Date(d.getTime() + 19800000);
    return f === 'yyyy-MM-dd' ? i.toISOString().slice(0, 10)
      : String({ H: i.getUTCHours(), m: i.getUTCMinutes(), s: i.getUTCSeconds(), u: i.getUTCDay() || 7 }[f]); } },
  UrlFetchApp: { fetch: (u, o) => { const get = !(o && o.method === 'post');
    W.calls.push(get ? 'GET ' + u.split('/workflows/')[1].split('?')[0] : u.split('/workflows/')[1].split('/')[0] + ' ' + o.payload);
    const c = codes.length > 1 ? codes.shift() : codes[0]; if (c === 'throw') throw new Error('timeout');
    const code = get ? (S.get_code || 200) : c;
    return { getResponseCode: () => code, getContentText: () => JSON.stringify({ workflow_runs: S.runs || [] }) }; } },
  ScriptApp: { getProjectTriggers: () => W.trig.slice(), deleteTrigger: t => { W.trig = W.trig.filter(x => x !== t); }, newTrigger: builder } };
vm.createContext(ctx); vm.runInContext(src, ctx);
for (const h of S.old_triggers || []) builder(h).create();
for (const st of S.steps) { now = Date.parse(st.at); codes = (st.codes || [204]).slice();
  try { ctx[st.fn](); } catch (e) { W.threw.push(st.fn + ': ' + e.message); } }
W.props = props; W.trig = W.trig.map(o => Object.assign({}, o, { getHandlerFunction: undefined }));
console.log(JSON.stringify(W));
"""


def world(*steps, **kw) -> dict:
    s = {"steps": [dict(zip(("fn", "at", "codes"), x)) for x in steps], **kw}
    r = subprocess.run(["node", "-e", HARNESS, str(TIMER), json.dumps(s)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def t(hm, day="2026-12-22"):
    return f"{day}T{hm}:00+05:30"


# ---------------------------------------------------------------- 08-10: one short GitHub fault, one failed mail
@pytest.mark.parametrize("codes", [[502, 204], ["throw", 204], [429, 200], [500, "throw", 204]])
def test_a_short_github_fault_is_tried_again(codes):
    w = world(("morningBackup", t("10:45"), codes))
    assert len(w["calls"]) == len(codes) and w["mails"] == [] and w["sleeps"] == [5000] * (len(codes) - 1)


@pytest.mark.parametrize("code", [401, 403, 404, 422])
def test_a_refusal_is_final_and_mailed_at_once(code):
    w = world(("morningBackup", t("10:45"), [code]))
    assert len(w["calls"]) == 1 and len(w["mails"]) == 1 and f"code {code}" in w["mails"][0]


@pytest.mark.parametrize("codes,word", [([503], "503"), (["throw"], "exception")])
def test_a_lasting_fault_stops_after_three_tries_and_mails_once(codes, word):
    w = world(("morningBackup", t("10:45"), codes), ("marketDataMain", t("19:05"), codes))
    assert len(w["calls"]) == 6 and len(w["mails"]) == 1 and word in w["mails"][0]


def test_a_mail_that_failed_does_not_silence_the_day():
    w = world(("readerAlertFire", t("10:31"), [401]), ("marketDataMain", t("19:05"), [401]),
              ("marketDataRetry", t("22:05"), [401]), mail_fails_first=True)
    assert len(w["mails"]) == 1 and "market_data.yml" in w["mails"][0]


# ---------------------------------------------------------------- 08-8: a morning run that failed always reaches Jay
def run(conclusion, title="daily-run mode morning trigger reader attempt 1", at="2026-12-22T05:05:00Z", status="completed"):
    return {"id": 1, "display_title": title, "conclusion": conclusion, "status": status, "created_at": at}


def test_a_failed_morning_run_is_mailed_and_started_once_more():
    """After GR-4 GitHub's bot starts the morning run and its retry, and GitHub mails nobody when they fail."""
    w = world(("morningWatch", t("11:20")), runs=[run("failure"), run("failure", "daily-run mode morning trigger retry attempt 2")])
    assert len(w["mails"]) == 1 and "failed" in w["mails"][0] and "actions/workflows/daily_run.yml" in w["mails"][0]
    assert w["calls"] == ["GET daily_run.yml/runs", 'daily_run.yml {"ref":"main","inputs":{"mode":"morning","trigger":"timer"}}']


@pytest.mark.parametrize("runs", [[run("success"), run("failure")],            # the retry or the 10:45 slot made it
                                  [run(None, status="in_progress")]])            # still building, nothing failed
def test_no_mail_when_the_list_is_out_or_being_built(runs):
    w = world(("morningWatch", t("11:20")), runs=runs)
    assert w["mails"] == [] and w["calls"] == ["GET daily_run.yml/runs"]


@pytest.mark.parametrize("runs", [[], [run("success", at="2026-12-22T00:10:00Z")],        # 05:40 IST: not today's list
                                  [run("success", "daily-run mode evening trigger workflow_run attempt 1")],
                                  # a GitHub cron delivered at 09:33 IST: its gate skipped it, so it built no list
                                  [run("success", "daily-run mode morning trigger schedule attempt 1", at="2026-12-22T04:03:00Z")]])
def test_no_morning_run_at_all_is_mailed_too(runs):
    w = world(("morningWatch", t("11:20")), runs=runs)
    assert len(w["mails"]) == 1 and "no morning run" in w["mails"][0]


def test_the_watch_has_its_own_mail_of_the_day_and_never_runs_at_the_weekend():
    w = world(("healthCheck", t("10:20"), [401]), ("morningWatch", t("11:20"), [401]), ("morningWatch", t("11:25"), [401]),
              runs=[run("failure")])
    assert len(w["mails"]) == 2                                    # the refused start, and the failed morning run
    assert world(("morningWatch", t("11:20", "2026-12-26")), runs=[run("failure")])["calls"] == []
    # the run list not readable: Jay is told that the check itself did not work
    bad = world(("morningWatch", t("11:20")), get_code=503)
    assert len(bad["mails"]) == 1 and "503" in bad["mails"][0]


# ---------------------------------------------------------------- 10-9 / G243: the time of the 'no newspaper facts' alarm
@pytest.mark.parametrize("prop,minute", [(None, 31), ("10:50", 50), ("10:20", 31), ("12:00", 31), ("later", 31)])
def test_the_reader_alarm_time_is_a_script_property(prop, minute):
    """Jay's 10:31 stays the default (D64 item 7, G243 is his choice); he can move it to 10:55 at the latest without
    pasting the script again."""
    w = world(("readerAlert", t("10:15")), props={"READER_ALERT_AT": prop} if prop else {})
    assert [(x["h"], x["after"]) for x in w["trig"]] == [("readerAlertFire", (minute - 15) * 60000)]


def test_install_removes_the_old_evening_filings_trigger_and_no_foreign_one():
    """Jay's 10b (22 Dec 2026): a project that already ran the version with filingsEvening must not keep a trigger whose
    function is gone (it would fail every evening)."""
    w = world(("install", t("20:00")), old_triggers=["filingsEvening", "filingsLate", "somebodyElse"])
    names = sorted(x["h"] for x in w["trig"])
    assert "filingsEvening" not in names and "somebodyElse" in names and len(names) == 10 and names.count("filingsLate") == 1


def test_install_twice_leaves_one_set_of_triggers_and_the_right_days():
    w = world(("install", t("08:00")), ("install", t("08:01")))
    names = [x["h"] for x in w["trig"]]
    assert len(names) == len(set(names)) == 9 and "installed 9 triggers (9 expected)" in w["log"][-1]
    fns = names + ["readerAlertFire"]
    sat = world(*[(f, t("10:40", "2026-12-26")) for f in fns])["calls"]
    assert sat == ['daily_run.yml {"ref":"main","inputs":{"mode":"weekly","trigger":"timer"}}',
                   'filings_fetch.yml {"ref":"main","inputs":{"trigger":"timer"}}']
