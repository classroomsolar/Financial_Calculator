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
