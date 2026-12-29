"""BR-1 (G285; register D147, D181): the backup reader by hand. The saved prompt in tools/apps_script/reader_prompt_manual.md
is the reader's own first question, and sendHandAnswer (script R8) puts Jay's saved AI Studio answer into the reader's own
<file>.gemini.json and sends the day manifest again. The real script runs in the node harness (SYNTHETIC papers, no network)."""
import datetime as dt
import json
import re

import pytest

from test_gemini_reader_r1 import GITHUB, scenario
from test_gemini_reader_script import REPO, const

MANUAL = REPO / "tools" / "apps_script" / "reader_prompt_manual.md"

HAND = r"""
const ET = 'ET 16-12-2026.pdf', BS = 'BS 16-12-2026.pdf', HET = 'hand_ET_16-12-2026.txt';
const flag = (page, name, more) => Object.assign({page: page, company_text: name, ticker_text: null, type: 'fraud_or_forensic', other_text: null,
  below_investment_grade_or_default: null, alleged_by_regulator: null, summary: 'SYNTHETIC own words'}, more || {});
// an answer for the pages from..to of a paper of `total` pages: one figure per page, named by who read it
function ans(total, from, to, o) {
  const a = {total_pages: total, edition_date: '2026-12-16', printed_pages: [], page_notes: [], market_views: [], views: [], stock_calls: [], company_news: [], red_flags: [], macro_figures: []};
  for (let p = from; p <= to; p++) { a.page_notes.push({page: p, status: 'READ'}); a.printed_pages.push({page: p, printed_page: p});
    a.macro_figures.push({page: p, name: 'HAND', value_text: '1', unit_text: null, period_text: null, summary: null}); }
  return Object.assign(a, o || {});
}
const T = (x) => JSON.stringify(x, null, 2), busy = () => ({code: 503, body: {error: {message: 'high demand'}}});
const sent = (env) => env.fetches.filter(u => u.indexOf('api.github.com') > 0).length;
const paper = (env, code) => env.summary().papers.filter(p => p.code === (code || 'ET'))[0];
const who = (env, name) => facts(env, name).chunk.macro_figures.map(f => f.name + f.page);
// a morning on which Gemini was busy to the end: ET is not read, the timer is gone, the facts were sent once
async function badMorning(o) {
  const env = H.makeEnv(Object.assign({hhmm: '12:20', props: TOKEN, gemini: busy}, o || {})); env.addPdf(ET, 1e6);
  if (o && o.more) o.more(env);
  start(env); const ctx = H.load(GS, env); await run(env, ctx, '13:00'); env.logs.length = 0; env.fetches.length = 0; return [env, ctx];
}
const say = (env) => env.logs.join('\n');
"""


def go(tmp_path, body):
    return scenario(tmp_path, HAND + body)


# ---------------------------------------------------------------- the saved prompt
def saved_prompt():
    blocks = re.findall(r"^```text\n(.*?)\n```$", MANUAL.read_text(encoding="utf-8"), re.S | re.M)
    assert len(blocks) == 1, "the file holds exactly one prompt block"
    return blocks[0]


def test_the_saved_prompt_is_the_first_question_of_the_script(tmp_path):
    r = go(tmp_path, "return H.load(GS, H.makeEnv({})).buildPrompt_('[PAPER]', 1, '[LAST PAGE]');")
    assert saved_prompt() == r, "tools/apps_script/reader_prompt_manual.md differs from buildPrompt_: copy the script's prompt into it"


def test_the_two_values_to_fill_stand_once_each_in_the_prompt():
    p = saved_prompt()
    assert p.count("[PAPER]") == 1 and p.count("[LAST PAGE]") == 1 and "from page 1 to page [LAST PAGE]" in p
    text = MANUAL.read_text(encoding="utf-8").replace(p, "")
    for word in ("[PAPER]", "[LAST PAGE]", "restartToday", "sendHandAnswer", "hand_ET_24-12-2026.txt", "gemini-helium",
                 "gemini-4-hydrogen", "thinking level"):
        assert word in text, word


def test_the_models_named_in_the_file_are_the_readers():
    assert const("DEFAULT_BACKUP_MODEL").strip("'") == "gemini-4-hydrogen"


# ---------------------------------------------------------------- the normal case
def test_a_hand_answer_becomes_the_readers_facts_and_is_sent(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); const before = paper(env).status, asked = env.generateCalls.length, trig = env.triggers.length;
env.clock.hhmm = '12:50';
env.addFile(HET, T(ans(22, 1, 22, {red_flags: [flag(3, 'Synthetic Bank')]}))); ctx.sendHandAnswer();
const m = manifest(env), d = facts(env, ET), names = Object.values(env.files).filter(f => f.name.endsWith('.gemini.json')).map(f => f.name);
return {before: before, p: m.papers[0], blocks: d.blocks.map(b => [b.first, b.last, b.status]), model: d.blocks[0].model, unread: m.unread_blocks, sent: sent(env),
  asked: env.generateCalls.length - asked, trig: env.triggers.length - trig, budget: env.summary().requests_used, kind: [d.kind, d.source, d.paper_code, d.date], printed: d.printed_pages['22'], names: names,
  shared: env.fileByName(ET + '.gemini.json').sharing, version: m.script_version, log: say(env), locks: env.locks};
""")
    assert r["before"] == "FAILED"
    assert r["p"]["status"] == "READ" and r["p"]["total_pages"] == 22 and r["p"]["error"] is None and r["p"]["reason_code"] is None
    assert r["p"]["page_log"]["complete"] is True
    assert r["blocks"] == [[1, 12, "READ"], [13, 22, "READ"]] and r["model"] == "by hand (AI Studio)" and r["unread"] == []
    assert r["sent"] == 1 and r["asked"] == 0 and r["trig"] == 0
    assert r["kind"] == ["gemini_paper_facts", "gemini", "ET", "2026-12-16"] and r["printed"] == 22
    assert r["names"] == ["ET 16-12-2026.pdf.gemini.json"] and r["shared"] == ["ANYONE_WITH_LINK", "VIEW"]
    assert r["version"].startswith("R12 ") and "TAKEN" in r["log"] and "gemini-import" in r["log"]


def test_the_import_reads_it_and_the_red_flag_stays_suspected(tmp_path):
    import test_gemini_import as T
    from news import gemini_import as gi, validate
    from redflags import rules
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); env.addFile(HET, T(ans(22, 1, 22, {red_flags: [flag(3, 'Lupin')]}))); ctx.sendHandAnswer();
const m = manifest(env), docs = {}; m.papers.forEach(p => { docs[p.facts_file_id] = JSON.parse(env.files[p.facts_file_id].content); });
return {m: m, docs: docs};
""")
    code, report, facts = gi.convert(r["m"], r["docs"], "2026-12-16", T.CFG, now=dt.datetime(2026, 12, 16, 12, 55, tzinfo=T.IST))
    assert code == 0 and validate.validate_def(facts, "facts_file") == [] and report["errors"] == [] and report["items_dropped"] == []
    et = next(p for p in facts["papers"] if p["paper"] == "ET")
    assert (et["status"], et["pages_total"], et["pages_read"]) == ("READ", 22, 22)
    item = facts["items"]["red_flags"][0]
    assert item["source"]["reader"] == "gemini" and item["copy_check"]["status"] == "NO_PAPER_TEXT"
    assert rules.copy_check_why(item)                       # not grounded: SUSPECTED until an NSE filing confirms it (D96)


@pytest.mark.parametrize("wrap", ["'```json\\n' + x + '\\n```'", "'\\ufeff' + x.replace(/\\n/g, '\\r\\n')", "'Here is the JSON:\\n' + x",
                                  "x.replace(/  /g, '\\u00a0 ')"])
def test_what_a_copy_from_the_page_adds_does_no_harm(tmp_path, wrap):
    r = go(tmp_path, "const [env, ctx] = await badMorning(), x = T(ans(11, 1, 11)); env.addFile(HET, %s); ctx.sendHandAnswer(); return paper(env).status;" % wrap)
    assert r == "READ"


def test_a_google_doc_from_the_phone_works_too(tmp_path):
    r = go(tmp_path, r"""
const urls = [], [env, ctx] = await badMorning({drive: (u, o) => { urls.push([u, o.headers.Authorization]); return H.response(200, '\ufeff' + T(ans(11, 1, 11))); }});
const id = env.addFile('hand_ET_16-12-2026', 'not the text', 'application/vnd.google-apps.document'); ctx.sendHandAnswer();
return {st: paper(env).status, url: urls[0][0] === 'https://www.googleapis.com/drive/v3/files/' + id + '/export?mimeType=text/plain', auth: urls[0][1]};
""")
    assert r == {"st": "READ", "url": True, "auth": "Bearer SYNTHETIC-OAUTH"}


def test_two_halves_make_one_paper(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); env.addFile('hand_ET_16-12-2026.txt', T(ans(30, 1, 15))); ctx.sendHandAnswer();
const half = manifest(env), one = [paper(env).status, half.unread_blocks.map(b => [b.first, b.last, b.reason])];
env.addFile('hand_ET_16-12-2026_2.txt', T(ans(30, 16, 30))); ctx.sendHandAnswer();
return {one: one, two: paper(env).status, n: who(env, ET).length, unread: manifest(env).unread_blocks, sent: sent(env)};
""")
    assert r["one"][0] == "PARTIAL" and [x[:2] for x in r["one"][1]] == [[16, 24], [25, 30]] and "hand answer" in r["one"][1][0][2]
    assert r["two"] == "READ" and r["n"] == 30 and r["unread"] == [] and r["sent"] == 2


def test_a_paper_of_an_earlier_day_is_sent_for_that_day(tmp_path):
    """The real-paper test: ET of Thu 24 Dec 2026 on the weekend; the summary of that day is used, not today's."""
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning({github: (e, o) => { e.sentBody = JSON.parse(o.payload); return H.response(204, ''); }});
env.files[env.fileByName(ET).id].uploaded = {date: '2026-12-16', hhmm: '08:00'};
env.clock = {date: '2026-12-19', hhmm: '15:00', dow: '6'}; env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer();
const m = JSON.parse(env.fileByName('gemini_day_2026-12-16.json').content);
return {day: m.date, st: m.papers[0].status, body: env.sentBody.inputs.date, today: env.fileByName('gemini_summary_2026-12-19.json') || null, n: m.papers.length};
""")
    assert r == {"day": "2026-12-16", "st": "READ", "body": "2026-12-16", "today": None, "n": 1}


def test_a_day_the_reader_never_started_still_works(tmp_path):
    r = go(tmp_path, r"""
const env = H.makeEnv({hhmm: '10:40', props: TOKEN}); env.addPdf(ET, 1e6); env.addPdf(BS, 2e6); const ctx = H.load(GS, env);
env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer();
const one = [paper(env).status, sent(env), env.summary().state, env.mails.length]; env.fetches.length = 0;
start(env); env.totalPages = 11; await run(env, ctx, '12:55');                       // the reader comes back: BS is still read, ET stays
return {one: one, all: env.summary().papers.map(p => [p.code, p.status]), sent: sent(env), et: who(env, ET)[0]};
""")
    assert r["one"] == ["READ", 1, "RUNNING", 0]
    assert r["all"] == [["BS", "READ"], ["ET", "READ"]] and r["sent"] >= 1 and r["et"] == "HAND1"


# ---------------------------------------------------------------- while the reader is still trying
def test_while_the_reader_runs_the_answer_goes_out_now_and_the_rest_later(tmp_path):
    r = go(tmp_path, r"""
let up = false; const env = H.makeEnv({hhmm: '10:20', props: TOKEN, totalPages: 11, gemini: () => up ? null : busy()}); env.addPdf(ET, 1e6); env.addPdf(BS, 2e6);
start(env); const ctx = H.load(GS, env); await run(env, ctx, '10:25');
env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer();
ctx.sendHandAnswer();                                        // pressed twice: sent once
const m = manifest(env), now = {sent: sent(env), papers: m.papers.map(p => [p.code, p.status]), unread: m.unread_blocks.map(b => b.code), state: env.summary().state};
up = true; const s = await run(env, ctx, '12:55');
return {now: now, end: s.papers.map(p => [p.code, p.status]), sent: sent(env), et: who(env, ET).length, asked: env.generateCalls.filter(c => /paper code ET/.test(c.prompt)).length, state: s.state};
""")
    assert r["now"] == {"sent": 1, "papers": [["BS", "PENDING"], ["ET", "READ"]], "unread": ["BS"], "state": "RUNNING"}
    assert r["end"] == [["BS", "READ"], ["ET", "READ"]] and r["sent"] == 2 and r["et"] == 22 and r["state"] == "DONE"


def test_the_last_open_paper_closes_the_day_with_one_sending(tmp_path):
    r = go(tmp_path, r"""
const env = H.makeEnv({hhmm: '10:25', props: TOKEN, dow: '6', gemini: busy}); env.addPdf(ET, 1e6); start(env); const ctx = H.load(GS, env); await run(env, ctx, '10:30');
env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer(); await run(env, ctx, '12:55');
return [env.summary().state, sent(env), env.readerTriggers()];
""")
    assert r == ["DONE", 1, 0]


def test_it_waits_for_a_working_reader(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); env.addFile(HET, T(ans(22, 1, 22)));
ctx.LockService.getScriptLock = () => ({tryLock: () => false, releaseLock: () => { throw new Error('not its lock'); }}); ctx.sendHandAnswer();
return [paper(env).status, sent(env), say(env)];
""")
    assert r[:2] == ["FAILED", 0] and "NOT DONE" in r[2] and "minutes" in r[2]


# ---------------------------------------------------------------- never a worse answer
def test_a_paper_read_in_full_is_never_touched(tmp_path):
    r = go(tmp_path, r"""
const env = H.makeEnv({hhmm: '10:20', props: TOKEN, totalPages: 11}); env.addPdf(ET, 1e6); start(env); const ctx = H.load(GS, env); await run(env, ctx, '12:55');
const before = env.fileByName(ET + '.gemini.json').content; env.fetches.length = 0; env.logs.length = 0;
env.addFile(HET, T(ans(11, 1, 11))); ctx.sendHandAnswer();
return {same: before === env.fileByName(ET + '.gemini.json').content, sent: sent(env), log: say(env)};
""")
    assert r["same"] is True and r["sent"] == 0 and "already read in full" in r["log"]


def test_only_the_pages_that_were_not_read_are_added(tmp_path):
    r = go(tmp_path, r"""
let n = 0; const env = H.makeEnv({hhmm: '12:20', props: TOKEN, totalPages: 30, gemini: () => ++n > 2 ? busy() : null}); env.addPdf(ET, 1e6); start(env); const ctx = H.load(GS, env);
await run(env, ctx, '12:55'); const st = paper(env).status;
env.addFile(HET, T(ans(30, 1, 30, {red_flags: [flag(2, 'On a read page'), flag(27, 'On a new page')]}))); ctx.sendHandAnswer();
const f = who(env, ET);
return {st: st, now: paper(env).status, gemini: f.filter(x => x.indexOf('HAND') < 0), hand: f.filter(x => x.indexOf('HAND') === 0), flags: facts(env, ET).chunk.red_flags.map(x => x.page), blocks: facts(env, ET).blocks.map(b => [b.first, b.last, b.model])};
""")
    assert r["st"] == "PARTIAL" and r["now"] == "READ"
    assert r["gemini"] == ["SYNTHETIC1", "SYNTHETIC13"] and r["hand"] == [f"HAND{p}" for p in range(25, 31)]
    assert r["flags"] == [27, 2], "a flag that the reader missed on a page it read is added, never lost"
    assert r["blocks"] == [[1, 12, "synthetic-model"], [13, 24, "synthetic-model"], [25, 30, "by hand (AI Studio)"]]


def test_the_same_answer_again_changes_nothing_and_a_failed_sending_is_repeated(tmp_path):
    r = go(tmp_path, r"""
let http = 500; const [env, ctx] = await badMorning({github: () => H.response(http, '')});
env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer(); const one = [paper(env).status, env.summary().dispatch.ok, say(env)];
http = 204; env.fetches.length = 0; ctx.sendHandAnswer(); const two = [sent(env), env.summary().dispatch.ok, who(env, ET).length];
env.fetches.length = 0; ctx.sendHandAnswer();
return {one: one, two: two, three: sent(env)};
""")
    assert r["one"][:2] == ["READ", False] and "NOT SENT" in r["one"][2]
    assert r["two"] == [1, True, 22] and r["three"] == 0


def test_a_restart_after_half_an_answer_asks_only_for_the_missing_pages(tmp_path):
    r = go(tmp_path, r"""
let up = false; const [env, ctx] = await badMorning({hhmm: '11:50', gemini: () => up ? null : busy(), props: Object.assign({DAILY_REQUEST_BUDGET: 6}, TOKEN)});
env.clock.hhmm = '12:00'; env.addFile(HET, T(ans(22, 1, 12))); ctx.sendHandAnswer(); const half = paper(env).status;
up = true; env.totalPages = 22; env.generateCalls.length = 0; env.props.DAILY_REQUEST_BUDGET = 18; ctx.restartToday(); await run(env, ctx, '12:55');
return {half: half, st: paper(env).status, asked: env.generateCalls.map(c => /from page (\d+) to page (\d+)/.exec(c.prompt).slice(1).join('-')), n: who(env, ET).length, total: facts(env, ET).total_pages};
""")
    assert r == {"half": "PARTIAL", "st": "READ", "asked": ["13-22"], "n": 13, "total": 22}


def test_a_paper_over_50_mb_that_could_not_be_cut_keeps_its_hand_pages_after_a_restart(tmp_path):
    r = go(tmp_path, r"""
const env = H.makeEnv({hhmm: '12:20', props: TOKEN}); env.addPdf(ET, 101e6); start(env); const ctx = H.load(GS, env); await run(env, ctx, '12:55'); const was = paper(env).status;
env.addFile(HET, T(ans(22, 1, 12))); ctx.sendHandAnswer(); const st = paper(env).status; env.clock.hhmm = '12:10'; ctx.restartToday(); await run(env, ctx, '12:55');
return [was, st, paper(env).status, who(env, ET).length];
""")
    assert r == ["TOO_BIG", "PARTIAL", "PARTIAL", 12]


# ---------------------------------------------------------------- a wrong or cut answer is refused with a plain reason
@pytest.mark.parametrize("text,why", [
    ("T(ans(22, 1, 22)).slice(0, 3000)", "cut"),
    ("T(ans(22, 1, 22)).slice(0, -2)", "cut"),
    ("'Sorry, I cannot read this file.'", "no JSON"),
    ("''", "empty"),
    ("'{\"red_flags\": []}'", "not the answer to the saved prompt"),
    ("T(ans(22, 1, 22, {macro_figures: undefined}))", "macro_figures"),
    ("T(ans(22, 1, 22, {total_pages: null}))", "number of pages"),
    ("T(ans(22, 1, 22, {edition_date: '2026-12-15'}))", "15 Dec 2026"),
    ("T(ans(22, 1, 24))", "page 24"),
    ("T(ans(22, 1, 22, {page_notes: []}))", "no page"),
    ("T(ans(22, 1, 22, {macro_figures: []}))", "no fact"),
    ("T(ans(22, 1, 22, {page_notes: ans(22, 1, 22).page_notes.map(n => ({page: n.page, status: 'UNREADABLE'}))}))", "no page"),
])
def test_a_wrong_or_cut_answer_is_refused(tmp_path, text, why):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(), before = JSON.stringify([paper(env), env.fileByName(ET + '.gemini.json').content]);
env.addFile(HET, %s); ctx.sendHandAnswer();
return {same: before === JSON.stringify([paper(env), env.fileByName(ET + '.gemini.json').content]), sent: sent(env), log: say(env)};
""" % text)
    assert r["same"] is True and r["sent"] == 0
    assert "REFUSED hand_ET_16-12-2026.txt" in r["log"] and why in r["log"], r["log"]


def test_a_page_count_that_differs_from_the_readers_is_refused(tmp_path):
    r = go(tmp_path, r"""
let n = 0; const env = H.makeEnv({hhmm: '12:20', props: TOKEN, totalPages: 30, gemini: () => ++n > 1 ? busy() : null}); env.addPdf(ET, 1e6); start(env); const ctx = H.load(GS, env);
await run(env, ctx, '12:55'); env.fetches.length = 0; env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer(); return [sent(env), say(env)];
""")
    assert r[0] == 0 and "REFUSED" in r[1] and "22" in r[1] and "30" in r[1]


def test_the_same_text_saved_for_two_papers_is_refused_for_both(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning({more: e => e.addPdf(BS, 2e6)}); const x = T(ans(22, 1, 22));
env.addFile(HET, x); env.addFile('hand_BS_16-12-2026.txt', x); ctx.sendHandAnswer(); return [env.summary().papers.map(p => p.status), sent(env), say(env)];
""")
    assert r[0] == ["FAILED", "FAILED"] and r[1] == 0 and r[2].count("REFUSED") == 2 and "same text" in r[2]


def test_one_bad_file_does_not_stop_a_good_one(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning({more: e => e.addPdf(BS, 2e6)});
env.addFile(HET, 'cut {'); env.addFile('hand_BS_16-12-2026.txt', T(ans(22, 1, 22))); ctx.sendHandAnswer();
return [env.summary().papers.map(p => [p.code, p.status]), sent(env)];
""")
    assert r == [[["BS", "READ"], ["ET", "FAILED"]], 1]


@pytest.mark.parametrize("name,why", [("hand_ET.txt", "date"), ("hand_XY_16-12-2026.txt", "FE, ET, Mint or BS"), ("hand_ET_17-12-2026.txt", "after today"),
                                      ("hand_FE_16-12-2026.txt", "no PDF of FE")])
def test_a_wrong_name_is_said(tmp_path, name, why):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); env.addFile('%s', T(ans(22, 1, 22))); ctx.sendHandAnswer(); return [env.summary().papers.length, sent(env), say(env)];
""" % name)
    assert r[:2] == [1, 0] and "REFUSED " + name in r[2] and why in r[2], r[2]


def test_no_hand_file_says_how_to_name_it(tmp_path):
    r = go(tmp_path, "const [env, ctx] = await badMorning(); ctx.sendHandAnswer(); return [sent(env), say(env)];")
    assert r[0] == 0 and "hand_ET_16-12-2026.txt" in r[1]


def test_only_the_newest_day_is_taken(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); env.addFile('hand_ET_15-12-2026.txt', T(ans(22, 1, 22, {edition_date: '2026-12-15'}))); env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer();
return [paper(env).status, sent(env), !!env.fileByName('gemini_summary_2026-12-15.json')];
""")
    assert r == ["READ", 1, False]


def test_a_small_slip_of_the_answer_costs_only_that_item(tmp_path):
    """AI Studio does not hold the answer to the schema, as the reader's own request does."""
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); const a = ans(11, 1, 11, {red_flags: [flag(3, 'Odd type', {type: 'cyberattack'}), {page: 4, company_text: 'Short item', type: 'other', summary: 'x'}, {page: 5}],
  company_news: [{page: 2, company_text: 'No category', summary: 'x', sentiment: 'GOOD'}]}); a.macro_figures[0].value_text = 7; delete a.macro_figures[1].summary;
a.views = [{page: 2, subject_text: 'x'}, 'text']; env.addFile(HET, T(a)); ctx.sendHandAnswer(); const c = facts(env, ET).chunk;
return {flags: c.red_flags.map(f => [f.company_text, f.type, f.other_text]), v: [c.macro_figures[0].value_text, c.macro_figures[1].summary], news: c.company_news, views: c.views.length, log: say(env)};
""")
    assert r["flags"] == [["Odd type", "other", "cyberattack"], ["Short item", "other", None]] and r["v"] == ["7", None]
    assert r["news"] == [] and r["views"] == 0 and "left out" in r["log"]


def test_a_flag_on_a_page_without_a_note_is_kept_but_the_page_stays_unread(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(); const a = ans(11, 1, 11, {red_flags: [flag(7, 'Kept')]}); a.page_notes = a.page_notes.filter(n => n.page !== 7);
env.addFile(HET, T(a)); ctx.sendHandAnswer(); const d = facts(env, ET); return [paper(env).status, d.unread_pages, d.chunk.red_flags.map(f => f.company_text)];
""")
    assert r == ["PARTIAL", [7], ["Kept"]]


def test_a_past_day_that_never_stopped_is_sent_as_stopped(tmp_path):
    r = go(tmp_path, r"""
const env = H.makeEnv({hhmm: '10:20', props: TOKEN, gemini: busy}); env.addPdf(ET, 1e6, {date: '2026-12-16', hhmm: '08:00'}); env.addPdf(BS, 2e6, {date: '2026-12-16', hhmm: '08:00'});
start(env); const ctx = H.load(GS, env); await tick(env, ctx);                             // the script died after one run
env.clock = {date: '2026-12-19', hhmm: '15:00', dow: '6'}; env.addFile(HET, T(ans(22, 1, 22))); ctx.sendHandAnswer();
const m = JSON.parse(env.fileByName('gemini_day_2026-12-16.json').content); return [m.state, m.unread_blocks.map(b => b.code), m.papers.map(p => p.status), sent(env)];
""")
    assert r == ["HARD_STOP", ["BS"], ["PENDING", "READ"], 1]


def test_a_drive_fault_while_saving_leaves_everything_as_it_was(tmp_path):
    r = go(tmp_path, r"""
const [env, ctx] = await badMorning(), id = paper(env).output_file_id, before = JSON.stringify(paper(env)); env.addFile(HET, T(ans(22, 1, 22)));
const real = ctx.DriveApp.getFileById; ctx.DriveApp.getFileById = (x) => { const f = real(x); if (x === id) f.setContent = () => { throw new Error('Drive down'); }; return f; };
ctx.sendHandAnswer(); return [before === JSON.stringify(paper(env)), sent(env), say(env), env.locks > 0];
""")
    assert r[:2] == [True, 0] and "NOT DONE" in r[2] and r[3]


def test_the_script_says_it_is_r8_and_needs_no_new_permission(tmp_path):
    from test_gemini_reader_script import GS
    r = go(tmp_path, "const env = H.makeEnv({}); H.load(GS, env).checkSetup(); return env.logs;")
    assert "script version: R12 2026-12-29" in r
    assert "sendHandAnswer" in GS.split("var SCRIPT_VERSION")[0]
    for service in ("DocumentApp", "GmailApp", "SpreadsheetApp", "Drive.Files"):
        assert service not in GS
