"""Audit of 9 Dec 2026, batch 1 "stop wrong signals" - headline red flags (finding OPS-04, part of CODE-04).

The live JMFINANCIL flag of 9 Dec 2026 came from the headline "Dixon Tech shares get a 'double downgrade' from
JM Financial ..." - a broker's rating of another company's SHARES. The audit found more wrong mappings and
un-negated events. These tests run the real mapper inputs (the committed Nifty 500 symbol master, aliases.csv and
ambiguous.csv). Headlines are SYNTHETIC test sentences from the audit, except RECORDED_JM (a published headline
title of 9 Dec 2026, branch news-feeds). Headlines stay SUSPECTED-only (D32).
"""
from __future__ import annotations

import datetime as dt

import pytest

from news import feeds
from redflags import company_map, rules

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)
UNI = company_map.Universe.load(feeds.UNIVERSE)
RECORDED_JM = "Dixon Tech shares get a 'double downgrade' from JM Financial on two major headwinds"


@pytest.fixture(scope="module")
def mapper():
    return feeds.HeadlineMapper.from_files()


def resolve(**kw):
    return company_map.resolve(UNI, **kw)


def flag(mapper, title):
    """-> (symbol, red-flag type, level) exactly as the feed step + the red-flag rules produce them."""
    sym, _how = mapper.map(title)
    typ = feeds.redflag_type(title)
    level = None
    if sym and typ:
        ev, _un, _ig = rules.headline_evidence(
            {"symbol": sym, "type": typ, "title": title, "link": "https://example.invalid/a",
             "published_ist": NOW.isoformat(), "source": "ET"}, resolve)
        level = rules.level_for(ev)[0] if ev else None
    return sym, typ, level


# the ten wrong results of the audit: (headline, symbol it was wrongly given)
WRONG = [
    (RECORDED_JM, "JMFINANCIL"),
    ("Reserve Bank of India imposes penalty on a co-operative bank", "BANKINDIA"),
    ("Fraud at Indian bank branches rises 20%: RBI data", "INDIANB"),
    ("SBI Life gets Rs 500 crore tax penalty notice", "SBIN"),
    ("L&T Tech promoter sells 2% stake in block deal", "LT"),
    ("HDFC Bank says no impact from RBI penalty on rival", "HDFCBANK"),
    ("Reliance Industries wins as SAT sets aside SEBI penalty", "RELIANCE"),
    ("ITC unlikely to default on dividend promise", "ITC"),
    ("Adani Enterprises not guilty of fraud, US court told", "ADANIENT"),
    ("Titan Company clears the air: no plant shutdown at Hosur", "TITAN"),
    ("Power grid failure hits northern states", "POWERGRID"),
]
# audit 1 (P9-4): these two name another company of the 500 by its short name; it was nobody's news before
RIGHT = {RECORDED_JM: "DIXON", "SBI Life gets Rs 500 crore tax penalty notice": "SBILIFE"}


@pytest.mark.parametrize("title,was", WRONG, ids=[w[1] for w in WRONG])
def test_ops04_wrong_headline_flags_are_gone(mapper, title, was):
    sym, typ, level = flag(mapper, title)
    if was == "SBIN":                                          # the notice is SBI Life's own
        assert (sym, typ, level) == ("SBILIFE", "sebi_or_regulator_order", rules.SUSPECTED)
        return
    assert level is None, (sym, typ, level)                    # no red flag at all
    assert not (sym and typ)


@pytest.mark.parametrize("title", [w[0] for w in WRONG[:5]] + [WRONG[-1][0]])
def test_ops04_wrong_company_is_not_mapped(mapper, title):
    assert mapper.map(title)[0] == RIGHT.get(title)


def test_ops04_power_grid_is_matched_only_when_written_as_a_name(mapper):
    assert mapper.map("Power Grid approves Rs 374-crore investment for OPGW installation")[0] == "POWERGRID"
    assert mapper.map("Power grid failure hits northern states")[0] is None
    assert mapper.map("Indian Bank Q2 profit rises 12%")[0] == "INDIANB"
    assert mapper.map("Fraud at Indian bank branches rises 20%: RBI data")[0] is None


# the cases the audit found already right: no flag before, no flag now
STILL_NO_FLAG = [
    "Infosys denies fraud allegations by whistleblower",
    "SEBI clears Adani Ports in Hindenburg probe",
    "No default by Vedanta on bond payment, says company",
    "Tata Steel's rival fined Rs 50 crore by CCI for cartelisation",
    "Wipro auditor has not resigned, company clarifies",
    "Court dismisses insolvency plea against Zee Entertainment Enterprises",
    "SAT quashes SEBI order against Reliance Industries",
    "ICRA upgrades Tata Power; outlook stable",
    "Bharti Airtel promoters raise stake via block deal",
    "Cipla shuts plant for planned maintenance",
    "Vedanta rejects reports of pledge of promoter shares",
    "IndusInd Bank: forensic audit finds no fraud, board says",
    # two more the audit listed as flagged; both are not a flag about the named company
    "NCLT rejects insolvency petition against SpiceJet lender claim on Wipro",
    "Asian Paints faces CCI probe; Sebi fines broker in scrip of Asian Paints",
]


@pytest.mark.parametrize("title", STILL_NO_FLAG)
def test_ops04_cases_that_were_right_stay_right(mapper, title):
    assert flag(mapper, title)[2] is None


def test_usfda_warning_letter_is_a_suspected_flag(mapper):
    # audit of 21 Dec 2026 (06-6): this row was in STILL_NO_FLAG only because the table had no word for the event
    assert flag(mapper, "Lupin gets USFDA warning letter for Pithampur unit")[2] == "SUSPECTED"


@pytest.mark.parametrize("title", [
    "USFDA classifies Cohance Lifesciences' Andhra Pradesh facility as Official Action Indicated",
    "Lupin's Goa unit classified OAI by USFDA"])
def test_usfda_official_action_indicated_is_flagged(title):
    """05-21: the serious FDA class; the milder ones (VAI, NAI, an EIR) are not a red flag."""
    from redflags import rules
    assert "sebi_or_regulator_order" in rules.classify(title)
    for mild in ("Voluntary Action Indicated", "No Action Indicated"):
        t = title.replace("Official Action Indicated", mild).replace("OAI", mild)
        assert "sebi_or_regulator_order" not in rules.classify(t)


# true headlines must still map and flag (recall), SUSPECTED only
TRUE_FLAGS = [
    ("CRISIL downgrades Vodafone Idea to BB", "IDEA", "debt_default_or_downgrade"),
    ("Maruti Suzuki cuts production guidance after chip shortage", "MARUTI", "guidance_cut"),
    ("Paytm gets ED show-cause notice for FEMA violations", "PAYTM", "sebi_or_regulator_order"),
    ("Hindustan Unilever fined Rs 1 lakh for late filing, pays penalty", "HINDUNILVR", "sebi_or_regulator_order"),
    ("Yes Bank fraud accused Rana Kapoor gets bail", "YESBANK", "fraud_or_forensic"),
    ("SEBI bars Reliance Industries promoters from markets", "RELIANCE", "sebi_or_regulator_order"),
    ("SEBI bars Infosys promoters from securities market", "INFY", "sebi_or_regulator_order"),
    ("Statutory auditor of Wipro resigns citing lack of information", "WIPRO", "auditor_resignation"),
    ("Why Vedanta promoters sold 2% stake in a block deal", "VEDL", "promoter_exit_or_large_sale"),
    ("Drugmaker Lupin says fire at Pithampur plant halts production", "LUPIN", "plant_shutdown_or_major_accident"),
    ("Fire at Tata Steel Jamshedpur plant halts production", "TATASTEEL", "plant_shutdown_or_major_accident"),
    ("Moody's cuts Adani Ports rating to junk", "ADANIPORTS", "debt_default_or_downgrade"),
    ("HDFC Bank CEO faces SEBI show-cause notice", "HDFCBANK", "sebi_or_regulator_order"),
    ("JM Financial barred from debt issues by SEBI in interim order", "JMFINANCIL", "sebi_or_regulator_order"),
    # the regulator's own name holds "Bank of India": it is dropped, the bank that was penalised is the subject
    ("Reserve Bank of India imposes penalty on HDFC Bank for KYC lapses", "HDFCBANK", "sebi_or_regulator_order"),
]


@pytest.mark.parametrize("title,sym,typ", TRUE_FLAGS, ids=[t[1] + ":" + t[2] for t in TRUE_FLAGS])
def test_ops04_true_headlines_still_map_and_flag_as_suspected(mapper, title, sym, typ):
    assert flag(mapper, title) == (sym, typ, rules.SUSPECTED)


@pytest.mark.parametrize("title,want", [
    ("SBI Life gets tax notice", "SBILIFE"), ("SBI shares hit record high", "SBIN"), ("SBI Q2 profit jumps", "SBIN"),
    ("SBI Cards flags stress", "SBICARD"), ("L&T wins Rs 5,000 crore order", "LT"), ("L&T Finance to raise funds", "LTF"),
    ("Vedanta Resources bondholders approve restructuring", None), ("Vedanta posts record output", "VEDL"),
    ("Tech Mahindra CEO Mohit Joshi on AI", "TECHM"), ("Infosys ADRs jump 4%", "INFY"),
    ("Infosys Ltd posts strong Q2", "INFY"), ("Export-Import Bank of India raises $1 billion", None),
    ("State-run Bank of India cuts lending rate", "BANKINDIA"), ("Paytm Payments Bank gets RBI nod", None),
    ("GQG's Adani Power stake sale drives FII selling", "ADANIPOWER"),
    ("Godrej Consumer Products Taps Unilever, Jubilant Veteran Suman Hegde as CFO", "GODREJCP"),   # Title Case
    ("Reserve Bank Of India Imposes Penalty On Co-operative Bank", None),                          # Title Case
    ("Sbi Life Insurance Gets Tax Notice", None),
])
def test_ops04_longer_name_rule(mapper, title, want):
    assert mapper.map(title)[0] == want


@pytest.mark.parametrize("title", [
    RECORDED_JM, "Motilal Oswal sees 20% upside in Dixon Technologies", "Buy Infosys, says JM Financial",
    "Top stock ideas by Motilal Oswal for the week",
])
def test_ops04_a_broker_giving_a_view_is_the_actor_not_the_subject(mapper, title):
    assert mapper.map(title)[0] not in ("JMFINANCIL", "MOTILALOFS")


def test_ops04_a_longer_name_of_another_company_makes_the_headline_unmapped(mapper):
    # "SBI Life" is not SBI; the headline then names two entities, so the other bank is not flagged either
    assert mapper.map("SBI Life gets Rs 500 crore tax penalty notice, HDFC Bank shares flat")[0] is None


def test_ops04_a_broker_that_is_the_subject_still_maps(mapper):
    assert mapper.map("JM Financial Q2 net profit rises 30%")[0] == "JMFINANCIL"
    assert mapper.map("SEBI bars JM Financial from managing debt issues")[0] == "JMFINANCIL"


@pytest.mark.parametrize("title,credit", [
    (RECORDED_JM, False), ("Kotak Institutional Equities downgrades NSE stock; maintains 'add' on BSE", False),
    ("Jefferies downgrades HDFC Bank rating to hold", False), ("Analysts downgrade Wipro after weak guidance", False),
    ("Vedanta downgraded", False),                                            # no rating word at all
    ("CRISIL downgrades Vodafone Idea to BB", True), ("ICRA downgrades Yes Bank bonds", True),
    ("Vedanta rating cut on refinancing risk", True), ("Vodafone Idea defaults on bond payment", True),
    ("Suzlon bonds cut to junk", True),
])
def test_ops04_a_brokers_stock_rating_is_not_a_credit_event(title, credit):
    assert rules.headline_credit_event(title) is credit
    typ = feeds.redflag_type(title)
    assert (typ == "debt_default_or_downgrade") is credit


def test_ops04_headline_only_cues_are_not_used_for_papers_or_official_items():
    text = "RBI penalty on the bank will have no impact on operations"
    assert rules.classify(text)["sebi_or_regulator_order"]["negated"] is False
    assert rules.classify(text, headline=True)["sebi_or_regulator_order"]["negated"] is True


def test_ops04_a_stored_old_flag_is_dropped_when_the_engine_reads_it():
    """The 9 Dec file on branch news-feeds was written by the old rules: the engine re-checks it (AD6)."""
    stored = {"source": "CNBC-TV18", "sources": ["CNBC-TV18"], "feed_id": "cnbctv18_market",
              "feed_ids": ["cnbctv18_market"], "title": RECORDED_JM, "link": "https://example.invalid/jm",
              "published_ist": "2026-12-09T08:10:00+05:30", "symbol": "JMFINANCIL",
              "redflag_type": "debt_default_or_downgrade"}
    assert feeds.redflag_items([{"items": [stored]}]) == []         # audit 1 (P9-4): the headline is Dixon's, not JM Financial's
    assert feeds.news_rows({"items": [stored]})[0]["symbol"] is None
    stored["symbol"] = "DIXON"
    items = feeds.redflag_items([{"items": [stored]}])
    assert len(items) == 1                                          # still handed to the rules ...
    r = rules.evaluate([], [], resolve, now=NOW, headline_items=items)
    assert r["groups"] == []                                        # ... which no longer raise a flag
    assert "not a credit event" in r["ignored"][0]["reason"]
    row = feeds.news_rows({"items": [stored]})[0]
    assert row["type"] is None and "redflag_level" not in row      # and the news row shows no red-flag level


def test_headlines_never_confirm_however_many(mapper):
    title = "SEBI bars Infosys promoters from securities market"
    items = [{"symbol": "INFY", "type": "sebi_or_regulator_order", "title": title, "source": s,
              "link": f"https://example.invalid/{i}", "published_ist": NOW.isoformat()}
             for i, s in enumerate(["ET", "Mint", "BusinessLine", "CNBC-TV18"])]
    g = rules.evaluate([], [], resolve, now=NOW, headline_items=items)["groups"][0]
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False and len(g["evidence"]) == 4


# ---------------------------------------------------------------- CODE-04: http:// links
def test_code04_http_links_are_stored_as_https(mapper):
    assert feeds.https_link("http://www.example.invalid/a?b=1") == "https://www.example.invalid/a?b=1"
    assert feeds.https_link("https://www.example.invalid/a") == "https://www.example.invalid/a"
    assert feeds.https_link("ftp://x") is None and feeds.https_link("") is None and feeds.https_link("https://") is None
    when = NOW - dt.timedelta(minutes=30)
    body = feeds.synthetic_rss([("SYNTHETIC: headline with an http link", "http://example.invalid/old-link", when),
                                ("SYNTHETIC: headline without a usable link", "mailto:x", when)])
    win = feeds.window(NOW.date(), NOW, {"dates": {}, "years": {2026}})
    items, counts = feeds.items_from_feed({"id": "et_markets", "publisher": "ET", "route": "direct"}, body, win,
                                          mapper, {})
    assert [i["link"] for i in items] == ["https://example.invalid/old-link"] and counts["no_link"] == 1


def test_code04_a_stored_http_link_is_upgraded_on_load_and_never_validates_as_is(tmp_path):
    cfg = {**feeds.load_config(), "pause_between_feeds_s": 0}
    doc = feeds.synthetic_doc(cfg, date=NOW.date(), now=NOW, holidays={"dates": {}, "years": {2026}})
    doc["items"][0]["link"] = "http://example.invalid/synthetic-1"
    assert any("not https" in e for e in feeds.validate_doc(doc))
    with pytest.raises(ValueError):
        feeds.write(doc, tmp_path)
    import json
    (tmp_path / f"news_feeds_{doc['date']}.json").write_text(json.dumps(doc), encoding="utf-8")
    loaded, err = feeds.load_day(tmp_path, doc["date"], allow_synthetic=True)
    assert err is None and loaded["items"][0]["link"] == "https://example.invalid/synthetic-1"
    assert all(r["link"].startswith("https://") for r in feeds.news_rows(loaded))
