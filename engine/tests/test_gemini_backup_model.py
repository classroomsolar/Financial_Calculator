"""D171 (Jay, 23 Dec 2026): when the reader's Gemini model is busy, the next request goes to a second free model. The real
script runs in the node harness (SYNTHETIC papers, no network)."""
import json

import pytest

from test_gemini_reader_r1 import scenario

SETUP = r"""
const BUSY = {code: 503, body: {error: {message: 'This model is currently experiencing high demand. Please try again later.'}}};
const MAIN = 'synthetic-model', BACK = 'synthetic-backup';
function make(gemini, extra) {
  const env = H.makeEnv(Object.assign({props: Object.assign({GEMINI_BACKUP_MODEL: BACK}, TOKEN), hhmm: '09:45', totalPages: 24, gemini: gemini}, extra || {}));
  start(env); return env;
}
const models = (env) => env.generateCalls.map(c => c.model);
"""


def go(tmp_path, body):
    return scenario(tmp_path, SETUP + body)


def test_a_busy_model_is_followed_by_the_backup_in_the_same_run_which_then_reads_on(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i) => i.model === MAIN ? BUSY : null); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env); await tick(env, ctx);
const first = models(env).slice(), s = await run(env, ctx, '12:55'), b = s.papers[0].blocks;
return {first, all: models(env), status: s.papers[0].status, attempts: b.map(x => x.attempts), by: b.map(x => x.model), used: s.requests_used,
        facts: facts(env, 'BS 16-12-2026.pdf').blocks.map(x => x.model), man: manifest(env)};
""")
    assert r["first"] == ["synthetic-model", "synthetic-backup"]
    assert r["all"] == ["synthetic-model", "synthetic-backup", "synthetic-backup"]          # it stays with the one that answers
    assert r["status"] == "READ" and r["attempts"] == [1, 1] and r["used"] == 3
    assert r["by"] == r["facts"] == ["synthetic-backup"] * 2                                 # who read which pages is kept
    assert r["man"]["model"] == "synthetic-model" and r["man"]["backup_model"] == "synthetic-backup"
    assert r["man"]["blocks_by_model"] == {"synthetic-backup": 2}


def test_a_busy_backup_hands_back_to_the_first_model(tmp_path):
    r = go(tmp_path, r"""
const env = make((n) => n <= 2 ? BUSY : null); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {all: models(env), status: s.papers[0].status};
""")
    assert r == {"all": ["synthetic-model", "synthetic-backup", "synthetic-model", "synthetic-model"], "status": "READ"}


def test_both_busy_all_morning_stays_inside_the_budget(tmp_path):
    r = go(tmp_path, r"""
const env = make(() => BUSY); ['BS', 'ET', 'FE', 'Mint'].forEach((c, k) => env.addPdf(c + ' 16-12-2026.pdf', 1e6 + k));
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {used: s.requests_used, budget: s.budget, state: s.state, codes: s.papers.map(p => p.reason_code), both: new Set(models(env)).size};
""")
    assert r["used"] < r["budget"] and r["state"] == "HARD_STOP" and r["codes"] == ["GEMINI_BUSY"] * 4 and r["both"] == 2


def test_a_timeout_does_not_start_a_second_long_request_in_the_same_run(tmp_path):
    r = go(tmp_path, r"""
const env = make(null), real = env.globals.UrlFetchApp.fetch; let n = 0;
env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(':generateContent') > 0 && ++n === 1) {
  env.generateCalls.push({model: MAIN}); throw new Error('Timeout: ' + u); } return real(u, o); };
env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env); await tick(env, ctx); const first = models(env).length;
const s = await run(env, ctx, '12:55'); return {first, second: models(env)[1], status: s.papers[0].status};
""")
    assert r == {"first": 1, "second": "synthetic-backup", "status": "READ"}


@pytest.mark.parametrize("code,msg", [
    (404, "models/synthetic-backup is not found"), (400, "Thinking level is not supported for this model"),
    (400, "Unsupported response schema"), (403, "The caller does not have permission to use this model"),
    (429, "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier")])
def test_a_refused_backup_is_left_out_for_the_day_and_costs_the_paper_nothing(tmp_path, code, msg):
    r = go(tmp_path, r"""
const env = make((n, i) => i.model === BACK ? {code: %d, body: {error: {message: '%s'}}} : (n === 1 ? BUSY : null));
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {all: models(env), status: s.papers[0].status, state: s.state, attempts: s.papers[0].blocks.map(b => b.attempts), mode: s.schema_mode,
        note: s.notes.some(n => /backup model .* refused/.test(n))};
""" % (code, msg))
    assert r["all"] == ["synthetic-model", "synthetic-backup", "synthetic-model", "synthetic-model"]
    assert r["status"] == "READ" and r["state"] == "DONE" and r["attempts"] == [1, 1] and r["mode"] == "schema" and r["note"]


def test_an_unreadable_answer_of_the_backup_goes_back_to_the_first_model(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i, e) => i.model === BACK ? {code: 200, body: {candidates: [{content: {parts: [{text: 'not json'}]}, finishReason: 'STOP'}]}} : (n === 1 ? BUSY : null));
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {all: models(env), status: s.papers[0].status};
""")
    assert r == {"all": ["synthetic-model", "synthetic-backup", "synthetic-model", "synthetic-model"], "status": "READ"}


@pytest.mark.parametrize("prop,want", [(None, "gemini-4-hydrogen"), ("", "gemini-4-hydrogen"), ("none", ""), ("NONE", ""),
                                       ("models/other", "other"), ("synthetic-model", "")])
def test_the_backup_needs_no_new_setting(tmp_path, prop, want):
    r = go(tmp_path, r"""
const env = make(null), p = %s; if (p === null) delete env.props.GEMINI_BACKUP_MODEL; else env.props.GEMINI_BACKUP_MODEL = p;
const ctx = H.load(GS, env); ctx.checkSetup();
return {backup: ctx.config_().backup, log: env.logs.filter(l => /backup model/i.test(l))};
""" % ("null" if prop is None else "'%s'" % prop))
    assert r["backup"] == want and len(r["log"]) == 1 and (want or "off") in r["log"][0]


def test_the_second_look_uses_the_model_that_answers(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i, e) => { if (i.model === MAIN) return BUSY; if (i.recheck) return null; const a = e.defaultAnswer(i.prompt);
  if (/from page 1 /.test(i.prompt)) a.stock_calls = [{page: 1, company_text: 'Lupin', ticker_text: null, action_text: 'Buy', action: 'BUY', entry_text: 'CMP: 2,285',
    target_text: '2,540', stop_loss_text: '2,180', horizon_text: null, expert_name: null, firm: null, call_type: 'technical', summary: null}];
  return e.answer(a); });
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env); await run(env, ctx, '12:55');
return env.generateCalls.filter(c => c.recheck).map(c => c.model);
""")
    assert r == ["synthetic-backup"]


def test_the_script_says_it_is_a_new_version(tmp_path):
    assert go(tmp_path, r"""const env = make(null), ctx = H.load(GS, env); ctx.checkSetup();
return env.logs.some(l => l === 'script version: R9 2026-12-25');""") is True


# ---------------------------------------------------------------- G350: the budget counts per model (Google's daily limit is per model)
QUOTA = "{code: 429, body: {error: {message: 'Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier'}}}"
FULL_DAY = r"""
const PAGES = {'BS 16-12-2026.pdf': 30, 'ET 16-12-2026.pdf': 22, 'FE 16-12-2026.pdf': 30, 'Mint 16-12-2026.pdf': 22, 'ET Wealth 16-12-2026.pdf': 24};
const counts = (env) => models(env).reduce((n, m) => (n[m] = (n[m] || 0) + 1, n), {});
"""


def test_each_model_has_its_own_budget(tmp_path):
    """One shared budget of 18 ended the day although the second model still had free requests."""
    r = go(tmp_path, FULL_DAY + r"""
const env = make(null, {totalPages: 60, props: {GEMINI_BACKUP_MODEL: BACK, DAILY_REQUEST_BUDGET: '3'}}); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {n: counts(env), used: s.requests_used, by: s.used_by, budget: s.budget, state: s.state, status: s.papers[0].status};
""")
    assert r == {"n": {"synthetic-model": 3, "synthetic-backup": 2}, "used": 5, "by": {"synthetic-model": 3, "synthetic-backup": 2},
                 "budget": 6, "state": "DONE", "status": "READ"}


def test_no_model_is_ever_asked_more_often_than_its_own_budget(tmp_path):
    r = go(tmp_path, FULL_DAY + r"""
const env = make(null, {totalPages: 600}); env.addPdf('BS 16-12-2026.pdf', 1e6); delete env.props.DAILY_REQUEST_BUDGET;
const ctx = H.load(GS, env), s = await run(env, ctx, '12:29');
return {n: counts(env), used: s.requests_used, budget: s.budget, state: s.state};
""")
    assert r == {"n": {"synthetic-model": 18, "synthetic-backup": 18}, "used": 36, "budget": 36, "state": "BUDGET_USED"}


@pytest.mark.parametrize("busy", ["i.model === MAIN && n <= 24", "n % 2 === 1 && n <= 24"], ids=["first-model-busy", "in-turns"])
def test_a_full_monday_with_12_busy_answers_is_still_read(tmp_path, busy):
    """12 blocks (21 Dec 2026) + 12 busy answers (20 Dec 2026) = 24 requests: over one budget of 18, inside two."""
    r = go(tmp_path, FULL_DAY + r"""
let seen = 0;
const env = make((n, i, e) => { if ((%s) && seen < 12) { seen++; return BUSY; } return null; }, {totalPages: 24});
Object.keys(PAGES).forEach((f, k) => env.addPdf(f, 1e6 + k));
const ctx = H.load(GS, env), s = await run(env, ctx, '12:29'), n = counts(env);
return {main: s.papers.filter(p => p.rank === 0).map(p => p.status), busy: seen, most: Math.max(...Object.values(n)), state: s.state};
""" % busy)
    assert r["main"] == ["READ"] * 4 and r["most"] <= 18 and r["state"] == "DONE"


def test_the_first_models_own_daily_limit_hands_over_to_the_backup(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i) => i.model === MAIN && n > 1 ? %s : null, {totalPages: 36}); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {all: models(env), status: s.papers[0].status, state: s.state, attempts: s.papers[0].blocks.map(b => b.attempts), note: s.notes.some(n => /daily limit/.test(n))};
""" % QUOTA)
    assert r == {"all": ["synthetic-model", "synthetic-model", "synthetic-backup", "synthetic-backup"], "status": "READ", "state": "DONE",
                 "attempts": [1, 1, 1], "note": True}


def test_both_daily_limits_reached_stops_the_day(tmp_path):
    r = go(tmp_path, r"""
const env = make(() => (%s)); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {all: models(env), state: s.state};
""" % QUOTA)
    assert r == {"all": ["synthetic-model", "synthetic-backup"], "state": "BUDGET_USED"}


def test_no_second_model_keeps_one_budget(tmp_path):
    r = go(tmp_path, FULL_DAY + r"""
const env = make(null, {totalPages: 600, props: {GEMINI_BACKUP_MODEL: 'none'}}); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env), s = await run(env, ctx, '12:29'); return {n: counts(env), budget: s.budget, state: s.state};
""")
    assert r == {"n": {"synthetic-model": 18}, "budget": 18, "state": "BUDGET_USED"}


def test_a_day_started_by_the_old_script_keeps_its_count(tmp_path):
    """A paste in the middle of a day: the requests already sent are counted for the first model, none is forgotten."""
    r = go(tmp_path, FULL_DAY + r"""
const env = make(null, {totalPages: 600}); env.addPdf('BS 16-12-2026.pdf', 1e6);
const ctx = H.load(GS, env); await tick(env, ctx);
const f = env.fileByName('gemini_summary_2026-12-16.json'), s0 = JSON.parse(f.content); delete s0.used_by; s0.requests_used = 10; f.content = JSON.stringify(s0);
const s = await run(env, ctx, '12:29'); return {used: s.requests_used, by: s.used_by};
""")
    assert r == {"used": 36, "by": {"synthetic-model": 18, "synthetic-backup": 18}}


def test_a_busy_model_is_not_asked_twice_in_one_run_when_the_other_has_nothing_left(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i) => i.model === BACK ? BUSY : null, {totalPages: 24, props: {GEMINI_BACKUP_MODEL: BACK, DAILY_REQUEST_BUDGET: '1'}});
env.addPdf('BS 16-12-2026.pdf', 1e6); env.addPdf('ET 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env); await tick(env, ctx); await tick(env, ctx);
return {all: models(env), state: env.summary().state};
""")
    assert r == {"all": ["synthetic-model", "synthetic-backup"], "state": "BUDGET_USED"}


# ---------------------------------------------------------------- AI Studio audit #2 (25 Dec 2026)
def test_audit2_f11_a_backup_that_refuses_the_schema_is_asked_without_it(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i) => i.model === MAIN ? BUSY : null), real = env.globals.UrlFetchApp.fetch, seen = [];
env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(':generateContent') > 0) {
  const b = u.indexOf(BACK) > 0, schema = /responseSchema/.test(o.payload); seen.push([b ? 'backup' : 'main', schema]);
  if (b && schema) return H.response(400, {error: {message: 'Unsupported response schema'}}); } return real(u, o); };
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {seen, status: s.papers[0].status, attempts: s.papers[0].blocks.map(b => b.attempts), off: !!s.backup_off, mode: s.schema_mode};
""")
    back = [x[1] for x in r["seen"] if x[0] == "backup"]
    assert back[0] is True and back[1:] and not any(back[1:]) and all(x[1] for x in r["seen"] if x[0] == "main")
    assert r["status"] == "READ" and r["attempts"] == [1, 1] and not r["off"] and r["mode"] == "schema"


def test_audit2_f12_a_day_limit_on_the_second_reading_closes_only_that_model(tmp_path):
    r = go(tmp_path, r"""
const env = make((n, i, e) => { const a = e.defaultAnswer(i.prompt); a.stock_calls = [{page: +/from page (\d+) /.exec(i.prompt)[1], company_text: 'Lupin', ticker_text: null,
  action_text: 'Buy', action: 'BUY', entry_text: 'CMP: 2,285', target_text: '2,540', stop_loss_text: '2,180', horizon_text: null, expert_name: null,
  firm: null, call_type: 'technical', summary: null}]; return i.recheck || i.flagLook ? null : e.answer(a); }), real = env.globals.UrlFetchApp.fetch, seen = [];
env.globals.UrlFetchApp.fetch = (u, o) => { if (u.indexOf(':generateContent') > 0 && /You check the prices/.test(o.payload)) {
  const b = u.indexOf(BACK) > 0; seen.push(b ? 'backup' : 'main');
  if (!b) return H.response(429, {error: {message: 'Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier'}}); } return real(u, o); };
env.addPdf('BS 16-12-2026.pdf', 1e6); const ctx = H.load(GS, env), s = await run(env, ctx, '12:55');
return {seen, main_off: !!s.main_off, backup_off: !!s.backup_off, status: s.papers[0].status};
""")
    assert r["seen"][:2] == ["main", "backup"] and r["main_off"] and not r["backup_off"] and r["status"] == "READ", r


def test_audit2_d14_a_word_that_starts_like_a_month_is_no_date(tmp_path):
    names = {"ET 12 Market 2026.pdf": [], "ET 2026-12-24 12 Market 26.pdf": ["2026-12-24"], "ET 24 December 2026.pdf": ["2026-12-24"],
             "ET_24Dec2026.pdf": ["2026-12-24"], "ET Dec 24, 2026.pdf": ["2026-12-24"], "ET 24 Sept 2026.pdf": ["2026-09-24"], "ET 24 Dec.pdf": ["2026-12-24"]}
    r = go(tmp_path, "const ctx = H.load(GS, H.makeEnv({}));\nreturn " + json.dumps(list(names)) + ".map(n => ctx.editionDates_(n, '2026-12-24'));")
    assert dict(zip(names, r)) == names
