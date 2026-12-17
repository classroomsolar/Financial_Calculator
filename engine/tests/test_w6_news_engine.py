"""W6 news engine upgrade (9 Dec 2026): extra sources, parallel parts, full-read rules, per-stock news layer,
expert and theme analysis, filing facts (publish + loader). Offline; SYNTHETIC fixtures and temp git repos only.

Symbols of the real universe file appear below only as fixture labels for the classification tests; every
fact, price, call and filing in this file is SYNTHETIC and not market evidence.
"""
import copy
import csv
import datetime as dt
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decision import newsfeed, redfeed  # noqa: E402
from news import filings_mode, output, papers as paperlib, session_mode, stock_layer, themes, validate  # noqa: E402
from news.resolver import Resolver  # noqa: E402
from news.synthetic import SYNTHETIC_MASTER, make_pdf  # noqa: E402
from redflags import filings as rf_filings, news_adapter, rules  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
CFG = output.load_config(ENGINE / "config" / "news_reader.json")
DATE = "2026-12-09"
NOW = dt.datetime(2026, 12, 9, 10, 20, tzinfo=paperlib.IST)
TEXT = ("SYNTHETIC TEST PAGE - NOT A REAL NEWSPAPER OR MAGAZINE. Filler sentence one describes nothing real at all. "
        "Filler sentence two is here only so the page has enough printed characters to count as a text page. "
        "Omega Cement and Alpha Steel are fictional names; a fictional broker gives a target of Rs 2,400 and Rs 1,250.")


# ---------------------------------------------------------------- helpers
def day_folder(tmp_path, files):
    """files: [(name, pages, createdTime)] -> pdf folder with drive_files.json."""
    d = tmp_path / "pdfs"
    d.mkdir()
    listing = []
    for name, pages, created in files:
        (d / name).write_bytes(make_pdf([f"{TEXT} {name} page {i}" for i in range(1, pages + 1)]))
        listing.append({"name": name, "createdTime": created})
    (d / "drive_files.json").write_text(json.dumps(listing))
    return d


def T(hhmm):     # upload time today (UTC string for IST 2026-12-09 hh:mm - 5:30)
    t = dt.datetime(2026, 12, 9, int(hhmm[:2]), int(hhmm[3:]), tzinfo=paperlib.IST).astimezone(dt.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def chunk(pages, **lists):
    c = {"page_notes": [{"page": p, "status": "READ"} for p in pages], "market_views": [], "views": [],
         "stock_calls": [], "company_news": [], "red_flags": [], "macro_figures": []}
    c.update(lists)
    return c


def call(page, company, action="BUY", expert="S. Sample", firm="Sample Capital", target="Rs 2,400"):
    return {"page": page, "company_text": company, "ticker_text": None, "action_text": action.title(), "action": action,
            "entry_text": None, "target_text": target, "stop_loss_text": None, "horizon_text": None,
            "expert_name": expert, "firm": firm, "call_type": "fundamental",
            "summary": "Synthetic analyst view on the company with a stated target."}


def view(page, subject, stance="BULLISH", kind="COMMODITY"):
    return {"page": page, "kind": kind, "subject_text": subject, "stance": stance, "horizon_text": None,
            "expert_name": None, "firm": None, "summary": "Synthetic view used only by the tests."}


# a magazine in two parts + FE + an unrelated old file
@pytest.fixture
def mag_day(tmp_path):
    pdfs = day_folder(tmp_path, [
        ("FE_09122026.pdf", 2, T("06:00")),
        ("Sample Money Weekly 09-12-2026 part 1.pdf", 3, T("06:10")),
        ("Sample Money Weekly 09-12-2026 part 2.pdf", 2, T("06:20")),
        ("Sample Tech Monthly.pdf", 1, T("06:30")),
        ("old notes.pdf", 1, "2026-12-01T01:00:00Z"),
    ])
    m = session_mode.prepare(pdfs, DATE, CFG, tmp_path / "work", now=NOW)
    return tmp_path, m


# ---------------------------------------------------------------- 0. extra sources, page mapping, plan
def test_extra_sources_get_codes_parts_and_continuous_pages(mag_day):
    _, m = mag_day
    by = {e["paper"]: e for e in m["papers"]}
    assert [e["paper"] for e in m["papers"]] == ["FE", "ET", "Mint", "BS", "MAG1", "MAG2"]
    mag = by["MAG1"]
    assert mag["extra"] is True and mag["name"] == "Sample Money Weekly" and mag["status"] == "FOUND"
    assert [(x["file_name"], x["first_page"], x["last_page"]) for x in mag["parts"]] == [
        ("Sample Money Weekly 09-12-2026 part 1.pdf", 1, 3), ("Sample Money Weekly 09-12-2026 part 2.pdf", 4, 5)]
    assert mag["pages_readable"] == 5 and [p["page"] for p in mag["pages"]] == [1, 2, 3, 4, 5]
    assert [(p["file_name"][-10:], p["file_page"]) for p in mag["pages"]][3] == ("part 2.pdf", 1)
    assert by["MAG2"]["name"] == "Sample Tech Monthly" and by["FE"]["extra"] is False
    assert any(i["name"] == "old notes.pdf" and "not today" in i["reason"] for i in m["ignored_files"])


def test_extra_codes_never_collide_with_paper_codes_and_cap_at_nine():
    today = dt.date(2026, 12, 9)
    files = [{"name": f"Mag number {chr(65 + i)} special.pdf", "createdTime": T("07:00")} for i in range(11)]
    out = paperlib.identify(files, today, CFG["papers"])
    codes = [x["code"] for x in out["extras"]]
    assert codes == [f"MAG{i}" for i in range(1, 10)]
    assert not set(codes) & set(paperlib.PAPERS)
    assert all(paperlib.SOURCE_CODE_RE.match(c) for c in codes + paperlib.PAPERS)
    assert sum("more than 9 extra sources" in i["reason"] for i in out["ignored"]) == 2


def test_slug_groups_parts_and_drops_dates():
    assert paperlib.extra_slug("Business Today 07-12-2026 part 2.pdf") == "business-today"
    assert paperlib.extra_slug("business_today_7th_Dec_2026.PDF") == "business-today"
    assert paperlib.extra_slug("2026-12-09.pdf") == "extra"
    assert not paperlib.is_extra_code("MINT") and paperlib.is_extra_code("MAG3") and not paperlib.is_extra_code("MAG10")


def test_plan_prints_one_self_contained_block_per_source(mag_day):
    _, m = mag_day
    plan = session_mode.plan_text(m)
    for code in ("FE", "MAG1", "MAG2"):
        block = plan.split(f"=== PAPER BLOCK {code} ")[1].split(f"=== END {code} ===")[0]
        assert f"print-rules --paper {code} --date {DATE}" in block
        assert f"/tmp/news_parts_{DATE}/{code}.json" in block and "check --facts-in" in block
        assert "page_NNN.txt" in block
    assert "=== PAPER BLOCK ET" not in plan and "ET (Economic Times): MISSING" in plan
    assert "file 2 'Sample Money Weekly 09-12-2026 part 2.pdf' = paper pages 4-5" in plan
    assert "merge-parts --parts-glob" in plan and "No time box" in plan


# ---------------------------------------------------------------- 0. rules: full read, no time box, sub-agent text
def test_rules_say_full_read_no_time_box_one_retry():
    text = session_mode.rules_text()
    assert "FULL READ, NO TIME BOX" in text and "Read every page of every paper and extra source" in text
    assert "keep reading until every page is done" in text
    assert "PARTIAL or FAILED is allowed only for a real failure" in text and "retry that paper ONCE" in text
    low = text.lower()
    for banned in (r"\bstop reading at\b", r"\bwithin \d+ minutes\b", r"\b\d+[- ]minute\b", r"\btime[- ]?budget\b",
                   r"\bdeadline\b", r"\bplanned partial\b"):
        assert not re.search(banned, low), banned
    # every "time box" mention is the negation
    assert all(low[max(0, m.start() - 3):m.start()] == "no " for m in re.finditer(r"time box", low))
    src = (ENGINE / "news" / "session_mode.py").read_text()
    assert "time.monotonic" not in src and "timeout" not in src.lower().replace("push", "")


def test_print_rules_for_one_sub_agent(capsys):
    assert session_mode.main(["print-rules", "--paper", "MAG1", "--date", DATE]) == 0
    out = capsys.readouterr().out
    assert out.startswith("YOU ARE THE READING SUB-AGENT FOR MAG1 ONLY")
    assert f"/tmp/news_parts_{DATE}/MAG1.json" in out and "Do not merge, finalize or publish" in out
    assert "FULL READ, NO TIME BOX" in out
    with pytest.raises(session_mode.SessionError):
        session_mode.rules_text("MINT", DATE)


# ---------------------------------------------------------------- 0. parts, merge, check, finalize with extras
def write_part(folder, code, ch, date=DATE):
    folder.mkdir(exist_ok=True)
    f = folder / f"{code}.json"
    f.write_text(json.dumps({"date": date, "papers": {code: ch}}))
    return f


def test_merge_parts_and_check_accepts_merged_file(mag_day, capsys):
    tmp, m = mag_day
    parts = tmp / "parts"
    write_part(parts, "FE", chunk([1, 2]))
    write_part(parts, "MAG1", chunk([1, 2, 3, 4, 5], views=[view(4, "Copper")], stock_calls=[call(2, "Omega Cement")]))
    write_part(parts, "MAG2", chunk([1]))
    # each part alone passes check (a sub-agent's self-check)
    assert session_mode.main(["check", "--facts-in", str(parts / "MAG1.json"), "--work-dir", str(tmp / "work")]) == 0
    assert "in today's plan but not in this file" in capsys.readouterr().out
    out = tmp / "facts_in.json"
    assert session_mode.main(["merge-parts", "--parts-glob", str(parts / "*.json"), "--date", DATE,
                              "--out", str(out)]) == 0
    merged = json.loads(out.read_text())
    assert list(merged["papers"]) == ["FE", "MAG1", "MAG2"]
    problems, results = session_mode.check_facts_in(merged, m)
    assert problems == [] and set(results) == {"FE", "MAG1", "MAG2"}
    assert session_mode.main(["check", "--facts-in", str(out), "--work-dir", str(tmp / "work")]) == 0
    assert "check: PASS (FE, MAG1, MAG2)" in capsys.readouterr().out


def test_merge_parts_refuses_duplicates_wrong_date_and_bad_parts(tmp_path):
    parts = tmp_path / "parts"
    a = write_part(parts, "FE", chunk([1]))
    b = parts / "FE_again.json"
    b.write_text(json.dumps({"date": DATE, "papers": {"FE": chunk([1])}}))
    doc, probs = session_mode.merge_parts([a, b], DATE)
    assert doc is None and any("FE is in two part files" in p for p in probs)
    c = write_part(tmp_path / "p2", "ET", chunk([1]), date="2026-12-08")
    assert any("is not 2026-12-09" in p for p in session_mode.merge_parts([c], DATE)[1])
    d = tmp_path / "bad.json"
    d.write_text(json.dumps({"date": DATE, "papers": {"XYZ": chunk([1])}}))
    assert session_mode.merge_parts([d], DATE)[0] is None
    assert session_mode.merge_parts([], DATE)[1] == ["no part files matched"]


def test_finalize_with_extra_sources_and_summary_block(mag_day, capsys):
    tmp, m = mag_day
    parts = tmp / "parts"
    write_part(parts, "FE", chunk([1, 2], stock_calls=[call(1, "Alpha Steel", firm="Example Securities")]))
    write_part(parts, "MAG1", chunk([1, 2, 3, 4], views=[view(4, "Copper prices")],
                                    stock_calls=[call(2, "Omega Cement")]))       # page 5 not reported -> PARTIAL
    merged, _ = session_mode.merge_parts(sorted(parts.glob("*.json")), DATE)
    fi = tmp / "facts_in.json"
    fi.write_text(json.dumps(merged))
    code, rep = session_mode.finalize(fi, tmp / "work", DATE, tmp / "out", CFG, now=NOW,
                                      resolver=Resolver(SYNTHETIC_MASTER, []))
    assert code == 0 and rep["status"] == "PARTIAL"
    ex = {x["paper"]: x for x in rep["extra_sources"]}
    assert ex["MAG1"]["status"] == "PARTIAL" and ex["MAG1"]["pages_unconfirmed"] == [5]
    assert ex["MAG2"]["status"] == "FAILED" and "not read by the session" in ex["MAG2"]["note"]
    assert ex["MAG1"]["name"] == "Sample Money Weekly"
    doc = json.loads((tmp / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert doc["schema_version"] == "news-facts-1.1" and [p["paper"] for p in doc["papers"]] == paperlib.PAPERS
    mag_call = [c for c in doc["items"]["stock_calls"] if c["source"]["paper"] == "MAG1"][0]
    assert mag_call["id"] == "MAG1-p2-call-1" and mag_call["derived"]["resolution"]["nse_symbol"] == "SYNOMEGA"
    s = rep["reader_summary"]
    assert s["expert_calls"] == 2 and s["expert_stocks"] == 2 and s["themes"] == ["copper"]
    assert [x["paper"] for x in s["sources"]] == ["FE", "ET", "Mint", "BS", "MAG1", "MAG2"]
    table = rep["expert_theme_table"]
    assert table["themes"][0]["paper"] == "MAG1" and table["themes"][0]["page"] == 4
    assert any(x["symbol"] == "HINDCOPPER" for x in table["themes"][0]["stocks"])
    block = session_mode.summary_block(rep)
    assert block.startswith(f"READER SUMMARY {DATE} - status PARTIAL")
    assert "MAG1  Sample Money Weekly" in block and "expert calls: 2 on 2 NSE stocks" in block
    assert "themes: 1 (copper)" in block and "HINDCOPPER" not in block       # the table stays out of chat
    assert rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True


def test_status_ok_needs_every_extra_source_read(mag_day):
    tmp, m = mag_day
    ok = {"FE": chunk([1, 2]), "MAG1": chunk([1, 2, 3, 4, 5]), "MAG2": chunk([1])}
    fi = tmp / "fi.json"
    fi.write_text(json.dumps({"date": DATE, "papers": ok}))
    code, rep = session_mode.finalize(fi, tmp / "work", DATE, tmp / "out", CFG, now=NOW,
                                      resolver=Resolver(SYNTHETIC_MASTER, []))
    # ET, Mint, BS missing -> PARTIAL (as before); every extra READ
    assert code == 0 and rep["status"] == "PARTIAL" and all(x["status"] == "READ" for x in rep["extra_sources"])


def test_dry_run_has_a_synthetic_magazine():
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        code, rep = session_mode.dry_run("2026-12-07", Path(t) / "out", CFG, now=NOW)
        doc = json.loads((Path(t) / "out" / "facts_2026-12-07.json").read_text())
    assert code == 0 and [x["paper"] for x in rep["extra_sources"]] == ["MAG1"]
    assert doc["extra_sources"][0]["name"] == "Sample Money Weekly"
    assert any(i["source"]["paper"] == "MAG1" for i in doc["items"]["views"])


# ---------------------------------------------------------------- engine consumers keep the 2.1 contract
def facts_doc(date, *, calls=(), news=(), flags=(), views=(), extras=()):
    """A news-facts-1.1 file built by hand (SYNTHETIC)."""
    n = {"c": 0}

    def item(kind, tag, paper, page, fact, derived):
        n["c"] += 1
        return {"id": f"{paper}-p{page}-{tag}-{n['c']}", "source": {"paper": paper, "date": date, "page": page},
                "fact": {"page": page, **fact}, "derived": derived, "copy_check": {"status": "PASS", "words": 5,
                                                                                  "detail": None}}

    def res(sym):
        return {"status": "EXACT_NAME" if sym else "UNRESOLVED", "nse_symbol": sym, "matched_name": None,
                "in_master": bool(sym), "detail": None}
    items = {k: [] for k in ("market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures")}
    for paper, page, sym, action, expert, firm in calls:
        f = call(page, sym or "Unknown Co", action, expert, firm)
        f.pop("page")
        items["stock_calls"].append(item("stock_calls", "call", paper, page, f,
                                         {"resolution": res(sym), "entry": None,
                                          "target": {"text": "Rs 2,400", "parse": "SINGLE", "value": 2400.0,
                                                     "low": None, "high": None}, "stop_loss": None}))
    for paper, page, sym, cat, sent in news:
        items["company_news"].append(item("company_news", "news", paper, page,
                                          {"company_text": sym or "Unknown Co", "ticker_text": None, "category": cat,
                                           "sentiment": sent, "summary": "Synthetic company news."},
                                          {"resolution": res(sym)}))
    for paper, page, sym, typ, summary in flags:
        items["red_flags"].append(item("red_flags", "flag", paper, page,
                                       {"company_text": sym, "ticker_text": None, "type": typ, "other_text": None,
                                        "below_investment_grade_or_default": None, "alleged_by_regulator": None,
                                        "summary": summary},
                                       {"resolution": res(sym), "hard_event": typ in rules.HARD_ALWAYS,
                                        "adverse_type_known": True}))
    for paper, page, subject, stance in views:
        f = view(page, subject, stance)
        f.pop("page")
        items["views"].append(item("views", "view", paper, page, f, {"nse_industry": None}))
    papers = [{"paper": p, "status": "READ", "pages_total": 4, "pages_read": 4, "pages_unconfirmed": [], "note": None}
              for p in paperlib.PAPERS]
    doc = {"schema_version": "news-facts-1.1", "kind": "newspaper_facts", "date": date,
           "generated_at_ist": f"{date}T10:20:00+05:30", "mode": "claude_session", "synthetic": False,
           "status": "OK", "papers": papers,
           "extra_sources": [{"paper": c, "name": nm, "status": "READ", "pages_total": 4, "pages_read": 4,
                              "pages_unconfirmed": [], "note": None} for c, nm in extras],
           "items": items, "note": "SYNTHETIC test fixture"}
    assert validate.validate_def(doc, "facts_file") == [], validate.validate_def(doc, "facts_file")
    return doc


def test_newsfeed_keeps_extra_sources_out_of_contract_sections_but_scores_their_calls(tmp_path):
    doc = facts_doc(DATE, calls=[("FE", 1, "SYNA", "BUY", "A", "B"), ("MAG1", 2, "SYNB", "BUY", "C", "D")],
                    views=[("MAG1", 3, "Copper", "BULLISH"), ("ET", 1, "Copper", "BEARISH")], extras=[("MAG1", "Mag")])
    (tmp_path / DATE).mkdir()
    (tmp_path / DATE / f"facts_{DATE}.json").write_text(json.dumps(doc))
    loaded, _, err = newsfeed.load_day(tmp_path, DATE)
    assert err is None and loaded["schema_version"] == "news-facts-1.1"
    rows = newsfeed.views_for_day(loaded, "2026-12-10")
    assert {r["paper"] for r in rows} == {"FE", "ET"}                      # contract C1 only
    assert {c["paper"] for c in newsfeed.calls_from([(DATE, loaded)])} == {"FE", "MAG1"}   # scorecard sees both
    sec = newsfeed.newspapers_section(DATE, loaded, None, None)
    assert [p["paper"] for p in sec["papers"]] == paperlib.PAPERS


def test_adapter_and_rules_treat_an_extra_source_as_one_more_publication():
    doc = facts_doc(DATE, flags=[("MAG1", 2, "SYNX", "pledge_increase", "Promoter pledged more shares, magazine says."),
                                 ("ET", 5, "SYNX", "pledge_increase", "Promoters pledged additional shares.")],
                    extras=[("MAG1", "Sample Money Weekly")])
    facts, ignored = news_adapter.from_news_facts(doc)
    assert ignored == [] and facts[0]["source_name"] == "Sample Money Weekly" and "source_name" not in facts[1]

    def resolve(**kw):
        return {"status": "resolved", "symbols": [kw["symbol"]], "how": "symbol"}
    now = NOW
    one = rules.evaluate([], facts[:1], resolve, now=now)
    assert one["groups"][0]["level"] == "SUSPECTED"
    assert one["groups"][0]["evidence"][0]["source"] == "Sample Money Weekly"
    both = rules.evaluate([], facts, resolve, now=now)
    assert both["groups"][0]["level"] == "CONFIRMED" and "ET, MAG1" in both["groups"][0]["reasons"][0]
    # latest.json rows: evidence.paper stays C1 (MAG code moves to extra_source)
    from redflags import output as rf_out
    d = rf_out.build_document(both, now=now, cfg={"newspaper_link_mode": "nse_quote",
                                                   "nse_quote_url_pattern": "https://www.nseindia.com/get-quotes/"
                                                                            "equity?symbol={symbol}"},
                              source_status={}, universe_info={})
    row = redfeed.rows_for_latest(d)[0]
    assert {e.get("paper") for e in row["evidence"]} == {"ET", None}
    assert [e.get("extra_source") for e in row["evidence"] if e.get("extra_source")] == ["MAG1"]
    assert "Sample Money Weekly" in row["source"]


def test_adapter_still_reads_news_facts_1_0():
    doc = facts_doc(DATE, flags=[("FE", 1, "SYNX", "auditor_resignation", "Auditor resigned.")])
    doc["schema_version"] = "news-facts-1.0"
    doc.pop("extra_sources")
    assert validate.validate_def(doc, "facts_file") == []
    assert len(news_adapter.from_news_facts(doc)[0]) == 1


# ---------------------------------------------------------------- 1. per-stock news layer
def test_polarity_rule_table_is_complete_and_explicit():
    assert len(stock_layer.POLARITY) == len(stock_layer.CATEGORIES) * 3
    assert stock_layer.classify_news("RESULTS", "POSITIVE")[0] == "POSITIVE"
    assert stock_layer.classify_news("ORDER_WIN", "NEGATIVE")[0] == "NEGATIVE"
    assert stock_layer.classify_news("MANAGEMENT_CHANGE", "POSITIVE") == (
        "NEUTRAL", "N2 MANAGEMENT_CHANGE is never positive by itself (MANAGEMENT_CHANGE, POSITIVE -> NEUTRAL)")
    assert stock_layer.classify_news("OTHER", "POSITIVE")[0] == "NEUTRAL"
    assert stock_layer.classify_news("OTHER", "NEGATIVE")[0] == "NEGATIVE"
    assert stock_layer.classify_news("LEGAL", "NEUTRAL")[0] == "NEUTRAL"
    assert stock_layer.classify_news(None, "POSITIVE") == stock_layer.UNKNOWN_TAGS
    for (c, s), (cls, rule) in stock_layer.POLARITY.items():
        assert cls in ("POSITIVE", "NEGATIVE", "NEUTRAL") and rule.startswith(("N1", "N2"))
        assert cls == s or (s == "POSITIVE" and cls == "NEUTRAL")         # never invents a negative or a positive


UNI = [{"symbol": s, "company_name": f"{s} Synthetic Ltd", "sector": "Chemicals", "industry": "",
        "basic_industry": ""} for s in ("SYNA", "SYNB", "SYNX")]


def layer_docs():
    days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
    docs = [facts_doc(d, calls=[("FE", 1, "SYNA", "BUY", "A. Expert", "Firm One")]) for d in days]
    docs.append(facts_doc(DATE, calls=[("MAG1", 3, "SYNB", "SELL", None, "Firm Two"), ("ET", 2, None, "BUY", "x", "y")],
                          news=[("BS", 4, "SYNA", "RESULTS", "POSITIVE"), ("FE", 6, "SYNA", "MANAGEMENT_CHANGE",
                                                                          "POSITIVE"),
                                ("Mint", 2, "SYNB", "LEGAL", "NEGATIVE"), ("Mint", 3, None, "OTHER", "NEUTRAL")],
                          flags=[("ET", 7, "SYNX", "auditor_resignation", "Statutory auditor resigned."),
                                 ("FE", 8, "SYNB", "pledge_increase", "Promoter pledged more shares.")],
                          extras=[("MAG1", "Sample Money Weekly")]))
    return docs


SCORE = [{"source_id": "a-expert--firm-one", "calls_total": 6, "calls_resolved": 0, "hits": 0,
          "hit_rate_shrunk_pct": 50.0, "avg_excess_return_pct": None, "eligible_for_weight": False,
          "reason": "no rank weight: fewer than 30 resolved calls (0)", "window": "calls since 2026-12-01"}]


def test_stock_layer_window_calls_scorecard_news_and_flags():
    lay = stock_layer.build(layer_docs(), UNI, SCORE, asof=DATE)
    assert lay["sessions"] == ["2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", DATE]    # last 5 only
    a = lay["symbols"]["SYNA"]
    assert len(a["expert_calls"]) == 4 and a["expert_calls"][0]["date"] == "2026-12-08"      # 12-01, 12-02 left out
    assert a["expert_calls"][0]["scorecard"]["calls_total"] == 6 and a["expert_calls"][0]["paper"] == "FE"
    assert {(n["category"], n["polarity"]) for n in a["company_news"]} == {("RESULTS", "POSITIVE"),
                                                                          ("MANAGEMENT_CHANGE", "NEUTRAL")}
    assert a["news_balance"] == {"POSITIVE": 1, "NEGATIVE": 0, "NEUTRAL": 1}
    b = lay["symbols"]["SYNB"]
    assert b["expert_calls"][0]["paper"] == "MAG1" and b["expert_calls"][0]["paper_name"] == "Sample Money Weekly"
    assert b["expert_calls"][0]["scorecard"] is None and b["company_news"][0]["polarity"] == "NEGATIVE"
    assert [(f["type"], f["level"]) for f in b["red_flags"]] == [("pledge_increase", "SUSPECTED")]
    x = lay["symbols"]["SYNX"]
    assert [(f["type"], f["level"]) for f in x["red_flags"]] == [("auditor_resignation", "CONFIRMED")]
    assert lay["unresolved"] == {"stock_calls": 1, "company_news": 1}
    assert "decision" not in json.dumps(lay).replace("no decision", "")


def test_stock_layer_uses_engine_rows_and_filings_when_given():
    rows = [{"symbol": "SYNA", "type": "fraud_or_forensic", "level": "CONFIRMED", "hard_event": True,
             "reasons": ["official item: SEBI"], "evidence": [{"source_kind": "official", "source": "SEBI",
                                                               "link": "https://www.sebi.gov.in/x"}]}]
    fdoc = {"items": [{"symbol": "SYNB", "company": "SYNB Synthetic Ltd", "type": "pledge_increase",
                       "title": "Synthetic encumbrance disclosure", "link": "https://nsearchives.nseindia.com/x.pdf",
                       "published_ist": "2026-12-09T09:40:00+05:30", "summary": "Promoter created a pledge.",
                       "source": "NSE-RSS Encumbrance"}]}
    lay = stock_layer.build(layer_docs(), UNI, None, asof=DATE, red_flag_rows=rows, filings_docs=[fdoc])
    assert [f["level"] for f in lay["symbols"]["SYNA"]["red_flags"]] == ["CONFIRMED"]
    assert "SYNX" not in lay["symbols"]                               # the engine's rows win (no own levelling)
    assert lay["symbols"]["SYNB"]["filings"][0]["link"].startswith("https://nsearchives")


def test_stock_layer_is_deterministic():
    docs = layer_docs()
    a = stock_layer.build(docs, UNI, SCORE, asof=DATE)
    shuffled = copy.deepcopy(docs)
    random.Random(7).shuffle(shuffled)
    b = stock_layer.build([(d["date"], d) for d in shuffled], list(reversed(UNI)), SCORE, asof=DATE)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ---------------------------------------------------------------- 2. themes on the REAL industry map
@pytest.fixture(scope="module")
def real():
    s = themes.load_structure()
    return s, themes.load_theme_map(structure=s), themes.load_universe()


def stocks_of(real, tid):
    s, m, u = real
    t = next(x for x in m["themes"] if x["id"] == tid)
    return {x["symbol"]: x for x in themes.theme_stocks(t, u, s, m["name_source"])}


def test_theme_map_is_valid_against_the_nse_classification(real):
    s, m, _ = real
    ids = {t["id"] for t in m["themes"]}
    for need in ("copper", "aluminium", "zinc", "steel", "iron_ore", "gold", "silver", "crude_oil", "natural_gas",
                 "coal", "power", "renewables", "solar", "cement", "sugar", "fertiliser", "chemicals", "auto_ev",
                 "defence", "railways", "infrastructure", "real_estate", "banking", "nbfc", "it_services", "pharma",
                 "fmcg", "textiles", "telecom", "aviation", "shipping_ports", "hospitals"):
        assert need in ids
    for t in m["themes"]:
        for g in t["targets"]:
            assert (g["level"], g["name"]) in s and g["basis"]
        assert all(x["basis"] for x in t["symbols"])


def test_theme_map_rejects_unknown_nodes_and_missing_basis(tmp_path, real):
    s, m, _ = real
    bad = copy.deepcopy(m)
    bad["themes"][0]["targets"] = [{"level": "industry", "name": "Unobtainium", "basis": "x"}]
    p = tmp_path / "t.json"
    p.write_text(json.dumps(bad))
    with pytest.raises(themes.ThemeMapError):
        themes.load_theme_map(p, structure=s)
    bad = copy.deepcopy(m)
    bad["themes"][0]["symbols"] = [{"symbol": "HINDCOPPER"}]
    p.write_text(json.dumps(bad))
    with pytest.raises(themes.ThemeMapError, match="basis"):
        themes.load_theme_map(p, structure=s)


def test_copper_maps_to_non_ferrous_metal_stocks(real):
    st = stocks_of(real, "copper")
    assert st["HINDCOPPER"]["match"] == "NAME" and "Hindustan Copper" in st["HINDCOPPER"]["basis"]
    # audit 9 Dec 2026, OPS-14: the weak whole-sector match is off for copper (it listed steel makers); Hindalco
    # is named explicitly with its own basis; steel, zinc and iron-ore companies are not copper stocks
    assert st["HINDALCO"]["match"] == "EXPLICIT" and "Hindalco Industries" in st["HINDALCO"]["basis"]
    assert not {"JSWSTEEL", "SAIL", "TATASTEEL", "NMDC", "NATIONALUM", "HINDZINC", "VEDL"} & set(st)
    assert not {"TCS", "INFY", "ABB", "SIEMENS", "HDFCBANK"} & set(st)
    assert list(st)[0] == "HINDCOPPER"                                       # strongest match first


def test_other_themes_on_the_real_map(real):
    assert stocks_of(real, "gold")["KALYANKJIL"]["match"] == "NAME" and "TATASTEEL" not in stocks_of(real, "gold")
    assert stocks_of(real, "cement")["ULTRACEMCO"]["match"] == "EXACT"           # G017 (NF-3): industry Cement & Cement Products from Nifty Cement (was NAME)
    assert stocks_of(real, "power")["NTPC"]["match"] == "EXACT"
    assert stocks_of(real, "banking")["SBIN"]["match"] == "EXACT"
    assert "SOLARINDS" not in stocks_of(real, "solar")                       # explosives maker: name filter by sector
    assert {"SUNPHARMA", "DRREDDY"} <= set(stocks_of(real, "pharma"))
    assert "AIIL" not in stocks_of(real, "infrastructure")                   # an NBFC with "Infrastructure" in its name


def test_subject_matching(real):
    _, m, _ = real
    assert themes.match_subject("Copper prices", m) == ["copper"]
    assert themes.match_subject("Metals and mining", m) == ["metals"]
    assert "it_services" in themes.match_subject("IT stocks", m)
    assert "it_services" not in themes.match_subject("it is unclear", m)
    assert themes.match_subject("Edible oil", m) == []
    assert "power" in themes.match_subject("Power tariffs", m) and "banking" in themes.match_subject("PSU banks", m)


# ---------------------------------------------------------------- 2. expert and theme analysis (evidence only)
def latest_doc(with_algo):
    wl = [{"symbol": "HINDCOPPER", "rank": 7, "decision": "BUY", "asof": "2026-12-08",
           "components": {"quality_pct": 0.8, "momentum_pct": 0.9, "quality_score": 0.5, "price": {"close": 100.0}}},
          {"symbol": "HINDALCO", "rank": 88, "decision": "AVOID", "asof": "2026-12-08",
           "components": {"quality_pct": 0.2, "momentum_pct": 0.3, "price": {"close": 200.0}}},
          {"symbol": "VEDL", "rank": None, "decision": "INSUFFICIENT_DATA", "asof": "2026-12-08", "components": {}}]
    d = {"watchlist": wl, "scorecard": SCORE, "red_flags": [{"symbol": "HINDALCO", "level": "SUSPECTED"}]}
    if with_algo:
        d["algo"] = {"signals": [{"symbol": "HINDCOPPER", "strategy": "donchian_breakout", "side": "BUY",
                                  "status": "ACTIVE", "entry": 101.0, "stop": 95.0},
                                 {"symbol": "HINDALCO", "strategy": "trend_break", "side": "EXIT", "status": "INFO"}]}
    return d


def analysis_docs():
    return [facts_doc(DATE, calls=[("FE", 3, "HINDALCO", "BUY", "A. Expert", "Firm One"),
                                   ("MAG1", 9, "HINDCOPPER", "BUY", None, "Firm Two"), ("ET", 2, None, "SELL", "z", "q")],
                      views=[("MAG1", 4, "Copper", "BULLISH"), ("BS", 2, "Gold", "BEARISH")],
                      extras=[("MAG1", "Sample Money Weekly")])]


def test_analysis_with_algo_section(real):
    s, m, u = real
    lat = latest_doc(True)
    before = copy.deepcopy(lat)
    a = themes.analyse(analysis_docs(), u, latest=lat, theme_map=m, structure=s)
    assert lat == before                                                     # input never changed
    e = {x["symbol"]: x for x in a["experts"] if x["symbol"]}
    assert e["HINDALCO"]["engine"]["decision"] == "AVOID" and e["HINDALCO"]["engine"]["rank"] == 88
    assert e["HINDALCO"]["scorecard"]["calls_total"] == 6 and e["HINDALCO"]["paper"] == "FE"
    assert e["HINDCOPPER"]["paper_name"] == "Sample Money Weekly" and e["HINDCOPPER"]["page"] == 9
    assert e["HINDCOPPER"]["engine"]["algo"][0]["strategy"] == "donchian_breakout"
    assert e["HINDCOPPER"]["engine"]["algo_status"] == "ok" and a["algo_status"] == "ok"
    assert [x for x in a["experts"] if not x["symbol"]][0]["engine"]["in_universe"] is False
    cu = next(t for t in a["themes"] if t["theme"] == "copper")
    assert (cu["direction"], cu["paper"], cu["page"], cu["date"]) == ("BULLISH", "MAG1", 4, DATE)
    rows = {x["symbol"]: x for x in cu["stocks"]}
    assert rows["HINDCOPPER"]["rank"] == 7 and rows["HINDCOPPER"]["quality_pct"] == 0.8
    assert rows["HINDALCO"]["decision"] == "AVOID" and rows["HINDALCO"]["match"] == "EXPLICIT"
    assert "VEDL" not in rows and "NATIONALUM" not in rows              # OPS-14: no weak whole-sector match
    gold = next(t for t in a["themes"] if t["theme"] == "gold")
    assert gold["direction"] == "BEARISH" and gold["paper"] == "BS"
    assert a["counts"]["expert_stocks"] == 2 and a["counts"]["themes"] >= 2


def test_analysis_without_algo_section(real):
    s, m, u = real
    a = themes.analyse(analysis_docs(), u, latest=latest_doc(False), theme_map=m, structure=s)
    assert a["algo_status"] == "not available"
    assert all(x["engine"]["algo_status"] == "not available" and x["engine"]["algo"] == [] for x in a["experts"])
    assert all(st["algo_status"] == "not available" for t in a["themes"] for st in t["stocks"])
    none = themes.analyse(analysis_docs(), u, latest=None, theme_map=m, structure=s)
    assert none["experts"][0]["engine"]["rank"] is None and none["algo_status"] == "not available"


def test_news_never_turns_a_failing_stock_into_a_buy(real):
    """HINDALCO: AVOID with a SUSPECTED red flag, a bullish expert BUY call and a bullish copper theme -> still
    AVOID, and nothing in the output is a new decision."""
    s, m, u = real
    lat = latest_doc(True)
    a = themes.analyse(analysis_docs(), u, latest=lat, theme_map=m, structure=s)
    decisions = [x["engine"]["decision"] for x in a["experts"] if x["symbol"] == "HINDALCO"]
    decisions += [st["decision"] for t in a["themes"] for st in t["stocks"] if st["symbol"] == "HINDALCO"]
    assert decisions and set(decisions) == {"AVOID"}
    lay = stock_layer.build(analysis_docs(), u, lat["scorecard"], asof=DATE, red_flag_rows=lat["red_flags"])
    assert [f["level"] for f in lay["symbols"]["HINDALCO"]["red_flags"]] == ["SUSPECTED"]

    def keys(o):
        if isinstance(o, dict):
            return set(o) | set().union(*(keys(v) for v in o.values())) if o else set()
        if isinstance(o, list):
            return set().union(*(keys(v) for v in o)) if o else set()
        return set()
    assert not ({"action_label", "new_decision", "buy", "todays_list", "recommendation"} & (keys(a) | keys(lay)))
    assert "decision" not in keys(lay)                                     # the layer carries no decision at all


def test_analysis_is_deterministic(real):
    s, m, u = real
    docs = analysis_docs()
    a = themes.analyse(docs, u, latest=latest_doc(True), theme_map=m, structure=s)
    b = themes.analyse(list(reversed(docs)), list(reversed(u)), latest=latest_doc(True), theme_map=m, structure=s)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ---------------------------------------------------------------- 4. filing facts: check, publish, loader
def filing(sym="SYNX", typ="auditor_resignation", title="Synthetic: resignation of statutory auditor",
           summary="The company said its statutory auditor resigned.", when="2026-12-09T09:40:00+05:30", **kw):
    it = {"symbol": sym, "company": f"{sym} Synthetic Ltd", "type": typ, "title": title,
          "link": f"https://nsearchives.nseindia.com/corporate/{sym}_{typ}.pdf", "published_ist": when,
          "summary": summary, "source": "NSE-RSS Announcements"}
    it.update(kw)
    return it


def write_in(tmp_path, items, date=DATE, **extra):
    f = tmp_path / "filings_in.json"
    f.write_text(json.dumps({"date": date, "items": items, **extra}))
    return f


def test_filings_check_accepts_valid_and_dedupes(tmp_path, capsys):
    f = write_in(tmp_path, [filing(), filing(), filing("SYNY", "pledge_increase", "Synthetic encumbrance",
                                                       "Promoter created a pledge on shares.")],
                 feeds={"Announcements": "ok", "Sast_ReasonForEncumbrance": "empty"})
    code, items = filings_mode.check(f, DATE)
    assert code == 0 and len(items) == 2 and "PASS - 2 filing red flag(s)" in capsys.readouterr().out
    assert filings_mode.check(write_in(tmp_path, []), DATE)[0] == 0        # quiet morning is valid


@pytest.mark.parametrize("bad,why", [
    ({"link": "http://nsearchives.nseindia.com/x.pdf"}, "https on an NSE host"),
    ({"link": "https://www.bseindia.com/x.pdf"}, "https on an NSE host"),
    ({"type": "other"}, "is not one of"),
    ({"summary": " ".join(["word"] * 41)}, "longer than 40 words"),
    ({"published_ist": "2026-12-10T09:00:00+05:30"}, "after the file date"),
    ({"published_ist": "2026-11-20T09:00:00+05:30"}, "outside the filings window"),
    ({"published_ist": "2026-12-09 09:00"}, "published_ist must look like"),
    ({"symbol": "synx"}, "not an NSE symbol"),
    ({"source": "BS RSS"}, "NSE-RSS <feed>"),
    ({"extra": "x"}, "unexpected field"),
])
def test_filings_check_refuses_bad_items(tmp_path, bad, why):
    problems, _ = rf_filings.check_input({"date": DATE, "items": [filing(**bad)]}, DATE)
    assert any(why in p for p in problems), problems


def test_filings_check_accepts_nse_in_hosts_g124():
    # G124 (step 7, Sir's yes 13 Dec 2026): NSE serves filing PDFs from nsearchives.nseindia.in (recorded link shape from
    # probe run 48938092591) and redirects www.nseindia.com to www.nseindia.in - same NSE source, new host.
    # NF-1 G120: a www.nseindia.* listing page is accepted as a feed-level link only (link_kind "feed"; SUSPECTED).
    for link, kind in (("https://nsearchives.nseindia.in/corporate/SYNX_12122026110820_Reg30Outcome.pdf", {}),
                       ("https://www.nseindia.in/companies-listing/corporate-filings-announcements",
                        {"link_kind": "feed"})):
        problems, _ = rf_filings.check_input({"date": DATE, "items": [{**filing(link=link), **kind}]}, DATE)
        assert problems == [], (link, problems)
    for link in ("https://nsearchives.nseindia.in.example.invalid/x.pdf", "https://nseindia.in.evil.example/x.pdf",
                 "http://nsearchives.nseindia.in/x.pdf"):
        problems, _ = rf_filings.check_input({"date": DATE, "items": [filing(link=link)]}, DATE)
        assert any("https on an NSE host" in x for x in problems), (link, problems)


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


def branch_files(remote, branch):
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", branch], cwd=str(remote), capture_output=True, text=True)
    return r.stdout.split()


def test_filings_publish_to_local_bare_repo(tmp_path, repo, capsys):
    remote, clone = repo
    main_before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(clone), capture_output=True, text=True).stdout
    f = write_in(tmp_path, [filing()], feeds={"Announcements": "ok"})
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None) == 0
    # + the fixed no-deploy marker website/vercel.json (audit 9 Dec 2026, WEB-03; engine/ops/nodeploy.py)
    assert sorted(branch_files(remote, "filings-facts")) == [f"{DATE}/filings_{DATE}.json", "runs.log",
                                                             "website/vercel.json"]
    marker = subprocess.run(["git", "show", "filings-facts:website/vercel.json"], cwd=str(remote),
                            capture_output=True, text=True).stdout
    assert json.loads(marker) == {"git": {"deploymentEnabled": False}}
    assert "README.txt" not in branch_files(remote, "filings-facts")                 # orphan branch
    heads = subprocess.run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"], cwd=str(remote),
                           capture_output=True, text=True).stdout.split()
    assert sorted(heads) == ["filings-facts", "master"] or sorted(heads) == ["filings-facts", "main"]
    main_after = subprocess.run(["git", "rev-parse", heads[0] if heads[0] != "filings-facts" else heads[1]],
                                cwd=str(remote), capture_output=True, text=True).stdout
    assert main_after == main_before                                                 # main untouched
    doc = json.loads(subprocess.run(["git", "show", f"filings-facts:{DATE}/filings_{DATE}.json"], cwd=str(remote),
                                    capture_output=True, text=True).stdout)
    assert rf_filings.check_doc(doc) == [] and doc["items"][0]["symbol"] == "SYNX"
    # a second day appends
    f2 = write_in(tmp_path, [], date="2026-12-10")
    assert filings_mode.publish(f2, "2026-12-10", repo=clone, now=NOW + dt.timedelta(days=1),
                                sleep=lambda s: None) == 0
    log = subprocess.run(["git", "log", "--oneline", "filings-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 2


def test_filings_publish_refuses_invalid_input_and_extra_files(tmp_path, repo):
    remote, clone = repo
    assert filings_mode.publish(write_in(tmp_path, [filing(type="other")]), DATE, repo=clone, now=NOW) == 1
    assert branch_files(remote, "filings-facts") == []

    def runner(cmd, cwd, **kw):
        if cmd[1:3] == ["add", "-A"]:
            (Path(cwd) / DATE / "page.pdf").write_bytes(b"%PDF-1.4 SYNTHETIC")
        return subprocess.run(cmd, cwd=cwd, **kw)
    assert filings_mode.publish(write_in(tmp_path, [filing()]), DATE, repo=clone, now=NOW, runner=runner) == 1
    assert branch_files(remote, "filings-facts") == []


def test_filings_publish_retries_push_on_429(tmp_path, repo):
    remote, clone = repo
    state, sleeps = {"n": 0}, []

    def runner(cmd, cwd, **kw):
        if "push" in cmd:
            state["n"] += 1
            if state["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, "", "error: RPC failed; HTTP 429 curl 22")
        return subprocess.run(cmd, cwd=cwd, **kw)
    assert filings_mode.publish(write_in(tmp_path, [filing()]), DATE, repo=clone, now=NOW, runner=runner,
                                sleep=sleeps.append) == 0
    assert state["n"] == 2 and sleeps == [filings_mode.PUSH_RETRY_SLEEP_S]


# loader (engine/decision/redfeed.py) with and without filings facts
@pytest.fixture
def rf_env(tmp_path):
    uni = tmp_path / "uni.csv"
    with uni.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["symbol", "company_name", "isin"])
        for s in ("SYNX", "SYNY", "SYNZ"):
            w.writerow([s, f"{s} Synthetic Ltd", "SYNTHETIC"])
    cfg = redfeed.load_cfg(ENGINE / "config" / "redflag_sources.json")
    return cfg, uni


def publish_local(root, date, items):
    doc = rf_filings.build_doc(date, items, {"Announcements": "ok"}, NOW)
    (root / date).mkdir(parents=True, exist_ok=True)
    (root / date / f"filings_{date}.json").write_text(json.dumps(doc))


def test_loader_without_filings_facts_is_missing_not_a_crash(rf_env):
    cfg, uni = rf_env
    doc, summary = redfeed.build(cfg, now=NOW, universe_csv=uni, facts_docs=[], read_official=False,
                                 filings_root=None)
    assert summary["filings"]["state"] == "MISSING" and doc["counts"]["flags"] == 0
    e = redfeed.pipeline_entries(doc, summary)["red_flags_nse_filings_facts"]
    assert e["status"] == "disabled" and e["state"] == "MISSING"
    # a run with an injected http (dry run / tests) never reads the default checkout
    doc2, s2 = redfeed.build(cfg, now=NOW, universe_csv=uni, facts_docs=[], read_official=False, http=object())
    assert s2["filings"]["state"] == "MISSING"
    # the red_flags_file path (no summary filings) is MISSING too
    assert redfeed.filings_status({})["state"] == "MISSING"


def test_loader_with_filings_facts_levels_by_d20(tmp_path, rf_env):
    cfg, uni = rf_env
    root = tmp_path / "filings-facts"
    publish_local(root, "2026-12-05", [filing("SYNZ", "pledge_increase", "Synthetic encumbrance disclosure",
                                              "Promoter created a pledge on shares.", "2026-12-05T11:00:00+05:30")])
    publish_local(root, DATE, [
        filing(),                                                                      # auditor resignation: hard
        filing("SYNY", "guidance_cut", "Synthetic update: company cuts revenue guidance",
               "The company lowered its revenue guidance for the year."),
        filing("SYNZ", "auditor_resignation", "Synthetic: board meeting outcome", "Board approved quarterly results."),
    ])
    doc, summary = redfeed.build(cfg, now=NOW, universe_csv=uni, facts_docs=[], read_official=False,
                                 filings_root=root)
    assert summary["filings"]["state"] == "OK" and summary["filings"]["files"] == 2
    rows = {(r["symbol"], r["type"]): r for r in redfeed.rows_for_latest(doc)}
    assert rows[("SYNX", "auditor_resignation")]["level"] == "CONFIRMED"
    assert rows[("SYNY", "guidance_cut")]["level"] == "SUSPECTED"
    assert "exchange filing that is not a hard or strong action" in rows[("SYNY", "guidance_cut")]["reasons"][0]
    assert rows[("SYNZ", "pledge_increase")]["level"] == "SUSPECTED"
    # type stated by the digest but not found by the keyword rules -> unverified -> SUSPECTED only
    assert rows[("SYNZ", "auditor_resignation")]["level"] == "SUSPECTED"
    ev = rows[("SYNX", "auditor_resignation")]["evidence"][0]
    assert ev["source_kind"] == "official" and ev["link"].startswith("https://nsearchives.nseindia.com/")
    assert "read by the reader task" in ev["source"] and ev["filing"] is True
    # every filing flag reaches load_red_flags (https link) -> blocks buys
    assert {i["symbol"] for i in doc["items"]} == {"SYNX", "SYNY", "SYNZ"}
    assert redfeed.pipeline_entries(doc, summary)["red_flags_nse_filings_facts"]["status"] == "ok"


def test_loader_stale_and_bad_files(tmp_path, rf_env):
    cfg, uni = rf_env
    root = tmp_path / "filings-facts"
    publish_local(root, "2026-12-08", [filing(when="2026-12-08T10:00:00+05:30")])
    (root / "2026-12-07").mkdir()
    (root / "2026-12-07" / "filings_2026-12-07.json").write_text("{not json")
    docs, st = rf_filings.load_window(root, NOW, 30)
    assert st["state"] == "STALE" and st["latest"] == "2026-12-08" and len(st["bad"]) == 1
    root2 = tmp_path / "only-bad"
    (root2 / DATE).mkdir(parents=True)
    (root2 / DATE / f"filings_{DATE}.json").write_text(json.dumps({"kind": "x"}))
    assert rf_filings.load_window(root2, NOW, 30)[1]["state"] == "FAILED"


def test_negated_filing_is_ignored():
    it = filing(title="Synthetic: company denies report of fraud", typ="fraud_or_forensic",
                summary="The company denies the report of fraud as baseless.")
    ev, un, ig = rules.filing_evidence(it, lambda **kw: {"status": "resolved", "symbols": ["SYNX"], "how": "symbol"})
    assert ev == [] and "negated" in ig[0]["reason"]


# ---------------------------------------------------------------- W9: no reader, no digest -> list still produced
def test_engine_runs_without_reader_and_without_digest(tmp_path):
    import validate_latest_json
    from decision_helpers import env, run
    res = run(env(tmp_path), news=False)
    doc = res["doc"]
    assert validate_latest_json.validate(doc, require_version="2.1") == []
    assert {p["status"] for p in doc["newspapers"]["papers"]} == {"NOT_RUN"}
    src = doc["pipeline_status"]["sources"]
    assert src["red_flags_nse_filings_facts"]["state"] == "MISSING"
    assert src["red_flags_nse_filings_facts"]["status"] == "disabled"
    assert doc["watchlist"] and any(w.get("rank") for w in doc["watchlist"])


# ---------------------------------------------------------------- text route (PR #20) x extra sources x parts
SMALL = {**CFG, "session": {**CFG["session"], "text_section_chars": 200}}
TLINE = "SYNTHETIC TEXT ROUTE LINE - NOT A REAL MAGAZINE. Copper firm. Omega Cement: target Rs 2,400 ok. "      # 96 characters as before: section counts unchanged


@pytest.fixture
def text_mag_day(tmp_path):
    """FE as a PDF; a magazine over 10 MB in two files: part 1 a PDF, part 2 only as the connector's text
    (`<Drive name>.pdf.txt`); a second magazine only on the text route; a third PDF whose text is also there."""
    d = tmp_path / "pdfs"
    d.mkdir()
    (d / "FE_09122026.pdf").write_bytes(make_pdf([f"{TEXT} FE page 1", f"{TEXT} FE page 2"]))
    (d / "Sample Money Weekly 09-12-2026 part 1.pdf").write_bytes(make_pdf([f"{TEXT} mag p1", f"{TEXT} mag p2"]))
    (d / "Sample Money Weekly 09-12-2026 part 2.pdf.txt").write_text("".join(f"{TLINE}{i}\n" for i in range(5)))
    (d / "Sample Big Report.pdf.txt").write_text("".join(f"{TLINE}{i}\n" for i in range(3)))
    (d / "Sample Small Note.pdf").write_bytes(make_pdf([f"{TEXT} small note"]))
    (d / "Sample Small Note.pdf.txt").write_text(TLINE)                 # the PDF is there too: text ignored
    (d / "drive_files.json").write_text(json.dumps([
        {"name": "FE_09122026.pdf", "createdTime": T("06:00")},
        {"name": "Sample Money Weekly 09-12-2026 part 1.pdf", "createdTime": T("06:10")},
        {"name": "Sample Money Weekly 09-12-2026 part 2.pdf", "createdTime": T("06:20"), "route": "text"},
        {"name": "Sample Big Report.pdf", "createdTime": T("06:30"), "route": "text"},
        {"name": "Sample Small Note.pdf", "createdTime": T("06:40")}]))
    m = session_mode.prepare(d, DATE, SMALL, tmp_path / "work", now=NOW)
    return tmp_path, m


def test_text_route_works_for_extra_sources_and_their_parts(text_mag_day):
    _, m = text_mag_day
    by = {e["paper"]: e for e in m["papers"]}
    mag = by["MAG1"]
    assert mag["name"] == "Sample Money Weekly" and mag["extra"] is True
    assert [(x["route"], x["first_page"], x["last_page"]) for x in mag["parts"]] == [("pdf", 1, 2), ("text", 3, 5)]
    assert [x["unit"] for x in mag["pages"]] == ["pdf_page"] * 2 + ["text_section"] * 3
    big = by["MAG2"]
    assert big["name"] == "Sample Big Report" and [x["route"] for x in big["parts"]] == ["text"]
    assert big["pages_readable"] == 2 and big["parts"][0]["pdf_path"] is None
    assert by["MAG3"]["name"] == "Sample Small Note" and [x["route"] for x in by["MAG3"]["parts"]] == ["pdf"]
    assert any(i["name"] == "Sample Small Note.pdf.txt" and "the PDF is read" in i["reason"]
               for i in m["ignored_files"])
    plan = session_mode.plan_text(m)
    blk = plan.split("=== PAPER BLOCK MAG1 ")[1].split("=== END MAG1 ===")[0]
    assert "5 pages + text sections in 2 file(s)" in blk
    assert ("file 2 'Sample Money Weekly 09-12-2026 part 2.pdf' (TEXT ROUTE: Drive file over 10 MB, text only, "
            "no page images) = sections 3-5") in blk and "rule 11" in blk
    assert "file 1 'Sample Money Weekly 09-12-2026 part 1.pdf' = paper pages 1-2" in blk
    blk2 = plan.split("=== PAPER BLOCK MAG2 ")[1].split("=== END MAG2 ===")[0]
    assert "2 text sections in 1 file(s)" in blk2 and "for a TEXT ROUTE file NNN = text section NNN" in blk2
    assert "MAG2 (Sample Big Report, extra source): 2 text sections" in plan


def test_per_paper_rules_carry_rule_11():
    text = session_mode.rules_text("MAG2", DATE)
    assert text.startswith("YOU ARE THE READING SUB-AGENT FOR MAG2 ONLY")
    assert "11. TEXT ROUTE" in text and "TEXT SECTION number" in text and "FULL READ, NO TIME BOX" in text


def test_text_route_extra_source_through_parts_merge_and_finalize(text_mag_day, capsys):
    tmp, m = text_mag_day
    parts = tmp / "parts"
    write_part(parts, "FE", chunk([1, 2]))
    write_part(parts, "MAG1", chunk([1, 2, 3, 4, 5], views=[view(4, "Copper")]))          # page 4 = text section 2
    write_part(parts, "MAG2", chunk([1, 2], stock_calls=[call(2, "Omega Cement")]))
    write_part(parts, "MAG3", chunk([1]))
    for code in ("MAG1", "MAG2"):
        assert session_mode.main(["check", "--facts-in", str(parts / f"{code}.json"), "--work-dir",
                                  str(tmp / "work")]) == 0
    bad = write_part(tmp / "bad", "MAG2", chunk([1, 2, 3]))                              # section 3 does not exist
    assert session_mode.main(["check", "--facts-in", str(bad), "--work-dir", str(tmp / "work")]) == 1
    out = tmp / "facts_in.json"
    assert session_mode.main(["merge-parts", "--parts-glob", str(parts / "*.json"), "--date", DATE,
                              "--out", str(out)]) == 0
    capsys.readouterr()
    code, rep = session_mode.finalize(out, tmp / "work", DATE, tmp / "out", SMALL, now=NOW,
                                      resolver=Resolver(SYNTHETIC_MASTER, []))
    assert code == 0
    ex = {x["paper"]: x for x in rep["extra_sources"]}
    assert ex["MAG1"]["status"] == "PARTIAL" and session_mode.TEXT_ROUTE_NOTE in ex["MAG1"]["note"]
    assert ex["MAG2"]["status"] == "PARTIAL" and ex["MAG2"]["pages_unconfirmed"] == []
    assert ex["MAG3"]["status"] == "READ" and ex["MAG2"]["name"] == "Sample Big Report"
    doc = json.loads((tmp / "out" / f"facts_{DATE}.json").read_text())
    assert validate.validate_def(doc, "facts_file") == []
    assert [c["id"] for c in doc["items"]["stock_calls"]] == ["MAG2-p2-call-1"]
    assert rep["reader_summary"]["themes"] == ["copper"]
    assert not list((tmp / "pdfs").glob("*.pdf")) and not list((tmp / "pdfs").glob("*.txt"))
    assert rep["pdfs_deleted"] is True and rep["temp_dir_removed"] is True
    block = session_mode.summary_block(rep)
    assert "MAG2  Sample Big Report" in block and "PARTIAL" in block


def test_filings_all_feeds_failed_publishes_FAILED_not_a_quiet_day(tmp_path, repo):
    """Step 0, 10 Dec 2026: every NSE feed blocked -> the file says FAILED; the engine shows FAILED, not OK."""
    remote, clone = repo
    f = write_in(tmp_path, [], feeds={"Announcements": "failed", "Encumbrance": "failed"})
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None) == 0
    doc = json.loads(subprocess.run(["git", "show", f"filings-facts:{DATE}/filings_{DATE}.json"], cwd=str(remote),
                                    capture_output=True, text=True).stdout)
    assert doc["status"] == "FAILED" and rf_filings.check_doc(doc) == []
    log = subprocess.run(["git", "show", "filings-facts:runs.log"], cwd=str(remote), capture_output=True, text=True)
    assert f"{DATE} FAILED" in log.stdout
    root = tmp_path / "ff"
    (root / DATE).mkdir(parents=True)
    rf_filings.file_path(root, DATE).write_text(json.dumps(doc))
    docs, st = rf_filings.load_window(root, NOW, 3)
    assert docs == [] and st["state"] == "FAILED" and "every NSE feed failed" in st["error"]
    # items with every feed failed is a contradiction -> refused
    bad = write_in(tmp_path, [filing()], feeds={"Announcements": "failed"})
    assert filings_mode.publish(bad, DATE, repo=clone, now=NOW, sleep=lambda s: None) == 1


def test_filings_publish_twice_makes_one_commit(tmp_path, repo):
    remote, clone = repo
    f = write_in(tmp_path, [filing()], feeds={"Announcements": "ok"})
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None) == 0
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW + dt.timedelta(minutes=5), sleep=lambda s: None) == 0
    log = subprocess.run(["git", "log", "--oneline", "filings-facts"], cwd=str(remote), capture_output=True, text=True)
    assert len(log.stdout.splitlines()) == 1


def test_secrets_missing_day_not_an_edition(tmp_path):
    """G024 (B2-4): a news-facts day folder whose run report (or facts file) says SECRETS_MISSING - the retired 7 Dec
    files - is never an edition: available_days skips it, so edition_date and the red-flag window never count it.
    SYNTHETIC files only."""
    from decision import synthetic
    good, bad = "2026-12-04", "2026-12-07"
    synthetic.write_facts(tmp_path, good, synthetic.facts_doc(good))
    doc = synthetic.facts_doc(bad)
    doc["status"] = "SECRETS_MISSING"
    synthetic.write_facts(tmp_path, bad, doc)                       # write_facts copies the status into the report
    rep = json.loads((tmp_path / bad / f"run_report_{bad}.json").read_text())
    assert rep["status"] == "SECRETS_MISSING"
    assert newsfeed.available_days(tmp_path) == [good]
    # the report alone saying so is enough (facts file left with another status)
    doc["status"] = "PARTIAL"
    (tmp_path / bad / f"facts_{bad}.json").write_text(json.dumps(doc))
    assert newsfeed.available_days(tmp_path) == [good]


def test_filings_publish_writes_session_id(tmp_path, repo):
    """G009 (B2-4): the filings publisher writes `session=<id>` too (optional; absent when not given)."""
    remote, clone = repo
    f = write_in(tmp_path, [filing()], feeds={"Announcements": "ok"})
    assert filings_mode.publish(f, DATE, repo=clone, now=NOW, sleep=lambda s: None, session="session_01TEST") == 0
    log = subprocess.run(["git", "show", "filings-facts:runs.log"], cwd=str(remote), capture_output=True, text=True)
    assert log.stdout.strip().splitlines()[-1].endswith(" session=session_01TEST")
    assert "--session" in subprocess.run([sys.executable, str(ENGINE / "news" / "filings_mode.py"), "publish", "-h"],
                                         capture_output=True, text=True).stdout
