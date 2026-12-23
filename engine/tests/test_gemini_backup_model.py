"""D171 (Jay, 23 Dec 2026): when the reader's Gemini model is busy, the next request goes to a second free model. The real
script runs in the node harness (SYNTHETIC papers, no network)."""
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
return env.logs.some(l => l === 'script version: R5 2026-12-23');""") is True
