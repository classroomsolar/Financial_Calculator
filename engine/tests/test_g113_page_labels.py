"""G113 display follow-ups (found by RU-1, #194; built in MG-1): a PDF-page item that carries the paper's own printed
page number (source.printed_page, the Gemini reader) is cited as 'p.<printed> (printed)'; a PDF page without it as
'p.<pdf page>'; the two are never mixed silently. The text route (OPS-08) is unchanged."""
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from decision import newsfeed, todays_list  # noqa: E402
from redflags import news_adapter  # noqa: E402

CASES = [
    ({"paper": "ET", "page": 18, "unit": "pdf_page", "printed_page": 12}, "p.12 (printed)"),
    ({"paper": "ET", "page": 18, "unit": "pdf_page", "printed_page": None}, "p.18"),
    ({"paper": "ET", "page": 18, "unit": "pdf_page"}, "p.18"),
    ({"paper": "ET", "page": 18, "unit": "pdf_page", "printed_page": True}, "p.18"),        # True is not a page
    ({"paper": "ET", "page": 18, "unit": "pdf_page", "printed_page": 0}, "p.18"),
    ({"paper": "ET", "page": 18, "unit": "pdf_page", "printed_page": "12"}, "p.18"),        # never parsed from text
    ({"paper": "ET", "page": 18, "printed_page": 12}, "p.12 (printed)"),                    # no unit: a PDF page
    ({"paper": "Mint", "page": 16, "unit": "text_section", "printed_page": 7}, "p.7"),       # OPS-08 unchanged
    ({"paper": "Mint", "page": 16, "unit": "text_section", "printed_page": None}, "sec.16"),
]


@pytest.mark.parametrize("src,want", CASES)
def test_page_label_shows_the_printed_page_marked_and_the_pdf_page_otherwise(src, want):
    assert newsfeed.page_label(src) == want
    assert news_adapter.page_label(src, set()) == want                   # the red-flag reference: the same rule


@pytest.mark.parametrize("src,want", CASES)
def test_every_engine_label_is_a_cited_label(src, want):
    assert todays_list.PAGE_LABEL_RE.fullmatch(newsfeed.page_label(src))
    for bad in ("p.12 printed", "sec.3 (printed)", "p.12 (PDF)", "p.", "page 12"):
        assert not todays_list.PAGE_LABEL_RE.fullmatch(bad), bad


def test_red_flag_reference_carries_the_printed_mark():
    doc = {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "papers": [], "items": {"red_flags": [
        {"id": "ET-p18-rf-1", "source": {"paper": "ET", "date": "2026-12-18", "page": 18, "unit": "pdf_page",
                                         "printed_page": 12, "reader": "gemini"},
         "fact": {"type": "default", "company_text": "X Ltd", "summary": "X Ltd missed a bond payment."},
         "derived": {"resolution": {"nse_symbol": None}, "hard_event": True}}]}}
    flat, _ignored = news_adapter.from_news_facts(doc)
    assert [f["page_label"] for f in flat] == ["p.12 (printed)"]


def test_facts_schema_describes_printed_page_for_both_units():
    d = json.loads((ENGINE / "news" / "schema.json").read_text(encoding="utf-8"))

    def find(node):
        if isinstance(node, dict):
            if "printed_page" in node and isinstance(node["printed_page"], dict) and "description" in node["printed_page"]:
                return node["printed_page"]["description"]
            for v in node.values():
                r = find(v)
                if r:
                    return r
        elif isinstance(node, list):
            for v in node:
                r = find(v)
                if r:
                    return r
        return None

    text = find(d)
    assert text and "Text route only" not in text
    assert "unit pdf_page" in text and "unit text_section" in text and "(printed)" in text and "never guessed" in text


def test_validator_and_website_accept_the_printed_page_label():
    """MG-1 merge blocker: the validator and the site take the same page-label forms as newsfeed (printed included)."""
    import re as _re
    from pathlib import Path as _P
    import validate_latest_json as v
    from decision import newsfeed as nf
    assert v._PAGE_LABEL.pattern == nf.PAGE_LABEL_PATTERN
    for ok in ("p.12", "sec.3", "p.12 (printed)"):
        assert v._PAGE_LABEL.fullmatch(ok)
    for bad in ("sec.3 (printed)", "p.12(printed)", "page 12", "p.12345"):
        assert not v._PAGE_LABEL.fullmatch(bad)
    js = (_P(__file__).resolve().parents[2] / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    assert js.count(r"/^(?:(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\))$/") == 2 and r"/^(p|sec)\.\d{1,4}$/" not in js
