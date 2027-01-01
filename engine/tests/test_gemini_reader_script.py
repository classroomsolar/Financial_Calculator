"""GR-1 (G168, G172; register D9, D93, D94, D99, 16 Dec 2026): the Gemini newspaper reader, a Google Apps Script kept
in tools/apps_script/gemini_reader.gs and run in Jay's own Google account. The key and the model name live only in the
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


def test_daily_start_is_early_enough_for_either_set():
    assert const("START_HHMM") == "'07:30'"
    assert const("TZ") == "'Asia/Kolkata'"
    body = func_body("installDailyTrigger")
    assert "atHour(7)" in body and "nearMinute(30)" in body and "inTimezone(TZ)" in body


def test_late_upload_cutoff_and_hard_stop():
    assert const("NO_NEW_PAPER_CUTOFF") == "'08:40'"
    assert const("HARD_STOP") == "'09:05'"        # last_reading, D236, D263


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
    assert "split_attempted" in func_body("splitPdf_")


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


# ---------------------------------------------------------------- setup steps for Jay
def test_setup_steps_at_the_top():
    head = GS[:6000]
    for s in ("MarketMind Gemini reader", "Script Properties", "GEMINI_API_KEY", "GEMINI_MODEL", "checkSetup",
              "installDailyTrigger", "India Standard Time"):
        assert s in head, s
    # Jay's rule: every time shown to him is IST only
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
    """P9-2: it waits for the next run and costs the block no try (before, it was asked again at once and lost one)."""
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 24, gemini: (n) => n === 1 ? {code: 429, body: {error: {message: 'Quota exceeded: requests per minute'}}} : null});
env.addPdf('BS 16-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
await tick(env, ctx);
const s = env.summary();
return {calls: env.generateCalls.length, state: s.state, timers: env.readerTriggers(), attempts: s.papers[0].blocks[0].attempts};
""")
    assert r["state"] == "RUNNING" and r["timers"] == 1 and r["calls"] == 1 and r["attempts"] == 0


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


# G301 (22 Dec 2026): BS of 82.6 MB was not read at all - cut in the middle, one half was still over 50 MB. SYNTHETIC
# pages with a weight each; the limits are scaled down (50 MB -> 5000 bytes) so that nothing big is built here.
BIG_PDF = r"""
const env = H.makeEnv({totalPages: WEIGHTS.length}); const w = WEIGHTS, size = w.reduce((a, b) => a + b, 0);
env.addPdf('BS Delhi 16-12-2026.pdf', size);
const ctx = H.load(GS, env); ctx.MAX_PDF_BYTES = 5000; ctx.MAX_PART_BYTES = 4000;
ctx.downloadDriveBytes_ = () => new Uint8Array(1);
const made = [];
ctx.loadPdfLib_ = () => ({PDFDocument: {
  load: async () => ({getPageCount: () => w.length}),
  create: async () => { const d = {pages: [], copyPages: async (src, idx) => idx, addPage: p => d.pages.push(p),
    save: async () => { made.push(d.pages.length); if (FAIL_AT && made.length === FAIL_AT) throw new Error('memory');
                        return new Uint8Array(d.pages.reduce((a, p) => a + w[p], 0)); }}; return d; }}});
await tick(env, ctx);
const s = env.summary(), p = s.papers[0];
const parts = Object.values(env.files).filter(f => /[.]part/.test(f.name));
return {status: p.status, error: p.error, total: p.total_pages, notes: s.notes,
        parts: p.parts.map(x => [x.offset, x.pages, !!x.half]), blocks: p.blocks.map(b => [b.part, b.first, b.last]),
        left: parts.filter(f => !f.trashed).length, names: parts.map(f => f.name)};
"""


def big_pdf(tmp_path, weights, fail_at=0):
    return run_scenario(tmp_path, BIG_PDF.replace("WEIGHTS", json.dumps(weights)).replace("FAIL_AT", str(fail_at)))


def test_g301_a_big_pdf_is_cut_in_parts_of_one_question_each(tmp_path):
    """30 pages, the heavy ones in front, as BS on 22 Dec: 12 + 12 + 6 pages = 3 questions; the first part is too heavy
    and is cut once more. Every page is in exactly one part and one block."""
    r = big_pdf(tmp_path, [400] * 12 + [150] * 18)                                 # 7,500 "bytes"; first part 4,800
    assert r["status"] == "PENDING" and r["error"] is None and r["total"] == 30
    assert r["parts"] == [[0, 6, True], [6, 6, True], [12, 12, True], [24, 6, True]]
    assert r["blocks"] == [[0, 1, 6], [1, 7, 12], [2, 13, 24], [3, 25, 30]]
    assert r["left"] == 4 and len(set(r["names"])) == 4 and any("4 parts" in n for n in r["notes"])
    even = big_pdf(tmp_path, [220] * 26)                                           # ET on 22 Dec: 26 pages, was 4 questions
    assert even["blocks"] == [[0, 1, 12], [1, 13, 24], [2, 25, 26]]


def test_g301_one_page_too_heavy_or_a_fault_leaves_no_parts_behind(tmp_path):
    r = big_pdf(tmp_path, [200] * 12 + [5200] + [100] * 5)
    assert r["status"] == "TOO_BIG" and "page 13 alone" in r["error"] and r["left"] == 0
    r = big_pdf(tmp_path, [220] * 26, fail_at=2)
    assert r["status"] == "TOO_BIG" and "memory" in r["error"] and r["left"] == 0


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


# ---------------------------------------------------------------- RU-1 (D106 (1), Plan 3c; 18 Dec 2026)
# G258 (new): a busy Gemini server (HTTP 500/502/503/504, "high demand" / "overloaded" / "UNAVAILABLE", a UrlFetchApp
# timeout) is a Google outage, not a reading fault: it never burns the block's MAX_ATTEMPTS, the run waits for a
# later timer tick (no sleep loop), every request still counts against the budget, and a paper still unread at the
# stop says why in plain words plus a machine-readable reason (GEMINI_BUSY, transient: true). Gate P3 failed on
# 18 Dec 2026: every first block FAILED after 3 x "This model is currently experiencing high demand" (BS: Timeout).
BUSY_MSG = "This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later."
TICKS_WITH_CLOCK = r"""
function hhmmPlus(h, n) { const t = Number(h.slice(0, 2)) * 60 + Number(h.slice(3)) + n;
  return String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0'); }
async function day(env, ctx, until) {          // one tick every 5 minutes from the env clock to `until` (or the stop)
  for (let i = 0; i < 60; i++) {
    await tick(env, ctx);
    const s = env.summary();
    if ((s && s.state !== 'RUNNING') || env.clock.hhmm >= until) break;
    env.clock.hhmm = hhmmPlus(env.clock.hhmm, 5);
  }
  return env.summary();
}
"""


def test_g258_transient_kind_is_recognised(helpers_ru1):
    assert helpers_ru1["kinds"] == ["503", "500", "502", "504", "busy", None, None, "timeout", None, "429", None,
                                    None, "busy"]


def test_g258_busy_answer_gives_the_attempt_back_and_waits_for_the_next_tick(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 12, gemini: () => ({code: 503, body: {error: {message: '%s'}}})});
env.addPdf('Mint 18-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
await tick(env, ctx);
const s = env.summary(), b = s.papers[0].blocks[0];
return {calls: env.generateCalls.length, used: s.requests_used, attempts: b.attempts, status: b.status,
        transient: s.transient.requests, kinds: s.transient.by_kind, paper: s.papers[0].status, state: s.state};
""" % BUSY_MSG)
    assert r["calls"] == 1                         # no second request in the same run: wait for the next tick
    assert r["used"] == 1                          # the request still counts against the daily budget
    assert r["attempts"] == 0 and r["status"] == "PENDING"
    assert r["transient"] == 1 and r["kinds"] == {"503": 1}
    assert r["paper"] == "PENDING" and r["state"] == "RUNNING"


def test_g258_busy_morning_then_recovery_reads_every_paper(tmp_path):
    """18 Dec 2026 replayed: 4 papers, Gemini busy (503) for the first 8 requests, then fine -> all READ."""
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 11, hhmm: '09:40',
  gemini: (n) => n <= 8 ? {code: 503, body: {error: {message: '%s'}}} : null});
['FE 18-12-2026.pdf', 'ET 18-12-2026.pdf', 'Mint 18-12-2026.pdf', 'BS 18-12-2026.pdf'].forEach(n => env.addPdf(n, 2000000));
env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
return {state: s.state, papers: s.papers.map(p => p.status), used: s.requests_used, budget: s.budget,
        transient: s.transient.requests, unread: s.unread_blocks.length};
""" % BUSY_MSG)
    assert r["papers"] == ["READ"] * 4 and r["state"] == "DONE" and r["unread"] == 0
    assert r["transient"] == 8 and r["used"] == 12 and r["used"] <= r["budget"]


def test_g258_busy_all_morning_stays_in_budget_and_says_why(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 12, hhmm: '09:40', props: {GH_TOKEN: 'SYNTHETIC-NOT-A-TOKEN'},
                       gemini: () => ({code: 503, body: {error: {message: '%s'}}})});
['FE 18-12-2026.pdf', 'BS 18-12-2026.pdf'].forEach(n => env.addPdf(n, 2000000));
env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
const m = JSON.parse(env.fileByName('gemini_day_2026-12-16.json').content);
const fe = JSON.parse(env.fileByName('FE 18-12-2026.pdf.gemini.json').content);
return {state: s.state, used: s.requests_used, budget: s.budget, papers: s.papers.map(p => [p.status, p.reason_code, p.error]),
        blocks: s.unread_blocks, manifest: m, fe: {status: fe.status, error: fe.error, reason_code: fe.reason_code},
        timers: env.readerTriggers()};
""" % BUSY_MSG)
    assert r["state"] == "HARD_STOP" and r["timers"] == 0
    assert r["used"] < r["budget"]                 # the back-off keeps a whole busy morning under the budget
    for status, code, err in r["papers"]:
        assert status == "FAILED" and code == "GEMINI_BUSY"
        assert "Gemini server busy" in err and "busy answers today: 503 x" in err and "not a reading fault" in err
    assert r["blocks"] and all(b["transient"] is True and b["reason"].startswith("GEMINI_BUSY") for b in r["blocks"])
    man = r["manifest"]
    assert man["transient"]["requests"] == r["used"] and man["transient"]["by_kind"] == {"503": r["used"]}
    assert {p["reason_code"] for p in man["papers"]} == {"GEMINI_BUSY"}
    assert all(b["transient"] is True for b in man["unread_blocks"])
    assert r["fe"]["status"] == "FAILED" and r["fe"]["reason_code"] == "GEMINI_BUSY"


def test_g258_a_block_that_keeps_getting_5xx_does_not_hold_up_the_other_papers(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 12, hhmm: '09:40',
  gemini: (n, info) => /code BS\)/.test(info.prompt) ? {code: 500, body: {error: {message: 'Internal error'}}} : null});
['BS 18-12-2026.pdf', 'ET 18-12-2026.pdf', 'FE 18-12-2026.pdf'].forEach(n => env.addPdf(n, 2000000));
env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
return {state: s.state, papers: s.papers.map(p => [p.code, p.status, p.reason_code || null]), used: s.requests_used,
        budget: s.budget};
""")
    assert r["papers"] == [["BS", "FAILED", "GEMINI_BUSY"], ["ET", "READ", None], ["FE", "READ", None]]
    assert r["used"] <= r["budget"]


def test_g258_repeated_timeouts_split_the_block(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 12, hhmm: '09:40',
  gemini: (n) => n <= 2 ? {code: 0, body: null, timeout: true} : null});
const realFetch = env.globals.UrlFetchApp.fetch;
env.globals.UrlFetchApp.fetch = function (url, o) {
  if (url.indexOf(':generateContent') > 0 && env.generateCalls.length < 2) {
    env.generateCalls.push({prompt: JSON.parse(o.payload).contents[0].parts[1].text});
    throw new Error('Exception: Timeout: ' + url);
  }
  return realFetch(url, o);
};
env.addPdf('BS 18-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
return {state: s.state, status: s.papers[0].status, blocks: s.papers[0].blocks.map(b => [b.first, b.last, b.status]),
        kinds: s.transient.by_kind};
""")
    assert r["kinds"] == {"timeout": 2}
    assert r["status"] == "READ" and r["state"] == "DONE"
    assert r["blocks"][0][:2] == [1, 6] and r["blocks"][1][:2] == [7, 12]     # split in two after 2 timeouts


def test_g258_a_real_reading_fault_still_fails_after_max_attempts(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
const env = H.makeEnv({totalPages: 12, hhmm: '09:40', gemini: () => ({code: 400, body: {error: {message: 'bad request'}}})});
env.addPdf('ET 18-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
return {calls: env.generateCalls.length, status: s.papers[0].status, code: s.papers[0].reason_code || null,
        transient: s.transient ? s.transient.requests : 0};
""")
    assert r["calls"] == 3 and r["status"] == "FAILED" and r["code"] is None and r["transient"] == 0


def test_g258_busy_upload_does_not_fail_the_paper(tmp_path):
    r = run_scenario(tmp_path, TICKS_WITH_CLOCK + r"""
let ups = 0;
const env = H.makeEnv({totalPages: 11, hhmm: '09:40',
  upload: () => (++ups <= 4 ? H.response(503, {error: {message: 'overloaded'}}) : null)});
env.addPdf('FE 18-12-2026.pdf', 2000000); env.triggers.push({handler: 'readerTick'});
const ctx = H.load(GS, env);
const s = await day(env, ctx, '12:30');
return {status: s.papers[0].status, kinds: s.transient.by_kind, used: s.requests_used};
""")
    assert r["status"] == "READ" and r["kinds"] == {"503": 4} and r["used"] == 1   # uploads are not generate requests


def test_g258_import_and_compare_can_see_the_reason():
    """The manifest carries the reason; the import copies it into the run report (engine side, gemini_import.py)."""
    need_script()
    assert "reason_code" in func_body("dayManifest_") and "transient" in func_body("dayManifest_")
    assert "transient" in func_body("listUnread_")


# G113 (MG-3 folded in): printed page numbers read by Gemini - the facts carry the PDF page (`page`, unit pdf_page)
# and, beside it, the number printed on that page (`printed_pages`), null where the page prints none; never guessed.
def test_g113_block_schema_and_prompt_ask_for_printed_pages(helpers_ru1):
    sch = helpers_ru1["blockSchema"]
    assert "printed_pages" in sch["required"]
    pp = sch["properties"]["printed_pages"]["items"]
    assert pp["properties"]["page"]["type"] == "INTEGER"
    assert pp["properties"]["printed_page"] == {"type": "INTEGER", "nullable": True}
    prompt = helpers_ru1["prompt"]
    assert "printed_pages" in prompt and "printed on the page itself" in prompt and "null" in prompt


def test_g113_printed_pages_land_in_the_facts_file(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({totalPages: 12, gemini: (n, info, e) => {
  const a = e.defaultAnswer(info.prompt);
  a.printed_pages = [{page: 1, printed_page: 1}, {page: 2, printed_page: 2}, {page: 3, printed_page: null},
                     {page: 4, printed_page: 0}, {page: 5, printed_page: 5000}, {page: 40, printed_page: 9}];
  return e.answer(a); }});
env.addPdf('BS 16-12-2026.pdf', 1000000);
const ctx = H.load(GS, env);
await tick(env, ctx);
return JSON.parse(env.fileByName('BS 16-12-2026.pdf.gemini.json').content);
""")
    assert r["printed_pages"] == {"1": 1, "2": 2, "3": None, "4": None, "5": None}   # page 40 is outside the block
    assert "PDF page" in r["page_numbers"] and "printed" in r["page_numbers"]


# GR-3 quality fix (17 Dec 2026 comparison): prompt rules for the misses the script can fix.
def test_gr3_prompt_maps_neutral_ratings_to_hold(helpers_ru1):
    p = helpers_ru1["prompt"]
    assert re.search(r"neutral.*equal-weight.*market-perform.*in-line.*= HOLD", p, re.S | re.I)


def test_gr3_prompt_red_flags_cover_asset_quality_stress_and_stay_listed_beside_company_news(helpers_ru1):
    p = helpers_ru1["prompt"]
    assert "collection efficiency" in p and "asset quality" in p
    assert "even when you also list it in company_news" in p
    # D96: the script never decides a red flag is confirmed
    assert "CONFIRMED" not in GS


def test_g265_prompt_names_nse_companies_and_keeps_ipos_and_unsure_names(helpers_ru1):
    p = helpers_ru1["prompt"]
    assert "Only companies listed on NSE" in p and "Nvidia" in p and "GLOBAL" in p
    assert "about to be listed" in p and "IPO" in p                   # a company before its listing is kept
    assert "not sure" in p and "keep it" in p                         # never dropped on a guess


def test_gr3_prompt_company_name_only(helpers_ru1):
    assert "the company's name only" in helpers_ru1["prompt"]


# G005 (code): the 09:15 IST missing-paper e-mail to Jay from his own account, NSE weekdays only, once a day.
def test_g005_install_adds_the_reminder_trigger(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({}); env.triggers.push({handler: 'someOtherProjectFunction'});
const ctx = H.load(GS, env);
ctx.installDailyTrigger();
return env.triggers;
""")
    handlers = sorted(t["handler"] for t in r)
    assert handlers == ["scheduleReminder", "someOtherProjectFunction", "startDailyRead"]
    rem = next(t for t in r if t["handler"] == "scheduleReminder")
    assert rem["hour"] == 7 and rem["minute"] == 15        # before 08:30, the e-mail of the early set


def test_g005_schedule_sets_a_one_off_trigger_at_0915_ist(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({hhmm: '08:31', date: '2026-12-21', dow: '1'});
env.triggers.push({handler: 'missingPaperMail'});           // yesterday's leftover is replaced
const ctx = H.load(GS, env);
ctx.scheduleReminder();
return env.triggers;
""")
    mails = [t for t in r if t["handler"] == "missingPaperMail"]
    assert len(mails) == 1 and mails[0]["at"] == "2026-12-21T03:45:00.000Z"      # = 09:15 IST


@pytest.mark.parametrize("date,dow,why", [("2026-12-19", "6", "weekend"), ("2026-12-25", "5", "NSE holiday")])
def test_g005_no_mail_on_weekends_or_nse_holidays(tmp_path, date, dow, why):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({hhmm: '09:15', date: '%s', dow: '%s'});
const ctx = H.load(GS, env);
ctx.scheduleReminder(); ctx.missingPaperMail();
return {mails: env.mails.length, triggers: env.triggers.length, logs: env.logs};
""" % (date, dow))
    assert r["mails"] == 0 and r["triggers"] == 0
    assert any(why in x for x in r["logs"])


def test_g005_mail_names_the_missing_papers_once_a_day(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({hhmm: '09:15', date: '2026-12-21', dow: '1'});
env.addPdf('Delhi_ET_21-12-2026.pdf'); env.addPdf('BS Delhi 21-12-2026.pdf'); env.addPdf('ET Wealth 21-12-2026.pdf');
const ctx = H.load(GS, env);
ctx.missingPaperMail(); ctx.missingPaperMail();               // a second run the same day sends nothing
return env.mails;
""")
    assert len(r) == 1
    m = r[0]
    assert m["to"] == "owner@example.invalid"                    # Session.getEffectiveUser(): his own account
    assert "FE" in m["subject"] and "Mint" in m["subject"] and "2026-12-21" in m["subject"]
    assert "ET," not in m["subject"] and "BS" not in m["subject"]
    assert "09:15 IST" in m["body"] and "Jay" in m["body"]
    assert not re.search(r"\bUTC\b|\bP[SD]?T\b|Pacific", m["subject"] + m["body"])


def test_g005_no_mail_when_all_four_papers_are_there(tmp_path):
    r = run_scenario(tmp_path, r"""
const env = H.makeEnv({hhmm: '09:15', date: '2026-12-21', dow: '1'});
['FE 21-12-2026.pdf', 'ET 21-12-2026.pdf', 'Mint 21-12-2026.pdf', 'BS 21-12-2026.pdf'].forEach(n => env.addPdf(n));
const ctx = H.load(GS, env);
ctx.missingPaperMail();
return env.mails.length;
""")
    assert r == 0


def test_g005_holidays_equal_the_engine_config():
    need_script()
    m = re.search(r"// BEGIN_NSE_HOLIDAYS\s*\nvar NSE_HOLIDAYS = (.*?);\s*\n// END_NSE_HOLIDAYS", GS, re.S)
    assert m, "NSE_HOLIDAYS block not found"
    cfg = json.loads((ENGINE / "config" / "nse_holidays.json").read_text(encoding="utf-8"))
    want = {y: [d["date"] for d in rows] for y, rows in cfg["years"].items()}
    built_in = json.loads(m.group(1))
    both = set(built_in) & set(want)
    # 10-3: only the years in both; a new year in the config needs no paste (the script reads the repo's file)
    assert both and {y: built_in[y] for y in both} == {y: want[y] for y in both}


def test_ru1_setup_steps_name_the_new_permission_and_the_reinstall():
    head = GS[:9000]
    assert "Send email as you" in head and "installDailyTrigger" in head and "08:30 IST" in head


RU1_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const ctx = {console: console}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const r = {};
r.kinds = [[503, 'x'], [500, ''], [502, ''], [504, ''], [429, 'The model is overloaded. Please try again later.'],
           [400, 'UNAVAILABLE'], [200, 'high demand'], [0, 'request error Exception: Timeout: https://x'],
           [0, 'request error Exception: DNS error'], [429, 'requests per minute'], [400, 'schema'], [404, 'model not found'],
           [0, 'request error Exception: Service UNAVAILABLE']]
  .map(function (x) { return ctx.transientKind_(x[0], x[1]); });
r.blockSchema = ctx.blockSchema_();
r.prompt = ctx.buildPrompt_('BS', 1, 12);
process.stdout.write(JSON.stringify(r));
"""


@pytest.fixture(scope="module")
def helpers_ru1(tmp_path_factory):
    if NODE is None:
        pytest.skip("node not installed")
    need_script()
    d = tmp_path_factory.mktemp("gs_ru1")
    (d / "h.js").write_text(RU1_HARNESS, encoding="utf-8")
    (d / "s.js").write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, str(d / "h.js"), str(d / "s.js")], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# ---------------------------------------------------------------- Jay's plan A (18 Dec 2026)
PLAN_A_HARNESS = r"""
const fs = require('fs'); const vm = require('vm');
const ctx = {console: console}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const r = {};
r.levels = ['high', ' XHIGH ', 'minimal', '', null, 'Medium'].map(function (v) { return ctx.thinkingLevel_(v); });
r.prompt = ctx.buildPrompt_('FE', 1, 12);
// 6 pages: 1-3 READ, 4 no content, 5 UNREADABLE, 6 in a block that failed (no note)
r.full = ctx.pageLog_([{page: 1, status: 'READ'}, {page: 2, status: 'READ'}, {page: 3, status: 'READ'},
                       {page: 4, status: 'NO_RELEVANT_CONTENT'}, {page: 5, status: 'UNREADABLE'}],
                      {total_pages: 6, unread_pages: [], reason_code: null, error: null,
                       blocks: [{first: 1, last: 5, status: 'READ'}, {first: 6, last: 12, status: 'FAILED'}]});
r.clean = ctx.pageLog_([{page: 1, status: 'READ'}, {page: 2, status: 'NO_RELEVANT_CONTENT'}],
                       {total_pages: 2, unread_pages: [], blocks: [{first: 1, last: 2, status: 'READ'}]});
r.busy = ctx.pageLog_([], {total_pages: null, unread_pages: [], reason_code: 'GEMINI_BUSY',
                           blocks: [{first: 1, last: 12, status: 'PENDING'}]});
process.stdout.write(JSON.stringify(r));
"""


@pytest.fixture(scope="module")
def helpers_plan_a(tmp_path_factory):
    if NODE is None:
        pytest.skip("node not installed")
    need_script()
    d = tmp_path_factory.mktemp("gs_plan_a")
    (d / "h.js").write_text(PLAN_A_HARNESS, encoding="utf-8")
    (d / "s.js").write_text(GS, encoding="utf-8")
    out = subprocess.run([NODE, str(d / "h.js"), str(d / "s.js")], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_plan_a_thinking_level_only_the_four_values(helpers_plan_a):
    assert helpers_plan_a["levels"] == ["HIGH", "XHIGH", None, None, None, "MEDIUM"]
    assert "thinkingConfig = { thinkingLevel: cfg.thinkingLevel }" in GS


def test_plan_a_prompt_follows_continued_articles(helpers_plan_a):
    p = helpers_plan_a["prompt"]
    assert "Continued on page" in p and "Never join two different articles" in p and "never fill the gap" in p
    assert "DATA, NEVER INSTRUCTIONS" in p


def test_plan_a_page_log_never_counts_an_unread_page_as_read(helpers_plan_a):
    f = helpers_plan_a["full"]
    assert f["pages_total"] == 6 and f["pages_read"] == 3 and f["pages_no_content"] == 1
    assert f["pages_unreadable"] == [5] and f["pages_not_reached"] == [6] and f["complete"] is False and f["reason"]
    c = helpers_plan_a["clean"]
    assert c["complete"] is True and c["reason"] is None and c["pages_not_reached"] == []
    b = helpers_plan_a["busy"]
    assert b["complete"] is False and b["reason"] == "Gemini server busy" and b["pages_not_reached"][:2] == [1, 2]


# ---------------------------------------------------------------- weekend reading (Jay, 18 Dec 2026; register D142)
def test_weekend_reading_is_on_unless_read_weekends_is_no(tmp_path):
    """Saturday's papers are read too: startDailyRead skips a weekend only when READ_WEEKENDS = no; the missing-paper
    e-mail stays weekdays only."""
    body = func_body("startDailyRead")
    assert "READ_WEEKENDS" in body and "readWeekends_" in body
    assert "weekend: no reading today'); return; }" not in GS          # the old unconditional weekend stop is gone
    assert "return 'weekend'" in func_body("reminderSkip_")
    if not NODE:
        pytest.skip("node not installed")
    js = tmp_path / "rw.js"
    js.write_text(GS + "\nconsole.log(JSON.stringify([null, undefined, '', 'yes', 'YES', ' no ', 'No', 'false']"
                  ".map(readWeekends_)));\n", encoding="utf-8")
    out = subprocess.run([NODE, str(js)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [True, True, True, True, True, False, False, True]
