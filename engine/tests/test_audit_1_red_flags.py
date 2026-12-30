"""Audit 1 (30 Dec 2026), red flags and filings, rounds 1 to 3: every example the audit gave, and next to it the true event
that must go on counting. SYNTHETIC companies only; no network. Records: plan/Audit_report.md section 18."""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import pytest

from news import branch_fetch
from news import filings_build as fb
from news import filings_fetch as ff
from redflags import archive, company_map, filings, news_adapter, output, rules, sources, subject
from redflags.sources import IST

NOW = dt.datetime(2026, 12, 30, 8, 0, tzinfo=IST)
SE, FR, DE = "sebi_or_regulator_order", "fraud_or_forensic", "debt_default_or_downgrade"
IN, AU, QU = "insolvency_or_nclt", "auditor_resignation", "qualified_audit_opinion"
CONF, SUSP = rules.CONFIRMED, rules.SUSPECTED


def to(**names):
    return lambda **k: {"status": "resolved", "symbols": list(names), "how": "test", "names": names}


ACME, BANK = to(ACME="Acme Limited"), to(ACME="Acme Bank Limited")


def levels(result):
    groups = {}
    for e in result[0]:
        groups.setdefault((e["symbol"], e["type"]), []).append(e)
    return {k: rules.level_for(v)[0] for k, v in groups.items()}


def official(title, raw="", resolve=ACME):
    return levels(rules.official_evidence({"source": "sebi_rss", "title": title, "raw_text": raw, "link": "https://www.sebi.gov.in/x",
                                           "published_ist": NOW.isoformat()}, resolve))


def filing(title, typ):
    return levels(rules.filing_evidence({"type": typ, "title": title, "symbol": "ACME", "company": "Acme Limited", "text_status": "plain",
                                         "link": "https://nsearchives.nseindia.com/a.pdf", "published_ist": NOW.isoformat()}, ACME)).get(("ACME", typ))


def fact(typ, summary, paper="ET", name=None, date="2026-12-29"):
    return {"type": typ, "company": "Acme Limited", "symbol": "ACME", "paper": paper, "page": 1, "edition_date": date,
            "summary": summary, "copy_check_status": "PASS", "source_name": name}


def news(typ, summary):
    return levels(rules.newspaper_evidence(fact(typ, summary), ACME)).get(("ACME", typ))


# ---------------------------------------------------------------- round 1: the words
@pytest.mark.parametrize("text,typ", [
    ("Audit found non-fraudulent accounting error", FR),
    ("Acme Ltd says it surveys customers annually", SE), ("Acme Ltd says it searches for new acquisitions", SE),
    ("Auditor issued un-qualified opinion on Acme Ltd accounts", QU),
    ("Non\u2013promoter entity sold 3% stake", "promoter_exit_or_large_sale"),
    ("Acme Limited - Cost auditor resigns and statutory auditor appointed", AU),
    ("Statutory auditor re-appointed, cost auditor resigns", AU)])
def test_words_that_are_no_event(text, typ):
    f = rules.classify(text).get(typ)
    assert f is None or f["negated"]


@pytest.mark.parametrize("text,typ", [
    ("Audit found fraudulent accounting", FR), ("I-T searches Acme Ltd offices", SE), ("Income tax department raids Acme", SE),
    ("ED raids Acme Ltd offices in Mumbai", SE), ("ED summons Acme CFO", SE), ("Acme offices raided by the ED", SE),
    ("Auditor issued qualified opinion on Acme", QU), ("Promoter entity sold 3% stake", "promoter_exit_or_large_sale"),
    ("Cost auditor and statutory auditor resign", AU)])
def test_words_that_are_an_event(text, typ):
    f = rules.classify(text).get(typ)
    assert f and not f["negated"]


def test_ed_acts_on_somebody_else():
    names = ("YES Bank", "YES Bank Limited")
    f = rules.classify("ED attaches \u20b91,414 crore assets of Suraksha ARC, alleges YES Bank funds were routed back to bank", names=names)
    assert f[SE]["negated"]
    assert not rules.classify("ED attaches \u20b91,414 crore assets of YES Bank", names=names)[SE]["negated"]
    assert not rules.classify("ED raids offices of YES Bank in Mumbai", names=names)[SE]["negated"]


def test_a_lenders_notice_to_its_borrowers_is_no_default_of_the_lender():
    assert CONF not in official("Issued wilful defaulter show-cause notices dated December 19 to Venugopal over Videocon group dues.", "", BANK).values()


def test_ed_only_in_capitals():
    assert SE not in rules.classify("The company led raids on its rival's market share")
    assert SE not in rules.classify("Acme started searches for a new chief")


@pytest.mark.parametrize("title,raw", [
    ("RBI imposes monetary penalty on Acme Bank Limited for non-compliance with fraud risk management norms",
     "Monetary penalty of Rs 10 lakh imposed on Acme Bank Limited for deficiency in fraud monitoring."),
    ("RBI imposes monetary penalty on Acme Bank Limited for delayed reporting of fraud detection software update", ""),
    ("Adjudication Order imposing monetary penalty on Acme Bank Limited for late disclosure without any fraud", ""),
    ("RBI imposes monetary penalty on Acme Bank Limited. Customers reported cyber fraud of Rs 1 lakh.", ""),
    ("RBI imposes monetary penalty on Acme Bank Limited for breach of repo norms", ""),
    ("SEBI order against Acme Bank Limited: Acme Bank Limited is not debarred", "")])
def test_a_small_step_never_forces_a_sale(title, raw):
    got = official(title, raw, BANK)
    assert got and set(got.values()) == {SUSP}


@pytest.mark.parametrize("title", [
    "RBI imposes monetary penalty on Acme Bank Limited for fraud committed by the bank",
    "RBI issues Section 35A directions to Acme Bank Limited citing reverse repo irregularities",
    "RBI cancels certificate of registration of Acme Bank Limited", "RBI revokes certificate of registration of Acme Bank Limited",
    "Acme Bank Limited's banking licence revoked by RBI"])
def test_a_strong_step_still_does(title):
    assert official(title, "", BANK)[("ACME", SE)] == CONF


def test_a_market_operation_is_still_left_out():
    for t in ("Result of the 2-day Variable Rate Repo (VRR) auction held on November 23, 2026", "Money Market Operations as on November 21, 2026"):
        ev, un, ig = rules.official_evidence({"source": "rbi", "title": t, "link": "https://rbi.org.in/x", "published_ist": NOW.isoformat()}, ACME)
        assert not ev and "market operation" in ig[0]["reason"]


# ---------------------------------------------------------------- round 1: whom is the order on
@pytest.mark.parametrize("title", [
    "SEBI order debarring Acme Limited's MD and CEO, John Doe, from securities market",
    "SEBI order debarring Acme Limited's director, John Doe, from securities market",
    "SEBI order debarring Rajesh Kumar, Acme Limited's CFO, from securities market",
    "Acme Limited reports that Mr. X is debarred from securities market",
    "Acme Limited informs that its auditor ABC is debarred from securities market",
    "Acme Limited says its subsidiary XYZ is debarred from securities market",
    "SEBI Final Order against Mr. X, director on Acme Limited's board",
    "SEBI Final Order against Mr. X based on Acme Limited's disclosure",
    "SEBI order debarring Mr. X for fraud of Rs 50 crore against Acme Limited"])
def test_an_order_on_somebody_else_never_forces_a_sale(title):
    got = official(title)
    assert got and set(got.values()) == {SUSP}


@pytest.mark.parametrize("title,typ", [
    ("SEBI order debarring Acme Limited from the securities market", SE),
    ("SEBI order debarring Acme Limited, John Doe and Jane Roe from the securities market", SE),
    ("SEBI order debarring Acme Limited and Mr. X from the securities market", SE),
    ("Acme Limited says it is debarred from the securities market", SE),
    ("SEBI final order debarring Acme Limited against public interest", SE),
    ("SEBI alleges fraud by Acme Limited against investors", FR),
    ("Acme Limited - SEBI Final Order against the promoters", SE), ("Acme Limited - SEBI Final Order against directors", SE)])
def test_an_order_on_the_company_still_does(title, typ):
    assert official(title)[("ACME", typ)] == CONF


@pytest.mark.parametrize("title", ["SEBI final order debarring ABC Industries Limited; XYZ Infra Limited is the complainant",
                                   "SEBI final order against ABC Industries Limited in the matter of XYZ Infra Limited"])
def test_two_companies_in_one_title_are_judged_apart(title):
    got = official(title, "", to(ABC="ABC Industries Limited", XYZ="XYZ Infra Limited"))
    assert got == {("ABC", SE): CONF, ("XYZ", SE): SUSP}


@pytest.mark.parametrize("symbol,name,title", [
    ("TORNTPHARM", "Torrent Pharmaceuticals Limited", "SEBI final order debarring Torrent Power Limited in the matter of Torrent Pharmaceuticals Limited"),
    ("GUJGASLTD", "Gujarat Gas Limited", "SEBI final order debarring Gujarat Fluorochemicals Limited from securities market")])
def test_a_first_word_that_companies_share_is_no_name(symbol, name, title):
    assert official(title, "", to(**{symbol: name})) == {(symbol, SE): SUSP}
    assert name.split()[0] not in subject.names_of(symbol, name)
    assert "Cyient" in subject.names_of(None, "Cyient Limited")            # the whole name is one word: it stays


def test_every_first_word_two_companies_of_the_list_share_is_known():
    with (Path(subject.UNIVERSE)).open(encoding="utf-8-sig") as fh:
        words = [r["company_name"].split()[0].lower() for r in csv.DictReader(fh)]
    shared = {w for w in words if words.count(w) > 1 and len(w) >= 4 and w.isalpha()}
    assert shared <= subject._NOT_ALONE | subject._SHARED_FIRST


@pytest.mark.parametrize("summary", ["SEBI passes final order in respect of Mr. X debarring him from securities market",
                                     "SEBI bars Mr. X from securities market"])
def test_a_paper_that_names_only_a_person(summary):
    assert news(SE, summary) == SUSP


def test_the_penalty_is_small_the_auditor_is_not():
    assert official("SEBI imposes monetary penalty of Rs 1 lakh on Acme Limited; statutory auditor resigns") == {("ACME", SE): SUSP, ("ACME", AU): CONF}
    assert news(AU, "Acme Limited paid Rs 5 lakh penalty and its statutory auditor resigned") == CONF
    assert filing("Acme Limited - Resignation of statutory auditor following penalty by SEBI", AU) == CONF


# ---------------------------------------------------------------- round 1: grades, filings, clauses
@pytest.mark.parametrize("title,typ,want", [
    ("Acme Limited - CARE downgrades from CARE A- (Issuer Not Cooperating) / CARE D to CARE BBB+", DE, SUSP),
    ("Acme Limited - CARE downgrades from CARE A- (Negative); CARE D to CARE BBB+", DE, SUSP),
    ("Acme Limited - CARE downgrades from CARE BBB- (Issuer Not Cooperating) to CARE D", DE, CONF),
    ("Acme Limited - Infomerics downgrades Acme Limited to IVR D", DE, CONF),
    ("Acme Limited - Brickwork downgrades Acme Limited to BWR D", DE, CONF),
    ("Acme Limited - India Ratings downgrades Acme Limited to IND-RA D", DE, CONF),
    ("Acme Limited - Moody's downgrades Acme Limited to Ba1", DE, CONF),
    ("Acme Limited - Moody's downgrades Acme Limited to Baa3", DE, SUSP),
    ("Acme Limited - ICRA downgrades NCDs of ABC Developers to D", DE, SUSP),
    ("Acme Limited - NCLT admits insolvency petition against ABC Ventures", IN, SUSP),
    ("Acme Limited - NCLT admits CIRP against Acme's vendor", IN, SUSP),
    ("Acme Limited - NCLT admits CIRP against Acme Limited", IN, CONF),
    ("Acme Limited - NCLT admits CIRP, company has no funds to repay", IN, CONF),
    ("Acme Limited - Default in repayment of loan, company has not paid Rs 50 crore", DE, CONF),
    ("Acme Limited - SEBI order restraining Acme Limited from securities market, no stay granted", SE, CONF),
    ("Acme Limited - Resignation of statutory auditor, no pending fees", AU, CONF),
    ("Acme Limited - Default in payment of interest on NCDs (no default on bank loans)", DE, SUSP),
    ("Acme Limited - Disclosure of default in payment of interest (Nil)", DE, None)])
def test_filing_titles(title, typ, want):
    assert filing(title, typ) == want


def test_a_new_sentence_after_ltd():
    assert official("No default by Acme Ltd. Subsidiary XYZ Ltd. defaulted on its loan.") == {("ACME", DE): SUSP}
    assert filing("Acme Limited - Subsidiary ABC Ltd. Defaults on Loan Repayment", DE) == SUSP
    assert len(rules.clauses("Order against Mr. X. A. new policy was announced.")) == 2
    assert rules.clauses("Order against Mr. J. K. Doe was stayed.") == ["Order against Mr. J. K. Doe was stayed."]


def test_the_lender_and_the_buyer():
    assert official("Acme Bank Limited declares Rs 500 crore loan as fraud", "", BANK) == {}
    assert official("Acme Bank Limited classifies the ABC Ltd account as fraud", "", BANK) == {}
    assert official("RBI uncovers Acme Bank Limited's housing loan fraud of Rs 200 crore", "", BANK) == {("ACME", FR): SUSP}
    for t in ("Acme Limited acquires rival and NCLT admits insolvency petition against Acme Limited",
              "NCLT admits insolvency against Acme Limited after Acme Limited acquired XYZ", "Acme Limited to buy rival, faces insolvency petition"):
        assert ("ACME", IN) in official(t)
    assert official("Acme Limited to acquire XYZ out of insolvency") == {}


def test_one_paper_under_two_codes_is_one_paper():
    def level(*facts):
        return rules.level_for([e for f in facts for e in rules.newspaper_evidence(f, ACME)[0]])[0]
    said = "Accounting irregularities at Acme"
    assert level(fact(FR, said, "Mint"), fact(FR, said, "MAG1", "Mint")) == SUSP
    assert level(fact(FR, said, "BS"), fact(FR, said, "MAG1", "Business Standard")) == SUSP
    assert level(fact(FR, said, "BS"), fact(FR, said, "MAG1", "Business India")) == CONF


def test_a_bad_fact_or_time_never_stops_the_run():
    for bad in ({"paper": ["ET"]}, {"summary": ["x"]}, {"edition_date": "2026-W53-2"}, {"company": 123, "symbol": None}, {"paper": "MAG1\n"}):
        ev, un, ig = rules.newspaper_evidence({**fact(DE, "Acme defaulted"), **bad}, ACME)
        assert not ev and not un and "invalid newspaper fact" in ig[0]["reason"]
    head = {"type": DE, "title": "Acme defaults on loan", "link": "https://x.example/z", "published_ist": "not-a-date", "symbol": "ACME"}
    order = {"source": "sebi_rss", "title": "SEBI order against Acme Limited", "link": "https://www.sebi.gov.in/x", "published_ist": "2026-12-29T12:00:00"}
    doc = rules.evaluate([order], [], ACME, now=NOW, headline_items=[head])
    assert [g["type"] for g in doc["groups"]] == [SE] and any("no readable time" in i["reason"] for i in doc["ignored"])


# ---------------------------------------------------------------- round 2
ITEM = {"symbol": "ACME", "company": "Acme Limited", "type": DE, "title": "t", "link": "https://nsearchives.nseindia.com/a.pdf",
        "published_ist": "2026-12-29T10:00:00+05:30", "summary": "s", "source": "NSE-RSS Announcements"}
FEED_LINK = "https://nsearchives.nseindia.com//content/rss/Online_announcements.xml"


def test_a_feed_address_is_no_filing():
    assert filings.check_item({**ITEM, "link": FEED_LINK}, "2026-12-30") and ff.link_kind(FEED_LINK) == "feed"
    assert filings.check_item(ITEM, "2026-12-30") == [] and filings.check_item({**ITEM, "symbol": "ACME\n"}, "2026-12-30")


def test_a_name_must_be_the_company():
    names = {"TORNTPHARM": "Torrent Pharmaceuticals Ltd.", "TORNTPOWER": "Torrent Power Ltd.", "HDFCBANK": "HDFC Bank Ltd.", "INFY": "Infosys Ltd.",
             "TCS": "Tata Consultancy Services Ltd."}
    for company, symbol, want in (("Torrent", "TORNTPHARM", False), ("HDFC Bank Financial Services", "HDFCBANK", False), ("HDFC Bank Limited", "HDFCBANK", True),
                                  ("Tata Consultancy", "TCS", True), ("Infosys Limited (formerly Infosys Technologies)", "INFY", True)):
        assert filings.name_matches(company, symbol, names)[0] is want, company


def test_the_more_careful_status_of_a_twin_is_kept():
    a = {**ITEM, "link": "https://nsearchives.nseindia.com/content/rss/x.xml", "link_kind": "feed"}
    for first, second in (("plain", "denied"), ("denied", "plain")):
        _p, items = filings.check_input({"date": "2026-12-30", "items": [{**a, "text_status": first}, {**a, "text_status": second}]}, "2026-12-30")
        assert [i["text_status"] for i in items] == ["denied"]


def doc(day="2026-12-30", **more):
    return {"schema_version": filings.SCHEMA_VERSION, "kind": filings.KIND, "date": day, "mode": filings.RUNNER_MODE, "synthetic": False,
            "status": "OK", "items": [], "feeds": {"Board Meetings": "ok"}, "events": [], "events_skipped": [], **more}


def test_a_file_that_names_no_feed_is_not_ok():
    assert filings.check_doc(doc()) == []
    assert filings.check_doc(doc(feeds={})) and filings.check_doc(doc(feeds={"Announcements": "unknown_garbage"}))


@pytest.mark.parametrize("text,hour", [("29 Dec 2026 02:30:00 PM", 14), ("29 Dec 2026 02:30:00 AM", 2), ("29 Dec 2026 12:30:00 PM", 12), ("29 Dec 2026 12:30:00 AM", 0)])
def test_pm_is_read(text, hour):
    assert sources.parse_date(text)[0] == dt.datetime(2026, 12, 29, hour, 30, tzinfo=IST) == ff.parse_pubdate(text)


CFG = {"id": "sebi_rss", "allowed_hosts": ["www.sebi.gov.in"], "naive_dates_are_ist": True, "url": "https://www.sebi.gov.in/x", "enabled": True, "format": "rss"}


def rss(title, link="<link>https://www.sebi.gov.in/x</link>"):
    return f"<rss><channel><item><title>{title}</title>{link}<pubDate>29 Dec 2026</pubDate></item></channel></rss>"


def test_official_lists():
    assert sources.parse_rss(rss("Order on <b>Acme</b> Limited"), CFG)[0][0]["title"] == "Order on Acme Limited"
    links = '<link rel="enclosure" href="https://www.sebi.gov.in/wrong.pdf"/><link rel="alternate" href="https://www.sebi.gov.in/right.html"/>'
    assert sources.parse_rss(rss("t", links), CFG)[0][0]["link"] == "https://www.sebi.gov.in/right.html"
    assert sources.clean_link("https://user:pass@www.sebi.gov.in/x", ["www.sebi.gov.in"]) == "https://www.sebi.gov.in/x"
    items, status = sources.read_source(CFG, http=lambda u: (200, {}, "<rss><channel></channel></rss>"))
    assert items == [] and status["status"] == "failed" and "empty list" in status["error"]
    table = ("<table><tr><th>Type of PA</th><th>Date of Announcement</th><th>Name of Corporate Debtor</th><th>Public Announcement</th></tr>"
             '<tr><td>CIRP</td><td>29-12-2026</td><td>Acme Limited</td><td><a href="/uploads/pa.pdf">x</a></td></tr></table>')
    got, _c = sources.parse_ibbi_html(table, {"id": "ibbi", "allowed_hosts": ["ibbi.gov.in"], "url": "https://ibbi.gov.in/list"})
    assert got[0]["link"] == "https://ibbi.gov.in/uploads/pa.pdf"


def test_company_names_as_regulators_write_them():
    u = company_map.Universe([{"symbol": "ACME", "company_name": "Acme Limited"}, {"symbol": "TITAN", "company_name": "Titan Company Limited"},
                              {"symbol": "ETERNAL", "company_name": "Eternal Limited"}])
    assert u.by_exact_name("M/s. Acme Limited") == "ACME" and u.by_exact_name("Titan Co. Ltd.") == "TITAN"
    assert u.find_in_text("SEBI Order Restraining Acme Limited") == u.find_in_text("SEBI Penalty Upon Acme Limited") == ["ACME"]
    assert u.find_in_text("Kirloskar Acme Limited") == []
    assert company_map.resolve(u, symbol="ZOMATO")["symbols"] == ["ETERNAL"]         # symbol_renames.json


def test_adapter_and_links():
    with pytest.raises(ValueError):
        news_adapter.from_news_facts({"kind": "newspaper_facts", "schema_version": "news-facts-1.0", "items": ["x"]})
    cfg = {"newspaper_link_mode": "nse_quote", "nse_quote_url_pattern": "https://www.nseindia.com/get-quotes/equity?symbol={symbol}"}
    assert output.newspaper_link("M&M", cfg).endswith("symbol=M%26M")


def test_the_archive_is_public(tmp_path):
    allowed = {"sebi_rss": ["sebi.gov.in"]}
    it = {"source": "sebi_rss", "title": "t", "link": "https://www.sebi.gov.in/order?email=a@b.com", "published_ist": "2026-12-29T10:00:00+05:30"}
    assert archive.clean_item(it, allowed)["link"] == "https://www.sebi.gov.in/order"
    assert archive.without_pan("https://www.sebi.gov.in/%25252561%25252562%25252563%25252564%252525651234f").endswith(archive.PAN_MARK)
    cfg = {"sources": [{"id": "sebi_rss", "enabled": True, "allowed_hosts": ["sebi.gov.in"]}]}
    pan = {**it, "link": "https://www.sebi.gov.in/recovery?p=abcde1234f"}
    day = tmp_path / "2026-12-29"
    day.mkdir()
    (day / "official_2026-12-29.json").write_text(json.dumps({"kind": archive.KIND, "schema_version": 1, "date": "2026-12-29", "items": [pan]}))
    new = archive.merge_live(tmp_path, [pan], NOW, cfg)                                 # an old PAN link is written anew
    assert "abcde1234f" not in json.dumps(new) and len(new) == 1
    (day / "official_2026-12-29.json").write_text(json.dumps(next(iter(new.values()))))
    assert archive.merge_live(tmp_path, [pan], NOW, cfg) == {}
    (tmp_path / "2026-12-28").mkdir()
    (tmp_path / "2026-12-28" / "official_2026-12-28.json").write_text("{broken")
    st = archive.load_window(tmp_path, NOW, 30, cfg)[1]
    assert st["state"] == "PARTIAL" and st["error"].startswith("1 day file(s) not readable")


def test_a_gap_of_the_board_meetings_feed_is_no_clear_record(tmp_path):
    from decision import calendar, redfeed
    hol = calendar.load_holidays(redfeed.REPO / "engine" / "config" / "nse_holidays.json")

    def info(gaps):
        for d in ("2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"):
            (tmp_path / d).mkdir(exist_ok=True)
            body = doc(d, status="PARTIAL" if gaps else "OK", coverage_gaps=gaps if d == "2026-12-29" else ["morning fetch"])
            if d != "2026-12-29":
                body["status"] = "PARTIAL"
            (tmp_path / d / f"filings_{d}.json").write_text(json.dumps(body))
        return redfeed.load_events(tmp_path, NOW, mode="source", holidays=hol, cover_days=5)[1]
    assert info([])["complete"] and not info(["Board Meetings on 2026-12-28"])["complete"] and not info(["late fetch"])["complete"]


# ---------------------------------------------------------------- round 3
FEED = dt.date(2026, 12, 29)


@pytest.mark.parametrize("text,off", [
    ("With reference to our letter dated 28-Dec-2026, notice of cancellation of the Board Meeting scheduled on Friday, 15-Jan-2027.", ["2027-01-15"]),
    ("With reference to our letter dated 28-Dec-2026, cancellation of Board Meeting for Q3 results scheduled on 15-Jan-2027.", ["2027-01-15"]),
    ("Board Meeting Date: 05-Jan-2027 | Ref letter dated 28-Dec-2026: The Board Meeting is cancelled.", ["2027-01-05"]),
    ("Board Meeting to be held on 12-Jan-2027 instead of 05-Jan-2027 to consider financial results.", ["2027-01-05"]),
    ("Board Meeting to be held on 05-Jan-2027 to consider financial results.", [])])
def test_the_date_that_is_off(text, off):
    assert fb.dates_off(text, FEED) == off


@pytest.mark.parametrize("text,day", [
    ("Intimation of Board Meeting to consider financial results for Q3 FY27 ending on Tuesday, 31-Dec-2026 to be held on 15-Jan-2027.", "2027-01-15"),
    ("Board Meeting Intimation: Date of Board Meeting is 15-Jan-2027.", "2027-01-15"),
    ("Board Meeting scheduled to be held on the 15th January, 2027.", "2027-01-15"),
    ("Meeting of the Board of Directors of the Company scheduled to be held for considering and approving Q3 unaudited financial results on 15-Jan-2027.", "2027-01-15"),
    ("Meeting scheduled on 05-Jan-2027 is rescheduled on Tuesday, the 12th January, 2027.", "2027-01-12"),
    ("Board Meeting to be held on 12-Jan-2027 instead of 05-Jan-2027 to consider financial results.", "2027-01-12")])
def test_the_date_of_the_meeting(text, day):
    assert fb.meeting_date(text, FEED)[0] == day


def test_a_cancelled_meeting_is_no_meeting_without_a_date(tmp_path):
    from decision import calendar, redfeed
    hol = calendar.load_holidays(redfeed.REPO / "engine" / "config" / "nse_holidays.json")
    (tmp_path / "2026-12-30").mkdir()
    base = {"symbol": "ACME", "company": "Acme Limited", "link": "https://nsearchives.nseindia.com/a.pdf", "feed_date": "2026-12-29T21:00:00+05:30"}
    body = doc(events_skipped=[{**base, "reason": "MEETING_CANCELLED"}, {**base, "symbol": "BETA", "company": "Beta", "reason": "MEETING_POSTPONED"}])
    (tmp_path / "2026-12-30" / "filings_2026-12-30.json").write_text(json.dumps(body))
    by, _info = redfeed.load_events(tmp_path, NOW, mode="source", holidays=hol)
    assert "ACME" not in by and by["BETA"][0]["date"] is None


def rec(slot, at, state="ok"):
    return {"target_date": "2026-12-30", "slot": slot, "fetched_at_ist": at + ":00+05:30", "published": True, "feeds": {"Announcements": {"state": state}}}


def test_a_late_fetch_after_midnight_does_not_cover_the_evening():
    day, eve, morning = dt.date(2026, 12, 30), rec("evening", "2026-12-29T21:32"), rec("morning", "2026-12-30T08:46")
    for state in ("ok", "failed"):                              # as on 17, 18, 21 and 22 Dec 2026
        assert fb.coverage(day, [eve, rec("late", "2026-12-30T00:05", state), morning])[1] == ["late fetch"]
    assert fb.coverage(day, [eve, rec("late", "2026-12-29T23:18"), morning])[1] == []


def test_no_answer_of_the_remote_is_not_an_empty_branch(monkeypatch, tmp_path):
    monkeypatch.setattr(branch_fetch, "fetch", lambda *a, **k: "error")
    with pytest.raises(fb.BranchUnreadable):
        fb.read_branch(tmp_path, "origin", ["x"])
    code, rep = fb.run("morning", now=NOW, cfg={"runner_route": {"mode": "source"}, "feeds": []}, repo=tmp_path, resolve=lambda c: {}, names={})
    assert code == 1 and rep["published"] is False and "could not be read" in rep["publish_note"]
    monkeypatch.setattr(branch_fetch, "fetch", lambda *a, **k: "missing")
    assert fb.read_branch(tmp_path, "origin", ["x"]) == {"x": None}


def test_loose_feeds():
    assert ff._scan(b'<rss><channel><item id="1"><title>T &x</title><link>l</link></item>')[0][0]["title"] == "T &x"
    assert ff._scan(b'<rss xmlns="http://e.com/ns"><channel><item><title>T</title></item></channel></rss>')[0][0]["title"] == "T"
    bad = doc(events_off=[{"symbol": "ACME", "company": "Acme", "meeting_date": "2026-13-45", "link": "https://nsearchives.nseindia.com/a.pdf",
                           "feed_date": "2026-12-29T21:00:00+05:30"}])
    assert fb.check_events(bad)
