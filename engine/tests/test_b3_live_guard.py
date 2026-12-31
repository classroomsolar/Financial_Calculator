"""Batch B3 step L.2: the live-price guard at publish time (engine/decision/todays_list.py guard_eval,
apply_live_guard, publish_guard; engine/decision/live_quotes.py; run_daily.py hook; validator re-derivation).
No network: quotes are injected."""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import live_quotes
from decision import todays_list as tl

NOON = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)          # Monday 10:35 IST, a weekly-check morning list
CHECKED = NOON.isoformat(timespec="seconds")
CFG = live_quotes.load_cfg()
TS = "2026-12-07 10:33:10"                                      # a quote 2 minutes old


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    env = H.env(tmp_path_factory.mktemp("b3_env"), now=NOON)
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    t = doc["todays_list"]
    assert t["buy"] and t["valid_reason"] == "MARKET_HOURS"
    assert V.validate(doc, "2.1") == []
    return doc


def q(ltp, prev=100.0, ts=TS, **kw):
    return {"ltp": ltp, "prev_close_quote": prev, "quote_ts": ts, "upper_band": None, "error": None, **kw}


def quotes_for(doc, moves: dict | None = None, default=101.0):
    """Every BUY row gets a quote whose preClosePrice is its signal close (audit 02-4: before, 100 for every stock);
    moves maps symbol -> live price in % of that close."""
    return {r["symbol"]: q((moves or {}).get(r["symbol"], default) * r["close"] / 100, prev=r["close"])
            for r in doc["todays_list"]["buy"]}


def published(doc, t):
    d = copy.deepcopy(doc)
    d["todays_list"] = t
    return d


# ---------------------------------------------------------------- the config is dated judgement
def test_missing_config_checks_nothing(tmp_path):
    assert live_quotes.load_cfg(tmp_path / "none.json") == {}
    assert tl.guard_eval({"ltp": 110, "prev_close": 100, "quote_ts": TS}, {}, CHECKED)["why"] == "guard settings missing"


def test_config_is_dated_judgement_and_names_the_proven_source():
    assert CFG["basis"] == "judgement" and CFG["as_of"] and CFG["review_by"] > CFG["as_of"]
    assert (CFG["up_move_pct"], CFG["down_move_pct"], CFG["near_upper_band_pct"]) == (3.5, 5.0, 1.0)
    assert CFG["source"]["url"] == "https://mcp.nseindia.in/cmmkt/mcp" and "48222758178" in CFG["source"]["reachable_from_github"]
    assert CFG["upper_band_fields"] == []            # no band field name is invented
    assert CFG["limit_price"]["basis"] == "judgement"


# ---------------------------------------------------------------- the rule on one quote
@pytest.mark.parametrize("ltp,state,code", [
    (101.2, "PASS", None), (103.49, "PASS", None), (103.5, "FAIL", "UP"), (104.1, "FAIL", "UP"),
    (95.01, "PASS", None), (95.0, "FAIL", "DOWN"), (90.0, "FAIL", "DOWN"), (100.0, "PASS", None)])
def test_guard_eval_thresholds(ltp, state, code):
    ev = tl.guard_eval({"ltp": ltp, "prev_close": 100.0, "quote_ts": TS}, CFG, CHECKED)
    assert (ev["state"], ev["code"]) == (state, code)
    assert ev["move_pct"] == round((ltp / 100 - 1) * 100, 2)


def test_guard_eval_words():
    assert tl.guard_eval({"ltp": 104.1, "prev_close": 100, "quote_ts": TS}, CFG, CHECKED)["why"] == \
        "+4.10% since the previous close (limit +3.5%)"
    assert tl.guard_eval({"ltp": 94.8, "prev_close": 100, "quote_ts": TS}, CFG, CHECKED)["why"] == \
        "-5.20% since the previous close (limit -5%)"
    assert tl.guard_eval({"ltp": 100, "prev_close": 100, "quote_ts": TS}, CFG, CHECKED)["why"] == \
        "+0.00% since the previous close (limits +3.5% / -5%)"


def test_upper_band_only_when_the_quote_has_one():
    near = {"ltp": 102.0, "prev_close": 100, "quote_ts": TS, "upper_band": 102.5}
    assert tl.guard_eval(near, CFG, CHECKED)["code"] == "NEAR_UPPER_BAND"
    assert tl.guard_eval({**near, "upper_band": 110.0}, CFG, CHECKED)["state"] == "PASS"
    assert tl.guard_eval({**near, "upper_band": None}, CFG, CHECKED)["state"] == "PASS"


@pytest.mark.parametrize("rec,why", [
    ({"error": "timeout"}, "quote failed"),
    ({"ltp": None, "prev_close": 100, "quote_ts": TS}, "no live price in the quote"),
    ({"ltp": 101, "prev_close": None, "quote_ts": TS}, "no live price in the quote"),
    ({"ltp": 101, "prev_close": 100, "quote_ts": "garbage"}, "quote time not readable"),
    ({"ltp": 101, "prev_close": 100, "quote_ts": "2026-12-04 15:59:59"}, "quote not from today (2026-12-04 15:59:59)"),
    ({"ltp": 101, "prev_close": 100, "quote_ts": "2026-12-07 10:00:00"}, "quote 35 min old (limit 15 min)")])
def test_a_bad_quote_is_not_checked_never_a_crash(rec, why):
    ev = tl.guard_eval(rec, CFG, CHECKED)
    assert ev == {"state": "NOT_CHECKED", "why": why, "move_pct": None, "code": None}


def test_a_nan_quote_is_not_a_live_price():
    """Audit 02-3 (probe 3): a NaN live price said '+nan%, PASS'."""
    for bad in ({"ltp": float("nan"), "prev_close": 100.0}, {"ltp": 101.0, "prev_close": float("inf")}):
        assert tl.guard_eval({**bad, "quote_ts": TS}, CFG, CHECKED)["why"] == "no live price in the quote"
    assert live_quotes.parse_quote({"stock": {"lastTradedPrice": float("nan"), "preClosePrice": 100.0}})["ltp"] is None


def test_expired_thresholds_check_nothing():
    later = dt.datetime(2027, 6, 14, 10, 35, tzinfo=H.IST).isoformat()
    old = {**CFG, "as_of": "2026-12-11", "review_by": "2027-06-11"}          # its dates are renewed in place (P8-1)
    ev = tl.guard_eval({"ltp": 110, "prev_close": 100, "quote_ts": "2027-06-14 10:33:00"}, old, later)
    assert ev["state"] == "NOT_CHECKED" and "out of date since 2027-06-11" in ev["why"]
    assert tl.guard_eval({"ltp": 101, "prev_close": 100, "quote_ts": TS}, {**CFG, "basis": "measured"}, CHECKED)["state"] \
        == "NOT_CHECKED"


# ---------------------------------------------------------------- on the list
def test_a_row_that_moved_too_far_becomes_watch_and_the_file_validates(base):
    first, second = [r["symbol"] for r in base["todays_list"]["buy"][:2]]
    t = tl.apply_live_guard(base, quotes_for(base, {first: 104.0, second: 94.0}), CFG, CHECKED, applies=True)
    lg = t["live_guard"]
    assert lg["status"] == "CHECKED" and lg["moved"] == sorted([first, second])
    assert first not in [r["symbol"] for r in t["buy"]]
    moved = {r["symbol"]: r for r in t["watch"] if tl.PRICE_MOVED_CODE in r["blocked_by"]}
    assert set(moved) == {first, second}
    assert moved[first]["label"] == "WATCH" and moved[first]["blocked_by"] == [tl.PRICE_MOVED_CODE]
    pill = next(p for p in moved[first]["checks"]["pills"] if p["id"] == "LIVE_PRICE")
    assert pill == {"id": "LIVE_PRICE", "state": "FAIL",
                    "text": "Live price guard: +4.00% since the previous close (limit +3.5%) - moved too far, WATCH"}
    for r in t["buy"]:
        assert next(p for p in r["checks"]["pills"] if p["id"] == "LIVE_PRICE")["state"] == "PASS"
        assert r["reasons"][-1]["layer"] == "LIVE_PRICE"
    assert [r["position"] for r in t["buy"]] == list(range(1, len(t["buy"]) + 1))
    assert t["counts"]["buy"] == len(base["todays_list"]["buy"]) - 2 and t["counts"]["watch_price_moved"] == 2
    assert t["list_hash"] == tl.recompute_hash(t) != base["todays_list"]["list_hash"]
    assert t["buy_status"] == "OPEN"                # one row moved: the list is not blocked
    assert V.validate(published(base, t), "2.1") == []


def test_a_failed_quote_is_price_not_checked_and_the_row_stays_buy(base):
    qs = quotes_for(base)
    sym = base["todays_list"]["buy"][0]["symbol"]
    qs[sym] = {"error": "cm_get_stock_quote failed: HttpError"}
    t = tl.apply_live_guard(base, qs, CFG, CHECKED, applies=True)
    assert t["live_guard"]["status"] == "PARTIAL"
    row = next(r for r in t["buy"] if r["symbol"] == sym)
    assert next(p for p in row["checks"]["pills"] if p["id"] == "LIVE_PRICE") == {
        "id": "LIVE_PRICE", "state": "NOT_CHECKED", "text": "Live price guard: price not checked (quote failed)"}
    assert V.validate(published(base, t), "2.1") == []


def test_every_quote_failing_blocks_nothing(base):
    t = tl.apply_live_guard(base, {}, CFG, CHECKED, applies=True)
    assert t["live_guard"]["status"] == "NOT_CHECKED" and len(t["buy"]) == len(base["todays_list"]["buy"])
    assert V.validate(published(base, t), "2.1") == []


def test_prev_close_falls_back_to_the_signal_close(base):
    sym = base["todays_list"]["buy"][0]["symbol"]
    close = base["todays_list"]["buy"][0]["close"]
    qs = quotes_for(base)
    qs[sym] = q(close * 1.01, prev=None)
    t = tl.apply_live_guard(base, qs, CFG, CHECKED, applies=True)
    rec = t["live_guard"]["quotes"][sym]
    assert rec["prev_close"] == close and rec["prev_close_source"].startswith("signal close")
    assert rec["state"] == "PASS"
    assert V.validate(published(base, t), "2.1") == []


def test_a_previous_close_that_differs_from_the_signal_close_is_not_a_buy(base):
    """Audit 02-4: a 1:5 split on the order day. NSE's previous close is already 1/5, the live price moved +1%, but the
    row still shows the old close and stop: WATCH with a plain reason, never '+1.00%, PASS'."""
    r = base["todays_list"]["buy"][0]
    qs = quotes_for(base)
    qs[r["symbol"]] = q(r["close"] / 5 * 1.01, prev=r["close"] / 5)
    t = tl.apply_live_guard(base, qs, CFG, CHECKED, applies=True)
    assert t["live_guard"]["moved"] == [r["symbol"]] and r["symbol"] not in [x["symbol"] for x in t["buy"]]
    w = next(x for x in t["watch"] if x["symbol"] == r["symbol"])
    assert w["blocked_by"] == [tl.PRICE_MOVED_CODE]
    pill = next(p for p in w["checks"]["pills"] if p["id"] == "LIVE_PRICE")
    assert pill["state"] == "FAIL" and "split, bonus or another price change" in pill["text"] and "-80.00%" in pill["text"]
    assert V.validate(published(base, t), "2.1") == []
    # up to 1% is a rounding or a late correction, not another scale
    near = {**qs, r["symbol"]: q(r["close"] * 1.01, prev=r["close"] * 1.009)}
    assert tl.apply_live_guard(base, near, CFG, CHECKED, applies=True)["live_guard"]["moved"] == []
    # the validator compares with the row's close itself: a PASS written on such a quote is refused
    bad = copy.deepcopy(t)
    bad["live_guard"]["quotes"][r["symbol"]].update(state="PASS", why="+1.00% since the previous close (limits +3.5% / -5%)")
    bad["live_guard"]["quotes"][r["symbol"]].pop("signal_close")
    assert any("differ from the rule" in e for e in V.validate(published(base, bad), "2.1"))


def test_publish_guard_paths(base):
    calls = []

    def fetch(symbols, cfg):
        calls.append(list(symbols))
        return {s: v for s, v in quotes_for(base).items() if s in symbols}
    t = tl.publish_guard(base, cfg=CFG, checked_ist=CHECKED, fetch=fetch)
    assert t["live_guard"]["status"] == "CHECKED" and calls == [[r["symbol"] for r in base["todays_list"]["buy"]]]
    dry = tl.publish_guard(base, cfg=CFG, checked_ist=CHECKED, fetch=fetch, dry_run=True)
    assert dry["live_guard"]["status"] == "NOT_APPLICABLE" and "dry run" in dry["live_guard"]["reason"]
    assert dry["buy"] == base["todays_list"]["buy"] and len(calls) == 1
    pre = copy.deepcopy(base)
    pre["todays_list"]["valid_reason"] = "PRE_OPEN"
    out = tl.publish_guard(pre, cfg=CFG, checked_ist="2026-12-07T08:40:00+05:30", fetch=fetch)      # after the open: test_open_check.py
    assert out["live_guard"]["status"] == "NOT_APPLICABLE" and out["live_guard"]["quotes"] == {} and len(calls) == 1

    def boom(symbols, cfg):
        raise RuntimeError("network down")
    err = tl.publish_guard(base, cfg=CFG, checked_ist=CHECKED, fetch=boom)
    assert err["live_guard"]["status"] == "NOT_CHECKED" and "guard error" in err["live_guard"]["reason"]
    assert err["buy"] == base["todays_list"]["buy"]
    for x in (dry, err):
        assert V.validate(published(base, x), "2.1") == []


def test_validator_catches_a_tampered_guard(base):
    sym = base["todays_list"]["buy"][0]["symbol"]
    t = tl.apply_live_guard(base, quotes_for(base, {sym: 104.0}), CFG, CHECKED, applies=True)
    # 1. a FAIL quote rewritten as PASS (row put back into BUY is caught too)
    bad = copy.deepcopy(t)
    bad["live_guard"]["quotes"][sym]["state"] = "PASS"
    assert any("differ from the rule" in e for e in V.validate(published(base, bad), "2.1"))
    # 2. the code without a FAIL quote
    bad = copy.deepcopy(t)
    other = bad["buy"][0]
    bad["live_guard"]["quotes"][other["symbol"]]["ltp"] = 1.5 * other["close"]
    assert any("differ from the rule" in e for e in V.validate(published(base, bad), "2.1"))
    # 3. quotes on a list not published in market hours
    bad = copy.deepcopy(t)
    d = published(base, bad)
    d["todays_list"]["valid_reason"] = "AFTER_CLOSE"
    assert any("market hours" in e for e in V.validate(d, "2.1"))
    # 4. thresholds not labelled judgement
    bad = copy.deepcopy(t)
    bad["live_guard"]["config"]["basis"] = "measured"
    assert any("judgement" in e for e in V.validate(published(base, bad), "2.1"))
    # 5. PRICE_MOVED_TOO_FAR on a list without the guard
    bad = copy.deepcopy(t)
    bad.pop("live_guard")
    assert any("without a live_guard block" in e for e in V.validate(published(base, bad), "2.1"))


def test_guard_pills_match_the_js_vectors():
    vec = json.loads((H.ENGINE.parent / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
    ids = {v["id"] for v in vec["checks_passed"]} | {v["id"] for v in vec["check_inputs"]}
    assert {"CP21", "CP22", "CP23", "CP24", "CI9", "CI10"} <= ids


# ---------------------------------------------------------------- the fetch (no network)
class FakeClient:
    def __init__(self, replies, init_error=None):
        self.replies, self.init_error, self.calls = replies, init_error, []

    def initialize(self):
        if self.init_error:
            raise self.init_error
        return {}

    def call(self, tool, args):
        self.calls.append((tool, args))
        r = self.replies.get(args["symbol"])
        if isinstance(r, Exception):
            raise r
        return r


REPLY = {"updatedAt": "2026-12-07T05:03:26Z", "stock": {
    "symbol": "SYN_A", "series": "EQ", "openPrice": 100.5, "highPrice": 102.0, "lowPrice": 99.0, "preClosePrice": 100.0,
    "lastTradedPrice": 101.2, "change": 1.2, "perChange": 1.2, "latestTimestamp": TS}}


def test_fetch_reads_the_cm_market_quote_and_never_raises():
    from sources import net
    c = FakeClient({"SYN_A": REPLY, "SYN_B": net.HttpError("503")})
    out = live_quotes.fetch(["SYN_A", "SYN_B"], CFG, client=c)
    assert out["SYN_A"] == {"ltp": 101.2, "prev_close_quote": 100.0, "quote_ts": TS, "upper_band": None, "series": "EQ",
                            "error": None}
    assert out["SYN_B"]["error"].startswith("cm_get_stock_quote failed")
    assert c.calls[0] == ("cm_get_stock_quote", {"symbol": "SYN_A"})
    down = live_quotes.fetch(["SYN_A"], CFG, client=FakeClient({}, init_error=OSError("no route")))
    assert down["SYN_A"]["error"].startswith("cm-market MCP not reachable")
    ticks = iter([0, 0, 500, 500])
    late = live_quotes.fetch(["SYN_A", "SYN_B"], CFG, client=FakeClient({"SYN_A": REPLY}), clock=lambda: next(ticks))
    assert late["SYN_B"] == {"error": "time budget used up"}


def test_fetch_uses_only_the_allowed_endpoint():
    src = (H.ENGINE / "decision" / "live_quotes.py").read_text(encoding="utf-8")
    assert "https://mcp.nseindia.in/cmmkt/mcp" in src
    assert "nseindia.com/api" not in src.replace("www.nseindia.com/api is never called", "")
    assert live_quotes.parse_quote({"stock": {"lastTradedPrice": 5, "upperCP": 9}}, ["upperCP"])["upper_band"] == 9.0


def test_run_daily_dry_run_morning_records_the_guard(tmp_path, capsys):
    import run_daily
    out = tmp_path / "l.json"
    assert run_daily.main(["--dry-run", "--mode", "morning", "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    lg = doc["todays_list"]["live_guard"]
    assert lg["status"] == "NOT_APPLICABLE" and "dry run" in lg["reason"] and lg["quotes"] == {}
    assert "live-price guard NOT_APPLICABLE" in capsys.readouterr().out


def test_g176_an_unknown_quote_tool_fails_and_the_two_known_pass(base):
    """G176 (SW-3a): live_guard.quotes[].tool is described in the contract and only the two NSE cm-market MCP tools
    the engine writes are accepted."""
    sym = base["todays_list"]["buy"][0]["symbol"]
    t = tl.apply_live_guard(base, quotes_for(base, {sym: 101.0}), CFG, CHECKED, applies=True)
    assert t["live_guard"]["quotes"][sym]["tool"] in V.LIVE_QUOTE_TOOLS
    for tool in V.LIVE_QUOTE_TOOLS:
        ok = copy.deepcopy(t)
        ok["live_guard"]["quotes"][sym]["tool"] = tool
        assert not any("(G176)" in e for e in V.validate(published(base, ok), "2.1"))
    bad = copy.deepcopy(t)
    bad["live_guard"]["quotes"][sym]["tool"] = "www_nseindia_api"
    assert any("(G176)" in e for e in V.validate(published(base, bad), "2.1"))


def test_g176_the_contract_describes_the_quote_tool():
    import json
    import pathlib
    c = json.loads((pathlib.Path(__file__).resolve().parents[2] / "website" / "data"
                    / "contract_latest_2_1.json").read_text(encoding="utf-8"))
    txt = json.dumps(c)
    assert '"enum": ["cm_get_equity_stocks", "cm_get_stock_quote"]' in txt
    assert "case_against_fault" in txt
