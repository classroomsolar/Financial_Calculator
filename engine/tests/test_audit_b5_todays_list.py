"""Audit batch 5: Today's list (W7) and Claude-free mode (W9). SYNTHETIC data only.

  * the list: BUY rows from the quant rank and the algo engine, WATCH rows with blocking codes, news status,
    confidence, reasons with source and date, the live-price line, the honest backtest-verdict line;
  * HARD RULES (fail closed): a row with a red flag of either level, a liquidity / price-gap / data / demerger gate,
    an ACTIVE algo exit, or under a global block (regime, paused, no-new-buys, stale data, store incomplete) is
    never BUY - checked in the builder AND re-checked by the validator from the raw sections;
  * determinism: the same inputs give a byte-identical list;
  * privacy: nothing about holdings reaches the engine or the file;
  * W9 fault tests: no news-facts folder, an empty one, facts of an older day only, no filings branch, every paper
    FAILED, the official feeds and headline feeds unreachable, an incomplete price store, a failing news layer,
    a failing list builder - the run always ends with a valid file;
  * the shared vectors (website/data/test_vectors.json) give the same answers here as in wealth_core.js.
"""
from __future__ import annotations

import copy
import datetime as dt
import inspect
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import pipeline, synthetic
from decision import todays_list as tl
from redflags import filings as rf_filings
from universe import store

ENGINE = H.ENGINE
REPO = ENGINE.parent
VEC = json.loads((REPO / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
NOON = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)          # Monday 10:35 IST: the normal morning run
EDITION = "2026-12-07"
ALL_OFFICIAL = ("sebi_rss", "rbi_press_releases", "ibbi_public_announcements")


# ---------------------------------------------------------------- helpers
@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return H.env(tmp_path_factory.mktemp("b5_env"), now=NOON)


@pytest.fixture(scope="module")
def base(env):
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    assert V.validate(doc, "2.1") == []
    t = doc["todays_list"]
    assert t["buy"], "the baseline needs BUY rows"
    assert {s for r in t["buy"] for s in r["sources"]} == {"QUANT", "ALGO"}, "the baseline needs both layers"
    return doc


def ok(doc):
    errs = V.validate(doc, require_version="2.1")
    assert not errs, errs[:8]


def rebuild(doc, mode="morning", **kw):
    """Run the pure builder again on a (changed) doc with the news inputs the doc carries."""
    t = doc["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    return tl.build(doc, mode=mode, finished_ist=t["published_ist"], stock_news=doc.get("stock_news"),
                    themes_by_symbol=themes, news=kw.pop("news", t["news_status"]), verdict=tl.load_verdict(), **kw)


def with_list(doc, new):
    d = copy.deepcopy(doc)
    d["todays_list"] = new
    return d


def copy_news(env, tmp_path):
    dst = tmp_path / "news-facts"
    shutil.copytree(env["news"], dst)
    return dict(env, news=dst)


def syms(rows):
    return [r["symbol"] for r in rows]


def pick(doc, source):
    return next(r["symbol"] for r in doc["todays_list"]["buy"] if source in r["sources"])


# ================================================================ 1. the list itself
def test_morning_list_is_final_and_every_row_is_traceable(base):
    t = base["todays_list"]
    assert t["status"] == "FINAL" and t["built_by_mode"] == "morning"
    assert t["signal_close"] == t["asof"] == base["data_asof"]
    assert t["valid_from"] == base["actions_valid_from"]["session_date"] and t["valid_reason"] == "MARKET_HOURS"
    assert t["buy_status"] == "OPEN" and t["buy_blocked_reasons"] == [] and t["buy_blocked_text"] is None
    assert [r["position"] for r in t["buy"]] == list(range(1, len(t["buy"]) + 1))
    rows = {w["symbol"]: w for w in base["watchlist"]}
    for r in t["buy"]:
        assert r["label"] == "BUY" and r["blocked_by"] == [] and r["real_trading_authorized"] is False
        assert r["confidence"]["label"] in ("HIGH", "MEDIUM", "LOW")
        assert r["rank"] == rows[r["symbol"]]["rank"] and r["close_asof"] == base["data_asof"]
        assert r["reason"].startswith("BUY candidate:")
        # source, date, number, rule on every statement (CLAUDE.md rule 2)
        assert r["reasons"] and all(x["rule"] and x["text"] and x["source"] and x["asof"] for x in r["reasons"])
        assert {x["layer"] for x in r["reasons"]} >= {"QUANT"}
        assert r["stop_reference"] == round(r["close"] * (1 - base["sell_rules"]["stop_loss_from_entry_pct"] / 100), 2)
        for a in r["algo"]:
            assert a["status"] == "ACTIVE" and 0 < a["stop_loss"] < a["reference_close"]
    for r in t["watch"]:
        assert r["label"] == "WATCH" and r["blocked_by"] and r["confidence"] is None
        assert r["reason"].startswith("WATCH:") and "blocked by" in r["reason"]
    assert t["counts"]["buy"] == len(t["buy"]) and t["counts"]["watch"] == len(t["watch"])
    assert t["hard_rules_evidence"]["source"] and t["hard_rules_evidence"]["asof"] == base["data_asof"]


def test_quant_rows_are_exactly_the_watchlist_buys_and_algo_rows_have_an_actionable_signal(base):
    t = base["todays_list"]
    quant = {w["symbol"] for w in base["watchlist"] if w["decision"] == "BUY"}
    assert quant == {r["symbol"] for r in t["buy"] if "QUANT" in r["sources"]}
    good = {s["symbol"] for s in base["algo"]["signals"]
            if s["side"] == "BUY" and s["status"] == "ACTIVE" and s["actionable"] and not s["blocked_by"]}
    assert good >= {r["symbol"] for r in t["buy"] if "ALGO" in r["sources"]}
    # every candidate of the raw sections is on one of the two lists - none is dropped
    top_n = base["model"]["top_n"]
    cands = {w["symbol"] for w in base["watchlist"] if isinstance(w["rank"], int) and w["rank"] <= top_n} | \
        {s["symbol"] for s in base["algo"]["signals"] if s["side"] == "BUY" and s["status"] == "ACTIVE"}
    assert cands == set(syms(t["buy"] + t["watch"]))
    # an INFORMATION_ONLY signal alone never makes a candidate
    info_only = {s["symbol"] for s in base["algo"]["signals"] if s["side"] == "BUY" and s["status"] != "ACTIVE"} - cands
    assert not info_only & set(syms(t["buy"] + t["watch"]))


def test_order_quant_rows_by_rank_then_algo_only_rows_by_rank(base):
    t = base["todays_list"]
    q = [r for r in t["buy"] if "QUANT" in r["sources"]]
    a = [r for r in t["buy"] if "QUANT" not in r["sources"]]
    assert t["buy"] == q + a
    assert [r["rank"] for r in q] == sorted(r["rank"] for r in q)
    assert [(r["rank"] is None, r["rank"] or 0, r["symbol"]) for r in a] == \
        sorted((r["rank"] is None, r["rank"] or 0, r["symbol"]) for r in a)
    assert "quant rank" in t["rules"]["order"]


def test_the_list_carries_the_live_price_line_and_the_valid_from_fields(base):
    t = base["todays_list"]
    asof = base["data_asof"]
    assert t["live_price_note"] == (f"Signals use the close of {asof}; prices have moved since - check the live "
                                    "price before ordering.")
    assert t["live_price_note"] in t["note"] and "you decide and place every order yourself" in t["note"]
    v = base["actions_valid_from"]
    assert (t["valid_from"], t["valid_reason"], t["valid_note"]) == (v["session_date"], v["reason"], v["note"])
    bad = with_list(base, {**base["todays_list"], "live_price_note": "Buy now."})
    assert any("live_price_note" in e for e in V.validate(bad, "2.1"))


# ================================================================ 2. hard rules: never BUY (builder + validator)
GATES = [("reasons", "LIQUIDITY_BOTTOM_10PCT"), ("reasons", "LIQUIDITY_DATA_MISSING"), ("reasons", "PRICE_GAPS_IN_LOOKBACK"),
         ("reasons", "STALE_PRICES"), ("reasons", "PRICE_SOURCE_FAILED"), ("reasons", "CORPORATE_ACTIONS_UNVERIFIED"),
         ("reasons", "QUALITY_LISTS_STALE"), ("flags", "DEMERGER_UNADJUSTED_REVIEW 2026-11-02"),
         ("flags", "ADVERSE_EVENT:auditor_resignation"), ("missing", "closes"), ("triage", "pledge_increase"),
         ("decision", "INSUFFICIENT_DATA")]


@pytest.mark.parametrize("where,code", GATES, ids=[c for _, c in GATES])
def test_a_hard_rule_failure_is_never_buy(base, where, code):
    d = copy.deepcopy(base)
    targets = {pick(base, "QUANT"), pick(base, "ALGO")}
    for w in d["watchlist"]:
        if w["symbol"] in targets:                   # the watchlist label is left as it is: the list must refuse it
            if where == "triage":
                w["triage_inputs"] = {**(w.get("triage_inputs") or {}), "red_flags": [code]}
            elif where == "decision":
                w["decision"] = code
            else:
                w[where] = list(w.get(where) or []) + [code]
    new = rebuild(d)
    assert not targets & set(syms(new["buy"]))
    watch = {r["symbol"]: r for r in new["watch"]}
    for s in targets:
        assert watch[s]["blocked_by"] and watch[s]["confidence"] is None and watch[s]["label"] == "WATCH"
    # the validator refuses the ORIGINAL list on the changed sections (it re-checks from the raw sections)
    errs = V.validate(with_list(d, copy.deepcopy(base["todays_list"])), "2.1")
    assert any("todays_list.buy" in e and ("hard-rule gate" in e or "QUANT source" in e) for e in errs), errs[:5]
    # and accepts the rebuilt one as far as the list goes
    assert not [e for e in V._check_todays_list(with_list(d, new), set(), False, False, "RISK_ON")]


@pytest.mark.parametrize("level", ["SUSPECTED", "CONFIRMED", None])
def test_a_red_flag_of_either_level_is_never_buy_even_with_algo_and_positive_news(base, level):
    d = copy.deepcopy(base)
    targets = [pick(base, "QUANT"), pick(base, "ALGO")]
    for s in targets:
        d["red_flags"].append({"symbol": s, "type": "auditor_resignation", **({"level": level} if level else {}),
                               "evidence": [{"source_kind": "newspaper", "source": "SYNTHETIC"}]})
        d["stock_news"]["symbols"][s] = {                       # strong positive news must not help
            "expert_calls": [{"call": "BUY", "scorecard": {"eligible_for_weight": True}, "paper": "FE",
                              "page_label": "p.1", "date": EDITION}] * 3,
            "company_news": [], "news_balance": {"POSITIVE": 5, "NEGATIVE": 0, "NEUTRAL": 0}}
    new = rebuild(d)
    assert not set(targets) & set(syms(new["buy"]))
    w = {r["symbol"]: r for r in new["watch"]}
    for s in targets:
        assert "RED_FLAG_" + (level or "SUSPECTED") in w[s]["blocked_by"]
        assert w[s]["news"]["status"] == "POSITIVE"             # shown as evidence, never a lift into BUY
    flagged = {r["symbol"] for r in d["red_flags"]}
    errs = V._check_todays_list(with_list(d, copy.deepcopy(base["todays_list"])), flagged, False, False, "RISK_ON")
    assert sum("BUY despite a red flag" in e for e in errs) == 2


def test_an_active_algo_exit_signal_keeps_the_stock_out_of_buy(base):
    assert tl.BLOCK_ON_ACTIVE_ALGO_EXIT is True                  # the named conservative default (reported to Sir)
    d = copy.deepcopy(base)
    s = pick(base, "QUANT")
    strat = next(x for x in d["algo"]["strategies"] if x["side"] != "BUY")
    strat["status"] = "ACTIVE"
    d["algo"]["signals"].append({"symbol": s, "strategy": strat["id"], "side": "EXIT", "status": "ACTIVE",
                                 "signal_at": d["data_asof"], "actionable": False, "blocked_by": []})
    new = rebuild(d)
    assert s not in syms(new["buy"])
    assert "ALGO_EXIT_ACTIVE" in next(r for r in new["watch"] if r["symbol"] == s)["blocked_by"]
    errs = V._check_todays_list(with_list(d, copy.deepcopy(base["todays_list"])), set(), False, False, "RISK_ON")
    assert any("ACTIVE algo EXIT" in e for e in errs)


BLOCKS = [
    ({"regime": {"state": "RISK_OFF"}}, "REGIME_RISK_OFF"),
    ({"regime": {"state": "UNKNOWN"}}, "REGIME_UNKNOWN"),
    ({"paused": True}, "PAUSED"),
    ({"freshness": {"no_new_buys": True, "no_new_buys_reasons": ["RED_FLAG_CHECK_INCOMPLETE"]}}, "RED_FLAG_CHECK_INCOMPLETE"),
    ({"freshness": {"no_new_buys": True, "no_new_buys_reasons": ["STORE_INCOMPLETE", "STALE_DATA"], "is_stale": True}},
     "STORE_INCOMPLETE"),
    ({"freshness": {"no_new_buys": True, "no_new_buys_reasons": ["LEDGER_INVALID"]}}, "LEDGER_INVALID"),
    ({"freshness": {"no_new_buys": True, "no_new_buys_reasons": ["QUALITY_LISTS_STALE"]}}, "QUALITY_LISTS_STALE"),
    ({"freshness": {"no_new_buys": True, "no_new_buys_reasons": []}}, "NO_NEW_BUYS"),
    ({"freshness": {"is_stale": True}}, "STALE_DATA"),
    ({"model": {"ranked_count": 5}}, "UNIVERSE_TOO_SMALL"),
]


@pytest.mark.parametrize("change,code", BLOCKS, ids=[c + str(i) for i, (_, c) in enumerate(BLOCKS)])
def test_a_global_block_empties_buy_and_says_why(base, change, code):
    d = copy.deepcopy(base)
    for k, v in change.items():
        d[k] = {**d[k], **v} if isinstance(d.get(k), dict) else v
    new = rebuild(d)
    assert new["buy"] == [] and new["buy_status"] == "BLOCKED" and code in new["buy_blocked_reasons"]
    assert new["buy_blocked_text"].startswith("No new buys today:")
    assert len(new["watch"]) == len(base["todays_list"]["buy"]) + len(base["todays_list"]["watch"])
    assert all(code in r["blocked_by"] and r["confidence"] is None for r in new["watch"])
    # the validator refuses the old list (with its BUY rows) on the blocked sections
    fr = d["freshness"]
    errs = V._check_todays_list(with_list(d, copy.deepcopy(base["todays_list"])), set(), d["paused"] is True,
                                fr.get("no_new_buys") is True, d["regime"]["state"])
    assert any("must give an empty buy list" in e for e in errs), errs[:3]


@pytest.mark.parametrize("store", [{"status": "stale"}, {"status": "failed"},
                                   {"coverage_symbols": 60, "coverage_universe": 142, "coverage_share": 0.4225}])
def test_an_incomplete_price_store_never_carries_a_list_buy(base, store):
    d = copy.deepcopy(base)
    d["pipeline_status"]["sources"]["market_data_store"].update(store)
    new = rebuild(d)
    assert new["buy"] == [] and "STORE_INCOMPLETE" in new["buy_blocked_reasons"]
    # batch 1's cross-check counts the list's BUY rows even when no BUY action or BUY label is left
    bad = with_list(d, copy.deepcopy(base["todays_list"]))
    bad["actions"] = [a for a in bad["actions"] if a["action"] != "BUY"]
    for w in bad["watchlist"]:
        if w["decision"] == "BUY":
            w["decision"] = "HOLD"
    errs = V._check_decision_gaps(bad)
    assert any("price store is not complete" in e and "Today's-list BUY row" in e for e in errs)


def test_decision_gaps_cover_list_rows_for_regime_and_old_data(base):
    bad = copy.deepcopy(base)
    bad["regime"]["state"] = "RISK_OFF"
    assert any("Today's-list BUY row(s) while regime is RISK_OFF" in e for e in V._check_decision_gaps(bad))
    old = copy.deepcopy(base)
    old["freshness"]["expected_session"] = "2026-12-08"
    assert any("Today's-list BUY row(s) on data older" in e for e in V._check_decision_gaps(old))


def test_pipeline_paused_gives_an_empty_buy_list(env):
    doc = H.run(env, now=NOON, model={"paused": True}, clock=lambda: NOON)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert t["buy"] == [] and t["buy_status"] == "BLOCKED" and "PAUSED" in t["buy_blocked_reasons"]
    assert "kill switch" in t["buy_blocked_text"] and t["watch"]


# ================================================================ 3. determinism
def test_same_inputs_give_a_byte_identical_list(env):
    a = H.run(env, now=NOON, clock=lambda: NOON)["doc"]
    b = H.run(env, now=NOON, clock=lambda: NOON)["doc"]
    dump = lambda d: json.dumps(d["todays_list"], sort_keys=True, separators=(",", ":"))   # noqa: E731
    assert dump(a) == dump(b)
    for k in ("stock_news", "experts_themes"):
        assert json.dumps(a[k], sort_keys=True) == json.dumps(b[k], sort_keys=True)
    # a later finish time changes only the publish fields, never the list or its hash
    later = NOON + dt.timedelta(minutes=4)
    c = H.run(env, now=NOON, clock=lambda: later)["doc"]["todays_list"]
    ta = a["todays_list"]
    assert c["list_hash"] == ta["list_hash"] and c["buy"] == ta["buy"] and c["watch"] == ta["watch"]
    assert c["published_ist"] != ta["published_ist"]
    assert ta["list_hash"].startswith("sha256:") and tl.recompute_hash(ta) == ta["list_hash"]
    assert set(ta["list_hash"][7:]) <= set("abcdefghijklmnop")           # never a digit run (privacy pattern)


def test_the_builder_does_not_depend_on_dictionary_or_list_order(base):
    d = copy.deepcopy(base)
    d["watchlist"] = list(reversed(d["watchlist"]))
    d["algo"]["signals"] = list(reversed(d["algo"]["signals"]))
    d["red_flags"] = list(reversed(d["red_flags"]))
    a, b = rebuild(base), rebuild(d)
    assert a["list_hash"] == b["list_hash"] and a["buy"] == b["buy"] and a["watch"] == b["watch"]


# ================================================================ 4. confidence, news status, honest labels
@pytest.mark.parametrize("v", VEC["todays_confidence"], ids=lambda v: v["id"])
def test_confidence_vectors(v):
    c = tl.confidence(v["quant"], v["algo"], v["news"], v["stale"], quant_avoid=v["quant_avoid"])
    assert {k: c[k] for k in ("label", "base", "layers_agree", "downgrades")} == v["expect"]


@pytest.mark.parametrize("v", VEC["news_signal"], ids=lambda v: v["id"])
def test_news_signal_vectors(v):
    assert tl.news_signal(v["row"], v["overall"]) == v["expect"]


def test_news_status_of_a_row_is_one_of_four_and_every_item_is_cited(env, tmp_path):
    e = copy_news(env, tmp_path)
    doc = synthetic.facts_doc(EDITION)
    target = "SYN104"
    s1 = "The company reported higher quarterly profit on better margins."
    doc["items"]["company_news"].append({"id": "ET-p6-news-1", "source": {"paper": "ET", "date": EDITION, "page": 6},
                                         "fact": {"page": 6, "company_text": "x", "ticker_text": None, "category": "RESULTS",
                                                  "sentiment": "POSITIVE", "summary": s1},
                                         "derived": {"resolution": synthetic._res(target, "x")}, "copy_check": synthetic._cc(s1)})
    synthetic.write_facts(e["news"], EDITION, doc)
    out = H.run(e, now=NOON, clock=lambda: NOON)["doc"]
    ok(out)
    t = out["todays_list"]
    row = next(r for r in t["buy"] + t["watch"] if r["symbol"] == target)
    assert row["news"]["status"] == "POSITIVE" and row["news"]["mentions"] == 1
    it = row["news"]["items"][0]
    assert (it["paper"], it["page_label"], it["date"], it["kind"], it["polarity"]) == \
        ("ET", "p.6", EDITION, "COMPANY_NEWS", "POSITIVE")
    assert {r["news"]["status"] for r in t["buy"] + t["watch"]} <= {"POSITIVE", "NEGATIVE", "NEUTRAL"}
    for r in t["buy"] + t["watch"]:
        for i in r["news"]["items"]:
            assert i["paper"] and i["date"] and tl.PAGE_LABEL_RE.fullmatch(i["page_label"])
    # stock_news rows carry the same citation
    sn = out["stock_news"]["symbols"][target]["company_news"][0]
    assert (sn["paper"], sn["page"], sn["page_label"], sn["date"]) == ("ET", 6, "p.6", EDITION)
    # an item whose citation is not complete is never shown as a reason
    bad = copy.deepcopy(out)
    next(r for r in bad["todays_list"]["buy"] + bad["todays_list"]["watch"] if r["symbol"] == target)["news"]["items"][0]["page_label"] = None
    bad["todays_list"]["list_hash"] = tl.recompute_hash(bad["todays_list"])
    assert any("needs paper, page label" in x for x in V.validate(bad, "2.1"))


def test_an_expert_buy_call_counts_only_with_scorecard_weight_and_a_sell_call_always_counts():
    row = {"expert_calls": [{"call": "BUY", "scorecard": None}], "news_balance": {}}
    assert tl.news_score(row)["expert_buy_counted"] == 0 and tl.news_score(row)["expert_buy_shown"] == 1
    assert tl.news_signal(row, "READ") == "NEUTRAL"
    row["expert_calls"][0]["scorecard"] = {"eligible_for_weight": True}
    assert tl.news_signal(row, "READ") == "POSITIVE"
    assert tl.news_signal({"expert_calls": [{"call": "REDUCE"}], "news_balance": {}}, "PARTIAL") == "NEGATIVE"
    view = tl._news_view({"expert_calls": [{"call": "BUY", "expert": "A", "paper": "FE", "page_label": "p.1",
                                            "date": EDITION}], "news_balance": {}}, [], "NEUTRAL", EDITION)
    assert view["items"][0]["counted"] is False and view["items"][0]["rule"] == "D18"


def test_text_route_items_are_cited_as_sections_and_marked_pages_as_pages():
    from news import stock_layer
    doc = synthetic.facts_doc(EDITION)
    doc["papers"][3].update(status="PARTIAL", partial_reasons=["TEXT_ROUTE"], note="text route (Drive file over 10 MB)")
    news = doc["items"]["company_news"][0]                       # BS p4 -> a text section without a marker
    news["source"]["unit"] = "text_section"
    layer = stock_layer.build([doc], [{"symbol": "SYN033", "company_name": "x"}], None, asof=EDITION, red_flag_rows=[])
    assert layer["symbols"]["SYN033"]["company_news"][0]["page_label"] == "sec.4"
    news["source"]["printed_page"] = 12                          # Drive's own page marker (batch 4)
    layer = stock_layer.build([doc], [{"symbol": "SYN033", "company_name": "x"}], None, asof=EDITION, red_flag_rows=[])
    assert layer["symbols"]["SYN033"]["company_news"][0]["page_label"] == "p.12"


def test_unresolved_red_flags_are_shown_but_never_attached_to_a_symbol(base):
    d = copy.deepcopy(base)
    row = base["todays_list"]["buy"][0]
    d["red_flags_unresolved"] = [{"company_text": row["name"], "type": "fraud_or_forensic", "would_be_level": "CONFIRMED",
                                  "papers": ["ET"], "refs": [f"ET {EDITION} p.3"]}]
    d["red_flags_unresolved_total"] = 1
    new = rebuild(d)
    assert new["buy"][0]["symbol"] == row["symbol"] and new["buy"][0]["blocked_by"] == []
    assert new["unresolved_red_flags"]["shown"] == 1 and new["unresolved_red_flags"]["total"] == 1
    assert "never attached to a symbol" in new["unresolved_red_flags"]["note"]
    assert row["name"] not in json.dumps(new["buy"][0]["news"]) and "fraud" not in json.dumps(new["buy"][0])


def test_honest_labels_come_from_the_dated_verdict_file_and_never_claim_an_edge(base, tmp_path):
    cfg = json.loads(tl.VERDICT_FILE.read_text(encoding="utf-8"))
    m = cfg["rank_model"]
    h = base["todays_list"]["honesty"]
    line = h["rank_model"]["line"]
    assert h["rank_model"]["available"] is True and h["rank_model"]["verdict"] == m["verdict"] == "FAIL"
    assert "FAIL on criteria C1, C2, C3 over 3.98 years" in line
    for x in (m["window_from"], m["window_to"], str(m["model_return_pct_per_year_after_tax"]),
              str(m["benchmark_return_pct_per_year"]), m["audit"], m["reading"]):
        assert x in line
    assert m["report"] in h["rank_model"]["source"] and h["rank_model"]["asof"] == m["window_to"]
    assert "not proof of an edge" in h["algo"]["line"] and "15-55%" in h["algo"]["line"]
    assert "not a probability of profit" in h["confidence"]
    # no row and no rule text claims a proven or measured edge
    text = json.dumps(base["todays_list"]).lower()
    for claim in ("measured edge", "proven", "guarantee", "will rise", "sure "):
        assert claim not in text, claim
    for r in base["todays_list"]["buy"]:
        for x in r["reasons"]:
            if x["layer"] == "ALGO":
                assert "not proof of an edge" in x["text"]
    assert "agreement count, not a probability" in base["todays_list"]["rules"]["confidence"]
    # numbers are never typed: a missing or changed file changes the line
    assert tl.honesty_block(None)["rank_model"] == {
        "available": False, "source": "engine/config/backtest_verdict.json", "asof": None,
        "line": tl.honesty_block(None)["rank_model"]["line"]}
    assert "not available" in tl.honesty_block(None)["rank_model"]["line"]
    assert tl.load_verdict(tmp_path / "nope.json") is None
    other = copy.deepcopy(cfg)
    other["rank_model"].update(verdict="PASS", failed_criteria=["-"], model_return_pct_per_year_after_tax=1.5)
    alt = tl.honesty_block(other)["rank_model"]["line"]
    assert "PASS over 3.98 years" in alt and "1.5% a year" in alt and "9.22" not in alt


def test_a_run_without_the_verdict_file_says_not_available(env, tmp_path):
    doc = H.run(env, now=NOON, clock=lambda: NOON, verdict_file=tmp_path / "missing.json")["doc"]
    ok(doc)
    h = doc["todays_list"]["honesty"]["rank_model"]
    assert h["available"] is False and "not available" in h["line"] and "9.22" not in h["line"]


def _avoid_rows(doc, t):
    """Symbols whose only passing source is ALGO while the rank model labels them AVOID."""
    rows = {w["symbol"]: w for w in doc["watchlist"]}
    return [r for r in t["buy"] + t["watch"] if r["sources"] == ["ALGO"] and rows[r["symbol"]]["decision"] == "AVOID"]


def test_an_algo_signal_on_a_rank_model_avoid_stock_is_watch_not_buy(base):
    """Lead's review of batch 5: two layers that contradict each other are 'in doubt' = WATCH (fail closed)."""
    assert tl.ALGO_ONLY_AVOID_IS_WATCH is True                   # the named conservative default (reported to Sir)
    t = base["todays_list"]
    rows = {w["symbol"]: w for w in base["watchlist"]}
    hold = base["model"]["hold_rank"]
    assert t["rules"]["algo_only_avoid_is_watch"] is True
    assert any(x.startswith("QUANT_AVOID:") for x in t["rules"]["hard_rules"])
    assert "QUANT_AVOID" in t["rules"]["never"] and "QUANT_AVOID" in t["rules"]["buy_sources"][1]
    avoid = _avoid_rows(base, t)
    assert avoid, "the baseline needs an algo-only candidate whose quant label is AVOID"
    for r in avoid:
        assert r in t["watch"] and r["label"] == "WATCH" and r["confidence"] is None
        assert "QUANT_AVOID" in r["blocked_by"] and rows[r["symbol"]]["rank"] > hold
        strat = r["algo"][0]["strategy"]
        say = (f"ACTIVE algo BUY signal {strat}" + (f" +{len(r['algo']) - 1} more" if len(r["algo"]) > 1 else "")
               + f", but the rank model labels the stock AVOID (rank {r['rank']}, worse than the hold rank {hold}): "
               "shown for information, not a BUY candidate")
        assert r["reason"].startswith("WATCH: " + say) and r["reason"].endswith("blocked by " + ", ".join(r["blocked_by"]) + ".")
        first = r["reasons"][0]
        assert first["layer"] == "QUANT" and first["text"] == say + "." and first["rule"].startswith("QUANT_AVOID")
        assert first["source"] and first["asof"]
    assert t["counts"]["watch_quant_avoid"] == sum(1 for r in t["watch"] if "QUANT_AVOID" in r["blocked_by"]) == len(avoid)
    # no BUY row is labelled AVOID by the rank model, and no BUY row carries the old downgrade
    for r in t["buy"]:
        assert rows[r["symbol"]]["decision"] in ("BUY", "HOLD")
        assert "QUANT_AVOID" not in r["confidence"]["downgrades"]
    # an algo-only row whose quant label is HOLD (rank between the buy band and the hold rank) stays a BUY candidate
    d = copy.deepcopy(base)
    sym = avoid[0]["symbol"]
    mine = next(x for x in d["watchlist"] if x["symbol"] == sym)
    other = next(x for x in d["watchlist"] if x["rank"] == hold)             # the two rows swap rank and label
    other.update(decision="AVOID", rank=mine["rank"])
    mine.update(decision="HOLD", rank=hold)
    t2 = rebuild(d)
    row = next(x for x in t2["buy"] if x["symbol"] == sym)
    assert row["sources"] == ["ALGO"] and row["decision"] == "HOLD" and row["blocked_by"] == []
    assert row["confidence"]["label"] == "MEDIUM" and row["confidence"]["downgrades"] == []
    assert row is t2["buy"][-1] and t2["counts"]["buy_algo_only"] == 1          # after every QUANT row
    assert t2["counts"]["watch_quant_avoid"] == len(_avoid_rows(d, t2)) >= len(avoid) - 1
    ok(with_list(d, t2))


def test_the_earlier_behaviour_is_one_switch_away_and_the_file_says_which_rule_it_applied(base, monkeypatch):
    monkeypatch.setattr(tl, "ALGO_ONLY_AVOID_IS_WATCH", False)
    assert tl.DOWNGRADE_WHEN_QUANT_AVOID is True
    t = rebuild(base)
    assert t["rules"]["algo_only_avoid_is_watch"] is False
    assert not any(x.startswith("QUANT_AVOID:") for x in t["rules"]["hard_rules"])
    avoid = _avoid_rows(base, t)
    assert avoid and all(r in t["buy"] for r in avoid) and t["counts"]["watch_quant_avoid"] == 0
    for r in avoid:
        assert "QUANT_AVOID" in r["confidence"]["downgrades"] and r["confidence"]["label"] != "HIGH"
    ok(with_list(base, t))                       # the validator checks the rows against the rule the file states
    assert t["list_hash"] != base["todays_list"]["list_hash"]    # the rule is part of the hashed content
    # ... so a file that claims the fail-closed rule but breaks it is refused
    lie = copy.deepcopy(t)
    lie["rules"]["algo_only_avoid_is_watch"] = True
    lie["list_hash"] = tl.recompute_hash(lie)
    errs = V.validate(with_list(base, lie), "2.1")
    assert sum("BUY although the rank model labels the stock AVOID" in e for e in errs) == len(avoid), errs[:4]


def test_validator_refuses_a_broken_quant_avoid_rule(base):
    t0 = base["todays_list"]
    i = next(i for i, r in enumerate(t0["watch"]) if r["blocked_by"] == ["QUANT_AVOID"])
    sym = t0["watch"][i]["symbol"]

    def lift(t):                                 # the row moved into BUY with a tidy confidence label
        r = t["watch"].pop(i)
        r.update(label="BUY", blocked_by=[], position=len(t["buy"]) + 1,
                 confidence=tl.confidence(False, True, r["news"]["status"], False))
        t["buy"].append(r)
        t["counts"].update(buy=len(t["buy"]), watch=len(t["watch"]), watch_quant_avoid=t["counts"]["watch_quant_avoid"] - 1)
    errs = _tamper(base, lift)
    assert any(sym in e and "BUY although the rank model labels the stock AVOID" in e for e in errs), errs[:4]
    # the code dropped from a WATCH row, the code on a row it does not belong to, the rule field removed, a wrong count
    errs = _tamper(base, lambda t: t["watch"][i].update(blocked_by=["ALGO_NOT_ACTIONABLE"]))
    assert any("must carry QUANT_AVOID" in e for e in errs), errs[:4]
    other = next(j for j, r in enumerate(t0["watch"]) if "QUANT_AVOID" not in r["blocked_by"])
    errs = _tamper(base, lambda t: t["watch"][other]["blocked_by"].append("QUANT_AVOID"))
    assert any("QUANT_AVOID needs" in e for e in errs), errs[:4]
    errs = _tamper(base, lambda t: t["rules"].pop("algo_only_avoid_is_watch"))
    assert any("algo_only_avoid_is_watch must be true or false" in e for e in errs), errs[:4]
    errs = _tamper(base, lambda t: t["rules"].update(algo_only_avoid_is_watch=False))
    assert any("QUANT_AVOID needs" in e for e in errs), errs[:4]
    errs = _tamper(base, lambda t: t["counts"].update(watch_quant_avoid=0))
    assert any("watch_quant_avoid" in e for e in errs), errs[:4]


def test_an_algo_only_row_the_rank_model_cannot_rank_stays_watch(base):
    """Unranked (INSUFFICIENT_DATA) or not in the universe: WATCH by its own gate, never QUANT_AVOID, never BUY."""
    d = copy.deepcopy(base)
    r = next(x for x in d["todays_list"]["watch"] if x["blocked_by"] == ["QUANT_AVOID"])
    w = next(x for x in d["watchlist"] if x["symbol"] == r["symbol"])
    w.update(rank=None, decision="INSUFFICIENT_DATA", reasons=["COMPLETENESS_GATE"])
    t = rebuild(d)
    row = next(x for x in t["watch"] if x["symbol"] == r["symbol"])
    assert row["blocked_by"] == ["COMPLETENESS_GATE", "INSUFFICIENT_DATA"] and row["confidence"] is None
    assert row["sources"] == ["ALGO"] and "Not ranked by the quant model" in row["reasons"][0]["text"]
    ok(with_list(d, t))
    # unranked but labelled AVOID (the liquidity screen): its own gate AND the code, never BUY
    w.update(decision="AVOID", reasons=["LIQUIDITY_BOTTOM_10PCT"])
    t = rebuild(d)
    row = next(x for x in t["watch"] if x["symbol"] == r["symbol"])
    assert row["blocked_by"] == ["LIQUIDITY_BOTTOM_10PCT", "QUANT_AVOID"] and "(not ranked)" in row["reason"]
    ok(with_list(d, t))
    d["watchlist"] = [x for x in d["watchlist"] if x["symbol"] != r["symbol"]]
    row = next(x for x in rebuild(d)["watch"] if x["symbol"] == r["symbol"])
    assert row["blocked_by"] == ["NOT_IN_UNIVERSE"] and row["rank"] is None


# ================================================================ 5. validator: a tampered list is refused
def _tamper(doc, fn, rehash=True):
    d = copy.deepcopy(doc)
    fn(d["todays_list"])
    if rehash:
        d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    return V.validate(d, "2.1")


def test_validator_catches_a_tampered_list(base):
    t0 = base["todays_list"]
    flip = "LOW" if t0["buy"][0]["confidence"]["label"] != "LOW" else "HIGH"
    cases = [
        (lambda t: t["buy"][0]["confidence"].update(label=flip), "confidence"),
        (lambda t: t.update(status="FINAL", built_by_mode="evening"), "FINAL only"),
        (lambda t: t["buy"].reverse(), "order"),
        (lambda t: t["buy"].pop(0), "on neither list"),
        (lambda t: t["buy"].append(dict(t["watch"][0], label="BUY", blocked_by=[], position=len(t["buy"]) + 1)), "todays_list.buy"),
        (lambda t: t["watch"][0].update(blocked_by=[]), "WATCH row needs"),
        (lambda t: t["buy"][0]["news"].update(status="POSITIVE"), "news status"),
        (lambda t: t["buy"][0].update(rank=1 if t["buy"][0]["rank"] != 1 else 2), "watchlist rank"),
        (lambda t: t["buy"][0]["reasons"][0].pop("source"), "every reason needs"),
        (lambda t: t.update(signal_close="2026-12-03"), "signal_close"),
        (lambda t: t.update(valid_from="2026-12-31"), "actions_valid_from"),
        (lambda t: t["counts"].update(buy=0), "counts"),
        (lambda t: t.update(buy_status="BLOCKED"), "buy_blocked_reasons"),
        (lambda t: t["news_status"].update(overall="MISSING"), "news"),
        (lambda t: t["buy"].insert(1, copy.deepcopy(t["buy"][0])), "more than once"),
    ]
    for fn, needle in cases:
        errs = _tamper(base, fn)
        assert any(needle in e for e in errs), (needle, errs[:4])
    assert any("list_hash" in e for e in _tamper(base, lambda t: t["buy"][0].update(score=1.0), rehash=False))
    # an ALGO source without an actionable ACTIVE BUY signal
    quant_only = next(i for i, r in enumerate(t0["buy"]) if r["sources"] == ["QUANT"])
    errs = _tamper(base, lambda t: t["buy"][quant_only].update(sources=["QUANT", "ALGO"]))
    assert any("ALGO source" in e for e in errs)


def test_contract_has_the_sections_as_optional_and_the_generator_is_up_to_date(base):
    c = json.loads(V.CONTRACT.read_text(encoding="utf-8"))
    for k in ("todays_list", "stock_news", "experts_themes"):
        assert k in c["properties"] and k not in c["required"]          # additive: schema stays 2.1
        assert k + "_reason" in c["properties"]
    assert c["x-website-reads"]["Today"][0] == "todays_list"
    assert "experts_themes" in c["x-website-reads"]["Experts & Market"]
    assert "stock_news" in c["x-website-reads"]["Stock detail"]
    r = subprocess.run([sys.executable, str(REPO / "website" / "tests" / "make_contract_sections.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    # the contract refuses a wrong shape
    import jsonschema_lite
    bad = copy.deepcopy(base)
    bad["todays_list"]["buy"][0]["confidence"]["label"] = "CERTAIN"
    bad["todays_list"]["watch"][0]["confidence"] = {"label": "HIGH"}
    errs = jsonschema_lite.check(bad, c)
    assert any("CERTAIN" in e for e in errs) and any("watch[0].confidence" in e for e in errs)


def test_a_file_without_the_list_is_still_valid_and_the_pass_line_names_the_list(base, tmp_path, capsys):
    old = {k: v for k, v in base.items() if k not in ("todays_list", "stock_news", "experts_themes")}
    for k in ("news_layer", "todays_list"):
        old["pipeline_status"]["sources"].pop(k, None)
    assert V.validate(old, "2.1") == []                                  # a file written before batch 5
    p = tmp_path / "a.json"
    p.write_text(json.dumps(old), encoding="utf-8")
    assert V.main(["--require", "2.1", str(p)]) == 0
    assert "contract OK, todays_list not in this file" in capsys.readouterr().out
    p.write_text(json.dumps(base), encoding="utf-8")
    assert V.main(["--require", "2.1", str(p)]) == 0
    t = base["todays_list"]
    assert f"todays_list FINAL: {len(t['buy'])} BUY, {len(t['watch'])} WATCH, news PARTIAL" in capsys.readouterr().out


def test_the_real_file_on_main_still_validates():
    doc = json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))
    assert V.validate(doc, "2.1") == []


def test_new_sections_keep_summaries_to_40_words(base):
    d = copy.deepcopy(base)
    sym = next(iter(d["stock_news"]["symbols"]))
    d["stock_news"]["symbols"][sym]["expert_calls"].append(
        {"call": "BUY", "paper": "MAG1", "page": 3, "page_label": "p.3", "date": EDITION, "summary": "word " * 45})
    errs = V.validate(d, "2.1")
    assert any("longer than 40 words" in e for e in errs)
    assert not any("MAG1" in e for e in errs)                            # extra sources are allowed here


# ================================================================ 6. privacy: nothing about holdings reaches the engine
def test_no_holdings_or_profile_ever_reach_the_engine_or_the_file(base):
    params = set(inspect.signature(pipeline.run).parameters) | set(inspect.signature(tl.build).parameters)
    assert not {p for p in params if any(w in p.lower() for w in ("holding", "portfolio", "profile", "position"))}
    errs = []
    V._walk(base["todays_list"], ".todays_list", errs)
    V._walk(base["stock_news"], ".stock_news", errs)
    V._walk(base["experts_themes"], ".experts_themes", errs)
    assert errs == []
    # the browser-side block is a description of rules, not data
    bs = base["todays_list"]["browser_side"]
    assert set(bs) == {"computed", "inputs", "rules"} and "never leaves" in bs["computed"]
    # a private key anywhere in the list is refused
    bad = copy.deepcopy(base)
    bad["todays_list"]["buy"][0]["quantity"] = 10
    bad["todays_list"]["my_holdings"] = []
    out = V.validate(bad, "2.1")
    assert any("private key 'quantity'" in e for e in out) and any("private key 'my_holdings'" in e for e in out)
    # the pipeline never calls the vector-only mirrors, and the list module reads no file but the verdict file
    src = (ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    for fn in ("holding_verdict", "algo_position_alerts", "news_position_alerts"):
        assert fn not in src
    mod = (ENGINE / "decision" / "todays_list.py").read_text(encoding="utf-8")
    assert mod.count("read_text(") == 1 and "open(" not in mod and "holdings.csv" not in mod.split('"""', 2)[2]


@pytest.mark.parametrize("v", VEC["holding_verdict"], ids=lambda v: v["id"])
def test_holding_verdict_vectors(v):
    r = tl.holding_verdict(v["alerts"], holding_type=v["holding_type"], ranked=v["ranked"], stale=v["stale"],
                           news_missing=v["news_missing"], trail_partial=v["trail_partial"])
    assert (r["verdict"], r["confidence"]["label"], r["confidence"]["downgrades"], r["rules"], r["basis"]) == \
        tuple(v["expect"][k] for k in ("verdict", "confidence", "downgrades", "rules", "basis"))


def test_holding_verdict_is_sell_only_for_sirs_rules():
    """Fault 1 of the W7 branch: RANK_EXIT pending and TRIM were treated as hard sells."""
    sells = {v["id"] for v in VEC["holding_verdict"] if v["expect"]["verdict"] == "SELL"}
    for v in VEC["holding_verdict"]:
        codes = {a["code"] for a in v["alerts"]}
        if v["id"] in sells:
            assert codes & set(tl.SELL_RULE_CODES) or any(a.get("algo_position") is True for a in v["alerts"]), v["id"]
    assert tl.SELL_RULE_CODES == ("STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "RED_FLAG_CONFIRMED", "RANK_EXIT")
    assert "TRIM" not in tl.SELL_RULE_CODES and "RANK_EXIT_PENDING" not in tl.SELL_RULE_CODES
    # every single alert that is not one of the rules can never give SELL, whatever severity it claims
    for code in ("TRIM", "RANK_EXIT_PENDING", "RED_FLAG_SUSPECTED", "RANK_EXIT_DELAYED_FOR_LTCG", "NEWS_NEGATIVE",
                 "TRIAGE_REVIEW", "ALGO_EXIT", "ALGO_STOPPED", "PROFIT_ALERT", "NEEDS_DATA", "ANYTHING"):
        for sev in ("SELL", "TRIM", "WATCH", "INFO"):
            assert tl.holding_verdict([{"code": code, "rule": "x", "severity": sev}])["verdict"] != "SELL", (code, sev)


@pytest.mark.parametrize("v", VEC["algo_position_alerts"], ids=lambda v: v["id"])
def test_algo_position_alert_vectors(v):
    got = [[a["code"], a["severity"], a["algo_position"]] for a in tl.algo_position_alerts(v["position"], v["algo"], v["asof"])]
    assert got == v["expect"]


@pytest.mark.parametrize("v", VEC["news_position_alerts"], ids=lambda v: v["id"])
def test_news_position_alert_vectors(v):
    assert [[a["code"], a["severity"]] for a in tl.news_position_alerts(v["symbol"], v["stock_news"])] == v["expect"]


# ================================================================ 7. W9 Claude-free mode: fault tests
def _claude_free_checks(doc, *, reader_published, buys=True):
    ok(doc)
    t = doc["todays_list"]
    ns = t["news_status"]
    assert ns["overall"] == "MISSING" and ns["reader_published"] is reader_published
    assert ns["note"].startswith("News MISSING:") and "NEWS_MISSING" in ns["note"]
    assert "quant rank and the algo engine only" in ns["note"]
    for r in t["buy"] + t["watch"]:
        assert r["news"]["status"] == "MISSING" and "could not be checked" in r["news"]["note"]
    if buys:
        assert t["buy"], "quant + algo must still give BUY rows without news"
        assert {s for r in t["buy"] for s in r["sources"]} == {"QUANT", "ALGO"}
        for r in t["buy"]:
            assert "NEWS_MISSING" in r["confidence"]["downgrades"]
            assert tl.LEVELS.index(r["confidence"]["label"]) < tl.LEVELS.index(r["confidence"]["base"]) or \
                r["confidence"]["base"] == "LOW"                          # one step down, never below LOW
        assert t["counts"]["confidence"]["HIGH"] <= sum(1 for r in t["buy"] if len(r["sources"]) == 2)
    assert doc["stock_news"]["status"] == "MISSING" and doc["experts_themes"]["status"] == "MISSING"
    assert doc["pipeline_status"]["sources"]["news_layer"]["state"] == "MISSING"
    assert doc["market_outlook"] is None and doc["market_outlook_reason"]
    return t


def test_w9_no_news_facts_folder_is_claude_free_and_still_lists(env, base):
    doc = H.run(env, now=NOON, news=False, clock=lambda: NOON, filings_dir=None)["doc"]
    t = _claude_free_checks(doc, reader_published=False)
    ns = t["news_status"]
    assert ns["claude_free"] is True and ns["filings_published"] is False and ns["filings_state"] == "MISSING"
    assert "NSE filing facts are MISSING today" in ns["note"]
    src = {s["source"]: s["status"] for s in ns["sources"]}
    assert src == {"FE": "MISSING", "ET": "MISSING", "Mint": "MISSING", "BS": "MISSING", "NSE_FILINGS": "MISSING",
                   "OFFICIAL_RED_FLAGS": "READ", "HEADLINES": "MISSING"}
    assert t["status"] == "FINAL"
    # the same stocks as with news, except the ones only a NEWSPAPER red flag had kept out
    with_news = set(syms(base["todays_list"]["buy"]))
    assert with_news <= set(syms(t["buy"]))
    # the same quant ranks: news never moves a rank here
    assert {r["symbol"]: r["rank"] for r in base["todays_list"]["buy"]}.items() <= \
        {r["symbol"]: r["rank"] for r in t["buy"]}.items()
    # confidence is one step lower than with news, row by row
    conf = {r["symbol"]: r["confidence"] for r in t["buy"]}
    for r in base["todays_list"]["buy"]:
        if r["news"]["status"] == "NEUTRAL":
            was, now_ = tl.LEVELS.index(r["confidence"]["label"]), tl.LEVELS.index(conf[r["symbol"]]["label"])
            assert now_ == max(0, was - 1)


def test_w9_an_empty_news_facts_folder(env, tmp_path):
    empty = tmp_path / "news-facts"
    empty.mkdir()
    doc = H.run(dict(env, news=empty), now=NOON, clock=lambda: NOON)["doc"]
    t = _claude_free_checks(doc, reader_published=False)
    # only the OFFICIAL red flags are left per stock: no newspaper item of any kind
    assert all(r["expert_calls"] == [] and r["company_news"] == [] and r["red_flags"]
               for r in doc["stock_news"]["symbols"].values())
    assert doc["experts_themes"]["experts"] == [] and doc["experts_themes"]["themes"] == []
    assert all(p["status"] == "NOT_RUN" for p in doc["newspapers"]["papers"])
    assert t["news_status"]["claude_free"] is True


def test_w9_a_facts_file_with_no_item_is_read_news_not_missing_news(env, tmp_path):
    e = copy_news(env, tmp_path)
    synthetic.write_facts(e["news"], EDITION, synthetic.facts_doc(EDITION, with_items=False))
    doc = H.run(e, now=NOON, clock=lambda: NOON)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert t["news_status"]["overall"] == "PARTIAL" and t["news_status"]["reader_published"] is True
    assert all(r["news"]["status"] in ("NEUTRAL", "POSITIVE", "NEGATIVE") for r in t["buy"] + t["watch"])
    assert not any("NEWS_MISSING" in r["confidence"]["downgrades"] for r in t["buy"])


def test_w9_facts_of_an_older_day_only(env, tmp_path):
    e = copy_news(env, tmp_path)
    shutil.rmtree(e["news"] / EDITION)
    doc = H.run(e, now=NOON, clock=lambda: NOON)["doc"]
    t = _claude_free_checks(doc, reader_published=False)
    older = (dt.date.fromisoformat(EDITION) - dt.timedelta(days=6)).isoformat()
    # earlier items are still shown, each with its own date - but today's news is MISSING, not "no news"
    assert doc["stock_news"]["sessions"] == [older] and doc["stock_news"]["edition"] == EDITION
    call = doc["stock_news"]["symbols"]["SYN095"]["expert_calls"][0]
    assert call["date"] == older and call["paper"] == "FE" and call["page_label"] == "p.4"
    assert t["news_status"]["edition"] == EDITION and EDITION in t["news_status"]["note"]
    row = next((r for r in t["buy"] + t["watch"] if r["symbol"] == "SYN095"), None)
    if row is not None:
        assert row["news"]["status"] == "MISSING" and row["news"]["items"][0]["date"] == older
        assert "Earlier items are shown with their dates" in row["news"]["note"]


def test_w9_every_paper_failed_is_news_missing_but_not_claude_free(env, tmp_path):
    e = copy_news(env, tmp_path)
    doc = synthetic.facts_doc(EDITION, with_items=False)
    for p in doc["papers"]:
        p.update(status="FAILED", pages_read=0, pages_unreadable=p["pages_total"], note="unreadable (SYNTHETIC)")
    doc["status"] = "FAILED"
    synthetic.write_facts(e["news"], EDITION, doc)
    out = H.run(e, now=NOON, clock=lambda: NOON)["doc"]
    t = _claude_free_checks(out, reader_published=True)
    ns = t["news_status"]
    assert ns["claude_free"] is False                         # the reader ran; it could read nothing
    assert "no paper could be read" in ns["note"] and "FE FAILED" in ns["note"]
    assert {s["source"]: (s["status"], s["reader_status"]) for s in ns["sources"] if s["kind"] == "paper"} == \
        {p: ("MISSING", "FAILED") for p in ("FE", "ET", "Mint", "BS")}
    # the validator refuses a list that calls a FAILED paper read
    bad = copy.deepcopy(out)
    bad["todays_list"]["news_status"]["sources"][0]["status"] = "READ"
    assert any("a FAILED or unread paper is MISSING" in x for x in V.validate(bad, "2.1"))


def _filings_dir(tmp: Path, day: str, items: list) -> Path:
    root = tmp / "filings-facts"
    doc = rf_filings.build_doc(day, items, {"Announcements": "ok"}, dt.datetime.fromisoformat(day + "T10:20:00+05:30"))
    p = rf_filings.file_path(root, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_w9_no_filings_branch_is_a_status_and_a_filing_fact_blocks_a_buy(env, base, tmp_path):
    src = {s["source"]: s for s in base["todays_list"]["news_status"]["sources"]}
    assert src["NSE_FILINGS"]["status"] == "MISSING" and base["todays_list"]["news_status"]["filings_published"] is False
    assert base["todays_list"]["news_status"]["claude_free"] is False            # the papers were read
    assert base["pipeline_status"]["sources"]["red_flags_nse_filings_facts"]["state"] == "MISSING"
    target = base["todays_list"]["buy"][0]["symbol"]
    root = _filings_dir(tmp_path, EDITION, [{
        "symbol": target, "company": "Synthetic", "type": "auditor_resignation",
        "title": "Resignation of statutory auditor", "link": "https://nsearchives.nseindia.com/corporate/x.pdf",
        "published_ist": EDITION + "T09:00:00+05:30",
        "summary": "The statutory auditor resigned, the company told the exchange.", "source": "NSE-RSS Announcements"}])
    doc = H.run(env, now=NOON, clock=lambda: NOON, filings_dir=root)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert {s["source"]: s["status"] for s in t["news_status"]["sources"]}["NSE_FILINGS"] == "READ"
    assert t["news_status"]["filings_published"] is True and "NSE filing facts" not in t["news_status"]["note"]
    assert target not in syms(t["buy"])
    assert any(r["symbol"] == target and any(b.startswith("RED_FLAG_") for b in r["blocked_by"]) for r in t["watch"])
    assert doc["stock_news"]["symbols"][target]["filings"][0]["link"].startswith("https://nsearchives.nseindia.com/")


def test_w9_feeds_unreachable_with_no_paper_blocks_buys_and_says_why(env):
    """Net off: SEBI, RBI, IBBI and the headline feeds do not answer AND no paper was read -> S7."""
    doc = H.run(env, now=NOON, news=False, fail=ALL_OFFICIAL, clock=lambda: NOON, filings_dir=None)["doc"]
    t = _claude_free_checks(doc, reader_published=False, buys=False)
    assert t["buy"] == [] and t["buy_status"] == "BLOCKED"
    assert t["buy_blocked_reasons"] == ["RED_FLAG_CHECK_INCOMPLETE"]
    assert "red-flag check is incomplete" in t["buy_blocked_text"]
    assert all("RED_FLAG_CHECK_INCOMPLETE" in r["blocked_by"] for r in t["watch"]) and len(t["watch"]) >= 20
    src = {s["source"]: s["status"] for s in t["news_status"]["sources"]}
    assert src["OFFICIAL_RED_FLAGS"] == "MISSING" and src["HEADLINES"] == "MISSING"
    assert doc["pipeline_status"]["sources"]["news_feeds"]["status"] == "failed"


def test_w9_feeds_unreachable_but_papers_read_still_lists(env):
    doc = H.run(env, now=NOON, fail=ALL_OFFICIAL, clock=lambda: NOON)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert t["buy"] and t["buy_status"] == "OPEN"                 # S7 needs BOTH to fail
    assert {s["source"]: s["status"] for s in t["news_status"]["sources"]}["OFFICIAL_RED_FLAGS"] == "MISSING"


def test_w9_store_incomplete_gives_no_buy_rows_and_the_reason(env, tmp_path):
    dst = tmp_path / "store"
    shutil.copytree(env["store"], dst)
    names = sorted(p.name for p in (dst / "raw").iterdir())
    asof = H.ASOF.isoformat()
    cols = {"raw": store.RAW_COLUMNS, "adj": store.ADJ_COLUMNS}
    for name in names[::5] + names[1::5]:                         # 40% of the symbols lose the last bar
        for sub in ("raw", "adj"):
            p = dst / sub / name
            if p.exists():
                bars = [b for b in store.read_bars(p) if b["date"] != asof]
                store.write_gz(p, store.to_csv_bytes(bars, cols[sub]))
    doc = H.run(dict(env, store=dst), now=NOON, clock=lambda: NOON)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert t["buy"] == [] and t["buy_status"] == "BLOCKED"
    assert "STORE_INCOMPLETE" in t["buy_blocked_reasons"] and "STALE_DATA" in t["buy_blocked_reasons"]
    assert "price store is not complete" in t["buy_blocked_text"]
    assert t["watch"] and all("STORE_INCOMPLETE" in r["blocked_by"] for r in t["watch"])


def test_w9_algo_stats_missing_gives_a_quant_only_list(env, tmp_path):
    doc = H.run(env, now=NOON, clock=lambda: NOON, algo_stats_file=tmp_path / "no_stats.json")["doc"]
    ok(doc)
    assert doc["algo"]["status"] == "NOT_AVAILABLE"
    t = doc["todays_list"]
    assert t["buy"] and all(r["sources"] == ["QUANT"] and r["algo"] == [] for r in t["buy"])


def test_w9_news_layer_failure_is_a_status_and_the_list_is_built_without_news(env, monkeypatch):
    from news import stock_layer

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(stock_layer, "build", boom)
    doc = H.run(env, now=NOON, clock=lambda: NOON)["doc"]
    ok(doc)
    assert "stock_news" not in doc and "experts_themes" not in doc
    assert "news layer failed" in doc["stock_news_reason"] and doc["experts_themes_reason"] == doc["stock_news_reason"]
    assert doc["pipeline_status"]["sources"]["news_layer"]["status"] == "failed"
    t = doc["todays_list"]
    assert t["news_status"]["layer"] == "FAILED" and t["news_status"]["overall"] == "PARTIAL"   # the papers WERE read
    assert t["buy"] and all(r["news"]["status"] == "MISSING" and "NEWS_MISSING" in r["confidence"]["downgrades"]
                            for r in t["buy"])
    assert "news layer failed" in t["news_status"]["note"]


def test_w9_a_failing_list_builder_never_stops_the_run(env, monkeypatch):
    def boom(*a, **k):
        raise ValueError("synthetic list failure")
    monkeypatch.setattr(tl, "build", boom)
    doc = H.run(env, now=NOON, clock=lambda: NOON)["doc"]
    ok(doc)
    assert "todays_list" not in doc and "synthetic list failure" in doc["todays_list_reason"]
    st = doc["pipeline_status"]["sources"]["todays_list"]
    assert st["status"] == "failed" and "ValueError" in st["error"]
    assert doc["stock_news"]["status"] == "OK"                    # the other sections are unchanged


def test_evening_run_is_provisional_and_carries_the_edition_forward(env):
    eve = dt.datetime(2026, 12, 7, 20, 10, tzinfo=H.IST)
    doc = H.run(env, now=eve, mode="evening", clock=lambda: eve)["doc"]
    ok(doc)
    t = doc["todays_list"]
    assert t["status"] == "PROVISIONAL" and t["built_by_mode"] == "evening"
    assert doc["stock_news"]["status"] == "CARRIED_FORWARD" and doc["stock_news"]["edition"] == EDITION
    assert "PROVISIONAL: the morning run replaces it" in t["note"]
    assert doc["pipeline_status"]["sources"]["todays_list"]["state"] == "PROVISIONAL"


def test_dry_run_cli_names_the_list_and_runs_claude_free(tmp_path, capsys):
    import run_daily
    out = tmp_path / "latest.json"
    rc = run_daily.main(["--dry-run", "--mode", "morning", "--now", NOON.isoformat(), "--out", str(out)])
    text = capsys.readouterr().out
    assert rc == 0 and "todays_list FINAL (morning): BUY " in text
    last = text.strip().splitlines()[-1]
    assert last.startswith("PASS ") and "schema 2.1" in last and "contract OK, todays_list FINAL: " in last
    # Claude-free: an empty news-facts folder (inside the temporary folder, as a dry run requires)
    empty = tmp_path / "nf"
    empty.mkdir()
    out2 = tmp_path / "latest_free.json"
    rc = run_daily.main(["--dry-run", "--mode", "morning", "--now", NOON.isoformat(), "--news-facts", str(empty),
                         "--out", str(out2)])
    text = capsys.readouterr().out
    assert rc == 0 and "news MISSING" in text and "| CLAUDE-FREE" in text
    assert text.strip().splitlines()[-1].endswith("news MISSING")
    doc = json.loads(out2.read_text(encoding="utf-8"))
    assert doc["todays_list"]["buy"] and doc["todays_list"]["news_status"]["claude_free"] is True
    # a dry run still refuses a filings folder outside the temporary folder
    rc = run_daily.main(["--dry-run", "--filings-facts", str(REPO / ".data" / "filings-facts"), "--out", str(out)])
    assert rc == 2 and "REFUSED" in capsys.readouterr().out


def test_news_status_function_covers_every_source_state():
    papers = {"date": EDITION, "papers": [{"paper": p, "name": p, "status": s, "pages_read": 1, "pages_total": 2}
                                          for p, s in (("FE", "READ"), ("ET", "PARTIAL"), ("Mint", "FAILED"), ("BS", "NOT_RUN"))]}
    facts = {"extra_sources": [{"paper": "MAG1", "name": "A magazine", "status": "READ"}]}
    ns = tl.news_status(papers, facts, {"state": "STALE"}, {"status": "failed"}, {"status": "ok"})
    assert ns["overall"] == "PARTIAL" and ns["layer"] == "OK" and ns["reader_published"] is True
    got = {s["source"]: (s["kind"], s["status"]) for s in ns["sources"]}
    assert got == {"FE": ("paper", "READ"), "ET": ("paper", "PARTIAL"), "Mint": ("paper", "MISSING"),
                   "BS": ("paper", "MISSING"), "MAG1": ("magazine", "READ"), "NSE_FILINGS": ("filings", "MISSING"),
                   "OFFICIAL_RED_FLAGS": ("official", "MISSING"), "HEADLINES": ("headlines", "READ")}
    assert "Mint FAILED" in ns["note"] and "from an earlier day" in ns["note"] and ns["filings_state"] == "STALE"
    allread = {"date": EDITION, "papers": [{"paper": p, "status": "READ"} for p in ("FE", "ET", "Mint", "BS")]}
    assert tl.news_status(allread, {}, {"state": "OK"}, {"status": "ok"})["overall"] == "READ"
    none = tl.news_status(None, None, None, None)
    assert none["overall"] == "MISSING" and none["claude_free"] is True
    assert tl.news_effective({"overall": "READ", "layer": "FAILED"}) == "MISSING"
    assert tl.news_effective({"overall": "PARTIAL", "layer": "OK"}) == "PARTIAL"


# ================================================================ 8. website (static checks; the browser check runs it)
SITE = REPO / "website"
INDEX = (SITE / "index.html").read_text(encoding="utf-8")
APP = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
CORE = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
GLOSSARY = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]


def _js_map(name):
    import re
    block = re.search(r"var " + name + r" = \{([^}]*)\}", APP).group(1)
    return dict(re.findall(r"'?([A-Z0-9_:]+)'?:\s*'([a-z0-9_]+)'", block))


def _code_term(code):
    exact, prefix = _js_map("CODE_TERM"), _js_map("CODE_PREFIX_TERM")
    return exact.get(code) or next((t for p, t in prefix.items() if code.startswith(p)), None)


def test_todays_list_is_the_first_card_of_the_today_page():
    today = INDEX[INDEX.index('id="page-today"'):INDEX.index('id="page-portfolio"')]
    assert today.index('id="todaysList"') < today.index('id="todayKpis"') < today.index('id="actions"')
    assert today.index('id="tlBuy"') < today.index('id="tlWatchBox"') < today.index('id="tlOwn"') < today.index('id="tlHonesty"')
    assert 'id="learn-todays-list"' in INDEX and 'id="exEngine"' in INDEX and 'id="exThemes"' in INDEX
    assert 'id="headlines"' in INDEX                                     # PR #22 headline card is still there
    assert "renderTodaysList(pf);" in APP.split("function renderToday() {")[1].split("\n  }\n")[0]


def test_a_real_file_without_the_list_says_not_published_and_never_shows_sample():
    fn = APP.split("function renderTodaysList(pf) {")[1].split("\n  }\n")[0]
    missing = fn.split("if (!t) {")[1].split("return;")[0]
    assert "Today\\'s list not published yet." in missing and "T.why" in missing and "todays_list_not_published" in missing
    assert "S.sample" not in fn                                         # the list card never reads the SAMPLE file itself
    assert "var T = sec('todays_list'), t = T.v;" in fn                 # sec(): real file only once it has loaded (WEB-05)
    import re
    sections = re.findall(r"'([a-z_]+)'", re.search(r"var SECTIONS_21 = \[([^\]]*)\]", APP).group(1))
    assert sections[:3] == ["todays_list", "stock_news", "experts_themes"]


def test_holdings_verdicts_are_worked_out_in_the_browser_only():
    hv = APP.split("function holdingVerdicts(pf, t) {")[1].split("\n  }\n")[0]
    for call in ("W.holdingVerdict(alerts", "W.algoPositionAlerts(h, algo, asof)", "W.newsPositionAlerts(h.id, sn)",
                 "W.demergerAlert(h, it.row)", "W.triageAlert(it.tri)", "it.alerts.slice()"):
        assert call in hv, call
    # the D22 rules are not written a second time: the alerts come from computePortfolio -> W.sellAlerts
    assert "W.sellAlerts(h, it.row, it.close" in APP and "stop_loss_from_entry_pct" not in hv
    for fn in ("function todaysConfidence(", "function newsSignal(", "function holdingVerdict(", "function algoPositionAlerts(",
               "function newsPositionAlerts(", "function demergerAlert(", "function triageAlert(", "function positionSizeHint("):
        assert fn in CORE, fn
    assert "var SELL_RULE_CODES = { STOP_LOSS_ENTRY: 1, STOP_LOSS_TRAIL: 1, RED_FLAG_CONFIRMED: 1, RANK_EXIT: 1 };" in CORE
    assert set(tl.SELL_RULE_CODES) == {"STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "RED_FLAG_CONFIRMED", "RANK_EXIT"}
    # no new network call, no storage: the only reads stay the same-origin data files
    assert "fetch(" not in CORE and APP.count("fetch(") == 2
    import re
    urls = set(re.findall(r"get(?:Json|Text)\('([^']+)'", APP))
    assert urls and all(u.startswith("data/") for u in urls), urls
    for bad in ("localStorage", "sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest", "WebSocket"):
        assert bad not in APP and bad not in CORE, bad


def test_no_order_button_and_no_broker_link_on_the_site():
    import re
    card = INDEX[INDEX.index('id="todaysList"'):INDEX.index('id="todayKpis"')]
    assert "<button" not in card and "<form" not in card and "<input" not in card and "http" not in card
    for text in (INDEX, APP, CORE):
        assert not re.search(r"kite\.|zerodha|groww|upstox|angelone\.in|smallcase|basket order|place_order|placeOrder", text, re.I)
    fn = APP.split("function renderTodaysList(pf) {")[1].split("\n  }\n")[0]
    assert set(re.findall(r'data-scroll="([a-zA-Z]+)"', fn)) == {"tlBuyHead", "tlWatchBox", "tlOwnHead", "tlHonesty"}   # only "go to" buttons
    assert "The site places no order." in fn and "you decide and place every order yourself" in fn


def test_every_code_and_label_of_the_list_has_a_glossary_entry(base):
    codes = set(tl.LIQUIDITY_GATES) | set(tl.DATA_GATES) | set(tl.BLOCK_TEXT) | {
        "RED_FLAG_SUSPECTED", "RED_FLAG_CONFIRMED", "NOT_IN_UNIVERSE", "INSUFFICIENT_DATA", "ALGO_EXIT_ACTIVE",
        "DEMERGER_UNADJUSTED_REVIEW", "QUANT_NOT_BUY", "ALGO_NOT_ACTIONABLE", "BELOW_OWN_EMA200", "NEWS_VETO_REVIEW_REQUIRED"}
    codes |= {c for r in base["todays_list"]["watch"] for c in r["blocked_by"]}
    for c in sorted(codes):
        k = _code_term(c)
        assert k and k in GLOSSARY, f"{c}: no glossary entry behind its chip"
    for name, keys in (("CONF_TERM", tl.LEVELS), ("NEWS_TERM", tl.NEWS_STATES + ("READ", "PARTIAL")),
                       ("VERDICT_TERM", ("SELL", "TRIM", "WATCH", "HOLD", "NOT_RATED")), ("TLSTATUS_TERM", ("FINAL", "PROVISIONAL")),
                       ("LAYER_TERM", ("QUANT", "ALGO")),
                       ("DOWN_TERM", ("DATA_STALE", "NEWS_MISSING", "NEWS_NEGATIVE", "QUANT_AVOID", "TRAIL_PARTLY_CHECKED"))):
        m = _js_map(name)
        for k in keys:
            assert m.get(k) in GLOSSARY, f"{name}.{k}"
    alerts = _js_map("ALERT_TERM")
    for c in tl.ALGO_SELL_CODES + ("ALGO_EXIT_INFO", "NEWS_NEGATIVE", "DEMERGER_CHECK", "TRIAGE_REVIEW", "PRICE_MISSING"):
        assert alerts.get(c) in GLOSSARY, c
    for term in ("todays_list", "todays_list_not_published", "todays_buy", "todays_watch", "todays_your_stocks", "live_price_note",
                 "buy_blocked", "claude_free_mode", "backtest_verdict_line", "algo_active_honest", "hard_rules_passed",
                 "entry_reference", "stop_reference", "position_size_hint", "list_hash", "news_citation", "news_not_counted",
                 "algo_strategy_column", "stock_news", "experts_vs_engine", "theme_mention", "todays_sources"):
        assert term in GLOSSARY and (f"'{term}'" in APP or f'data-term="{term}"' in INDEX), term
    # honest wording in the glossary too: confidence is not a forecast, ACTIVE is not proof
    assert "not a chance of profit" in GLOSSARY["confidence_label"]["plain"]
    assert "not proof of an edge" in GLOSSARY["algo_active_honest"]["plain"]
    assert "never SELL" in GLOSSARY["verdict_trim"]["definition"] or "Never a full sale" in GLOSSARY["verdict_trim"]["plain"]
    # the glossary never types the backtest numbers (they come from the dated file through latest.json)
    for k in ("backtest_verdict_line", "algo_active_honest"):
        blob = json.dumps(GLOSSARY[k])
        assert "9.22" not in blob and "10.45" not in blob and "15-55" not in blob, k


def test_the_page_shows_the_two_kinds_of_row_apart_and_explains_quant_avoid():
    """Lead's review of batch 5, change 2: separate groups with their own help; Learn text matches the rule."""
    js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for term, text in (("todays_group_rank", "Rank model candidates"),
                       ("todays_group_algo_only", "Algo signal only (rank model: "),
                       ("todays_group_watch_avoid", "Algo signals on stocks the rank model labels AVOID (information only)")):
        assert term in GLOSSARY and f"'{term}', '{text}" in js, term
    assert "(hon.algo || {}).line" in js                         # the honesty sentence comes from the file, not typed
    assert not re.search(r"15-55|15 ?% ?to ?55", js)
    assert _code_term("QUANT_AVOID") == "code_quant_avoid" and "conf_quant_avoid" in GLOSSARY
    assert "hold rank" in GLOSSARY["code_quant_avoid"]["definition"] or "{rule:hold_rank}" in GLOSSARY["code_quant_avoid"]["definition"]
    learn = html[html.index('id="learn-todays-list"'):html.index('id="learn-ranks"')]
    assert "QUANT_AVOID" in learn and "labels it AVOID" in learn and "rank model candidates" in learn
    assert "or an algo-only row the quant model itself labels AVOID" not in learn
    c = json.loads(V.CONTRACT.read_text(encoding="utf-8"))["properties"]["todays_list"]
    rules = c["properties"]["rules"]
    assert "algo_only_avoid_is_watch" in rules["required"] and rules["properties"]["algo_only_avoid_is_watch"]["type"] == "boolean"
    assert "watch_quant_avoid" in c["properties"]["counts"]["properties"]


def test_sample_file_has_a_labelled_list_built_by_the_engine():
    import importlib.util
    s = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    t = s["todays_list"]
    assert t["note"].startswith("SAMPLE DATA - not real")
    assert all(r["symbol"].startswith("SMPL_") for r in t["buy"] + t["watch"])
    assert t["list_hash"] == tl.recompute_hash(t) and V.validate(s) == []
    assert any(r["sources"] == ["QUANT", "ALGO"] for r in t["buy"]) and any(r["news"]["status"] == "POSITIVE" for r in t["buy"])
    assert any(r["news"]["status"] == "NEGATIVE" and "NEWS_NEGATIVE" in r["confidence"]["downgrades"] for r in t["buy"])
    blocked = {c for r in t["watch"] for c in r["blocked_by"]}
    assert {"ALGO_EXIT_ACTIVE", "DEMERGER_UNADJUSTED_REVIEW", "RED_FLAG_SUSPECTED"} <= blocked
    assert s["stock_news"]["status"] == "OK" and s["experts_themes"]["themes"] and s["experts_themes"]["experts"]
    # the committed file is what the generator gives today (generator + engine builder, nothing typed by hand)
    spec = importlib.util.spec_from_file_location("make_sample_data", SITE / "tests" / "make_sample_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    doc = mod.build()
    doc.update(mod.news_sections(doc))
    assert json.loads(json.dumps(doc)) == s


def test_the_list_rows_stack_on_a_phone():
    css = (SITE / "assets" / "app.css").read_text(encoding="utf-8")
    assert "table.rt td:before{display:block;content:attr(data-label)" in css and "@media (max-width:780px){" in css
    assert "function rtable(head, rows, cls)" in APP and "data-label=" in APP
