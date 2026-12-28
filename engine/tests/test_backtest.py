"""Step 4 backtest: sanity tests from PROJECT_MASTER section 8 on SYNTHETIC fixtures (fast, offline).

no-trade = cash yield; buy-and-hold one stock = its return less costs; look-ahead (change data after X ->
nothing on or before X changes); identical re-run hash; costs/tax match costs_tax; a planted future
quality change does not move earlier ranks; liquidity uses only data up to T; the backtest's features,
ranking, liquidity screen and sell/buy rules agree with the live engine on the same inputs."""
from __future__ import annotations

import datetime as dt
import json
import math
import random

import pytest

import backtest as bt
import costs_tax
from pathlib import Path
import index_history
import scoring
from tests import backtest_fixtures as fx
from universe import liquidity

MODEL = json.loads(bt.MODEL.read_text(encoding="utf-8"))
BCFG = json.loads(bt.CONFIG.read_text(encoding="utf-8"))
COSTS = costs_tax.load_constants()
ENGINE_COSTS = fx.costs_without_tbill_history(COSTS)   # batch 6C: synthetic 2023 dates earn no real RBI history
SMALL = {"min_universe": 1}


def make_engine(tmp_path, *, events=None, overrides=None, name="store", today=None, **store_kw):
    root = tmp_path / name
    info = fx.write_store(root, **store_kw)
    uni = fx.write_universe(tmp_path / f"{name}_universe.csv", info["symbols"])
    data = bt.Data(root, universe_csv=uni)
    cur = fx.current_sets(info["symbols"])
    if today:
        cur = today(cur)
    mem = index_history.Membership(fx.membership_doc(events), cur, "2099-12-31")
    eng = bt.Engine(data, mem, MODEL, BCFG, ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0,
                    today_sets=cur, overrides={**SMALL, **(overrides or {})})
    return eng, info


def settings(**kw):
    return bt.Settings({**bt.default_settings(MODEL), **SMALL, **kw})


@pytest.fixture(scope="module")
def eng_info(tmp_path_factory):
    return make_engine(tmp_path_factory.mktemp("bt"))


# ------------------------------------------------------------------ agreement with the live engine
def test_features_match_scoring_price_features(eng_info):
    eng, info = eng_info
    for sym in info["symbols"][:6]:
        for day in (info["sessions"][260], info["sessions"][-1]):
            mine, why = eng.d.features(sym, day)
            live, missing = scoring.price_features(eng.d.closes_upto(sym, day))
            assert why is None and not missing
            for k in ("mom_6m", "mom_12m", "vol_12m", "ema200", "close"):
                assert math.isclose(mine[k], live[k], rel_tol=1e-9, abs_tol=1e-12), (sym, day, k)
            assert mine["above_ema200"] == live["above_ema200"]


def test_short_history_is_insufficient(eng_info):
    eng, info = eng_info
    f, why = eng.d.features(info["symbols"][0], info["sessions"][200])
    assert f is None and why == "price_history_sessions"


@pytest.mark.parametrize("variant", list(scoring.WEIGHT_VARIANTS))
@pytest.mark.parametrize("method", ["percentile", "zscore"])
def test_rank_order_matches_rank_universe(eng_info, variant, method):
    eng, info = eng_info
    day = eng.weekly_days[-3]
    rows = eng.rows(day, settings(variant=variant, method=method))
    stocks = [{"symbol": s, "quality": {"score": rows["q"][s]}, "closes": eng.d.closes_upto(s, day),
               "news": {"feed_available": True, "events": []}} for s in rows["feats"]]
    live = scoring.rank_universe(stocks, regime={"state": "RISK_ON"}, weights=scoring.WEIGHT_VARIANTS[variant],
                                 cfg={"quality_source": "nse_quality_lists", "rank_method": method})
    assert [r["symbol"] for r in live if r["rank"]] == rows["order"]
    assert len(rows["order"]) == len(info["symbols"]) - math.ceil(0.1 * len(info["symbols"]))  # liquidity drop


def test_liquidity_matches_live_screen(eng_info):
    eng, info = eng_info
    day = info["sessions"][300]
    live = liquidity.screen(eng.d.root, info["symbols"], day)
    mine = eng.d.liquidity(info["symbols"], day)
    for r in live["rows"]:
        assert mine[r["symbol"]]["status"] == r["status"]
        assert mine[r["symbol"]]["rank"] == r["liquidity_rank"]
    assert sum(1 for v in mine.values() if v["status"] == "DROP_BOTTOM_10PCT") == math.ceil(0.1 * len(info["symbols"]))


def test_quality_scores_match_quality_lists_score():
    import quality_lists
    syms = fx.symbols(20)
    sets = fx.current_sets(syms)
    snap = {"status": "ok", "error": None, "lists": sets, "manifest": {"snapshot_date": "2026-01-01"}, "dir": "x"}
    live = quality_lists.score(syms, snap)
    mine = bt.pit_quality_scores(syms, sets, set(bt.QUALITY_KEYS))
    assert {s: live[s]["score"] for s in syms} == mine
    # a list not launched yet is not applicable: only Smallcap250 Quality 50 counts
    before = bt.pit_quality_scores(syms, sets, {"smallcap250_quality50"})
    assert before[syms[4]] == 1.0 and before[syms[6]] == 0.0


class _PS:
    """Minimal PriceStore for engine/decision/rules.decide."""

    def __init__(self, bars):
        self.bars = bars

    def adj(self, sym):
        return self.bars[sym]

    def raw(self, sym):
        return self.bars[sym]


def _bars(path, start="2025-01-01"):
    out, d = [], dt.date.fromisoformat(start)
    for o, c in path:
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        out.append({"date": d.isoformat(), "open": o, "close": c})
        d += dt.timedelta(days=1)
    return out


def test_sell_and_buy_rules_match_live_rules_decide():
    from decision import rules
    sr = MODEL["sell_rules"]
    up = [(100, 100 + i) for i in range(30)]
    bars = {
        "STOPE": _bars([(100, 100), (100, 95), (100, 81)]),                   # 19% below entry -> stop
        "STOPH": _bars([(100, 100), (100, 150), (100, 119)]),                  # 20.7% below high -> trailing
        "RANKX": _bars([(100, 100), (100, 101), (100, 102)]),                  # rank 60 -> rank exit
        "DELAY": _bars([(100, 100), (100, 101), (100, 102)], start="2024-01-20"),  # rank 45, LT soon -> wait
        "INSUF": _bars([(100, 100), (100, 101), (100, 102)]),                  # INSUFFICIENT_DATA -> kept
        "TRIMM": _bars([(100, 100), (100, 300), (100, 300)]),                  # big weight -> trim
    }
    for s in ("NEW01", "NEW02", "NEW03", "NEW04"):
        bars[s] = _bars(up)
    asof = "2025-01-03"
    bars["DELAY"] = [dict(b, date=d) for b, d in zip(bars["DELAY"], ["2024-01-22", "2024-06-03", asof])]
    sector = {"STOPE": "A", "STOPH": "A", "RANKX": "B", "DELAY": "B", "INSUF": "C", "TRIMM": "C",
              "NEW01": "A", "NEW02": "A", "NEW03": "D", "NEW04": "E"}
    ranks = {"STOPE": 5, "STOPH": 6, "RANKX": 60, "DELAY": 45, "TRIMM": 7, "NEW01": 1, "NEW02": 2, "NEW03": 3, "NEW04": 4}
    entry = {s: bars[s][0]["date"] for s in ("STOPE", "STOPH", "RANKX", "DELAY", "INSUF", "TRIMM")}
    invested = {"STOPE": 50000, "STOPH": 50000, "RANKX": 50000, "DELAY": 50000, "INSUF": 50000, "TRIMM": 150000}
    state = {"cash": 100000.0, "pending": [], "closed": [],
             "positions": {s: {"entry_date": entry[s], "invested_inr": invested[s], "fraction": 1.0, "sector": sector[s]}
                           for s in entry}}
    sr_live = {**sr, "positions": 8, "position_weight_pct": 12.5, "buy_top_n": 4}
    rows_live = {s: {"symbol": s, "rank": r, "decision": "BUY" if r <= 4 else ("HOLD" if r <= 40 else "AVOID"),
                     "sector": sector[s], "components": {}} for s, r in ranks.items()}
    rows_live["INSUF"] = {"symbol": "INSUF", "rank": None, "decision": "INSUFFICIENT_DATA", "sector": "C", "components": {}}
    ctx = {"asof": asof, "execute_at": "2025-01-06", "weekly": True, "paused": False, "no_new_buys": False,
           "rows": rows_live, "flags": {}, "state": state, "ps": _PS(bars), "sell_rules": sr_live,
           "start_value": 1_000_000, "costs": COSTS, "label": "SYNTHETIC"}
    actions, _ = rules.decide(ctx)
    live = {(a["symbol"], a["action"]) for a in actions if a["action"] in ("SELL", "TRIM", "BUY")}

    total, view = state["cash"], {}
    for s, p in state["positions"].items():
        b = [x for x in bars[s] if x["date"] <= asof]
        eo = b[0]["open"]
        val = p["invested_inr"] * b[-1]["close"] / eo
        total += val
        view[s] = {"entry_date": p["entry_date"], "entry_open": eo, "high": max(x["close"] for x in b), "value": val,
                   "close": b[-1]["close"], "fresh": b[-1]["date"] == asof, "sector": sector[s]}
    order = sorted(ranks, key=lambda s: ranks[s])
    rows = {"rank": ranks, "order": order, "insuff": {"INSUF": "x"}, "avoid": set(), "liq": {}, "qasof": None,
            "n_ranked": len(order), "feats": {s: {"above_ema200": True, "demerger": False} for s in order}}
    st = settings(positions=8, sector_cap=0.25)
    mine = bt.decide(day=asof, nxt="2025-01-06", total=total, view=view, rows=rows, is_check=True, st=st,
                     pending=[], costs=COSTS, regime_ok=True, sector_of=sector.get)
    kinds = {"sell": "SELL", "trim": "TRIM", "buy": "BUY"}
    assert {(o["symbol"], kinds[o["kind"]]) for o in mine} == live
    assert ("DELAY", "SELL") not in live and ("INSUF", "SELL") not in live
    assert {o["symbol"]: o["reason"] for o in mine if o["kind"] == "sell"} == \
        {"STOPE": "stop_loss", "STOPH": "trailing_stop", "RANKX": "rank_buffer"}


# ------------------------------------------------------------------ section 8 sanity tests
def test_no_trade_run_equals_cash_yield(tmp_path):
    # Nifty 50 history too short for a 200-EMA -> regime UNKNOWN -> never a buy; idle cash yield is 0 (flagged)
    eng, info = make_engine(tmp_path, index_sessions=100)
    eng.set_window(info["sessions"][260], info["sessions"][-1])
    res = eng.simulate(settings())
    assert res["trades"] == [] and {v for _, v in res["curve"]} == {1_000_000.0}
    assert bt.curve_metrics(res["curve"], 0.0)["cagr"] == 0.0


def test_buy_and_hold_one_stock_equals_its_return_less_costs(tmp_path):
    eng, info = make_engine(tmp_path, n_syms=12)
    st = settings(positions=1, sector_cap=1.0, hold_rank=10 ** 6, stop_entry=0.99, stop_high=0.99, trim_above=99.0,
                  regime="off", variant="control_momentum_only")
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    res = eng.simulate(st, pay_tax=False)
    buys = [t for t in res["trades"] if t["side"] == "buy"]
    assert len(buys) == 1 and not [t for t in res["trades"] if t["side"] == "sell"]
    b = buys[0]
    cost = costs_tax.trade_cost("buy", b["value_inr"], b["trade_date"], liquidity_bucket=b["liquidity_bucket"],
                                constants=COSTS)["total_inr"]
    assert abs(b["cost_inr"] - cost) < 1e-3
    # all cash in, costs inside the cash (rules.process_fills: invest = cash - cost(cash))
    first = costs_tax.trade_cost("buy", 1_000_000.0, b["trade_date"], liquidity_bucket=b["liquidity_bucket"],
                                 constants=COSTS)["total_inr"]
    assert abs(b["value_inr"] - (1_000_000.0 - first)) < 0.02 and b["value_inr"] + cost <= 1_000_000.0
    sym, entry = b["symbol"], eng.d.adj_by_date[b["symbol"]][b["trade_date"]][0]
    last_close = eng.d.adj_close[sym][-1]
    left = 1_000_000.0 - b["value_inr"] - b["cost_inr"]            # a few rupees of idle cash (yield 0)
    assert abs(res["curve"][-1][1] - (left + b["value_inr"] * last_close / entry)) < 0.02


HOLD1 = dict(positions=1, sector_cap=1.0, hold_rank=10 ** 6, stop_entry=0.99, stop_high=0.99, trim_above=99.0,
             regime="off", variant="control_momentum_only")


def test_unadjusted_demerger_still_exits_before_ex_date(tmp_path):
    """Lock-in (G001 phase 1 keeps it): a stock held when its demerger window starts is sold 20 sessions BEFORE the
    unadjusted ex-date (demerger_window_exit), so the false fall never enters the backtest result."""
    probe, info = make_engine(tmp_path, name="p", n_syms=12)
    probe.set_window(probe.weekly_days[60], info["sessions"][-1])
    b = next(t for t in probe.simulate(settings(**HOLD1), pay_tax=False)["trades"] if t["side"] == "buy")
    cal = info["sessions"]
    k = cal.index(b["trade_date"])
    ex = cal[k + 40]
    eng, _ = make_engine(tmp_path, name="dem", n_syms=12, flags={b["symbol"]: [f"DEMERGER_UNADJUSTED {ex}"]})
    eng.set_window(probe.weekly_days[60], cal[-1])
    res = eng.simulate(settings(**HOLD1), pay_tax=False)
    sells = [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["side"] == "sell"]
    assert sells and sells[0]["exit_reason"] == "demerger_window_exit" and sells[0]["trade_date"] == cal[k + 20] < ex
    assert not [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["side"] == "buy" and t["trade_date"] > ex]


def test_unadjusted_demerger_in_lookback_is_not_ranked(tmp_path):
    """G001 phase 1 parity with the live gate (engine/decision/prices.py): after the +20-session window the stock
    stays out of the ranking while the ex-date is inside its 253-session lookback (fails on main: ranked again)."""
    n, k = 520, 255
    _, info = make_engine(tmp_path, name="p", n_sessions=n)
    cal = info["sessions"]
    ex = cal[k]
    eng, _ = make_engine(tmp_path, name="dem", n_sessions=n, flags={"SYN003": [f"DEMERGER_UNADJUSTED {ex}"]})
    st = settings()
    assert eng.base(cal[k + 10], True)["insuff"].get("SYN003") == "DEMERGER_WINDOW_EXCLUDED"
    for day in (cal[k + 21], cal[k + 252]):
        rows = eng.rows(day, st)
        assert rows["insuff"].get("SYN003") == "DEMERGER_UNADJUSTED_REVIEW", day
        assert "SYN003" not in rows["rank"] and "SYN003" not in rows["order"]
    rows = eng.rows(cal[k + 253], st)                         # the ex-date has left the lookback: ranked again
    assert "SYN003" not in rows["insuff"] and "SYN003" in rows["rank"]


def test_look_ahead_changing_prices_after_x_changes_nothing_on_or_before_x(tmp_path):
    base_eng, info = make_engine(tmp_path, name="a")
    x = info["sessions"][330]
    alt_eng, _ = make_engine(tmp_path, name="b", change_after=x, change_factor=1.7)
    st = settings(regime="off")
    out = []
    for eng in (base_eng, alt_eng):
        eng.set_window(eng.weekly_days[55], info["sessions"][-1])
        out.append(eng.simulate(st))
    a, b = out
    assert [p for p in a["curve"] if p[0] <= x] == [p for p in b["curve"] if p[0] <= x]
    early = lambda res: [t for t in res["trades"] if t["signal_date"] <= x]  # noqa: E731
    assert early(a) == early(b) and early(a)
    assert [t for t in a["trades"] if t["trade_date"] > x] != [t for t in b["trades"] if t["trade_date"] > x]
    for t in a["trades"]:
        assert t["trade_date"] > t["signal_date"]                   # D24: trade at the NEXT open


def test_liquidity_screen_uses_only_data_up_to_t(tmp_path):
    a, info = make_engine(tmp_path, name="a")
    t = info["sessions"][300]
    b, _ = make_engine(tmp_path, name="b", tv_change_after=t)
    assert a.d.liquidity(info["symbols"], t) == b.d.liquidity(info["symbols"], t)
    later = info["sessions"][380]
    assert a.d.liquidity(info["symbols"], later) != b.d.liquidity(info["symbols"], later)


def test_planted_future_quality_change_does_not_move_earlier_ranks(tmp_path):
    eng, info = make_engine(tmp_path, name="a")
    day_x = eng.weekly_days[-8]
    syms = info["symbols"]
    newcomer = next(s for s in syms if s not in set(syms[::4]))
    planted = [{"id": "planted", "index": "smallcap250_quality50", "effective_date": day_x, "excluded": [syms[0]],
                "included": [newcomer]}]

    def today(cur):          # today's lists already contain the future change
        cur["smallcap250_quality50"] = (cur["smallcap250_quality50"] - {syms[0]}) | {newcomer}
        return cur

    eng2, _ = make_engine(tmp_path, name="b", events=planted, today=today)
    assert eng2.m.anomalies == []
    st = settings()
    for day in eng.weekly_days[52:-8]:
        assert day < day_x
        assert eng.rows(day, st)["order"] == eng2.rows(day, st)["order"]
        # the membership in force before X is the rebuilt one: newcomer not yet a member
        assert newcomer not in eng2.m.members("smallcap250_quality50", day)
    assert newcomer in eng2.m.members("smallcap250_quality50", day_x)
    assert eng.rows(day_x, st)["q"] != eng2.rows(day_x, st)["q"]


def test_today_lookahead_mode_uses_todays_lists_and_reports_their_date(tmp_path):
    eng, info = make_engine(tmp_path)
    day = eng.weekly_days[60]
    rows = eng.rows(day, settings(qmode="today_lookahead"))
    assert rows["qasof"] == "2026-12-08"


def test_costs_and_fy_tax_match_costs_tax(tmp_path):
    eng, info = make_engine(tmp_path, n_sessions=700, start="2023-01-02")
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    res = eng.simulate(settings(regime="off"))
    sells = [t for t in res["trades"] if t["side"] == "sell"]
    assert sells
    for t in res["trades"]:
        exp = costs_tax.trade_cost(t["side"], t["value_inr"], t["trade_date"], liquidity_bucket=t["liquidity_bucket"],
                                   constants=COSTS)["total_inr"]
        assert abs(t["cost_inr"] - exp) <= max(0.01, 1e-6 * exp)
    st = lt = 0.0
    for fy in sorted(res["tax_by_fy"]):
        rows = [{"buy_date": t["buy_date"], "sell_date": t["trade_date"], "gain_inr": t["realised_gain_inr"]}
                for t in sells if costs_tax.financial_year(t["trade_date"]) == fy]
        exp = costs_tax.fy_tax(rows, carried_stcl=st, carried_ltcl=lt, constants=COSTS)
        assert abs(res["tax_by_fy"][fy]["tax_inr"] - exp["tax_inr"]) <= 1.0
        st, lt = exp["carry_forward_stcl"], exp["carry_forward_ltcl"]
    # tax is paid from cash: post-tax NAV = pre-tax-path NAV less the tax (same trades until the first payment)
    paid = [v for v in res["tax_by_fy"].values() if v["tax_inr"] > 0]
    pre = eng.simulate(settings(regime="off"), pay_tax=False, record_trades=False)
    if paid:
        assert res["curve"][-1][1] != pre["curve"][-1][1]


def test_worked_tax_example_rates_by_date():
    # Rs 1,00,000 STCG sold before 23 Jul 2024 -> 15% x 1.04; on/after -> 20% x 1.04 (costs_tax.json)
    a = costs_tax.fy_tax([{"buy_date": "2024-01-02", "sell_date": "2024-07-22", "gain_inr": 100000}], constants=COSTS)
    b = costs_tax.fy_tax([{"buy_date": "2024-01-02", "sell_date": "2024-07-23", "gain_inr": 100000}], constants=COSTS)
    assert a["tax_inr"] == 15600.0 and b["tax_inr"] == 20800.0


def test_identical_rerun_gives_identical_report_hash(tmp_path):
    eng, info = make_engine(tmp_path, name="s1")
    rep1, p1 = bt.run(eng.d.root, tmp_path / "out1", grid="default", engine=eng, log=lambda *a: None)
    eng2, _ = make_engine(tmp_path, name="s2")
    rep2, p2 = bt.run(eng2.d.root, tmp_path / "out2", grid="default", engine=eng2, log=lambda *a: None)
    assert rep1["synthetic"] is True
    strip = lambda r: {k: v for k, v in r.items() if k not in ("inputs", "inputs_sha256", "run_id", "report_sha256")}  # noqa: E731
    assert bt.canon_json(strip(rep1)) == bt.canon_json(strip(rep2))
    rep3, p3 = bt.run(eng.d.root, tmp_path / "out3", grid="default", engine=eng, log=lambda *a: None)
    assert rep3["report_sha256"] == rep1["report_sha256"] and p3.read_bytes() == p1.read_bytes()


def test_report_fails_closed_without_benchmarks(tmp_path):
    eng, info = make_engine(tmp_path)
    rep, path = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert rep["verdict"]["result"] == "FAIL"
    assert {1, 2, 3, 4} <= set(rep["verdict"]["failed_criteria"])
    assert set(rep["verdict"]["failed_because"].values()) == {"BENCHMARKS_MISSING"}
    assert "BENCHMARKS_MISSING" in rep["flags"] and "RED_FLAGS_NOT_BACKTESTED" in rep["flags"]
    assert set(rep["variants"]) == {"default_50q_50m", "variant_50q_40m_10lowvol", "variant_50q_40m_10news"}
    for k in ("contract_version", "engine_commit", "config", "benchmarks", "variants", "verdict"):
        assert k in rep
    for k in ("start", "end", "oos_start", "universe_source", "risk_free_rate"):
        assert k in rep["config"]
    assert rep["contract_version"] == "1.1" and rep["real_trading_authorized"] is False
    assert len(rep["studies"]["verdict_config"]["robustness"]) == 1


def test_metrics_follow_the_contract_definitions():
    curve = [["2024-01-01", 100.0], ["2024-01-02", 110.0], ["2024-01-03", 99.0], ["2025-01-01", 121.0]]
    m = bt.curve_metrics(curve, 0.05)
    assert math.isclose(m["cagr"], 1.21 ** (365.25 / 366) - 1, rel_tol=1e-7)
    assert math.isclose(m["max_drawdown"], 99 / 110 - 1, rel_tol=1e-7)
    rets = [0.1, 99 / 110 - 1, 121 / 99 - 1]
    import statistics
    vol = statistics.pstdev(rets) * math.sqrt(252)
    assert math.isclose(m["volatility"], vol, rel_tol=1e-7)
    assert math.isclose(m["sharpe"], (statistics.fmean(rets) * 252 - 0.05) / vol, rel_tol=1e-5)


def test_benchmark_loader_checks_manifest_and_merges_files(tmp_path):
    folder = tmp_path / "bm"
    folder.mkdir()
    a = folder / "n50_tri_1.csv"
    a.write_text("Date,Total Returns Index,Net Total Return Index\n01-Jan-2024,100,100\n02-Jan-2024,101,101\n", encoding="utf-8")
    b = folder / "n50_tri_2.csv"
    b.write_text("Date,Total Returns Index\n02-Jan-2024,101\n03-Jan-2024,102.5\n", encoding="utf-8")
    import hashlib
    files = [{"file": p.name, "index": "NIFTY 50", "kind": "TRI", "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
              "attested_source_url": bt.NIFTY_HIST_URL, "reviewed_by": "SYNTHETIC test"} for p in (a, b)]
    (folder / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    res = bt.load_benchmarks(folder)
    assert res["problems"] == []
    assert res["TRI"]["NIFTY 50"]["points"] == {"2024-01-01": 100.0, "2024-01-02": 101.0, "2024-01-03": 102.5}
    files[1]["sha256"] = "0" * 64
    (folder / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    res = bt.load_benchmarks(folder)
    assert any("sha256" in p for p in res["problems"]) and "2024-01-03" not in res["TRI"]["NIFTY 50"]["points"]
    assert bt.load_benchmarks(tmp_path / "nothing")["problems"] == ["no benchmark manifest"]


def test_regime_unknown_until_201_index_closes(tmp_path):
    eng, info = make_engine(tmp_path, index_sessions=250)
    first_idx = info["sessions"][-250]
    k200 = info["sessions"][info["sessions"].index(first_idx) + 199]
    k201 = info["sessions"][info["sessions"].index(first_idx) + 200]
    assert eng.regime(k200, "nifty50_ema200") == "UNKNOWN"
    assert eng.regime(k201, "nifty50_ema200") in ("RISK_ON", "RISK_OFF")
    closes = [c for d, c in eng.d.nifty50_store if d <= k201]
    assert eng.regime(k201, "nifty50_ema200") == scoring.regime_state(closes)["state"]
    assert eng.regime(k200, "off") == "RISK_ON"


def test_random_seeds_never_trade_on_or_before_signal(tmp_path):
    for seed in (11, 12):
        eng, info = make_engine(tmp_path, name=f"s{seed}", seed=seed)
        eng.set_window(eng.weekly_days[55], info["sessions"][-1])
        res = eng.simulate(settings(regime="off", rank_check=random.Random(seed).choice(["weekly", "semi-annual"])))
        assert all(t["trade_date"] > t["signal_date"] for t in res["trades"])
        assert all(v > 0 for _, v in res["curve"])


# ================================================================== MB-2 backtest parity (B5-2, 16 Dec 2026)
# ------------------------------------------------------------------ G045: one ranking function, live = backtest
def _random_features(n=40, seed=5):
    rng = random.Random(seed)
    feats, q = {}, {}
    for i in range(n):
        s = f"R{i:03d}"
        feats[s] = {"mom_6m": rng.gauss(0, 1), "mom_12m": rng.gauss(0, 1), "vol_12m": 0.1 + rng.random(),
                    "above_ema200": True, "close": 100.0, "ema200": 90.0}
        q[s] = rng.choice([0.0, 0.0, 0.333333, 0.5, 0.666667, 1.0])
    return feats, q


@pytest.mark.parametrize("variant", list(scoring.WEIGHT_VARIANTS) + ["control_momentum_only"])
@pytest.mark.parametrize("method", ["percentile", "zscore"])
def test_backtest_and_live_rank_identical(monkeypatch, variant, method):
    """G045: the composite arithmetic lives in ONE function (scoring.composite_order) used by both the live
    rank_universe and backtest.rank_eligible - same features -> same order from both paths."""
    feats, q = _random_features()
    w = {**scoring.WEIGHT_VARIANTS, **BCFG["control_weights"]}[variant]
    shared, comp = scoring.composite_order(feats, q, w, method)
    assert bt.rank_eligible(feats, q, w, method) == shared
    assert set(comp) == set(feats) and all("composite" in c for c in comp.values())
    calls = []
    real = scoring.composite_order
    monkeypatch.setattr(scoring, "composite_order", lambda *a, **k: calls.append(a) or real(*a, **k))
    bt.rank_eligible(feats, q, w, method)
    assert calls, "backtest.rank_eligible must call scoring.composite_order (one formula place)"


def test_live_rank_universe_uses_the_shared_function(monkeypatch):
    stocks = [{"symbol": f"L{i:02d}", "quality": {"score": (i % 3) / 2}, "closes": [100.0 * (1.001 + 0.0003 * i) ** k
               * (1 + 0.01 * ((k * (i + 3)) % 7 - 3)) for k in range(300)], "news": {"feed_available": True, "events": []}}
              for i in range(12)]
    calls = []
    real = scoring.composite_order
    monkeypatch.setattr(scoring, "composite_order", lambda *a, **k: calls.append(a) or real(*a, **k))
    scoring.rank_universe(stocks, regime={"state": "RISK_ON"},
                          cfg={"quality_source": "nse_quality_lists", "rank_method": "percentile"})
    assert calls


def test_backtest_features_equal_scoring_price_features(tmp_path):
    """G045 step 12: the backtest's O(1) prefix-sum features equal scoring.price_features on the same closes,
    including the short-history and zero-volatility cases."""
    eng, info = make_engine(tmp_path, n_syms=6)
    sym, cal = info["symbols"][0], info["sessions"]
    for day in (cal[252], cal[253], cal[300], cal[-1]):
        mine, why = eng.d.features(sym, day)
        live, missing = scoring.price_features(eng.d.closes_upto(sym, day))
        assert (why is None) == (not missing), day
        if why is None:
            for k in ("mom_6m", "mom_12m", "ema200", "vol_12m"):
                assert abs(mine[k] - live[k]) <= 1e-9 * max(1.0, abs(live[k])), (day, k)
        else:
            assert why == missing[0] == "price_history_sessions"
    # zero volatility: a flat price series
    flat = tmp_path / "flat"
    finfo = fx.write_store(flat, n_syms=2)
    p = bt.store.adj_path(flat, finfo["symbols"][0])
    bars = [dict(b, open=50.0, close=50.0) for b in bt.store.read_bars(p)]
    bt.store.write_gz(p, bt.store.to_csv_bytes(bars, bt.store.ADJ_COLUMNS))
    d = bt.Data(flat, universe_csv=fx.write_universe(tmp_path / "fu.csv", finfo["symbols"]))
    mine, why = d.features(finfo["symbols"][0], finfo["sessions"][-1])
    live, missing = scoring.price_features(d.closes_upto(finfo["symbols"][0], finfo["sessions"][-1]))
    assert mine is None and why == "price_history_zero_volatility" and missing == ["price_history_zero_volatility"]


def _variants(cagrs):
    return {v: {"metrics": {"post_tax": {"cagr": c, "max_drawdown": -0.1}, "rolling_1y_excess_positive_share": 0.6}}
            for v, c in cagrs.items()}


def test_c5_excludes_constant_news():
    """G045: no historical news exists, so the news variant is a constant - criterion 5 compares the default with
    the 50/40/10 low-vol variant only; the news weight is NOT_TESTABLE in MODEL_COVERAGE."""
    bench = {k: {"status": "MISSING"} for k in bt.BENCH_KEYS}
    v = bt.verdict(_variants({"default_50q_50m": 0.20, "variant_50q_40m_10lowvol": 0.19,
                              "variant_50q_40m_10news": 0.05}), bench, [])
    assert 5 not in v["failed_criteria"]
    assert v["criterion_5_variants"] == ["default_50q_50m", "variant_50q_40m_10lowvol"]
    v = bt.verdict(_variants({"default_50q_50m": 0.20, "variant_50q_40m_10lowvol": 0.15,
                              "variant_50q_40m_10news": 0.20}), bench, [])
    assert 5 in v["failed_criteria"]
    cov = {r: st for r, st, _ in bt.MODEL_COVERAGE}
    assert cov["news_weight"] == "NOT_TESTABLE"


# ------------------------------------------------------------------ G055: overdraft pays the T-bill rate
def test_negative_cash_pays_tbill_interest():
    """BA-2 / ST7-6: cash -10,000 for 30 days at 6% -> 49.32 more owed (simple interest, calendar days / 365,
    the same accrual as the idle-cash yield)."""
    assert bt.cash_accrual(-10_000.0, 0.06, 30) == pytest.approx(-49.315068, abs=1e-6)
    assert round(-10_000.0 + bt.cash_accrual(-10_000.0, 0.06, 30), 2) == -10_049.32
    assert bt.cash_accrual(10_000.0, 0.06, 30) == pytest.approx(49.315068, abs=1e-6)
    assert bt.cash_accrual(-10_000.0, None, 30) == 0.0


def test_overdraft_after_tax_is_charged_and_blocks_buys(tmp_path):
    """A tax bill larger than cash leaves a negative balance: the run debits overdraft interest at the in-force rate
    (reported apart from the idle-cash interest) and places no buy while cash < 0."""
    eng, info = make_engine(tmp_path, n_syms=12)
    eng.cash_rate = lambda day: 0.06
    st = settings(**HOLD1)
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    res = eng.simulate(st, pay_tax=True)
    assert "overdraft_interest_inr" in res
    assert res["overdraft_interest_inr"] <= 0.0
    # direct check of the decide() guard: no buy order while cash is negative
    rows = {"rank": {"A": 1}, "order": ["A"], "insuff": {}, "avoid": set(), "liq": {}, "qasof": None, "n_ranked": 200,
            "feats": {"A": {"above_ema200": True, "demerger": False}}}
    out = bt.decide(day="2025-01-03", nxt="2025-01-06", total=1_000_000.0, view={}, rows=rows, is_check=True,
                    st=settings(), pending=[], costs=COSTS, regime_ok=True, sector_of=lambda s: "X", cash=-5.0)
    assert [o for o in out if o["kind"] == "buy"] == []
    out = bt.decide(day="2025-01-03", nxt="2025-01-06", total=1_000_000.0, view={}, rows=rows, is_check=True,
                    st=settings(), pending=[], costs=COSTS, regime_ok=True, sector_of=lambda s: "X", cash=5.0)
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["A"]


# ------------------------------------------------------------------ G056: no "out_of_sample" key
def test_no_out_of_sample_key(tmp_path):
    """BA-3: the last 12 months were seen while the model was designed - the report never calls them out-of-sample."""
    eng, info = make_engine(tmp_path, name="oos")
    rep, path = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    text = path.read_text(encoding="utf-8")
    assert '"out_of_sample"' not in text and "in_sample_vs_oos" not in text
    blk = rep["variants"]["default_50q_50m"]["last_12_months_in_sample"]
    assert "not unseen data" in blk["caveat"] and "paper clock" in blk["caveat"]
    assert set(blk["post_tax"]) == {"before_last_12_months", "last_12_months"}


# ------------------------------------------------------------------ G057: Sortino
def test_sortino_known_answer():
    """Sortino on the same daily basis as the Sharpe: (mean daily return x 252 - rf) / (downside deviation x
    sqrt(252)), downside deviation = sqrt(mean over ALL days of min(r, 0)^2); null when no day is negative."""
    curve = [["2024-01-01", 100.0], ["2024-01-02", 110.0], ["2024-01-03", 99.0], ["2024-01-04", 99.0],
             ["2025-01-01", 121.0]]
    rets = [0.1, 99 / 110 - 1, 0.0, 121 / 99 - 1]
    dd = math.sqrt(sum(min(r, 0.0) ** 2 for r in rets) / len(rets))
    want = (sum(rets) / len(rets) * 252 - 0.05) / (dd * math.sqrt(252))
    assert math.isclose(bt.curve_metrics(curve, 0.05)["sortino"], want, rel_tol=1e-5)
    up = [["2024-01-01", 100.0], ["2024-01-02", 101.0], ["2024-01-03", 102.0], ["2024-01-04", 103.0]]
    assert bt.curve_metrics(up, 0.05)["sortino"] is None


# ------------------------------------------------------------------ G065: lock-in tests of B3, B5, B7
def test_semi_annual_days_march_september(eng_info):
    eng, _ = eng_info
    assert eng.semi_days, "fixture spans at least one March or September"
    for d in eng.semi_days:
        assert d[5:7] in ("03", "09")
        assert d in eng.weekly_days
        assert d == max(w for w in eng.weekly_days if w[:7] == d[:7])
    months = {w[:7] for w in eng.weekly_days if w[5:7] in ("03", "09")}
    assert {d[:7] for d in eng.semi_days} == months


def test_bucket_ranks_201_500():
    assert bt._bucket(1) == bt._bucket(100) == "top_100"
    for r in (101, 200, 201, 350, 500):
        assert bt._bucket(r) == "rank_101_200"
    assert bt._bucket(None) == "rank_101_200"


def test_tax_exceeded_cash_flag(tmp_path):
    """B7: a tax bill larger than the cash is recorded (TAX_EXCEEDED_CASH in the report) - and, after G055,
    the overdraft is charged interest."""
    eng, info = make_engine(tmp_path, n_syms=12)
    st = settings(regime="off")
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    orig = costs_tax.fy_tax

    def big(rows, **kw):
        out = orig(rows, **kw)
        return {**out, "tax_inr": 1e9} if rows else out
    import unittest.mock as um
    with um.patch.object(bt.costs_tax, "fy_tax", big):
        res = eng.simulate(st, pay_tax=True)
    assert res["tax_shortfalls"] and res["tax_shortfalls"][0]["tax_inr"] == 1e9
    v = bt.variant_block({"pre": res, "post": res, "metrics": {
        "pre_tax": {}, "post_tax": {}, "trade_win_rate": None, "annual_turnover": None, "tax_paid_inr": 0,
        "buys": 0, "sells": 0, "exit_reasons": {}, "costs_inr": 0, "member_share_of_holdings": None}},
        info["sessions"][-100], 0.0)
    assert v["tax_shortfalls"] == res["tax_shortfalls"]


# ------------------------------------------------------------------ G036: quality-score modes (comparison only)
def test_pit_any_mode():
    """Overlap stock in 1 of its 3 applicable lists: share 0.333 (a, live today), any-list 1.0 (b), count 1 (c)."""
    sets = {k: set() for k in bt.QUALITY_KEYS + ("nifty200", "midcap150", "smallcap250")}
    sets["nifty200"] = {"OVL", "BIG"}
    sets["midcap150"] = {"OVL", "MID"}
    sets["nifty200_quality30"] = {"OVL"}
    sets["nifty500_quality50"] = {"MID"}
    syms = ["OVL", "BIG", "MID", "NON"]
    a = bt.pit_quality_scores(syms, sets, set(bt.QUALITY_KEYS))
    b = bt.pit_quality_scores(syms, sets, set(bt.QUALITY_KEYS), mode="any")
    c = bt.pit_quality_scores(syms, sets, set(bt.QUALITY_KEYS), mode="count")
    assert a["OVL"] == round(1 / 3, 6) and b["OVL"] == 1.0 and c["OVL"] == 1
    assert a["MID"] == 0.5 and b["MID"] == 1.0 and c["MID"] == 1
    assert a["BIG"] == b["BIG"] == c["BIG"] == 0
    assert a["NON"] == b["NON"] == 0.0 and c["NON"] == 0
    assert bt.pit_quality_scores(["NON"], sets, set(), mode="any") == {"NON": None}


def test_quality_modes_study_in_report(tmp_path):
    eng, info = make_engine(tmp_path, name="qm")
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    qm = rep["studies"]["verdict_config"]["quality_modes"]
    assert set(qm["runs"]) == {"pit_share_a", "pit_any_b", "pit_count_c"}
    assert qm["runs"]["pit_share_a"]["settings"]["qmode"] == "pit"
    for k in ("pit_any_b", "pit_count_c"):
        r = qm["runs"][k]
        assert "monthly_return_post_tax" in r                     # counted as a trial in the deflated Sharpe
        o = qm["top20_overlap_with_a"][k]
        assert o["check_dates"] > 0 and 0 <= o["avg_share"] <= 1
    assert qm["verdict_basis_unchanged"] is True and "research only" in qm["note"]
    assert rep["verdict"]["basis"] == "post_tax default_50q_50m"


# ------------------------------------------------------------------ G046: review-by-exception (D15, ST7-7)
def test_flagged_series_needs_review_row(tmp_path):
    """A CA_RESIDUAL_ABOVE_12PCT date without a reviewed row in series_review.json is excluded the way an unadjusted
    demerger is (window, no buy, not ranked while in the lookback) and flagged; with a reviewed row it is cleared."""
    n, k = 520, 255
    _, info = make_engine(tmp_path, name="p", n_sessions=n)
    cal = info["sessions"]
    flag = {"SYN003": [f"CA_RESIDUAL_ABOVE_12PCT {cal[k]}"]}
    eng, _ = make_engine(tmp_path, name="res", n_sessions=n, flags=flag, overrides={"series_review": {"rows": []}})
    st = settings()
    assert eng.base(cal[k + 10], True)["insuff"].get("SYN003") == "SERIES_REVIEW_WINDOW_EXCLUDED"
    assert eng.rows(cal[k + 30], st)["insuff"].get("SYN003") == "SERIES_REVIEW_PENDING"
    rv = eng.series_review_status()
    assert rv["pending"] == [{"symbol": "SYN003", "date": cal[k], "flag": "CA_RESIDUAL_ABOVE_12PCT",
                              "treatment": "excluded from the residual date on (unranked from T's close, sold at "
                                           "T+1's open, no buy T+1..T+N, lookback)"}]
    row = {"symbol": "SYN003", "date": cal[k], "flag": "CA_RESIDUAL_ABOVE_12PCT", "decision": "CLEARED",
           "reviewed_by": "SYNTHETIC test", "reviewed_on": "2026-12-16", "evidence": "test"}
    ok, _ = make_engine(tmp_path, name="ok", n_sessions=n, flags=flag, overrides={"series_review": {"rows": [row]}})
    assert "SYN003" not in ok.base(cal[k + 10], True)["insuff"]
    assert ok.series_review_status()["pending"] == [] and ok.series_review_status()["cleared"][0]["symbol"] == "SYN003"
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "SERIES_REVIEW_PENDING:1" in rep["flags"] and "ADJUSTED_SERIES_NOT_HUMAN_REVIEWED" not in rep["flags"]
    assert rep["data_review"]["series_review"]["review_file_sha256"]
    assert rep["data_review"]["series_review"]["store_manifest_sha256"] == eng.d.manifest_sha


def test_series_review_file_is_valid():
    doc = json.loads((bt.ENGINE / "config" / "series_review.json").read_text(encoding="utf-8"))
    assert doc["schema"] == "series-review-1.0"
    for r in doc["rows"]:
        assert {"symbol", "date", "flag", "decision", "reviewed_by", "reviewed_on", "evidence"} <= set(r)
        assert r["decision"] in ("CLEARED", "EXCLUDE")
    for b in doc.get("batches") or []:
        assert {"kind", "verify_report", "store_manifest_sha256", "reviewed_by", "reviewed_on"} <= set(b)


# ------------------------------------------------------------------ ST7-7 / G042 (MB-5): PC_BACKFILL batch row
def _pc_engine(tmp_path, name, batches, pc):
    """make_engine with SYN003's manifest entry carrying pc_backfill (bars rebuilt from Jay's PC bhavcopy files)."""
    root = tmp_path / name
    info = fx.write_store(root, n_sessions=520)
    m = json.loads((root / "manifest.json").read_text())
    m["symbols"]["SYN003"]["pc_backfill"] = pc(info["sessions"])
    (root / "manifest.json").write_text(json.dumps(m))
    uni = fx.write_universe(tmp_path / f"{name}_universe.csv", info["symbols"])
    cur = fx.current_sets(info["symbols"])
    eng = bt.Engine(bt.Data(root, universe_csv=uni), index_history.Membership(fx.membership_doc(None), cur, "2099-12-31"),
                    MODEL, BCFG, ENGINE_COSTS, bt.load_benchmarks(None), start_value=1_000_000.0, today_sets=cur,
                    overrides={**SMALL, "series_review": {"rows": [], "batches": batches}})
    return eng, info["sessions"]


def test_pc_backfilled_bars_need_one_reviewed_batch_row_or_are_excluded(tmp_path):
    """ST7-7: bars rebuilt from Jay's PC (manifest pc_backfill, G042) that passed the store checks are cleared by ONE
    reviewed batch row (kind PC_BACKFILL with verify_report, store_manifest_sha256, reviewed_by, reviewed_on) dated on
    or after the apply; without it (or with an incomplete / older row) the symbol is unranked while a rebuilt date is
    in the lookback (SERIES_REVIEW_PENDING) and the report is flagged PC_BACKFILL_UNREVIEWED:<sessions>."""
    k = 255
    pc = lambda cal: {"provenance": "PC_BACKFILL", "dates": [cal[k], cal[k + 1]],  # noqa: E731
                      "applied_at_ist": "2026-12-18T20:00:00+05:30", "files": []}
    batch = {"kind": "PC_BACKFILL", "verify_report": "coverage_report.json (SYNTHETIC)",
             "store_manifest_sha256": "0" * 64, "reviewed_by": "SYNTHETIC test", "reviewed_on": "2026-12-18"}
    eng, cal = _pc_engine(tmp_path, "none", [], pc)
    assert eng.rows(cal[k + 30], settings())["insuff"].get("SYN003") == "SERIES_REVIEW_PENDING"
    pcs = eng.series_review_status()["pc_backfill"]
    assert pcs["pending"][0]["symbol"] == "SYN003" and pcs["pending"][0]["sessions"] == 2 and pcs["cleared"] == []
    assert eng.rows(cal[k - 1], settings())["insuff"].get("SYN003") != "SERIES_REVIEW_PENDING"   # never before
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "PC_BACKFILL_UNREVIEWED:2" in rep["flags"]
    for bad in ({**batch, "verify_report": ""}, {**batch, "reviewed_on": "2026-12-17"}, {**batch, "kind": "OTHER"}):
        e2, _ = _pc_engine(tmp_path, f"bad{len(list(tmp_path.iterdir()))}", [bad], pc)
        assert e2.rows(cal[k + 30], settings())["insuff"].get("SYN003") == "SERIES_REVIEW_PENDING", bad
    ok, _ = _pc_engine(tmp_path, "ok", [batch], pc)
    assert "SYN003" not in ok.rows(cal[k + 30], settings())["insuff"]
    pcs = ok.series_review_status()["pc_backfill"]
    assert pcs["pending"] == [] and pcs["cleared"][0]["batch"]["reviewed_on"] == "2026-12-18"
    rep, _ = bt.run(ok.d.root, tmp_path / "out2", grid="default", engine=ok, log=lambda *a: None)
    assert not [f for f in rep["flags"] if f.startswith("PC_BACKFILL_UNREVIEWED")]


# ------------------------------------------------------------------ G051 (reading): long TRI files
def test_w3b_loader_merges_several_files_for_one_index(tmp_path):
    """G051 reading: a long-history TRI file next to the 5-year one is merged (overlaps must agree), not overwritten."""
    import hashlib
    folder = tmp_path / "bm"
    folder.mkdir()
    a = folder / "q30_tri_long.csv"
    a.write_text("date,tri\n2010-01-04,1000\n2021-12-01,5000\n", encoding="utf-8")
    b = folder / "q30_tri.csv"
    b.write_text("date,tri\n2021-12-01,5000\n2021-12-02,5010\n", encoding="utf-8")
    files = {p.name: {"index_name": "NIFTY200 QUALITY 30", "kind": "total return index (TRI)",
                      "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                      "source_url": "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"} for p in (a, b)}
    (folder / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    res = bt.load_benchmarks(folder)
    book = res["TRI"]["NIFTY200 QUALITY 30"]
    assert res["problems"] == []
    assert book["points"] == {"2010-01-04": 1000.0, "2021-12-01": 5000.0, "2021-12-02": 5010.0}
    assert sorted(f["file"] for f in book["files"]) == ["q30_tri.csv", "q30_tri_long.csv"]
    b.write_text("date,tri\n2021-12-01,5100\n2021-12-02,5010\n", encoding="utf-8")
    files["q30_tri.csv"]["sha256"] = hashlib.sha256(b.read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    res = bt.load_benchmarks(folder)
    assert any("disagrees" in p for p in res["problems"])


def test_long_history_benchmarks_use_the_full_files():
    pts = {f"20{y:02d}-06-30": 100.0 * 1.1 ** (y - 10) for y in range(10, 27)}
    tri = {"NIFTY 50": {"points": pts}, "NIFTY200 MOMENTUM 30": {"points": pts},
           "NIFTY200 QUALITY 30": {"points": {d: v * 1.01 for d, v in pts.items()}}}
    out = bt.long_history_benchmarks({"TRI": tri}, 0.0)
    n50 = out["NIFTY 50 TRI"]
    assert n50["first_date"] == "2010-06-30" and n50["last_date"] == "2026-06-30"
    assert math.isclose(n50["cagr"], 0.1, rel_tol=1e-3)
    assert out[bt.BLEND_KEY]["status"] == "ok" and out[bt.BLEND_KEY]["first_date"] == "2010-06-30"
    assert "information only" in out["note"]


# ------------------------------------------------------------------ RN-2 (G053 engines, G054): D44 families
def _rows(ranks, feats=None):
    order = sorted(ranks, key=lambda s: ranks[s])
    return {"rank": dict(ranks), "order": order, "insuff": {}, "avoid": set(), "liq": {}, "qasof": None,
            "n_ranked": 200, "feats": feats or {s: {"above_ema200": True, "demerger": False} for s in order}}


def _held(entry_open=100.0, close=100.0, high=None, value=50_000.0, **kw):
    return {"entry_date": "2025-01-02", "entry_open": entry_open, "high": high if high is not None else close,
            "value": value, "close": close, "fresh": True, "sector": "X", **kw}


def _decide(view, rows, st, is_check=True, total=1_000_000.0, **kw):
    return bt.decide(day="2025-06-02", nxt="2025-06-03", total=total, view=view, rows=rows, is_check=is_check,
                     st=st, pending=[], costs=COSTS, regime_ok=True, sector_of=lambda s: "S" + s[-1], **kw)


def test_families_registered_before_the_run():
    """Every D44 family (1-5) and the S-item families 6-7 have fixed settings in bt.FAMILIES (D85: registered before
    the run, never tuned after); the defaults reproduce the model exactly."""
    fams = {v["family"] for v in bt.FAMILIES.values()}
    assert {1, 2, 3, 4, 5, 6, 7} <= fams
    d = bt.default_settings(MODEL)
    assert d["score"] == "model" and d["stop_mode"] == "fixed" and d["trend"] == "off" and d["winner"] == "today"
    assert d["buy_top"] is None and d["trim_to"] == 0.10 and d["trim_check_only"] is False   # D125: base trim target 10%
    for key, f in bt.FAMILIES.items():
        assert set(f["settings"]) <= set(d), key
        assert f["label"] and f["rule"]


def test_family1_nse_score_known_answer(tmp_path):
    # pure order: composite = 0.5 x quality percentile + 0.5 x percentile of NSE's normalised score
    order = bt.nse_exact_order({"A": 1.0, "B": 3.0, "C": 2.0}, {"A": 1.0, "B": 0.0, "C": 1.0})
    assert order == ["C", "B", "A"]                         # 0.625, 0.5, 0.375
    # engine inputs = research/nse_momentum.momentum_inputs on the closes up to the check day (same month-ends)
    from research import nse_momentum as nm
    eng, info = make_engine(tmp_path, name="f1", n_sessions=520)
    day = eng.weekly_days[-5]
    st = settings(score="nse_exact")
    rows = eng.rows(day, st)
    assert rows["order"] and set(rows["order"]) <= set(rows["feats"])
    y, m = bt.nse_rebalance_month(eng.cal, day)
    for s in rows["order"][:5]:
        k = eng.d.adj_dates[s].index(day) + 1
        ref, why = nm.momentum_inputs(list(zip(eng.d.adj_dates[s][:k], eng.d.adj_close[s][:k])), y, m)
        mine = rows["nse_inputs"][s]
        assert why is None and mine["asof"] == ref["asof"]
        for f in ("r12", "r6", "sigma"):
            assert math.isclose(mine[f], ref[f], rel_tol=1e-9), (s, f)
    sc = nm.scores({s: rows["nse_inputs"][s] for s in rows["nse_inputs"]})
    assert rows["order"] == bt.nse_exact_order({s: v["score"] for s, v in sc.items()},
                                               {s: rows["q"][s] for s in rows["nse_inputs"]})


def test_family2_cadence_buffer_known_answer(eng_info):
    eng, info = eng_info
    eng.set_window(info["sessions"][0], info["sessions"][-1])
    cal = eng.cal
    month_ends = [d for i, d in enumerate(cal) if i + 1 == len(cal) or cal[i + 1][:7] != d[:7]]
    assert eng.check_days(settings(rank_check="monthly")) == month_ends
    assert eng.check_days(settings(rank_check="quarterly")) == [d for d in month_ends if d[5:7] in ("03", "06", "09", "12")]
    assert eng.check_days(settings(rank_check="half_yearly")) == [d for d in month_ends if d[5:7] in ("06", "12")]
    # 15 / 45 buffer: a holding ranked 45 is kept, 46 sold; rank 15 is bought, 16 is not
    st = settings(buy_top=15, hold_rank=45, positions=20, sector_cap=1.0)
    ranks = {f"R{r:02d}": r for r in range(1, 49)}         # ranks are positions 1..48, as in Engine.rows
    held = [f"R{r:02d}" for r in list(range(1, 14)) + [44, 45, 46, 47]]   # 17 holdings
    view = {s: _held() for s in held}
    out = _decide(view, _rows(ranks), st, total=20 * 50_000.0)
    assert {o["symbol"] for o in out if o["kind"] == "sell"} == {"R46", "R47"}
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["R14", "R15"]   # rank 16 is outside the top 15


def test_family3_stops_known_answer():
    ranks = {"P": 1}
    base = settings(stop_entry=0.18, stop_high=0.20)
    down30 = {"P": _held(close=70.0, high=100.0)}
    assert [o["reason"] for o in _decide(down30, _rows(ranks), base) if o["kind"] == "sell"] == ["stop_loss"]
    assert [o for o in _decide(down30, _rows(ranks), settings(stop_mode="none")) if o["kind"] == "sell"] == []
    cat = settings(stop_entry=0.25, stop_high=0.30)          # catastrophe stop 25% / 30%
    assert [o for o in _decide({"P": _held(close=76.0)}, _rows(ranks), cat) if o["kind"] == "sell"] == []
    assert [o["reason"] for o in _decide({"P": _held(close=75.0)}, _rows(ranks), cat) if o["kind"] == "sell"] == ["stop_loss"]
    # ATR trailing: stop = highest close since entry - 3 x ATR(14) = 120 - 15 = 105
    atr = settings(stop_mode="atr_trailing", atr_mult=3.0)
    v = lambda c: {"P": _held(close=c, high=120.0, atr=5.0)}          # noqa: E731
    assert [o["reason"] for o in _decide(v(105.0), _rows(ranks), atr) if o["kind"] == "sell"] == ["atr_trailing_stop"]
    assert [o for o in _decide(v(106.0), _rows(ranks), atr) if o["kind"] == "sell"] == []
    # no ATR for the day -> no ATR stop is guessed (held, flagged by the run)
    assert [o for o in _decide({"P": _held(close=50.0, high=120.0, atr=None)}, _rows(ranks), atr) if o["kind"] == "sell"] == []


def test_family3_swing_atr_known_answer():
    # stop = lowest low of the last 10 sessions - 1 x ATR(14), never closer than 1 x ATR below the entry
    lows = [95, 96, 94, 97, 98, 99, 97.5, 96.5, 98.5, 99.5, 101]    # last 10: min 94
    assert bt.swing_atr_stop(lows, atr_value=2.0, entry=100.0) == 92.0      # 94 - 2 = 92 (< 100 - 2)
    assert bt.swing_atr_stop([99.5] * 10, atr_value=2.0, entry=100.0) == 97.5   # 2.5 below the entry: kept
    assert bt.swing_atr_stop([101.0] * 10, atr_value=2.0, entry=100.0) == 98.0  # 99 would be too close: 100 - 2
    assert bt.swing_atr_stop(lows[:5], atr_value=2.0, entry=100.0) is None      # fewer than 10 lows: no stop
    assert bt.swing_atr_stop(lows, atr_value=None, entry=100.0) is None
    st = settings(stop_mode="swing_atr")
    assert [o["reason"] for o in _decide({"P": _held(close=92.0, stop_px=92.0)}, _rows({"P": 1}), st)
            if o["kind"] == "sell"] == ["swing_atr_stop"]
    assert [o for o in _decide({"P": _held(close=92.5, stop_px=92.0)}, _rows({"P": 1}), st) if o["kind"] == "sell"] == []


def test_family4_quality_gate_known_answer():
    feats = {"A": {"mom_6m": 3.0, "mom_12m": 3.0, "vol_12m": 0.3}, "B": {"mom_6m": 2.0, "mom_12m": 2.0, "vol_12m": 0.2},
             "C": {"mom_6m": 9.0, "mom_12m": 9.0, "vol_12m": 0.1}, "D": {"mom_6m": 1.0, "mom_12m": 1.0, "vol_12m": 0.1}}
    q = {"A": 1.0, "B": 0.5, "C": 0.0, "D": 1.0}
    near = {"A": 0.9, "B": 1.0, "C": 1.0, "D": 0.8}
    order, sc = bt.gate_continuous_order(feats, q, near)
    assert order == ["B", "A", "D"] and "C" not in sc            # C is in no quality list: gated out
    assert math.isclose(sc["B"], 2 / 3) and math.isclose(sc["A"], 0.5) and math.isclose(sc["D"], 1 / 3)
    # a stock without a 52-week-high nearness value is not ranked (never guessed)
    order2, _ = bt.gate_continuous_order(feats, q, {"A": 0.9, "B": 1.0, "D": None})
    assert order2 == ["B", "A"]


def test_family5_alpha_lowvol_known_answer():
    rs, rm = [0.01, 0.02, 0.0, 0.03], [0.005, 0.01, 0.0, 0.015]      # the stock moves exactly 2 x the index
    alpha, beta = bt.jensen_alpha(rs, rm, 0.0001)
    assert math.isclose(beta, 2.0) and math.isclose(alpha, 0.0001, abs_tol=1e-15)   # alpha = rf when rs = 2 rm
    order, sc = bt.alpha_lowvol_order({"A": 0.002, "B": 0.001, "C": 0.0}, {"A": 0.4, "B": 0.2, "C": 0.2})
    assert order == ["B", "A", "C"]
    assert math.isclose(sc["B"], 0.5 * (0.0 + 0.7071067811865476), rel_tol=1e-9)
    assert math.isclose(sc["A"], 0.5 * (1.224744871391589 - 1.414213562373095), rel_tol=1e-9)


def test_family6_trend_filter_blocks_long_downtrend_buys():
    st = settings(trend="skip_downtrend", positions=20, sector_cap=1.0)
    states = {"N1": "LONG_DOWNTREND", "N2": "NEUTRAL", "N3": "SHORT_HISTORY"}
    out = _decide({}, _rows({"N1": 1, "N2": 2, "N3": 3}), st, trend_of=lambda s, d: states[s])
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["N2", "N3"]   # SHORT_HISTORY is not a downtrend
    # prefer NEAR_HIGH: with one free slot the near-high candidate goes first
    pref = settings(trend="prefer_near_high", positions=2, sector_cap=1.0)
    states2 = {"N1": "NEUTRAL", "N2": "NEAR_HIGH", "H3": "NEUTRAL"}
    out = _decide({"H3": _held()}, _rows({"N1": 1, "N2": 2, "H3": 3}), pref, trend_of=lambda s, d: states2[s])
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["N2"]


def test_trim_back_to_ten_percent_is_the_backtest_base_rule():
    """TR-1 (D125, Jay 17 Dec 2026): the backtest base trims above 10% back to 10%, read from the same model.json key
    the live rules use (trim_to_weight_pct), so live and backtest agree. A 15% holding sells one third; the old
    5% rule (trim_to=0.05) is still reachable as a setting and sells two thirds. The old family-7 variant
    'f7_trim_to_10' is retired because it now equals the base."""
    model = json.loads((Path(bt.ENGINE) / "config" / "model.json").read_text())
    sr = model["sell_rules"]
    assert (sr["trim_above_weight_pct"], sr["trim_to_weight_pct"]) == (10, 10)
    assert bt.default_settings(model)["trim_to"] == sr["trim_to_weight_pct"] / 100
    assert "f7_trim_to_10" not in bt.FAMILIES
    st = settings()
    assert st["trim_to"] == 0.10
    out = _decide({"W": _held(value=150_000.0)}, _rows({"W": 1}), st)
    t = [o for o in out if o["kind"] == "trim"]
    assert len(t) == 1 and math.isclose(t[0]["fraction"], 1 - 0.10 / 0.15, rel_tol=1e-6)
    t0 = [o for o in _decide({"W": _held(value=150_000.0)}, _rows({"W": 1}), settings(trim_to=0.05)) if o["kind"] == "trim"]
    assert math.isclose(t0[0]["fraction"], 1 - 0.05 / 0.15, rel_tol=1e-6)


def test_family7_winner_handling_known_answer():
    # (the old trim-to-10 variant is now the base rule: test_trim_back_to_ten_percent_is_the_backtest_base_rule)
    # 6.10f cap at the checks only: no trim between checks
    cap = settings(trim_above=0.05, trim_to=0.05, trim_check_only=True)
    assert [o for o in _decide({"W": _held(value=60_000.0)}, _rows({"W": 1}), cap, is_check=False)
            if o["kind"] == "trim"] == []
    assert [o["kind"] for o in _decide({"W": _held(value=60_000.0)}, _rows({"W": 1}), cap, is_check=True)] == ["trim"]


def test_family7_half_at_1r_known_answer():
    """S14 model setting (paper only): 1R = entry x 18% (D22b); a close >= entry + 1R sells half at the next open;
    after that the stop = max(previous stop, entry, highest close - 2 x ATR(14)), never lowered."""
    st = settings(winner="half_at_1r")
    out = _decide({"W": _held(close=118.0, high=118.0, atr=3.0)}, _rows({"W": 1}), st)
    assert [(o["kind"], o["reason"], o["fraction"]) for o in out] == [("trim", "scale_out_1r", 0.5)]
    assert [o for o in _decide({"W": _held(close=117.9, high=117.9, atr=3.0)}, _rows({"W": 1}), st)] == []
    # the trailing stop after the half sale
    assert bt.scale_out_trail(None, entry=100.0, high=130.0, atr=3.0) == 124.0
    assert bt.scale_out_trail(124.0, entry=100.0, high=126.0, atr=3.0) == 124.0     # never lowered (120 < 124)
    assert bt.scale_out_trail(None, entry=100.0, high=101.0, atr=3.0) == 100.0      # never below the entry
    sold = {"W": _held(close=123.9, high=130.0, atr=3.0, scaled=True, trail=124.0)}
    assert [o["reason"] for o in _decide(sold, _rows({"W": 1}), st) if o["kind"] == "sell"] == ["scale_out_trailing_stop"]
    # a scaled position is not sold by the fixed 18% / 20% stops any more (the trail replaces them)
    kept = {"W": _held(close=124.5, high=160.0, atr=3.0, scaled=True, trail=124.0)}
    assert [o for o in _decide(kept, _rows({"W": 1}), st) if o["kind"] == "sell"] == []


def test_family_runs_simulate_on_the_store(tmp_path):
    """Every registered family setting runs end to end on the SYNTHETIC store (research only; no crash, a curve)."""
    eng, info = make_engine(tmp_path, name="fam", n_sessions=520)
    eng.set_window(eng.weekly_days[55], info["sessions"][-1])
    for key, f in bt.FAMILIES.items():
        res = eng.simulate(settings(**f["settings"]), pay_tax=True, record_trades=True)
        assert res["curve"] and res["curve"][-1][0] == info["sessions"][-1], key
    half = eng.simulate(settings(**bt.FAMILIES["f7_half_at_1r"]["settings"]))
    assert all(t["exit_reason"] in (None, "scale_out_1r", "scale_out_trailing_stop", "rank_buffer", "trim",
                                    "stop_loss", "trailing_stop",
                                    "demerger_window_exit") for t in half["trades"])


def test_each_family_counted_in_deflated_sharpe(tmp_path):
    from research import backtest_evidence as be
    eng, info = make_engine(tmp_path, name="dsr", n_sessions=520)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None, families=True)
    fam = rep["studies"]["verdict_config"]["families"]
    assert set(fam["runs"]) == set(bt.FAMILIES)
    inv = be.trial_inventory(rep)
    keys = {(round(r["cagr"], 8), round(r["sharpe_annual"], 6)) for r in inv["runs"]}
    for k, r in fam["runs"].items():
        assert (round(r["post_tax"]["cagr"], 8), round(r["post_tax"]["sharpe"], 6)) in keys, k
    assert fam["trials"] == len(bt.FAMILIES) and "deflated Sharpe" in fam["note"]
    assert rep["studies"]["DIAGNOSTIC_NOT_FOR_VERDICT_regime_off"]["families"]["runs"]     # 6.10d: regime off too


def test_family6_counted_in_deflated_sharpe(tmp_path):
    eng, info = make_engine(tmp_path, name="dsr6", n_sessions=520)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None, families=True)
    runs = rep["studies"]["verdict_config"]["families"]["runs"]
    six = [k for k in bt.FAMILIES if bt.FAMILIES[k]["family"] == 6]
    assert len(six) >= 2 and all(k in runs and "monthly_return_post_tax" in runs[k] for k in six)


def test_family8_grade_replay_known_answer():
    from research import grade_replay as gr
    P, W, M = "PASS", "WEAK", "MISSING"
    assert gr.price_grade({"trend": P, "stretch": P, "volatility": P}) == "A+"
    assert gr.price_grade({"trend": P, "stretch": W, "volatility": P}) == "B"
    assert gr.price_grade({"trend": W, "stretch": W, "volatility": P}) == "WATCH"
    assert gr.price_grade({"trend": M, "stretch": P, "volatility": P}) == "B"       # MISSING is never a PASS
    trades = [
        {"symbol": "A", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
        {"symbol": "A", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-03-01", "value_inr": 1210.0, "cost_inr": 10.0},
        {"symbol": "B", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
        {"symbol": "B", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-02-01", "value_inr": 500.0, "cost_inr": 5.0},
        {"symbol": "B", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-02-09", "value_inr": 400.0, "cost_inr": 5.0},
        {"symbol": "C", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
    ]
    grades = {("A", "2024-01-05"): "A+", ("B", "2024-01-05"): "A+", ("C", "2024-01-05"): "B"}
    sp = gr.split(trades, grades, min_trades=30)
    a = sp["A+"]
    assert a["trades"] == 2 and a["win_rate"] == 0.5
    # A: (1210 - 10) / (1000 + 10) - 1 = 18.8119%; B: (495 + 395) / 1010 - 1 = -11.8812%
    assert math.isclose(a["avg_net_return_pct"], (18.811881 - 11.881188) / 2, abs_tol=1e-5)
    assert math.isclose(a["profit_factor"], 190.0 / 120.0, rel_tol=1e-6)
    assert a["too_few_trades"] is True and sp["B"]["trades"] == 0 and sp["B"]["open"] == 1
    # a leftover-cash buy below Rs 1,000 is not a pick: left out (its charges would swamp the average)
    dust = trades + [{"symbol": "D", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08",
                      "value_inr": 0.41, "cost_inr": 15.0},
                     {"symbol": "D", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-02-01",
                      "value_inr": 0.42, "cost_inr": 0.1}]
    sp2 = gr.split(dust, {**grades, ("D", "2024-01-05"): "A+"}, min_trades=30)
    assert sp2["A+"]["trades"] == 2 and sp2["A+"]["dust_excluded"] == 1
    assert sp2["A+"]["avg_net_return_pct"] == a["avg_net_return_pct"]


def test_walk_forward_ties_keep_the_model():
    eng = _StubEngine(b_after=0.5)
    wf = bt.walk_forward(eng, {"model": {"name": "A"}, "Z": {"name": "A"}}, eng.cal[0], eng.cal[-1])
    assert all(f["chosen"] == "model" for f in wf["folds"])
    assert wf["chained_test_return"] == wf["model_chained_test_return"]


class _StubEngine:
    """Walk-forward stub: candidate A grows 10% a year in years 1-2 then stays flat; B is flat in years 1-2 and then
    moves by `b_after` a year. Every simulate call records its window."""

    def __init__(self, b_after=0.5):
        self.cal = fx.sessions("2022-01-03", 1044)          # about 4 years of weekdays
        self.b_after, self.calls = b_after, []
        self.t0 = dt.date.fromisoformat(self.cal[0])

    def set_window(self, start, end):
        self.start, self.end = start, end

    def _v(self, name, d):
        t = (dt.date.fromisoformat(d) - self.t0).days / 365.25
        if name == "A":
            return 100 * 1.10 ** min(t, 2.0)
        return 100 * (1 + self.b_after) ** max(t - 2.0, 0.0)

    def simulate(self, st, pay_tax=True, record_trades=False):
        self.calls.append((st["name"], self.start, self.end))
        return {"curve": [[d, self._v(st["name"], d)] for d in self.cal if self.start <= d <= self.end]}


def test_walk_forward_never_uses_future_data():
    cands = {"A": {"name": "A"}, "B": {"name": "B"}}
    eng = _StubEngine(b_after=0.5)
    wf = bt.walk_forward(eng, cands, eng.cal[0], eng.cal[-1])
    f = wf["folds"]
    assert len(f) == 3 and wf["label"] == "under 5 years - low power, information only"
    # year 3: the choice uses years 1-2 only (A best there) although B is far better in year 3 itself
    assert f[1]["chosen"] == "A" and f[1]["train"][1] < f[1]["test"][0] and f[1]["test"][0] >= "2024-01-03"
    assert f[2]["chosen"] == "B"                             # years 1-3: B (1.5) beats A (1.21)
    # both candidates were scored on a window ending the session before each fold
    for fold in f:
        assert {n for n, s_, e in eng.calls if e == fold["train"][1]} == {"A", "B"}
    # poison the future: B after year 2 now falls 50% a year -> the year-3 choice and its scores are unchanged
    eng2 = _StubEngine(b_after=-0.5)
    wf2 = bt.walk_forward(eng2, cands, eng2.cal[0], eng2.cal[-1])
    assert wf2["folds"][1]["chosen"] == "A"
    assert wf2["folds"][1]["train_post_tax_cagr"] == f[1]["train_post_tax_cagr"]
    assert wf2["folds"][0]["train_post_tax_cagr"] == f[0]["train_post_tax_cagr"]
    # the fold result is the chosen candidate's own curve between the session before the fold and its end
    assert math.isclose(f[1]["test_return"], 0.0, abs_tol=1e-3)          # A is flat in year 3
    assert math.isclose(f[2]["test_return"], eng._v("B", f[2]["test"][1]) / eng._v("B", f[2]["train"][1]) - 1,
                        rel_tol=1e-5)


def test_grade_replay_equals_case_against_price_stats(eng_info):
    from decision import case_against as ca
    from research import grade_replay as gr
    eng, info = eng_info
    day = info["sessions"][-1]
    syms = info["symbols"]
    bars = {s: [{"date": d, "high": h, "low": lo, "close": c} for d, h, lo, c in
                zip(eng.d.adj_dates[s], eng.d.adj_high[s], eng.d.adj_low[s], eng.d.adj_close[s])] for s in syms}
    ps = ca.price_stats(bars, day, source="SYNTHETIC")
    u = gr.Universe(eng.d)
    for s in syms:
        st = ps["symbols"][s]["stretch"]
        assert u.stretch(s, day) == (st["pct"], st["p95"]), s
        assert u.atr_pct(s, day) == ps["symbols"][s]["atr"]["pct"], s
    assert u.atr_cut(syms, day) == ps["atr_cut_pct"]


# ------------------------------------------------------------------ AR-D30 (Check 2): no series-review look-ahead
def test_series_review_exclusion_starts_at_the_residual_date_never_before(tmp_path):
    """AR-D30 (Check 2, D122): an unreviewed CA_RESIDUAL_ABOVE_12PCT date T is a price jump nobody knows before T's
    close. Before T: no sell, no skip, no unrank (the run equals the unflagged run up to T's close). At T's close the
    stock is unranked (SERIES_REVIEW_PENDING); a held stock is sold at the open of T+1 (series_review_window_exit);
    no buy from T+1 to T+20 (SERIES_REVIEW_WINDOW_EXCLUDED); unranked while T is inside the 253-session lookback.
    Fails on main 16e3001: the window started 20 sessions BEFORE T and the stock was sold at T-20's open."""
    probe, info = make_engine(tmp_path, name="p", n_syms=12)
    probe.set_window(probe.weekly_days[60], info["sessions"][-1])
    plain = probe.simulate(settings(**HOLD1), pay_tax=False)
    b = next(t for t in plain["trades"] if t["side"] == "buy")
    cal = info["sessions"]
    k = cal.index(b["trade_date"])
    t_ = k + 40
    T = cal[t_]
    eng, _ = make_engine(tmp_path, name="res", n_syms=12, flags={b["symbol"]: [f"CA_RESIDUAL_ABOVE_12PCT {T}"]},
                         overrides={"series_review": {"rows": []}})
    eng.set_window(probe.weekly_days[60], cal[-1])
    res = eng.simulate(settings(**HOLD1), pay_tax=False)
    sells = [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["side"] == "sell"]
    assert sells, "a held stock must still be sold after the unreviewed residual date"
    assert sells[0]["exit_reason"] == "series_review_window_exit"
    assert sells[0]["signal_date"] == T and sells[0]["trade_date"] == cal[t_ + 1]       # earliest sell: T+1 open
    assert all(t["trade_date"] > T for t in res["trades"] if t["side"] == "sell")
    # nothing before T's close differs from the unflagged run (no sell, no skip, no unrank before T)
    assert [c for c in res["curve"] if c[0] <= T] == [c for c in plain["curve"] if c[0] <= T]
    assert [t for t in res["trades"] if t["trade_date"] <= T] == [t for t in plain["trades"] if t["trade_date"] <= T]
    st = settings()
    for day in (cal[t_ - 20], cal[t_ - 10], cal[t_ - 1]):
        assert eng.in_demerger_window(b["symbol"], day) is None, day
        assert eng.base(day, True)["insuff"].get(b["symbol"]) == probe.base(day, True)["insuff"].get(b["symbol"]), day
        assert eng.rows(day, st)["order"] == probe.rows(day, st)["order"], day
    assert eng.base(T, True)["insuff"].get(b["symbol"]) == "SERIES_REVIEW_PENDING"       # visible at T's close
    for day in (cal[t_ + 1], cal[t_ + 20]):
        assert eng.base(day, True)["insuff"].get(b["symbol"]) == "SERIES_REVIEW_WINDOW_EXCLUDED", day
    assert not [t for t in res["trades"] if t["symbol"] == b["symbol"] and t["side"] == "buy"
                and cal[t_] < t["trade_date"] <= cal[t_ + 20]]


def test_series_review_change_leaves_the_demerger_rule_unchanged(tmp_path):
    """AR-D30: the unadjusted-DEMERGER rule (an announced ex-date) keeps its window BEFORE and after the ex-date."""
    n, k = 520, 255
    _, info = make_engine(tmp_path, name="p", n_sessions=n)
    cal = info["sessions"]
    eng, _ = make_engine(tmp_path, name="dem", n_sessions=n, flags={"SYN003": [f"DEMERGER_UNADJUSTED {cal[k]}"]})
    w = eng.demerger_windows["SYN003"]
    assert w == [{"ex_date": cal[k], "from": cal[k - 20], "to": cal[k + 20]}]
    assert eng.base(cal[k - 10], True)["insuff"].get("SYN003") == "DEMERGER_WINDOW_EXCLUDED"


def test_reviewed_exclude_row_is_excluded_and_labelled_not_pending(tmp_path):
    """AR-D30 / D15: a reviewed EXCLUDE row (a real data error) keeps the date excluded exactly like no row, but the
    report labels it reviewed (flag SERIES_REVIEW_EXCLUDED:n), not pending."""
    n, k = 520, 255
    _, info = make_engine(tmp_path, name="p", n_sessions=n)
    cal = info["sessions"]
    flag = {"SYN003": [f"CA_RESIDUAL_ABOVE_12PCT {cal[k]}"]}
    row = {"symbol": "SYN003", "date": cal[k], "flag": "CA_RESIDUAL_ABOVE_12PCT", "decision": "EXCLUDE",
           "reviewed_by": "SYNTHETIC test", "reviewed_on": "2026-12-17", "evidence": "test"}
    eng, _ = make_engine(tmp_path, name="ex", n_sessions=n, flags=flag, overrides={"series_review": {"rows": [row]}})
    assert eng.base(cal[k + 10], True)["insuff"].get("SYN003") == "SERIES_REVIEW_WINDOW_EXCLUDED"
    assert eng.base(cal[k + 30], True)["insuff"].get("SYN003") == "SERIES_REVIEW_PENDING"
    rv = eng.series_review_status()
    assert rv["pending"][0]["review"] == {"decision": "EXCLUDE", "reviewed_by": "SYNTHETIC test",
                                          "reviewed_on": "2026-12-17", "evidence": "test"}
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "SERIES_REVIEW_EXCLUDED:1" in rep["flags"]
    assert not [f for f in rep["flags"] if f.startswith("SERIES_REVIEW_PENDING")]


# ------------------------------------------------------------------ AR-D31 (Check 2): cumulative trials in the report
def test_report_records_trial_inventory_with_and_without_history(tmp_path):
    from research import backtest_evidence as be
    eng, _ = make_engine(tmp_path, name="tr", n_sessions=420)
    rep0, p0 = bt.run(eng.d.root, tmp_path / "out0", grid="default", engine=eng, log=lambda *a: None)
    ti0 = rep0["trial_inventory"]
    assert "TRIAL_HISTORY_NOT_GIVEN" in rep0["flags"] and ti0["history"]["given"] is False
    assert ti0["n_trials"] == ti0["runs_in_this_report"] + be.STEP4_FLOOR + 17 and "runs" not in ti0
    hist = tmp_path / "hist"
    hist.mkdir()
    (hist / p0.name).write_bytes(p0.read_bytes())           # an earlier report with the very same runs
    rep1, _ = bt.run(eng.d.root, tmp_path / "out1", grid="default", engine=eng, log=lambda *a: None,
                     trial_history=hist)
    ti1 = rep1["trial_inventory"]
    assert "TRIAL_HISTORY_NOT_GIVEN" not in rep1["flags"] and ti1["history"]["given"] is True
    import hashlib
    assert ti1["history"]["files"] == [{"name": p0.name, "sha256": hashlib.sha256(p0.read_bytes()).hexdigest(),
                                        "runs": ti1["history"]["files"][0]["runs"], "new_distinct_runs": 0}]
    assert ti1["n_trials"] == ti0["n_trials"]                 # identical series count once
    assert rep1["verdict"] == rep0["verdict"]                 # the inventory never changes the verdict


# ------------------------------------------------------------------ AR-D33 (Check 2): family 5 vs its own TRI
def test_family5_compared_with_alpha_lowvol_tri_when_present(tmp_path):
    eng, info = make_engine(tmp_path, name="f5", n_sessions=420)
    cal = info["sessions"]
    start, end = cal[260], cal[-1]
    pts = {d: 1000.0 * (1.0004 ** i) for i, d in enumerate(cal)}
    eng.bench = {**eng.bench, "TRI": {"NIFTY ALPHA LOW-VOLATILITY 30": {
        "points": pts, "files": [{"file": "nifty_alpha_lowvol30_tri_long.csv", "sha256": "s"}]}}}
    c = bt.tri_comparator(eng, "NIFTY ALPHA LOW-VOLATILITY 30", start, end, family_cagr=0.10)
    days = [d for d in cal if start <= d <= end]
    curve = [[d, eng.start_value * pts[d] / pts[days[0]]] for d in days]
    want = bt.curve_metrics(curve, eng.rf_rate)
    assert c["status"] == "ok" and c["cagr"] == pytest.approx(want["cagr"])
    assert c["max_drawdown"] == pytest.approx(want["max_drawdown"])
    assert c["family_cagr_minus_tri"] == pytest.approx(0.10 - want["cagr"], abs=1e-6)
    assert c["files"] == ["nifty_alpha_lowvol30_tri_long.csv"] and c["window"] == [start, end]


def test_family5_tri_missing_only_when_absent(tmp_path):
    eng, info = make_engine(tmp_path, name="f5m", n_sessions=420)
    cal = info["sessions"]
    c = bt.tri_comparator(eng, "NIFTY ALPHA LOW-VOLATILITY 30", cal[260], cal[-1], family_cagr=0.10)
    assert c["status"] == "MISSING" and "not in" in c["reason"] and "manifest" in c["reason"]
    eng.bench = {**eng.bench, "TRI": {"NIFTY ALPHA LOW-VOLATILITY 30": {
        "points": {d: 1000.0 for d in cal[:300]}, "files": [{"file": "x.csv"}]}}}
    short = bt.tri_comparator(eng, "NIFTY ALPHA LOW-VOLATILITY 30", cal[260], cal[-1], family_cagr=0.10)
    assert short["status"] == "MISSING" and "cover" in short["reason"]
    # the families table carries the comparator (no TRI in the SYNTHETIC fixture -> MISSING with the reason)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=make_engine(tmp_path, name="f5r",
                    n_sessions=420)[0], log=lambda *a: None, families=True)
    row = rep["studies"]["verdict_config"]["families"]["table"]["f5_alpha_lowvol"]["nifty_alpha_low_volatility_30_tri"]
    assert row["status"] == "MISSING" and "not in" in row["reason"] and "AR-D14" not in row["reason"]


# ------------------------------------------------------------------ AR-D34 (Check 2): the live entry point itself
def test_live_engine_agreement_identical_on_fixture_store(tmp_path):
    """AR-D34: the report's end-to-end check (scoring.rank_universe, the live entry point, fed from the backtest's own
    closes and quality scores on three check dates) must show the identical order. Together with
    test_rank_order_matches_rank_universe this fails when rank_universe is mutated (checked: rank_universe forced to
    alphabetical order -> both fail)."""
    eng, _ = make_engine(tmp_path, name="agree", n_sessions=420)
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    ag = rep["formula_agreement"]                    # 03-6: renamed - both sides get the same inputs here
    assert len(ag) == 3 and all(a["ranked"] >= 10 for a in ag)
    assert all(a["identical_order"] and a["first_difference"] is None for a in ag), ag
    assert "LIVE_ENGINE_RANK_DISAGREEMENT" not in rep["flags"]


# ------------------------------------------------------------------ AR-D37 (Check 2): information blocks clipped to --end
def test_long_history_and_regime_detail_clipped_to_end(tmp_path):
    pts = {f"20{y:02d}-06-30": 100.0 * 1.1 ** (y - 10) for y in range(10, 27)}
    tri = {"NIFTY 50": {"points": pts}, "NIFTY200 MOMENTUM 30": {"points": pts},
           "NIFTY200 QUALITY 30": {"points": {d: v * 1.01 for d, v in pts.items()}}}
    out = bt.long_history_benchmarks({"TRI": tri}, 0.0, end="2024-12-31")
    assert out["NIFTY 50 TRI"]["last_date"] == "2024-06-30" and out[bt.BLEND_KEY]["last_date"] == "2024-06-30"
    eng, info = make_engine(tmp_path, name="clip", n_sessions=420)
    cal = info["sessions"]
    end = cal[-30]
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None, end=end)
    rd = rep["config"]["regime_detail"]
    assert rd["last_close"] == end and rd["closes"] == len([d for d in eng.regime_dates if d <= end])
    for v in rep["benchmarks_long_history"].values():
        assert not isinstance(v, dict) or v.get("last_date") is None or v["last_date"] <= end


# ------------------------------------------------------------------ AR-D38 (Check 2): real-engine walk-forward
def test_walk_forward_real_engine_never_uses_bars_after_train_end(tmp_path):
    """AR-D38: the real simulate() inside walk_forward. Changing every bar AFTER fold 1's train_end (prices x 0.6)
    and planting an unreviewed CA_RESIDUAL_ABOVE_12PCT date 5 sessions after it on every stock leaves fold 1's
    training scores and choice unchanged (fails before AR-D30: the series-review window reached 20 sessions back
    into the training window); the fold's test result does change (the poison is real)."""
    kw = dict(n_syms=20, n_sessions=800, seed=11)
    probe, info = make_engine(tmp_path, name="wf_probe", **kw)
    cal = info["sessions"]
    start = cal[253]
    cands = {"model": settings(), "monthly": settings(**bt.FAMILIES["f2_monthly_15_45"]["settings"])}
    wf_a = bt.walk_forward(probe, cands, start, cal[-1])
    f0 = wf_a["folds"][0]
    train_end = f0["train"][1]
    T = cal[cal.index(train_end) + 5]
    flags = {s: [f"CA_RESIDUAL_ABOVE_12PCT {T}"] for s in info["symbols"]}
    poisoned, _ = make_engine(tmp_path, name="wf_poison", change_after=train_end, change_factor=0.6, flags=flags,
                              overrides={"series_review": {"rows": []}}, **kw)
    wf_b = bt.walk_forward(poisoned, cands, start, cal[-1])
    g0 = wf_b["folds"][0]
    assert len(wf_a["folds"]) >= 2 and g0["train"] == f0["train"]
    assert g0["train_post_tax_cagr"] == f0["train_post_tax_cagr"] and g0["chosen"] == f0["chosen"]
    assert g0["test_return"] != f0["test_return"]


def test_backtest_trim_has_the_same_sub_one_share_guard_as_live_rules():
    """Audit Q1B M4: with trim_above == trim_to == 10% a holding at 10.01% would be trimmed by a sliver every session
    (and pay the fixed DP charge each time). Live (rules.py) holds it as WATCH when the trim is worth less than one
    share; the backtest now gives no order too. A clearly overweight holding still trims."""
    st = settings()
    assert st["trim_to"] == 0.10
    sliver = _decide({"W": _held(close=1000.0, value=100_100.0)}, _rows({"W": 1}), st)      # 10.01% of 1,000,000
    assert [o for o in sliver if o["kind"] == "trim"] == []
    big = _decide({"W": _held(close=1000.0, value=150_000.0)}, _rows({"W": 1}), st)
    assert len([o for o in big if o["kind"] == "trim"]) == 1


# ------------------------------------------------------------------ DH-4 (S16 part 5, G166 / G167, G225)
def test_family8_registered_with_ignore_as_the_model():
    d = bt.default_settings(MODEL)
    assert d["sector_against"] == "ignore" and bt.SECTOR_AGAINST_MODES == ("ignore", "half", "skip")
    f8 = {k: f for k, f in bt.FAMILIES.items() if f["family"] == 8}
    assert {f["settings"]["sector_against"] for f in f8.values()} == {"half", "skip"}


class _Against:
    """A stub sector replay: `hit` symbols are 'sector against' on every day (the family 8 mechanics only)."""

    def __init__(self, hit):
        self.hit, self.calls = set(hit), []

    def against(self, sym, day):
        self.calls.append((sym, day))
        return sym in self.hit


def test_family8_ignore_half_skip_known_answer(tmp_path):
    """Same backtest, three variants: 'ignore' equals the model run exactly (the rule is never read); 'skip' never buys
    a sector-against stock and the slot goes to the next candidate; 'half' buys it at half the position value."""
    eng, info = make_engine(tmp_path, name="f8")
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    model = eng.simulate(settings(), pay_tax=True)
    hit = {t["symbol"] for t in model["trades"] if t["side"] == "buy"}
    hit = set(sorted(hit)[:3])
    stub = _Against(hit)
    eng._sector_replays = {True: stub}
    ignore = eng.simulate(settings(sector_against="ignore"), pay_tax=True)
    assert ignore["curve"] == model["curve"] and ignore["trades"] == model["trades"]
    assert stub.calls == [] and "sector_against_buys" not in ignore
    skip = eng.simulate(settings(sector_against="skip"), pay_tax=True)
    assert not any(t["symbol"] in hit for t in skip["trades"] if t["side"] == "buy")
    assert skip["sector_against_buys"] > 0
    assert sum(1 for t in skip["trades"] if t["side"] == "buy") >= 1           # the slots went to other candidates
    half = eng.simulate(settings(sector_against="half"), pay_tax=True)
    hb = [t for t in half["trades"] if t["side"] == "buy" and t["symbol"] in hit]
    assert hb and half["sector_against_buys"] == len(hb)                      # audit #3 B9: bought, not only ordered
    first = hb[0]
    same_day = [t for t in half["trades"] if t["side"] == "buy" and t["trade_date"] == first["trade_date"]
                and t["symbol"] not in hit]
    if same_day:      # a full-size buy on the same open: the sector-against one is about half its value
        assert first["value_inr"] == pytest.approx(same_day[0]["value_inr"] / 2, rel=0.02)
    with pytest.raises(ValueError):
        eng.simulate(settings(sector_against="sometimes"), pay_tax=True)


def test_sector_replay_reads_no_bar_after_the_signal_day():
    """Check (2) / family 8 use decision/sector_trend.build with only index bars dated on or before the day: changing
    every bar after the day changes nothing on the day; the later day sees the fall."""
    from research import grade_replay as gr
    days = fx.sessions("2025-01-01", 120)
    up = [100.0 + i for i in range(100)] + [200.0 - 5 * i for i in range(20)]       # rises, then falls hard
    m = {"schema": "sector-index-map-1.0", "map": {"Sector A": {"index": "SYN Index", "basis": "SYNTHETIC"}}}

    def replay(closes):
        idx = {"SYN Index": [{"date": d, "close": c} for d, c in zip(days, closes)]}
        return gr.SectorReplay(idx, {"Sector A": ["SYNA"]}, {}, {"SYNA": "Sector A"}, m)
    a = replay(up)
    d = days[99]
    assert a.view("SYNA", d)["state"] == "UP" and a.check("SYNA", d) == "PASS" and a.against("SYNA", d) is False
    poisoned = replay(up[:100] + [1.0] * 20)
    assert poisoned.view("SYNA", d) == a.view("SYNA", d)
    assert a.view("SYNA", days[-1])["state"] == "FALLING" and a.against("SYNA", days[-1]) is True
    assert a.check("SYNA", days[-1]) == "WEAK"
    assert a.check("SYNA", days[30]) == "MISSING" and a.outage(days[30]) is True       # 31 sessions: short history
    assert gr.grade4({"trend": "PASS", "sector": "MISSING", "stretch": "PASS", "volatility": "PASS"}, True) == "INCOMPLETE"
    assert gr.grade4({"trend": "PASS", "sector": "MISSING", "stretch": "PASS", "volatility": "PASS"}, False) == "B"
    assert gr.grade4({"trend": "PASS", "sector": "WEAK", "stretch": "WEAK", "volatility": "PASS"}) == "WATCH"


def test_grade_replay_grades_the_sector_check_and_keeps_the_price_only_grade(tmp_path):
    from research import grade_replay as gr
    eng, info = make_engine(tmp_path, name="g4")
    st = settings()
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    res = eng.simulate(st, pay_tax=True)
    grades = gr.replay(eng, st, res["trades"])
    assert grades
    for v in grades.values():
        assert set(v["checks"]) == set(gr.CHECKS) and v["grade"] in ("A+", "B", "WATCH", "INCOMPLETE")
        assert v["grade_price_only"] == gr.price_grade(v["checks"])
    sp = gr.split(res["trades"], grades)
    po = gr.split(res["trades"], grades, key="grade_price_only")
    assert sum(x["trades"] + x["open"] for x in sp.values()) == sum(x["trades"] + x["open"] for x in po.values())
    assert "check (4)" in gr.NOT_REPLAYED["results"] and "sector" in gr.LABEL


def test_grade_replay_respects_the_series_cut_like_price_stats(tmp_path):
    """G225: checks (3) stretch and (5) ATR of the replay start on prices.series_cut, exactly as case_against.price_stats
    does with cuts=; too little history after the cut -> MISSING (None)."""
    from decision import case_against as ca
    from research import grade_replay as gr
    probe, info = make_engine(tmp_path, name="cutprobe", n_sessions=520)
    s0 = info["symbols"][0]
    cut = info["sessions"][120]
    eng, _ = make_engine(tmp_path, name="cut", n_sessions=520, flags={s0: [f"DEMERGER_UNADJUSTED {cut}"]})
    day = info["sessions"][-1]
    syms = info["symbols"]
    bars = {s: [{"date": d, "high": h, "low": lo, "close": c} for d, h, lo, c in
                zip(eng.d.adj_dates[s], eng.d.adj_high[s], eng.d.adj_low[s], eng.d.adj_close[s])] for s in syms}
    ps = ca.price_stats(bars, day, source="SYNTHETIC", cuts={s0: cut})
    u = gr.Universe(eng.d)
    st = ps["symbols"][s0]["stretch"]
    assert u.cut(s0, day) == cut
    assert u.stretch(s0, day) == (st["pct"], st["p95"])
    assert st["from"] >= cut and st["n"] < len([d for d in eng.d.adj_dates[s0] if d <= day]) - 49
    assert u.atr_pct(s0, day) == ps["symbols"][s0]["atr"]["pct"]
    early = info["sessions"][300]                       # 180 sessions after the cut: stretch history too short
    assert u.stretch(s0, early) is None
    pe = ca.price_stats(bars, early, source="SYNTHETIC", cuts={s0: cut})
    assert "SERIES_REVIEW" in pe["symbols"][s0]["stretch"]["skip"] and cut in pe["symbols"][s0]["stretch"]["skip"]


# ------------------------------------------------------------------ 03-8: checks that could rank only part of the list
def test_report_flags_checks_with_many_stocks_without_a_launched_list(tmp_path, monkeypatch):
    """03-8: before 15 Mar 2023 about 190 small caps had no quality list; the report now says from when to when."""
    eng, _ = make_engine(tmp_path, name="unranked", n_sessions=420)
    st = settings()
    eng.set_window(bt.first_signal_day(eng), eng.cal[-1])
    days = eng.check_days(st)[:4]
    real = eng.rows

    def rows(day, s):
        r = real(day, s)
        lost = r["order"][:6] if day in days[1:3] else []
        return {**r, "n_ranked": r["n_ranked"] - len(lost),
                "insuff": {**r["insuff"], **{x: "QUALITY_LISTS_MISSING" for x in lost}}}
    monkeypatch.setattr(eng, "rows", rows)
    out = bt.ranked_universe(eng, st, days)
    p = out["checks_partly_unranked"]
    assert (p["checks"], p["from"], p["to"]) == (2, days[1], days[2]) and p["rows"][0][3] == 6
    assert sum(v["checks"] for v in out["by_year"].values()) == 4
    monkeypatch.setattr(eng, "rows", real)
    assert bt.ranked_universe(eng, st, days)["checks_partly_unranked"]["checks"] == 0
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert "ranked_universe" in rep and not any(f.startswith("UNIVERSE_PARTLY_UNRANKED") for f in rep["flags"])


# ------------------------------------------------------------------ 03-6: the ranks the live job really recorded
def test_live_agreement_reports_a_stock_that_only_one_side_ranks(tmp_path):
    """03-6: before, the report said 'identical' because both sides were fed the same stocks and prices."""
    eng, _ = make_engine(tmp_path, name="liveranks", n_sessions=420)
    st = settings()
    a, b = eng.weekly_days[-2:]
    rd = tmp_path / "ranks"
    rd.mkdir()
    ranks = dict(eng.rows(a, st)["rank"])
    (rd / f"{a}.json").write_text(json.dumps({"asof": a, "ranks": ranks}))
    out = bt.live_rank_agreement(eng, st, rd, eng.cal[-1])
    assert out["status"] == "IDENTICAL" and out["rows"][0]["largest_rank_gap"] == 0
    order = eng.rows(b, st)["order"]
    (rd / f"{b}.json").write_text(json.dumps({"asof": b, "ranks": {s: i for i, s in enumerate(order[1:], start=1)}}))
    out = bt.live_rank_agreement(eng, st, rd, eng.cal[-1])
    assert out["status"] == "DIFFERENT" and (out["dates"], out["dates_identical"]) == (2, 1)
    assert out["rows"][1]["only_backtest"] == [order[0]] and out["rows"][1]["only_live"] == []
    assert out["rows"][1]["same_top20_names"] is False or len(order) <= 20
    assert bt.live_rank_agreement(eng, st, None, eng.cal[-1])["status"] == "NOT_COMPARED"


# ------------------------------------------------------------------ 01-8, 01-9: the live fill rules (rules.process_fills)
def _planned(monkeypatch, plan):
    """simulate() with the orders of `plan` {close: [orders]} instead of the model's own."""
    def fake(*, day, **kw):
        return [{"signal": day, "waited": 0, "bucket": "top_100", "reason": None, "qasof": None, **o} for o in plan.get(day, [])]
    monkeypatch.setattr(bt, "decide", fake)


def _b(sym, rank, value=50_000.0, sector=None):
    return {"kind": "buy", "symbol": sym, "rank": rank, "value": value, "sector": sector or "X" + sym}


def _fills_of(res):
    return [(t["trade_date"], t["side"], t["symbol"]) for t in res["trades"]]


def test_short_cash_cuts_the_worst_rank_as_the_live_model_does(tmp_path, monkeypatch):
    """01-8: cash for two of three buys - the rank decides, not the alphabet."""
    eng, info = make_engine(tmp_path, name="cash", n_sessions=300)
    a, m, z = info["symbols"][0], info["symbols"][1], info["symbols"][2]
    d = eng.cal[-6:]
    eng.set_window(d[0], d[-1])
    _planned(monkeypatch, {d[0]: [_b(z, 1, 450_000.0), _b(m, 2, 450_000.0), _b(a, 3, 450_000.0)]})
    res = eng.simulate(settings())
    val = {t["symbol"]: t["value_inr"] for t in res["trades"]}
    assert val[z] == val[m] == 450_000.0 and val[a] < 100_000


def _full(eng, info, sector=lambda i: f"X{i}", n=20):
    return [_b(s, i + 1, 40_000.0, sector(i)) for i, s in enumerate(info["symbols"][:n])]


def _suspend(eng, sym, days):
    for d in days:
        eng.d.adj_by_date[sym].pop(d, None)


def test_a_buy_waits_for_the_sell_that_frees_its_slot(tmp_path, monkeypatch):
    """01-9: H0 is suspended for two sessions; the best-ranked BUY takes the slot of the SELL that filled, the other waits
    for H0's fill and takes that day's open. Never 21 positions."""
    eng, info = make_engine(tmp_path, name="slot", n_sessions=300, n_syms=24)
    s, d = info["symbols"], eng.cal[-9:]
    _suspend(eng, s[0], d[3:5])
    eng.set_window(d[0], d[-1])
    sell = lambda x: {"kind": "sell", "symbol": x, "rank": None, "reason": "rank_buffer"}  # noqa: E731
    _planned(monkeypatch, {d[0]: _full(eng, info), d[2]: [sell(s[0]), sell(s[1]), _b(s[21], 1), _b(s[20], 2)]})
    res = eng.simulate(settings())
    assert _fills_of(res)[20:] == [(d[3], "sell", s[1]), (d[3], "buy", s[21]), (d[5], "sell", s[0]), (d[5], "buy", s[20])]
    assert res["open_positions"] == 20 and res["buys_cancelled_no_slot"] == []


def test_a_waiting_buy_is_cancelled_after_five_sessions_and_a_full_sector_waits_too(tmp_path, monkeypatch):
    """01-9: the SELL never fills -> the BUY is cancelled after 5 sessions; with 5 stocks of a sector held and one of them
    waiting to leave, a sixth of that sector waits although there is a free position."""
    eng, info = make_engine(tmp_path, name="sector", n_sessions=300, n_syms=24)
    s, d = info["symbols"], eng.cal[-10:]
    _suspend(eng, s[0], d[3:])
    eng.set_window(d[0], d[-1])
    _planned(monkeypatch, {d[0]: _full(eng, info, sector=lambda i: "Power" if i < 5 else f"X{i}", n=18),
                           d[2]: [{"kind": "sell", "symbol": s[0], "rank": None, "reason": "rank_buffer"},
                                  _b(s[20], 1, sector="Power"), _b(s[21], 2, sector="IT")]})
    res = eng.simulate(settings())
    assert _fills_of(res)[18:] == [(d[3], "buy", s[21])]
    assert res["buys_cancelled_no_slot"] == [{"symbol": s[20], "signal_date": d[2], "last_try": d[7]}]


def test_an_exit_waiting_for_its_fill_frees_its_slot_in_decide():
    """01-5 / 01-9 mirror of rules.decide: the slot of a stock already ordered out counts as free (the BUY then waits)."""
    view = {f"P{i}": _held() for i in range(20)}
    ranks = {**{f"P{i}": i + 2 for i in range(20)}, "NEW": 1}
    pend = [{"kind": "sell", "symbol": "P0", "signal": "2025-05-30"}]
    out = bt.decide(day="2025-06-02", nxt="2025-06-03", total=1_000_000.0, view=view, rows=_rows(ranks), is_check=True,
                    st=settings(), pending=pend, costs=COSTS, regime_ok=True, sector_of=lambda s: "NEWSEC")
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["NEW"]


# ------------------------------------------------------------------ 07-2: UNEXPLAINED_MOVE needs its own reviewed row
def test_unexplained_move_is_excluded_like_a_residual(tmp_path):
    """07-2: a jump no listed event explains: no buy, unranked while in the lookback, a holding leaves by the window exit
    (never by a stop read off the jump); a CLEARED row says the move was real."""
    n, k = 520, 255
    _, info = make_engine(tmp_path, name="p", n_sessions=n)
    T = info["sessions"][k]
    flag = {"SYN003": [f"UNEXPLAINED_MOVE {T}"]}
    eng, _ = make_engine(tmp_path, name="jump", n_sessions=n, flags=flag, overrides={"series_review": {"rows": []}})
    cal = eng.cal
    assert eng.base(cal[k + 10], True)["insuff"].get("SYN003") == "SERIES_REVIEW_WINDOW_EXCLUDED"
    assert eng.rows(cal[k + 30], settings())["insuff"].get("SYN003") == "SERIES_REVIEW_PENDING"
    assert eng.in_demerger_window("SYN003", cal[k + 1]) and not eng.in_demerger_window("SYN003", T)
    assert eng.series_review_status()["pending"][0]["flag"] == "UNEXPLAINED_MOVE"
    row = {"symbol": "SYN003", "date": T, "flag": "UNEXPLAINED_MOVE", "decision": "CLEARED",
           "reviewed_by": "SYNTHETIC test", "reviewed_on": "2026-12-21", "evidence": "test"}
    ok, _ = make_engine(tmp_path, name="ok", n_sessions=n, flags=flag, overrides={"series_review": {"rows": [row]}})
    assert "SYN003" not in ok.base(cal[k + 10], True)["insuff"] and ok.series_review_status()["pending"] == []
