"""Audit 1, step 9 (plan/Audit_report.md 18.13): the findings that live in the two Apps Script files, in one paste for Jay.
Reader (tools/apps_script/gemini_reader.gs, R13): P9-1, P9-2, P9-5, P9-6, P9-7, P9-9, P9-10, P9-11. Timer
(.github/scripts/outside_timer.gs): P12-3, P8-4. Both scripts RUN here in node. Offline; every PDF and answer is SYNTHETIC."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from test_gemini_reader_r1 import GITHUB, scenario
from test_outside_timer_run import t, world

from news import gemini_import as gi
from ops import schedule_guard as g

REPO = Path(__file__).resolve().parents[2]
IST = g.IST

# a morning on the early set: BS and FE there from the start; `each(hhmm)` runs before every tick
MORNING = r"""
const mk = (o) => { const e = H.makeEnv(Object.assign({dayTimes: 'early', hhmm: '07:30', date: '2026-12-31', dow: '4', totalPages: 24}, o || {},
  {props: Object.assign({GEMINI_BACKUP_MODEL: 'synthetic-backup'}, TOKEN, (o || {}).props || {})})); start(e); return e; };
const go = async (e, c, each) => { for (let i = 0; i < 120 && e.readerTriggers() > 0 && e.clock.hhmm <= '09:30'; i++) {
  if (each) await each(e.clock.hhmm); if (e.readerTriggers()) await tick(e, c); e.clock.hhmm = hhmmPlus(e.clock.hhmm, 5); } return e.summary(); };
const both = (e, d) => { e.addPdf('BS ' + (d || '31-12-2026') + '.pdf', 1e6); e.addPdf('FE ' + (d || '31-12-2026') + '.pdf', 2e6); };
const st = (s) => Object.fromEntries(s.papers.map(p => [p.code + (p.file_index > 1 ? p.file_index : ''), p.status]));
const sent = (e) => e.fetches.filter(u => u.indexOf('api.github.com') > 0).length;
// Drive refuses to open a PDF while bad(call number, id) is true
const drive = (c, bad) => { const real = c.DriveApp.getFileById; let n = 0; c.DriveApp.getFileById = id => { const f = real(id);
  if (/^PDF/.test(id)) { const b = f.getBlob; f.getBlob = () => { if (bad(++n, id)) throw new Error('Service error: Drive'); return b(); }; } return f; }; };
"""


def morning(tmp_path, body):
    return scenario(tmp_path, MORNING + body)


# ---------------------------------------------------------------- P9-1: a short fault of Drive
def test_p9_1_a_fault_of_a_few_seconds_costs_one_try_and_no_paper(tmp_path):
    r = morning(tmp_path, r"""
const e = mk(); both(e); const c = H.load(GS, e); drive(c, n => n <= 2); let first = null;
const s = await go(e, c, h => { if (h === '07:35') first = e.summary(); });
return {first: st(first), tries: first.papers.map(p => p.parts[0].upload_failures), end: st(s), errors: s.papers.map(p => p.error)};
""")
    assert r["first"] == {"BS": "PENDING", "FE": "PENDING"} and r["tries"] == [1, 1]
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["errors"] == [None, None]


def test_p9_1_another_paper_goes_on_while_one_cannot_be_opened(tmp_path):
    r = morning(tmp_path, r"""
const e = mk(); both(e); const c = H.load(GS, e), bs = e.fileByName('BS 31-12-2026.pdf').id; drive(c, (n, id) => id === bs);
await tick(e, c); const one = st(e.summary()), asked = e.generateCalls.length; const s = await go(e, c); return {one, asked, end: st(s)};
""")
    assert r["asked"] == 2 and r["one"]["FE"] == "READ" and r["end"] == {"BS": "FAILED", "FE": "READ"}


@pytest.mark.parametrize("size", [1e6, 1000007])
def test_p9_1_a_new_upload_of_a_failed_paper_takes_its_place(tmp_path, size):
    """The same PDF, or the paper loaded once more with another size: one BS in the manifest, not two; the old file is not looked at again."""
    r = morning(tmp_path, r"""
const e = mk(); both(e); const c = H.load(GS, e), bs = e.fileByName('BS 31-12-2026.pdf').id; drive(c, (n, id) => id === bs); let mid = null;
const s = await go(e, c, h => { if (h === '08:00') { mid = st(e.summary()); e.addPdf('BS 31-12-2026.pdf', %d); } });
const m = manifest(e); return {mid, end: st(s), man: m.papers.map(p => [p.code, p.file_index, p.status, p.error]), files: Object.values(e.files).filter(f => /gemini\.json$/.test(f.name)).length,
  notes: s.notes.filter(x => /takes the place of/.test(x)).length, same: s.notes.filter(x => /same PDF as/.test(x)).length, facts: facts(e, 'BS 31-12-2026.pdf').status};
""" % size)
    assert r["mid"]["BS"] == "FAILED" and r["end"] == {"BS": "READ", "FE": "READ"}
    assert r["man"] == [["BS", 1, "READ", None], ["FE", 1, "READ", None]] and r["notes"] == 1 and r["same"] == 0
    assert r["files"] == 2 and r["facts"] == "READ"


def test_p9_1_a_paper_that_was_read_or_is_of_another_day_is_not_replaced(tmp_path):
    r = morning(tmp_path, r"""
const e = mk({gemini: (n, i, x) => { const a = x.defaultAnswer(i.prompt); if (/code FE/.test(i.prompt)) a.edition_date = '2026-12-30'; return x.answer(a); }});
e.addPdf('BS 31-12-2026.pdf', 1e6); e.addPdf('FE.pdf', 2e6); const c = H.load(GS, e);
const s = await go(e, c, h => { if (h === '08:00') { e.addPdf('BS 31-12-2026.pdf', 1e6); e.addPdf('FE.pdf', 2e6); } });
return {end: st(s), n: s.papers.length, asked: e.generateCalls.filter(x => /code FE/.test(x.prompt)).length};
""")
    assert r == {"end": {"BS": "READ", "FE": "FAILED"}, "n": 2, "asked": 1}


def test_p9_1_restart_today_takes_up_a_failed_paper(tmp_path):
    r = morning(tmp_path, r"""
const e = mk(); both(e); const c = H.load(GS, e); let ok = false; drive(c, () => !ok); let before = null;
const s = await go(e, c, async h => { if (h === '08:10') { before = st(e.summary()); ok = true; await c.restartToday(); } });
return {before, end: st(s), left: s.papers.map(p => [p.parts[0].upload_failures, p.error])};
""")
    assert r["before"] == {"BS": "FAILED", "FE": "FAILED"} and r["end"] == {"BS": "READ", "FE": "READ"}
    assert r["left"] == [[0, None], [0, None]]


def test_p9_1_restart_today_leaves_a_paper_of_another_day_and_reads_nothing_after_nine(tmp_path):
    r = morning(tmp_path, r"""
const e = mk({gemini: (n, i, x) => { const a = x.defaultAnswer(i.prompt); a.edition_date = '2026-12-30'; return x.answer(a); }});
e.addPdf('BS.pdf', 1e6); const c = H.load(GS, e); await go(e, c, async h => { if (h === '08:00') await c.restartToday(); }); const asked = e.generateCalls.length;
const f = mk(); both(f); const d = H.load(GS, f); drive(d, () => true); const s = await go(f, d); const was = [st(s), s.papers.map(p => p.error), sent(f)];
f.clock.hhmm = '09:40'; await d.restartToday(); const z = f.summary();
return {asked, was, now: [st(z), z.papers.map(p => p.error), sent(f)], calls: f.generateCalls.length};
""")
    assert r["asked"] == 1 and r["calls"] == 0
    assert r["now"][:2] == r["was"][:2] and "Drive could not open" in r["now"][1][0]           # the real reason stays
    assert r["now"][2] == r["was"][2] + 1                                                       # by hand: sent once more


BIG = r"""
const cut = (c, fail) => { let n = 0; c.MAX_PDF_BYTES = 5000; c.MAX_PART_BYTES = 4000; c.downloadDriveBytes_ = () => { if (fail(++n)) throw new Error(fail(n)); return new Uint8Array(1); };
  c.loadPdfLib_ = () => ({PDFDocument: {load: async () => ({getPageCount: () => 24}), create: async () => { const d = {k: 0, copyPages: async (s, i) => i, addPage: () => { d.k++; }, save: async () => new Uint8Array(d.k * 100)}; return d; }}});
  return () => n; };
"""


@pytest.mark.parametrize("fault,times,tries,status", [
    ("Drive download HTTP 503", 2, 3, "READ"), ("Drive download HTTP 503", 9, 3, "TOO_BIG"), ("Drive download HTTP 403", 9, 1, "TOO_BIG")])
def test_p9_1_a_passing_fault_while_a_big_pdf_is_cut_is_tried_three_times(tmp_path, fault, times, tries, status):
    """Beside the report: BS came with 66.8 MB on 29 Dec 2026, so it is cut nearly every day; one HTTP 503 lost it for the day."""
    r = morning(tmp_path, BIG + r"""
const e = mk(); e.addPdf('BS 31-12-2026.pdf', 6000); e.addPdf('FE 31-12-2026.pdf', 2000); const c = H.load(GS, e), n = cut(c, k => k <= %d ? '%s' : null);
const s = await go(e, c); return {tries: n(), end: st(s)};
""" % (times, fault))
    assert r == {"tries": tries, "end": {"BS": status, "FE": "READ"}}


def test_p9_1_restart_today_cuts_a_big_pdf_again_but_never_one_with_pages_by_hand(tmp_path):
    r = morning(tmp_path, BIG + r"""
const e = mk(); e.addPdf('BS 31-12-2026.pdf', 6000); e.addPdf('FE 31-12-2026.pdf', 2000); const c = H.load(GS, e); let bad = true; cut(c, () => bad ? 'Drive download HTTP 403' : null); let was = null;
const s = await go(e, c, async h => { if (h === '08:00') { was = st(e.summary()); bad = false; await c.restartToday(); } });
const p = {size_bytes: 6000, status: 'PARTIAL', parts: [{pages: 24}], unread_pages: [13], blocks: [{part: 0, first: 1, last: 12, status: 'READ'}, {part: 0, first: 13, last: 24, status: 'FAILED'}]};
c.reopenPaper_(p); return {was, end: st(s), hand: [p.status, p.blocks[1].status]};
""")
    assert r == {"was": {"BS": "TOO_BIG", "FE": "READ"}, "end": {"BS": "READ", "FE": "READ"}, "hand": ["PARTIAL", "FAILED"]}


# ---------------------------------------------------------------- P9-2: Google's real answer when a limit is reached
QUOTA = r"""
const quota = (...ids) => ({code: 429, body: {error: {code: 429, status: 'RESOURCE_EXHAUSTED', message: 'You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://ai.google.dev/gemini-api/docs/rate-limits. \n* Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, model: synthetic-model\nPlease retry in 28.5s.',
  details: [{'@type': 'type.googleapis.com/google.rpc.Help', links: []}, {'@type': 'type.googleapis.com/google.rpc.QuotaFailure', violations: ids.map(x => ({quotaMetric: 'x', quotaId: x, quotaValue: '20'}))}, {'@type': 'type.googleapis.com/google.rpc.RetryInfo', retryDelay: '28s'}]}}});
const DAY = 'GenerateRequestsPerDayPerProjectPerModel-FreeTier', MIN = 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier';
"""


def test_p9_2_the_days_limit_is_read_from_the_name_of_the_limit(tmp_path):
    r = morning(tmp_path, QUOTA + r"""
const e = mk({gemini: (n, i) => i.model === 'synthetic-model' ? quota(MIN, DAY) : null}); both(e); const s = await go(e, H.load(GS, e));
const f = mk({gemini: () => quota(DAY)}); both(f); const z = await go(f, H.load(GS, f));
return {end: st(s), used: s.used_by, off: s.off['synthetic-model'], note: s.notes.filter(x => /daily limit is reached/.test(x)).length, both: [z.state, z.used_by, f.readerTriggers()]};
""")
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["used"] == {"synthetic-model": 1, "synthetic-backup": 4} and r["off"] is True and r["note"] == 1
    assert r["both"] == ["BUDGET_USED", {"synthetic-model": 1, "synthetic-backup": 1}, 0]


@pytest.mark.parametrize("answer", ["quota(MIN)", "{code: 429, body: {error: {message: 'Resource has been exhausted (e.g. check quota).'}}}", "{code: 429, body: '<html>'}"])
def test_p9_2_any_other_429_goes_to_the_other_model_and_costs_no_try(tmp_path, answer):
    r = morning(tmp_path, QUOTA + r"""
const e = mk({gemini: (n, i) => i.model === 'synthetic-model' ? %s : null}); both(e); const c = H.load(GS, e); await tick(e, c);
const one = e.generateCalls.map(x => x.model), s = await go(e, c);
const f = mk({props: {GEMINI_BACKUP_MODEL: 'none'}, gemini: n => n <= 4 ? %s : null}); both(f); const z = await go(f, H.load(GS, f));
return {one, end: st(s), tries: s.papers.map(p => p.blocks.map(b => b.attempts)), alone: st(z), aloneTries: z.papers.map(p => p.blocks.map(b => b.attempts))};
""" % (answer, answer))
    assert r["one"] == ["synthetic-model", "synthetic-backup", "synthetic-backup"] and r["end"] == {"BS": "READ", "FE": "READ"} and r["tries"] == [[1, 1], [1, 1]]
    assert r["alone"] == {"BS": "READ", "FE": "READ"} and r["aloneTries"] == [[1, 1], [1, 1]]      # one model: the next runs ask again


# ---------------------------------------------------------------- P9-5: an answer in which no page is noted
NOTHING = r"""
const none = (total) => ({total_pages: total, edition_date: null, printed_pages: [], page_notes: [], market_views: [], views: [], stock_calls: [], company_news: [], red_flags: [], macro_figures: []});
const from = (i) => Number(/from page (\d+) /.exec(i.prompt)[1]);
"""


@pytest.mark.parametrize("answer", ["none(24)", "Object.assign(x.defaultAnswer('from page 1 to page 12'))"])
def test_p9_5_an_answer_without_a_page_of_the_block_is_asked_once_more(tmp_path, answer):
    r = morning(tmp_path, NOTHING + r"""
let done = 0; const e = mk({gemini: (n, i, x) => from(i) === 13 && /code BS/.test(i.prompt) && !done++ ? x.answer(%s) : null}); both(e); const s = await go(e, H.load(GS, e));
return {end: st(s), used: s.requests_used, notes: facts(e, 'BS 31-12-2026.pdf').chunk.page_notes.length, unread: s.papers[0].unread_pages};
""" % answer)
    assert r == {"end": {"BS": "READ", "FE": "READ"}, "used": 5, "notes": 24, "unread": []}


def test_p9_5_twice_without_a_page_is_named_and_a_restart_asks_again(tmp_path):
    r = morning(tmp_path, NOTHING + r"""
let ok = false; const e = mk({gemini: (n, i, x) => from(i) === 13 && /code BS/.test(i.prompt) && !ok ? x.answer(none(24)) : null}); both(e); const c = H.load(GS, e); let was = null;
const s = await go(e, c, async h => { if (h === '08:10') { const z = e.summary(); was = [st(z), z.papers[0].blocks.map(b => b.status), z.unread_blocks.map(b => [b.first, b.last, b.reason])]; ok = true; await c.restartToday(); } });
return {was, end: st(s)};
""")
    assert r["was"] == [{"BS": "PARTIAL", "FE": "READ"}, ["READ", "EMPTY"], [[13, 24, "EMPTY_PAGES: no fact came back in two answers"]]]
    assert r["end"] == {"BS": "READ", "FE": "READ"}


@pytest.mark.parametrize("notes", ["none(null)", "(() => { const a = x.defaultAnswer(i.prompt); a.total_pages = null; a.macro_figures = []; return a; })()"])
def test_p9_5_the_rest_of_a_paper_is_asked_also_when_its_first_pages_came_back_empty(tmp_path, notes):
    r = morning(tmp_path, NOTHING + r"""
let ok = false; const e = mk({totalPages: 30, gemini: (n, i, x) => from(i) === 1 && !ok ? x.answer(%s) : null}); e.addPdf('BS 31-12-2026.pdf', 1e6); const c = H.load(GS, e); let was = null;
const s = await go(e, c, async h => { if (h === '08:10') { const z = e.summary().papers[0]; was = [z.status, z.total_pages, z.blocks.map(b => b.status)]; ok = true; await c.restartToday(); } });
return {was, end: st(s), pages: facts(e, 'BS 31-12-2026.pdf').chunk.page_notes.length};
""" % notes)
    assert r["was"] == ["PARTIAL", 30, ["EMPTY", "READ", "READ"]] and r["end"] == {"BS": "READ"} and r["pages"] == 30


def test_p9_5_a_paper_that_answers_nothing_at_all_ends_after_four_requests(tmp_path):
    r = morning(tmp_path, NOTHING + r"""
let ok = false; const e = mk({totalPages: 30, gemini: (n, i, x) => ok ? null : x.answer(none(null))}); e.addPdf('BS 31-12-2026.pdf', 1e6); const c = H.load(GS, e); let was = null;
const s = await go(e, c, async h => { if (h === '08:10') { const z = e.summary(); was = [z.requests_used, st(z), z.papers[0].total_pages]; ok = true; await c.restartToday(); } });
return {was, end: st(s), pages: s.papers[0].total_pages};
""")
    assert r == {"was": [4, {"BS": "FAILED"}, None], "end": {"BS": "READ"}, "pages": 30}          # the restart learns the length and reads on


# ---------------------------------------------------------------- P9-6: a page count below the pages that were read
def test_p9_6_a_count_below_the_pages_read_is_not_believed(tmp_path):
    """The report's case: '8 pages', notes for 1 to 12, a fraud flag on page 11, a paper of 30 pages."""
    r = morning(tmp_path, r"""
const e = mk({totalPages: 30, gemini: (n, i, x) => { if (!/from page 1 /.test(i.prompt)) return null; const a = x.defaultAnswer(i.prompt); a.total_pages = 8;
  a.red_flags = [{page: 11, company_text: 'Infosys', ticker_text: null, type: 'fraud_or_forensic', other_text: null, below_investment_grade_or_default: null, alleged_by_regulator: true, summary: 'SYNTHETIC'}]; return x.answer(a); }});
e.addPdf('BS 31-12-2026.pdf', 1e6); const s = await go(e, H.load(GS, e)), d = facts(e, 'BS 31-12-2026.pdf');
return {end: st(s), total: s.papers[0].total_pages, flags: d.chunk.red_flags.length, complete: d.page_log.complete, used: s.requests_used, counts: s.papers[0].page_counts || null, note: s.notes.filter(x => /its count is not used/.test(x)).length};
""")
    assert r == {"end": {"BS": "READ"}, "total": 30, "flags": 1, "complete": True, "used": 3, "counts": None, "note": 1}


@pytest.mark.parametrize("name,said,real,asked,total", [
    ("BS 31-12-2026.pdf", 8, 12, ["1-12", "13-24"], 12), ("BS 31-12-2026.pdf", 4, 10, ["1-12", "13-24"], 10),
    ("Weekly 31-12-2026.pdf", 8, 30, ["1-12", "13-24", "25-30"], 30), ("BS 31-12-2026.pdf", 10, 10, ["1-12"], 10)])
def test_p9_6_the_next_pages_are_asked_as_proof(tmp_path, name, said, real, asked, total):
    r = morning(tmp_path, r"""
const e = mk({totalPages: %d, gemini: (n, i, x) => { const a = x.defaultAnswer(i.prompt); if (n === 1) a.total_pages = %d; return x.answer(a); }}); e.addPdf('%s', 1e6); const s = await go(e, H.load(GS, e));
return {asked: e.generateCalls.map(c => /from page (\d+) to page (\d+)/.exec(c.prompt).slice(1).join('-')), total: s.papers[0].total_pages, status: s.papers[0].status};
""" % (real, said, name))
    assert r == {"asked": asked, "total": total, "status": "READ"}


def test_p9_6_pages_noted_as_unreadable_prove_no_page(tmp_path):
    """Asked for pages 1 to 12 of a paper of 8, a model can name 9 to 12 as UNREADABLE: they do not exist."""
    r = morning(tmp_path, r"""
const e = mk({totalPages: 8, gemini: (n, i, x) => { const a = x.defaultAnswer(i.prompt); [9, 10, 11, 12].forEach(p => a.page_notes.push({page: p, status: 'UNREADABLE'})); return x.answer(a); }});
e.addPdf('BS 31-12-2026.pdf', 1e6); const s = await go(e, H.load(GS, e)); return [s.papers[0].status, s.papers[0].total_pages, s.requests_used];
""")
    assert r == ["READ", 8, 1]


# ---------------------------------------------------------------- P9-7: every day until last_reading
@pytest.mark.parametrize("date,dow", [("2027-01-02", "6"), ("2027-01-03", "0"), ("2027-01-26", "2"), ("2026-12-31", "4")])
def test_p9_7_a_later_paper_is_read_on_every_day_of_the_week(tmp_path, date, dow):
    dmy = "-".join(reversed(date.split("-")))
    r = morning(tmp_path, r"""
const e = mk({date: '%s', dow: '%s', holidays: () => H.response(200, {status: 'VERIFIED', years: {'2027': [{date: '2027-01-26'}]}})}); both(e, '%s'); const c = H.load(GS, e);
const s = await go(e, c, h => { if (h === '08:15') { e.addPdf('ET %s.pdf', 3e6); e.addPdf('Mint %s.pdf', 4e6); } });
return {end: st(s), sent: sent(e), mails: e.mails.length, asked: e.generateCalls.map(x => x.at).sort().pop(), ticking: e.readerTriggers()};
""" % (date, dow, dmy, dmy, dmy))
    assert r["end"] == {"BS": "READ", "ET": "READ", "FE": "READ", "Mint": "READ"} and r["sent"] == 2 and r["mails"] == 0
    assert r["asked"] < "09:00" and r["ticking"] == 0


# ---------------------------------------------------------------- P9-9: the FE e-paper under its city and date
@pytest.mark.parametrize("name,code", [
    ("Delhi-December-29-2026.pdf", "FE"), ("New Delhi-January-1-2027.pdf", "FE"), ("Mumbai-Dec-30-2026 (1).pdf", "FE"),
    ("Delhi-December-29-2026_extracted_12290750.pdf", "FE"), ("Delhi-December-29-2026 ET.pdf", "ET"), ("BS Delhi-December-29-2026.pdf", "BS"),
    ("Outlook-December-29-2026.pdf", None), ("Delhi-December-29-2026 Weekly.pdf", None), ("Delhi-29-12-2026.pdf", None), ("Delhi.pdf", None)])
def test_p9_9_city_and_date_alone_is_the_financial_express(tmp_path, name, code):
    assert scenario(tmp_path, "return H.load(GS, H.makeEnv({})).classifyPaper_('%s').code;" % name) == code
    pats = json.loads((REPO / "engine" / "config" / "news_reader.json").read_text(encoding="utf-8"))["papers"]
    assert [c for c, p in pats.items() if any(re.search(x, name.lower()) for x in p["patterns"])] == ([code] if code else [])


def test_p9_9_the_morning_of_29_december_with_its_real_file_names(tmp_path):
    r = morning(tmp_path, r"""
const e = mk({date: '2026-12-29', dow: '2', totalPages: 22}); e.addPdf('BS English-Delhi 29-12.pdf', 1e6); e.addPdf('Delhi-December-29-2026.pdf', 2e6);
const c = H.load(GS, e); c.missingPaperMail(); const s = await go(e, c); return {end: st(s), mails: e.mails.map(m => m.subject), sent: sent(e), at: s.notes.filter(x => /workflow started/.test(x))[0].slice(11, 16)};
""")
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["mails"] == [] and r["sent"] == 1 and r["at"] < "08:00"


# ---------------------------------------------------------------- P9-10: no further list without anything new (D236 (3))
def test_p9_10_nothing_new_read_since_the_last_sending_is_not_sent_again(tmp_path):
    r = morning(tmp_path, r"""
const busy = {code: 503, body: {error: {message: 'high demand'}}};
const e = mk({props: {DAILY_REQUEST_BUDGET: 20}, gemini: n => n > 2 ? busy : null}); both(e); const s = await go(e, H.load(GS, e));      // 20: with 18 the last tick, 09:00, finds no request left
const f = mk({gemini: (n, i, x) => n > 2 && x.clock.hhmm < '08:45' ? busy : null}); both(f); const z = await go(f, H.load(GS, f));
return {one: [sent(e), s.state, s.dispatch.nothing_new, e.mails.length, e.readerTriggers()], new_pages: [sent(f), z.state, st(z)]};
""")
    assert r["one"] == [1, "HARD_STOP", True, 1, 0]                    # the mail that FE was not read still comes
    assert r["new_pages"] == [2, "DONE", {"BS": "READ", "FE": "READ"}]


def test_p9_10_what_is_new_is_sent(tmp_path):
    """A refused sending, a paper after 'no papers', and a paper that proves to be of another day after its first pages were sent."""
    r = morning(tmp_path, r"""
const busy = {code: 503, body: {error: {message: 'high demand'}}};
let k = 0; const e = mk({github: () => H.response(++k <= 3 ? 500 : 204, ''), gemini: n => n > 2 ? busy : null}); both(e); const s = await go(e, H.load(GS, e));
const f = mk({gemini: () => busy}); const c = H.load(GS, f); const z = await go(f, c, h => { if (h === '08:50') f.addPdf('BS 31-12-2026.pdf', 1e6); });
const g = mk({gemini: (n, i, x) => { if (/from page 13 /.test(i.prompt) && x.clock.hhmm < '08:45') return busy; const a = x.defaultAnswer(i.prompt); a.edition_date = /from page 13 /.test(i.prompt) ? '2026-12-30' : null; return x.answer(a); }});
g.addPdf('BS.pdf', 1e6); const y = await go(g, H.load(GS, g));
return {refused: [s.dispatch.ok, !!s.sent_once], none: [sent(f), manifest(f).state, manifest(f).papers.map(p => p.status)], other_day: [sent(g), manifest(g).papers[0].status, manifest(g).papers[0].reason_code]};
""")
    assert r["refused"] == [True, True]
    assert r["none"] == [2, "HARD_STOP", ["FAILED"]]                   # "no PDF of today" would be wrong on the site
    assert r["other_day"] == [2, "FAILED", "NOT_TODAYS_EDITION"]


# ---------------------------------------------------------------- P9-11: uploaded the day before, after reading had stopped
def test_p9_11_the_evening_before_begins_when_reading_ends(tmp_path):
    r = morning(tmp_path, r"""
const out = {}; for (const at of ['08:40', '09:00', '09:05', '11:00', '13:30']) { const e = mk({date: '2027-01-04', dow: '1'}); both(e, '04-01-2027');
  e.addPdf('ET Wealth 4-10 Jan 2027.pdf', 3e6, {date: '2027-01-03', hhmm: at}); const s = await go(e, H.load(GS, e)); out[at] = s.papers.some(p => /Wealth/.test(p.file_name) && p.status === 'READ'); }
return out;
""")
    assert r == {"08:40": False, "09:00": False, "09:05": True, "11:00": True, "13:30": True}


def test_the_whole_way_of_a_replaced_paper_through_the_import(tmp_path):
    """The engine's side: after the new upload the day has one BS, READ, and nothing of the failed first file."""
    r = morning(tmp_path, r"""
const e = mk(); both(e); const c = H.load(GS, e), bs = e.fileByName('BS 31-12-2026.pdf').id; drive(c, (n, id) => id === bs);
await go(e, c, h => { if (h === '08:00') e.addPdf('BS 31-12-2026.pdf', 1e6); });
const m = manifest(e), docs = {}; m.papers.forEach(p => { docs[p.facts_file_id] = JSON.parse(e.files[p.facts_file_id].content); }); return {m, docs};
""")
    cfg = json.loads((REPO / "engine" / "config" / "news_reader.json").read_text(encoding="utf-8"))
    code, rep, doc = gi.convert(r["m"], r["docs"], "2026-12-31", cfg, now=dt.datetime(2026, 12, 31, 8, 30, tzinfo=IST))
    got = {p["paper"]: (p["status"], p["pages_read"], p["pages_total"]) for p in doc["papers"]}
    assert code == 0 and got["BS"] == got["FE"] == ("READ", 24, 24) and rep["errors"] == [] and rep["script_version"].startswith("R14 ")


# ---------------------------------------------------------------- P12-3: one more try for the prices before the list
def test_p12_3_the_timer_tries_the_prices_once_more_in_the_early_morning():
    w = world(("marketDataEarly", t("06:30")), ("marketDataEarly", t("06:30", "2026-12-26")), ("marketDataEarly", t("06:30", "2026-12-27")))
    assert w["calls"] == ['market_data.yml {"ref":"main","inputs":{"trigger":"timer"}}'] and w["mails"] == []         # not at the weekend
    trig = {x["h"]: (x.get("atHour"), x.get("nearMinute")) for x in world(("install", t("14:00")))["trig"]}
    assert trig["marketDataEarly"] == (6, 30) and len(trig) == 8


@pytest.mark.parametrize("day,subject,target,run", [
    ("2026-12-30", "market data VERIFY-FAILED exit 4 run 1", "2026-12-28", True),         # Tuesday evening lost: Wednesday 06:30 works
    ("2026-12-30", "market data VERIFIED-OK run 1", "2026-12-29", False),                 # the normal day: skipped in seconds
    ("2026-12-28", "market data VERIFIED-OK run 1", "2026-12-24", False)])                # Monday after a holiday Friday
def test_p12_3_the_gate_lets_it_through_only_when_the_prices_are_missing(day, subject, target, run):
    man = {"target_session": target, "pending": [], "no_bar_for_target": []}
    for hm in (15, 45):                                                                   # Google's window of 06:30
        at = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(6, hm), IST)
        assert g.market_data_gate("workflow_dispatch", "", man, subject, at, trigger="timer")["run"] is run
    # the evening run that follows may still publish; from morning_from on it may not
    assert g.publish_check("evening", at + dt.timedelta(minutes=40), holidays=set())["publish"] is (day != "2026-12-28")
    assert g.market_data_gate("workflow_dispatch", "", man, subject, at.replace(hour=8, minute=21), trigger="timer")["run"] is False


# ---------------------------------------------------------------- P8-4: a run that its gate skipped is green, but made no list
def green(i, trigger="timer", at="2026-12-22T03:16:00Z"):
    return {"id": i, "display_title": f"daily-run mode morning trigger {trigger} attempt 1", "conclusion": "success", "status": "completed",
            "event": "workflow_dispatch", "created_at": at}


HOLIDAYS = {"status": "VERIFIED", "years": {"2026": [{"date": "2026-12-25"}]}}


def test_p8_4_green_runs_without_a_list_are_mailed_and_the_list_is_started():
    """The switch turned to "old" at 08:20: the runs of 08:36 and 08:46 were skipped by GitHub's gate and end green."""
    w = world(("morningWatch", t("09:06")), runs=[green(1, "reader"), green(2)], jobs={"1": "skipped", "2": "skipped"}, holidays=HOLIDAYS)
    assert w["calls"] == ["GET daily_run.yml/runs", 'daily_run.yml {"ref":"main","inputs":{"mode":"morning","trigger":"timer"}}']
    assert len(w["mails"]) == 1 and "GitHub skipped the morning run" in w["mails"][0] and "day_times.json" in w["mails"][0]


@pytest.mark.parametrize("jobs", [{"1": "success", "2": "skipped"}, {"1": "skipped", "2": "success"}, {"1": "gone", "2": "gone"}])
def test_p8_4_no_mail_when_one_of_them_made_the_list_or_github_does_not_say(jobs):
    """The normal day (30 Dec 2026): the reader's run made the list, the timer's was skipped because of it."""
    w = world(("morningWatch", t("09:06")), runs=[green(2), green(1, "reader")], jobs=jobs, holidays=HOLIDAYS)
    assert w["mails"] == [] and w["calls"] == ["GET daily_run.yml/runs"]


def test_p8_4_an_nse_holiday_brings_no_false_alarm():
    """Beside the report: on Fri 25 Dec 2026 the timer's run was skipped too (no session), green without a list. That is right on a holiday."""
    day = "2026-12-25"
    runs = [green(1, at=f"{day}T03:16:00Z")]
    w = world(("morningWatch", t("09:06", day)), runs=runs, jobs={"1": "skipped"}, holidays=HOLIDAYS)
    assert w["mails"] == [] and w["calls"] == []
    assert len(world(("morningWatch", t("09:06", day)), runs=runs, jobs={"1": "skipped"})["mails"]) == 1       # list not readable: said, not silent


def test_p8_4_the_job_that_makes_the_list_keeps_its_name():
    """The timer asks GitHub for the job named `run` (real runs of 30 Dec 2026: gate, run, on-failure)."""
    import yaml
    jobs = yaml.safe_load((REPO / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8"))["jobs"]
    assert "run" in jobs and "name" not in jobs["run"]
    assert re.search(r"j\.name === 'run' && j\.conclusion === 'success'", (REPO / ".github" / "scripts" / "outside_timer.gs").read_text(encoding="utf-8"))


def test_p8_4_the_runbook_says_when_to_turn_the_switch():
    a = (REPO / "README.md").read_text(encoding="utf-8").split("**Back to the old times")[1][:700]
    assert "after 15:30" in a and "never in the morning of a trading day" in a
