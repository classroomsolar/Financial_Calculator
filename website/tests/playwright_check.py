"""Headless browser check for website v4 (Step 2C acceptance; run by CI job "website" since the audit of
9 Dec 2026, WEB-04: .github/workflows/ci.yml pins the Playwright version, which pins the Chromium build).

Usage (from the repo root):
    pip install playwright==<the version pinned in ci.yml> && python -m playwright install chromium   (or pass --chrome PATH)
    python website/tests/playwright_check.py [--chrome /usr/bin/google-chrome] [--shots /tmp/shots]
        [--latest engine/reports/latest_dry_run.json] [--pad-history 500]

SW-2: data/price_history.json is served too (the committed file, or one built from the served latest.json) and
checked with validate_latest_json.validate_price_history.
--latest serves that file as data/latest.json (e.g. the engine's dry-run 2.1 output) instead of the
committed one; --pad-history N adds SYNTHETIC copies to its price_history until it holds N symbols
(about 1.5 MB at 500), to prove the page loads a full-size file without blocking. With a 2.1 file that
has every section, Auto mode must show no SAMPLE badge outside My Portfolio (SAMPLE holdings).

For each viewport (390x844 and 1440x900), each data mode (Auto, Sample only) and each of the
10 pages it checks (UI-1, D191: with every folded part opened first, so the same content is checked as before):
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

OH-4 B (G076): after each of the 9 pages renders at both viewports in Auto mode, axe-core (axe-playwright-python, WCAG 2.0/2.1 A and
AA tags) runs; a violation with impact serious or critical is a problem (fails RESULT), moderate/minor are "axe info" lines, and one
summary line "axe: N serious/critical on M page-views; axe-core V" is printed. Unit-tested without a browser: engine/tests/test_axe_pass.py.

Added by the audit of 9 Dec 2026 (batch 2):
  * RENDERED NUMBERS: in Sample only mode with the SAMPLE holdings, the four My Portfolio tiles must show
    exactly the rupee texts this script works out by itself from sample_holdings_SYNTHETIC.csv and
    sample_latest_2_1.json (catches a wrong number that still renders, e.g. every rupee x 10).
  * MISSING SECTIONS (WEB-05): the same file served with market_outlook null and algo removed must say
    "not available today" and show no SAMPLE badge and no SAMPLE text on Today, Algo Lab and Experts.
  * FRESHNESS (WEB-02): an evening file read the next morning and a Saturday weekly file read on Monday show
    no stale banner; a file two sessions old does.
  * ?today= TEST HOOK (WEB-15): ignored on a host name that is not localhost / 127.0.0.1.
  * the in-page vector run includes every vector group (AS-72: it runs website/tests/test_wealth_core.mjs itself in the page).
  * the "i" button's tap area is at least 24 x 24 px (WEB-18).

Added by audit batch 5 (W7 Today's list, W9 Claude-free mode):
  * TODAY'S LIST with the served file (the dry-run file in CI): the card is the first thing on Today; the BUY and
    WATCH rows on screen are the file's rows, in the file's order; the live-price line, the backtest verdict line
    and "not proof of an edge" are shown; no order button, no form and no outside link in the card (AD8).
  * THE REAL FILE WITHOUT THE SECTION (website/data/latest.json with the three sections removed, i.e. a file
    written before batch 5): Today says "Today's list not published yet" with the reason, shows no SAMPLE badge
    and no SAMPLE text, and still works out the verdicts for holdings loaded in the tab.
  * HOLDINGS VERDICTS IN THE BROWSER (fault 1 of the W7 branch): an algo exit on a row marked algo_strategy is
    SELL, on an unmarked row WATCH; a daily rank worse than the hold rank is WATCH, not SELL; a weight above the
    trim level is TRIM, never SELL. The holdings file enters through the file picker; every request of the run is
    a GET to the local test server (nothing about the holdings is sent anywhere).
  * CLAUDE-FREE and BLOCKED renderings: news MISSING shows the plain banner and "Claude-free mode"; a blocked day
    shows "No new buys today" with its codes and no BUY row.

Added by UI-1 (D189-D193; four simple screens):
  * SIMPLE SCREENS, with nothing opened: the same four menu entries at both widths, every old page reachable and its old
    address still working; no check pill, no "i" button and no rule code in the first views; a SELL, the stale and the paused
    banner, a holding that could not be checked and the model's test line are in view without a tap in every state; an opened
    row has the pills and the "i"; tap targets of 44 px; axe on the closed views; the word Buy is no label on Rankings and Algo Lab.
Added by UI-2 (D194; the site remembers two things):
  * MEMORY: switch off = nothing in any browser storage after loading a file and typing an amount; on = exactly two entries, both back
    after a reload with their dates; a broken entry and a storage that throws or is full give a plain sentence and a working page;
    clear and switch-off = empty; SAMPLE files, the profile and the journal are never stored; a newer file asks once if the amount is
    still right; every request is a GET to the test server without any private text.
Added by BL-2 (D195-D197; the daily Buy list):
  * DAILY BUY LIST, as Jay sees it, at both widths: a midweek list with the New mark on the new name only; "Not good enough" opened
    with every reason of every stock; an owned stock that says Buy with its rupees left on Today, My money and Check a stock; an
    owned stock at its full 5%, one to sell and one to watch are not under To buy; an empty box = Keep; the day before missing = no
    mark and one line; nothing to buy; the switch-on rule met = no ticket above the room; a list of the old weekly format still reads
    right; axe, no sideways scrolling, no console error, every request a GET to the test server without any private text.
  * MONEY LEFT IN THE WEIGHT (G376, D22d), both widths, a file of stocks only: with the box filled a stock bought at under 5% says Buy,
    although it is above 10% of the holdings alone; the box emptied, or smaller than what was paid = "Sell some", at once on the same
    page; the only stock of a file; the clear button.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import functools
import http.server
import json
import re
import sys
import threading
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:                     # the helpers (serve, check_price_history) are unit-tested without Playwright
    sync_playwright = None
try:                                    # OH-4 B (G076): pinned in ci.yml; a missing package is a clear FAIL, not a crash
    from axe_playwright_python.sync_playwright import Axe
except ImportError:
    Axe = None

SITE = Path(__file__).resolve().parents[1]
PAGES = ["today", "portfolio", "planner", "rankings", "algo", "stock", "experts", "performance", "learn", "more"]
VIEWPORTS = [(390, 844), (1440, 900)]
SAMPLE_DOC = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
TODAY = "2026-12-07"   # fixed date so the run is repeatable (the page reads ?today=)
SECTIONS_21 = ["freshness", "market_outlook", "actions", "sector_views", "red_flags", "newspapers", "newspaper_views",
               "scorecard", "scorecard_rules", "sell_rules", "tax_constants"]   # SW-3d: price_history is its own file
AVOID_EFFECT = "Avoid new buys; if you hold it: sell at the next open (D22c)"
LIST_SECTIONS = ("todays_list", "stock_news", "experts_themes")      # audit batch 5 (additive; a file may lack them)
LIVE_NOTE = "Signals use the close of {close}; prices have moved since - check the live price before ordering."
NOT_PUBLISHED = "Today's list not published yet."
# Text the Today's list card must show when the served file has the list (any mode).
LIST_TEXT = ["BUY candidates", "prices have moved since - check the live price before ordering.", "Backtest verdict of the rank model",
             "not proof of an edge", "not a probability of profit", "you decide and place every order yourself", "checks passed"]
# Text each page must show (Step 3C: engine codes, quality fields, call types, red-flag effect).
# Sample-only mode uses the SAMPLE file; Auto mode with a full 2.1 file uses the engine's output.
# Website PR 2 (G266): the MB-1b blocks of data/performance_evidence.json (one file for both modes) on Performance; the
# scorecard TRI-relative table (Experts) and the MF card's list-snapshot line and PROXY line (Planner) from the SAMPLE.
PERF_G266_TEXT = ["Worst rolling 5-year gap", "By market regime", "Family 8: sector-against buys", "Variant table (6.10)",
                  "Risk controls: what they cost", "Factor index TRIs beside the model"]
# each control's label follows its numbers (engine/research/backtest_evidence.py risk_controls): read from the file itself
PERF_G266_TEXT += sorted({c["label"] for c in (json.loads((SITE / "data" / "performance_evidence.json").read_text(
    encoding="utf-8")).get("risk_controls") or {}).get("controls", {}).values() if c.get("label")})
EXPECT_TEXT = {
    "sample": {"today": [AVOID_EFFECT, "you hold it"], "rankings": [" of 2 lists", "LIQUIDITY_BOTTOM_10PCT", "Codes in this list"],
               "stock": ["Quality percentile", "Momentum percentile", "2 of 2 lists"],
               "experts": ["AVOID (as written)", "paper: ADD", "Returns vs the NIFTY 50 TRI at 3, 6 and 12 months", "too few calls (9 of 20)"],
               "planner": ["Constituent-list snapshot", "PROXY", "SAMPLE TER (fictional)"], "performance": PERF_G266_TEXT},
    "auto21": {"today": [AVOID_EFFECT], "rankings": ["QUALITY", "LIQUIDITY_BOTTOM_10PCT", "Codes in this list"],
               "stock": ["Quality percentile", "Momentum percentile", "QUALITY"],
               "experts": ["Returns vs the NIFTY 50 TRI at 3, 6 and 12 months"], "performance": PERF_G266_TEXT},
}
NO_SAMPLE_PAGES = ["today", "planner", "rankings", "algo", "stock", "experts", "performance", "more"]
# Text that must never reach the screen. Learn is excepted for the word "null" (the glossary explains "a null rank").
BAD_TEXT = re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]|\bnull\b")
BAD_TEXT_LEARN = re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]")
# OH-4 B (G076): axe-core, WCAG 2.0 / 2.1 level A and AA rules only. Injected by page.evaluate (axe-playwright-python), which
# the site's CSP (script-src 'self') does not block; add_script_tag would be blocked.
AXE_OPTIONS = {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}
AXE_FAIL_IMPACTS = ("serious", "critical")


def axe_unavailable() -> str | None:
    """A clear FAIL text when axe-playwright-python is not installed (None when it is)."""
    if Axe is None:
        return "axe: the package axe-playwright-python is not installed (pip install axe-playwright-python==0.1.10); the accessibility pass did not run"
    return None


def axe_findings(response: dict, view: str) -> tuple[list[str], list[str]]:
    """Split one axe result into (problems, info lines). Impact serious or critical = a problem (fails RESULT, the PM 8
    criterion '0 serious accessibility issues'); moderate, minor and unrated are info lines only."""
    problems, info = [], []
    for v in (response or {}).get("violations") or []:
        nodes = v.get("nodes") or []
        where = "; ".join(" ".join(n.get("target") or []) for n in nodes[:3])
        impact = v.get("impact")
        if impact in AXE_FAIL_IMPACTS:
            problems.append(f"{view}: axe {v.get('id')} ({impact}) on {len(nodes)} node(s): {v.get('help')} [{where}]")
        else:
            info.append(f"{view}: {v.get('id')} ({impact or 'unrated'}) on {len(nodes)} node(s) [{where}]")
    return problems, info


def axe_summary(n_serious: int, n_views: int, version: str | None) -> str:
    return f"axe: {n_serious} serious/critical on {n_views} page-views; axe-core {version or 'unknown'}"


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

# AS-72: the shared vectors run in the browser through the node test file itself (website/tests/test_wealth_core.mjs), so there is
# ONE map of vector group -> function: its imports are replaced by the small stand-ins below, W = the page's own WealthCore and
# every file it reads comes from the repo. V records each group a test asks for; a group nobody asks for is a failure.
VECTOR_RUN_JS = """async (files) => {
  const W = window.WealthCore, tests = [], used = new Set(), failures = [];
  const readFileSync = (p) => { if (!(p in files)) throw new Error('file not given to the browser run: ' + p); return files[p]; };
  const join = (...a) => a.join('/').split('/').reduce((o, x) => (x === '..' ? o.slice(0, -1) : x === '.' || !x ? o : [...o, x]), []).join('/');
  const here = 'website/tests', test = (name, fn) => { tests.push([name, fn]); };
  const V = new Proxy(JSON.parse(files['website/data/test_vectors.json']), { get(t, k) { used.add(k); return t[k]; } });
  const show = (x) => { try { return String(JSON.stringify(x)).slice(0, 160); } catch (e) { return String(x); } };
  const same = (a, b) => {
    if (Object.is(a, b)) return true;
    if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null || Array.isArray(a) !== Array.isArray(b)) return false;
    const ka = Object.keys(a), kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => Object.hasOwn(b, k) && same(a[k], b[k]));
  };
  const need = (ok, what, msg) => { if (!ok) throw new Error((msg ? msg + ': ' : '') + what); };
  const assert = {
    ok: (x, m) => need(x, 'not true', m), equal: (a, b, m) => need(Object.is(a, b), show(a) + ' is not ' + show(b), m), notEqual: (a, b, m) => need(!Object.is(a, b), show(a) + ' twice', m),
    deepEqual: (a, b, m) => need(same(a, b), show(a) + ' is not ' + show(b), m), match: (a, r, m) => need(r.test(a), show(a) + ' does not match ' + r, m), doesNotMatch: (a, r, m) => need(!r.test(a), show(a) + ' matches ' + r, m),
  };
  /*TESTS*/
  for (const [name, fn] of tests) { try { await fn(); } catch (e) { failures.push(name + ': ' + e.message); } }
  const groups = Object.keys(JSON.parse(files['website/data/test_vectors.json'])).filter((k) => k !== '_about');
  for (const g of groups) if (!used.has(g)) failures.push('vector group "' + g + '" is run by no test in test_wealth_core.mjs');
  return {tests: tests.length, groups: groups.length, failures};
}"""


def vector_run(vectors: dict | None = None) -> tuple[str, dict]:
    """The page.evaluate source and its files argument (vectors = another test_vectors document, for the check of this check)."""
    repo, src = SITE.parent, (SITE / "tests" / "test_wealth_core.mjs").read_text(encoding="utf-8")
    body, n = re.subn(r"(?m)^(import .*|const (here|require|W|V) = .*)$", "", src)
    if n != 10 or re.search(r"(?m)^import |\brequire\(", body):
        raise ValueError(f"the head of test_wealth_core.mjs changed ({n} lines taken out, expected 10): update vector_run()")
    files = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in
             [SITE / "assets" / "wealth_core.js", *(SITE / "data").iterdir(), *(SITE / "tests").iterdir(), *(repo / "engine" / "config").iterdir()] if f"'{p.name}'" in src}
    if vectors is not None:
        files["website/data/test_vectors.json"] = json.dumps(vectors)
    return VECTOR_RUN_JS.replace("/*TESTS*/", body), files


COVERAGE_JS = """(glossary) => {
  const page = document.querySelector('.page.active');
  const scope = [page, document.querySelector('.topbar'), document.querySelector('#sampleStrip'), document.querySelector('#banners'), document.querySelector('.footer')].filter(Boolean);
  const missingEntry = new Set(), uncovered = [];
  let total = 0;
  const hasBtn = (e) => e.querySelector(':scope > .ibtn') || (e.nextElementSibling && e.nextElementSibling.classList.contains('ibtn'))
    || (() => { const sm = e.closest('summary'); return !!(sm && sm.nextElementSibling && sm.nextElementSibling.classList.contains('ibtn')); })();   // OH-4 B: a summary's i sits right after it
  for (const root of scope) for (const e of root.querySelectorAll('[data-term]')) {
    if (!e.getClientRects().length && e.tagName !== 'OPTION') continue;      // hidden (e.g. collapsed details)
    total++;
    const k = e.getAttribute('data-term');
    if (!glossary[k]) missingEntry.add(k);
    // D191: a control of a first view carries no "i" of its own (data-noi); the same term must have one on this page (behind a tap),
    // or be the SAMPLE badge of the top strip (its "i" is on every SAMPLE badge and banner)
    if (e.hasAttribute('data-noi')) { if (!document.querySelector('.ibtn[data-help-for="' + k + '"]')) uncovered.push('noi ' + k); continue; }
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


def padded(ph_doc: dict | None, n: int) -> dict | None:
    """SYNTHETIC copies of existing price series until the price history has n symbols (size test only). SW-3d:
    the history lives in the price_history.json document, not in latest.json."""
    ph = (ph_doc or {}).get("price_history") or {}
    closes = ph.get("closes") or {}
    base = list(closes.values())
    i = 0
    while base and len(closes) < n:
        closes[f"SYNPAD{i:04d}"] = base[i % len(base)]
        i += 1
    return ph_doc


def side_path(latest_path: Path, name: str = "price_history.json") -> Path:
    """The price_history.json or latest_part2.json engine/run_daily.py writes beside this latest.json (same rule as run_daily.side_path)."""
    return latest_path.with_name(name) if latest_path.name == "latest.json" else latest_path.with_name(f"{latest_path.stem}.{name}")


def part2_for(latest_path: Path) -> dict | None:
    """G400: the second part of the list written beside the served latest.json; None = no such file."""
    p = side_path(Path(latest_path), "latest_part2.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def price_history_for(latest_doc: dict, latest_path: Path) -> tuple[dict | None, str]:
    """SW-3d (G082 part 2): the price_history.json document to serve with the served latest.json. An older file that
    still carries its own copy gets one built exactly as engine/run_daily.py builds it; otherwise the file the run
    wrote beside it (dry run: <stem>.price_history.json; the site: website/data/price_history.json). None = no file
    (the page must then say 'price history not available' with the reason)."""
    sys.path.insert(0, str(SITE.parent / "engine"))
    from decision import latest21
    if isinstance(latest_doc.get("price_history"), dict):
        return latest21.price_history_doc(latest_doc), "built from the served latest.json (older file with its own copy)"
    side = side_path(Path(latest_path))
    if side.exists():
        return json.loads(side.read_text(encoding="utf-8")), str(side)
    return None, f"no price history file beside {latest_path}"


def check_price_history(base: str, latest_doc: dict, problems: list) -> str:
    """GET data/price_history.json from the test server and validate it against the served latest.json."""
    import urllib.request
    sys.path.insert(0, str(SITE.parent / "engine"))
    import validate_latest_json
    try:
        with urllib.request.urlopen(f"{base}/data/price_history.json", timeout=10) as r:
            ph = json.loads(r.read().decode("utf-8"))
        errs = validate_latest_json.validate_price_history(ph, latest=latest_doc)
    except Exception as e:                                   # noqa: BLE001 - reported as a problem
        errs = [f"not served ({type(e).__name__}: {e})"]
    if errs:
        problems.append(f"price_history.json: {errs[:3]}")
    n = len(((ph if not errs else {}).get("price_history") or {}).get("closes") or {}) if not errs else 0
    return f"data/price_history.json served and valid against latest.json ({n} symbols): {'OK' if not errs else 'FAIL'}"


def serve(latest: bytes | None = None, host: str = "127.0.0.1",
          price_history: bytes | None = None, price_history_missing: bool = False,
          part2: bytes | None = None) -> tuple[http.server.ThreadingHTTPServer, str]:
    if latest and part2 is None:                             # G400: the run always writes the second part too, here with what the list holds
        d = json.loads(latest)
        part2 = json.dumps({"schema": "latest-part2-1.0", "generated_at_ist": d.get("generated_at_ist"), "data_asof": d.get("data_asof"),
                            "synthetic": bool(d.get("synthetic")), "peak_staircase": d.get("peak_staircase")}).encode("utf-8")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            route = self.path.split("?")[0]
            if price_history_missing and route == "/data/price_history.json":
                self.send_error(404)                         # SW-3d scenario: the side file is not there
                return
            body = latest if route == "/data/latest.json" else (
                price_history if route == "/data/price_history.json" else part2 if route == "/data/latest_part2.json" else None)
            if body is not None:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()
    srv = http.server.ThreadingHTTPServer((host, 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://{host}:{srv.server_address[1]}"


# UI-1 (D189, D191): the full old pages stand in <details class="fold">, and the file part (#filesBox) closes once a file is in.
# Every check written before UI-1 opens them first and keeps them open (also when a banner is drawn again), then asserts
# the same thing as before. simple_screens_scenario() is the one that looks at the closed first views.
OPEN_FOLDS_JS = """() => {
  const open = () => document.querySelectorAll('details.fold:not([open]), #filesBox:not([open])').forEach(d => { d.open = true; });
  if (!window.__folds) {
    window.__folds = new MutationObserver(open);
    window.__folds.observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['open']});
  }
  open();
}"""


def set_mode(page, mode: str) -> None:
    """The Data switch (real / sample only) moved from the top bar to More, "How the site is doing" (D189): set it from any page."""
    page.evaluate("""m => { const e = document.getElementById('dataMode'); e.value = m; e.dispatchEvent(new Event('change')); }""", mode)


def open_page(browser, url: str, w: int = 390, h: int = 844, folds: bool = True):
    """A fresh context and page on `url`, ready; returns (context, page, errors list). folds=False: as Jay sees it, nothing opened."""
    ctx = browser.new_context(viewport={"width": w, "height": h})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.goto(url)
    page.wait_for_selector("body[data-ready='1']", timeout=15000)
    if folds:
        page.evaluate(OPEN_FOLDS_JS)
    return ctx, page, errors


def show(page, name: str) -> str:
    page.evaluate(OPEN_FOLDS_JS)
    page.evaluate(f"location.hash = '#/{name}'")
    page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
    page.wait_for_timeout(150)
    # the strip is on top only while SAMPLE data is on screen (UI-1); a hidden strip is not text on the page
    return page.evaluate(f"document.querySelector('#banners').innerText + ' || ' + (document.querySelector('#sampleStrip').hidden ? '' : document.querySelector('#sampleStrip').innerText) + ' || ' + document.querySelector('#page-{name}').innerText")


def visible_sample_badges(page, name: str) -> int:
    return page.evaluate(f"Array.from(document.querySelectorAll('#page-{name} .badge.sample, #banners .badge.sample, #sampleStrip .badge.sample')).filter(e => e.getClientRects().length).length")


RULE_CODE = re.compile(r"\b(?:D|AD|AR|AB|AS|G|S|W|R)\d{1,3}[a-z]?\b|\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b|\b(?:SELL|TRIM|WATCH|HOLD|AVOID|BUY|RISK_ON|RISK_OFF)\b")
MENU = ["Today", "My money", "Check a stock", "More"]
FIRST_VIEW_JS = """(name) => {
  // checkVisibility: the content of a closed <details> still has client rects in Chromium (content-visibility: hidden)
  const seen = (e) => e.checkVisibility() && e.getClientRects().length > 0, all = (q) => Array.from(document.querySelectorAll(q)).filter(seen);
  const small = all('#page-' + name + ' summary, #page-' + name + ' button, #page-' + name + ' a.linerow, #page-' + name + ' a.btn, #page-' + name + ' input, .mobile-nav button, .topbar button, #banners summary')
    .filter(e => e.type !== 'file').map(e => e.type === 'checkbox' ? e.closest('label') : e).map(e => [e.innerText.trim().slice(0, 30), Math.round(e.getBoundingClientRect().height)]).filter(x => x[1] < 44);
  return {text: ['#banners', '#sampleStrip', '#page-' + name, '.sidebar', '.topbar', '.footer'].map(q => { const e = document.querySelector(q); return e && seen(e) ? e.innerText : ''; }).join(' | '),
    i: all('.ibtn').length, pills: all('.pill').length, menu: all('[data-go]').map(b => (b.getAttribute('aria-label') || Array.from(b.childNodes).filter(n => n.nodeType === 3).map(n => n.data).join('')).trim()),
    small, scroll: document.documentElement.scrollWidth - document.documentElement.clientWidth}; }"""


def simple_screens_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """UI-1 (D189-D193; G363-G367) with nothing opened, at both widths. SYNTHETIC holdings on the served file's own prices."""
    bad: list[str] = []
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731
    day = base_doc["data_asof"]
    d = json.loads(json.dumps(base_doc))
    d["paused"], d["red_flags"], d["synthetic"] = False, [], False
    d["regime"] = dict(d.get("regime") or {}, state="RISK_ON")
    d["freshness"] = dict(d.get("freshness") or {}, is_stale=False, stale_reasons=[], no_new_buys=False, no_new_buys_reasons=[],
                          notes=[{"code": "HOLIDAY_LIST_MISSING_2027", "text": "SYNTHETIC: the list is not in engine/config/nse_holidays.json."}])
    d["generated_at_ist"] = f"{day}T20:00:00+05:30"
    d["algo"] = dict(d.get("algo") or {}, signals=[], open_signals=[], exit_not_checked=[])
    rows = [x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))][:4]
    for i, w in enumerate(rows):
        w.update(flags=[], reasons=[], rank=5 + i, decision="BUY", asof=day, name=f"Synthetic Number {i}", corporate_actions={"checked_from": "2021-01-01", "checked_to": day, "events": []},
                 triage_inputs={"rank": 5 + i, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    d["watchlist"] = rows + [x for x in d["watchlist"] if x not in rows]
    buy = json.loads(json.dumps(SAMPLE_DOC["todays_list"]["buy"][0]))
    buy.update(symbol=rows[3]["symbol"], name="Synthetic Number 3", rank=8)
    d["todays_list"] = dict(json.loads(json.dumps(SAMPLE_DOC["todays_list"])), asof=day, signal_close=day, status="FINAL", buy_status="OPEN", weekly_check=True, buy=[buy])
    d["switch_on"], d["price_history"] = {"status": "NOT_MET", "tests": []}, None
    bought = (dt.date.fromisoformat(day) - dt.timedelta(days=20)).isoformat()
    d["peak_staircase"] = {"schema": "peak-staircase-1", "asof": day}
    price = [x["components"]["price"]["close"] for x in rows]
    many = lambda rupees, i: max(1, round(rupees / price[i]))      # noqa: E731  whole shares for about so many rupees
    own = "type,id,name,quantity,avg_cost,buy_date\n" + "".join(f"STOCK,{sym},{name},{q},{cost:.2f},{bought}\n" for sym, name, q, cost in (
        (rows[0]["symbol"], "Synthetic Fall", many(50000, 0), price[0] * 1.3), (rows[1]["symbol"], "Synthetic Big", many(900000, 1), price[1] * 0.99),
        (rows[2]["symbol"], "Synthetic Calm", many(40000, 2), price[2] * 0.99), ("ZZGAP", "Synthetic Unknown", 4, 100)))
    broken = own + "STOCK,ZZBAD,Synthetic Broken,abc,100,2026-01-01\n"

    def variant(**kw):
        return json.dumps(dict(json.loads(json.dumps(d)), **kw)).encode("utf-8")
    old = (dt.date.fromisoformat(day) + dt.timedelta(days=9)).isoformat()
    states = {   # name: (file, today, words of the first sentence, banner in view, BUY rows in view)
        "normal": (variant(), day, "1 stock to buy. 2 of your stocks need you.", None, 1),
        "stale": (variant(), old, "This list is old, so nothing to buy. On the prices of", "Stale data - no new buys", 0),
        "paused": (variant(paused=True, paused_reason="SYNTHETIC reason"), day, "Buying is paused, so nothing to buy. 2 of your stocks need you.", "Paused: hold, no new buys", 0),
        "red light": (variant(regime=dict(d["regime"], state="RISK_OFF")), day, "The market light is red, so nothing to buy.", "Market light red: no new buys", 0),
        "no list": (variant(todays_list=None, todays_list_reason="SYNTHETIC: not built."), day, "There is no Buy list today. 2 of your stocks need you.", None, 0),
        "early list": (variant(todays_list=dict(d["todays_list"], status="PROVISIONAL")), day, "1 stock to buy so far: this is the early list", None, 1),
        "papers not read": (variant(todays_list=dict(d["todays_list"], news_status={"overall": "MISSING", "layer": "OK", "sources": []})), day, "1 stock to buy today, but the papers were not read.", None, 1),
    }
    test_line = {"no list": "No clear test result of the model in today's data. Treat it as not passed: pretend money only."}
    axe_n = 0
    for state, (body, today, sentence, banner, buys) in states.items():
        srv, base = serve(body)
        for w_, h_ in VIEWPORTS:
            at = f"{state} {w_}"
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={today}#/today", w_, h_, folds=False)
            look = lambda name: page.evaluate(FIRST_VIEW_JS, name)      # noqa: E731,B023
            v = look("today")
            want("Load your holdings file to see which of your stocks need you." in v["text"] and "no holdings file is loaded" in v["text"], f"{at}: without a file Today does not say how to load it")
            page.evaluate("location.hash = '#/portfolio'")
            page.wait_for_function("() => document.querySelector('#page-portfolio').classList.contains('active')")
            want(page.locator("#holdingsFile").is_visible() and look("portfolio")["i"] == 0, f"{at}: without a file the file picker is not in view (or has an 'i')")
            page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": own.encode()})
            page.wait_for_function("() => window.MM.state().holdings === 4")
            want(not page.locator("#holdingsFile").is_visible() and "Your file: 4 holdings" in page.inner_text("#filesLine"), f"{at}: with a file loaded the file part is not one line")
            for name, hash_ in (("today", "today"), ("portfolio", "portfolio"), ("stock", f"stock/{rows[0]['symbol']}"), ("more", "more")):
                page.evaluate("h => { location.hash = h; }", f"#/{hash_}")
                page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
                page.wait_for_timeout(200)
                v = look(name)
                want(v["menu"] == MENU, f"{at} {name}: menu {v['menu']}")
                want(v["i"] == 0 and v["pills"] == 0, f"{at} {name}: {v['i']} 'i' button(s) and {v['pills']} pill(s) before any tap")
                code = RULE_CODE.findall(v["text"].replace(rows[0]["symbol"], ""))
                want(not code, f"{at} {name}: rule code or engine word in the first view {code}")
                want(not BAD_TEXT.search(v["text"]) and v["scroll"] <= 0, f"{at} {name}: bad text or {v['scroll']} px of sideways scrolling")
                want(not v["small"], f"{at} {name}: tap targets under 44 px {v['small']}")
                # UI-3 (D222): the line "Stale data - no new buys" stands on Today only; every other banner on every screen
                only_today = banner == "Stale data - no new buys" and name != "today"
                want(banner is None or (banner in v["text"]) != only_today, f"{at} {name}: the banner {banner!r} is {'in view, but belongs on Today only' if only_today else 'not in view'}")
                # a note that names an engine file is for the builder: one closed line on More, nowhere on the other three screens
                tech = page.evaluate("Array.from(document.querySelectorAll('.techline')).filter(e => e.checkVisibility()).map(e => [e.parentNode.id, e.innerText.trim(), e.textContent.includes('nse_holidays.json')])")
                want(tech == ([["moreNotes", "A technical note for the builder (blocks nothing)", True]] if name == "more" else []), f"{at} {name}: technical note {tech}")
                if Axe is not None and state in ("normal", "stale"):
                    ax, _ = axe_findings(Axe().run(page, options=AXE_OPTIONS).response, f"{at} {name} closed")
                    bad.extend(ax)
                    axe_n += 1
                if name == "today":
                    t = v["text"]
                    want(sentence in page.inner_text("#h-today"), f"{at}: first sentence {page.inner_text('#h-today')!r}")
                    limits = d["sell_rules"]
                    for x in ("Synthetic Fall", f"23% below your buying price. Your limit is {limits['stop_loss_from_entry_pct']}%.", "Synthetic Big", f"Your limit is {limits['trim_above_weight_pct']}%.",
                              "1 stock I could not check: Synthetic Unknown",
                              test_line.get(state, "The model has not passed its test. Its picks are practice with pretend money only.")):
                        want(x in t, f"{at}: {x!r} is not in view without a tap")
                    want(page.locator("#tdBuy .prow").count() == buys and ("Practice only: the model has not passed its test yet." in t) == bool(buys), f"{at}: {page.locator('#tdBuy .prow').count()} Buy row(s), wanted {buys}")
                    chips = page.evaluate("Array.from(document.querySelectorAll('#tdNeed .prow')).map(r => [r.querySelector('.pname').innerText, r.querySelector('.chip').innerText])")
                    want(chips == [["Synthetic Fall", "Sell"], ["Synthetic Big", "Sell some"]], f"{at}: rows that need action {chips}")
                if name == "portfolio":
                    want("Synthetic Fall" in v["text"] and "4 holdings meet your 0.033% a day goal" in v["text"] and "Where to put spare cash" in v["text"], f"{at}: My money {v['text'][:300]!r}")
                if name == "stock":
                    want("Strong. Number 5 in the list." in v["text"] and "You own it" in v["text"] and "bad news" in v["text"].lower() and "Buy" not in page.inner_text("#page-stock .plain"), f"{at}: Check a stock {v['text'][:300]!r}")
            if state == "normal":
                # audit #4 (D233 (5)): a row that could not be read is named, and no "Sell some" comes from weights without it
                page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": broken.encode()})
                page.evaluate("location.hash = '#/today'")
                page.wait_for_function("() => document.querySelector('#page-today').innerText.includes('1 row of your file could not be read: line 6 (ZZBAD)')")
                need = page.evaluate("Array.from(document.querySelectorAll('#page-today .prow')).map(r => [r.querySelector('.pname').innerText, (r.querySelector('.chip') || {}).innerText])")
                want(["Synthetic Big", "Wait"] in need and ["Synthetic Fall", "Sell"] in need, f"{at}: with a row that could not be read {need}")
                page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": own.encode()})
                page.wait_for_function("() => !document.querySelector('#page-today').innerText.includes('could not be read')")
                # an opened row has the pills, the "i" and the rule; nothing of the old page is gone
                page.evaluate("location.hash = '#/today'")
                page.wait_for_function("() => document.querySelector('#page-today').classList.contains('active')")
                page.locator("#tdNeed .prow > summary").first.click()
                want(f"Money back: about {inr(many(50000, 0) * price[0])} before charges and tax" in page.inner_text("#tdNeed"), f"{at}: opened row {page.inner_text('#tdNeed')[:300]!r}")
                page.locator("#tdNeed .prow .pline > summary").first.click()
                deep = page.evaluate("(() => { const b = document.querySelector('#tdNeed .prow'), s = q => Array.from(b.querySelectorAll(q)).filter(e => e.checkVisibility()).length; return [s('.pill.check'), s('.ibtn'), b.innerText]; })()")
                want(deep[0] == 8 and deep[1] >= 9 and "D22b" in deep[2] and "SELL" in deep[2], f"{at}: the opened row has {deep[:2]} pills and 'i'")
                page.locator("#tdBuy .prow > summary").first.click()
                want("shares" not in page.inner_text("#tdBuy").lower() and "Sell again if it falls to" in page.inner_text("#tdBuy"), f"{at}: Buy row while the switch-on rule is not met {page.inner_text('#tdBuy')[:300]!r}")
                page.locator("#todayBehind > summary").click()
                want(page.locator("#tlOwnCounts").is_visible() and page.locator("#todayKpis").is_visible() and page.locator("#freshness").is_visible(), f"{at}: the full Today page does not open")
                # every old page: from the screens, and by its old address; its menu entry is lit
                for name in ("experts", "rankings", "performance", "algo", "learn"):
                    page.evaluate("location.hash = '#/more'")
                    page.wait_for_function("() => document.querySelector('#page-more').classList.contains('active')")
                    page.click(f"#moreLinks a[href='#/{name}']")
                    page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
                page.evaluate("location.hash = '#/portfolio'")
                page.wait_for_function("() => document.querySelector('#page-portfolio').classList.contains('active')")
                page.click("#page-portfolio a[href='#/planner']")
                page.wait_for_function("() => document.querySelector('#page-planner').classList.contains('active')")
                for hash_, page_, lit in (("planner", "planner", "My money"), ("rankings", "rankings", "More"), ("algo", "algo", "More"), ("experts", "experts", "More"), ("performance", "performance", "More"),
                                          ("learn/learn-tax", "learn", "More"), (f"stock/{rows[1]['symbol']}", "stock", "Check a stock"), ("today", "today", "Today")):
                    page.evaluate("h => { location.hash = h; }", f"#/{hash_}")
                    page.wait_for_function(f"() => document.querySelector('#page-{page_}').classList.contains('active')")
                    on = page.evaluate("Array.from(document.querySelectorAll('[data-go].active')).filter(b => b.getClientRects().length).map(b => (b.getAttribute('aria-label') || b.lastChild.data).trim())")
                    want(on == [lit], f"{at}: #/{hash_} lights {on}, wanted {lit}")
                # the search box: a name, a symbol, a wrong spelling and a stock that is not in the list
                # UI-3 (D224, D225): the page opens empty, also after a stock was looked at before; the symbol is text beside the name
                page.evaluate("location.hash = '#/stock'")
                page.wait_for_function("() => document.querySelector('#page-stock').classList.contains('active')")
                opened = page.evaluate("[document.querySelector('#stName') === null, document.querySelector('#stockPlain').innerText.trim(), document.querySelector('#stockFoundNote').innerText.trim(), document.querySelector('#stockDetails').hidden, document.querySelector('#stockPick') === null, document.querySelector('label.findbox > span').innerText.trim()]")
                want(opened == [True, "", "", True, True, "Type name or symbol of a stock"], f"{at}: Check a stock does not open empty: {opened}")
                page.fill("#stockFind", "synthetic number 2")
                page.click("#stockFound .fitem")
                page.wait_for_function("() => (document.querySelector('#stName') || {}).innerText === 'Synthetic Number 2'")
                want(page.inner_text("#stSym") == rows[2]["symbol"] and page.inner_text("#stDate").startswith("Prices of ") and page.locator("#page-stock select").count() == 0, f"{at}: symbol {page.inner_text('#stSym')!r}, date line {page.inner_text('#stDate')!r}")
                page.fill("#stockFind", "synthetik numbr 2")
                near = page.evaluate("Array.from(document.querySelectorAll('#stockFound .fitem b')).map(b => b.innerText)")
                want(near == ["Synthetic Number 2"] and "A similar name:" in page.inner_text("#stockFoundNote"), f"{at}: a wrong spelling brings {near}, {page.inner_text('#stockFoundNote')!r}")
                page.fill("#stockFind", "zzqqxx")
                want("is not among the stocks this site follows" in page.inner_text("#stockFoundNote") and not re.search(r"\d", page.inner_text("#stockFoundNote")), f"{at}: a stock outside the list: {page.inner_text('#stockFoundNote')!r}")
                page.press("#stockFind", "Enter")
                page.wait_for_function("() => (document.querySelector('#stName') || {}).innerText === 'ZZQQXX'")
                want("Not in the list." in page.inner_text("#stAnswer") and page.inner_text("#stSym") == "not present in our list", f"{at}: {page.inner_text('#stAnswer')!r} {page.inner_text('#stSym')!r}")
                # UI-3 (D221, D226): no box at the bottom left, no page name at the top, no big title on My money, Check a stock and More; "All stocks"
                for hash_, hid in (("portfolio", "h-portfolio"), ("stock", "h-stock"), ("more", "h-more"), ("rankings", None)):
                    page.evaluate("h => { location.hash = h; }", f"#/{hash_}")
                    page.wait_for_function(f"() => document.querySelector('#page-{hash_}').classList.contains('active')")
                    seen = page.evaluate("id => { const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return r.width * r.height; }; return [document.querySelector('#sideStatus') === null, box(document.querySelector('#crumb')), id ? box(document.getElementById(id)) : 0, document.querySelector('#crumb').textContent.trim() !== '', id ? document.getElementById(id).textContent.trim() !== '' : true]; }", hid)
                    want(seen[0] and seen[1] <= 1 and seen[2] <= 1 and seen[3] and seen[4], f"{at}: #/{hash_} box gone, page name area, title area, both still read aloud: {seen}")
                page.evaluate("location.hash = '#/more'")
                links = page.evaluate("Array.from(document.querySelectorAll('#moreLinks a b')).map(b => b.innerText)")
                want("All stocks" in links and not any(re.search(r"\d", x) for x in links), f"{at}: More links {links}")
            want(not errors, f"{at}: errors {errors[:2]}")
            ctx.close()
        srv.shutdown()
    # D193: Buy is no label of a stock on Rankings, Check a stock and Algo Lab (the values in the file stay)
    sig = {"symbol": rows[0]["symbol"], "strategy": "donchian_55", "strategy_name": "SYNTHETIC", "side": "BUY", "signal_at": day, "reference_close": 100.0, "entry_rule": "at next open", "stop_loss": 95.0,
           "risk_per_share": 5.0, "risk_pct_of_close": 5.0, "reasons": [], "source": "SYNTHETIC", "status": "ACTIVE", "actionable": True, "blocked_by": []}
    srv, base = serve(variant(algo=dict(base_doc.get("algo") or {}, status="OK", signals=[sig, dict(sig, side="EXIT", strategy="trend_break", stop_loss=None, risk_per_share=None, actionable=False)])))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}#/rankings")
    labels = page.evaluate("""() => ({zones: Array.from(new Set(Array.from(document.querySelectorAll('#rankTable tbody tr')).map(r => r.cells[4].childNodes[0].childNodes[0].data))), kpi: document.querySelector('#rankKpis').textContent,
      options: Array.from(document.querySelectorAll('#rankDecision option')).map(o => [o.value, o.textContent])})""")
    want("Buy zone" in labels["zones"] and set(labels["zones"]) <= {"Buy zone", "Hold zone", "Outside the zones", "Not enough data"}, f"Rankings: zone labels {labels['zones']}")
    want([o[0] for o in labels["options"]] == ["", "BUY", "HOLD", "AVOID", "INSUFFICIENT_DATA"] and not re.search(r"\b(?:BUY|HOLD|AVOID)\b", " ".join(o[1] for o in labels["options"]) + labels["kpi"]), f"Rankings: filter or tiles {labels}")
    page.select_option("#rankDecision", "BUY")
    want(page.locator("#rankTable tbody tr").count() == sum(1 for x in d["watchlist"] if x.get("decision") == "BUY"), "Rankings: the Buy zone filter shows other rows than the file's decision BUY")
    text = show(page, "algo")
    side = page.evaluate("Array.from(document.querySelectorAll('#algoSignals tbody tr')).map(r => r.cells[2].childNodes[0].childNodes[0].data)")
    ours = page.evaluate("['#algoKpis', '#algoFilter', '#algoSub', '#algoExposure'].map(q => document.querySelector(q).textContent).join(' ')")
    want(side == ["Entry signal", "Exit signal"] and not re.search(r"\bBUY\b|\bBuy\b", ours), f"Algo Lab: signals {side}, Buy in {ours!r}")
    want("Actionable entry signals" in text or "ACTIONABLE ENTRY SIGNALS" in text, "Algo Lab: the tile of the actionable entry signals")
    want(not errors, f"Rankings / Algo Lab: errors {errors[:2]}")
    ctx.close()
    srv.shutdown()
    problems += [f"simple screens: {b}" for b in bad]
    return [f"four simple screens, nothing opened (UI-1, D189-D193): {len(states)} states x {len(VIEWPORTS)} widths, axe on {axe_n} closed views: {'OK' if not bad else 'FAIL'}"]


PROW_JS = """(sel) => Array.from(document.querySelectorAll(sel + ' .prow')).map(r => [r.querySelector('.pname').innerText, Array.from(r.querySelectorAll('summary .chip')).map(c => c.innerText).join(' + '), r.querySelector('.preason').innerText])"""


def daily_buy_scenario(browser, base_doc: dict, problems: list[str], shots: Path | None = None) -> list[str]:
    """BL-2 (D195-D197; G369-G371) at both widths, as Jay sees it. SYNTHETIC holdings on the served file's own prices; the WATCH
    rows are the SAMPLE's (built by the engine's own rules), so every reason text comes from a real row shape."""
    bad: list[str] = []
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731
    clone = lambda x: json.loads(json.dumps(x))                       # noqa: E731
    day = base_doc["data_asof"]
    d = clone(base_doc)
    d["paused"], d["red_flags"], d["synthetic"], d["generated_at_ist"] = False, [], False, f"{day}T20:00:00+05:30"
    d["regime"] = dict(d.get("regime") or {}, state="RISK_ON")
    d["freshness"] = dict(d.get("freshness") or {}, is_stale=False, stale_reasons=[], no_new_buys=False, no_new_buys_reasons=[], notes=[])
    d["algo"] = dict(d.get("algo") or {}, signals=[], open_signals=[], exit_not_checked=[])
    close = lambda x: ((x.get("components") or {}).get("price") or {}).get("close")      # noqa: E731
    rows = sorted((x for x in d["watchlist"] if isinstance(close(x), (int, float)) and 60 < close(x) < 1500), key=lambda x: x["symbol"])[:6]      # by symbol: the same six with either quality half
    if len(rows) < 6:
        problems.append("daily Buy list: the served file has fewer than six prices between 60 and 1,500")
        return ["daily Buy list (BL-2): FAIL"]
    names = ["Synthetic Fresh", "Synthetic Room", "Synthetic Full", "Synthetic Fall", "Synthetic Doubt", "Synthetic Calm"]
    for i, w in enumerate(rows):
        w.update(flags=[], reasons=[], rank=2 + i, decision="BUY", asof=day, name=names[i], corporate_actions={"checked_from": "2021-01-01", "checked_to": day, "events": []},
                 triage_inputs={"rank": 2 + i, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    d["watchlist"] = rows + [x for x in d["watchlist"] if x not in rows]
    px, sym = [close(x) for x in rows], [x["symbol"] for x in rows]
    d["stock_news"] = {**(d.get("stock_news") or {}), "symbols": {sym[4]: {"expert_calls": [], "company_news": [
        {"polarity": "NEGATIVE", "category": "RESULTS", "summary": "Synthetic bad news.", "paper": "ET", "page_label": "p.3", "date": day}], "filings": [], "red_flags": [],
        "news_balance": {"POSITIVE": 0, "NEGATIVE": 1, "NEUTRAL": 0}}}}
    sample = clone(SAMPLE_DOC["todays_list"])
    model = {k: v for k, v in sample["buy"][0].items() if k != "case_against_skipped"}
    buy = [dict(clone(model), symbol=sym[i], name=names[i], rank=2 + i, position=i + 1, close=px[i], close_asof=day, stop_reference=round(px[i] * 0.82, 2), is_new=i == 0) for i in range(5)]
    buy[0]["case_against_skipped"] = [{"code": "RESULTS_SOON", "check": 2, "reason": "SYNTHETIC: no record yet"}, {"code": "NEGATIVE_NEWS", "check": 6, "partly_checked": True,
                                       "reason": "checked only in part: Financial Express not read; negative news in them cannot be ruled out"}]
    off = [r for r in sample["watch"] if r.get("not_good_enough")]
    ruled = [r for r in sample["watch"] if not r.get("not_good_enough")]
    before = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    d["todays_list"] = dict(sample, asof=day, signal_close=day, valid_from=day, status="FINAL", buy_status="OPEN", buy_blocked_reasons=[], weekly_check=False,
                            weekly_check_text="Not a weekly-check list: the paper portfolio buys nothing on it.", buy=buy, watch=off + ruled,
                            previous_list={"state": "OK", "session": day, "signal_close": before, "status": "FINAL", "symbols": sorted(sym[1:5]), "note": f"New = not on the list of {day}."})
    d["todays_list"]["counts"] = dict(sample["counts"], buy=5, buy_new=1, watch=len(off + ruled))
    d["switch_on"], d["price_history"], d["peak_staircase"] = {"status": "NOT_MET", "tests": []}, None, {
        "asof": day, "cash_factors_applied": True, "unit": "paise", "dates": [day], "symbols": {s: {"from": "2026-01-01", "last": day, "p": [0, round(p * 100)]} for s, p in zip(sym, px)}}
    box, pct = 300000, d["sell_rules"]["position_weight_pct"]
    full = box * pct / 100
    bought = (dt.date.fromisoformat(day) - dt.timedelta(days=20)).isoformat()
    q = [0, max(1, round(full * 0.3 / px[1])), int(full / px[2]) + 2, max(1, round(4000 / px[3])), max(1, round(4000 / px[4])), max(1, round(4000 / px[5]))]
    avg = [0, round(px[1] * 0.99, 2), round(px[2] * 1.01, 2), round(px[3] * 1.4, 2), round(px[4] * 0.99, 2), round(px[5] * 0.99, 2)]
    own = "type,id,name,quantity,avg_cost,buy_date\n" + "".join(f"STOCK,{sym[i]},{names[i]},{q[i]},{avg[i]},{bought}\n" for i in range(1, 6)) + f"MF,120716,Synthetic Index Fund,1000,1000,{bought}\n"
    paid, all_paid = q[1] * avg[1], sum(q[i] * avg[i] for i in range(1, 6))
    room = int(min(full - paid, box - all_paid) + 1e-6)
    left_words = f"{inr(room)} more fits under your {pct}%"
    private = ("Synthetic", str(avg[1]), "300000", "3,00,000")
    asked: list = []
    axe_n = 0

    def visit(doc, w_, h_, money=True, hash_="today", file=None):
        srv, base = serve(json.dumps(doc).encode("utf-8"))
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}#/portfolio", w_, h_, folds=False)
        page.on("request", lambda r: asked.append((r.method, r.url.startswith(base), r.url, r.post_data)))
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": (file or own).encode()})
        page.wait_for_function("n => window.MM.state().holdings === n", arg=len((file or own).strip().splitlines()) - 1)
        if money:
            page.fill("#moneyInput", str(box))
            page.press("#moneyInput", "Enter")
        go(page, hash_)
        return srv, ctx, page, errors

    def go(page, hash_):
        page.evaluate("h => { location.hash = h; }", f"#/{hash_}")
        page.wait_for_function(f"() => document.querySelector('#page-{hash_.split('/')[0]}').classList.contains('active')")
        page.wait_for_timeout(150)

    def done(srv, ctx, page, errors, at):
        sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        want(sw <= cw and not errors, f"{at}: sideways scroll {sw}/{cw} or errors {errors[:2]}")
        ctx.close()
        srv.shutdown()

    def shot(page, name, w_):
        if shots:
            page.screenshot(path=str(shots / f"bl2_{w_}_{name}.png"), full_page=True)

    for w_, h_ in VIEWPORTS:
        at = f"midweek {w_}"
        srv, ctx, page, errors = visit(d, w_, h_)
        v = page.evaluate(FIRST_VIEW_JS, "today")
        want(page.inner_text("#h-today").startswith("2 stocks to buy."), f"{at}: first sentence {page.inner_text('#h-today')!r}")
        # UI-3 (D222): the owned stock that says Buy stands with the holdings, the new stock under "New stocks to buy"; neither stands twice
        rows_ = page.evaluate(PROW_JS, "#tdBuy") + page.evaluate(PROW_JS, "#tdMineBuy")
        want([r[:2] for r in page.evaluate(PROW_JS, "#tdBuy")] == [[names[0], "Buy + New"]] and [r[:2] for r in page.evaluate(PROW_JS, "#tdMineBuy")] == [[names[1], "Buy"]], f"{at}: To buy {rows_}")
        want(len(rows_) == 2 and "You own it." in rows_[1][2] and left_words in rows_[1][2] and "You own it" not in rows_[0][2], f"{at}: the rupees left are not on the owned row {rows_}")
        heads = page.evaluate("Array.from(document.querySelectorAll('#tdAct h2, #tdRest h2')).map(h => h.innerText)")
        want(heads == ["Your stocks", "New stocks to buy"], f"{at}: order of Today {heads}")
        want("shares" not in (page.inner_text("#tdBuy") + page.inner_text("#tdMineBuy")).lower() and v["i"] == 0 and v["pills"] == 0 and not v["small"] and v["scroll"] <= 0, f"{at}: a share count, a pill, an 'i' or a small tap target {v['i'], v['pills'], v['small'], v['scroll']}")
        code = RULE_CODE.findall(v["text"])
        want(not code and not BAD_TEXT.search(v["text"]), f"{at}: rule code or bad text in the first view {code}")
        want(page.locator("#tdNewNote").count() == 0, f"{at}: a note about New marks although the day before is known")
        want([r[:2] for r in page.evaluate(PROW_JS, "#tdNeed")] == [[names[3], "Sell"]], f"{at}: Sell does not win {page.evaluate(PROW_JS, '#tdNeed')}")
        want(f"{len(off)} not good enough, {len(ruled)} stopped by a rule" in page.inner_text("#tdWait"), f"{at}: {page.inner_text('#tdWait')!r}")
        # UI-3 (D222): every other holding stands in view with its answer, no tap needed
        want(page.locator("#tdOthers").count() == 0 and page.evaluate("Array.from(document.querySelectorAll('#tdKeep .prow')).every(r => r.querySelector('.chip') && r.querySelector('.chip').checkVisibility())"), f"{at}: a holding without an answer in view")
        others = page.inner_text("#tdKeep")
        want(names[2] in others and f"you already hold your full {pct}% of it" in others and names[4] in others and "Bad news in the papers" in others and names[5] in others and names[1] not in others, f"{at}: others {others!r}")
        page.click("#tdWait > summary")
        lines = page.evaluate("Array.from(document.querySelectorAll('#tdNotGood li')).map(l => [l.querySelector('.pname').innerText, l.querySelector('.preason').innerText])")
        want([x[0] for x in lines] == [r["name"] for r in off], f"{at}: not good enough {lines}")
        words = {"RESULTS_SOON": "Results or a board meeting in 3 trading days.", "HIGH_VOLATILITY": "Its price swings more than most: about ", "NEGATIVE_NEWS": "Bad news in the papers.", "SECTOR_AGAINST": "Its sector is falling.",
                 "MOMENTUM_ONLY": "It is in none of NSE's quality lists: only its price rise put it here.", "STRETCHED": "Its price has run far ahead: "}
        for r, x in zip(off, lines):
            want(all(words[c] in x[1] for c in r["blocked_by"]), f"{at}: {r['symbol']} {r['blocked_by']} shows only {x[1]!r}")
        want("Stopped by a rule" in page.inner_text("#tdWait") and "NSE keeps it under special watch." in page.inner_text("#tdWait"), f"{at}: the group of the hard rules")
        if Axe is not None:
            ax, _ = axe_findings(Axe().run(page, options=AXE_OPTIONS).response, f"{at} today opened")
            bad.extend(ax)
            axe_n += 1
        shot(page, "today_midweek", w_)
        page.locator("#tdBuy .prow > summary").first.click()
        want("Not checked today: if results or a board meeting come soon." in page.inner_text("#tdBuy") and "RESULTS" not in page.inner_text("#tdBuy"), f"{at}: a check that could not be made {page.inner_text('#tdBuy')[:600]!r}")
        want("Checked only in part today (Financial Express not read): if the papers have bad news on it." in page.inner_text("#tdBuy"), f"{at}: a paper that was not read {page.inner_text('#tdBuy')[:600]!r}")      # last audit 1, LA02-5
        # the same answer on My money and Check a stock
        go(page, "portfolio")
        mine = [r for r in page.evaluate(PROW_JS, "#mmPlain") if r[0] == names[1]]
        page.locator("#mmPlain .prow", has_text=names[1]).locator("summary").click()
        want(mine and mine[0][1] == "Buy" and left_words in page.inner_text("#mmPlain"), f"{at}: My money {mine}")
        shot(page, "my_money", w_)
        for i, chip, text in ((1, "Buy", left_words), (2, "Keep", f"you already hold your full {pct}% of it"), (3, "Sell", "below your buying price"), (4, "Wait", "Bad news in the papers"), (5, "Keep", "No sell rule has fired.")):
            go(page, f"stock/{sym[i]}")
            got = page.inner_text("#stOwn")
            want(page.inner_text("#stOwn .chip") == chip and text in got, f"{at}: Check a stock {names[i]}: {got!r}")
            if i == 1:
                shot(page, "owned_buy", w_)
        # the full list: the same rows, the New pill, the reasons, the verdict in the own table
        go(page, "today")
        page.evaluate(OPEN_FOLDS_JS)
        page.evaluate("document.getElementById('tlWatchBox').open = true")
        f = page.evaluate(LIST_DOM_JS)
        want(f["buy"] == sym[:2] and f["groups"]["tlGroupNotGood"]["rows"] == [r["symbol"] for r in off], f"{at}: full list BUY {f['buy']}, not good enough {f['groups']['tlGroupNotGood']}")
        want({x[0]: x[1] for x in f["verdicts"] if x[0] in sym} == {sym[1]: "BUY", sym[2]: "HOLD", sym[3]: "SELL", sym[4]: "WATCH", sym[5]: "HOLD"}, f"{at}: own table {f['verdicts']}")
        want(page.locator("#tlBuy .pill.newmark").count() == 1 and all(s in page.inner_text("#tlOwnListed") for s in sym[2:5]) and "1 BUY" in page.inner_text("#tlOwnCounts"), f"{at}: New pill, the owned names off the list, or the counts")
        want("Why it is not good enough" in page.inner_text("#tlWatch") and "model only, 0% real money until switch-on" in page.inner_text("#tlBuy") and "model only, 0% real money until switch-on" in page.inner_text("#tlTickets"), f"{at}: reasons or the missing quantity while the switch-on rule is not met")
        done(srv, ctx, page, errors, at)

        # the box is empty: the names stay, the owned stock says Keep and what is missing
        at = f"box empty {w_}"
        srv, ctx, page, errors = visit(d, w_, h_, money=False)
        want(page.inner_text("#h-today").startswith("1 stock to buy.") and [r[0] for r in page.evaluate(PROW_JS, "#tdBuy")] == [names[0]], f"{at}: {page.inner_text('#h-today')!r}")
        go(page, f"stock/{sym[1]}")
        want(page.inner_text("#stOwn .chip") == "Keep" and "Add your Money for stocks to see if there is room." in page.inner_text("#stOwn"), f"{at}: {page.inner_text('#stOwn')!r}")
        done(srv, ctx, page, errors, at)

        # G376 (D22d): "Sell some" counts the money left. Stocks only, no fund: names[1] was bought at under 5% of the box, but is above
        # 10% of the holdings alone
        at = f"money left in the weight {w_}"
        few = "\n".join(x for x in own.splitlines() if not x.startswith("MF,")) + "\n"
        worth = [q[i] * px[i] for i in range(6)]
        alone = worth[1] / sum(worth) * 100
        want(paid < full and alone > d["sell_rules"]["trim_above_weight_pct"] + 0.5, f"{at}: the made-up file does not show the case ({paid} of {full}, {alone:.1f}% of the holdings)")
        srv, ctx, page, errors = visit(d, w_, h_, hash_="portfolio", file=few)

        def says(name):
            return next((r[1] for r in page.evaluate(PROW_JS, "#mmPlain") if r[0] == name), None)

        def type_box(text, button=False):
            page.fill("#moneyInput", text)
            page.click("#moneyUse") if button else page.press("#moneyInput", "Enter")
            page.wait_for_timeout(100)
        mine_text = lambda: page.locator("#mmPlain .prow", has_text=names[1]).text_content()      # noqa: E731
        base_text = lambda: page.text_content("#pfConventions")                                    # noqa: E731
        want(says(names[1]) == "Buy" and f"{worth[1] / (sum(worth) + box - all_paid) * 100:.1f}% of your money in shares and share funds, counting the Rs " in mine_text(), f"{at}: box filled {says(names[1])} {mine_text()!r}")
        want("left of your Money for stocks" in base_text() and "Cash is not counted" not in base_text(), f"{at}: weight base {base_text()!r}")
        shot(page, "money_left", w_)
        go(page, "today")
        want([r[0] for r in page.evaluate(PROW_JS, "#tdBuy")] == names[:1] and [r[0] for r in page.evaluate(PROW_JS, "#tdMineBuy")] == names[1:2] and [r[:2] for r in page.evaluate(PROW_JS, "#tdNeed")] == [[names[3], "Sell"]], f"{at}: Today {page.evaluate(PROW_JS, '#tdBuy')} {page.evaluate(PROW_JS, '#tdMineBuy')} {page.evaluate(PROW_JS, '#tdNeed')}")
        go(page, "portfolio")
        type_box("")
        want(says(names[1]) == "Sell some" and f"{round(alone)}% of your money is in this one stock. Your limit is 10%." in mine_text() and "counting the" not in mine_text() and "Cash is not counted" in base_text(), f"{at}: box emptied {says(names[1])} {mine_text()!r}")
        go(page, "today")
        want([r[0] for r in page.evaluate(PROW_JS, "#tdBuy")] == names[:1] and [names[1], "Sell some"] in [r[:2] for r in page.evaluate(PROW_JS, "#tdNeed")], f"{at}: Today, box emptied {page.evaluate(PROW_JS, '#tdNeed')}")
        go(page, "portfolio")
        type_box(str(box), button=True)
        want(says(names[1]) == "Buy", f"{at}: box filled again {says(names[1])}")
        type_box("1000", button=True)
        want(says(names[1]) == "Sell some" and "more than this box says" in page.inner_text("#moneyLeft"), f"{at}: more paid than the box says {says(names[1])}")
        done(srv, ctx, page, errors, at)
        # the only stock of the file: nothing to trim with the money left counted, Wait without it (09-7, D157)
        at = f"the only stock {w_}"
        srv, ctx, page, errors = visit(d, w_, h_, hash_="portfolio", file="\n".join(few.splitlines()[:2]) + "\n")
        one = [says(names[1])]
        type_box("")
        want(one + [says(names[1])] == ["Buy", "Wait"], f"{at}: {one + [says(names[1])]}")
        # the clear button takes the money left out of the weights at once (the SAMPLE holdings stay on the page)
        page.evaluate("document.getElementById('filesBox').open = true")
        page.click("#loadSample")
        page.wait_for_function("() => window.MM.state().holdings_origin === 'SAMPLE'")
        type_box("90000000")
        page.check("#rememberSwitch")
        counted = "left of your Money for stocks" in base_text()
        page.click("#rememberClear")
        page.wait_for_timeout(100)
        want(counted and "Cash is not counted" in base_text() and page.evaluate("window.MM.state().holdings") > 0, f"{at}: clear button {counted} {base_text()!r}")
        done(srv, ctx, page, errors, at)

        # no buying date: his own trailing stop cannot be checked, so the stock says Keep with that reason (D198 (10))
        at = f"no buying date {w_}"
        srv, ctx, page, errors = visit(d, w_, h_, file=own.replace(f"{avg[1]},{bought}", f"{avg[1]},"))
        want([r[0] for r in page.evaluate(PROW_JS, "#tdBuy")] == [names[0]], f"{at}: To buy {page.evaluate(PROW_JS, '#tdBuy')}")
        go(page, f"stock/{sym[1]}")
        want(page.inner_text("#stOwn .chip") == "Keep" and "your own sell rule could not be checked" in page.inner_text("#stOwn"), f"{at}: {page.inner_text('#stOwn')!r}")
        done(srv, ctx, page, errors, at)

        # audit #3 D5: the price history starts after his buying date, so the highest price is known only in part: Keep, never Buy
        at = f"highest price known in part {w_}"
        x, last = clone(d), dt.date.fromisoformat(day)
        x["peak_staircase"]["symbols"].pop(sym[1])
        x["price_history"] = {"dates": [(last - dt.timedelta(days=k)).isoformat() for k in (3, 2, 1, 0)], "closes": {sym[1]: [px[1]] * 4}}
        srv, ctx, page, errors = visit(x, w_, h_)
        want([r[0] for r in page.evaluate(PROW_JS, "#tdBuy")] == [names[0]], f"{at}: To buy {page.evaluate(PROW_JS, '#tdBuy')}")
        go(page, f"stock/{sym[1]}")
        want(page.inner_text("#stOwn .chip") == "Keep" and "your own sell rule could not be checked" in page.inner_text("#stOwn"), f"{at}: {page.inner_text('#stOwn')!r}")
        done(srv, ctx, page, errors, at)

        # the day before is missing: no mark, one line that says so
        at = f"no day before {w_}"
        x = clone(d)
        x["todays_list"]["previous_list"] = {"state": "MISSING", "session": None, "signal_close": None, "status": None, "symbols": [], "note": f"No New marks: the list of the trading day before is missing (the last one is of {before}, needed is {day})."}
        for r in x["todays_list"]["buy"]:
            r.pop("is_new")
        srv, ctx, page, errors = visit(x, w_, h_)
        want("New" not in [c for r in page.evaluate(PROW_JS, "#tdBuy") for c in r[1].split(" + ")] and page.inner_text("#tdNewNote").startswith("No New marks: ") and day not in page.inner_text("#tdNewNote"), f"{at}: {page.evaluate(PROW_JS, '#tdBuy')}")
        done(srv, ctx, page, errors, at)

        # nothing to buy is a right and complete screen
        at = f"nothing to buy {w_}"
        x = clone(d)
        x["todays_list"]["buy"] = []
        srv, ctx, page, errors = visit(x, w_, h_)
        want(page.inner_text("#h-today").startswith("Nothing to buy today.") and page.locator("#tdBuy").count() == 0 and "not good enough" in page.inner_text("#tdWait"), f"{at}: {page.inner_text('#h-today')!r}")
        shot(page, "nothing_to_buy", w_)
        done(srv, ctx, page, errors, at)

        # the switch-on rule is met: the ticket of the owned stock never costs more than its room
        at = f"switch-on met {w_}"
        x = clone(d)
        x["switch_on"] = {"status": "MET", "tests": [{"id": i, "status": "MET"} for i in (1, 2, 3)]}
        srv, ctx, page, errors = visit(x, w_, h_)
        page.evaluate(OPEN_FOLDS_JS)
        tk = page.evaluate("Array.from(document.querySelectorAll('#tlTickets tbody tr')).filter(r => /^BUY/.test(r.cells[0].innerText)).map(r => [r.cells[0].innerText.split(/\\s+/)[1], parseFloat((r.cells[1].querySelector('b') || {}).innerText), parseFloat(r.cells[2].querySelector('b').innerText.replace(/,/g, ''))])")
        mine = [t for t in tk if t[0] == sym[1]]
        want([t[0] for t in tk] == sym[:2] and mine and 0 < mine[0][1] * mine[0][2] <= room + 1e-6, f"{at}: tickets {tk}, room {room}")
        done(srv, ctx, page, errors, at)

        # audit #3 D10: room for one share at the close, but not at the buy limit: the stock is named with its 0 shares
        at = f"no share fits {w_}"
        n = max(1, int(full / px[1]) - 1)
        one = f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{sym[1]},{names[1]},{n},{(full - px[1] * 1.002 - 1) / n:.4f},{bought}\n"
        srv, ctx, page, errors = visit(x, w_, h_, file=one)
        page.evaluate(OPEN_FOLDS_JS)
        txt = page.inner_text("#tlPortfolioCheck")
        want(f"{sym[1]}: Cut from " in txt and " to 0 shares: you own this stock" in txt, f"{at}: {txt[:500]!r}")
        done(srv, ctx, page, errors, at)

    leaks = [a for a in asked if a[0] != "GET" or not a[1] or a[3] or any(p in a[2] for p in private)]
    want(not leaks, f"a request that is not a plain GET to the test server: {leaks[:2]}")
    problems += [f"daily Buy list: {b}" for b in bad]
    return [f"daily Buy list (BL-2, D195-D197): New mark, not good enough with every reason, Buy on an owned stock with {inr(room)} left, 9 lists x {len(VIEWPORTS)} widths, the money left in the weight of a stock (G376), axe on {axe_n} views: {'OK' if not bad else 'FAIL'}"]


ALL_STORAGE_JS = """async () => { let ls = {}; try { ls = Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)])); } catch (e) { ls = {error: String(e)}; }
  return {local: ls, session: sessionStorage.length, cookie: document.cookie, idb: indexedDB.databases ? (await indexedDB.databases()).length : 0, caches: window.caches ? (await caches.keys()).length : 0}; }"""
KEPT = ["marketmind.holdings", "marketmind.money"]


def remember_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """UI-2 (D194, D198 (2), (5); G368) at both widths, as Jay sees it (nothing opened). SYNTHETIC holdings on the served file's own prices."""
    bad: list[str] = []
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731
    day = base_doc["data_asof"]
    d = json.loads(json.dumps(base_doc))
    d["paused"], d["synthetic"], d["generated_at_ist"] = False, False, f"{day}T20:00:00+05:30"
    d["regime"] = dict(d.get("regime") or {}, state="RISK_ON")
    d["freshness"] = dict(d.get("freshness") or {}, is_stale=False, stale_reasons=[], no_new_buys=False, no_new_buys_reasons=[], notes=[])
    w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)))
    sym, buy = w["symbol"], json.loads(json.dumps(SAMPLE_DOC["todays_list"]["buy"][0]))
    d["todays_list"] = dict(json.loads(json.dumps(SAMPLE_DOC["todays_list"])), asof=day, signal_close=day, status="FINAL", buy_status="OPEN", weekly_check=True, buy=[dict(buy, symbol="SYNBUY", name="Synthetic Buy")])
    d["switch_on"] = {"status": "NOT_MET", "tests": []}
    share = d["sell_rules"]["position_weight_pct"]
    head = "type,id,name,quantity,avg_cost,buy_date\n"
    first = head + f"STOCK,{sym},Private Alpha,10,1234.50,2026-01-05\n"
    newer = head + f"STOCK,{sym},Private Alpha,10,1234.50,2026-01-05\nSTOCK,ZZPRIV,Private Beta,100,2000,2026-02-05\n"
    broker = "Stock Name,ISIN,Quantity,Average buy price\nPrivate Gamma,INE000000000,5,100\n"
    isin = next(iter(json.loads((SITE / "data" / "isin_map.json").read_text(encoding="utf-8"))["map"]))
    broker += f"Private Delta,{isin},7,300\n"
    private = ("Private", "1234.5", "ZZPRIV", "300000", "3,00,000", "SYNPROFILE")
    srv, base = serve(json.dumps(d).encode("utf-8"))
    url = f"{base}/index.html?today={day}#/portfolio"

    for w_, h_ in VIEWPORTS:
        at = f"{w_}"
        ctx, asked, errors = browser.new_context(viewport={"width": w_, "height": h_}), [], []
        ctx.on("request", lambda r: asked.append((r.method, r.url, r.post_data)))      # noqa: B023

        def tab():
            pg = ctx.new_page()                                                          # noqa: B023
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)   # noqa: B023
            pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))          # noqa: B023
            pg.goto(url)
            pg.wait_for_selector("body[data-ready='1']", timeout=15000)
            return pg

        def load(pg, text, n, sel="#holdingsFile", name="my_file.csv"):
            pg.set_input_files(sel, {"name": name, "mimeType": "text/csv", "buffer": text.encode()})
            pg.wait_for_function(f"() => window.MM.state().holdings === {n}")

        def go(pg, name):
            pg.evaluate("h => { location.hash = h; }", f"#/{name}")
            pg.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")

        def store(pg):
            return pg.evaluate(ALL_STORAGE_JS)
        nothing = {"local": {}, "session": 0, "cookie": "", "idb": 0, "caches": 0}
        page = tab()
        # ---- off (the default): the box works, nothing is stored; an empty box shows the names and no rupees
        want(page.is_checked("#rememberSwitch") is False and not page.locator("#rememberClear").is_visible() and "Off: nothing is stored" in page.inner_text("#rememberNote"), f"{at}: not off by default")
        go(page, "today")
        want("Synthetic Buy" in page.inner_text("#tdBuy") and "Add your Money for stocks" in page.inner_text("#tdMoney") and "Rs" not in page.inner_text("#tdMoney"), f"{at}: empty box {page.inner_text('#tdMoney')!r}")
        go(page, "portfolio")
        load(page, first, 1)
        want(page.locator("#moneyAsk").inner_text() == "", f"{at}: the question on the first load")
        for text, words in (("0", "cannot be zero"), ("-5", "below zero"), ("abc", "cannot read"), ("99999999999", "too large")):
            page.fill("#moneyInput", text)
            page.click("#moneyUse")
            want(words in page.inner_text("#moneyNote") and "Money left" not in page.inner_text("#moneyNote"), f"{at}: amount {text!r}: {page.inner_text('#moneyNote')!r}")
        page.fill("#moneyInput", "Rs 3,00,000")
        page.press("#moneyInput", "Enter")
        want("Money left: Rs 2,87,655. You paid Rs 12,345 for the stocks you hold." in page.inner_text("#moneyNote"), f"{at}: money left {page.inner_text('#moneyNote')!r}")
        want(page.input_value("#moneyInput") == "3,00,000" and store(page) == nothing, f"{at}: off, but stored: {store(page)}")
        go(page, "today")
        line = f"Up to Rs {300000 * share / 100:,.0f} for one stock ({share}% of your Money for stocks). Rs 2,87,655 left in total."
        want(page.inner_text("#tdMoney") == line and "Practice only" in page.inner_text("#tdPractice"), f"{at}: Today {page.inner_text('#tdMoney')!r}")
        page.locator("#tdBuy .prow > summary").first.click()
        want(line in page.inner_text("#tdBuy") and not re.search(r"\d+ share", page.inner_text("#tdBuy")), f"{at}: opened Buy row {page.inner_text('#tdBuy')[:400]!r}")
        go(page, "portfolio")
        page.reload()
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        want(page.evaluate("window.MM.state().holdings") == 0 and page.input_value("#moneyInput") == "", f"{at}: off, but back after a reload")
        # ---- on: exactly two entries, brought back with both dates; a newer amount and a date replace the copy
        load(page, first, 1)
        page.fill("#moneyInput", "3,00,000")
        page.check("#rememberSwitch")                                                     # the typed amount is taken without pressing the button
        st = store(page)
        want(sorted(st["local"]) == KEPT and {**st, "local": {}} == nothing, f"{at}: on: {list(st['local'])} {st['session']}")
        money, kept = (json.loads(st["local"].get(k, "{}")) for k in reversed(KEPT))
        want(money == {"v": 1, "amount": 300000, "typed": day} and kept.get("text") == first and kept.get("name") == "my_file.csv" and kept.get("asof") is None and kept.get("stored") == day, f"{at}: entries {money} {kept}")
        page.evaluate("document.querySelector('#filesBox').open = true; document.querySelector('#filesMore').open = true;")
        page.fill("#holdingsAsOf", day)
        page.wait_for_function(f"() => JSON.parse(localStorage.getItem('marketmind.holdings')).asof === '{day}'")
        page.reload()
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        plain = f"{dt.date.fromisoformat(day).day} {dt.date.fromisoformat(day):%b %Y}"
        note = page.inner_text("#rememberNote")
        want(page.evaluate("window.MM.state().holdings") == 1 and page.input_value("#moneyInput") == "3,00,000" and page.is_checked("#rememberSwitch"), f"{at}: not back after a reload")
        want("Brought back from this device." in note and f"Money for stocks: Rs 3,00,000, typed on {plain}." in note and f"Holdings file: my_file.csv, holdings of {plain}, stored on {plain}." in note, f"{at}: the two dates {note!r}")
        want(page.inner_text("#moneyAsk") == "", f"{at}: the question after bringing back")
        # an old copy is never taken for today's: Today says from which day it is
        go(page, "today")
        want(page.locator("#tdOldFile").count() == 0, f"{at}: a file of today is called old")
        later = (dt.date.fromisoformat(day) + dt.timedelta(days=10)).isoformat()
        page.goto(url.replace(f"today={day}", f"today={later}").replace("#/portfolio", "#/today"))
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        want(f"it is of {plain}. If you bought or sold since, load a newer one" in page.inner_text("#tdLight"), f"{at}: an old copy of the file is not named on Today: {page.inner_text('#tdLight')!r}")
        page.goto(url)
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        page.fill("#moneyInput", "4,00,000")
        page.click("#moneyUse")
        want(json.loads(store(page)["local"]["marketmind.money"])["amount"] == 400000, f"{at}: a new amount does not replace the copy")
        # ---- a newer file asks once; the same file again does not; Yes and Change
        load(page, newer, 2)
        want("Brought back" not in page.inner_text("#rememberNote"), f"{at}: a newly loaded file is still called brought back")
        want("Is your Money for stocks still right?" in page.inner_text("#moneyAsk") and json.loads(store(page)["local"]["marketmind.holdings"])["text"] == newer, f"{at}: a newer file: {page.inner_text('#moneyAsk')!r}")
        v = page.evaluate(FIRST_VIEW_JS, "portfolio")
        want(v["i"] == 0 and v["pills"] == 0 and not v["small"] and v["scroll"] <= 0 and not RULE_CODE.search(v["text"].replace(sym, "")), f"{at}: first view of My money: {v['i']} i, {v['pills']} pills, small {v['small']}, scroll {v['scroll']}")
        if Axe is not None:
            bad.extend(axe_findings(Axe().run(page, options=AXE_OPTIONS).response, f"{at} My money with the box, closed")[0])
        page.click("#moneyAsk [data-ask='yes']")
        want(page.inner_text("#moneyAsk") == "", f"{at}: the question stays after Yes")
        load(page, newer, 2)
        page.wait_for_timeout(150)
        want(page.inner_text("#moneyAsk") == "", f"{at}: the question for the same file")
        load(page, first, 1)
        page.click("#moneyAsk [data-ask='change']")
        want(page.inner_text("#moneyAsk") == "" and page.evaluate("document.activeElement.id") == "moneyInput", f"{at}: Change does not lead to the box")
        # ---- more paid than the box says: 0 left
        page.fill("#moneyInput", "10,000")
        page.click("#moneyUse")
        want("Money left: Rs 0." in page.inner_text("#moneyNote") and "more than this box says" in page.inner_text("#moneyNote"), f"{at}: over {page.inner_text('#moneyNote')!r}")
        # ---- SAMPLE files, the profile and the journal are never stored; the own copy stays
        page.evaluate("document.querySelector('#filesBox').open = true; document.querySelector('#filesMore').open = true;")
        page.set_input_files("#profileFile", {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps({"note": "SYNPROFILE", "allocation": {}}).encode()})
        page.wait_for_function("() => window.MM.state().profile_origin === 'USER'")
        page.evaluate("document.querySelector('#filesBox').open = true;")
        page.click("#loadSample")
        page.wait_for_function("() => window.MM.state().holdings_origin === 'SAMPLE'")
        st = store(page)
        want(sorted(st["local"]) == KEPT and json.loads(st["local"]["marketmind.holdings"])["text"] == first and not re.search("SMPL_|SAMPLE|SYNPROFILE|journal", json.dumps(st["local"])), f"{at}: SAMPLE or profile stored: {st['local']}")
        # ---- a broker export: the converted rows are kept, with the row that did not come in
        page.evaluate("document.querySelector('#filesBox').open = true;")
        page.set_input_files("#brokerFile", {"name": "export.csv", "mimeType": "text/csv", "buffer": broker.encode()})
        page.wait_for_function("() => window.MM.state().holdings_origin === 'USER' && window.MM.state().holdings === 1")
        kept = json.loads(store(page)["local"]["marketmind.holdings"])
        want(kept["text"].startswith("type,id,name") and "Average buy price" not in kept["text"] and len(kept["not_read"]) == 1, f"{at}: broker import kept {kept}")
        page.reload()
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        want("1 share still needs its NSE symbol" in page.inner_text("#mmPlain") and "Money left: not known" in page.inner_text("#moneyNote"), f"{at}: a brought-back broker file looks complete: {page.inner_text('#moneyNote')!r}")
        # ---- clear: empty here and on the page
        page.click("#rememberClear")
        want(store(page) == nothing and page.evaluate("window.MM.state().holdings") == 0 and page.input_value("#moneyInput") == "" and not page.is_checked("#rememberSwitch"), f"{at}: not empty after Clear: {store(page)}")
        want("gone from this device" in page.inner_text("#rememberNote"), f"{at}: {page.inner_text('#rememberNote')!r}")
        # ---- switching off removes both, what is on screen stays
        load(page, first, 1)
        page.fill("#moneyInput", "3,00,000")
        page.click("#moneyUse")
        page.check("#rememberSwitch")
        want(sorted(store(page)["local"]) == KEPT, f"{at}: on again")
        # another tab clears: this tab does not store it again by itself
        other = tab()
        want(other.evaluate("window.MM.state().holdings") == 1, f"{at}: a second tab does not bring the file back")
        other.click("#rememberClear")
        page.wait_for_function("() => !document.querySelector('#rememberSwitch').checked")
        page.fill("#moneyInput", "3,50,000")
        page.click("#moneyUse")
        want(store(page) == nothing, f"{at}: stored again after another tab cleared it")
        other.close()
        page.check("#rememberSwitch")
        page.uncheck("#rememberSwitch")
        want(store(page) == nothing and page.evaluate("window.MM.state().holdings") == 1 and page.input_value("#moneyInput") == "3,50,000", f"{at}: switched off: {store(page)}")
        # ---- broken entries: named, not used, the page works
        for money_raw, file_raw, words in (("{broken", json.dumps({"v": 1, "text": first, "name": "f.csv", "asof": None, "stored": day, "skipped": [], "not_read": []}), "Your Money for stocks could not be read"),
                                           (json.dumps({"v": 1, "amount": 300000, "typed": day}), '{"v": 9}', "Your holdings file could not be read"),
                                           ('[1]', json.dumps({"v": 1, "text": "nonsense", "name": "f.csv", "asof": None, "stored": day, "skipped": [], "not_read": []}), "Your holdings file could not be read")):
            page.evaluate("v => { localStorage.setItem('marketmind.money', v[0]); localStorage.setItem('marketmind.holdings', v[1]); }", [money_raw, file_raw])
            page.reload()
            page.wait_for_selector("body[data-ready='1']", timeout=15000)
            want(words in page.inner_text("#rememberNote") and page.locator("#rememberClear").is_visible(), f"{at}: broken entry: {page.inner_text('#rememberNote')!r}")
            good_file, good_money = "could not be read" not in words or words.startswith("Your Money"), words.startswith("Your holdings") and money_raw.startswith("{")
            want(page.evaluate("window.MM.state().holdings") == (1 if good_file else 0) and page.input_value("#moneyInput") == ("3,00,000" if good_money else ""), f"{at}: a broken entry is used, or a good one is not ({words})")
        page.click("#rememberClear")
        want(store(page) == nothing, f"{at}: broken entries are not cleared")
        want(not errors, f"{at}: errors {errors[:2]}")
        want(asked and all(m == "GET" and u.startswith(base) and not body for m, u, body in asked) and not any(x in u for _, u, _ in asked for x in private), f"{at}: a request that is no plain GET to the test server: {[a for a in asked if a[0] != 'GET' or not a[1].startswith(base)][:2]}")
        ctx.close()

        # ---- a storage that throws (blocked), and one that is full for the file only
        for how, init in (("blocked", "Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('blocked', 'SecurityError'); }});"),
                          ("full", "Storage.prototype.setItem = function () { throw new DOMException('full', 'QuotaExceededError'); };"),
                          ("full for the file", "(() => { const set = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) { if (k === 'marketmind.holdings') throw new DOMException('full', 'QuotaExceededError'); set.call(this, k, v); }; })();")):
            ctx = browser.new_context(viewport={"width": w_, "height": h_})
            ctx.add_init_script(init)
            errors.clear()
            page = tab()
            load(page, first, 1)
            page.fill("#moneyInput", "3,00,000")
            page.click("#moneyUse")
            page.locator("#rememberSwitch").click()
            note = page.inner_text("#rememberNote")
            want("could not be stored on this device" in note if how.endswith("file") else "does not let the site remember anything" in note and not page.is_checked("#rememberSwitch"), f"{at}: storage {how}: {note!r}")
            want("Money left: Rs 2,87,655" in page.inner_text("#moneyNote") and not errors, f"{at}: storage {how}: the page does not work as without memory; errors {errors[:2]}")
            if how == "full for the file":
                want(list(store(page)["local"]) == ["marketmind.money"], f"{at}: {how}: {store(page)['local']}")
            ctx.close()
    srv.shutdown()
    problems += [f"remember: {b}" for b in bad]
    return [f"Money for stocks and the memory switch (UI-2, D194): off, on, reload, broken, blocked, full, clear, SAMPLE, the question; {len(VIEWPORTS)} widths: {'OK' if not bad else 'FAIL'}"]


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
    for name, must in (("today", "Market outlook: not available today"), ("experts", "Market outlook: not available today"), ("algo", "Algo Lab: not available today")):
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

    out += todays_list_scenarios(browser, base_doc, problems)
    out += buy_row_helper_scenario(browser, base_doc, problems)
    out += tab_left_open_scenario(browser, base_doc, problems)
    out += prices_after_the_open_scenario(browser, base_doc, problems)
    out += stale_list_scenario(browser, base_doc, problems)
    # These count the tickets of holdings only. The dry run follows the clock: after the last close of a week (24 Dec 2026, a Thursday)
    # it is a weekly check with BUY rows, whose tickets are not theirs - so they get the same file without BUY rows.
    own_doc = dict(base_doc, todays_list=dict(base_doc.get("todays_list") or {}, buy=[]))
    out += old_holdings_file_scenario(browser, own_doc, problems)
    out += sample_then_own_file_scenario(browser, base_doc, problems)
    out += sell_lots_scenario(browser, own_doc, problems)
    out += sell_and_trim_scenario(browser, own_doc, problems)
    out += price_jump_scenario(browser, own_doc, problems)
    out += same_answer_scenario(browser, base_doc, problems)
    out += other_fixes_scenario(browser, base_doc, problems)
    out += own_money_and_journal_scenario(browser, base_doc, problems)
    out += algo_not_checked_scenario(browser, base_doc, problems)
    out += unverified_prices_scenario(browser, base_doc, problems)
    out += audit2_scenario(browser, base_doc, problems)
    out += check_b8_pages(browser, own_doc, problems)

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



def xlsx_bytes(*sheets: list[list]) -> bytes:
    """A small xlsx, written by hand (no package needed), one list of rows for each sheet: numbers as numbers, everything else as text."""
    import io
    import zipfile
    from xml.sax.saxutils import escape
    cell = lambda v: f"<c><v>{v}</v></c>" if isinstance(v, (int, float)) else f'<c t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
    nos = range(1, len(sheets) + 1)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns:r="r"><sheets>' + "".join(f'<sheet name="Sheet{i}" sheetId="{i}" r:id="rId{i}"/>' for i in nos) + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships>' + "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in nos) + '</Relationships>')
        for i, rows in zip(nos, sheets):
            z.writestr(f"xl/worksheets/sheet{i}.xml", "<worksheet><sheetData>" + "".join("<row>" + "".join(cell(v) for v in r) + "</row>" for r in rows) + "</sheetData></worksheet>")
    return buf.getvalue()


def audit4_files_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """AI Studio audit #4 (28 Dec 2026), Groww files one after the other, as Jay loads them: what did not come in stays named (D2, D4), a
    question changes neither the old stocks nor their day (D1), a share he confirmed is known again by its ISIN and never by its name
    alone (D7), the money question is not asked about his own answer (D17), a price file that did not load is asked for again (D10)."""
    bad = []
    day = dt.date.fromisoformat(TODAY)
    d1, d2 = (day - dt.timedelta(days=5)).isoformat(), (day - dt.timedelta(days=1)).isoformat()
    # ZZLIST is on the site's list; ZZSPLIT was split 1:2 after the day of the first file; ZZSMALL is outside the list
    closes = {"schema": "nse-closes-1", "asof": d2, "since": d1, "dates": [d1, d2], "stocks": {
        "ZZLIST": {"f": 0, "p": [0, 101, 1, 100]}, "ZZSPLIT": {"f": 0, "p": [0, 1000, 1, 500], "e": [[d2, 0.5]]}, "ZZSMALL": {"f": 0, "p": [0, 61, 1, 60]}, "ZZBIG": {"f": 0, "p": [0, 501, 1, 500]}}}
    funds = {"schema": "fund-navs-1", "asof": d2, "funds": [["900001", "Synthetic Tax Saver Fund", "D", "equity", 110, d2]]}
    isin = {"schema": "isin-map-1", "map": {"INZSMPL00011": "ZZLIST", "INZSMPL00045": "ZZSPLIT", "INZSMPL00052": "ZZBIG"}}
    head = "Stock name,ISIN,Quantity,Buy price,Closing date,Closing price"
    dmy = "-".join(reversed(d2.split("-")))
    listed, small = f"ZZ LIST LIMITED,INZSMPL00011,100,120,{dmy},100", f"ZZ SMALL CAP LIMITED,INZSMPL00029,500,60,{dmy},60"
    csv = lambda name, *rows: {"name": name, "mimeType": "text/csv", "buffer": "\n".join(rows).encode()}
    mf = csv("Funds.csv", f"HOLDINGS AS ON {d2}", "Scheme Name,Units,Invested Value,Current Value", "Synthetic Tax Saver Fund Direct Growth,10,1000,1100")
    for w, h in VIEWPORTS:
        srv, base = serve(json.dumps(base_doc).encode())
        want = lambda ok, what: None if ok else bad.append(f"{w}: {what}")
        fetched = {"nse_closes": 0}

        def start(fail_first: bool = False):
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio", w, h)

            def closes_route(r):
                fetched["nse_closes"] += 1
                r.fulfill(status=200, content_type="application/json", body="not json" if fail_first and fetched["nse_closes"] == 1 else json.dumps(closes))
            ctx.route("**/data/nse_closes.json", closes_route)
            for name, doc in (("fund_navs", funds), ("isin_map", isin)):
                ctx.route(f"**/data/{name}.json", lambda r, *, doc=doc: r.fulfill(status=200, content_type="application/json", body=json.dumps(doc)))
            page.fill("#moneyInput", "300000"); page.click("#moneyUse")
            return ctx, page, errors

        def load(page, *files):
            page.evaluate("document.getElementById('brokerImport').innerHTML = ''")
            page.set_input_files("#brokerFile", list(files))
            page.wait_for_function("() => document.getElementById('brokerImport').textContent !== '' && !document.getElementById('filesReading')", timeout=10000)
            return page.inner_text("#brokerImport")
        left = lambda page: page.inner_text("#moneyLeft")

        def one_after_the_other():
            # D2, D17: a stocks file with one open question, then the funds file, then the answer
            ctx, page, errors = start()
            load(page, csv("Stocks.csv", head, listed, small))
            want("not known" in left(page) and "ZZ SMALL CAP" in left(page), f"D2 one open share: {left(page)!r}")
            load(page, mf)
            want("not known" in left(page) and "ZZ SMALL CAP" in left(page), f"D2 the funds file hid the open share: {left(page)!r}")
            want("Is your Money for stocks still right" in page.inner_text("#moneyAsk"), "a second file did not ask about the money")
            page.click('[data-ask="yes"]')
            txt = load(page, csv("Stocks.csv", head, listed, small, "Total,,600,42000"))
            want("ZZSMALL" in txt and "Total" not in txt, f"D4 the sum line: {txt!r}")
            page.click('[data-pick="ZZSMALL"]')
            page.wait_for_function("() => window.MM.state().holdings === 3", timeout=10000)
            want(page.inner_text("#moneyAsk") == "", "D17 his own answer was taken for another file")
            want("Money left: Rs 2,58,000" in left(page).replace("\u20b9", "Rs "), f"the money left with all rows: {left(page)!r}")
            # D7: the same file again asks nothing; the same name with another ISIN is asked
            txt = load(page, csv("Stocks.csv", head, listed, small))
            want("not loaded yet" not in txt and page.evaluate("window.MM.state().holdings") == 3 and page.inner_text("#moneyAsk") == "", f"D7 a confirmed share is asked again: {txt!r}")
            txt = load(page, csv("Stocks.csv", head, listed, small.replace("INZSMPL00029", "INZSMPL00777")))
            want("Your file from before had this name as ZZSMALL" in txt and "INZSMPL00777" in txt and "not known" in left(page), f"D7 another ISIN was taken by its name: {txt!r}")
            # D4: a fund row that cannot be read is no stock
            page.click('[data-pick="ZZSMALL"]')
            page.wait_for_function("() => window.MM.state().holdings === 3", timeout=10000)
            txt = load(page, csv("Funds.csv", "Scheme Name,Units,Invested Value,Current Value", "Synthetic Tax Saver Fund Direct Growth,10,1000,1100", "Synthetic Tax Saver Fund Direct Growth,0,1000,1100"))
            want("units" in txt and "2,58,000" in left(page), f"D4 a bad fund row hid the money left: {txt!r} {left(page)!r}")
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            want(sw <= cw and not errors, f"sideways scroll {sw}/{cw} or console errors {errors[:2]}")
            ctx.close()

        def only_questions():
            # D2: only open shares, then the funds: nothing may look complete
            ctx, page, errors = start()
            load(page, csv("Stocks.csv", head, small))
            load(page, mf)
            want("not known" in left(page) and "ZZ SMALL CAP" in left(page), f"D2 stocks with only questions, then funds: {left(page)!r}")
            ctx.close()
            ctx, page, errors = start()
            load(page, mf)
            want("3,00,000" in left(page), f"funds alone: {left(page)!r}")
            load(page, csv("Stocks.csv", head, small))
            want("not known" in left(page) and "ZZ SMALL CAP" in left(page), f"D2 funds, then stocks with only questions: {left(page)!r}")
            ctx.close()

        def no_sale_from_a_weight_without_all_rows():
            # seen with D2: one share is 83% of the rows that came in, but a third one is still open
            ctx, page, errors = start()
            big = f"ZZ BIG LIMITED,INZSMPL00052,100,450,{dmy},500"
            row = lambda: page.locator("#mmPlain .prow", has_text="ZZ BIG").first.locator("summary").inner_text()
            load(page, csv("Stocks.csv", head, listed, big, small))
            want("Sell" not in row() and "Wait" in row(), f"a sale from a weight that is too high: {row()!r}")
            load(page, csv("Stocks.csv", head, listed, big))
            want("Sell some" in row(), f"the same weight with every row loaded: {row()!r}")
            ctx.close()

        def old_stocks_keep_their_day():
            # D1: old stocks, then a newer stocks file with nothing but a question, together with the funds
            ctx, page, errors = start()
            page.set_input_files("#holdingsFile", csv("holdings.csv", "type,id,name,quantity,avg_cost,buy_date", f"STOCK,ZZSPLIT,ZZ Split,10,1000,{(day - dt.timedelta(days=60)).isoformat()}"))
            page.wait_for_function("() => window.MM.state().holdings === 1", timeout=10000)
            page.fill("#holdingsAsOf", d1); page.dispatch_event("#holdingsAsOf", "change")
            sells = "() => Array.from(document.querySelectorAll('#mmPlain .prow')).filter(d => /ZZ ?Split/i.test(d.textContent)).map(d => d.querySelector('summary').textContent).join(' | ')"
            page.wait_for_function("() => /ZZ ?Split/i.test(document.getElementById('mmPlain').textContent)", timeout=10000)
            before = page.evaluate(sells)
            txt = load(page, csv("Stocks.csv", head, small), mf)
            want(page.input_value("#holdingsAsOf") == d1 and "stocks from before stay" in txt, f"D1 the day of the old stocks: {page.input_value('#holdingsAsOf')!r} {txt!r}")
            want("Sell" not in before and "Sell" not in page.evaluate(sells), f"D1 a false Sell after a split: {before!r} -> {page.evaluate(sells)!r}")
            page.click('[data-pick="ZZSMALL"]')
            page.wait_for_function("() => !document.getElementById('growwAsk')", timeout=10000)
            want(page.input_value("#holdingsAsOf") == d2 and page.evaluate("window.MM.state().holdings") == 2, "D1 after the answer the new file and its day count")
            ctx.close()

        def price_file_again():
            # D10: the price file fails once; the next file he chooses asks for it again
            fetched["nse_closes"] = 0
            ctx, page, errors = start(fail_first=True)
            txt = load(page, csv("Stocks.csv", head, listed, small))
            want("Yes, it is ZZSMALL" not in txt, "the first answer was not broken")
            txt = load(page, csv("Stocks.csv", head, listed, small))
            want("Yes, it is ZZSMALL" in txt and fetched["nse_closes"] == 2, f"D10 the price file was not asked for again: {fetched} {txt!r}")
            ctx.close()
            # ... and without a new file: with the next read of the live list, 10 minutes later
            fetched["nse_closes"] = 0
            ctx, page, errors = start(fail_first=True)
            page.set_input_files("#holdingsFile", csv("holdings.csv", "type,id,name,quantity,avg_cost,buy_date", f"STOCK,ZZSMALL,ZZ Small,500,60,{d1}"))
            page.wait_for_function("() => window.MM.state().holdings === 1", timeout=10000)
            page.wait_for_timeout(500)
            want("no price" in page.inner_text("#mmPlain .prow summary"), f"a price without a price file: {page.inner_text('#mmPlain .prow summary')!r}")
            page.evaluate("() => { const t = Date.now() + 11 * 60000; Date.now = () => t; document.dispatchEvent(new Event('visibilitychange')); }")
            page.wait_for_function("() => { const e = document.querySelector('#mmPlain .prow summary'); return e && !e.textContent.includes('no price'); }", timeout=10000)
            want(fetched["nse_closes"] == 2, f"D10 the price file was fetched {fetched['nse_closes']} times")
            ctx.close()
        for step in (one_after_the_other, only_questions, no_sale_from_a_weight_without_all_rows, old_stocks_keep_their_day, price_file_again):
            try:
                step()
            except Exception as e:                                       # noqa: BLE001 - reported below
                bad.append(f"{w} {step.__name__}: {type(e).__name__}: {str(e)[:200]}")
        srv.shutdown()
    problems += [f"audit 4 files: {b}" for b in bad]
    return [f"Groww files one after the other (audit 4: D1, D2, D4, D7, D10, D17), 2 widths: {'OK' if not bad else 'FAIL'}"]


def groww_files_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """D212: Groww's two files as they are (xlsx, SYNTHETIC), both at once: a share outside the list is asked once, with the symbol
    whose close is the one in the file; then it has a price, its stop-loss fires, the gold fund has its NAV and stays out of the
    weights; after a reload everything is there without a question; a new stocks file leaves the funds alone."""
    bad, sym = [], "ZZQREXP"
    day = dt.date.fromisoformat(TODAY)
    d1, d2 = (day - dt.timedelta(days=2)).isoformat(), (day - dt.timedelta(days=1)).isoformat()
    dmy = lambda s: "-".join(reversed(s.split("-")))
    closes = {"schema": "nse-closes-1", "asof": d2, "since": d1, "dates": [d1, d2], "stocks": {sym: {"f": 0, "p": [0, 90, 1, 80.25]}, "ZZOTHER": {"f": 0, "p": [1, 80.25]}}}
    funds = {"schema": "fund-navs-1", "asof": d2, "funds": [["900001", "Synthetic Tax Saver Fund", "D", "equity", 110, d2], ["900003", "Synthetic Gold ETF Fund of Fund", "D", "commodity", 20.1, d2]]}
    head = ["Stock name", "ISIN", "Quantity", "Buy date", "Buy price", "Buy value", "Closing date", "Closing price", "Closing value", "Unrealised P&L", "Remark"]
    stocks = xlsx_bytes([head, ["ZZ QUIET ROADS EXPRESS LIMITED", "INZSMPL00029", 10, "29-04-2024", 200, 2000, dmy(d2), 80.25, 802.5, -1197.5, ""],
                         ["ZZ QUIET ROADS EXPRESS LIMITED", "INZSMPL00029", 5, "05-06-2025", 85, 425, dmy(d2), 80.25, 401.25, -23.75, ""]])
    mf = xlsx_bytes([["HOLDINGS AS ON " + d2], ["Scheme Name", "AMC", "Category", "Sub-category", "Source", "Units", "Invested Value", "Current Value", "Returns", "XIRR"],
                     ["Synthetic Tax Saver Fund Direct Growth", "S", "Equity", "ELSS", "Groww", 10, 1000, 1100, 100, "5%"], ["Synthetic Gold ETF FoF Direct Growth", "S", "Commodities", "Gold", "Groww", 100, 2000, 2010, 10, "1%"]])
    X = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    for w, h in VIEWPORTS:
        srv, base = serve(json.dumps(base_doc).encode())
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio", w, h)
        for name, doc in (("nse_closes", closes), ("fund_navs", funds)):
            ctx.route(f"**/data/{name}.json", lambda r, *, doc=doc: r.fulfill(status=200, content_type="application/json", body=json.dumps(doc)))
        want = lambda ok, what: None if ok else bad.append(f"{w}: {what}")
        page.locator("#rememberSwitch").check()
        page.set_input_files("#brokerFile", [{"name": "Stocks.xlsx", "mimeType": X, "buffer": stocks}, {"name": "Funds.xlsx", "mimeType": X, "buffer": mf}])
        try:
            page.wait_for_selector("#growwAsk", timeout=10000)
            box = page.inner_text("#growwAsk")
            want("2 rows" in box and f"Yes, it is {sym}" in box and "ZZOTHER" not in box, f"the question: {box!r}")
            page.fill('[data-symfor="INZSMPL00029"]', "NOSUCH")
            page.click('[data-pick=""]')
            want("NOSUCH is no NSE symbol" in page.inner_text("#growwAskNote"), "a symbol that does not exist was taken")
            page.click(f'[data-pick="{sym}"]')
            page.wait_for_function("() => window.MM.state().holdings === 4", timeout=10000)
        except Exception as e:                                           # noqa: BLE001 - reported below
            bad.append(f"{w}: {type(e).__name__}: {str(e)[:160]} | {page.inner_text('#brokerImport')!r}")
        want(page.locator("#growwAsk").count() == 0 and page.input_value("#holdingsAsOf") == d2, f"question or file date after the answer: {page.input_value('#holdingsAsOf')!r}")
        rows = page.evaluate("Array.from(document.querySelectorAll('#mmPlain .prow')).map(d => d.querySelector('summary').textContent)")
        want(any("QUIET ROADS" in r and "Sell" in r and "1,204" in r for r in rows), f"the share outside the list: {rows}")
        want(any("Gold ETF" in r and "2,010" in r for r in rows) and any("Tax Saver" in r and "1,100" in r for r in rows), f"the funds have no NAV: {rows}")
        show(page, "planner")                                                # last audit 1 (LA12-7): a fund outside the list has the same NAV on both pages
        plan = page.evaluate("document.querySelector('#mfReviewOut').textContent")
        want("No NAV for scheme" not in plan and "900001" in plan and "Not on the engine's fund list" in plan, f"the Planner has no NAV for his funds: {plan[:300]!r}")
        show(page, "portfolio")
        page.reload()
        try:
            page.wait_for_function("() => window.MM.state().holdings === 4", timeout=10000)
            page.wait_for_function("() => document.getElementById('mmPlain').textContent.includes('1,204')", timeout=10000)
        except Exception as e:                                           # noqa: BLE001
            bad.append(f"{w}: after a reload: {type(e).__name__}: {page.inner_text('#mmPlain')[:300]!r}")
        # last audit 1 (LA06-5): the share gets a new symbol; the file remembered on his device still says the old one
        closes["stocks"]["ZZQREXG"], closes["renamed"] = closes["stocks"].pop(sym), {sym: "ZZQREXG"}
        page.reload()
        try:
            page.wait_for_function("() => window.MM.state().holdings === 4 && document.getElementById('mmPlain').textContent.includes('1,204')", timeout=10000)
        except Exception as e:                                           # noqa: BLE001
            bad.append(f"{w}: after a change of symbol: {type(e).__name__}: {page.inner_text('#mmPlain')[:300]!r}")
        page.evaluate(OPEN_FOLDS_JS)
        page.set_input_files("#holdingsFile", {"name": "Stocks.xlsx", "mimeType": X, "buffer": stocks})      # the other picker takes it too, and asks nothing again
        try:
            page.wait_for_selector("#growwOk", timeout=10000)
        except Exception:                                                # noqa: BLE001
            pass
        txt = page.inner_text("#brokerImport")
        want("funds from before stay" in txt and "not loaded yet" not in txt and page.evaluate("window.MM.state().holdings") == 4, f"a second stocks file: {txt!r}")
        page.set_input_files("#brokerFile", [{"name": "a.xlsx", "mimeType": X, "buffer": stocks}, {"name": "b.xlsx", "mimeType": X, "buffer": stocks}])
        page.wait_for_timeout(500)
        want("count twice" in page.inner_text("#brokerImport") and page.evaluate("window.MM.state().holdings") == 4, "two stocks files at once were taken")
        page.set_input_files("#brokerFile", {"name": "x.xlsx", "mimeType": X, "buffer": b"PK\x03\x04 not a real zip at all, only its first letters"})
        page.wait_for_timeout(500)
        want("x.xlsx: " in page.inner_text("#brokerImport") and page.evaluate("window.MM.state().holdings") == 4, f"a damaged file: {page.inner_text('#brokerImport')!r}")
        sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        want(sw <= cw and not errors, f"sideways scroll {sw}/{cw} or console errors {errors[:2]}")
        closes["stocks"][sym] = closes["stocks"].pop("ZZQREXG")
        closes.pop("renamed")
        ctx.close(); srv.shutdown()
    problems += [f"Groww files: {b}" for b in bad]
    return [f"Groww's own xlsx files, both at once (D212): one question, price, stop-loss, NAV, reload, new symbol, second file, 2 widths: {'OK' if not bad else 'FAIL'}"]


def audit1_step4_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 1, step 4 (Parts 10 and 11), as Jay sees it, SYNTHETIC holdings. P11-2: a share outside the list that the papers name under a
    red flag; P11-3: a Buy he owns whose row cannot be read; P11-4: a symbol that is another company or has another price; P11-5: his notes
    after a part sale; P11-7: a second sheet and a damaged row; P10-2: no algo quantity; P10-3: an amount with commas; P10-4: a price older
    than the list; P10-5: the tax delay from the day of the sale."""
    bad, day = [], base_doc["data_asof"]
    at = lambda n: (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()      # noqa: E731
    dmy = lambda x: "-".join(reversed(x.split("-")))      # noqa: E731
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None)
    if not d["todays_list"]["buy"]:
        return ["audit 1, step 4: SKIPPED (no Buy row in the served file)"]
    buy, own = d["todays_list"]["buy"][0], [w for w in d["watchlist"] if ((w.get("components") or {}).get("price") or {}).get("close") and w["symbol"] != d["todays_list"]["buy"][0]["symbol"]][:3]
    for w in own:
        w.update(flags=[], reasons=[], missing=[], rank=5, decision="BUY", asof=day, corporate_actions={"checked_from": "2021-01-01", "checked_to": day, "events": []},
                 triage_inputs={"rank": 5, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    calm, old, late = own
    px = lambda w: w["components"]["price"]["close"]      # noqa: E731
    old.update(asof=at(-40), rank=None, decision="INSUFFICIENT_DATA", reasons=["STALE_PRICES"], missing=["price_history_current"])
    late.update(rank=45, decision="AVOID")
    d["paused"], d["red_flags"], d["synthetic"], d["generated_at_ist"] = False, [], False, f"{day}T20:00:00+05:30"
    d["algo"] = dict(d.get("algo") or {}, open_signals=[], closed_signals=[], exit_not_checked=[])
    d["pipeline_status"]["sources"]["engine_mode"] = dict(d["pipeline_status"]["sources"].get("engine_mode") or {}, weekly_check=True)
    d["actions_valid_from"] = dict(d["actions_valid_from"], session_date=at(3), reason="PRE_OPEN")
    d["switch_on"], d["peak_staircase"] = {"status": "NOT_MET", "tests": []}, None
    d["red_flags_unresolved"] = [{"company_text": "Zz Papers International", "type": "sebi_or_regulator_order", "would_be_level": "CONFIRMED", "refs": ["ET p.1"], "summary": "Synthetic."}]
    d["red_flags_unresolved_total"] = 1
    closes = {"schema": "nse-closes-1", "asof": day, "since": at(-1), "dates": [at(-1), day], "stocks": {"ZZPAPER": {"f": 0, "p": [0, 5, 1, 4.12]}, "ZZQUIET": {"f": 0, "p": [0, 91, 1, 90]}, **{w["symbol"]: {"f": 0, "p": [1, px(w)]} for w in own}}}
    isin = {"schema": "isin-map-1", "map": {"INE100A01011": calm["symbol"], "INE200A01012": buy["symbol"]}}
    head = ["Stock name", "ISIN", "Quantity", "Buy price", "Buy date", "Closing date", "Closing price"]
    row = lambda name, isin_, q, p, c, when=at(-30): [name, isin_, q, p, dmy(when), dmy(day), c]      # noqa: E731
    calm_row, paper = row("ZZ CALM LIMITED", "INE100A01011", 100, px(calm), px(calm)), row("ZZ PAPERS INTERNATIONAL LTD", "INE669R01018", 100, 4.05, 4.12)
    csv = lambda *rows: {"name": "Stocks.csv", "mimeType": "text/csv", "buffer": "\n".join(",".join(str(c) for c in r) for r in rows).encode()}      # noqa: E731
    mine = lambda *rows: {"name": "h.csv", "mimeType": "text/csv", "buffer": ("type,id,name,quantity,avg_cost,buy_date,algo_strategy,account\n" + "\n".join(rows) + "\n").encode()}      # noqa: E731
    for w_, h_ in VIEWPORTS:
        srv, base = serve(json.dumps(d).encode())
        want = lambda ok, what: None if ok else bad.append(f"{w_}: {what}")      # noqa: E731

        def start(hash_="portfolio"):
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}#/{hash_}", w_, h_)
            for name, doc in (("nse_closes", closes), ("fund_navs", {"schema": "fund-navs-1", "asof": day, "funds": [["900001", "Synthetic Fund", "D", "equity", 10, day]]}), ("isin_map", isin)):
                ctx.route(f"**/data/{name}.json", lambda r, *, doc=doc: r.fulfill(status=200, content_type="application/json", body=json.dumps(doc)))
            return ctx, page, errors

        def load(page, file, sel="#brokerFile"):
            page.evaluate("document.getElementById('loadStatus').textContent = ''; document.getElementById('brokerImport').textContent = ''")
            page.set_input_files(sel, file)
            page.wait_for_function("() => document.getElementById('brokerImport').textContent + document.getElementById('loadStatus').textContent !== '' && !document.getElementById('filesReading')", timeout=10000)
            return page.inner_text("#brokerImport")

        def go(page, hash_):
            page.evaluate("h => { location.hash = h; }", f"#/{hash_}")
            page.wait_for_function("p => document.querySelector('#page-' + p).classList.contains('active')", arg=hash_.split("/")[0])

        def done(ctx, page, errors, where):
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            want(sw <= cw and not errors, f"{where}: sideways scroll {sw}/{cw} or console errors {errors[:2]}")
            ctx.close()

        def a_company_the_papers_name():
            ctx, page, errors = start()
            load(page, csv(head, calm_row, paper))
            page.fill('[data-symfor="INE669R01018"]', calm["symbol"]); page.click('[data-pick=""]')
            want("is another company" in page.inner_text("#growwAskNote") and page.evaluate("window.MM.state().holdings") == 1, f"P11-4 the symbol of another company: {page.inner_text('#growwAskNote')!r}")
            page.fill('[data-symfor="INE669R01018"]', "ZZQUIET"); page.click('[data-pick=""]')
            note = page.inner_text("#growwAskNote")
            want("Rs 4.12" in note.replace("\u20b9", "Rs ") and "90" in note and page.evaluate("window.MM.state().holdings") == 1, f"P11-4 another price: {note!r}")
            page.fill('[data-symfor="INE669R01018"]', "ZZPAPER"); page.click('[data-pick=""]')
            page.wait_for_function("() => window.MM.state().holdings === 2", timeout=10000)
            go(page, "today")
            mine_ = page.locator("#tdKeep .prow", has_text="ZZ PAPERS").first.locator("summary").inner_text()
            want("Wait" in mine_ and "Possible bad news" in mine_ and "ZZ PAPERS" in page.inner_text("#tdFlagged"), f"P11-2 Today: {mine_!r}")
            go(page, "stock/ZZPAPER")
            want("Possible bad news" in page.inner_text("#stNews"), f"P11-2 Check a stock: {page.inner_text('#stNews')!r}")
            go(page, "stock/ZZQUIET")
            want("Not checked for bad news" in page.inner_text("#stNews") and page.inner_text("#stNotOwned") == "You do not own it.", f"P11-2 a stock outside the list: {page.inner_text('#stockPlain')!r}")
            done(ctx, page, errors, "P11-2")

        def a_buy_he_owns():
            ctx, page, errors = start()
            load(page, csv(head, calm_row, ["ZZ OTHER NAME LTD", "INE200A01012", 5, 10, "12-03-25", dmy(day), 10]))
            go(page, "today")
            name = buy.get("name") or buy["symbol"]
            want(name not in (page.inner_text("#tdBuy") if page.locator("#tdBuy").count() else ""), f"P11-3 {name} still stands under the new stocks to buy")
            want(name in page.inner_text("#tdUnreadBuy"), "P11-3 the Buy he owns is not named beside the row")
            go(page, f"stock/{buy['symbol']}")
            want("You own it, but its row" in page.inner_text("#stNotOwned"), f"P11-3 Check a stock: {page.inner_text('#stockPlain')!r}")
            go(page, "stock/ZZQUIET")
            want("1 row of your file is not loaded" in page.inner_text("#stNotOwned"), f"P11-3 another stock: {page.inner_text('#stNotOwned')!r}")
            done(ctx, page, errors, "P11-3")

        def notes_and_lost_rows():
            ctx, page, errors = start()
            load(page, mine(f"STOCK,{calm['symbol']},Calm,100,{px(calm)},{at(-30)},donchian_55,Demat-1"), "#holdingsFile")
            txt = load(page, csv(head, [*calm_row[:2], 60, *calm_row[3:]]))
            held = lambda: page.evaluate("window.MM.computePortfolio().items.map(i => [i.h.id, i.h.quantity, i.h.algo_strategy, i.h.account])")      # noqa: E731
            want(held() == [[calm["symbol"], 60, "donchian_55", "Demat-1"]] and "60 of 100 shares" in txt, f"P11-5 after a part sale: {held()} {txt!r}")
            txt = load(page, csv(head, row("ZZ CALM LIMITED", "INE100A01011", 60, px(calm), px(calm), at(-20))))
            want("not taken over" in txt and "donchian_55" in txt, f"P11-5 notes that go: {txt!r}")
            two = xlsx_bytes([head, calm_row, calm_row], [head, calm_row, row("ZZ LOST LIMITED", "INE200A01012", 5, 10, 10)])
            txt = load(page, {"name": "two.xlsx", "mimeType": "application/octet-stream", "buffer": two})
            want("ZZ LOST LIMITED" in txt and "Sheet2" in txt and "ZZ CALM" not in txt.split("could not be read")[-1], f"P11-7 a second sheet: {txt!r}")
            txt = load(page, csv(head, calm_row, ["ZZ Torn Ltd.", "", "1O0", 700, "", "", 700]))
            want("ZZ Torn" in txt, f"P11-7 a damaged row: {txt!r}")
            done(ctx, page, errors, "P11-5")

        def the_rules():
            ctx, page, errors = start()
            # the sale is on the next session (3 days on); long-term from 30 days after it = 33 days from today
            bought = next(x for x in (at(-n) for n in range(320, 345)) if page.evaluate("([b, t]) => WealthCore.taxTerm(b, t, 12).days_to_long_term", [x, at(3)]) == 30)
            load(page, mine(f"STOCK,{old['symbol']},Old,10,{px(old) * 1.4:.2f},{at(-100)},,", f"STOCK,{late['symbol']},Late,10,{px(late)},{bought},,", f"STOCK,{calm['symbol']},Calm,10,{px(calm)},{at(-100)},,"), "#holdingsFile")
            v = dict(page.evaluate("window.MM.computePortfolio().items.map(i => [i.h.id, i.alerts.map(a => a.code)])"))
            want("PRICE_MISSING" in v[old["symbol"]] and not any(c.startswith("STOP") for c in v[old["symbol"]]), f"P10-4 a price of 40 days ago: {v[old['symbol']]}")
            want("RANK_EXIT_DELAYED_FOR_LTCG" in v[late["symbol"]] and "RANK_EXIT" not in v[late["symbol"]], f"P10-5 the sale waits: {v[late['symbol']]}")
            prof = json.loads((SITE / "data" / "sample_profile_SYNTHETIC.json").read_text(encoding="utf-8"))
            prof["allocation"]["short_term_need"]["amount"] = "2,00,000"
            page.set_input_files("#profileFile", {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps(prof).encode()})
            page.wait_for_function("() => window.MM.state().profile_origin === 'USER'")
            go(page, "planner")
            plan = page.inner_text("#planOut")
            want("short_term_need.amount" in plan and "The plan stops at this step" in plan and "index fund core" not in plan, f"P10-3 the plan: {plan!r}")
            go(page, "algo")
            page.select_option("#algoFilter", "all")
            cells = page.evaluate("Array.from(document.querySelectorAll('#algoSignals td[data-term=algo_quantity]')).map(e => e.innerText.trim())")
            want(cells and not any(any(ch.isdigit() for ch in c) for c in cells) and "0% real money until switch-on" in page.inner_text("#algoCapitalNote") and not page.inner_text("#algoExposure"), f"P10-2 a share quantity in the Algo Lab: {cells[:5]}")
            done(ctx, page, errors, "P10")
        for step in (a_company_the_papers_name, a_buy_he_owns, notes_and_lost_rows, the_rules):
            try:
                step()
            except Exception as e:                                       # noqa: BLE001 - reported below
                bad.append(f"{w_} {step.__name__}: {type(e).__name__}: {str(e)[:300]}")
        srv.shutdown()
    problems += [f"audit 1, step 4: {b}" for b in bad]
    return [f"audit 1, step 4 (P10-2 to P10-5, P11-2 to P11-5, P11-7), 2 widths: {'OK' if not bad else 'FAIL'}"]


def last_audit1_block3_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Last Audit 1, Block 3, as Jay sees it, SYNTHETIC holdings. LA10-3: a stock checked only in part; LA11-3: the list or the list of ISINs
    does not load; LA11-4: a share that needs its symbol, also after a reload; LA11-11: after 15:30; LA10-7: a demerger of long ago; LA10-6: a
    jump of a share outside the list."""
    bad, day = [], base_doc["actions_valid_from"]["session_date"]
    asof = base_doc["data_asof"]
    at = lambda n: (dt.date.fromisoformat(asof) + dt.timedelta(days=n)).isoformat()      # noqa: E731
    dmy = lambda x: "-".join(reversed(x.split("-")))      # noqa: E731
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None)
    d["paused"], d["red_flags"], d["synthetic"], d["generated_at_ist"], d["red_flags_unresolved"] = False, [], False, f"{day}T08:40:00+05:30", []
    d["algo"] = dict(d.get("algo") or {}, open_signals=[], closed_signals=[], exit_not_checked=[])
    d["peak_staircase"] = None
    d["weekly_ranks"] = None
    d["pipeline_status"]["sources"]["engine_mode"] = dict(d["pipeline_status"]["sources"].get("engine_mode") or {}, weekly_check=False)
    buys = {r["symbol"] for r in d["todays_list"]["buy"]}
    own = [w for w in d["watchlist"] if ((w.get("components") or {}).get("price") or {}).get("close") and w["symbol"] not in buys][:2]
    for w in own:
        w.update(flags=[], reasons=[], missing=[], rank=5, decision="HOLD", asof=asof, corporate_actions={"checked_from": "2021-01-01", "checked_to": asof, "events": []},
                 triage_inputs={"rank": 5, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    calm, split = own
    split["flags"] = [f"DEMERGER_UNADJUSTED_OLD {at(-700)}"]
    px = lambda w: w["components"]["price"]["close"]      # noqa: E731
    closes = {"schema": "nse-closes-1", "asof": asof, "since": at(-40), "dates": [at(-40), at(-20), asof], "stocks": {"ZZJUMP": {"f": 1, "p": [1, 250, 2, 240], "e": [[at(-20), None]]}, "ZZCALM": {"f": 0, "p": [2, 90]}}}
    isin = {"schema": "isin-map-1", "map": {"INE100A01011": calm["symbol"], "INE200A01012": split["symbol"]}}
    head = ["Stock name", "ISIN", "Quantity", "Buy price", "Buy date", "Closing date", "Closing price"]
    row = lambda name, isin_, p, c, when: [name, isin_, 10, p, dmy(when), dmy(asof), c]      # noqa: E731
    calm_row, split_row = row("ZZ CALM LIMITED", "INE100A01011", px(calm), px(calm), at(-300)), row("ZZ SPLIT LIMITED", "INE200A01012", round(px(split) * 1.3, 2), px(split), at(-900))
    jump_row = row("ZZ JUMP LTD", "INE669R01018", 1100, 240, at(-30))
    csv = lambda *rows: {"name": "Stocks.csv", "mimeType": "text/csv", "buffer": "\n".join(",".join(str(c) for c in r) for r in [head, *rows]).encode()}      # noqa: E731
    gone = "off"
    for w_, h_ in VIEWPORTS:
        srv, base = serve(json.dumps(d).encode())

        def visit(*rows, without=(), time="10:00", steps=None):
            """Today with this file of his -> (first sentence, text of the part on his stocks, text of the heading above the new stocks)."""
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}&time={time}#/portfolio", w_, h_)
            for name, doc in (("nse_closes", closes), ("isin_map", isin), ("fund_navs", {"schema": "fund-navs-1", "asof": asof, "funds": [["900001", "Synthetic Fund", "D", "equity", 10, asof]]}), ("latest_part2", gone), ("price_history", gone)):
                ctx.route(f"**/data/{name}.json", (lambda r: r.fulfill(status=404, body="")) if doc is gone or name in without else (lambda r, *, doc=doc: r.fulfill(json=doc)))
            if "latest" in without:
                ctx.route("**/data/latest.json", lambda r: r.fulfill(status=404, body=""))
                page.reload(); page.wait_for_selector("body[data-ready='1']", timeout=15000); page.evaluate(OPEN_FOLDS_JS)
            page.fill("#moneyInput", "5,00,000"); page.click("#moneyUse")
            if steps == "remember":
                page.check("#rememberSwitch")
            page.set_input_files("#brokerFile", csv(*rows))
            page.wait_for_function("() => document.getElementById('brokerImport').textContent !== '' && !document.getElementById('filesReading')", timeout=10000)
            money = [page.inner_text("#moneyNote")]
            if steps == "remember":
                page.reload(); page.wait_for_selector("body[data-ready='1']", timeout=15000); page.evaluate(OPEN_FOLDS_JS)
                money.append(page.inner_text("#moneyNote"))
            show(page, "today")
            out = {"first": page.inner_text("#h-today"), "own": page.evaluate("document.getElementById('tdAct').innerText.replace(/\\s+/g, ' ')"), "money": money, "deep": page.evaluate("document.getElementById('tdAct').textContent.replace(/\\s+/g, ' ')"),
                   "head": page.evaluate("Array.from(document.querySelectorAll('#tdRest h2')).map(x => x.innerText).join()")}
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            real = [e for e in errors if "404" not in e]
            if sw > cw or real:
                bad.append(f"{w_}: sideways scroll {sw}/{cw} or console errors {real[:2]}")
            ctx.close()
            return out

        def want(ok, what, got):
            if not ok:
                bad.append(f"{w_}: {what}: {json.dumps(got)[:500]}")

        v = visit(calm_row)
        want("None of your stocks needs you, but 1 was checked only in part." in v["first"] and "Checked only in part" in v["own"], "LA10-3 the highest price is not known", v)
        v = visit(calm_row, split_row, without=("latest",))
        want("None of your 2 stocks could be checked." in v["first"] and "On the prices of" not in v["first"], "LA11-3 the list does not load", v)
        v = visit(calm_row, split_row, without=("isin_map",))
        want("not one of its rows is loaded" in v["first"] and "2 holdings of your file are not loaded: ZZ CALM LIMITED, ZZ SPLIT LIMITED" in v["own"] and "Reload the page" in v["deep"] and "Correct this" not in v["deep"] and "are not loaded yet" in v["money"][0], "LA11-3 the list of ISINs does not load", v)
        v = visit(calm_row, jump_row)
        want("1 share still needs its NSE symbol: ZZ JUMP LTD" in v["own"] and "could not be read" not in v["own"] and "Type the NSE symbol under your files" in v["deep"] and "Correct this" not in v["deep"] and "ZZ JUMP LTD still needs its NSE symbol" in v["money"][0], "LA11-4 a share outside the list", v)
        v = visit(calm_row, jump_row, steps="remember")
        want(len(v["money"]) == 2 and "Choose the same file again" in v["money"][1] and "Choose the same file again" in v["deep"] and "could not be read" not in v["own"], "LA11-4 after a reload", v)
        v = visit(calm_row, split_row)
        want("1 stock I could not check: ZZ SPLIT LIMITED" in v["own"] and "ZZ SPLIT LIMITED: The company was split up" in v["deep"] and "Sell" not in v["own"].replace("No sell rule", ""), "LA10-7 a lot from before an old demerger", v)
        if d["todays_list"]["buy"]:
            a, b = visit(calm_row, time="15:29"), visit(calm_row, time="15:30")
            want("to buy" in a["first"] and a["head"] == "New stocks to buy", "LA11-11 before the close", a)
            want(b["first"].startswith("The market has closed") and "stocks to buy" not in b["first"] and b["head"] == "On the Buy list until the market closed", "LA11-11 after the close", b)
            ctx = browser.new_context(viewport={"width": w_, "height": h_}, timezone_id="Asia/Kolkata")          # a tab left open over the close
            page = ctx.new_page()
            page.clock.install(time=dt.datetime.fromisoformat(f"{day}T15:28:30+05:30"))
            page.goto(f"{base}/index.html#/today")
            page.wait_for_selector("body[data-ready='1']", timeout=15000)
            first = [page.inner_text("#h-today")]
            for _ in range(6):
                page.clock.run_for(30000)
                page.wait_for_timeout(60)
            first.append(page.inner_text("#h-today"))
            want("to buy" in first[0] and first[1].startswith("The market has closed"), "LA11-11 a tab left open over the close", first)
            ctx.close()
        srv.shutdown()
    problems += [f"last audit 1, Block 3: {b}" for b in bad]
    return [f"last audit 1, Block 3 (LA10-3, LA10-7, LA11-3, LA11-4, LA11-11): first sentence, symbol asked, old demerger, after the close, 2 widths: {'OK' if not bad else 'FAIL'}"]


def audit1_step7_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 1, step 7 (P12-2, D250), as Jay sees it, SYNTHETIC holdings: on a list in the middle of the week the rank sell of the last weekly
    check still says Sell, with the date of the check, also when the rank is good again; a lot bought after it, and a rank that got weak
    since, do not."""
    bad, day = [], base_doc["data_asof"]
    at = lambda n: (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()      # noqa: E731
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None)
    own = [w for w in d["watchlist"] if isinstance((w.get("components") or {}).get("price", {}).get("close"), (int, float))][:4]
    for w in own:
        w.update(flags=[], reasons=[], missing=[], rank=5, decision="HOLD", asof=day, corporate_actions={"checked_from": "2021-01-01", "checked_to": day, "events": []},
                 triage_inputs={"rank": 5, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    kept, better, later, weak = own
    kept.update(rank=60, decision="AVOID"), weak.update(rank=70, decision="AVOID")
    px = lambda w: w["components"]["price"]["close"]      # noqa: E731
    d["paused"], d["red_flags"], d["synthetic"], d["generated_at_ist"] = False, [], False, f"{day}T20:00:00+05:30"
    d["algo"] = dict(d.get("algo") or {}, open_signals=[], closed_signals=[], signals=[], exit_not_checked=[])
    d["pipeline_status"]["sources"]["engine_mode"] = dict(d["pipeline_status"]["sources"].get("engine_mode") or {}, weekly_check=False)
    d["switch_on"], d["peak_staircase"], d["stock_news"] = {"status": "NOT_MET", "tests": []}, None, None
    d["weekly_ranks"] = {"date": at(-4), "sale_day": at(-1), "ranks": {kept["symbol"]: 57, better["symbol"]: 60, later["symbol"]: 61, weak["symbol"]: 8}, "no_rank": []}
    said = dt.date.fromisoformat(at(-4)).strftime("%-d %b %Y")
    rows = "".join(f"STOCK,{w['symbol']},Own {i},10,{px(w)},{at(-2) if w is later else at(-500)}\n" for i, w in enumerate(own))
    for w_, h_ in VIEWPORTS:
        srv, base = serve(json.dumps(d).encode())
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}#/portfolio", w_, h_)
        want = lambda ok, what: None if ok else bad.append(f"{w_}: {what}")      # noqa: E731
        try:
            page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": ("type,id,name,quantity,avg_cost,buy_date\n" + rows + "MF,120716,Fund,999999,900,2024-01-01\n").encode()})
            page.wait_for_function("() => window.MM.state().holdings === 5", timeout=10000)
            v = dict(page.evaluate("window.MM.computePortfolio().items.map(i => [i.h.id, i.alerts.map(a => a.code).filter(c => /^RANK/.test(c)).join()])"))
            want([v[x["symbol"]] for x in own] == ["RANK_EXIT", "RANK_EXIT", "", "RANK_EXIT_PENDING"], f"the alerts: {v}")
            hint = page.locator("#sellAlerts .hint").first.text_content()
            want(said in hint and "stay until the next one" in hint, f"My money: {hint!r}")
            page.evaluate("location.hash = '#/today'")
            page.wait_for_function("document.querySelector('#page-today').classList.contains('active')")
            text = lambda i: page.locator("#page-today .prow", has_text=f"Own {i}").first.locator("summary").first.inner_text()      # noqa: E731
            first, second, third, fourth = (text(i) for i in range(4))
            want("Sell" in first and f"Number 57 in the list at the weekly check of {said}. Your limit is number 40." in first, f"Today, still weak: {first!r}")
            want("Sell" in second and f"Number 60 in the list at the weekly check of {said}." in second and "Today it is number 5;" in second, f"Today, good again: {second!r}")
            want("Sell" not in third and "Sell" not in fourth and "It counts only at the weekly check" in fourth, f"Today, bought later / weak since: {third!r} {fourth!r}")
            # last audit 1 (LA12-1): the same file without buying dates: good again today = the question, still weak = Sell
            page.evaluate("location.hash = '#/portfolio'")
            page.set_input_files("#holdingsFile", {"name": "n.csv", "mimeType": "text/csv", "buffer": ("type,id,name,quantity,avg_cost,buy_date\n" + "".join(f"STOCK,{w['symbol']},Own {i},10,{px(w)},\n" for i, w in enumerate(own)) + "MF,120716,Fund,999999,900,2024-01-01\n").encode()})
            page.wait_for_function("() => window.MM.computePortfolio().items.filter(i => i.h.type === 'STOCK' && !i.h.buy_date).length === 4", timeout=10000)
            page.evaluate("location.hash = '#/today'")
            page.wait_for_function("document.querySelector('#page-today').classList.contains('active')")
            page.wait_for_timeout(200)
            first, second = text(0), text(1)
            want("Number 57 in the list at the weekly check" in first and "When did you buy it?" not in first, f"no date, still weak: {first!r}")
            want("Wait" in second and "Sell" not in second and f"at the weekly check of {said}, number 5 today. When did you buy it?" in second, f"no date, good again: {second!r}")
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            want(sw <= cw and not errors, f"sideways scroll {sw}/{cw} or console errors {errors[:2]}")
        except Exception as e:                                       # noqa: BLE001 - reported below
            bad.append(f"{w_}: {type(e).__name__}: {str(e)[:300]}")
        ctx.close()
        srv.shutdown()
    problems += [f"audit 1, step 7: {b}" for b in bad]
    return [f"audit 1, step 7 (P12-2: the rank sell of the weekly check stays, with its date), 2 widths: {'OK' if not bad else 'FAIL'}"]


def audit1_step10_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 1, step 10, SYNTHETIC holdings. P11-6: a small file that never answers holds up neither the first page, nor an open tab, nor his
    own file, and a slow file that keeps coming is waited for; P11-8: two choices of files come in in their order; P11-10: Enter in the
    search; P11-11: "Clear both" with nothing but a question open; P10-10: two lots after a demerger."""
    bad, day = [], base_doc["data_asof"]
    at = lambda n: (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()      # noqa: E731
    dmy = lambda x: "-".join(reversed(x.split("-")))      # noqa: E731
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None)
    own = [w for w in d["watchlist"] if ((w.get("components") or {}).get("price") or {}).get("close")][:3]
    for w in own:
        w.update(flags=[], reasons=[], missing=[], rank=5, decision="BUY", asof=day, corporate_actions={"checked_from": "2021-01-01", "checked_to": day, "events": []},
                 triage_inputs={"rank": 5, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    one, two, split = own
    split["flags"] = [f"DEMERGER_UNADJUSTED_REVIEW {at(-200)}"]
    px = lambda w: w["components"]["price"]["close"]      # noqa: E731
    d["paused"], d["red_flags"], d["synthetic"], d["generated_at_ist"] = False, [], False, f"{day}T20:00:00+05:30"
    d["peak_staircase"], d["red_flags_unresolved"], d["red_flags_unresolved_total"] = None, [], 0
    d["sell_rules"] = dict(d["sell_rules"], min_order_value_inr=1000)
    d["pipeline_status"]["sources"]["engine_mode"] = dict(d["pipeline_status"]["sources"].get("engine_mode") or {}, weekly_check=False)
    body = json.dumps(d).encode()
    small = {"nse_closes": {"schema": "nse-closes-1", "asof": day, "since": at(-1), "dates": [at(-1), day], "stocks": {"ZZPAPER": {"f": 0, "p": [0, 5, 1, 4.12]}, **{w["symbol"]: {"f": 0, "p": [1, px(w)]} for w in own}}},
             "fund_navs": {"schema": "fund-navs-1", "asof": day, "funds": [["900001", "Synthetic Fund", "D", "equity", 10, day]]}, "isin_map": {"schema": "isin-map-1", "map": {"INE100A01011": one["symbol"]}}}
    csv = lambda *rows: {"name": "Stocks.csv", "mimeType": "text/csv", "buffer": "\n".join(["Stock name,ISIN,Quantity,Buy price,Buy date,Closing date,Closing price", *rows]).encode()}      # noqa: E731
    mine = lambda *rows: {"name": "h.csv", "mimeType": "text/csv", "buffer": ("type,id,name,quantity,avg_cost,buy_date\n" + "\n".join(rows) + "\n").encode()}      # noqa: E731
    alpha = f"ZZ ALPHA LIMITED,INE100A01011,10,{px(one)},{dmy(at(-30))},{dmy(day)},{px(one)}"
    funds = {"name": "Funds.csv", "mimeType": "text/csv", "buffer": b"Scheme Name,Category,Sub-category,Units,Invested Value,Current Value\nSynthetic Fund Direct Growth,Equity,Index,10,90,100\n"}
    want = lambda ok, what: None if ok else bad.append(what)      # noqa: E731
    srv, base = serve(body)

    def tab(hang=()):
        """A page with a clock of its own. hang = files that never answer."""
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page, held, errors = ctx.new_page(), {}, []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for name, doc in small.items():
            ctx.route(f"**/data/{name}.json", lambda r, *, name=name, doc=doc: held.setdefault(name, []).append(r) if name in hang else r.fulfill(status=200, content_type="application/json", body=json.dumps(doc)))
        for name in hang:
            if name not in small:
                ctx.route(f"**/data/{name}.json", lambda r, *, name=name: held.setdefault(name, []).append(r))
        page.clock.install(time=dt.datetime.fromisoformat(f"{day}T20:30:00+05:30"))
        return ctx, page, held, errors

    def close(ctx, held):
        for route in [r for rs in held.values() for r in rs]:
            try:
                route.abort()
            except Exception:                                        # noqa: BLE001 - the page has already given it up
                pass
        ctx.close()

    def run(page, seconds):
        for _ in range(int(seconds)):
            page.clock.run_for(1000)
            page.wait_for_timeout(15)

    ready = lambda page: page.evaluate("document.body.getAttribute('data-ready')") == "1"      # noqa: E731
    text = lambda page, sel: page.evaluate("s => { const e = document.querySelector(s); return e ? e.textContent.replace(/\\s+/g, ' ').trim() : ''; }", sel)      # noqa: E731
    held_ids = lambda page: page.evaluate("window.MM.computePortfolio().items.map(i => i.h.id)")      # noqa: E731

    def first_load():
        for name in ("latest_part2", "glossary"):
            ctx, page, held, errors = tab(hang=(name,))
            page.goto(f"{base}/index.html#/today")
            run(page, 25)
            want(ready(page) and "Loading" not in text(page, "#banners") and not errors, f"P11-6 {name}.json never answers: page ready {ready(page)}, {text(page, '#banners')[:60]!r}, errors {errors[:1]}")
            close(ctx, held)

    def a_slow_file_is_waited_for():
        go_on = threading.Event()

        class Slow(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                for k in range(4):
                    self.wfile.write(body[k * len(body) // 4:(k + 1) * len(body) // 4])
                    self.wfile.flush()
                    go_on.wait(10)
                    go_on.clear()
        slow = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        threading.Thread(target=slow.serve_forever, daemon=True).start()
        # the page asks the slow server in place of its own for this one file (the content rules of the site stay out of the test)
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, bypass_csp=True)
        page = ctx.new_page()
        page.add_init_script("const f = window.fetch; window.fetch = (u, o) => String(u).endsWith('latest.json') && !String(u).includes('sample') ? f('http://127.0.0.1:%d/x', {signal: o.signal}) : f(u, o);" % slow.server_address[1])
        page.clock.install(time=dt.datetime.fromisoformat(f"{day}T20:30:00+05:30"))
        page.goto(f"{base}/index.html#/today")
        for _ in range(4):                                   # 15 seconds without a byte, four times: 60 seconds in all, never 20 in a row
            run(page, 15)
            go_on.set()
            page.wait_for_timeout(150)
        run(page, 3)
        want(ready(page) and page.evaluate("window.MM.state().real"), f"P11-6 a slow latest.json that keeps coming was cut off: {text(page, '#banners')[:120]!r}")
        ctx.close()
        slow.shutdown()

    def his_own_file():
        ctx, page, held, errors = tab(hang=("nse_closes",))
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        page.set_input_files("#brokerFile", csv(alpha))
        run(page, 5)
        want("Reading your file" in text(page, "#brokerImport"), f"P11-6 no word while his file waits: {text(page, '#brokerImport')!r}")
        run(page, 20)
        want(held_ids(page) == [one["symbol"]] and "Reading" not in text(page, "#brokerImport"), f"P11-6 his file after 25 seconds: {held_ids(page)}, {text(page, '#brokerImport')[:80]!r}")
        close(ctx, held)

    def one_after_the_other():
        # Groww's stocks wait for the network, then he chooses his newer holdings.csv: the newer one stays
        ctx, page, held, errors = tab(hang=("nse_closes",))
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        page.set_input_files("#brokerFile", csv(alpha))
        run(page, 2)
        page.set_input_files("#holdingsFile", mine(f"STOCK,{two['symbol']},Two,5,{px(two)},{at(-30)}"))
        run(page, 2)
        first = held_ids(page)
        run(page, 25)
        want(first == [two["symbol"]] and held_ids(page) == first and "Reading" not in text(page, "#brokerImport"), f"P11-8 the file he chose last: {first}, later {held_ids(page)}")
        close(ctx, held)
        # stocks, then funds, both while the network is slow: both come in
        ctx, page, held, errors = tab(hang=("nse_closes",))
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        page.set_input_files("#brokerFile", csv(alpha))
        run(page, 2)
        page.set_input_files("#brokerFile", funds)
        run(page, 25)
        want(sorted(held_ids(page)) == sorted([one["symbol"], "900001"]) and "Reading" not in text(page, "#brokerImport"), f"P11-8 stocks, then funds: {held_ids(page)}")
        close(ctx, held)
        # "Forget" while a file is on its way: it does not come back
        ctx, page, held, errors = tab(hang=("nse_closes",))
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        page.set_input_files("#brokerFile", csv(alpha))
        run(page, 2)
        page.evaluate("document.getElementById('forgetFiles').click()")
        run(page, 25)
        want(held_ids(page) == [] and text(page, "#brokerImport") == "" and not errors, f"P11-8 forgotten, then loaded: {held_ids(page)}, {text(page, '#brokerImport')[:60]!r}, {errors[:1]}")
        close(ctx, held)

    def clear_both():
        ctx, page, held, errors = tab()
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        page.set_input_files("#brokerFile", csv(f"ZZ PAPERS INTERNATIONAL LTD,INE669R01018,100,4.05,{dmy(at(-30))},{dmy(day)},4.12"))
        run(page, 2)
        want("ZZPAPER" in text(page, "#growwAsk"), f"P11-11 no question to clear: {text(page, '#brokerImport')[:80]!r}")
        page.evaluate("() => { const s = document.getElementById('rememberSwitch'); s.checked = true; s.dispatchEvent(new Event('change')); document.getElementById('rememberClear').click(); }")
        run(page, 1)
        want(text(page, "#brokerImport") == "" and page.locator("[data-pick]").count() == 0 and "gone from this device and from this page" in text(page, "#rememberSaid"), f"P11-11 still there: {text(page, '#brokerImport')[:80]!r}")
        close(ctx, held)

    def the_search():
        ctx, page, held, errors = tab()
        page.goto(f"{base}/index.html#/stock")
        run(page, 3)
        wrong = one["symbol"][:3] + "Q" + one["symbol"][3:] if len(one["symbol"]) >= 5 else None
        name = page.evaluate("([l, q]) => q && !WealthCore.findStocks(l, q, 8).length && WealthCore.similarStocks(l, q, 8).length > 0", [[{"symbol": w["symbol"], "name": w["name"]} for w in d["watchlist"]], wrong])
        if name:
            page.fill("#stockFind", wrong)
            page.press("#stockFind", "Enter")
            run(page, 1)
            want(page.evaluate("location.hash") == "#/stock" and page.locator("#stockFound [data-sym]").count() > 0, f"P11-10 {wrong} + Enter went to {page.evaluate('location.hash')}")
        page.fill("#stockFind", one["symbol"].lower())
        page.press("#stockFind", "Enter")
        run(page, 1)
        want(text(page, "#stSym") == one["symbol"], f"P11-10 the exact symbol opens {text(page, '#stSym')!r}")
        close(ctx, held)

    def the_trim():
        ctx, page, held, errors = tab()
        page.goto(f"{base}/index.html#/portfolio")
        run(page, 3)
        # split = two lots, both bought after the demerger, together far above 10%: the trim counts for them as for one lot
        page.set_input_files("#holdingsFile", mine(f"STOCK,{split['symbol']},Split,100,{px(split)},{at(-60)}", f"STOCK,{split['symbol']},Split,100,{px(split)},{at(-50)}", f"STOCK,{one['symbol']},One,{int(px(split) * 200 / px(one)) + 1},{px(one)},{at(-30)}"))
        run(page, 2)
        codes = page.evaluate("window.MM.computePortfolio().items.map(i => [i.h.id, i.alerts.map(a => a.code)])")
        want("TRIM" in codes[0][1], f"P10-10 two lots bought after the demerger: {codes[0]}")
        page.set_input_files("#holdingsFile", mine(f"STOCK,{split['symbol']},Split,100,{px(split)},{at(-60)}", f"STOCK,{split['symbol']},Split,100,{px(split)},{at(-250)}", f"STOCK,{one['symbol']},One,{int(px(split) * 200 / px(one)) + 1},{px(one)},{at(-30)}"))
        run(page, 2)
        codes = page.evaluate("window.MM.computePortfolio().items.map(i => [i.h.id, i.alerts.map(a => a.code)])")
        want("TRIM" not in codes[0][1], f"P10-10 one lot from before the demerger: {codes[0]}")
        close(ctx, held)
    for step in (first_load, a_slow_file_is_waited_for, his_own_file, one_after_the_other, clear_both, the_search, the_trim):
        try:
            step()
        except Exception as e:                                       # noqa: BLE001 - reported below
            bad.append(f"{step.__name__}: {type(e).__name__}: {str(e)[:300]}")
    srv.shutdown()
    problems += [f"audit 1, step 10: {b}" for b in bad]
    return [f"audit 1, step 10 (P11-6, P11-8, P11-10, P11-11, P10-10): {'OK' if not bad else 'FAIL'}"]


def tab_left_open_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 21 Dec 2026, 09-1: a tab opened on day D and shown again on D+3. The live files are read again (latest,
    price history, run status), at most once in 10 minutes; an unchanged file shows the stale banner; a failed read keeps
    the old list, says so and still shows the stale banner; a newer file replaces the list; the holdings stay loaded."""
    d0 = json.loads(json.dumps(base_doc))
    asof = d0["data_asof"]
    sess = dt.date.fromisoformat(asof) + dt.timedelta(days=1)
    while sess.weekday() >= 5:
        sess += dt.timedelta(days=1)
    d0["generated_at_ist"] = f"{asof}T20:05:00+05:30"
    d0["freshness"] = dict(d0.get("freshness") or {}, is_stale=False, stale_reasons=[], no_new_buys=False, no_new_buys_reasons=[])
    d0.setdefault("pipeline_status", {})["expected_session"] = asof
    d0["actions_valid_from"] = dict(d0.get("actions_valid_from") or {}, session_date=sess.isoformat(), reason="PRE_OPEN", signal_close=asof)
    d0.pop("price_history", None); d0.pop("peak_staircase", None)
    at = lambda day, h, m=0: dt.datetime.combine(day, dt.time(h, m), dt.timezone(dt.timedelta(hours=5, minutes=30)))   # noqa: E731
    srv, base = serve()
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    gets, errors, live = [], [], {"doc": d0, "fail": False}
    peaks = {"asof": asof, "cash_factors_applied": True, "unit": "paise", "dates": ["2026-01-02"], "symbols": {
        w["symbol"]: {"from": "2026-01-01", "last": "2026-01-02", "p": [0, 10000]} for w in d0["watchlist"]}, "skipped": {}}
    page.on("pageerror", lambda e: errors.append(str(e)))

    def answer(route):
        gets.append(route.request.url.split("/data/")[1].split("?")[0])
        if live["fail"]:
            route.abort()
        elif "latest.json" in route.request.url:
            route.fulfill(json=live["doc"])
        elif "latest_part2.json" in route.request.url:       # G400: always of the same run as the list
            route.fulfill(json={"schema": "latest-part2-1.0", "generated_at_ist": live["doc"]["generated_at_ist"], "data_asof": live["doc"]["data_asof"],
                                "synthetic": bool(live["doc"].get("synthetic")), "peak_staircase": peaks})
        else:
            route.fulfill(status=404, body="")
    for name in ("latest.json", "latest_part2.json", "price_history.json", "run_status.json"):
        page.route(f"**/data/{name}", answer)
    page.clock.install(time=at(dt.date.fromisoformat(asof), 20, 30))
    page.goto(f"{base}/index.html#/portfolio")
    page.wait_for_selector("body[data-ready='1']", timeout=15000)
    row = next(w for w in d0["watchlist"] if isinstance((w.get("components") or {}).get("price", {}).get("close"), (int, float)))
    page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer":
                         f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{row['symbol']},X,1,{row['components']['price']['close']},2026-01-02\n".encode()})
    page.wait_for_function("() => window.MM.state().holdings === 1")
    page.evaluate("location.hash = '#/today'")
    bad = []
    banners = lambda: page.inner_text("#banners")     # noqa: E731
    if "Stale data" in banners():
        bad.append("the fresh file already shows the stale banner")

    def shown_again(when):
        page.clock.set_system_time(when)
        page.evaluate("() => { document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true})); }")
        page.clock.run_for(2000)
        page.wait_for_timeout(500)
        page.clock.run_for(1000)
    later = sess + dt.timedelta(days=3)
    while later.weekday() >= 5:
        later += dt.timedelta(days=1)
    n = len(gets)
    shown_again(at(later, 11, 0))
    if sorted(gets) != sorted(["latest.json", "run_status.json"] * 2 + ["latest_part2.json"]) or n != 3:
        bad.append(f"day changed: requests {gets}, expected one read of the live files, and of the second part only for the list it goes with")
    if "Stale data - no new buys" not in banners() or str(later.day) not in page.inner_text("#todayDate"):
        bad.append("day changed, same file: no stale banner or the old day still in the heading")
    n = len(gets)
    shown_again(at(later, 11, 5))
    if gets[n:]:
        bad.append(f"5 minutes later: {gets[n:]} read again (at least 10 minutes apart)")
    live["fail"] = True
    shown_again(at(later, 11, 20))
    if "Could not check for a newer list" not in banners() or "Stale data - no new buys" not in banners():
        bad.append("failed read: the page does not say so, or lost the stale banner")
    live["fail"] = False
    prev = later - dt.timedelta(days=1)
    while prev.weekday() >= 5:
        prev -= dt.timedelta(days=1)
    live["doc"] = dict(d0, data_asof=prev.isoformat(), generated_at_ist=f"{later}T10:36:00+05:30",
                       pipeline_status=dict(d0["pipeline_status"], expected_session=prev.isoformat()),
                       actions_valid_from=dict(d0["actions_valid_from"], session_date=later.isoformat(), signal_close=prev.isoformat()))
    shown_again(at(later, 11, 40))
    if "Stale data" in banners() or "Could not check" in banners() or f"prices of {prev.day} {prev:%b %Y}" not in page.inner_text("#todayDate"):
        bad.append("newer file: it did not replace the old list")
    if page.evaluate("window.MM.state().holdings") != 1:
        bad.append("the loaded holdings were lost")
    if errors:
        bad.append(f"page errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"tab left open: {b}" for b in bad]
    return [f"tab left open for days (09-1): {'OK' if not bad else 'FAIL'}"]


def prices_after_the_open_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 1, P11-1: a tab open since before the open. At 09:20 the price check (D244) puts a Buy under Watch and keeps
    generated_at_ist: the tab shows it by itself. A price chart that failed once is there after its file has loaded. An
    unchanged file draws nothing again."""
    d0 = json.loads(json.dumps(base_doc))
    d0.pop("price_history", None)
    t, day = d0["todays_list"], d0["actions_valid_from"]["session_date"]
    if not t["buy"]:
        return ["prices after the open (P11-1): SKIPPED (no Buy row in the served file)"]
    row = t["buy"][0]
    days = [(dt.date.fromisoformat(d0["data_asof"]) - dt.timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    ph = {"dates": days, "closes": {row["symbol"]: [100.0 + i for i in range(30)]}}      # made up: only that it is there counts
    d0["generated_at_ist"] = f"{day}T08:40:00+05:30"
    side = {"schema": "price-history-1.0", "data_asof": d0["data_asof"], "generated_at_ist": d0["generated_at_ist"],
            "synthetic": bool(d0.get("synthetic")), "price_history": ph}
    d1 = json.loads(json.dumps(d0))
    d1["todays_list"]["buy"].pop(0)
    d1["todays_list"]["watch"].insert(0, dict(row, blocked_by=["PRICE_MOVED_TOO_FAR"]))
    d1["todays_list"]["counts"] = dict(t["counts"], buy=len(d1["todays_list"]["buy"]), watch=len(d1["todays_list"]["watch"]))
    d1["todays_list"]["list_hash"] = "sha256:after-the-open"
    d2 = json.loads(json.dumps(d1))
    d2["live_prices"] = dict(d2.get("live_prices") or {}, checked_ist=f"{day}T09:40:00+05:30")      # the same rows, newer prices
    up = d2["todays_list"]["buy"][0] if d2["todays_list"]["buy"] else None
    if up:                                                  # last audit 1, LA02-7: 3% up is still a Buy, but above the range of the row
        d2["todays_list"]["live_guard"] = {"status": "CHECKED", "quotes": {up["symbol"]: {"state": "PASS", "why": "+3.00%", "ltp": round(up["close"] * 1.03, 2),
                                                                                          "prev_close": up["close"], "quote_ts": f"{day} 09:39:00"}}}
    srv, base = serve()
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, timezone_id="Asia/Kolkata")
    page = ctx.new_page()
    errors, live, bad = [], {"doc": d0, "history": False}, []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/data/latest.json", lambda r: r.fulfill(json=live["doc"]))
    page.route("**/data/run_status.json", lambda r: r.fulfill(status=404, body=""))
    page.route("**/data/price_history.json", lambda r: r.fulfill(json=side) if live["history"] else r.fulfill(status=503, body=""))
    page.clock.install(time=dt.datetime.fromisoformat(f"{day}T08:50:00+05:30"))
    page.goto(f"{base}/index.html#/today")
    page.wait_for_selector("body[data-ready='1']", timeout=15000)

    def eleven_minutes():
        for _ in range(11):
            page.clock.run_for(60000)
            for _ in range(4):                              # files that are read one after the other get their answer before the next minute
                page.wait_for_timeout(25)
                page.clock.run_for(100)

    def a_moment():                                         # G400: the price history is read when the stock is opened, and after the list
        for _ in range(5):
            page.clock.run_for(1000)
            page.wait_for_timeout(100)
    mark = "() => document.querySelector('#tdBuy').firstElementChild.setAttribute('data-mark', '1')"
    marked = lambda: page.query_selector("#tdBuy [data-mark]") is not None      # noqa: E731
    name = row.get("name") or row["symbol"]
    if name not in page.inner_text("#tdBuy"):
        bad.append(f"{name} is not under Buy before the open")
    page.evaluate(mark)
    eleven_minutes()
    if not marked():
        bad.append("an unchanged file: the page was drawn again")
    live["doc"] = d1
    eleven_minutes()
    if marked() or name in page.inner_text("#tdBuy"):
        bad.append(f"{name} still under Buy after the price check")
    page.evaluate("s => { location.hash = '#/stock/' + s; }", row["symbol"])
    a_moment()
    if "Price history not available" not in page.evaluate("document.querySelector('#stockBody').textContent"):
        bad.append("the failed price history is not named")
    live["history"] = True
    eleven_minutes()
    a_moment()
    if "Price history not available" in page.evaluate("document.querySelector('#stockBody').textContent"):
        bad.append("the price history has loaded and the page still says that it is not available")
    page.evaluate("location.hash = '#/today'")
    page.clock.run_for(1000)
    page.evaluate(mark)
    live["doc"] = d2
    eleven_minutes()
    if marked():
        bad.append("newer live prices: the page was not drawn again")
    if errors:
        bad.append(f"page errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    said = {}
    for k, doc in (("before", d1), ("after", d2)):          # the same row on a page opened before and after the prices came
        srv, base = serve(json.dumps(doc).encode("utf-8"))
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}&time=09:45#/today")
        said[k] = page.evaluate("document.querySelector('#tdBuy') ? document.querySelector('#tdBuy').textContent : ''")
        ctx.close(); srv.shutdown()
    span = {k: re.findall(r"between Rs ([\d,.]+) and Rs ([\d,.]+)\. Lower", x)[:1] for k, x in said.items()}
    beyond = "That is above this range: wait until it is back in it."
    if up and (not span["before"] or span["before"] != span["after"] or beyond in said["before"] or beyond not in said["after"]):
        bad.append(f"the price range of a Buy moved with the live price, or the row does not say that it is above it: {span} {said['after'][:600]!r}")
    problems += [f"prices after the open: {b}" for b in bad]
    return [f"prices after the open in an open tab (P11-1): {'OK' if not bad else 'FAIL'}"]


def stale_list_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 21 Dec 2026, 09-2 (D26): the SAMPLE BUY rows served as a real file, opened on its own day (BUY rows) and weeks
    later, with switch-on MET and a profile: no BUY row, no GTT copy button, no BUY ticket; STALE_DATA inside the card."""
    d = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    d["synthetic"] = False
    d["switch_on"] = {"status": "MET", "tests": [{"id": i, "status": "MET"} for i in (1, 2, 3)]}
    d.pop("price_history", None)
    srv, base = serve(json.dumps(d).encode("utf-8"))
    bad, n = [], len(d["todays_list"]["buy"])
    for today, stale in ((TODAY, False), ("2026-12-28", True)):
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={today}#/portfolio")
        page.set_input_files("#profileFile", str(SITE / "data" / "sample_profile_SYNTHETIC.json"))
        page.wait_for_timeout(200)
        text = show(page, "today")
        got = page.evaluate("""() => ({buy: document.querySelectorAll('#tlBuy tbody tr').length, copy: document.querySelectorAll('#todaysList .copyone').length,
          tickets: Array.from(document.querySelectorAll('#tlTickets tbody tr td:first-child')).filter(x => /BUY/.test(x.innerText)).length,
          why: document.querySelector('#tlBuy').innerText, watch: +document.getElementById('tlWatchN').textContent})""")
        if (got["buy"], got["copy"], got["tickets"]) != ((0, 0, 0) if stale else (n, n, n)):
            bad.append(f"{today}: {got['buy']} BUY rows, {got['copy']} copy buttons, {got['tickets']} BUY tickets")
        if stale and ("STALE_DATA" not in got["why"] or "this list is old" not in got["why"] or got["watch"] < n):
            bad.append(f"{today}: the card does not say why, or the rows are not under WATCH: {got['why'][:120]!r}")
        if stale != ("Stale data - no new buys" in text) or errors:
            bad.append(f"{today}: stale banner wrong or errors {errors[:2]}")
        ctx.close()
    srv.shutdown()
    problems += [f"stale list: {b}" for b in bad]
    return [f"stale list: BUY rows become WATCH, no ticket (09-2): {'OK' if not bad else 'FAIL'}"]


def old_holdings_file_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 21 Dec 2026, 09-3, and audit 1, P10-1: a holdings file dated before a 1-to-5 split, on its ex-date or up to 5 days after it
    (or with no date) never gives a SELL or a ticket; a file of the 6th day on is worked out as before."""
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None)
    w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))
             and isinstance(x.get("rank"), int) and x["rank"] <= 40 and x.get("asof") == d["data_asof"]
             and not any(str(f).startswith(("DEMERGER", "ADVERSE", "UNADJUSTED", "CA_")) for f in x.get("flags") or []) and x["symbol"] not in {f.get("symbol") for f in d.get("red_flags") or []})
    close, asof = w["components"]["price"]["close"], dt.date.fromisoformat(d["data_asof"])
    day = lambda n: (asof - dt.timedelta(days=n)).isoformat()      # noqa: E731
    ex = day(8)
    w["corporate_actions"] = {"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": [{"ex_date": ex, "kind": "SPLIT", "factor": 0.2}]}
    srv, base = serve(json.dumps(d).encode("utf-8"))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio")
    page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer":
                         f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{w['symbol']},X,100,{close * 5:.2f},{(asof - dt.timedelta(days=100)).isoformat()}\n".encode()})
    page.wait_for_function("() => window.MM.state().holdings === 1")
    bad = []
    for filed, want in ((None, "WATCH"), (day(9), "WATCH"), (ex, "WATCH"), (day(3), "WATCH"), (day(2), "SELL")):
        show(page, "portfolio")
        if filed:
            page.fill("#holdingsAsOf", filed)
        table_txt = page.inner_text("#holdingsTable")
        show(page, "today")
        got = page.evaluate("[document.querySelector('#tlOwn .pill[class*=verdict-]').childNodes[0].textContent.trim(), document.querySelectorAll('#tlTickets tbody tr').length, document.querySelector('#tlOwn').innerText]")
        if got[0] != want or (want == "WATCH") != (got[1] == 0) or (want == "WATCH") != ("Check cost basis" in got[2]):
            bad.append(f"file date {filed}: verdict {got[0]} (expected {want}), {got[1]} ticket(s)")
        if (want == "WATCH") != ("check cost basis" in table_txt):
            bad.append(f"file date {filed}: My Portfolio does not match: {table_txt[-300:]!r}")
    if errors:
        bad.append(f"errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"old holdings file: {b}" for b in bad]
    return [f"holdings file older than a split (09-3): {'OK' if not bad else 'FAIL'}"]


def sample_then_own_file_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 21 Dec 2026, 09-5: after "Load SAMPLE files" the user's own holdings drop the SAMPLE profile (and the user's own
    profile drops the SAMPLE holdings), so no fictional figure is ever shown as "your profile"."""
    srv, base = serve(json.dumps(base_doc).encode("utf-8"))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={base_doc['data_asof']}#/portfolio")
    w = next(x for x in base_doc["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)))
    own = f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{w['symbol']},X,10,{w['components']['price']['close']},2025-01-02\n".encode()
    bad = []
    page.click("#loadSample")
    page.wait_for_function("() => window.MM.state().holdings > 1")
    st = page.evaluate("window.MM.state()")
    if (st.get("holdings_origin"), st.get("profile_origin")) != ("SAMPLE", "SAMPLE") or page.locator("#sideStatus").count():      # UI-3 (D221): the box at the bottom left is gone
        bad.append(f"SAMPLE files: origins {st}")
    page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": own})
    page.wait_for_function("() => window.MM.state().holdings === 1")
    st, text = page.evaluate("window.MM.state()"), show(page, "portfolio")
    if (st.get("holdings_origin"), st.get("profile_origin")) != ("USER", None) or "none assumed" not in page.inner_text("#taxLotsOut") or "SAMPLE profile was removed" not in text:
        bad.append(f"own holdings after SAMPLE: the SAMPLE profile is still in use ({st})")
    if "No profile loaded" not in page.evaluate("(location.hash = '#/planner', document.querySelector('#planOut').innerText)") and "No profile loaded" not in show(page, "planner"):
        bad.append("Planner still uses the SAMPLE profile")
    page.click("#loadSample2")
    page.wait_for_function("() => window.MM.state().holdings > 1")
    page.set_input_files("#profileFile2", str(SITE / "data" / "sample_profile_SYNTHETIC.json"))
    page.wait_for_function("() => window.MM.state().holdings === 0", timeout=5000)
    st = page.evaluate("window.MM.state()")
    if (st.get("holdings_origin"), st.get("profile_origin")) != (None, "USER"):
        bad.append(f"own profile after SAMPLE: {st}")
    if errors:
        bad.append(f"errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"SAMPLE then own file: {b}" for b in bad]
    return [f"SAMPLE files, then your own file (09-5): {'OK' if not bad else 'FAIL'}"]


def sell_lots_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit 21 Dec 2026, 09-9: two old lots and two new lots of one stock in one demat, both new ones below the entry stop:
    ONE SELL ticket for their sum, and its tax line names the older lot (FIFO), long term."""
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None); d["peak_staircase"] = None
    asof = dt.date.fromisoformat(d["data_asof"])
    w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))
             and isinstance(x.get("rank"), int) and x["rank"] <= 40 and x["symbol"] not in {f.get("symbol") for f in d.get("red_flags") or []}
             and not any(str(f).startswith(("DEMERGER", "ADVERSE", "UNADJUSTED", "CA_")) for f in x.get("flags") or []))
    w["corporate_actions"] = {"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []}
    c = w["components"]["price"]["close"]
    old, new = (asof - dt.timedelta(days=400)).isoformat(), (asof - dt.timedelta(days=10)).isoformat()
    rows = [(60, c, old), (30, c * 1.5, new), (20, c * 1.6, new)]
    csv_text = "type,id,name,quantity,avg_cost,buy_date\n" + "".join(f"STOCK,{w['symbol']},X,{q},{p:.2f},{b}\n" for q, p, b in rows) + "MF,120716,Fund,999999,900,2024-01-01\n"
    srv, base = serve(json.dumps(d).encode("utf-8"))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio")
    page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv_text.encode()})
    page.wait_for_function("() => window.MM.state().holdings === 4")
    page.fill("#holdingsAsOf", asof.isoformat())
    show(page, "today")
    got = page.evaluate("Array.from(document.querySelectorAll('#tlTickets tbody tr')).map(r => Array.from(r.cells).map(c => c.innerText))")
    bad = []
    if len(got) != 1 or not got[0][1].startswith("50") or "long term (LTCG)" not in got[0][5] or old not in got[0][5] or "short term" in got[0][5]:
        bad.append(f"tickets {[(g[0], g[1][:120], g[5]) for g in got]}")
    if errors:
        bad.append(f"errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"sell lots: {b}" for b in bad]
    return [f"SELL of newer lots: one ticket, tax of the oldest lot (09-9): {'OK' if not bad else 'FAIL'}"]


def sell_and_trim_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """One stock, a SELL on its newer lot and a TRIM on the same day (follow-up of 09-9): the two tickets together sell the
    trim quantity, not more; when the SELL is enough there is no TRIM ticket and the SELL ticket says so. The lot that sells
    may also be the first row of the file (which carries the TRIM of the stock)."""
    d = json.loads(json.dumps(base_doc))
    d.pop("price_history", None); d["peak_staircase"] = None
    asof = dt.date.fromisoformat(d["data_asof"])
    ok = [x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))
          and isinstance(x.get("rank"), int) and x["rank"] <= 40 and x["symbol"] not in {f.get("symbol") for f in d.get("red_flags") or []}
          and not any(str(f).startswith(("DEMERGER", "ADVERSE", "UNADJUSTED", "CA_")) for f in x.get("flags") or [])]
    w, c = ok[0], ok[0]["components"]["price"]["close"]
    w["corporate_actions"] = {"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []}
    old, new = (asof - dt.timedelta(days=400)).isoformat(), (asof - dt.timedelta(days=10)).isoformat()
    srv, base = serve(json.dumps(d).encode("utf-8"))
    bad = []
    nav = next(n["nav"] for n in d["mf_navs"] if n.get("nav"))
    code = next(n["scheme_code"] for n in d["mf_navs"] if n.get("nav"))
    for first in ("old", "new"):
        for want_rest in (True, False):
            lots = [(100, c, old), (20 if want_rest else 90, c * 1.5, new)]
            if first == "new":
                lots.reverse()
            total = sum(q for q, _, _ in lots)
            weight = 30 if want_rest else 14
            units = total * c * (100 - weight) / weight / nav
            csv_text = "type,id,name,quantity,avg_cost,buy_date\n" + "".join(f"STOCK,{w['symbol']},X,{q},{p:.2f},{b}\n" for q, p, b in lots) + f"MF,{code},Fund,{units:.3f},{nav},2024-01-01\n"
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio")
            page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv_text.encode()})
            page.wait_for_function("() => window.MM.state().holdings === 3")
            page.fill("#holdingsAsOf", asof.isoformat())
            show(page, "today")
            got = page.evaluate("Array.from(document.querySelectorAll('#tlTickets tbody tr')).map(r => [r.cells[0].innerText.trim(), parseInt(r.cells[1].innerText), r.cells[1].innerText])")
            need, sell = int(total * (weight - 10) / (weight * 0.9) + 1e-9), lots[0 if first == "new" else 1][0]
            kinds = [g[0].split(" " + w["symbol"])[0] for g in got]
            if want_rest and (kinds != ["SELL", "SELL (trim)"] or got[0][1] != sell or abs(got[1][1] - (need - sell)) > 1 or "already in your SELL ticket" not in got[1][2]):
                bad.append(f"{first} lot first, rest wanted: need {need}, sell {sell}: {[(g[0], g[2][:160]) for g in got]}")
            if not want_rest and (kinds != ["SELL"] or got[0][1] != sell or "no extra TRIM" not in got[0][2]):
                bad.append(f"{first} lot first, no rest: need {need}, sell {sell}: {[(g[0], g[2][:160]) for g in got]}")
            if errors:
                bad.append(f"errors {errors[:2]}")
            ctx.close()
    srv.shutdown()
    problems += [f"sell and trim: {b}" for b in bad]
    return [f"SELL and TRIM of one stock are netted: {'OK' if not bad else 'FAIL'}"]


def price_jump_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """07-2 on Jay's own holding: a split / bonus the price data missed (row flag CA_RESIDUAL_REVIEW after the buy date) is
    never a SELL or TRIM and shows no loss; a lot bought after it keeps its stop-loss; a CONFIRMED red flag still sells and
    keeps a ticket, without a worked-out quantity."""
    bad = []
    asof = dt.date.fromisoformat(base_doc["data_asof"])
    jump = (asof - dt.timedelta(days=30)).isoformat()
    old, new = (asof - dt.timedelta(days=300)).isoformat(), (asof - dt.timedelta(days=10)).isoformat()
    for case in ("jump", "after", "confirmed"):
        d = json.loads(json.dumps(base_doc))
        d["price_history"], d["peak_staircase"], d["red_flags"] = None, None, []
        w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))
                 and isinstance(x.get("rank"), int) and x["rank"] <= 40)
        w["corporate_actions"] = {"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []}
        c, sym = w["components"]["price"]["close"], w["symbol"]
        for k in ("signals", "open_signals"):
            d["algo"][k] = [x for x in d["algo"].get(k) or [] if x.get("symbol") != sym]
        w.update(flags=[f"CA_RESIDUAL_REVIEW {jump}"], reasons=["CA_RESIDUAL_REVIEW"], decision="INSUFFICIENT_DATA", rank=None)
        w.setdefault("triage_inputs", {})["red_flags"] = []
        if case == "confirmed":
            d["red_flags"] = [{"symbol": sym, "level": "CONFIRMED", "type": "fraud", "evidence": [], "effect": "SELL at the next open"}]
        srv, base = serve(json.dumps(d).encode("utf-8"))
        csv_text = f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{sym},X,100,{2 * c:.2f},{new if case == 'after' else old}\n"
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio")
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv_text.encode()})
        page.wait_for_function("() => window.MM.state().holdings === 1")
        page.fill("#holdingsAsOf", asof.isoformat())
        table, tri = page.inner_text("#holdingsTable"), page.inner_text("#triageTable")
        show(page, "today")
        row = page.inner_text("tr.holding")
        verdict = page.inner_text("tr.holding .pill >> nth=0").strip()
        tickets = page.inner_text("#tlTickets")
        want = {"jump": "WATCH", "after": "SELL", "confirmed": "SELL"}[case]
        if not verdict.startswith(want):
            bad.append(f"{case}: verdict {verdict!r}, wanted {want}: {row[:300]!r}")
        if case != "after" and ("price may include a split or bonus" not in row or "check by hand" not in table or "-50" in table or "HARVEST candidate" in tri):
            bad.append(f"{case}: not said, or a loss is shown: {row[:200]!r} | {table[-300:]!r}")
        if case == "jump" and "No ticket today" not in tickets and sym in tickets:
            bad.append(f"{case}: a ticket: {tickets[:200]!r}")
        if case == "confirmed" and ("No quantity worked out" not in tickets or sym not in tickets):
            bad.append(f"{case}: the SELL lost its ticket: {tickets[:200]!r}")
        if errors:
            bad.append(f"{case}: errors {errors[:2]}")
        ctx.close()
        srv.shutdown()
    problems += [f"price jump: {b}" for b in bad]
    return [f"an unexplained price jump on a holding is WATCH, never a false SELL: {'OK' if not bad else 'FAIL'}"]


def same_answer_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """AS-50 / AS-56: the alert cards on Today and on My Portfolio give the same answer as Today's list for the same lot
    (SYNTHETIC rows): a VEDL lot bought before the demerger is WATCH in all three, not SELL; a clean stop-loss, a CONFIRMED red
    flag, the weekly rank exit and an algo exit on a marked row are SELL in all three. Triage follows: no EXIT from a false loss."""
    bad = []
    asof = dt.date.fromisoformat(base_doc["data_asof"])
    ex = (asof - dt.timedelta(days=30)).isoformat()
    buy = (asof - dt.timedelta(days=300)).isoformat()
    top = """id => { const p = Array.from(document.querySelectorAll('#' + id + ' li .pill:first-child')).map(e => e.childNodes[0].textContent.trim());
      return ['SELL', 'TRIM', 'WATCH'].find(s => p.includes(s)) || 'HOLD'; }"""
    cases = {  # flags, red flag, rank, weekly check, cost / close, algo row, wanted verdict, EXIT shown in triage
        "demerger": ([f"DEMERGER_ADJUSTED {ex}"], None, 335, False, 2, "", "WATCH", False),
        "unadjusted demerger": ([f"DEMERGER_UNADJUSTED_REVIEW {ex}"], None, 335, True, 2, "", "WATCH", False),
        "cash event": ([f"UNADJUSTED_CASH_EVENT {ex} DIVIDEND"], None, 12, False, 2, "", "WATCH", False),
        "clean stop": ([], None, 335, False, 2, "", "SELL", True),
        "confirmed flag": ([f"DEMERGER_ADJUSTED {ex}"], "CONFIRMED", 335, False, 2, "", "SELL", True),
        "weekly rank exit": ([f"DEMERGER_ADJUSTED {ex}"], None, 335, True, 2, "", "SELL", False),
        "algo exit": ([], None, 12, False, 1, "trend_break", "SELL", False),
        "nothing fired": ([], None, 12, False, 1, "", "HOLD", False),
    }
    for case, (flags, level, rank, weekly, times, algo, want, exit_shown) in cases.items():
        d = json.loads(json.dumps(base_doc))
        d["price_history"], d["peak_staircase"], d["stock_news"] = None, None, None
        w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)) and isinstance(x.get("rank"), int))
        d["watchlist"] = [x for x in d["watchlist"] if x is w or x["symbol"] != "VEDL"]
        c = w["components"]["price"]["close"]
        w.update(symbol="VEDL", flags=flags, reasons=[], rank=rank, decision="AVOID" if rank > 40 else "HOLD", asof=asof.isoformat(),
                 corporate_actions={"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []},
                 triage_inputs={"rank": rank, "below_200dma": True, "return_12m_pct": -14.0, "red_flags": []})
        d["red_flags"] = [{"symbol": "VEDL", "level": level, "type": "fraud", "evidence": [], "effect": "SELL at the next open"}] if level else []
        d["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] = weekly
        d["algo"].update(status="OK", exit_not_checked=[], open_signals=[], signals=[{"symbol": "VEDL", "strategy": "trend_break", "side": "EXIT", "status": "ACTIVE",
                         "signal_at": asof.isoformat(), "reference_close": c}] if algo else [])
        srv, base = serve(json.dumps(d).encode("utf-8"))
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio")
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer":
                             f"type,id,name,quantity,avg_cost,buy_date,algo_strategy\nSTOCK,VEDL,X,10,{times * c:.2f},{buy},{algo}\nMF,120716,Fund,999999,900,2024-01-01,\n".encode()})
        page.wait_for_function("() => window.MM.state().holdings === 2")
        page.fill("#holdingsAsOf", asof.isoformat())
        show(page, "portfolio")
        mine, mine_text, tri = page.evaluate(top, "sellAlerts"), page.inner_text("#sellAlerts"), page.inner_text("#triageTable")
        show(page, "today")
        card, listed = page.evaluate(top, "todayHoldingAlerts"), page.evaluate("document.querySelector('tr.holding .pill').childNodes[0].textContent.trim()")
        if (listed, card, mine) != (want, want, want):
            bad.append(f"{case}: Today's list {listed}, card on Today {card}, card on My Portfolio {mine}; wanted {want}")
        if ("HARVEST candidate" in tri) != exit_shown:
            bad.append(f"{case}: triage {tri[-300:]!r}")
        if case == "demerger" and ("Check cost basis" not in mine_text or "Not applied" not in mine_text or "WATCH - check cost basis" not in tri):
            bad.append(f"{case}: the reason is not said: {mine_text[:300]!r} | {tri[-300:]!r}")
        if errors:
            bad.append(f"{case}: errors {errors[:2]}")
        ctx.close()
        srv.shutdown()
    problems += [f"same answer: {b}" for b in bad]
    return [f"alert cards and Today's list give one answer per lot (AS-50, AS-56): {'OK' if not bad else 'FAIL'}"]


def check_b8_core(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Batch B8 part 1 (audit 22 Dec 2026), SYNTHETIC inputs only. AS-54: the "i" popup never shows a rate as valid after its end date."""
    bad: list[str] = []
    values = (base_doc.get("tax_constants") or {}).get("values") or {}
    terms = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    shown = sorted({(t, k) for t, e in terms.items() for k in re.findall(r"\{tax:([a-z0-9_]+)\}", json.dumps(e))})
    end = {k: min(d for d in (e.get("valid_until"), e.get("review_by")) if d) for k, e in values.items() if e.get("valid_until") or e.get("review_by")}
    srv, base = serve(json.dumps(base_doc).encode("utf-8"))
    for day in ("2026-12-31", "2027-01-01", "2027-04-01", "2027-12-07"):     # the last good day and the day after each end date of costs_tax.json
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={day}#/planner")
        for term, key in shown:
            vals = page.evaluate("t => { const d = document.createElement('div'); d.innerHTML = window.MMHelp.entryHtml(t, false); return Array.from(d.querySelectorAll('.taxval')).map(e => e.textContent); }", term)
            late = key in end and day > end[key]
            if late and not any(v.startswith("EXPIRED") and end[key] in v for v in vals):
                bad.append(f"AS-54 {day}: popup '{term}' shows {key} without EXPIRED {end[key]}: {vals}")
            if not any(k in end and day > end[k] for t, k in shown if t == term) and any("EXPIRED" in v for v in vals):
                bad.append(f"AS-54 {day}: popup '{term}' says EXPIRED too early: {vals}")
        page.evaluate("window.MMHelp.open('ppf_rate_expiry', document.body)")
        pop = page.inner_text("#helpPop")
        # last audit 1 (LA10-8): rate and end date from the file, as above; typed in, the check went red with the renewal of 1 Jan 2027
        if (f"EXPIRED: {values['ppf_rate']['value'] * 100:g}% was valid until {end['ppf_rate']}" in pop) != (day > end["ppf_rate"]):
            bad.append(f"AS-54 {day}: PPF popup {pop[:400]!r}")
        if errors:
            bad.append(f"AS-54 {day}: errors {errors[:2]}")
        ctx.close()
    # AS-58: the backup reminder - never for a plain holdings.csv without a profile (nothing to back up); it names what there is
    head = "type,id,name,quantity,avg_cost,buy_date"
    for name, csv_text, want in (("no tags", f"{head}\nSTOCK,SYN_A,A,10,100,2026-01-02\nMF,120716,F,1,1,2025-06-01\n", None),
                                 ("a tag", f"{head},account\nSTOCK,SYN_A,A,10,100,2026-01-02,Demat-2\n", "Back up your tags")):
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio")
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv_text.encode()})
        page.wait_for_function("() => window.MM.state().holdings > 0")
        page.wait_for_timeout(150)
        got = page.evaluate("(e => e && e.innerText)(document.getElementById('backupReminder'))")
        if (got is None) != (want is None) or (want and want not in got):
            bad.append(f"AS-58 {name}: reminder {got!r}, wanted {want!r}")
        ctx.close()
    # AS-59: 13 months, an exit load of 1%: the planner's short-term step shows the same % as the idle-cash table below it
    prof = json.loads((SITE / "data" / "sample_profile_SYNTHETIC.json").read_text(encoding="utf-8"))
    prof["allocation"]["short_term_need"]["months"], prof["rates"]["ARBITRAGE"]["exit_load_pct"] = 13, 1
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/planner")
    page.set_input_files("#profileFile", {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps(prof).encode()})
    page.wait_for_selector("#planOut table")
    cells = "(sel, word) => Array.from(document.querySelectorAll(sel + ' tbody tr')).filter(r => r.innerText.includes(word)).map(r => Array.from(r.cells).map(c => c.innerText.trim()))"
    plan = page.evaluate(f"([a, b]) => ({cells})(a, b)", ["#planOut", "Short-term need"])
    idle = page.evaluate(f"([a, b]) => ({cells})(a, b)", ["#idleCashOut", "Arbitrage fund"])
    if not plan or not idle or plan[0][3] != idle[0][7] or "6.01%" not in plan[0][3]:
        bad.append(f"AS-59: planner {plan} and idle-cash table {idle} differ")
    ctx.close()
    # AS-72: the in-page vector run fails on a group nobody handles and on a wrong expected value (so it can fail at all)
    vecs = json.loads((SITE / "data" / "test_vectors.json").read_text(encoding="utf-8"))
    vecs["a_new_group"], vecs["price_jump_stops"][0]["expect"]["verdict"] = [{"id": "X1"}], "WRONG"
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
    got = page.evaluate(*vector_run(vecs))["failures"]
    if len(got) != 3 or not any('"a_new_group"' in f for f in got) or not any("WRONG" in f for f in got):
        bad.append(f"AS-72: a new vector group and a wrong value must both fail (the group twice): {got[:4]}")
    ctx.close()
    srv.shutdown()
    problems += [f"B8 core: {b}" for b in bad]
    return [f"popup rates expire by date (AS-54), backup reminder only with something to back up (AS-58), one arbitrage answer (AS-59), every vector group runs in the page (AS-72): {'OK' if not bad else 'FAIL'}"]


def algo_not_checked_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """04-6 on the page: an EXIT outside the liquidity screen carries its tag, the stocks whose exits were not checked are
    listed (a held one is named), and a holding on that list says so in Today's list: a note, or WATCH when Jay marked the
    row as an algo position - never a sale."""
    d = json.loads(json.dumps(base_doc))
    d["price_history"] = None
    a, asof = d["algo"], d["data_asof"]
    flagged = {f.get("symbol") for f in d.get("red_flags") or []} | {x.get("symbol") for k in ("signals", "open_signals") for x in a.get(k) or []}
    ok = [x["symbol"] for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float))
          and isinstance(x.get("rank"), int) and x["rank"] <= 40 and x["symbol"] not in flagged]
    one, two, out = ok[0], ok[1], ok[2]
    a["status"] = "OK"
    a["exit_not_checked"] = [{"symbol": one, "reasons": ["PRICE_GAPS_IN_LOOKBACK"]}, {"symbol": two, "reasons": ["NO_BAR_OR_DEMERGER_WINDOW"]}]
    a["signals"] = (a.get("signals") or []) + [{"symbol": out, "strategy": "trend_break", "side": "EXIT", "status": "INFORMATION_ONLY",
        "actionable": False, "blocked_by": [], "signal_at": asof, "reference_close": 10.0, "entry_rule": "at next open", "entry_price": None,
        "stop_loss": None, "reasons": ["SYNTHETIC"], "stats_ref": "x", "source": "SYNTHETIC", "real_trading_authorized": False, "outside_screen": True}]
    srv, base = serve(json.dumps(d).encode("utf-8"))
    bad = []
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof}#/portfolio")
    csv_text = f"type,id,name,quantity,avg_cost,buy_date,algo_strategy\nSTOCK,{one},X,1,1,{asof},\nSTOCK,{two},Y,1,1,{asof},trend_break\n"
    page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv_text.encode()})
    page.wait_for_function("() => window.MM.state().holdings === 2")
    show(page, "today")
    rows = page.evaluate("Array.from(document.querySelectorAll('tr.holding')).map(r => r.innerText)")
    for sym, verdict in ((one, None), (two, "WATCH")):
        r = next((x for x in rows if sym in x), "")
        if "NOT checked" not in r or (verdict and verdict not in r) or "SELL" in r.split("NOT checked")[0]:
            bad.append(f"{sym}: {r[:200]!r}")
    show(page, "algo")
    page.select_option("#algoFilter", "all")
    t = page.inner_text("#algoSignals")
    if "outside the liquidity screen" not in t or f"2 stock(s) - you hold {one}, {two}" not in t:
        bad.append(f"Algo page: {t[-300:]!r}")
    page.click("#algoSignals details.algounchecked summary")
    if "no close on this day" not in page.inner_text("#algoSignals details.algounchecked"):
        bad.append("the reasons are not shown")
    if errors:
        bad.append(f"errors {errors[:2]}")
    ctx.close()
    srv.shutdown()
    problems += [f"algo exits not checked: {b}" for b in bad]
    return [f"Algo exits not checked / outside the screen are shown: {'OK' if not bad else 'FAIL'}"]


def audit2_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """AI Studio audit #2 (25 Dec 2026), part D: D4 an actionable algo BUY is neither sized nor counted on a day without new
    buys; D5 an empty red-flag list is "good" only when the check ran; D6 a headline error shows with status ok; D12 a missing
    count is n/a; D20 a score without its number of calls shows no result."""
    bad, asof = [], base_doc["data_asof"]
    prof = {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps({"algo": {"capital_inr": 1000000}}).encode()}
    for stop in (False, True):
        d = json.loads(json.dumps(base_doc))
        d.update(price_history=None, red_flags=[], paused=False, regime=dict(d["regime"], state="RISK_ON"))
        d["freshness"] = dict(d["freshness"], no_new_buys=stop, no_new_buys_reasons=["RED_FLAG_CHECK_INCOMPLETE"] if stop else [])
        src = d["pipeline_status"]["sources"]
        src["red_flags_loader"] = dict(src.get("red_flags_loader") or {}, status="ok", error=None)
        src["news_feeds"] = dict(src.get("news_feeds") or {}, status="ok", error="one feed failed" if stop else None)
        a = d["algo"]
        a.update(status="OK", open_signals=[], signals=[{"symbol": d["watchlist"][0]["symbol"], "strategy": a["strategies"][0]["id"], "side": "BUY",
            "status": "ACTIVE", "actionable": True, "blocked_by": [], "signal_at": asof, "reference_close": 100.0, "entry_rule": "at next open",
            "entry_price": None, "stop_loss": 90.0, "risk_per_share": 10.0, "reasons": ["SYNTHETIC"], "stats_ref": "x", "source": "SYNTHETIC",
            "real_trading_authorized": False}], counts={"buy": 1, "actionable_buy": 1, "active_strategies": 1})     # exit, open_valid missing
        srv, base = serve(json.dumps(d).encode("utf-8"))
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof}#/planner")
        page.set_input_files("#profileFile", prof)
        page.wait_for_function("() => window.MM.state().profile_origin === 'USER'")
        show(page, "algo")
        page.select_option("#algoFilter", "all")
        rows, kpis = page.inner_text("#algoSignals"), page.inner_text("#algoKpis")
        page.select_option("#algoFilter", "actionable")
        only = page.locator("#algoSignals tbody tr").count()
        if ("no new buys" in rows) is not stop or only != (0 if stop else 1) or ("RED_FLAG_CHECK_INCOMPLETE" in kpis) is not stop:
            bad.append(f"D4 stop={stop}: {only} actionable row(s), {rows[-260:]!r}, {kpis!r}")
        if kpis.count("n/a") < 2:
            bad.append(f"D12: {kpis!r}")
        show(page, "today")
        flags = page.inner_text("#redFlags")
        if ("No red flags today" in flags) is stop or ("not complete today" in flags) is not stop:
            bad.append(f"D5 stop={stop}: {flags[:200]!r}")
        show(page, "experts")
        if ("one feed failed" in page.inner_text("#headlines")) is not stop:
            bad.append(f"D6 stop={stop}")
        t = page.evaluate("""() => window.MM.experts.triRelativeHtml([{expert: 'E', tri_relative: {'1m': {mean_excess_vs_tri_pct: 7.5}, '3m': {calls: 12, mean_excess_vs_tri_pct: 3.5}}}],
            {tri_relative: {status: 'ok', min_calls: 5, horizons_sessions: {'1m': 21, '3m': 63}}})""")
        if "number of calls missing" not in t or "7.5" in t or "3.5" not in t:
            bad.append(f"D20: {t[-500:]!r}")
        if errors:
            bad.append(f"errors {errors[:2]}")
        ctx.close(); srv.shutdown()
    problems += [f"audit #2: {b}" for b in bad]
    return [f"Audit #2 website fixes (D4, D5, D6, D12, D20): {'OK' if not bad else 'FAIL'}"]


def unverified_prices_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Gemini call prices (price_status UNVERIFIED): "unverified" beside every entry / target / stop on Experts & Market, in
    Today's list and on Stock detail; a call without the field shows nothing."""
    d = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    d["synthetic"] = False
    d.pop("price_history", None)
    sym = d["watchlist"][0]["symbol"]
    call = {"paper": "ET", "page": 3, "page_label": "p.3", "date": d["data_asof"], "kind": "STOCK_CALL", "resolved": True, "symbol": sym, "company_text": "X", "call": "BUY", "action": "BUY",
            "entry": 100.0, "target": 120.0, "stop_loss": 90.0, "expert": "Test Expert", "firm": None, "summary": "Test call.", "tracked_from": None}
    bad = []
    for status, want in (({"price_status": "UNVERIFIED"}, True), ({}, False)):
        x = dict(call, **status)
        d["newspaper_views"] = [x]
        d["experts_themes"] = dict(d["experts_themes"], experts=[x], experts_total=1)
        d["stock_news"]["symbols"][sym] = {"expert_calls": [x], "company_news": [], "filings": []}
        d["todays_list"]["expert_called"] = [{"symbol": "SMPL_X", "name": "X", "sector": None, "rank": None, "in_universe": True, "blocked_by": [], "calls": [x], "checks": None}]
        srv, base = serve(json.dumps(d).encode("utf-8"))
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/experts")
        n = {k: page.evaluate("s => document.querySelectorAll(s + ' [data-term=price_unverified]').length", s) for k, s in (("calls", "#calls"), ("engine", "#exEngine"))}
        show(page, "today")
        n["list"] = page.evaluate("document.querySelectorAll('#tlExperts [data-term=price_unverified]').length")
        page.evaluate("s => { location.hash = '#/stock/' + s; }", sym)
        page.wait_for_timeout(300)
        n["stock"] = page.evaluate("document.querySelectorAll('#page-stock [data-term=price_unverified]').length")
        if n != ({"calls": 3, "engine": 1, "list": 2, "stock": 2} if want else {"calls": 0, "engine": 0, "list": 0, "stock": 0}) or errors:
            bad.append(f"{status}: marks {n}, errors {errors[:2]}")
        ctx.close(); srv.shutdown()
    problems += [f"unverified call prices: {b}" for b in bad]
    return [f"Gemini call prices marked unverified: {'OK' if not bad else 'FAIL'}"]


BUY_ROW_JS = """() => Array.from(document.querySelectorAll('#tlBuy tbody tr')).map(tr => ({
  sym: (tr.querySelector('a.sym') || {}).textContent || '',
  chart: !!tr.querySelector('a[href^="#/stock/"][data-term="price_chart"]'),
  nse: !!tr.querySelector('a[href^="https://www.nseindia.com/get-quotes/equity?symbol="][rel~="noopener"]'),
  gtt: !!tr.querySelector('.gtt') && /buy limit/.test(tr.innerText) && /stop trigger/.test(tr.innerText),
  chip: !!tr.querySelector('.sectortrend'),
  grade: (() => { const g = tr.querySelector('.pill.setupgrade');
    return g ? {text: g.textContent || '', cls: g.className || '', title: g.getAttribute('title') || '', term: g.getAttribute('data-term') || ''} : null; })()}))"""

def other_fixes_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Job 2 of 24 Dec 2026 (G352, G353, G355, G356, G359), SYNTHETIC lots only: an old VEDL lot shows no false loss; a skipped
    holdings row is named beside the BUY budget, which is held back; a sale 13 months away has the tax-free amount of its own
    year; a frozen paper position is named with its reason."""
    bad: list[str] = []
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731
    asof = dt.date.fromisoformat(base_doc["data_asof"])
    ex, buy = (asof - dt.timedelta(days=30)).isoformat(), (asof - dt.timedelta(days=300)).isoformat()
    d = json.loads(json.dumps(base_doc))
    d["price_history"], d["peak_staircase"], d["red_flags"] = None, None, []
    a, b = [x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)) and isinstance(x.get("rank"), int)][:2]
    d["watchlist"] = [x for x in d["watchlist"] if x is a or x is b or x["symbol"] not in ("VEDL", "SYNCLEAN")]
    for x, sym, flags in ((a, "VEDL", [f"DEMERGER_ADJUSTED {ex}"]), (b, "SYNCLEAN", [])):
        x.update(symbol=sym, flags=flags, reasons=[], rank=12, decision="HOLD", asof=asof.isoformat(),
                 corporate_actions={"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []},
                 triage_inputs={"rank": 12, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    ca, cb = a["components"]["price"]["close"], b["components"]["price"]["close"]
    sid = next(x["id"] for x in d["algo"]["strategies"] if x["side"] == "BUY")
    d["algo"].update(status="OK", subledgers_status={"status": "ok", "error": None}, subledgers=[{
        "strategy": sid, "status": "OK", "value_inr": 1000000.0, "cash_inr": 900000.0, "open_value_inr": 100000.0, "return_pct": 0.0, "notional_inr": 1000000.0,
        "open_positions": 1, "pending_orders": 0, "closed_trades": 0, "wins": 0, "losses": 0, "current_losing_streak": 0, "streak_level": "OK",
        "frozen_positions": [{"symbol": "SYNFROZEN", "code": "DATA_CHECK", "valued_at_close_of": ex, "reason": "SYNTHETIC demerger reason"}]}])
    srv, base = serve(json.dumps(d).encode("utf-8"))

    def load(page, rows, n):
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": ("type,id,name,quantity,avg_cost,buy_date\n" + "\n".join(rows) + "\n").encode()})
        page.wait_for_function(f"() => window.MM.state().holdings === {n}")

    # G352 / G353: VEDL bought before its demerger at twice the price, beside a clean lot 20% down
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={asof.isoformat()}#/portfolio", 1440, 900)
    load(page, [f"STOCK,VEDL,V,10,{2 * ca:.2f},{buy}", f"STOCK,SYNCLEAN,C,100,{cb / 0.8:.2f},{buy}"], 2)
    page.fill("#holdingsAsOf", asof.isoformat())
    show(page, "portfolio")
    cells = page.evaluate("Object.fromEntries(Array.from(document.querySelectorAll('#holdingsTable tbody tr')).map(r => [r.querySelector('a.sym').textContent, Array.from(r.cells).map(c => c.innerText.trim())]))")
    v, c = cells["VEDL"], cells["SYNCLEAN"]
    want(all("check by hand" in v[i] and not re.search(r"\d", v[i]) for i in (6, 7, 11, 12)), f"G353: VEDL P&L, P&L %, room to both stops: {[v[i] for i in (6, 7, 11, 12)]}")
    want("-20.00%" in c[7] and re.search(r"\d", c[11]), f"G353: the clean lot lost its numbers: {c[7]!r} {c[11]!r}")
    want(re.search(r"\d", v[5]), f"G353: the market value of VEDL is gone: {v[5]!r}")
    kpis = page.inner_text("#pfKpis")
    want("-20.00%" in kpis and "1 lot(s) to check by hand left out" in kpis, f"G353: totals {kpis!r}")
    lots, tri, goal = page.inner_text("#taxLotsOut"), page.inner_text("#triageTable"), page.inner_text("#goalTable")
    row = page.evaluate("Array.from(document.querySelectorAll('#taxLotsOut table')[0].querySelectorAll('tbody tr')).find(r => /VEDL/.test(r.innerText)).innerText")
    want("check by hand" in row and f"demerger {ex}" in row and "-" + f"{10 * ca:,.0f}" not in row, f"G352: tax lot row {row!r}")
    want("Sell all 100 SYNCLEAN" in lots and "Sell all 10 VEDL" not in lots, "G352: the harvest preview offers the false loss, or lost the real one")
    want("Left out: VEDL (check by hand" in lots, "G352: the preview does not say why VEDL is left out")
    want("-50.00%" not in tri + goal and "check by hand" in goal, "G353: triage or the after-cost check still shows the false loss")
    # G359
    show(page, "algo")
    txt = page.inner_text("#algoSubledgers")
    want("1 frozen: SYNFROZEN" in txt and "DATA_CHECK" in txt and "SYNTHETIC demerger reason" in txt and ex in txt, f"G359: {txt[:400]!r}")
    # G356: 13 months away, nothing left of this year's exemption
    prof = json.loads((SITE / "data" / "sample_profile_SYNTHETIC.json").read_text(encoding="utf-8"))
    prof["allocation"]["short_term_need"] = {"amount": 200000, "months": 13}
    prof["tax"]["ltcgExemptionRemaining"] = 0
    page.set_input_files("#profileFile", {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps(prof).encode()})
    page.wait_for_function("() => window.MM.state().profile_origin === 'USER'")
    show(page, "planner")
    y = asof.year + (1 if asof.month >= 4 else 0)
    if asof.month == 3:                                              # 13 months from March is April of the year after
        y += 1
    fy, plan, idle = f"FY {y}-{str(y + 1)[2:]}", page.inner_text("#planOut"), page.inner_text("#idleCashOut")
    want(f"of {fy}" in plan and "arbitrage 7% post-tax" in plan, f"G356: planner {plan[:500]!r}")
    want(f"The sale falls in {fy}" in idle and f"of {fy}" in idle, f"G356: idle cash {idle[-600:]!r}")
    want(not errors, f"errors {errors[:2]}")
    ctx.close(); srv.shutdown()

    # G355: the SAMPLE BUY rows with the switch-on rule MET; the same holdings file with and without a bad row
    d = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    d["synthetic"], d["switch_on"] = False, {"status": "MET", "tests": [{"id": i, "status": "MET"} for i in (1, 2, 3)]}
    d.pop("price_history", None)
    srv, base = serve(json.dumps(d).encode("utf-8"))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio", 1440, 900)
    page.set_input_files("#profileFile", str(SITE / "data" / "sample_profile_SYNTHETIC.json"))
    good = "STOCK,SMPL_DELTA,D,10,415,2026-07-01"
    for extra, held_back in (([], False), (["STOCK,SYNBAD,B,1O0,500,2026-07-01"], True)):
        load(page, [good] + extra, 1)
        page.wait_for_timeout(200)
        show(page, "today")
        got = page.evaluate("""() => ({plan: document.querySelector('#tlPortfolioCheck').innerText, sizes: document.querySelector('#tlBuy').innerText,
          tickets: Array.from(document.querySelectorAll('#tlTickets tbody tr')).filter(r => /BUY/.test(r.cells[0].innerText)).map(r => r.cells[1].innerText)})""")
        named = "line 3 (SYNBAD): quantity"
        want(got["tickets"], "G355: no BUY ticket on the page")
        want((named in got["plan"]) == held_back and all((named in x) == held_back for x in got["tickets"]) and (named in got["sizes"]) == held_back,
             f"G355: bad row {held_back}: {got['plan'][:300]!r} {got['tickets'][:1]}")
        want(not held_back or not re.search(r"\bshares\b.*Rs", got["tickets"][0]), f"G355: a quantity is still given: {got['tickets'][0]!r}")
        show(page, "portfolio")
    want(not errors, f"errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"job 2: {x}" for x in bad]
    return [f"false loss, skipped row, sale year, frozen paper position (G352, G353, G355, G356, G359): {'OK' if not bad else 'FAIL'}"]


def own_money_and_journal_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Batch I (G268, G269, G270; D178), SYNTHETIC lots and amounts only: the yearly return card (left-out and skipped rows named, the
    index line MISSING with its lot when a buy is outside the TRI file), the fee gap in rupees (10 / 20 years only after a typed
    rate), and the decision journal: pressed on Today, kept over a page change, saved as a CSV, read back in a new tab,
    compared on Performance. Every request stays a plain GET of a site file; nothing is stored in the browser."""
    bad: list[str] = []
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731
    d = json.loads(json.dumps(base_doc))
    asof = dt.date.fromisoformat(d["data_asof"])
    day = lambda n: (asof - dt.timedelta(days=n)).isoformat()        # noqa: E731
    a, b, c = [x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)) and isinstance(x.get("rank"), int)][:3]
    d["watchlist"] = [x for x in d["watchlist"] if x is a or x is b or x is c or x["symbol"] not in ("SYNA", "SYNB", "SYNDEM")]
    for x, sym, flags in ((a, "SYNA", []), (b, "SYNB", []), (c, "SYNDEM", [f"DEMERGER_ADJUSTED {day(30)}"])):
        x.update(symbol=sym, flags=flags, reasons=[], asof=asof.isoformat(), corporate_actions={"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []})
    d["price_history"] = {"dates": [day(n) for n in (9, 6, 5, 2, 0)], "closes": {"SYNA": [100, 100, 101, 104, 110], "SYNB": [200, 200, 198, 190, 180]}}
    d["mf_navs"] = [{"scheme_code": x, "scheme_name": x, "nav": 20.0, "nav_date": asof.isoformat(), "source": "TEST", "tracks": t, "stale": False} for x, t in (("150591", "NIFTY200 Momentum 30"), ("148703", "NIFTY200 Momentum 30"))]
    d["mf_review"] = None
    om = json.loads((SITE / "data" / "own_money.json").read_text(encoding="utf-8"))
    dates = [day(n) for n in range(900, 2, -1)]
    om["tri"] = {"status": "OK", "reason": None, "index": "NIFTY 50 TRI", "source": "SYNTHETIC", "first_date": dates[0], "last_date": dates[-1], "dates": dates, "values": [30000 + 10 * i for i in range(len(dates))]}
    for f in om["ter"]["funds"].values():
        if f["pct"] is not None:
            f["review_by"] = (asof + dt.timedelta(days=60)).isoformat()
    om["ter"]["funds"]["148703"].update(pct=None, asof=None, review_by=None)          # SYNTHETIC: a fund whose cost is not known
    t = d.setdefault("todays_list", {})
    row = json.loads(json.dumps((t.get("watch") or t.get("buy") or [{}])[0]))
    t["valid_from"], t["expert_called"] = day(0), []
    t["watch"] = [{**row, "symbol": s, "name": s, "blocked_by": ["REGIME_RISK_OFF"], "close": 100.0, "close_asof": asof.isoformat(), "label": "WATCH"} for s in ("SYNA", "SYNB")]
    srv, base = serve(json.dumps(d).encode("utf-8"))
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
    asked: list[tuple] = []

    def tab():
        page, errors = ctx.new_page(), []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: asked.append((r.method, r.url, r.post_data)))
        page.route("**/data/own_money.json", lambda r: r.fulfill(json=om))
        page.goto(f"{base}/index.html?today={asof.isoformat()}#/portfolio")
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        page.evaluate(OPEN_FOLDS_JS)
        return page, errors

    def load(page, rows, n, head="type,id,name,quantity,avg_cost,buy_date,dividends"):
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": (head + "\n" + "\n".join(rows) + "\n").encode()})
        page.wait_for_function(f"() => window.MM.state().holdings === {n}")
        page.wait_for_timeout(150)
    ca, cb, cc = (x["components"]["price"]["close"] for x in (a, b, c))
    page, errors = tab()
    want("appears after you load holdings" in page.inner_text("#ownMoneyOut"), "G268: no word on the empty card")
    base_rows = [f"STOCK,SYNA,A,10,{ca / 1.2:.2f},{day(400)},{day(100)}:55.5", f"STOCK,SYNB,B,10,{cb:.2f},{day(200)},", f"STOCK,SYNDEM,D,10,{2 * cc:.2f},{day(300)},", f"MF,150591,Fund,1000,15,{day(500)},",
                 "STOCK,SYNBAD,X,1O,5,2026-01-02,"]
    load(page, base_rows, 4)
    txt = page.inner_text("#ownMoneyOut")
    want(len(re.findall(r"-?\d+\.\d\d%", page.inner_text("#ownMoneyKpis"))) >= 2, f"G268: two yearly rates expected: {page.inner_text('#ownMoneyKpis')!r}")
    want("SYNDEM" in txt and "check by hand" in txt and "line 6 (SYNBAD): quantity" in txt, f"G268: left-out rows {txt!r}")
    want("Dividends counted for 1 of 3 lots" in txt and dates[-1] in txt, f"G268: dividends or the end of the TRI file {txt!r}")
    want("SYNDEM" not in page.inner_text("#ownMoneyKpis"), "G268: a left-out lot in the tiles")
    load(page, [f"STOCK,SYNA,A,10,{ca / 1.2:.2f},{day(400)},", f"STOCK,SYNB,B,10,{cb:.2f},{day(1)},"], 2)
    k, txt = page.inner_text("#ownMoneyKpis"), page.inner_text("#ownMoneyOut")
    want("MISSING" in k and "SYNB (" + day(1) + ")" in txt and "bought outside it" in txt and "Dividends not counted" in txt, f"G268: a buy after the TRI file: {k!r} {txt!r}")
    want(re.search(r"\d+\.\d\d%", k), "G268: my own rate must stay when only the index line is missing")
    # G269
    load(page, base_rows[:1] + [f"MF,150591,Fund,600,15,{day(500)},", f"MF,150591,Fund,400,15,{day(100)},", f"MF,148703,No TER,100,15,{day(500)},"], 4)
    show(page, "planner")
    fee = page.inner_text("#terCostOut")
    gap = om["ter"]["funds"]["150591"]["pct"] - min(f["pct"] for f in om["ter"]["funds"].values() if f["tracks"] == "NIFTY200 Momentum 30" and f["pct"] is not None)
    want(f"Rs {1000 * 20 * gap / 100:,.2f}" in fee and fee.count("150591") == 1, f"G269: one row per fund, {1000 * 20 * gap / 100:.2f} a year: {fee!r}")
    want("148703" in fee and "MISSING" in fee, f"G269: a fund without a TER {fee!r}")
    want("10 years" not in fee or "type a growth rate" in fee, f"G269: a long figure without a typed rate {fee!r}")
    page.fill("#terGrowth", "10")
    fee = page.inner_text("#terCostOut")
    want("your own assumption" in fee and fee != "" and len(re.findall(r"Rs [\d,]+\.\d\d", fee)) >= 3, f"G269: 10 / 20 years after typing 10%: {fee!r}")
    page.fill("#terGrowth", "abc" if page.get_attribute("#terGrowth", "type") != "number" else "99")
    want("your own assumption" not in page.inner_text("#terCostOut"), "G269: an unreadable rate still gives a figure")
    # G270: press, type, change the page, save
    show(page, "today")
    page.evaluate("document.querySelector('#tlWatchBox').open = true")
    want(page.locator("#tlWatch .jrb").count() == 6 and page.locator("#tlWatch .jrw").count() == 0, "G270: three buttons on each of the two rows")
    page.locator("#tlWatch .jr", has=page.locator("[aria-label*='SYNA']")).first.locator("[data-jd='taken']").click()
    page.locator("#tlWatch .jrw").first.fill('good trend, "small" size')
    page.locator("#tlWatch .jr", has=page.locator("[aria-label*='SYNB']")).first.locator("[data-jd='skipped']").click()
    want("2 decisions" in page.inner_text("#journalStatus") and "not saved" in page.inner_text("#journalStatus"), f"G270: {page.inner_text('#journalStatus')!r}")
    show(page, "rankings"); show(page, "today")
    page.evaluate("document.querySelector('#tlWatchBox').open = true")
    want(page.locator("#tlWatch .jrw").first.input_value() == 'good trend, "small" size' and page.locator("#tlWatch .jrb[aria-pressed='true']").count() == 2, "G270: lost over a page change")
    want(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), "G270: sideways scroll on a phone")
    with page.expect_download() as dl:
        page.click("#journalSave")
    csv_text = Path(dl.value.path()).read_text(encoding="utf-8")
    want(dl.value.suggested_filename == "decision_journal.csv" and csv_text.count("\n") == 3 and '"good trend, ""small"" size"' in csv_text, f"G270: {csv_text!r}")
    want("not saved" not in page.inner_text("#journalStatus"), "G270: still 'not saved' after saving")
    want(page.evaluate("localStorage.length + sessionStorage.length + document.cookie.length") == 0, "G270: something is stored in the browser (the memory switch is off)")
    # a new tab starts empty; the file brings the decisions back; older ones are compared with the closes
    page2, errors2 = tab()
    show(page2, "performance")
    want("No decisions" in page2.inner_text("#journalPerf"), "G270: a new tab is not empty")
    old = "".join(f"{day(6)},{s},WATCH,{x},,,,\n" for s, x in (("SYNA", "taken"), ("SYNB", "skipped")))
    show(page2, "today")
    page2.set_input_files("#journalFile", {"name": "decision_journal.csv", "mimeType": "text/csv", "buffer": (csv_text + old + "2026-13-01,SYNA,BUY,taken,,,,\n").encode()})
    page2.wait_for_function("() => window.MM.state().journal === 4")
    want("LINE_6_INVALID:list_date" in page2.inner_text("#journalStatus"), f"G270: the bad line is not named: {page2.inner_text('#journalStatus')!r}")
    show(page2, "performance")
    perf = page2.inner_text("#journalPerf")
    want("+10.00%" in perf and "-10.00%" in perf and "2 waiting" in perf, f"G270: taken vs skipped {perf!r}")
    want(not errors and not errors2, f"errors {errors[:2]} {errors2[:2]}")
    want(all(m == "GET" and p is None and u.startswith(base) for m, u, p in asked), "a request that is not a plain GET of the site")
    leaked = [u for _, u, _ in asked if re.search(r"SYN|taken|skipped|trend|journal|150591", u)]
    want(not leaked, f"private words in a request: {leaked[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"batch I: {x}" for x in bad]
    return [f"own yearly return, fee gap, decision journal (G268, G269, G270): {'OK' if not bad else 'FAIL'}"]


# G248 (DH-4, D131): the setup-grade chip each BUY row must show for the grade the file gives it - the chip's
# label start and colour class (A+ / B / WATCH / INCOMPLETE, website/assets/wealth_core.js setupGradeView).
GRADE_CHIP = {"A+": ("Grade A+", "grade-aplus"), "B": ("Grade B (", "grade-b"), "WATCH": ("Grade WATCH (", "grade-watch"),
              "INCOMPLETE": ("Grade INCOMPLETE - ", "grade-incomplete")}


def check_b8_pages(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Batch B8 part 2 (AS-55, 60, 65, 66, 67, 70, 71): small display faults of the pages. SYNTHETIC rows and profile only."""
    bad: list[str] = []
    profile = json.loads((SITE / "data" / "sample_profile_SYNTHETIC.json").read_text(encoding="utf-8"))
    sample = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    asof = dt.date.fromisoformat(base_doc["data_asof"])
    old, new = (asof - dt.timedelta(days=200)).isoformat(), (asof - dt.timedelta(days=10)).isoformat()
    d = json.loads(json.dumps(base_doc))
    d["price_history"], d["peak_staircase"], d["red_flags"] = None, None, []
    w = next(x for x in d["watchlist"] if isinstance((x.get("components") or {}).get("price", {}).get("close"), (int, float)) and isinstance(x.get("rank"), int))
    sym, c = w["symbol"], w["components"]["price"]["close"]
    w.update(flags=[], reasons=[], rank=5, decision="HOLD", asof=asof.isoformat(), corporate_actions={"checked_from": "2021-01-01", "checked_to": asof.isoformat(), "events": []},
             triage_inputs={"rank": 5, "below_200dma": False, "return_12m_pct": 5.0, "red_flags": []})
    fund = next(n for n in d["mf_navs"] if n.get("nav"))
    d["red_flags_unresolved"] = [{"company_text": x, "type": "fraud", "would_be_level": "SUSPECTED", "refs": ["SYNTHETIC p.1"], "summary": "SYNTHETIC"}
                                 for x in ("Tata", "Tata Motors Finance", "Tata Motors Ltd", "Bajaj Finance Services", "Oil India Limited", "Reliance", "Reliance Power", "Reliance Enterprises Ltd", "Reliance Industries Limited", "Hindustan")]
    d["surveillance_series"] = [{"symbol": "ZZOUT", "series": "BZ"}]
    d["red_flags"] = [{"symbol": "ZZOUT", "level": "CONFIRMED", "type": "fraud", "summary": "SYNTHETIC confirmed flag", "evidence": [], "effect": "SELL at the next open"}]
    sig = {"strategy": "donchian_55", "strategy_name": "SYNTHETIC", "side": "BUY", "signal_at": asof.isoformat(), "reference_close": 100.0, "entry_rule": "at next open",
           "stop_loss": 95.0, "risk_per_share": 5.0, "risk_pct_of_close": 5.0, "reasons": [], "source": "SYNTHETIC"}
    d["algo"].update(status="OK", exit_not_checked=[], open_signals=[], signals=[
        dict(sig, symbol="SYNA", status="ACTIVE", actionable=True, blocked_by=[]), dict(sig, symbol="SYNB", status="INFORMATION_ONLY", actionable=False, blocked_by=[]),
        dict(sig, symbol="SYNC", status="ACTIVE", actionable=False, blocked_by=["UNIVERSE_REMOVED_PENDING_REVIEW"]),
        dict(sig, symbol="ZZOUT", strategy="trend_break", side="EXIT", status="ACTIVE", actionable=False, blocked_by=[], risk_per_share=None, stop_loss=None)])
    d["performance"] = {"asof": asof.isoformat(), "start_date": old, "period_months": 6, "verdict": "MODEL_BETTER", "too_early": True, "note": "SYNTHETIC",
                        "model_portfolio": {"label": "SYNTHETIC model", "return_pct_post_tax": 9.0}, "index_fund": {"label": "SYNTHETIC fund", "return_pct_post_tax": 6.0},
                        "series": [{"date": old, "model": 108.0, "index_fund": 105.0}, {"date": asof.isoformat(), "model": 109.0, "index_fund": 106.0}]}
    buy_doc = json.loads(json.dumps(d))
    d["switch_on"] = {"status": "MET", "tests": [{"id": i, "status": "MET"} for i in (1, 2, 3)]}      # audit 1 (P10-2): no algo quantity without it
    buy_doc["todays_list"], buy_doc["switch_on"] = sample["todays_list"], {"status": "NOT_MET"}
    served = [serve(json.dumps(x).encode("utf-8")) for x in (d, buy_doc)]
    base, buy_base = served[0][1], served[1][1]
    want = lambda ok, what: None if ok else bad.append(what)         # noqa: E731

    def csv(*rows):
        return ("type,id,name,quantity,avg_cost,buy_date,account\n" + "\n".join(",".join(str(x) for x in r) for r in rows) + "\n").encode()

    def visit(page_name, holdings=None, prof=None, w_=1440, at=None):
        ctx, page, errors = open_page(browser, f"{at or base}/index.html?today={asof.isoformat()}#/portfolio", w_, 900)
        if holdings:
            page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": csv(*holdings)})
            page.wait_for_function(f"() => window.MM.state().holdings === {len(holdings)}")
            page.fill("#holdingsAsOf", asof.isoformat())
        if prof is not None:
            page.set_input_files("#profileFile", {"name": "p.json", "mimeType": "application/json", "buffer": json.dumps(prof).encode()})
            page.wait_for_function("() => window.MM.state().profile_origin === 'USER'")
        show(page, page_name)
        return ctx, page, errors

    # AS-55: a held stock whose cost cannot be read -> the size cell says so, as the ticket does
    ctx, page, errors = visit("today")
    got = json.loads(page.evaluate("""c => window.MM.today.planAndTickets(null, c)""", {"buy": [{"symbol": "SYNA", "close": 100}], "rules": d["sell_rules"], "today": asof.isoformat(),
                     "sizing": {"capital": 100000, "risk_pct": 1, "d22d_cap_pct": 10}, "switch_on": {"status": "MET", "tests": [{"id": i, "status": "MET"} for i in (1, 2, 3)]}, "held_rows": [{"type": "STOCK", "id": "HELDX", "quantity": 5, "avg_cost": None}]}))[0]
    want(got["ticket_quantity"] is None and "HELDX" in got["cell"] and "No quantity" in got["cell"], f"AS-55: ticket {got['ticket_quantity']}, size cell {got['cell'][:200]!r}")
    # AS-70: the stock page of a stock outside the list still shows its algo exit, news card, series and red flag
    ctx.close()
    ctx, page, errors = visit("today", [("STOCK", "ZZOUT", "Z", 10, 100, old, "")])
    pill = page.evaluate("(Array.from(document.querySelectorAll('#todayHoldingAlerts li')).find(l => l.innerText.includes('series BZ')) || document.body).querySelector('.pill').dataset.term")
    want(pill == "code_surveillance_series", f"AS-70: the surveillance alert's help is {pill}")
    page.evaluate("location.hash = '#/stock/ZZOUT'")
    page.wait_for_function("() => document.querySelector('#stockSub').innerText.includes('ZZOUT')")
    txt = page.inner_text("#stockBody")
    for x in ("EXIT", "series BZ", "SYNTHETIC confirmed flag", "News on this stock"):
        want(x in txt, f"AS-70: the page of a stock outside the list does not show {x!r}: {txt[:200]!r}")
    page.evaluate("location.hash = '#/stock/ZZQQXX'")
    page.wait_for_function("() => document.querySelector('#stockSub').innerText.includes('ZZQQXX')")
    want("not mean all clear" in page.inner_text("#stockBody"), "AS-70: no 'not all clear' line for a stock outside the list without a signal")
    # AS-70: no holding has a price -> the P&L is not known, never Rs 0
    show(page, "portfolio")
    kpis = page.inner_text("#pfKpis")
    want("Rs 0" not in kpis and "n/a" in kpis, f"AS-70: P&L tiles without a price: {kpis!r}")
    want(not errors, f"errors {errors[:2]}")
    ctx.close()

    # AS-60: one DP charge per demat account, and none again where a SELL ticket of the same demat already has it
    p10 = dict(profile, broker={"dp_charge_inr": 10})
    units = lambda pct, q: q * c * (100 - pct) / pct / fund["nav"]        # noqa: E731
    mf = lambda pct, q: ("MF", fund["scheme_code"], "Fund", f"{units(pct, q):.3f}", fund["nav"], "2024-01-01", "")    # noqa: E731
    lots = lambda *xs: [("STOCK", sym, "X", q, f"{m * c:.2f}", b, a) for q, m, b, a in xs]     # noqa: E731
    cases = {  # rows, wanted DP charge on each ticket (SELL, then TRIM)
        "trim from two demats": (lots((100, 1, old, "A"), (900, 1, new, "B")) + [mf(50, 1000)], [("SELL (trim)", "DP 20.00")]),
        "trim from one demat": (lots((400, 1, old, "A"), (600, 1, new, "A")) + [mf(50, 1000)], [("SELL (trim)", "DP 10.00")]),
        "one demat spelled in two ways": (lots((100, 1, old, "Demat-1"), (900, 1, new, "demat-1")) + [mf(50, 1000)], [("SELL (trim)", "DP 10.00")]),
        "sell in A, trim from A and B": (lots((500, 1, old, "A"), (50, 1.5, new, "A"), (450, 1, old, "B")) + [mf(80, 1000)], [("SELL", "DP 10.00"), ("SELL (trim)", "DP 10.00")]),
        "sell and trim in one demat": (lots((900, 1, old, "A"), (50, 1.5, new, "A")) + [mf(50, 950)], [("SELL", "DP 10.00"), ("SELL (trim)", "DP 0.00")]),
    }
    for name, (rows, exp) in cases.items():
        ctx, page, errors = visit("today", rows, p10)
        got = page.evaluate("Array.from(document.querySelectorAll('#tlTickets tbody tr')).map(r => [r.cells[0].innerText.trim(), r.cells[4].innerText])")
        want([g[0].split(f" {sym}")[0] for g in got] == [e[0] for e in exp] and all(e[1] in g[1] for g, e in zip(got, exp)), f"AS-60 {name}: wanted {exp}, got {got}")
        want(not errors, f"AS-60 {name}: errors {errors[:2]}")
        ctx.close()

    # AS-65: only the named company, never a group name
    names = ("Tata Motors", "Tata Consultancy Services", "Bajaj Finance", "Oil India", "Reliance Industries Ltd", "Hindustan Unilever")
    ctx, page, errors = visit("today", [("STOCK", "RELIANCE" if n.startswith("Reliance") else f"SYNH{i}", n, 1, 100, old, "") for i, n in enumerate(names)])
    got = dict(page.evaluate("""Array.from(document.querySelectorAll('#page-today table.data tbody tr')).map(r => [r.querySelector('b').innerText, (r.querySelector('.flag-confirmed') || {innerText: ''}).innerText])"""))
    exp = {"Tata": "", "Tata Motors Finance": "", "Tata Motors Ltd": "SYNH0", "Bajaj Finance Services": "", "Oil India Limited": "SYNH3", "Reliance": "RELIANCE", "Reliance Power": "", "Reliance Enterprises Ltd": "", "Reliance Industries Limited": "RELIANCE", "Hindustan": ""}
    for k, v in exp.items():
        want(k in got and (got[k].endswith(v) if v else got[k] == ""), f"AS-65: {k!r} -> {got.get(k)!r}, wanted {v or 'no match'!r}")
    ctx.close()

    # AS-66: the 100 line is inside the chart; AS-70: the real evidence file is marked REAL in Sample only mode
    ctx, page, errors = visit("performance")
    y = page.evaluate("Number(document.querySelector('#perfChart svg line.axis').getAttribute('y1'))")
    want(34 <= y <= 206, f"AS-66: the 100 line is drawn at y = {y} (the plot is 34 to 206)")
    set_mode(page, "sample")
    page.wait_for_selector("#perfEvidence table")
    want(page.locator("#perfEvidence .badge.real").count() == 1, "AS-70: performance evidence has no REAL badge in Sample only mode")
    ctx.close()

    # AS-67: a profile file that is not a JSON object is refused and the old profile stays
    ctx, page, errors = visit("planner", None, profile)
    before = page.inner_text("#planOut")
    for text in ("null", "[]", '"x"', "5", "{"):
        page.set_input_files("#profileFile2", {"name": "p.json", "mimeType": "application/json", "buffer": text.encode()})
        page.wait_for_timeout(120)
        msg = page.inner_text("#loadStatus2")
        want("not" in msg and "kept" in msg and page.inner_text("#planOut") == before, f"AS-67: a profile file with {text} -> {msg!r}")
    # AS-70: the tax inputs name every profile field that is used; a typed 0 is refused, not replaced by another amount
    tax = page.inner_text("#taxOut")
    for x in ("Surcharge", "Booked this FY", "30,000", "Losses carried forward"):
        want(x in tax, f"AS-70: the tax inputs do not show {x!r}: {tax!r}")
    for x in ("0", "-5"):
        page.fill("#idleAmount", x)
        want("above 0" in page.inner_text("#idleCashOut") and "2,00,000" not in page.inner_text("#idleCashOut"), f"AS-70: idle amount {x} -> {page.inner_text('#idleCashOut')[:120]!r}")
    page.fill("#idleAmount", "50000")
    page.fill("#idleDays", "0")
    want("above 0" in page.inner_text("#idleCashOut"), f"AS-70: idle days 0 -> {page.inner_text('#idleCashOut')[:120]!r}")
    # AS-70: only actionable BUY rows are tickets; the block code of a stock that left the index is readable
    show(page, "algo")
    page.select_option("#algoFilter", "all")
    exp_txt, sigs = page.inner_text("#algoExposure"), page.inner_text("#algoSignals")
    want("1 entry signal(s)" in exp_txt and "2 other" in exp_txt, f"AS-70: ticket exposure {exp_txt!r}")
    chip = page.evaluate("(Array.from(document.querySelectorAll('#algoSignals .pill.code')).find(e => /UNIVERSE_REMOVED|Nifty 500/.test(e.innerText)) || {dataset: {}}).dataset.term")
    want("left the Nifty 500 list" in sigs and chip == "code_universe_removed_pending_review", f"AS-70: block code of a removed stock: {chip}")
    want(not errors, f"errors {errors[:2]}")
    ctx.close()

    # AS-70: every lot names its demat and holding on a phone; the two unused exemptions are explained
    ctx, page, errors = visit("portfolio", lots((10, 1, old, "A"), (10, 1, new, "A")), profile, 390)
    cells = page.evaluate("Array.from(document.querySelectorAll('#taxLotsOut table')[0].querySelectorAll('tbody tr')).map(r => [r.cells[0].innerText.trim(), r.cells[1].innerText.trim()])")
    want(cells == [["A", sym]] * 2, f"AS-70: tax lots on a phone: {cells}")
    want("two figures can differ" in page.inner_text("#goalTable"), "AS-70: the goal table does not say why its unused exemption can differ")
    ctx.close()

    # AS-70: no profile and the switch-on rule not MET -> the size cell gives the D39 text, no share of capital
    ctx, page, errors = visit("today", at=buy_base)
    size = page.evaluate("(document.querySelector('#tlBuy tbody tr') || {cells: []}).cells[3]?.innerText || ''")
    want("model only" in size.lower() and "equal weight" not in size, f"AS-70: size cell without a profile, switch-on NOT_MET: {size!r}")
    # AS-71: the month dots have a style: full = blue, a partial or early month = hollow
    page.evaluate("""() => { const b = document.createElement('div'); b.id = 'b8svg'; document.body.appendChild(b);
      b.innerHTML = window.MM.today.monthlyChart({symbol: 'S'}, {month_end: null, history: {dates: ['2026-10-30', '2026-11-30', '2026-12-10'], closes: {S: [1, 2, 3]}}}); }""")
    dots = page.evaluate("Array.from(document.querySelectorAll('#b8svg circle')).map(e => { const s = getComputedStyle(e); return [s.fill, s.stroke]; })")
    want(dots[:2] == [["rgb(36, 72, 245)", "none"]] * 2 and dots[2:] == [["rgb(255, 255, 255)", "rgb(36, 72, 245)"]], f"AS-71: dots {dots}")
    want(not errors, f"errors {errors[:2]}")
    ctx.close()

    # AS-70: the help texts did not load -> a visible note
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    page.route("**/data/glossary.json", lambda r: r.abort())
    page.goto(f"{base}/index.html?today={asof.isoformat()}#/today")
    page.wait_for_selector("body[data-ready='1']", timeout=15000)
    want("Help texts not loaded" in page.inner_text("#banners"), "AS-70: no note when the help texts did not load")
    ctx.close()
    for s, _ in served:
        s.shutdown()
    problems += [f"B8 pages: {b}" for b in bad]
    return [f"small display faults of the pages (AS-55, 60, 65, 66, 67, 70, 71): {'OK' if not bad else 'FAIL'}"]


def grade_chip_problems(chip: dict | None, row: dict) -> list[str]:
    """G248: what is wrong with one BUY row's grade chip against the row's setup_grade in the file ([] = right).
    A row without a grade in the file must show no chip; a row with one must show the chip with its label, class,
    glossary term and the 'Information only' title (the grade never changes the list, D131)."""
    g = (row.get("setup_grade") or {}).get("grade") if isinstance(row.get("setup_grade"), dict) else None
    if g not in GRADE_CHIP:
        return [] if chip is None else [f"shows a grade chip ({chip.get('text')!r}) but the file has no grade"]
    if chip is None:
        return [f"lacks the grade chip for grade {g}"]
    start, cls = GRADE_CHIP[g]
    bad = []
    if not chip.get("text", "").startswith(start):
        bad.append(f"grade chip reads {chip.get('text')!r}, expected it to start {start!r}")
    if cls not in chip.get("cls", "").split():
        bad.append(f"grade chip class {chip.get('cls')!r} lacks {cls}")
    if (g == "WATCH") != ("badpill" in chip.get("cls", "").split()):
        bad.append(f"grade chip {g}: the warning colour is {'missing' if g == 'WATCH' else 'wrong'}")
    want_term = "grade_incomplete" if g == "INCOMPLETE" else "setup_grade"
    if chip.get("term") != want_term:
        bad.append(f"grade chip term {chip.get('term')!r}, expected {want_term}")
    if "Information only" not in chip.get("title", ""):
        bad.append("grade chip title lacks 'Information only'")
    return bad


def buy_row_helper_scenario(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """SW-3c (G146, G215, G221, DH-3): the served file with the SAMPLE BUY rows, the SAMPLE month_end_closes and an
    injected case_against_fault. Every BUY row must show the chart link, NSE's quote link, the GTT numbers, its
    sector-trend chip and its setup-grade chip matching the file's grade (G248); the 'not checked today' line names the faulted symbol; Stock detail of a BUY stock has the
    daily / monthly switch and its monthly view draws the 5-year view from month_end_closes. SAMPLE / SYNTHETIC only."""
    sample = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    doc = json.loads(json.dumps(base_doc))
    t = json.loads(json.dumps(sample["todays_list"]))
    if not t.get("buy"):
        return ["BUY-row helpers: SAMPLE has no BUY row - skipped"]
    fault_sym = t["buy"][0]["symbol"]
    # D196: a stock with two weak checks is no Buy, so no SAMPLE BUY row has the grade WATCH; the chip is checked with one put in
    t["buy"][1]["setup_grade"] = next(r["setup_grade"] for r in t["watch"] if (r.get("setup_grade") or {}).get("grade") == "WATCH")
    t["buy"][0].pop("case_against", None)
    t["case_against_fault"] = {"reason": "ROW_FAILED", "error": "KeyError", "symbols": [fault_sym],
                               "note": "Case against: not checked today for the BUY rows named - the step faulted on them "
                                       "(the list itself is unchanged; G221)."}
    doc["todays_list"] = t
    doc["month_end_closes"] = sample.get("month_end_closes")
    have = {w.get("symbol") for w in doc.get("watchlist") or []}
    doc["watchlist"] = (doc.get("watchlist") or []) + [w for w in sample.get("watchlist") or [] if w.get("symbol") not in have]
    srv, base = serve(json.dumps(doc).encode("utf-8"))
    bad = []
    for (w, h) in VIEWPORTS:
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today", w, h)
        page.wait_for_timeout(150)
        rows = page.evaluate(BUY_ROW_JS)
        if [r["sym"] for r in rows] != [r["symbol"] for r in t["buy"]]:
            bad.append(f"{w}: BUY rows on screen {[r['sym'] for r in rows][:4]} differ from the file")
        for r in rows:
            # NSE's quote link only for a real symbol: nseQuoteUrl gives none for a SAMPLE symbol (SMPL_), so a
            # SAMPLE row must show NO NSE link (never a link to a made-up symbol) and a real row must show one.
            sample_sym = str(r["sym"]).startswith("SMPL_")
            miss = [k for k in ("chart", "gtt", "chip") if not r[k]] + ([] if sample_sym or r["nse"] else ["nse"])
            if miss:
                bad.append(f"{w}: BUY row {r['sym']} lacks {miss}")
            if sample_sym and r["nse"]:
                bad.append(f"{w}: SAMPLE BUY row {r['sym']} shows an NSE quote link to a made-up symbol")
        for r, fr in zip(rows, t["buy"]):     # G248: the grade chip matches the file's grade on every row
            bad += [f"{w}: BUY row {r['sym']} {p}" for p in grade_chip_problems(r.get("grade"), fr)]
        seen = sorted({(fr.get("setup_grade") or {}).get("grade") for fr in t["buy"]} & set(GRADE_CHIP))      # one is put in above (D196)
        if seen != sorted(GRADE_CHIP):
            bad.append(f"{w}: SAMPLE BUY rows cover grades {seen}, not all four {sorted(GRADE_CHIP)} (G248)")
        fault = page.evaluate("(document.getElementById('tlCaseFault') || {}).innerText || ''")
        if "not checked today" not in fault or fault_sym not in fault:
            bad.append(f"{w}: the case-against fault line is missing or does not name {fault_sym}")
        me_syms = sorted(((doc.get("month_end_closes") or {}).get("symbols") or {}))
        if me_syms:
            page.evaluate(f"location.hash = '#/stock/{me_syms[0]}'")
            page.wait_for_function("() => document.querySelector('#page-stock').classList.contains('active')")
            page.wait_for_timeout(150)
            if not page.query_selector('[data-chartview="monthly"]') or not page.query_selector('[data-chartview="daily"]'):
                bad.append(f"{w}: Stock detail of {me_syms[0]} has no daily / monthly switch")
            else:
                page.click('[data-chartview="monthly"]')
                page.wait_for_timeout(150)
                note = page.evaluate("(document.getElementById('monthEndNote') || {}).innerText || ''")
                if "month-end closes" not in note or not page.query_selector("#stockBody svg.chart"):
                    bad.append(f"{w}: the monthly view of {me_syms[0]} is not drawn from month_end_closes")
                page.click('[data-chartview="daily"]')
        sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        if sw > cw:
            bad.append(f"{w}: the page scrolls sideways ({sw}/{cw})")
        if errors:
            bad.append(f"{w}: console errors {errors[:2]}")
        ctx.close()
    srv.shutdown()
    problems += [f"buy-row helpers: {b}" for b in bad]
    return [f"BUY-row helpers (links, GTT numbers, sector chip, grade chip, monthly switch, G221 line; {len(t['buy'])} SAMPLE rows): {'OK' if not bad else 'FAIL'}"]

LIST_DOM_JS = """() => {
  const card = document.getElementById('todaysList'), page = document.getElementById('page-today');
  // UI-1: the cards of the full page stand in #todayBehind, under the plain first view
  const cards = Array.from(page.querySelector('#todayBehind').querySelectorAll(':scope > .card, :scope > .kpis, :scope > .twocol'));
  const syms = sel => Array.from(document.querySelectorAll(sel + ' tbody tr')).filter(tr => !tr.closest('#tlExperts')).map(tr => (tr.querySelector('a.sym') || {}).textContent || '');   // SW-3c: expert-called rows have their own group
  const links = Array.from(card.querySelectorAll('a[href]')).map(a => a.getAttribute('href'));
  return {
    first: cards[0] === card,
    buy: syms('#tlBuy'), watch: syms('#tlWatch'), own: syms('#tlOwn'),
    verdicts: Array.from(document.querySelectorAll('#tlOwn tbody tr')).map(tr => [(tr.querySelector('a.sym') || {}).textContent || '', (p => p ? p.childNodes[0].textContent.trim() : '')(tr.querySelector('[class*="verdict-"]')), tr.cells[2].innerText]),
    watchN: document.getElementById('tlWatchN').textContent,
    text: card.innerText,
    // DH-2 (Jay's S3, D85): the NSE quote link of a stock (opens in a new tab, never an order control) is allowed;
    // any other outside link in the card is still a problem.
    outsideLinks: links.filter(h => !h.startsWith('#/') && !h.startsWith('https://www.nseindia.com/get-quotes/equity?symbol=')),
    buttons: Array.from(card.querySelectorAll('button:not(.ibtn)')).map(b => b.textContent.trim()),
    forms: card.querySelectorAll('form, input, select, textarea').length,
    sampleBadges: Array.from(card.querySelectorAll('.badge.sample')).filter(e => e.getClientRects().length).length,
    notPublished: !!document.getElementById('tlNotPublished'),
    groups: Object.fromEntries(['tlGroupRank', 'tlGroupNotGood', 'tlGroupWatchMonday', 'tlGroupWatchOther'].map(id => { const h = document.getElementById(id); if (!h) return [id, null];
      const tbl = h.nextElementSibling && h.nextElementSibling.classList.contains('tlgroupnote') ? h.nextElementSibling.nextElementSibling : h.nextElementSibling;
      return [id, { text: h.innerText, term: (h.querySelector('[data-term]') || { dataset: {} }).dataset.term || '', help: !!h.querySelector('.ibtn, [data-term]'),
        note: h.nextElementSibling && h.nextElementSibling.classList.contains('tlgroupnote') ? h.nextElementSibling.innerText : '',
        rows: tbl ? Array.from(tbl.querySelectorAll('tbody tr')).map(tr => (tr.querySelector('a.sym') || {}).textContent || '') : [] }]; })),
    pills: Array.from(document.querySelectorAll('#tlBuy tbody tr, #tlWatch tbody tr')).filter(tr => !tr.closest('#tlExperts')).map(tr => tr.querySelectorAll('.pill.check').length),
    notWeekly: !!document.getElementById('tlNotWeekly'),
    newsBanner: !!document.getElementById('tlNewsBanner'), blocked: !!document.getElementById('tlBlocked'),
  };
}"""
GROUP_TERMS = {"tlGroupRank": "todays_group_rank", "tlGroupNotGood": "not_good_enough", "tlGroupWatchOther": "todays_watch"}


def list_groups_expected(t: dict) -> dict:
    """The groups the Today's list card must show (batch 6A, BL-2): the rank model candidates (BUY); in the WATCH box the stocks
    that are not good enough (D196) first, then the rest. Row order inside a group is the file's."""
    ng = [r["symbol"] for r in t["watch"] if r.get("not_good_enough")]
    return {"tlGroupRank": [r["symbol"] for r in t["buy"]] if t["buy"] else None,
            "tlGroupNotGood": ng or None,
            "tlGroupWatchOther": ([r["symbol"] for r in t["watch"] if r["symbol"] not in ng] or None) if ng else None}


def watch_order_expected(t: dict) -> list[str]:
    e = list_groups_expected(t)
    return (e["tlGroupNotGood"] or []) + (e["tlGroupWatchOther"] or []) or [r["symbol"] for r in t["watch"]]


def list_group_problems(d: dict, t: dict) -> list[str]:
    bad = []
    want = list_groups_expected(t)
    for gid, rows in want.items():
        g = d["groups"].get(gid)
        if rows is None:
            if g is not None:
                bad.append(f"group {gid} is shown although it has no row")
            continue
        if g is None:
            bad.append(f"group {gid} is not shown ({len(rows)} row(s) in the file)")
            continue
        if g["rows"] != rows:
            bad.append(f"group {gid}: rows on screen {g['rows'][:4]} differ from the file {rows[:4]}")
        if g["term"] != GROUP_TERMS[gid] or f"({len(rows)})" not in g["text"]:
            bad.append(f"group {gid}: heading '{g['text']}' needs its glossary term {GROUP_TERMS[gid]} and the row count")
    if any(n != 8 for n in d["pills"]):
        bad.append(f"a list row does not show its 8 'Checks passed' pills: {d['pills'][:6]}")
    if (t.get("weekly_check") is False) != d["notWeekly"] and t.get("buy_status") != "BLOCKED":
        bad.append("the line about the paper portfolio does not match the file's weekly_check")
    return bad


ORDER_WORDS = re.compile(r"place order|buy now|sell now|order ticket|add to basket|kite|zerodha|groww|upstox|broker login", re.I)


def todays_list_scenarios(browser, base_doc: dict, problems: list[str]) -> list[str]:
    """Audit batch 5: Today's list on the Today page (docstring at the top). One summary line per scenario."""
    out = []
    has_list = isinstance(base_doc.get("todays_list"), dict)

    def served(doc):
        return serve(json.dumps(doc).encode("utf-8"))

    def copy(doc):
        return json.loads(json.dumps(doc))

    # (d) the served file's own list, on phone and desktop sizes
    if has_list:
        t = base_doc["todays_list"]
        srv, base = served(base_doc)
        bad = []
        for (w, h) in VIEWPORTS:
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today", w, h)
            page.wait_for_timeout(150)
            d = page.evaluate(LIST_DOM_JS)
            if not d["first"]:
                bad.append(f"{w}: Today's list is not the first card on Today")
            if d["buy"] != [r["symbol"] for r in t["buy"]]:
                bad.append(f"{w}: BUY rows on screen {d['buy'][:5]} differ from the file {[r['symbol'] for r in t['buy']][:5]}")
            page.evaluate("document.getElementById('tlWatchBox').open = true")
            d2 = page.evaluate(LIST_DOM_JS)
            if d2["watch"] != watch_order_expected(t) or d["watchN"] != str(len(t["watch"])):
                bad.append(f"{w}: WATCH rows on screen differ from the file (not good enough first, then the rest, each in file order)")
            bad += [f"{w}: {b}" for b in list_group_problems(d2, t)]
            want = LIST_TEXT + [LIVE_NOTE.format(close=base_doc["data_asof"])] if t["buy"] else LIST_TEXT[1:]
            if not (t["buy"] or t["watch"]):
                want = [x for x in want if x != "checks passed"]
            lacking = [x for x in want if x not in d2["text"]]
            if lacking:
                bad.append(f"{w}: text not shown {lacking}")
            for r in t["watch"][:3]:
                if not all(c in d2["text"] for c in r["blocked_by"]):
                    bad.append(f"{w}: blocking codes of {r['symbol']} not shown")
            if d["outsideLinks"] or d["forms"] or ORDER_WORDS.search(d2["text"]) or any(not (b.startswith(("BUY (", "WATCH (", "Your holdings", "What the labels mean")) or b in ("Copy", "Taken", "Skipped", "Changed")) for b in d["buttons"]):   # "Copy" = ticket numbers to the clipboard; the other three = the decision journal (G270), a note in the tab: never an order
                bad.append(f"{w}: an order control or outside link in the card (links {d['outsideLinks']}, buttons {d['buttons']}, form fields {d['forms']})")
            if d["sampleBadges"] or d["notPublished"]:
                bad.append(f"{w}: SAMPLE badge or 'not published' although the file has the list")
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            if sw > cw:
                bad.append(f"{w}: the page scrolls sideways ({sw}/{cw})")
            if errors:
                bad.append(f"{w}: console errors {errors[:2]}")
            ctx.close()
        srv.shutdown()
        problems += [f"todays-list: {b}" for b in bad]
        out.append(f"Today's list, served file ({len(t['buy'])} BUY, {len(t['watch'])} WATCH, news {t['news_status']['overall']}): {'OK' if not bad else 'FAIL'}")

    # (e) the REAL committed file as written before batch 5 (the three sections removed): "not published yet",
    #     never SAMPLE; holdings verdicts are still worked out in the tab; nothing is sent anywhere
    real = json.loads((SITE / "data" / "latest.json").read_text(encoding="utf-8"))
    for k in LIST_SECTIONS:
        real.pop(k, None)
        real.pop(k + "_reason", None)
    rows = [w for w in real["watchlist"] if isinstance((w.get("components") or {}).get("price", {}).get("close"), (int, float))]
    top = [w for w in rows if isinstance(w.get("rank"), int) and w["rank"] <= 5][:2]
    far = [w for w in rows if isinstance(w.get("rank"), int) and w["rank"] > (real.get("model") or {}).get("hold_rank", 40) + 20][:1]
    lines = ["type,id,name,quantity,avg_cost,buy_date"] + [
        f"STOCK,{w['symbol']},{str(w.get('name') or w['symbol']).replace(',', ' ')},10,{w['components']['price']['close']},2026-11-02" for w in top + far]
    srv, base = served(real)
    bad = []
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={real['data_asof']}#/today")
    methods = []
    page.on("request", lambda r: methods.append((r.method, r.url, r.post_data)))
    d = page.evaluate(LIST_DOM_JS)
    text = show(page, "today")
    if not d["notPublished"] or NOT_PUBLISHED not in d["text"]:
        bad.append("'Today's list not published yet' is not shown")
    if 'has no "todays_list" section' not in d["text"]:
        bad.append("the reason for the missing list is not shown")
    if d["buy"] or d["watch"] or d["sampleBadges"] or visible_sample_badges(page, "today") or re.search(r"SMPL_|SAMPLE DATA|\(sample", text):
        bad.append("SAMPLE rows, badge or text shown for the missing list")
    if "todays_list" not in page.evaluate("document.getElementById('sampleStripText').textContent"):
        bad.append("the top strip does not name todays_list as not available today")
    page.evaluate("location.hash = '#/portfolio'")
    page.set_input_files("#holdingsFile", {"name": "holdings.csv", "mimeType": "text/csv", "buffer": "\n".join(lines).encode("utf-8")})
    page.wait_for_function(f"() => window.MM.state().holdings === {len(lines) - 1}", timeout=10000)
    show(page, "today")
    d = page.evaluate(LIST_DOM_JS)
    if sorted(d["own"]) != sorted(w["symbol"] for w in top + far):
        bad.append(f"holdings verdicts not shown without the list: {d['own']}")
    # P12-2 (D250): on a day in the week only a rank sell of the last weekly check (weekly_ranks) may stand
    chk, limit = real.get("weekly_ranks") or {}, (real.get("sell_rules") or {}).get("hold_rank", 40)
    kept = {x for x, n in (chk.get("ranks") or {}).items() if n > limit} | set(chk.get("no_rank") or [])
    if any(v[1].strip() == "SELL" and v[0] not in kept for v in d["verdicts"]) and not (real["pipeline_status"]["sources"].get("engine_mode") or {}).get("weekly_check"):
        bad.append(f"a SELL verdict from a daily rank or with no rule: {d['verdicts']}")
    sent = [m for m in methods if m[0] != "GET" or m[2] or not m[1].startswith(base)]
    if sent:
        bad.append(f"a request that could carry data left the tab: {sent[:2]}")
    if errors:
        bad.append(f"console errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"real-file-without-list: {b}" for b in bad]
    out.append(f"real website/data/latest.json without the list ({(SITE / 'data' / 'latest.json').stat().st_size} bytes on disk): 'not published yet', no SAMPLE, "
               f"{len(lines) - 1} holdings verdicts in the tab: {'OK' if not bad else 'FAIL'}")

    # (e2) a run where the list could not be built: the engine's own reason is shown
    why = "Today's list could not be built in this run (test reason); the other sections are unchanged."
    srv, base = served(dict(real, todays_list_reason=why))
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={real['data_asof']}#/today")
    ok = why in page.evaluate(LIST_DOM_JS)["text"] and not errors
    if not ok:
        problems.append("real-file-without-list: todays_list_reason is not shown")
    ctx.close(); srv.shutdown()
    out.append(f"list not built, engine's reason shown: {'OK' if ok else 'FAIL'}")
    if not has_list:
        return out

    # (f) holdings verdicts in the browser (fault 1): algo exit on a marked row = SELL, on an unmarked row = WATCH;
    #     a daily rank worse than the hold rank = WATCH; above the trim level = TRIM, never SELL
    doc = copy(base_doc)
    hold = (doc.get("sell_rules") or {}).get("hold_rank", 40)
    flagged = {r["symbol"] for r in doc.get("red_flags") or []}
    priced = [w for w in doc["watchlist"] if isinstance((w.get("components") or {}).get("price", {}).get("close"), (int, float))
              and w["symbol"] not in flagged and isinstance(w.get("rank"), int)
              and not any(str(f).startswith(("DEMERGER", "ADVERSE_EVENT")) for f in w.get("flags") or [])]
    good = [w for w in priced if w["rank"] <= 20]
    weak_rows = [w for w in priced if w["rank"] > hold + 5]
    if len(good) < 3 or not weak_rows or not any(x["side"] != "BUY" for x in doc["algo"].get("strategies") or []):
        out.append("holdings verdicts in the browser: SKIPPED (the served file has too few ranked rows or no exit strategy)")
        return out
    big, marked, plain = good[0], good[1], good[2]
    weak = weak_rows[0]
    doc["pipeline_status"]["sources"].setdefault("engine_mode", {})["weekly_check"] = False       # a daily file
    doc.pop("weekly_ranks", None)                                                                 # P12-2 has its own scenario
    exit_strat = next(x for x in doc["algo"]["strategies"] if x["side"] != "BUY")
    exit_strat["status"] = "ACTIVE"
    doc["algo"]["signals"] = [x for x in doc["algo"]["signals"] if x["symbol"] not in (marked["symbol"], plain["symbol"]) or x["side"] == "BUY"]
    for w in (marked, plain):
        doc["algo"]["signals"].append({"symbol": w["symbol"], "strategy": exit_strat["id"], "strategy_name": exit_strat["name"], "side": "EXIT",
                                       "status": "ACTIVE", "signal_at": doc["data_asof"], "actionable": True, "blocked_by": [], "reasons": ["test exit"]})
    px = lambda w: w["components"]["price"]["close"]            # noqa: E731
    qty_big = max(1, int(900000 / px(big)))                      # about 90% of the holdings' value -> TRIM
    small = lambda w: max(1, int(20000 / px(w)))                 # noqa: E731
    csv_text = "\n".join([
        "type,id,name,quantity,avg_cost,buy_date,cost_basis,mf_kind,algo_strategy",
        f"STOCK,{big['symbol']},Big,{qty_big},{px(big)},2026-11-02,,,",
        f"STOCK,{marked['symbol']},Marked,{small(marked)},{px(marked)},2026-11-02,,,donchian_55",
        f"STOCK,{plain['symbol']},Plain,{small(plain)},{px(plain)},2026-11-02,,,",
        f"STOCK,{weak['symbol']},Weak,{small(weak)},{px(weak)},2026-11-02,,,"]) + "\n"
    srv, base = served(doc)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio")
    page.set_input_files("#holdingsFile", {"name": "holdings.csv", "mimeType": "text/csv", "buffer": csv_text.encode("utf-8")})
    page.wait_for_function("() => window.MM.state().holdings === 4", timeout=10000)
    show(page, "today")
    got = {v[0]: (v[1].strip(), v[2]) for v in page.evaluate(LIST_DOM_JS)["verdicts"]}
    want = {marked["symbol"]: "SELL", big["symbol"]: "TRIM", plain["symbol"]: "WATCH", weak["symbol"]: "WATCH"}
    bad = [f"{s}: verdict {got.get(s, ('missing',))[0]}, expected {v}" for s, v in want.items() if got.get(s, ("",))[0] != v]
    if not bad:
        if "marked as an algo position" not in got[marked["symbol"]][1] or "not marked as an algo position" not in got[plain["symbol"]][1]:
            bad.append("the algo exit texts do not say whether the row is marked as an algo position")
        if "weekly" not in got[weak["symbol"]][1]:
            bad.append("the pending rank exit does not say it is a weekly rule")
        if "trim back" not in got[big["symbol"]][1]:
            bad.append("the TRIM row does not give the trim rule")
    order = [v[1].strip() for v in page.evaluate(LIST_DOM_JS)["verdicts"]]
    if order != sorted(order, key=["SELL", "TRIM", "WATCH", "BUY", "HOLD", "NOT RATED"].index):
        bad.append(f"verdict rows are not ordered SELL, TRIM, WATCH, HOLD: {order}")
    if errors:
        bad.append(f"console errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"holdings-verdicts: {b}" for b in bad]
    out.append(f"holdings verdicts in the browser (marked algo exit SELL, unmarked WATCH, daily rank WATCH, trim TRIM): {'OK' if not bad else 'FAIL'}")

    # (f1) PF-2 (G080): a SYNTHETIC broker-style export through the page's own picker: one public ISIN from the served
    #      data/isin_map.json becomes its NSE symbol, a fictional ISIN is listed (never guessed), a fund row keeps its
    #      AMFI code; the only extra request is a GET of data/isin_map.json with no query (nothing of the file is sent).
    imap = json.loads((SITE / "data" / "isin_map.json").read_text(encoding="utf-8"))["map"]
    pub_isin, pub_sym = next(iter(imap.items()))
    broker_csv = ("SAMPLE - SYNTHETIC broker-style export,,,\nStock Name,ISIN,Scheme Code,Quantity,Average buy price\n"
                  f"Public list company,{pub_isin},,10,\"1,234.50\"\nSample Outside Ltd (fictional),INZSMPL00045,,5,99\n"
                  "Sample Momentum Fund (fictional),,999901,100,10\nTotal,,,,\n")
    srv, base = served(base_doc)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/portfolio")
    reqs = []
    page.on("request", lambda r: reqs.append((r.method, r.url)))
    page.set_input_files("#brokerFile", {"name": "groww_export.csv", "mimeType": "text/csv", "buffer": broker_csv.encode("utf-8")})
    bad = []
    try:
        page.wait_for_function("() => window.MM.state().holdings === 2", timeout=10000)
    except Exception:                                                     # noqa: BLE001 - reported below
        bad.append("the two importable rows did not load")
    box = page.evaluate("document.getElementById('brokerImport').textContent")
    for want in ("2 holding(s) read", "1 holding(s) not imported", "INZSMPL00045", "Download as holdings.csv", "not verified"):
        if want not in box:
            bad.append(f"import box lacks {want!r}")
    if pub_sym not in page.evaluate("document.getElementById('page-portfolio').textContent"):
        bad.append(f"{pub_sym} (from the ISIN list) is not on My Portfolio")
    extra = [(m, u.replace(base, "")) for m, u in reqs]
    if sorted(extra) != [("GET", "/data/fund_navs.json"), ("GET", "/data/isin_map.json"), ("GET", "/data/nse_closes.json"), ("GET", "/data/own_money.json")]:      # public files of the whole market, no query (D212); own_money.json = the index line of G268
        bad.append(f"requests during the import: {extra}")
    if errors:
        bad.append(f"console errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    problems += [f"broker-import: {b}" for b in bad]
    out.append(f"broker export import in the browser (ISIN list, unmapped row listed, fund code kept, one GET): {'OK' if not bad else 'FAIL'}")
    out += groww_files_scenario(browser, base_doc, problems)
    out += audit4_files_scenario(browser, base_doc, problems)
    out += audit1_step4_scenario(browser, base_doc, problems)
    out += audit1_step7_scenario(browser, base_doc, problems)
    out += audit1_step10_scenario(browser, base_doc, problems)
    out += last_audit1_block3_scenario(browser, base_doc, problems)

    # (f2) BL-2 (D195): the same file on the weekly check and midweek - the same BUY rows.
    for kind in ("weekly-check", "midweek"):
        doc = copy(base_doc)
        tl = doc["todays_list"]
        weekly = kind == "weekly-check"
        tl.update(weekly_check=weekly, weekly_check_text=None if weekly else "Not a weekly-check list: test (midweek).")
        srv, base = served(doc)
        bad = []
        for (w, h) in VIEWPORTS:
            ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today", w, h)
            page.evaluate("document.getElementById('tlWatchBox').open = true")
            d = page.evaluate(LIST_DOM_JS)
            bad += [f"{w}: {b}" for b in list_group_problems(d, tl)]
            if d["buy"] != [r["symbol"] for r in tl["buy"]]:
                bad.append(f"{w}: BUY rows on screen differ from the file")
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            if sw > cw or errors:
                bad.append(f"{w}: sideways scroll {sw}/{cw} or console errors {errors[:2]}")
            ctx.close()
        srv.shutdown()
        problems += [f"{kind} list: {b}" for b in bad]
        exp = list_groups_expected(tl)
        out.append(f"{kind} list ({len(exp['tlGroupRank'] or [])} BUY, {len(exp['tlGroupNotGood'] or [])} not good enough, "
                   f"8 pills per row): {'OK' if not bad else 'FAIL'}")

    # (g) Claude-free rendering: news MISSING banner, every row MISSING
    doc = copy(base_doc)
    tl = doc["todays_list"]
    tl["news_status"].update(overall="MISSING", reader_published=False, filings_published=False, claude_free=True,
                             note="News MISSING: no newspaper facts were published for the edition (test). Today's list uses the quant rank "
                                  "only; every row shows the pill 'Newspapers: not read today' (news could not be checked).")
    for s_ in tl["news_status"]["sources"]:
        if s_["kind"] in ("paper", "magazine", "filings"):
            s_["status"] = "MISSING"
    for r in tl["buy"] + tl["watch"]:
        r["news"].update(status="MISSING", note="No paper or magazine of the edition was read, so today's news on this stock could not be checked.")
    srv, base = served(doc)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
    d = page.evaluate(LIST_DOM_JS)
    ok = d["newsBanner"] and "News MISSING today" in d["text"] and "Claude-free mode" in d["text"] and "not read today" in d["text"] \
        and d["buy"] == [r["symbol"] for r in tl["buy"]] and not errors
    if not ok:
        problems.append(f"claude-free: banner {d['newsBanner']}, rows {len(d['buy'])}, errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    out.append(f"Claude-free rendering (news MISSING banner, the list still shown): {'OK' if ok else 'FAIL'}")

    # (h) a blocked day: no BUY row, the reason and its codes
    doc = copy(base_doc)
    tl = doc["todays_list"]
    for r in tl["buy"]:
        r.update(label="WATCH", blocked_by=["STORE_INCOMPLETE", "STALE_DATA"])
    tl["watch"] = tl["buy"] + tl["watch"]
    tl.update(buy=[], buy_status="BLOCKED", buy_blocked_reasons=["STORE_INCOMPLETE", "STALE_DATA"],
              buy_blocked_text="No new buys today: the price store is not complete for the data date; the price data is stale. "
                               "Every candidate is listed under WATCH with its blocking codes.")
    srv, base = served(doc)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
    d = page.evaluate(LIST_DOM_JS)
    ok = d["blocked"] and d["buy"] == [] and "No new buys today." in d["text"] and "STORE_INCOMPLETE" in d["text"] \
        and d["watchN"] == str(len(tl["watch"])) and not errors
    if not ok:
        problems.append(f"blocked-day: blocked {d['blocked']}, buy rows {len(d['buy'])}, errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    out.append(f"blocked day (no BUY row, reason and codes shown): {'OK' if ok else 'FAIL'}")

    # (i) G138: an NSE filings feed that was cut at the item cap - a WARN pill on every row, PARTIAL at the top
    sys.path.insert(0, str(SITE.parent / "engine"))
    from decision import todays_list as tl_mod
    doc = copy(base_doc)
    tl = doc["todays_list"]
    tl["news_status"].update(filings_state="OK", filings_published=True, filings_failed_feeds=[], filings_truncated_feeds=["Announcements"])
    for s_ in tl["news_status"]["sources"]:
        if s_["kind"] == "filings":
            s_.update(status="PARTIAL", reader_status="OK")
    rows = tl["buy"] + tl["watch"]
    for r in rows:
        r["checks"] = tl_mod.checks_passed(tl_mod.check_inputs(doc, r["symbol"], tl["news_status"]))
    srv, base = served(doc)
    ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
    text = page.evaluate("document.getElementById('page-today').textContent")
    n = text.count("NSE filings partly checked: Announcements cut (more items than the tool reads)")
    twin = page.evaluate("async (sym) => { const d = await (await fetch('data/latest.json')).json(); const W = window.WealthCore; "
                         "return W.checksPassed(W.checkInputs(d, sym)).pills.find(p => p.id === 'NSE_FILINGS').state; }", rows[0]["symbol"])
    ok = rows and n >= len(rows) and "NSE FILINGS PARTIAL" in text and twin == "WARN" and not errors
    if not ok:
        problems.append(f"cut filings feed: {n} WARN pill(s) for {len(rows)} rows, browser twin {twin}, errors {errors[:2]}")
    ctx.close(); srv.shutdown()
    out.append(f"NSE filings feed cut at the item cap (WARN pill on {len(rows)} rows, PARTIAL at the top): {'OK' if ok else 'FAIL'}")
    return out


def price_history_scenarios(browser, latest_doc: dict, ph_doc: dict | None, problems: list[str]) -> list[str]:
    """SW-3d (G082 part 2, G238): the page pairs data/price_history.json with latest.json (same data_asof AND
    generated_at_ist). (1) served pair -> history used from price_history.json; (2) file missing (404) -> 'price
    history not available' with the reason on Stock detail, never an older history; (3) a file of another run -> the
    same. Only for a latest.json without its own copy (an older file uses its copy)."""
    out = []
    if isinstance(latest_doc.get("price_history"), dict) or ph_doc is None:
        return ["price history pairing: SKIPPED (the served latest.json carries its own copy, or no side file)"]
    sym = next((s for s in ((ph_doc.get("price_history") or {}).get("closes") or {})
                if any(w.get("symbol") == s for w in latest_doc.get("watchlist") or [])), None)
    other = dict(ph_doc, generated_at_ist="2000-01-01T00:00:00+05:30")
    for label, ph_bytes, missing, want_ok, want_reason in (
            ("served pair", json.dumps(ph_doc).encode("utf-8"), False, True, None),
            ("file missing (404)", None, True, False, "PRICE_HISTORY_FILE_NOT_LOADED"),
            ("file of another run", json.dumps(other).encode("utf-8"), False, False, "PRICE_HISTORY_OTHER_RUN")):
        srv, base = serve(json.dumps(latest_doc).encode("utf-8"), price_history=ph_bytes, price_history_missing=missing)
        ctx, page, errors = open_page(browser, f"{base}/index.html?today={TODAY}#/today")
        ok = "hist" not in page.evaluate("window.MM.state().side")      # G400: Today does not read it
        shown, hist = "", {}
        if sym:
            page.evaluate(f"location.hash = '#/stock/{sym}'")
            page.wait_for_function("() => document.querySelector('#page-stock').classList.contains('active')")
            page.wait_for_function("() => (window.MM.state().side.hist || {}).ok !== null && document.querySelector('#page-stock').innerText.indexOf('Reading the prices') < 0", timeout=20000)
            shown, hist = page.evaluate("document.querySelector('#page-stock').innerText"), page.evaluate("window.MM.state().side.hist") or {}
            ok = ok and bool(hist.get("ok")) is want_ok and (want_ok or hist.get("reason") == want_reason) and (not want_ok or hist.get("source") == "price_history.json")
            if not want_ok and "Price history not available" not in shown:
                ok = False
        # the 404 of the missing file is the one console error this scenario expects
        errs = [e for e in errors if not (missing and "404" in e)]
        if errs:
            ok = False
        if not ok:
            problems.append(f"price history pairing: {label}: hist {hist}, errors {errs[:2]}")
        ctx.close(); srv.shutdown()
        out.append(f"price history pairing - {label}: {hist.get('source') or hist.get('reason')} {'OK' if ok else 'FAIL'}")
    return out


def part2_scenarios(browser, latest_doc: dict, part2: dict | None, problems: list[str]) -> list[str]:
    """G400 / P3-3: the 20% stop with the second part of the list. A made-up stock of his fell more than 20% from a high that only the
    second part knows: he sees Sell. The file is read before his stocks are shown, never on a page without them. Missing, or of another run
    also after one more try: "Checked only in part", never a plain answer. A newer list on the site is read again by itself."""
    if part2 is None or not (part2.get("peak_staircase") or {}).get("symbols"):
        return ["second part of the list: SKIPPED (no such file beside the served latest.json)"]
    doc, p2, out = json.loads(json.dumps(latest_doc)), json.loads(json.dumps(part2)), []
    doc.pop("weekly_ranks", None)                           # no other rule may say Sell for it
    row = next(w for w in doc["watchlist"] if w["symbol"] in p2["peak_staircase"]["symbols"] and not w.get("flags") and isinstance(((w.get("components") or {}).get("price") or {}).get("close"), (int, float))
               and w.get("asof") == doc["data_asof"] and not any(f.get("symbol") == w["symbol"] for f in doc.get("red_flags") or []))
    sym, close, peaks = row["symbol"], row["components"]["price"]["close"], p2["peak_staircase"]
    c, n = round(close * 100), len(peaks["dates"])
    peaks["symbols"][sym] = {"from": peaks["dates"][0], "last": peaks["dates"][-1], "p": [n - 2, 2 * c, 1, c]}       # twice the price, one session before
    csv = f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{sym},X,1,{close},{peaks['dates'][0]}\n".encode()
    other = dict(p2, generated_at_ist="2000-01-01T00:00:00+05:30")
    fund = next(f for f in doc["mf_navs"] if f.get("nav"))              # last audit 1 (LA12-6): a fifth of his money in it = Sell some
    trim = f"type,id,name,quantity,avg_cost,buy_date\nSTOCK,{sym},X,1000,{close},{peaks['dates'][0]}\nMF,{fund['scheme_code']},Fund,{4000 * close / fund['nav']:.3f},{fund['nav']},2024-01-01\n".encode()
    for label, first, then, want in (("served pair", p2, p2, "SELL"), ("missing (404)", None, None, "PART"), ("of another run", other, other, "PART"),
                                     ("a newer list came out", other, p2, "SELL"), ("missing (404), Sell some", None, None, "TRIM")):
        srv, base = serve(json.dumps(doc).encode("utf-8"), price_history_missing=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page, asked, errors = ctx.new_page(), [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def answer(route):
            x = first if not asked else then
            asked.append(1)
            route.fulfill(json=x) if x else route.fulfill(status=404, body="")
        page.route("**/data/latest_part2.json", answer)
        page.goto(f"{base}/index.html?today={TODAY}#/portfolio")
        page.wait_for_selector("body[data-ready='1']", timeout=15000)
        early = len(asked)
        page.set_input_files("#holdingsFile", {"name": "h.csv", "mimeType": "text/csv", "buffer": trim if want == "TRIM" else csv})
        page.wait_for_function(f"() => window.MM.state().holdings === {2 if want == 'TRIM' else 1} && window.MM.state().side.high.ok !== null", timeout=15000)
        page.evaluate("location.hash = '#/today'")
        page.wait_for_function("() => document.querySelector('#page-today').classList.contains('active')")
        page.wait_for_timeout(200)
        need, part = page.query_selector("#tdNeed") is not None, page.query_selector("#tdPart") is not None
        ok = early == 0 and not errors and ((need, part) == {"SELL": (True, False), "PART": (False, True), "TRIM": (True, True)}[want]) and len(asked) == (2 if first is other else 1)
        if not ok:
            problems.append(f"second part of the list, {label}: asked {early} then {len(asked)}, Sell {need}, in part {part}, {page.evaluate('window.MM.state().side')}, errors {errors[:2]}")
        out.append(f"second part of the list - {label}: {'Sell some, checked in part' if need and part else 'Sell' if need else 'checked in part' if part else 'neither'} {'OK' if ok else 'FAIL'}")
        ctx.close(); srv.shutdown()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=None, help="path to a Chrome/Chromium binary (default: Playwright's chromium)")
    ap.add_argument("--shots", default=None, help="folder for screenshots (local only)")
    ap.add_argument("--latest", default=None, help="serve this file as data/latest.json (e.g. the engine's dry-run 2.1 output)")
    ap.add_argument("--pad-history", type=int, default=0, help="pad price_history to N symbols (SYNTHETIC copies) to test a full-size file")
    args = ap.parse_args()
    glossary = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    latest_path = Path(args.latest or SITE / "data" / "latest.json")
    latest_doc = json.loads(latest_path.read_text(encoding="utf-8"))
    ph_doc, ph_how = price_history_for(latest_doc, latest_path)
    if args.pad_history:
        ph_doc = padded(ph_doc, args.pad_history)
    latest_bytes = json.dumps(latest_doc).encode("utf-8") if (args.latest or args.pad_history) else None
    full_21 = latest_doc.get("schema_version") == "2.1" and all(k in latest_doc for k in SECTIONS_21)
    has_list = isinstance(latest_doc.get("todays_list"), dict)
    sold = {a.get("symbol") for a in latest_doc.get("actions") or [] if a.get("action") in ("SELL", "TRIM")}
    avoid_shown = any(f.get("level") == "CONFIRMED" and f.get("symbol") not in sold for f in latest_doc.get("red_flags") or [])
    print(f"latest.json served: {args.latest or 'website/data/latest.json'} schema {latest_doc.get('schema_version')}, "
          f"{len(latest_bytes) if latest_bytes else (SITE / 'data' / 'latest.json').stat().st_size} bytes, "
          f"price_history symbols {len(((ph_doc or {}).get('price_history') or {}).get('closes') or {})} ({ph_how}), full 2.1: {full_21}, "
          f"todays_list: {'yes' if has_list else 'not in this file'}")
    ph_bytes = json.dumps(ph_doc).encode("utf-8") if ph_doc is not None else None
    part2 = part2_for(latest_path)
    srv, base = serve(latest_bytes, price_history=ph_bytes, price_history_missing=ph_doc is None, part2=json.dumps(part2).encode("utf-8") if part2 else None)
    shots = Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    results, problems, rendered_ok, scenario_lines = [], [], [], []
    axe_serious = axe_views = 0
    axe_version, axe_info = None, []
    if axe_unavailable():
        problems.append(axe_unavailable())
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
            page.evaluate(OPEN_FOLDS_JS)
            load = page.evaluate("window.MM.state().load")
            print(f"  load {w}x{h}: {load}")
            page.evaluate("location.hash = '#/portfolio'")
            page.click("#loadSample")
            page.wait_for_function("() => window.MM.state().holdings > 0", timeout=10000)
            for mode in ("auto", "sample"):
                set_mode(page, mode)
                for name in PAGES:
                    # Check a stock answers only after a stock is chosen (D189): the first of the list, as the page chose by itself before
                    first = ((SAMPLE_DOC if mode == "sample" else latest_doc).get("watchlist") or [{}])[0].get("symbol", "")
                    page.evaluate("h => { location.hash = h; }", f"#/{name}" + (f"/{first}" if name == "stock" else ""))
                    page.wait_for_function(f"() => document.querySelector('#page-{name}').classList.contains('active')")
                    page.wait_for_timeout(150)
                    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                    cov = page.evaluate(COVERAGE_JS, glossary)
                    ok = sw <= cw and not cov["missingEntry"] and cov["uncoveredCount"] == 0
                    text = page.evaluate(f"document.querySelector('#page-{name}').innerText + ' ' + document.querySelector('#banners').innerText")
                    want = EXPECT_TEXT["sample"].get(name, []) if mode == "sample" else EXPECT_TEXT["auto21"].get(name, []) if full_21 else []
                    own = (latest_doc.get("model") or {}).get("quality_source") == "own_score"          # Batch 7: the words of the half in use
                    want = [{"rankings": "our own score", "stock": "In its weakest year"}[name] if own and x == "QUALITY" else " lists" if x == "QUALITY" else x for x in want]
                    if mode == "auto" and name == "today" and not avoid_shown:
                        # the "avoid new buys" wording needs a CONFIRMED flag on a stock the model does not hold: a real
                        # file without one (10 Dec 2026: one SUSPECTED flag only) cannot show it
                        want = [x for x in want if x != AVOID_EFFECT]
                    if name == "today" and (mode == "sample" or has_list):
                        want = want + LIST_TEXT                  # audit batch 5: the list card (SAMPLE list in Sample only mode)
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
                    if mode == "auto" and Axe is not None:       # OH-4 B (G076): the 9 pages x 2 viewports in Auto mode
                        resp = Axe().run(page, options=AXE_OPTIONS).response
                        axe_version = axe_version or (resp.get("testEngine") or {}).get("version")
                        ax_p, ax_i = axe_findings(resp, f"{w}x{h} {mode} {name}")
                        axe_views += 1
                        axe_serious += len(ax_p)
                        axe_info += ax_i
                        problems += ax_p
                        ok = ok and not ax_p
                    results.append({"viewport": f"{w}x{h}", "mode": mode, "page": name, "scrollWidth": sw, "clientWidth": cw,
                                    "terms": cov["total"], "missing_glossary": cov["missingEntry"], "uncovered": cov["uncoveredCount"], "ok": ok})
                    if not ok:
                        problems.append(f"{w}x{h} {mode} {name}: scroll {sw}/{cw} missing {cov['missingEntry']} uncovered {cov['uncovered']}")
                    if shots:
                        page.screenshot(path=str(shots / f"{w}x{h}_{mode}_{name}.png"), full_page=True)
            # popover accessibility on the Today page
            set_mode(page, "auto")
            page.evaluate("location.hash = '#/today'")
            page.wait_for_timeout(150)
            btn = page.locator("#page-today .ibtn:visible").first          # the first ones now sit in closed rows (D191)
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
            tap = page.evaluate("""() => { const b = Array.from(document.querySelectorAll('#page-today .ibtn')).find(x => x.checkVisibility()); b.scrollIntoView({block: 'center'});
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
            vec = page.evaluate(*vector_run())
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
                  f"JS tests in the page {vec['tests']}, vector groups {vec['groups']}, failures {len(vec['failures'])}")
            print(f"  requests: {local}")
            ctx.close()
        # G400: these serve a list of their own, so it carries the highest closes itself (the page then asks for no second part)
        whole = dict(latest_doc, peak_staircase=(part2 or {}).get("peak_staircase"))
        scenario_lines = simple_screens_scenario(browser, whole, problems)
        scenario_lines += remember_scenario(browser, whole, problems)
        scenario_lines += daily_buy_scenario(browser, whole, problems, shots)
        scenario_lines += extra_scenarios(browser, whole, problems)
        scenario_lines += check_b8_core(browser, whole, problems)
        scenario_lines.append(check_price_history(base, latest_doc, problems) + f" [{ph_how}]")
        scenario_lines += price_history_scenarios(browser, latest_doc, ph_doc, problems)
        scenario_lines += part2_scenarios(browser, latest_doc, part2, problems)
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
    for line in axe_info:
        print(f"  axe info: {line}")
    print(axe_summary(axe_serious, axe_views, axe_version))
    print("RESULT", "PASS" if not problems else "FAIL", f"| {len(results)} page views | problems: {problems}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
