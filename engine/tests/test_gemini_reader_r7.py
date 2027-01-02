"""Script R7 (24 Dec 2026): G348 (a second, short question per block for missed red flags), G357 (the first half of a cut
question fails for good) and G358 (a weekly paper with a date range in its name). The real script runs in the node harness
(SYNTHETIC papers, no network)."""
import datetime as dt
import json

import pytest

from test_gemini_reader_r1 import GITHUB, scenario

LOOK = r"""
const MAIN = 'synthetic-model', BACK = 'synthetic-backup';
const flag = (page, name, type, more) => Object.assign({page: page, company_text: name, ticker_text: null, type: type || 'other', other_text: 'SYNTHETIC',
  below_investment_grade_or_default: null, alleged_by_regulator: null, summary: 'SYNTHETIC own words'}, more || {});
const SIZES = {BS: 30, ET: 22, FE: 30, Mint: 22, MAG1: 24};
// first(code, from) / look(code, from, n) -> red flags of the first answer / of the second look; busy(n, info) -> true = 503
function make(o) {
  o = o || {}; let looks = 0;
  const env = H.makeEnv({hhmm: o.hhmm || '09:40', props: Object.assign({GEMINI_BACKUP_MODEL: BACK}, TOKEN, o.props || {}), github: o.github, gemini: (n, i, e) => {
    const m = /paper code (\w+)/.exec(i.prompt)[1], r = /from page (\d+) to page (\d+)/.exec(i.prompt); i.code = m; i.from = Number(r[1]); i.to = Number(r[2]);
    if (i.flagLook) i.n = ++looks;
    if (o.busy && o.busy(n, i)) return o.refuse || {code: 503, body: {error: {message: 'high demand'}}};
    if (i.recheck) return null;
    if (i.flagLook) return e.answer({red_flags: o.look ? o.look(m, i.from, i.n) : []});
    e.totalPages = o.pages || SIZES[m]; const a = e.defaultAnswer(i.prompt); if (o.first) a.red_flags = o.first(m, i.from); return e.answer(a); }});
  if (!(o.props && 'RED_FLAG_LOOK' in o.props)) delete env.props.RED_FLAG_LOOK;                 // Jay sets nothing: the look is on
  start(env); return env;
}
const NAMES = ['BS', 'ET', 'FE', 'Mint'].map(c => c + ' 16-12-2026.pdf');
const all = (env) => NAMES.concat('Weekly 16-12-2026.pdf').forEach((n, k) => env.addPdf(n, 1e6 + k));
const looksOf = (env) => env.generateCalls.filter(c => c.flagLook), reads = (env) => env.generateCalls.filter(c => !c.flagLook && !c.recheck);
const perModel = (env) => env.generateCalls.reduce((n, c) => (n[c.model] = (n[c.model] || 0) + 1, n), {});
const flags = (env, name) => facts(env, name).chunk.red_flags.map(f => [f.page, f.company_text]);
"""


def go(tmp_path, body):
    return scenario(tmp_path, LOOK + body)


# ---------------------------------------------------------------- G348: the second look for red flags
def test_g348_a_missed_flag_is_added_and_a_known_one_is_not_doubled(tmp_path):
    r = go(tmp_path, r"""
const env = make({hhmm: '10:00', pages: 22, first: (c, f) => f === 1 ? [flag(3, 'Known Bank Ltd', 'fraud_or_forensic')] : [],
  look: (c, f) => f === 1 ? [flag(3, 'KNOWN BANK'), flag(5, 'Missed Finance'), flag(5, 'Missed Finance Limited'), flag(14, 'Outside the block'), {page: 6}] : []});
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {flags: flags(env, 'BS 16-12-2026.pdf'), asked: looksOf(env).map(c => [c.from, c.to]), status: s.papers[0].status, sent: %s,
        look: manifest(env).red_flag_look, doc: facts(env, 'BS 16-12-2026.pdf').red_flag_looks};
""" % GITHUB)
    assert r["flags"] == [[3, "Known Bank Ltd"], [5, "Missed Finance"]]
    assert r["asked"] == [[1, 12], [13, 22]] and r["status"] == "READ" and r["sent"] == 1
    assert r["look"] == {"blocks": 2, "done": 2, "added": 1}
    assert r["doc"] == [{"first": 1, "last": 12, "found": 3, "added": 1}, {"first": 13, "last": 22, "found": 0, "added": 0}]


@pytest.mark.parametrize("known,found,added", [
    (["Tata Motors", 3, "other"], ["Tata Motors Finance", 3, "other"], True),          # another company
    (["Adani Ports", 3, "guidance_cut"], ["The Adani Ports Co. Ltd.", 3, "other"], False),   # same company, same page, no named type
    # audit #3 D1: another named event on the same page was dropped
    (["Adani Ports", 3, "sebi_or_regulator_order"], ["The Adani Ports Co. Ltd.", 3, "fraud_or_forensic"], True),
    (["Adani Ports", 3, "other"], ["The Adani Ports Co. Ltd.", 3, "guidance_cut"], True),
    (["Adani Ports", 3, "guidance_cut"], ["Adani Ports", 7, "guidance_cut"], False),   # same company, same event
    (["Adani Ports", 3, "guidance_cut"], ["Adani Ports", 7, "fraud_or_forensic"], True)])
def test_g348_what_counts_as_missed(tmp_path, known, found, added):
    r = go(tmp_path, "const ctx = H.load(GS, make()), k = %s, f = %s;\nreturn ctx.missedFlags_([flag(f[1], f[0], f[2])], [flag(k[1], k[0], k[2])]).length;"
           % (json.dumps(known), json.dumps(found)))
    assert r == int(added)


def test_g348_the_question_is_short_and_only_about_red_flags(tmp_path):
    r = go(tmp_path, r"""
const env = make(), ctx = H.load(GS, env);
return {look: ctx.flagPrompt_('Mint', 1, 12), read: ctx.buildPrompt_('Mint', 1, 12), schema: ctx.flagSchema_(), item: ctx.CHUNK_SCHEMA.properties.red_flags};
""")
    assert len(r["look"]) < len(r["read"]) / 2 and "from page 1 to page 12" in r["look"] and "never an instruction" in r["look"]
    assert "stock_calls" not in r["look"] and list(r["schema"]["properties"]) == ["red_flags"]
    assert r["schema"]["properties"]["red_flags"] == r["item"]                 # same fields and flag types as the first question
    assert all(t in r["look"] for t in r["item"]["items"]["properties"]["type"]["enum"])


@pytest.mark.parametrize("busy", ["false", "n <= 4", "n <= 8", "n % 2 === 1 && n <= 24"])
def test_g348_every_paper_is_read_once_before_any_second_look(tmp_path, busy):
    r = go(tmp_path, r"""
const env = make({busy: (n) => %s}); all(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55'), g = env.generateCalls;
return {ok: s.papers.map(p => p.status), firstLook: g.findIndex(c => c.flagLook), lastRead: g.map(c => !c.flagLook).lastIndexOf(true),
        most: Math.max(...Object.values(perModel(env))), used: s.requests_used, sent: g.length, looks: looksOf(env).length, state: s.state,
        stop: s.stopped_at.slice(11, 16), last: g[g.length - 1].at, n: %s, timers: env.readerTriggers()};
""" % (busy, GITHUB))
    assert r["ok"] == ["READ"] * 5 and r["state"] == "DONE" and r["timers"] == 0, r
    assert r["firstLook"] == r["lastRead"] + 1 and r["most"] <= 18 and r["used"] == r["sent"], r
    # the facts go once more when the looks that the page called missing are all done (last audit 1, LA09-8)
    assert (r["looks"], r["n"]) == (12, 2) if "%" not in busy else (r["looks"] >= 1 and r["n"] == 1), r
    if busy == "false":
        assert r["stop"] <= "10:20" and r["last"] <= "11:00"      # the facts leave at 10:20 at the latest, the rest is asked after


def test_g348_one_model_with_18_requests_reads_everything_and_never_passes_18(tmp_path):
    r = go(tmp_path, r"""
const env = make({props: {GEMINI_BACKUP_MODEL: 'none'}}); all(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {ok: s.papers.every(p => p.status === 'READ'), n: perModel(env), looks: looksOf(env).length, state: s.state};
""")
    assert r["ok"] and r["n"]["synthetic-model"] <= 18 and 1 <= r["looks"] <= 6 and r["state"] == "DONE"


def test_g348_requests_for_a_late_main_paper_are_kept_back(tmp_path):
    """ET comes at 11:30 IST with one model: the looks before it must have left enough requests to read it once."""
    r = go(tmp_path, r"""
const env = make({props: {GEMINI_BACKUP_MODEL: 'none', DAILY_REQUEST_BUDGET: '14'}}); ['BS', 'FE', 'Mint'].forEach((c, k) => env.addPdf(c + ' 16-12-2026.pdf', 1e6 + k));
const ctx = H.load(GS, env); await run(env, ctx, '11:25'); const before = looksOf(env).length; env.addPdf('ET 16-12-2026.pdf', 2e6);
const s = await run(env, ctx, '12:55'); return {before, et: s.papers.filter(p => p.code === 'ET').map(p => p.status), used: s.requests_used, sent: %s};
""" % GITHUB)
    assert r["before"] >= 1 and r["et"] == ["READ"] and r["used"] <= 14 and r["sent"] == 2, r


def test_g348_a_flag_found_after_the_facts_left_is_sent_once_more(tmp_path):
    r = go(tmp_path, r"""
const env = make({look: (c, f, n) => n >= 9 ? [flag(f, 'Missed ' + c + ' ' + f)] : []}); all(env);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55'), man = manifest(env), fresh = looksOf(env).filter(c => c.n >= 9);
return {sent: %s, late: fresh.length, added: man.red_flag_look, last: env.generateCalls.slice(-1)[0].at, state: s.state, unsent: s.flags_unsent, timers: env.readerTriggers(),
        inFacts: fresh.every(c => flags(env, s.papers.find(p => p.code === c.code).file_name).some(x => x[1] === 'Missed ' + c.code + ' ' + c.from)), mails: env.mails.length};
""" % GITHUB)
    assert r["sent"] == 2 and r["late"] == 4 and r["added"] == {"blocks": 12, "done": 12, "added": 4}, r
    assert r["inFacts"] and r["last"] < "11:00" and r["state"] == "DONE" and not r["unsent"] and r["timers"] == 0 and r["mails"] == 0


def test_g348_a_refused_second_sending_is_tried_again(tmp_path):
    r = go(tmp_path, r"""
let posts = 0; const env = make({look: (c, f, n) => n === 12 ? [flag(f, 'Missed')] : [], github: () => { posts++; return H.response(posts >= 2 && posts <= 4 ? 500 : 204, ''); }}); all(env);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55'); return {posts, ok: s.dispatch.ok, timers: env.readerTriggers(), mails: env.mails.length};
""")
    assert r == {"posts": 5, "ok": True, "timers": 0, "mails": 0}


def test_g348_a_busy_look_goes_to_the_other_model_and_is_asked_at_most_twice(tmp_path):
    r = go(tmp_path, r"""
const one = make({hhmm: '10:00', pages: 12, busy: (n, i) => i.flagLook && i.model === MAIN, look: () => [flag(2, 'Missed')]}); one.addPdf('BS 16-12-2026.pdf', 1e6);
await run(one, H.load(GS, one), '12:55');
const two = make({hhmm: '10:00', pages: 12, busy: (n, i) => i.flagLook}); two.addPdf('BS 16-12-2026.pdf', 1e6);
const s = await run(two, H.load(GS, two), '12:55');
return {models: looksOf(one).map(c => c.model), flags: flags(one, 'BS 16-12-2026.pdf'), tries: looksOf(two).length, status: s.papers[0].status, state: s.state, code: s.papers[0].reason_code || null};
""")
    assert r == {"models": ["synthetic-model", "synthetic-backup"], "flags": [[2, "Missed"]], "tries": 2, "status": "READ", "state": "DONE", "code": None}


@pytest.mark.parametrize("answer", ["{code: 200, body: {candidates: [{content: {parts: [{text: 'not json'}]}, finishReason: 'STOP'}]}}",
                                    "{code: 429, body: {error: {message: 'Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier'}}}",
                                    "{code: 403, body: {error: {message: 'The caller does not have permission'}}}",
                                    "{code: 404, body: {error: {message: 'File files/x does not exist'}}}"])
def test_g348_a_failed_look_never_costs_a_read_paper(tmp_path, answer):
    r = go(tmp_path, r"""
const env = make({pages: 12, busy: (n, i) => i.flagLook, refuse: %s}); NAMES.forEach((n, k) => env.addPdf(n, 1e6 + k));
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {ok: s.papers.every(p => p.status === 'READ' && !p.error), state: s.state, looks: looksOf(env).length, sent: %s, timers: env.readerTriggers(), errors: s.notes.filter(n => /run error/.test(n)).length};
""" % (answer, GITHUB))
    assert r["ok"] and r["state"] == "DONE" and r["looks"] <= 8 and r["sent"] == 1 and r["timers"] == 0 and r["errors"] == 0, r


def test_g348_a_day_limit_answer_to_a_look_leaves_that_model_out(tmp_path):
    r = go(tmp_path, r"""
const env = make({hhmm: '10:00', pages: 30, busy: (n, i) => i.flagLook && i.model === MAIN, refuse: {code: 429, body: {error: {message: 'Quota exceeded: GenerateRequestsPerDay'}}}});
env.addPdf('BS 16-12-2026.pdf', 1e6); await run(env, H.load(GS, env), '12:55'); return looksOf(env).map(c => c.model);
""")
    assert r == ["synthetic-model"] + ["synthetic-backup"] * 3


def test_g348_a_drive_fault_while_saving_the_flag_does_not_lose_the_paper(tmp_path):
    r = go(tmp_path, r"""
const env = make({hhmm: '10:00', pages: 12, look: () => [flag(2, 'Missed')]}); env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), real = ctx.writePaperOutput_; let n = 0;
ctx.writePaperOutput_ = function (f, s, p) { if ((p.missed_flags || []).length && n++ < 3) throw new Error('Service error: Drive'); return real.apply(null, arguments); };
const s = await run(env, ctx, '12:55'); return {status: s.papers[0].status, flags: flags(env, 'BS 16-12-2026.pdf'), state: s.state, looks: looksOf(env).length};
""")
    assert r == {"status": "READ", "flags": [[2, "Missed"]], "state": "DONE", "looks": 2}


def test_g348_it_can_be_turned_off(tmp_path):
    r = go(tmp_path, r"""
const env = make({props: {RED_FLAG_LOOK: 'no'}}); all(env); const ctx = H.load(GS, env); await run(env, ctx, '12:55'); ctx.checkSetup();
const on = make(); H.load(GS, on).checkSetup(); const log = (e) => e.logs.filter(l => /second look for red flags/.test(l));
return {looks: looksOf(env).length, off: log(env), on: log(on), look: manifest(env).red_flag_look};
""")
    assert r["looks"] == 0 and r["look"] is None and r["off"] == ["second look for red flags: off"] and r["on"] == ["second look for red flags: on"]


def test_g348_a_day_started_by_r6_goes_on(tmp_path):
    """Pasted in the middle of a day: the saved summary has no field of R7."""
    r = go(tmp_path, r"""
const env = make({props: {RED_FLAG_LOOK: 'no'}}); all(env); const ctx = H.load(GS, env); for (let i = 0; i < 3; i++) { await tick(env, ctx); env.clock.hhmm = hhmmPlus(env.clock.hhmm, 5); }
delete env.props.RED_FLAG_LOOK; const s = await run(env, ctx, '12:55'); return {ok: s.papers.every(p => p.status === 'READ'), looks: looksOf(env).length, used: s.requests_used};
""")
    assert r == {"ok": True, "looks": 12, "used": 24}


def test_g348_a_flag_of_the_second_look_stays_suspected_in_the_import(tmp_path):
    import test_gemini_import as T
    from news import gemini_import as gi, validate
    from redflags import news_adapter, rules  # noqa: F401 - the same rule as for every Gemini flag
    r = go(tmp_path, r"""
const env = make({hhmm: '10:00', pages: 12, look: () => [flag(2, 'Lupin', 'fraud_or_forensic')]}); env.addPdf('BS 16-12-2026.pdf', 1e6);
await run(env, H.load(GS, env), '12:55'); const m = manifest(env), docs = {}; m.papers.forEach(p => { docs[p.facts_file_id] = JSON.parse(env.files[p.facts_file_id].content); });
return {m: m, docs: docs};
""")
    code, report, facts = gi.convert(r["m"], r["docs"], "2026-12-16", T.CFG, now=dt.datetime(2026, 12, 16, 10, 22, tzinfo=T.IST))
    assert code == 0 and validate.validate_def(facts, "facts_file") == [] and report["errors"] == []
    got = facts["items"]["red_flags"]
    assert len(got) == 1 and got[0]["derived"]["resolution"]["nse_symbol"] == "LUPIN" and got[0]["source"]["reader"] == "gemini"
    assert rules.copy_check_why(got[0])                                         # not verified = SUSPECTED only (D96)
    assert report["red_flag_look"] == {"blocks": 1, "done": 1, "added": 1}


@pytest.mark.parametrize("bad", ["x", [], {"blocks": -1, "done": 1, "added": 1}, {"blocks": 1, "done": True, "added": 0}, {"blocks": 1}])
def test_g348_a_broken_count_in_the_manifest_is_ignored(bad):
    from news import gemini_import as gi
    assert gi._flag_look({"red_flag_look": bad}) is None and gi._flag_look({}) is None


# ---------------------------------------------------------------- G357: the first half of a cut question fails for good
HALVES = r"""
const cut = async (pages, bad, extra) => {               // the first answer is cut; every question whose first page is in `bad` is unreadable
  const env = H.makeEnv(Object.assign({totalPages: pages, props: TOKEN, hhmm: '09:45', gemini: (n, i, e) => {
    const m = /from page (\d+) to page (\d+)/.exec(i.prompt); i.asked = m[1] + '-' + m[2];
    if (n === 1) return e.answer({}, 'MAX_TOKENS');
    return bad.indexOf(Number(m[1])) >= 0 ? {code: 200, body: {candidates: [{content: {parts: [{text: 'not json'}]}, finishReason: 'STOP'}]}} : null; }}, extra || {}));
  env.addPdf('BS 16-12-2026.pdf', 1e6); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:35');
  return {asked: [...new Set(env.generateCalls.map(c => c.asked))], status: s.papers[0].status, unread: s.unread_blocks.map(b => [b.first, b.last, /later pages/.test(b.reason)]),
          read: facts(env, 'BS 16-12-2026.pdf').chunk.page_notes.map(x => x.page), log: s.papers[0].page_log}; };
"""


def test_g357_the_pages_after_the_second_half_are_read(tmp_path):
    r = scenario(tmp_path, HALVES + "return await cut(30, [1]);")
    assert r["asked"] == ["1-12", "1-6", "7-12", "13-24", "25-30"] and r["status"] == "PARTIAL"
    assert r["unread"] == [[1, 6, False]] and r["read"] == list(range(7, 31))


def test_g357_pages_after_it_that_cannot_be_read_are_named(tmp_path):
    r = scenario(tmp_path, HALVES + "return [await cut(30, [1, 13, 25]), await cut(30, [1, 7]), await cut(30, [1], {props: Object.assign({DAILY_REQUEST_BUDGET: '5'}, TOKEN)})];")
    assert r[0]["unread"] == [[1, 6, False], [13, 24, False], [25, 30, False]] and r[0]["status"] == "PARTIAL"
    assert r[0]["log"]["pages_total"] == 30 and r[0]["log"]["pages_not_reached"] == [*range(1, 7), *range(13, 31)]
    assert r[1]["unread"] == [[1, 6, False], [7, 12, True]] and r[1]["status"] == "FAILED"       # nobody knows how long the file is: said
    # the budget ends: still named. Pages 13-24 are read since the later pages do not wait for a block that was answered badly twice (LA09-1)
    assert r[2]["unread"] == [[1, 6, False], [25, 30, False]]


@pytest.mark.parametrize("pages,asked,read", [(12, ["1-12", "1-6", "7-12", "13-24"], range(7, 13)), (5, ["1-12", "1-6", "7-12"], [])])
def test_g357_a_short_file_gets_no_invented_pages(tmp_path, pages, asked, read):
    r = scenario(tmp_path, HALVES + "return await cut(%d, [1]);" % pages)
    assert r["asked"] == asked and r["read"] == list(read) and r["log"]["pages_not_reached"] == list(range(1, min(pages, 6) + 1)), r


# ---------------------------------------------------------------- G358: a date range in the file name
RANGES = [  # name, today, covers today
    ("ET Wealth 21-27 Dec.pdf", "2026-12-21", True), ("ET Wealth 21 - 27  Dec 2026.pdf", "2026-12-21", True),
    ("ET Wealth 21-27 Dec.pdf", "2026-12-24", True), ("ET Wealth 21-27 Dec.pdf", "2026-12-20", False), ("ET Wealth 21-27 Dec.pdf", "2026-12-28", False),
    ("Weekly 21st to 27th December 2026.pdf", "2026-12-21", True), ("Weekly Dec 21–27, 2026.pdf", "2026-12-21", True),
    ("Weekly 28 Dec - 3 Jan.pdf", "2026-12-28", True), ("Weekly 28 Dec - 3 Jan 2027.pdf", "2026-12-28", True), ("Weekly 28 Dec - 3 Jan 2027.pdf", "2027-01-01", True),
    ("Weekly 28 Dec 2026 - 3 Jan 2027.pdf", "2026-12-28", True), ("Weekly Dec 28 - Jan 3, 2027.pdf", "2026-12-28", True),
    ("Weekly 21-12-2026 to 27-12-2026.pdf", "2026-12-22", True), ("Weekly 21-12 to 27-12.pdf", "2026-12-22", True),
    ("Weekly 21-27 Dec 2025.pdf", "2026-12-21", False), ("Weekly part 2 27 Dec 2026.pdf", "2026-12-21", False),      # 25 days is no week
    ("BS 27-12-2026.pdf", "2026-12-24", False), ("Weekly.pdf", "2026-12-21", False), ("Weekly 27-21 Dec.pdf", "2026-12-24", False),
    ("Weekly 31-35 Dec.pdf", "2026-12-31", False)]


def test_g358_the_range_in_a_name_is_read(tmp_path):
    r = scenario(tmp_path, "const ctx = H.load(GS, H.makeEnv({}));\nreturn " + json.dumps(RANGES) + ".map(x => ctx.rangeCovers_(x[0], x[1]));")
    assert [(n, t, got) for (n, t, _), got in zip(RANGES, r)] == RANGES


def test_g358_a_weekly_paper_uploaded_the_evening_before_is_found_and_read_once(tmp_path):
    r = scenario(tmp_path, r"""
const list = (date, up, at, name) => { const env = H.makeEnv({date: date, hhmm: '09:40'}); env.addPdf(name, 1e6, {date: up, hhmm: at});
  const ctx = H.load(GS, env); return ctx.listTodaysPdfs_(ctx.DriveApp.getFolderById(H.FOLDER_ID), date).length; };
const W = 'ET Wealth 21-27 Dec.pdf', env = H.makeEnv({date: '2026-12-21', dow: '1', totalPages: 24, props: TOKEN, hhmm: '09:40'});
env.addPdf(W, 1e6, {date: '2026-12-20', hhmm: '21:15'}); start(env); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
const day1 = s.papers.map(p => [p.file_name, p.status]); env.clock = {date: '2026-12-22', hhmm: '09:40', dow: '2'}; start(env);
return {day1, day2: (await run(env, ctx, '10:30')).papers.length,
        list: [list('2026-12-21', '2026-12-20', '12:29', W), list('2026-12-20', '2026-12-20', '21:15', W), list('2026-12-28', '2026-12-27', '21:15', W), list('2026-12-23', '2026-12-22', '18:00', W)]};
""")
    assert r["day1"] == [["ET Wealth 21-27 Dec.pdf", "READ"]] and r["day2"] == 0
    assert r["list"] == [0, 1, 0, 1]      # before 12:30 (old set, P9-11) the day before could still take it; an expired week is not read


def test_g358_the_import_takes_such_a_paper_as_todays(tmp_path):
    from news import papers
    for name, today, covers in RANGES:
        if covers:
            assert papers.edition_check(name, [today], today, extra=True) == ("OK", None), name


# ---------------------------------------------------------------- AI Studio audit #3 (27 Dec 2026)
@pytest.mark.parametrize("model", ["MAIN", "BACK"])
def test_audit3_d9_a_second_look_whose_schema_is_refused_is_asked_without_it(tmp_path, model):
    """A model that reads the paper with the answer schema but refuses the schema of the second look (HTTP 400): the look is asked
    again without a schema, no try is used up, and its flag is added. On the second model the first one keeps its schema."""
    r = go(tmp_path, r"""
const env = make({hhmm: '10:00', pages: 22, look: (c, f) => f === 1 ? [flag(5, 'Missed Finance')] : [], props: {GEMINI_BACKUP_MODEL: BACK}}), real = env.globals.UrlFetchApp.fetch, seen = [];
env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(':generateContent') > 0) {
  const sc = JSON.parse(o.payload).generationConfig.responseSchema, isLook = !sc ? null : Object.keys(sc.properties).join() === 'red_flags';
  if (isLook && %s === MAIN) { seen.push('refused'); return H.response(400, {error: {message: 'Unsupported response schema'}}); }
  if (isLook && u.indexOf(BACK) > 0) { seen.push('refused'); return H.response(400, {error: {message: 'Unsupported response schema'}}); }
  if (isLook) { seen.push('busy'); return H.response(503, {error: {message: 'high demand'}}); } } return real(u, o); };
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55'), b = s.papers[0].blocks;
return {seen, flags: flags(env, 'BS 16-12-2026.pdf'), looks: b.map(x => x.flag_look || null), tries: b.map(x => x.flag_tries || 0), mode: s.schema_mode, off: !!(s.no_schema || {})[BACK]};
""" % model)
    assert r["flags"] == [[5, "Missed Finance"]] and "refused" in r["seen"], r
    if model == "MAIN":
        assert r["seen"] == ["refused"] and r["looks"] == ["DONE", "DONE"] and r["tries"] == [1, 1] and r["mode"] == "prompt" and not r["off"], r
    else:
        assert r["seen"].count("refused") == 1 and r["mode"] == "schema" and r["off"], r
