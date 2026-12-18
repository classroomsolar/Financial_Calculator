"""MG-2 (G114, D82 #12 (b)): the display-only market context - Nifty 50 P/E and the market mood from the NSE official
MCP endpoint. Offline: replies recorded on GitHub Actions on 18 Dec 2026 (fixtures/recorded_2026_12_18_mg2)."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))

import validate_latest_json as v  # noqa: E402
from sources import market_context as mc  # noqa: E402
from sources.nse_mcp import MARKET_CONTEXT_MAX_CALLS, McpError, NseMcpClient  # noqa: E402

REC = ENGINE / "tests" / "fixtures" / "recorded_2026_12_18_mg2"
INIT = ENGINE / "tests" / "fixtures" / "recorded_2026_12_07" / "mcp_initialize.txt"
SAMPLE = REPO / "website" / "data" / "sample_latest_2_1.json"
CONTRACT = REPO / "website" / "data" / "contract_latest_2_1.json"


def body(name):
    return (REC / f"mcp_{name}.txt").read_text(encoding="utf-8").split("BODY ", 1)[1]


class Replay:
    """The NseMcpClient `post` signature, serving the recorded replies; records every tool call."""
    def __init__(self, fail=()):
        self.fail, self.tools = set(fail), []

    def __call__(self, url, payload, headers):
        if payload.get("method") == "initialize":
            return 200, {}, INIT.read_text(encoding="utf-8").split("BODY ", 1)[1]
        if "id" not in payload:
            return 202, {}, ""
        name = payload["params"]["name"]
        self.tools.append((name, payload["params"]["arguments"]))
        if name in self.fail:
            return 500, {}, "{}"
        return 200, {}, body(name)


def _client(fail=()):
    r = Replay(fail)
    return NseMcpClient(post=r, retries=0), r


# ---------------------------------------------------------------- the endpoint's own tool list (G114 probe first)
def test_tools_list_on_the_engines_endpoint_named_both_tools():
    txt = (REC / "README_SOURCES.txt").read_text(encoding="utf-8")
    assert "https://mcp.nseindia.in/bhavcopy/cm/mcp" in txt and "50251294745" in txt
    listed = re.search(r"tools/list on that endpoint: .*", txt).group(0)
    assert "'get_market_mood'" in listed and "'get_index_valuation'" in listed
    assert mc.URL == "https://mcp.nseindia.in/bhavcopy/cm/mcp"


# ---------------------------------------------------------------- client helpers + parsing of the recorded replies
def test_market_mood_parsed():
    c, r = _client()
    part = mc.parse_mood(c.market_mood())
    assert r.tools == [("get_market_mood", {"date": "today"})]
    assert part["status"] == "ok" and part["tool"] == "get_market_mood" and part["asof"] == "2026-12-17"
    assert part["india_vix"]["level"] == 14.16 and part["india_vix"]["vs_1w_ago"]["direction"] == "falling"
    assert part["india_vix"]["range"]["window_from"] == "2025-12-17"
    assert part["stock_breadth"] == {"up": 1420, "down": 1541, "unchanged": 55, "up_pct": 47.1, "stocks": 3016,
                                     "reading": "mixed"}
    assert part["benchmarks"]["Nifty 50"] == {"close": 25660.25, "change_pct": -0.03}
    assert "method" not in part                       # the tool's prose is not copied


def test_index_valuation_parsed():
    c, r = _client()
    part = mc.parse_valuation(c.index_valuation())
    assert r.tools == [("get_index_valuation", {"indexName": "Nifty 50", "months": 0, "date": "today"})]
    assert part["asof"] == "2026-12-17" and part["index"] == "Nifty 50"
    assert part["pe"]["current"] == 20.9 and part["pe"]["percentile"] == 37.3 and part["pe"]["min_date"] == "2026-10-28"
    assert part["pb"]["current"] == 3.15 and part["div_yield_pct"]["current"] == 1.33
    assert (part["window_from"], part["window_to"], part["trading_days"]) == ("2024-12-18", "2026-12-17", 493)


@pytest.mark.parametrize("reply", [{}, {"date": "2026-12-17"}, {"date": "x", "pe": {"current": 20}},
                                   {"date": "2026-12-17", "pe": {"current": True}}, [], None])
def test_a_valuation_reply_without_pe_or_date_is_refused(reply):
    with pytest.raises(ValueError):
        mc.parse_valuation(reply)


def test_a_mood_reply_without_any_section_is_refused_and_junk_fields_are_left_out():
    with pytest.raises(ValueError):
        mc.parse_mood({"date": "2026-12-17", "method": "x"})
    part = mc.parse_mood({"date": "2026-12-17", "india_vix": {"level": "14", "change_1d_pct": 1},
                          "stock_breadth": {"up": 1, "down": 2, "reading": "very bullish"}})
    assert "india_vix" not in part and part["stock_breadth"] == {"up": 1, "down": 2}


# ---------------------------------------------------------------- the block
def test_build_ok_from_the_recorded_replies_uses_two_calls():
    c, r = _client()
    blk = mc.build(c.call, signal_close="2026-12-17", checked_ist="2026-12-18T10:35:00+05:30")
    assert blk["status"] == "ok" and blk["reason"] is None and blk["calls"] == 2 == MARKET_CONTEXT_MAX_CALLS
    assert [t for t, _ in r.tools] == ["get_index_valuation", "get_market_mood"]
    assert blk["valuation"]["matches_signal_close"] and blk["mood"]["matches_signal_close"]
    assert "mcp.nseindia.in" in blk["source"] and "never a buy / sell rule" in blk["rule"]
    assert mc.status_entry(blk) == {"status": "ok", "error": None, "asof": "2026-12-17", "calls": 2}


def test_a_part_of_another_day_is_shown_with_its_date_and_the_status_says_stale():
    c, _ = _client()
    blk = mc.build(c.call, signal_close="2026-12-18", checked_ist="2026-12-18T18:30:00+05:30")
    assert blk["status"] == "ok" and blk["valuation"]["asof"] == "2026-12-17"
    assert blk["valuation"]["matches_signal_close"] is False
    assert mc.status_entry(blk)["status"] == "stale"


def test_a_failed_call_is_missing_with_its_reason_and_never_raises():
    c, _ = _client(fail={"get_market_mood"})
    blk = mc.build(c.call, signal_close="2026-12-17", checked_ist="t")
    assert blk["status"] == "partial" and blk["valuation"]["status"] == "ok"
    assert blk["mood"] == {"status": "MISSING", "tool": "get_market_mood", "asof": None,
                           "reason": blk["mood"]["reason"]} and "McpError" in blk["mood"]["reason"]
    assert blk["reason"].startswith("mood: get_market_mood failed")
    assert mc.status_entry(blk)["status"] == "failed"

    def boom(tool, args):
        raise McpError("endpoint down")
    blk = mc.build(boom, signal_close="2026-12-17", checked_ist="t")
    assert blk["status"] == "MISSING" and blk["calls"] == 2
    assert "endpoint down" in blk["valuation"]["reason"] and "endpoint down" in blk["mood"]["reason"]


def test_not_asked_is_missing_with_the_reason_and_no_call():
    blk = mc.build(None, signal_close="2026-12-04", checked_ist="t")
    assert blk["status"] == "MISSING" and blk["calls"] == 0
    assert blk["valuation"]["reason"] == blk["mood"]["reason"] == mc.NOT_ASKED
    assert mc.status_entry(blk)["status"] == "disabled"


def test_never_more_than_the_call_budget(monkeypatch):
    monkeypatch.setattr(mc, "MAX_CALLS", 1)
    seen = []
    blk = mc.build(lambda t, a: seen.append(t) or json.loads(json.loads(body(t))["result"]["content"][0]["text"]),
                   signal_close="2026-12-17", checked_ist="t")
    assert seen == ["get_index_valuation"] and blk["calls"] == 1
    assert blk["mood"]["status"] == "MISSING" and "budget" in blk["mood"]["reason"]


# ---------------------------------------------------------------- display only (D82 #12)
def test_no_rule_reads_market_context():
    """Plain-text check: outside its builder, the pipeline hookup, the validator and the publish gate, no engine file
    names market_context - so it can never become a rule or a rank input without this test failing."""
    allowed = {ENGINE / "sources" / "market_context.py", ENGINE / "sources" / "nse_mcp.py", ENGINE / "decision" / "pipeline.py",
               ENGINE / "validate_latest_json.py", ENGINE / "run_daily.py"}
    hits = [p.relative_to(ENGINE).as_posix() for p in ENGINE.rglob("*.py")
            if "tests" not in p.parts and p not in allowed and "market_context" in p.read_text(encoding="utf-8")]
    assert hits == []
    src = (ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert len(re.findall(r"market_context", src.split("def _market_context", 1)[0])) <= 6   # the kwarg + hookup only


# ---------------------------------------------------------------- pipeline hookup
def test_pipeline_hookup_dry_run_style_is_not_asked_and_a_given_caller_is_used(tmp_path):
    import decision_helpers as H
    e = H.env(tmp_path)
    doc = H.run(e)["doc"]                                 # injected reader -> no live call
    assert doc["market_context"]["status"] == "MISSING" and doc["market_context"]["calls"] == 0
    assert doc["pipeline_status"]["sources"]["market_context"]["status"] == "disabled"
    assert not [x for x in v.validate(doc) if "market_context" in x]
    asked = []

    def shifted(tool, args):                          # the recorded reply on the SYNTHETIC calendar (17 -> 4 Dec)
        asked.append(tool)
        return json.loads(json.loads(body(tool))["result"]["content"][0]["text"].replace("2026-12-17", "2026-12-04"))
    doc = H.run(e, market_context_call=shifted)["doc"]
    mcb = doc["market_context"]
    assert mcb["status"] == "ok" and len(asked) == 2 and mcb["signal_close"] == doc["data_asof"] == "2026-12-04"
    assert mcb["valuation"]["matches_signal_close"] and mcb["mood"]["matches_signal_close"]
    assert doc["pipeline_status"]["sources"]["market_context"]["status"] == "ok"
    assert not [x for x in v.validate(doc) if "market_context" in x]
    c, _ = _client()                                  # the real recorded dates are after this SYNTHETIC run's day
    doc = H.run(e, market_context_call=c.call)["doc"]
    assert [x for x in v.validate(doc) if "after the run's day" in x]


def test_a_crashing_caller_never_stops_the_run(tmp_path):
    import decision_helpers as H

    def crash(tool, args):
        raise RuntimeError("bug")
    doc = H.run(H.env(tmp_path), market_context_call=crash)["doc"]
    assert doc["market_context"]["status"] == "MISSING" and "RuntimeError" in doc["market_context"]["reason"]


# ---------------------------------------------------------------- validator, contract, SAMPLE
def _sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_sample_block_passes_the_validator_and_is_labelled_sample():
    d = _sample()
    assert d["market_context"]["source"].startswith("SAMPLE DATA - not real")
    assert d["market_context"]["status"] == "ok"
    assert not [x for x in v.validate(d) if "market_context" in x]


@pytest.mark.parametrize("tamper, word", [
    (lambda m: m.update(source="https://www.nseindia.com/api/x"), "source"),
    (lambda m: m.update(calls=3), "budget"),
    (lambda m: m["mood"].update(tool="get_top_movers"), "tool"),
    (lambda m: m.update(status="partial"), "disagrees"),
    (lambda m: m["valuation"].update(asof="2099-01-01", matches_signal_close=False), "after the run's day"),
    (lambda m: m["valuation"].update(matches_signal_close=False), "matches_signal_close"),
    (lambda m: m.update(mood={"status": "MISSING", "tool": "get_market_mood", "asof": None, "reason": ""},
                        status="partial", reason="x"), "without a reason"),
    (lambda m: m.update(valuation={"status": "MISSING", "tool": "get_index_valuation", "asof": None, "reason": "r"},
                        status="partial", reason=None), "no reason"),
])
def test_the_validator_refuses_a_bad_block(tamper, word):
    d = _sample()
    m = copy.deepcopy(d["market_context"])
    tamper(m)
    d["market_context"] = m
    errs = [x for x in v.validate(d) if "market_context" in x]
    assert errs and any(word in x for x in errs), errs


def test_a_bad_block_is_dropped_at_publish_never_stopping_the_list():
    import run_daily
    d = _sample()
    d["market_context"]["calls"] = 3
    assert run_daily.display_field_of("FAIL market_context.calls 3 outside the budget of 2 (G114)") == "market_context"
    run_daily._drop_display_field(d, "market_context", "test")
    assert "market_context" not in d and d["pipeline_status"]["sources"]["market_context"]["status"] == "failed"


def test_contract_describes_the_block_and_the_market_page_reads_it():
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    p = c["properties"]["market_context"]
    assert "market_context" not in c["required"] and "DISPLAY ONLY" in p["description"]
    assert p["properties"]["calls"]["maximum"] == 2 and p["properties"]["max_calls"] == {"const": 2}
    assert "market_context" in c["x-website-reads"]["Experts & Market"]
    from test_website_v4 import _check
    errors: list = []
    _check(c, _sample(), "$", errors, c)
    assert not [x for x in errors if "market_context" in x], errors[:5]
