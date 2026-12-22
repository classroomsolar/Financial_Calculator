"""Batch 6A (plan v2, PROJECT_MASTER section 7.2.2): the review fixes. SYNTHETIC data only.

  6A.1  STT out of the capital-gains basis and the sale deductions (Python + JS vectors); every tax / fee constant
        of engine/config/costs_tax.json carries a source and a date.
  (the later steps add their own tests below)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

import costs_tax

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
VEC = json.loads((REPO / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ============================================================================ 6A.1 STT
def test_trade_cost_splits_stt_from_the_tax_deductible_charges():
    b = costs_tax.trade_cost("buy", 100000, "2026-03-02", include_slippage=False)
    assert b["stt_inr"] == pytest.approx(100.0)
    assert b["tax_deductible_inr"] == pytest.approx(b["total_inr"] - 100.0, abs=1e-4)
    assert b["total_inr"] == pytest.approx(118.7406, abs=1e-4)       # the cash cost still includes STT
    s = costs_tax.trade_cost("sell", 110000, "2026-12-04")
    assert s["stt_inr"] == pytest.approx(110.0) and s["parts_inr"]["stt"] == pytest.approx(110.0)
    assert s["tax_deductible_inr"] == pytest.approx(s["total_inr"] - 110.0, abs=1e-4)


@pytest.mark.parametrize("v", VEC["taxable_gain"], ids=lambda v: v["id"])
def test_taxable_gain_vectors_keep_stt_out(v):
    sc = costs_tax.trade_cost("sell", v["sell"]["value"], v["sell"]["on"], include_slippage=v["sell"]["include_slippage"],
                              liquidity_bucket=v["sell"]["bucket"])
    bc = costs_tax.trade_cost("buy", v["buy"]["value"], v["buy"]["on"], include_slippage=v["buy"]["include_slippage"],
                              liquidity_bucket=v["buy"]["bucket"])
    g = costs_tax.taxable_gain(v["sell"]["value"], sc, v["purchase_value"], bc, v["share"])
    assert g == pytest.approx(v["expect"]["taxable_gain"], abs=1e-3)
    # the gain with STT inside the basis and the deductions is lower by exactly the STT of both legs
    assert g - v["expect"]["gain_if_stt_were_deducted"] == pytest.approx(sc["stt_inr"] + v["share"] * bc["stt_inr"],
                                                                         abs=1e-3)


@pytest.mark.parametrize("v", VEC["trade_cost"])
def test_trade_cost_vectors_carry_the_stt_split(v):
    r = costs_tax.trade_cost(v["side"], v["value"], v["on"], liquidity_bucket=v["bucket"],
                             include_slippage=v["include_slippage"])
    assert r["stt_inr"] == pytest.approx(v["expected_stt_inr"], abs=1e-4)
    assert r["tax_deductible_inr"] == pytest.approx(v["expected_tax_deductible_inr"], abs=1e-4)


def test_backtest_realised_gain_excludes_stt_but_cash_pays_it(tmp_path):
    """engine/backtest.py: the realised gain fy_tax sees = sale value - sell charges without STT - share of the buy
    (value + buy charges without STT). Before 6A.1 the basis and the deduction both carried STT."""
    from tests.test_backtest import make_engine, settings
    eng, info = make_engine(tmp_path, n_sessions=700, start="2023-01-02")
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    res = eng.simulate(settings(regime="off"))
    buys = {(t["symbol"], t["trade_date"]): t for t in res["trades"] if t["side"] == "buy"}
    sells = [t for t in res["trades"] if t["side"] == "sell"]
    assert sells
    for t in sells:
        b = buys[(t["symbol"], t["buy_date"])]
        bc = costs_tax.trade_cost("buy", b["value_inr"], b["trade_date"], liquidity_bucket=b["liquidity_bucket"],
                                  constants=COSTS)
        sc = costs_tax.trade_cost("sell", t["value_inr"], t["trade_date"], liquidity_bucket=t["liquidity_bucket"],
                                  constants=COSTS)
        share = t["quantity"] / b["quantity"]
        want = costs_tax.taxable_gain(t["value_inr"], sc, b["value_inr"], bc, share)
        assert t["realised_gain_inr"] == pytest.approx(want, abs=0.05), t
        with_stt = t["value_inr"] - sc["total_inr"] - share * (b["value_inr"] + bc["total_inr"])
        assert t["realised_gain_inr"] - with_stt == pytest.approx(sc["stt_inr"] + share * bc["stt_inr"], abs=0.05)
        assert abs(t["cost_inr"] - sc["total_inr"]) <= 0.01          # the cash cost still includes STT


def test_algo_backtest_tax_gain_excludes_stt(tmp_path):
    """engine/algo/algo_backtest.py: tax uses the gain without STT; the trade's net P&L (cash) still pays it."""
    from algo import algo_backtest as ab
    from algo.signals import SignalEngine
    from tests import backtest_fixtures as bf
    info = bf.write_store(tmp_path / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    bcfg = json.loads((ENGINE / "config" / "backtest.json").read_text(encoding="utf-8"))
    cfg = ab.load_cfg()
    data = ab.AlgoData.from_store(tmp_path / "a", sectors=sectors, fixed_universe=syms, model=model, bcfg=bcfg,
                                  bench=None)
    eng = SignalEngine(data, cfg)
    days = data.calendar[260:]
    st = next(s for s in cfg["strategies"] if s["id"] == "ma_cross_20_50")
    sigs = {}
    for day in days:
        for h in eng.signals_on(day):
            if h["strategy"] == st["id"]:
                sigs.setdefault(day, []).append(h)
    kw = dict(variant="next_open", capital=1_000_000.0, sizing=cfg["sizing"], costs=COSTS, max_wait=5, regime=None)
    post = ab.simulate(eng, st, days, sigs, pay_tax=True, **kw)
    assert post["trades"]
    for t in post["trades"]:
        # tax_gain_inr = the gain fy_tax sees; it is above the cash P&L by the STT of both legs (> 0)
        assert t["tax_gain_inr"] > t["net_pnl_inr"]
        assert t["tax_gain_inr"] - t["net_pnl_inr"] < 0.0021 * (t["basis_inr"] + abs(t["net_pnl_inr"])) + 1
    # tax paid per FY = fy_tax on exactly those gains (carry-forward chained)
    st_cf = lt_cf = 0.0
    for fy in sorted(post["tax_by_fy"]):
        rows = [{"buy_date": t["entry_date"], "sell_date": t["exit_date"], "gain_inr": t["tax_gain_inr"]}
                for t in post["trades"] if costs_tax.financial_year(t["exit_date"]) == fy]
        exp = costs_tax.fy_tax(rows, carried_stcl=st_cf, carried_ltcl=lt_cf, constants=COSTS)
        assert post["tax_by_fy"][fy] == pytest.approx(exp["tax_inr"], abs=0.5)
        st_cf, lt_cf = exp["carry_forward_stcl"], exp["carry_forward_ltcl"]


def test_stt_rule_is_a_dated_sourced_constant_and_cited():
    e = COSTS["capital_gains_listed_equity_and_equity_mf"]["stt_deductible_in_capital_gains"][0]
    assert e["value"] is False and e["source"].startswith("https://www.incometaxindia.gov.in/")
    assert ISO.match(e["effective_from"]) and "s.48" in e["law"]
    assert "to verify" in e["law"]                     # the new-Act section is not cited until verified
    assert "s.48" in costs_tax.STT_TAX_RULE and "to verify" in costs_tax.STT_TAX_RULE


def _constants(node, path=""):
    """Every dated constant entry (a dict with a 'value') of costs_tax.json, with its path."""
    if isinstance(node, list):
        for i, x in enumerate(node):
            yield from _constants(x, f"{path}[{i}]")
    elif isinstance(node, dict):
        if "value" in node:
            yield path, node
            return
        for k, v in node.items():
            if not k.startswith("_"):
                yield from _constants(v, f"{path}.{k}")


def test_every_tax_and_fee_constant_carries_a_source_and_a_date():
    found = list(_constants(COSTS))
    assert len(found) >= 20
    filled = [(p, e) for p, e in found if e.get("value") is not None]
    bad = [p for p, e in filled if not (isinstance(e.get("source"), str) and e["source"].strip()
                                        and isinstance(e.get("effective_from"), str) and ISO.match(e["effective_from"]))]
    assert bad == [], bad
    # a value not known yet is null with status TO_FILL and the place it will come from - never a guessed number
    empty = [(p, e) for p, e in found if e.get("value") is None]
    assert all(e.get("status") == "TO_FILL" and e.get("source") for _, e in empty), empty[:2]
    # a section without per-entry dates (the 1961 -> 2025 section map) carries a source, a status and the file's
    # review date
    sm = COSTS["section_map_1961_to_2025"]
    assert sm.get("_source") and sm.get("_status") and ISO.match(COSTS["_reviewed_on"])
    # every trading-cost and capital-gains key is a list of dated entries (none typed as a bare number)
    for sec in ("trading_costs_equity_delivery_nse", "capital_gains_listed_equity_and_equity_mf", "other_instruments"):
        for k, v in COSTS[sec].items():
            if not k.startswith("_"):
                assert isinstance(v, list) and v, (sec, k)


def test_the_222_48_round_trip_test_is_unchanged():
    src = (ENGINE / "tests" / "test_research_kit.py").read_text(encoding="utf-8")
    assert "statutory == pytest.approx(222.4812, abs=1e-3)" in src


# ============================================================================ shared fixture: a weekly-check run
import copy                                    # noqa: E402
import datetime as _dt                         # noqa: E402
import shutil                                  # noqa: E402

import decision_helpers as H                   # noqa: E402
import validate_latest_json as V               # noqa: E402
from decision import prices as dprices         # noqa: E402
from decision import todays_list as tl         # noqa: E402
from universe import store                     # noqa: E402

NOON = _dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)        # Monday morning on the Friday 4 Dec close


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return H.env(tmp_path_factory.mktemp("b6a_env"), now=NOON)


@pytest.fixture(scope="module")
def base(env):
    doc = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)["doc"]
    assert V.validate(doc, "2.1") == []
    assert doc["todays_list"]["weekly_check"] is True and doc["todays_list"]["buy"]
    return doc


def _rebuild(doc):
    t = doc["todays_list"]
    return tl.build(doc, mode=t["built_by_mode"], finished_ist=t["published_ist"], stock_news=doc.get("stock_news"),
                    themes_by_symbol={}, news=t["news_status"], verdict=tl.load_verdict())


def _with(doc, t):
    d = copy.deepcopy(doc)
    d["todays_list"] = t
    return d


# ============================================================================ 6A.2 weekly check (D40)
def test_a_list_that_is_not_a_weekly_check_has_no_rank_buy_row(base):
    d = copy.deepcopy(base)
    d["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] = False
    d["actions"] = [a for a in d["actions"] if a["action"] != "BUY"]        # the model buys only at the check too
    t = _rebuild(d)
    assert t["buy"] == [] and t["weekly_check"] is False and t["weekly_check_text"].startswith("Not a weekly-check list")
    n = len(base["todays_list"]["buy"]) + len(base["todays_list"]["watch"])
    assert len(t["watch"]) == n and all("NEXT_WEEKLY_CHECK" in r["blocked_by"] for r in t["watch"])
    mondays = [r for r in t["watch"] if r["blocked_by"] == ["NEXT_WEEKLY_CHECK"]]
    assert len(mondays) == len(base["todays_list"]["buy"])
    assert all(r["reason"].startswith("WATCH (Monday candidate):") for r in mondays)
    assert t["counts"]["watch_next_weekly_check"] == n and t["buy_status"] == "OPEN"     # not a day-wide block
    assert V.validate(_with(d, t), "2.1") == []
    # the validator re-derives the rule: the weekly list's BUY rows on a non-weekly day fail
    errs = V.validate(_with(d, copy.deepcopy(base["todays_list"])), "2.1")
    assert any("not a weekly check" in e for e in errs), errs[:4]
    # ... and a NEXT_WEEKLY_CHECK code on a weekly-check list fails too
    bad = copy.deepcopy(base["todays_list"])
    bad["watch"][0]["blocked_by"].append("NEXT_WEEKLY_CHECK")
    bad["list_hash"] = tl.recompute_hash(bad)
    assert any("NEXT_WEEKLY_CHECK on a row" in e for e in V.validate(_with(base, bad), "2.1"))


def test_an_unknown_weekly_flag_is_not_a_weekly_check(base):
    d = copy.deepcopy(base)
    d["pipeline_status"]["sources"].pop("engine_mode")
    assert tl.weekly_check(d) is False and _rebuild(d)["buy"] == []


def test_the_pipeline_weekly_flag_follows_the_weeks_last_session(env):
    """Monday morning (Friday close) and the Saturday weekly run are weekly checks; the evening run on a Thursday
    close is not."""
    sat = _dt.datetime(2026, 12, 5, 9, 0, tzinfo=H.IST)
    doc = H.run(env, now=sat, mode="weekly", clock=lambda: sat)["doc"]
    assert doc["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] is True
    assert doc["todays_list"]["weekly_check"] is True and V.validate(doc, "2.1") == []
    thu = _dt.datetime(2026, 12, 3, 20, 10, tzinfo=H.IST)
    e2 = H.env(env["store"].parent / "thu_env", now=thu, asof=_dt.date(2026, 12, 3))
    doc = H.run(e2, now=thu, mode="evening", clock=lambda: thu)["doc"]
    assert doc["data_asof"] == "2026-12-03"
    assert doc["todays_list"]["weekly_check"] is False and doc["todays_list"]["buy"] == []
    assert all("NEXT_WEEKLY_CHECK" in r["blocked_by"] for r in doc["todays_list"]["watch"])
    for m in doc["mf_navs"]:                       # the test env's fund file is of 4 Dec, one day after this run
        m["nav_date"] = "2026-12-02"
    assert V.validate(doc, "2.1") == []


# ============================================================================ 6A.4 checks passed
@pytest.mark.parametrize("v", VEC["checks_passed"], ids=lambda v: v["id"])
def test_checks_passed_vectors(v):
    assert tl.checks_passed(v["inputs"]) == v["expect"]


@pytest.mark.parametrize("v", VEC["check_inputs"], ids=lambda v: v["id"])
def test_check_inputs_vectors(v):
    ns = (v["latest"].get("todays_list") or {}).get("news_status") if isinstance(v["latest"].get("todays_list"), dict) else None
    assert tl.check_inputs(v["latest"], v["symbol"], ns) == v["expect"]


def test_nothing_upgrades_and_not_read_papers_touch_no_other_pill():
    b = next(v for v in VEC["checks_passed"] if v["id"] == "CP1")["inputs"]
    assert tl.checks_passed({**b, "news": "POSITIVE"}) == tl.checks_passed({**b, "news": "NEUTRAL"})
    ref = tl.checks_passed(b)
    miss = tl.checks_passed({**b, "newspapers": "MISSING", "news": "MISSING"})
    assert [p for p in miss["pills"] if p["id"] != "NEWSPAPERS"] == [p for p in ref["pills"] if p["id"] != "NEWSPAPERS"]
    for bad in ({"red_flag": "SUSPECTED"}, {"red_flag": "CONFIRMED"}, {"regime": "RISK_OFF"}, {"data": "STALE"},
                {"series": "BZ"}, {"liquidity": "BOTTOM_10PCT"}, {"news": "NEGATIVE"}, {"filings": "FAILED"}):
        assert tl.checks_passed({**b, **bad})["passed"] < ref["passed"], bad
    assert [p["id"] for p in ref["pills"]] == list(tl.CHECK_IDS)


def test_every_row_carries_the_pills_and_a_buy_row_has_no_failed_check(base):
    t = base["todays_list"]
    for r in t["buy"] + t["watch"]:
        assert r["checks"] == tl.checks_passed(tl.check_inputs(base, r["symbol"], t["news_status"]))
        assert "confidence" not in r
    assert all(not r["checks"]["failed"] for r in t["buy"])
    assert "confidence" not in t["rules"] and "position_confidence" not in t["rules"] and t["rules"]["checks"] == tl.CHECKS_RULE
    # the validator re-derives the pills: a pill lifted to PASS, or a count changed, is refused
    bad = copy.deepcopy(t)
    i = next(i for i, r in enumerate(bad["watch"]) if r["checks"]["failed"] or r["checks"]["warned"])
    p = next(p for p in bad["watch"][i]["checks"]["pills"] if p["state"] in ("FAIL", "WARN"))
    p["state"] = "PASS"
    bad["list_hash"] = tl.recompute_hash(bad)
    assert any("checks" in e and "differ from the rule" in e for e in V.validate(_with(base, bad), "2.1"))


# ============================================================================ 6A.7 surveillance series BE / BZ
def _series_store(env, tmp_path, sym, series):
    dst = tmp_path / "store"
    shutil.copytree(env["store"], dst)
    cols = {"raw": store.RAW_COLUMNS, "adj": store.ADJ_COLUMNS}
    for sub in ("raw", "adj"):
        p = dst / sub / f"{sym}.csv.gz"
        bars = store.read_bars(p)
        bars[-1]["series"] = series
        store.write_gz(p, store.to_csv_bytes(bars, cols[sub]))
    return dst


@pytest.mark.parametrize("series", ["BE", "BZ"])
def test_a_latest_bar_in_series_be_or_bz_is_never_buy(env, base, tmp_path, series):
    sym = base["todays_list"]["buy"][0]["symbol"]
    doc = H.run(dict(env, store=_series_store(env, tmp_path, sym, series)), now=NOON, clock=lambda: NOON)["doc"]
    assert V.validate(doc, "2.1") == []
    w = next(x for x in doc["watchlist"] if x["symbol"] == sym)
    assert f"SURVEILLANCE_SERIES {series}" in w["flags"] and "SURVEILLANCE_SERIES" in w["reasons"]
    assert w["decision"] == "HOLD" and w["rank"] is not None                       # still ranked, no BUY label
    assert sym not in {a["symbol"] for a in doc["actions"] if a["action"] == "BUY"}
    t = doc["todays_list"]
    assert sym not in {r["symbol"] for r in t["buy"]}
    row = next(r for r in t["watch"] if r["symbol"] == sym)
    assert "SURVEILLANCE_SERIES" in row["blocked_by"]
    assert {p["id"]: p["state"] for p in row["checks"]["pills"]}["LIQUIDITY_SERIES"] == "FAIL"
    assert any(x["rule"].startswith("6A.7") for x in row["reasons"])
    # the validator refuses the earlier list (with the stock as BUY) on these sections
    errs = V.validate(_with(doc, copy.deepcopy(base["todays_list"])), "2.1")
    assert any(sym in e and ("hard-rule gate" in e or "rank-model row" in e) for e in errs), errs[:4]


def test_symbol_prices_flags_only_the_surveillance_series(env, tmp_path):
    ps = dprices.PriceStore(_series_store(env, tmp_path, "SYN001", "BE"))
    model = json.loads((ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    asof = H.ASOF.isoformat()
    calendar = sorted({b["date"] for b in ps.adj("SYN001")})
    out = dprices.symbol_prices(ps, "SYN001", asof, calendar, model)
    assert "SURVEILLANCE_SERIES BE" in out["flags"] and out["ok"] is True
    out2 = dprices.symbol_prices(ps, "SYN002", asof, calendar, model)
    assert not any(f.startswith("SURVEILLANCE_SERIES") for f in out2["flags"])
    assert dprices.SURVEILLANCE_SERIES == tl.SURVEILLANCE_SERIES == ("BE", "BZ")


# ============================================================================ 6A.3 algo BUY layer out; labels
def test_algo_buy_signals_are_research_only_and_exits_still_block(base):
    t = base["todays_list"]
    assert all(r["sources"] == ["QUANT"] for r in t["buy"])
    assert all(r["sources"] in ([], ["QUANT"]) and r["candidate_from"] == ["QUANT"] for r in t["watch"])
    assert base["algo"]["status_labels"] == {"ACTIVE": "Passed screen (not proven)", "INFORMATION_ONLY": "Information only"}
    assert "Algo Lab" in t["rules"]["algo"] and "decision 25" in t["rules"]["algo"] and "decision 26" in t["rules"]["algo"]
    for name in ("ALGO_ONLY_AVOID_IS_WATCH", "DOWNGRADE_WHEN_QUANT_AVOID", "QUANT_AVOID_RULE", "CONFIDENCE_RULE",
                 "POSITION_CONFIDENCE_RULE", "confidence"):
        assert not hasattr(tl, name), name
    assert tl.BLOCK_ON_ACTIVE_ALGO_EXIT is True


# ============================================================================ 6A.5 algo stats basis + EXIT stats
def test_post_tax_excess_is_derived_only_from_the_stats_files_own_numbers():
    # The weekly algo-stats job (first run 12 Dec 2026) writes excess_return_pct_post_tax itself; the fallbacks for an
    # older file are pinned on a copy of that record (G127: engine/tests/fixtures/algo_stats_2026_12_13.json).
    import copy
    from algo import live
    stats = json.loads((ENGINE / "tests" / "fixtures" / "algo_stats_2026_12_13.json").read_text(encoding="utf-8"))
    rec = stats["strategies"]["ma_cross_20_50"]
    lv = live._stats_view(rec, "next_open", "BUY", stats)
    assert lv["excess_return_pct_post_tax"] == rec["next_open"]["excess_return_pct_post_tax"]
    assert lv["excess_post_tax_source"] == "algo_stats.json excess_return_pct_post_tax"
    assert lv["basis"]["excess_return_pct"].startswith("pre-tax") and lv["basis"]["excess_return_pct_post_tax"].startswith("post-tax")
    assert lv["vs_benchmark"]["basis"].startswith("pre-tax")
    # a stats file written after 6A carries the field itself: it wins
    rec2 = copy.deepcopy(rec)
    rec2["next_open"]["excess_return_pct_post_tax"] = -1.25
    assert live._stats_view(rec2, "next_open", "BUY", stats)["excess_return_pct_post_tax"] == -1.25


def test_post_tax_excess_fallback_matches_stats_comparison_g127(tmp_path):
    """G127 (AR-A07): on the pinned 13 Dec copy the fallback for ma_cross_20_50 equals the file's own -3.6947 (the
    post-tax comparison), never the old -2.5223 (end value at the window end 11 Dec over a comparison ending 8 Dec).
    Without the post-tax comparison the derivation runs only when the comparison spans exactly the stats window, from
    the post-tax curve's first value; otherwise the number is missing, never a guess."""
    import copy
    from algo import live
    stats = json.loads((ENGINE / "tests" / "fixtures" / "algo_stats_2026_12_13.json").read_text(encoding="utf-8"))
    rec = copy.deepcopy(stats["strategies"]["ma_cross_20_50"])
    n = rec["next_open"]
    assert n["excess_return_pct_post_tax"] == -3.6947 and n["vs_benchmark"]["to"] == "2026-12-08"
    n.pop("excess_return_pct_post_tax")
    v = live._stats_view(rec, "next_open", "BUY", stats)
    assert v["excess_return_pct_post_tax"] == -3.6947 and "vs_benchmark_post_tax" in v["excess_post_tax_source"]
    # no post-tax comparison: the window ends 11 Dec, the comparison 8 Dec -> missing (not -2.5223)
    n.pop("vs_benchmark_post_tax")
    v = live._stats_view(rec, "next_open", "BUY", stats)
    assert v["excess_return_pct_post_tax"] is None and v["excess_post_tax_source"] is None
    # SYNTHETIC run whose comparison spans the whole window: the derived number equals the post-tax comparison
    from algo import algo_backtest as ab
    from tests import backtest_fixtures as bf
    info = bf.write_store(tmp_path / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    res = ab.run(tmp_path / "a", fixed_universe=syms, sectors={s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in
                                                               enumerate(syms)}, warmup=260, run_date="2026-12-09")
    checked = 0
    for sid, r in res["strategies"].items():
        if r["side"] != "BUY" or (r["next_open"].get("vs_benchmark_post_tax") or {}).get("status") != "OK":
            continue
        want = r["next_open"]["vs_benchmark_post_tax"]["excess_return_pct"]
        assert r["next_open"]["start_value_inr_post_tax"] == res["capital_inr"]
        r2 = copy.deepcopy(r)
        r2["next_open"].pop("excess_return_pct_post_tax")
        r2["next_open"].pop("vs_benchmark_post_tax")
        got = live._stats_view(r2, "next_open", "BUY", res)
        assert got["excess_return_pct_post_tax"] == pytest.approx(want, abs=1.5e-4), sid
        assert "derived" in got["excess_post_tax_source"]
        checked += 1
    assert checked >= 3


def test_exit_strategies_show_their_own_event_stats_and_too_few_events():
    from algo import live
    stats = json.loads((ENGINE / "config" / "algo_stats.json").read_text(encoding="utf-8"))
    for sid, rec in stats["strategies"].items():
        if rec["side"] == "BUY":
            continue
        v = live._stats_view(rec, "next_open", rec["side"], stats)
        n = rec["next_open"]
        assert v["events"] == n["events"] and v["mean_excess_pct"] == n["mean_excess_pct"]
        assert v["last_12m_events"] == n["last_12m"]["events"] and v["min_events"] == stats["activation"]["exit_min_events"]
        assert v["enough_events"] is (n["events"] >= 60) and v["last_12m_enough_events"] is (n["last_12m"]["events"] >= 60)
        assert "no costs, no tax" in v["basis"]
    few = {"next_open": {"events": 41, "mean_excess_pct": -0.2, "last_12m": {"events": 12, "mean_excess_pct": -0.1}}}
    v = live._stats_view(few, "next_open", "EXIT", stats)
    assert v["enough_events"] is False and v["last_12m_enough_events"] is False


def test_algo_backtest_writes_the_basis_post_tax_excess_and_exit_sample_flags(tmp_path):
    from algo import algo_backtest as ab
    from tests import backtest_fixtures as bf
    info = bf.write_store(tmp_path / "a", n_syms=24, n_sessions=420, seed=11)
    syms = info["symbols"]
    sectors = {s: bf.SECTORS[i % len(bf.SECTORS)] for i, s in enumerate(syms)}
    res = ab.run(tmp_path / "a", fixed_universe=syms, sectors=sectors, warmup=260, run_date="2026-12-09")
    for sid, rec in res["strategies"].items():
        n = rec["next_open"]
        if rec["side"] == "BUY":
            assert n["basis"] == ab.BASIS_BUY and "excess_return_pct_post_tax" in n
            if n["vs_benchmark"].get("status") == "OK":
                assert n["vs_benchmark"]["basis"].startswith("pre-tax")
                assert n["vs_benchmark_post_tax"]["basis"].startswith("post-tax")
                assert n["excess_return_pct_post_tax"] == n["vs_benchmark_post_tax"]["excess_return_pct"]
        else:
            assert n["min_events"] == 60 and n["enough_events"] is (n["events"] >= 60)
            assert n["basis"] == ab.BASIS_EXIT and "enough_events" in n["last_12m"]


# ============================================================================ 6A.8 index-fund tax shadow (code only)
def _tri(start, end, v0, v1, n=12):
    d0, d1 = _dt.date.fromisoformat(start), _dt.date.fromisoformat(end)
    step = (d1 - d0) / n
    return [[(d0 + step * i).isoformat() if i < n else end, v0 + (v1 - v0) * i / n] for i in range(n + 1)]


def test_index_fund_shadow_worked_long_term_example():
    """SYNTHETIC: a TRI up 21% over 2 years, a synthetic expense ratio of 0.5% a year (test input only - the real
    value is filled at step 6.9 from the AMC factsheet), exit load 1% only within 365 days (not applied).
    Tax only at the end, long-term, with the rates and the exemption of costs_tax.json on the sale date."""
    import backtest as bt
    curve = _tri("2023-01-02", "2025-01-02", 100.0, 121.0)
    fund = {"expense_ratio_pct": 0.5, "exit_load_pct": 1.0, "exit_load_within_days": 365}
    r = bt.index_fund_shadow(curve, index_key="NIFTY 50 TRI", costs=COSTS, fund=fund, start_value=1_000_000.0)
    assert r["status"] == "ok" and r["term"] == "LONG_TERM" and r["exit_load_inr"] == 0.0
    days = (_dt.date(2025, 1, 2) - _dt.date(2023, 1, 2)).days                     # 731
    nav = 1_000_000.0 * 1.21 * (1 - 0.005) ** (days / 365.0)
    assert r["end_value_before_tax"] == pytest.approx(nav, abs=0.01)
    cg = COSTS["capital_gains_listed_equity_and_equity_mf"]
    rate, _ = costs_tax.rate_on(cg["ltcg_rate"], "2025-01-02")
    exempt, _ = costs_tax.rate_on(cg["ltcg_annual_exemption_inr"], "2025-01-02")
    cess, _ = costs_tax.rate_on(cg["health_education_cess"], "2025-01-02")
    gain = nav - 1_000_000.0
    tax = (gain - exempt) * rate * (1 + cess)
    assert r["gain_inr"] == pytest.approx(gain, abs=0.01) and r["tax_inr"] == pytest.approx(tax, abs=0.05)
    assert r["end_value_after_tax"] == pytest.approx(nav - tax, abs=0.05)
    assert r["cagr_after_tax"] == pytest.approx(((nav - tax) / 1e6) ** (365.25 / days) - 1, abs=1e-7)
    # no tax while the fund holds: every point before the end is the TRI less the expense ratio only
    for (d, v), (_, tri) in zip(r["equity_curve"], curve):
        k = (_dt.date.fromisoformat(d) - _dt.date(2023, 1, 2)).days
        assert v == pytest.approx(1e6 * tri / 100.0 * 0.995 ** (k / 365.0), abs=0.01)


def test_index_fund_shadow_short_term_with_exit_load():
    import backtest as bt
    curve = _tri("2025-03-03", "2025-09-01", 100.0, 110.0, n=6)
    fund = {"expense_ratio_pct": 0.2, "exit_load_pct": 0.25, "exit_load_within_days": 365}
    r = bt.index_fund_shadow(curve, index_key="NIFTY200 MOMENTUM 30 TRI", costs=COSTS, fund=fund, start_value=100_000.0)
    days = (_dt.date(2025, 9, 1) - _dt.date(2025, 3, 3)).days
    nav = 100_000.0 * 1.10 * (1 - 0.002) ** (days / 365.0)
    load = nav * 0.0025
    rate, _ = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"], "2025-09-01")
    cess, _ = costs_tax.rate_on(COSTS["capital_gains_listed_equity_and_equity_mf"]["health_education_cess"], "2025-09-01")
    assert r["term"] == "SHORT_TERM" and r["exit_load_inr"] == pytest.approx(load, abs=0.01)
    assert r["tax_inr"] == pytest.approx((nav - load - 100_000.0) * rate * (1 + cess), abs=0.05)


def test_index_fund_shadow_is_missing_not_zero_until_the_config_is_filled():
    import backtest as bt
    blk = COSTS["index_fund_tax_shadow"]
    assert set(blk["funds"]) == set(bt.BENCH_KEYS)
    for key, f in blk["funds"].items():
        for field in bt.SHADOW_FIELDS:
            e = f[field]
            if e["value"] is not None:     # MB-1b / G267 (G050): filled only from a dated, sourced primary entry
                assert e["status"] == "VERIFIED" and e["effective_from"], (key, field)
                assert ("amfiindia.com" in e["source"]) if field == "expense_ratio_pct" \
                    else ("Scheme Information Document" in e["source"] and e["source_text"]), (key, field)
                continue
            assert e["status"] in ("TO_FILL", "MISSING"), (key, field)
    empty = copy.deepcopy(COSTS)           # G267 filled the exit loads; a copy with them null = not filled yet
    for f in empty["index_fund_tax_shadow"]["funds"].values():
        for field in ("exit_load_pct", "exit_load_within_days"):
            f[field].update(value=None, status="MISSING")
    r = bt.index_fund_shadow(_tri("2023-01-02", "2025-01-02", 100.0, 121.0), index_key="NIFTY 50 TRI", costs=empty)
    assert r["status"] == "NOT_COMPUTED" and "exit_load_pct" in r["reason"] and "step 6.9" in r["reason"]
    assert r["end_value_after_tax"] is None and r["tax_inr"] is None and r["equity_curve"] == []
    # a partly filled block is still not computed (and a zero expense ratio, once sourced, is a real value)
    r = bt.index_fund_shadow(_tri("2023-01-02", "2025-01-02", 100.0, 121.0), index_key="NIFTY 50 TRI", costs=empty,
                             fund={"expense_ratio_pct": 0.0})
    assert r["status"] == "NOT_COMPUTED" and "exit_load_pct" in r["reason"] and "expense_ratio_pct" not in r["reason"]
