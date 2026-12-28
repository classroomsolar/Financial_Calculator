"""Step 2B: schema validator and copy check (offline, stdlib + pypdf)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import copycheck, validate  # noqa: E402
from scoring import ADVERSE_EVENT_TYPES  # noqa: E402

CFG = {"max_summary_words": 40, "max_summary_words_scanned": 25, "max_run_words": 12}


def call(**kw):
    base = {"page": 3, "company_text": "Alpha Steel", "ticker_text": None, "action_text": "Buy", "action": "BUY",
            "entry_text": None, "target_text": "Rs 1,250", "stop_loss_text": None, "horizon_text": None,
            "expert_name": None, "firm": None, "call_type": "technical", "summary": "A short own-words summary."}
    base.update(kw)
    return base


# ---------------------------------------------------------------- schema
def test_red_flag_enum_comes_from_scoring_not_a_copy():
    s = validate.load_schema()
    enum = s["$defs"]["ai_red_flag"]["properties"]["type"]["enum"]
    assert set(enum) == set(ADVERSE_EVENT_TYPES) | {"other"}
    raw = json.loads(validate.SCHEMA_PATH.read_text())
    assert "enum" not in raw["$defs"]["ai_red_flag"]["properties"]["type"]      # not copied into the file


def test_valid_stock_call_passes():
    assert validate.validate_def(call(), "ai_stock_call") == []


@pytest.mark.parametrize("change,needle", [
    ({"action": "STRONG_BUY"}, "allowed values"),
    ({"page": 0}, "below 1"),
    ({"call_type": None}, "expected string"),
    ({"surprise": 1}, "unexpected field"),
    ({"company_text": ""}, "too short"),
    ({"summary": "x" * 401}, "longer than 400"),
])
def test_invalid_stock_call_is_rejected(change, needle):
    errs = validate.validate_def(call(**change), "ai_stock_call")
    assert errs and needle in " ".join(errs)


def test_missing_required_field_rejected():
    c = call()
    del c["firm"]
    assert "missing 'firm'" in " ".join(validate.validate_def(c, "ai_stock_call"))


def test_bool_is_not_an_integer_page():
    assert validate.validate_def(call(page=True), "ai_stock_call")


def test_red_flag_other_type_and_unknown_type():
    flag = {"page": 1, "company_text": "X", "ticker_text": None, "type": "other", "other_text": "lawsuit",
            "below_investment_grade_or_default": None, "alleged_by_regulator": None, "summary": None}
    assert validate.validate_def(flag, "ai_red_flag") == []
    flag["type"] = "rumour"
    assert validate.validate_def(flag, "ai_red_flag")


def test_inline_tool_schema_is_self_contained():
    tool = validate.inline("ai_chunk")
    text = json.dumps(tool)
    assert "$ref" not in text and "x-enum-from" not in text
    assert tool["required"] == ["page_notes", "market_views", "views", "stock_calls", "company_news",
                                "red_flags", "macro_figures"]
    assert "auditor_resignation" in text


def test_unsupported_keyword_in_schema_is_refused(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"$defs": {"a": {"type": "string", "format": "date"}}}))
    with pytest.raises(validate.SchemaError):
        validate.load_schema(p)


def test_validator_cli_fail_and_pass(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "news-facts-1.0"}))
    assert validate.main([str(bad)]) == 1
    assert "FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("value", [True, {"type": "string"}, {}])
def test_additional_properties_other_than_false_is_refused(tmp_path, value):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"$defs": {"a": {"type": "object", "properties": {}, "additionalProperties": value}}}))
    with pytest.raises(validate.SchemaError, match="additionalProperties must be false"):
        validate.load_schema(p)


def test_additional_properties_false_is_accepted(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"$defs": {"a": {"type": "object", "properties": {}, "additionalProperties": False}}}))
    assert validate.load_schema(p)["$defs"]["a"]["additionalProperties"] is False


# ---------------------------------------------------------------- copy check: pypdf line-end hyphenation (NIT 6)
def test_end_of_line_hyphenation_is_joined_before_tokenising():
    assert copycheck.normalise("the compa-\nny   appro\u00adved\n x") == "the company approved x"
    assert copycheck.words("compa-\n  ny") == ["company"]
