"""G262 (Check 3 list, D141 (2) note): the paper's own printed page number (source.printed_page, read by the Gemini
reader from the page header, RU-1 / G113) reaches the published newspaper item and the red-flag fact as a field of
its own, `printed_page`, next to the existing page label - additive, schema stays 2.1. The PDF page (`page`, shown
'p.N' when no folio was seen) stays the key for de-duplication and matching. A fact without a printed page gives
exactly the old output (no `printed_page` key). The text route (OPS-08) is unchanged: there `printed_page` is the
page a section was cut at - already shown as a plain 'p.N' - not a printed folio, so no field is added."""
import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from decision import newsfeed  # noqa: E402
from redflags import company_map, news_adapter, rules, run as rf_run, sources  # noqa: E402

FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
NOW = dt.datetime(2026, 12, 8, 7, 30, tzinfo=sources.IST)
UNI = company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")
DOC_2B = json.loads((FIX / "news_facts_2B_SYNTHETIC.json").read_text(encoding="utf-8"))

GEMINI_SRC = {"paper": "ET", "date": "2026-12-18", "page": 9, "unit": "pdf_page", "printed_page": 7, "reader": "gemini"}


@pytest.mark.parametrize("src,want", [
    (GEMINI_SRC, 7),
    ({"paper": "ET", "page": 9, "printed_page": 7}, 7),                                  # no unit: a PDF page
    ({"paper": "ET", "page": 9, "unit": "pdf_page", "printed_page": None}, None),
    ({"paper": "ET", "page": 9, "unit": "pdf_page"}, None),
    ({"paper": "ET", "page": 9, "unit": "pdf_page", "printed_page": True}, None),        # True is not a page
    ({"paper": "ET", "page": 9, "unit": "pdf_page", "printed_page": 0}, None),
    ({"paper": "ET", "page": 9, "unit": "pdf_page", "printed_page": "7"}, None),         # never parsed from text
    ({"paper": "Mint", "page": 16, "unit": "text_section", "printed_page": 7}, None),    # OPS-08 cut page, not a folio
    (None, None),
])
def test_printed_page_is_the_folio_of_a_pdf_page_only(src, want):
    assert newsfeed.printed_page(src) == want
    assert news_adapter.printed_page(src or {}, set()) == want                # the red-flag side: the same rule


def test_printed_page_agrees_with_the_label():
    """Whenever a printed page is given, the label is exactly 'p.<printed_page> (printed)', and only then."""
    for src in (GEMINI_SRC, {"paper": "ET", "page": 9, "unit": "pdf_page"},
                {"paper": "Mint", "page": 16, "unit": "text_section", "printed_page": 7}):
        pp, lab = newsfeed.printed_page(src), newsfeed.page_label(src)
        assert (pp is not None) == lab.endswith(newsfeed.PRINTED_SUFFIX)
        if pp is not None:
            assert lab == f"p.{pp}{newsfeed.PRINTED_SUFFIX}"


def _facts_doc(src: dict) -> dict:
    s = dict(src)
    return {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": "2026-12-18",
            "generated_at_ist": "2026-12-18T10:05:00+05:30", "papers": [],
            "items": {
                "stock_calls": [{"id": "ET-p9-sc-1", "source": dict(s),
                                 "fact": {"action": "BUY", "company_text": "X Ltd", "horizon_text": "3 months",
                                          "expert_name": "A Analyst", "firm": "Y Broking", "summary": "Buy X Ltd."},
                                 "derived": {"resolution": {"nse_symbol": "XLTD"}}}],
                "market_views": [{"id": "ET-p9-mv-1", "source": dict(s),
                                  "fact": {"stance": "BULLISH", "market_text": "Nifty", "summary": "Nifty firm."}}],
                "views": [{"id": "ET-p9-v-1", "source": dict(s),
                           "fact": {"stance": "BEARISH", "subject_text": "cement", "summary": "Cement weak."}}],
                "company_news": [{"id": "ET-p9-cn-1", "source": dict(s),
                                  "fact": {"category": "results", "sentiment": "POSITIVE", "company_text": "X Ltd",
                                           "summary": "X Ltd profit up."},
                                  "derived": {"resolution": {"nse_symbol": "XLTD"}}}],
                "macro_figures": [{"id": "ET-p9-mf-1", "source": dict(s),
                                   "fact": {"name": "CPI", "value_text": "4%", "period_text": "Nov",
                                            "summary": "CPI at 4%."}}],
                "red_flags": [{"id": "ET-p9-rf-1", "source": dict(s),
                               "fact": {"type": "default", "company_text": "X Ltd",
                                        "summary": "X Ltd missed a bond payment."},
                               "derived": {"resolution": {"nse_symbol": None}, "hard_event": True}}]}}


def test_every_published_view_carries_both_the_pdf_page_and_the_printed_page():
    rows = newsfeed.views_for_day(_facts_doc(GEMINI_SRC))
    assert {r["kind"] for r in rows} == {"STOCK_CALL", "MARKET_VIEW", "SECTOR_VIEW", "COMPANY_NEWS", "MACRO"}
    for r in rows:
        assert r["page"] == 9                                   # the PDF page: the key, unchanged
        assert r["printed_page"] == 7                           # the paper's own folio, a field of its own
        assert r["page_label"] == "p.7 (printed)"


def test_a_view_without_a_printed_page_is_unchanged():
    src = {k: v for k, v in GEMINI_SRC.items() if k != "printed_page"}
    for s in (src, {**src, "printed_page": None},
              {"paper": "Mint", "date": "2026-12-18", "page": 16, "unit": "text_section", "printed_page": 7}):
        for r in newsfeed.views_for_day(_facts_doc(s)):
            assert "printed_page" not in r                      # no new key: the old output exactly
            assert r["page"] == s["page"]
            assert r["page_label"] in ("p.9", "p.7")            # text route keeps its cut page as plain 'p.N'


def test_red_flag_fact_carries_both_pages():
    flat, _ = news_adapter.from_news_facts(_facts_doc(GEMINI_SRC))
    assert len(flat) == 1
    f = flat[0]
    assert (f["page"], f["printed_page"], f["page_label"]) == (9, 7, "p.7 (printed)")
    assert rules.validate_newspaper_fact(f) == []               # the C4 contract still accepts the fact


def test_red_flag_fact_without_a_printed_page_is_unchanged():
    base = copy.deepcopy(DOC_2B)
    flat, _ = news_adapter.from_news_facts(base)
    assert flat and all("printed_page" not in f for f in flat)
    src = {k: v for k, v in GEMINI_SRC.items() if k != "printed_page"}
    flat, _ = news_adapter.from_news_facts(_facts_doc(src))
    assert "printed_page" not in flat[0] and flat[0]["page_label"] == "p.9"


def _with_pages(pages):
    """DOC_2B's first red flag (SYN_ALPHA, Mint p.3) copied onto the given (pdf page, printed page) pairs."""
    doc = copy.deepcopy(DOC_2B)
    first = doc["items"]["red_flags"][0]
    items = []
    for i, (page, printed) in enumerate(pages):
        it = copy.deepcopy(first)
        it["id"] = f"{first['id']}-{i}"
        it["source"]["page"] = page
        it["source"]["unit"] = "pdf_page"
        if printed is not None:
            it["source"]["printed_page"] = printed
        items.append(it)
    doc["items"]["red_flags"] = items
    return doc


def _evidence_for(doc):
    facts, ignored = news_adapter.from_news_facts(doc)
    out = rf_run.build({**CFG, "newspaper_link_mode": "off"}, now=NOW, official_items=[], source_status={},
                       newspaper_facts=facts, universe=UNI, universe_info={"status": "ok", "symbols": len(UNI)},
                       synthetic=True, pre_ignored=list(ignored))
    rows = [r for r in out["newspaper_only"] if r["symbol"] == "SYN_ALPHA"]
    assert len(rows) == 1
    return rows[0]["evidence"]


def test_dedup_is_keyed_on_the_pdf_page_not_the_printed_page():
    # the same PDF page, once with and once without the folio -> one piece of evidence (same page, same event)
    ev = _evidence_for(_with_pages([(9, 7), (9, None)]))
    assert [e["page"] for e in ev] == [9]
    # two different PDF pages that happen to print the same folio (e.g. two editions' jackets) stay two
    ev = _evidence_for(_with_pages([(9, 7), (10, 7)]))
    assert sorted(e["page"] for e in ev) == [9, 10]


def test_g283_no_comment_names_the_retired_build_latest():
    """G283 / AR-E21: OH-3 removed engine/build_latest.py; the comments point at decision.calendar and loaders."""
    assert not (ENGINE / "build_latest.py").exists()
    for rel in ("decision/newsfeed.py", "decision/redfeed.py"):
        assert "build_latest" not in (ENGINE / rel).read_text(encoding="utf-8"), rel
    assert "decision.calendar.load_holidays()" in (ENGINE / "decision" / "newsfeed.py").read_text(encoding="utf-8")
    assert "loaders.load_red_flags" in (ENGINE / "decision" / "redfeed.py").read_text(encoding="utf-8")
