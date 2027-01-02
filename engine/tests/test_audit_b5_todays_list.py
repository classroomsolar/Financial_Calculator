"""Audit batch 5: Today's list (W7) and Claude-free mode (W9). SYNTHETIC data only. Updated in batch 6A: the
list holds rank-model rows only (algo signals are research only, Algo Lab), "Checks passed" pills replace the
confidence label, and rank-model BUY rows appear only on weekly-check lists (D40; the fixture's close is a Friday).

  * the list: BUY rows from the quant rank, WATCH rows with blocking codes, news status, checks passed,
    reasons with source and date, the live-price line, the honest backtest-verdict line;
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
    assert t["weekly_check"] is True, "the baseline is a weekly-check list (Friday close, Monday morning)"
    assert {s for r in t["buy"] for s in r["sources"]} == {"QUANT"}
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


def pick(doc, n=0):
    return doc["todays_list"]["buy"][n]["symbol"]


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
        assert r["checks"]["total"] == 8 and not r["checks"]["failed"] and "confidence" not in r
        assert r["rank"] == rows[r["symbol"]]["rank"] and r["close_asof"] == base["data_asof"]
        assert r["reason"].startswith("BUY candidate:")
        # source, date, number, rule on every statement (CLAUDE.md rule 2)
        assert r["reasons"] and all(x["rule"] and x["text"] and x["source"] and x["asof"] for x in r["reasons"])
        assert {x["layer"] for x in r["reasons"]} >= {"QUANT"}
        assert r["stop_reference"] == round(r["close"] * (1 - base["sell_rules"]["stop_loss_from_entry_pct"] / 100), 2)
        assert "algo" not in r
    for r in t["watch"]:
        assert r["label"] == "WATCH" and r["blocked_by"] and "confidence" not in r
        if r.get("not_good_enough"):                 # BL-2 (D196): every rule passed, but a point against it
            assert r["reason"].startswith("Not good enough:") and all(c in r["reason"] for c in r["blocked_by"])
        else:
            assert r["reason"].startswith("WATCH:") and "blocked by" in r["reason"]
    assert t["counts"]["buy"] == len(t["buy"]) and t["counts"]["watch"] == len(t["watch"])
    assert t["hard_rules_evidence"]["source"] and t["hard_rules_evidence"]["asof"] == base["data_asof"]


def test_buy_rows_are_exactly_the_watchlist_buys_and_algo_signals_make_no_row(base):
    t = base["todays_list"]
    quant = {w["symbol"] for w in base["watchlist"] if w["decision"] == "BUY"}
    assert quant == {r["symbol"] for r in t["buy"] + t["watch"] if r["label"] == "BUY" or r.get("not_good_enough")}   # D196
    # every candidate of the raw sections is on one of the two lists - none dropped, none added
    top_n = base["model"]["top_n"]
    cands = {w["symbol"] for w in base["watchlist"] if isinstance(w["rank"], int) and w["rank"] <= top_n}
    assert cands == set(syms(t["buy"] + t["watch"]))
    # batch 6A.3: an algo BUY signal (passed screen or not) never puts a stock on the list
    algo_only = {s["symbol"] for s in base["algo"]["signals"] if s["side"] == "BUY"} - cands
    assert algo_only, "the fixture needs an algo BUY signal outside the buy band"
    assert not algo_only & set(syms(t["buy"] + t["watch"]))


def test_order_by_quant_rank(base):
    t = base["todays_list"]
    assert [r["rank"] for r in t["buy"]] == sorted(r["rank"] for r in t["buy"])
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
    targets = {pick(base, 0), pick(base, 1)}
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
        assert watch[s]["blocked_by"] and watch[s]["label"] == "WATCH"
    # the validator refuses the ORIGINAL list on the changed sections (it re-checks from the raw sections)
    errs = V.validate(with_list(d, copy.deepcopy(base["todays_list"])), "2.1")
    assert any("todays_list.buy" in e and ("hard-rule gate" in e or "rank-model row" in e) for e in errs), errs[:5]
    # and accepts the rebuilt one as far as the list goes
    assert not [e for e in V._check_todays_list(with_list(d, new), set(), False, False, "RISK_ON")]


@pytest.mark.parametrize("level", ["SUSPECTED", "CONFIRMED", None])
def test_a_red_flag_of_either_level_is_never_buy_even_with_positive_news(base, level):
    d = copy.deepcopy(base)
    targets = [pick(base, 0), pick(base, 1)]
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
        pills = {p["id"]: p["state"] for p in w[s]["checks"]["pills"]}
        assert pills["RED_FLAGS"] == ("FAIL" if level == "CONFIRMED" else "WARN")
    flagged = {r["symbol"] for r in d["red_flags"]}
    errs = V._check_todays_list(with_list(d, copy.deepcopy(base["todays_list"])), flagged, False, False, "RISK_ON")
    assert sum("BUY despite a red flag" in e for e in errs) == 2


def test_an_active_algo_exit_signal_keeps_the_stock_out_of_buy(base):
    assert tl.BLOCK_ON_ACTIVE_ALGO_EXIT is True                  # the named conservative default (reported to Jay)
    d = copy.deepcopy(base)
    s = pick(base, 0)
    strat = next(x for x in d["algo"]["strategies"] if x["side"] != "BUY")
    strat["status"] = "ACTIVE"
    d["algo"]["signals"].append({"symbol": s, "strategy": strat["id"], "side": "EXIT", "status": "ACTIVE",
                                 "signal_at": d["data_asof"], "actionable": False, "blocked_by": []})
    new = rebuild(d)
    assert s not in syms(new["buy"])
    assert "ALGO_EXIT_ACTIVE" in next(r for r in new["watch"] if r["symbol"] == s)["blocked_by"]
    errs = V._check_todays_list(with_list(d, copy.deepcopy(base["todays_list"])), set(), False, False, "RISK_ON")
    assert any("algo EXIT signal" in e for e in errs)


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
    assert all(code in r["blocked_by"] for r in new["watch"])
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


# ================================================================ 4. news status, honest labels (checks: test_b6a_review_fixes.py)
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


def test_an_avoid_call_is_negative_news():
    """Audit 02-11: AVOID counts -1 in the scorecard, so it is negative on the list too (it has call null)."""
    from decision import newsfeed
    assert newsfeed.DIRECTION["AVOID"] == -1 and newsfeed.CALL_MAP["AVOID"] is None
    row = {"expert_calls": [{"call": None, "action": "AVOID", "expert": "A", "paper": "FE", "page_label": "p.1",
                             "date": EDITION}], "news_balance": {}}
    assert tl.news_score(row)["expert_sell"] == 1 and tl.news_signal(row, "READ") == "NEGATIVE"
    item = tl._news_view(row, [], "NEGATIVE", EDITION)["items"][0]
    assert item["polarity"] == "NEGATIVE" and item["counted"] is True and item["text"].startswith("AVOID call by A")
    alerts = tl.news_position_alerts("X", {"symbols": {"X": row}})
    assert alerts[0]["severity"] == "WATCH" and tl.holding_verdict(alerts)["verdict"] == "WATCH"     # never a sale
    from decision import case_against as ca
    out, skipped = [], []
    ca._check1("X", {"stock_news": {"X": row}, "red_flags": {}, "asof": EDITION}, out, skipped)
    assert [x["code"] for x in out] == ["EXPERT_SELL"] and out[0]["text"].startswith("Expert AVOID call by A")
    assert tl.news_signal({"expert_calls": [{"call": None, "action": "OTHER"}], "news_balance": {}}, "READ") == "NEUTRAL"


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
    sym = base["todays_list"]["buy"][0]["symbol"]
    row = base["todays_list"]["buy"][0]
    d["red_flags_unresolved"] = [{"company_text": row["name"], "type": "fraud_or_forensic", "would_be_level": "CONFIRMED",
                                  "papers": ["ET"], "refs": [f"ET {EDITION} p.3"]}]
    d["red_flags_unresolved_total"] = 1
    new = rebuild(d)
    got = next(r for r in new["buy"] if r["symbol"] == sym)
    assert got["blocked_by"] == []
    assert new["unresolved_red_flags"]["shown"] == 1 and new["unresolved_red_flags"]["total"] == 1
    assert "never attached to a symbol" in new["unresolved_red_flags"]["note"]
    assert row["name"] not in json.dumps(got["news"]) and "fraud" not in json.dumps(got)


def test_honest_labels_come_from_the_dated_verdict_file_and_never_claim_an_edge(base, tmp_path):
    cfg = json.loads(tl.VERDICT_FILE.read_text(encoding="utf-8"))
    m = cfg["rank_model"]
    h = base["todays_list"]["honesty"]
    line = h["rank_model"]["line"]
    assert h["rank_model"]["available"] is True and h["rank_model"]["verdict"] == m["verdict"] == "FAIL"
    assert "FAIL on criteria C1 over 3.99 years" in line  # re-run of 22 Dec 2026 (audit 22 Dec, same window to 2026-12-11)
    for x in (m["window_from"], m["window_to"], str(m["model_return_pct_per_year_after_tax"]),
              str(m["benchmark_return_pct_per_year"]), m["audit"], m["reading"]):
        assert x in line
    assert m["report"] in h["rank_model"]["source"] and h["rank_model"]["asof"] == m["window_to"]
    assert "not proof of an edge" in h["algo"]["line"]
    assert "15-55%" not in h["algo"]["line"]              # LA05-12: no fixed figure any more; the share comes from the list's own algo part
    assert "not a probability of profit" in h["checks"] and "nothing upgrades" in h["checks"]
    assert "Algo Lab" in h["algo"]["line"] and "Passed screen (not proven)" in h["algo"]["line"]
    # no row and no rule text claims a proven or measured edge
    text = json.dumps(base["todays_list"]).lower().replace("(not proven)", "")      # the label itself says "not proven"
    for claim in ("measured edge", "proven", "guarantee", "will rise", "sure "):
        assert claim not in text, claim
    for r in base["todays_list"]["buy"]:
        assert {x["layer"] for x in r["reasons"]} <= {"QUANT", "NEWS"}
    assert "nothing upgrades a row" in base["todays_list"]["rules"]["checks"]
    # numbers are never typed: a missing or changed file changes the line
    assert tl.honesty_block(None)["rank_model"] == {
        "available": False, "source": "engine/config/backtest_verdict.json", "asof": None,
        "line": tl.honesty_block(None)["rank_model"]["line"]}
    assert "not available" in tl.honesty_block(None)["rank_model"]["line"]
    assert tl.load_verdict(tmp_path / "nope.json") is None
    other = copy.deepcopy(cfg)
    other["rank_model"].update(verdict="PASS", failed_criteria=["-"], model_return_pct_per_year_after_tax=1.5)
    alt = tl.honesty_block(other)["rank_model"]["line"]
    assert "PASS over 3.99 years" in alt and "1.5% a year" in alt and "9.22" not in alt


def test_a_run_without_the_verdict_file_says_not_available(env, tmp_path):
    doc = H.run(env, now=NOON, clock=lambda: NOON, verdict_file=tmp_path / "missing.json")["doc"]
    ok(doc)
    h = doc["todays_list"]["honesty"]["rank_model"]
    assert h["available"] is False and "not available" in h["line"] and "9.22" not in h["line"]


def test_an_algo_buy_signal_is_research_only_and_an_algo_row_is_refused(base):
    """Batch 6A.3 (review C1 #4): no algo BUY layer. A row added for an algo signal alone, or a BUY row that claims
    an ALGO source, is refused by the validator; the list's rules say where algo signals are."""
    t = base["todays_list"]
    assert "Algo Lab" in t["rules"]["algo"] and "research only" in t["rules"]["algo"]
    assert not any("ALGO" in r["sources"] or "ALGO" in r["candidate_from"] for r in t["buy"] + t["watch"])
    top_n = base["model"]["top_n"]
    rows = {w["symbol"]: w for w in base["watchlist"]}
    sig = next(s for s in base["algo"]["signals"] if s["side"] == "BUY" and s["symbol"] in rows
               and not (isinstance(rows[s["symbol"]]["rank"], int) and rows[s["symbol"]]["rank"] <= top_n))

    def add_algo_row(tt):
        r = copy.deepcopy(tt["watch"][0])
        r.update(symbol=sig["symbol"], rank=rows[sig["symbol"]]["rank"], candidate_from=["ALGO"], sources=[])
        tt["watch"].append(r)
        tt["counts"]["watch"] += 1
    errs = _tamper(base, add_algo_row)
    assert any("not rank-model candidates" in e for e in errs), errs[:4]
    errs = _tamper(base, lambda tt: tt["buy"][0].update(sources=["QUANT", "ALGO"]))
    assert any("rank-model row" in e for e in errs), errs[:4]


# ================================================================ 5. validator: a tampered list is refused
def _tamper(doc, fn, rehash=True):
    d = copy.deepcopy(doc)
    fn(d["todays_list"])
    if rehash:
        d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    return V.validate(d, "2.1")


def test_validator_catches_a_tampered_list(base):
    t0 = base["todays_list"]
    cases = [
        (lambda t: t["buy"][0]["checks"]["pills"][0].update(state="FAIL"), "checks"),
        (lambda t: t["buy"][0]["checks"].update(passed=8), "checks"),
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
    # the weekly-check flag must match the run's engine_mode
    errs = _tamper(base, lambda t: t.update(weekly_check=False))
    assert any("weekly_check" in e for e in errs)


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
    bad["todays_list"]["buy"][0]["checks"]["pills"][0]["state"] = "CERTAIN"
    del bad["todays_list"]["watch"][0]["checks"]
    errs = jsonschema_lite.check(bad, c)
    assert any("CERTAIN" in e for e in errs) and any("watch[0]" in e and "checks" in e for e in errs)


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
    """The committed file was written by the engine before batch 6A. Its todays_list has the batch 5 shape
    (confidence, algo rows) and is replaced by the first engine run after the merge; every other section must
    still validate, and the website shows the old list without pills ("checks not in this file")."""
    doc = json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))
    t = doc.get("todays_list")
    if isinstance(t, dict) and not ("weekly_check" in t and all("checks" in r for r in t.get("buy", []) + t.get("watch", []))):
        doc.pop("todays_list")
    elif isinstance(t, dict) and "previous_list" not in t:
        # the weekly format from before BL-2 (D195): the first run after the merge rewrites it (live_prices is read against it)
        doc.pop("todays_list")
        doc.pop("live_prices", None)
    elif isinstance(t, dict):
        # G297: a reviewed change of backtest_verdict.json (an audit result) comes before the next run writes its line; the
        # publish gate does the same on every run (run_daily: "honesty line is written again from its own config file")
        t["honesty"] = tl.honesty_block(tl.load_verdict())
    V.scrub_absolute_paths(doc)       # OH-4 A: written before the path rule; the first run after the merge rewrites it
    H.to_todays_settings(doc)                                    # P8-1: the settings of its own day
    assert V.validate(doc, "2.1") == []


def test_a_wrong_tax_number_in_the_real_file_is_never_refreshed_away():
    """G058: the refresh above takes a new source only; a planted wrong value is still refused by the validator."""
    doc = json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))
    doc["tax_constants"]["values"]["loss_carry_forward_years"]["value"] = 9
    H.to_todays_settings(doc)
    assert any("loss_carry_forward_years differs" in e for e in V.validate(doc, "2.1"))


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
    r = tl.holding_verdict(v["alerts"], holding_type=v["holding_type"])
    assert (r["verdict"], r["rules"], r["basis"]) == tuple(v["expect"][k] for k in ("verdict", "rules", "basis"))
    assert "confidence" not in r                      # batch 6A.4: the pills replace the label


@pytest.mark.parametrize("v", VEC.get("holding_rows") or [], ids=lambda v: v["id"])
def test_holding_row_vectors(v):
    """G157 (AR-E16) / G159 (AR-W17): the Python mirror of wealth_core demergerAlert / cashEventAlert on an engine
    row gives the same alerts and the same verdict as the browser (website/tests/test_wealth_core.mjs)."""
    alerts = [a for a in (tl.demerger_alert(v["holding"], v["row"]), tl.cash_event_alert(v["holding"], v["row"]),
                          tl.price_jump_alert(v["holding"], v["row"])) if a]
    alerts += v.get("extra_alerts") or []
    assert [a["code"] for a in alerts] == v["expect"]["alert_codes"]
    r = tl.holding_verdict(alerts)
    assert (r["verdict"], r["basis"]) == (v["expect"]["verdict"], v["expect"]["basis"])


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
    assert ns["note"].startswith("News MISSING:") and "Newspapers: not read today" in ns["note"]
    assert "quant rank only" in ns["note"]
    for r in t["buy"] + t["watch"]:
        assert r["news"]["status"] == "MISSING" and "could not be checked" in r["news"]["note"]
        assert {p["id"]: p["state"] for p in r["checks"]["pills"]}["NEWSPAPERS"] == "NOT_CHECKED"
    if buys:
        assert t["buy"], "the quant rank must still give BUY rows without news"
        assert {s for r in t["buy"] for s in r["sources"]} == {"QUANT"}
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
    # D36: "Newspapers: not read today" is its own pill - every other pill of a row is the same as with news
    now = {r["symbol"]: r["checks"]["pills"] for r in t["buy"]}
    for r in base["todays_list"]["buy"]:
        if r["news"]["status"] == "NEUTRAL" and r["symbol"] in now:
            other = lambda ps: [p for p in ps if p["id"] != "NEWSPAPERS"]      # noqa: E731
            assert other(now[r["symbol"]]) == other(r["checks"]["pills"])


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
    assert not any({p["id"]: p["state"] for p in r["checks"]["pills"]}["NEWSPAPERS"] == "NOT_CHECKED" for r in t["buy"])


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
    assert t["buy"] and all(r["sources"] == ["QUANT"] for r in t["buy"])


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
    assert t["buy"] and all(r["news"]["status"] == "MISSING"
                            and {p["id"]: p["state"] for p in r["checks"]["pills"]}["NEWSPAPERS"] == "NOT_CHECKED"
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
    hv = APP.split("function holdingVerdicts(pf) {")[1].split("\n  }\n")[0]
    for call in ("W.holdingVerdict(alerts", "W.algoPositionAlerts(h, algo, asof)", "W.newsPositionAlerts(h.id, sn)",
                 "W.demergerAlert(h, it.row)", "W.triageAlert(it.tri)", "it.alerts.slice()",
                 "W.checksPassed(W.checkInputs(D, h.id))"):
        assert call in hv, call
    # the D22 rules are not written a second time: the alerts come from computePortfolio -> W.sellAlerts
    assert "W.sellAlerts(h, it.row, it.close" in APP and "stop_loss_from_entry_pct" not in hv
    for fn in ("function checksPassed(", "function checkInputs(", "function newsSignal(", "function holdingVerdict(", "function algoPositionAlerts(",
               "function newsPositionAlerts(", "function demergerAlert(", "function triageAlert(", "function positionSizeHint("):
        assert fn in CORE, fn
    assert "var SELL_RULE_CODES = { STOP_LOSS_ENTRY: 1, STOP_LOSS_TRAIL: 1, RED_FLAG_CONFIRMED: 1, RANK_EXIT: 1 };" in CORE
    assert set(tl.SELL_RULE_CODES) == {"STOP_LOSS_ENTRY", "STOP_LOSS_TRAIL", "RED_FLAG_CONFIRMED", "RANK_EXIT"}
    # no new network call, no storage: the only reads stay the same-origin data files
    assert "fetch(" not in CORE and APP.count("fetch(") == 1       # getText; getJson reads through it (P11-6)
    import re
    urls = set(re.findall(r"get(?:Json|Text)\('([^']+)'", APP))
    assert urls and all(u.startswith("data/") for u in urls), urls
    for bad in ("sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest", "WebSocket"):
        assert bad not in APP and bad not in CORE, bad
    # D194: the browser may keep two things (his holdings file, Money for stocks) in one block of app.js; no verdict is one of them
    from test_website_v4 import site_scripts, storage_faults
    assert storage_faults(site_scripts()) == [] and "localStorage" not in CORE


def test_no_order_button_and_no_broker_link_on_the_site():
    import re
    card = INDEX[INDEX.index('id="todaysList"'):INDEX.index('id="todayKpis"')]
    # the decision journal between them (G270, D179) has its own two controls - save a CSV, open a CSV - and nothing else
    head, rest = card.split('<div class="card" id="journalCard">')
    journal, tickets = rest.split('<div class="card" id="ticketsCard">')
    assert re.findall(r'<(?:button|input)[^>]*\bid="(\w+)"', journal) == ["journalFile", "journalSave"] and journal.count("<button") + journal.count("<input") == 2
    assert "<form" not in journal and "http" not in journal
    card = head + tickets
    assert "<button" not in card and "<form" not in card and "<input" not in card and "http" not in card
    for text in (INDEX, APP, CORE):
        # the word Groww is allowed since D212 (My money reads Groww's files), an address of it is not
        assert not re.search(r"kite\.|zerodha|groww\.(?:in|com)|https?://[^\s\"']*groww|upstox|angelone\.in|smallcase|basket order|place_order|placeOrder", text, re.I)
    fn = APP.split("function renderTodaysList(pf) {")[1].split("\n  }\n")[0]
    assert set(re.findall(r'data-scroll="([a-zA-Z]+)"', fn)) == {"tlBuyHead", "tlWatchBox", "tlOwnHead", "tlHonesty"}   # only "go to" buttons
    assert "The site places no order." in fn and "you decide and place every order yourself" in fn


def test_every_code_and_label_of_the_list_has_a_glossary_entry(base):
    codes = set(tl.LIQUIDITY_GATES) | set(tl.DATA_GATES) | set(tl.BLOCK_TEXT) | {
        "RED_FLAG_SUSPECTED", "RED_FLAG_CONFIRMED", "NOT_IN_UNIVERSE", "INSUFFICIENT_DATA", "ALGO_EXIT_ACTIVE",
        "DEMERGER_UNADJUSTED_REVIEW", "QUANT_NOT_BUY", "BELOW_OWN_EMA200", "NEWS_VETO_REVIEW_REQUIRED",
        "SURVEILLANCE_SERIES", *tl.case_against.BUY_BLOCKERS}
    codes |= {c for r in base["todays_list"]["watch"] for c in r["blocked_by"]}
    for c in sorted(codes):
        k = _code_term(c)
        assert k and k in GLOSSARY, f"{c}: no glossary entry behind its chip"
    for name, keys in (("CHECK_TERM", tl.CHECK_IDS), ("NEWS_TERM", tl.NEWS_STATES + ("READ", "PARTIAL")),
                       ("VERDICT_TERM", ("SELL", "TRIM", "WATCH", "HOLD", "NOT_RATED")), ("TLSTATUS_TERM", ("FINAL", "PROVISIONAL")),
                       ("LAYER_TERM", ("QUANT",))):
        m = _js_map(name)
        for k in keys:
            assert m.get(k) in GLOSSARY, f"{name}.{k}"
    alerts = _js_map("ALERT_TERM")
    for c in tl.ALGO_SELL_CODES + ("ALGO_EXIT_INFO", "NEWS_NEGATIVE", "DEMERGER_CHECK", "TRIAGE_REVIEW", "PRICE_MISSING",
                                   "TRAIL_PARTLY_CHECKED"):
        assert alerts.get(c) in GLOSSARY, c
    for term in ("todays_list", "todays_list_not_published", "todays_buy", "todays_watch", "todays_your_stocks", "live_price_note",
                 "buy_blocked", "claude_free_mode", "backtest_verdict_line", "algo_active_honest", "hard_rules_passed",
                 "entry_reference", "stop_reference", "position_size_hint", "list_hash", "news_citation", "news_not_counted",
                 "algo_strategy_column", "stock_news", "experts_vs_engine", "theme_mention", "todays_sources",
                 "checks_passed"):
        assert term in GLOSSARY and (f"'{term}'" in APP or f'data-term="{term}"' in INDEX), term
    # honest wording in the glossary too: nothing upgrades a row, a passed screen is not proof
    assert "nothing upgrades a row" in GLOSSARY["checks_passed"]["definition"]
    assert "confidence_label" not in GLOSSARY and "code_quant_avoid" not in GLOSSARY
    assert "not proof of an edge" in GLOSSARY["algo_active_honest"]["plain"]
    assert "never SELL" in GLOSSARY["verdict_trim"]["definition"] or "Never a full sale" in GLOSSARY["verdict_trim"]["plain"]
    # the glossary never types the backtest numbers (they come from the dated file through latest.json)
    for k in ("backtest_verdict_line", "algo_active_honest"):
        blob = json.dumps(GLOSSARY[k])
        assert "9.22" not in blob and "10.45" not in blob and "15-55" not in blob, k


def test_the_page_shows_the_not_good_enough_apart_and_the_learn_text_matches_the_rules():
    """Batch 6A: one kind of BUY row (rank model). BL-2 (D195, D196): WATCH shows the stocks that are not good enough first;
    the old weekly list and its Monday candidates are gone (G375)."""
    js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "'todays_group_rank', 'Rank model candidates'" in js
    assert "'not_good_enough', 'Not good enough: a point against them'" in js
    core = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    assert "NEXT_WEEKLY_CHECK" not in js + core and "Monday candidates" not in js + core and "code_next_weekly_check" not in GLOSSARY
    assert "todays_group_algo_only" not in js and "QUANT_AVOID" not in js and "confidence" not in js.lower()
    assert "h.algo.line" in js                                    # the honesty sentence comes from the file, not typed
    assert not re.search(r"15-55|15 ?% ?to ?55", js)
    assert _code_term("SURVEILLANCE_SERIES") == "code_surveillance_series"
    learn = html[html.index('id="learn-todays-list"'):html.index('id="learn-ranks"')]
    for words in ("rank model only", "every trading day", "paper portfolio", "Not good enough", "Buy on a stock you own", "Checks passed", "Algo Lab",
                  "BE or BZ"):
        assert words in learn, words
    assert "NEXT_WEEKLY_CHECK" not in learn and "Monday candidate" not in learn and "once a week you" not in learn
    assert "QUANT_AVOID" not in learn and "confidence" not in learn.lower()
    c = json.loads(V.CONTRACT.read_text(encoding="utf-8"))["properties"]["todays_list"]
    rules = c["properties"]["rules"]
    assert {"weekly_check", "checks"} <= set(rules["required"]) and "algo_only_avoid_is_watch" not in rules["properties"]
    counts = c["properties"]["counts"]["properties"]
    assert {"watch_not_good_enough", "buy_new"} <= set(counts) and "watch_next_weekly_check" not in counts and "weekly_check" in c["required"]


def test_sample_file_has_a_labelled_list_built_by_the_engine():
    import importlib.util
    s = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    t = s["todays_list"]
    assert t["note"].startswith("SAMPLE DATA - not real")
    assert all(r["symbol"].startswith("SMPL_") for r in t["buy"] + t["watch"])
    assert t["list_hash"] == tl.recompute_hash(t) and V.validate(s) == []
    assert all(r["sources"] == ["QUANT"] for r in t["buy"]) and any(r["news"]["status"] == "POSITIVE" for r in t["buy"])
    assert any(r["news"]["status"] == "NEGATIVE" and {p["id"]: p["state"] for p in r["checks"]["pills"]}["NEWSPAPERS"] == "WARN"
               and r["blocked_by"] == ["NEGATIVE_NEWS"] for r in t["watch"])              # D196: bad news takes the Buy away
    assert any(r["is_new"] for r in t["buy"]) and any(not r["is_new"] for r in t["buy"]) and t["previous_list"]["state"] == "OK"
    blocked = {c for r in t["watch"] for c in r["blocked_by"]}
    assert {"ALGO_EXIT_ACTIVE", "DEMERGER_UNADJUSTED_REVIEW", "RED_FLAG_SUSPECTED", "SURVEILLANCE_SERIES"} <= blocked
    assert s["stock_news"]["status"] == "OK" and s["experts_themes"]["themes"] and s["experts_themes"]["experts"]
    # the committed file is what the generator gives today (generator + engine builder, nothing typed by hand)
    spec = importlib.util.spec_from_file_location("make_sample_data", SITE / "tests" / "make_sample_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    doc = mod.build()
    doc.update(mod.news_sections(doc))
    doc.update(mod.sw2_sections(doc))           # SW-2: peak_staircase, switch_on, live_prices (engine builders)
    assert json.loads(json.dumps(doc)) == s


def test_the_list_rows_stack_on_a_phone():
    css = (SITE / "assets" / "app.css").read_text(encoding="utf-8")
    assert "table.rt td:before{display:block;content:attr(data-label)" in css and "@media (max-width:780px){" in css
    assert "function rtable(head, rows, cls)" in APP and "data-label=" in APP


# ---------------------------------------------------------------- NF-3 (G016, D103): expert-called stocks outside the band
def _with_calls(base):
    d = copy.deepcopy(base)
    t = d["todays_list"]
    top_n = d["model"]["top_n"]
    edition = t["news_status"]["edition"]
    outside = next(w for w in d["watchlist"] if isinstance(w.get("rank"), int) and w["rank"] > top_n)
    inside = t["buy"][0]["symbol"]
    call = {"call": "BUY", "action": "BUY", "expert": "SYNTHETIC Expert", "firm": "SYNTHETIC Broking",
            "target": 123.0, "stop_loss": 99.0, "paper": "BS", "paper_name": "Business Standard", "page": 9,
            "page_label": "p.9", "date": edition, "summary": "SYNTHETIC call.", "resolved": True}
    et = d.setdefault("experts_themes", {"experts": [], "themes": []})
    et["experts"] = list(et.get("experts") or []) + [
        {**call, "symbol": outside["symbol"]},
        {**call, "symbol": "SYNTHOUTCO", "paper": "ET", "page_label": "p.3"},
        {**call, "symbol": inside},                                    # inside the band: no extra row
        {**call, "symbol": "OLDCALLCO", "date": "2026-11-01"},         # not today's edition: no row
    ]
    return d, outside, inside


def test_expert_call_outside_band_gets_row(base):
    d, outside, inside = _with_calls(base)
    new = rebuild(d)
    rows = {r["symbol"]: r for r in new["expert_called"]}
    assert {outside["symbol"], "SYNTHOUTCO"} <= set(rows) and not {inside, "OLDCALLCO"} & set(rows)
    o = rows[outside["symbol"]]
    assert o["label"] == "WATCH" and "OUTSIDE_BUY_BAND" in o["blocked_by"] and o["rank"] == outside["rank"]
    assert o["in_universe"] is True and o["news"]["status"] and o["checks"]["total"] >= 1
    assert o["calls"][0]["paper"] == "BS" and o["calls"][0]["page_label"] == "p.9"
    x = rows["SYNTHOUTCO"]
    assert x["in_universe"] is False and x["rank"] is None and "NOT_IN_UNIVERSE" in x["blocked_by"]
    assert new["expert_called_total"] == len(rows)
    assert inside not in rows and all(r["symbol"] != outside["symbol"] for r in new["buy"] + new["watch"])
    assert new["list_hash"] == tl.recompute_hash(new)            # buy / watch untouched by the extra rows
    ok(with_list(d, new))


def test_validator_checks_expert_called_rows(base):
    d, outside, _ = _with_calls(base)
    new = rebuild(d)
    bad = copy.deepcopy(new)
    bad["expert_called"] = [r for r in bad["expert_called"] if r["symbol"] != "SYNTHOUTCO"]
    assert any("expert_called" in e for e in V.validate(with_list(d, bad), "2.1"))
    bad = copy.deepcopy(new)
    bad["expert_called"][0]["label"] = "BUY"
    assert any("expert_called[0]" in e for e in V.validate(with_list(d, bad), "2.1"))
    bad = copy.deepcopy(new)
    bad["expert_called"][0]["blocked_by"] = ["OUTSIDE_BUY_BAND"] if d["todays_list"]["buy_blocked_reasons"] else []
    assert V.validate(with_list(d, bad), "2.1")


# ================================================================ DH-2b: order-helper data on BUY rows (G149, G150, G146)
def _tick_costs():
    """The frozen 11 Dec 2026 costs file plus the live nse_tick_size entry (everything else unchanged)."""
    import costs_tax
    c = copy.deepcopy(H.COSTS)
    c["trading_costs_equity_delivery_nse"]["nse_tick_size"] = copy.deepcopy(
        costs_tax.load_constants()["trading_costs_equity_delivery_nse"]["nse_tick_size"])
    return c


@pytest.fixture(scope="module")
def tick_doc(env):
    mp = pytest.MonkeyPatch()
    mp.setattr(H, "COSTS", _tick_costs())
    try:
        doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    finally:
        mp.undo()
    return doc


def test_every_buy_row_carries_lows_10_atr14_from_the_adjusted_store(base, env):
    from algo import indicators as I
    from decision import prices
    t = base["todays_list"]
    ps = prices.PriceStore(env["store"])
    assert "G149" in t["rules"]["order_helpers"] and "Wilder" in t["rules"]["order_helpers"]
    for r in t["buy"]:
        bars = [b for b in ps.adj(r["symbol"]) if b["date"] <= base["data_asof"]]
        assert r["store_date"] == base["data_asof"] == bars[-1]["date"]
        assert r["lows_10"] == [round(b["low"], 2) for b in bars[-10:]]                 # oldest -> newest
        atr = I.atr([b["high"] for b in bars], [b["low"] for b in bars], [b["close"] for b in bars], 14)[-1]
        assert r["atr14"] == round(atr, 2) and r["atr14"] > 0
        # frozen costs file: no tick table -> no nse_tick, the reason is given (never a guessed tick)
        assert "nse_tick" not in r and "no nse_tick_size" in r["order_helper_skipped"]["nse_tick"]
    for r in t["watch"]:
        assert not {"lows_10", "atr14", "nse_tick", "store_date", "order_helper_skipped"} & set(r)
    st = base["pipeline_status"]["sources"]
    assert st["order_helpers"]["status"] == "ok" and st["month_end_closes"]["status"] == "ok"
    ok(base)


def test_swing_atr_inputs_match_the_backtest_family_3_rule():
    """The website's suggested stop (G149, S6) = min(min(lows_10) - atr14, entry - atr14): the same inputs as
    backtest.swing_atr_stop (10 lows up to the signal, Wilder ATR(14) of the adjusted bars)."""
    import backtest as bt
    from decision import prices
    days = [d for d in (dt.date(2026, 8, 3) + dt.timedelta(days=i) for i in range(140)) if d.weekday() < 5]
    bars = [{"date": d.isoformat(), "high": 101.0 + (i % 5), "low": 97.0 - (i % 3), "close": 99.0 + (i % 4)}
            for i, d in enumerate(days)]
    asof = bars[-1]["date"]
    r = prices.lows_and_atr(bars, asof)
    assert r["skipped"] == {} and len(r["lows_10"]) == 10 and r["store_date"] == asof
    assert bt.swing_atr_stop(r["lows_10"], r["atr14"], 110.0) == round(min(min(r["lows_10"]) - r["atr14"], 110.0 - r["atr14"]), 10)
    # missing / short data is skipped with its reason, never filled in
    assert set(prices.lows_and_atr(bars[:9], bars[8]["date"])["skipped"]) == {"lows_10", "atr14"}
    assert "atr14" in prices.lows_and_atr(bars[:12], bars[11]["date"])["skipped"]
    holed = copy.deepcopy(bars)
    holed[-3]["low"] = None
    sk = prices.lows_and_atr(holed, asof)["skipped"]
    assert "lows_10" in sk and "atr14" in sk
    assert "no adjusted bar" in prices.lows_and_atr(bars, "2030-01-02")["skipped"]["lows_10"]


def test_tick_basis_is_the_previous_months_last_session_raw_close():
    from decision import prices
    cal = ["2026-10-29", "2026-10-30", "2026-11-02", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-04"]
    raw = [{"date": d, "close": 1000.0 + i} for i, d in enumerate(cal)]
    # an order in December: the tick comes from the 30 Nov close
    assert prices.tick_basis(raw, cal, "2026-12-04", "2026-12-07") == (("2026-11-30", 1004.0), None)
    # the signal close is the month's last session (30 Nov): the order day is in December, so the basis is 30 Nov
    # itself, not the October close the signal month alone would give
    assert prices.tick_basis(raw, cal[:5], "2026-11-30", "2026-12-01") == (("2026-11-30", 1004.0), None)
    # an order in November: the 30 Oct close
    assert prices.tick_basis(raw, cal, "2026-11-27", "2026-11-30") == (("2026-10-30", 1001.0), None)
    # the stock has no bar on the month's last session: no tick (never a nearby day's close)
    gone = [b for b in raw if b["date"] != "2026-11-30"]
    basis, why = prices.tick_basis(gone, cal, "2026-12-04", "2026-12-07")
    assert basis is None and "no raw close on 2026-11-30" in why
    assert prices.tick_basis(raw, cal, "2026-12-04", None)[0] is None


def test_with_a_tick_table_each_buy_row_gets_its_own_tick(tick_doc, env):
    import costs_tax
    from decision import prices
    ps = prices.PriceStore(env["store"])
    t = tick_doc["todays_list"]
    table = tick_doc["tax_constants"]["values"]["nse_tick_size"]
    assert table["effective_from"] == "2025-04-15" and table["expired"] is False
    assert t["buy"]
    for r in t["buy"]:
        nt = r["nse_tick"]
        raw = {b["date"]: b["close"] for b in ps.raw(r["symbol"])}
        assert nt["basis_date"] == "2026-11-30" and nt["for_month"] == "2026-12"     # Monday 7 Dec order, Nov close
        assert nt["basis_close"] == round(raw["2026-11-30"], 2)
        assert nt["tick"] == costs_tax.nse_tick_for(nt["basis_close"], table["value"])
        assert "CMTR67133" in nt["source"] and "nse_tick" not in r.get("order_helper_skipped", {})
    ok(tick_doc)


def test_order_helper_data_never_changes_the_list(base):
    t = base["todays_list"]
    plain = rebuild(base)
    sym = t["buy"][0]["symbol"]
    data = {sym: {"lows_10": [1.0] * 10, "atr14": 2.0, "store_date": base["data_asof"], "skipped": {}}}
    loud = rebuild(base, order_data=data)

    def view(x):
        return [(r["symbol"], r["label"], r["blocked_by"], r.get("position")) for r in x["buy"] + x["watch"]]
    assert view(plain) == view(loud) and plain["counts"] == loud["counts"]
    assert all("lows_10" not in r for r in plain["buy"]) and "order_helpers" not in plain["rules"]
    r = next(x for x in loud["buy"] if x["symbol"] == sym)
    assert r["lows_10"] == [1.0] * 10 and r["atr14"] == 2.0
    other = [x for x in loud["buy"] if x["symbol"] != sym]
    assert all(x["order_helper_skipped"] == {"lows_10": tl.ORDER_DATA_MISSING, "atr14": tl.ORDER_DATA_MISSING,
                                             "nse_tick": tl.ORDER_DATA_MISSING} for x in other)


def test_month_end_block_covers_the_buy_rows(base):
    blk = base["month_end_closes"]
    assert blk["asof"] == base["data_asof"]
    assert set(blk["symbols"]) | set(blk["skipped"]) == set(syms(base["todays_list"]["buy"]))
    for sym, s in blk["symbols"].items():
        months = [x[0] for x in s["c"]]
        assert months == sorted(set(months)) and len(months) <= 60 and months[-1] == base["data_asof"][:7]
        assert s["high_5y"][0] >= max(x[1] for x in s["c"])
        assert all(len(x) == 3 and x[2][:7] == x[0] for x in s["c"]) and "gaps" in s and "early" in s     # G216
        assert s["last_partial"] is True                       # 4 Dec 2026 is before 31 Dec
    from decision import latest21
    assert latest21.compact_size(blk) <= latest21.MONTH_END_MAX_BYTES


def _mut(doc, fn):
    d = copy.deepcopy(doc)
    fn(d)
    return [e for e in V.validate(d, require_version="2.1") if "list_hash" not in e]


def test_validator_refuses_malformed_order_helper_fields(tick_doc):
    b0 = lambda d: d["todays_list"]["buy"][0]                                  # noqa: E731
    assert any("lows_10" in e for e in _mut(tick_doc, lambda d: b0(d)["lows_10"].pop()))
    assert any("lows_10" in e for e in _mut(tick_doc, lambda d: b0(d)["lows_10"].__setitem__(0, -1)))
    assert any("atr14" in e for e in _mut(tick_doc, lambda d: b0(d).update(atr14=0)))
    assert any("store_date" in e for e in _mut(tick_doc, lambda d: b0(d).update(store_date="2026-12-03")))
    assert any("nse_tick" in e for e in _mut(tick_doc, lambda d: b0(d)["nse_tick"].update(tick=0.37)))
    assert any("nse_tick" in e for e in _mut(tick_doc, lambda d: b0(d)["nse_tick"].update(basis_date="2026-12-07")))
    assert any("nse_tick" in e for e in _mut(tick_doc, lambda d: b0(d)["nse_tick"].pop("source")))
    assert any("order_helper_skipped" in e for e in _mut(tick_doc, lambda d: b0(d).update(
        order_helper_skipped={"lows_10": "x"})))                               # field present AND skipped
    w = lambda d: d["todays_list"]["watch"][0]                                 # noqa: E731
    assert any("only on BUY" in e for e in _mut(tick_doc, lambda d: w(d).update(lows_10=[1.0] * 10)))


def test_validator_refuses_a_malformed_month_end_block(base):
    m = lambda d: d["month_end_closes"]                                        # noqa: E731
    s0 = lambda d: next(iter(m(d)["symbols"].values()))                        # noqa: E731
    assert any("month_end_closes" in e for e in _mut(base, lambda d: m(d).update(asof="2026-12-03")))
    assert any("month_end_closes" in e for e in _mut(base, lambda d: s0(d)["c"].reverse()))
    assert any("month_end_closes" in e for e in _mut(base, lambda d: s0(d)["c"].__setitem__(0, ["2026-13", 1.0])))
    assert any("month_end_closes" in e for e in _mut(base, lambda d: s0(d).update(c=[["2020-01", 1.0]] * 61)))
    assert any("month_end_closes" in e for e in _mut(base, lambda d: s0(d).update(high_5y=[0.5, base["data_asof"]])))
    assert any("month_end_closes" in e for e in _mut(base, lambda d: s0(d).update(last_partial="yes")))
    assert any("rank-model candidate" in e for e in _mut(base, lambda d: m(d)["symbols"].update(NOTABUY=s0(d))))
    assert _mut(base, lambda d: d.pop("month_end_closes")) == []              # optional block


# ---------------------------------------------------------------- DH-2b lead review fixes (I2, M1-M4)
def test_a_tick_table_that_starts_on_the_order_day_is_used_by_rows_and_tax_constants_alike(env):
    """I2: a new table effective Monday 7 Dec (the order day of the Friday 4 Dec close): every row's tick and the
    published table are the NEW one, and the validator accepts the doc; a row left on the old table is refused."""
    import costs_tax
    c = _tick_costs()
    old = next(e for e in c["trading_costs_equity_delivery_nse"]["nse_tick_size"] if e["effective_from"] == "2025-04-15")
    new = copy.deepcopy(old)
    new.update(effective_from="2026-12-07", status="VERIFY", source="https://example.invalid/TEST_ONLY_tick_table")
    new["value"]["bands"] = [{"up_to": 250, "upper_inclusive": False, "tick": 0.02},
                             {"up_to": 1000, "upper_inclusive": True, "tick": 0.25},
                             {"up_to": None, "tick": 1.0}]               # FIXTURE values, never a real table
    c["trading_costs_equity_delivery_nse"]["nse_tick_size"] = [old, new]
    mp = pytest.MonkeyPatch()
    mp.setattr(H, "COSTS", c)
    try:
        doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    finally:
        mp.undo()
    tbl = doc["tax_constants"]["values"]["nse_tick_size"]
    assert tbl["effective_from"] == "2026-12-07" and tbl["resolved_for"] == "2026-12-07"
    assert doc["tax_constants"]["resolved_for"] == "2026-12-04"         # every other key stays on the data date
    for r in doc["todays_list"]["buy"]:
        assert r["nse_tick"]["effective_from"] == "2026-12-07"
        assert r["nse_tick"]["tick"] == costs_tax.nse_tick_for(r["nse_tick"]["basis_close"], new["value"])
    ok(doc)
    r0 = doc["todays_list"]["buy"][0]["nse_tick"]
    errs = _mut(doc, lambda d: d["todays_list"]["buy"][0]["nse_tick"].update(
        effective_from="2025-04-15", tick=costs_tax.nse_tick_for(r0["basis_close"], old["value"])))
    assert any("not the published" in e for e in errs)


def test_tick_basis_holiday_at_month_end_and_first_session_signal():
    """M1 (a): 31 Mar holiday -> the 30 Mar close; a signal on the first session of April (1 Apr, order 2 Apr) -> the
    30 Mar close too; the store calendar is the market's, so a stock missing 30 Mar gets no tick."""
    from decision import prices
    cal = ["2027-03-26", "2027-03-29", "2027-03-30", "2027-04-01", "2027-04-02"]      # 31 Mar not a session
    raw = [{"date": d, "close": 500.0 + i} for i, d in enumerate(cal)]
    assert prices.tick_basis(raw, cal, "2027-03-30", "2027-04-01") == (("2027-03-30", 502.0), None)
    assert prices.tick_basis(raw, cal, "2027-04-01", "2027-04-02") == (("2027-03-30", 502.0), None)


def test_validator_refuses_a_wrong_band_tick_at_an_edge_and_a_wrong_basis_month(tick_doc):
    """M1 (b) + M3: basis 1000.00 is in the 0.05 band (upper end inclusive), so 0.10 is refused; a basis two months
    before for_month, and a for_month that is not the data date's month or the next, are refused."""
    b0 = lambda d: next(r for r in d["todays_list"]["buy"] if 400 < r["close"] < 2900)["nse_tick"]     # noqa: E731 (1000 fits its scale)
    assert any("not the NSE band tick" in e for e in _mut(tick_doc, lambda d: b0(d).update(basis_close=1000.0, tick=0.1)))
    assert _mut(tick_doc, lambda d: b0(d).update(basis_close=1000.0, tick=0.05)) == []
    assert any("month just before" in e for e in _mut(tick_doc, lambda d: b0(d).update(basis_date="2026-09-30")))
    assert any("month just before" in e for e in _mut(tick_doc, lambda d: b0(d).update(
        for_month="2027-02", basis_date="2027-01-29")))


def test_an_over_cap_month_end_block_is_left_out_with_its_status(env, monkeypatch):
    """M1 (c): over the size cap -> no block, pipeline_status.sources.month_end_closes failed, the doc validates."""
    from decision import latest21
    monkeypatch.setattr(latest21, "MONTH_END_MAX_BYTES", 100)
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    assert "month_end_closes" not in doc
    st = doc["pipeline_status"]["sources"]["month_end_closes"]
    assert st["status"] == "failed" and "over the cap" in st["error"]
    ok(doc)


def test_no_tick_when_the_next_session_is_not_in_the_holiday_list(env, monkeypatch):
    """M1 (d): the order day is unknown (holiday list without that year) -> no nse_tick, the reason says so."""
    from decision import pipeline as pl
    monkeypatch.setattr(H, "COSTS", _tick_costs())
    monkeypatch.setattr(pl, "_case_sessions", lambda asof, holidays, n=None: None)
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    for r in doc["todays_list"]["buy"]:
        assert "nse_tick" not in r and "not known" in r["order_helper_skipped"]["nse_tick"]
    assert doc["pipeline_status"]["sources"]["order_helpers"]["order_day"] is None
    ok(doc)


def test_a_bad_close_is_never_dropped_silently():
    """M2: a close missing in the last 11 bars skips lows_10; one anywhere skips atr14 (true range needs each close)."""
    from decision import prices
    days = [d for d in (dt.date(2026, 8, 3) + dt.timedelta(days=i) for i in range(140)) if d.weekday() < 5]
    bars = [{"date": d.isoformat(), "high": 101.0, "low": 97.0, "close": 99.0} for d in days]
    asof = bars[-1]["date"]
    b = copy.deepcopy(bars)
    b[-5]["close"] = None
    sk = prices.lows_and_atr(b, asof)["skipped"]
    assert "close is missing" in sk["lows_10"] and "close is missing" in sk["atr14"]
    b = copy.deepcopy(bars)
    b[20]["close"] = 0
    r = prices.lows_and_atr(b, asof)
    assert len(r["lows_10"]) == 10 and "close is missing" in r["skipped"]["atr14"]


def test_month_end_last_month_partial_when_the_stock_missed_its_end():
    """M4: a stock with no bar after 20 Nov on a 4 Dec data date: November is flagged partial, not shown complete."""
    from decision import prices
    days = [d for d in (dt.date(2026, 9, 1) + dt.timedelta(days=i) for i in range(81)) if d.weekday() < 5]
    bars = [{"date": d.isoformat(), "close": 100.0} for d in days if d.isoformat() <= "2026-11-20"]
    s = prices.month_end_series(bars, "2026-12-04")
    assert s["months"][-1][0] == "2026-11" and s["last_partial"] is True


# ================================================================ Q1 audit fixes I1 / M1 (17 Dec 2026)
class _StubStore:
    """The four PriceStore calls order_helper_data makes, over in-memory bars (adjusted = raw here)."""
    def __init__(self, bars, flags):
        self.bars, self.flags = bars, flags

    def entry(self, sym):
        return {"status": "ok", "flags": list(self.flags)}

    def file_unreadable(self, sym):
        return False

    def adj(self, sym):
        return copy.deepcopy(self.bars)

    def raw(self, sym):
        return copy.deepcopy(self.bars)


def _weekday_bars(n, start=dt.date(2026, 1, 5)):
    days = [d for d in (start + dt.timedelta(days=i) for i in range(n * 2)) if d.weekday() < 5][:n]
    return [{"date": d.isoformat(), "high": 1010.0 + (i % 3), "low": 990.0 - (i % 2), "close": 1000.0 + (i % 4)}
            for i, d in enumerate(days)]


def _drop_after(bars, k, to=0.6):
    """Price falls to `to` x from bar index k on (an unadjusted demerger: the store did not scale the older bars)."""
    out = copy.deepcopy(bars)
    for b in out[k:]:
        for f in ("high", "low", "close"):
            b[f] = round(b[f] * to, 2)
    return out


def _cal_and_order_day(bars):
    cal = [b["date"] for b in bars]
    asof = cal[-1]
    nxt = dt.date.fromisoformat(asof) + dt.timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += dt.timedelta(days=1)
    return cal, asof, nxt.isoformat()


@pytest.mark.parametrize("flag", ["DEMERGER_UNADJUSTED", "CA_RESIDUAL_ABOVE_12PCT"])
def test_order_helper_data_starts_after_an_unadjusted_demerger(flag):
    """I1: lows_10 / atr14 never span an unadjusted demerger or a CA residual (G001), like month_end_closes and
    peak_staircases: the series starts on the flagged date; with fewer bars after it the fields are skipped with a
    reason naming the date. nse_tick (the RAW close of the previous month's last session) is unaffected."""
    from decision import prices
    bars = _drop_after(_weekday_bars(300), 295)            # the cut 5 sessions before the signal close
    cut = bars[295]["date"]
    cal, asof, order_day = _cal_and_order_day(bars)
    ps = _StubStore(bars, [f"{flag} {cut}"])
    r = prices.order_helper_data(ps, ["X"], asof, cal, order_day, _tick_costs())["X"]
    assert "lows_10" not in r and "atr14" not in r
    for f in ("lows_10", "atr14"):
        assert cut in r["skipped"][f] and "SERIES_REVIEW" in r["skipped"][f], r["skipped"]
    assert "nse_tick" in r and "nse_tick" not in r["skipped"]
    # enough sessions after the cut: both are worked out from the bars after it only (no 400-point ex-date range)
    long = _drop_after(_weekday_bars(300), 200)
    cut2 = long[200]["date"]
    cal2, asof2, od2 = _cal_and_order_day(long)
    r2 = prices.order_helper_data(_StubStore(long, [f"{flag} {cut2}"]), ["X"], asof2, cal2, od2, _tick_costs())["X"]
    after = [b for b in long if b["date"] >= cut2]
    assert r2["skipped"] == {} and r2["lows_10"] == [b["low"] for b in after[-10:]]
    assert r2["atr14"] == prices.lows_and_atr(after, asof2)["atr14"] < 14       # 0.6 x the ~21 range, no old bar
    # a flagged date AFTER asof is not read (no look-ahead) and a flag-free store keeps the whole series
    r3 = prices.order_helper_data(_StubStore(long, [f"{flag} 2030-01-01"]), ["X"], asof2, cal2, od2, _tick_costs())["X"]
    assert r3["atr14"] == prices.lows_and_atr(long, asof2)["atr14"]


def test_order_helper_data_starts_after_a_ca_residual():
    """I1 (named case): a CA_RESIDUAL_ABOVE_12PCT date 5 sessions back skips lows_10 / atr14 with that date."""
    test_order_helper_data_starts_after_an_unadjusted_demerger("CA_RESIDUAL_ABOVE_12PCT")


def test_series_cut_is_one_helper_shared_by_the_three_series_readers():
    """I1: month_end_closes, peak_staircases and order_helper_data use the same cut helper (never three copies)."""
    from decision import prices
    for fn in (prices.month_end_closes, prices.peak_staircases, prices.order_helper_data):
        assert "series_cut(" in inspect.getsource(fn), fn.__name__
    e = {"flags": ["DEMERGER_UNADJUSTED 2026-03-02", "CA_RESIDUAL_ABOVE_12PCT 2026-05-04",
                   "CA_RESIDUAL_ABOVE_12PCT 2026-12-01"]}
    assert prices.series_cut(e, "2026-11-30") == "2026-05-04"
    assert prices.series_cut(e, "2026-12-01") == "2026-12-01"
    assert prices.series_cut({"flags": []}, "2026-12-01") is None


def test_atr14_ignores_a_bad_bar_older_than_the_window():
    """M1: ATR(14) is worked out over the last ATR_WINDOW bars only (Wilder's seed weight (13/14)^250 < 1e-8, so the
    value equals the whole-series one to the paisa); a bad bar older than the window no longer removes it, a bad bar
    inside the window still does (never filled in)."""
    from decision import prices
    bars = _weekday_bars(400)
    asof = bars[-1]["date"]
    whole = prices.lows_and_atr(bars, asof)["atr14"]
    old = copy.deepcopy(bars)
    old[5]["high"] = None                                   # 395 bars back
    old[6]["close"] = 0
    r = prices.lows_and_atr(old, asof)
    assert r["skipped"] == {} and r["atr14"] == whole
    assert prices.ATR_WINDOW == 250
    inside = copy.deepcopy(bars)
    inside[-prices.ATR_WINDOW]["low"] = None
    assert "atr14" in prices.lows_and_atr(inside, asof)["skipped"]


@pytest.mark.parametrize("bad", [
    lambda v: v.update(bands="x"),
    lambda v: v.update(bands=[{"tick": 0.05, "up_to": 250, "upper_inclusive": True}, {"tick": 0, "up_to": None}]),
    lambda v: v.pop("basis"),
])
def test_the_published_tick_table_is_validated_by_itself(base, tick_doc, bad):
    """M4: tax_constants.values.nse_tick_size.value is checked as a band table on its own (costs_tax.tick_table_errors),
    also when no BUY row carries an nse_tick (the frozen-costs base doc: every row's tick is skipped)."""
    import costs_tax
    good = tick_doc["tax_constants"]["values"]["nse_tick_size"]
    assert costs_tax.tick_table_errors(good["value"]) == []
    for doc in (base, tick_doc):
        def f(d):
            d["tax_constants"]["values"]["nse_tick_size"] = copy.deepcopy(good)
            bad(d["tax_constants"]["values"]["nse_tick_size"]["value"])
        errs = _mut(doc, f)
        mine = [e for e in errs if e.startswith("FAIL tax_constants.values.nse_tick_size:")]
        assert mine, errs
        # the rows are not blamed for the table: no row error re-derived against a broken table
        assert not [e for e in errs if "todays_list row" in e], errs


def test_a_malformed_published_tick_table_is_dropped_alone_and_the_row_ticks_stay(tick_doc):
    """M4: the publish gate drops only the table (its message names tax_constants.values.nse_tick_size first); the
    BUY rows keep their nse_tick (worked out by the engine from the costs file, re-checked by the full validator)."""
    import run_daily
    doc = copy.deepcopy(tick_doc)
    doc["tax_constants"]["values"]["nse_tick_size"]["value"]["bands"] = "x"
    ticks = {r["symbol"]: r["nse_tick"] for r in doc["todays_list"]["buy"]}
    assert ticks
    assert any(e.startswith("FAIL tax_constants.values.nse_tick_size:") for e in V.validate(doc, "2.1"))
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [], errors[:3]
    assert len(lines) == 1 and "nse_tick_size dropped" in lines[0], lines
    assert "nse_tick_size" not in doc["tax_constants"]["values"]
    assert {r["symbol"]: r["nse_tick"] for r in doc["todays_list"]["buy"]} == ticks
    assert V.validate(doc, "2.1") == []


def test_trim_below_one_share_is_a_price_rule_not_applied_across_a_demerger():
    """Audit Q1B M5: Python mirror of wealth_core.js PRICE_RULE_CODES (it has TRIM_BELOW_ONE_SHARE). Across an
    unadjusted demerger the 'trim is less than one share' WATCH D22d row is not shown, only the DEMERGER_CHECK."""
    assert "TRIM_BELOW_ONE_SHARE" in tl.PRICE_RULE_CODES
    alerts = [{"code": "DEMERGER_CHECK", "rule": "DATA", "severity": "WATCH"},
              {"code": "TRIM_BELOW_ONE_SHARE", "rule": "D22d", "severity": "WATCH"}]
    r = tl.holding_verdict(alerts)
    assert (r["verdict"], r["rules"], r["basis"]) == ("WATCH", ["DATA"], ["DEMERGER_CHECK"])
    plain = tl.holding_verdict([alerts[1]])
    assert plain["verdict"] == "WATCH" and plain["rules"] == ["D22d"]


def test_every_no_new_buys_reason_has_plain_words():
    """Audit 02-13: every reason pipeline.run can add to no_new_buys_reasons is in BLOCK_TEXT (the banner showed the bare
    code STORE_NOT_VERIFIED) and in the contract's list."""
    import re
    src = (H.ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'nnb\.append\("([A-Z_]+)"\)', src)) | {"REGIME_RISK_OFF", "REGIME_UNKNOWN",
                                                                     "QUALITY_LISTS_STALE", "QUALITY_LISTS_MISSING"}
    assert {"STORE_NOT_VERIFIED", "SESSION_MISMATCH", "PAUSED"} <= codes
    assert codes <= set(tl.BLOCK_TEXT), codes - set(tl.BLOCK_TEXT)
    c = json.loads((H.ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))
    text = c["properties"]["freshness"]["properties"]["no_new_buys_reasons"]["description"]
    assert all(x in text for x in codes)
