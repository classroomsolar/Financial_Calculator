"""Step 2D rules (D20): every event type, negation, levels, hard events, unresolved, stale, duplicates.
SYNTHETIC inputs unless a test says it uses a recorded reply (fixtures/redflags, 7 Dec 2026)."""
import datetime as dt
import json
from pathlib import Path

import pytest

from redflags import company_map, news_adapter, rules, sources
from scoring import ADVERSE_EVENT_TYPES

ENGINE = Path(__file__).resolve().parents[1]
FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
SRC = {s["id"]: s for s in CFG["sources"]}
IST = sources.IST
NOW = dt.datetime(2026, 12, 8, 7, 30, tzinfo=IST)
UNI = company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")


def resolve(**kw):
    return company_map.resolve(UNI, **kw)


def official(title, *, raw="", link="https://www.sebi.gov.in/enforcement/orders/dec-2026/synthetic_1.html",
             published="2026-12-07T10:00:00+05:30", source="sebi_rss", subject=None, category="enforcement/orders"):
    return {"source": source, "source_name": "SEBI RSS (SYNTHETIC)", "source_kind": "official", "title": title,
            "link": link, "published_ist": published, "date_only": False, "raw_text": raw, "category": category,
            "subject": subject}


_NO_COPY_CHECK = object()


def paper(typ, summary, *, paper="FE", page=5, edition="2026-12-08", symbol="SYN_ALPHA", company=None, hard=False,
          copy_check="PASS"):
    """A flat newspaper fact (contract C4). copy_check = the reader's copy_check.status (B1-2, G002): PASS by
    default (a text-layer page the copy check could ground); _NO_COPY_CHECK leaves the field out."""
    f = {"type": typ, "company": company or "Synthalpha Steel Limited", "symbol": symbol, "hard_event": hard,
         "paper": paper, "page": page, "edition_date": edition, "summary": summary}
    if copy_check is not _NO_COPY_CHECK:
        f["copy_check_status"] = copy_check
    return f


def run(official_items=(), facts=()):
    return rules.evaluate(list(official_items), list(facts), resolve, now=NOW, lookback_days=30, future_hours=2)


def only(result):
    assert len(result["groups"]) == 1, result
    return result["groups"][0]


# one SYNTHETIC sentence per adverse event type: (type, sentence, is a hard event on its own text)
EVENT_CASES = [
    ("fraud_or_forensic", "Lenders order forensic audit at Synthalpha Steel after fund diversion found", False),
    ("sebi_or_regulator_order", "Synthalpha Steel gets show-cause notice from the stock exchange", False),
    ("auditor_resignation", "Statutory auditor of Synthalpha Steel resigns citing lack of information", True),
    ("qualified_audit_opinion", "Auditor gives qualified opinion on Synthalpha Steel accounts", False),
    ("debt_default_or_downgrade", "Agency downgrades Synthalpha Steel to CRISIL A from AA", False),
    ("pledge_increase", "Promoters of Synthalpha Steel create fresh pledge on 8% stake", False),
    ("promoter_exit_or_large_sale", "Promoter sells 6% stake in Synthalpha Steel via block deal", False),
    ("insolvency_or_nclt", "Operational creditor files insolvency plea against Synthalpha Steel at NCLT", True),
    ("plant_shutdown_or_major_accident", "Fire at Synthalpha Steel plant halts production", False),
    ("guidance_cut", "Synthalpha Steel cuts FY27 volume guidance", False),
]


def test_every_adverse_type_has_a_case_and_a_label():
    assert {c[0] for c in EVENT_CASES} == set(ADVERSE_EVENT_TYPES)
    assert set(rules.LABELS) == set(ADVERSE_EVENT_TYPES)


@pytest.mark.parametrize("typ,sentence,hard", EVENT_CASES)
def test_keyword_rule_finds_each_event_type(typ, sentence, hard):
    found = rules.classify(sentence)
    assert typ in found and not found[typ]["negated"]


@pytest.mark.parametrize("typ,sentence,hard", EVENT_CASES)
def test_one_paper_level_per_event_type(typ, sentence, hard):
    g = only(run(facts=[paper(typ, sentence)]))
    assert g["type"] == typ and g["hard_event"] is hard
    assert g["level"] == (rules.CONFIRMED if hard else rules.SUSPECTED)


@pytest.mark.parametrize("sentence,typ", [
    ("Synthalpha Steel says there is no default on any loan", "debt_default_or_downgrade"),
    ("Synthalpha Steel denies fraud allegations in media report", "fraud_or_forensic"),
    ("Company clarifies statutory auditor has not resigned", "auditor_resignation"),
    ("Synthalpha Steel rejects reports of promoter stake sale", "promoter_exit_or_large_sale"),
    ("Insolvency petition against Synthalpha Steel withdrawn", "insolvency_or_nclt"),
    ("SEBI interim order against Synthalpha Steel stayed by SAT", "sebi_or_regulator_order"),
    ("CRISIL ratings reaffirmed for Synthalpha Steel; no downgrade", "debt_default_or_downgrade"),
    ("ICRA upgrade for Synthalpha Steel after an earlier downgrade", "debt_default_or_downgrade"),
    ("Synthalpha Steel resumes operations at plant after shutdown", "plant_shutdown_or_major_accident"),
    ("Synthalpha Steel maintains guidance despite cut in prices", "guidance_cut"),
    ("NCLT approves merger scheme of Synthalpha Steel", "insolvency_or_nclt"),
    ("Promoters release of pledge on 5% of Synthalpha Steel shares", "pledge_increase"),
])
def test_negations_cancel_the_event(sentence, typ):
    found = rules.classify(sentence)
    assert typ in found and found[typ]["negated"], found
    r = run(facts=[paper(typ, sentence)])
    assert r["groups"] == [] and "negated" in r["ignored"][0]["reason"]


def test_negation_is_scoped_to_its_clause():
    found = rules.classify("Synthalpha Steel denies fraud report; statutory auditor resigns")
    assert found["fraud_or_forensic"]["negated"] and not found["auditor_resignation"]["negated"]


def test_two_different_papers_on_a_promoter_sale_stay_suspected():
    # 12-1 (22 Dec 2026): this test pinned CONFIRMED; Jay's Dec3 (10 Dec 2026) = only serious event types
    s = "Promoter sells 6% stake in Synthalpha Steel via block deal"
    g = only(run(facts=[paper("promoter_exit_or_large_sale", s, paper="FE"),
                        paper("promoter_exit_or_large_sale", s, paper="ET", page=3)]))
    assert g["level"] == rules.SUSPECTED and "ET, FE" in g["reasons"][0] and "Dec3" in g["reasons"][0]


@pytest.mark.parametrize("typ,sentence", [
    ("guidance_cut", "Synthalpha Steel cuts FY27 volume guidance"),
    ("plant_shutdown_or_major_accident", "Fire at Synthalpha Steel plant halts production"),
    ("qualified_audit_opinion", "Auditor gives qualified opinion on Synthalpha Steel accounts"),
    ("promoter_exit_or_large_sale", "Promoter sells 6% stake in Synthalpha Steel via block deal")])
def test_dec3_two_papers_do_not_confirm_a_type_that_is_not_serious(typ, sentence):
    g = only(run(facts=[paper(typ, sentence, paper="FE"), paper(typ, sentence, paper="ET", page=3)]))
    assert g["level"] == rules.SUSPECTED
    assert any("two papers (ET, FE)" in x and "not a serious event type" in x for x in g["reasons"])


@pytest.mark.parametrize("sentence", ["RBI imposed a penalty of Rs 5 lakh on Synthalpha Steel",
                                      "SEBI has issued a show-cause notice to Synthalpha Steel"])
def test_dec13_two_papers_on_a_small_action_stay_suspected(sentence):
    t = "sebi_or_regulator_order"
    g = only(run(facts=[paper(t, sentence, paper="FE"), paper(t, sentence, paper="ET", page=3)]))
    assert g["level"] == rules.SUSPECTED and any("small regulatory step" in x for x in g["reasons"])
    # one serious report and one small one are not two serious reports
    g = only(run(facts=[paper("fraud_or_forensic", "Lenders order forensic audit at Synthalpha Steel", paper="FE"),
                        paper("fraud_or_forensic", "Synthalpha Steel settled the forensic audit case, paid a penalty", paper="ET")]))
    assert g["level"] == rules.SUSPECTED


@pytest.mark.parametrize("first,second,want", [("2026-11-14", "2026-12-08", "SUSPECTED"), ("2026-11-30", "2026-12-08", "SUSPECTED"),
                                               ("2026-12-01", "2026-12-08", "CONFIRMED"), ("2026-12-02", "2026-12-08", "CONFIRMED")])
def test_dec15_two_pledge_reports_confirm_only_within_7_days(first, second, want):
    s = "Promoters of Synthalpha Steel create fresh pledge on 8% stake"
    g = only(run(facts=[paper("pledge_increase", s, paper="FE", edition=first),
                        paper("pledge_increase", s, paper="ET", edition=second)]))
    assert g["level"] == want
    # the same paper twice within the 7 days is still one paper, and an old report of the other one does not help
    g = only(run(facts=[paper("pledge_increase", s, paper="FE", edition="2026-12-07"),
                        paper("pledge_increase", s, paper="FE", edition="2026-12-08"),
                        paper("pledge_increase", s, paper="ET", edition="2026-11-14")]))
    assert g["level"] == rules.SUSPECTED


def test_a_magazine_counts_by_its_name_not_by_the_days_code():
    """12-2: MAG codes are given in upload order each day, so one weekly can be MAG1 and MAG2, and two can be MAG1."""
    def mag(code, name, edition):
        return {**paper("pledge_increase", "Promoters of Synthalpha Steel create fresh pledge on 8% stake", paper=code,
                        edition=edition), "source_name": name}
    g = only(run(facts=[mag("MAG1", "Weekly A", "2026-12-05"), mag("MAG2", "weekly a", "2026-12-07")]))
    assert g["level"] == rules.SUSPECTED and any("one paper only" in x for x in g["reasons"])
    g = only(run(facts=[mag("MAG1", "Weekly A", "2026-12-05"), mag("MAG1", "Weekly B", "2026-12-07")]))
    assert g["level"] == rules.CONFIRMED
    assert g["reasons"] == ["reported by two or more papers: MAG1 (Weekly A), MAG1 (Weekly B)"]


def test_dec3_two_papers_still_confirm_a_serious_type():
    # a lender's forensic audit is not a hard event by itself: two papers are what confirms it
    s = "Lenders order forensic audit at Synthalpha Steel after fund diversion found"
    g = only(run(facts=[paper("fraud_or_forensic", s, paper="FE"), paper("fraud_or_forensic", s, paper="ET", page=3)]))
    assert g["level"] == rules.CONFIRMED and g["reasons"] == ["reported by two or more papers: ET, FE"]


def test_same_paper_twice_is_still_one_paper():
    s = "Promoter sells 6% stake in Synthalpha Steel via block deal"
    g = only(run(facts=[paper("promoter_exit_or_large_sale", s, page=1), paper("promoter_exit_or_large_sale", s, page=9)]))
    assert g["level"] == rules.SUSPECTED and len(g["evidence"]) == 2


def test_two_papers_with_different_event_types_do_not_confirm_each_other():
    r = run(facts=[paper("guidance_cut", "Synthalpha Steel cuts guidance", paper="FE"),
                   paper("pledge_increase", "Promoters pledge more Synthalpha Steel shares", paper="BS")])
    assert [g["level"] for g in r["groups"]] == [rules.SUSPECTED, rules.SUSPECTED]


def test_official_item_confirms():
    g = only(run(official_items=[official("Interim Order against Synthalpha Steel Limited")]))
    assert g["symbol"] == "SYN_ALPHA" and g["type"] == "sebi_or_regulator_order"
    assert g["level"] == rules.CONFIRMED and g["hard_event"] is False   # title alone does not say SEBI
    g = only(run(official_items=[official("SEBI interim order against Synthalpha Steel Limited")]))
    assert g["hard_event"] is True
    g = only(run(official_items=[official("SEBI interim order in the matter of Synthalpha Steel Limited")]))
    assert g["level"] == rules.SUSPECTED                             # the case, not whom the order is on (last audit 1, LA01-16)


def test_hard_downgrade_below_investment_grade_single_paper_confirms():
    g = only(run(facts=[paper("debt_default_or_downgrade", "Rating agency downgrades Synthalpha Steel to CRISIL BB+")]))
    assert g["hard_event"] and g["level"] == rules.CONFIRMED
    g = only(run(facts=[paper("debt_default_or_downgrade", "Synthalpha Steel delays interest payment, defaults on NCDs")]))
    assert g["hard_event"] and g["level"] == rules.CONFIRMED


def test_regulator_alleged_fraud_is_hard_but_lender_audit_is_not():
    g = only(run(facts=[paper("fraud_or_forensic", "SFIO alleges fraud at Synthalpha Steel")]))
    assert g["hard_event"] and g["level"] == rules.CONFIRMED
    g = only(run(facts=[paper("fraud_or_forensic", "Lenders order forensic audit at Synthalpha Steel")]))
    assert not g["hard_event"] and g["level"] == rules.SUSPECTED


def test_reader_hard_flag_alone_never_makes_a_hard_event():
    # audit 9 Dec 2026 (OPS-02): with no summary to check, the reader's flag is only a proposal -> unverified,
    # SUSPECTED (was CONFIRMED: one paper's regulator item with a removed summary forced a sale)
    f = paper("sebi_or_regulator_order", "", hard=True)
    g = only(run(facts=[f]))
    assert not g["hard_event"] and g["level"] == rules.SUSPECTED
    assert any("no summary to check" in x for x in g["reasons"])
    g = only(run(facts=[paper("guidance_cut", "", hard=True)]))     # guidance cut can never be hard
    assert not g["hard_event"] and g["level"] == rules.SUSPECTED
    g = only(run(facts=[paper("debt_default_or_downgrade", "Rating cut to CRISIL A", hard=True)]))
    assert not g["hard_event"]                                       # the text says investment grade: code decides


def test_minor_and_person_level_official_items_are_capped_at_suspected():
    g = only(run(official_items=[official("Settlement Order in the matter of Synthalpha Steel Limited")]))
    assert g["level"] == rules.SUSPECTED and "minor" in g["reasons"][0]
    g = only(run(official_items=[official("RBI imposes monetary penalty on Synthbeta Bank Limited",
                                          link="https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=1",
                                          source="rbi_press_releases", category="pressreleasedisplay")]))
    assert g["symbol"] == "SYN_BETA" and g["level"] == rules.SUSPECTED
    g = only(run(official_items=[official("Order in respect of Mr. X in the matter of Synthalpha Steel Limited")]))
    assert g["level"] == rules.SUSPECTED and "person" in g["reasons"][0]
    g = only(run(official_items=[official("Ad-interim order debarring Synthalpha Steel Limited; penalty also levied")]))
    assert g["level"] == rules.CONFIRMED                             # a strong cue overrides the minor cue


def test_manipulation_in_the_scrip_of_a_company_is_not_its_red_flag():
    r = run(official_items=[official("Interim order against Mr. X in the matter of manipulation in the scrip of "
                                     "Synthalpha Steel Limited")])
    assert r["groups"] == [] and "other people" in r["ignored"][0]["reason"]


def test_unresolved_company_stays_unresolved():
    r = run(official_items=[official("Interim Order in the matter of Unknown Widgets Limited")],
            facts=[paper("guidance_cut", "Unknown Widgets cuts guidance", symbol="UNKNOWN", company="Unknown Widgets")])
    assert r["groups"] == [] and len(r["unresolved"]) == 2 and r["counts"]["unresolved"] == 2


def test_no_universe_means_nothing_resolves():
    r = rules.evaluate([official("Interim Order in the matter of Synthalpha Steel Limited")], [],
                       lambda **kw: company_map.resolve(None, **kw), now=NOW)
    assert r["groups"] == [] and r["unresolved"][0]["reason"] == "universe file not available"


def test_stale_and_future_items_are_set_aside():
    r = run(official_items=[official("Interim Order in the matter of Synthalpha Steel Limited",
                                     published="2026-10-01T10:00:00+05:30"),
                            official("Interim Order in the matter of Synthgamma Power Limited",
                                     link="https://www.sebi.gov.in/x2.html", published="2026-12-09T10:00:00+05:30")],
            facts=[paper("guidance_cut", "Synthalpha Steel cuts guidance", edition="2026-10-20")])
    assert r["groups"] == []
    reasons = sorted(i["reason"].split(":")[0] for i in r["ignored"])
    assert reasons == ["future-dated", "stale", "stale"]


def test_duplicates_across_and_within_sources():
    item = official("SEBI interim order in the matter of Synthalpha Steel Limited")
    r = run(official_items=[item, dict(item)],                       # same item read twice
            facts=[paper("sebi_or_regulator_order", "SEBI bars Synthalpha Steel promoters from market", paper="BS"),
                   paper("sebi_or_regulator_order", "SEBI bars Synthalpha Steel promoters from market", paper="BS")])
    g = only(r)
    assert r["counts"]["duplicates_merged"] == 2
    assert sorted(e["source_kind"] for e in g["evidence"]) == ["newspaper", "official"]
    assert g["level"] == rules.CONFIRMED


def test_invalid_newspaper_fact_is_ignored_with_reason():
    bad = {"type": "guidance_cut", "company": "Synthalpha Steel", "paper": "Times", "page": 0, "edition_date": "8 Dec"}
    r = run(facts=[bad])
    assert r["groups"] == [] and "invalid newspaper fact" in r["ignored"][0]["reason"]
    assert rules.validate_newspaper_fact(rules.NEWSPAPER_FACT_EXAMPLE) == []


def test_type_other_is_typed_from_the_summary_or_ignored():
    g = only(run(facts=[paper("other", "Statutory auditor of Synthalpha Steel resigns")]))
    assert g["type"] == "auditor_resignation"
    r = run(facts=[paper("other", "Synthalpha Steel opens a new office")])
    assert r["groups"] == [] and "not an adverse event" in r["ignored"][0]["reason"]


# ---------- recorded official replies through the rules ----------
def _parsed(name, sid):
    return sources.parse((FIX / name).read_text(encoding="utf-8"), SRC[sid])[0]


def test_recorded_sebi_feed_through_rules():
    items = _parsed("sebi_rss_2026-12-07.xml", "sebi_rss")
    r = run(official_items=items)
    by = {g["symbol"]: g for g in r["groups"]}
    # Brightcom: order against a person in the company's matter -> SUSPECTED
    assert by["SYN_BRIGHT"]["level"] == rules.SUSPECTED and by["SYN_BRIGHT"]["type"] == "sebi_or_regulator_order"
    # V-Marc: settlement order -> minor -> SUSPECTED
    assert by["SYN_VMARC"]["level"] == rules.SUSPECTED
    # Four Season Farms: conviction in a SEBI prosecution -> CONFIRMED, hard (SEBI action)
    assert by["SYN_FOURS"]["level"] == rules.CONFIRMED and by["SYN_FOURS"]["hard_event"]
    # exemption orders are not red flags (negated); circular, RTI appeal and recovery item are skipped
    assert "SYN_CENTUM" not in by and "SYN_KIRLFER" not in by and "SYN_INDLTD" not in by
    reasons = " | ".join(i["reason"] for i in r["ignored"]).lower()
    assert "exemption order" in reasons and "circular" in reasons and "rti appeal" in reasons and "recovery" in reasons


def test_recorded_ibbi_table_through_rules():
    r = run(official_items=_parsed("ibbi_public_announcements_2026-12-07.html", "ibbi_public_announcements"))
    g = only(r)
    assert g["symbol"] == "SYN_INTAMU" and g["type"] == "insolvency_or_nclt"
    assert g["level"] == rules.CONFIRMED and g["hard_event"]
    assert any("voluntary liquidation" in i["reason"].lower() for i in r["ignored"])   # Green Squares: solvent wind-up
    assert r["unresolved"][0]["reason"] == "subject not in universe"           # private company, not listed


def test_recorded_rbi_releases_through_rules():
    r = run(official_items=_parsed("rbi_press_releases_2026-12-07.html", "rbi_press_releases"))
    assert r["groups"] == []
    assert len(r["unresolved"]) == 1 and "sebi_or_regulator_order" in r["unresolved"][0]["types"]   # co-op bank
    assert any("market operation" in i["reason"] for i in r["ignored"])


# ---------- fixes after the Claude Code review (8 Dec 2026) ----------
# BLOCKER 1: a general negation cue must not cancel an unrelated event in the same sentence.
def test_denial_of_one_event_does_not_cancel_auditor_resignation():
    s = "XYZ Ltd denies report of fraud, but its statutory auditor resigned citing irregularities"
    found = rules.classify(s)
    assert found["fraud_or_forensic"]["negated"]
    assert not found["auditor_resignation"]["negated"]
    g = only(run(facts=[paper("auditor_resignation", s)]))              # one paper, hard event -> CONFIRMED
    assert g["type"] == "auditor_resignation" and g["hard_event"] and g["level"] == rules.CONFIRMED
    r = run(official_items=[official("Synthalpha Steel Limited denies report of fraud, but its statutory auditor "
                                     "resigned citing irregularities")])
    g = only(r)
    assert g["type"] == "auditor_resignation" and g["level"] == rules.CONFIRMED


def test_downgrade_to_default_is_kept_when_the_rating_is_also_withdrawn():
    s = "CRISIL downgrades XYZ Ltd to D and withdraws the rating"
    found = rules.classify(s)
    assert not found["debt_default_or_downgrade"]["negated"], found
    g = only(run(facts=[paper("debt_default_or_downgrade", s)]))
    assert g["hard_event"] and g["level"] == rules.CONFIRMED            # D = default -> hard event
    # a plain withdrawal (no default grade) still negates nearby
    assert rules.classify("Insolvency petition against Synthalpha Steel withdrawn")["insolvency_or_nclt"]["negated"]


def test_sat_stay_of_part_of_an_order_does_not_cancel_the_upheld_fraud_finding():
    s = "SAT stays part of SEBI order but upholds fraud finding against XYZ"
    found = rules.classify(s)
    assert not found["fraud_or_forensic"]["negated"], found
    g = only(run(facts=[paper("fraud_or_forensic", s)]))
    assert g["type"] == "fraud_or_forensic" and g["hard_event"]       # SEBI-alleged fraud is hard


@pytest.mark.parametrize("sentence", [
    "XYZ Ltd denies report of fraud, but its statutory auditor resigned",
    "XYZ Ltd denies report of fraud while its statutory auditor resigned",
    "XYZ Ltd denies report of fraud; however, its statutory auditor resigned",
    "XYZ Ltd denies report of fraud although its statutory auditor resigned",
    "XYZ Ltd denies report of fraud whereas its statutory auditor resigned",
    "XYZ Ltd denies report of fraud yet its statutory auditor resigned",
])
def test_contrast_words_split_clauses(sentence):
    found = rules.classify(sentence)
    assert found["fraud_or_forensic"]["negated"] and not found["auditor_resignation"]["negated"]


def test_cue_naming_another_event_does_not_negate_this_one():
    found = rules.classify("Synthalpha Steel defaulted on bonds, says no fraud involved")
    assert not found["debt_default_or_downgrade"]["negated"] and found["fraud_or_forensic"]["negated"]


def test_general_cue_far_from_the_keyword_does_not_negate():
    found = rules.classify("Statutory auditor of Synthalpha Steel resigned last week and the company has now "
                           "withdrawn its proposed bond issue")
    assert not found["auditor_resignation"]["negated"]


def test_yet_to_is_not_a_clause_break():
    assert rules.clauses("XYZ is yet to pay interest") == ["XYZ is yet to pay interest"]


# SHOULD-FIX 2: an exchange asking for clarification on a report keeps the item, as SUSPECTED only.
def test_clarification_on_a_reported_default_is_suspected_not_ignored():
    s = "NSE seeks clarification from XYZ on report of default on NCDs"
    found = rules.classify(s)
    assert not found["debt_default_or_downgrade"]["negated"] and found["debt_default_or_downgrade"]["unverified"]
    g = only(run(facts=[paper("debt_default_or_downgrade", s, hard=True)]))
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False
    assert any("unverified" in x for x in g["reasons"])
    # an official item (exchange feed) with the same text is not CONFIRMED by itself either
    g = only(run(official_items=[official("NSE seeks clarification from Synthalpha Steel Limited on report of "
                                          "default on NCDs", source="nse_rss_announcements",
                                          link="https://www.nseindia.com/synthetic/1")]))
    assert g["level"] == rules.SUSPECTED
    # two papers carrying the same unverified report still do not confirm it
    g = only(run(facts=[paper("debt_default_or_downgrade", s, paper="FE"),
                        paper("debt_default_or_downgrade", s, paper="ET", page=2)]))
    assert g["level"] == rules.SUSPECTED


# SHOULD-FIX 3: D20 (amended 8 Dec 2026) - small official actions are SUSPECTED; strong cue lifts them.
def test_d20_amended_small_official_actions_are_suspected_unless_strong():
    g = only(run(official_items=[official("Settlement Order in the matter of Synthalpha Steel Limited")]))
    assert g["level"] == rules.SUSPECTED
    g = only(run(official_items=[official("Show-cause notice to Synthalpha Steel Limited")]))
    assert g["level"] == rules.SUSPECTED
    g = only(run(official_items=[official("Adjudication order debarring Synthalpha Steel Limited")]))
    assert g["level"] == rules.CONFIRMED


# NIT 6: agency names need word boundaries.
def test_rating_regex_needs_agency_word_boundaries():
    assert not rules.is_hard("debt_default_or_downgrade", "Synthalpha Steel downgraded; shares fell behind C. peers")
    assert rules.is_hard("debt_default_or_downgrade", "Rating cut to CRISIL D for Synthalpha Steel")
    assert rules.is_hard("debt_default_or_downgrade", "[ICRA]C rating for Synthalpha Steel bonds")
    assert rules.is_hard("debt_default_or_downgrade", "Synthalpha Steel downgraded to IND BB+")
    assert not rules.is_hard("debt_default_or_downgrade", "Synthalpha Steel downgraded to CRISIL BBB")


# Lead follow-up (8 Dec 2026): "unit" is not a relation cue; a plant event at a listed company's unit still counts.
def test_fire_at_a_listed_companys_unit_resolves_and_flags():
    g = only(run(official_items=[official("Fire at NTPC Ltd. unit in Synthpur halts production")]))
    assert g["symbol"] == "SYN_NTPC" and g["type"] == "plant_shutdown_or_major_accident"
    g = only(run(official_items=[official("NTPC Ltd's Synthpur unit shut after gas leak")]))
    assert g["symbol"] == "SYN_NTPC" and g["type"] == "plant_shutdown_or_major_accident"
    r = run(official_items=[official("NTPC Ltd. unit Synthunit Power Private Limited enters insolvency")])
    assert r["groups"] == [] and r["unresolved"][0]["reason"].startswith("OTHER_COMPANY_NAMED")


# ---------- B1-2 (G002 phase 1, D79): scanned pages / no copy check -> unverified, SUSPECTED only ----------
HARD_AUDITOR = "Statutory auditor of Synthalpha Steel resigns citing lack of information"   # a hard event (EVENT_CASES)
SCANNED_WHY = "read from a scanned page image; grounding not possible"


def test_scanned_page_hard_event_stays_suspected():
    # main: CONFIRMED, 'hard event reported by FE' - a page image nobody could ground forced a sale
    g = only(run(facts=[paper("auditor_resignation", HARD_AUDITOR, hard=True, copy_check="UNVERIFIABLE_SCANNED")]))
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False
    assert not any("hard event reported by" in x for x in g["reasons"])
    assert any(SCANNED_WHY in x and "blocks buys, no forced sale" in x for x in g["reasons"])
    ev = g["evidence"][0]
    assert ev["unverified"] is True and ev["hard"] is False and ev["unverified_why"] == SCANNED_WHY


def test_scanned_plus_text_paper_is_one_paper():
    s = "Promoter sells 6% stake in Synthalpha Steel via block deal"       # not hard: only "two papers" can confirm
    g = only(run(facts=[paper("promoter_exit_or_large_sale", s, paper="FE", copy_check="UNVERIFIABLE_SCANNED"),
                        paper("promoter_exit_or_large_sale", s, paper="ET", page=3, copy_check="PASS")]))
    assert g["level"] == rules.SUSPECTED
    assert not any("two or more papers" in x for x in g["reasons"])
    assert any("one paper only (ET)" in x for x in g["reasons"])


def test_newspaper_item_without_copy_check_is_unverified():
    # fail closed: a newspaper item whose copy check is not recorded cannot be trusted as grounded
    g = only(run(facts=[paper("auditor_resignation", HARD_AUDITOR, hard=True, copy_check=_NO_COPY_CHECK)]))
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False
    assert g["evidence"][0]["unverified"] is True
    assert "copy check" in g["evidence"][0]["unverified_why"]
    s = "Promoter sells 6% stake in Synthalpha Steel via block deal"
    g = only(run(facts=[paper("promoter_exit_or_large_sale", s, paper="FE", copy_check=None),
                        paper("promoter_exit_or_large_sale", s, paper="ET", page=3, copy_check=_NO_COPY_CHECK)]))
    assert g["level"] == rules.SUSPECTED                                    # never "two papers"


@pytest.mark.parametrize("status", ["REMOVED_COPY_RUN", "NO_SUMMARY", "SOMETHING_NEW"])
def test_other_copy_check_statuses_are_unverified(status):
    g = only(run(facts=[paper("auditor_resignation", HARD_AUDITOR, hard=True, copy_check=status)]))
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False


def test_unresolved_scanned_item_would_be_level_suspected():
    r = run(facts=[paper("insolvency_or_nclt", "Operational creditor files insolvency plea against Unknown Widgets "
                                               "at NCLT", symbol=None, company="Unknown Widgets",
                         copy_check="UNVERIFIABLE_SCANNED")])
    assert r["groups"] == [] and len(r["unresolved"]) == 1
    w = r["unresolved"][0]["would_be"]
    assert w["unverified"] is True and w["hard"] is False and w["unverified_why"] == SCANNED_WHY
    (row,) = r["newspaper_unresolved"]
    assert row["would_be_level"] == rules.SUSPECTED
    # lock-in: the same item from a text-layer page (PASS) keeps its would-be CONFIRMED (hard event, one paper)
    r = run(facts=[paper("insolvency_or_nclt", "Operational creditor files insolvency plea against Unknown Widgets "
                                               "at NCLT", symbol=None, company="Unknown Widgets", copy_check="PASS")])
    assert r["newspaper_unresolved"][0]["would_be_level"] == rules.CONFIRMED


@pytest.mark.parametrize("status", ["PASS", "TRIMMED"])
def test_text_layer_hard_event_still_confirms(status):
    # lock-in: PASS / TRIMMED items keep the D20 CONFIRMED paths (one paper on a hard event; two papers)
    g = only(run(facts=[paper("auditor_resignation", HARD_AUDITOR, hard=True, copy_check=status)]))
    assert g["level"] == rules.CONFIRMED and g["hard_event"] is True
    assert "hard event reported by FE" in g["reasons"]
    g = only(run(facts=[paper("auditor_resignation", HARD_AUDITOR, paper="FE", copy_check=status),
                        paper("auditor_resignation", HARD_AUDITOR, paper="ET", page=2, copy_check="PASS")]))
    assert g["level"] == rules.CONFIRMED and "reported by two or more papers: ET, FE" in g["reasons"]


def test_grounded_copy_statuses_leave_room_for_ocr_only():
    assert rules.GROUNDED_COPY_STATUSES == frozenset({"PASS", "TRIMMED"})   # B7 (OCR phase 2) adds OCR_PASS


def test_official_source_flag_is_unaffected_by_the_copy_check_rule():
    # official items carry no copy check: the newspaper-only rule must not touch them
    g = only(run(official_items=[official("SEBI interim order against Synthalpha Steel Limited")]))
    assert g["level"] == rules.CONFIRMED and g["hard_event"] is True
    assert g["evidence"][0]["unverified"] is False
    # and a scanned newspaper item on the same event does not weaken the official confirmation
    g = only(run(official_items=[official("SEBI interim order against Synthalpha Steel Limited")],
                 facts=[paper("sebi_or_regulator_order", "SEBI passes interim order against Synthalpha Steel",
                              copy_check="UNVERIFIABLE_SCANNED")]))
    assert g["level"] == rules.CONFIRMED and g["hard_event"] is True
    assert any(x.startswith("official item:") for x in g["reasons"])


def _facts_doc(copy_checks):
    """A minimal SYNTHETIC news-facts-1.0 file: one FE red-flag item per copy_check value (None = field absent)."""
    items = []
    for i, cc in enumerate(copy_checks, 1):
        it = {"id": f"FE-p{i}-red_flags-1", "source": {"paper": "FE", "date": "2026-12-08", "page": i},
              "fact": {"type": "auditor_resignation", "company_text": "Synthalpha Steel", "summary": HARD_AUDITOR},
              "derived": {"hard_event": True, "resolution": {"status": "EXACT_SYMBOL", "nse_symbol": "SYN_ALPHA"}}}
        if cc is not None:
            it["copy_check"] = cc
        items.append(it)
    return {"kind": "newspaper_facts", "schema_version": "news-facts-1.0", "items": {"red_flags": items}}


def test_adapter_carries_copy_check_status_to_the_rules():
    facts, _ = news_adapter.from_news_facts(_facts_doc([
        {"status": "UNVERIFIABLE_SCANNED", "words": 9, "detail": "page 1 has no extractable text"},
        {"status": "PASS", "words": 9, "detail": None}, None, {"words": 3}]))
    assert [f["copy_check_status"] for f in facts] == ["UNVERIFIABLE_SCANNED", "PASS", None, None]


def test_adapter_scanned_item_is_suspected_end_to_end():
    facts, _ = news_adapter.from_news_facts(_facts_doc([{"status": "UNVERIFIABLE_SCANNED", "words": 9}]))
    g = only(run(facts=facts))
    assert g["level"] == rules.SUSPECTED and g["hard_event"] is False
    facts, _ = news_adapter.from_news_facts(_facts_doc([None]))           # no copy check at all: fail closed
    assert only(run(facts=facts))["level"] == rules.SUSPECTED
    facts, _ = news_adapter.from_news_facts(_facts_doc([{"status": "PASS", "words": 9}]))
    g = only(run(facts=facts))
    assert g["level"] == rules.CONFIRMED and g["hard_event"] is True


# ---------------------------------------------------------------- AI Studio audit #1 (22 Dec 2026, D170), SYNTHETIC texts
DEBT, PLEDGE, SEBI, FRAUD = ("debt_default_or_downgrade", "pledge_increase", "sebi_or_regulator_order", "fraud_or_forensic")


@pytest.mark.parametrize("typ,text,level", [
    (DEBT, "CRISIL downgraded Loan A to D and reaffirmed Loan B of Synthalpha Steel", "CONFIRMED"),
    (DEBT, "ICRA reaffirmed Loan B and downgraded Loan A of Synthalpha Steel to D", "CONFIRMED"),
    (DEBT, "ICRA upgraded the long-term rating of Synthalpha Steel and downgraded its NCDs to D", "CONFIRMED"),
    (DEBT, "Synthalpha Steel defaulted on interest and its bank loan rating was reaffirmed", "CONFIRMED"),
    (DEBT, "Agency downgrades Synthalpha Steel to CRISIL A and reaffirms its short-term rating", "SUSPECTED"),
    (DEBT, "ICRA reaffirms the D rating of Synthalpha Steel, which remains in default", "CONFIRMED"),
    (PLEDGE, "Promoters of Synthalpha Steel pledged 5% of the equity after release of pledge on 2%", "SUSPECTED"),
    (PLEDGE, "Promoter of Synthalpha Steel creates fresh pledge on 3% and gets release of pledge on 1%", "SUSPECTED"),
])
def test_as18_a_reaffirmed_rating_or_a_released_pledge_does_not_cancel_the_event_beside_it(typ, text, level):
    assert only(run(facts=[paper(typ, text)]))["level"] == level


@pytest.mark.parametrize("typ,text", [
    (DEBT, "CRISIL reaffirmed its A rating of Synthalpha Steel, which had been downgraded last year"),
    (DEBT, "CRISIL reaffirms the rating of Synthalpha Steel and sees no downgrade"),
    (DEBT, "ICRA upgrades Synthalpha Steel from default to BB"),
    (DEBT, "ICRA upgraded Synthalpha Steel after its default was cured and the dues were paid"),
    (DEBT, "CRISIL upgraded Synthalpha Steel, a company that defaulted in 2022, to BBB"),
    (PLEDGE, "Release of pledge by the promoters of Synthalpha Steel on 4% of the equity"),
    (PLEDGE, "Promoters of Synthalpha Steel reduce the pledge and repay loans"),
])
def test_as18_good_news_alone_still_makes_no_flag(typ, text):
    assert run(facts=[paper(typ, text)])["groups"] == []


@pytest.mark.parametrize("text", [
    "Synthalpha Steel was not downgraded to D, CRISIL says",
    "CRISIL has not downgraded Synthalpha Steel to D",
    "The NCDs of Synthalpha Steel have not been downgraded to D",
    "Synthalpha Steel says it is not in default",
    "Synthalpha Steel has never defaulted on its loans",
])
def test_as17_a_downgrade_or_default_that_did_not_happen_is_no_flag(text):
    assert run(facts=[paper(DEBT, text)])["groups"] == []


@pytest.mark.parametrize("text", [
    "Bank revokes credit line after default by Synthalpha Steel",
    "Lender withdraws its working capital facility after default by Synthalpha Steel",
    "Synthalpha Steel defaulted on its bonds and has not defaulted on its bank loans",
])
def test_as17_a_revoked_credit_line_does_not_cancel_the_default(text):
    assert only(run(facts=[paper(DEBT, text)]))["level"] == "CONFIRMED"


def test_as17_a_revoked_default_notice_still_cancels():
    assert run(facts=[paper(DEBT, "Bank revokes the default notice to Synthalpha Steel")])["groups"] == []


@pytest.mark.parametrize("text", [
    "SEBI found no fraud and imposed a penalty of Rs 5 lakh on Synthalpha Steel",
    "SEBI imposed a monetary penalty of Rs 5 lakh on Synthalpha Steel and found no fraud",
    "SEBI imposes penalty of Rs 5 lakh on Synthalpha Steel for a late disclosure; there was no evidence of fraud",
])
def test_as16_found_no_fraud_leaves_a_small_penalty_suspected(text):
    g = only(run(facts=[paper(SEBI, text)]))
    assert (g["type"], g["level"]) == (SEBI, "SUSPECTED")
    whole = text.replace("Synthalpha Steel", "Synthalpha Steel Limited")
    assert only(run([official(whole)]))["level"] == "SUSPECTED"


def test_as16_a_penalty_for_fraud_stays_confirmed():
    text = "SEBI imposes penalty of Rs 5 crore on Synthalpha Steel for fraud in its accounts"
    assert only(run(facts=[paper(SEBI, text)]))["level"] == "CONFIRMED"
    mixed = "SEBI found no fraud in the first case; it imposes penalty on Synthalpha Steel for fraud in the second"
    assert only(run(facts=[paper(SEBI, mixed)]))["level"] == "CONFIRMED"


@pytest.mark.parametrize("text", [
    "SEBI debars Mr. X for manipulation in the scrip of Synthalpha Steel",
    "SEBI restrains 12 entities from the securities market for trades in the shares of Synthalpha Steel",
    "SEBI fines three traders for insider trading in the shares of Synthalpha Steel Limited; penalty of Rs 5 lakh each",
])
def test_as30_an_order_on_others_in_the_scrip_of_a_company_is_not_its_flag_in_a_paper(text):
    r = run(facts=[paper(SEBI, text)])
    assert r["groups"] == [] and "by other people" in r["ignored"][0]["reason"]


@pytest.mark.parametrize("text", [
    "SEBI debars Synthalpha Steel for manipulation in the scrip of Synthalpha Steel",
    "SEBI debars the promoters for insider trading in the scrip of Synthalpha Steel",
    "SEBI debars Synthalpha Steel for manipulation in the scrip of Synbeta Foods",
    "SEBI debars its managing director for insider trading in the shares of Synthalpha Steel",
])
def test_as30_an_order_on_the_company_or_its_people_stays_a_flag(text):
    assert only(run(facts=[paper(SEBI, text)]))["level"] == "CONFIRMED"
