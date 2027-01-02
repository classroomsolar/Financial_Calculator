"""Batch 1 (register D213, D215; gaps G383, G385): the list on the site by 09:00 IST. One file, website/data/day_times.json,
holds every clock time of the morning chain and ONE switch between the sets "early" and "old". Here: the file itself, the
copies built into the scripts, the GitHub gates on both sets, and the Gemini reader and the health e-mail RUN in node on the
early set (the older tests of those scripts run on the old set, see gs_harness). Offline; SYNTHETIC PDFs and answers."""
from __future__ import annotations

import datetime as dt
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
from news import filings_build, gemini_import as gi  # noqa: E402
from ops import day_times, health_report as H, run_status, schedule_guard as g  # noqa: E402

DOC = json.loads(day_times.FILE.read_text(encoding="utf-8"))
SETS = DOC["sets"]
READER = REPO / "tools" / "apps_script" / "gemini_reader.gs"
SUMMARY = REPO / "tools" / "apps_script" / "health_summary.gs"
TIMER = REPO / ".github" / "scripts" / "outside_timer.gs"
HARNESS = ENGINE / "tests" / "gs_harness" / "apps_script_env.js"
IST = g.IST


def mins(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def T(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), IST)


# ---------------------------------------------------------------- the file
def test_the_early_set_is_in_force_and_both_sets_say_everything():
    assert DOC["active"] == "early" and set(SETS) == {"early", "old"}
    keys = set(day_times.CLOCK_KEYS) | set(day_times.TEXT_KEYS) | {"wait_for", "send_unfinished"}
    for name, s in SETS.items():
        assert set(s) == keys == set(DOC["keys"]), name
        assert all(re.fullmatch(r"\d\d:\d\d", s[k]) for k in day_times.CLOCK_KEYS), name


@pytest.mark.parametrize("name", ["early", "old"])
def test_the_times_of_a_set_follow_each_other(name):
    s = SETS[name]
    assert mins(s["reader_start"]) < mins(s["first_facts"]) < mins(s["backup"])
    assert mins(s["first_facts"]) < mins(s["last_reading"]) < mins(s["final_list"])
    assert mins(s["morning_from"]) <= mins(s["first_facts"]) and mins(s["cron_from"]) <= mins(s["backup"])
    assert mins(s["first_facts"]) < mins(s["cron_from"])                 # a late GitHub timer never comes before the facts
    assert mins(s["reader_alert"]) < mins(s["watch"]) < mins(s["health_check"]) < mins(s["health_mail"])
    assert mins(s["backup"]) < mins(s["list_due"]) < mins(s["watch"])


def test_the_early_set_brings_the_list_before_nine():
    """D215. From the start of a run to the list on main it took about 4 minutes on 28 Dec 2026 (facts 10:23:41, list 10:26)."""
    s = SETS["early"]
    assert mins(s["backup"]) + 10 <= mins("09:00") and mins(s["first_facts"]) + 5 + 10 <= mins("09:00")
    assert s["wait_for"] == ["BS", "FE"] and s["papers_by_text"] == "08:00"                          # D213


def test_a_script_that_cannot_read_the_file_has_the_early_set_built_in():
    e, gs = SETS["early"], READER.read_text(encoding="utf-8")
    var = lambda src, n: re.search(rf"^var {n} = (.*?);", src, re.M).group(1)
    got = {n: var(gs, n) for n in ("START_HHMM", "NO_NEW_PAPER_CUTOFF", "REMINDER_HHMM", "PAPERS_BY", "LIST_BY", "HARD_STOP", "FINAL_BY")}
    assert got == {"HARD_STOP": f"'{e['last_reading']}'", "FINAL_BY": f"'{e['final_list']}'", "START_HHMM": f"'{e['reader_start']}'", "NO_NEW_PAPER_CUTOFF": f"'{e['first_facts']}'",
                   "REMINDER_HHMM": f"'{e['reminder']}'", "PAPERS_BY": f"'{e['papers_by_text']}'", "LIST_BY": f"'{e['list_by_text']}'"}
    assert var(gs, "SEND_UNFINISHED") == "true" and var(gs, "WAIT_FOR") == "['BS', 'FE']"
    built = dict(re.findall(r"(\w+): '(\d\d:\d\d)'", var(TIMER.read_text(encoding="utf-8"), "BUILT_IN")))
    assert built and built == {k: e[k] for k in built}
    hs = SUMMARY.read_text(encoding="utf-8")
    assert var(hs, "HS_CHECK_AFTER") == f"'{e['list_due']}'" and var(hs, "HS_MAIL_AT") == f"'{e['health_mail']}'"
    core = (REPO / "website" / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    assert f"var DAY_TIMES = {{ list_by_text: '{e['list_by_text']}', watch: '{e['watch']}' }};" in core
    for src in (gs, TIMER.read_text(encoding="utf-8")):
        assert "/main/website/data/day_times.json" in src


# ---------------------------------------------------------------- GitHub's side: every gate reads the same set
def test_every_python_gate_uses_the_set_in_force():
    t = day_times.T
    assert g.MORNING_COUNTS_FROM == g.MARKET_GUARD_FROM == run_status.WINDOW_FROM == filings_build.WINDOW_FROM == t["morning_from"]
    assert g.READER_RUN_FROM == gi.MORNING_FROM == min(t["reader_start"], t["morning_from"])        # last audit 1, LA09-13
    assert g.MORNING_CRON_FROM == t["cron_from"] and H.MORNING_DUE == t["list_due"] and H.FINAL_DUE == t["final_list"]
    assert H.READER_DUE == H.READER_ALERT_DUE == t["reader_alert"] and H.STORE_DUE == t["morning_from"]


GATE = """
import datetime as dt, json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from ops import day_times
day_times.T.update(day_times.load(name=sys.argv[2]))
from ops import schedule_guard as g
from news import gemini_import as gi
at = lambda hm: dt.datetime.fromisoformat("2026-12-24T" + hm + ":00+05:30")
out = {}
for hm in json.loads(sys.argv[3]):
    out[hm] = [g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", at(hm), trigger="reader")["run"],
               g.daily_gate("schedule", g.CRON_MORNING_BACKUP, "", 1, [], "", at(hm))["run"],
               g.publish_check("morning", at(hm), holidays=set())["publish"],
               gi.morning_dispatch({"mode": "gemini_script"}, at(hm), "2026-12-24", {"dates": {}, "status": "ok", "years": [2026]})[0]]
print(json.dumps(out))
"""


def gates(name, times):
    r = subprocess.run([sys.executable, "-c", GATE, str(ENGINE), name, json.dumps(times)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_gates_open_at_the_times_of_each_set():
    """[a run started by the reader, one by a late GitHub timer, publishing the list, the import's own start]"""
    assert gates("early", ["07:29", "07:30", "08:00", "08:44", "08:45", "15:30", "15:31"]) == {
        "07:29": [False, False, False, False], "07:30": [True, False, True, True], "08:00": [True, False, True, True], "08:44": [True, False, True, True],
        "08:45": [True, True, True, True], "15:30": [True, True, True, False], "15:31": [False, False, False, False]}
    assert gates("old", ["08:59", "09:00", "10:39", "10:40"]) == {
        "08:59": [False, False, False, False], "09:00": [True, False, True, True], "10:39": [True, False, True, True],
        "10:40": [True, True, True, True]}


def test_the_evening_run_never_replaces_the_morning_list_before_the_market_opens():
    """The list can be out from 08:00 on: a price job or evening run that GitHub delivers at 08:30 must stay away."""
    at = T("2026-12-24", 8, 30)
    assert g.daily_gate("workflow_run", "", "", 1, [], "", at)["run"] is False
    assert g.publish_check("evening", at, holidays=set())["publish"] is False
    assert g.market_data_gate("schedule", g.CRON_MD_BACKUP, None, "", at)["run"] is False


# ---------------------------------------------------------------- the reader on the early set, run in node
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not available")
RUN = r"""
const H = require(process.argv[1]), fs = require('fs');
const GS = fs.readFileSync(process.argv[2], 'utf8'), A = JSON.parse(process.argv[3]);
const env = H.makeEnv(Object.assign({dayTimes: 'early', date: '2026-12-22', dow: '2', hhmm: '07:30', totalPages: 20, holidays: () => H.response(404, '')},
  A.opts || {}, {props: Object.assign({GH_TOKEN: 'SYNTHETIC-NOT-A-TOKEN'}, (A.opts || {}).props || {}),
  gemini: (n, i, e) => { asked.push(e.clock.hhmm); if (A.slow) add(A.slow); const b = (A.busy || []).find(x => x.from <= e.clock.hhmm && e.clock.hhmm < x.to && (!x.paper || i.prompt.indexOf('paper code ' + x.paper) >= 0));
    if (A.pages_first_tick && i.prompt.indexOf('paper code FE') >= 0 && e.clock.hhmm < '08:25' && /from page 13/.test(i.prompt)) return {code: 503, body: {error: {message: 'high demand'}}};
    return b ? {code: 503, body: {error: {message: 'high demand'}}} : null; },
  github: (e, o) => { const id = JSON.parse(o.payload).inputs.manifest_id; const m = JSON.parse(e.files[id].content);
    sent.push(Object.assign({at: e.clock.hhmm, docs: Object.fromEntries(m.papers.filter(p => p.facts_file_id).map(p => [p.facts_file_id, JSON.parse(e.files[p.facts_file_id].content)]))}, m)); return H.response(204, ''); }}));
const sent = [], asked = [];
const add = m => { h = Number(env.clock.hhmm.slice(0, 2)) * 60 + Number(env.clock.hhmm.slice(3)) + m; env.clock.hhmm = String(Math.floor(h / 60)).padStart(2, '0') + ':' + String(h % 60).padStart(2, '0'); };
let h;
(async () => {
  let ctx = H.load(GS, env); ctx.startDailyRead();
  while (env.clock.hhmm <= (A.until || '12:40')) {
    (A.papers || []).filter(p => !p.done && p.at <= env.clock.hhmm).forEach(p => { p.done = true; env.addPdf(p.name, p.size || 1e6); });
    if (env.readerTriggers()) { ctx = H.load(GS, env); await ctx.readerTick(); }
    add(5);
  }
  const s = env.summary() || {};
  process.stdout.write(JSON.stringify({sent: sent.map(m => ({at: m.at, state: m.state, papers: Object.fromEntries(m.papers.map(p => [p.code, p.status])), unread: m.unread_blocks})),
    full: A.full ? sent : null, mails: env.mails, ticking: env.readerTriggers(), asked, state: s.state, used: s.requests_used, notes: s.notes, logs: env.logs}));
})().catch(e => { console.error(e.stack); process.exit(1); });
"""
BS, FE, ET, MINT = "BS Delhi 22-12-2026.pdf", "Delhi_FE_22-12-2026.pdf", "Delhi_ET_22-12-2026.pdf", "DELHI_Mint_22-12-2026.pdf"


def read(papers, **kw):
    a = {"papers": [{"name": n, "at": at, "size": 1000000 + i} for i, (n, at) in enumerate(papers)], **kw}
    r = subprocess.run([NODE, "-e", RUN, str(HARNESS), str(READER), json.dumps(a)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_bs_and_fe_before_eight_are_sent_as_soon_as_both_are_read():
    """D213: the first list waits for BS and FE only; ET and Mint, not there, hold nothing back and cause no e-mail."""
    r = read([(BS, "07:40"), (FE, "07:50")])
    assert len(r["sent"]) == 1 and r["sent"][0]["at"] <= "08:10" and r["sent"][0]["papers"] == {"BS": "READ", "FE": "READ"}
    assert r["mails"] == [] and r["ticking"] == 0                       # it looked for ET and Mint until 09:05, then stopped


@needs_node
def test_a_late_paper_makes_a_second_list():
    r = read([(BS, "07:40"), (FE, "07:50"), (ET, "08:42")])
    assert [x["papers"] for x in r["sent"]] == [{"BS": "READ", "FE": "READ"}, {"BS": "READ", "ET": "READ", "FE": "READ"}]
    assert "08:40" < r["sent"][1]["at"] <= "08:55" and r["mails"] == []


@needs_node
def test_no_paper_is_read_from_last_reading_on_and_the_facts_go_at_once():
    """D236 (Jay, 29 Dec 2026), D263 (1 Jan 2027: 09:05, was 09:00): no paper is read after it, so that the updated values are on the site by 09:30."""
    r = read([(BS, "07:40"), (FE, "07:50"), (ET, "09:06"), (MINT, "09:12")])
    assert len(r["sent"]) == 1 and r["sent"][0]["papers"] == {"BS": "READ", "FE": "READ"} and max(r["asked"]) < "09:05"
    r = read([(BS, "08:57"), (FE, "08:57"), (ET, "08:57"), (MINT, "08:57")])                       # too much, too late: what is read goes
    # P9-10: at 09:05 nothing is read that did not leave with the last sending, so there is no further one (D236 (3))
    assert "09:00" <= max(r["asked"]) < "09:05" and r["sent"][-1]["at"] <= "09:10" and r["state"] == "HARD_STOP" and r["ticking"] == 0
    assert "READ" in r["sent"][-1]["papers"].values() and r["sent"][-1]["unread"]
    assert len(r["mails"]) == 1 and "After 09:05 IST no paper is read" in r["mails"][0]["body"] and "restartToday" not in r["mails"][0]["body"]


@needs_node
def test_a_run_that_began_before_last_reading_asks_nothing_after_it():
    """A block takes 3 minutes here: the run of 09:00 asks at 09:00 and 09:03; the next runs would ask at 09:06 and later."""
    r = read([(BS, "08:54"), (FE, "08:54"), (ET, "08:54")], slow=3)
    assert max(r["asked"]) < "09:05" and r["state"] == "HARD_STOP" and r["sent"][-1]["at"] <= "09:11" and r["ticking"] == 0


@needs_node
def test_a_set_kept_by_an_older_script_is_read_again():
    """R11 kept today's set without last_reading: after the paste the new script must not run without its stop."""
    kept = json.dumps({"day": "2026-12-22", "set": {k: v for k, v in SETS["early"].items() if k not in ("last_reading", "final_list")}})
    r = read([(BS, "07:40"), (FE, "07:50"), (ET, "09:06")], opts={"props": {"DAY_TIMES": kept}})
    assert len(r["sent"]) == 1 and max(r["asked"]) < "09:05"


def test_the_last_list_is_on_the_site_by_half_past_nine():
    """D236. The last run stops at most 5 minutes after last_reading; facts to list took about 4 minutes on 28 Dec 2026."""
    s = SETS["early"]
    assert (s["last_reading"], s["final_list"]) == ("09:05", "09:30")
    assert mins(s["last_reading"]) + 5 + 10 <= mins(s["final_list"]) < mins(s["health_check"])


@needs_node
def test_at_first_facts_what_is_read_so_far_goes_and_the_rest_follows():
    """Gemini is busy for FE until 08:47; before Batch 1 nothing at all was sent on such a day until the end."""
    r = read([(BS, "07:40"), (FE, "07:50")], busy=[{"from": "07:00", "to": "08:47", "paper": "FE"}])
    first, last = r["sent"]
    assert "08:40" <= first["at"] <= "08:45" and first["state"] == "SO_FAR" and first["papers"] == {"BS": "READ", "FE": "FAILED"}
    assert first["unread"] and all(b["code"] == "FE" for b in first["unread"])
    assert last["state"] == "DONE" and last["papers"] == {"BS": "READ", "FE": "READ"} and "08:47" <= last["at"] <= "09:10"
    assert last["unread"] == [] and r["mails"] == []                      # the copy that was sent changed nothing in the day's state
    r = read([(BS, "07:40"), (FE, "07:50")], busy=[{"from": "07:00", "to": "11:00", "paper": "FE"}])     # busy past the stop
    assert [x["state"] for x in r["sent"]] == ["SO_FAR"] and r["state"] == "HARD_STOP"       # P9-10: nothing new, no second list
    assert r["sent"][0]["papers"] == {"BS": "READ", "FE": "FAILED"} and "FE" in r["mails"][0]["subject"]


@needs_node
def test_the_import_takes_the_facts_read_so_far_as_a_partly_read_day(tmp_path):
    """The engine's side of it: BS is READ, FE (first 12 of 20 pages read when Gemini got busy) is PARTIAL and says why; the last
    manifest of the day makes both READ. Pages that were not read are never counted as read."""
    r = read([(BS, "07:40"), (FE, "08:20")], busy=[{"from": "08:25", "to": "08:47", "paper": "FE"}], full=True, pages_first_tick=1)
    for man, want in zip((r["full"][0], r["full"][-1]), ({"BS": "READ", "FE": "PARTIAL"}, {"BS": "READ", "FE": "READ"})):
        facts, rep = gi.convert(man, man["docs"], "2026-12-22", json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8")),
                                now=T("2026-12-22", 8, 41))[:2]
        got = {p["paper"]: p for p in (facts or rep)["papers"] if p["paper"] in ("BS", "FE")}
        assert {k: p["status"] for k, p in got.items()} == want
        assert got["FE"]["pages_read"] == (12 if want["FE"] == "PARTIAL" else 20)


@needs_node
def test_nothing_read_yet_sends_nothing_early_and_the_first_block_then_goes_at_once():
    r = read([(BS, "07:40"), (FE, "07:50")], busy=[{"from": "07:00", "to": "08:41"}])
    assert "08:41" <= r["sent"][0]["at"] <= "09:00" and r["sent"][-1]["papers"] == {"BS": "READ", "FE": "READ"}
    assert len(r["sent"]) <= 2


@needs_node
def test_no_paper_at_all_is_said_in_time_and_a_paper_uploaded_later_is_read():
    r = read([(BS, "08:50")])
    assert r["sent"][0]["state"] == "NO_PAPERS" and "08:40" <= r["sent"][0]["at"] <= "08:45"
    assert r["sent"][1]["papers"] == {"BS": "READ"} and "08:50" <= r["sent"][1]["at"] <= "09:05"
    assert len(r["mails"]) == 1 and "FE" in r["mails"][0]["subject"] and "ET" not in r["mails"][0]["subject"]      # FE is missed, ET is not


@needs_node
def test_after_a_no_papers_message_a_busy_gemini_still_does_not_hold_the_facts_back():
    r = read([(BS, "08:45"), (FE, "08:45")], busy=[{"from": "08:45", "to": "11:00", "paper": "FE"}])
    assert [x["state"] for x in r["sent"]] == ["NO_PAPERS", "SO_FAR"] and r["sent"][1]["at"] <= "08:55" and r["state"] == "HARD_STOP"
    assert r["sent"][1]["papers"] == {"BS": "READ", "FE": "FAILED"}


@needs_node
def test_requests_are_kept_for_et_and_mint_until_they_usually_come():
    """With the first facts at 08:40 the reserve must not end there: a magazine never takes the requests of ET and Mint."""
    gs = READER.read_text(encoding="utf-8")
    assert "var RESERVE_UNTIL = '10:20';" in gs and "if (!hhmmAtLeast_(now, RESERVE_UNTIL))" in gs
    r = read([(BS, "07:35"), (FE, "07:35"), ("ET Wealth 21-27 Dec.pdf", "07:35"), (ET, "08:43"), (MINT, "08:45")])
    assert {k: r["sent"][-1]["papers"][k] for k in ("BS", "FE", "ET", "Mint")} == dict.fromkeys(("BS", "FE", "ET", "Mint"), "READ")


@needs_node
def test_the_old_set_still_waits_for_everything():
    r = read([(BS, "07:40"), (FE, "07:50")], opts={"dayTimes": "old"}, busy=[{"from": "07:00", "to": "10:50", "paper": "FE"}])
    assert len(r["sent"]) == 1 and r["sent"][0]["at"] >= "10:50" and r["sent"][0]["state"] == "DONE"


REMIND = r"""
const H = require(process.argv[1]), GS = require('fs').readFileSync(process.argv[2], 'utf8'), A = JSON.parse(process.argv[3]);
const env = H.makeEnv(Object.assign({dayTimes: A.set, date: '2026-12-22', dow: '2', hhmm: '07:10', holidays: () => H.response(404, '')}, A.opts || {}));
(A.pdfs || []).forEach((n, i) => env.addPdf(n, 1e6 + i));
const ctx = H.load(GS, env); ctx.scheduleReminder(); const trig = env.triggers.slice();
ctx.missingPaperMail(); ctx.checkSetup();
process.stdout.write(JSON.stringify({trig, mails: env.mails, logs: env.logs, props: env.props}));
"""


def remind(**a):
    r = subprocess.run([NODE, "-e", REMIND, str(HARNESS), str(READER), json.dumps(a)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_the_reminder_comes_at_0830_and_names_only_bs_and_fe():
    r = remind(set="early", pdfs=[BS])
    assert r["trig"][0]["at"] == "2026-12-22T03:00:00.000Z"                                                  # 08:30 IST
    m = r["mails"][0]
    assert "FE not in Drive at 08:30 IST" in m["subject"] and "08:00 IST" in m["body"] and "by 09:00 IST" in m["body"]
    assert "Mint" not in m["subject"] + m["body"] and "10:" not in m["body"]
    assert remind(set="early", pdfs=[BS, FE])["mails"] == []
    old = remind(set="old", pdfs=[BS])
    assert old["trig"][0]["at"] == "2026-12-22T03:45:00.000Z" and "FE, ET, Mint" in old["mails"][0]["subject"] and "09:30 IST" in old["mails"][0]["body"]


@needs_node
def test_one_day_never_mixes_two_sets():
    kept = json.dumps({"day": "2026-12-22", "set": SETS["old"]})
    r = remind(set="early", pdfs=[BS, FE, ET, MINT], opts={"props": {"DAY_TIMES": kept}})
    assert any("reading from 09:40" in x for x in r["logs"])               # today's set stands until tomorrow
    r = remind(set="early", pdfs=[BS, FE], opts={"props": {"DAY_TIMES": kept.replace("-22", "-21")}})
    assert any("reading from 07:30, first facts sent by 08:40, no reading from 09:05 on, list by 09:00 IST, last list by 09:30; the first list waits for BS and FE" in x for x in r["logs"])


def test_the_reader_is_told_that_the_text_inside_a_pdf_can_be_garbled():
    """D213: the free e-paper of FE prints sharp but its stored text is garbled, so the print decides."""
    gs = READER.read_text(encoding="utf-8")
    prompt = re.sub(r"' \+\s*'", "", gs[gs.index("function buildPrompt_"):gs.index("// BEGIN_CHUNK_SCHEMA")])
    assert "Read each page as a picture" in prompt and "the print is right" in prompt


# ---------------------------------------------------------------- the health e-mail waits for its time
MAIL = r"""
const H = require(process.argv[1]), GS = require('fs').readFileSync(process.argv[2], 'utf8'), A = JSON.parse(process.argv[3]);
const day = A.day || '2026-12-24', recs = {records: [{slot: 'daily', checked_ist: day + 'T09:47:00+05:30', trigger: 'workflow_dispatch timer', session_today: true,
  checks: {morning_run: {state: 'OK'}, latest: {}, run_status: {}}, problems: [], notes: [], alerts: []}]};
const env = H.makeEnv({dayTimes: A.set, date: day, dow: A.dow || '4', hhmm: A.at, holidays: u => /health\//.test(u) ? H.response(200, recs) : H.response(404, '')});
const ctx = H.load(GS, env), out = [];
for (const at of [A.at].concat(A.then || [])) { env.clock.hhmm = at; ctx[out.length ? 'healthSummaryRetry' : 'healthSummary'](); out.push([env.mails.length, env.triggers.map(t => [t.handler, t.at])]); }
process.stdout.write(JSON.stringify(out));
"""


def mail(**a):
    r = subprocess.run([NODE, "-e", MAIL, str(HARNESS), str(SUMMARY), json.dumps(a)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
@pytest.mark.parametrize("set_,due,utc", [("early", "10:05", "04:35"), ("old", "11:50", "06:20")])
def test_the_health_mail_goes_out_at_its_time(set_, due, utc):
    before, then = mail(set=set_, at="09:40", then=[due])
    assert before == [0, [["healthSummaryRetry", f"2026-12-24T{utc}:00.000Z"]]]
    assert then[0] == 1 or set_ == "old"                    # old: the record of 09:47 is older than its list_due, so it looks again


@needs_node
def test_on_saturday_the_mail_still_waits_for_the_weekly_run():
    assert mail(set="early", at="09:40", day="2026-12-26", dow="6")[0] == [0, [["healthSummaryRetry", "2026-12-26T06:20:00.000Z"]]]
