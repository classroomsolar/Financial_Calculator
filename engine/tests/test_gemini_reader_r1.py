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
