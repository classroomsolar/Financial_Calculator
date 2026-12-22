"""Audit 22 Dec 2026, 05-1 (engine price checks) and 05-18: engine/news/number_checks.py. SYNTHETIC price store and items."""
import csv
import gzip
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import facts, number_checks as nc, validate  # noqa: E402

DATE = "2026-12-21"


@pytest.fixture
def store(tmp_path):
    def put(folder, name, rows):
        (tmp_path / folder).mkdir(exist_ok=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "high", "low", "close"])
        w.writerows(rows)
        (tmp_path / folder / (name + ".csv.gz")).write_bytes(gzip.compress(buf.getvalue().encode()))
    put("raw", "SYN", [["2026-12-17", 700, 690, 695], ["2026-12-18", 820, 800, 815], [DATE, 5000, 4900, 4950]])
    put("raw", "S%26P", [["2026-12-18", 110, 90, 100]])
    put("index", "Nifty%2050", [["2026-12-18", 25800, 25600, 25728.55]])
    return tmp_path


def item(entry=None, target=None, stop=None, action="BUY", summary=None, company="Syn Ltd", sym="SYN", page=3):
    f = {"page": page, "company_text": company, "ticker_text": None, "action_text": action, "action": action, "entry_text": entry,
         "target_text": target, "stop_loss_text": stop, "horizon_text": None, "expert_name": None, "firm": None,
         "call_type": "technical", "summary": summary}
    res = {"status": "EXACT_NAME", "nse_symbol": sym, "matched_name": None, "in_master": True, "detail": None}
    d = {"resolution": res, **{k: facts.parse_number(f[t], price=True) for k, t in nc.PRICE_FIELDS}}
    return {"id": "ET-p3-call-1", "source": {"paper": "ET", "date": DATE, "page": page, "unit": "pdf_page", "reader": "gemini"},
            "fact": f, "derived": d, "copy_check": {"status": "NO_SUMMARY", "words": 0, "detail": None}}


def test_the_bar_is_the_last_one_before_the_edition_day(store):
    assert nc.last_bar(store, "SYN", DATE) == {"date": "2026-12-18", "high": 820.0, "low": 800.0, "close": 815.0}
    assert nc.last_bar(store, "S&P", DATE)["close"] == 100.0
    assert nc.last_bar(store, "NONE", DATE) is None and nc.last_bar(None, "SYN", DATE) is None


@pytest.mark.parametrize("kw,why", [
    (dict(target="Rs 980", stop="Rs 875"), "BUY stop 875 at or above the close"),              # FACT, 21 Dec 2026
    (dict(entry="CMP: Rs 917", target="Rs 980"), "printed CMP 917"), (dict(target="Rs 9,800"), "target 9800"),
    (dict(target="Rs 98"), "target 98"), (dict(entry="Rs 810", target="Rs 800"), "not above the entry"),
    (dict(entry="Rs 810", stop="Rs 812"), "not below the entry"),
    (dict(target="Rs 700", stop="Rs 790", action="SELL"), "SELL stop 790")])
def test_impossible_prices_become_null_with_a_reason(store, kw, why):
    it = item(**kw, summary="Buy with a target of Rs 980.")
    nc.apply_call_checks(it, store, DATE, [])
    pc = it["derived"]["price_check"]
    assert pc["status"] == "REJECTED" and any(why in r for r in pc["reasons"]) and pc["read"]["target"] == kw.get("target")
    assert all(it["derived"][k] is None and it["fact"][t] is None for k, t in nc.PRICE_FIELDS)
    if kw.get("target") == "Rs 980":
        assert "980" not in it["fact"]["summary"]
    assert validate.validate_def(it, "fact_stock_calls") == []


@pytest.mark.parametrize("kw", [dict(entry="CMP: Rs 822", target="Rs 905", stop="Rs 770"), dict(target="Rs 905"),
                                dict(entry="Rs 850", target="Rs 905", stop="Rs 780"), dict(target="Rs 700", action="SELL"),
                                dict(target="Rs 700", action="OTHER")])
def test_possible_prices_stay(store, kw):
    it = item(**kw)
    before = {k: it["fact"][t] for k, t in nc.PRICE_FIELDS}
    nc.apply_call_checks(it, store, DATE, [])
    assert it["derived"]["price_check"]["status"] == "PASSED" and {k: it["fact"][t] for k, t in nc.PRICE_FIELDS} == before


def test_without_a_price_bar_only_the_call_itself_is_checked():
    ok, bad = item(target="Rs 9,800", stop="Rs 875"), item(entry="Rs 810", target="Rs 800")
    for it in (ok, bad):
        nc.apply_call_checks(it, None, DATE, [])
    assert ok["derived"]["price_check"]["status"] == "NO_PRICE_BAR" and ok["derived"]["target"]["value"] == 9800
    assert bad["derived"]["price_check"]["status"] == "REJECTED"


@pytest.mark.parametrize("again,state,target,stop", [
    ({"target_text": "Rs 905", "stop_loss_text": "770"}, "AGREE", 905, 770),
    ({"target_text": "Rs 950", "stop_loss_text": "Rs 770"}, "DIFFERS", None, 770),
    ({"target_text": "Rs 905", "stop_loss_text": None}, "DIFFERS", 905, None),
    ({"company_text": "Other Ltd", "target_text": "Rs 1"}, "NOT_SEEN", 905, 770)])
def test_a_price_two_readings_give_differently_is_null(store, again, state, target, stop):
    it = item(target="Rs 905", stop="Rs 770")
    readings = [{"first": 1, "last": 12, "calls": [{"page": 3, "company_text": "Syn Limited", "entry_text": None, **again}]}]
    nc.apply_call_checks(it, store, DATE, readings)
    d = it["derived"]
    assert d["price_check"]["second_reading"] == state
    assert (d["target"] or {}).get("value") == target and (d["stop_loss"] or {}).get("value") == stop
    assert validate.validate_def(it, "fact_stock_calls") == []


def fig(paper, name, value, period="Friday, December 18, 2026", summary=None, n=1):
    f = {"page": 1, "name": name, "value_text": value, "unit_text": None, "period_text": period, "summary": summary}
    return {"id": f"{paper}-p1-macro-{n}", "source": {"paper": paper, "date": DATE, "page": 1, "unit": "pdf_page", "reader": "gemini"},
            "fact": f, "derived": {"value": facts.parse_number(value)}, "copy_check": {"status": "NO_SUMMARY", "words": 0, "detail": None}}


def status(items):
    return [it["derived"].get("value_status") for it in items]


def test_the_nifty_close_is_checked_against_the_store(store):
    its = [fig("Mint", "Nifty 50", "25,726.55", summary="Nifty ended at 25,726.55."), fig("BS", "Nifty close", "25,728.6"),
           fig("ET", "Nifty 50", "25,729"), fig("FE", "Nifty 50 monthly return", "13.4%")]
    lines = nc.check_macro(its, store, DATE)
    assert status(its) == ["CONFLICT", None, None, None] and len(lines) == 1 and "25728.55 on 2026-12-18" in lines[0]
    assert its[0]["fact"]["value_text"] == nc.NOT_SHOWN and its[0]["derived"]["value"]["value"] is None
    assert its[0]["fact"]["summary"] is None and its[1]["fact"]["value_text"] == "25,728.6"
    assert validate.validate_def(its[0], "fact_macro_figures") == []


def test_two_papers_that_differ_are_both_not_shown():
    its = [fig("Mint", "Sensex", "83,955.40"), fig("BS", "BSE Sensex", "83,654.4"),
           fig("Mint", "Brent crude oil price", "$62.65", "during the week"), fig("BS", "Brent Crude price", "93.6"),
           fig("Mint", "USD/INR", "\u20b992.33"), fig("BS", "USD/INR exchange rate", "\u20b992.3")]
    assert len(nc.check_macro(its, None, DATE)) == 4 and status(its) == ["CONFLICT"] * 4 + [None, None]


def test_other_figures_are_never_compared():
    its = [fig("BS", "Brent crude price", "$70", "December 2026"),
           fig("BS", "Rupee trough level defended by RBI", "96.81", "2026"), fig("ET", "India VIX close", "14.6"),
           fig("BS", "Sensex", "83,654"), fig("Mint", "BSE Sensex", "83,654.40"),
           fig("FE", "Brent crude", "$84.87"), fig("ET", "Brent crude", "88.2")]          # two hours of one day, 12 Dec 2026
    assert nc.check_macro(its, None, DATE) == [] and set(status(its)) == {None}
