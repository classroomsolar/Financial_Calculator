"""Audit 22 Dec 2026, findings 05-2 .. 05-17, 05-23 and 10-3 in the Gemini reader script: every case runs the real
script in the node harness (SYNTHETIC papers, no network). The import side of the same findings: test_gemini_import.py."""
import json
import re

import pytest

from test_gemini_reader_script import TICKS_WITH_CLOCK, run_scenario

GITHUB = "env.fetches.filter(u => u.indexOf('api.github.com') > 0).length"


def scenario(tmp_path, body):
    """`day(env, ctx, until)` ticks every 5 minutes WHILE the timer trigger exists: no trigger = Google calls nothing."""
    return run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
async function run(env, ctx, until) {
  for (let i = 0; i < 80 && env.readerTriggers() > 0 && env.clock.hhmm <= until; i++) {
    await tick(env, ctx); env.clock.hhmm = hhmmPlus(env.clock.hhmm, 5);
  }
  return env.summary();
}
function start(env) { env.triggers.push({handler: 'readerTick'}); }
const TOKEN = {GH_TOKEN: 'SYNTHETIC-NOT-A-TOKEN'};
const facts = (env, name) => JSON.parse(env.fileByName(name + '.gemini.json').content);
const manifest = (env) => JSON.parse(env.fileByName('gemini_day_' + env.clock.date + '.json').content);
""" + body)


# ---------------------------------------------------------------- 05-17: the page log counted nothing
def test_05_17_page_log_of_a_read_paper_counts_its_pages(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:20'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); await run(env, ctx, '12:35');
return [facts(env, 'BS 16-12-2026.pdf').page_log, manifest(env).papers[0].page_log];
""")
    for log in r:
        assert log["pages_total"] == log["pages_read"] == 11 and log["complete"] is True and log["reason"] is None


# ---------------------------------------------------------------- 05-23: broken JSON text (the import has the same rule)
def test_05_23_json_debris_is_cut_as_in_the_import(tmp_path):
    from news import gemini_import as gi
    texts = ['US core PCE inflation (MoM)}{"unused":null}', 'CY2026}{"unused":nu', '4.1%","unit_text":null', 'x"},{"page',
             'He called it "a strong quarter": steady', 'the "AI", "cloud" pair']
    r = scenario(tmp_path, "const ctx = H.load(GS, H.makeEnv({}));\nreturn " + json.dumps(texts) + r"""
  .map(t => ctx.cleanItem_('macro_figures', {name: t, value_text: '1', unit_text: null, period_text: null, summary: null}).name);
""")
    assert r == [gi.cut_debris(t) for t in texts] and "{" not in "".join(r)


# ---------------------------------------------------------------- 10-3: the holiday list is read from the public repo
def test_10_3_the_script_reads_the_repo_holiday_list_at_run_time(tmp_path):
    r = scenario(tmp_path, r"""
const list = (status, d) => H.response(200, {status: status, years: {'2027': [{date: d, description: 'SYNTHETIC'}]}});
const out = {};
for (const [k, h] of Object.entries({listed: () => list('VERIFIED', '2027-01-26'), unverified: () => list('DRAFT', '2027-01-26'),
                                     bad_date: () => list('VERIFIED', '26 Jan 2027'), not_json: () => H.response(200, '<html>'),
                                     down: () => { throw new Error('DNS'); }})) {
  const env = H.makeEnv({hhmm: '09:15', date: '2027-01-26', dow: '2', holidays: h}), ctx = H.load(GS, env);
  ctx.missingPaperMail();
  out[k] = env.mails.length;
  if (k === 'down') out.builtin = ctx.reminderSkip_('2026-12-25', 5);
}
return out;
""")
    assert r == {"listed": 0, "unverified": 1, "bad_date": 1, "not_json": 1, "down": 1, "builtin": "NSE holiday"}


def test_10_3_the_url_is_the_engine_config_file_on_main():
    from test_gemini_reader_script import REPO, const
    url = const("HOLIDAYS_URL").strip("'")
    assert url.startswith("https://raw.githubusercontent.com/classroomsolar/Financial_Calculator/main/")
    assert (REPO / url.split("/main/")[1]).is_file()


# ---------------------------------------------------------------- 05-7: one PDF that Drive cannot open
def test_05_7_a_pdf_drive_cannot_open_fails_alone(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '09:45'}); const id = env.addPdf('BS 16-12-2026.pdf', 1e6);
['ET 16-12-2026.pdf', 'FE 16-12-2026.pdf', 'Mint 16-12-2026.pdf'].forEach(n => env.addPdf(n, 1e6)); start(env);
const ctx = H.load(GS, env), real = ctx.DriveApp.getFileById;
ctx.DriveApp.getFileById = (x) => { if (x === id) throw new Error('No item with the given ID could be found.'); return real(x); };
const s = await run(env, ctx, '12:35');
return {papers: s.papers.map(p => [p.code, p.status]), bs: s.papers[0].error, errors: s.notes.filter(x => /run error/.test(x)).length};
""")
    assert r["papers"] == [["BS", "FAILED"], ["ET", "READ"], ["FE", "READ"], ["Mint", "READ"]]
    assert "Drive could not open the PDF" in r["bs"] and r["errors"] == 0


# ---------------------------------------------------------------- 05-11: a full Monday (21 Dec 2026: 12 blocks) and busy answers
MONDAY = r"""
const pages = {'BS 16-12-2026.pdf': 30, 'ET 16-12-2026.pdf': 22, 'FE 16-12-2026.pdf': 30, 'Mint 16-12-2026.pdf': 22, 'ET Wealth 16-12-2026.pdf': 24};
function monday(busy, extra) {
  const env = H.makeEnv(Object.assign({props: TOKEN, hhmm: '09:40', gemini: (n, i, e) => {
    if (n <= busy) return {code: 503, body: {error: {message: 'high demand'}}};
    if (i.recheck) return e.answer({calls: [{page: 18, company_text: 'Lupin', action_text: 'Buy', entry_text: 'CMP: 2,285', target_text: '2,650', stop_loss_text: '2,085'}]});
    const m = /paper code (\w+)/.exec(i.prompt)[1]; e.totalPages = m === 'BS' || m === 'FE' ? 30 : 22;
    const a = e.defaultAnswer(i.prompt);                    // stock calls on page 18 of ET and BS, as on 21 Dec 2026
    if (/from page 13 /.test(i.prompt) && (m === 'ET' || m === 'BS')) a.stock_calls = [{page: 18, company_text: 'Lupin', ticker_text: null, action_text: 'Buy',
      action: 'BUY', entry_text: 'CMP: 2,285', target_text: '2,540', stop_loss_text: '2,180', horizon_text: null, expert_name: null, firm: null, call_type: 'technical', summary: null}];
    return e.answer(a); }}, extra || {}));
  Object.keys(pages).forEach((n, k) => env.addPdf(n, 1e6 + k)); start(env);
  return env;
}
"""


@pytest.mark.parametrize("busy", [0, 2, 6, 8])
def test_05_11_main_papers_are_read_before_the_supplement(tmp_path, busy):
    r = scenario(tmp_path, MONDAY + r"""
const env = monday(%d), ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {papers: s.papers.map(p => [p.file_name, p.status]), used: s.requests_used, state: s.state};
""" % busy)
    assert all(st == "READ" for name, st in r["papers"] if "Wealth" not in name), r
    assert r["used"] <= 18
    if busy <= 2:
        assert all(st == "READ" for _, st in r["papers"]), r


def test_05_11_a_supplement_waits_while_main_papers_are_still_missing(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 60, props: {DAILY_REQUEST_BUDGET: '8'}, hhmm: '10:05'});
env.addPdf('ET Wealth 16-12-2026.pdf', 1e6); env.addPdf('BS 16-12-2026.pdf', 2e6); start(env);
const ctx = H.load(GS, env); await tick(env, ctx); await tick(env, ctx); await tick(env, ctx); await tick(env, ctx);
const early = env.generateCalls.filter(c => /paper code ET/.test(c.prompt)).length;
env.clock.hhmm = '10:20'; await tick(env, ctx);
return [early, env.generateCalls.filter(c => /paper code ET/.test(c.prompt)).length];
""")
    assert r[0] == 0 and r[1] >= 1        # before 10:20 the 3 spare requests are kept for FE, ET and Mint


# ---------------------------------------------------------------- 05-15: facts that could not be saved
FAIL_WRITES = r"""
function failWrites(ctx, from, to) {          // the from-th .. to-th write of a facts file fails (a Drive service error)
  const real = ctx.writePaperOutput_; let n = 0;
  ctx.writePaperOutput_ = function () { n++; if (n >= from && n <= to) throw new Error('Service error: Drive'); return real.apply(null, arguments); };
}
"""
ONE_CALL = r"""
const oneCall = (n, i, e) => { const a = e.defaultAnswer(i.prompt); const p = Number(/from page (\d+)/.exec(i.prompt)[1]);
  a.company_news = [{page: p, company_text: 'Synthetic Co', ticker_text: null, category: 'OTHER', sentiment: 'NEUTRAL', summary: 'p' + p}];
  return e.answer(a); };
"""


@pytest.mark.parametrize("first,last,requests", [(1, 1, 2), (1, 3, 3), (4, 4, 2)])
def test_05_15_facts_that_could_not_be_saved_are_asked_again(tmp_path, first, last, requests):
    r = scenario(tmp_path, FAIL_WRITES + ONE_CALL + r"""
const env = H.makeEnv({totalPages: 22, props: TOKEN, hhmm: '10:05', gemini: oneCall}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); failWrites(ctx, %d, %d);
const s = await run(env, ctx, '12:35'), f = facts(env, 'BS 16-12-2026.pdf');
return {status: s.papers[0].status, used: s.requests_used, notes: f.chunk.page_notes.length, news: f.chunk.company_news.map(x => x.summary)};
""" % (first, last))
    assert r == {"status": "READ", "used": requests, "notes": 22, "news": ["p1", "p13"]}      # nothing lost, nothing twice


def test_05_15_a_save_that_never_works_is_listed_as_not_read(tmp_path):
    r = scenario(tmp_path, FAIL_WRITES + r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:05'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); failWrites(ctx, 1, 9);
const s = await run(env, ctx, '12:35');
return {used: s.requests_used, status: s.papers[0].status, unread: s.unread_blocks.map(b => b.reason)};
""")
    assert r["used"] == 3 and r["status"] == "FAILED" and "facts not saved" in r["unread"][0]


# ---------------------------------------------------------------- 05-5: a fault while the reader stops
def test_05_5_a_drive_error_at_the_stop_does_not_lose_the_day(tmp_path):
    r = scenario(tmp_path, FAIL_WRITES + r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '12:25', gemini: () => ({code: 503, body: {error: {message: 'high demand'}}})});
['FE 16-12-2026.pdf', 'ET 16-12-2026.pdf'].forEach(n => env.addPdf(n, 1e6)); start(env);
const ctx = H.load(GS, env); await tick(env, ctx); env.clock.hhmm = '12:30';
const real = ctx.saveSummary_; let n = 0;                                 // the stop itself is killed after its first save
ctx.saveSummary_ = function (f, s) { real(f, s); if (s.stopping && ++n === 1) throw new Error('Exceeded maximum execution time'); };
failWrites(ctx, 1, 1);
await tick(env, ctx); const mid = [env.summary().state, env.readerTriggers()];
await run(env, ctx, '12:55'); const s = env.summary();
return {mid: mid, state: s.state, stopping: s.stopping, timers: env.readerTriggers(), sent: %s, papers: manifest(env).papers.map(p => p.status)};
""" % GITHUB)
    assert r == {"mid": ["RUNNING", 1], "state": "HARD_STOP", "stopping": None, "timers": 0, "sent": 1,
                 "papers": ["FAILED", "FAILED"]}


def test_05_5_an_unreadable_summary_never_starts_the_day_again(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 60, props: TOKEN, hhmm: '09:45'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); await tick(env, ctx);
const real = ctx.readJsonFile_; ctx.readJsonFile_ = (f) => /summary/.test(f.getName()) ? null : real(f);
await tick(env, ctx); ctx.readJsonFile_ = real; await tick(env, ctx);
return {used: env.summary().requests_used, sent: env.generateCalls.length};
""")
    assert r["used"] == r["sent"] == 4                    # tick 2 did nothing; no request was forgotten


# ---------------------------------------------------------------- 05-6: GitHub refuses the start
def test_05_6_a_refused_start_is_tried_again_on_the_next_tick(tmp_path):
    r = scenario(tmp_path, r"""
let n = 0; const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:20', github: () => H.response(++n <= 3 ? 503 : 204, '')});
env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); await tick(env, ctx); const one = env.summary().dispatch.ok; await tick(env, ctx);
await run(env, ctx, '13:05');
return {one: one, ok: env.summary().dispatch.ok, tries: n, timers: env.readerTriggers(), mails: env.mails.map(m => m.subject)};
""")
    assert r["one"] is False and r["ok"] is True and r["tries"] == 4 and r["timers"] == 0
    assert not any("did not reach" in m for m in r["mails"])


def test_08_17_http_200_is_an_accepted_start_too(tmp_path):
    """GitHub's REST docs also give 200 (with the run id) for a workflow dispatch; the outside timer takes both (G118)."""
    r = scenario(tmp_path, r"""
let n = 0; const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:20', github: () => { n++; return H.response(200, '{}'); }});
env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); await tick(env, ctx); await tick(env, ctx); await run(env, ctx, '13:05');
return {ok: env.summary().dispatch.ok, http: env.summary().dispatch.http, tries: n, notes: env.summary().notes, mails: env.mails.map(m => m.subject)};
""")
    assert r["ok"] is True and r["http"] == 200 and r["tries"] == 1, r
    assert "gemini-import workflow started" in " | ".join(r["notes"]) and not any("did not reach" in m for m in r["mails"])


@pytest.mark.parametrize("code,tries", [(401, 1), (403, 1), (404, 1), (500, 11 * 3)])
def test_05_6_one_mail_says_why_the_facts_were_not_sent(tmp_path, code, tries):
    r = scenario(tmp_path, r"""
let n = 0; const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '12:05', github: () => { n++; return H.response(%d, ''); }});
['BS', 'ET', 'FE', 'Mint'].forEach(p => env.addPdf(p + ' 16-12-2026.pdf', 1e6)); start(env);
const ctx = H.load(GS, env); await run(env, ctx, '13:10');
return {tries: n, timers: env.readerTriggers(), at: env.clock.hhmm, mails: env.mails, notes: env.summary().notes.slice(-4)};
""" % code)
    assert r["timers"] == 0 and len(r["mails"]) == 1, r
    m = r["mails"][0]
    assert "did not reach the engine" in m["subject"] and f"HTTP {code}" in m["body"] and "restartToday" in m["body"]
    assert "UTC" not in m["body"] and m["to"] == "owner@example.invalid"
    if code != 500:
        assert r["tries"] <= 3 and "GH_TOKEN" in m["body"]


# ---------------------------------------------------------------- 05-16: a paper uploaded after 10:20 IST; 10-9: no needless wait
def test_05_16_a_late_main_paper_is_read_and_sent_again(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:15'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const ctx = H.load(GS, env); await tick(env, ctx); env.clock.hhmm = '10:20'; await tick(env, ctx);
const first = [env.summary().state, %s];
env.clock.hhmm = '10:35'; env.addPdf('Synthetic Weekly 16-12-2026.pdf', 3e6); await tick(env, ctx); first.push(env.summary().state);
env.clock.hhmm = '10:40'; env.addPdf('FE 16-12-2026.pdf', 2e6);
const s = await run(env, ctx, '12:55');
return {first: first, papers: s.papers.map(p => [p.code, p.status]), sent: %s, timers: env.readerTriggers(), at: env.clock.hhmm,
        used: s.requests_used, mails: env.mails.map(m => m.subject)};
""" % (GITHUB, GITHUB))
    assert r["first"] == ["DONE", 1, "DONE"]                  # a magazine alone does not start the reading again
    assert r["papers"][:2] == [["BS", "READ"], ["FE", "READ"]] and r["sent"] == 2
    assert r["timers"] == 0 and r["at"] == "12:35"
    assert len(r["mails"]) == 1 and "ET, Mint" in r["mails"][0] and "FE" not in r["mails"][0]


@pytest.mark.parametrize("date,dow", [("2026-12-19", "6"), ("2026-12-25", "5")])
def test_05_16_a_day_without_a_session_is_watched_too_but_brings_no_mail(tmp_path, date, dow):
    """P9-7: papers are read every day until last_reading (D213, D236 (5)); here on the old set, until 12:30."""
    r = scenario(tmp_path, r"""
const env = H.makeEnv({date: '%s', dow: '%s', props: TOKEN, hhmm: '10:15'}); start(env);
const ctx = H.load(GS, env); const s = await run(env, ctx, '12:55');
return {state: s.state, at: env.clock.hhmm, mails: env.mails.length, timers: env.readerTriggers()};
""" % (date, dow))
    assert r == {"state": "NO_PAPERS", "at": "12:35", "mails": 0, "timers": 0}


def test_10_9_the_facts_are_sent_as_soon_as_all_four_main_papers_are_read(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '09:40'});
['BS', 'ET', 'FE', 'Mint'].forEach(p => env.addPdf(p + ' 16-12-2026.pdf', 1e6)); start(env);
const ctx = H.load(GS, env); const s = await run(env, ctx, '12:55');
return {state: s.state, stopped: s.stopped_at, sent: %s, timers: env.readerTriggers()};
""" % GITHUB)
    assert r["state"] == "DONE" and "09:4" in r["stopped"] and r["sent"] == 1 and r["timers"] == 0


# ---------------------------------------------------------------- 05-3: today's edition only
EDITIONS = [  # file name, printed dates, extra, state (date = 2026-12-24)
    ("Delhi_FE_23-12-2026.pdf", [], False, "OLD"), ("Delhi_FE_24-12-2026.pdf", [], False, "OK"),
    ("BS ● Delhi ● 24‹12‹2026.pdf", [], False, "OK"), ("FE DELHI 24--12.pdf", [], False, "OK"),
    ("ET-Delhi 23-12.pdf", [], False, "OLD"), ("Mint 24 Dec 2026.pdf", [], False, "OK"), ("Mint Dec 23, 2026.pdf", [], False, "OLD"),
    ("Mint.pdf", [], False, "DOUBT"), ("Mint.pdf", ["2026-12-24"], False, "OK"), ("Mint.pdf", ["2026-12-23"], False, "OLD"),
    ("Mint.pdf", ["2026-12-23", "2026-12-24"], False, "DOUBT"), ("FE 24-12-2026.pdf", ["2026-12-23"], False, "DOUBT"),
    ("FE 25-12-2026.pdf", [], False, "DOUBT"), ("FE 25-12-2026.pdf", ["2026-12-24"], False, "OK"),
    ("ET Wealth 21 - 27  Dec 2026.pdf", [], True, "OK"), ("Weekly.pdf", ["2026-12-20"], True, "DOUBT"),
    ("Weekly 20-12-2026.pdf", [], True, "OLD"), ("BS Delhi 24-12-2026_extracted_12240715.pdf", [], False, "OK"),
    ("2026-12-24 ET.pdf", ["24 December"], False, "OK"), ("FE 31-02-2026.pdf", [], False, "DOUBT")]


def test_05_3_the_script_and_the_import_judge_the_edition_alike(tmp_path):
    from news import papers
    r = scenario(tmp_path, "const ctx = H.load(GS, H.makeEnv({}));\nreturn " + json.dumps(EDITIONS)
                 + ".map(x => ctx.editionCheck_(x[0], x[1], '2026-12-24', x[2]));")
    for (name, printed, extra, want), js in zip(EDITIONS, r):
        assert js["state"] == want, (name, printed, js)
        assert papers.edition_check(name, printed, "2026-12-24", extra=extra) == (want, js["why"]), name
    from test_gemini_reader_script import const
    assert const("SUPPLEMENT_RE") == f"/{papers.SUPPLEMENT_RE.pattern}/i"


def test_05_3_yesterdays_paper_is_not_read_and_is_named_as_missing(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({date: '2026-12-24', dow: '4', totalPages: 11, props: TOKEN, hhmm: '09:15'});
env.addPdf('Delhi_FE_23-12-2026.pdf', 1e6); env.addPdf('Mint.pdf', 1e6); env.addPdf('BS 24-12-2026.pdf', 1e6);
const ctx = H.load(GS, env); ctx.missingPaperMail();
env.clock.hhmm = '10:15'; start(env);
const real = env.defaultAnswer; ctx.UrlFetchApp.fetch = ((f) => (u, o) => {
  const res = f(u, o); if (u.indexOf(':generateContent') < 0 || !/paper code Mint/.test(o.payload)) return res;
  const b = JSON.parse(res.getContentText()), a = JSON.parse(b.candidates[0].content.parts[0].text);
  a.edition_date = '2026-12-23'; a.total_pages = 40; b.candidates[0].content.parts[0].text = JSON.stringify(a); return H.response(200, b); })(ctx.UrlFetchApp.fetch);
const s = await run(env, ctx, '12:35');
return {mail: env.mails[0], papers: s.papers.map(p => [p.code, p.status, p.error]), used: s.requests_used,
        fe: s.notes.filter(n => /Delhi_FE_23/.test(n)), last: env.mails.slice(-1)[0].subject};
""")
    assert "FE" in r["mail"]["subject"] and "Delhi_FE_23-12-2026.pdf" in r["mail"]["body"]
    assert r["papers"] == [["BS", "READ", None], ["Mint", "FAILED", "not today's edition (the page headers say 2026-12-23)"]]
    assert r["used"] == 2 and len(r["fe"]) == 1 and "not read" in r["fe"][0]      # Mint: 1 request, not 4
    assert "FE" in r["last"] and "Mint" in r["last"]


# ---------------------------------------------------------------- 05-13: the same paper uploaded twice
def test_05_13_the_same_pdf_uploaded_twice_is_read_once(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '10:00'});
env.addPdf('Delhi_ET_16-12-2026.pdf', 5000000); env.addPdf('Delhi_ET_16-12-2026 (1).pdf', 5000000);
env.addPdf('ET Wealth 16-12-2026.pdf', 5000000); env.addPdf('Mumbai_ET_16-12-2026.pdf', 5000001); start(env);
const ctx = H.load(GS, env); const s = await run(env, ctx, '10:30');
return {n: s.papers.map(p => p.file_name).sort(), used: s.requests_used, notes: [/same PDF as/, /another file of today's ET/].map(re => s.notes.filter(x => re.test(x)).length)};
""")
    # the edition of another city is not read beside the first one (last audit 1, LA09-11); ET Wealth is another paper
    assert r == {"n": ["ET Wealth 16-12-2026.pdf", "Mumbai_ET_16-12-2026.pdf"], "used": 2, "notes": [0, 2]}


# ---------------------------------------------------------------- 05-2: an answer without any fact
EMPTY = r"""
const emptyFor = (pred, status) => (n, i, e) => { const a = e.defaultAnswer(i.prompt), p = Number(/from page (\d+)/.exec(i.prompt)[1]);
  if (!pred(n, p)) return null; a.macro_figures = []; a.page_notes.forEach(x => { x.status = status || 'READ'; }); return e.answer(a); };
const paper = async (gemini, pages) => { const env = H.makeEnv({totalPages: pages || 22, props: TOKEN, hhmm: '10:05', gemini: gemini});
  env.addPdf('Mint 16-12-2026.pdf', 1e6); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:35');
  return {env: env, ctx: ctx, s: s, r: {status: s.papers[0].status, used: s.requests_used, blocks: s.papers[0].blocks.map(b => b.status),
          unread: s.unread_blocks.map(b => [b.first, b.last, b.reason]), notes: facts(env, 'Mint 16-12-2026.pdf').chunk.page_notes.length,
          log: manifest(env).papers[0].page_log}}; };
"""


def test_05_2_an_empty_answer_is_asked_once_more(tmp_path):
    r = scenario(tmp_path, EMPTY + "return (await paper(emptyFor((n, p) => n === 1))).r;")
    assert r["status"] == "READ" and r["used"] == 3 and r["notes"] == 22 and r["log"]["complete"] is True


def test_05_2_empty_twice_is_partial_and_named(tmp_path):
    r = scenario(tmp_path, EMPTY + "return (await paper(emptyFor((n, p) => p === 1))).r;")
    assert r["status"] == "PARTIAL" and r["used"] == 3 and r["blocks"] == ["EMPTY", "READ"]
    assert r["unread"] == [[1, 12, "EMPTY_PAGES: no fact came back in two answers"]] and r["notes"] == 10
    assert r["log"]["complete"] is False and r["log"]["pages_not_reached"] == list(range(1, 13))


def test_05_2_pages_that_hold_nothing_are_asked_twice_then_believed(tmp_path):
    r = scenario(tmp_path, EMPTY + "return (await paper(emptyFor((n, p) => p === 1, 'NO_RELEVANT_CONTENT'))).r;")
    assert r["status"] == "READ" and r["used"] == 3 and r["log"]["pages_no_content"] == 12


def test_05_2_a_restart_by_hand_asks_the_empty_block_again(tmp_path):
    r = scenario(tmp_path, EMPTY + r"""
let fixed = false; const x = await paper((n, i, e) => fixed ? null : emptyFor((n2, p) => p === 1)(n, i, e));
fixed = true; x.env.clock.hhmm = '11:00'; await x.ctx.restartToday(); const s = await run(x.env, x.ctx, '12:35');
return {before: x.r.status, after: s.papers[0].status, sent: %s};
""" % GITHUB.replace("env.", "x.env."))
    assert r == {"before": "PARTIAL", "after": "READ", "sent": 2}


# ---------------------------------------------------------------- 05-14: the page count
@pytest.mark.parametrize("said,real,pages,status,counts", [
    ([12], 30, 30, "PARTIAL", True),                # always says 12; the pages noted prove more: asked on to the end (P9-6), and never READ
    ([12, 30, 30, 30], 30, 30, "PARTIAL", True), ([12], 12, 12, "READ", False), ([30], 30, 30, "READ", False),
    ([22, 30, 30], 30, 30, "PARTIAL", True), ([30, 22, 22], 30, 30, "READ", False),
    ([30, 26, 30], 30, 30, "PARTIAL", True)])       # 22 with page 24 noted is a slip (P9-6); 26 may be true, so it is said
def test_05_14_the_page_count_of_every_answer_is_compared(tmp_path, said, real, pages, status, counts):
    r = scenario(tmp_path, r"""
const said = %s;
const env = H.makeEnv({totalPages: %d, props: TOKEN, hhmm: '09:45', gemini: (n, i, e) => { const a = e.defaultAnswer(i.prompt);
  a.total_pages = said[Math.min(n, said.length) - 1]; return e.answer(a); }});
env.addPdf('BS 16-12-2026.pdf', 5e6); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:35');
const m = manifest(env).papers[0];
return {status: m.status, code: m.reason_code, error: m.error, notes: facts(env, 'BS 16-12-2026.pdf').chunk.page_notes.length, unread: s.unread_blocks};
""" % (said, real))
    assert r["status"] == status and r["notes"] == pages, r
    assert (r["code"] == "PAGES_UNPROVEN" and "different page counts" in r["error"]) is counts and r["unread"] == []


def test_05_14_an_unanswered_question_for_later_pages_leaves_the_paper_partial(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 12, props: Object.assign({DAILY_REQUEST_BUDGET: '1'}, TOKEN), hhmm: '10:15'});
env.addPdf('BS 16-12-2026.pdf', 5e6); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:35');
return {status: s.papers[0].status, unread: s.unread_blocks};
""")
    assert r["status"] == "PARTIAL" and r["unread"][0]["first"] == 13 and "later pages" in r["unread"][0]["reason"]


# ---------------------------------------------------------------- 05-1: stock-call pages asked a second time, only with spare requests
@pytest.mark.parametrize("busy,budget,papers_read,second", [
    (0, 18, True, 3),       # 12 blocks + 3 second looks = 15 of 18 (21 Dec 2026 itself: 2 blocks had calls = 14)
    (2, 18, True, 0),       # reading ends after 10:20 IST: no second look, the facts are not delayed
    (0, 13, True, 0), (0, 12, True, 0)])
def test_05_1_the_second_look_never_costs_a_page_or_time(tmp_path, busy, budget, papers_read, second):
    r = scenario(tmp_path, MONDAY + r"""
const env = monday(%d, {props: Object.assign({DAILY_REQUEST_BUDGET: '%d'}, TOKEN)}), ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {ok: s.papers.every(p => p.status === 'READ'), used: s.requests_used, sent: env.generateCalls.length, stopped: s.stopped_at.slice(11, 16),
        second: env.generateCalls.filter(c => c.recheck).length, re: facts(env, 'ET 16-12-2026.pdf').call_rechecks};
""" % (busy, budget))
    assert r["ok"] is papers_read and r["second"] == second and r["used"] == r["sent"] == 12 + busy + second
    if second:
        assert r["re"] == [{"first": 13, "last": 22, "calls": [{"page": 18, "company_text": "Lupin", "action_text": "Buy",
                            "entry_text": "CMP: 2,285", "target_text": "2,650", "stop_loss_text": "2,085"}]}]
        assert r["stopped"] <= "10:20"


def test_05_1_a_refused_second_look_is_not_repeated(tmp_path):
    r = scenario(tmp_path, MONDAY + r"""
const env = monday(0), real = env.globals.UrlFetchApp.fetch;
env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(':generateContent') > 0 && /You check the prices/.test(o.payload)) {
  env.generateCalls.push({recheck: true}); return H.response(503, {error: {message: 'high demand'}}); } return real(u, o); };
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {state: s.state, ok: s.papers.every(p => p.status === 'READ'), second: env.generateCalls.filter(c => c.recheck).length};
""")
    assert r == {"state": "DONE", "ok": True, "second": 2}


# ---------------------------------------------------------------- AS-2: the HTTP code is checked before the answer is read as JSON
FETCH = r"""
const HTML = '<!DOCTYPE html><title>Error</title>';                   // Google's own error page is HTML, not JSON
const day2 = async (match, answer, pages) => {                        // answer(n) -> a response for the n-th such call, null = the real one
  const env = H.makeEnv({totalPages: pages || 11, props: TOKEN, hhmm: '09:40'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
  const real = env.globals.UrlFetchApp.fetch; let n = 0;
  env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(match) < 0) return real(u, o); return answer(++n) || real(u, o); };
  const ctx = H.load(GS, env), s = await run(env, ctx, '12:55'), p = s.papers[0];
  return {status: p.status, code: p.reason_code || null, error: p.error, kinds: (s.transient || {}).by_kind || {}, used: s.requests_used,
          sent: env.generateCalls.length, uploads: env.uploads, failures: p.parts[0].upload_failures || 0, state: s.state};
};
"""


@pytest.mark.parametrize("step", ["https://upload.test/", "/upload/v1beta/files"])
@pytest.mark.parametrize("code", [500, 503, 429])
def test_as2_a_busy_upload_with_an_html_page_is_tried_again(tmp_path, step, code):
    r = scenario(tmp_path, FETCH + "return await day2('%s', n => n <= 4 ? H.response(%d, HTML) : null);" % (step, code))
    assert r["status"] == "READ" and r["kinds"] == {str(code): 4} and r["failures"] == 0, r
    assert r["used"] == r["sent"] == 1                           # an upload is not a generate request


def test_as2_an_upload_that_stays_busy_says_so_and_a_real_refusal_still_fails(tmp_path):
    r = scenario(tmp_path, FETCH + r"""
const quota = {error: {message: 'Quota exceeded, limit: RequestsPerDay'}};
return [await day2('https://upload.test/', () => H.response(503, HTML)), await day2('https://upload.test/', () => H.response(400, HTML)),
        await day2('https://upload.test/', () => H.response(429, quota))];
""")
    assert r[0]["status"] == "FAILED" and r[0]["code"] == "GEMINI_BUSY" and r[0]["used"] == 0
    for x, why in ((r[1], "HTTP 400"), (r[2], "PerDay")):          # not busy: 3 tries, then said
        assert x["status"] == "FAILED" and x["code"] is None and x["failures"] == 3 and why in x["error"], x


def test_as2_an_unreadable_200_upload_answer_is_tried_again_within_the_three_tries(tmp_path):
    r = scenario(tmp_path, FETCH + r"""
return [await day2('https://upload.test/', n => n <= 2 ? H.response(200, HTML) : null), await day2('https://upload.test/', () => H.response(200, HTML))];
""")
    assert r[0]["status"] == "READ" and r[0]["failures"] == 2 and r[0]["used"] == 1
    assert r[1]["status"] == "FAILED" and r[1]["failures"] == 3 and "unreadable answer" in r[1]["error"], r[1]


def test_as2_an_upload_gone_with_an_html_404_is_uploaded_again(tmp_path):
    """The file state question had the same fault: an HTML 404 was not seen as GONE and the paper waited until 12:30 IST."""
    r = scenario(tmp_path, FETCH + r"""
const env = H.makeEnv({totalPages: 11, props: TOKEN, hhmm: '09:40'}); env.addPdf('BS 16-12-2026.pdf', 1e6); start(env);
const real = env.globals.UrlFetchApp.fetch; let polls = 0, late = 0;
env.globals.UrlFetchApp.fetch = (u, o) => {
  if (u.indexOf('https://upload.test/') === 0 && !late++) return H.response(200, {file: {name: 'files/old', uri: 'https://gemini.test/files/old', state: 'PROCESSING'}});
  if (u.indexOf('/v1beta/files/old') > 0) { polls++; return H.response(polls === 1 ? 503 : 404, HTML); }
  return real(u, o); };
const ctx = H.load(GS, env); let t = 0;
const D = require('vm').runInContext('Date', ctx), now = D.now; D.now = () => now() + 1000 * t; ctx.Utilities.sleep = (ms) => { t += ms / 1000; };
await tick(env, ctx); env.clock.hhmm = '09:45'; await tick(env, ctx); const s = env.summary();
return {status: s.papers[0].status, uploads: late, polls: polls, failures: s.papers[0].parts[0].upload_failures};
""")
    assert r == {"status": "READ", "uploads": 2, "polls": 2, "failures": 1}


# ---------------------------------------------------------------- AS-5: a split first block keeps the page order, no extra request
SPLIT = r"""
const split = async (name, pages, total, first) => {                 // the first answer is cut (MAX_TOKENS); total(asked) = total_pages said
  const env = H.makeEnv({totalPages: pages, props: TOKEN, hhmm: '09:45', gemini: (n, i, e) => {
    const m = /from page (\d+) to page (\d+)/.exec(i.prompt); i.asked = m[1] + '-' + m[2];
    if (n <= (first || 1)) return e.answer({}, 'MAX_TOKENS');
    const a = e.defaultAnswer(i.prompt); if (total) a.total_pages = total(Number(m[2]), n); return e.answer(a); }});
  env.addPdf(name, 1e6); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:35');
  return {asked: env.generateCalls.map(c => c.asked), status: s.papers[0].status, used: s.requests_used, total: s.papers[0].total_pages,
          notes: facts(env, name).chunk.page_notes.map(x => x.page), blocks: s.papers[0].blocks.map(b => [b.first, b.last])}; };
"""


@pytest.mark.parametrize("name,pages,total,first,asked", [
    ("BS 16-12-2026.pdf", 30, "null", 1, ["1-12", "1-6", "7-12", "13-24", "25-30"]),
    ("BS 16-12-2026.pdf", 30, "null", 2, ["1-12", "1-6", "1-3", "4-6", "7-12", "13-24", "25-30"]),
    ("BS 16-12-2026.pdf", 20, "() => null", 1, ["1-12", "1-6", "7-12", "13-24"]),       # was 1-6, 7-18, 19-30, 7-12
    ("BS 16-12-2026.pdf", 6, "null", 1, ["1-12", "1-6", "7-12"]),                       # was 1-6, 7-18, 7-12
    ("BS 16-12-2026.pdf", 3, "null", 2, ["1-12", "1-6", "1-3", "4-6"]),
    ("Weekly 16-12-2026.pdf", 6, "null", 1, ["1-12", "1-6"]),
    ("Weekly 16-12-2026.pdf", 5, "() => null", 1, ["1-12", "1-6"]),
])
def test_as5_a_split_first_block_is_read_in_page_order_without_a_wasted_request(tmp_path, name, pages, total, first, asked):
    r = scenario(tmp_path, SPLIT + "return await split('%s', %d, %s, %d);" % (name, pages, total, first))
    assert r["asked"] == asked and r["used"] == len(asked), r
    assert r["notes"] == list(range(1, pages + 1)) and r["total"] == pages, r
    assert r["status"] == ("PARTIAL" if "null" in total and total != "null" else "READ"), r   # no page count came back: as without a split
    assert r["blocks"] == sorted(r["blocks"])


def test_as5_no_page_is_lost_when_the_half_says_the_file_ends_there(tmp_path):
    """05-14 stays: Gemini says 6 pages when asked for 1-6, the file has 22. The queued 7-12 is the question that finds it."""
    r = scenario(tmp_path, SPLIT + "return await split('BS 16-12-2026.pdf', 22, (last, n) => n === 2 ? 6 : 22);")
    assert r["asked"] == ["1-12", "1-6", "7-12", "13-22"] and r["notes"] == list(range(1, 23)) and r["status"] == "PARTIAL", r


def test_as5_a_split_question_for_later_pages_stays_that_question(tmp_path):
    """The 05-14 question (pages 13-24 of a file said to have 12) times out twice and is split: pages that exist are read,
    pages that do not exist cost one request, not two."""
    r = scenario(tmp_path, r"""
const go = async (pages, said) => { const env = H.makeEnv({totalPages: pages, props: TOKEN, hhmm: '09:45', gemini: (n, i, e) => {
    const m = /from page (\d+) to page (\d+)/.exec(i.prompt); i.asked = m[1] + '-' + m[2];
    if (i.asked === '13-24') return {code: 504, body: {error: {message: 'x'}}};
    const a = e.defaultAnswer(i.prompt); a.total_pages = 12; return e.answer(a); }});
  env.addPdf('BS 16-12-2026.pdf', 1e6); start(env); const ctx = H.load(GS, env), real = ctx.transientKind_;
  ctx.transientKind_ = (c, m) => c === 504 ? 'timeout' : real(c, m);
  const s = await run(env, ctx, '12:35');
  return {asked: env.generateCalls.map(c => c.asked), status: s.papers[0].status, notes: facts(env, 'BS 16-12-2026.pdf').chunk.page_notes.length}; };
return [await go(12), await go(24)];
""")
    assert r[0] == {"asked": ["1-12", "13-24", "13-24", "13-18"], "status": "READ", "notes": 12}, r[0]
    assert r[1] == {"asked": ["1-12", "13-24", "13-24", "13-18", "19-24", "25-36"], "status": "PARTIAL", "notes": 24}, r[1]


# ---------------------------------------------------------------- AS-7: a budget of 0 is 0
@pytest.mark.parametrize("value,budget", [("'0'", 0), ("' 0 '", 0), ("''", 18), ("undefined", 18), ("'abc'", 18), ("'7'", 7)])
def test_as7_a_budget_of_0_is_no_request_and_only_a_missing_one_is_the_default(tmp_path, value, budget):
    r = scenario(tmp_path, r"""
const v = %s, env = H.makeEnv({totalPages: 60, props: v === undefined ? {} : {DAILY_REQUEST_BUDGET: v}, hhmm: '09:45'});
env.addPdf('BS 16-12-2026.pdf', 1e6); start(env); const ctx = H.load(GS, env), got = ctx.config_().budget; await tick(env, ctx);
const s = env.summary();
return {budget: got, sent: env.generateCalls.length, state: s.state, unread: s.unread_blocks.map(b => b.file), mails: env.mails.map(m => m.body).join()};
""" % value)
    assert r["budget"] == budget and r["sent"] == min(budget, 2)
    if budget == 0:                                               # the PDF is there and is named as not read
        assert r["state"] == "BUDGET_USED" and r["unread"] == ["BS 16-12-2026.pdf"] and "- BS (no PDF of today)" not in r["mails"]


# ---------------------------------------------------------------- AS-74: the comments say what the code does (D142)
def test_as74_the_comments_do_not_say_weekdays_only_for_the_reading(tmp_path):
    from test_gemini_reader_script import GS
    head = GS.split("var SCRIPT_VERSION")[0]
    assert not re.search(r"Every weekday from 09:40|each weekday it starts a 5-minute|Drive folder each weekday|09:40 IST on weekdays", head)
    assert "READ_WEEKENDS" in head
    r = scenario(tmp_path, r"""
const go = (props) => { const env = H.makeEnv({date: '2026-12-19', dow: '6', hhmm: '09:40', totalPages: 11, props: props}); env.addPdf('BS 19-12-2026.pdf', 1e6);
  H.load(GS, env).startDailyRead(); return env.generateCalls.length; };
return [go({}), go({READ_WEEKENDS: 'no'})];
""")
    assert r == [1, 0]


# ---------------------------------------------------------------- AS-76: a paper of tomorrow uploaded the evening before
def test_as76_a_paper_uploaded_the_evening_before_is_read_on_its_day_once(tmp_path):
    r = scenario(tmp_path, r"""
const env = H.makeEnv({date: '2026-12-16', dow: '3', totalPages: 11, props: TOKEN, hhmm: '09:15'}), eve = {date: '2026-12-15', hhmm: '23:40'};
env.addPdf('BS 16-12-2026.pdf', 1e6, eve); env.addPdf('FE 15-12-2026.pdf', 1e6, eve); env.addPdf('Mint.pdf', 1e6, eve);
env.addPdf('ET 16-12-2026.pdf', 1e6, {date: '2026-12-16', hhmm: '00:10'});
env.addPdf('Weekly 15-12-2026 to 16-12-2026.pdf', 2e6, {date: '2026-12-15', hhmm: '10:00'});      // was read on the 15th
const ctx = H.load(GS, env); ctx.missingPaperMail(); env.clock.hhmm = '09:40'; start(env);
const s = await run(env, ctx, '12:55'), out = {mail: env.mails[0].subject, day1: s.papers.map(p => [p.file_name, p.status]), used: s.requests_used};
env.clock = {date: '2026-12-17', hhmm: '09:40', dow: '4'}; start(env);
out.day2 = (await run(env, ctx, '10:30')).papers.length;
return out;
""")
    assert r["day1"] == [["BS 16-12-2026.pdf", "READ"], ["ET 16-12-2026.pdf", "READ"]] and r["used"] == 2 and r["day2"] == 0
    assert "FE, Mint not in Drive" in r["mail"]                    # an old paper and one without a date: today's rule


def test_as76_the_day_before_is_right_over_a_month_and_a_year_end(tmp_path):
    r = scenario(tmp_path, r"""
const list = (date, up, at, name) => { const env = H.makeEnv({date: date, hhmm: '09:40'}); env.addPdf(name, 1e6, {date: up, hhmm: at});
  const ctx = H.load(GS, env); return ctx.listTodaysPdfs_(ctx.DriveApp.getFolderById(H.FOLDER_ID), date).length; };
return [list('2027-01-01', '2026-12-31', '23:59', 'BS 01-01-2027.pdf'), list('2027-03-01', '2027-02-28', '13:00', 'BS 01-03-2027.pdf'),
        list('2027-03-01', '2027-02-27', '23:40', 'BS 01-03-2027.pdf'), list('2027-03-01', '2027-02-28', '12:29', 'BS 01-03-2027.pdf')];
""")
    assert r == [1, 1, 0, 0]          # before last_reading (12:30 in the old set, P9-11) the reader of the day before could still take it: never twice


# ---------------------------------------------------------------- the script's own files through the engine's import
def test_a_whole_day_of_the_script_goes_through_the_import(tmp_path):
    """A full Monday with an empty block, a second look and a paper of yesterday: what the script writes is what the
    import reads (manifest and facts files, no hand-made copies of them)."""
    import datetime as dt

    import test_gemini_import as T
    from news import gemini_import as gi, validate
    r = scenario(tmp_path, MONDAY + r"""
const env = monday(0); env.addPdf('Delhi_ET_15-12-2026.pdf', 7e6);
const real = env.globals.UrlFetchApp.fetch;
env.globals.UrlFetchApp.fetch = (u, o) => { const res = real(u, o);
  if (u.indexOf(':generateContent') < 0 || !/paper code Mint/.test(o.payload) || !/from page 1 /.test(o.payload)) return res;
  const b = JSON.parse(res.getContentText()), a = JSON.parse(b.candidates[0].content.parts[0].text);
  a.macro_figures = []; b.candidates[0].content.parts[0].text = JSON.stringify(a); return H.response(200, b); };
const ctx = H.load(GS, env); await run(env, ctx, '12:55');
const m = manifest(env), docs = {}; m.papers.forEach(p => { docs[p.facts_file_id] = JSON.parse(env.files[p.facts_file_id].content); });
return {m: m, docs: docs, sent: %s};
""" % GITHUB)
    assert r["sent"] == 1
    code, report, facts = gi.convert(r["m"], r["docs"], "2026-12-16", T.CFG, now=dt.datetime(2026, 12, 16, 10, 22, tzinfo=T.IST))
    assert code == 0 and validate.validate_def(facts, "facts_file") == [] and report["errors"] == []
    from test_gemini_reader_script import const
    assert report["script_version"] == const("SCRIPT_VERSION").strip("'")
    st = {p["paper"]: (p["status"], p["pages_total"], p["pages_read"], p["partial_reasons"]) for p in facts["papers"]}
    assert st == {"BS": ("READ", 30, 30, []), "FE": ("READ", 30, 30, []), "ET": ("READ", 44, 44, []),
                  "Mint": ("PARTIAL", 22, 10, ["EMPTY_PAGES"])}
    calls = facts["items"]["stock_calls"]
    assert [c["derived"]["resolution"]["nse_symbol"] for c in calls] == ["LUPIN"] * 3
    assert all(c["derived"]["price_check"]["second_reading"] == "DIFFERS" and c["derived"]["target"] is None
               and c["derived"]["stop_loss"] is None and c["derived"]["entry"]["value"] == 2285 for c in calls), calls
    assert report["page_logs"]["BS #1"]["complete"] is True and report["page_logs"]["Mint #1"]["pages_not_reached"] == list(range(1, 13))
