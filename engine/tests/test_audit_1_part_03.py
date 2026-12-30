"""Audit 1, Part 03 (30 Dec 2026): findings P3-1 to P3-11, and P1-12 of Part 01 (the job files). No network."""
from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import pytest

from news import feeds
from redflags import company_map as cm
from redflags import rules

ROOT = Path(__file__).resolve().parents[2]
UNI = cm.Universe.load(ROOT / "engine/config/universe/nifty500.csv")
MAPPER = feeds.HeadlineMapper.from_files()
LINK = "https://example.invalid/x"


def flag(title):
    """The whole way of a headline: mapping -> type -> the engine's own second look -> (symbol, type) or None."""
    sym = MAPPER.map(title)[0]
    doc = {"items": [{"symbol": sym, "redflag_type": feeds.redflag_type(title, sym), "title": title, "link": LINK, "source": "SYNTHETIC",
                      "published_ist": "2026-12-29T10:00:00+05:30"}]}
    out = [e for it in feeds.redflag_items([doc]) for e in rules.headline_evidence(it, lambda **k: cm.resolve(UNI, **k))[0]]
    return (out[0]["symbol"], out[0]["type"]) if out else None


# ---------------------------------------------------------------- P3-1: a longer name in capitals
@pytest.mark.parametrize("title", [
    "35% Crash in Three Sessions: Cyient DLM shares extend losses after guidance cut",
    "Cyient DLM cuts FY27 revenue growth guidance to 20-25%, lowers EBITDA margin outlook",
    "Cyient DLM Shares Tank After Guidance Cut As JPMorgan Sees More Downside",
    "Tata Steel XYZ defaults on loan", "Sun Pharma Advanced Research Shares Tumble After Guidance Cut",
    "Emami Paper Mills Shares Tumble After Guidance Cut", "Indigo Paints Shares Tumble After Sharp Guidance Cut"])
def test_another_companys_name_in_capitals_is_not_this_company(title):
    assert MAPPER.map(title)[0] is None and flag(title) is None


@pytest.mark.parametrize("title,symbol", [
    ("Cyient shares extend losses after guidance cut", "CYIENT"), ("Cyient CEO quits after guidance cut", "CYIENT"),
    ("Cyient Q3 guidance cut worries investors", "CYIENT"), ("Infosys ADRs jump over 4% after AI-led technology deal", "INFY"),
    ("City Union Bank FD interest rates changed: What depositors can earn now", "CUB"),
    ("Wipro US business wins a large deal", "WIPRO"),
    ("Juniper Green Energy signs SJVN PPA for 300 MW project", "SJVN"), ("SBI UPI, YONO services hit by technical glitch", "SBIN"),
    ("Hyundai Motor India CFO Wangdo Hur resigns", "HYUNDAI"), ("Adani Enterprises NCD issue subscribed 3 times on Day 1", "ADANIENT"),
    ("CYIENT CUTS GUIDANCE AGAIN, SHARES FALL", "CYIENT")])
def test_a_known_abbreviation_still_leaves_the_name_as_it_is(title, symbol):
    assert MAPPER.map(title)[0] == symbol, MAPPER.map(title)


def test_a_flag_stored_by_the_older_rules_is_read_again():
    doc = {"items": [{"symbol": "CYIENT", "redflag_type": "guidance_cut", "title": "Cyient DLM shares fall after guidance cut", "link": LINK,
                      "source": "SYNTHETIC", "feed_id": "syn", "published_ist": "2026-12-29T10:00:00+05:30"}]}
    assert feeds.redflag_items([doc]) == [] and feeds.news_rows(doc)[0]["symbol"] is None and feeds.news_rows(doc)[0]["type"] is None


# ---------------------------------------------------------------- P3-5: the company only speaks
@pytest.mark.parametrize("title", [
    "Banks may tighten transaction security with OTPs as cyber fraud risks rise in 2027: IndusInd Bank",
    "Banks see more loan fraud this year: IndusInd Bank CEO Rajiv Anand", "IndusInd Bank says lenders face rising digital frauds",
    "Indian banks reported fewer frauds in FY27, says Yes Bank", "NBFCs may see more defaults in microfinance: Yes Bank"])
def test_the_company_that_only_speaks_of_all_banks_has_no_flag(title):
    assert flag(title) is None


@pytest.mark.parametrize("title,want", [
    ("Received SEBI show-cause notice, will reply in time: Yes Bank", ("YESBANK", "sebi_or_regulator_order")),
    ("Fraud of Rs 50 crore found at Pune branch: IndusInd Bank", ("INDUSINDBK", "fraud_or_forensic")),
    ("Banks tighten checks after fraud in our microfinance book: IndusInd Bank", ("INDUSINDBK", "fraud_or_forensic")),
    ("IndusInd Bank says auditors found fraud in microfinance book", ("INDUSINDBK", "fraud_or_forensic")),
    ("Lenders in shock: IndusInd Bank fraud widens", ("INDUSINDBK", "fraud_or_forensic"))])
def test_a_company_that_speaks_of_itself_keeps_its_flag(title, want):
    assert flag(title) == want
