"""BL-1 (G372, D196): the stricter Buy rule of engine/research/strict_buy.py on SYNTHETIC data (offline)."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

import backtest as bt
import costs_tax
from decision import case_against as ca, sector_trend
from research import grade_replay as gr, strict_buy as sb
from tests import backtest_fixtures as fx
from tests.test_backtest import _decide, _held, _rows, make_engine, settings

ALL5 = {"points": list(sb.POINTS), "stretch": 0.05}


def _engine(tmp_path, name="s", **kw):
    eng, info = make_engine(tmp_path, name=name, n_sessions=460, **kw)
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    return eng, info


# ------------------------------------------------------------------ the hook
def test_no_key_is_the_model_and_an_empty_rule_changes_nothing(tmp_path):
    eng, _ = _engine(tmp_path)
    model = eng.simulate(settings())
    empty = eng.simulate(settings(strict_buy={"points": []}))
    assert "strict_buy" not in bt.default_settings(eng.model) and "strict_buy" not in model
    log = empty.pop("strict_buy")
    assert empty == model
    assert [d for d, _ in log["cash"]] == [d for d, _ in model["curve"]]
    assert sorted(s for r in log["buy_log"] for s in r["bought"]) == \
        sorted([t["symbol"] for t in model["trades"] if t["side"] == "buy"] + [x["symbol"] for x in model["buys_cancelled_no_bar"]
               + model["buys_cancelled_no_slot"] + model["buys_below_min_order"]])


def test_a_blocked_buy_gives_its_slot_to_the_next_of_the_same_top_n_and_no_holding_is_sold():
    ranks = {f"S{i}": i for i in range(1, 25)}
    held = {f"S{i}": _held(value=50_000.0) for i in range(1, 19)}                # 18 held, 2 slots free, S19..S24 follow
    st, log = settings(), []
    plain = _decide(dict(held), _rows(ranks), st)
    assert [o["symbol"] for o in plain if o["kind"] == "buy"] == ["S19", "S20"]
    out = _decide(dict(held), _rows(ranks), st, block_of=lambda s, d: ["STRETCHED"] if s in ("S1", "S19") else [], buy_log=log)
    assert [o["symbol"] for o in out if o["kind"] == "buy"] == ["S20"]           # S21 is outside the top 20: the slot stays cash
    assert not [o for o in out if o["kind"] == "sell"]                           # S1 is held: a point never sells it
    assert log[0]["free"] == 2 and log[0]["blocked"] == [["S19", ["STRETCHED"]]] and log[0]["bought"] == ["S20"]


def test_a_check_that_cannot_be_made_does_not_block():
    states = {"MOMENTUM_ONLY": sb.MISSING, "SECTOR_AGAINST": sb.MISSING, "HIGH_VOLATILITY": sb.MISSING, "STRETCHED@0.05": sb.MISSING}
    p = sb.Points.__new__(sb.Points)
    p.states = lambda s, d: states
    assert p.hits("X", "2025-01-01", ALL5) == []
    states["HIGH_VOLATILITY"] = sb.HIT
    assert p.hits("X", "2025-01-01", ALL5) == ["HIGH_VOLATILITY"]
    assert p.hits("X", "2025-01-01", {"points": ["MOMENTUM_ONLY"]}) == []


def test_unknown_point_or_stretch_number_is_refused(tmp_path):
    for spec in ({"points": ["NEGATIVE_NEWS"]}, {"points": ["STRETCHED"]}, {"points": ["STRETCHED"], "stretch": 0.07}):
        with pytest.raises(ValueError):
            sb.blocker(NS(), spec)


# ------------------------------------------------------------------ each point worked by hand
def _points(closes=None, *, highs=None, lows=None, q=None, sectors=None, members=None):
    closes = closes or {}
    days = fx.sessions("2024-01-01", max([len(c) for c in closes.values()] or [1]))
    syms = list(closes)
    d = NS(adj_dates={s: days for s in syms}, adj_close=closes, entry={}, sector={s: "Sector A" for s in syms},
           adj_high=highs or closes, adj_low=lows or closes, symbols=syms)
    d.atr = lambda s, day, n=14: bt.Data.atr(d, s, day, n)
    d._atr = {}
    eng = NS(d=d, members=lambda day: members or syms, rows=lambda day, st: {"q": q or {}, "feats": syms}, _strict_points={})
    return sb.Points(eng, None, "live", sectors=sectors or NS(check=lambda s, day: "MISSING")), days


def test_momentum_only_by_hand():
    p, days = _points({"A": [100.0], "B": [100.0], "C": [100.0]}, q={"A": 0.0, "B": 0.333333})
    assert [p.states(s, days[-1])["MOMENTUM_ONLY"] for s in "ABC"] == [sb.HIT, sb.CLEAR, sb.MISSING]


def test_sector_against_by_hand():
    """20 closes at 110, 49 at 100, the last at 90: average of the last 50 = 99.80, 20 sessions earlier = 104.00;
    90 < 99.80 < 104 -> against. With a last close of 101 it is not. 69 closes: cannot be made."""
    days = fx.sessions("2024-01-01", 70)
    m = {"schema": "sector-index-map-1.0", "map": {"Sector A": {"index": "SYN Index", "basis": "SYNTHETIC"}}}

    def state(closes, sector="Sector A"):
        idx = {"SYN Index": [{"date": d, "close": c} for d, c in zip(days[-len(closes):], closes)]}
        sec = sb.PitSectors(idx, {}, {}, {"A": sector}, m)
        p, _ = _points({"A": [100.0]}, q={"A": 1}, sectors=sec)
        p.eng.d.sector["A"] = sector
        return p.states("A", days[-1])["SECTOR_AGAINST"], sec
    s, sec = state([110.0] * 20 + [100.0] * 49 + [90.0])
    v = sec.view("A", days[-1])
    assert s == sb.HIT and (v["close"], v["average"], v["average_prev"]) == (90.0, 99.8, 104.0)
    assert state([110.0] * 20 + [100.0] * 49 + [101.0])[0] == sb.CLEAR
    assert state([110.0] * 19 + [100.0] * 49 + [90.0])[0] == sb.MISSING
    assert state([110.0] * 20 + [100.0] * 49 + [90.0], bt.UNCLASSIFIED_PAST_MEMBER)[0] == sb.MISSING


def test_high_volatility_by_hand():
    """20 stocks at 100 every day, daily range 1..20 rupees: ATR(14) / close = 1%..20%. Nearest rank of the top fifth =
    the 16th value = 16%, so the stocks with 16% to 20% are hit."""
    closes = {f"S{i:02d}": [100.0] * 30 for i in range(1, 21)}
    hi = {s: [100.0 + int(s[1:]) / 2] * 30 for s in closes}
    lo = {s: [100.0 - int(s[1:]) / 2] * 30 for s in closes}
    p, days = _points(closes, highs=hi, lows=lo)
    assert p.atr_cut(days[-1]) == 16.0
    assert [int(s[1:]) for s in closes if p.states(s, days[-1])["HIGH_VOLATILITY"] == sb.HIT] == [16, 17, 18, 19, 20]
    assert p.states("S20", days[10])["HIGH_VOLATILITY"] == sb.MISSING               # 11 bars: no ATR(14) yet
    few, days = _points({s: closes[s] for s in list(closes)[:19]}, highs=hi, lows=lo)
    assert few.states("S19", days[-1])["HIGH_VOLATILITY"] == sb.MISSING             # 19 stocks: no universe cut


def test_stretched_by_hand():
    """250 distances 0.1%, 0.2% ... 25.0% (each once). Nearest-rank cuts: top 10% = the 225th = 22.5%, 5% = the 238th =
    23.8%, 2.5% = the 244th = 24.4%. A close 23.0% above its average is stretched at 10% only, 24.0% also at 5%."""
    n = 49 + 250

    def last(value):
        p, days = _points({"A": [100.0] * n})
        vals = [i / 1000 for i in range(1, 251)]
        vals.remove(value)
        p.u._dist[("A", None)] = [None] * 49 + vals + [value]
        assert p.stretch("A", days[-1]) == (round(value * 100, 2), {0.10: 22.5, 0.05: 23.8, 0.025: 24.4})
        s = p.states("A", days[-1])
        return [s[f"STRETCHED@{x}"] for x in sb.STRETCH_SHARES]
    assert last(0.224) == [sb.CLEAR] * 3
    assert last(0.230) == [sb.HIT, sb.CLEAR, sb.CLEAR]
    assert last(0.240) == [sb.HIT, sb.HIT, sb.CLEAR]
    assert last(0.244) == [sb.HIT] * 3
    flat, days = _points({"A": [100.0] * n})
    assert flat.states("A", days[-1])["STRETCHED@0.1"] == sb.CLEAR                  # 0% above: never stretched
    up, days = _points({"A": [100.0] * (n - 1) + [110.0]})
    assert up.stretch("A", days[-1])[0] == round((110 / 100.2 - 1) * 100, 2) and up.states("A", days[-1])["STRETCHED@0.025"] == sb.HIT
    short, days = _points({"A": [100.0] * (n - 1)})
    assert short.states("A", days[-1])["STRETCHED@0.05"] == sb.MISSING              # 249 distances


# ------------------------------------------------------------------ the live code gives the same answer
def test_points_equal_the_live_case_against(tmp_path):
    eng, info = _engine(tmp_path, name="live")
    st, pts = settings(), None
    pts = sb.Points(eng, st)
    seen = set()
    for day in (eng.weekly_days[62], eng.weekly_days[75], eng.weekly_days[-2]):
        mem = eng.members(day)
        bars = {s: [{"date": d, "high": h, "low": lo, "close": c} for d, h, lo, c in
                    zip(eng.d.adj_dates[s], eng.d.adj_high[s], eng.d.adj_low[s], eng.d.adj_close[s])] for s in mem}
        by_sec = {}
        for s in mem:
            by_sec.setdefault(eng.d.sector[s], []).append(s)
        ctx = {"asof": day, "stats": ca.price_stats(bars, day, source="SYNTHETIC"),
               "sector_trends": sector_trend.build({}, by_sec, bars, day),
               "watchlist": {s: {"components": {"quality_score": eng.rows(day, st)["q"].get(s)}} for s in mem}}
        for s in mem:
            lines, skipped = ca.evaluate({"symbol": s, "sector": eng.d.sector[s], "close": bars[s][0]["close"]}, ctx)
            live = {x["code"] for x in lines}
            skip = {x["code"] for x in skipped}
            mine = pts.states(s, day)
            for code in sb.POINTS:
                k = "STRETCHED@0.05" if code == "STRETCHED" else code
                want = sb.HIT if code in live else (sb.MISSING if code in skip else sb.CLEAR)
                assert mine[k] == want, (day, s, code)
                seen.add((code, want))
    assert {(c, sb.HIT) for c in sb.POINTS} <= seen


# ------------------------------------------------------------------ no look-ahead
def test_future_bars_never_change_a_past_decision(tmp_path):
    a, info = _engine(tmp_path, name="a")
    x = info["sessions"][390]
    b, _ = _engine(tmp_path, name="b", change_after=x, change_factor=3.0)
    ra, rb = (e.simulate(settings(strict_buy=ALL5)) for e in (a, b))
    past = lambda rows, k: [r for r in rows if r[k] <= x]
    la, lb = ra["strict_buy"]["buy_log"], rb["strict_buy"]["buy_log"]
    assert past(la, "day") == past(lb, "day") and any(r["blocked"] for r in past(la, "day"))
    assert past(ra["trades"], "signal_date") and [t for t in ra["trades"] if t["trade_date"] <= x] == \
        [t for t in rb["trades"] if t["trade_date"] <= x]
    for day in [d for d in a.weekly_days if a.start <= d <= x]:
        for s in info["symbols"]:
            assert sb.points_of(a).states(s, day) == sb.points_of(b).states(s, day)
    assert ra["curve"] != rb["curve"]                                               # the change is real, only later


def test_proxy_sector_reads_only_the_members_of_that_day():
    days = fx.sessions("2024-01-01", 80)
    bars = {s: [{"date": d, "close": 100.0 * (1 + g) ** i} for i, d in enumerate(days)]
            for s, g in (("A", 0.001), ("B", 0.001), ("C", 0.001), ("LATER", -0.05))}
    sec = sb.PitSectors({}, {}, bars, {s: "Sector X" for s in bars}, {"map": {}})
    sec.members_on = lambda day: list(bars) if day == days[-1] else ["A", "B", "C"]
    assert sec.view("A", days[-2])["members"] == 3 and sec.check("A", days[-2]) == "PASS"
    assert sec.view("A", days[-1])["members"] == 4 and sec.check("A", days[-1]) == "WEAK"


# ------------------------------------------------------------------ measures
def test_forward_return_by_hand(tmp_path):
    eng, info = _engine(tmp_path, name="f")
    s, day = info["symbols"][0], eng.weekly_days[70]
    i = eng.d.cal_pos[day]
    fill, ex = eng.cal[i + 1], eng.cal[i + 21]
    r = sb.forward(eng, [(s, day, 50)])[0]
    value = 50_000 * eng.d.adj_by_date[s][ex][1] / eng.d.adj_by_date[s][fill][0]
    cb = costs_tax.trade_cost("buy", 50_000, fill, liquidity_bucket="top_100", constants=eng.costs)["total_inr"]
    cs = costs_tax.trade_cost("sell", value, ex, liquidity_bucket="top_100", constants=eng.costs)["total_inr"]
    assert r["ret"][20] == pytest.approx((value - cs) / (50_000 + cb) - 1)
    late = sb.forward(eng, [(s, eng.cal[-10], 50)])[0]
    assert late["left_out"] == {20: "horizon passes the window end", 60: "horizon passes the window end"}


def test_growth_list_view_and_groups_by_hand():
    curve = [["2023-06-01", 100.0], ["2023-12-29", 110.0], ["2024-06-03", 99.0], ["2024-12-31", 121.0]]
    assert sb.yearly(curve) == pytest.approx({"2023": 0.10, "2024": 0.10})
    hit = {"MOMENTUM_ONLY": sb.CLEAR, "SECTOR_AGAINST": sb.CLEAR, "HIGH_VOLATILITY": sb.HIT}
    ok = {**hit, "HIGH_VOLATILITY": sb.MISSING}
    cd = [{"candidates": [{"states": hit}, {"states": ok}]}, {"candidates": [{"states": hit}]}]
    v = sb.list_view(cd, sb.VARIANTS["B"])
    assert (v["names_a_day"], v["left_a_day"], v["taken_share"], v["days_with_none_left"]) == (1.5, 0.5, 2 / 3, 1)
    g = sb.compare_groups([("d1", 0.03), ("d2", 0.03)], [("d1", 0.01), ("d2", 0.01)], n_boot=200)
    assert g["diff"] == pytest.approx(0.02) and g["lo"] == pytest.approx(0.02) and g["hi"] == pytest.approx(0.02)


def test_random_blocks_are_repeatable_and_last_a_month():
    f = sb.blocker(NS(), {"random": {"p": 0.5, "seed": 1}})
    got = [bool(f(f"S{i}", "2025-03-07")) for i in range(400)]
    assert got == [bool(f(f"S{i}", "2025-03-28")) for i in range(400)] and 150 < sum(got) < 250
    assert got != [bool(f(f"S{i}", "2025-04-04")) for i in range(400)]


def test_replay_definitions_use_grade_replay_as_it_is(tmp_path):
    eng, info = _engine(tmp_path, name="r")
    st, day = settings(), eng.weekly_days[70]
    p = sb.Points(eng, st, "replay")
    assert type(p.sectors) is gr.SectorReplay
    u = gr.Universe(eng.d, p.sectors)
    cut = u.atr_cut(list(eng.rows(day, st)["feats"]), day)
    for s in list(eng.rows(day, st)["feats"])[:10]:
        ck, mine = u.checks(s, day, cut), p.states(s, day)
        for a, b in (("sector", "SECTOR_AGAINST"), ("stretch", "STRETCHED@0.05"), ("volatility", "HIGH_VOLATILITY")):
            assert mine[b] == {"WEAK": sb.HIT, "PASS": sb.CLEAR, "MISSING": sb.MISSING}[ck[a]]
