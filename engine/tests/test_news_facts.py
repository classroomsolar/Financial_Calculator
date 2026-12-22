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
