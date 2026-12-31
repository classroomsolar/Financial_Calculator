"""Audit 0 (AI Studio audit #4, 28 Dec 2026), part B: one test or more per fixed finding, and the neighbours that must not change.
All data is SYNTHETIC; the NSE reply is the one recorded on 7 Dec 2026."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt  # noqa: E402
import backtest_fixtures as fx  # noqa: E402
import test_b2_rerun_stats as t_ev  # noqa: E402
import test_b6c_money as money  # noqa: E402
from algo import algo_backtest as ab  # noqa: E402
from research import backtest_evidence as be  # noqa: E402
from sources import mf_tracking, nse_mcp  # noqa: E402
from sources import own_prices as op  # noqa: E402
from test_own_prices import HOL, Client, at, closes, q, run, write_symbols  # noqa: E402
from universe import store  # noqa: E402

D1, D2, D3, D4 = "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"


def bonus(f, ex=D2):
    return [{"exDate": ex, "actionType": "BONUS", "adjustmentFactor": f}]


def step(doc, day, quotes, client=None):
    doc, log = op.update_closes(doc, Client.see(quotes), client or Client(), now=at(day), holidays=HOL)
    assert op.check_closes(doc) == []
    return doc, log


# ---------------------------------------------------------------- B1: trials of a stored report
def _algo_doc(monkeypatch):
    monkeypatch.setattr(be, "algo_runs", lambda s: ([{"label": "new", "monthly": {}}], 30, "note") if s else None)
    monkeypatch.setattr(be, "excess_sharpe_per_month", lambda *a: 0.3)
    monkeypatch.setattr(be, "scale_out_compare_runs", lambda s: 0)


def test_b1_a_stored_report_takes_a_newer_algo_file(monkeypatch):
    rep = t_ev._series_report([1, 2, 3])
    rec = be.trial_inventory(rep, history=[{"name": "b.json", "sha256": "s", "report": t_ev._series_report([7, 8])}])
    stored = json.loads(json.dumps({k: v for k, v in rec.items() if k != "runs"}))            # as backtest.py writes it
    _algo_doc(monkeypatch)
    full, got = be.with_algo_runs(rec, rep, {"x": 1}), be.with_algo_runs(stored, rep, {"x": 1})
    assert "runs" not in got and {k: v for k, v in full.items() if k != "runs"} == got
    assert got["n_trials"] == len(full["runs"]) + 30 + sum(t["runs"] for t in got["earlier"] if t["id"] != be.EARLIER_TRIALS[1]["id"])
    rep["trial_inventory"] = stored
    assert be.build(rep, None, algo_stats={"x": 1})["trials"]["n_trials"] == got["n_trials"]
    assert be.with_algo_runs(stored, rep, None) == stored


def test_b1_an_older_report_says_what_to_give(monkeypatch):
    _algo_doc(monkeypatch)
    with pytest.raises(ValueError, match="--trial-history"):
        be.with_algo_runs({"earlier": [], "n_trials": 5}, {}, {"x": 1})


def test_b1_the_backtest_report_keeps_what_is_needed(tmp_path):
    import test_backtest as tb
    eng, _ = tb.make_engine(tmp_path, name="b1", n_sessions=420)
    ti = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)[0]["trial_inventory"]
    assert "runs" not in ti and ti["without_algo"]["runs"] == ti["runs_in_this_report"] > 0


# ---------------------------------------------------------------- B2: scaled closes
@pytest.mark.parametrize("a,b,f,c", [(10.01, 10.00, 0.5, 4.95), (100.04, 100.0, 0.1, 9.9), (200.04, 200.0, 0.1, 19.0)])
def test_b2_two_near_peaks_stay_two_after_a_bonus(a, b, f, c):
    doc, _ = run([(D1, {"AAA": q(a, D1)}), (D2, {"AAA": q(b, D2, a)})])
    doc, log = step(doc, D3, {"AAA": q(c, D3, b)}, Client({"AAA": bonus(f, D3)}))
    got = closes(doc, "AAA")
    assert [d for d, _ in got] == [D1, D2, D3] and got[0][1] == pytest.approx(a * f) and got[1][1] == pytest.approx(b * f)
    assert not log["bad_rows"] and not log["unexplained"]


def test_b2_a_tiny_price_is_never_scaled_to_zero():
    doc, _ = run([(D1, {"AAA": q(0.03, D1)}), (D2, {"AAA": q(0.02, D2, 0.03, 0.03)})], Client())
    doc, _ = step(doc, D3, {"AAA": q(0.002, D3, 0.02)}, Client({"AAA": bonus(0.1, D3)}))
    assert min(v for _, v in closes(doc, "AAA")) > 0


def test_b2_equal_peaks_become_the_later_one():
    assert op._scaled([0, 10.0, 1, 10.0, 2, 4.0], [D1, D2, D3], [(D3, 0.5)]) == [1, 5.0, 2, 4.0]


def test_b2_one_bad_row_does_not_stop_the_others(monkeypatch):
    doc, _ = run([(D1, {"AAA": q(100, D1), "BBB": q(100, D1)})])
    real = op._scaled
    monkeypatch.setattr(op, "_scaled", lambda p, d, s: [0, -1.0] if p[1] == 100 and p[-1] == 99 else real(p, d, s))
    doc, log = step(doc, D2, {"AAA": q(99, D2, 100), "BBB": q(98, D2, 100)})
    assert log["bad_rows"] == ["AAA"] and doc["stocks"]["AAA"] == {"f": 1, "p": [1, 99.0], "e": [[D2, None]]}
    assert closes(doc, "BBB") == [(D1, 100.0), (D2, 98.0)]
    monkeypatch.setattr(op, "MAX_BAD_ROWS", 0)                                                # many = the program is wrong
    with pytest.raises(op.OwnPricesError, match="fail the file's own rule"):
        op.update_closes(run([(D1, {"AAA": q(100, D1)})])[0], {"AAA": q(99, D2, 100)}, Client(), now=at(D2), holidays=HOL)


def test_b2_one_odd_symbol_does_not_stop_the_others(tmp_path, monkeypatch, capsys):
    f = tmp_path / "s.csv"
    f.write_text("symbol\nAAA\nB B\n&M\nM&M\n", encoding="utf-8")
    assert op.read_symbols(f) == ["AAA", "M&M"] and "B B" in capsys.readouterr().out
    monkeypatch.setattr(op, "MAX_BAD_ROWS", 1)
    with pytest.raises(op.OwnPricesError, match="not NSE-style"):
        op.read_symbols(f)


# ---------------------------------------------------------------- B4: a share that left stays away
def test_b4_a_dropped_share_does_not_come_back_with_its_old_close():
    days = ["2026-10-01", "2026-10-05"]
    doc, _ = run([(days[0], {"AAA": q(1, days[0]), "OLD": q(500, days[0])}), (days[1], {"AAA": q(1, days[1]), "OLD": q(300, days[1], 500, 400)})])
    for day in (D2, D3):                                                                       # the same night and the night after
        doc, log = step(doc, day, {"AAA": q(1, day), "OLD": q(300, days[1])})
        assert "OLD" not in doc["stocks"]
    doc, _ = step(doc, D4, {"AAA": q(1, D4), "OLD": q(290, D4, 300), "NEW": q(7, D3)})
    assert doc["stocks"]["OLD"]["f"] == doc["dates"].index(D4)                                 # trades again: a new start
    assert closes(doc, "NEW") == [(D3, 7.0)]                                                   # a new share that did not trade today


# ---------------------------------------------------------------- B5: no answer is no "nothing happened"
def test_b5_an_unanswered_question_is_by_hand_and_healed_by_the_next_run():
    doc, _ = run([(D1, {"AAA": q(100, D1), "BBB": q(50, D1)})])
    before = doc["stocks"]["AAA"]
    night = {"AAA": q(83.33, D2, 100), "BBB": q(50, D2)}
    doc, log = step(doc, D2, night, Client(fail=("AAA",)))
    assert doc["stocks"]["AAA"] == {"f": 1, "p": [1, 83.33], "e": [[D2, None]]} and log["unexplained"] == ["AAA"]
    assert doc["ask_again"] == {"AAA": {**before, "n": [1, 83.33]}} and closes(doc, "BBB")[-1] == (D2, 50.0)
    c = Client({"AAA": bonus(1 / 1.2)})
    healed, _ = step(doc, D2, night, c)                                                        # the run of the next morning
    assert "ask_again" not in healed and healed["stocks"]["AAA"]["f"] == 0 and healed["stocks"]["AAA"]["e"] == [[D2, 0.833333]]
    assert closes(healed, "AAA")[0][1] == pytest.approx(83.3333, abs=1e-3) and c.asked == [("AAA", D1, D2)]
    doc, _ = step(doc, D3, {"AAA": q(90, D3, 83.33), "BBB": q(50, D3)}, Client(fail=("AAA",)))  # a second night without an answer
    assert doc["ask_again"]["AAA"]["n"] == [1, 83.33, 2, 90.0] and doc["stocks"]["AAA"]["e"] == [[D3, None]]
    late, _ = step(doc, D4, {"AAA": q(80, D4, 90), "BBB": q(50, D4)}, Client({"AAA": bonus(1 / 1.2)}))
    assert closes(late, "AAA") == [(D3, 90.0), (D4, 80.0)] and late["stocks"]["AAA"]["f"] == 0   # the closes between are not lost
    none, _ = step(doc, D4, {"AAA": q(80, D4, 90), "BBB": q(50, D4)}, Client())                # the answer "nothing happened"
    assert closes(none, "AAA") == [(D1, 100.0), (D3, 90.0), (D4, 80.0)] and "e" not in none["stocks"]["AAA"]


def test_b5_an_answer_without_a_factor_ends_the_waiting():
    doc, _ = run([(D1, {"AAA": q(100, D1)})])
    doc, _ = step(doc, D2, {"AAA": q(83, D2, 100)}, Client(fail=("AAA",)))
    dem = [{"exDate": D2, "actionType": "OTHER", "purpose": "Demerger", "adjustmentFactor": 1.0}]
    doc, _ = step(doc, D3, {"AAA": q(82, D3, 83)}, Client({"AAA": dem}))
    assert "ask_again" not in doc and doc["stocks"]["AAA"] == {"f": 2, "p": [2, 82.0], "e": [[D2, None]]}


def test_b5_a_question_never_answered_ends_after_45_days():
    a, b = "2026-10-30", "2026-11-02"
    doc, _ = run([(a, {"AAA": q(100, a)})])
    doc, _ = step(doc, b, {"AAA": q(83, b, 100)}, Client(fail=("AAA",)))
    c = Client()
    doc, _ = step(doc, D4, {"AAA": q(82.9, D4, 83)}, c)
    assert "ask_again" not in doc and c.asked == [] and doc["stocks"]["AAA"]["e"] == [[b, None]]


def test_b5_a_dead_service_is_not_asked_a_thousand_times():
    syms = [f"S{i:03d}" for i in range(40)]
    doc, _ = run([(D1, {s: q(100, D1) for s in syms})])
    c = Client(fail=syms)
    doc, log = step(doc, D2, {s: q(90, D2, 100, 90) for s in syms}, c)
    assert len(c.asked) == op.CA_GIVE_UP and len(doc["ask_again"]) == 40
    c = Client()
    doc, _ = step(doc, D2, {s: q(90, D2, 100, 90) for s in syms}, c)
    assert len(c.asked) == 40 and "ask_again" not in doc and all(closes(doc, s) == [(D1, 100.0), (D2, 90.0)] for s in syms)


def test_b5_an_incomplete_answer_about_one_share_does_not_stop_the_others():
    class Half(Client):
        def corporate_actions(self, sym, a, b):
            self.asked.append(sym)
            raise nse_mcp.SourceDataError("incomplete")
    syms = [f"S{i:03d}" for i in range(12)]
    c = Half()
    step(run([(D1, {s: q(100, D1) for s in syms})])[0], D2, {s: q(90, D2, 100, 90) for s in syms}, c)
    assert len(c.asked) == 12


@pytest.mark.parametrize("bad", [{"ZZZ": {"f": 0, "p": [0, 1.0], "n": []}}, {"AAA": {"f": 0, "p": [0, 1.0]}}, {"AAA": {"f": 0, "p": [0, 1.0], "n": [0, 2.0]}}, []])
def test_b5_a_damaged_waiting_list_is_named(bad):
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(90, D2, 100, 99)})])
    assert op.check_closes({**doc, "ask_again": bad})


# ---------------------------------------------------------------- B7: the oldest series decides
def _review(**kw):
    f = {"data_to": {"fund_nav": "2026-12-26", "index_tri": "2026-12-26"}, "fall_capture": {"to": "2026-12-26"},
         "rolling_3y": {"last_end": "2026-12-26", "index": {"last_end": "2026-12-26"}}}
    f.update(kw)
    navs = [{"scheme_code": "1", "tracks": "X"}, {"scheme_code": "2", "tracks": "X"}]
    good = {"computed_on": "2026-12-26", "fund_check": {"fall_capture": {"to": "2026-12-26"}}}
    return mf_tracking.review_block(navs, {"funds": {"1": {"computed_on": f.pop("computed_on", "2026-12-26"), "fund_check": f}, "2": good}},
                                    today=dt.date(2026, 12, 29))


@pytest.mark.parametrize("kw", [{"data_to": {"fund_nav": "2026-10-01", "index_tri": "2026-12-26"}}, {"data_to": {"fund_nav": "2026-12-26", "index_tri": "2026-10-01"}},
                                {"rolling_3y": {"last_end": "2026-10-01"}}, {"rolling_3y": {"last_end": "2026-12-26", "index": {"last_end": "2026-10-01"}}},
                                {"fall_capture": {"to": "2026-10-01"}}, {"computed_on": "2026-12-01"}])
def test_b7_one_fresh_index_hides_no_old_series(kw):
    b = _review(**kw)
    assert b["stale"] is True and b["reason"] == "old numbers for scheme 1"


def test_b7_fresh_and_missing_values_are_not_stale():
    assert _review()["stale"] is False and _review()["reason"] is None
    assert _review(data_to={"fund_nav": "2026-12-24", "index_tri": None}, rolling_3y={"status": "NEW_FUND_LT_3Y", "last_end": None})["stale"] is False


def test_b7_the_weekly_check_records_how_far_the_two_series_reach():
    rows = [{"date": "2026-09-30", "nav": 10.0}, {"date": "2026-10-01", "nav": 10.1}]
    bench = {"IDX": {"2026-10-05": 5.0}, mf_tracking.NIFTY_TRI: {"2026-10-01": 1.0, "2026-12-26": 1.1}}
    fc = mf_tracking.fund_check_of(rows, "idx", bench)
    assert fc["data_to"] == {"fund_nav": "2026-10-01", "index_tri": "2026-10-05"} and fc["fall_capture"]["to"] == "2026-12-26"
    assert mf_tracking.fund_check_of(rows, "other", bench)["data_to"]["index_tri"] is None


# ---------------------------------------------------------------- B8 (no fault): the key of NSE's reply
def test_b8_the_recorded_bulk_quote_says_prev_close():
    text = (ENGINE / "tests" / "fixtures" / "recorded_2026_12_07" / "mcp_bulk_quote.txt").read_text(encoding="utf-8")
    c = nse_mcp.NseMcpClient(post=lambda url, payload, headers: (200, {}, text))
    c._initialised = True
    got, _ = c.bulk_quote(["RELIANCE", "TCS", "NOSUCHSYMBOL"])
    assert got["TCS"]["prev_close"] == 2500.0 and "prevClose" not in got["TCS"]


# ---------------------------------------------------------------- B9: a damaged file is never replaced
class Quotes(Client):
    def bulk_quote(self, syms):
        return {s: q(100, D4) for s in syms}, {}


@pytest.mark.parametrize("damage", [lambda t: t.replace('"p":[0,100.0]', '"p":[0,-5]', 1), lambda t: t[: len(t) // 2], lambda t: "", lambda t: "[]",
                                    lambda t: t.replace("nse-closes-1", "nse-closes-0")])
def test_b9_a_damaged_file_stays_and_the_job_is_red(tmp_path, capsys, damage):
    syms = write_symbols(tmp_path, 2100)
    args = ["run", "--only", "closes", "--symbols", str(syms), "--out-dir", str(tmp_path / "o")]
    assert op.main(args, client=Quotes(), now=at(D4)) == 0
    path = tmp_path / "o" / op.CLOSES
    bad = damage(path.read_text(encoding="utf-8"))
    path.write_text(bad, encoding="utf-8")
    assert op.main(args, client=Quotes(), now=at(D4)) == 3 and path.read_text(encoding="utf-8") == bad
    out = capsys.readouterr().out
    assert "is damaged" in out and "git checkout" in out
    start = out[out.index('{"schema"'):out.rindex("}") + 1]                                    # the repair the message names works
    path.write_text(start, encoding="utf-8")
    assert op.main(args, client=Quotes(), now=at(D4)) == 0 and json.loads(path.read_text(encoding="utf-8"))["since"] == D4


# ---------------------------------------------------------------- B10: metal or shares
@pytest.mark.parametrize("cat,name,want", [
    ("Open Ended Schemes(Other Scheme - FoF Overseas)", "DSP World Gold Mining Overseas Equity Omni FoF", None),
    ("Open Ended Schemes(Fund of Funds Scheme (Domestic) - Fund of Funds Scheme (Domestic))", "Axis Gold Fund", "commodity"),
    ("Open Ended Schemes(Other Scheme - FoF Domestic)", "HDFC Silver ETF Fund of Fund", "commodity"),
    ("Open Ended Schemes(Other Scheme - Gold ETF)", "Synthetic Exchange Traded Fund", "commodity"),
    ("Open Ended Schemes(Fund of Funds Scheme (Domestic) - Fund of Funds Scheme (Domestic))", "Synthetic Nifty Metal ETF FOF", None),
    ("Open Ended Schemes(Equity Scheme - Sectoral/ Thematic)", "Synthetic Gold and Commodities Fund", "equity")])
def test_b10_only_metal_is_a_commodity(cat, name, want):
    assert op.fund_kind(cat, name) == want


# ---------------------------------------------------------------- B11: small bonuses, busy days
def test_b11_a_one_for_twenty_bonus_is_found():
    c = Client({"AAA": bonus(20 / 21)})
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(95, D2, 100, 95.24)})], c)
    assert doc["stocks"]["AAA"]["e"] == [[D2, 0.952381]] and closes(doc, "AAA")[0][1] == pytest.approx(95.238, abs=1e-3)
    assert len(c.asked) == 1
    c = Client()
    run([(D1, {"AAA": q(100, D1)}), (D2, {"AAA": q(98.5, D2, 100, 98.5)})], c)
    assert c.asked == []                                                                       # an ordinary weak opening


def test_b11_a_day_on_which_the_whole_market_falls_is_no_split():
    syms = [f"S{i:03d}" for i in range(600)]
    doc, _ = run([(D1, {s: q(100, D1) for s in syms})])
    night = {s: q(91, D2, 100, 92) for s in syms} | {"S007": q(86.7, D2, 100, 87.6)}
    c = Client({"S007": bonus(20 / 21)})
    doc, log = step(doc, D2, night, c)
    assert [x[0] for x in c.asked] == ["S007"] and not log["unexplained"] and closes(doc, "S001") == [(D1, 100.0), (D2, 91.0)]


def test_b11_more_questions_than_the_budget_wait_for_the_next_run(monkeypatch):
    monkeypatch.setattr(op, "MAX_CA_CALLS", 3)
    syms = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    doc, _ = run([(D1, {s: q(100, D1) for s in syms})])
    night = {s: q(90, D2, 100, 90) for s in syms}
    doc, log = step(doc, D2, night)
    assert log["ca_asked"] == 3 and sorted(doc["ask_again"]) == ["DDD", "EEE"]
    doc, _ = step(doc, D2, night)
    assert "ask_again" not in doc and closes(doc, "EEE") == [(D1, 100.0), (D2, 90.0)]
    with pytest.raises(op.OwnPricesError, match="not believed"):
        op.update_closes(doc, {s: q(20, D3, 90) for s in syms}, Client(), now=at(D3), holidays=HOL)


def test_b11_a_bonus_on_a_day_without_a_run_is_found():
    c = Client({"AAA": bonus(10 / 11)})
    doc, _ = run([(D1, {"AAA": q(100, D1)}), (D3, {"AAA": q(90, D3, 90.5, 90.5)})], c)         # ex-date D2: today's open says nothing
    assert doc["stocks"]["AAA"]["e"] == [[D2, 0.909091]] and closes(doc, "AAA")[0][1] == pytest.approx(90.909, abs=1e-3)


# ---------------------------------------------------------------- B12, B13: algo backtest
def test_b12_the_placebo_key_follows_every_config_file(tmp_path, monkeypatch):
    a = ab.run_input_hashes(tmp_path, money.COSTS)
    assert all(a[k] for k in a if k != "past_members_manifest")
    f = tmp_path / "x"
    f.write_text("{}", encoding="utf-8")
    for mod, name, key in ((ab, "MODEL", "model_config"), (ab, "BCFG", "backtest_config"), (bt, "SERIES_REVIEW", "series_review"), (ab, "UNIVERSE_CSV", "universe_csv"),
                           (ab, "TOTAL_MARKET_CSV", "total_market_csv"), (ab.index_history, "NIFTY500_TODAY", "nifty500_list")):
        with monkeypatch.context() as m:
            m.setattr(mod, name, f)
            b = ab.run_input_hashes(tmp_path, money.COSTS)
        assert b[key] != a[key] and ab.placebo_cache_key("c", "e", "m", 1, money.COSTS, None, a) != ab.placebo_cache_key("c", "e", "m", 1, money.COSTS, None, b)
    assert ab.run_input_hashes(tmp_path, money.COSTS) == a


def test_b13_a_waiting_half_sale_gives_way_to_the_exit_before_a_demerger(tmp_path):
    import test_algo as ta
    root = tmp_path / "s"
    info = fx.write_store(root, n_syms=12, n_sessions=420)
    days = info["sessions"][-9:]
    data = ab.AlgoData.from_store(root, fixed_universe=info["symbols"], model=ta.MODEL if hasattr(ta, "MODEL") else {}, bcfg={})
    sym = "SYN000"
    x = data.series[sym]
    gap = days[4]
    del x.pos[gap]                                                                             # the half sale of days[3] finds no bar
    data.in_demerger_window = lambda s, d: {"ex_date": "x"} if s == sym and d >= days[5] else None
    eng = ab.SignalEngine(data, ta.CFG)
    eng.exit_on = lambda sid, s, day, p, strat=None: ("SCALE_OUT", "half") if day == days[3] and not p.get("scaled") else None
    st = {**ta.STRATS["donchian_55"], "scale_out": {"at_r": 1.0, "fraction": 0.5}}
    r = ab.simulate(eng, st, days, {days[0]: [{"symbol": sym, "stop": 0.5 * x.c[x.pos[days[0]]], "target": None}]}, variant="next_open", capital=1e6,
                    sizing=ta.CFG["sizing"], costs=money.COSTS, max_wait=5, regime=None, pay_tax=False)
    assert [(t["exit_date"], t["exit_reason"], t["scaled_out"]) for t in r["trades"]] == [(days[5], "DEMERGER_WINDOW", False)]


# ---------------------------------------------------------------- B3: a payout is no loss (G158)
STOPS = {**money.HOLD, "stop_entry": 0.18, "stop_high": 0.20}


def _payout_store(tmp_path, name, sym, info, ex, share, purpose, fall_from=None):
    """The store of money._first_buy, every price of `sym` from `ex` on lower by `share` (and by 25% more from fall_from on)."""
    root = tmp_path / name
    fx.write_store(root, n_syms=12)
    raw = store.read_bars(store.raw_path(root, sym))
    t1 = [b["close"] for b in raw if b["date"] < ex][-1]
    for b in raw:
        k = (1 - share if b["date"] >= ex else 1.0) * (0.75 if fall_from and b["date"] >= fall_from else 1.0)
        for c in ("open", "high", "low", "close"):
            b[c] = round(b[c] * k, 4)
    store.write_gz(store.raw_path(root, sym), store.to_csv_bytes(raw, store.RAW_COLUMNS))
    store.write_gz(store.adj_path(root, sym), store.to_csv_bytes(store.adjust(raw, []), store.ADJ_COLUMNS))
    money._with_dividends(root, {s: [] for s in info["symbols"]}, info["sessions"][-1])
    if purpose:
        money._with_dividends(root, {sym: [{"exDate": ex, "actionType": "DIVIDEND", "purpose": purpose.format(round(t1 * share, 2))}]}, info["sessions"][-1])
    return root


def _stops(tmp_path, root, start, info, end, **kw):
    eng = money._engine(tmp_path, root, info)
    eng.set_window(start, end)
    res = eng.simulate(money._settings(**{**STOPS, **kw}), pay_tax=False)
    return [(t["signal_date"], t["exit_reason"]) for t in res["trades"] if t["side"] == "sell"], res


def test_b3_a_special_dividend_is_no_stop_and_a_real_fall_still_is(tmp_path):
    b, start, info = money._first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    k = cal.index(b["trade_date"])
    ex, end = cal[k + 8], cal[k + 14]
    go = lambda name, **kw: _stops(tmp_path, _payout_store(tmp_path, name, sym, info, ex, 0.3, **kw), start, info, end)  # noqa: E731
    read, res = go("read", purpose="SYNTHETIC Special Dividend - Rs {} Per Share")
    assert read == [] and len(res["dividend_credits"]) == 1
    assert res["dividend_credits"][0]["amount_inr"] == pytest.approx(b["quantity"] * res["dividend_credits"][0]["inr_per_share"], rel=1e-3)   # once
    assert go("none", purpose=None)[0][0][0] == ex                                             # the same fall without a payout sells
    fall = cal[k + 11]
    assert go("fall", purpose="SYNTHETIC Special Dividend - Rs {} Per Share", fall_from=fall)[0][0][0] == fall     # 25% more: a loss


def test_b3_a_payout_without_an_amount_pauses_the_stops_for_20_bars(tmp_path):
    b, start, info = money._first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    k = cal.index(b["trade_date"])
    ex = cal[k + 8]
    root = _payout_store(tmp_path, "unread", sym, info, ex, 0.3, "SYNTHETIC Distribution Per Unit")
    assert money.MODEL["cash_event_unread_watch_sessions"] == 20
    sells, _ = _stops(tmp_path, root, start, info, cal[k + 40])
    assert sells[0][0] == cal[k + 8 + 20]                                                      # as rules.decide: then the stop compares again


def test_b3_every_level_moves_and_the_books_do_not(tmp_path):
    """high, a fixed chart stop and the trail move by the factor; value, tax basis and quantity stay."""
    b, start, info = money._first_buy(tmp_path)
    cal, sym = info["sessions"], b["symbol"]
    k = cal.index(b["trade_date"])
    ex = cal[k + 8]
    root = _payout_store(tmp_path, "lv", sym, info, ex, 0.3, "SYNTHETIC Special Dividend - Rs {} Per Share")
    seen = {}
    real = bt.decide

    def spy(**kw):
        if sym in kw["view"]:
            seen[kw["day"]] = dict(kw["view"][sym])
        return real(**kw)
    bt.decide = spy
    try:
        for mode in ("fixed", "swing_atr"):
            seen.clear()
            _stops(tmp_path, root, start, info, cal[k + 9], stop_mode=mode)
            a, z = seen[cal[k + 7]], seen[ex]
            assert z["entry_open"] == pytest.approx(a["entry_open"] * 0.7, rel=1e-4) and z["high"] <= a["high"] * 0.7 * 1.2
            if mode == "swing_atr":
                assert z["stop_px"] == pytest.approx(a["stop_px"] * 0.7, rel=1e-4)
            assert z["basis"] == a["basis"] and z["qty"] == a["qty"] and z["value"] == pytest.approx(a["value"] * z["close"] / a["close"])
    finally:
        bt.decide = real


def test_b3_the_report_names_the_rule():
    assert {r["rule"]: r["status"] for r in bt.model_coverage()["rows"]}["stop_loss_dividend_rights"] == "TESTED"
