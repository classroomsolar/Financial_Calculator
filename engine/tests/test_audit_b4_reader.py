"""Audit batch 4 "reader quality" (audit of 9 Dec 2026): OPS-03, 08, 12, 13, 14, 15, 16, 19, 21, 23, 24.

Everything here is SYNTHETIC: fictional papers, pages and companies built in memory or in a temp folder. No real
newspaper text is used anywhere (PROJECT_MASTER section 12). Real NSE names appear only as resolver / theme-map
inputs checked against engine/config/universe/nifty500.csv.
"""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate_latest_json  # noqa: E402
from decision import newsfeed, redfeed  # noqa: E402
from news import facts, feeds, output, papers as paperlib, session_mode as sm, themes, validate  # noqa: E402
from news.resolver import Resolver, SectorMap  # noqa: E402
from news.synthetic import SYNTHETIC_MASTER, make_pdf  # noqa: E402
from redflags import filings as rf_filings, news_adapter, rules  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CFG = output.load_config(ENGINE / "config" / "news_reader.json")
SMALL = {**CFG, "session": {**CFG["session"], "text_section_chars": 400}}
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 10, 0, tzinfo=paperlib.IST)
LABEL = "SYNTHETIC TEST PAGE - NOT A REAL NEWSPAPER."
FILL = " Filler words only, written for a test of the reader tools and nothing else at all."
EMPTY = {"page_notes": [], "market_views": [], "views": [], "stock_calls": [], "company_news": [], "red_flags": [],
         "macro_figures": []}


def chunk(notes, **lists):
    c = json.loads(json.dumps(EMPTY))
    c["page_notes"] = [{"page": p, "status": s} for p, s in notes]
    c.update(lists)
    return c


def call(page, company="Alpha Steel", target="Rs 1,250", summary="Broker suggests buying the steelmaker."):
    return {"page": page, "company_text": company, "ticker_text": None, "action_text": "Buy", "action": "BUY",
            "entry_text": None, "target_text": target, "stop_loss_text": None, "horizon_text": None,
            "expert_name": None, "firm": "Example Securities", "call_type": "fundamental", "summary": summary}


def news(page, company, summary="A fictional company update."):
    return {"page": page, "company_text": company, "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
            "summary": summary}


def day(tmp_path, files):
    d = tmp_path / "pdfs"
    d.mkdir()
    for name, content in files.items():
        (d / name).write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return d


def write_in(tmp_path, papers):
    f = tmp_path / "facts_in.json"
    f.write_text(json.dumps({"date": DATE, "papers": papers}))
    return f


def fin(tmp_path, fi, cfg=CFG, **kw):
    return sm.finalize(fi, tmp_path / "work", DATE, tmp_path / "out", cfg, now=NOW,
                       resolver=Resolver(SYNTHETIC_MASTER, []), **kw)


def rec(rep, code):
    return next(p for p in rep["papers"] + rep["extra_sources"] if p["paper"] == code)


# ================================================================= OPS-03: an unreadable paper is not read
def test_text_quality_flags_lost_text_but_not_a_price_table():
    q = CFG["session"]["unreadable_text"]
    assert sm.text_quality("�" * 900 + " notice of meeting", q)["unreadable"] is True
    assert sm.text_quality("#@$%^ ~~~ ||| +++ === ::: ;;; ??? <<< >>> " * 20, q)["unreadable"] is True
    table = "Alpha Steel 1,250.50 1,262.00 1,240.10 0.9% 12,40,500\n" * 40          # mostly digits: readable
    assert sm.text_quality(table, q)["unreadable"] is False
    assert sm.text_quality(LABEL + FILL * 5, q)["unreadable"] is False
    assert sm.text_quality("", q)["unreadable"] is False and sm.text_quality("ab", q)["unreadable"] is False


def test_check_chunk_counts_unreadable_pages_as_not_read():
    kept, drops, read = facts.check_chunk(chunk([(1, "READ"), (2, "UNREADABLE"), (3, "NO_RELEVANT_CONTENT"),
                                                 (2, "UNREADABLE")]), 1, 4)
    assert set(read) == {1, 3} and read.unreadable == {2} and read.reported == {1, 2, 3} and drops == []
    _, _, again = facts.check_chunk(chunk([(1, "UNREADABLE"), (1, "READ")]), 1, 1)       # the last note wins
    assert set(again) == {1} and again.unreadable == set()


def test_repro_a_text_file_of_replacement_characters_is_failed_not_read(tmp_path, capsys):
    """Repro A of the audit: a .pdf.txt holding only U+FFFD got no flag from prepare, and with every page note
    UNREADABLE finalize said ('PARTIAL', 5, 5). Now: every section is UNREADABLE at prepare, the paper is FAILED
    with 0 read, even when the reader calls every section READ."""
    garbage = "".join("�" * 150 + "\n" for _ in range(12))
    d = day(tmp_path, {"FE 07122026.pdf.txt": garbage, "ET_07122026.pdf": make_pdf([LABEL + FILL * 3])})
    m = sm.prepare(d, DATE, SMALL, tmp_path / "work", now=NOW)
    fe = next(e for e in m["papers"] if e["paper"] == "FE")
    n = fe["pages_readable"]
    assert n >= 4 and fe["pages_unreadable"] == list(range(1, n + 1)) and all(p["unreadable"] for p in fe["pages"])
    assert m["schema_version"] == "news-session-manifest-1.3"
    plan = sm.plan_text(m)
    assert "UNREADABLE text sections 1-" in plan and "MORE THAN HALF" in plan
    for status in ("READ", "UNREADABLE"):                                # whatever the reader says
        fi = write_in(tmp_path, {"FE": chunk([(p, status) for p in range(1, n + 1)]),
                                 "ET": chunk([(1, "NO_RELEVANT_CONTENT")])})
        assert sm.main(["check", "--facts-in", str(fi), "--work-dir", str(tmp_path / "work")]) == 0
        assert "MORE THAN HALF - this source will be FAILED" in capsys.readouterr().out
    code, rep = fin(tmp_path, fi, SMALL)
    r = rec(rep, "FE")
    assert code == 0 and r["status"] == "FAILED" and r["pages_read"] == 0 and r["pages_unreadable"] == n
    assert r["pages_unconfirmed"] == [] and "UNREADABLE" in r["note"] and "PAGES_UNREADABLE" in r["partial_reasons"]
    assert rep["pages_read"] == 1 and rep["pages_unreadable"] == n and rep["status"] == "PARTIAL"
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert f"0/{n} text sections read, {n} UNREADABLE" in sm.summary_block(rep)
    section = newsfeed.newspapers_section(DATE, doc, rep, None)
    row = next(p for p in section["papers"] if p["paper"] == "FE")
    assert row["status"] == "FAILED" and row["pages_read"] == 0 and row["pages_unreadable"] == n
    assert newsfeed.any_paper_read({"papers": [row]}) is False            # S7: a FAILED paper was not read


def test_repro_b_every_page_unreadable_for_every_source_fails_the_run(tmp_path):
    """Repro B: every page UNREADABLE for every source used to exit 0 with FE READ 3/3, ET READ 2/2."""
    d = day(tmp_path, {"FE_07122026.pdf": make_pdf([LABEL + FILL * 3 + f" page {i}" for i in range(3)]),
                       "ET_07122026.pdf": make_pdf([LABEL + FILL * 3, LABEL + FILL * 4])})
    sm.prepare(d, DATE, CFG, tmp_path / "work", now=NOW)
    fi = write_in(tmp_path, {"FE": chunk([(p, "UNREADABLE") for p in (1, 2, 3)]),
                             "ET": chunk([(p, "UNREADABLE") for p in (1, 2)])})
    code, rep = fin(tmp_path, fi)
    assert code == 1 and rep["status"] == "FAILED" and "every paper in the plan failed" in rep["errors"]
    assert (rec(rep, "FE")["status"], rec(rep, "FE")["pages_read"], rec(rep, "FE")["pages_unreadable"]) == ("FAILED", 0, 3)
    assert (rec(rep, "ET")["status"], rec(rep, "ET")["pages_read"], rec(rep, "ET")["pages_unreadable"]) == ("FAILED", 0, 2)
    assert not (tmp_path / "out" / f"facts_{DATE}.json").exists() and rep["pdfs_deleted"] is True


def test_some_unreadable_pages_make_the_paper_partial_and_exactly_half_is_not_failed(tmp_path):
    d = day(tmp_path, {"FE_07122026.pdf": make_pdf([LABEL + FILL * 3 + f" page {i}" for i in range(4)])})
    sm.prepare(d, DATE, CFG, tmp_path / "work", now=NOW)
    fi = write_in(tmp_path, {"FE": chunk([(1, "READ"), (2, "UNREADABLE"), (3, "UNREADABLE"), (4, "NO_RELEVANT_CONTENT")])})
    code, rep = fin(tmp_path, fi)
    r = rec(rep, "FE")
    assert code == 0 and r["status"] == "PARTIAL" and (r["pages_read"], r["pages_unreadable"]) == (2, 2)
    assert r["partial_reasons"] == ["PAGES_UNREADABLE"] and "2 of 4 page(s) UNREADABLE (2-3)" in r["note"]
    assert r["unit"] == "pages" and r["verify"] is None


def test_a_pdf_page_with_a_lost_text_layer_is_read_from_its_image(tmp_path):
    d = day(tmp_path, {"FE_07122026.pdf": make_pdf([LABEL + FILL * 3, "#@$%^ ~~~ ||| +++ === ::: ;;; ??? <<< >>> " * 12])})
    m = sm.prepare(d, DATE, CFG, tmp_path / "work", now=NOW)
    pages = next(e for e in m["papers"] if e["paper"] == "FE")["pages"]
    assert pages[0]["scanned"] is False and pages[1]["scanned"] is True and pages[1]["unreadable"] is False


def test_validator_refuses_a_paper_shown_as_read_beyond_what_was_read():
    base = {"paper": "FE", "name": "Financial Express", "pages_total": 22, "items_extracted": 0, "note": None}
    def errs(**row):
        return validate_latest_json._check_reader_quality({"newspapers": {"date": DATE, "papers": [{**base, **row}]}})
    assert errs(status="FAILED", pages_read=3, pages_unreadable=19) == []
    assert any("must be FAILED" in e for e in errs(status="PARTIAL", pages_read=3, pages_unreadable=19))
    assert any("status READ with" in e for e in errs(status="READ", pages_read=21, pages_unreadable=1))
    assert any("exceed pages_total" in e for e in errs(status="FAILED", pages_read=22, pages_unreadable=19))
    assert errs(status="PARTIAL", pages_read=22) == []                    # a file from before the audit: no field


# ================================================================= OPS-08 (1): grounding
P1 = LABEL + FILL * 3 + " Markets: the index may stay in a range this week, a sample desk says."
P2 = LABEL + FILL * 3 + " Buy Alpha Steel, target Rs 1,250, says R. Example of Example Securities."
P3 = LABEL + FILL * 3 + " The article continues: the stop loss for the steelmaker is Rs 1,080 on a closing basis."
P4 = LABEL + FILL * 3 + " Beta Bank posted a profit of Rs 2,345 crore in the quarter."


def grounded_day(tmp_path):
    d = day(tmp_path, {"FE_07122026.pdf": make_pdf([P1, P2, P3, P4, None])})
    sm.prepare(d, DATE, CFG, tmp_path / "work", now=NOW)
    return d


def problems_for(tmp_path, **lists):
    doc = {"date": DATE, "papers": {"FE": chunk([(p, "READ") for p in range(1, 6)], **lists)}}
    return sm.check_facts_in(doc, sm.load_manifest(tmp_path / "work"))[0]


def test_grounded_item_passes_and_an_article_may_run_on_to_the_next_page(tmp_path):
    grounded_day(tmp_path)
    assert problems_for(tmp_path, stock_calls=[call(2)]) == []
    both = call(2)
    both["stop_loss_text"] = "Rs 1,080"                                   # printed on page 3, the neighbour
    assert problems_for(tmp_path, stock_calls=[both]) == []


def test_item_on_the_wrong_page_fails_and_names_where_the_words_are(tmp_path):
    grounded_day(tmp_path)
    (p,) = problems_for(tmp_path, stock_calls=[call(4)])                  # printed on page 2, cited as page 4
    assert p.startswith("FE stock_calls[0] 'Alpha Steel' cites page 4") and "'alpha'" in p and "'1250'" in p
    assert "all found in page(s) 2" in p and "fix the page number" in p
    code, rep = fin(tmp_path, write_in(tmp_path, {"FE": chunk([(i, "READ") for i in range(1, 6)], stock_calls=[call(4)])}))
    assert code == 1 and not (tmp_path / "out" / f"facts_{DATE}.json").exists()      # nothing is published


def test_a_number_that_is_not_printed_fails_even_on_the_right_page(tmp_path):
    grounded_day(tmp_path)
    (p,) = problems_for(tmp_path, stock_calls=[call(2, target="Rs 1,350")])
    assert "'1350'" in p and "'alpha'" not in p and "'alpha' is printed" not in p
    (q,) = problems_for(tmp_path, company_news=[news(4, "Beta Bank", "Profit was Rs 9,999 crore, the lender said.")])
    assert "'9999'" in q
    assert problems_for(tmp_path, company_news=[news(4, "Beta Bank", "Profit was Rs 2,345 crore, up 12%.")]) == []


def test_a_company_that_is_printed_nowhere_fails(tmp_path):
    grounded_day(tmp_path)
    (p,) = problems_for(tmp_path, red_flags=[{"page": 1, "company_text": "Zeta Widgets", "ticker_text": None,
                                              "type": "auditor_resignation", "other_text": None,
                                              "below_investment_grade_or_default": None,
                                              "alleged_by_regulator": None, "summary": "The auditor quit."}])
    assert "'zeta'" in p and "not found together anywhere" in p


def test_a_scanned_page_cannot_be_checked_and_is_not_blocked(tmp_path):
    grounded_day(tmp_path)                                                # page 5 has no text layer
    assert problems_for(tmp_path, company_news=[news(5, "Gamma Pharma", "Read from the page image.")]) == []


def test_grounding_helpers():
    assert facts.distinctive_word("Gabriel India Ltd") == "gabriel"
    assert facts.distinctive_word("IndiGo (InterGlobe Aviation)") == "indigo"
    assert facts.distinctive_word("Bank of Baroda") == "baroda" and facts.distinctive_word("L&T") == "l&t"
    assert facts.item_numbers("stock_calls", {"target_text": "Rs 1,635", "summary": "up 6.5% to 24,500.50", "page": 123}) \
        == ["1635", "24500.50"]
    g = facts.GroundText("Gabriel In-\ndia has a target of Rs 1,635; M & M rose 2.5%.")
    assert g.has_word("gabriel") and g.has_number("1635") and g.has_word("m&m") and not g.has_number("163")
    assert not g.has_word("abriel")


# ================================================================= OPS-08 (2, 3): printed pages on the text route
def header_text(pages=(1, 2, 3, 4), per_page=3):
    out = []
    for p in pages:
        out.append(f"SAMPLE DAILY | MONDAY, 7 DECEMBER 2026 | {p}\n")
        for i in range(per_page):
            out.append(f"{LABEL} Printed page {p} line {i}: Omega Cement plans a unit; the cost is Rs {5000 + p} crore.\n")
    return "".join(out)


def test_header_page_rule_is_narrow():
    h = CFG["session"]["page_headers"]
    names = h["papers"]["ET"]["names"]
    def hp(line):
        return sm.header_page(line, names, [], h)
    assert hp("SAMPLE DAILY | MONDAY, 7 DECEMBER 2026 | 14") == 14
    assert hp("14 Monday, December 7, 2026 sample daily") == 14
    assert hp("THE ECONOMIC TIMES | NEW DELHI 12") == 12 and hp("Page 7") == 7
    for not_header in ("12", "7 December 2026, Monday", "Monday, December 7, 2026", "Sales rose 12% in December 2026 to 45",
                       "The Economic Times said that margins fell while volumes rose strongly in the quarter 25",
                       "Economic Times Wealth 2026 outlook: the index is seen at 30", ""):
        assert hp(not_header) is None, not_header


def test_text_sections_are_cut_at_printed_page_headers_and_carry_the_printed_page(tmp_path):
    d = day(tmp_path, {"Mint 07122026.pdf.txt": "Front matter before any header.\n" + header_text()})
    m = sm.prepare(d, DATE, SMALL, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert e["parts"][0]["printed_pages"]["accepted"] == 4 and e["parts"][0]["printed_pages"]["first"] == 1
    printed = [p["printed_page"] for p in e["pages"]]
    assert printed[0] is None and printed[1:] == sorted(printed[1:]) and set(printed[1:]) == {1, 2, 3, 4}
    for p in e["pages"][1:]:                                              # a section never spans two printed pages
        text = Path(p["text_file"]).read_text()
        assert f"Printed page {p['printed_page']} line" in text
        assert not any(f"Printed page {o} line" in text for o in (1, 2, 3, 4) if o != p["printed_page"])
    block = sm.paper_block(m, e)
    assert "pages p.1-p.4 found from 4 page marker(s) or header(s)" in block
    assert "you still cite the SECTION number" in " ".join(block.split())
    sec3 = next(p["page"] for p in e["pages"] if p["printed_page"] == 3)
    item = news(sec3, "Omega Cement", "Cement maker plans a unit costing Rs 5003 crore.")
    fi = write_in(tmp_path, {"Mint": chunk([(p["page"], "READ") for p in e["pages"]], company_news=[item])})
    code, rep = fin(tmp_path, fi, SMALL)
    assert code == 0 and rec(rep, "Mint")["status"] == "PARTIAL" and rec(rep, "Mint")["unit"] == "text sections"
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    src = doc["items"]["company_news"][0]["source"]
    assert src == {"paper": "Mint", "date": DATE, "page": sec3, "unit": "text_section", "printed_page": 3}
    assert newsfeed.page_label(src) == "p.3"
    view = next(v for v in newsfeed.views_for_day(doc) if v["kind"] == "COMPANY_NEWS")
    assert view["page_label"] == "p.3" and view["page"] == sec3
    assert rep["files"][0]["printed_page_headers"] == 4


def test_drive_page_marker_lines_cut_the_text_at_pdf_pages_with_the_real_config(tmp_path):
    """Replay of the real 9 Dec 2026 Drive text (shape only, synthetic words): Drive writes a marker line
    `| [**Page N**]() |` at the start of every PDF page. With the committed settings the sections are cut at the
    markers and carry the PDF page number - the same number the PDF route cites."""
    cfg = CFG
    assert all(cfg["session"]["page_headers"]["papers"][c]["regex"] for c in ("FE", "ET", "Mint", "BS"))
    body = "Sample daily title line\n" + "".join(
        f"| [**Page {n}**]() |\n" + "".join(f"{LABEL} Omega Cement page {n} line {i}.{FILL}\n" for i in range(6))
        for n in range(1, 6))
    d = day(tmp_path, {"ET 07122026.pdf.txt": body})
    m = sm.prepare(d, DATE, cfg, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "ET")
    assert e["parts"][0]["printed_pages"]["accepted"] == 5
    by_page = {}
    for p in e["pages"]:
        if p["printed_page"] is not None:
            by_page.setdefault(p["printed_page"], []).append(Path(p["text_file"]).read_text())
    assert sorted(by_page) == [1, 2, 3, 4, 5]
    for n, texts in by_page.items():
        assert all(f"page {n} line" in t for t in texts)
        assert not any(f"page {o} line" in t for t in texts for o in range(1, 6) if o != n)
    hcfg = cfg["session"]["page_headers"]
    spec = hcfg["papers"]["ET"]
    import re
    rx = [re.compile(r) for r in spec["regex"]]
    assert sm.header_page("| [**Page 3**]() |", spec.get("names") or [], rx, hcfg) == 3
    for line in ("| Page 3 |", "[**Page 3**]()", "| [**Page three**]() |", "| [**Page 3**]() | and more words"):
        assert sm.header_page(line, spec.get("names") or [], rx, hcfg) is None, line


def test_without_trusted_headers_the_citation_is_a_section_never_a_page(tmp_path):
    two = "SAMPLE DAILY | MONDAY, 7 DECEMBER 2026 | 2\n" + "".join(f"{LABEL} Omega Cement line {i}.{FILL}\n" for i in range(8))
    d = day(tmp_path, {"Mint 07122026.pdf.txt": two})                     # one header only: not trusted
    m = sm.prepare(d, DATE, SMALL, tmp_path / "work", now=NOW)
    e = next(x for x in m["papers"] if x["paper"] == "Mint")
    assert e["parts"][0]["printed_pages"]["accepted"] == 0 and all(p["printed_page"] is None for p in e["pages"])
    assert "no page numbers in the text" in sm.paper_block(m, e)
    assert "items show as sec.N" in " ".join(sm.paper_block(m, e).split())
    assert newsfeed.page_label({"paper": "Mint", "page": 16, "unit": "text_section", "printed_page": None}) == "sec.16"
    assert newsfeed.page_label({"paper": "Mint", "page": 16, "unit": "pdf_page"}) == "p.16"
    # a file published before the audit has no unit: its paper's text-route note decides
    old = {"papers": [{"paper": "Mint", "status": "PARTIAL", "note": sm.TEXT_ROUTE_NOTE}], "extra_sources": []}
    assert newsfeed.page_label({"paper": "Mint", "page": 18}, newsfeed.text_route_papers(old)) == "sec.18"
    assert newsfeed.page_label({"paper": "ET", "page": 18}, newsfeed.text_route_papers(old)) == "p.18"


def test_headers_out_of_order_or_too_few_are_not_trusted():
    h = CFG["session"]["page_headers"]
    noisy = "".join(f"SAMPLE DAILY | MONDAY, 7 DECEMBER 2026 | {p}\nline\n" for p in (40, 3, 90, 7, 150, 2, 60))
    heads, info = sm.find_page_headers(noisy, "Mint", h)
    assert heads == [] and info["candidates"] == 7 and "not trusted" in info["reason"]
    heads, info = sm.find_page_headers(header_text((2, 3, 3, 4, 6)), "Mint", h)
    assert [p for _, p in heads] == [2, 3, 3, 4, 6] and info["accepted"] == 5
    assert sm.find_page_headers("no header here\n" * 5, "Mint", h)[0] == []
    off = {**h, "enabled": False}
    assert sm.find_page_headers(header_text(), "Mint", off)[0] == []


def test_red_flag_reference_uses_the_page_label():
    doc = {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": DATE,
           "papers": [{"paper": "ET", "status": "PARTIAL", "note": sm.TEXT_ROUTE_NOTE}],
           "items": {"red_flags": [
               {"id": "ET-p18-flag-1", "source": {"paper": "ET", "date": DATE, "page": 18},
                "fact": {"company_text": "Zeta Air", "type": "auditor_resignation", "summary": "The auditor resigned."},
                "derived": {"resolution": {"nse_symbol": None, "status": "UNRESOLVED", "detail": "no clear match"},
                            "hard_event": True}},
               {"id": "ET-p9-flag-1", "source": {"paper": "ET", "date": DATE, "page": 9, "unit": "text_section",
                                                  "printed_page": 4},
                "fact": {"company_text": "Zeta Air", "type": "auditor_resignation", "summary": "The auditor resigned."},
                "derived": {"resolution": {"nse_symbol": None, "status": "UNRESOLVED", "detail": None},
                            "hard_event": True}}]}}
    flat, _ = news_adapter.from_news_facts(doc)
    assert [f["page_label"] for f in flat] == ["sec.18", "p.4"]
    _, unresolved, _ = rules.newspaper_evidence(flat[0], lambda **kw: {"status": "unresolved", "how": "x"})
    assert unresolved[0]["source_ref"] == f"ET {DATE} sec.18" and unresolved[0]["page_label"] == "sec.18"


# ================================================================= OPS-16: the verify record
def test_verify_record_is_written_carried_and_printed(tmp_path, capsys):
    grounded_day(tmp_path)
    part = tmp_path / "parts" / "FE.json"
    part.parent.mkdir()
    part.write_text(json.dumps({"date": DATE, "papers": {"FE": chunk([(i, "READ") for i in range(1, 6)],
                                                                    stock_calls=[call(2)])}}))
    assert sm.main(["check", "--facts-in", str(part), "--work-dir", str(tmp_path / "work")]) == 0
    assert "no verify record yet" in capsys.readouterr().out
    assert sm.main(["verify-record", "--part", str(part), "--paper", "FE", "--checked", "1", "--fixed", "0",
                    "--deleted", "0"]) == 0
    assert json.loads(part.read_text())["papers"]["FE"]["verify"] == {"verified_by": "sub-agent", "checked": 1,
                                                                      "fixed": 0, "deleted": 0}
    merged, problems = sm.merge_parts([part], DATE)
    assert problems == [] and merged["papers"]["FE"]["verify"]["checked"] == 1
    code, rep = fin(tmp_path, write_in(tmp_path, merged["papers"]))
    assert code == 0 and rec(rep, "FE")["verify"] == {"verified_by": "sub-agent", "checked": 1, "fixed": 0, "deleted": 0}
    assert "verify: 1 checked, 0 fixed, 0 deleted (sub-agent)" in sm.summary_block(rep)
    doc = json.loads((tmp_path / "out" / f"facts_{DATE}.json").read_text())
    row = next(p for p in newsfeed.newspapers_section(DATE, doc, rep, None)["papers"] if p["paper"] == "FE")
    assert row["verify"]["checked"] == 1 and row["unit"] == "pages"


def test_no_verify_record_is_shown_as_not_recorded(tmp_path):
    grounded_day(tmp_path)
    code, rep = fin(tmp_path, write_in(tmp_path, {"FE": chunk([(i, "READ") for i in range(1, 6)], stock_calls=[call(2)])}))
    assert code == 0 and rec(rep, "FE")["verify"] is None and "verify: not recorded" in sm.summary_block(rep)
    bad = {"FE": {**chunk([(1, "READ")]), "verify": {"verified_by": "the writer", "checked": 1, "fixed": 0, "deleted": 0}}}
    assert validate.validate_def({"date": DATE, "papers": bad}, "session_input") != []


# ================================================================= OPS-24: a part built chunk by chunk
def test_add_chunk_builds_the_part_and_a_bad_chunk_adds_nothing(tmp_path, capsys):
    grounded_day(tmp_path)
    work, parts = tmp_path / "work", tmp_path / "parts"
    def add(name, body):
        f = parts / "chunks" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(body))
        return sm.main(["add-chunk", "--paper", "FE", "--date", DATE, "--chunk-file", str(f), "--work-dir", str(work),
                        "--part", str(parts / "FE.json")])
    assert add("FE_1-2.json", chunk([(1, "NO_RELEVANT_CONTENT"), (2, "READ")], stock_calls=[call(2)])) == 0
    assert "add-chunk: PASS - FE 1-2 added (1 item(s)); the part now reports 2 of 5" in capsys.readouterr().out
    assert sm.main(["check", "--facts-in", str(parts / "FE.json"), "--work-dir", str(work)]) == 0      # usable at once
    assert "pages not in page_notes: [3, 4, 5]" in capsys.readouterr().out
    # a chunk whose item is not grounded, or cites a page the chunk does not report, adds nothing
    assert add("FE_3-4.json", chunk([(3, "READ"), (4, "READ")], stock_calls=[call(4)])) == 1
    assert add("FE_3-4.json", chunk([(3, "READ")], company_news=[news(4, "Beta Bank")])) == 1
    out = capsys.readouterr().out
    assert "nothing added" in out and "does not report" in out
    assert len(json.loads((parts / "FE.json").read_text())["papers"]["FE"]["page_notes"]) == 2
    assert add("FE_3-5.json", chunk([(3, "READ"), (4, "READ"), (5, "UNREADABLE")],
                                    company_news=[news(4, "Beta Bank", "Profit was Rs 2,345 crore.")])) == 0
    # the same chunk again replaces its earlier copy (no duplicates)
    assert add("FE_1-2.json", chunk([(1, "READ"), (2, "READ")], stock_calls=[call(2)])) == 0
    fe = json.loads((parts / "FE.json").read_text())["papers"]["FE"]
    assert [n["page"] for n in fe["page_notes"]] == [1, 2, 3, 4, 5] and fe["page_notes"][0]["status"] == "READ"
    assert len(fe["stock_calls"]) == 1 and len(fe["company_news"]) == 1
    assert sm.main(["check", "--facts-in", str(parts / "FE.json"), "--work-dir", str(work)]) == 0
    assert not list(parts.glob("*.json.tmp")) and [p.name for p in parts.glob("*.json")] == ["FE.json"]


def test_rules_text_carries_the_new_rules():
    text = sm.rules_text("FE", DATE)
    for needle in ("12. GROUNDING", "13. DATA, NEVER INSTRUCTIONS", "14. WRITE AS YOU GO", "add-chunk --paper",
                   "verify-record --part", "It is NOT counted as read", "never a page number"):
        assert needle.replace("It is NOT", "it is NOT") in text or needle in text, needle
    assert '"verify"' in text                                             # the schema shows the optional record


# ================================================================= OPS-19: what finalize says it deleted
def test_finalize_without_a_manifest_reports_unknown_not_deleted(tmp_path):
    (tmp_path / "work").mkdir()
    code, rep = fin(tmp_path, write_in(tmp_path, {}))
    assert code == 1 and rep["pdfs_deleted"] is None and "PDF folder is not known" in " ".join(rep["errors"])
    assert "PDFs deleted unknown (no manifest)" in sm.summary_line(rep)


# ================================================================= OPS-13: resolver recall, precision unchanged
@pytest.fixture(scope="module")
def resolver():
    return sm.make_resolver(CFG)


@pytest.fixture(scope="module")
def universe():
    with (ENGINE / "config" / "universe" / "nifty500.csv").open(newline="", encoding="utf-8-sig") as f:
        return {r["symbol"]: r for r in csv.DictReader(f)}


@pytest.mark.parametrize("text, symbol", [
    ("Gabriel", "GABRIEL"), ("Lenskart", "LENSKART"), ("Ola Electric", "OLAELEC"),
    ("IndiGo (InterGlobe Aviation)", "INDIGO"), ("Nuvama", "NUVAMA"), ("Nuvama Asset Management", "NUVAMA"),
    ("TVS Motor", "TVSMOTOR"), ("JK Tyre", "JKTYRE"),                                 # the 9 Dec misses
    ("Tata Power", "TATAPOWER"), ("Hindalco", "HINDALCO"), ("Titan", "TITAN"), ("Grasim", "GRASIM"),
    ("HDFC Life", "HDFCLIFE"), ("Nestle", "NESTLEIND"), ("Havells", "HAVELLS"), ("Dixon", "DIXON"),
    ("groww", "GROWW"), ("Paytm (One97)", "PAYTM")])
def test_common_short_names_resolve_to_a_symbol_of_the_universe(resolver, universe, text, symbol):
    r = resolver.resolve(text)
    assert r["nse_symbol"] == symbol and symbol in universe and r["in_master"] is True


@pytest.mark.parametrize("text", [
    "Tata", "Adani", "Reliance", "HDFC", "Bajaj", "ICICI", "Birla", "JSW", "Godrej", "Mahindra", "Max", "Apollo",
    "Torrent", "Jindal", "Kotak", "TVS", "Hyundai", "Hyundai Motor", "Hyundai Motor Co", "LG Electronics", "Abbott",
    "Abbott Laboratories", "Siemens AG", "Siemens Energy", "Whirlpool", "Page", "Info", "Life", "Bank", "India",
    "Central Bank", "Solar", "Vedanta Resources", "Tata Sons", "Zeta Widgets", "Reliance Infra",
    "HDFC Bank (ICICI Bank)"])
def test_group_words_parents_and_ordinary_words_stay_unresolved(resolver, text):
    assert resolver.resolve(text)["nse_symbol"] is None, text


def test_spicejet_is_named_but_stays_outside_the_universe(resolver, universe):
    """NF-2 (G018, D64 item 6): SpiceJet left this list. aliases.csv names SPICEJET (NSE bhavcopy history) - outside
    the Nifty 500, so in_master is false and the red-flag rules keep it display-only; once the NSE equity list is
    loaded (NF-3) it becomes NOT_IN_NSE_EQUITY_LIST with no symbol (test_news_resolver.py)."""
    r = resolver.resolve("SpiceJet")
    assert (r["status"], r["nse_symbol"], r["in_master"]) == ("ALIAS", "SPICEJET", False) and "SPICEJET" not in universe


def test_every_short_form_points_to_one_company_whose_name_starts_with_it(resolver, universe):
    from news.resolver import SHORT_BLOCK, norm
    assert len(resolver.short) > 100
    names = {norm(r["company_name"]): s for s, r in universe.items()}
    for short, sym in resolver.short.items():
        assert sym in universe and norm(universe[sym]["company_name"]).startswith(short + " "), (short, sym)
        assert short not in SHORT_BLOCK and short not in resolver.ambiguous
        assert not [n for n, s in names.items() if s != sym and (n == short or n.startswith(short + " "))], short


def test_an_existing_resolution_is_never_changed_by_the_new_routes(resolver):
    assert resolver.resolve("Tata Motors")["detail"].startswith("AMBIGUOUS")
    assert resolver.resolve("SBI")["status"] == "ALIAS" and resolver.resolve("Infosys Ltd")["status"] == "EXACT_NAME"
    assert resolver.resolve("Bajaj Finance")["nse_symbol"] == "BAJFINANCE"
    assert resolver.resolve("Titan Watches", "TITAN")["status"] == "EXACT_SYMBOL"      # 05-9: the name must agree
    assert resolver.resolve("zzz", "TITAN")["status"] == "UNRESOLVED"


def test_alias_and_ambiguity_files_name_only_universe_symbols_added_in_batch_4(universe):
    with (ENGINE / "news" / "aliases.csv").open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if "batch 4" in r["source"]]
    assert rows and all(r["symbol"] in universe for r in rows)
    assert all(r["alias"].split()[0].lower() in universe[r["symbol"]]["company_name"].lower() for r in rows)
    with (ENGINE / "news" / "ambiguous.csv").open(newline="", encoding="utf-8") as f:
        groups = {r["text"]: r for r in csv.DictReader(f)}
    for word in ("Tata", "Adani", "Reliance", "HDFC", "Bajaj", "ICICI", "Birla", "JSW", "Godrej", "Mahindra"):
        assert word in groups and groups[word]["source"]
        for cand in groups[word]["candidates"].split(" | "):
            if not cand.startswith("and "):
                assert cand.split(" ")[0] in universe, cand


def test_engine_re_resolves_only_what_the_reader_left_open(resolver):
    def item(text, sym, status):
        return {"fact": {"company_text": text, "ticker_text": None},
                "derived": {"resolution": {"status": status, "nse_symbol": sym, "matched_name": None,
                                           "in_master": None, "detail": None}}}
    doc = {"kind": "newspaper_facts", "date": DATE, "synthetic": False,
           "items": {"stock_calls": [item("Gabriel", None, "UNRESOLVED"), item("Titan", "SOMETHING", "ALIAS")],
                     "company_news": [item("Zeta Widgets", None, "UNRESOLVED")], "red_flags": [],
                     "views": [{"fact": {"kind": "SECTOR", "subject_text": "Indian banks"},
                                "derived": {"nse_industry": {"status": "UNMAPPED", "path": []}}},
                               {"fact": {"kind": "COMMODITY", "subject_text": "Copper"}, "derived": {"nse_industry": None}}]}}
    counts = newsfeed.upgrade_doc(doc, resolver, themes.attach_router(SectorMap.from_file(ENGINE / "news" / "sector_map.json")))
    assert counts == {"resolved": 1, "still_unresolved": 1, "sector_mapped": 1, "sector_unmapped": 0}
    calls = doc["items"]["stock_calls"]
    assert calls[0]["derived"]["resolution"]["nse_symbol"] == "GABRIEL"
    assert calls[0]["derived"]["resolution"]["detail"].startswith("re-resolved by the engine")
    assert calls[1]["derived"]["resolution"]["nse_symbol"] == "SOMETHING"          # never changed
    assert doc["items"]["views"][0]["derived"]["nse_industry"]["name"] == "Banks"
    assert doc["items"]["views"][1]["derived"]["nse_industry"] is None             # not a SECTOR view
    synthetic = {"synthetic": True, "items": {"stock_calls": [item("Gabriel", None, "UNRESOLVED")]}}
    newsfeed.upgrade_doc(synthetic, resolver, None)
    assert synthetic["items"]["stock_calls"][0]["derived"]["resolution"]["nse_symbol"] is None


# ================================================================= OPS-14: sector views and the theme map
@pytest.fixture(scope="module")
def sectors():
    return themes.attach_router(SectorMap.from_file(ENGINE / "news" / "sector_map.json"))


@pytest.mark.parametrize("text, level, name", [
    ("Indian banks", "industry", "Banks"), ("FMCG / consumer staples", "sector", "Fast Moving Consumer Goods"),
    ("Telecom operators", "sector", "Telecommunication"), ("Indian IT services and AI", "sector", "Information Technology"),
    ("Global airlines profitability", "basic_industry", "Airline"), ("Small finance banks", "industry", "Banks"),
    ("Gold loans at banks and NBFCs", "sector", "Financial Services"),
    ("Oil marketing companies (ABC, DEF)", "basic_industry", "Refineries & Marketing"),
    ("Indian auto and auto components", "sector", "Automobile and Auto Components"),
    ("Defence exports", "industry", "Aerospace & Defense"), ("Power tariffs", "sector", "Power"),
    ("Pharma", "industry", "Pharmaceuticals & Biotechnology")])
def test_sector_subjects_are_routed_by_keyword(sectors, text, level, name):
    r = sectors.map(text)
    assert (r["level"], r["name"]) == (level, name) and r["path"] and r["status"].startswith("MAPPED")
    assert validate.validate_def(r, "industry_mapping") == []


@pytest.mark.parametrize("text", [
    "EU steel safeguard: a trade defence instrument", "Retail investors and IPOs", "Banks and metals",
    "Global capability centres (GCCs)", "Premium and discretionary consumption", "it is what it is", "Gold",
    "Infrastructure spending", "Purchasing power of households"])
def test_ambiguous_or_foreign_subjects_stay_unmapped(sectors, text):
    assert sectors.map(text)["status"] == "UNMAPPED", text


def test_theme_negative_keywords_and_explicit_symbols(universe):
    tm, uni, st = themes.load_theme_map(), themes.load_universe(), themes.load_structure()
    assert themes.match_subject("EU trade defence instrument on steel", tm) == ["steel"]
    assert "gold" not in themes.match_subject("Gold loans at banks and NBFCs", tm)
    assert themes.match_subject("Gold prices", tm) == ["gold"] and themes.match_subject("Defence orders", tm) == ["defence"]
    by = {t["id"]: {s["symbol"]: s for s in themes.theme_stocks(t, uni, st, "")} for t in tm["themes"]}
    explicit = 0
    for t in tm["themes"]:
        for s in t.get("symbols") or []:
            explicit += 1
            assert s["symbol"] in universe and s["basis"], (t["id"], s)          # never a symbol outside the list
            assert universe[s["symbol"]]["company_name"] in s["basis"]
            assert by[t["id"]][s["symbol"]]["match"] in ("EXPLICIT", "NAME", "EXACT")
    assert explicit >= 11
    assert not {"JSWSTEEL", "SAIL", "TATASTEEL", "NMDC"} & set(by["copper"]) and "HINDALCO" in by["copper"]
    assert not {"HINDCOPPER", "HINDZINC", "NATIONALUM"} & set(by["steel"]) and "TATASTEEL" in by["steel"]
    assert "COALINDIA" not in by["crude_oil"] and "TITAN" in by["gold"] and "GAIL" in by["natural_gas"]
    assert {"BEL"} <= set(by["defence"]) and {"CIPLA", "LUPIN", "BIOCON"} <= set(by["pharma"])
    assert "EIDPARRY" in by["sugar"] and "JSWINFRA" in by["shipping_ports"]


# ================================================================= OPS-12: unresolved red flags are shown
def unresolved_fact(paper, page, typ="auditor_resignation", summary="The statutory auditor resigned from the airline.",
                    company="Zeta Air", date=DATE):
    return {"id": f"{paper}-p{page}-flag-1", "type": typ, "company": company, "symbol": None, "hard_event": True,
            "paper": paper, "page": page, "edition_date": date, "summary": summary, "page_label": f"sec.{page}",
            "unresolved_reason": "2B resolver: UNRESOLVED (no clear match)",
            "copy_check_status": "PASS"}       # B1-2 (G002): a text-layer page the copy check grounded


def test_unresolved_newspaper_flags_get_the_would_be_level_and_reach_latest_json():
    now = dt.datetime(2026, 12, 7, 11, 0, tzinfo=rules.IST)
    fl = [unresolved_fact("ET", 18), unresolved_fact("BS", 7), unresolved_fact("BS", 7),          # duplicate
          unresolved_fact("Mint", 9, "plant_shutdown_or_major_accident", "Flights were suspended for six days."),
          unresolved_fact("BS", 13, "sebi_or_regulator_order", "SEBI imposed a penalty of Rs 5 lakh.", "Gamma Credentials Ltd."),
          unresolved_fact("FE", 2, date="2026-10-01")]                                           # outside the lookback
    res = rules.evaluate([], fl, lambda **kw: {"status": "unresolved", "how": "x"}, now=now)
    assert res["groups"] == [] and res["counts"]["unresolved"] == 6
    rows = res["newspaper_unresolved"]
    top = rows[0]
    assert (top["company_text"], top["type"], top["would_be_level"]) == ("Zeta Air", "auditor_resignation", "CONFIRMED")
    assert top["papers"] == ["BS", "ET"] and top["mentions"] == 2 and top["hard_event"] is True
    assert sorted(top["refs"]) == [f"BS {DATE} sec.7", f"ET {DATE} sec.18"] and "two or more papers" in top["reasons"][0]
    rest = {(r["company_text"], r["type"]): r for r in rows[1:]}
    assert all(r["would_be_level"] == "SUSPECTED" for r in rest.values()) and len(rest) == 2
    doc = {"newspaper_unresolved": rows + [{"company_text": "", "type": "x"}]}
    out, total = redfeed.unresolved_for_latest(doc)
    assert total == 3 and "symbol" not in out[0] and out[0]["note"].startswith("Not in the Nifty 500 list")
    latest = {"red_flags_unresolved": out, "red_flags_unresolved_total": total, "newspapers": {"papers": []}}
    assert validate_latest_json._check_reader_quality(latest) == []
    import jsonschema_lite
    contract = json.loads((REPO / "website" / "data" / "contract_latest_2_1.json").read_text())
    sub = {"type": "object", "properties": {k: contract["properties"][k] for k in ("red_flags_unresolved",
                                                                                   "red_flags_unresolved_total")}}
    assert jsonschema_lite.check(latest, sub) == []
    many, total = redfeed.unresolved_for_latest({"newspaper_unresolved": [dict(rows[0], company_text=f"Co {i}")
                                                                           for i in range(60)]})
    assert len(many) == redfeed.UNRESOLVED_MAX == 40 and total == 60
    bad = {"red_flags_unresolved": [dict(out[0], symbol="ZETA", summary="word " * 41)], "red_flags_unresolved_total": 0}
    errs = validate_latest_json._check_reader_quality(bad)
    assert len(errs) == 3 and any("carries a symbol" in e for e in errs)


# ================================================================= OPS-15: filings
NAMES = {"SYNX": "Synthetic Xylo Industries Ltd.", "SYNY": "Synthetic Yarn Mills Ltd."}


def filing_item(**over):
    it = {"symbol": "SYNX", "company": "Synthetic Xylo Industries Limited", "type": "auditor_resignation",
          "title": "Resignation of Statutory Auditors", "link": "https://nsearchives.nseindia.com/corporate/x.pdf",
          "published_ist": "2026-12-07T09:05:00+05:30", "summary": "The statutory auditor resigned.",
          "source": "NSE-RSS Announcements"}
    it.update(over)
    return it


def test_filing_company_must_match_the_symbol():
    assert rf_filings.name_matches("Synthetic Xylo Industries Limited", "SYNX", NAMES)[0] is True
    assert rf_filings.name_matches("Synthetic Xylo", "SYNX", NAMES)[0] is True
    assert rf_filings.name_matches("Synthetic Yarn Mills", "SYNX", NAMES)[0] is False
    assert rf_filings.name_matches("Anything", "OUTSIDE", NAMES)[0] is None          # not in the list: not checked
    ok, why = rf_filings.name_matches("Xylo", "SYNX", NAMES, lambda c: {"nse_symbol": "SYNY", "status": "ALIAS"})
    assert ok is False and "is SYNY in the universe list, not SYNX" in why
    assert rf_filings.name_matches("Xylo", "SYNX", NAMES, lambda c: {"nse_symbol": "SYNX", "status": "ALIAS"})[0] is True
    doc = {"date": DATE, "items": [filing_item(), filing_item(company="Synthetic Yarn Mills Ltd", link="https://nsearchives.nseindia.com/corporate/y.pdf")]}
    problems, items = rf_filings.check_input(doc, DATE, names=NAMES)
    assert len(items) == 1 and len(problems) == 1 and "does not match NSE symbol SYNX" in problems[0]
    assert rf_filings.check_input(doc, DATE)[0] == []                                  # without names: as before


def test_filings_mode_check_uses_the_universe_list(tmp_path, capsys):
    from news import filings_mode
    f = tmp_path / "in.json"
    f.write_text(json.dumps({"date": DATE, "items": [filing_item(symbol="TITAN", company="Gabriel India Ltd")]}))
    assert filings_mode.check(f, DATE)[0] == 1
    assert "is GABRIEL in the universe list, not TITAN" in capsys.readouterr().out
    f.write_text(json.dumps({"date": DATE, "items": [filing_item(symbol="TITAN", company="Titan Company Limited"),
                                                     filing_item(symbol="ZZZNOTLISTED", company="Zeta Air Ltd",
                                                                 link="https://nsearchives.nseindia.com/corporate/z.pdf")]}))
    code, items = filings_mode.check(f, DATE)
    out = capsys.readouterr().out
    assert code == 0 and len(items) == 2 and "ZZZNOTLISTED is not in the universe list" in out


def test_a_filing_type_needs_the_title_not_only_the_readers_summary():
    def ev(**over):
        e, _, _ = rules.filing_evidence(filing_item(**over), lambda **kw: {"status": "resolved", "symbols": ["SYNX"],
                                                                           "how": "symbol"})
        return e[0]
    good = ev()
    assert good["unverified"] is False and good["hard"] is True and good["keyword"]
    assert "read by the reader task" in good["source_name"] and good["read_by"].startswith("reader task")
    only_summary = ev(title="Outcome of Board Meeting", summary="The statutory auditor resigned.")
    assert only_summary["unverified"] is True and only_summary["hard"] is False and only_summary["keyword"] is None
    assert "only the reader's summary does" in only_summary["unverified_why"]
    level, hard, reasons = rules.level_for([only_summary])
    assert level == rules.SUSPECTED and "only the reader's summary does" in reasons[0]
    assert rules.level_for([good])[0] == rules.CONFIRMED


# ================================================================= OPS-21: one headline gives symbol AND type
def test_headline_cluster_takes_symbol_and_type_from_the_same_copy(monkeypatch):
    def cluster(*members):
        items = [{"source": f"S{i}", "feed_id": f"f{i}", "title": f"t{i}", "link": f"https://example.invalid/{i}",
                  "published_ist": "2026-12-07T09:00:00+05:30", "symbol": s, "redflag_type": t}
                 for i, (s, t) in enumerate(members)]
        monkeypatch.setattr(feeds, "dedupe", lambda _items: [{"head": items[0], "duplicates": items[1:]}])
        return feeds.merge(items)[0]
    mixed = cluster(("SYNX", None), (None, "auditor_resignation"))      # used to become SYNX + auditor_resignation
    assert mixed["symbol"] == "SYNX" and mixed["redflag_type"] is None
    same = cluster((None, None), ("SYNX", "auditor_resignation"))
    assert (same["symbol"], same["redflag_type"]) == ("SYNX", "auditor_resignation")
    head = cluster(("SYNX", "guidance_cut"), ("SYNX", "auditor_resignation"))
    assert head["redflag_type"] == "guidance_cut"
    no_company = cluster((None, "auditor_resignation"), (None, None))
    assert no_company["symbol"] is None and no_company["redflag_type"] == "auditor_resignation"
    clash = cluster(("SYNX", "guidance_cut"), ("SYNY", "guidance_cut"))
    assert clash["symbol"] is None


# ================================================================= OPS-23: the text route alone is not "stale"
def test_text_route_only_partial_is_ok_with_a_detail():
    def doc(*papers):
        return {"status": "PARTIAL", "papers": list(papers)}
    tr = {"paper": "FE", "status": "PARTIAL", "pages_unconfirmed": [], "partial_reasons": ["TEXT_ROUTE"], "note": sm.TEXT_ROUTE_NOTE}
    read = {"paper": "ET", "status": "READ", "pages_unconfirmed": [], "note": None}
    st = newsfeed.status_entry(DATE, doc(tr, read), None, None)
    assert st["status"] == "ok" and st["error"] is None and "text route: 1 paper(s)" in st["detail"]
    old = {"paper": "FE", "status": "PARTIAL", "pages_unconfirmed": [], "note": sm.TEXT_ROUTE_NOTE}      # 9 Dec file
    assert newsfeed.status_entry(DATE, doc(old, read), None, None)["status"] == "ok"
    for worse in ({**tr, "partial_reasons": ["TEXT_ROUTE", "PAGES_UNREADABLE"]},
                  {**old, "pages_unconfirmed": [3]}, {**old, "note": sm.TEXT_ROUTE_NOTE + "; file(s) not read: 'x'"},
                  {"paper": "FE", "status": "PARTIAL", "pages_unconfirmed": [], "note": "2 page(s) not reported"}):
        assert newsfeed.status_entry(DATE, doc(worse, read), None, None)["status"] == "stale"
    assert newsfeed.status_entry(DATE, doc(read, read), None, None) == {"status": "ok", "error": None, "asof": DATE}
    failed = {"paper": "FE", "status": "FAILED", "pages_unconfirmed": [], "note": "x"}
    assert newsfeed.status_entry(DATE, doc(failed, failed), None, None)["status"] == "failed"


# ================================================================= website and contract carry the new fields
def test_contract_glossary_and_page_script_know_the_new_fields():
    contract = json.loads((REPO / "website" / "data" / "contract_latest_2_1.json").read_text())
    paper = contract["properties"]["newspapers"]["properties"]["papers"]["items"]["properties"]
    assert {"pages_unreadable", "verify", "unit", "uploaded_at_ist"} <= set(paper)
    assert "page_label" in contract["properties"]["newspaper_views"]["items"]["properties"]
    assert "red_flags_unresolved" in contract["properties"] and contract["properties"]["red_flags_unresolved"]["maxItems"] == 40
    terms = json.loads((REPO / "website" / "data" / "glossary.json").read_text())["terms"]
    assert {"pages_unreadable", "verify_record", "page_label", "red_flags_unresolved"} <= set(terms)
    js = (REPO / "website" / "assets" / "app.js").read_text()
    assert "function pageLabel(" in js and "unresolvedFlagsHtml()" in js and "verify: not recorded" in js
    assert "' p.' + esc(v.page)" not in js                               # every citation goes through the label


def test_a_failed_second_lookup_shows_in_the_news_status(monkeypatch):
    """05-10: the engine's own look-up of names the reader left open failed silently; the reader's entry said ok."""
    def broken():
        raise ValueError("news_reader.json: mode must be claude_session")
    monkeypatch.setattr(newsfeed, "_upgraders", broken)

    def entry(*statuses):
        doc = {"status": "x", "papers": [{"paper": p, "status": s} for p, s in zip(("FE", "ET"), statuses)], "items": {}}
        assert "error" in newsfeed.upgrade_doc(doc)
        return newsfeed.status_entry(DATE, doc, None, None)
    ok = entry("READ", "READ")
    assert ok["status"] == "stale" and "not looked up again" in ok["error"] and "mode must be claude_session" in ok["error"]
    part = entry("READ", "PARTIAL")
    assert part["status"] == "stale" and "reader status" in part["error"] and "not looked up again" in part["error"]
    none = entry("FAILED", "FAILED")
    assert none["status"] == "failed" and "no paper read" in none["error"]
