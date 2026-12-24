"""Step 2B: item checks, number parsing and the D20 hard-event rule (engine/news/facts.py; offline)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import facts  # noqa: E402


def call(page, **kw):
    base = {"page": page, "company_text": "Alpha Steel", "ticker_text": None, "action_text": "Buy", "action": "BUY",
            "entry_text": None, "target_text": "Rs 1,250", "stop_loss_text": None, "horizon_text": None,
            "expert_name": None, "firm": None, "call_type": "technical", "summary": "A short own-words summary."}
    base.update(kw)
    return base


def chunk(**kw):
    base = {"page_notes": [{"page": 5, "status": "READ"}, {"page": 6, "status": "NO_RELEVANT_CONTENT"}],
            "market_views": [], "views": [], "stock_calls": [], "company_news": [], "red_flags": [], "macro_figures": []}
    base.update(kw)
    return base


def test_check_chunk_drops_bad_items_and_out_of_range_pages():
    kept, drops, confirmed = facts.check_chunk(chunk(stock_calls=[call(5), call(9), call(6, action="STRONG_BUY")]), 5, 6)
    assert len(kept["stock_calls"]) == 1 and kept["stock_calls"][0]["page"] == 5
    joined = " ".join(drops)
    assert "page 9 outside chunk" in joined and "stock_calls[2] dropped" in joined
    assert confirmed == {5, 6}


def test_check_chunk_missing_lists_and_extra_fields():
    kept, drops, confirmed = facts.check_chunk({"page_notes": [{"page": 1, "status": "READ"}], "bogus": 1}, 1, 1)
    assert confirmed == {1} and all(v == [] for v in kept.values())
    assert any("bogus" in d for d in drops) and any("stock_calls missing" in d for d in drops)


@pytest.mark.parametrize("text,parse,value,low,high", [
    ("Rs 1,250", "SINGLE", 1250.0, None, None), ("₹2,450", "SINGLE", 2450.0, None, None),
    ("1,240-1,260", "RANGE", None, 1240.0, 1260.0), ("Rs 1,240 to Rs 1,260", "RANGE", None, 1240.0, 1260.0),
    ("-0.4%", "SINGLE", -0.4, None, None), ("6.5%", "SINGLE", 6.5, None, None),
    ("3.2 lakh crore", "SINGLE", 3.2, None, None), ("Q2FY26", "UNPARSED", None, None, None),
    ("not given", "UNPARSED", None, None, None),
])
def test_parse_number_keeps_printed_value(text, parse, value, low, high):
    got = facts.parse_number(text)
    assert (got["text"], got["parse"], got["value"], got["low"], got["high"]) == (text, parse, value, low, high)
    assert facts.parse_number(None) is None


# 05-22 (audit 22 Dec 2026): a minus before the currency sign, brackets, and two figures with a slash
@pytest.mark.parametrize("text,price,value,low,high", [
    ("-$5.8 billion", False, -5.8, None, None), ("-₹12", False, -12.0, None, None), ("- Rs 5", False, -5.0, None, None),
    ("(5.2)%", False, -5.2, None, None), ("₹(1,240) crore", False, -1240.0, None, None), ("5.2%", False, 5.2, None, None),
    ("growth - 5.2%", False, 5.2, None, None), ("Rs 7,500 (million)", False, 7500.0, None, None),
    ("13.11 / 4.24", False, None, None, None), ("2,540/2,600", True, None, 2540.0, 2600.0),
    ("2,540/980", True, None, None, None), ("(Rs 770)", True, 770.0, None, None), ("- Rs 770", True, 770.0, None, None)])
def test_parse_number_signs_and_slashes(text, price, value, low, high):
    got = facts.parse_number(text, price=price)
    assert (got["value"], got["low"], got["high"]) == (value, low, high)


# AS-26: a sign directly at the number is kept wherever it stands; a separator, a range and a name part are no sign
@pytest.mark.parametrize("text,value,low,high", [
    ("GDP -1.2%", -1.2, None, None), ("GDP \u22121.2%", -1.2, None, None), ("GDP \u20131.2%", -1.2, None, None),
    ("-1.2%", -1.2, None, None), ("\u22121.2", -1.2, None, None), ("\u20131.2%", -1.2, None, None), ("(-1.2)", -1.2, None, None),
    ("WPI (-0.4%)", -0.4, None, None), ("YoY: -3.4%", -3.4, None, None), ("Rs -5", -5.0, None, None), ("Rs \u20135", -5.0, None, None),
    ("deficit -$5.8 billion", -5.8, None, None), ("\u2013Rs 5 crore", -5.0, None, None),
    ("+0.5", 0.5, None, None), ("GDP +0.5%", 0.5, None, None), ("+/-0.5%", 0.5, None, None),
    ("target - 500", 500.0, None, None), ("target \u2013 500", 500.0, None, None), ("Nifty-50", 50.0, None, None), ("FY-26", 26.0, None, None),
    ("CPI-3.4%", 3.4, None, None), ("Rs 500/-", 500.0, None, None),
    ("Rs 450-500", None, 450.0, 500.0), ("Rs 450\u2013500", None, 450.0, 500.0), ("450 -500", None, 450.0, 500.0),
    ("450 \u2013500", None, 450.0, 500.0), ("2025-26", None, 26.0, 2025.0), ("-1.2 to 0.5", None, -1.2, 0.5),
    ("\u20131.2 to 0.5", None, -1.2, 0.5)])
def test_as26_a_sign_at_the_number_is_kept(text, value, low, high):
    got = facts.parse_number(text)
    assert (got["text"], got["value"], got["low"], got["high"]) == (text, value, low, high)


@pytest.mark.parametrize("text,value", [
    ("-770", None), ("Rs -770", None), ("\u2212770", None), ("-770 to 800", None),       # a price is never negative: not used
    ("target -500", 500.0), ("target - 500", 500.0), ("SL-770", 770.0), ("\u2013770", 770.0), ("(-770)", 770.0)])   # as before
def test_as26_a_price_is_never_negative(text, value):
    got = facts.parse_number(text, price=True)
    assert got == {"text": text, "parse": "SINGLE" if value else "UNPARSED", "value": value, "low": None, "high": None}


# G351: a number printed without the zero in front (".5%") was read as 5.0
@pytest.mark.parametrize("text,value,low,high", [
    (".5%", 0.5, None, None), ("5.5%", 5.5, None, None), ("0.5%", 0.5, None, None), ("up .25 per cent", 0.25, None, None),
    ("-.5%", -0.5, None, None), ("GDP -.2%", -0.2, None, None), ("\u2013.5%", -0.5, None, None), ("(.5)%", -0.5, None, None),
    ("+.5%", 0.5, None, None), ("$.5 billion", 0.5, None, None), ("Rs. .50", 0.5, None, None),
    (".5-1%", None, 0.5, 1.0), (".25 to .5%", None, 0.25, 0.5), ("0-.5%", None, 0.0, 0.5),
    ("Rs.500", 500.0, None, None), ("Rs.5-6 crore", None, 5.0, 6.0), ("No.5", 5.0, None, None),      # the dot of a short word
    ("Rs .500", None, None, None)])                             # the dot of "Rs." or a decimal point: not known, so not read
def test_g351_a_number_without_the_zero_in_front(text, value, low, high):
    got = facts.parse_number(text)
    assert (got["text"], got["value"], got["low"], got["high"]) == (text, value, low, high)


@pytest.mark.parametrize("text,value", [("Rs.500", 500.0), ("Rs. 1,250.50", 1250.5), ("CMP: Rs.85", 85.0), (".85", 0.85), ("Rs .500", None)])
def test_g351_prices(text, value):
    assert facts.parse_number(text, price=True)["value"] == value


@pytest.mark.parametrize("flag,hard", [
    ({"type": "auditor_resignation"}, True), ({"type": "insolvency_or_nclt"}, True),
    ({"type": "sebi_or_regulator_order"}, False),      # audit 9 Dec 2026 (OPS-02): not hard by its type alone
    ({"type": "debt_default_or_downgrade", "below_investment_grade_or_default": True}, True),
    ({"type": "debt_default_or_downgrade", "below_investment_grade_or_default": None}, False),
    ({"type": "fraud_or_forensic", "alleged_by_regulator": True}, True),
    ({"type": "fraud_or_forensic", "alleged_by_regulator": False}, False),
    ({"type": "pledge_increase"}, False), ({"type": "other"}, False),
])
def test_hard_event_rule_d20(flag, hard):
    assert facts.hard_event(flag) is hard
