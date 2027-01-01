"""Audit 0 (= AI Studio audit #4), part A, checked by Claude: one test or more per finding, A1 to A16 (A7 is in part D).
All data is SYNTHETIC. A test marked "stays" fixes a neighbour of the fault that must not change."""
import json
import sys
import time
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily  # noqa: E402
import test_audit2_findings as t2  # noqa: E402
import test_audit_b3_ledger as tl3  # noqa: E402
import test_decision_rules as td  # noqa: E402
import test_latest21 as t21  # noqa: E402
import validate_latest_json as v  # noqa: E402
from decision import case_against, pipeline, prices, redfeed, rules, scorecard, sector_trend  # noqa: E402
from decision import ledger as led  # noqa: E402
from news import feeds, filings_build  # noqa: E402
from redflags import filings  # noqa: E402
from redflags import rules as rf  # noqa: E402
from test_audit3_findings import COSTS, _income, _order, _zero_cost  # noqa: E402

DEBT, ORDER, FRAUD, AUDITOR = t2.DEBT, t2.ORDER, "fraud_or_forensic", "auditor_resignation"
PAN = "abcde" + "1234f"
MARKET = "from the securities market"
MATTER = "SEBI interim order in the matter of Synthex Limited"


def _off(text, typ=ORDER):
    """The level an official item gives the company for this event type, or None."""
    ev, _un, _ig = rf.official_evidence({"source": "sebi_rss", "title": text, "raw_text": "", "subject": "Synthex Limited",
                                         "link": "https://www.sebi.gov.in/enforcement/orders/x.html",
                                         "published_ist": "2026-12-24T18:00:00+05:30"}, t2._resolve)
    ev = [e for e in ev if e["type"] == typ]
    return rf.level_for(ev)[0] if ev else None


def _pap(text, typ=ORDER):
    ev = t2._paper(typ, text)[0]
    return rf.level_for(ev)[0] if ev else None


def _head(text, typ=ORDER):
    ev, _un, _ig = rf.headline_evidence({"type": typ, "title": text, "symbol": "SYNTHEX", "link": "https://news.example/x",
                                         "published_ist": "2026-12-24T18:00:00+05:30"}, t2._resolve)
    return rf.level_for(ev)[0] if ev else None


def _fil(text, typ=ORDER, **k):
    ev, _un, _ig = rf.filing_evidence({"type": typ, "title": text, "summary": "", "text_status": "plain", "symbol": "SYNTHEX",
                                       "company": "Synthex Limited", "published_ist": "2026-12-24T18:00:00+05:30",
                                       "link": "https://nsearchives.nseindia.com/corporate/x.pdf", **k}, t2._resolve)
    return rf.level_for(ev)[0] if ev else None


# ---------------------------------------------------------------- A1: trading words never hide an order on the company
@pytest.mark.parametrize("text,typ", [
    ("SEBI order debarring Synthex Limited and its promoters for insider trading in the shares of Synthex Limited", ORDER),
    ("SEBI order debarring Synthex Limited for insider trading in the shares of Beta Ltd", ORDER),
    ("SEBI bars Synthex Limited CFO for front running trades of big client", ORDER),
    ("SEBI interim order on Synthex Limited: statutory auditor resigned amid front running probe", AUDITOR)])
def test_a1_an_order_on_the_company_is_kept_when_the_text_speaks_of_trading(text, typ):
    assert (_off(text, typ), _fil(text, typ), _head(text, typ), _pap(text, typ)) == ("CONFIRMED", "CONFIRMED", "SUSPECTED", "CONFIRMED")


@pytest.mark.parametrize("text", [
    "SEBI order against Mr. X for insider trading in the shares of Synthex Limited",
    "Synthex Limited - SEBI fines three entities for manipulation in the shares of Synthex Limited",
    "Final Order in the matter of front running of the trades of Synthex Limited by certain entities",
    "Confirmatory order in the matter of front running trades of big client Synthex Limited"])
def test_a1_trading_by_others_still_gives_no_flag(text):
    assert (_off(text), _fil(text), _head(text), _pap(text)) == (None, None, None, None)


# ---------------------------------------------------------------- A2: the dot of an abbreviation ends no sentence
@pytest.mark.parametrize("who", ["Synthex Ltd.", "M/s. Synthex Limited", "Synthex Limited and Mr. X", "Mr. J. K. Doe and Synthex Ltd."])
def test_a2_a_dot_in_a_name_never_hides_the_order(who):
    text = f"SEBI order restraining {who} from accessing the securities market"
    assert (_off(text), _pap(text), _head(text)) == ("CONFIRMED", "CONFIRMED", "SUSPECTED")


def test_a2_the_same_fault_in_other_events():
    assert _pap("Statutory auditor of Synthex Ltd. has resigned citing missing information.", AUDITOR) == "CONFIRMED"
    assert rf.classify("Blast at the No. 3 mine of Synthex Limited")["plant_shutdown_or_major_accident"]["negated"] is False


def test_a2_words_of_two_sentences_never_make_an_order():
    for text in ("SEBI met Synthex Ltd. Court restrains rival. Shares recovered from the securities market low.",
                 "SEBI met the board of Synthex Ltd. Court restrains a rival brand from selling soap"):
        assert ORDER not in rf.classify(text, names=t2.NAMES), text
    assert rf._undot("Mr. A. B. Doe of X Pvt. Ltd. paid Rs. 5 on 3.5 lakh. It is M/s. Y Ltd. The end.") == \
        "Mr A B Doe of X Pvt Ltd paid Rs 5 on 3.5 lakh. It is M/s Y Ltd . The end."


# ---------------------------------------------------------------- A3: an order on somebody else never forces a sale
@pytest.mark.parametrize("text", [
    f"SEBI interim order restraining Synthex's former CFO Mr. John Doe {MARKET}",
    f"SEBI interim order restraining Synthex's former CFO {MARKET}",
    f"SEBI order in the matter of Synthex Limited debarring Synthex's promoter Mr. John Doe {MARKET}",
    "SEBI interim order restraining Synthex's auditor M/s ABC LLP from issuing certificates",
    f"SEBI order in the matter of Synthex Limited restraining directors Mr. X and Mr. Y {MARKET}",
    f"SEBI interim order restraining Mr. X {MARKET} in respect of Synthex Limited",
    f"SEBI bars Synthex's MD & CEO Mr. X {MARKET}",
    f"SEBI bars Synthex CEO Rajesh Kumar {MARKET}",
    f"SEBI bars Synthex's promoters, Mr. X and Mr. Y, {MARKET}",
    f"SEBI bars Mr. X, Synthex's promoter, {MARKET}",
    f"{MATTER}: Mr. X debarred {MARKET}",
    f"SEBI interim order restraining Synthex's subsidiary Beta Limited {MARKET}",
    f"SEBI interim order restraining a subsidiary of Synthex Limited {MARKET}",
    "SEBI interim order restraining Mr. X on Synthex's complaint",
    "SEBI bars Mr. X, Synthex Limited said on Monday"])
def test_a3_an_order_on_a_named_person_or_another_firm_is_only_suspected(text):
    assert (_off(text), _fil(text), _pap(text)) == ("SUSPECTED",) * 3


@pytest.mark.parametrize("text", [
    "SEBI finds fraud by Mr. X against Synthex Limited", "SEBI interim findings: fraud against Synthex Limited by its vendor",
    "SEBI finds fraud by Synthex's former CFO", "SEBI finds fraud by a former director of Synthex Limited"])
def test_a3_a_fraud_on_the_company_or_by_a_former_officer(text):
    assert (_off(text, FRAUD), _fil(text, FRAUD), _pap(text, FRAUD)) == ("SUSPECTED",) * 3


@pytest.mark.parametrize("text,typ", [
    (f"SEBI bars Synthex's promoters {MARKET}", ORDER), (f"SEBI bars Synthex promoters and directors {MARKET}", ORDER),
    (f"SEBI Bars Synthex Promoter Group Entities {MARKET}", ORDER), (f"SEBI bars Synthex Ltd. MD {MARKET}", ORDER),
    (f"SEBI interim order restraining Synthex Limited, its promoters and Mr. X {MARKET}", ORDER),
    ("SEBI finds charges of fraud against Synthex Limited proved", FRAUD), ("SEBI finds fraud by Synthex Limited", FRAUD),
    ("SEBI finds fraud by the promoters against the company", FRAUD), ("Fraud alleged by SEBI against Synthex Limited", FRAUD)])
def test_a3_stays_the_company_and_its_unnamed_people(text, typ):
    assert (_off(text, typ), _fil(text, typ), _pap(text, typ)) == ("CONFIRMED",) * 3                    # AS-30, D211 (1)


def test_a3_an_order_that_names_no_target():
    for who in ("the noticees", "12 entities", "the promoters and directors"):
        assert _off(f"{MATTER} restraining {who} {MARKET}") == "SUSPECTED", who           # last audit 1, LA01-16: CONFIRMED until then


# ---------------------------------------------------------------- A4: a joint order that names the company is one on it
@pytest.mark.parametrize("text", [
    f"SEBI interim order restraining M/s. ABC Finance Ltd. and Synthex Limited {MARKET}",
    f"SEBI restrains Mr. A. B. Doe, Smt. C. Devi, M/s. Beta Pvt. Ltd. and Synthex Limited {MARKET}",
    f"SEBI bars Mr. X {MARKET} for two years and Synthex Limited for one year",
    f"SEBI interim order: Synthex Limited and Mr. X debarred {MARKET}",
    f"SEBI interim order: Mr. X and Synthex Limited are debarred {MARKET}"])
def test_a4_a_joint_order_confirms(text):
    assert (_off(text), _fil(text), _pap(text)) == ("CONFIRMED",) * 3


def test_a4_an_order_in_respect_of_a_person_and_the_company():
    both = "SEBI interim order in respect of Mr. John Doe and Synthex Limited"
    assert (_off(both), _pap(both)) == ("CONFIRMED", "CONFIRMED")
    assert _off("SEBI interim order in respect of Mr. John Doe in the matter of Synthex Limited") == "SUSPECTED"
    assert _off("SEBI interim order against Mr. X and Synthex Limited in the matter of Synthex Limited") == "CONFIRMED"


def test_a4_long_texts_stay_fast():
    t0 = time.perf_counter()
    for unit in ("SEBI order restraining Mr. X and ", "restraining Synthex's director, ", "fraud by Mr. X ", "from CARE A- / CARE D ", "Synthex Ltd. "):
        text = unit * 300
        rf.classify(text, names=t2.NAMES)
        rf.about_a_person_or_matter(FRAUD, text, t2.NAMES)
        rf.filing_confirms(ORDER, text, t2.NAMES)
        rf.is_hard(DEBT, text)
    assert time.perf_counter() - t0 < 10


# ---------------------------------------------------------------- A5: the whole list of old grades is old
@pytest.mark.parametrize("text,hard", [
    ("loan rating downgraded from CARE A- / CARE D to CARE BBB+", False), ("Rating downgraded from CARE A3 / CARE D to CARE A4", False),
    ("Rating downgraded from CARE BBB-; Stable / CARE D to CARE BBB-", False), ("downgraded to [ICRA]BBB from [ICRA]A- (Negative) / [ICRA]D", False),
    ("downgraded from CARE A- / CARE A2+ to CARE D", True), ("downgraded from CARE A to CARE BB+", True),
    ("downgraded to CARE D from CARE A- / CARE A2", True), ("downgraded from CARE A- and CARE D assigned to the new loan", True)])
def test_a5_only_the_new_grade_counts(text, hard):
    assert rf.is_hard(DEBT, text) is hard
    assert rf.filing_confirms(DEBT, "Synthex Limited - " + text, t2.NAMES) is hard


# ---------------------------------------------------------------- A6: a free place on Monday is used on Monday
D3 = ["2026-12-18", "2026-12-21", "2026-12-22"]


def _held(sym, sector, i, value=10000.0):
    return [{**_order(sym, "BUY", value, seq=i), "sector": sector, "order_id": f"b{sym}"},
            {"event": "FILL", "order_id": f"b{sym}", "symbol": sym, "side": "BUY", "date": "2026-12-18", "raw_open": 100.0, "adj_open": 100.0,
             "value_inr": value, "cost_inr": 0.0, "fraction": 1.0, "sector": sector, "seq": i}]


def _run_fills(monkeypatch, buys, *, start, max_pos=3, ph_value=10000.0):
    """IT_A's SELL has no price on Monday and fills on Tuesday; IT_C (rank 1) waits for its place; then come the others."""
    _zero_cost(monkeypatch)
    monkeypatch.setattr(rules.order_size, "position_limits", lambda *_: (max_pos, 2))
    ev = _held("IT_A", "IT", 1) + _held("IT_B", "IT", 2) + [_order("IT_A", "SELL", seq=3)]
    ev += [{**_order(s, "BUY", ph_value if s != "IT_C" else 10000.0, seq=10 + i), "sector": s[:2], "rank": i + 1} for i, s in enumerate(buys)]
    ps = td.FakeStore({"IT_A": [(D3[0], 100.0, 100.0), (D3[2], 100.0, 100.0)], "IT_B": [(d, 100.0, 100.0) for d in D3],
                       **{s: [(D3[0], 100.0, 100.0), (D3[1], 100.0, 100.0), (D3[2], 120.0, 120.0)] for s in buys}})
    got = rules.process_fills(ev, ps, D3[2], None, start_value=start, income=_income(D3[2]), liq_rank={}, costs=COSTS, min_order=0.0,
                              sell_rules=td.SR, calendar=D3)
    assert led.replay(ev + got, start)["cash"] >= 0
    return {e["symbol"]: (e["event"], e.get("date"), e.get("value_inr")) for e in got}


def test_a6_a_free_place_on_monday_is_not_taken_by_tuesdays_buy(monkeypatch):
    got = _run_fills(monkeypatch, ["IT_C", "PH_A"], start=100000.0)
    assert got["IT_C"] == ("FILL", D3[2], 10000.0) and got["PH_A"] == ("FILL", D3[1], 10000.0)        # was: Tuesday, at 120


def test_a6_stays_the_place_of_the_better_ranked_buy_is_kept(monkeypatch):
    got = _run_fills(monkeypatch, ["IT_C", "PH_A", "FM_A"], start=100000.0)
    assert (got["PH_A"][:2], got["IT_C"][:2]) == (("FILL", D3[1]), ("FILL", D3[2])) and "FM_A" not in got     # a fourth stock waits


def test_a6_the_money_of_tuesdays_buy_is_not_spent_on_monday(monkeypatch):
    # cash 5,000 + 10,000 from Tuesday's sale; IT_C takes 10,000 of it on Tuesday, so 5,000 are left for Monday
    got = _run_fills(monkeypatch, ["IT_C", "PH_A"], start=25000.0, ph_value=9000.0)
    assert got["PH_A"] == ("FILL", D3[1], 5000.0) and got["IT_C"] == ("FILL", D3[2], 10000.0)


# ---------------------------------------------------------------- A8: a halted stock never drops the block of all stocks
def test_a8_a_halted_stock_with_a_later_dividend():
    d = t21._dates(5)
    bars = [{"date": x, "close": 100.0} for x in d[:3]]
    pts = prices.cash_adjusted_series(bars, [{"ex_date": d[3], "factor": 0.95}], d[-1])
    assert pts[-1] == (d[2], 95.0)

    def errs(day, value, asof):
        doc = {"data_asof": d[-1], "watchlist": [{"symbol": "SUSP", "asof": asof, "components": {"price": {"close": 100.0}}}],
               "peak_staircase": {"dates": [day], "symbols": {"SUSP": {"p": [0, round(value * 100)]}}}}
        return [e for e in v._check_display_facts(doc) if "peak_staircase" in e]
    assert errs(d[2], 95.0, d[2]) == []
    assert errs(d[-1], 95.0, d[-1]) and errs(d[2], 105.0, d[2])       # stays: a stock with a bar on the data date; a value above


# ---------------------------------------------------------------- A9: both signs of a cut title
@pytest.mark.parametrize("sign", ["...", "\u2026"])
def test_a9_a_cut_title_that_the_full_text_confirmed(sign):
    title = f"Synthex Limited - SEBI order restraining Synthex Limited {MARKET}{sign}"
    assert _fil(title, confirms="full_text") == "CONFIRMED" and _fil(title) == "SUSPECTED"


# ---------------------------------------------------------------- A10: a later run that made the weekly check is noted
def test_a10_a_second_morning_run_that_makes_the_weekly_check_is_noted(tmp_path, monkeypatch):
    real = rules.decide
    monkeypatch.setattr(pipeline.rules, "decide", lambda c: (real(c)[0], []))                 # a week without an order
    e = tl3.env(tmp_path, evening_ran=False)
    go = lambda mm, store: tl3.run(e, now=tl3.T("2026-12-07", 7, mm), mode="morning", persist=True, model=tl3.ON,  # noqa: E731
                                   store_check=tl3._check(store))
    first = go(10, "NOT_VERIFIED")
    assert first["side_files"][led.ANCHOR]["runs"][-1]["weekly_check"] is False
    tl3.persist(e, first)
    second = go(40, "VERIFIED")
    row = second["side_files"][led.ANCHOR]["runs"][-1]
    assert "weekly_check" not in row and row["catch_up"] is True
    tl3.persist(e, second)
    assert led.ANCHOR not in go(50, "VERIFIED")["side_files"]                                 # stays: AUD-A-02, a true repeat


# ---------------------------------------------------------------- A11: the others' return of a break day is not lost
def test_a11_a_break_in_a_small_sector_keeps_the_return_of_the_others():
    d = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
    rows = lambda *c: [{"date": x, "close": y} for x, y in zip(d, c)]  # noqa: E731
    bars = {"A": rows(100, 100, 100, 50, 50, 55), "B": rows(100, 100, 100, 120, 120, 120), "C": rows(100, 100, 100, 120, 120, 120)}
    got = dict(sector_trend.proxy_levels(bars, d[-1], 3, {"A": [d[3]]}))
    assert d[3] not in got and got[d[4]] == pytest.approx(100 * (1 + 0.4 / 3), rel=1e-6)          # was 100: B's and C's +20% lost
    assert got[d[5]] == pytest.approx(got[d[4]] * (1 + 0.1 / 3), rel=1e-6)
    four = {**bars, "D": rows(100, 100, 100, 120, 120, 120)}                                  # stays: enough others on the day
    assert dict(sector_trend.proxy_levels(four, d[-1], 3, {"A": [d[3]]}))[d[3]] == pytest.approx(120.0)


# ---------------------------------------------------------------- A12: a date that is none makes a file bad, not a crash
def test_a12_an_impossible_date_never_stops_the_run(tmp_path):
    import datetime as dt
    it = {"symbol": "SYNTHEX", "company": "Synthex Limited", "type": ORDER, "title": "x", "summary": "x", "source": "NSE-RSS Announcements",
          "link": "https://nsearchives.nseindia.com/corporate/x.pdf", "published_ist": "2026-12-28T10:00:00+05:30"}
    assert filings.check_item(it, "2026-12-28") == []
    for bad in ("2026-13-45T10:00:00+05:30", "2026-12-28T25:61:00+05:30"):
        assert any("published_ist" in e for e in filings.check_item({**it, "published_ist": bad}, "2026-12-28"))
    now = dt.datetime(2026, 12, 28, 10, 20, tzinfo=filings.IST)
    doc = filings.build_doc("2026-12-28", [it], None, now)
    doc["items"][0]["published_ist"] = "2026-13-45T10:00:00+05:30"
    for day in ("2026-12-28", "2026-13-45"):
        filings.file_path(tmp_path, day).parent.mkdir()
        filings.file_path(tmp_path, day).write_text(json.dumps(doc), encoding="utf-8")
    docs, st = filings.load_window(tmp_path, now, 30)
    assert docs == [] and st["state"] == "FAILED" and "published_ist" in st["bad"][0]


# ---------------------------------------------------------------- A13: a coded host name is still the regulator's
def test_a13_a_coded_regulator_link_with_a_pan():
    doc = {k: [] for k in ("items", "newspaper_only", "ignored", "newspaper_unresolved")}
    link = lambda x: redfeed.clean_doc({**doc, "unresolved": [{"link": x, "title": "x"}]})[0]["unresolved"][0]["link"]  # noqa: E731
    bad = f"https://www.%73ebi.gov.in/{PAN}.html"
    errs = []
    v._walk({"link": bad}, "", errs)
    assert errs and link(bad) is None and link("https://news.example.com/%2570anremoved") is None
    ok = f"https://news.example/story-{PAN}?from=%73ebi.gov.in"                               # stays: a news link (D188 (2))
    errs = []
    v._walk({"link": ok}, "", errs)
    assert errs == [] and link(ok) == ok


# ---------------------------------------------------------------- A14: the ATR never bridges a missing close
def test_a14_a_missing_close_skips_the_atr_as_in_the_order_helper():
    d = t21._dates(19)
    bars = [{"date": x, "open": 100, "high": 102, "low": 98, "close": 100} for x in d]
    good = case_against.price_stats({"S": bars}, d[-1], source="x")["symbols"]["S"]["atr"]
    assert good == {"atr": 4.0, "pct": 4.0, "close": 100}
    bars[11] = {**bars[11], "close": None, "high": 500}
    got = case_against.price_stats({"S": bars}, d[-1], source="x")["symbols"]["S"]["atr"]
    assert got == {"skip": prices.lows_and_atr(bars, d[-1])["skipped"]["atr14"]} and "close is missing" in got["skip"]


def test_a14_no_fault_the_pool_of_the_volatility_cut_is_every_stock_with_a_bar():
    """D111 (4): the top fifth "over the universe stocks with a bar on the data date", the little traded ones too."""
    d = t21._dates(20)
    bars = {f"S{i:02d}": [{"date": x, "high": 100 + i / 10, "low": 100 - i / 10, "close": 100.0} for x in d] for i in range(1, 26)}
    got = case_against.price_stats(bars, d[-1], source="x")
    assert got["atr_n"] == 25 and got["atr_cut_pct"] is not None


# ---------------------------------------------------------------- A15: index files past their review date
def test_a15_the_scorecard_refuses_old_benchmark_files():
    end = json.loads((scorecard.BENCH_DIR / "manifest.json").read_text(encoding="utf-8"))["review_by"]
    assert scorecard.default_tri(asof=end)[0] and scorecard.default_tri(asof=end)[1] is None
    pts, why = scorecard.default_tri(asof="2099-01-01")
    assert pts == {} and end in why
    assert "default_tri(asof=asof)" in (ENGINE / "decision" / "scorecard.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- A16: no fault
def test_a16_no_fault_the_values_that_may_be_left_out_are_counts_and_page_numbers():
    """The gate may leave out one number outside its limits so that the list still comes (audit 02-8, 11-3), with a WARNING.
    This names every limit of the contract: none is a price, a rank or a quantity. A new limit on such a number must be
    looked at here first."""
    got = set()

    def walk(n):
        for k, x in ((n.get("properties") or {}).items() if isinstance(n, dict) else ()):
            if isinstance(x, dict) and ("minimum" in x or "maximum" in x):
                got.add(k)
        for x in n.values() if isinstance(n, dict) else n if isinstance(n, list) else ():
            walk(x) if isinstance(x, (dict, list)) else None
    walk(json.loads(v.CONTRACT.read_text(encoding="utf-8")))
    assert got == {"printed_page", "pages_unreadable", "checked", "fixed", "deleted", "mentions", "red_flags_unresolved_total",
                   "check", "asked", "calls", "not_checked_count", "years"}         # years: the full years behind a quality score (D260)
    assert run_daily.display_field_of("FAIL contract $.red_flags_unresolved_total: -1 is below the minimum 0") == "one_value"


# ---------------------------------------------------------------- A1 in the two builders that store the texts
def _stored(desc, company="Infosys Limited"):
    return {t for t, _kw in filings_build.item_types({"feed": "announcements", "title": company, "description": desc})}


def test_a1_the_filings_builder_stores_an_order_on_the_company():
    got = _stored("SEBI order debarring Infosys Limited from the securities market for insider trading in the shares of Infosys Limited")
    assert ORDER in got                                                  # was: nothing stored, so no rule could see it
    assert "auditor_resignation" in _stored("Statutory auditor has resigned amid the front running probe")
    assert not _stored("SEBI order against 12 entities for manipulation in the scrip of Infosys Limited")
    assert not _stored("SEBI interim order on Mr. X for insider trading in the shares of Infosys Limited")


def test_a1_the_headline_builder_keeps_an_order_on_the_company():
    for title in ("SEBI bars Infosys for insider trading in shares of rival", "SEBI order against Infosys for front running"):
        assert feeds.redflag_type(title, "INFY") == ORDER and feeds.redflag_type_holds(title, ORDER, "INFY"), title
    for title in ("SEBI order against 12 entities for trades in the scrip of Infosys", "SEBI order on insider trading in shares of Infosys"):
        assert feeds.redflag_type(title, "INFY") is None and not feeds.redflag_type_holds(title, ORDER, "INFY"), title
    assert feeds.redflag_type("SEBI order in a front running case", None) is None      # no company known: as before


def test_an_ex_parte_interim_order_is_an_order():
    assert ORDER in rf.classify("SEBI passes interim ex-parte order on Synthex Limited", names=("Synthex Limited",))
    assert _off("SEBI interim ex-parte order against Synthex Limited") == "CONFIRMED"
