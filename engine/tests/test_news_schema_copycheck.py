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


# ---------------------------------------------------------------- copy check
PAGE = ("Alpha Steel said on Monday that its board had approved a plan to double the capacity of the rolling "
        "mill in Odisha by 2028 at a cost the company did not disclose")


def paper(text=PAGE, page=3):
    return copycheck.PaperText({page: text, page + 1: ""}, 12)


def test_twelve_copied_words_pass_thirteen_fail():
    w = PAGE.split()
    twelve = " ".join(w[0:12]) + " according to our note."
    thirteen = " ".join(w[0:13]) + " according to our note."
    f12, f13 = call(summary=twelve), call(summary=thirteen)
    assert copycheck.check_item(f12, 3, paper(), CFG)["status"] == "PASS"
    r = copycheck.check_item(f13, 3, paper(), CFG)
    assert r["status"] == "REMOVED_COPY_RUN" and f13["summary"] is None


def test_copy_run_ignores_case_and_punctuation():
    s = "ALPHA STEEL said, on Monday, that its board had approved a plan to double -- capacity."
    f = call(summary=s)
    assert copycheck.check_item(f, 3, paper(), CFG)["status"] == "REMOVED_COPY_RUN"


def test_copy_run_found_on_another_page_of_the_same_paper():
    p = copycheck.PaperText({1: PAGE, 3: "other words entirely on this page about markets and more words"}, 12)
    f = call(summary=" ".join(PAGE.split()[2:16]))
    assert copycheck.check_item(f, 3, p, CFG)["status"] == "REMOVED_COPY_RUN"


def test_forty_word_rule_trims():
    s41 = " ".join(f"w{i}" for i in range(41))
    f = call(summary=s41)
    r = copycheck.check_item(f, 3, paper(), CFG)
    assert r["status"] == "TRIMMED" and len(f["summary"].split()) == 40
    s40 = " ".join(f"w{i}" for i in range(40))
    f = call(summary=s40)
    assert copycheck.check_item(f, 3, paper(), CFG)["status"] == "PASS" and f["summary"] == s40


def test_scanned_page_is_unverifiable_and_kept_to_25_words():
    f = call(summary=" ".join(f"w{i}" for i in range(30)))
    r = copycheck.check_item(f, 4, paper(), CFG)          # page 4 has no text layer
    assert r["status"] == "UNVERIFIABLE_SCANNED" and len(f["summary"].split()) == 25


def test_copied_run_in_a_short_field_is_removed_too():
    f = call(firm=" ".join(PAGE.split()[0:14]))
    copycheck.check_item(f, 3, paper(), CFG)
    assert f["firm"] is None


def test_no_summary():
    f = call(summary=None)
    assert copycheck.check_item(f, 3, paper(), CFG)["status"] == "NO_SUMMARY"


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
HYPH = ("Alpha Steel said on Monday that its board had approved a plan to double the capa-\n"
        "city of the rolling mill in Odisha by 2028 at a cost the compa-\nny did not disclose")


def test_end_of_line_hyphenation_is_joined_before_tokenising():
    assert copycheck.normalise("the compa-\nny   appro\u00adved\n x") == "the company approved x"
    assert copycheck.words("compa-\n  ny") == ["company"]
    p = copycheck.PaperText({3: HYPH}, 12)
    f = call(summary="Board had approved a plan to double the capacity of the rolling mill in Odisha, we note.")
    assert copycheck.check_item(f, 3, p, CFG)["status"] == "REMOVED_COPY_RUN"


def test_whitespace_and_line_breaks_do_not_hide_a_copied_run():
    p = copycheck.PaperText({3: PAGE.replace(" ", "\n   ", 5)}, 12)
    f = call(summary=" ".join(PAGE.split()[0:13]))
    assert copycheck.check_item(f, 3, p, CFG)["status"] == "REMOVED_COPY_RUN"


def test_real_line_end_hyphen_is_still_caught_as_printed():
    page = ("Analysts said the long-\nterm outlook for the cement makers in the southern region stays firm "
            "despite cost pressure this year")
    p = copycheck.PaperText({3: page}, 12)
    f = call(summary="Analysts said the long-term outlook for the cement makers in the southern region stays firm.")
    assert copycheck.check_item(f, 3, p, CFG)["status"] == "REMOVED_COPY_RUN"
