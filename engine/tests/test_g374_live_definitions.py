"""G374 (26 Dec 2026): the grade replay reads the two inputs exactly as the live list does.
(1) The volatility (ATR) cut is taken over every index member of the day with a bar - live: decision/pipeline._case_stats
over the whole watchlist (ranked, liquidity-dropped and unrankable rows), not only the ranked stocks.
(2) A PROXY sector (no NSE index) is the average of the index members OF THAT DAY - live: decision/pipeline._sector_trends
over the universe file of the run - and a stock without a known industry has no sector reading (MISSING), never one
shared pseudo sector. SYNTHETIC fixtures only."""
from __future__ import annotations

from pathlib import Path

import pytest

import backtest as bt
from decision import case_against as ca
from research import grade_replay as gr
from tests import backtest_fixtures as fx
from tests import test_backtest as tb

M = {"schema": "sector-index-map-1.0", "map": {"Indexed": {"index": "SYN Index", "basis": "SYNTHETIC"},
                                               "Proxy": {"index": None, "basis": "SYNTHETIC"}}}
DAYS = fx.sessions("2025-01-01", 120)
UP = [100.0 * 1.01 ** i for i in range(120)]
DOWN = [100.0 * 0.98 ** i for i in range(120)]
UNKNOWN = bt.UNCLASSIFIED_PAST_MEMBER


def _bars(closes):
    return [{"date": d, "close": c} for d, c in zip(DAYS, closes)]


def _replay(members_on=None, sector="Proxy", idx=None):
    """A1-A3 rise, B1-B3 fall, all of one industry."""
    mb = {**{f"A{i}": _bars(UP) for i in (1, 2, 3)}, **{f"B{i}": _bars(DOWN) for i in (1, 2, 3)}}
    of = {s: sector for s in mb}
    return gr.SectorReplay({"SYN Index": idx or []}, {sector: sorted(mb)}, mb, of, M, members_on=members_on)


# ------------------------------------------------------------------ (2) PROXY sectors: the members of the day
def test_a_proxy_sector_uses_only_the_members_of_that_day():
    d1, d2 = DAYS[100], DAYS[110]
    mem = {d1: ["A1", "A2", "A3"], d2: ["B1", "B2", "B3"]}
    r = _replay(members_on=lambda d: mem[d])
    assert (r.view("A1", d1)["state"], r.view("A1", d1)["members"], r.check("A1", d1)) == ("UP", 3, "PASS")
    assert (r.view("B1", d2)["state"], r.view("B1", d2)["members"], r.check("B1", d2)) == ("FALLING", 3, "WEAK")
    assert r.against("A1", d1) is False and r.against("B1", d2) is True
    # the same bars averaged over every stock ever loaded give another reading on d1: the old, wrong one
    assert _replay().view("A1", d1)["state"] == "FALLING"


def test_a_stock_that_joins_later_changes_nothing_before_it_joins():
    """No look-ahead: B1-B3 join on the next session; on the day before, their bars (which exist) are not read."""
    day, nxt = DAYS[100], DAYS[101]

    def on(d):
        return ["A1", "A2", "A3"] + (["B1", "B2", "B3"] if d >= nxt else [])
    alone = _replay(members_on=lambda d: ["A1", "A2", "A3"])
    joined = _replay(members_on=on)
    assert joined.view("A1", day) == alone.view("A1", day) and joined.view("A1", day)["members"] == 3
    assert joined.view("A1", nxt)["members"] == 6


def test_too_few_members_on_the_day_is_missing():
    r = _replay(members_on=lambda d: ["A1", "A2", "NO_PRICES"])
    v = r.view("A1", DAYS[100])
    assert (v["state"], v["members"]) == ("NO_DATA", 2) and r.check("A1", DAYS[100]) == "MISSING"
    assert r.outage(DAYS[100]) is True


def test_index_sectors_are_unchanged_by_the_members_of_the_day():
    idx = _bars(DOWN)
    fixed = _replay(sector="Indexed", idx=idx)
    pit = _replay(sector="Indexed", idx=idx, members_on=lambda d: ["A1"])
    for d in (DAYS[30], DAYS[100]):
        assert pit.view("A1", d) == fixed.view("A1", d) and pit.view("A1", d)["kind"] == "INDEX"
    assert pit.check("A1", DAYS[100]) == "WEAK" and pit.check("A1", DAYS[30]) == "MISSING"


# ------------------------------------------------------------------ (2) no known industry -> no reading
@pytest.mark.parametrize("members_on", [None, lambda d: ["X1", "X2", "X3"]])
def test_an_unknown_industry_is_missing_and_never_a_shared_sector(members_on):
    mb = {s: _bars(DOWN) for s in ("X1", "X2", "X3")}
    r = gr.SectorReplay({}, {UNKNOWN: ["X1", "X2", "X3"]}, mb, {s: UNKNOWN for s in mb}, M, members_on=members_on)
    d = DAYS[100]
    assert r.check("X1", d) == "MISSING" and r.view("X1", d) is None and r.against("X1", d) is False
    assert UNKNOWN not in r.trends(d)["sectors"]
    assert r.outage(d) is True               # the pseudo sector never hides a list-wide outage


# ------------------------------------------------------------------ from the backtest data
def _engine(tmp_path, name):
    eng, info = tb.make_engine(tmp_path, name=name)
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    return eng, info


def test_from_data_says_so_when_it_gets_no_members_function(tmp_path, capsys):
    eng, info = _engine(tmp_path, "fd")
    capsys.readouterr()
    a = gr.SectorReplay.from_data(eng.d, members_on=eng.members)
    assert capsys.readouterr().out == "" and a.membership == gr.MEMBERS_OF_THE_DAY
    b = gr.SectorReplay.from_data(eng.d)
    out = capsys.readouterr().out
    assert "::warning::" in out and "members_on" in out and b.membership == gr.MEMBERS_FIXED
    day = info["sessions"][-1]                # every SYNTHETIC stock is a member on every day: both agree here
    assert a.trends(day)["sectors"] == b.trends(day)["sectors"]


def test_from_data_leaves_the_unknown_industry_out(tmp_path):
    eng, info = _engine(tmp_path, "unk")
    lost = info["symbols"][:4]
    for s in lost:
        eng.d.sector[s] = UNKNOWN
    r = gr.SectorReplay.from_data(eng.d, members_on=eng.members)
    day = info["sessions"][-1]
    assert UNKNOWN not in r.trends(day)["sectors"] and not set(lost) & set(r.mb)
    assert {r.check(s, day) for s in lost} == {"MISSING"}
    assert eng.d.sector[lost[0]] == UNKNOWN   # the backtest's own sector cap still reads its bucket


def test_replay_needs_an_engine_that_knows_its_members():
    class NoMembers:
        d = None
    with pytest.raises(TypeError, match="members"):
        gr.replay(NoMembers(), {}, [])


# ------------------------------------------------------------------ (1) the volatility cut + both together
def _live_stats(eng, day, syms):
    d = eng.d
    bars = {s: [{"date": x, "high": h, "low": lo, "close": c} for x, h, lo, c in
                zip(d.adj_dates[s], d.adj_high[s], d.adj_low[s], d.adj_close[s])] for s in syms}
    return ca.price_stats(bars, day, source="SYNTHETIC")


def test_the_volatility_cut_is_taken_over_every_member_with_a_bar(tmp_path, monkeypatch):
    eng, info = _engine(tmp_path, "atr")
    st = tb.settings()
    trades = eng.simulate(st, pay_tax=True)["trades"]
    real = eng.members
    monkeypatch.setattr(eng, "members", lambda day, past=True: real(day, past) + ["NOT_IN_THE_STORE"])
    seen, checks = {}, gr.Universe.checks

    def spy(self, s, day, cut):
        seen[day] = cut
        return checks(self, s, day, cut)
    monkeypatch.setattr(gr.Universe, "checks", spy)
    grades = gr.replay(eng, st, trades)
    u, differs = gr.Universe(eng.d), 0
    assert seen
    for day, cut in seen.items():
        ranked = list(eng.rows(day, st)["feats"])
        assert len(ranked) < len(info["symbols"])                 # the liquidity screen left some members out
        live = _live_stats(eng, day, info["symbols"])
        assert cut == live["atr_cut_pct"], day
        differs += cut != u.atr_cut(ranked, day)
        for (s, d), rec in grades.items():
            if d == day:
                want = "WEAK" if live["symbols"][s]["atr"]["pct"] >= live["atr_cut_pct"] else "PASS"
                assert rec["checks"]["volatility"] == want
    assert differs > 0                                            # the old cut (ranked stocks only) was another number


def test_replay_reads_the_members_of_the_day_for_the_sector_check(tmp_path, monkeypatch):
    """replay() builds its own SectorReplay on the engine's members: with an index of two stocks on the signal days no
    PROXY sector has its three members, so every sector check is MISSING and the day an outage."""
    eng, info = _engine(tmp_path, "sec")
    st = tb.settings()
    trades = eng.simulate(st, pay_tax=True)["trades"]
    before = gr.replay(eng, st, trades)
    assert any(v["checks"]["sector"] != "MISSING" for v in before.values())
    monkeypatch.setattr(eng, "members", lambda day, past=True: info["symbols"][:2])
    after = gr.replay(eng, st, trades)
    assert after and all(v["checks"]["sector"] == "MISSING" and v["sector_outage"] and v["grade"] == "INCOMPLETE"
                         for v in after.values())


def test_the_model_run_never_builds_a_sector_replay(tmp_path, monkeypatch):
    """sector_against 'ignore' (the model): the replay is not even made, so its definition cannot move the run."""
    eng, _ = _engine(tmp_path, "ign")

    def boom(*a, **k):
        raise AssertionError("the model run must not read the sector replay")
    monkeypatch.setattr(gr.SectorReplay, "from_data", boom)
    assert eng.simulate(tb.settings(), pay_tax=True)["trades"]


def test_family_8_of_the_backtest_uses_the_members_of_the_day():
    """backtest.Engine.simulate (setting sector_against) hands its own members(day) to the replay; the text is checked
    because the default run never builds one."""
    src = (Path(__file__).resolve().parents[1] / "backtest.py").read_text(encoding="utf-8")
    assert src.count("SectorReplay.from_data(") == \
        src.count("SectorReplay.from_data(d_, members_on=lambda day: self.members(day, past))") == 1
