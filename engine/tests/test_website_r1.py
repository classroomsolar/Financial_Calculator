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
