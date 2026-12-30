"""BL-2 (D195, D196, D198; G369, G370): the Buy list of every trading day, "New" against the list of the trading day
before, and a Buy that has no "but". The paper portfolio stays weekly and its events stay the same. SYNTHETIC data only."""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

import decision_helpers as H
import run_daily
import validate_latest_json as V
from decision import case_against as ca
from decision import ledger as led
from decision import todays_list as tl

NOON = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)          # Monday morning on Friday's close: a weekly check
SIX = ("RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "NEGATIVE_NEWS", "SECTOR_AGAINST", "MOMENTUM_ONLY")
NEXT5 = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return H.env(tmp_path_factory.mktemp("bl2_env"), now=NOON)


@pytest.fixture(scope="module")
def base(env):
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    assert V.validate(doc, "2.1") == []
    return doc


def midweek(doc):
    """The same day as a list that is not a weekly check (the paper portfolio then buys nothing either)."""
    d = copy.deepcopy(doc)
    d["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] = False
    d["actions"] = [a for a in d["actions"] if a["action"] != "BUY" and a["rule"] not in ("D22a", "D22f")]     # nor the rank exit (audit 1, P3-8)
    return d


def passing(doc):
    """Every stock that passes the hard rules, by rank: the Buy rows and the ones a point against took off."""
    t = doc["todays_list"]
    return [r["symbol"] for r in sorted(t["buy"] + [r for r in t["watch"] if r.get("not_good_enough")], key=lambda r: r["rank"])]


def clear(doc, **over):
    """Inputs of the list under which no point applies to any stock (each test then switches one on)."""
    syms = [w["symbol"] for w in doc["watchlist"]]
    asof = doc["data_asof"]
    sectors = {w["sector"] for w in doc["watchlist"] if w.get("sector")}
    view = {"state": "UP", "kind": "INDEX", "index": "Nifty Test", "basis": "test", "members": None, "close": 110.0,
            "average": 105.0, "average_prev": 100.0, "sessions": 300, "date": asof, "source": "test index", "reason": None}
    stats = {"asof": asof, "source": "market-data store (test)", "atr_cut_pct": 4.0, "atr_n": 100, "atr_reason": None,
             "symbols": {s: {"stretch": {"pct": 2.0, "p95": 11.0, "sma50": 90.0, "n": 1200, "from": "2022-01-03"},
                             "atr": {"atr": 2.0, "pct": 2.0, "close": 100.0},
                             "trend": {"state": "NEUTRAL", "close": 100.0, "sma200": 90.0, "months": 60, "n": 1200}} for s in syms}}
    kw = dict(case_stats=stats, case_events={}, case_sessions=list(NEXT5),
              sector_trends={"asof": asof, "settings": {}, "sectors": {s: dict(view) for s in sectors}})
    kw.update(over)
    return kw


def quality(doc, value=0.5):
    for w in doc["watchlist"]:
        w["components"]["quality_score"] = value
    return doc


def rebuild(doc, **kw):
    t = doc["todays_list"]
    new = tl.build(doc, mode=t["built_by_mode"], finished_ist=t["published_ist"], stock_news=kw.pop("stock_news", doc.get("stock_news")),
                   themes_by_symbol={}, news=t["news_status"], verdict=tl.load_verdict(), **kw)
    out = copy.deepcopy(doc)
    out["todays_list"] = new
    return out


@pytest.fixture()
def clean(base):
    """A valid list on which no point against applies to any stock: every passing stock is a Buy row."""
    d = quality(copy.deepcopy(base))
    d = rebuild(d, **clear(d))
    assert V.validate(d, "2.1") == []
    assert [r["symbol"] for r in d["todays_list"]["buy"]] == passing(base)
    return d


def apply_point(doc, sym, code, kw):
    """Switch one point on for one stock. SECTOR_AGAINST belongs to a sector, so it takes the stock's own sector."""
    if code == "RESULTS_SOON":
        kw["case_events"] = {**kw["case_events"], sym: [{"kind": "RESULTS", "date": NEXT5[2], "source": "NSE Board Meetings feed"}]}
    elif code == "STRETCHED":
        kw["case_stats"]["symbols"][sym]["stretch"].update(pct=14.2)
    elif code == "HIGH_VOLATILITY":
        kw["case_stats"]["symbols"][sym]["atr"].update(pct=5.2, atr=5.2)
    elif code == "NEGATIVE_NEWS":
        doc["stock_news"]["symbols"].setdefault(sym, {"expert_calls": [], "company_news": [], "red_flags": [], "filings": [],
                                                      "news_balance": {}, "counts": {}})
        doc["stock_news"]["symbols"][sym]["company_news"] = [
            {"id": "n1", "category": "RESULTS", "polarity": "NEGATIVE", "rule": "N1", "paper": "ET", "paper_name": "ET", "page": 8,
             "page_label": "p.8", "date": doc["todays_list"]["news_status"]["edition"], "summary": "Profit fell on higher costs."}]
        doc["stock_news"]["symbols"][sym]["news_balance"] = {"POSITIVE": 0, "NEGATIVE": 1, "NEUTRAL": 0}
    elif code == "SECTOR_AGAINST":
        sec = next(w["sector"] for w in doc["watchlist"] if w["symbol"] == sym)
        kw["sector_trends"]["sectors"][sec].update(state="FALLING", close=90.0, average=95.0, average_prev=100.0)
    elif code == "MOMENTUM_ONLY":
        next(w for w in doc["watchlist"] if w["symbol"] == sym)["components"]["quality_score"] = 0
    else:
        raise AssertionError(code)


def with_points(doc, sym, codes):
    d = copy.deepcopy(doc)
    kw = clear(d)
    for c in codes:
        apply_point(d, sym, c, kw)
    return rebuild(d, **kw)


def sectors_to(doc, name):
    for r in doc["watchlist"] + doc["actions"]:
        r["sector"] = name(r["symbol"])


def row_of(doc, sym, where):
    return next((r for r in doc["todays_list"][where] if r["symbol"] == sym), None)


# ================================================================ 1. the list of every trading day (D195)
def test_a_midweek_list_has_buy_rows_and_the_paper_portfolio_line_says_weekly(clean):
    d = midweek(clean)
    d = rebuild(d, **clear(d))
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in clean["todays_list"]["buy"]] and t["buy"]
    assert t["weekly_check"] is False and t["buy_status"] == "OPEN"
    assert "paper portfolio" in t["weekly_check_text"] and "every trading day" in t["weekly_check_text"]
    assert V.validate(d, "2.1") == []


def test_the_old_weekly_code_is_gone_from_the_engine(clean):
    d = midweek(clean)
    d = rebuild(d, **clear(d))
    for doc in (clean, d):
        s = json.dumps(doc["todays_list"])
        assert "NEXT_WEEKLY_CHECK" not in s and "watch_next_weekly_check" not in s and "Monday candidate" not in s
    assert not any(r.startswith("WEEKLY_CHECK:") for r in tl.HARD_RULES) and any(r.startswith("NOT_GOOD_ENOUGH:") for r in tl.HARD_RULES)
    assert "paper portfolio" in tl.WEEKLY_CHECK_RULE and "every trading day" in tl.WEEKLY_CHECK_RULE


def test_no_paper_buy_order_on_a_midweek_close(tmp_path):
    thu = dt.datetime(2026, 12, 3, 20, 10, tzinfo=H.IST)
    e = H.env(tmp_path, now=thu, asof=dt.date(2026, 12, 3))
    r = H.run(e, now=thu, mode="evening", clock=lambda: thu, persist=True)
    doc = r["doc"]
    assert doc["todays_list"]["weekly_check"] is False and doc["todays_list"]["buy"], "Buy rows on a Thursday close"
    assert not [a for a in doc["actions"] if a["action"] == "BUY"]
    assert not [x for x in r["ledger_events"] if x["event"] == "ORDER" and x["side"] == "BUY"]
    assert not [x for x in doc["todays_list"]["buy"] if x.get("paper_ledger_action")]
    assert V.validate(doc, "2.1") == []


# ================================================================ 2. Buy means no "but" (D196)
def test_the_six_points_are_the_registers_six_in_the_fixed_order():
    assert ca.BUY_BLOCKERS == SIX
    checks = [ca.CHECK_OF[c] for c in ca.BUY_BLOCKERS]
    assert checks == sorted(checks) and ca.SETTINGS["stretch_top_share"] == 0.05


@pytest.mark.parametrize("code", SIX)
def test_each_of_the_six_takes_the_buy_away_with_its_reason(clean, code):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = with_points(clean, sym, [code])
    r = row_of(d, sym, "watch")
    assert r is not None and row_of(d, sym, "buy") is None
    assert r["label"] == "WATCH" and r["blocked_by"] == [code]
    assert [set(x) for x in r["not_good_enough"]] == [{"code", "check", "text", "number", "source", "asof"}]
    x = r["not_good_enough"][0]
    assert x["code"] == code and x["check"] == ca.CHECK_OF[code] and x["text"] and x["source"] and x["asof"] and x["number"] is not None
    assert r["reason"].startswith("Not good enough: ") and code in r["reason"]
    assert not {"case_against", "position", "lows_10", "atr14", "nse_tick", "order_helper_skipped", "is_new"} & set(r)
    assert r["sector_trend"]["state"] and r["setup_grade"]["grade"]
    assert d["todays_list"]["counts"]["watch_not_good_enough"] == sum(1 for w in d["todays_list"]["watch"] if w.get("not_good_enough"))
    assert V.validate(d, "2.1") == []


def test_momentum_only_as_the_third_point_still_takes_the_buy_away(clean):
    """The row of a Buy shows two lines; the last check in the order would be missed there (D198 (4))."""
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = copy.deepcopy(clean)
    d["regime"].update(close=round(d["regime"]["ema200"] * 1.01, 2))
    kw = clear(d)
    d["stock_news"]["symbols"].setdefault(sym, {"company_news": [], "red_flags": [], "filings": [], "news_balance": {}, "counts": {}})
    d["stock_news"]["symbols"][sym]["expert_calls"] = [
        {"id": "c1", "call": "SELL", "action": "SELL", "expert": "A Analyst", "firm": "Synth Sec", "paper": "FE", "paper_name": "FE", "page": 5,
         "page_label": "p.5", "date": d["todays_list"]["news_status"]["edition"], "summary": "Sees weak demand.", "target": None, "stop_loss": None,
         "scorecard": None}]
    apply_point(d, sym, "MOMENTUM_ONLY", kw)
    d = rebuild(d, **kw)
    assert row_of(d, sym, "watch")["blocked_by"] == ["MOMENTUM_ONLY"]
    other = d["todays_list"]["buy"][0]                          # a warning that is not one of the six stays a note
    assert [x["code"] for x in other["case_against"]][0] == "REGIME_NEAR"
    assert V.validate(d, "2.1") == []


def test_every_point_that_applied_is_listed_in_the_fixed_order(clean):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = with_points(clean, sym, list(reversed(SIX)))
    r = row_of(d, sym, "watch")
    assert r["blocked_by"] == list(SIX) == [x["code"] for x in r["not_good_enough"]]
    assert V.validate(d, "2.1") == []


def test_a_check_that_could_not_be_made_does_not_block_and_is_named(clean):
    d = copy.deepcopy(clean)
    d = rebuild(d, **clear(d, case_stats=None, case_events=None, case_sessions=None, sector_trends=None))
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in clean["todays_list"]["buy"]]
    for r in t["buy"]:
        assert {"RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "SECTOR_AGAINST"} <= {x["code"] for x in r["case_against_skipped"]}
    assert V.validate(d, "2.1") == []
    # a stock held off by another point keeps the names of its missing checks
    sym = t["buy"][0]["symbol"]
    d2 = copy.deepcopy(d)
    kw = clear(d2, case_stats=None, case_events=None, case_sessions=None, sector_trends=None)
    apply_point(d2, sym, "MOMENTUM_ONLY", kw)
    d2 = rebuild(d2, **kw)
    assert {x["code"] for x in row_of(d2, sym, "watch")["case_against_skipped"]} >= {"STRETCHED", "RESULTS_SOON"}
    assert V.validate(d2, "2.1") == []


def test_the_other_points_stay_notes(clean):
    """EXPERT_SELL, REGIME_NEAR and SECTOR_CROWDED never take a Buy away (D196)."""
    d = copy.deepcopy(clean)
    d["regime"].update(close=round(d["regime"]["ema200"] * 1.01, 2))
    sym = d["todays_list"]["buy"][0]["symbol"]
    sectors_to(d, lambda s: "Capital Goods")
    d["actions"] = [a for a in d["actions"] if a["action"] != "BUY"]         # 17 buys in one sector would pass the limit (audit 1, P3-8)
    d["stock_news"]["symbols"][sym] = {"expert_calls": [
        {"id": "c1", "call": "SELL", "action": "SELL", "expert": None, "firm": None, "paper": "FE", "paper_name": "FE", "page": 5, "page_label": "p.5",
         "date": d["todays_list"]["news_status"]["edition"], "summary": "Weak.", "target": None, "stop_loss": None, "scorecard": None}],
        "company_news": [], "red_flags": [], "filings": [], "news_balance": {}, "counts": {}}
    d = rebuild(d, **clear(d))
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in clean["todays_list"]["buy"]]
    assert [x["code"] for x in t["buy"][0]["case_against"]] == ["EXPERT_SELL", "REGIME_NEAR"]
    assert V.validate(d, "2.1") == []


def test_the_crowded_line_counts_the_buy_rows_that_are_left(clean):
    d = copy.deepcopy(clean)
    syms = [r["symbol"] for r in d["todays_list"]["buy"]]
    sectors_to(d, lambda s: "Chemicals" if s in syms[:4] else "Sector " + s)
    kw = clear(d)
    apply_point(d, syms[0], "STRETCHED", kw)
    out = rebuild(d, **kw)
    lines = {r["symbol"]: [(x["code"], x["number"]) for x in r["case_against"]] for r in out["todays_list"]["buy"]}
    assert all(lines[s] == [("SECTOR_CROWDED", 3)] for s in syms[1:4])
    assert V.validate(out, "2.1") == []
    kw2 = clear(d)
    for s in syms[:2]:
        apply_point(d, s, "STRETCHED", kw2)
    out = rebuild(d, **kw2)                                    # two are left: not crowded any more
    assert all(r["case_against"][0]["code"] == "MARKET_FALL" for r in out["todays_list"]["buy"] if r["sector"] == "Chemicals")
    assert V.validate(out, "2.1") == []


def test_a_fault_of_the_step_never_blocks_and_never_stops_the_list(clean, monkeypatch):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = copy.deepcopy(clean)
    kw = clear(d)
    apply_point(d, sym, "MOMENTUM_ONLY", kw)
    real = ca.case_against_detail
    monkeypatch.setattr(ca, "context", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    out = rebuild(d, **kw)
    assert row_of(out, sym, "buy") and out["todays_list"]["case_against_fault"]["reason"] == "CONTEXT_FAILED"
    assert V.validate(out, "2.1") == []
    monkeypatch.undo()

    def one_row(r, c, max_lines=2):
        if r["symbol"] == sym:
            raise KeyError("boom")
        return real(r, c, max_lines)
    monkeypatch.setattr(ca, "case_against_detail", one_row)
    out = rebuild(d, **kw)
    f = out["todays_list"]["case_against_fault"]
    assert row_of(out, sym, "buy") and f["reason"] == "ROW_FAILED" and f["symbols"] == [sym]
    assert V.validate(out, "2.1") == []


def test_a_row_that_fails_a_hard_rule_keeps_todays_codes_only(clean):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = copy.deepcopy(clean)
    next(w for w in d["watchlist"] if w["symbol"] == sym).update(decision="HOLD", reasons=["BELOW_OWN_EMA200"])
    kw = clear(d)
    apply_point(d, sym, "MOMENTUM_ONLY", kw)
    r = row_of(rebuild(d, **kw), sym, "watch")
    assert r["blocked_by"] == ["BELOW_OWN_EMA200"] and "not_good_enough" not in r and "setup_grade" not in r
    paused = copy.deepcopy(clean)
    paused["paused"] = True
    kw = clear(paused)
    apply_point(paused, sym, "MOMENTUM_ONLY", kw)
    t = rebuild(paused, **kw)["todays_list"]
    assert t["buy"] == [] and t["counts"]["watch_not_good_enough"] == 0 and not any("not_good_enough" in r for r in t["watch"])


def test_nothing_to_buy_is_a_right_answer(clean):
    d = quality(copy.deepcopy(clean), 0)
    d = rebuild(d, **clear(d))
    t = d["todays_list"]
    assert t["buy"] == [] and t["buy_status"] == "OPEN" and t["buy_blocked_reasons"] == [] and t["counts"]["buy"] == 0
    assert t["counts"]["watch_not_good_enough"] == len(clean["todays_list"]["buy"])
    assert V.validate(d, "2.1") == []


# ================================================================ 3. the paper portfolio does not move (D196, D198 (7))
FRIDAY = dt.datetime(2026, 12, 4, 20, 10, tzinfo=H.IST)


def _paper_run(folder, monkeypatch, blockers, mode, now, before=None):
    """One persisted run into its own ledger folder (kept for the next run) -> its result."""
    monkeypatch.setattr(ca, "BUY_BLOCKERS", blockers)
    e = before or H.env(folder, now=FRIDAY, asof=H.ASOF, evening_ran=mode == "evening")
    r = H.run(e, now=now, mode=mode, clock=lambda: now, persist=True)
    if r["ledger_events"]:
        led.Ledger(e["ledger"], allow_synthetic=True).append(r["ledger_events"])
    for rel, obj in r["side_files"].items():
        run_daily._write_json(e["ledger"] / rel, obj)
    return e, r


@pytest.mark.parametrize("mode", ["evening", "morning"])
def test_the_paper_events_are_the_same_with_and_without_the_stricter_rule(tmp_path, monkeypatch, mode):
    """Weekly close, the evening run and the Monday-morning catch-up: every event with its setup-grade tag, and the anchor's
    head hash, byte for byte."""
    now = FRIDAY if mode == "evening" else NOON
    _, a = _paper_run(tmp_path / "with", monkeypatch, SIX, mode, now)
    _, b = _paper_run(tmp_path / "without", monkeypatch, (), mode, now)
    ta, tb = a["doc"]["todays_list"], b["doc"]["todays_list"]
    assert ta["weekly_check"] is True and len(tb["buy"]) > len(ta["buy"]) and ta["counts"]["watch_not_good_enough"]
    text = lambda r: json.dumps(r["ledger_events"], sort_keys=True)      # noqa: E731
    assert text(a) == text(b)
    buys = [x for x in a["ledger_events"] if x["event"] == "ORDER" and x["side"] == "BUY"]
    off = {r["symbol"] for r in ta["watch"] if r.get("not_good_enough")}
    assert buys and all(x.get("setup_grade") for x in buys) and off & {x["symbol"] for x in buys}, "an order of a stock that left the list"
    assert a["doc"]["pipeline_status"]["sources"]["paper_ledger"]["head_sha"] == b["doc"]["pipeline_status"]["sources"]["paper_ledger"]["head_sha"]
    grades = lambda t: {r["symbol"]: r["setup_grade"] for r in t["buy"] + t["watch"] if "setup_grade" in r}    # noqa: E731
    assert grades(ta) == grades(tb)
    assert [r["symbol"] for r in ta["watch"] if r.get("not_good_enough") and r.get("paper_ledger_action")]


# ================================================================ 4. the validator refuses a Buy with a "but"
def _as_a_wrong_engine_would_publish_it(doc, codes, sym, monkeypatch):
    """The list of an engine without the stricter rule: the stock with its points is still a BUY row."""
    d = copy.deepcopy(doc)
    kw = clear(d)
    for c in codes:
        apply_point(d, sym, c, kw)
    with monkeypatch.context() as m:
        m.setattr(ca, "BUY_BLOCKERS", ())
        d = rebuild(d, **kw)
    assert row_of(d, sym, "buy")
    return d


@pytest.mark.parametrize("code", SIX)
def test_the_validator_refuses_a_buy_with_a_point_against_it(clean, code, monkeypatch):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = _as_a_wrong_engine_would_publish_it(clean, [code], sym, monkeypatch)
    row_of(d, sym, "buy")["case_against"] = [{**d["todays_list"]["buy"][1]["case_against"][0],
                                             "number": row_of(d, sym, "buy")["stop_reference"]}]     # its line is hidden
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    errs = [e for e in V.validate(d, "2.1") if "(D196)" in e]
    sector = d["todays_list"]["buy"][0]["sector"]        # a falling sector is a point against every stock in it
    n = sum(1 for r in d["todays_list"]["buy"] if r["sector"] == sector) if code == "SECTOR_AGAINST" else 1
    assert len(errs) == n and all(code in e for e in errs) and sym in errs[0], errs
    assert run_daily.display_field_of(errs[0]) is None, "a core error: the gate must not drop a field and publish"
    left, _ = run_daily.publish_gate(copy.deepcopy(d))
    assert any(code in e and "(D196)" in e for e in left)


def test_the_validator_reads_a_point_from_the_line_alone(clean, monkeypatch):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = _as_a_wrong_engine_would_publish_it(clean, ["STRETCHED"], sym, monkeypatch)
    row_of(d, sym, "buy").pop("setup_grade")
    d["todays_list"]["rules"].pop("setup_grade")
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    assert [e for e in V.validate(d, "2.1") if "STRETCHED" in e and "(D196)" in e]


def _tamper(doc, fn):
    d = copy.deepcopy(doc)
    fn(d["todays_list"])
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    return V.validate(d, "2.1")


def test_the_validator_checks_a_not_good_enough_row(clean):
    sym = clean["todays_list"]["buy"][0]["symbol"]
    d = with_points(clean, sym, SIX)
    off = lambda t: next(r for r in t["watch"] if r["symbol"] == sym)       # noqa: E731
    cases = [
        ("exactly blocked_by", lambda t: off(t)["blocked_by"].pop()),
        ("fixed order", lambda t: (off(t)["not_good_enough"].reverse(), off(t)["blocked_by"].reverse())),
        ("known points", lambda t: (off(t)["not_good_enough"][0].update(code="REGIME_NEAR", check=5), off(t)["blocked_by"].__setitem__(0, "REGIME_NEAR"))),
        ("raw sections show ['MOMENTUM_ONLY']", lambda t: (off(t)["not_good_enough"].pop(), off(t)["blocked_by"].pop())),
        ("without its reasons", lambda t: off(t).pop("not_good_enough")),
        ("needs its check number, text", lambda t: off(t)["not_good_enough"][1].update(source="")),
        ("STRETCHED 3.3 but", lambda t: off(t)["not_good_enough"][1].update(number=3.3)),
        ("HIGH_VOLATILITY 3.3 but", lambda t: off(t)["not_good_enough"][2].update(number=3.3)),
        ("NEGATIVE_NEWS 4 but", lambda t: off(t)["not_good_enough"][3].update(number=4)),
        ("SECTOR_AGAINST -1 but", lambda t: off(t)["not_good_enough"][4].update(number=-1)),
        ("RESULTS_SOON 9 is not", lambda t: off(t)["not_good_enough"][0].update(number=9)),
        ("counts.watch_not_good_enough", lambda t: t["counts"].update(watch_not_good_enough=0)),
    ]
    for words, fn in cases:
        errs = _tamper(d, fn)
        assert any(words in e for e in errs), (words, errs[:4])
        assert any(run_daily.display_field_of(e) is None for e in errs), words
    # a stock that fails a hard rule is never called "not good enough" only
    d2 = copy.deepcopy(d)
    next(w for w in d2["watchlist"] if w["symbol"] == sym)["reasons"] = ["LIQUIDITY_BOTTOM_10PCT"]
    assert any("passes every hard rule" in e for e in V.validate(d2, "2.1"))


def test_a_stock_held_off_by_news_stays_off_when_the_papers_contradict_themselves(clean):
    """The publish gate takes the news out of the file (audit 02-12); it never lifts a row back to BUY."""
    a, b = (clean["todays_list"]["buy"][i]["symbol"] for i in (0, 1))
    d = copy.deepcopy(clean)
    kw = clear(d)
    apply_point(d, a, "NEGATIVE_NEWS", kw)
    for c in ("NEGATIVE_NEWS", "MOMENTUM_ONLY"):
        apply_point(d, b, c, kw)
    d = rebuild(d, **kw)
    assert V.validate(d, "2.1") == []
    d["newspapers"]["papers"][0].update(status="READ", pages_read=0, pages_total=27)
    before = [r["symbol"] for r in d["todays_list"]["buy"]]
    errs, lines = run_daily.publish_gate(d)
    assert errs == [] and any("news_basis" in x for x in lines)
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"]] == before and a not in before
    r = row_of(d, a, "watch")
    assert r["blocked_by"] == ["NEGATIVE_NEWS"] and "could not be trusted" in r["not_good_enough"][0]["text"]
    assert "Profit fell" not in json.dumps(r) and "ET p.8" not in json.dumps(r)
    assert row_of(d, b, "watch")["blocked_by"] == ["NEGATIVE_NEWS", "MOMENTUM_ONLY"] and r["reason"].startswith("Not good enough: ")


def test_a_dropped_display_field_never_brings_a_stock_back(clean):
    """The sector field of one row is broken: the gate drops it everywhere; the stock of the falling sector stays off the list."""
    first = clean["todays_list"]["buy"][0]
    d = with_points(clean, first["symbol"], ["SECTOR_AGAINST"])
    off = [r["symbol"] for r in d["todays_list"]["watch"] if r.get("not_good_enough")]
    before = [r["symbol"] for r in d["todays_list"]["buy"]]
    assert first["symbol"] in off and before
    d["todays_list"]["buy"][0]["sector_trend"]["average_prev"] = 107.0           # state UP on numbers that give FLAT
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    left, lines = run_daily.publish_gate(d)
    assert left == [] and any("sector_trend dropped" in x for x in lines)
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"]] == before and [r["symbol"] for r in t["watch"] if r.get("not_good_enough")] == off


def test_a_falling_sector_hidden_behind_another_state_is_still_refused(clean):
    d = copy.deepcopy(clean)
    d["todays_list"]["buy"][0]["sector_trend"].update(close=90.0, average=95.0, average_prev=100.0)        # says UP
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    left, _ = run_daily.publish_gate(d)
    assert any("SECTOR_AGAINST" in e and "(D196)" in e for e in left)


# ================================================================ 5. "New" against the list of the trading day before (D195)
def _prev(valid_from, signal_close, buy, **kw):
    """The latest.json that was live before a run: its list, already in the BL-2 format."""
    p = {"schema_version": "2.1", "data_asof": signal_close, "todays_list": {
        "asof": signal_close, "signal_close": signal_close, "valid_from": valid_from, "status": "FINAL",
        "buy": [{"symbol": s} for s in buy], "watch": [],
        "previous_list": {"state": "FIRST_LIST", "session": None, "signal_close": None, "status": None, "symbols": [], "note": "x"}}}
    p["todays_list"].update(kw)
    return p


KEYS = {"state", "session", "signal_close", "status", "symbols", "note"}


def test_the_list_of_the_trading_day_before():
    """This list: close of Fri 4 Dec, for Mon 7 Dec. The day before = the list that was for Friday 4 Dec."""
    p = tl.previous_list(_prev("2026-12-04", "2026-12-03", ["B", "A"]), "2026-12-04", "2026-12-07")
    assert p == {"state": "OK", "session": "2026-12-04", "signal_close": "2026-12-03", "status": "FINAL", "symbols": ["A", "B"],
                 "note": "New = not on the list of 2026-12-04."}


@pytest.mark.parametrize("prev", [None, [], "x", {}, {"todays_list": None}, {"todays_list": {"buy": "x", "previous_list": {}}},
                                  {"todays_list_reason": "failed"}])
def test_no_file_or_no_list_is_missing(prev):
    p = tl.previous_list(prev, "2026-12-04", "2026-12-07")
    assert set(p) == KEYS and p["state"] == "MISSING" and p["symbols"] == []
    assert p["note"].startswith("No New marks: the list of the trading day before is missing")


@pytest.mark.parametrize("mark", ["sample", "synthetic"])
def test_a_made_up_file_is_never_the_day_before(mark):
    d = {**_prev("2026-12-04", "2026-12-03", ["A"]), mark: True}
    assert tl.previous_list(d, "2026-12-04", "2026-12-07")["state"] == "MISSING"


def test_an_old_format_list_makes_this_the_first_daily_list():
    d = _prev("2026-12-04", "2026-12-03", ["A"])
    d["todays_list"].pop("previous_list")
    p = tl.previous_list(d, "2026-12-04", "2026-12-07")
    assert p["state"] == "FIRST_LIST" and p["symbols"] == [] and p["note"] == "No New marks: this is the first daily list."


def test_an_older_list_is_missing_and_names_both_dates():
    p = tl.previous_list(_prev("2026-12-02", "2026-12-01", ["A"]), "2026-12-04", "2026-12-07")
    assert p["state"] == "MISSING" and "2026-12-02" in p["note"] and "2026-12-04" in p["note"]
    assert tl.previous_list(_prev("2026-12-04", "2026-12-03", ["A"]), None, None)["state"] == "MISSING"


def test_a_rerun_for_the_same_day_keeps_the_block_of_the_run_before():
    ok = {"state": "OK", "session": "2026-12-04", "signal_close": "2026-12-03", "status": "FINAL", "symbols": ["A"], "note": "New = not on the list of 2026-12-04."}
    for block in (ok, tl.previous_list(None, "2026-12-04", "2026-12-07")):
        got = tl.previous_list(_prev("2026-12-07", "2026-12-04", ["Z"], previous_list=block), "2026-12-04", "2026-12-07")
        assert got == block
    # the run before used an older close (stale data): its day before is not this list's day before
    old = {**ok, "session": "2026-12-03"}
    got = tl.previous_list(_prev("2026-12-07", "2026-12-03", ["Z"], previous_list=old), "2026-12-04", "2026-12-07")
    assert got["state"] == "MISSING"
    # a broken block is never carried over
    for bad in ({**ok, "symbols": None}, {**ok, "state": "FINE"}, {"state": "OK"}, "x"):
        assert tl.previous_list(_prev("2026-12-07", "2026-12-04", ["Z"], previous_list=bad), "2026-12-04", "2026-12-07")["state"] == "MISSING"


def _run_with(clean, buy, state="OK"):
    prev = _prev("2026-12-04", "2026-12-03", buy)
    if state == "FIRST_LIST":
        prev["todays_list"].pop("previous_list")
    d = copy.deepcopy(clean)
    return rebuild(d, prev_doc=prev if state != "MISSING" else None, **clear(d))


def test_the_new_mark_stands_on_the_new_names_only(clean):
    syms = [r["symbol"] for r in clean["todays_list"]["buy"]]
    d = _run_with(clean, syms[2:] + ["GONE"])
    t = d["todays_list"]
    assert [r["symbol"] for r in t["buy"] if r["is_new"]] == syms[:2] and all(isinstance(r["is_new"], bool) for r in t["buy"])
    assert t["counts"]["buy_new"] == 2 and t["previous_list"]["state"] == "OK"
    assert not any("is_new" in r for r in t["watch"])
    assert V.validate(d, "2.1") == []


@pytest.mark.parametrize("state", ["FIRST_LIST", "MISSING"])
def test_no_mark_on_the_first_list_or_when_the_day_before_is_missing(clean, state):
    d = _run_with(clean, ["A"], state)
    t = d["todays_list"]
    assert t["previous_list"]["state"] == state and t["counts"]["buy_new"] is None
    assert not any("is_new" in r for r in t["buy"]) and t["previous_list"]["note"].startswith("No New marks: ")
    assert V.validate(d, "2.1") == []


def test_a_name_the_live_price_guard_took_off_is_not_new_and_counts_again(clean):
    syms = [r["symbol"] for r in clean["todays_list"]["buy"]]
    d = _run_with(clean, syms[1:])
    t = d["todays_list"]
    q = {s: {"ltp": r["close"] * (1.05 if s == syms[0] else 1.001), "prev_close_quote": r["close"], "upper_band": None,
             "quote_ts": "2026-12-07 10:34:00", "error": None, "tool": "cm_get_stock_quote"} for r in t["buy"] for s in [r["symbol"]]}
    from decision import live_quotes
    d["todays_list"] = new = tl.apply_live_guard(d, q, live_quotes.load_cfg(), "2026-12-07T10:35:00+05:30", applies=True)
    assert new["live_guard"]["moved"] == [syms[0]] and "is_new" not in row_of(d, syms[0], "watch")
    assert new["counts"]["buy_new"] == 0 and new["counts"]["watch_not_good_enough"] == 0
    assert V.validate(d, "2.1") == []
    # tomorrow the stock is back: it was not on the Buy list as published, so it is New
    nxt = tl.previous_list({k: v for k, v in d.items() if k != "synthetic"}, "2026-12-07", "2026-12-08")
    assert nxt["state"] == "OK" and syms[0] not in nxt["symbols"] and syms[1] in nxt["symbols"]


def test_the_chain_evening_morning_rerun(tmp_path):
    """Three real runs: Friday's list is live; the evening run, the morning run and a second morning run all compare with it."""
    live = _prev("2026-12-04", "2026-12-03", ["SYN104"])
    e = H.env(tmp_path, now=FRIDAY, asof=H.ASOF)
    want = None
    for mode, now in (("evening", FRIDAY), ("morning", NOON), ("morning", NOON + dt.timedelta(minutes=32))):
        d = H.run(e, now=now, mode=mode, clock=lambda: now, prev_doc=live)["doc"]
        assert V.validate(d, "2.1") == []
        p = d["todays_list"]["previous_list"]
        assert p["state"] == "OK" and p["session"] == "2026-12-04" and p["symbols"] == ["SYN104"]
        assert want in (None, p)
        assert {r["symbol"] for r in d["todays_list"]["buy"] if not r["is_new"]} == {"SYN104"} & {r["symbol"] for r in d["todays_list"]["buy"]}
        want = p
        live = {k: v for k, v in d.items() if k != "synthetic"}


def test_the_validator_and_the_gate_drop_a_wrong_mark_and_publish_the_list(clean):
    syms = [r["symbol"] for r in clean["todays_list"]["buy"]]
    good = _run_with(clean, syms[1:])
    t0 = good["todays_list"]
    cases = [
        ("is_new", lambda t: t["buy"][0].update(is_new=False)),
        ("is_new", lambda t: t["buy"][1].pop("is_new")),
        ("is_new", lambda t: t["watch"][0].update(is_new=True) if t["watch"] else t["buy"][0].pop("is_new")),
        ("buy_new", lambda t: t["counts"].update(buy_new=7)),
        ("previous_list", lambda t: t["previous_list"].update(session="2026-12-03")),
        ("previous_list", lambda t: t["previous_list"].update(state="FINE")),
        ("previous_list", lambda t: t["previous_list"].update(symbols=["B", "A", "A"])),
        ("previous_list", lambda t: t.pop("previous_list")),
        ("previous_list", lambda t: t["previous_list"].update(note="")),
        ("previous_list", lambda t: t.update(previous_list="x")),
    ]
    for words, fn in cases:
        d = copy.deepcopy(good)
        fn(d["todays_list"])
        d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
        errs = V.validate(d, "2.1")
        assert errs and any(words in e for e in errs), (words, errs[:3])
        assert {run_daily.display_field_of(e) for e in errs} == {"new_mark"}, errs[:3]
        left, lines = run_daily.publish_gate(d)
        assert left == [] and any("new_mark" in x for x in lines), (words, left[:3])
        t = d["todays_list"]
        assert t["previous_list"]["state"] == "MISSING" and t["counts"]["buy_new"] is None and not any("is_new" in r for r in t["buy"] + t["watch"])
        assert [r["symbol"] for r in t["buy"]] == [r["symbol"] for r in t0["buy"]]


# ---------------------------------------------------------------- run_daily: the file is read before it is overwritten
def test_run_daily_reads_the_live_file_only_in_a_real_run(tmp_path):
    out = tmp_path / "latest.json"
    assert run_daily.previous_doc(out, dry_run=False) is None                      # no file
    out.write_text("{broken", encoding="utf-8")
    assert run_daily.previous_doc(out, dry_run=False) is None                      # unreadable: never a stopped run
    out.write_text('{"a": 1}', encoding="utf-8")
    assert run_daily.previous_doc(out, dry_run=False) == {"a": 1}
    assert run_daily.previous_doc(out, dry_run=True) is None
    other = tmp_path / "live_latest.json"
    other.write_text('{"a": 1}', encoding="utf-8")
    assert run_daily.previous_doc(other, dry_run=False) is None                    # a check run never compares


def test_run_daily_hands_the_file_to_the_run_before_writing(tmp_path, monkeypatch):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        raise run_daily.prices.StoreError("stop here")
    monkeypatch.setattr(run_daily.pipeline, "run", fake)
    out = tmp_path / "latest.json"
    out.write_text('{"todays_list": {}}', encoding="utf-8")
    assert run_daily.main(["--mode", "morning", "--out", str(out), "--now", "2026-12-07T10:35:00+05:30"]) == 3
    assert seen["prev_doc"] == {"todays_list": {}}


# ================================================================ 6. Buy on a stock he owns: the Python mirror (D197)
VEC = json.loads((H.ENGINE.parent / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("v", VEC["own_stock_buy"], ids=lambda v: v["id"])
def test_own_stock_buy_vectors(v):
    """The same vectors as website/tests/test_wealth_core.mjs: BUY only from HOLD with room, and only when every lot says HOLD."""
    room = None if v["room"] is None else {"state": v["room"]}
    first = [tl.holding_verdict(a, holding_type=v["holding_type"])["verdict"] for a in v["lots"]]
    buy = tl.buy_for_lots(first, room, v.get("checked"))
    assert [tl.holding_verdict(a, holding_type=v["holding_type"], buy=buy)["verdict"] for a in v["lots"]] == v["expect"]["verdicts"]


def test_the_engine_never_asks_for_a_buy_on_an_owned_stock():
    """Holdings never reach the engine: the mirror exists for the shared vectors only."""
    for name in ("todays_list.py", "pipeline.py"):
        src = (H.ENGINE / "decision" / name).read_text(encoding="utf-8")
        assert src.count("buy_for_lots(") == (1 if name == "todays_list.py" else 0)
