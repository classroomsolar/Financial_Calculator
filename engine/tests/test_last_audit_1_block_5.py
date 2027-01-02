"""Last Audit 1, Block 5 (plan/Audit_report.md 19.8, register D272): the newspaper reader and its importer. LA09-1, 2, 6 to 13, 16 and LA08-9.
The reader and the e-mail script RUN here in node (engine/tests/gs_harness). Offline; every paper, answer and price is SYNTHETIC."""
from __future__ import annotations

import copy
import datetime as dt
import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import test_gemini_import as T
from decision import newsfeed as nf
from news import facts, gemini_import as gi, themes, validate
from ops import health_report as hr, schedule_guard as g
from test_audit_1_step_9 import morning

ROOT = Path(__file__).resolve().parents[2]
IST = T.IST
M1, M2 = "synthetic-model", "synthetic-backup"
READER = r"""
const M1 = 'synthetic-model', M2 = 'synthetic-backup';
const BUSY = {code: 503, body: {error: {message: 'This model is currently experiencing high demand. Please try again later.'}}};
const ERR = (code, message) => ({code, body: {error: {message}}});
const ans = (text, fin) => ({code: 200, body: {candidates: [{content: text === null ? undefined : {parts: [{text}]}, finishReason: fin || 'STOP'}]}});
const five = (o) => mk(Object.assign({}, o, {props: Object.assign({GEMINI_MORE_MODELS: 'm3,m4,m5'}, (o || {}).props || {})}));
const asked = (e) => e.generateCalls.map(c => c.model);
const per = (e) => asked(e).reduce((n, m) => (n[m] = (n[m] || 0) + 1, n), {});
const pages = (i) => /from page (\d+) to page (\d+)/.exec(i.prompt).slice(1).map(Number);
const mails = (e) => e.mails.map(m => m.subject + '\n' + m.body);
"""


def go(tmp_path, body):
    return morning(tmp_path, READER + body)


# ---------------------------------------------------------------- LA09-1: an answer nobody can use
@pytest.mark.parametrize("answer", ["ans('Here is the JSON: {\"total_pages\": ')", "ans(null, 'RECITATION')", "ERR(400, 'Request contains an invalid argument.')",
                                    "{code: 200, body: {promptFeedback: {blockReason: 'PROHIBITED_CONTENT'}}}", "{code: 200, body: {}}"],
                         ids=["broken-json", "recitation", "http-400", "blocked", "no-candidate"])
def test_a_bad_answer_of_the_first_model_goes_to_the_next(tmp_path, answer):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => i.model === M1 ? %s : null}); both(e); const c = H.load(GS, e); await tick(e, c); const one = asked(e).slice();
const s = await go(e, c); return {one, end: st(s), per: per(e), state: s.state, off: Object.keys(s.off || {}), mails: e.mails.length};
""" % answer)
    assert r["one"][:2] == [M1, M2] and r["end"] == {"BS": "READ", "FE": "READ"} and r["state"] == "DONE"
    assert r["per"][M1] == 2 and r["off"] == [] and r["mails"] == 0          # twice a day, then the reader stays with the one that answers


def test_one_bad_answer_does_not_cost_the_best_model_its_place(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: (n) => n === 1 ? ans('sorry') : null}); both(e); const s = await go(e, H.load(GS, e)); return {all: asked(e), end: st(s)};
""")
    assert r["all"][:2] == [M1, M2] and r["all"][-1] == M1 and r["end"] == {"BS": "READ", "FE": "READ"}


def test_no_block_fails_while_a_model_has_not_seen_it(tmp_path):
    """m1 busy, m2 to m4 answer nonsense: FE used up its three tries at 07:30, the fifth model was never asked for it."""
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => i.model === M1 ? BUSY : i.model === 'm5' ? null : ans('sorry')}); both(e); const s = await go(e, H.load(GS, e));
return {end: st(s), by: s.papers.map(p => p.blocks.map(b => b.model))};
""")
    assert r["end"] == {"BS": "READ", "FE": "READ"} and {m for p in r["by"] for m in p} == {"m5"}


def test_a_block_waits_for_a_busy_model_that_has_not_seen_it_and_the_others_go_on(tmp_path):
    """Only m1 can read BS, and it is busy until 08:00: BS keeps its tries, FE is read meanwhile."""
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => i.model === M1 && i.at < '08:00' ? BUSY : i.model !== M1 && /code BS/.test(i.prompt) ? ans('sorry') : null}); both(e);
const c = H.load(GS, e); let mid; const s = await go(e, c, h => { if (h === '07:50') mid = st(e.summary()); }); return {mid, end: st(s), per: per(e)};
""")
    assert r["mid"] == {"BS": "PENDING", "FE": "READ"} and r["end"] == {"BS": "READ", "FE": "READ"} and max(r["per"].values()) <= 18


def test_every_model_bad_ends_in_failed_and_restart_asks_again(tmp_path):
    r = go(tmp_path, r"""
let bad = true; const e = five({gemini: () => bad ? ans('sorry') : null}); e.addPdf('BS 31-12-2026.pdf', 1e6); e.addPdf('FE 31-12-2026.pdf', 2e6); const c = H.load(GS, e);
let was; const s = await go(e, c, async h => { if (h === '08:10') { was = [st(e.summary()), e.summary().requests_used]; bad = false; await c.restartToday(); } }); return {was, end: st(s)};
""")
    # five models, each asked twice for each paper
    assert r["was"][0] == {"BS": "FAILED", "FE": "FAILED"} and r["was"][1] == 20 and r["end"] == {"BS": "READ", "FE": "READ"}


def test_only_the_refused_page_is_lost(tmp_path):
    """Every model refuses to write about page 7 of BS (RECITATION): the other 23 pages are read, page 7 is named."""
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => { const [a, b] = pages(i); return /code BS/.test(i.prompt) && a <= 7 && b >= 7 ? ans(null, 'RECITATION') : null; }}); both(e);
const s = await go(e, H.load(GS, e)), bs = s.papers.find(p => p.code === 'BS');
return {end: st(s), lost: bs.blocks.filter(b => b.status !== 'READ').map(b => [b.first, b.last, b.status, b.error]), used: s.requests_used, most: Math.max(...Object.values(per(e)))};
""")
    assert r["end"] == {"BS": "PARTIAL", "FE": "READ"} and [x[:3] for x in r["lost"]] == [[7, 7, "FAILED"]] and "RECITATION" in r["lost"][0][3]
    assert r["used"] <= 25 and r["most"] <= 18


def test_a_paper_that_every_model_refuses_leaves_requests_for_the_others(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => /code BS/.test(i.prompt) ? ans(null, 'SAFETY') : null}); ['BS', 'ET', 'FE', 'Mint'].forEach((c, k) => e.addPdf(c + ' 31-12-2026.pdf', 1e6 + k));
const s = await go(e, H.load(GS, e)); return {end: st(s), used: s.requests_used, budget: s.budget, state: s.state};
""")
    assert r["end"] == {"BS": "FAILED", "ET": "READ", "FE": "READ", "Mint": "READ"} and r["used"] < 70 and r["state"] in ("DONE", "HARD_STOP")


def test_the_rest_of_a_paper_does_not_wait_for_one_bad_block(tmp_path):
    """Nobody can read pages 13-24 of BS: pages 25-36 were asked only when that block had used up its tries; and a first block that cannot
    be read must not hide how long the paper is."""
    r = go(tmp_path, r"""
const run1 = async (bad) => { const e = five({totalPages: 36, gemini: (n, i) => { const [a, b] = pages(i); return a <= bad && b >= bad ? (n %% 2 ? ans(null, 'RECITATION') : ans('sorry')) : null; }});
  e.addPdf('BS 31-12-2026.pdf', 1e6); const s = await go(e, H.load(GS, e)), p = s.papers[0], lost = p.blocks.filter(b => b.status !== 'READ');
  return {total: p.total_pages, lost: lost.map(b => [b.first, b.last]), third: e.generateCalls.slice(0, 4).map(c => pages(c)[0])}; };
return [await run1(13), await run1(1)];
""".replace("%%", "%"))
    assert r[0]["total"] == r[1]["total"] == 36 and 25 in r[0]["third"]
    assert all(13 <= a and b <= 24 for a, b in r[0]["lost"]) and all(b <= 12 for a, b in r[1]["lost"])


def test_pages_numbered_wrongly_are_asked_from_another_model(tmp_path):
    """The first model numbers pages 13-24 from 1 each time: these pages were lost, because the same model was asked again."""
    r = go(tmp_path, r"""
const e = five({gemini: (n, i, env) => { if (pages(i)[0] !== 13 || i.model !== M1) return null; const a = env.defaultAnswer('from page 1 to page 12'); a.total_pages = 24; return env.answer(a); }});
both(e); const s = await go(e, H.load(GS, e)); return {end: st(s), who: s.papers.map(p => p.blocks.map(b => b.model))};
""")
    assert r["end"] == {"BS": "READ", "FE": "READ"} and [w[1] for w in r["who"]] == [M2, M2] and r["who"][0][0] == M1


def test_one_model_alone_keeps_its_three_tries(tmp_path):
    r = go(tmp_path, r"""
const e = mk({props: {GEMINI_BACKUP_MODEL: 'none'}, gemini: (n) => n <= 2 ? ans('sorry') : null}); e.addPdf('BS 31-12-2026.pdf', 1e6);
const s = await go(e, H.load(GS, e)); return {end: st(s), n: e.generateCalls.length};
""")
    assert r == {"end": {"BS": "READ"}, "n": 4}


# ---------------------------------------------------------------- LA09-2: a model is gone
@pytest.mark.parametrize("code,msg", [(404, "models/synthetic-model is not found for API version v1beta, or is not supported for generateContent."),
                                      (403, "Your project has been denied access to this model."), (400, "Thinking level is not supported for this model.")])
def test_the_first_model_is_gone_and_the_others_read(tmp_path, code, msg):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => i.model === M1 ? ERR(%d, %s) : null}); both(e); const c = H.load(GS, e), s = await go(e, c);
const first = {end: st(s), state: s.state, per: per(e), mails: mails(e)};
e.clock.date = '2027-01-01'; e.clock.dow = '5'; e.clock.hhmm = '07:30'; start(e); both(e, '01-01-2027'); const s2 = await go(e, c); return {first, second: [st(s2), e.mails.length]};
""" % (code, json.dumps(msg)))
    a = r["first"]
    assert a["end"] == {"BS": "READ", "FE": "READ"} and a["state"] == "DONE" and a["per"][M1] == 1
    (mail,) = a["mails"]
    assert M1 in mail and "GEMINI_MODEL" in mail and f"HTTP {code}" in mail and "Nothing is urgent" in mail
    assert r["second"] == [{"BS": "READ", "FE": "READ"}, 1]                  # the next day no second e-mail about the same model


def test_every_model_gone_stops_with_a_mail_that_names_them(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => ERR(404, 'models/' + i.model + ' is not found for API version v1beta')}); both(e); const c = H.load(GS, e), s = await go(e, c), used = s.requests_used;
return {state: s.state, used, mails: mails(e)};
""")
    assert r["state"] == "CONFIG_MISSING" and r["used"] == 5
    (mail,) = r["mails"]
    assert all(w in mail for w in (M1, M2, "m3", "m4", "m5", "GEMINI_MODEL", "restartToday"))


def test_restart_after_the_setting_was_mended(tmp_path):
    r = go(tmp_path, r"""
let gone = true; const e = mk({props: {GEMINI_BACKUP_MODEL: 'none'}, gemini: (n, i) => gone ? ERR(404, 'models/' + i.model + ' is not found') : null}); both(e); const c = H.load(GS, e);
const was = (await go(e, c)).state; gone = false; await c.restartToday(); return {was, end: st(await go(e, c))};
""")
    assert r == {"was": "CONFIG_MISSING", "end": {"BS": "READ", "FE": "READ"}}


@pytest.mark.parametrize("code,msg", [(400, "API key not valid. Please pass a valid API key."), (401, "Request had invalid authentication credentials.")])
def test_a_refused_key_stops_at_once_and_the_mail_says_so(tmp_path, code, msg):
    r = go(tmp_path, r"""
const e = five({gemini: () => ERR(%d, '%s')}); both(e); const s = await go(e, H.load(GS, e)); return {state: s.state, used: s.requests_used, mails: mails(e)};
""" % (code, msg))
    assert r["state"] == "CONFIG_MISSING" and r["used"] == 1 and len(r["mails"]) == 1 and "GEMINI_API_KEY" in r["mails"][0]


def test_an_upload_that_is_gone_is_no_fault_of_the_model(tmp_path):
    """One damaged or expired upload must not switch off all five models for the day."""
    r = go(tmp_path, r"""
const e = five({gemini: (n) => n === 1 ? ERR(403, 'You do not have permission to access the File abc or it may not exist.') : null}); both(e);
const s = await go(e, H.load(GS, e)); return {end: st(s), off: Object.keys(s.off || {}), all: asked(e), up: e.uploads};
""")
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["off"] == [] and set(r["all"]) == {M1} and r["up"] == 3


# ---------------------------------------------------------------- LA09-16: a step that helps
def test_the_mail_names_a_step_that_helps(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: () => BUSY}); delete e.props.DAILY_REQUEST_BUDGET; both(e); const s = await go(e, H.load(GS, e));
return {state: s.state, at: s.stopped_at, mail: mails(e)};
""")
    assert r["state"] == "BUDGET_USED" and "08:5" in r["at"] and len(r["mail"]) == 1
    assert "All free requests of today are used" in r["mail"][0] and "run restartToday once" not in r["mail"][0] and "5.2 part B" in r["mail"][0]


# ---------------------------------------------------------------- LA09-7: calls of an earlier date
def swiggy(text):
    return {"company_text": "Swiggy", "action": "BUY", "summary": text}


@pytest.mark.parametrize("text,want", [
    ("Dated call listed in a feature table: Nomura cut its price target from ₹435 to ₹300, with a Buy rating, on 23 Oct.", "2026-10-23"),
    ("Jefferies cut its price target from ₹435 to ₹330, with a Buy rating, on 23–26 Oct.", "2026-10-26"),
    ("CLSA lowered its rating from Accumulate to Hold on 31 July 2026; no price target given beside it.", "2026-07-31"),
    ("Target raised to Rs 1,250.50 on December 1, 2026.", "2026-12-01"),
    ("Keeps its buy rating after the results on 23 Oct.", None), ("Buy rating; the results are due on 15 Jan.", None), ("Target raised on 15 January.", None),
    ("Target raised on 21 Dec.", None), ("Futures sell idea: fresh shorts were added on Tuesday.", None), (None, None)])
def test_the_date_of_a_call_is_read_from_its_own_words(text, want):
    assert nf.older_call(swiggy(text), "2026-12-22") == want


def test_old_calls_are_in_no_record():
    def item(n, text):
        return {"id": f"Mint-p20-call-{n}", "source": {"paper": "Mint", "date": "2026-12-22", "page": 20, "unit": "pdf_page"},
                "fact": {**T.call(20, "Swiggy"), "summary": text}, "derived": {"resolution": {"nse_symbol": "SWIGGY", "status": "ALIAS"}, "entry": None, "target": None, "stop_loss": None}}
    doc = {"kind": nf.KIND, "schema_version": nf.SCHEMA, "date": "2026-12-22", "generated_at_ist": "2026-12-22T08:30:00+05:30", "papers": [],
           "items": {**{k: [] for k in facts.LISTS}, "stock_calls": [item(1, "Nomura cut its price target to ₹300 on 23 Oct."), item(2, "Nomura cut its price target to ₹300.")]}}
    assert [c["id"] for c in nf.calls_from([("2026-12-22", doc)])] == ["Mint-p20-call-2"]
    assert [r["id"] for r in themes.expert_rows([doc])] == ["Mint-p20-call-2"]
    rows = [v for v in nf.views_for_day(doc) if v["kind"] == "STOCK_CALL"]
    assert [bool(r["tracked_from"]) for r in rows] == [False, True]          # still shown with its words, never tracked


def test_the_question_leaves_out_calls_of_an_earlier_date():
    gs = (ROOT / "tools/apps_script/gemini_reader.gs").read_text(encoding="utf-8")
    ask = re.search(r"'5\. stock_calls.*?'6\. red_flags", gs, re.S).group(0)
    assert "its own earlier date" in ask and "company_news" in ask


# ---------------------------------------------------------------- LA09-8: the second look for red flags
def test_a_missing_second_look_is_named(tmp_path):
    """FE can never be read and no look is answered: BS says so on its row, and the health check says it."""
    r = go(tmp_path, r"""
const e = five({props: {RED_FLAG_LOOK: ''}, gemini: (n, i) => i.flagLook || /code FE/.test(i.prompt) ? BUSY : null}); both(e); const s = await go(e, H.load(GS, e));
const m = manifest(e), docs = {}; m.papers.forEach(p => { if (p.facts_file_id) docs[p.facts_file_id] = JSON.parse(e.files[p.facts_file_id].content); }); return {m, docs, end: st(s)};
""")
    assert r["end"]["BS"] == "READ" and next(p for p in r["m"]["papers"] if p["code"] == "BS")["red_flag_look"] == {"blocks": 2, "done": 0}
    _, rep, doc = gi.convert(r["m"], r["docs"], "2026-12-31", T.SWITCHED, now=dt.datetime(2026, 12, 31, 9, 6, tzinfo=IST))
    bs = next(p for p in doc["papers"] if p["paper"] == "BS")
    assert bs["status"] == "READ" and bs["note"].startswith("second look for red flags: 0 of 2 parts done") and validate.validate_def(doc, "facts_file") == []
    latest = {"newspapers": nf.newspapers_section("2026-12-31", doc, rep, None)}
    got = hr.main_papers_read(latest, dt.datetime(2026, 12, 31, 9, 45, tzinfo=IST))
    assert got["not_read"] == ["FE"] and any(n.startswith("the second look for red flags in Business Standard of 2026-12-31 was left out in part (0 of 2") for n in got["notes"])


def test_a_read_paper_gets_its_second_look_while_another_one_waits(tmp_path):
    """Real, 31 Dec 2026: FE waited for a busy Gemini, so BS got 0 of 2 looks, although its own questions would have been answered."""
    r = go(tmp_path, r"""
const e = five({props: {RED_FLAG_LOOK: ''}, gemini: (n, i) => /code FE/.test(i.prompt) ? BUSY : null}); delete e.props.DAILY_REQUEST_BUDGET; both(e); const s = await go(e, H.load(GS, e));
return {look: manifest(e).red_flag_look, state: s.state, fe: e.generateCalls.filter(c => /code FE/.test(c.prompt)).length, most: Math.max(...Object.values(per(e)))};
""")
    assert r["look"]["blocks"] == r["look"]["done"] == 2 and r["most"] <= 18 and r["fe"] >= 85          # the waiting paper lost next to nothing


def test_looks_done_after_the_facts_were_sent_take_the_note_away(tmp_path):
    r = go(tmp_path, r"""
const sends = []; const e = five({hhmm: '08:35', props: {RED_FLAG_LOOK: ''}, github: env => { sends.push([env.clock.hhmm, manifest(env).red_flag_look.done]); return H.response(204, ''); }});
both(e); await go(e, H.load(GS, e)); return sends;
""")
    assert r[0] == ["08:40", 0] and r[-1][0] > "08:40" and r[-1][1] == 4 and len(r) <= 3


# ---------------------------------------------------------------- LA09-9: PARTIAL that became READ
def test_a_paper_that_became_complete_is_sent_again(tmp_path):
    r = go(tmp_path, r"""
const sends = []; const e = mk({totalPages: 12, gemini: (n, i) => (/from page 13/.test(i.prompt) && i.at < '08:45') ? BUSY : null,
  github: env => { sends.push(manifest(env).papers.map(p => p.code + ' ' + p.status).join()); return H.response(204, ''); }});
e.addPdf('BS 31-12-2026.pdf', 1e6); await go(e, H.load(GS, e)); return sends;
""")
    assert r == ["BS PARTIAL", "BS READ"]


# ---------------------------------------------------------------- LA09-11: two editions
def test_two_editions_of_one_paper(tmp_path):
    r = go(tmp_path, r"""
const names = s => s.papers.map(p => p.file_name).sort(), one = async (list, later) => { const e = mk({hhmm: '07:30'}); list.forEach(([n, z]) => e.addPdf(n, z));
  const s = await go(e, H.load(GS, e), h => { if (later && h === '07:45') e.addPdf(later[0], later[1]); }); return names(s); };
return {cities: await one([['BS Delhi 31-12-2026.pdf', 9e6], ['BS Mumbai 31-12-2026.pdf', 9.5e6]]), later: await one([['BS 31-12-2026.pdf', 9e6]], ['BS 31-12-2026 (1).pdf', 7e6]),
        whole: await one([['BS 31-12-2026.pdf', 2e6]], ['BS full 31-12-2026.pdf', 9e6]), parts: await one([['BS 31-12-2026 part 1.pdf', 5e6], ['BS 31-12-2026 part 2.pdf', 4e6]]),
        wealth: await one([['ET 31-12-2026.pdf', 9e6], ['ET Wealth 31-12-2026.pdf', 8e6]])};
""")
    assert r == {"cities": ["BS Mumbai 31-12-2026.pdf"], "later": ["BS 31-12-2026.pdf"], "whole": ["BS 31-12-2026.pdf", "BS full 31-12-2026.pdf"],
                 "parts": ["BS 31-12-2026 part 1.pdf", "BS 31-12-2026 part 2.pdf"], "wealth": ["ET 31-12-2026.pdf", "ET Wealth 31-12-2026.pdf"]}


def test_the_other_edition_is_read_when_the_first_one_fails(tmp_path):
    r = go(tmp_path, r"""
const e = mk(); e.addPdf('BS Delhi 31-12-2026.pdf', 9e6); const big = e.addPdf('BS Mumbai 31-12-2026.pdf', 9.5e6); e.addPdf('FE 31-12-2026.pdf', 2e6); const c = H.load(GS, e);
drive(c, (n, id) => id === big); const s = await go(e, c); return s.papers.map(p => [p.file_name, p.status, p.file_index]);
""")
    assert r == [["BS Delhi 31-12-2026.pdf", "READ", 1], ["FE 31-12-2026.pdf", "READ", 1]]


def test_one_call_in_two_files_of_a_paper_counts_once():
    bs = T.bs_sample()
    two = {**copy.deepcopy(bs), "file_index": 2, "size_bytes": 1234, "file_name": "BS Mumbai 16-12-2026.pdf"}
    _, rep, doc = T.convert({"1" * 25: bs, "2" * 25: two}, T.manifest([(bs, "1" * 25), (two, "2" * 25)]))
    _, _, alone = T.convert({"1" * 25: bs}, T.manifest([(bs, "1" * 25)]))
    assert len(nf.calls_from([(T.DATE, doc)])) == len(nf.calls_from([(T.DATE, alone)])) > 0
    assert any("counted once" in x for x in rep["items_dropped"])


# ---------------------------------------------------------------- LA09-6: a later import without the price store
def store_at(root, close=160.0):
    for folder, name in (("raw", "TATASTEEL"), ("index", "Nifty%2050")):
        (Path(root) / folder).mkdir(parents=True)
        with gzip.open(Path(root) / folder / f"{name}.csv.gz", "wt") as fh:
            fh.write(f"date,open,high,low,close\n2026-12-15,{close},{close + 2},{close - 1},{close}\n")
    return root


def misread(pages=12):
    c = {**T.call(3, "Tata Steel"), "entry_text": "CMP Rs 1,250", "target_text": "Rs 1,400", "stop_loss_text": "Rs 1,190"}
    return T.paper_doc("BS", total=24, status="PARTIAL" if pages < 24 else "READ", ch=T.chunk(page_notes=T.notes(1, pages), stock_calls=[c]))


@pytest.mark.parametrize("later_pages", [12, 24], ids=["same-pages", "more-pages"])
def test_an_import_without_the_price_store_keeps_the_checked_calls(tmp_path, later_pages):
    store, day, new = store_at(tmp_path / "md"), tmp_path / "day", tmp_path / "new"
    a, b = misread(), misread(later_pages)
    gi.convert_and_write(T.manifest([(a, "1" * 25)]), {"1" * 25: a}, T.DATE, T.SWITCHED, day, now=T.NOW, store=store)
    _, _, raw = gi.convert_and_write(T.manifest([(b, "1" * 25)]), {"1" * 25: b}, T.DATE, T.SWITCHED, new, now=T.NOW, store=tmp_path / "gone")
    assert raw["items"]["stock_calls"][0]["fact"]["target_text"] == "Rs 1,400" and gi.UNCHECKED in next(p for p in raw["papers"] if p["paper"] == "BS")["note"]
    assert gi._with_earlier(day, T.DATE, new / f"facts_{T.DATE}.json", new / f"run_report_{T.DATE}.json") is True
    doc, rep = (json.loads((new / f"{n}_{T.DATE}.json").read_text()) for n in ("facts", "run_report"))
    (c,) = doc["items"]["stock_calls"]
    bs = next(p for p in doc["papers"] if p["paper"] == "BS")
    assert c["fact"]["target_text"] is None and c["derived"]["price_check"]["status"] == "REJECTED" and rep["checks_kept_from_before"] == 1
    assert bs["pages_read"] == later_pages and gi.UNCHECKED not in str(bs["note"]) and validate.validate_def(doc, "facts_file") == []


def test_an_import_with_the_price_store_is_left_alone(tmp_path):
    store, day, new = store_at(tmp_path / "md"), tmp_path / "day", tmp_path / "new"
    for out in (day, new):
        gi.convert_and_write(T.manifest([(misread(), "1" * 25)]), {"1" * 25: misread()}, T.DATE, T.SWITCHED, out, now=T.NOW, store=store)
    f = new / f"facts_{T.DATE}.json"
    before = f.read_bytes()
    assert gi._with_earlier(day, T.DATE, f, new / f"run_report_{T.DATE}.json") is True and f.read_bytes() == before


# ---------------------------------------------------------------- LA09-10, LA09-12: the right words on the row
def et_and_wealth(name="ET Wealth 14-20 Dec 2026.pdf"):
    a = T.paper_doc("ET", total=24, name="ET SYNTHETIC 16-12-2026.pdf")
    b = {**T.paper_doc("ET", total=24, file_index=2, name=name, ch=T.chunk(page_notes=T.notes(1, 12)), status="PARTIAL"), "size_bytes": 2000}
    return a, b


@pytest.mark.parametrize("reason,words", [("EMPTY_PAGES: no fact came back in two answers", "pages 37-48: no fact came back"), ("HARD_STOP", "pages 37-48 not read (HARD_STOP)")])
def test_unread_pages_of_the_second_file(reason, words):
    a, b = et_and_wealth()
    ub = [{"code": "ET", "file": b["file_name"], "first": 13, "last": 24, "reason": reason, "transient": False}]
    _, rep, _ = T.convert({"1" * 25: a, "2" * 25: b}, T.manifest([(a, "1" * 25), (b, "2" * 25)], unread_blocks=ub))
    note = next(p for p in rep["papers"] if p["paper"] == "ET")["note"]
    assert words in note and "pages 13-24" not in note


def test_empty_pages_of_an_older_paper_say_nothing_about_todays():
    a = T.paper_doc("BS", total=12)
    old = {**T.paper_doc("BS", total=24, file_index=2, name="BS 15-12-2026.pdf", ch=T.chunk(page_notes=T.notes(1, 12)), status="PARTIAL"), "size_bytes": 2000}
    ub = [{"code": "BS", "file": old["file_name"], "first": 1, "last": 12, "reason": "EMPTY_PAGES: no fact came back in two answers", "transient": False}]
    _, rep, _ = T.convert({"1" * 25: a, "2" * 25: old}, T.manifest([(a, "1" * 25), (old, "2" * 25)], unread_blocks=ub))
    bs = next(p for p in rep["papers"] if p["paper"] == "BS")
    assert bs["status"] == "READ" and bs["pages_read"] == 12


@pytest.mark.parametrize("state,words", [("SO_FAR", "not read yet (Gemini server busy"), ("HARD_STOP", ": not read (Gemini server busy")])
def test_a_waiting_paper_is_not_called_a_failed_download(state, words):
    busy = T.paper_doc("FE", status="FAILED", ch=T.chunk())
    m = T.manifest([(busy, "")])
    m["state"] = state
    m["papers"][0].update(facts_file_id=None, error="Gemini server busy (busy answers today: 503 x 2)")
    _, rep, _ = T.convert({}, m)
    fe = next(p for p in rep["papers"] if p["paper"] == "FE")
    assert words in fe["note"] and "download" not in fe["note"] and fe["status"] == "FAILED"
    m["papers"][0]["facts_file_id"] = "3" * 25                               # named, but it did not come: that is a failed download
    assert "facts file not downloaded" in next(p for p in T.convert({}, m)[1]["papers"] if p["paper"] == "FE")["note"]


# ---------------------------------------------------------------- LA09-13: the best morning
def test_papers_read_before_eight_start_the_list(tmp_path):
    r = go(tmp_path, r"""
const at = []; const e = five({github: env => { at.push(env.clock.hhmm); return H.response(204, ''); }}); both(e); ['ET', 'Mint'].forEach((c, k) => e.addPdf(c + ' 31-12-2026.pdf', 3e6 + k));
await go(e, H.load(GS, e)); return at;
""")
    assert len(r) == 1 and r[0] < "08:00"
    now = dt.datetime.fromisoformat(f"2026-12-31T{r[0]}:00+05:30") + dt.timedelta(minutes=2)
    assert gi.morning_dispatch(T.SWITCHED, now, date="2026-12-31")[0] is True
    gate = g.daily_gate("workflow_dispatch", "", "morning", 1, [], "", now, trigger="reader")
    assert gate["run"] is True and g.publish_check("morning", now + dt.timedelta(minutes=5), holidays=set())["publish"] is True
    # the timer, the price jobs and the evening list keep morning_from, and the timer still makes a fresh list at 08:50
    early = [{"id": 1, "conclusion": "success", "status": "completed", "event": "workflow_dispatch", "head_branch": "main", "display_title": "daily-run mode morning trigger reader attempt 1",
              "created_at": now.astimezone(dt.timezone.utc).isoformat()}]
    assert g.daily_gate("workflow_dispatch", "", "morning", 2, early, "", now.replace(hour=8, minute=50), trigger="timer")["run"] is True
    assert g.daily_gate("workflow_dispatch", "", "morning", 2, [], "", now, trigger="timer")["run"] is False
    assert g.market_data_gate("schedule", g.CRON_MD_MON, {}, "x", dt.datetime(2027, 1, 4, 7, 40, tzinfo=IST), trigger="")["reason"].find("market hours") < 0


# ---------------------------------------------------------------- LA08-9: the steps of the e-mail
def hs_step(tmp_path, notes):
    gs = (ROOT / "tools/apps_script/health_summary.gs").read_text(encoding="utf-8")
    a = gs.index("HS_NOTES = [")
    f = tmp_path / "n.js"
    f.write_text("var " + gs[a:gs.index("];", a) + 2] + "\nconsole.log(JSON.stringify(JSON.parse(process.argv[2]).map(function (n) { for (var i = 0; i < HS_NOTES.length; i++) "
                 "if (HS_NOTES[i][0].test(n)) return [i, HS_NOTES[i][1]]; return [-1, null]; }).concat([[HS_NOTES.length, '']])))", encoding="utf-8")
    return json.loads(subprocess.run(["node", str(f), json.dumps(notes)], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_each_step_of_the_notes_can_be_reached(tmp_path):
    """The notes as health_report.py writes them; the first pattern that fits wins, so each must find its own."""
    src = (ROOT / "engine/ops/health_report.py").read_text(encoding="utf-8")
    day = "2028-01-26"
    notes = [f"GitHub Actions: 900 minutes this month; {hr.PUBLIC_FREE_TEXT}", "3 review issue(s) open", f"morning list of {day} was LATE: published 09:20 IST",
             "renew by 31 Mar 2027: ppf_rate", f"morning list of {day} not published; {day} is a weekday of 2028, which the VERIFIED NSE holiday list does not cover: it may be an unlisted holiday",
             "2028: the NSE holiday list for this year is not in engine/config/nse_holidays.json", "timer slot reader_alert (2027-01-04)", f"reader {day}: NO_PAPERS",
             hr.unread_note("tags"), f"NSE filings of {day} read until 08:10 IST", f"WARNING Financial Express of {day} was in Drive but not read in full: 0 of 30 pages",
             f"the second look for red flags in Business Standard of {day} was left out in part (0 of 2 parts done)", "the official list of RBI did not answer",
             "optional: fund_charges ends soon", "QUALITY_LISTS_NOT_RENEWED: five weeks", "75% of the included allowance is used"]
    got = hs_step(tmp_path, notes)
    n = got.pop()[0]
    assert sorted(i for i, _ in got) == list(range(n)), got
    assert "start daily-run" in got[4][1] and "list of holidays" in got[5][1]
    slot = f"reader slot 08:55 {day}: no news facts; {day} is a weekday of 2028, which the VERIFIED NSE holiday list does not cover - maybe an unlisted holiday (AUD-B-05)"
    assert "start daily-run" in hs_step(tmp_path, [slot])[0][1]
    for words in ("may be an unlisted holiday", "was in Drive but not read in full", "the second look for red flags in"):
        assert words in src


def test_the_note_on_the_row_and_the_health_check_speak_the_same_words():
    assert hr.LOOK_RE.search(gi.LOOK_MISSING.format(done=1, parts=3)).groups() == ("1", "3")
