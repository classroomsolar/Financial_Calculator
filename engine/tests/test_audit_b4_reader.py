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
from news import facts, feeds, output, papers as paperlib, themes, validate  # noqa: E402
from news.resolver import SectorMap, from_config  # noqa: E402
from redflags import filings as rf_filings, news_adapter, rules  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
CFG = output.load_config(ENGINE / "config" / "news_reader.json")
DATE = "2026-12-07"
NOW = dt.datetime(2026, 12, 7, 10, 0, tzinfo=paperlib.IST)
TEXT_ROUTE_NOTE = "text route (Drive file over 10 MB): page = text section, not printed page; pictures/charts not read"   # old files
EMPTY = {"page_notes": [], "market_views": [], "views": [], "stock_calls": [], "company_news": [], "red_flags": [],
         "macro_figures": []}


def chunk(notes, **lists):
    c = json.loads(json.dumps(EMPTY))
    c["page_notes"] = [{"page": p, "status": s} for p, s in notes]
    c.update(lists)
    return c


def news(page, company, summary="A fictional company update."):
    return {"page": page, "company_text": company, "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
            "summary": summary}


# ================================================================= OPS-03: an unreadable paper is not read
def test_check_chunk_counts_unreadable_pages_as_not_read():
    kept, drops, read = facts.check_chunk(chunk([(1, "READ"), (2, "UNREADABLE"), (3, "NO_RELEVANT_CONTENT"),
                                                 (2, "UNREADABLE")]), 1, 4)
    assert set(read) == {1, 3} and read.unreadable == {2} and read.reported == {1, 2, 3} and drops == []
    _, _, again = facts.check_chunk(chunk([(1, "UNREADABLE"), (1, "READ")]), 1, 1)       # the last note wins
    assert set(again) == {1} and again.unreadable == set()


def test_validator_refuses_a_paper_shown_as_read_beyond_what_was_read():
    base = {"paper": "FE", "name": "Financial Express", "pages_total": 22, "items_extracted": 0, "note": None}
    def errs(**row):
        return validate_latest_json._check_reader_quality({"newspapers": {"date": DATE, "papers": [{**base, **row}]}})
    assert errs(status="FAILED", pages_read=3, pages_unreadable=19) == []
    assert any("must be FAILED" in e for e in errs(status="PARTIAL", pages_read=3, pages_unreadable=19))
    assert any("status READ with" in e for e in errs(status="READ", pages_read=21, pages_unreadable=1))
    assert any("exceed pages_total" in e for e in errs(status="FAILED", pages_read=22, pages_unreadable=19))
    assert errs(status="PARTIAL", pages_read=22) == []                    # a file from before the audit: no field


# ================================================================= OPS-08 (3): the page label of old text-route files
def test_red_flag_reference_uses_the_page_label():
    doc = {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": DATE,
           "papers": [{"paper": "ET", "status": "PARTIAL", "note": TEXT_ROUTE_NOTE}],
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


# ================================================================= OPS-13: resolver recall, precision unchanged
@pytest.fixture(scope="module")
def resolver():
    return from_config(CFG)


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
    tr = {"paper": "FE", "status": "PARTIAL", "pages_unconfirmed": [], "partial_reasons": ["TEXT_ROUTE"], "note": TEXT_ROUTE_NOTE}
    read = {"paper": "ET", "status": "READ", "pages_unconfirmed": [], "note": None}
    st = newsfeed.status_entry(DATE, doc(tr, read), None, None)
    assert st["status"] == "ok" and st["error"] is None and "text route: 1 paper(s)" in st["detail"]
    old = {"paper": "FE", "status": "PARTIAL", "pages_unconfirmed": [], "note": TEXT_ROUTE_NOTE}      # 9 Dec file
    assert newsfeed.status_entry(DATE, doc(old, read), None, None)["status"] == "ok"
    for worse in ({**tr, "partial_reasons": ["TEXT_ROUTE", "PAGES_UNREADABLE"]},
                  {**old, "pages_unconfirmed": [3]}, {**old, "note": TEXT_ROUTE_NOTE + "; file(s) not read: 'x'"},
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
