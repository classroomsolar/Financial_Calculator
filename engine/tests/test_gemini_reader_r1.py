"""Audit 22 Dec 2026, findings 05-2 .. 05-17, 05-23 and 10-3 in the Gemini reader script: every case runs the real
script in the node harness (SYNTHETIC papers, no network). The import side of the same findings: test_gemini_import.py."""
import json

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
    const m = /paper code (\w+)/.exec(i.prompt)[1]; e.totalPages = m === 'BS' || m === 'FE' ? 30 : 22;
    return null; }}, extra || {}));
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
