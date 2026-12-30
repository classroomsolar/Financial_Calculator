"""Audit 1, step 8 (31 Dec 2026): P9-4 short names in headlines, P9-8 names as the papers print them, P9-12 futures ideas are no share
calls, P9-13 gold-loan lenders. Titles and names marked "real" stand in the stored files of December 2026. No network."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from decision import case_against, newsfeed, todays_list as tl
from news import feeds, stock_layer, themes
from news.resolver import GENERIC_TAIL, SectorMap, from_config, norm

ENGINE = Path(__file__).resolve().parents[1]
MAPPER = feeds.HeadlineMapper.from_files()
RES = from_config(json.loads((ENGINE / "config/news_reader.json").read_text(encoding="utf-8")))
SECTORS = themes.attach_router(SectorMap.from_file(ENGINE / "news/sector_map.json"))


def rows(path, enc="utf-8"):
    with (ENGINE / path).open(newline="", encoding=enc) as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------- P9-4: a headline knows the short names too
def test_the_lost_flag_of_bharat_petroleum_is_found():
    title = "Bharat Petroleum receives ₹3,306 crore penalty notices from Tamil Nadu tax department"      # real, CNBC-TV18, 18 Dec 2026
    sym, how = MAPPER.map(title)
    assert (sym, how) == ("BPCL", "name in headline") and feeds.redflag_type(title, sym) == "sebi_or_regulator_order"


@pytest.mark.parametrize("title", [        # real titles: two companies, one of them by its short name; before, the other one got the news
    "Deven Choksey sees buying opportunity in Polycab after correction; stays cautious on insurance and UPL",
    "Hero MotoCorp, TVS Motor skid up to 7%; why are two-wheeler stocks down?",
    "LIC raises stake in Tata Power to 7% after buying additional 2% over one year",
    "PE investors cash out ₹56,000 crore from Indian startups in 2026; Lenskart, Groww lead stake sales"])
def test_two_companies_in_a_title_are_not_one(title):
    assert MAPPER.map(title)[0] is None and "companies in headline" in MAPPER.map(title)[1]


@pytest.mark.parametrize("title,symbol", [
    ("Jio Financial confirms Jio Payments Bank cyber incident on Dec 19; corrective action completed", "JIOFIN"),           # real
    ("GAIL shares fall over 6%, most since March after JPMorgan downgrades on these four concerns", "GAIL"),                 # real
    ("Hexaware’s new CEO Vivek Jetley to get $2.4 million in first-year cash pay", "HEXT"),                                  # real
    ("Dixon Technologies shares face risks and opportunities after HKC JV exit, says IIFL", "DIXON"),                        # real
    ("Solar Industries bags ₹3,400 crore export orders for defence products over five years", "SOLARINDS"),                 # real
    ("BLS International board approves ₹975 crore fundraise; promoter to invest ₹160 crore", "BLS"),                          # real
    ("Netweb Technologies gets a tax demand", "NETWEB"), ("SEBI Penalises Titan Company Over Insider Trading", "TITAN"),
    ("Titan Shares Slip After Tax Raid", "TITAN"), ("Indian Hotels Q3 Results: Profit Falls", "INDHOTEL")])
def test_a_short_name_gives_the_company(title, symbol):
    assert MAPPER.map(title)[0] == symbol, MAPPER.map(title)


@pytest.mark.parametrize("title", [
    "3 ‘Buy’ recommendations by Nuvama with 15% to 24% upside potential",                                                    # real
    "Global investors return to Indian financial stocks, favour banks over NBFCs: Nuvama",                                   # real
    "Top-100 companies create ₹122 lakh crore wealth in 5 years: Motilal Oswal study",                                       # real
    "Buying gold or silver as 2026 nears end? Motilal Oswal explains what investors should keep in mind"])                   # real
def test_a_research_house_named_by_its_short_name_is_the_one_who_speaks(title):
    assert MAPPER.map(title)[0] is None, MAPPER.map(title)


@pytest.mark.parametrize("title,symbol", [                       # real titles: the company beside the research house keeps its news
    ("IndusInd Bank: Can Motilal Oswal's Buy call and 30% upside target help the stock recover as bank eyes 1.5% RoA by FY30?", "INDUSINDBK"),
    ("IIFL Finance shares jump 3% as Blackstone reaffirms Rs 5,000 crore investment despite tax overhang; Motilal Oswal revises target price", "IIFL"),
    ("Infosys, TITAN Group enter strategic collaboration for AI-led digital transformation", "INFY")])
def test_a_name_that_is_not_the_listed_company_takes_no_news_away(title, symbol):
    assert MAPPER.map(title)[0] == symbol, MAPPER.map(title)


@pytest.mark.parametrize("title,symbol", [
    ("SEBI fines Motilal Oswal Rs 7 lakh for stock broking lapses", "MOTILALOFS"), ("Sebi Penalises Motilal Oswal Over Client Funds", "MOTILALOFS"),
    ("Motilal Oswal gets SEBI show-cause notice", "MOTILALOFS"), ("Nuvama shares fall 6% after I-T raid", None),
    ("Income tax department raids Nuvama offices", "NUVAMA"), ("SEBI order against Nuvama in derivatives case", "NUVAMA"),
    ("Fraud alert: Motilal Oswal explains how to avoid scams", None), ("Default risk is rising in microfinance, Motilal Oswal study shows", None),
    ("SEBI bars Infosys promoters; Motilal Oswal cuts target", "INFY"), ("Nuvama faces no impact from SEBI order", None)])
def test_a_research_house_counts_when_the_order_is_on_itself(title, symbol):
    sym = MAPPER.map(title)[0]
    assert sym == symbol, MAPPER.map(title)
    assert symbol is None or feeds.redflag_type(title, sym)


def test_a_bare_nestle_may_be_the_swiss_parent():
    assert MAPPER.map("Nestle recalls infant formula in Europe after fraud probe")[0] is None      # the feeds carry world news
    assert MAPPER.map("Nestle India shares fall after tax demand")[0] == "NESTLEIND"
    assert RES.resolve("Nestle")["nse_symbol"] == "NESTLEIND"                                       # in a paper as before (OPS-13)


@pytest.mark.parametrize("title", [                              # In Title Case the capital letters say nothing
    "Oil and Natural Gas Prices Rise After Attack on Refinery", "Indian Hotels Report Record Occupancy This Winter",
    "Gabriel Attal Wins Party Vote After Fraud Row", "Power Finance Companies Face Default Risk, Says Agency",
    "Housing and Urban Development Ministry Orders Probe Into Fraud", "Union Bank Employees Strike Work Over Fraud Claims",
    "Titan Biotech Shares Fall After Raid", "Titan Biotech shares fall after raid"])
def test_ordinary_words_and_other_firms_are_no_short_name(title):
    assert MAPPER.map(title)[0] is None, MAPPER.map(title)


def test_the_headlines_use_the_short_names_of_the_papers_and_name_what_they_leave_out():
    left_out = {n for n in RES.short if tuple(n.split()) not in MAPPER.short and tuple(n.split()) not in dict(MAPPER.names)}
    assert left_out == {"nestle", "nuvama"} and len(MAPPER.short) > 120


# ---------------------------------------------------------------- P9-8: names as the papers print them
@pytest.mark.parametrize("text,symbol", [
    # real names of the stored papers of December 2026
    ("Max Healthcare", "MAXHEALTH"), ("Sona Comstar", "SONACOMS"), ("Glenmark Pharma", "GLENMARK"), ("APL Apollo", "APLAPOLLO"),
    ("Signature Global", "SIGNATURE"), ("IndianOil", "IOC"), ("Life Insurance Corporation", "LICI"), ("DR REDDY", "DRREDDY"),
    ("Kotak Mah Bank", "KOTAKBANK"), ("Whirlpool India", "WHIRLPOOL"), ("APSEZ", "ADANIPORTS"), ("Tata Motors PV", "TMPV"),
    ("Vedanta Aluminium", "VAML"), ("Vedanta Aluminium Limited", "VAML"),
    # tried by the auditor
    ("SBI Cards", "SBICARD"), ("ICICI Lombard", "ICICIGI"), ("HDFC AMC", "HDFCAMC"), ("Mazagon Dock", "MAZDOCK"),
    ("Torrent Pharma", "TORNTPHARM"), ("Motilal Oswal", "MOTILALOFS"), ("Star Health", "STARHEALTH"), ("Adani Green", "ADANIGREEN"),
    ("CG Power", "CGPOWER"), ("LTIMindtree", "LTM"), ("Divi's", "DIVISLAB"), ("Divi’s Labs", "DIVISLAB"),
    # the listed name without its last word only
    ("Dixon Technologies", "DIXON"), ("Solar Industries", "SOLARINDS"), ("Netweb Technologies", "NETWEB"), ("BLS International", "BLS"),
    ("Kaynes Technology", "KAYNES")])
def test_a_printed_name_finds_its_company(text, symbol):
    r = RES.resolve(text)
    assert r["nse_symbol"] == symbol and r["in_master"] is True, r


@pytest.mark.parametrize("text", [
    "Colgate-Palmolive", "Life Insurance", "General Insurance", "Shipping Corporation", "Aditya Birla Sun Life", "Hitachi Energy", "Adani Group", "GMR", "Waaree",
    "360 ONE Capital", "Sona", "Tata Motors", "Star", "Kotak"])
def test_a_name_that_may_be_another_firm_stays_open(text):
    assert RES.resolve(text)["nse_symbol"] is None, RES.resolve(text)


def test_every_new_alias_is_sourced_and_names_a_company_of_the_list():
    listed = {r["symbol"]: r["company_name"] for r in rows("config/universe/nifty500.csv", "utf-8-sig")}
    new = [r for r in rows("news/aliases.csv") if "P9-8" in r["note"]]
    assert len(new) >= 50 and all(r["symbol"] in listed and listed[r["symbol"]] in r["source"] for r in new)
    names = {norm(n): s for s, n in listed.items()}
    for r in new:                                                # never the beginning of another company's name
        a = norm(r["alias"])
        assert not [n for n, s in names.items() if s != r["symbol"] and (n == a or n.startswith(a + " "))], r["alias"]


def test_a_short_form_never_ends_in_a_joining_word():
    assert not [s for s in RES.short if s.split()[-1] in ("and", "of", "the")]
    assert any(s.split()[-1] in GENERIC_TAIL for s in RES.short)


@pytest.mark.parametrize("title,symbol", [                        # real titles
    ("Vedanta Aluminium approves ₹3,400 crore share buyback at ₹425 apiece", "VAML"),
    ("Max Healthcare edges up 1%; shares rally 16% in a month", "MAXHEALTH"),
    ("Capri Global Capital shares plunge 15% in 2 sessions: Gold loan jitters overshadow ₹3,500 crore QIP fundraising", "CGCL"),
    ("Tata Motors PV signs MoU with Gujarat for ₹4,000 crore Sanand manufacturing expansion", "TMPV")])
def test_the_new_names_count_in_headlines_too(title, symbol):
    assert MAPPER.map(title)[0] == symbol, MAPPER.map(title)


# ---------------------------------------------------------------- P9-12: a futures idea is no share call
def facts(call_type, summary="Fresh shorts were added on Tuesday as open interest climbed 15.2%."):
    num = {"text": "180", "parse": "SINGLE", "value": 180.0, "low": None, "high": None}
    call = {"id": "ET-p19-call-1", "source": {"paper": "ET", "date": "2026-12-23", "page": 19, "unit": "pdf_page"},
            "copy_check": {"status": "NO_PAPER_TEXT"},
            "fact": {"company_text": "ADANI POWER", "action": "SELL", "expert_name": "SYNTHETIC", "firm": None, "page": 19,
                     "call_type": call_type, "summary": summary},
            "derived": {"resolution": {"status": "EXACT_NAME", "nse_symbol": "ADANIPOWER"}, "entry": None, "target": num, "stop_loss": None}}
    items = {k: [] for k in ("market_views", "views", "company_news", "red_flags", "macro_figures")}
    return {"kind": "newspaper_facts", "schema_version": "news-facts-1.1", "date": "2026-12-23", "papers": [],
            "generated_at_ist": "2026-12-23T10:22:00+05:30", "items": {**items, "stock_calls": [call]}}


def test_a_futures_idea_never_reaches_the_scorecard():
    futures, shares = (newsfeed.calls_from([("2026-12-23", facts(t))]) for t in ("derivatives", "technical"))
    assert newsfeed.scorable_calls(futures) == ([], 0)           # left out, and not counted as a price that waits for its check
    assert [c["symbol"] for c in newsfeed.scorable_calls(shares)[0]] == ["ADANIPOWER"]


def test_a_futures_idea_is_shown_with_the_word_and_is_not_tracked():
    (row,) = newsfeed.views_for_day(facts("derivatives"), {})
    assert row["call"] == "SELL" and row["call_type"] == "derivatives" and row["tracked_from"] is None
    assert row["summary"].startswith("Futures or options idea: Fresh shorts")
    (own,) = newsfeed.views_for_day(facts("derivatives", "Futures sell idea: fresh shorts were added."), {})
    assert own["summary"] == "Futures sell idea: fresh shorts were added."                     # the word is there already
    (share,) = newsfeed.views_for_day(facts("technical"), {})
    assert "call_type" not in share and share["tracked_from"] and share["summary"].startswith("Fresh shorts")


def test_the_word_stands_on_every_page_that_shows_the_call():
    layer = stock_layer.build([facts("derivatives")], [{"symbol": "ADANIPOWER", "company_name": "Adani Power Ltd."}], asof="2026-12-23")
    sn = tl.stock_news_section(layer, status="ok", mode="morning", edition="2026-12-23")
    (c,) = sn["symbols"]["ADANIPOWER"]["expert_calls"]
    assert c["call_type"] == "derivatives" and c["summary"].startswith("Futures or options idea: ")
    view = tl._news_view(sn["symbols"]["ADANIPOWER"], None, "READ", "2026-12-23")
    assert view["items"][0]["text"].startswith("SELL call (futures or options)")
    out, skipped = [], []
    case_against._check1("ADANIPOWER", {"stock_news": sn["symbols"], "red_flags": {}, "news_overall": "READ"}, out, skipped)
    assert out[0]["code"] == "EXPERT_SELL" and "SELL call (futures or options)" in out[0]["text"]
    app = (ENGINE.parent / "website/assets/app.js").read_text(encoding="utf-8")
    assert len(re.findall(r"futuresText\(c\)", app)) >= 2        # the function and the table of the stocks experts called


# ---------------------------------------------------------------- P9-13: gold-loan lenders are no banks
@pytest.mark.parametrize("text", [
    "Gold-loan lenders", "Gold loan lenders", "Gold loan financiers", "Gold-loan NBFCs", "Gold loan NBFCs",                    # real
    "Gold loan companies", "Gold-loan stocks", "Indian gold-loan lenders under stress", "NBFC gold loan regulation"])
def test_gold_loan_lenders_are_finance_companies(text):
    r = SECTORS.map(text)
    assert r["name"] == "Non Banking Financial Company (NBFC)", r


@pytest.mark.parametrize("text,name", [
    ("Lenders", "Banks"), ("Private lenders", "Private Sector Bank"), ("PSU banks and rural lenders", "Banks"),
    ("Gold loans at banks and NBFCs", "Financial Services"), ("Gold", None)])
def test_the_other_lenders_stay_where_they_were(text, name):
    assert SECTORS.map(text)["name"] == name, SECTORS.map(text)
