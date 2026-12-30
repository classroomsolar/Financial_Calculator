"""Audit 1, Part 01, rounds 4 to 6 (30 Dec 2026): findings P1-1 to P1-17 the whole way: raw NSE feed item -> filings_build ->
check_input -> rules.filing_evidence -> level; SEBI, RBI and IBBI items through rules.official_evidence. No network."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from news import filings_build as fb
from news import filings_fetch as ff
from news import resolver
from redflags import company_map as cm
from redflags import filings as fl
from redflags import rules

ROOT = Path(__file__).resolve().parents[2]
IST = rules.IST
UNI = cm.Universe.load(ROOT / "engine/config/universe/nifty500.csv")
RESOLVE = resolver.from_config(json.loads((ROOT / "engine/config/news_reader.json").read_text(encoding="utf-8"))).resolve
NAMES = fl.universe_names()
CONF, SUSP = "CONFIRMED", "SUSPECTED"
V, Y = "Vedanta Limited", "Yes Bank Limited"


def level(ev, un, ig):
    groups = {}
    for e in ev:
        groups.setdefault(e["type"], []).append(e)
    return " ".join(sorted({rules.level_for(v)[0] for v in groups.values()})) if ev else "UNRESOLVED" if un else "NONE"


def filing(text, company=V, link="https://nsearchives.nseindia.com/corporate/x.pdf"):
    raw = {"items": [{"feed": "Announcements", "title": company, "description": f"{company} has informed the Exchange {text}", "link": link,
                      "link_kind": ff.link_kind(link), "published_ist": "2026-12-29T18:00:00+05:30", "date_kind": "published"}]}
    out, rep = fb.facts_from_raw(raw, resolve=RESOLVE)
    if not out:
        return "UNRESOLVED" if rep["unresolved"] else "NONE"
    probs, valid = fl.check_input({"date": "2026-12-30", "items": out}, "2026-12-30", names=NAMES, resolve=RESOLVE)
    assert not probs, probs
    return " ".join(sorted({level(*rules.filing_evidence(i, lambda **k: cm.resolve(UNI, **k))) for i in valid}))


def official(title, text="", source="sebi_rss", subject=None, uni=UNI):
    return level(*rules.official_evidence({"source": source, "title": title, "raw_text": text, "subject": subject, "link": "https://www.sebi.gov.in/x",
                                           "published_ist": "2026-12-30T08:00:00+05:30"}, lambda **k: cm.resolve(uni, **k)))


QD = "defaults on payment of interest/ repayment of principal amount on loans from banks / financial institutions"
RESIGN = "about Resignation of Statutory Auditors of the Company"


@pytest.mark.parametrize("text,company", [
    # P1-1 the regulator acted on somebody else
    ("that SEBI has debarred Mr. Ravi Shah from the securities market.", V), ("that SEBI has restrained Religare Finvest from the securities market.", V),
    ("that SEBI has debarred our Registrar and Transfer Agent from the securities market.", V),
    # P1-2 a fraud against the company
    ("that SEBI alleged fraud by Mr. X against the Company.", V),
    ("that CBI is investigating a fraud committed by a former employee against the Company.", V),
    # P1-3 the quarterly statement
    (f"regarding 'Quarterly disclosures of {QD} for the quarter ended December 31, 2026'", V),
    (f"about Disclosures by listed entities of {QD} for the quarter ended December 31, 2026.", V),
    # P1-6 the restriction ends, the licence is given back
    ("that RBI has removed the business restrictions imposed on the Bank.", Y), ("that RBI has relaxed the business restrictions on the Bank.", Y),
    ("that RBI has cancelled the certificate of registration of the Bank as merchant banker on voluntary surrender.", Y),
    # P1-7 over, stayed, cured
    ("that the default in payment of interest on NCDs has since been cured.", V),
    ("that NCLT admitted CIRP on 12 Jan 2026. NCLAT has stayed the order.", V),
    ("about withdrawal of CIRP under section 12A. CIRP was initiated on 5 March 2024.", V),
    ("that SEBI has debarred the Company. SAT has stayed the operation of the order.", V),
    # P1-9 an ESG rating
    ("that MSCI ESG rating of the Company downgraded to BB.", V)])
def test_no_forced_sale(text, company):
    assert CONF not in filing(text, company)


@pytest.mark.parametrize("text,company", [
    ("that SEBI has debarred the Company from the securities market.", V), ("that SEBI has debarred the Company and Mr. Ravi Shah from the securities market.", V),
    ("that the Company has been debarred from the securities market by SEBI.", V),
    ("that SEBI has debarred the Company. SAT has refused to stay the order.", V),
    ("that SEBI alleged fraud by the Company against investors.", V),
    ("that the Company has defaulted in payment of interest on NCDs.", V), ("that NCLT admitted CIRP against the Company on 12 Jan 2026.", V),
    ("that RBI has imposed business restrictions on the Bank.", Y),
    # P1-4 the auditor left
    ("regarding Resignation of M/s. S R B C & CO LLP as Statutory Auditors of the company", "CG Power and Industrial Solutions Limited"),
    ("regarding Resignation of KKC & Associates LLP, Statutory Auditors of the Company", V),
    # P1-8 RBI takes a bank over
    ("regarding Supersession of the Board of Directors & Appointment of Administrator by Reserve Bank of India and Yes Bank Limited placed under Moratorium", Y),
    # P1-9 "revised to"
    ("that CARE Ratings has revised the rating of the bank facilities to CARE D from CARE BB.", V),
    ("that ICRA has revised the long-term rating to [ICRA]D from [ICRA]BBB-.", V),
    ("that CARE Ratings has downgraded the rating to CARE D and withdrawn the rating.", V)])
def test_the_true_event_still_confirms(text, company):
    assert filing(text, company) == CONF


@pytest.mark.parametrize("text", [
    f"about {QD}: Not Applicable.", f"about {QD} and unlisted debt securities - Nil.", "that there were no instances of default.",
    "that the Company is not a wilful defaulter.", "regarding Completion of liquidation of Medistream SA, a step-down entity.",
    "about Resignation of Mr. A B Shah as Director, statutory auditors re-appointed", "about Resignation of M/s. A B & Co LLP as Cost Auditors",
    "that ICRA has upgraded the rating to [ICRA]BB+ from [ICRA]B."])
def test_harmless_texts_give_no_flag(text):
    assert filing(text) == "NONE"


def test_a_statement_with_an_amount_is_kept():
    assert filing("about defaults on payment of interest on loans from banks: Rs 50 crore; unlisted debt securities - Nil.") == CONF


def test_the_live_case_of_maharashtra_bank():
    """P1-2: CONFIRMED on the site from 22 to 30 Dec 2026 for a bank that hackers had robbed."""
    ev = []
    for paper, day, text in (("ET", "2026-12-21", "Cyber breach at the state-run bank: hackers bypassed OTP and maker-checker controls, routing Rs 92.54 crore to accounts at "
                                                  "57 banks; forensic audit ordered; bank says no material impact."),
                             ("Mint", "2026-12-22", "Alleged cyber fraud against the bank: Rs 92.54 crore siphoned from institutional accounts between 14 and 17 December by "
                                                    "manipulating OTP and maker-checker controls.")):
        ev += rules.newspaper_evidence({"type": "fraud_or_forensic", "company": "Bank of Maharashtra", "symbol": "MAHABANK", "paper": paper, "page": 1,
                                        "edition_date": day, "summary": text, "copy_check_status": "PASS"}, lambda **k: cm.resolve(UNI, **k))[0]
    lv, _hard, why = rules.level_for(ev)
    assert lv == SUSP and len(ev) == 2 and "not the one accused" in " ".join(why)


def test_official_lists():
    assert official("RBI relaxes the business restrictions on Yes Bank Limited", source="rbi_press_releases") != CONF
    yes = "In exercise of the powers conferred, the Reserve Bank has superseded the Board of Directors of Yes Bank Ltd. for a period of 30 days"
    assert official("Supersession of the Board of Directors - Appointment of Administrator - Yes Bank Ltd.", yes, "rbi_press_releases") == CONF
    for name in ("The Indian Hotels Company Limited", "Tata Power Company Limited", "Zensar Technologies Limited", "JK Cement Limited", "J K Cement Limited"):
        assert official(f"SEBI order debarring {name} from the securities market") == CONF, name


@pytest.mark.parametrize("company,link", [
    ("JK Cement Limited", "x.pdf"), ("Zensar Technologies Limited", "x.pdf"), ("Mazagon Dock Shipbuilders Limited", "x.pdf"),
    ("Kirloskar Oil Engines Limited", "x.pdf"), ("Ajanta Pharma Limited", "x.pdf"), ("CCL Products (India) Limited", "x.pdf"), ("Tata Motors Limited", "x.pdf"),
    ("Infosys Technologies And Consulting Limited", "INFY_24122026185753_Notice.pdf")])
def test_every_company_of_the_list_is_found_in_a_filing(company, link):
    assert filing(RESIGN, company, "https://nsearchives.nseindia.com/corporate/" + link) in (CONF, SUSP)


def test_a_file_name_alone_makes_no_symbol():
    at = "https://nsearchives.nseindia.com/corporate/"
    assert fb.resolve_filing(RESOLVE, "Some Other Works Limited", at + "INFY_24122026185753_x.pdf", NAMES).get("nse_symbol") != "INFY"
    assert fb.resolve_filing(RESOLVE, "Tata Sponge Works Limited", at + "TATASTEEL_24122026185753_x.pdf", NAMES).get("nse_symbol") != "TATASTEEL"


def test_a_list_without_the_word_limited():
    u = cm.Universe([{"symbol": "ACME", "company_name": "Acme Paints"}, {"symbol": "KLK", "company_name": "S H Kelkar and Company Ltd."}])
    assert u.by_exact_name("Acme Paints Limited") == "ACME"
    assert u.find_in_text("SEBI order against S H Kelkar and Company Limited") == u.find_in_text("order on S.H. Kelkar and Company Limited") == ["KLK"]
    assert u.by_symbol["KLK"] == "S H Kelkar and Company Ltd."
    assert UNI.by_symbol["ZENSARTECH"] == "Zensar Technolgies Ltd."                     # the list's own name is shown


def rec(slot, at, target):
    return {"target_date": target, "slot": slot, "fetched_at_ist": at + ":00+05:30", "published": True, "feeds": {"Announcements": {"state": "ok"}}}


def test_the_evening_of_the_last_session_and_every_day_after_it():
    def gaps(target, *f):
        return fb.coverage(dt.date.fromisoformat(target), [rec(s, t, target) for s, t in f])[1]
    mon = "2027-01-04"
    assert gaps(mon, ("late", "2027-01-02T23:15"), ("late", "2027-01-03T23:15"), ("morning", mon + "T08:36")) == ["evening fetch", "late fetch"]
    fri = (("evening", "2027-01-01T21:32"), ("late", "2027-01-01T23:15"))
    assert gaps(mon, *fri, ("late", "2027-01-03T23:15"), ("morning", mon + "T08:36")) == ["fetch of 2027-01-02"]
    assert gaps(mon, *fri, ("late", "2027-01-02T23:15"), ("late", "2027-01-03T23:15"), ("morning", mon + "T08:36")) == []
    tue = "2027-01-06"
    assert gaps(tue, ("evening", "2027-01-05T21:32"), ("late", tue + "T00:20"), ("morning", tue + "T08:36")) == ["late fetch"]


def test_nothing_private_goes_to_the_public_branch():
    raw = {"items": [{"feed": "Announcements", "title": V, "link": "https://nsearchives.nseindia.com/corporate/x.pdf", "link_kind": "filing",
                      "published_ist": "2026-12-29T18:00:00+05:30", "description": "Penalty order, Mr A PAN ABCPK1234F mobile 9876543210"}]}
    title = fb.facts_from_raw(raw, resolve=RESOLVE)[0][0]["title"]
    assert "ABCPK1234F" not in title and "9876543210" not in title


@pytest.mark.parametrize("text,day,off", [
    ("Change in date of Board Meeting from 19-Jan-2027 to 25-Jan-2027", "2027-01-25", ["2027-01-19"]),
    ("Board Meeting originally scheduled on 19-Jan-2027 will now be held on 25-Jan-2027", "2027-01-25", ["2027-01-19"]),
    ("Board Meeting has been advanced from 25-Jan-2027 to 19-Jan-2027", "2027-01-19", ["2027-01-25"]),
    ("Board Meeting is to be held on 22-Jan-2027 and not on 19-Jan-2027", "2027-01-22", ["2027-01-19"])])
def test_four_more_ways_to_move_a_meeting(text, day, off):
    d = dt.date(2027, 1, 10)
    assert fb.meeting_date(text, d)[0] == day and fb.dates_off(text, d) == off


def test_the_cap_holds_the_busiest_day_seen():
    assert ff.load_config()["max_items_per_feed"] >= 2 * 2236            # 28 Dec 2026, 23:09: 2,236 items (P1-15)
