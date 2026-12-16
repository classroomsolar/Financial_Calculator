"""GR-1 (G168, G172; register D9, D93, D94, D99, 16 Dec 2026): the Gemini newspaper reader, a Google Apps Script kept
in tools/apps_script/gemini_reader.gs and run in Sir's own Google account. The key and the model name live only in the
script's Script Properties. These tests read the script text; where node is installed they also check its syntax and
run its pure helpers in a node vm (no Apps Script, Drive or Gemini call). The live proof is the 3-weekday test."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(REPO))
from engine.news import validate  # noqa: E402

GS_PATH = REPO / "tools" / "apps_script" / "gemini_reader.gs"
GS = GS_PATH.read_text(encoding="utf-8") if GS_PATH.exists() else ""
READER_CFG = json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8"))
NODE = shutil.which("node")


def need_script():
    assert GS, "tools/apps_script/gemini_reader.gs is missing"


def const(name):
    need_script()
    m = re.search(r"^var\s+" + name + r"\s*=\s*([^;]+);", GS, re.M)
    assert m, f"constant {name} not found"
    return m.group(1).strip()


def func_body(name):
    need_script()
    m = re.search(r"^function\s+" + re.escape(name) + r"\s*\([^)]*\)\s*\{", GS, re.M)
    assert m, f"function {name} not found"
    depth, i = 0, m.end() - 1
    for j in range(i, len(GS)):
        if GS[j] == "{":
            depth += 1
        elif GS[j] == "}":
            depth -= 1
            if depth == 0:
                return GS[m.end():j]
    raise AssertionError(f"function {name} not closed")


# ---------------------------------------------------------------- keys and secrets (D9, D93)
def test_script_holds_no_key_or_token():
    need_script()
    assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", GS)
    assert not re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_", GS)
    assert "?key=" not in GS and not re.search(r"https://[^\s'\"]*[?&]key=", GS)


def test_key_and_model_come_from_script_properties():
    need_script()
    assert "PropertiesService.getScriptProperties()" in GS
    assert "'GEMINI_API_KEY'" in GS and "'GEMINI_MODEL'" in GS


def test_key_is_sent_only_in_the_api_key_header():
    need_script()
    assert "'x-goog-api-key'" in GS
    # the key variable is never glued into a URL
    assert not re.search(r"\+\s*(?:apiKey|key)\s*\+|['\"]&key|['\"]\?key", GS)


def test_secret_scan_passes_on_the_script():
    need_script()
    out = subprocess.run([sys.executable, str(ENGINE / "ops" / "secret_scan.py"), str(GS_PATH)],
                         capture_output=True, text=True, cwd=REPO)
    assert out.returncode == 0, out.stdout + out.stderr


# ---------------------------------------------------------------- timing and limits (D94)
def test_timer_runs_every_five_minutes():
    assert "everyMinutes(5)" in func_body("startDailyRead")


def test_daily_start_is_0940_ist():
    assert const("START_HHMM") == "'09:40'"
    assert const("TZ") == "'Asia/Kolkata'"
    body = func_body("installDailyTrigger")
    assert "atHour(9)" in body and "nearMinute(40)" in body and "inTimezone(TZ)" in body


def test_late_upload_cutoff_and_hard_stop():
    assert const("NO_NEW_PAPER_CUTOFF") == "'10:20'"
    assert const("HARD_STOP") == "'12:30'"


def test_daily_request_budget_default_18_and_used_in_stop_check():
    assert const("DEFAULT_DAILY_REQUEST_BUDGET") == "18"
    assert "'DAILY_REQUEST_BUDGET'" in GS
    body = func_body("readerTick")
    assert "requests_used" in body and "BUDGET_USED" in body


def test_at_most_two_blocks_a_run_of_twelve_pages():
    assert const("MAX_BLOCKS_PER_RUN") == "2"
    assert const("PAGES_PER_BLOCK") == "12"
    assert "MAX_BLOCKS_PER_RUN" in func_body("readerTick")


def test_runtime_guards():
    assert const("RUN_LIMIT_MS") == "330000"
    assert const("DAILY_RUNTIME_CAP_S") == "4200"
    assert "RUNTIME_CAP" in GS
    assert "timeoutSeconds" in GS
    assert "LockService.getScriptLock()" in func_body("readerTick")


def test_fifty_mb_limit_and_too_big_path():
    assert re.fullmatch(r"50\s*\*\s*1000\s*\*\s*1000", const("MAX_PDF_BYTES"))
    assert "'TOO_BIG'" in GS
    assert "split_attempted" in func_body("splitInTwo_") or "split_attempted" in GS


def test_pdf_lib_is_pinned_and_integrity_checked():
    assert "https://cdn.jsdelivr.net/npm/pdf-lib@1.17.1/dist/pdf-lib.min.js" in GS
    assert "0f9a5cad07941f0826586c94e089d89b918c46e5c17cf2d5a3c6f666e3bc694f" in GS
    assert "Utilities.DigestAlgorithm.SHA_256" in GS


# ---------------------------------------------------------------- the timer stops itself, touches only its own triggers
def test_stop_timer_deletes_the_reader_tick_triggers():
    body = func_body("stopTimer_")
    assert "deleteTrigger" in body and "readerTick" in body


def test_install_deletes_only_its_own_triggers():
    body = func_body("installDailyTrigger")
    assert "getHandlerFunction" in body
    assert "startDailyRead" in body and "readerTick" in body


def test_stop_reasons_all_named():
    need_script()
    for s in ("DONE", "BUDGET_USED", "HARD_STOP", "RUNTIME_CAP", "NO_PAPERS", "CONFIG_MISSING"):
        assert f"'{s}'" in GS, s


def test_unread_blocks_are_listed_in_the_summary():
    need_script()
    assert "unread_blocks" in func_body("stopTimer_") or "unread_blocks" in func_body("listUnread_")
    assert "gemini_summary_" in GS and ".gemini.json" in GS


# ---------------------------------------------------------------- shared with the engine config and schema
def test_folder_id_default_matches_news_reader_config():
    assert const("DEFAULT_DRIVE_FOLDER_ID") == "'" + READER_CFG["session"]["drive_folder_id"] + "'"


def test_paper_patterns_match_news_reader_config():
    need_script()
    for code, p in READER_CFG["papers"].items():
        for pat in p["patterns"]:
            assert json.dumps(pat) in GS or ("'" + pat + "'") in GS or ("/" + pat + "/i") in GS, (code, pat)


def to_gemini(s):
    """engine/news/schema.json (JSON Schema) -> the OpenAPI subset Gemini's responseSchema takes."""
    t = s.get("type")
    out = {}
    if isinstance(t, list):
        base = [x for x in t if x != "null"][0]
        out["type"] = base.upper()
        if "null" in t:
            out["nullable"] = True
    else:
        out["type"] = t.upper()
    if "enum" in s:
        out["enum"] = [x for x in s["enum"] if x is not None]
    if out["type"] == "OBJECT":
        out["properties"] = {k: to_gemini(v) for k, v in s["properties"].items()}
        out["required"] = list(s.get("required", []))
    if out["type"] == "ARRAY":
        out["items"] = to_gemini(s["items"])
    return out


def chunk_schema_in_script():
    need_script()
    m = re.search(r"// BEGIN_CHUNK_SCHEMA\s*\nvar CHUNK_SCHEMA = (.*?);\s*\n// END_CHUNK_SCHEMA", GS, re.S)
    assert m, "CHUNK_SCHEMA block not found"
    return json.loads(m.group(1))


def test_chunk_schema_equals_the_engine_ai_chunk():
    chunk = validate.inline("ai_chunk")
    chunk = {k: v for k, v in chunk.items() if k != "properties"} | {
        "properties": {k: v for k, v in chunk["properties"].items() if k != "verify"}}
    chunk["required"] = [r for r in chunk["required"] if r != "verify"]
    assert chunk_schema_in_script() == to_gemini(chunk)


# ---------------------------------------------------------------- setup steps for Sir
def test_setup_steps_at_the_top():
    head = GS[:6000]
    for s in ("MarketMind Gemini reader", "Script Properties", "GEMINI_API_KEY", "GEMINI_MODEL", "checkSetup",
              "installDailyTrigger", "India Standard Time"):
        assert s in head, s
    # Sir's rule: every time shown to him is IST only
    assert "IST" in head and "Pacific" not in head and not re.search(r"\bP[SD]?T\b|\bUTC\b", head)


# ---------------------------------------------------------------- node: syntax and the pure helpers
@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_node_syntax_check(tmp_path):
    need_script()
    f = tmp_path / "gemini_reader.js"
    f.write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, "--check", str(f)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const ctx = {console: console}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const r = {};
const names = ['BS Delhi 16-12-2026.pdf', 'ET Wealth 16-12-2026.pdf', 'Economic Times 16-12-2026.pdf',
               'Mint 16-12-2026.pdf', 'some magazine.pdf', 'FE 16-12-2026.pdf', 'Another weekly.pdf'];
const files = names.map(function (n, i) { return {name: n, id: 'id' + i, size: 1000}; });
const ordered = ctx.assignCodes_(ctx.orderPapers_(files));
r.order = ordered.map(function (p) { return p.name; });
r.codes = ordered.map(function (p) { return p.code; });
r.fileIndex = ordered.map(function (p) { return p.file_index; });
r.classify = ['ET Wealth 16-12-2026.pdf', 'Business Standard.pdf', 'random.pdf'].map(ctx.classifyPaper_);
r.plan30 = ctx.planBlocks_(30, 0);
r.plan5off = ctx.planBlocks_(5, 20);
r.missing = ctx.missingPages_(1, 6, [{page: 1, status: 'READ'}, {page: 3, status: 'NO_RELEVANT_CONTENT'},
                                       {page: 4, status: 'UNREADABLE'}, {page: 6, status: 'READ'}]);
const long = Array.from({length: 55}, function (_, i) { return 'w' + i; }).join(' ');
r.trim = ctx.trimSummary_(long).split(/\s+/).length;
r.trimShort = ctx.trimSummary_('two words');
r.trimNull = ctx.trimSummary_(null);
r.perDay = [ctx.isPerDayQuota_('Quota exceeded for metric generate_content_free_tier_requests, limit PerDay'),
            ctx.isPerDayQuota_('Quota exceeded: requests per minute'),
            ctx.isPerDayQuota_('limit: GenerateRequestsPerDayPerProjectPerModel-FreeTier')];
r.hh = [ctx.hhmmAtLeast_('09:39', '09:40'), ctx.hhmmAtLeast_('09:40', '09:40'), ctx.hhmmAtLeast_('10:21', '10:20')];
const a = {page_notes: [{page: 1, status: 'READ'}], market_views: [], views: [], stock_calls: [{page: 1}],
           company_news: [], red_flags: [], macro_figures: []};
const b = {page_notes: [{page: 2, status: 'READ'}], market_views: [], views: [], stock_calls: [{page: 2}],
           company_news: [{page: 2}], red_flags: [], macro_figures: []};
const m = ctx.mergeChunk_(a, b);
r.merged = [m.page_notes.length, m.stock_calls.length, m.company_news.length];
const summary = {papers: [
  {code: 'BS', status: 'READ', blocks: [{first: 1, last: 12, status: 'READ'}]},
  {code: 'ET', status: 'PENDING', blocks: [{first: 1, last: 12, status: 'READ'}, {first: 13, last: 24, status: 'PENDING', attempts: 1}]},
  {code: 'ET', status: 'PENDING', blocks: [{first: 1, last: 12, status: 'PENDING', attempts: 0}]}]};
const w = ctx.nextWork_(summary);
r.next = w ? [w.paperIndex, w.blockIndex] : null;
r.nextDone = ctx.nextWork_({papers: [{code: 'BS', status: 'READ', blocks: [{first: 1, last: 5, status: 'READ'}]}]});
process.stdout.write(JSON.stringify(r));
"""


@pytest.fixture(scope="module")
def helpers(tmp_path_factory):
    if NODE is None:
        pytest.skip("node not installed")
    need_script()
    d = tmp_path_factory.mktemp("gs")
    (d / "h.js").write_text(HARNESS, encoding="utf-8")
    (d / "s.js").write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, str(d / "h.js"), str(d / "s.js")], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_main_papers_first_unknown_next_supplements_last(helpers):
    o = helpers["order"]
    for main in ("BS Delhi 16-12-2026.pdf", "Economic Times 16-12-2026.pdf", "FE 16-12-2026.pdf",
                 "Mint 16-12-2026.pdf"):
        assert o.index(main) < o.index("Another weekly.pdf")
    assert o.index("Another weekly.pdf") < o.index("ET Wealth 16-12-2026.pdf")
    assert o.index("some magazine.pdf") == len(o) - 1 or o.index("some magazine.pdf") > o.index("Mint 16-12-2026.pdf")


def test_codes_follow_contract_c1(helpers):
    codes = dict(zip(helpers["order"], helpers["codes"]))
    assert codes["BS Delhi 16-12-2026.pdf"] == "BS"
    assert codes["Economic Times 16-12-2026.pdf"] == "ET"
    assert codes["FE 16-12-2026.pdf"] == "FE"
    assert codes["Mint 16-12-2026.pdf"] == "Mint"
    assert codes["ET Wealth 16-12-2026.pdf"] == "ET"          # a supplement of a main paper keeps its code
    assert codes["Another weekly.pdf"] == "MAG1"
    assert codes["some magazine.pdf"] == "MAG2"
    idx = dict(zip(helpers["order"], helpers["fileIndex"]))
    assert idx["Economic Times 16-12-2026.pdf"] == 1 and idx["ET Wealth 16-12-2026.pdf"] == 2


def test_classify_paper(helpers):
    et_wealth, bs, rnd = helpers["classify"]
    assert et_wealth["code"] == "ET" and et_wealth["supplement"] is True
    assert bs["code"] == "BS" and bs["supplement"] is False
    assert rnd["code"] is None


def test_plan_blocks_of_twelve(helpers):
    assert helpers["plan30"] == [{"first": 1, "last": 12}, {"first": 13, "last": 24}, {"first": 25, "last": 30}]
    assert helpers["plan5off"] == [{"first": 21, "last": 25}]


def test_missing_pages_are_listed(helpers):
    assert helpers["missing"] == [2, 4, 5]          # UNREADABLE is not read; absent pages are unread


def test_summary_trimmed_to_forty_words(helpers):
    assert helpers["trim"] == 40
    assert helpers["trimShort"] == "two words"
    assert helpers["trimNull"] is None


def test_per_day_quota_detected(helpers):
    assert helpers["perDay"] == [True, False, True]


def test_hhmm_compare(helpers):
    assert helpers["hh"] == [False, True, True]


def test_merge_chunk_and_next_work(helpers):
    assert helpers["merged"] == [2, 2, 1]
    assert helpers["next"] == [1, 1]
    assert helpers["nextDone"] is None


# ---------------------------------------------------------------- GR-2 hook (D95, D100): share view-only, dispatch
def test_gr2_token_comes_from_script_properties_only():
    need_script()
    assert "getProperty('GH_TOKEN')" in GS
    assert "'Bearer ' + token" in GS
    assert "api.github.com/repos/classroomsolar/financial_calculator/actions/workflows/" in GS
    assert "var IMPORT_WORKFLOW = 'gemini_import.yml';" in GS and "IMPORT_WORKFLOW + '/dispatches'" in GS
    assert "ref: 'main'" in GS


def test_gr2_files_are_shared_view_only_by_link():
    need_script()
    assert "setSharing(DriveApp.Access.ANYONE_WITH_LINK, DriveApp.Permission.VIEW)" in GS
    assert "Permission.EDIT" not in GS and "Permission.COMMENT" not in GS
    body = func_body("sharePaperFile_")
    assert "setSharing" in body


def test_gr2_facts_file_carries_no_pdf_file_id():
    need_script()
    body = func_body("writePaperOutput_")
    assert "doc.file_id =" not in body and "delete doc.file_id" in body


def test_gr2_dispatch_happens_once_when_the_timer_stops():
    need_script()
    assert "sendToEngine_(folder, s)" in func_body("stopTimer_")
    send = func_body("sendToEngine_")
    assert "s.dispatch && s.dispatch.ok" in send                     # once a day
    assert "manifest_id" in send and "date: s.date" in send
    assert "s.dispatch = null" in func_body("restartToday")           # a re-read sends again


def test_gr2_setup_steps_name_gh_token():
    need_script()
    assert "GH_TOKEN" in GS[:6000] and "Actions" in GS[:6000]


GR2_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const ctx = {console: console}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const s = {date: '2026-12-16', state: 'DONE', model: 'm', requests_used: 7, budget: 18, notes: ['n1'],
  unread_blocks: [{code: 'ET', file: 'ET.pdf', first: 13, last: 24, reason: 'BUDGET_USED'}],
  papers: [{code: 'BS', file_index: 1, file_name: 'BS.pdf', file_id: 'PDFID1', status: 'READ', error: null,
            total_pages: 12, output_file_id: 'OUT1', parts: [{file_id: 'PDFID1', gemini_uri: 'https://x/files/abc'}]},
           {code: 'ET', file_index: 1, file_name: 'ET.pdf', file_id: 'PDFID2', status: 'TOO_BIG', error: 'too big',
            total_pages: null, output_file_id: null, parts: []}]};
const m = ctx.dayManifest_(s);
process.stdout.write(JSON.stringify(m));
"""


def test_gr2_day_manifest_has_no_pdf_ids_or_upload_links(tmp_path):
    if NODE is None:
        pytest.skip("node not installed")
    need_script()
    (tmp_path / "h.js").write_text(GR2_HARNESS, encoding="utf-8")
    (tmp_path / "s.js").write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, str(tmp_path / "h.js"), str(tmp_path / "s.js")], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    m = json.loads(out.stdout)
    assert m["kind"] == "gemini_day_manifest" and m["date"] == "2026-12-16" and m["state"] == "DONE"
    assert [p["facts_file_id"] for p in m["papers"]] == ["OUT1", None]
    assert m["papers"][1]["status"] == "TOO_BIG" and m["unread_blocks"][0]["first"] == 13
    text = out.stdout
    assert "PDFID" not in text and "gemini_uri" not in text and "https://x/files" not in text


# ---------------------------------------------------------------- Check 2: behaviour tests in a node vm
# AR-N41: readerTick / readBlock_ run against stubbed Drive, UrlFetchApp, PropertiesService, ScriptApp, LockService
# and Utilities (engine/tests/gs_harness/apps_script_env.js), so a broken request count, block cap, budget or per-day
# 429 stop fails a test (the earlier tests read only the script text). AR-N42: the split path and stopTimer_.
# AR-N37: normaliseChunk_ applies the import's copy and length rules before the facts file is written or shared.
ENV_JS = ENGINE / "tests" / "gs_harness" / "apps_script_env.js"
SCENARIO_HEAD = r"""
const H = require(process.argv[2]);
const GS = require('fs').readFileSync(process.argv[3], 'utf8');
function tick(env, ctx) { return Promise.resolve(ctx.readerTick()); }
async function ticks(env, ctx, max) {
  for (let i = 0; i < max; i++) { await tick(env, ctx); const s = env.summary(); if (s && s.state !== 'RUNNING') break; }
  return env.summary();
}
"""


def run_scenario(tmp_path, body):
    if NODE is None:
        pytest.skip("node not installed")
    need_script()
    js = SCENARIO_HEAD + "(async function () {\n" + body + "\n})().then(function (r) { process.stdout.write(JSON.stringify(r)); }," \
        " function (e) { process.stderr.write(String((e && e.stack) || e)); process.exit(1); });\n"
    (tmp_path / "scenario.js").write_text(js, encoding="utf-8")
    (tmp_path / "s.js").write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, str(tmp_path / "scenario.js"), str(ENV_JS), str(tmp_path / "s.js")],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout)


def test_ar_n41_one_tick_sends_two_blocks_and_counts_each_before_sending(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 60}); env.addPdf('BS Delhi 16-12-2026.pdf', 2000000);
const ctx = H.load(GS, env);
await tick(env, ctx);
const s = env.summary();
return {calls: env.generateCalls.length, saved: env.generateCalls.map(c => c.savedRequestsUsed),
        used: s.requests_used, state: s.state, read: s.papers[0].blocks.filter(b => b.status === 'READ').length,
        locks: env.locks};
""")
    assert r["calls"] == 2                       # MAX_BLOCKS_PER_RUN: 60 pages = 5 blocks, only 2 a run
    assert r["used"] == 2 and r["read"] == 2
    assert r["saved"] == [1, 2]                  # D99 (4): counted and SAVED before the request is sent
    assert r["state"] == "RUNNING" and r["locks"] == 1


def test_ar_n41_read_block_counts_the_request_first(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 12}); env.addPdf('FE 16-12-2026.pdf', 1000000);
const ctx = H.load(GS, env);
const cfg = ctx.config_(), folder = ctx.DriveApp.getFolderById(cfg.folderId);
const s = ctx.newSummary_('2026-12-16', cfg);
ctx.mergeNewFiles_(s, ctx.listTodaysPdfs_(folder, '2026-12-16'));
const w = ctx.nextWork_(s), paper = s.papers[w.paperIndex];
const prep = ctx.preparePaper_(folder, s, paper, w, cfg);
const out = ctx.readBlock_(folder, s, paper, w, cfg, Date.now());
return {prep: prep.state, used: s.requests_used, saved: env.generateCalls[0].savedRequestsUsed,
        block: paper.blocks[0].status, attempts: paper.blocks[0].attempts, out: out};
""")
    assert r["prep"] == "READY" and r["used"] == 1 and r["saved"] == 1
    assert r["block"] == "READ" and r["attempts"] == 1 and r["out"] == {"perDay": False, "config": False}


@pytest.mark.parametrize("budget,pages,expect", [(3, 120, 3), (None, 300, 18)])
def test_ar_n41_daily_budget_is_never_passed(tmp_path, budget, pages, expect):
    props = "{DAILY_REQUEST_BUDGET: '%d'}" % budget if budget else "{}"
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: %d, props: %s}); env.addPdf('ET 16-12-2026.pdf', 3000000);
env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await ticks(env, ctx, 40);
return {calls: env.generateCalls.length, used: s.requests_used, budget: s.budget, state: s.state,
        unread: s.unread_blocks.length, timers: env.readerTriggers()};
""" % (pages, props))
    assert r["budget"] == expect and r["calls"] == expect and r["used"] == expect
    assert r["state"] == "BUDGET_USED" and r["unread"] > 0 and r["timers"] == 0


def test_ar_n41_per_day_429_stops_the_day_at_once(tmp_path):
    r = run_scenario(tmp_path, r"""
const msg = 'Quota exceeded for metric: generate_content_free_tier_requests, limit: GenerateRequestsPerDayPerProjectPerModel-FreeTier';
const env = H.makeEnv({totalPages: 60, gemini: () => ({code: 429, body: {error: {message: msg}}})});
env.addPdf('Mint 16-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
await tick(env, ctx);
const s = env.summary();
return {calls: env.generateCalls.length, state: s.state, timers: env.readerTriggers(), unread: s.unread_blocks.length,
        paper: s.papers[0].status};
""")
    assert r["calls"] == 1 and r["state"] == "BUDGET_USED" and r["timers"] == 0
    assert r["unread"] >= 1 and r["paper"] == "FAILED"


def test_ar_n41_per_minute_429_does_not_stop_the_day(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 24, gemini: (n) => n === 1 ? {code: 429, body: {error: {message: 'Quota exceeded: requests per minute'}}} : null});
env.addPdf('BS 16-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
await tick(env, ctx);
const s = env.summary();
return {calls: env.generateCalls.length, state: s.state, timers: env.readerTriggers()};
""")
    assert r["state"] == "RUNNING" and r["timers"] == 1 and r["calls"] == 2


# ---------------------------------------------------------------- AR-N42: split failures keep their real cause
SPLIT_HEAD = r"""
const env = H.makeEnv(OPTS); env.addPdf('ET Wealth 16-12-2026.pdf', 60 * 1000 * 1000);
const ctx = H.load(GS, env);
const calls = []; const real = ctx.markTooBig_;
ctx.markTooBig_ = function (folder, s, paper, why) { calls.push(why); return real(folder, s, paper, why); };
let rejected = null;
try { await tick(env, ctx); } catch (e) { rejected = String(e); }
const s = env.summary();
return {calls: calls, rejected: rejected, status: s.papers[0].status, error: s.papers[0].error, locks: env.locks,
        generate: env.generateCalls.length};
"""


@pytest.mark.parametrize("opts,cause", [
    ("{}", "pdf-lib download HTTP 404"),
    ("{pdfLib: () => H.response(200, 'not the pinned file')}", "SHA-256"),
])
def test_ar_n42_early_split_failure_records_the_real_cause(tmp_path, opts, cause):
    r = run_scenario(tmp_path, SPLIT_HEAD.replace("OPTS", opts))
    assert r["rejected"] is None
    assert len(r["calls"]) == 1 and cause in r["calls"][0]
    assert r["status"] == "TOO_BIG" and cause in r["error"]
    assert r["locks"] == 1 and r["generate"] == 0


def test_ar_n42_drive_download_error_records_the_real_cause(tmp_path):
    body = SPLIT_HEAD.replace("OPTS", "{}").replace(
        "const calls = [];", "ctx.loadPdfLib_ = function () { return {PDFDocument: {}}; };\nconst calls = [];")
    r = run_scenario(tmp_path, body)
    assert r["rejected"] is None
    assert len(r["calls"]) == 1 and "Drive download HTTP 403" in r["calls"][0]
    assert r["status"] == "TOO_BIG"


STOP_SPLIT = r"""
const env = H.makeEnv({}); const orig = env.addPdf('ET Wealth 16-12-2026.pdf', 60 * 1000 * 1000);
const h1 = env.addPdf('ET Wealth 16-12-2026.pdf.part1of2.pdf', 30000000);
const h2 = env.addPdf('ET Wealth 16-12-2026.pdf.part2of2.pdf', 30000000);
const ctx = H.load(GS, env);
const cfg = ctx.config_(), folder = ctx.DriveApp.getFolderById(cfg.folderId);
const s = ctx.newSummary_('2026-12-16', cfg);
s.papers.push({file_id: orig, file_name: 'ET Wealth 16-12-2026.pdf', size_bytes: 60000000, code: 'ET', file_index: 2,
  status: 'PENDING', total_pages: 40, split_attempted: true, split_done: true, unread_pages: [], output_file_id: null,
  error: null, parts: [{file_id: h1, offset: 0, pages: 20, half: true}, {file_id: h2, offset: 20, pages: 20, half: true}],
  blocks: [{part: 0, first: 1, last: 12, status: 'READ', attempts: 1}, {part: 0, first: 13, last: 20, status: 'PENDING', attempts: 0},
           {part: 1, first: 21, last: 32, status: 'PENDING', attempts: 0}, {part: 1, first: 33, last: 40, status: 'PENDING', attempts: 0}]});
ctx.saveSummary_(folder, s);
ctx.stopTimer_('BUDGET_USED', folder, s);
const r = {h1: env.files[h1].trashed === true, h2: env.files[h2].trashed === true, orig: !!env.files[orig].trashed,
           status: env.summary().papers[0].status};
"""


def test_ar_n42_stop_timer_trashes_the_halves_of_a_pending_split(tmp_path):
    r = run_scenario(tmp_path, STOP_SPLIT + "return r;")
    assert r == {"h1": True, "h2": True, "orig": False, "status": "PARTIAL"}


def test_ar_n42_restart_today_takes_the_halves_back_from_the_trash(tmp_path):
    r = run_scenario(tmp_path, STOP_SPLIT + r"""
env.clock.hhmm = '09:30';                         // before 09:40: the restarted tick does no work
ctx.restartToday();
const s2 = env.summary();
return {before: r, h1: !!env.files[h1].trashed, h2: !!env.files[h2].trashed, status: s2.papers[0].status};
""")
    assert r["before"]["h1"] and r["before"]["h2"]
    assert r["h1"] is False and r["h2"] is False and r["status"] == "PENDING"


# ---------------------------------------------------------------- AR-N37: copy and length rules before sharing
def ai_defs():
    return {"market_views": "ai_market_view", "views": "ai_view", "stock_calls": "ai_stock_call",
            "company_news": "ai_company_news", "red_flags": "ai_red_flag", "macro_figures": "ai_macro_figure"}


def text_limits_in_script():
    need_script()
    m = re.search(r"// BEGIN_TEXT_LIMITS\s*\nvar TEXT_MAX = (.*?);\s*\n// END_TEXT_LIMITS", GS, re.S)
    assert m, "TEXT_MAX block not found"
    return json.loads(m.group(1))


def test_ar_n37_text_limits_equal_the_engine_schema():
    want = {}
    for k, d in ai_defs().items():
        props = validate.inline(d)["properties"]
        want[k] = {f: p["maxLength"] for f, p in props.items() if "maxLength" in p}
    assert text_limits_in_script() == want
    # every string field of the schema has a limit (nothing Gemini writes is unbounded)
    for k, d in ai_defs().items():
        for f, p in validate.inline(d)["properties"].items():
            t = p.get("type")
            if (t == "string" or (isinstance(t, list) and "string" in t)) and "enum" not in p:
                assert f in want[k], (k, f)


def test_ar_n37_copy_rule_numbers_equal_the_import():
    from engine.news import gemini_import as gi
    assert int(const("MAX_RUN_WORDS")) == READER_CFG["copy_check"]["max_run_words"] == 12
    assert int(const("MAX_SUMMARY_WORDS")) == READER_CFG["copy_check"]["max_summary_words"] == 40
    assert json.loads(const("SHORT_FIELDS").replace("'", '"')) == list(gi.SHORT_REQUIRED)


QUOTE20 = 'He said "' + " ".join(f"q{i}" for i in range(20)) + '" today.'
LONG_SUMMARY = " ".join("abcdefghijk" for _ in range(60))
NORMALISE = r"""
const env = H.makeEnv({}); const ctx = H.load(GS, env);
const data = JSON.parse(process.env.GR_CHUNK);
const out = ctx.normaliseChunk_(data, 0, 1, 12);
return out;
"""


def ar_n37_chunk():
    sc = {"page": 3, "company_text": "C" * 150, "ticker_text": "TICKERTOOLONGFORTHESCHEMA", "action_text": QUOTE20,
          "action": "BUY", "entry_text": QUOTE20, "target_text": "Rs 905", "stop_loss_text": None,
          "horizon_text": "x" * 90, "expert_name": "E" * 99, "firm": "F" * 130, "call_type": "technical",
          "summary": QUOTE20, "notes": "a field the schema does not have: " + "z " * 300}
    mv = {"page": 4, "market_text": "Nifty", "stance": "BULLISH", "levels_text": "L" * 300, "horizon_text": None,
          "expert_name": None, "firm": None, "summary": LONG_SUMMARY}
    rf = {"page": 5, "company_text": "Synthetic Co", "ticker_text": None, "type": "other", "other_text": QUOTE20,
          "below_investment_grade_or_default": None, "alleged_by_regulator": None, "summary": "Own words."}
    mf = {"page": 6, "name": "N" * 120, "value_text": "4.1% " * 20, "unit_text": "u" * 50, "period_text": "p" * 50,
          "summary": None}
    v = {"page": 7, "kind": "SECTOR", "subject_text": "S" * 140, "stance": "MIXED", "horizon_text": None,
         "expert_name": None, "firm": None, "summary": "fine"}
    cn = {"page": 8, "company_text": "Co", "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
          "summary": "fine"}
    return {"page_notes": [{"page": p, "status": "READ"} for p in range(1, 13)], "market_views": [mv], "views": [v],
            "stock_calls": [sc], "company_news": [cn], "red_flags": [rf], "macro_figures": [mf]}


def test_ar_n37_normalised_chunk_is_within_every_limit(tmp_path, monkeypatch):
    from engine.news import facts, gemini_import as gi
    monkeypatch.setenv("GR_CHUNK", json.dumps(ar_n37_chunk()))
    r = run_scenario(tmp_path, NORMALISE)
    ch = r["chunk"]
    sc, mv, rf, mf = ch["stock_calls"][0], ch["market_views"][0], ch["red_flags"][0], ch["macro_figures"][0]
    assert sc["summary"] is None                                   # a quoted run of 20 words: summary removed
    assert sc["action_text"].split() == QUOTE20.split()[:12]       # a short required field: cut to 12 words
    assert sc["entry_text"] is None                                # another field with a long quote: removed
    assert rf["other_text"] is None
    assert "notes" not in sc                                       # no field outside the schema is written
    assert len(sc["company_text"]) == 100 and len(sc["firm"]) == 100 and len(sc["ticker_text"]) <= 20
    assert len(mv["levels_text"]) <= 160 and len(mv["summary"].split()) <= 40 and len(mv["summary"]) <= 400
    assert len(mf["name"]) <= 100 and len(mf["value_text"]) <= 40 and len(mf["unit_text"]) <= 40
    assert len(ch["views"][0]["subject_text"]) <= 100
    # defence in depth: the import's own checks still run and now find nothing to drop or cut
    kept, drops, _ = facts.check_chunk(ch, 1, 12)
    assert drops == [] and sum(len(v) for v in kept.values()) == 6
    for kind in kept:
        for it in kept[kind]:
            cc = gi.copy_check(dict(it), READER_CFG["copy_check"])
            assert "shortened" not in (cc["detail"] or "") and "trimmed" not in (cc["detail"] or "")
            assert cc["status"] in ("NO_PAPER_TEXT", "NO_SUMMARY")


def test_ar_n37_facts_file_in_drive_holds_no_long_quote(tmp_path):
    r = run_scenario(tmp_path, r"""
const q = 'said "' + Array.from({length: 20}, (_, i) => 'q' + i).join(' ') + '" today';
const env = H.makeEnv({totalPages: 12, gemini: (n, info, e) => {
  const a = e.defaultAnswer(info.prompt);
  a.company_news = [{page: 2, company_text: 'Synthetic Co', ticker_text: null, category: 'OTHER', sentiment: 'NEUTRAL', summary: q}];
  return e.answer(a); }});
env.addPdf('BS 16-12-2026.pdf', 1000000);
const ctx = H.load(GS, env);
await tick(env, ctx);
const f = env.fileByName('BS 16-12-2026.pdf.gemini.json');
return {doc: JSON.parse(f.content), raw: f.content};
""")
    assert r["doc"]["chunk"]["company_news"][0]["summary"] is None
    assert "q13" not in r["raw"]
