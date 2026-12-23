"""GR-2 (plan item 4, gap G169; register D95, D96, D100): the Gemini reader's facts files -> branch news-facts.

Everything here is SYNTHETIC: made-up companies, numbers and summaries; no newspaper text. No network: the
download is tested with a fake `http` callable, the publish with a temporary bare git repository.
"""
from __future__ import annotations

import copy
import datetime as dt
import http.client
import io
import json
import subprocess
import urllib.error
from pathlib import Path

import pytest

from news import gemini_import as gi
from news import validate
from redflags import company_map, news_adapter, rules

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
DATE = "2026-12-16"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime(2026, 12, 16, 10, 22, tzinfo=IST)
# the mode is fixed here (05-10): the tests of the state before the switch hold after GR-4 too
CFG = {**json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8")), "mode": "claude_session"}
SWITCHED = {**CFG, "mode": "gemini_script"}
FID = {"BS": "1BSfactsSYNTHETICfileId0001", "ET": "1ETfactsSYNTHETICfileId0002", "FE": "1FEfactsSYNTHETICfileId0003",
       "Mint": "1MintfactsSYNTHETICfileId04", "MAG1": "1MAGfactsSYNTHETICfileId005", "BS2": "1BS2factsSYNTHETICfileId06"}
MANIFEST_ID = "1DayManifestSYNTHETICfileId7"


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """The import's retry waits (05-4) are recorded, never slept."""
    waits = []
    monkeypatch.setattr(gi.time, "sleep", waits.append)
    return waits


# ---------------------------------------------------------------- SYNTHETIC builders
def notes(first, last, status="READ", skip=()):
    return [{"page": p, "status": status} for p in range(first, last + 1) if p not in skip]


def call(page, company, ticker=None, summary="Synthetic analyst sees steady order growth; buy with a stop."):
    return {"page": page, "company_text": company, "ticker_text": ticker, "action_text": "Buy", "action": "BUY",
            "entry_text": "Rs 812", "target_text": "Rs 905", "stop_loss_text": "Rs 770", "horizon_text": "3 months",
            "expert_name": "A. Synthetic", "firm": "Synthetic Securities", "call_type": "technical",
            "summary": summary}


def flag(page, company, typ="auditor_resignation", summary="Statutory auditor of the company resigns citing lack of information."):
    return {"page": page, "company_text": company, "ticker_text": None, "type": typ, "other_text": None,
            "below_investment_grade_or_default": None, "alleged_by_regulator": None, "summary": summary}


def chunk(**lists):
    out = {k: [] for k in ("page_notes", "market_views", "views", "stock_calls", "company_news", "red_flags",
                           "macro_figures")}
    out.update(lists)
    return out


def macro(page, name="CPI inflation", value="4.1%"):
    return {"page": page, "name": name, "value_text": value, "unit_text": "%", "period_text": "November", "summary": None}


def paper_doc(code, *, file_index=1, total=12, status="READ", ch=None, name=None, unread=(), empty=False):
    """A block that is READ carries at least one fact (05-2), so a chunk with page notes only gets one macro figure on
    its first READ page; empty=True keeps it without any fact."""
    ch = ch if ch is not None else chunk(page_notes=notes(1, total))
    read = [n["page"] for n in ch["page_notes"] if n["status"] == "READ"]
    if read and not empty and not any(ch[k] for k in ch if k != "page_notes"):
        ch = {**ch, "macro_figures": [macro(read[0])]}
    blocks = [{"first": 1, "last": total, "status": "READ" if status != "TOO_BIG" else "UNREAD", "attempts": 1,
               "error": None, "at": "2026-12-16 09:45:00 IST"}]
    return {"kind": "gemini_paper_facts", "schema_version": 1, "date": DATE, "source": "gemini", "model": "synthetic-model",
            "paper_code": code, "file_index": file_index, "file_name": name or f"{code} SYNTHETIC 16-12-2026.pdf",
            "size_bytes": 1000, "total_pages": total if status != "TOO_BIG" else None, "status": status,
            "error": None, "blocks": blocks, "unread_pages": list(unread), "chunk": ch,
            "updated_at": "2026-12-16 10:20:00 IST"}


def manifest(papers, *, state="DONE", unread_blocks=()):
    return {"kind": "gemini_day_manifest", "schema_version": 1, "date": DATE, "state": state,
            "model": "synthetic-model", "requests_used": 9, "budget": 18,
            "papers": [{"code": d["paper_code"], "file_index": d["file_index"], "file_name": d["file_name"],
                        "status": d["status"], "error": d.get("error"), "total_pages": d["total_pages"],
                        "facts_file_id": fid} for d, fid in papers],
            "unread_blocks": list(unread_blocks), "notes": []}


def bs_sample():
    """BS: 12 pages, a stock call on SBI (alias -> SBIN), a red flag, a sector view, and one item on an
    unknown company."""
    ch = chunk(page_notes=notes(1, 12),
               stock_calls=[call(3, "SBI"), call(4, "Zyxwv Quantum Widgets")],
               red_flags=[flag(5, "State Bank")],
               views=[{"page": 6, "kind": "SECTOR", "subject_text": "Banks", "stance": "BULLISH", "horizon_text": None,
                       "expert_name": None, "firm": None, "summary": "Synthetic view: lenders gain from credit growth."}],
               macro_figures=[{"page": 7, "name": "CPI inflation", "value_text": "4.1%", "unit_text": "%",
                               "period_text": "November", "summary": None}])
    return paper_doc("BS", ch=ch)


def convert(docs_by_id, man, cfg=CFG):
    resolver = gi.make_resolver(cfg)
    return gi.convert(man, docs_by_id, DATE, cfg, resolver=resolver, now=NOW)


def one_paper(doc, fid="BS", **mk):
    return convert({FID[fid]: doc}, manifest([(doc, FID[fid])], **mk))


def item_list(facts, kind):
    return facts["items"][kind]


# ---------------------------------------------------------------- G169 named tests
def test_converts_bs_sample_to_news_facts():
    code, report, facts = one_paper(bs_sample())
    assert code == 0 and facts is not None
    assert validate.validate_def(facts, "facts_file") == []
    assert facts["mode"] == "gemini_script" and facts["synthetic"] is False and facts["date"] == DATE
    bs = next(p for p in facts["papers"] if p["paper"] == "BS")
    assert bs["status"] == "READ" and bs["pages_total"] == 12 and bs["pages_read"] == 12
    others = [p for p in facts["papers"] if p["paper"] != "BS"]
    assert [p["status"] for p in others] == ["MISSING"] * 3            # no PDF of FE / ET / Mint today
    assert facts["status"] == "PARTIAL"
    sc = item_list(facts, "stock_calls")[0]
    assert sc["id"] == "BS-p3-call-1"
    assert sc["source"] == {"paper": "BS", "date": DATE, "page": 3, "unit": "pdf_page", "reader": "gemini"}
    assert sc["derived"]["resolution"]["nse_symbol"] == "SBIN"
    assert sc["derived"]["entry"]["value"] == 812.0 and sc["derived"]["target"]["value"] == 905.0
    assert sc["copy_check"]["status"] == "NO_PAPER_TEXT"
    for kind in ("stock_calls", "red_flags", "views", "macro_figures"):
        assert all(it["source"]["reader"] == "gemini" for it in item_list(facts, kind))
    assert report["mode"] == "gemini_script" and report["status"] == "PARTIAL"


def test_red_flag_is_suspected_only():
    bs = paper_doc("BS", ch=chunk(page_notes=notes(1, 12), red_flags=[flag(5, "Synthalpha Steel Limited")]))
    et = paper_doc("ET", ch=chunk(page_notes=notes(1, 12), red_flags=[flag(2, "Synthalpha Steel Limited")]))
    code, _, facts = convert({FID["BS"]: bs, FID["ET"]: et}, manifest([(bs, FID["BS"]), (et, FID["ET"])]))
    assert code == 0
    flat, ignored = news_adapter.from_news_facts(facts)
    assert len(flat) == 2 and not ignored
    for f in flat:
        f.pop("unresolved_reason", None)
        f["symbol"] = "SYN_ALPHA"
        assert f["reader"] == "gemini"
    uni = company_map.Universe.load(ENGINE / "tests" / "fixtures" / "redflags" / "SYNTHETIC_universe.csv")

    def resolve(**kw):
        return company_map.resolve(uni, **kw)

    res = rules.evaluate([], flat, resolve, now=NOW, lookback_days=30, future_hours=2)
    (g,) = res["groups"]
    # a hard event (auditor resignation) in two papers would be CONFIRMED from the Claude reader; from Gemini it is
    # SUSPECTED only (D96) until an NSE filing confirms it
    assert g["level"] == "SUSPECTED"
    assert any("Gemini" in r for r in g["reasons"])
    # even a grounded-looking copy-check status cannot lift a Gemini item (the reader label decides)
    for f in flat:
        f["copy_check_status"] = "PASS"
    (g2,) = rules.evaluate([], flat, resolve, now=NOW, lookback_days=30, future_hours=2)["groups"]
    assert g2["level"] == "SUSPECTED"


def test_copy_check_drops_long_quotes():
    quote = ('The chief executive said "we will keep investing in new plants across the country even if '
             'demand stays weak for the next two years" at the meet.')
    short = 'He called it "a strong quarter" and kept guidance.'
    long_summary = " ".join(f"w{i}" for i in range(55))
    ch = chunk(page_notes=notes(1, 12),
               stock_calls=[call(3, "SBI", summary=quote), call(4, "SBI", summary=short),
                            call(5, "SBI", summary=long_summary), call(6, "SBI", summary=None)])
    code, report, facts = one_paper(paper_doc("BS", ch=ch))
    assert code == 0
    a, b, c, d = item_list(facts, "stock_calls")
    assert a["fact"]["summary"] is None and a["copy_check"]["status"] == "REMOVED_COPY_RUN"
    assert "quoted" in a["copy_check"]["detail"]
    assert b["fact"]["summary"] == short and b["copy_check"]["status"] == "NO_PAPER_TEXT"
    assert len(c["fact"]["summary"].split()) <= 40 and c["copy_check"]["words"] == 40
    assert "trimmed" in c["copy_check"]["detail"]
    assert d["copy_check"]["status"] == "NO_SUMMARY"
    assert report["copy_check"]["counts"]["REMOVED_COPY_RUN"] == 1


DEBRIS = [('US core PCE inflation (MoM)}{"unused":null}', "US core PCE inflation (MoM)"),
          ('CY2026 (as of Dec 18, 2026)}{"unused":nu', "CY2026 (as of Dec 18, 2026)"),
          ('4.1%","unit_text":null', "4.1%"), ('November"},{"page', "November")]


@pytest.mark.parametrize("raw,clean", DEBRIS)
def test_json_debris_is_cut(raw, clean):
    ch = chunk(page_notes=notes(1, 12), macro_figures=[{"page": 7, "name": raw, "value_text": "4.1%", "unit_text": "%",
                                                       "period_text": raw[:40], "summary": None}])
    code, report, facts = one_paper(paper_doc("BS", ch=ch))
    (it,) = item_list(facts, "macro_figures")
    assert it["fact"]["name"] == clean and "{" not in it["fact"]["period_text"]
    assert any("broken JSON" in (x["detail"] or "") for x in report["copy_check"]["log"])


@pytest.mark.parametrize("text", ['He called it "a strong quarter": steady', "Rs 1,250 (from Rs 1,100)", 'the "AI", "cloud" pair'])
def test_normal_text_is_not_cut(text):
    assert gi.cut_debris(text) == text


def test_unknown_company_kept_unresolved():
    code, _, facts = one_paper(bs_sample())
    unknown = item_list(facts, "stock_calls")[1]
    assert unknown["fact"]["company_text"] == "Zyxwv Quantum Widgets"
    assert unknown["derived"]["resolution"]["status"] == "UNRESOLVED"
    assert unknown["derived"]["resolution"]["nse_symbol"] is None


# ---------------------------------------------------------------- 05-2: a block without any fact is not read
def test_a_block_without_any_item_makes_the_paper_partial():
    """19 Dec 2026, Mint: 16 of 16 pages READ, every item from pages 13-16."""
    doc = paper_doc("Mint", total=16, ch=chunk(page_notes=notes(1, 16), stock_calls=[call(13, "SBI")]))
    doc["blocks"] = [{"first": 1, "last": 12, "status": "READ"}, {"first": 13, "last": 16, "status": "READ"}]
    code, _, facts = one_paper(doc, "Mint")
    m = _status(facts, "Mint")
    assert m["status"] == "PARTIAL" and m["partial_reasons"] == ["EMPTY_PAGES"] and m["pages_read"] == 4
    assert m["pages_unconfirmed"] == list(range(1, 13)) and "pages 1-12: no fact came back" in m["note"]
    assert validate.validate_def(facts, "facts_file") == []


def test_a_paper_with_no_fact_at_all_is_failed():
    doc = paper_doc("BS", empty=True)
    (et, et_id) = _et_good()
    code, _, facts = convert({FID["BS"]: doc, et_id: et}, manifest([(doc, FID["BS"]), (et, et_id)]))
    assert _status(facts, "BS")["status"] == "FAILED" and _status(facts, "ET")["status"] == "READ"


def test_pages_marked_as_holding_nothing_stay_read_and_are_named():
    ch = chunk(page_notes=notes(1, 12, "NO_RELEVANT_CONTENT") + notes(13, 24), macro_figures=[macro(14)])
    doc = paper_doc("BS", total=24, ch=ch)
    doc["blocks"] = [{"first": 1, "last": 12, "status": "READ"}, {"first": 13, "last": 24, "status": "READ"}]
    _, _, facts = one_paper(doc)
    b = _status(facts, "BS")
    assert b["status"] == "READ" and b["pages_read"] == 24 and "pages 1-12: reported as holding nothing" in b["note"]


def test_a_block_the_script_found_empty_twice_is_partial():
    doc = paper_doc("BS", total=24, status="PARTIAL", ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    doc["blocks"] = [{"first": 1, "last": 12, "status": "READ"}, {"first": 13, "last": 24, "status": "EMPTY"}]
    man = manifest([(doc, FID["BS"])], unread_blocks=[{"code": "BS", "file": doc["file_name"], "first": 13, "last": 24,
                                                       "reason": "EMPTY_PAGES: no fact came back in two answers"}])
    _, _, facts = convert({FID["BS"]: doc}, man)
    b = _status(facts, "BS")
    assert b["status"] == "PARTIAL" and b["partial_reasons"] == ["EMPTY_PAGES"] and "13-24" in b["note"]


# ---------------------------------------------------------------- 05-3: today's edition only
def test_a_file_named_for_an_earlier_day_is_refused():
    old = paper_doc("FE", name="Delhi_FE_15-12-2026.pdf", ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    et, et_id = _et_good()
    code, _, facts = convert({FID["FE"]: old, et_id: et}, manifest([(old, FID["FE"]), (et, et_id)]))
    fe = _status(facts, "FE")
    assert fe["status"] == "MISSING" and "the file name says 2026-12-15" in fe["note"] and fe["pages_read"] == 0
    assert all(it["source"]["paper"] == "ET" for it in item_list(facts, "stock_calls"))


@pytest.mark.parametrize("name,printed,status,reason", [
    ("FE.pdf", ["2026-12-16"], "READ", None), ("FE.pdf", ["2026-12-15"], "MISSING", None),
    ("FE.pdf", None, "PARTIAL", "EDITION_NOT_PROVEN"), ("Delhi_FE_16-12-2026.pdf", ["2026-12-15"], "PARTIAL", "EDITION_NOT_PROVEN"),
    ("Delhi_FE_16-12-2026.pdf", ["2026-12-15", "2026-12-16"], "READ", None), ("FE-Delhi 16-12.pdf", None, "READ", None),
    ("FE 17-12-2026.pdf", [], "PARTIAL", "EDITION_NOT_PROVEN"), ("FE 17-12-2026.pdf", ["2026-12-16"], "READ", None)])
def test_the_printed_date_and_the_file_name_decide_the_edition(name, printed, status, reason):
    fe, (et, et_id) = paper_doc("FE", name=name), _et_good()
    if printed is not None:
        fe["edition_dates"] = printed
    _, _, facts = convert({FID["FE"]: fe, et_id: et}, manifest([(fe, FID["FE"]), (et, et_id)]))
    r = _status(facts, "FE")
    assert r["status"] == status and r.get("partial_reasons", []) == ([reason] if reason else [])
    assert validate.validate_def(facts, "facts_file") == []


def test_a_weekly_supplement_dated_ahead_is_todays():
    et = paper_doc("ET", ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    w = paper_doc("ET", file_index=2, total=4, name="ET Wealth 16 - 22  Dec 2026.pdf")
    _, _, facts = convert({FID["ET"]: et, FID["BS2"]: w}, manifest([(et, FID["ET"]), (w, FID["BS2"])]))
    assert _status(facts, "ET")["status"] == "READ" and _status(facts, "ET")["pages_total"] == 16


# ---------------------------------------------------------------- 05-13: the same paper uploaded twice
def test_duplicate_upload_counts_once():
    one = paper_doc("ET", ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    two = copy.deepcopy(one)
    two.update(file_index=2, file_name="ET SYNTHETIC 16-12-2026 (1).pdf")
    two["chunk"]["stock_calls"][0]["summary"] = "The second reading words it another way."
    _, _, facts = convert({FID["ET"]: one, FID["BS2"]: two}, manifest([(one, FID["ET"]), (two, FID["BS2"])]))
    et = _status(facts, "ET")
    assert len(item_list(facts, "stock_calls")) == 1 and et["pages_total"] == 12 and et["status"] == "READ"
    assert "the same PDF as" in et["note"]


def test_an_item_repeated_word_for_word_on_its_page_counts_once():
    ch = chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI"), call(3, "SBI"), call(4, "SBI")])
    _, report, facts = one_paper(paper_doc("BS", ch=ch))
    assert [c["source"]["page"] for c in item_list(facts, "stock_calls")] == [3, 4]
    assert any("exact repeat" in d for d in report["items_dropped"])


# ---------------------------------------------------------------- AS-25: no item from a page the reader could not read
def _every_list(page):
    return {"market_views": [{"page": page, "market_text": "Nifty", "stance": "BULLISH", "levels_text": None, "horizon_text": None,
                              "expert_name": None, "firm": None, "summary": "Synthetic."}],
            "views": [{"page": page, "kind": "SECTOR", "subject_text": "Banks", "stance": "BULLISH", "horizon_text": None,
                       "expert_name": None, "firm": None, "summary": "Synthetic."}],
            "stock_calls": [call(page, "SBI")], "red_flags": [flag(page, "State Bank")], "macro_figures": [macro(page)],
            "company_news": [{"page": page, "company_text": "SBI", "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
                              "summary": "Synthetic."}]}


def test_as25_items_on_an_unreadable_page_are_dropped_with_a_count_and_a_reason():
    good, bad = _every_list(3), _every_list(5)
    ch = chunk(page_notes=notes(1, 4) + notes(5, 5, "UNREADABLE") + notes(6, 12), **{k: good[k] + bad[k] for k in good})
    code, report, facts = one_paper(paper_doc("BS", ch=ch))
    assert code == 0 and validate.validate_def(facts, "facts_file") == []
    assert {k: [x["source"]["page"] for x in v] for k, v in facts["items"].items()} == {k: [3] for k in good}
    lines = [d for d in report["items_dropped"] if "UNREADABLE" in d]
    assert len(lines) == 6 and "BS red_flags: 'State Bank' on p.5, a page the reader marked UNREADABLE - not used (AS-25)" in lines
    b = _status(facts, "BS")
    assert (b["status"], b["pages_read"], b["pages_unreadable"]) == ("PARTIAL", 11, 1)
    assert b["note"].startswith("1 page(s) UNREADABLE (5), 6 item(s) on them not used (1 red flag(s))")


def test_as25_the_page_is_compared_in_paper_pages_when_a_paper_has_two_files():
    one = paper_doc("BS", ch=chunk(page_notes=notes(1, 12), red_flags=[flag(2, "State Bank")]))
    two = paper_doc("BS", file_index=2, total=4, name="BS SYNTHETIC part 2 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 4, skip=(2,)) + notes(2, 2, "UNREADABLE"),
                             red_flags=[flag(2, "State Bank"), flag(3, "State Bank")]))
    _, report, facts = convert({FID["BS"]: one, FID["BS2"]: two}, manifest([(one, FID["BS"]), (two, FID["BS2"])]))
    assert [x["source"]["page"] for x in item_list(facts, "red_flags")] == [2, 15]      # page 2 of file 2 = paper page 14
    assert [d for d in report["items_dropped"] if "UNREADABLE" in d] == [
        "BS red_flags: 'State Bank' on p.14, a page the reader marked UNREADABLE - not used (AS-25)"]


@pytest.mark.parametrize("page_notes", [
    [], notes(1, 12, skip=(5,)), notes(1, 12, "NO_RELEVANT_CONTENT"),
    notes(5, 5, "UNREADABLE") + notes(1, 12)])                                          # the last note of a page wins
def test_as25_without_an_unreadable_note_the_item_stays(page_notes):
    bs, et = paper_doc("BS", ch=chunk(page_notes=page_notes, red_flags=[flag(5, "State Bank")])), paper_doc("ET")
    _, report, facts = convert({FID["BS"]: bs, FID["ET"]: et}, manifest([(bs, FID["BS"]), (et, FID["ET"])]))
    assert len(item_list(facts, "red_flags")) == 1 and not any("UNREADABLE" in d for d in report["items_dropped"])


# ---------------------------------------------------------------- 05-14, 05-17: page count and page log
def test_an_unproven_page_count_is_partial_and_the_page_log_is_compared():
    doc = bs_sample()
    doc.update(reason_code="PAGES_UNPROVEN", error="the answers gave different page counts: 12, 30",
               page_log={"pages_read": 0, "pages_no_content": 0, "complete": False})
    _, report, facts = one_paper(doc)
    b = _status(facts, "BS")
    assert b["status"] == "PARTIAL" and b["partial_reasons"] == ["PAGES_UNPROVEN"] and "different page counts" in b["note"]
    assert report["page_logs"]["BS #1"]["pages_read"] == 0 and any("page log counts 0" in e for e in report["errors"])


# ---------------------------------------------------------------- missing, never guessed
def test_too_big_file_shows_as_missing():
    doc = paper_doc("ET", status="TOO_BIG", ch=chunk())
    doc["error"] = "over 100 MB: two halves would still be over 50 MB"
    code, report, facts = convert({FID["ET"]: doc}, manifest([(doc, FID["ET"])]))
    et = next(p for p in facts["papers"] if p["paper"] == "ET")
    assert et["status"] == "MISSING" and "TOO_BIG" in et["note"] and et["pages_read"] == 0
    assert facts["status"] == "NO_PAPERS"


def test_unread_block_pages_are_unconfirmed_never_guessed():
    doc = paper_doc("BS", total=24, status="PARTIAL", ch=chunk(page_notes=notes(1, 12)))
    doc["blocks"].append({"first": 13, "last": 24, "status": "UNREAD", "attempts": 0, "error": None, "at": None})
    man = manifest([(doc, FID["BS"])], state="BUDGET_USED",
                   unread_blocks=[{"code": "BS", "file": doc["file_name"], "first": 13, "last": 24, "reason": "BUDGET_USED"}])
    code, _, facts = convert({FID["BS"]: doc}, man)
    bs = next(p for p in facts["papers"] if p["paper"] == "BS")
    assert bs["status"] == "PARTIAL" and bs["pages_read"] == 12
    assert bs["pages_unconfirmed"] == list(range(13, 25))
    assert "PAGES_NOT_REPORTED" in bs["partial_reasons"] and "13-24" in bs["note"] and "BUDGET_USED" in bs["note"]


def test_unreadable_pages_are_counted_not_read():
    ch = chunk(page_notes=notes(1, 12, skip=(4, 5)) + [{"page": 4, "status": "UNREADABLE"}, {"page": 5, "status": "UNREADABLE"}])
    code, _, facts = one_paper(paper_doc("BS", status="PARTIAL", ch=ch, unread=(4, 5)))
    bs = next(p for p in facts["papers"] if p["paper"] == "BS")
    assert bs["status"] == "PARTIAL" and bs["pages_read"] == 10 and bs["pages_unreadable"] == 2
    assert "PAGES_UNREADABLE" in bs["partial_reasons"]


def test_unknown_total_pages_is_partial():
    doc = paper_doc("BS", ch=chunk(page_notes=notes(1, 12)))
    doc["total_pages"] = None
    code, _, facts = one_paper(doc)
    bs = next(p for p in facts["papers"] if p["paper"] == "BS")
    assert bs["status"] == "PARTIAL" and bs["pages_total"] is None and "PAGES_NOT_REPORTED" in bs["partial_reasons"]


def test_facts_file_that_did_not_download_is_failed_not_guessed():
    doc = bs_sample()
    code, report, facts = convert({}, manifest([(doc, FID["BS"])]))
    assert facts is None and code == 1                                  # nothing attempted could be read
    bs = next(p for p in report["papers"] if p["paper"] == "BS")
    assert bs["status"] == "FAILED" and "not downloaded" in bs["note"]


def test_second_file_of_a_paper_is_numbered_on():
    one = paper_doc("BS", total=12, ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    two = paper_doc("BS", file_index=2, total=4, name="BS Wealth SYNTHETIC 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 4), stock_calls=[call(2, "SBI")]))
    code, _, facts = convert({FID["BS"]: one, FID["BS2"]: two}, manifest([(one, FID["BS"]), (two, FID["BS2"])]))
    bs = next(p for p in facts["papers"] if p["paper"] == "BS")
    assert bs["pages_total"] == 16 and bs["pages_read"] == 16 and bs["status"] == "READ"
    assert [it["source"]["page"] for it in item_list(facts, "stock_calls")] == [3, 14]
    assert "pages 13-16" in bs["note"]


def test_magazine_is_an_extra_source():
    mag = paper_doc("MAG1", total=6, name="Synthetic Weekly 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 6), stock_calls=[call(2, "SBI")]))
    code, _, facts = convert({FID["MAG1"]: mag}, manifest([(mag, FID["MAG1"])]))
    assert code == 0 and validate.validate_def(facts, "facts_file") == []
    (x,) = facts["extra_sources"]
    assert x["paper"] == "MAG1" and x["status"] == "READ" and x["name"]
    assert item_list(facts, "stock_calls")[0]["id"] == "MAG1-p2-call-1"


def test_invalid_item_is_dropped_and_named():
    bad = call(3, "SBI")
    bad["action"] = "MOON"
    code, report, facts = one_paper(paper_doc("BS", ch=chunk(page_notes=notes(1, 12), stock_calls=[bad, call(4, "SBI")])))
    assert len(item_list(facts, "stock_calls")) == 1
    assert any("stock_calls" in d for d in report["items_dropped"])


def test_a_doc_for_another_day_or_paper_is_refused():
    doc = bs_sample()
    doc["date"] = "2026-12-15"
    code, report, facts = one_paper(doc)
    assert facts is None
    assert any("2026-12-15" in e for e in report["errors"] + [p["note"] or "" for p in report["papers"]])


def test_all_four_papers_read_is_ok():
    docs, pairs = {}, []
    for c in ("FE", "ET", "Mint", "BS"):
        d = paper_doc(c)
        docs[FID[c]] = d
        pairs.append((d, FID[c]))
    code, _, facts = convert(docs, manifest(pairs))
    assert facts["status"] == "OK"


def test_no_papers_day():
    code, report, facts = convert({}, manifest([], state="NO_PAPERS"))
    assert code == 0 and facts["status"] == "NO_PAPERS"
    assert all(p["status"] == "MISSING" for p in facts["papers"])


# ---------------------------------------------------------------- download (link only, no Drive API)
class FakeHttp:
    def __init__(self, files, final_host="drive.usercontent.google.com"):
        self.files, self.final_host, self.urls = files, final_host, []

    def __call__(self, url):
        self.urls.append(url)
        fid = url.split("id=")[-1]
        if fid not in self.files:
            return f"https://{self.final_host}/download?id={fid}", b"<!DOCTYPE html><html>Sign in</html>"
        return f"https://{self.final_host}/download?id={fid}", json.dumps(self.files[fid]).encode()


def test_download_uses_the_share_link_only(tmp_path):
    doc = bs_sample()
    http = FakeHttp({MANIFEST_ID: manifest([(doc, FID["BS"])]), FID["BS"]: doc})
    man, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=http)
    assert errors == [] and docs[FID["BS"]]["paper_code"] == "BS"
    assert all(u.startswith("https://drive.google.com/uc?export=download&id=") for u in http.urls)
    assert (tmp_path / f"gemini_day_{DATE}.json").exists()


def test_download_refuses_bad_ids_hosts_and_html(tmp_path):
    with pytest.raises(gi.GeminiImportError):
        gi.download_url("../etc/passwd")
    with pytest.raises(gi.GeminiImportError):
        gi.download_url("short")
    doc = bs_sample()
    http = FakeHttp({MANIFEST_ID: manifest([(doc, FID["BS"])])})             # facts file not shared
    man, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=http)
    assert docs == {} and any("not shared" in e for e in errors)
    evil = FakeHttp({MANIFEST_ID: manifest([])}, final_host="evil.example.com")
    with pytest.raises(gi.GeminiImportError):
        gi.download_day(MANIFEST_ID, DATE, tmp_path, http=evil)


# 05-4 (audit 22 Dec 2026): one network error on one file must not kill the import
def _faulty(good, fid, faults):
    faults = list(faults)

    def http(url):
        if fid in url and faults:
            f = faults.pop(0)
            if isinstance(f, Exception):
                raise f
            return f
        return good(url)
    return http


def _http_error(code):
    return urllib.error.HTTPError("https://drive.google.com/", code, "synthetic", {}, io.BytesIO())


@pytest.mark.parametrize("fault", [_http_error(500), _http_error(429), TimeoutError("timed out"),
                                   http.client.IncompleteRead(b"x"), urllib.error.URLError("reset"),
                                   ("https://drive.google.com/x", b"<html>Sign in</html>")])
def test_one_failed_download_is_retried(tmp_path, no_waiting, fault):
    doc = bs_sample()
    good = FakeHttp({MANIFEST_ID: manifest([(doc, FID["BS"])]), FID["BS"]: doc})
    man, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=_faulty(good, FID["BS"], [fault, fault]))
    assert errors == [] and docs[FID["BS"]]["paper_code"] == "BS" and no_waiting == [5, 15]


def test_a_file_that_keeps_failing_fails_only_its_paper(tmp_path, no_waiting):
    bs, (et, et_id) = bs_sample(), _et_good()
    good = FakeHttp({MANIFEST_ID: manifest([(bs, FID["BS"]), (et, et_id)]), FID["BS"]: bs, et_id: et})
    man, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=_faulty(good, FID["BS"], [_http_error(503)] * 9))
    assert set(docs) == {et_id} and len(errors) == 1 and "HTTP 503" in errors[0] and no_waiting == [5, 15, 30]
    code, _, facts = convert(docs, man)
    assert code == 0 and _status(facts, "BS")["status"] == "FAILED" and _status(facts, "ET")["status"] == "READ"


def test_a_refused_file_is_not_retried_and_the_retries_have_a_time_limit(tmp_path, no_waiting, monkeypatch):
    doc = bs_sample()
    good = FakeHttp({MANIFEST_ID: manifest([(doc, FID["BS"])]), FID["BS"]: doc})
    _, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=_faulty(good, FID["BS"], [_http_error(404)]))
    assert docs == {} and "HTTP 404" in errors[0] and no_waiting == []
    monkeypatch.setattr(gi, "DOWNLOAD_BUDGET_S", 0)
    _, docs, errors = gi.download_day(MANIFEST_ID, DATE, tmp_path, http=_faulty(good, FID["BS"], [_http_error(500)]))
    assert docs == {} and no_waiting == []


def test_download_refuses_a_manifest_for_another_day(tmp_path):
    m = manifest([])
    m["date"] = "2026-12-15"
    with pytest.raises(gi.GeminiImportError):
        gi.download_day(MANIFEST_ID, DATE, tmp_path, http=FakeHttp({MANIFEST_ID: m}))


def test_no_drive_api_or_key_in_the_importer():
    text = (ENGINE / "news" / "gemini_import.py").read_text(encoding="utf-8")
    for needle in ("googleapis.com", "drive/v3", "Authorization", "GEMINI_API_KEY", "service_account"):
        assert needle not in text


# ---------------------------------------------------------------- publish and the morning run
def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=str(cwd),
                          capture_output=True, text=True, check=True)


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    clone = tmp_path / "clone"
    git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    (clone / "README.txt").write_text("synthetic")
    git("add", "README.txt", cwd=clone)
    git("commit", "-qm", "init", cwd=clone)
    git("push", "-q", "origin", "HEAD", cwd=clone)
    return remote, clone


def remote_files(remote, branch="news-facts"):
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", branch], cwd=str(remote), capture_output=True, text=True)
    return r.stdout.split()


def written(tmp_path):
    out = tmp_path / "out"
    code, _, _ = gi.convert_and_write(manifest([(bs_sample(), FID["BS"])]), {FID["BS"]: bs_sample()}, DATE, CFG, out,
                                      now=NOW)
    assert code == 0
    return out


def test_publish_before_the_switch_goes_to_the_gemini_folder(tmp_path, repo):
    remote, clone = repo
    out = written(tmp_path)
    assert gi.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    assert sorted(remote_files(remote)) == [f"gemini/{DATE}/facts_{DATE}.json", f"gemini/{DATE}/run_report_{DATE}.json",
                                            "gemini/runs.log", "website/vercel.json"]
    # the Claude reader's edition path stays untouched until GR-4 (D96)
    assert f"{DATE}/facts_{DATE}.json" not in remote_files(remote)
    assert gi.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0       # same files again: no new commit
    log = subprocess.run(["git", "log", "--oneline", "news-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 1


def test_publish_after_the_switch_is_the_edition(tmp_path, repo):
    remote, clone = repo
    out = written(tmp_path)
    cfg = {**CFG, "mode": "gemini_script"}
    assert gi.publish(out, DATE, cfg, repo=clone, sleep=lambda s: None) == 0
    assert f"{DATE}/facts_{DATE}.json" in remote_files(remote) and "runs.log" in remote_files(remote)
    line = subprocess.run(["git", "show", "news-facts:runs.log"], cwd=str(remote), capture_output=True, text=True).stdout
    assert f"{DATE} PARTIAL gemini_script" in line


def test_publish_refuses_page_text_or_pdf(tmp_path, repo):
    remote, clone = repo
    out = written(tmp_path)
    (out / "page.pdf").write_bytes(b"%PDF")
    assert gi.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0       # only the two files are copied
    assert not any(f.endswith(".pdf") for f in remote_files(remote))


def test_publish_refuses_another_mode(tmp_path, repo):
    remote, clone = repo
    out = written(tmp_path)
    rep = json.loads((out / f"run_report_{DATE}.json").read_text())
    rep["mode"] = "claude_session"
    (out / f"run_report_{DATE}.json").write_text(json.dumps(rep))
    assert gi.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 1


def test_morning_run_only_after_the_switch():
    assert gi.morning_dispatch(CFG, NOW)[0] is False          # GR-4 not done: the Claude reader dispatches it
    assert gi.morning_dispatch(SWITCHED, NOW)[0] is True


@pytest.mark.parametrize("when,why", [
    ("2026-12-26T10:25:00", "not an NSE session"), ("2026-12-27T10:25:00", "not an NSE session"),   # Saturday, Sunday
    ("2026-12-25T10:25:00", "not an NSE session"),                                                  # Christmas (NSE)
    ("2026-12-24T18:05:00", "outside"), ("2026-12-24T08:59:00", "outside"), ("2026-12-24T13:30:00", "outside")])
def test_g273_no_morning_run_on_a_day_without_a_session_or_after_the_morning(when, why):
    ok, reason = gi.morning_dispatch(SWITCHED, dt.datetime.fromisoformat(when).replace(tzinfo=IST))
    assert ok is False and why in reason


@pytest.mark.parametrize("when", ["2026-12-24T10:25:00", "2026-12-28T12:35:00"])
def test_g273_a_session_morning_starts_the_morning_run(when):
    now = dt.datetime.fromisoformat(when).replace(tzinfo=IST)
    assert gi.morning_dispatch(SWITCHED, now, date=when[:10])[0] is True
    assert gi.morning_dispatch(SWITCHED, now, date="2026-12-23")[0] is False       # an older day imported again


class FixedClock(dt.datetime):
    at = NOW

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz)


def _cli(tmp_path, repo, monkeypatch, cfg, at):
    remote, clone = repo
    doc = bs_sample()
    http = FakeHttp({MANIFEST_ID: manifest([(doc, FID["BS"])]), FID["BS"]: doc})
    monkeypatch.setattr(gi, "http_get", http)
    monkeypatch.setattr(FixedClock, "at", at)
    monkeypatch.setattr(gi.dt, "datetime", FixedClock)
    gh_out = tmp_path / "gh_output"
    (tmp_path / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
    rc = gi.main(["run", "--date", DATE, "--manifest-id", MANIFEST_ID, "--out", str(tmp_path / "o"), "--publish",
                  "--repo", str(clone), "--github-output", str(gh_out), "--config", str(tmp_path / "cfg.json")])
    assert rc == 0
    return gh_out.read_text(), remote_files(remote)


def test_run_cli_writes_github_output(tmp_path, repo, monkeypatch):
    gh, files = _cli(tmp_path, repo, monkeypatch, CFG, NOW)
    assert "morning_dispatch=no" in gh and f"gemini/{DATE}/facts_{DATE}.json" in files


def test_run_cli_after_the_switch_starts_the_morning_run_only_in_the_morning(tmp_path, repo, monkeypatch):
    gh, files = _cli(tmp_path, repo, monkeypatch, SWITCHED, NOW)
    assert "morning_dispatch=yes" in gh and f"{DATE}/facts_{DATE}.json" in files
    gh, _ = _cli(tmp_path, repo, monkeypatch, SWITCHED, NOW.replace(hour=18))
    assert "morning_dispatch=no" in gh.splitlines()[-2]


# ---------------------------------------------------------------- the workflow (D95)
WF = REPO / ".github" / "workflows" / "gemini_import.yml"


def test_workflow_is_dispatch_only_and_least_privilege():
    text = WF.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text and "schedule:" not in text and "pull_request" not in text
    assert "manifest_id:" in text and "date:" in text
    assert "contents: write" in text and "actions: write" in text
    assert "${{ secrets" not in text                          # only the workflow's own token
    # inputs reach the shell through env, never pasted into a run line (no script injection)
    for line in text.splitlines():
        if "${{ inputs." in line:
            assert line.strip().startswith(("MANIFEST_ID:", "DAY:", "run-name:")), line   # run-name is no shell
    assert "gemini_import.py run" in text
    assert "gh workflow run daily_run.yml" in text and "trigger=reader" in text
    assert "morning_dispatch == 'yes'" in text
    assert "concurrency:" in text


def test_engine_does_not_read_gemini_facts_before_the_switch(tmp_path, repo):
    from decision import newsfeed
    remote, clone = repo
    out = written(tmp_path)
    assert gi.publish(out, DATE, CFG, repo=clone, sleep=lambda s: None) == 0
    co = tmp_path / "co"
    git("clone", "-q", "--branch", "news-facts", str(remote), str(co), cwd=tmp_path)
    assert (co / "gemini" / DATE / f"facts_{DATE}.json").exists()
    assert newsfeed.available_days(co) == []                 # only top-level date folders are editions
    doc, _, err = newsfeed.load_day(co, DATE)
    assert doc is None and "no facts file" in err


# ---------------------------------------------------------------- AR-N43 (Check 2, D100 (3)): a malformed manifest
# A bad manifest entry makes THAT paper FAILED with its reason; the other papers go on; nothing crashes.
def _et_good():
    et = paper_doc("ET", ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    return et, FID["ET"]


def _status(facts_or_report, code):
    return next(p for p in facts_or_report["papers"] if p["paper"] == code)


def test_ar_n43_huge_total_pages_fails_that_paper_fast():
    import time
    bs = bs_sample()
    bs["total_pages"] = 300_000_000                     # the auditor's fuzz value (killed the process before)
    et, et_id = _et_good()
    t = time.monotonic()
    code, report, facts = convert({FID["BS"]: bs, et_id: et}, manifest([(bs, FID["BS"]), (et, et_id)]))
    assert time.monotonic() - t < 10
    assert code == 0 and facts is not None
    b = _status(facts, "BS")
    assert b["status"] == "FAILED" and "total_pages" in b["note"] and b["pages_unconfirmed"] == []
    assert _status(facts, "ET")["status"] == "READ"
    assert any("BS" in e and "total_pages" in e for e in report["errors"])


def test_ar_n43_huge_total_pages_in_the_facts_file_only_fails_that_paper():
    bs = bs_sample()
    man = manifest([(bs, FID["BS"])])                  # the manifest entry says 12 pages
    bs = copy.deepcopy(bs)
    bs["total_pages"] = 300_000_000                     # the facts file says otherwise
    et, et_id = _et_good()
    man["papers"].append(manifest([(et, et_id)])["papers"][0])
    code, report, facts = convert({FID["BS"]: bs, et_id: et}, man)
    assert code == 0
    b = _status(facts, "BS")
    assert b["status"] == "FAILED" and "total_pages" in b["note"]
    assert _status(facts, "ET")["status"] == "READ"


def test_ar_n43_string_file_index_fails_that_paper():
    one = paper_doc("BS", total=12)
    two = paper_doc("BS", file_index=2, total=4, name="BS Wealth SYNTHETIC 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 4)))
    et, et_id = _et_good()
    man = manifest([(one, FID["BS"]), (two, FID["BS2"]), (et, et_id)])
    man["papers"][0]["file_index"] = "1"                # a string: sorting it with 2 raised TypeError before
    code, report, facts = convert({FID["BS"]: one, FID["BS2"]: two, et_id: et}, man)
    assert code == 0 and facts is not None
    b = _status(facts, "BS")
    assert b["status"] == "FAILED" and "file_index" in b["note"]
    assert _status(facts, "ET")["status"] == "READ"
    assert all(it["source"]["paper"] != "BS" for it in item_list(facts, "stock_calls"))


def test_ar_n43_unread_block_without_last_fails_that_paper():
    bs = bs_sample()
    et, et_id = _et_good()
    man = manifest([(bs, FID["BS"]), (et, et_id)],
                   unread_blocks=[{"code": "BS", "file": bs["file_name"], "first": 13, "reason": "BUDGET_USED"}])
    code, report, facts = convert({FID["BS"]: bs, et_id: et}, man)
    assert code == 0 and facts is not None
    b = _status(facts, "BS")
    assert b["status"] == "FAILED" and "unread block" in b["note"]
    assert _status(facts, "ET")["status"] == "READ"
    assert all("last" in u for u in report["unread_blocks"] if u.get("first") is not None)


@pytest.mark.parametrize("field,value", [
    ("file_index", True), ("file_index", 0), ("file_index", None), ("facts_file_id", ["x"]),
    ("facts_file_id", {"id": 1}), ("file_name", 7), ("status", ["READ"]), ("error", {"e": 1}),
    ("total_pages", -3), ("total_pages", "12"), ("total_pages", 10 ** 12)])
def test_ar_n43_bad_entry_types_fail_that_paper(field, value):
    bs = bs_sample()
    et, et_id = _et_good()
    man = manifest([(bs, FID["BS"]), (et, et_id)])
    man["papers"][0][field] = value
    code, report, facts = convert({FID["BS"]: bs, et_id: et}, man)
    assert code == 0 and facts is not None, report["errors"]
    assert validate.validate_def(facts, "facts_file") == []
    b = _status(facts, "BS")
    assert b["status"] == "FAILED" and field in b["note"]
    assert _status(facts, "ET")["status"] == "READ"


@pytest.mark.parametrize("block", [
    {"code": "BS", "first": "13", "last": 24}, {"code": "BS", "first": 13, "last": 5},
    {"code": "BS", "first": 13, "last": 10 ** 12}, {"code": "BS", "first": 13, "last": 24, "reason": ["x"]}])
def test_ar_n43_bad_unread_blocks_fail_that_paper(block):
    bs = bs_sample()
    et, et_id = _et_good()
    man = manifest([(bs, FID["BS"]), (et, et_id)], unread_blocks=[block])
    code, report, facts = convert({FID["BS"]: bs, et_id: et}, man)
    assert code == 0 and _status(facts, "BS")["status"] == "FAILED"
    assert _status(facts, "ET")["status"] == "READ"


def test_ar_n43_unread_block_of_no_known_paper_is_dropped_and_named():
    et, et_id = _et_good()
    man = manifest([(et, et_id)], unread_blocks=[{"code": ["BS"], "first": 1, "last": 2}, "junk",
                                                 {"code": "FE", "first": 1}])
    man["unread_blocks"] = list(man["unread_blocks"])
    code, report, facts = convert({et_id: et}, man)
    assert code == 0 and _status(facts, "ET")["status"] == "READ"
    assert report["unread_blocks"] == []
    assert sum("unread block" in e for e in report["errors"]) == 3


def test_ar_n43_page_cap_is_twice_the_script_max_pages():
    gs = (REPO / "tools" / "apps_script" / "gemini_reader.gs").read_text(encoding="utf-8")
    import re
    m = re.search(r"^var MAX_PAGES = (\d+);", gs, re.M)
    assert m, "MAX_PAGES not found in gemini_reader.gs"
    assert gi.GS_MAX_PAGES == int(m.group(1))
    assert gi.MAX_TOTAL_PAGES == 2 * int(m.group(1))


# ---------------------------------------------------------------- RU-1 (18 Dec 2026): G113 printed pages, G258 busy reason
def test_g113_printed_page_is_carried_beside_the_pdf_page():
    one = paper_doc("BS", total=12, ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI"), call(4, "SBI")],
                                             red_flags=[flag(5, "State Bank")]))
    one["printed_pages"] = {"3": 7, "4": None, "5": True, "6": 9}       # True is not a page number
    two = paper_doc("BS", file_index=2, total=4, name="BS Wealth SYNTHETIC 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 4), stock_calls=[call(2, "SBI")]))
    two["printed_pages"] = {"2": 2}
    code, report, facts = convert({FID["BS"]: one, FID["BS2"]: two}, manifest([(one, FID["BS"]), (two, FID["BS2"])]))
    assert code == 0 and validate.validate_def(facts, "facts_file") == []
    calls = item_list(facts, "stock_calls")
    assert [c["source"]["page"] for c in calls] == [3, 4, 14]               # the key stays the PDF page
    assert all(c["source"]["unit"] == "pdf_page" for c in calls)
    assert [c["source"].get("printed_page", "absent") for c in calls] == [7, None, 2]
    assert item_list(facts, "red_flags")[0]["source"]["printed_page"] is None


def test_g113_older_facts_file_without_printed_pages_has_no_printed_page():
    code, _, facts = one_paper(bs_sample())
    assert all("printed_page" not in it["source"] for k in facts["items"] for it in facts["items"][k])


def busy_day():
    fe = paper_doc("FE", status="FAILED", ch=chunk())
    fe.update(total_pages=None, error="Gemini server busy (busy answers today: 503 x 13) - a Google outage, not a "
                                      "reading fault; not read by the 12:30 IST stop",
              reason_code="GEMINI_BUSY", transient_errors={"503": 13})
    man = manifest([(fe, FID["FE"])], state="HARD_STOP",
                   unread_blocks=[{"code": "FE", "file": fe["file_name"], "first": 1, "last": 12, "transient": True,
                                   "reason": "GEMINI_BUSY: Gemini server busy (busy answers today: 503 x 13)"}])
    man["papers"][0].update(reason_code="GEMINI_BUSY", transient_errors={"503": 13})
    man["transient"] = {"requests": 13, "uploads": 0, "by_kind": {"503": 13}, "first_at": "2026-12-16 09:40:05 IST",
                        "last_at": "2026-12-16 12:25:04 IST", "busy_at_stop": True}
    return fe, man


def test_g258_busy_day_is_named_in_the_run_report():
    fe, man = busy_day()
    code, report, facts = convert({FID["FE"]: fe}, man)
    t = report["gemini_transient"]
    assert t == {"requests": 13, "uploads": 0, "by_kind": {"503": 13}, "busy_at_stop": True,
                 "papers_unread_busy": ["FE"], "outage_only": True}
    assert any("Gemini server busy" in e and "not a reading fault" in e for e in report["errors"])
    assert report["unread_blocks"][0]["transient"] is True
    fe_rec = next(p for p in report["papers"] if p["paper"] == "FE")
    assert fe_rec["status"] == "FAILED" and "Gemini server busy" in fe_rec["note"]


def test_g258_normal_day_has_no_busy_block():
    code, report, _ = one_paper(bs_sample())
    assert report["gemini_transient"] is None


@pytest.mark.parametrize("bad", [{"requests": "13"}, {"requests": 13, "by_kind": {"503": -1}}, "busy", [1]])
def test_g258_bad_transient_block_is_ignored_and_named(bad):
    fe, man = busy_day()
    man["transient"] = bad
    code, report, _ = convert({FID["FE"]: fe}, man)
    assert report["gemini_transient"]["requests"] is None
    assert any("transient" in e for e in report["errors"])


# ---------------------------------------------------------------- 05-1: engine price checks inside the import
def test_second_reading_and_price_checks_reach_the_facts_and_the_report():
    one = paper_doc("ET", total=12, ch=chunk(page_notes=notes(1, 12), stock_calls=[call(3, "SBI")]))
    two = paper_doc("ET", file_index=2, total=4, name="ET Wealth 16-12-2026.pdf",
                    ch=chunk(page_notes=notes(1, 4), stock_calls=[call(2, "Infosys")]))
    two["call_rechecks"] = [{"first": 1, "last": 4, "calls": [{"page": 2, "company_text": "Infosys Ltd", "entry_text": "Rs 812",
                                                               "target_text": "Rs 950", "stop_loss_text": "Rs 770"}, "junk"]}, "junk"]
    _, report, facts = convert({FID["ET"]: one, FID["BS2"]: two}, manifest([(one, FID["ET"]), (two, FID["BS2"])]))
    a, b = item_list(facts, "stock_calls")
    assert a["derived"]["price_check"]["second_reading"] is None and a["derived"]["target"]["value"] == 905
    assert b["source"]["page"] == 14 and b["derived"]["target"] is None and b["derived"]["stop_loss"]["value"] == 770
    nc = report["number_checks"]
    assert nc["price_store"] == "not available" and nc["calls_checked"] == 2 and nc["calls_second_reading"] == 1
    assert "905 / Rs 950" in nc["calls_rejected"][0]
    assert validate.validate_def(facts, "facts_file") == []


def test_the_workflow_gives_the_import_the_price_store():
    text = WF.read_text(encoding="utf-8")
    assert "origin market-data" in text and '--store "$RUNNER_TEMP/md"' in text
    assert text.index("origin market-data") < text.index("gemini_import.py run") and "continue-on-error: true" in text


# ---------------------------------------------------------------- G265 (D96): a foreign company's red flag or call
FOREIGN = REPO / "engine" / "news" / "foreign_companies.csv"


def test_g265_foreign_red_flags_and_calls_are_dropped_with_a_reason_and_a_count():
    ch = chunk(page_notes=notes(1, 12), red_flags=[flag(2, "Nvidia", "other"), flag(3, "Icahn Enterprises"), flag(4, "Synthco Inc."),
                                                   flag(5, "State Bank")],
               stock_calls=[call(6, "Apple and Micron Technology"), call(7, "SBI")],
               company_news=[{"page": 8, "company_text": "Nvidia", "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
                              "summary": "Synthetic."}])
    code, report, facts = one_paper(paper_doc("BS", ch=ch))
    assert code == 0 and validate.validate_def(facts, "facts_file") == []
    assert [x["fact"]["company_text"] for x in item_list(facts, "red_flags")] == ["State Bank"]
    assert [x["fact"]["company_text"] for x in item_list(facts, "stock_calls")] == ["SBI"]
    assert len(item_list(facts, "company_news")) == 1                        # only calls and red flags are dropped
    f = report["foreign_dropped"]
    assert f["count"] == 4 and len(f["items"]) == 4 and all("no NSE symbol" in x for x in f["items"])
    assert "BS p.2 red flag: Nvidia" in f["items"][0]
    b = _status(facts, "BS")
    assert b["status"] == "READ" and "4 red flag(s) / call(s) about foreign companies not used" in b["note"] and "Nvidia" in b["note"]
    assert "foreign dropped 4" in gi.summary_line(report)


@pytest.mark.parametrize("name", [
    "Carlsberg India Limited", "Air India", "Bharti", "TVS", "GMR", "Max Health", "BSE", "Tata Motors", "Videocon Industries",
    "Jet Airways (India) Limited", "Svatantra Microfin (IPO)", "Eastern Coalfields", "Zyxwv Quantum Widgets", "Nvidia India Ltd",
    "Indian Medicines Pharmaceutical Corp", "SpiceJet", "Nvidia and Zyxwv Widgets"])
def test_g265_an_indian_or_unknown_name_is_never_dropped(name):
    ch = chunk(page_notes=notes(1, 12), red_flags=[flag(2, name)], stock_calls=[call(3, name)])
    _, report, facts = one_paper(paper_doc("BS", ch=ch))
    assert report["foreign_dropped"] == {"count": 0, "items": []}
    assert [x["fact"]["company_text"] for k in ("red_flags", "stock_calls") for x in item_list(facts, k)] == [name] * 2


def test_g265_no_listed_foreign_name_can_mean_an_nse_company():
    """A parent with a listed Indian arm (Oracle, Nestle, Siemens ...) must not be in the file: the paper may mean the arm."""
    import csv
    from news.resolver import norm
    rows = list(csv.DictReader(FOREIGN.open(encoding="utf-8", newline="")))
    names = [norm(r["name"]) for r in rows]
    assert rows and len(names) == len(set(names)) and all(r["home"] and r["note"] for r in rows)
    listed = [norm(r["company_name"]) for r in csv.DictReader((REPO / CFG["resolver"]["symbol_master"]).open(encoding="utf-8-sig"))]
    listed += [norm(r["alias"]) for r in csv.DictReader((REPO / CFG["resolver"]["aliases"]).open(encoding="utf-8"))]
    clash = [(n, x) for n in names for x in listed if x == n or x.startswith(n + " ")]
    assert clash == []
    res = gi.make_resolver(CFG)
    assert [r["name"] for r in rows if res.resolve(r["name"])["nse_symbol"]] == []
