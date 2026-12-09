"""Headless browser check for website v4 (Step 2C acceptance; run by CI job "website" since the audit of
9 Dec 2026, WEB-04: .github/workflows/ci.yml pins the Playwright version, which pins the Chromium build).

Usage (from the repo root):
    pip install playwright==<the version pinned in ci.yml> && python -m playwright install chromium   (or pass --chrome PATH)
    python website/tests/playwright_check.py [--chrome /usr/bin/google-chrome] [--shots /tmp/shots]
        [--latest engine/reports/latest_dry_run.json] [--pad-history 500]

--latest serves that file as data/latest.json (e.g. the engine's dry-run 2.1 output) instead of the
committed one; --pad-history N adds SYNTHETIC copies to its price_history until it holds N symbols
(about 1.5 MB at 500), to prove the page loads a full-size file without blocking. With a 2.1 file that
has every section, Auto mode must show no SAMPLE badge outside My Portfolio (SAMPLE holdings).

For each viewport (390x844 and 1440x900), each data mode (Auto, Sample only) and each of the
9 pages it checks:
  * no horizontal overflow: document scrollWidth <= clientWidth
  * no "undefined", "NaN", "[object Object]" or bare "null" in the page text (Learn's glossary text excepted)
  * zero console errors and zero page errors (CSP violations show up as console errors)
  * zero requests to any host other than the local test server
  * every data-term in the rendered page has a glossary entry, and every data-term element is
    covered by an "i" button (its own, its <select>'s for an <option>, or its column header's
    for a table cell)
It also runs the shared vectors (website/data/test_vectors.json) through the page's own
window.WealthCore, checks the "i" popover (opens, focus inside, Tab trapped, Esc closes and
returns focus), and loads the SAMPLE files through the page's own button. Screenshots go to
--shots (local only, never committed). Uses SYNTHETIC/SAMPLE data only.

Added by the audit of 9 Dec 2026 (batch 2):
  * RENDERED NUMBERS: in Sample only mode with the SAMPLE holdings, the four My Portfolio tiles must show
    exactly the rupee texts this script works out by itself from sample_holdings_SYNTHETIC.csv and
    sample_latest_2_1.json (catches a wrong number that still renders, e.g. every rupee x 10).
  * MISSING SECTIONS (WEB-05): the same file served with market_outlook null and algo removed must say
    "not available today" and show no SAMPLE badge and no SAMPLE text on Today, Algo signals and Experts.
  * FRESHNESS (WEB-02): an evening file read the next morning and a Saturday weekly file read on Monday show
    no stale banner; a file two sessions old does.
  * ?today= TEST HOOK (WEB-15): ignored on a host name that is not localhost / 127.0.0.1.
  * the in-page vector run now includes algo_sizing and every batch-2 vector group.
  * the "i" button's tap area is at least 24 x 24 px (WEB-18).
"""
from __future__ import annotations

import argparse
import csv
import functools
import http.server
import json
import re
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1]
PAGES = ["today", "portfolio", "planner", "rankings", "algo", "stock", "experts", "performance", "learn"]
VIEWPORTS = [(390, 844), (1440, 900)]
TODAY = "2026-12-07"   # fixed date so the run is repeatable (the page reads ?today=)
SECTIONS_21 = ["freshness", "market_outlook", "actions", "sector_views", "red_flags", "newspapers", "newspaper_views",
               "scorecard", "scorecard_rules", "sell_rules", "tax_constants", "price_history"]
AVOID_EFFECT = "Avoid new buys; if you hold it: sell at the next open (D22c)"
# Text each page must show (Step 3C: engine codes, quality fields, call types, red-flag effect).
# Sample-only mode uses the SAMPLE file; Auto mode with a full 2.1 file uses the engine's output.
EXPECT_TEXT = {
    "sample": {"today": [AVOID_EFFECT, "you hold it"], "rankings": [" of 2 lists", "LIQUIDITY_BOTTOM_10PCT", "Codes in this list"],
               "stock": ["Quality percentile", "Momentum percentile", "2 of 2 lists"], "experts": ["AVOID (as written)", "paper: ADD"]},
    "auto21": {"today": [AVOID_EFFECT], "rankings": [" lists", "LIQUIDITY_BOTTOM_10PCT", "Codes in this list"],
               "stock": ["Quality percentile", "Momentum percentile", " lists"]},
}
NO_SAMPLE_PAGES = ["today", "planner", "rankings", "algo", "stock", "experts", "performance"]
# Text that must never reach the screen. Learn is excepted for the word "null" (the glossary explains "a null rank").
BAD_TEXT = re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]|\bnull\b")
BAD_TEXT_LEARN = re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]")


def inr(x: float) -> str:
    """Rupees as the page prints them: 'Rs 12,34,567' (Indian digit grouping, no decimals, half away from zero)."""
    n = int(abs(x) + 0.5)
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return ("-" if x < 0 and n else "") + "Rs " + s


def expected_sample_tiles() -> dict:
    """The My Portfolio tiles for the SAMPLE holdings in Sample only mode, worked out here (not by the page):
    value = priced holdings at the SAMPLE close / NAV + unpriced holdings at cost; cost = everything paid;
    P&L and P&L % on the priced holdings only (wealth_core.js portfolioTotals)."""
    sample = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    close = {w["symbol"]: ((w.get("components") or {}).get("price") or {}).get("close") for w in sample["watchlist"]}
    nav = {str(n["scheme_code"]): n["nav"] for n in sample.get("mf_navs") or []}
    total = cost = priced_value = priced_cost = 0.0
    with open(SITE / "data" / "sample_holdings_SYNTHETIC.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            q, c = float(r["quantity"]), float(r["avg_cost"])
            px = close.get(r["id"]) if r["type"] == "STOCK" else nav.get(r["id"])
            cost += q * c
            if isinstance(px, (int, float)):
                total += q * px
                priced_value += q * px
                priced_cost += q * c
            else:
                total += q * c
    pnl = priced_value - priced_cost
    pct = pnl / priced_cost * 100
    return {"Portfolio value": inr(total), "Cost": inr(cost), "Unrealised P&L": inr(pnl),
            "P&L %": f"{pct:,.2f}%"}


TILES_JS = """() => Object.fromEntries(Array.from(document.querySelectorAll('#pfKpis .metric')).map(m =>
  [m.querySelector('.lab').childNodes[0].textContent.trim(), m.querySelector('strong').textContent.trim()]))"""

VECTOR_JS = """async () => {
  const W = window.WealthCore, V = await (await fetch('data/test_vectors.json')).json();
  const bad = [], close = (a, b, t = 0.01) => Math.abs(a - b) <= t;
  for (const v of V.triage) {
    const a = v.args, r = W.triage(a.holding, a.price, a.row, a.today, a.portfolio_value, a.opts), e = v.expect;
    if (r.decision !== e.decision) bad.push(v.id + ' decision ' + r.decision);
    if ('step' in e && r.step !== e.step) bad.push(v.id + ' step ' + r.step);
    if ('harvest_value' in e && !close(r.harvest_value, e.harvest_value)) bad.push(v.id + ' harvest ' + r.harvest_value);
    for (const x of e.reasons_include || []) if (!r.reasons.includes(x)) bad.push(v.id + ' reason ' + x);
    if (e.reasons_include_text && !r.reasons.join(' ').includes(e.reasons_include_text)) bad.push(v.id + ' reason text');
    if (e.harvest_math_includes && !(r.harvest_math || '').includes(e.harvest_math_includes)) bad.push(v.id + ' harvest math');
    if ('flag_note' in e && (r.flag_note === undefined ? null : r.flag_note) !== e.flag_note) bad.push(v.id + ' flag_note');
  }
  for (const v of V.tax_term) if ((W.taxTerm(v.buy, v.sell, 12).term === 'LONG_TERM') !== v.long_term) bad.push('tax_term ' + v.buy + '>' + v.sell);
  for (const v of V.trade_cost) { const r = W.tradeCost(v.side, v.value, V.constants[v.on], {includeSlippage: v.include_slippage, bucket: v.bucket}); if (!r.ok || !close(r.total_inr, v.expected_total_inr)) bad.push('trade_cost ' + v.value); }
  for (const v of V.goal) { const g = W.goalForDays(v.days, v.daily_pct); if (!close(g.simple_pct, v.simple_pct, 1e-6) || !close(g.compound_pct, v.compound_pct, 1e-6)) bad.push('goal ' + v.days); }
  for (const v of V.stop_distance) { const s = W.stopDistance(v.entry, v.close, v.highest, v.rules); for (const [k, x] of Object.entries(v.expect)) if (typeof x === 'boolean' ? s[k] !== x : !close(s[k], x)) bad.push('stop ' + k); }
  for (const v of V.after_cost) { const r = W.afterCostCheck(v.holding, v.close, v.today, V.constants[v.constants_date]); for (const [k, x] of Object.entries(v.expect)) if (typeof x === 'number' ? !close(r[k], x) : r[k] !== x) bad.push('after_cost ' + k + ' ' + r[k]); }
  for (const v of V.sell_alerts) {
    const al = W.sellAlerts(v.holding, v.row, v.close, v.ctx), codes = al.map(a => a.code), by = Object.fromEntries(al.map(a => [a.code, a])), e = v.expect;
    for (const c of e.codes_include || []) if (!codes.includes(c)) bad.push(v.id + ' missing ' + c);
    for (const c of e.codes_exclude || []) if (codes.includes(c)) bad.push(v.id + ' unexpected ' + c);
    if (e.no_sell && al.some(a => a.severity === 'SELL')) bad.push(v.id + ' SELL fired');
    for (const [c, sev] of Object.entries(e.severity || {})) if (!by[c] || by[c].severity !== sev) bad.push(v.id + ' severity ' + c);
    for (const [c, t] of Object.entries(e.text_includes || {})) if (!by[c] || !by[c].text.includes(t)) bad.push(v.id + ' text ' + c);
  }
  for (const v of V.cost_basis) { const r = W.costBasis(v.holding, v.row); if (r.status !== v.expect.status || (v.expect.entry === null ? r.entry !== null : !close(r.entry, v.expect.entry, 1e-9)) || ('quantity' in v.expect && r.quantity !== v.expect.quantity)) bad.push(v.id + ' ' + r.status); }
  for (const v of V.algo_sizing) { const q = W.algoQuantity(v.capital, v.risk_pct, v.risk_per_share, v.max_weight_pct, v.price); if (v.expect === null ? q !== null : !q || Object.entries(v.expect).some(([k, x]) => q[k] !== x)) bad.push(v.id + ' sizing'); }
  for (const v of V.cost_convention) {
    const e = v.expect, pos = W.position(v.holding, v.row), tri = W.triage(v.holding, {value: v.close, source: 'TEST', asof: v.row.asof}, v.row, v.today, 1000000, v.triage_opts);
    if (pos.ok !== e.ok || pos.cb.status !== e.status || pos.quantity !== e.quantity || tri.decision !== e.triage) bad.push(v.id + ' position/triage');
    if (e.ok) { const value = pos.quantity * v.close, st = W.stopDistance(pos.cb.entry, v.close, null, v.rules);
      if (!close(value, e.value) || !close((value / pos.cost - 1) * 100, e.pnl_pct, 0.005) || !close(tri.pnl_pct, e.pnl_pct, 0.005) || !close(st.entry_stop, e.entry_stop) || st.entry_hit !== e.entry_hit) bad.push(v.id + ' numbers'); }
  }
  for (const v of V.freshness) { const f = W.freshnessView(v.latest, v.now); if (f.stale !== v.expect.stale || ('fresh_because' in v.expect && f.fresh_because !== v.expect.fresh_because)) bad.push(v.id + ' freshness'); }
  for (const v of V.portfolio_totals) { const t = W.portfolioTotals(v.rows); if (!close(t.total, v.expect.total) || !close(t.weight_base, v.expect.weight_base) || v.expect.weights.some((w, i) => w === null ? t.weights[i] !== null : !close(t.weights[i], w, 0.0001))) bad.push(v.id + ' totals'); }
  for (const v of V.ltcg_exemption) if (JSON.stringify(W.allocateLtcgExemption(v.rows, v.exemption_left)) !== JSON.stringify(v.expect)) bad.push(v.id + ' exemption');
  for (const v of V.algo_exposure) { const x = W.algoExposure(v.signals, v.max_weight_pct, v.max_positions); if (v.expect === null ? x !== null : !x || Object.entries(v.expect).some(([k, y]) => x[k] !== y)) bad.push(v.id + ' exposure'); }
  for (const v of V.dates) if (W.isDate(v.s) !== v.valid) bad.push('date ' + v.s);
  for (const v of V.papers_summary) { const p = W.papersSummary(v.papers); if (p.headline !== v.expect.headline || p.detail !== v.expect.detail) bad.push('papers ' + p.headline); }
  for (const v of V.sentence_end) if (W.sentenceEnd(v.text) !== v.expect) bad.push('sentence ' + v.text.slice(0, 20));
  const n = V.triage.length + V.tax_term.length + V.trade_cost.length + V.goal.length + V.stop_distance.length + V.after_cost.length + V.sell_alerts.length + V.cost_basis.length
    + V.algo_sizing.length + V.cost_convention.length + V.freshness.length + V.portfolio_totals.length + V.ltcg_exemption.length + V.algo_exposure.length + V.dates.length + V.papers_summary.length + V.sentence_end.length;
  return {checked: n, failures: bad};
}"""

COVERAGE_JS = """(glossary) => {
  const page = document.querySelector('.page.active');
  const scope = [page, document.querySelector('.topbar'), document.querySelector('#sampleStrip'), document.querySelector('#banners'), document.querySelector('.footer')].filter(Boolean);
  const missingEntry = new Set(), uncovered = [];
  let total = 0;
  const hasBtn = (e) => e.querySelector(':scope > .ibtn') || (e.nextElementSibling && e.nextElementSibling.classList.contains('ibtn'));
  for (const root of scope) for (const e of root.querySelectorAll('[data-term]')) {
    if (!e.getClientRects().length && e.tagName !== 'OPTION') continue;      // hidden (e.g. collapsed details)
    total++;
    const k = e.getAttribute('data-term');
    if (!glossary[k]) missingEntry.add(k);
    if (e.tagName === 'OPTION') { const sel = e.closest('select'), l = sel.closest('label'), s2 = l && l.querySelector('span[data-term] > .ibtn'); if (!hasBtn(sel) && !s2) uncovered.push('option ' + k); continue; }
    if (e.tagName === 'TD') {
      const table = e.closest('table'), idx = Array.from(e.parentElement.children).indexOf(e);
      const th = table && table.tHead && table.tHead.rows[0] && table.tHead.rows[0].cells[idx];
      if (!(th && th.querySelector('.ibtn'))) uncovered.push('td ' + k);
      continue;
    }
    const lab = e.closest('label'), sp = lab && lab.querySelector('span[data-term]');
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.tagName) && sp && sp.getAttribute('data-term') === k && sp.querySelector('.ibtn')) continue;  // label text carries the i
    if (!hasBtn(e)) uncovered.push(e.tagName.toLowerCase() + ' ' + k);
  }
  return {total, missingEntry: [...missingEntry], uncovered: uncovered.slice(0, 20), uncoveredCount: uncovered.length};
}"""


def padded(doc: dict, n: int) -> dict:
    """SYNTHETIC copies of existing price series until price_history has n symbols (size test only)."""
    ph = doc.get("price_history") or {}
    closes = ph.get("closes") or {}
    base = list(closes.values())
    i = 0
    while base and len(closes) < n:
        closes[f"SYNPAD{i:04d}"] = base[i % len(base)]
        i += 1
    return doc


def serve(latest: bytes | None = None, host: str = "127.0.0.1") -> tuple[http.server.ThreadingHTTPServer, str]:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if latest is not None and self.path.split("?")[0] == "/data/latest.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(latest)))
                self.end_headers()
                self.wfile.write(latest)
                return
            super().do_GET()

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()
    srv = http.server.ThreadingHTTPServer((host, 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://{host}:{srv.server_address[1]}"


def open_page(browser, url: str, w: int = 390, h: int = 844):
    """A fresh context and page on `url`, ready; returns (context, page, errors list)."""
    ctx = browser.new_context(viewport={"width": w, "height": h})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.goto(url)
    page.wait_for_selector("body[data-ready='1']", timeout=15000)
    return ctx, page, errors


def show(page, name: str) -> str:
    page.evaluate(f"location.hash = '#/{name}'")
    page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
    page.wait_for_timeout(150)
    return page.evaluate(f"document.querySelector('#banners').innerText + ' || ' + document.querySelector('#sampleStrip').innerText + ' || ' + document.querySelector('#page-{name}').innerText")


def visible_sample_badges(page, name: str) -> int:
    return page.evaluate(f"Array.from(document.querySelectorAll('#page-{name} .badge.sample, #banners .badge.sample, #sampleStrip .badge.sample')).filter(e => e.getClientRects().length).length")


def extra_scenarios(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Batch-2 regression scenarios (one phone-size page each). Returns one summary line per scenario."""
    out = []

    def variant(mut):
        d = json.loads(json.dumps(base_doc))
        mut(d)
        return serve(json.dumps(d).encode("utf-8"))

    # (a) WEB-05: sections missing from the real file are "not available today", never SAMPLE
    def drop(d):
        d["market_outlook"] = None
        d["market_outlook_reason"] = "No market view in the papers of the day (test)."
        d.pop("algo", None)
    srv, base = variant(drop)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
    bad = []
    for name, must in (("today", "Market outlook: not available today"), ("experts", "Market outlook: not available today"), ("algo", "Algo signals: not available today")):
        text = show(page, name)
        if must not in text:
            bad.append(f"{name}: '{must}' not shown")
        if visible_sample_badges(page, name) or re.search(r"\(sample|SMPL_|SAMPLE DATA", text):
            bad.append(f"{name}: SAMPLE badge or text shown for a missing section")
    if "No market view in the papers of the day (test)." not in show(page, "today"):
        bad.append("today: the engine's reason for the missing outlook is not shown")
    if errors:
        bad.append(f"console errors {errors[:3]}")
    ctx.close(); srv.shutdown()
    problems += [f"missing-section: {b}" for b in bad]
    out.append(f"missing sections (market_outlook null, algo removed): {'OK' if not bad else 'FAIL'}")

    # (b) WEB-02: no false stale banner for an evening file next morning / a weekly file on Monday; a real one when two sessions old
    def stamp(gen, asof, session, reason):
        def f(d):
            d["generated_at_ist"] = gen
            d["data_asof"] = asof
            d["freshness"] = dict(d.get("freshness") or {}, expected_session=asof, data_asof=asof, is_stale=False, stale_reasons=[], no_new_buys=False, no_new_buys_reasons=[])
            d.setdefault("pipeline_status", {})["expected_session"] = asof
            d["actions_valid_from"] = dict(d.get("actions_valid_from") or {}, session_date=session, reason=reason, signal_close=asof)
        return f
    for label, mut, today, want_stale in (
            ("evening file read the next morning", stamp("2026-12-08T20:05:00+05:30", "2026-12-08", "2026-12-09", "PRE_OPEN"), "2026-12-09", False),
            ("Saturday weekly file read on Monday", stamp("2026-12-05T08:00:00+05:30", "2026-12-04", "2026-12-07", "PRE_OPEN"), "2026-12-07", False),
            ("file two sessions old", stamp("2026-12-04T20:05:00+05:30", "2026-12-04", "2026-12-07", "PRE_OPEN"), "2026-12-09", True)):
        srv, base = variant(mut)
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={today}#/today")
        text = show(page, "today")
        stale = "Stale data - no new buys" in text
        ok = stale is want_stale and not errors
        if not ok:
            problems.append(f"freshness: {label}: stale banner {stale}, expected {want_stale}; errors {errors[:2]}")
        ctx.close(); srv.shutdown()
        out.append(f"freshness - {label}: stale banner {'shown' if stale else 'not shown'} {'OK' if ok else 'FAIL'}")

    # (c) WEB-15: the ?today= hook is ignored when the host name is not localhost / 127.0.0.1 (as on the deployed site)
    try:
        srv, base = serve(json.dumps(base_doc).encode("utf-8"), host="127.0.0.2")
    except OSError as e:
        out.append(f"?today= hook on another host: SKIPPED (cannot bind 127.0.0.2: {e})")
        return out
    ctx, page, errors = open_page(browser, f"{base}/index.html?today=2001-01-03#/today")
    shown = page.evaluate("document.getElementById('todayDate').textContent")
    ok = "2001" not in shown and not errors
    if not ok:
        problems.append(f"?today= test hook honoured on host 127.0.0.2 (shown: {shown!r}); errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    out.append(f"?today= hook on another host name: {'ignored OK' if ok else 'FAIL'}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=None, help="path to a Chrome/Chromium binary (default: Playwright's chromium)")
    ap.add_argument("--shots", default=None, help="folder for screenshots (local only)")
    ap.add_argument("--latest", default=None, help="serve this file as data/latest.json (e.g. the engine's dry-run 2.1 output)")
    ap.add_argument("--pad-history", type=int, default=0, help="pad price_history to N symbols (SYNTHETIC copies) to test a full-size file")
    args = ap.parse_args()
    glossary = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    latest_doc = json.loads(Path(args.latest or SITE / "data" / "latest.json").read_text(encoding="utf-8"))
    if args.pad_history:
        latest_doc = padded(latest_doc, args.pad_history)
    latest_bytes = json.dumps(latest_doc).encode("utf-8") if (args.latest or args.pad_history) else None
    full_21 = latest_doc.get("schema_version") == "2.1" and all(k in latest_doc for k in SECTIONS_21)
    print(f"latest.json served: {args.latest or 'website/data/latest.json'} schema {latest_doc.get('schema_version')}, "
          f"{len(latest_bytes) if latest_bytes else (SITE / 'data' / 'latest.json').stat().st_size} bytes, "
          f"price_history symbols {len((latest_doc.get('price_history') or {}).get('closes') or {})}, full 2.1: {full_21}")
    srv, base = serve(latest_bytes)
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    results, problems, rendered_ok, scenario_lines = [], [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
        for (w, h) in VIEWPORTS:
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            errors, requests = [], []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
            page.on("request", lambda r: requests.append(r.url))
            page.goto(f"{base}/index.html?today={TODAY}#/today")
            page.wait_for_selector("body[data-ready='1']", timeout=15000)
            load = page.evaluate("window.MM.state().load")
            print(f"  load {w}x{h}: {load}")
            page.evaluate("location.hash = '#/portfolio'")
            page.click("#loadSample")
            page.wait_for_function("() => window.MM.state().holdings > 0", timeout=10000)
            for mode in ("auto", "sample"):
                page.select_option("#dataMode", mode)
                for name in PAGES:
                    page.evaluate(f"location.hash = '#/{name}'")
                    page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
                    page.wait_for_timeout(150)
                    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                    cov = page.evaluate(COVERAGE_JS, glossary)
                    ok = sw <= cw and not cov["missingEntry"] and cov["uncoveredCount"] == 0
                    text = page.evaluate(f"document.querySelector('#page-{name}').innerText + ' ' + document.querySelector('#banners').innerText")
                    want = EXPECT_TEXT["sample"].get(name, []) if mode == "sample" else EXPECT_TEXT["auto21"].get(name, []) if full_21 else []
                    lacking = [x for x in want if x not in text]
                    if lacking:
                        ok = False
                        problems.append(f"{w}x{h} {mode} {name}: text not shown {lacking}")
                    junk = sorted(set((BAD_TEXT_LEARN if name == "learn" else BAD_TEXT).findall(text)))
                    if junk:
                        ok = False
                        problems.append(f"{w}x{h} {mode} {name}: bad text on screen {junk}")
                    if mode == "sample" and name == "portfolio":
                        tiles, want_tiles = page.evaluate(TILES_JS), expected_sample_tiles()
                        if tiles != want_tiles:
                            ok = False
                            problems.append(f"{w}x{h} rendered numbers: My Portfolio tiles {tiles}, expected {want_tiles}")
                        else:
                            rendered_ok.append(f"{w}x{h} {want_tiles}")
                    if mode == "auto" and full_21 and name in NO_SAMPLE_PAGES:
                        n_sample = page.evaluate(f"Array.from(document.querySelectorAll('#page-{name} .badge.sample, #banners .badge.sample, #sampleStrip .badge.sample')).filter(e => e.getClientRects().length).length")
                        if n_sample:
                            ok = False
                            problems.append(f"{w}x{h} auto {name}: {n_sample} SAMPLE badge(s) although the real 2.1 file has every section")
                    results.append({"viewport": f"{w}x{h}", "mode": mode, "page": name, "scrollWidth": sw, "clientWidth": cw,
                                    "terms": cov["total"], "missing_glossary": cov["missingEntry"], "uncovered": cov["uncoveredCount"], "ok": ok})
                    if not ok:
                        problems.append(f"{w}x{h} {mode} {name}: scroll {sw}/{cw} missing {cov['missingEntry']} uncovered {cov['uncovered']}")
                    if shots:
                        page.screenshot(path=str(shots / f"{w}x{h}_{mode}_{name}.png"), full_page=True)
            # popover accessibility on the Today page
            page.select_option("#dataMode", "auto")
            page.evaluate("location.hash = '#/today'")
            page.wait_for_timeout(150)
            btn = page.locator("#page-today .ibtn").first
            btn.focus()
            page.keyboard.press("Enter")
            pop_open = page.evaluate("!document.getElementById('helpPop').hidden")
            focus_in = page.evaluate("document.getElementById('helpPop').contains(document.activeElement)")
            for _ in range(6):
                page.keyboard.press("Tab")
            trapped = page.evaluate("document.getElementById('helpPop').contains(document.activeElement)")
            expanded = btn.get_attribute("aria-expanded")
            page.keyboard.press("Escape")
            closed = page.evaluate("document.getElementById('helpPop').hidden")
            back = page.evaluate("document.activeElement && document.activeElement.classList.contains('ibtn')")
            pop_ok = pop_open and focus_in and trapped and expanded == "true" and closed and back
            if not pop_ok:
                problems.append(f"{w}x{h} popover open={pop_open} focus_in={focus_in} trapped={trapped} expanded={expanded} closed={closed} focus_back={back}")
            # tap area of the "i" button: at least 24 x 24 px although the circle is 18 px (WEB-18)
            tap = page.evaluate("""() => { const b = document.querySelector('#page-today .ibtn'); b.scrollIntoView({block: 'center'});
              const r = b.getBoundingClientRect(), hit = (x, y) => document.elementFromPoint(x, y) === b, cx = r.left + r.width / 2, cy = r.top + r.height / 2;
              return hit(r.left - 3, cy) && hit(r.right + 3, cy) && hit(cx, r.top - 3) && hit(cx, r.bottom + 3); }""")
            if not tap:
                problems.append(f"{w}x{h} the 'i' button's tap area is smaller than 24 x 24 px")
            # palette (Ctrl+K)
            page.keyboard.press("Control+k")
            pal = page.evaluate("!document.getElementById('palette').hidden")
            page.keyboard.press("Escape")
            if not pal:
                problems.append(f"{w}x{h} Ctrl+K palette did not open")
            vec = page.evaluate(VECTOR_JS)
            if vec["failures"]:
                problems.append(f"{w}x{h} vectors: {vec['failures']}")
            foreign = sorted({u for u in requests if not u.startswith(base)})
            if foreign:
                problems.append(f"{w}x{h} foreign requests: {foreign}")
            if errors:
                problems.append(f"{w}x{h} console errors: {errors[:5]}")
            local = sorted({u.replace(base, "").split("?")[0] for u in requests})
            print(f"VIEWPORT {w}x{h}: pages checked {sum(1 for r in results if r['viewport'] == f'{w}x{h}')}, "
                  f"max scrollWidth-clientWidth {max(r['scrollWidth'] - r['clientWidth'] for r in results if r['viewport'] == f'{w}x{h}')}, "
                  f"console errors {len(errors)}, foreign requests {len(foreign)}, popover ok {pop_ok}, palette ok {pal}, "
                  f"JS vectors {vec['checked'] - len(vec['failures'])}/{vec['checked']} pass")
            print(f"  requests: {local}")
            ctx.close()
        scenario_lines = extra_scenarios(browser, latest_doc, problems)
        browser.close()
    srv.shutdown()
    for r in results:
        print(f"  {r['viewport']:>9} {r['mode']:<6} {r['page']:<11} scroll {r['scrollWidth']}/{r['clientWidth']} "
              f"data-terms {r['terms']:>4} missing-glossary {len(r['missing_glossary'])} uncovered {r['uncovered']} {'OK' if r['ok'] else 'FAIL'}")
    if len(rendered_ok) != len(VIEWPORTS):
        problems.append(f"rendered-number assertion ran {len(rendered_ok)} time(s), expected {len(VIEWPORTS)}")
    for line in rendered_ok:
        print(f"  rendered numbers OK (SAMPLE holdings, Sample only mode): {line}")
    for line in scenario_lines:
        print(f"  scenario: {line}")
    print("RESULT", "PASS" if not problems else "FAIL", f"| {len(results)} page views | problems: {problems}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
