"""Website fixes of the audit of 21 Dec 2026 (09-1 to 09-17, 10-6). app.js runs in the node vm of test_website_v4 with the
real wealth_core.js; the browser proofs are the scenarios in website/tests/playwright_check.py."""
import json
import re

from test_website_v4 import APP, CORE, DATA, INDEX_HTML, SITE, _today_html

GLOSSARY = json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))["terms"]


def test_09_6_daily_chart_skips_a_missing_close(tmp_path):
    """A gap (no close) starts a new line segment; nothing is drawn below the chart; no close at all = said so."""
    dates = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    h = _today_html("dailyChart", {"symbol": "S"}, {"history": {"dates": dates, "closes": {"S": [None, 10, None, 11, 12]}}}, tmp_path)
    d = re.search(r'<path d="([^"]*)" class="line"', h).group(1)
    pts = re.findall(r"([ML])([\d.-]+) ([\d.-]+)", d)
    assert [p[0] for p in pts if p[0] == "M"] == ["M", "M"] and all(0 <= float(p[2]) <= 220 for p in pts), d
    assert "1 day(s) without a close" in h                          # the gap inside the line is said, the days before listing not
    h = _today_html("dailyChart", {"symbol": "S"}, {"history": {"dates": dates, "closes": {"S": [None] * 5}}}, tmp_path)
    assert "<svg" not in h and "No close" in h


def test_09_15_a_term_key_from_the_file_is_escaped(tmp_path):
    """paper_clock lines[].glossary is the one file value that goes into data-term: it can never become markup."""
    from test_website_v4 import _perf_html
    h = _perf_html("clockHtml", {"status": "RUNNING", "lines": [{"key": "k", "label": "L", "status": "ok", "return_since_start_pct": 1,
                                                                 "glossary": '"><b data-xss=1>'}], "marks": []}, tmp_path, core=True)
    assert "<b data-xss" not in h and "&quot;&gt;&lt;b data-xss=1&gt;" in h


def test_09_17_outdated_help_texts_are_gone():
    gl = json.dumps(GLOSSARY)
    for bad in ("the live-price guard (not checked yet", "only suggests starting with 25%", "The planner's suggestion is staged: start with 25%"):
        assert bad not in INDEX_HTML, bad
    assert INDEX_HTML.count("switch-on") >= 2                                              # (b) D39 on Learn 8 and 10
    for k in ("staged_plan", "satellite"):
        assert "D39" in GLOSSARY[k]["definition"] and "0%" in GLOSSARY[k]["definition"], k
    assert "no ISIN-to-symbol list" not in gl and "no ISIN-to-symbol list" not in CORE and "isin_map" in APP       # (c)
    for k in ("sweep_fd", "liquid_fund"):
        assert "{tax:health_education_cess}" in GLOSSARY[k]["formula"], k                  # (d) the cess the code uses
    assert "data/price_history.json" in GLOSSARY["price_chart"]["definition"] and "latest.json" not in GLOSSARY["price_chart"]["formula"]   # (e)
    assert "ot modelled" not in GLOSSARY["surcharge"]["definition"] + GLOSSARY["surcharge"]["formula"] and "Surcharge is not modelled" not in APP   # (f)
    assert "tax.surchargePct" in GLOSSARY["surcharge"]["definition"]
    assert "SHORT_TERM_MONTHS_MISSING:" in APP                                             # (g)
