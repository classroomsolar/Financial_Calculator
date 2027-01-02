"""D261 (Jay, 1 Jan 2027): a busy morning. (1) the newspaper reader asks at every tick and has a chain of five free models; (2) the live prices at
09:20 are tried until 10:00; (3) the health check names BS or FE that is in Drive but not read in full. SYNTHETIC data only."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_audit_1_step_9 import morning  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GS = (ROOT / "tools" / "apps_script" / "gemini_reader.gs").read_text(encoding="utf-8")
CHAIN = r"""
const BUSY = {code: 503, body: {error: {message: 'This model is currently experiencing high demand. Please try again later.'}}};
const five = (o) => mk(Object.assign({}, o, {props: Object.assign({GEMINI_MORE_MODELS: 'm3, models/m4,m5'}, (o || {}).props || {})}));
const asked = (e) => e.generateCalls.map(c => c.model);
const perModel = (e) => asked(e).reduce((n, m) => (n[m] = (n[m] || 0) + 1, n), {});
"""
M1, M2 = "synthetic-model", "synthetic-backup"


def go(tmp_path, body):
    return morning(tmp_path, CHAIN + body)


# ---------------------------------------------------------------- the reader
def test_all_busy_from_0730_to_0900_asks_every_model_at_every_tick_inside_the_budget(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: () => BUSY}); delete e.props.DAILY_REQUEST_BUDGET; both(e); const c = H.load(GS, e), at = {};
const s = await go(e, c, h => { at[h] = e.generateCalls.length; });
return {n: perModel(e), at, state: s.state, end: s.papers.map(p => [p.status, p.reason_code]), last: e.clock.hhmm, budget: s.budget, used: s.requests_used};
""")
    assert r["n"] == dict.fromkeys([M1, M2, "m3", "m4", "m5"], 18) and r["used"] == 90 <= r["budget"]
    ticks = sorted(r["at"])
    assert ticks[0] == "07:30" and [r["at"][t] for t in ticks if t <= "08:55"] == [5 * i for i in range(18)]
    assert all(code == "GEMINI_BUSY" for _, code in r["end"])


def test_four_busy_and_the_fifth_reads_the_papers_in_the_first_tick(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => i.model === 'm5' ? null : BUSY}); both(e); const c = H.load(GS, e); await tick(e, c); const one = asked(e).slice();
const s = await go(e, c); return {one, end: st(s), by: manifest(e).blocks_by_model, facts: facts(e, 'BS 31-12-2026.pdf').blocks.map(b => b.model), all: asked(e), time: e.clock.hhmm};
""")
    assert r["one"] == [M1, M2, "m3", "m4", "m5", "m5"]
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["by"] == {"m5": 4} and r["facts"] == ["m5", "m5"]       # its pages are named
    assert r["all"][6:] == [M1, M2, "m3", "m4", "m5", "m5"]                         # the weakest is asked last again in the next tick


def test_the_reader_stays_with_any_other_model_that_answers(tmp_path):
    r = go(tmp_path, r"""
const e = five({gemini: (n, i) => [MAIN, 'synthetic-backup'].indexOf(i.model) >= 0 ? BUSY : null}); both(e); const s = await go(e, H.load(GS, e));
return {all: asked(e), end: st(s)};
""".replace("MAIN", "'synthetic-model'"))
    assert r["all"] == [M1, M2, "m3", "m3", "m3", "m3"] and r["end"] == {"BS": "READ", "FE": "READ"}


def test_a_timeout_ends_the_run_and_the_next_tick_asks_the_next_model(tmp_path):
    """One timeout takes up to 175 s: one a tick, so a whole morning of them stays under the runtime cap."""
    r = go(tmp_path, r"""
const e = five(), real = e.globals.UrlFetchApp.fetch;
e.globals.UrlFetchApp.fetch = (u, o) => { const m = u.match(/models\/([^:]+):generateContent/); if (!m) return real(u, o); e.generateCalls.push({model: m[1]}); throw new Error('Timeout: ' + u); };
both(e); const s = await go(e, H.load(GS, e)); return {all: asked(e), status: st(s)};
""")
    assert r["all"][:6] == [M1, M2, "m3", "m4", "m5", M1] and len(r["all"]) == 19       # 07:30 to 09:00
    assert 19 * 175 < int(re.search(r"DAILY_RUNTIME_CAP_S = (\d+)", GS).group(1))


def test_a_model_the_key_may_not_use_costs_no_tick_and_no_try(tmp_path):
    r = go(tmp_path, r"""
const gone = {code: 404, body: {error: {message: 'models/x is not found for API version v1beta'}}};
const spent = {code: 429, body: {error: {message: 'Quota exceeded: GenerateRequestsPerDayPerProjectPerModel-FreeTier'}}};
const e = five({gemini: (n, i) => ({'synthetic-model': BUSY, 'synthetic-backup': gone, m3: spent, m4: BUSY})[i.model] || null}); both(e); const c = H.load(GS, e);
await tick(e, c); const one = asked(e).slice(), s = await go(e, c);
return {one, off: Object.keys(s.off).sort(), end: st(s), tries: s.papers.map(p => p.blocks.map(b => b.attempts)), n: perModel(e)};
""")
    assert r["one"] == [M1, M2, "m3", "m4", "m5", "m5"] and r["off"] == ["m3", M2]
    assert r["end"] == {"BS": "READ", "FE": "READ"} and r["tries"] == [[1, 1], [1, 1]] and r["n"][M2] == r["n"]["m3"] == 1


def test_the_old_set_keeps_its_waits(tmp_path):
    r = go(tmp_path, r"""
const e = five({dayTimes: 'old', hhmm: '09:40', gemini: () => BUSY}); both(e); const c = H.load(GS, e), at = [];
for (let i = 0; i < 12; i++) { const n = e.generateCalls.length; await tick(e, c); if (e.generateCalls.length > n) at.push(e.clock.hhmm); e.clock.hhmm = hhmmPlus(e.clock.hhmm, 5); }
return at;
""")
    assert r == ["09:40", "09:45", "09:55", "10:10", "10:25"]


@pytest.mark.parametrize("props,want", [
    ({}, ["gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]),
    ({"GEMINI_MORE_MODELS": "none"}, ["gemini-helium", "gemini-4-hydrogen"]), ({"GEMINI_BACKUP_MODEL": "none"}, ["gemini-helium"]),
    ({"GEMINI_MORE_MODELS": "a, models/b ,gemini-helium"}, ["gemini-helium", "gemini-4-hydrogen", "a", "b"])])
def test_the_chain_needs_no_new_setting(tmp_path, props, want):
    import json
    r = go(tmp_path, r"""
const e = mk(); delete e.props.GEMINI_BACKUP_MODEL; delete e.props.GEMINI_MORE_MODELS; Object.assign(e.props, {GEMINI_MODEL: 'gemini-helium'}, %s);
const c = H.load(GS, e); c.checkSetup(); return {models: c.config_().models, log: e.logs.filter(l => /asked after them/.test(l))};
""" % json.dumps(props))
    assert r["models"] == want and len(r["log"]) == 1


def test_the_health_mail_may_use_the_last_model_of_the_chain():
    """gemini-3.5-flash-lite has 500 free requests a day, so health_summary.gs needs no new paste; it still refuses the first two."""
    assert re.search(r"DEFAULT_MORE_MODELS = '[^']*gemini-3\.5-flash-lite'", GS)
    assert "SUMMARY_MODEL    Value gemini-3.5-flash-lite" in (ROOT / "tools" / "apps_script" / "health_summary.gs").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the live prices at 09:20
import datetime as dt  # noqa: E402
import json  # noqa: E402

import decision_helpers as H  # noqa: E402
import run_daily  # noqa: E402
from decision import live_quotes  # noqa: E402
from ops import day_times, health_report as hr, open_check as oc  # noqa: E402
from sources import net  # noqa: E402
from sources.nse_mcp import McpError  # noqa: E402
from test_open_check import EARLY, OPEN, WF, early, quotes, source  # noqa: E402,F401 - early is a fixture


def at(hhmm):
    return dt.datetime.combine(OPEN.date(), dt.time.fromisoformat(hhmm), H.IST)


@pytest.fixture()
def listed(early, tmp_path, monkeypatch):  # noqa: F811
    f = tmp_path / "latest.json"
    f.write_text(json.dumps(early))
    monkeypatch.setattr(run_daily, "publish_gate", lambda doc: ([], []))
    monkeypatch.setattr(oc.time, "sleep", lambda s: None)
    monkeypatch.setattr(oc, "PAUSE_S", 0)
    return f, lambda hhmm: oc.main(["run", "--file", str(f), "--now", at(hhmm).isoformat(), "--store", str(tmp_path / "no")])


def down(monkeypatch, error="HttpError : failed after 2 attempts (HTTP 503)"):
    monkeypatch.setattr(live_quotes, "fetch_bulk", lambda syms, cfg: {"quotes": {}, "missing": {}, "calls": 0, "error": f"cm-market MCP not reachable: {error}"})
    monkeypatch.setattr(live_quotes, "fetch", lambda syms, cfg: {s: {"error": error} for s in syms})


def test_no_price_is_asked_again_until_ten_and_nothing_is_written_before(listed, early, monkeypatch, capsys):  # noqa: F811
    f, run = listed
    before = f.read_bytes()
    down(monkeypatch)
    for hhmm in ("09:20", "09:59"):
        assert run(hhmm) == 0 and f.read_bytes() == before
        out = capsys.readouterr().out
        assert "\nagain=true\nchanged=false" in out and f"\nseconds={oc.AGAIN_S}\n" in out and "HTTP 503" in out
    source(monkeypatch, quotes(early, ts="2026-12-07 09:24:40"))
    assert run("09:25") == 0 and "changed=true" in capsys.readouterr().out
    assert json.loads(f.read_text())["todays_list"]["live_guard"]["status"] == "CHECKED"


def test_at_ten_the_list_says_why_there_is_no_price(listed, monkeypatch, capsys):
    f, run = listed
    down(monkeypatch)
    assert run("10:00") == 0 and "changed=true" in capsys.readouterr().out
    d = json.loads(f.read_text())
    assert d["todays_list"]["live_guard"]["status"] == "NOT_CHECKED" and "HTTP 503" in d["live_prices"]["reason"]


def test_the_job_starts_the_check_again_on_the_newest_list():
    step = WF.split("- name: Take the prices and publish")[1]
    assert step.index("git fetch -q origin main") < step.index("open_check.py run") < step.index("grep -qx 'changed=true'") < step.index("git push -q origin HEAD:main") < step.index("grep -qx 'again=true'")
    assert re.search(r"again=true' /tmp/open_check\.txt \|\| exit 0\n\s+i=0; sleep ", step)        # what came is published first (last audit 1, LA02-1)
    for name in ("early", "old"):
        t = day_times.load(name=name)
        assert t["open_check"] < t["open_check_until"] == dt.time(10, 0)
    from ops.schedule_guard import READER_RUN_FROM
    minutes = 60 * (10 - READER_RUN_FROM.hour) - READER_RUN_FROM.minute
    assert minutes + 15 <= int(re.search(r"timeout-minutes: (\d+)", WF).group(1))


@pytest.mark.parametrize("e,want", [
    (net.HttpError("https://mcp.nseindia.in/cmmkt/mcp: failed after 2 attempts (HTTP 503)"), "HttpError failed after 2 attempts (HTTP 503)"),
    (net.HttpError("https://mcp.nseindia.in/cmmkt/mcp: failed after 2 attempts (TimeoutError: The read operation timed out)"), "TimeoutError: The read operation timed out"),
    (McpError("HTTP 404"), "McpError HTTP 404"), (ValueError(), "ValueError"), (OSError(2, "No such file", "/home/runner/x/y.json"), "No such file")])
def test_the_reason_keeps_what_the_server_said_and_no_address(e, want):
    got = live_quotes.why(e)
    assert want in got and "http" not in got.replace("HttpError", "") and "/home" not in got and len(got) < 100


def test_a_failed_start_carries_the_reason_into_the_list():
    class Down:
        def initialize(self):
            raise net.HttpError("https://mcp.nseindia.in/cmmkt/mcp: failed after 2 attempts (HTTP 502)")
    assert live_quotes.fetch_bulk(["AAA"], {}, client=Down())["error"].endswith("(HTTP 502)")
    assert live_quotes.fetch(["AAA"], {}, client=Down())["AAA"]["error"].endswith("(HTTP 502)")


# ---------------------------------------------------------------- the health check
def papers(day="2026-12-31", **status):
    rows = {"FE": ("Financial Express", "READ", 30, 30), "BS": ("Business Standard", "READ", 20, 20), **status}
    return {"newspapers": {"date": day, "papers": [dict(zip(("paper", "name", "status", "pages_read", "pages_total"), (k, *v))) for k, v in rows.items()]}}


@pytest.mark.parametrize("fe,not_read,text", [
    (("Financial Express", "FAILED", 0, None), ["FE"], "WARNING Financial Express of 2026-12-31 was in Drive but not read in full: 0 of an unknown number of pages"),
    (("Financial Express", "PARTIAL", 12, 30), ["FE"], "12 of 30 pages"), (("Financial Express", "READ", 30, 30), [], None),
    (("Financial Express", "MISSING", 0, None), [], None)])
def test_a_main_paper_not_read_in_full_is_named(fe, not_read, text):
    now = dt.datetime(2026, 12, 31, 9, 45, tzinfo=H.IST)
    got = hr.main_papers_read(papers(FE=fe), now)
    assert got["not_read"] == not_read and len(got["notes"]) == (1 if text else 0) and (not text or text in got["notes"][0])
    assert got["not_in_drive"] == (["FE"] if fe[1] == "MISSING" else [])                     # in the record, no reminder in the e-mail
    for doc, t in ((papers(FE=fe), now.replace(hour=9, minute=10)), (papers("2026-12-30", FE=fe), now), ({}, now), (None, now)):
        assert hr.main_papers_read(doc, t) == {"not_read": [], "not_in_drive": [], "notes": []}          # reading has just ended; yesterday's list; no list


def test_et_and_mint_are_never_asked_for():
    now = dt.datetime(2026, 12, 31, 9, 45, tzinfo=H.IST)
    assert hr.main_papers_read(papers(ET=("Economic Times", "MISSING", 0, None), Mint=("Mint", "FAILED", 0, 22)), now)["notes"] == []
