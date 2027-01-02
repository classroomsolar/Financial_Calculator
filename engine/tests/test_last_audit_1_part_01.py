"""Last Audit 1, Part 01 (1 Jan 2027): findings LA01-1 to LA01-16, the whole way: raw NSE feed item -> filings_build -> check_input ->
rules.filing_evidence -> level; SEBI, RBI and IBBI items through the parser and rules.official_evidence. No network."""
from __future__ import annotations

import csv
import datetime as dt
import json

import pytest
from test_audit_1_part_01 import CONF, NAMES, RESOLVE, ROOT, SUSP, UNI, V, Y, filing, official
from test_outside_timer_run import planned, t, world

from decision import redfeed
from news import filings_build as fb
from news import filings_fetch as ff
from ops.health_report import TIMER_SLOTS
from redflags import company_map as cm
from redflags import filings as fl
from redflags import rules, sources

IST = rules.IST
W = "Wipro Limited"
RBI = "rbi_press_releases"


def RES(**k):
    return cm.resolve(UNI, **k)


def head(symbol, title):
    return sorted(t for t, v in rules.headline_types(title, rules._names_in(RES(symbol=symbol))).items() if not v["negated"])


# ---------------------------------------------------------------- LA01-1: "fraud" in the name of a rule
@pytest.mark.parametrize("bank,amount,rule", [
    ("IDBI Bank Limited", "Rs 90 Lakh", "the directions on 'Frauds - classification and reporting by commercial banks and select FIs'"),
    ("Indian Bank", "Rs 32 Lakh", "Reserve Bank of India (Fraud classification and reporting by commercial banks and select FIs) Directions 2016"),
    ("State Bank of India", "Rs 1 crore", "Reserve Bank of India (Frauds classification and reporting by commercial banks and select FIs) directions 2016"),
    ("Indian Bank", "Rs 5 lakh", "directions on reporting of frauds"), ("Indian Bank", "Rs 5 lakh", "norms: delay in reporting of a fraud to it"),
    ("Indian Bank", "Rs 5 lakh", "rules, as it failed to report frauds in time"), ("Indian Bank", "Rs 5 lakh", "the Fraud Risk Management directions")])
def test_penalty_for_late_fraud_reporting_is_small(bank, amount, rule):
    assert official("RBI imposes monetary penalty on " + bank,
                    f"RBI has imposed a monetary penalty of {amount} on {bank} (the bank) for non-compliance with {rule}", RBI) == SUSP


def test_a_penalty_for_a_real_fraud_is_not_small():
    assert official(f"SEBI imposes penalty on {W} for financial reporting fraud") == CONF
    assert official(f"SEBI imposes penalty on {W} for fraud and for not reporting of frauds") == CONF


# ---------------------------------------------------------------- LA01-2: the end of a restriction, as a noun
KOTAK = "Kotak Mahindra Bank Limited"


@pytest.mark.parametrize("title,text", [
    ("Removal of Supervisory Restrictions: " + KOTAK, f"On April 24, 2024, RBI had imposed certain business restrictions on {KOTAK} (the bank)."),
    ("Removal of Supervisory Restrictions: " + KOTAK, f"On April 24, 2024, the Reserve Bank, under Section 35A of the Banking Regulation Act, 1949, had directed {KOTAK} "
                                                      "to cease and desist from onboarding of new customers."),
    ("Lifting of business restrictions on " + KOTAK, ""), ("Withdrawal of the business restrictions on " + KOTAK, ""), ("Relaxation of business restrictions on " + KOTAK, ""),
    ("Cessation of the business restrictions on " + KOTAK, "")])
def test_the_end_of_a_restriction_as_a_noun(title, text):
    assert official(title, text, RBI) == "NONE"


def test_the_banks_own_filing_of_the_end():
    for t in ("regarding removal of supervisory restrictions by RBI on the Bank", "about withdrawal by RBI of the business restrictions on the Bank"):
        assert filing(t, KOTAK) == "NONE"


def test_a_new_restriction_beside_an_old_one_that_ended():
    assert official("Removal of old restrictions: " + KOTAK, f"RBI has imposed new business restrictions on {KOTAK}.", RBI) == CONF


# ---------------------------------------------------------------- LA01-3: RBI stops a business
def test_rbi_stops_a_business():
    assert official(f"Supervisory Action against {KOTAK} under Section 35A of the Banking Regulation Act, 1949",
                    f"RBI has directed {KOTAK} to cease and desist, with immediate effect, from onboarding of new customers", RBI) == CONF
    assert official("Action against IIFL Finance Limited under Section 45L(1)(b) of the Reserve Bank of India Act, 1934",
                    "RBI has directed IIFL Finance Ltd. to cease and desist, with immediate effect, from sanctioning or disbursing gold loans", RBI) == CONF
    assert filing("that RBI has directed the Company to cease and desist from sanctioning or disbursing gold loans", "IIFL Finance Limited") == CONF


@pytest.mark.parametrize("title", ["RBI bars Kotak Mahindra Bank from adding new customers online", "RBI prohibits Kotak Mahindra Bank from issuing credit cards",
                                   "RBI directs Kotak Mahindra Bank to stop issuing credit cards", "RBI asks Kotak Mahindra Bank to cease onboarding customers"])
def test_rbi_stops_a_business_in_a_headline(title):
    assert head("KOTAKBANK", title) == ["sebi_or_regulator_order"]


@pytest.mark.parametrize("title", ["RBI directs banks to stop charging fees; Kotak Mahindra Bank slips", "RBI bars lenders from funding land deals: Kotak Mahindra Bank among gainers",
                                   "Wipro sends cease and desist letter to a former vendor"])
def test_a_rule_for_all_is_no_action_on_one(title):
    assert head("KOTAKBANK" if "Kotak" in title else "WIPRO", title) == []


# ---------------------------------------------------------------- LA01-4: a group company that carries the parent's name
@pytest.mark.parametrize("company,text", [
    ("Larsen & Toubro Limited", "about default in payment of interest by L&T Halol Shamlaji Tollway Limited"),
    (W, "regarding admission of Corporate Insolvency Resolution Process against Wipro Airport IT Services Limited"),
    ("State Bank of India", "about Resignation of Statutory Auditors of SBI Capital Markets Limited"),
    (W, "regarding admission of Corporate Insolvency Resolution Process against Wipro Technologies GmbH")])
def test_a_group_company_with_the_parents_name(company, text):
    assert filing(text, company) == SUSP


def test_a_group_company_of_every_one_of_the_500():
    wrong = {"group": [], "own": []}
    for sym, name in NAMES.items():
        names = rules._names_in({"symbols": [sym]}, name)
        for n in {names[0], *(x for x in names if " " not in x and x[:1].isupper() and len(x) > 3)}:
            short = cm.re.sub(r"(?:\s+(?:Limited|Ltd|Co|Corp)\b\.?)+$", "", n, flags=cm.re.I)
            if rules.filing_confirms("debt_default_or_downgrade", f"{name} - default in payment of interest by {short} Halol Tollway Services Limited", names):
                wrong["group"].append((sym, n))
        if not rules.filing_confirms("debt_default_or_downgrade", f"{name} - default in payment of interest by {name}", names):
            wrong["own"].append(sym)
    assert wrong == {"group": [], "own": []}


# ---------------------------------------------------------------- LA01-16: "in the matter of" names the case
ZEE = "Zee Entertainment Enterprises Limited"


@pytest.mark.parametrize("title,want", [
    (f"Interim Order in the matter of {ZEE}", SUSP), (f"Confirmatory Order in the matter of {ZEE}", SUSP), (f"Final Order in the matter of {ZEE}", SUSP),
    (f"Corrigendum to the Final Order in the matter of {ZEE}", SUSP), (f"Interim Order in the matter of diversion of funds by {ZEE}", SUSP),
    (f"Interim Order in the matter of {ZEE} restraining the noticees from the market", SUSP),
    (f"Final Order against {ZEE}", CONF), (f"Final Order in respect of {ZEE} in the matter of its accounts", CONF),
    (f"Order debarring {ZEE} from the securities market", CONF), (f"Order in the matter of {ZEE}: {ZEE} is debarred from the securities market", CONF)])
def test_matter_of_names_the_case(title, want):
    assert official(title) == want


# ---------------------------------------------------------------- LA01-5: the minutes before midnight
def cov(*f):
    return {"coverage": {s: {"fetched_at_ist": t + ":00+05:30", "feeds": {"Announcements": "ok"}} for s, t in f}}


def test_the_page_says_until_when_the_evening_was_read():
    assert fl.evening_until(cov(("evening", "2026-12-29T21:32"), ("late", "2026-12-29T23:18"), ("morning", "2026-12-30T08:38"))) == "23:18"
    assert fl.evening_until(cov(("evening", "2026-12-29T21:32"), ("morning", "2026-12-30T08:38"))) == "21:32"
    assert fl.evening_until(cov(("late", "2026-12-30T00:20"), ("morning", "2026-12-30T08:38"))) is None and fl.evening_until({}) is None
    st = redfeed.filings_status({"filings": {"state": "OK", "mode": fl.RUNNER_MODE, "evening_until": "23:18"}})
    assert "23:18" in st["source"] and "midnight" in st["source"] and "note" not in st


def test_the_last_minutes_before_midnight():
    """One fetch at night as before (D159: three a weekday), but at 23:45 and not between 23:00 and 23:30."""
    w = world(("filingsLate", t("23:12")))
    assert w["calls"] == [] and planned(w) == {"filingsLast": "2026-12-22T18:15:00.000Z"}              # 23:45 IST
    w = world(("filingsLate", t("23:12")), ("filingsLast", t("23:45")))
    assert w["trig"] == [] and w["calls"] == ['filings_fetch.yml {"ref":"main","inputs":{"trigger":"timer"}}']
    for at in ("23:42", "10:40"):                                                                       # Google is late, or Jay runs it by hand
        w = world(("filingsLate", t(at)))
        assert w["trig"] == [] and len(w["calls"]) == 1
    assert [x["h"] for x in world(("filingsLate", t("23:12")), ("install", t("23:20")))["trig"]].count("filingsLast") == 0
    slot = next(s for s in TIMER_SLOTS if s[0] == "filings_late")
    assert slot[4] <= (23, 15) and slot[5] >= (23, 50)                                                 # the health check knows both times


# ---------------------------------------------------------------- LA01-6: taken back on a later day
def item(text, day="2026-12-29", company=W):
    raw = {"items": [{"feed": "Announcements", "title": company, "description": f"{company} has informed the Exchange {text}", "link": f"https://nsearchives.nseindia.com/corporate/{day}.pdf",
                      "link_kind": "filing", "published_ist": day + "T18:10:10+05:30", "date_kind": "published"}]}
    out = fb.facts_from_raw(raw, resolve=RESOLVE)[0]
    probs, valid = fl.check_input({"date": day, "items": out}, day, names=NAMES, resolve=RESOLVE)
    assert not probs, probs
    return valid


def days(*texts, official_items=()):
    """One filing a day from 27 Dec on -> [(type, level, number of evidence rows)]."""
    its = [i for n, t in enumerate(texts) for i in item(t, f"2026-12-{27 + n}")]
    r = rules.evaluate(list(official_items), [], RES, now=dt.datetime(2027, 1, 1, 8, 39, tzinfo=IST), filing_items=its)
    return [(g["type"], g["level"], len(g["evidence"])) for g in r["groups"]]


DEFAULT = "about default in payment of interest on debentures due on 26 December 2026"


@pytest.mark.parametrize("one,two,typ", [
    (DEFAULT, "that there is no default: the earlier intimation was filed by mistake and is withdrawn", "debt_default_or_downgrade"),
    (DEFAULT, "that the interest has been paid and the default is cured", "debt_default_or_downgrade"),
    ("that SEBI has restrained the Company from accessing the securities market", "that SAT has stayed the SEBI order against the Company", "sebi_or_regulator_order"),
    ("about Resignation of Statutory Auditors of the Company", "that the statutory auditors have withdrawn their resignation", "auditor_resignation"),
    ("that NCLT admitted CIRP against the Company", "that NCLAT has set aside the order admitting CIRP against the Company", "insolvency_or_nclt")])
def test_a_later_filing_takes_it_back(one, two, typ):
    assert days(one) == [(typ, CONF, 1)]
    assert days(one, two) == [(typ, SUSP, 2)]                       # both are shown
    assert days(two) == [] or days(two)[0][1] == SUSP               # alone it is no new event that forces a sale
    assert days(one, two, one)[0][:2] == (typ, CONF)                # and it happens again


@pytest.mark.parametrize("two", [
    "that SAT has refused to stay the SEBI order", "about statement on default for the quarter ended December 31, 2026 - Nil", "that the default in payment of interest has not been cured",
    "about default in payment of interest on loans; the default on commercial paper was cured"])
def test_what_does_not_take_it_back(two):
    one = "that SEBI has restrained the Company from accessing the securities market" if "SAT" in two else DEFAULT
    assert CONF in [x[1] for x in days(one, two)]


def test_only_the_same_authority_takes_its_order_back():
    ban = "that SEBI has restrained the Company from accessing the securities market"
    for other in ("that the High Court has quashed the GST penalty order against the Company", "that the Income Tax penalty order against the Company has been set aside",
                  "that the penalty order of the Labour Commissioner has been set aside"):
        assert [x[1] for x in days(ban, other)] == [CONF], other
    assert days(ban, "that the earlier intimation on the SEBI interim order was filed by mistake and stands withdrawn")[0][1] == SUSP


def test_a_filing_takes_back_an_order_of_sebis_list():
    it = {"source": "sebi_rss", "title": f"Order debarring {W} from the securities market", "raw_text": "", "subject": None, "link": "https://www.sebi.gov.in/x",
          "published_ist": "2026-12-26T08:00:00+05:30"}
    assert days(official_items=[it]) == [("sebi_or_regulator_order", CONF, 1)]
    assert days("that SAT has stayed the SEBI order against the Company", official_items=[it]) == [("sebi_or_regulator_order", SUSP, 2)]


@pytest.mark.parametrize("text", ["that NCLT admitted CIRP against the Company. The order is suspended by NCLAT.", "about default in payment of interest. The interest was paid on 29 December 2026.",
                                  "about default in payment of interest on NCDs, which has since been paid in full"])
def test_over_in_the_same_text(text):
    assert filing(text, W) == SUSP


# ---------------------------------------------------------------- LA01-7: the runner's files from before the switch
def doc(day, items, mode):
    return fl.build_doc(day, items, {"Announcements": "ok"}, dt.datetime.fromisoformat(day + "T09:00:00+05:30"), mode=mode)


def put(root, day, items, mode):
    p = root / day / f"filings_{day}.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(doc(day, items, mode)), encoding="utf-8")


def test_runner_days_before_the_switch_are_read(tmp_path):
    a, b, c = item(DEFAULT, "2026-12-21"), item(DEFAULT, "2026-12-22"), item(DEFAULT, "2026-12-29")
    put(tmp_path, "2026-12-22", a, fl.MODE)
    put(tmp_path / "runner", "2026-12-22", a + b, fl.RUNNER_MODE)
    put(tmp_path, "2026-12-30", c, fl.RUNNER_MODE)
    put(tmp_path / "runner", "2026-12-30", b, fl.RUNNER_MODE)                   # from the switch on the top level is the runner's own file
    docs, st = fl.load_window(tmp_path, dt.datetime(2026, 12, 30, 9, tzinfo=IST), 30)
    assert [i["published_ist"][:10] for i in fl.items_from(docs)] == ["2026-12-21", "2026-12-22", "2026-12-29"]
    assert all(i.get("text_status") for i in fl.items_from(docs)[1:])           # the runner's own reading is believed
    assert (st["state"], st["latest"], st["files"], st["items"], st["mode"]) == ("OK", "2026-12-30", 2, 3, fl.RUNNER_MODE)


# ---------------------------------------------------------------- LA01-8: the bank that was robbed
@pytest.mark.parametrize("text", ["that CBI has registered a case regarding fraud on the Bank by employees of a branch", "that CBI has arrested two former employees in the fraud at the Bank",
                                  "that CBI has registered a case regarding fraud committed on the Bank by a borrower"])
def test_staff_robs_the_bank(text):
    assert filing(text, "Bank of Maharashtra") == SUSP


def test_a_fraud_of_its_own_management_stays():
    assert filing("that SEBI alleged fraud by the Company against investors.", V) == CONF
    assert filing("that CBI alleged fraud by the Bank", Y) == CONF


# ---------------------------------------------------------------- LA01-9, LA01-10: admitted, and a default with an amount
def test_admitted_the_application_for():
    assert filing("that NCLT, Mumbai has admitted the application for initiation of CIRP against the Company", W) == CONF
    for t in ("that NCLT has not admitted the application for initiation of CIRP against the Company", "that a creditor filed an application for initiation of CIRP against the Company"):
        assert filing(t, W) == SUSP


def test_a_default_with_an_amount_in_a_quarterly_text():
    assert filing("regarding default on payment of interest for the quarter ended December 31, 2026 of Rs 45 crore on debentures", W) == CONF
    assert filing("that the Company has not been able to pay the interest due on NCDs", W) == CONF
    assert filing("about delay in payment of interest on NCDs", W) == SUSP
    assert filing("regarding Disclosure of defaults on payment of interest for the quarter ended December 31, 2026: loans outstanding Rs 500 crore", W) != CONF
    assert filing("regarding defaults on payment of interest for the quarter ended December 31, 2026 of Rs 0 crore: Nil", W) != CONF


# ---------------------------------------------------------------- LA01-11: usual headlines
@pytest.mark.parametrize("title,typ", [
    ("Income Tax search at Wipro offices", "sebi_or_regulator_order"), ("Income Tax department conducts survey at Wipro", "sebi_or_regulator_order"),
    ("CBI books Wipro", "sebi_or_regulator_order"), ("CBI conducts search at Wipro offices", "sebi_or_regulator_order"), ("ED conducts searches at Wipro offices", "sebi_or_regulator_order"),
    ("ED search at Wipro offices", "sebi_or_regulator_order"),
    ("SEBI issues notice to Wipro", "sebi_or_regulator_order"), ("SEBI imposes Rs 5 crore fine on Wipro", "sebi_or_regulator_order"), ("SEBI bans Wipro promoters", "sebi_or_regulator_order"),
    ("Wipro misses bond repayment", "debt_default_or_downgrade"), ("Deloitte resigns as Wipro auditor", "auditor_resignation"), ("Deloitte quits as auditor of Wipro", "auditor_resignation"),
    ("SEBI bars Wipro from securities market", "sebi_or_regulator_order"), ("Wipro defaults on bond repayment", "debt_default_or_downgrade"), ("ED raids Wipro offices", "sebi_or_regulator_order")])
def test_eleven_usual_headlines(title, typ):
    assert head("WIPRO", title) == [typ]


@pytest.mark.parametrize("title", ["Wipro conducts survey at its offices on hybrid work", "Wipro in search of new CFO", "CBI books former vendor for cheating Wipro", "Wipro misses profit estimates",
                                   "Wipro quits as sponsor", "Wipro issues notice to shareholders", "Wipro earns fine on its deposits"])
def test_harmless_headlines_stay_harmless(title):
    assert head("WIPRO", title) == []


def test_a_small_fine_or_notice_in_a_paper_forces_nothing():
    for t in ("SEBI imposed a Rs 5 crore fine on Wipro.", "SEBI issued a notice to Wipro."):
        ev = rules.newspaper_evidence({"type": "sebi_or_regulator_order", "company": W, "symbol": "WIPRO", "paper": "ET", "page": 1, "edition_date": "2026-12-30",
                                       "summary": t, "copy_check_status": "PASS"}, RES)[0]
        assert rules.level_for(ev)[0] == SUSP, t


def test_the_tax_search_in_a_filing_and_the_licence():
    assert filing("that the Income Tax Department conducted a search at the premises of the Company", W) == SUSP
    assert official(f"Banking licence of {Y} revoked", source=RBI) in (CONF, SUSP)


# ---------------------------------------------------------------- LA01-12, LA01-13: which company an order names
def test_deepak_builders_is_not_engineers_india():
    for t in ("Deepak Builders & Engineers India Limited", "Deepak Builders and Engineers India Ltd", "Alpha Builders & Engineers India Limited"):
        assert official(f"Interim Order in the matter of {t}") == "UNRESOLVED", t
    for t in ("Order against Engineers India Limited", f"Order against {W} & Engineers India Limited", "SEBI & Engineers India Limited",
              f"Order against {W} and Engineers India Limited", "Order on State Bank of India and Engineers India Limited"):
        assert "ENGINERSIN" in UNI.find_in_text(t), t


def test_no_other_name_of_the_main_market_lands_on_one_of_the_500():
    with (ROOT / "engine/config/universe/all_companies.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["symbol"] not in UNI.by_symbol]
    assert len(rows) > 2000
    assert [(r["symbol"], s) for r in rows for s in UNI.find_in_text(f"Order in the matter of {r['company_name']}")] == []


def test_a_joint_order_with_an_unlisted_firm():
    assert official("Interim Order in the matter of Wipro Limited and Alpha Beta Private Limited") == SUSP
    assert official("Order against Alpha Beta Private Limited, Gamma Limited and Wipro Limited") == SUSP
    assert official("RBI imposes monetary penalty on HDFC Bank Limited and Shamrao Vithal Co-operative Bank Limited", source=RBI) == SUSP
    assert official("Order against Alpha Beta Private Limited on a complaint of Wipro Limited") == "UNRESOLVED"


# ---------------------------------------------------------------- LA01-15: a list that stands still
def test_a_list_that_stands_still():
    now = dt.datetime(2027, 1, 1, 8, 39, tzinfo=IST)
    cfg = json.loads((ROOT / "engine/config/redflag_sources.json").read_text(encoding="utf-8"))
    for s in cfg["sources"]:
        if not s.get("enabled"):
            continue
        assert s["still_after_days"] >= 5, s["id"]
        for age, still in ((1, False), (s["still_after_days"] - 1, False), (s["still_after_days"] + 1, True), (30, True)):
            day = now - dt.timedelta(days=age)
            if s["format"] == "ibbi_html":
                heads = ("Type of PA", "Date of Announcement", "Last date of Submission", "Name of Corporate Debtor", "Name of Applicant", "Name of Insolvency Professional", "Public Announcement", "Remarks")
                body = ("<table><tr>" + "".join(f"<th>{h}</th>" for h in heads) + f"</tr><tr><td>Public Announcement</td><td>{day:%d-%m-%Y}</td><td></td><td>Z Limited</td><td></td><td></td>"
                        '<td><a href="/uploads/1.pdf">v</a></td><td></td></tr></table>')
            elif s["format"] == "rbi_html":
                body = "".join(f'<li class="results__row"><p class="card__date">{d:%B %d, %Y}</p><a class="card__title" href="/press-releases/money-{n}">Money</a></li>' for n, d in enumerate((day, day - dt.timedelta(days=40))))
            else:
                body = f"<rss><channel><item><title>Money</title><link>https://www.sebi.gov.in/enforcement/orders/a.html</link><pubDate>{day:%a, %d %b %Y %H:%M:%S}</pubDate></item></channel></rss>"
            items, st = sources.read_source(s, http=lambda u, body=body: (200, {}, body), now=now)
            assert items and st["status"] == "ok", (s["id"], st)
            assert bool(st["error"]) is still, (s["id"], age, st["error"])
            assert not still or (f"{day:%Y-%m-%d}" in st["error"] and "stand still" in st["error"])


# ---------------------------------------------------------------- LA01-14: undated items
def pledge(day, title="Vedanta Limited - Reason For Encumbrance"):
    return {"symbol": "VEDL", "company": V, "type": "pledge_increase", "title": title, "link": ff.load_config()["feeds"][0]["url"], "published_ist": day + "T09:00:00+05:30",
            "summary": "Built by code.", "source": "NSE-RSS Reason For Encumbrance", "link_kind": "feed", "date_kind": "fetched"}


def test_an_undated_item_keeps_its_first_day(tmp_path):
    for d in ("2026-12-16", "2026-12-17", "2026-12-23"):
        put(tmp_path, d, [pledge(d)], fl.MODE)

    def flags(now):
        docs, _ = fl.load_window(tmp_path, now, 30)
        return len(rules.evaluate([], [], RES, now=now, filing_items=fl.items_from(docs))["groups"])
    assert flags(dt.datetime(2027, 1, 14, 8, 39, tzinfo=IST)) == 1
    assert flags(dt.datetime(2027, 1, 16, 8, 39, tzinfo=IST)) == 0              # the file of 16 Dec is out of the window, its day still counts


def test_two_items_with_only_the_feeds_link_are_two():
    its = [pledge("2026-12-30"), pledge("2026-12-31", "Vedanta Limited - Reason For Encumbrance: another loan")]
    g = rules.evaluate([], [], RES, now=dt.datetime(2027, 1, 1, 8, 39, tzinfo=IST), filing_items=its)["groups"]
    assert [len(x["evidence"]) for x in g] == [2]
