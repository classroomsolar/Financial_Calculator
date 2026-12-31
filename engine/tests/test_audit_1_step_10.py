"""Audit 1, step 10 (31 Dec 2026), the parts in Python: P9-15 symbols in headlines, P6-8 a dividend with a spelling mistake, P7-6 a NAV of
tomorrow, P8-7 two dates without a reminder, P10-6 the smallest order on the page, P11-12 two lines of Learn. The rest is tested in
website/tests (test_wealth_core.mjs, test_groww.mjs, playwright_check.py audit1_step10_scenario). Titles marked "real" stand in the
stored headlines of December 2026. No network."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

import validate_latest_json as V
from decision import latest21, prices
from news import feeds
from ops import expiry, health_report
from sources import mf_nav, own_prices
from universe import dividends, store

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
MAPPER = feeds.HeadlineMapper.from_files()
MODEL = json.loads((ENGINE / "config/model.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- P9-15: the NSE symbol as the name
@pytest.mark.parametrize("title,symbol", [       # all real
    ("HAL bags Rs 650 crore defence contract for 32 Dornier aircraft", "HAL"), ("HAL's indigenous LUH completes second high-altitude trials in Ladakh", "HAL"),
    ("Govt to sell up to 7% stake in SAIL through offer for sale at ₹148 per share", "SAIL"), ("Broker’s call: BPCL (Reduce)", "BPCL"),
    ("BEL bags ₹440-crore Navy order for two indigenous electronic warfare systems", "BEL"), ("IRFC gets GST demand cut to ₹50,000 from ₹397 crore", "IRFC"),
    ("PNB gets SEBI warning over insider trading rule violations by former CFO, six designated persons", "PNB"),
    ("We are as vulnerable as everyone else to cyber threats: TCS CTO", "TCS"), ("MCX to launch ‘natural gas lite’ futures to boost access to SMEs", "MCX"),
    ("Vijay Mallya case: SC stays Diageo’s win in ₹2,700-crore UBL share dispute", "UBL")])
def test_a_symbol_printed_as_the_name_gives_the_company(title, symbol):
    assert MAPPER.map(title) == (symbol, "name in headline")


@pytest.mark.parametrize("title", [
    # real: the symbol means something else, or the news is about somebody else
    "Gold, silver prices rise on MCX after sharp fall: Can the recovery sustain", "Income tax deadlines in January 2027: Key dates for TDS, TCS deposits and filings",
    "Gwalior Bypass on NH-44 to get 6 underpasses, service roads under Rs 382-crore plan", "US healthcare costs create outsourcing opportunity for IKS Health, says CFO Nithya Balasubramanian",
    "Reliance, ONGC close to signing Venezuela oil deal with Spain's Repsol", "Reliance, ONGC Videsh and Repsol sign Venezuela oil deal, eye 30-fold production jump",
    "Dynacons Systems and Solutions secures ₹122 crore BHEL project for digital workplace services", "SEPC loses two SAIL contracts for IISCO Steel plant expansion project",
    "Adani Urban Developers secures ₹5,000 crore HUDCO funding for Dharavi redevelopment", "ICICI Securities favours HAL, BEL on Tejas deliveries and expected order inflows",
    "‘Absolutely unwarranted’: IIFL’s Nirmal Jain slams tax notice",
    # made up
    "ALL INDIA BEL STRIKE HITS PLANTS", "OIL prices jump 5%", "TCS rate cut on foreign tours from April", "PNB fraud: Mehul Choksi extradition hearing in Belgium",
    "PNB Gilts shares fall after SEBI order", "FACT CHECK: is the bank closing accounts?", "Hal Jordan returns", "Winds fill the sail of BSE smallcaps"])
def test_a_symbol_that_is_not_the_company_of_the_headline_gives_none(title):
    assert MAPPER.map(title)[0] is None, MAPPER.map(title)


@pytest.mark.parametrize("title,symbol", [       # real: a company named by its name keeps its headline
    ("PTC Industries wins HAL order for aerospace-grade titanium alloy materials", "PTCIL"), ("RIL to pay ₹16,371 crore to settle 13-year ONGC gas migration dispute", "RELIANCE"),
    ("Maruti Suzuki taps BPCL network to widen after-sales reach", "MARUTI")])
def test_a_symbol_takes_no_headline_away(title, symbol):
    assert MAPPER.map(title)[0] == symbol


def test_a_red_flag_under_a_symbol_is_found():
    for title, sym in (("CBI raids HAL officials in bribery case", "HAL"), ("SEBI fines BPCL over disclosure lapses", "BPCL")):
        assert MAPPER.map(title)[0] == sym and feeds.redflag_type(title, sym)
    assert feeds.redflag_type("Fraud accused who cheated IOB held at airport", "IOB") is None        # the victim


def test_every_symbol_of_the_list_is_one_of_the_500():
    assert feeds.SYMBOL_NAMES <= MAPPER.symbols and not feeds.SYMBOL_NAMES & {"BSE", "OIL", "NH", "IKS", "BLS", "SCI", "LT"}


# ---------------------------------------------------------------- P6-8: "Interim Divdend"
RAW = [{"date": d, "open": c, "high": c, "low": c, "close": c, "prev_close": c, "adj_factor": 1.0} for d, c in (("2022-02-15", 200.0), ("2022-02-16", 200.0), ("2022-02-17", 198.0))]
TYPO = {"exDate": "2022-02-17", "actionType": "OTHER", "purpose": "Interim Divdend - Rs 2 Per Share"}          # AEGISLOG, NSE's own text


def test_a_dividend_with_a_spelling_mistake_is_read():
    got = store.unadjusted_cash_events(RAW, [], [TYPO], 0.0)
    assert [(e["ex_date"], e["kind"], e["share"]) for e in got] == [("2022-02-17", "DIVIDEND", 0.01)]
    entry = {"ca_checked_through": "2022-02-17", "corporate_actions": {"status": "ok", "dividend_events": [], "other_events": [TYPO]}}

    class Ps:
        def raw(self, _s):
            return RAW
    assert prices.cash_adjustments(Ps(), "X", entry) == {"read": [{"ex_date": "2022-02-17", "kind": "DIVIDEND", "share": 0.01, "factor": 0.99}], "unread": []}
    assert dividends.dividend_events(entry)["events"] == [("2022-02-17", 2.0, TYPO["purpose"])]


def test_without_an_amount_it_is_named_as_unread():          # MOIL, the same day
    typo = {**TYPO, "purpose": "Interim Divdend"}
    assert store.unadjusted_cash_events(RAW, [], [typo], 0.0)[0]["share"] is None
    entry = {"corporate_actions": {"status": "ok", "dividend_events": [], "other_events": [typo]}}
    assert dividends.dividend_events(entry)["unparsed"] == [{"exDate": "2022-02-17", "purpose": "Interim Divdend"}]


@pytest.mark.parametrize("purpose", [          # every other kind of OTHER row in the two price stores, 30 Dec 2026
    "Annual General Meeting", "Buy Back", "Demerger", "Extra Ordinary General Meeting", "Scheme Of Arrangement - Bonus Ncrps 4:1", "Rights 1:6 @ Premium Rs 2045/-",
    "Distribution Rs 5 Per Unit Comprising Of Interest Amount - Rs 3 Per Unit", "Capital Reduction Pursuant To Nclt Order", None])
def test_no_other_row_becomes_a_dividend(purpose):
    assert not store.is_dividend_event({"actionType": "OTHER", "purpose": purpose})


def test_my_money_reads_it_too():
    class Nse:
        def corporate_actions(self, *_a):
            return [dict(TYPO, exDate="2026-12-29")]
    splits, paid, stop = own_prices._actions(Nse(), "X", "2026-12-24", "2026-12-30", [("2026-12-28", 200.0), ("2026-12-29", 198.0)])
    assert (splits, paid, stop) == ([], [("2026-12-29", 0.99)], None)


# ---------------------------------------------------------------- P7-6: a NAV of a day that has not come
def navall(day):
    return ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date\n"
            f"120716;I;-;UTI Nifty 50 Index Fund;Direct Plan;Growth;178.0;{day}\n")


def test_a_nav_of_tomorrow_is_no_nav_and_mfapi_is_asked():
    today = dt.date(2026, 12, 30)

    def get(mf_day):
        return lambda u: navall("29-Dec-2027") if "mfapi" not in u else json.dumps({"meta": {"scheme_code": 120716, "scheme_name": "UTI Nifty 50 Index Fund - Direct Plan - Growth"},
                                                                                     "data": [{"date": mf_day, "nav": "177.5"}], "status": "SUCCESS"})
    rows, _ = mf_nav.fetch_navs(["120716"], get=get("29-12-2026"), today=today)
    assert [(r["nav"], r["nav_date"], r["source"], r["stale"]) for r in rows] == [(177.5, "2026-12-29", "mfapi", False)]
    rows, status = mf_nav.fetch_navs(["120716"], get=get("29-12-2027"), today=today)
    assert rows == [] and "120716" in status["nav_missing"]["error"] and "NAV dated 2027-12-29, after today" in status["mfapi"]["error"]
    rows, _ = mf_nav.fetch_navs(["120716"], get=lambda u: navall("30-Dec-2026"), today=today)
    assert rows[0]["stale"] is False and rows[0]["source"] == "amfi_navall"                       # the NAV of today is fine


# ---------------------------------------------------------------- P8-7: every date has its reminder
def test_the_live_price_check_and_the_index_lists_have_an_end_date():
    guard = json.loads((ENGINE / "config/live_guard.json").read_text(encoding="utf-8"))["review_by"]
    rows = {r["family"]: r for r in expiry.report(dt.date.fromisoformat(guard))}
    assert (rows["live_guard"]["end"], rows["live_guard"]["expired"]) == (guard, False)
    assert rows["index_lists"]["end"] and rows["index_lists"]["kind"] == "valid_until"
    probs, _ = health_report.constants_ending(expiry.report(dt.date.fromisoformat(guard) - dt.timedelta(days=14)), dt.date.fromisoformat(guard) - dt.timedelta(days=14))
    assert any("live_guard" in p["text"] and p["level"] == 14 for p in probs)


@pytest.mark.parametrize("made,last", [("2026-12-18", "2027-07-18"), ("2026-12-31", "2027-07-31"), ("2027-01-01", "2027-08-01")])
def test_the_last_day_of_the_index_lists_is_the_one_of_the_engine(tmp_path, made, last):
    from sources import mf_tracking
    snap = tmp_path / made
    snap.mkdir()
    (snap / "manifest.json").write_text(json.dumps({"snapshot_date": made}), encoding="utf-8")
    assert expiry.index_list_rows(snap, dt.date(2027, 1, 1))[0]["end"] == last
    for day, status in ((dt.date.fromisoformat(last), "OK"), (dt.date.fromisoformat(last) + dt.timedelta(days=1), "MISSING")):
        lists = mf_tracking._expire_lists({"NIFTY 50": {"status": "OK", "asof": made, "members": [1]}}, {"dir": None, "status": "OK"}, day)
        assert lists["NIFTY 50"]["status"] == status, day
    (snap / "manifest.json").write_text("{", encoding="utf-8")
    assert expiry.index_list_rows(snap, dt.date(2027, 1, 1))[0]["end"] is None                      # reported, never skipped


def test_the_runbook_knows_the_pull_request_and_the_mails():
    c = (REPO / "README.md").read_text(encoding="utf-8").split("\n**C. ", 1)[1].split("\n**D. ", 1)[0]
    row = next(ln for ln in c.splitlines() if "`index-lists-refresh`" in ln)
    for x in ("Close pull request", "Reopen pull request", "`ci`", "Merge", "`benchmarks-weekly`"):
        assert x in row, x
    assert "engine/config/live_guard.json" in c and "no mail for this one" not in c


# ---------------------------------------------------------------- P10-6: the smallest order goes to the page
def test_the_smallest_order_is_published_and_checked():
    want = latest21.sell_rules(MODEL)
    assert want["min_order_value_inr"] == MODEL["min_order_value_inr"]["value"] > 0
    of = lambda rules: [e for e in V._check_published_constants({"sell_rules": rules}) if "sell_rules" in e]      # noqa: E731
    assert of(want) == []
    assert of({k: v for k, v in want.items() if k != "min_order_value_inr"}) == []                  # a list made before 31 Dec 2026
    assert "min_order_value_inr" in of({**want, "min_order_value_inr": 1})[0]
    assert "trim_to_weight_pct" in of({k: v for k, v in want.items() if k != "trim_to_weight_pct"})[0]
    props = json.loads((REPO / "website/data/contract_latest_2_1.json").read_text(encoding="utf-8"))["properties"]["sell_rules"]
    assert set(want) <= set(props["properties"]) and "min_order_value_inr" not in props["required"]


# ---------------------------------------------------------------- P11-12: two lines of Learn
def test_learn_says_what_happens_to_a_late_paper_and_what_a_failed_run_leaves():
    page = (REPO / "website/index.html").read_text(encoding="utf-8")
    assert "the list is made again with it" not in page and "a later one is not read that day" in page
    assert "the last one published, not today's" not in page and "it can be an earlier one of today" in page
