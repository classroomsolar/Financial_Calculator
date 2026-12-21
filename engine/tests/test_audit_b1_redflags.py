"""Audit of 9 Dec 2026, batch 1 "stop wrong signals" - newspaper red flags (findings OPS-01, OPS-02).

D20: one paper is CONFIRMED (sell at the next open) only for a HARD event; a small action is SUSPECTED; a
negated report is ignored. Before the fix one paper gave CONFIRMED for a show-cause notice, a settlement, an
item whose summary the copy check had removed, "SAT sets aside ...", "NCLT clears merger", "auditor did NOT
resign"; and a block deal by a NON-promoter investor was a CONFIRMED "promoter exit" (live site, 9 Dec 2026).

Inputs: SYNTHETIC sentences on the committed Nifty 500 symbol master (engine/config/universe/nifty500.csv).
The two "recorded" summaries are the reader's own-words facts of 9 Dec 2026 (branch news-facts, ids
ET-p12-flag-1 and Mint-p18-flag-1), 40 words or fewer each.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from news import facts as nf
from redflags import company_map, rules

ENGINE = Path(__file__).resolve().parents[1]
UNI = company_map.Universe.load(ENGINE / "config" / "universe" / "nifty500.csv")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)


def resolve(**kw):
    return company_map.resolve(UNI, **kw)


def paper(typ, sym, summary, paper="ET", date="2026-12-09", big=None, reg=None, page=3):
    """A flat newspaper fact as the adapter gives it; hard_event = the READER's proposal (facts.hard_event)."""
    flag = {"type": typ, "below_investment_grade_or_default": big, "alleged_by_regulator": reg}
    return {"type": typ, "company": sym, "symbol": sym, "hard_event": nf.hard_event(flag), "paper": paper,
            "page": page, "edition_date": date, "summary": summary,
            "copy_check_status": "PASS"}       # B1-2 (G002): a text-layer page the copy check grounded


def run(facts, **kw):
    return rules.evaluate([], list(facts), resolve, now=NOW, **kw)


def levels(result):
    return [(g["symbol"], g["type"], g["level"], g["hard_event"]) for g in result["groups"]]


# ---------------------------------------------------------------- OPS-01: the seller is not the promoter
GQG_ET = ("Non-promoter investor GQG Partners sold over 56.06 crore shares for more than Rs 10,000 crore in a block "
          "deal at Rs 181; stock fell 5.5% to Rs 186.94, continuing GQG's Adani cuts.")
GQG_MINT = ("GQG Partners funds, not promoters, sold about 694 million shares (about 3.6%) for roughly $1.35 billion, "
            "mostly to domestic mutual funds; stock fell as much as 8.9% intraday.")


def test_ops01_non_promoter_block_deal_in_two_papers_is_not_a_promoter_exit():
    r = run([paper("promoter_exit_or_large_sale", "ADANIPOWER", GQG_ET, paper="ET", page=12),
             paper("promoter_exit_or_large_sale", "ADANIPOWER", GQG_MINT, paper="Mint", page=18)])
    assert r["groups"] == []                                  # was: ADANIPOWER CONFIRMED, SELL at the next open
    reasons = [i["reason"] for i in r["ignored"]]
    assert len(reasons) == 2 and all(x.startswith("negated in the summary") for x in reasons)
    assert "Non-promoter" in reasons[0] and "not promoters" in reasons[1]


@pytest.mark.parametrize("text", [
    "Non-promoter investor sold 3% in a block deal", "A non promoter shareholder sold shares worth Rs 900 crore",
    "Private equity fund Synth Capital sold its entire 4% stake", "FPIs sold shares worth Rs 2,000 crore in the stock",
    "The seller was an investor, not a promoter; it sold 2%",
])
def test_ops01_non_promoter_sellers_are_ignored(text):
    r = run([paper("promoter_exit_or_large_sale", "ADANIPOWER", text)])
    assert r["groups"] == [] and r["ignored"][0]["reason"].startswith("negated in the summary")


def test_ops01_the_keyword_no_longer_matches_inside_non_promoter():
    assert "promoter_exit_or_large_sale" not in rules.classify("Non-promoter investor GQG Partners sold shares")
    assert "promoter_exit_or_large_sale" not in rules.classify("Block deal by non-promoter funds")
    found = rules.classify("Promoter sells 6% stake via block deal")
    assert found["promoter_exit_or_large_sale"]["negated"] is False


def test_ops01_a_real_promoter_sale_still_flags_and_two_papers_stay_suspected():
    one = run([paper("promoter_exit_or_large_sale", "BHARTIARTL", "Promoter entity sold about 1% through a block deal.")])
    assert levels(one) == [("BHARTIARTL", "promoter_exit_or_large_sale", "SUSPECTED", False)]
    two = run([paper("promoter_exit_or_large_sale", "BHARTIARTL", "Promoter entity sold about 1% through a block deal."),
               paper("promoter_exit_or_large_sale", "BHARTIARTL", "A promoter group firm offloaded shares worth Rs 8,000 "
                                                                  "crore.", paper="Mint")])
    # 12-1 (22 Dec 2026): was CONFIRMED; Dec3 = two papers confirm only serious (hard-capable) event types
    assert levels(two) == [("BHARTIARTL", "promoter_exit_or_large_sale", "SUSPECTED", False)]
    # promoters AND investors selling together is still a promoter sale (the investor cue never hides the keyword)
    both = run([paper("promoter_exit_or_large_sale", "BHARTIARTL", "Promoters and a private equity investor sold 5% in "
                                                                   "a block deal.")])
    assert levels(both) == [("BHARTIARTL", "promoter_exit_or_large_sale", "SUSPECTED", False)]


# ---------------------------------------------------------------- OPS-02: one paper, not a hard event
SINGLE_PAPER_NOT_HARD = [
    ("SEBI show-cause notice", "sebi_or_regulator_order", "INFY",
     "SEBI has issued a show-cause notice to the company over delayed disclosure.", None, "SUSPECTED"),
    ("SEBI settlement", "sebi_or_regulator_order", "INFY",
     "The company settled a disclosure case with SEBI by paying Rs 10 lakh.", None, "SUSPECTED"),
    ("RBI monetary penalty, summary present", "sebi_or_regulator_order", "HDFCBANK",
     "RBI imposed a Rs 1 crore penalty on the bank for KYC lapses.", None, "SUSPECTED"),
    ("RBI penalty, summary removed by the copy check", "sebi_or_regulator_order", "HDFCBANK", None, None, "SUSPECTED"),
    ("GST demand typed as regulator order, no summary", "sebi_or_regulator_order", "ITC", None, None, "SUSPECTED"),
    ("SAT sets aside the SEBI order", "sebi_or_regulator_order", "RELIANCE",
     "SAT sets aside the SEBI order against the company, a relief for it.", None, "IGNORED"),
    ("NCLT approves a demerger scheme", "insolvency_or_nclt", "ITC",
     "NCLT approved the demerger scheme of the hotels business.", None, "IGNORED"),
    ("NCLT clears merger, own words", "insolvency_or_nclt", "ITC",
     "The tribunal cleared the company's hotels spin-off plan.", None, "IGNORED"),
    ("NCLT clears the merger", "insolvency_or_nclt", "ITC", "NCLT clears the merger of the two units.", None, "IGNORED"),
    ("auditor did NOT resign, own words", "auditor_resignation", "WIPRO",
     "The firm said its statutory auditor continues and rumours of an exit are wrong.", None, "IGNORED"),
    ("auditor has not resigned", "auditor_resignation", "WIPRO",
     "The company said its auditor did not resign and continues as auditor.", None, "IGNORED"),
    ("company denies fraud, own words", "fraud_or_forensic", "INFY",
     "The company said claims that it misreported revenue are untrue.", None, "SUSPECTED"),
    ("downgrade that stays investment grade", "debt_default_or_downgrade", "TATAPOWER",
     "ICRA lowered the rating by one notch to A+.", False, "SUSPECTED"),
    ("downgrade, reader says below investment grade, no summary", "debt_default_or_downgrade", "IDEA", None, True,
     "SUSPECTED"),
]


@pytest.mark.parametrize("name,typ,sym,summary,big,want", SINGLE_PAPER_NOT_HARD, ids=[c[0] for c in SINGLE_PAPER_NOT_HARD])
def test_ops02_one_paper_is_never_confirmed_without_a_hard_event_in_its_words(name, typ, sym, summary, big, want):
    r = run([paper(typ, sym, summary, big=big)])
    assert not any(g["level"] == rules.CONFIRMED for g in r["groups"]), levels(r)
    if want == "IGNORED":
        assert r["groups"] == [] and r["ignored"] and "negated" in r["ignored"][0]["reason"]
    else:
        assert levels(r) == [(sym, typ, "SUSPECTED", False)]


def test_ops02_reader_flag_without_a_summary_is_unverified_and_says_why():
    f = paper("sebi_or_regulator_order", "HDFCBANK", None)
    f["hard_event"] = True                                    # even an old facts file that still says hard
    g = run([f])["groups"][0]
    ev = g["evidence"][0]
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False
    assert ev["unverified"] is True and ev["hard"] is False
    assert any("no summary to check" in x for x in g["reasons"])


def test_ops02_regulator_order_is_no_longer_hard_by_its_type_alone():
    assert "sebi_or_regulator_order" not in nf.ALWAYS_HARD
    assert nf.hard_event({"type": "sebi_or_regulator_order"}) is False
    assert nf.hard_event({"type": "auditor_resignation"}) is True and nf.hard_event({"type": "insolvency_or_nclt"}) is True


def test_ops02_minor_is_computed_for_papers_like_official_items():
    g = run([paper("sebi_or_regulator_order", "INFY", "SEBI has issued a show-cause notice to the company.")])["groups"][0]
    assert g["evidence"][0]["minor"] is True and g["evidence"][0]["hard"] is False
    assert any("small regulatory step" in x for x in g["reasons"])
    # a strong cue lifts the small-action cap, exactly as for official items (MINOR / STRONG)
    g = run([paper("sebi_or_regulator_order", "INFY", "SEBI order with a penalty: promoters debarred from the "
                                                      "securities market for two years.")])["groups"][0]
    assert g["evidence"][0]["minor"] is False and g["level"] == rules.CONFIRMED and g["hard_event"] is True


GENUINE_HARD = [
    ("auditor_resignation", "WIPRO", "The statutory auditor quit citing lack of information.", None, None),
    ("auditor_resignation", "WIPRO", "Statutory auditor resigned citing unverified transactions.", None, None),
    ("insolvency_or_nclt", "IDEA", "NCLT admits insolvency petition against the company filed by an operational "
                                   "creditor.", None, None),
    ("sebi_or_regulator_order", "INFY", "SEBI bars the company's promoters from the securities market in an interim "
                                        "order.", None, None),
    ("debt_default_or_downgrade", "IDEA", "CRISIL downgrades the company's bonds to BB+ from BBB-.", True, None),
    ("debt_default_or_downgrade", "IDEA", "The company defaulted on interest due on its NCDs.", True, None),
    ("fraud_or_forensic", "INFY", "SFIO alleges fraud at the company and searches its offices.", None, True),
]


@pytest.mark.parametrize("typ,sym,summary,big,reg", GENUINE_HARD)
def test_ops02_a_genuine_hard_event_from_one_paper_is_still_confirmed(typ, sym, summary, big, reg):
    g = run([paper(typ, sym, summary, big=big, reg=reg)])["groups"]
    assert levels({"groups": g}) == [(sym, typ, "CONFIRMED", True)]
    assert g[0]["reasons"] == ["hard event reported by ET"]


def test_ops02_two_pledge_reports_confirm_only_within_7_days_dec15():
    """12-1 (22 Dec 2026): this test pinned 15 Nov + 9 Dec = CONFIRMED, the opposite of Jay's Dec15 (10 Dec 2026)."""
    r = run([paper("pledge_increase", "VEDL", "Promoters pledged more shares.", date="2026-11-15"),
             paper("pledge_increase", "VEDL", "Promoter pledge rose again this month.", paper="BS")])
    assert levels(r) == [("VEDL", "pledge_increase", "SUSPECTED", False)] and "Dec15" in r["groups"][0]["reasons"][0]
    r = run([paper("pledge_increase", "VEDL", "Promoters pledged more shares.", date="2026-12-02"),
             paper("pledge_increase", "VEDL", "Promoter pledge rose again this month.", paper="BS")])
    assert levels(r) == [("VEDL", "pledge_increase", "CONFIRMED", False)]
    assert r["groups"][0]["reasons"] == ["reported by two or more papers: BS, ET"]


def test_ops02_an_unverified_paper_item_does_not_count_towards_two_papers():
    # ET's summary shows the event; Mint's item has no summary (copy check): one verified paper only -> SUSPECTED
    r = run([paper("guidance_cut", "INFY", "The company cut its FY27 revenue guidance to 2-3%."),
             paper("guidance_cut", "INFY", None, paper="Mint")])
    g = r["groups"][0]
    assert g["level"] == rules.SUSPECTED and len(g["evidence"]) == 2
    assert any(x.startswith("one paper only (ET)") for x in g["reasons"])
    assert any(x.startswith("unverified report") for x in g["reasons"])
    # the stated type is not in the summary's words on either side -> both unverified -> SUSPECTED, not CONFIRMED
    r = run([paper("guidance_cut", "FORTIS", "Management sees margins dropping and pushed its margin goal back a year."),
             paper("guidance_cut", "FORTIS", "The margin target now comes a year later.", paper="Mint")])
    g = r["groups"][0]
    assert g["level"] == rules.SUSPECTED
    assert any("do not show the stated event type" in x for x in g["reasons"])


def test_ops02_planned_maintenance_in_two_papers_is_not_a_confirmed_plant_shutdown():
    r = run([paper("plant_shutdown_or_major_accident", "CIPLA", "Goa unit closed for a week for annual upkeep."),
             paper("plant_shutdown_or_major_accident", "CIPLA", "The firm will pause its Goa site for yearly servicing.",
                   paper="FE")])
    assert r["groups"] == [] and len(r["ignored"]) == 2
    # ... but an accident during maintenance is still a plant event
    r = run([paper("plant_shutdown_or_major_accident", "CIPLA", "Fire at the Goa plant during annual maintenance; "
                                                                "unit shut and two workers injured.")])
    assert levels(r) == [("CIPLA", "plant_shutdown_or_major_accident", "SUSPECTED", False)]


@pytest.mark.parametrize("text,typ", [
    ("SAT sets aside the SEBI order against the company", "sebi_or_regulator_order"),
    ("SAT set aside the SEBI order against the company", "sebi_or_regulator_order"),
    ("Court quashes the adjudication order against the company", "sebi_or_regulator_order"),
    ("High court quashed the SEBI penalty on the company", "sebi_or_regulator_order"),
    ("The statutory auditor has not resigned, the company said", "auditor_resignation"),
    ("The statutory auditor did not resign, the company said", "auditor_resignation"),
    ("The auditors have not resigned", "auditor_resignation"),
    ("NCLT clears the merger scheme of the company", "insolvency_or_nclt"),
    ("NCLT cleared the amalgamation with its unit", "insolvency_or_nclt"),
    ("NCLT rejects the insolvency petition against the company", "insolvency_or_nclt"),
    ("The company was found not guilty of fraud", "fraud_or_forensic"),
    ("The company has not defaulted on its bonds", "debt_default_or_downgrade"),
    ("The company did not default on its bonds", "debt_default_or_downgrade"),
])
def test_ops02_negation_cues_are_tense_robust(text, typ):
    found = rules.classify(text)
    assert typ in found and found[typ]["negated"], found


@pytest.mark.parametrize("text,typ", [
    ("Statutory auditor resigned; the joint auditor continues", "auditor_resignation"),
    ("Statutory auditor resigned and the other joint auditor continues as auditor", "auditor_resignation"),
    ("NCLT admits insolvency petition against the company", "insolvency_or_nclt"),
    ("SEBI penalty on the company: no material impact, it says", "sebi_or_regulator_order"),   # not a headline
    ("Promoter sold 4% in a block deal to investors who sold it on", "promoter_exit_or_large_sale"),
    ("Promoters sold 3% to non-promoter investors in a block deal", "promoter_exit_or_large_sale"),
    ("Promoters sold 3% after a non-promoter fund sold 2%", "promoter_exit_or_large_sale"),
    ("Fire at the Hosur plant halts production, no closure of other units", "plant_shutdown_or_major_accident"),
    ("SAT rejects the company's plea against the SEBI penalty", "sebi_or_regulator_order"),
    ("NCLT rejects the company's plea to stay the insolvency proceedings", "insolvency_or_nclt"),
])
def test_ops02_new_cues_do_not_hide_an_event_the_text_reports(text, typ):
    found = rules.classify(text)
    assert typ in found and not found[typ]["negated"], found


def test_filing_with_a_non_promoter_seller_is_ignored_like_a_paper():
    item = {"type": "promoter_exit_or_large_sale", "symbol": "ADANIPOWER", "company": "Adani Power Ltd.",
            "title": "Disclosure under Regulation 29", "summary": "Non-promoter investor sold 3% of the equity.",
            "link": "https://nsearchives.nseindia.com/synthetic/1.pdf", "published_ist": "2026-12-09T09:00:00+05:30",
            "source": "NSE-RSS"}
    ev, un, ig = rules.filing_evidence(item, resolve)
    assert ev == [] and un == [] and ig[0]["reason"].startswith("negated in the filing text")
