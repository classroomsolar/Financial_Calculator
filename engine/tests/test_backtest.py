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
                              "treatment": "excluded like an unadjusted demerger (window + lookback)"}]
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
