"""Audit 1, step 12 (31 Dec 2026): the backtest and its evidence page. P4-1 figures made with older rules say so, P4-2 a stock that
stops trading is closed, P4-4 walk-forward counts every tax bill once, P4-5 the model with every share sold on the last day, P4-6 the
dividend band on every report, P4-7 random lists and the audit line belong to one report, P4-8 one share at the price of that day,
P4-9 part-years in the cost line. Report and proof: plan/Audit_report.md 18.16. All data is SYNTHETIC but the committed files."""
import copy
import json
import math
import subprocess
from pathlib import Path

import pytest

import backtest as bt
import costs_tax
from decision import todays_list as tl
from research import backtest_evidence as be
from tests.test_backtest import _decide, _held, _rows, make_engine, settings
from tests.test_b2_rerun_stats import _report
from tests.test_w3a_data_fixes import HOLD, _engine, _first_buy

ROOT = Path(__file__).resolve().parents[2]
VERDICT = ROOT / "engine" / "config" / "backtest_verdict.json"
PAGE = ROOT / "website" / "data" / "performance_evidence.json"


def _json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


# ================================================================ P4-1: figures made with older rules say so
def test_published_figures_say_when_the_rules_changed_after_them():
    """Fails when a program file of the test or the model's test settings change after the report was published and the sentence is
    missing. Then run: python engine/research/backtest_evidence.py --note-only   (it changes no figure)."""
    m, d = _json(VERDICT)["rank_model"], _json(PAGE)
    if m.get("rules_sha256") != be.rule_code_sha():
        assert m.get("rules_note"), "run: python engine/research/backtest_evidence.py --note-only"
    assert m.get("rules_note") == d.get("rules_note")
    if m.get("rules_note"):
        line = tl.honesty_block(tl.load_verdict())["rank_model"]["line"]
        assert m["rules_note"] in line and line.index(m["rules_note"]) < line.index("Independent audit")


def test_the_line_has_no_such_sentence_without_the_note():
    v = _json(VERDICT)
    v["rank_model"].pop("rules_note", None)
    assert "Made with the rules" not in tl.honesty_block(v)["rank_model"]["line"]


def _repo(tmp_path, monkeypatch):
    """A small git repository with the five rule files -> (root, commit of the first state)."""
    root = tmp_path / "repo"
    for f in be.RULE_FILES:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("{}\n")
    env = {"GIT_AUTHOR_DATE": "2026-12-21T19:56:26-08:00", "GIT_COMMITTER_DATE": "2026-12-21T19:56:26-08:00"}

    def git(*a):
        return subprocess.run(["git", "-C", str(root), "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a],
                              check=True, capture_output=True, text=True, env={**__import__("os").environ, **env}).stdout.strip()
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "first")
    monkeypatch.setattr(be, "ENGINE", root / "engine")
    return root, git("rev-parse", "HEAD")


def test_rules_note_reads_the_commit_of_the_report(tmp_path, monkeypatch):
    root, sha = _repo(tmp_path, monkeypatch)
    assert be.rules_note(sha) is None and be.rules_note(sha[:8]) is None                 # nothing changed
    (root / "README.md").write_text("x")
    assert be.rules_note(sha) is None                                                    # not a rule file
    (root / "engine/config/costs_tax.json").write_text('{"a": 1}\n')
    note = be.rules_note(sha[:8], "new figures come with Batch 8")
    assert note.startswith("Made with the rules and charges of 22 Dec 2026.")            # the day in IST
    assert note.endswith("new figures come with Batch 8.")
    for unknown in ("0" * 40, "unknown", None, "--help"):                                # never taken for 'unchanged'
        assert be.rules_note(unknown).startswith("Not checked whether")


def test_note_only_changes_no_figure_and_takes_the_sentence_out_again(tmp_path, monkeypatch):
    v, d = tmp_path / "v.json", tmp_path / "d.json"
    v.write_bytes(VERDICT.read_bytes()), d.write_bytes(PAGE.read_bytes())
    args = ["--note-only", "--verdict-out", str(v), "--site-json", str(d)]
    monkeypatch.setattr(be, "rules_note", lambda *a: "SYNTHETIC note.")
    assert be.main(args) == 0
    assert _json(v)["rank_model"]["rules_note"] == _json(d)["rules_note"] == "SYNTHETIC note."
    monkeypatch.setattr(be, "rules_note", lambda *a: None)
    assert be.main(args) == 0
    for new, old in ((_json(v), _json(VERDICT)), (_json(d), _json(PAGE))):
        old.pop("rules_note", None), old.get("rank_model", {}).pop("rules_note", None)
        assert new == old
    x = _json(d)
    x["report"] = "another.json"
    d.write_text(json.dumps(x))
    assert be.main(args) == 2


def test_a_new_report_carries_the_sentence_only_when_the_rules_moved_on(tmp_path, monkeypatch):
    rep = tmp_path / "r.json"
    rep.write_text(json.dumps({**_report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3)), "engine_commit": "a" * 40}))
    args = ["--report", str(rep), "--placebos", "0", "--out", str(tmp_path), "--verdict-out", str(tmp_path / "v.json"),
            "--site-json", str(tmp_path / "d.json")]
    seen = []
    for note in ("SYNTHETIC note.", None):
        monkeypatch.setattr(be, "rules_note", lambda c, n, note=note: seen.append(c) or note)
        assert be.main(args) == 0
        v, d = _json(tmp_path / "v.json")["rank_model"], _json(tmp_path / "d.json")
        assert v.get("rules_note") == d.get("rules_note") == note and seen[-1] == "a" * 40
        assert v["engine_commit"] == "a" * 40 and v["rules_sha256"] == be.rule_code_sha()
    with pytest.raises(SystemExit):
        be.main(["--placebos", "0"])


# ================================================================ P4-2: a held stock that stops trading
def _stopped(tmp_path, n_missing, name):
    b, start, info = _first_buy(tmp_path)
    cal = info["sessions"]
    k = cal.index(b["trade_date"])
    hole = cal[k + 3:] if n_missing is None else cal[k + 3: k + 3 + n_missing]
    eng, _ = _engine(tmp_path, name=name, n_syms=12, drop={b["symbol"]: set(hole)})
    eng.set_window(start, cal[-1])
    return b, cal, k, eng, eng.simulate(settings(**HOLD), pay_tax=False)


def test_a_stock_that_stops_trading_is_closed_after_20_sessions_at_its_last_price(tmp_path):
    b, cal, k, eng, res = _stopped(tmp_path, None, "gone")
    s, day = b["symbol"], cal[k + 22]                                                    # the 20th session without a price
    (x,) = res["stopped_trading"]
    assert (x["symbol"], x["last_price_of"], x["closed_on"], x["sessions_without_price"], x["traded_again_on"]) == (
        s, cal[k + 2], day, bt.STOPPED_TRADING_SESSIONS, None)
    (t,) = [t for t in res["trades"] if t["symbol"] == s and t["side"] == "sell"]
    assert t["exit_reason"] == "stopped_trading" and t["trade_date"] == day
    last = eng.d.adj_close[s][-1]
    assert t["price"] == pytest.approx(last / eng.d.factor_on(s, cal[k + 2]), abs=1e-3)
    want = b["value_inr"] * last / eng.d.adj_open[s][eng.d.adj_dates[s].index(b["trade_date"])]
    assert t["value_inr"] == pytest.approx(want, abs=0.02)
    cost = costs_tax.trade_cost("sell", want, day, liquidity_bucket=t["liquidity_bucket"], constants=eng.costs)["total_inr"]
    curve = dict(res["curve"])
    assert t["cost_inr"] == pytest.approx(cost, abs=0.01) and curve[cal[k + 21]] - curve[day] == pytest.approx(cost, abs=0.02)
    assert [g["sessions"] for g in res["held_across_gaps"] if g["symbol"] == s] == [20]
    later = [t for t in res["trades"] if t["side"] == "buy" and t["trade_date"] > day]
    assert later and later[0]["symbol"] != s                                             # its place is free again


def test_19_sessions_without_a_price_close_nothing_and_a_later_return_is_named(tmp_path):
    b, cal, k, _, res = _stopped(tmp_path, 19, "back19")
    assert res["stopped_trading"] == [] and not [t for t in res["trades"] if t["exit_reason"] == "stopped_trading"]
    b, cal, k, _, res = _stopped(tmp_path, 25, "back25")
    assert [(x["closed_on"], x["traded_again_on"]) for x in res["stopped_trading"]] == [(cal[k + 22], cal[k + 28])]


def test_the_report_names_and_counts_them(tmp_path):
    b, start, info = _first_buy(tmp_path)
    cal = info["sessions"]
    eng, _ = _engine(tmp_path, name="rep", n_syms=12, drop={s: set(cal[330:]) for s in info["symbols"][:6]})
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    rows = rep["data_review"]["source_gap_handling"]["default_50q_50m_post_tax"]["stopped_trading"]
    flag = [f for f in rep["flags"] if f.startswith("POSITIONS_CLOSED_STOPPED_TRADING")]
    assert rows and flag == [f"POSITIONS_CLOSED_STOPPED_TRADING:{len(rows)}"]


# ================================================================ P4-4: walk-forward pays every tax bill once
def test_chained_walk_forward_equals_the_models_own_curve(tmp_path):
    eng, info = make_engine(tmp_path, name="wf", n_syms=20, n_sessions=900, seed=5)
    eng.start_value = 20_000_000.0                                                       # gains well above the free Rs 1.25 lakh
    cal = info["sessions"]
    start = cal[253]
    wf = bt.walk_forward(eng, {"model": settings()}, start, cal[-1])
    eng.set_window(start, cal[-1])
    res = eng.simulate(settings())
    own = dict(map(tuple, res["curve"]))
    assert len(wf["folds"]) >= 2
    eng.set_window(start, wf["folds"][0]["test"][1])                                     # tax is open on the last day of a test year
    assert list(eng.simulate(settings())["tax_by_fy"].values())[-1]["tax_inr"] > 100_000
    assert wf["model_chained_test_return"] == pytest.approx(own[cal[-1]] / own[wf["folds"][0]["train"][1]] - 1, abs=2e-6)
    # the training score of a fold still ends with the fold: the tax due by then is counted in the choice
    f = wf["folds"][0]
    eng.set_window(start, f["train"][1])
    assert f["train_post_tax_cagr"]["model"] == pytest.approx(bt._cagr_of(eng.simulate(settings())["curve"]), abs=1e-6)


# ================================================================ P4-5: every share sold on the last day
def test_if_sold_takes_sale_costs_and_the_tax_on_open_gains_off(tmp_path):
    eng, info = make_engine(tmp_path, name="sold", n_syms=20, n_sessions=700, seed=3)
    eng.start_value = 20_000_000.0
    end = info["sessions"][-1]
    eng.set_window(info["sessions"][253], end)
    res = eng.simulate(settings())
    a = res["after_all_tax"]
    x = a["if_sold"]
    pos, rows, gains, cost = {}, [], 0.0, 0.0
    for t in res["trades"]:                                                              # by hand, from the trade list
        if t["side"] == "buy":
            pos[t["symbol"]] = [t, 1.0]
            continue
        if costs_tax.financial_year(t["trade_date"]) == costs_tax.financial_year(end):
            rows.append({"buy_date": t["buy_date"], "sell_date": t["trade_date"], "gain_inr": t["realised_gain_inr"]})
        if t["exit_reason"] == "trim":
            o = pos[t["symbol"]]
            o[1] *= 1 - t["value_inr"] / (o[0]["value_inr"] * o[1] * _open(eng, t) / _open(eng, o[0]))
        else:
            del pos[t["symbol"]]
    for s, (b, frac) in pos.items():
        v = b["value_inr"] * frac * eng.d.closes_upto(s, end)[-1] / _open(eng, b)
        cb = costs_tax.trade_cost("buy", b["value_inr"], b["trade_date"], liquidity_bucket=b["liquidity_bucket"], constants=eng.costs)
        rank = (eng.rows([d for d in eng.check_days(settings()) if d < end][-1], settings())["liq"].get(s) or {}).get("rank")
        cs = costs_tax.trade_cost("sell", v, end, liquidity_bucket=bt._bucket(rank), constants=eng.costs)
        g = v - cs["tax_deductible_inr"] - (b["value_inr"] + cb["tax_deductible_inr"]) * frac
        gains, cost = gains + g, cost + cs["total_inr"]
        rows.append({"buy_date": b["trade_date"], "sell_date": end, "gain_inr": g})
    fys = list(res["tax_by_fy"])
    prev = res["tax_by_fy"][fys[-2]]
    tax = costs_tax.fy_tax(rows, carried_stcl=prev["carry_forward_stcl"], carried_ltcl=prev["carry_forward_ltcl"], constants=eng.costs)["tax_inr"]
    assert x["shares"] == len(pos) > 0 and x["open_gains_tax_inr"] > 0
    assert x["open_gains_inr"] == pytest.approx(gains, abs=1.0) and x["sale_costs_inr"] == pytest.approx(cost, abs=0.5)
    assert x["open_gains_tax_inr"] == pytest.approx(tax - res["tax_by_fy"][fys[-1]]["tax_inr"], abs=1.0)
    assert x["end_value_inr"] < a["end_value_inr"] == round(a["end_value_inr"], 2) and x["cagr"] < a["cagr"]


def _open(eng, t):
    return eng.d.adj_open[t["symbol"]][eng.d.adj_dates[t["symbol"]].index(t["trade_date"])]


def test_after_all_tax_with_a_closing_sale_known_answer():
    """Rs 1,21,000 at the end, Rs 312 slab tax due that day, Rs 1,000 sale costs and Rs 5,000 tax: 121000 - 312 - 1000 - 5000."""
    costs = costs_tax.load_constants()
    curve = [["2024-04-01", 100_000.0], ["2025-02-28", 121_000.0]]
    c = {"shares": 1, "open_gains_inr": 25_000.0, "sale_costs_inr": 1_000.0, "open_gains_tax_inr": 5_000.0}
    r = bt.after_all_tax(curve, [("2024-06-03", 1_000.0)], costs, closing=c)
    assert r["if_sold"]["end_value_inr"] == 114_688.0 and r["end_value_inr"] == 120_688.0
    assert "if_sold" not in bt.after_all_tax(curve, [], costs)


def test_switch_on_test_1_and_the_page_read_the_sold_figure():
    rep = _report(lambda i: 0.0092 + 0.001 * (i % 3), lambda i: 0.008 + 0.001 * (i % 3))
    a = rep["variants"][be.MODEL_KEY]["after_all_tax"]
    n50 = rep["benchmarks"][be.N50]["cagr"]
    a["cagr"] = n50 + 0.004
    assert be.build(rep, None)["switch_on_test1"]["parts"]["beats_nifty50_tri"]["met"] is True
    a["if_sold"] = {"shares": 20, "open_gains_inr": 1.0, "sale_costs_inr": 1.0, "open_gains_tax_inr": 1.0, "end_value_inr": 1.0,
                    "cagr": n50 - 0.001, "basis": "SYNTHETIC"}
    doc = be.build(rep, None)
    assert doc["switch_on_test1"]["parts"]["beats_nifty50_tri"]["met"] is False
    assert "sold on the last day" in doc["switch_on_test1"]["model_basis"]
    site = be.site_json(doc, "loc")
    row = next(r for r in site["rows"] if "every share sold" in r["name"])
    assert row["cagr"] == round(n50 - 0.001, 4) and row["costs"] == "net"
    assert set(site["after_all_tax"]["if_sold"]) == {"cagr", "basis"}                    # no rupees on the page
    v = be.verdict_file(rep, doc, "r.json", "loc", reviewed_on="2026-12-31")["rank_model"]
    assert v["model_return_pct_per_year_after_all_tax_if_sold"] == round(100 * (n50 - 0.001), 2)


# ================================================================ P4-6: the dividend band on every report
def _band(eng, factor=1.0):
    d = copy.copy(eng.d)
    s = eng.d.symbols[0]
    days = eng.d.adj_dates[s]
    ex = next(x for x in days if x >= "2024-06-03")
    px = eng.d.adj_close[s][days.index(ex) - 1]
    d.dividends = {s: {"status": "OK", "through": days[-1], "events": [(ex, 0.012 * px * factor, "SYNTHETIC")], "unparsed": []}}
    pts = {x: 100.0 * 1.0004 ** i for i, x in enumerate(days)}
    bench = {"PRICE": {"NIFTY 50": {"points": pts}}, "TRI": {"NIFTY 50": {"points": {x: v * 1.00005 ** i for i, (x, v) in enumerate(pts.items())}}}}
    trades = [{"side": "buy", "symbol": s, "trade_date": days[days.index(ex) - 30]},
              {"side": "sell", "symbol": s, "trade_date": days[days.index(ex) + 5], "exit_reason": "rank_buffer"}]
    return s, bt.dividend_band_block(d, bench, trades, days[-1])


def test_a_dividend_read_100_times_too_big_is_named(tmp_path):
    eng, _ = make_engine(tmp_path, name="div")
    s, (blk, flags) = _band(eng)
    assert blk["status"] == "ok" and (blk["stock_years"], blk["review"], flags) == (1, [], [])
    s, (blk, flags) = _band(eng, 100.0)
    assert flags == ["DIVIDEND_YEARS_ABOVE_BAND:1", f"DIVIDEND_AMOUNT_SUSPECT:{s}:2024"]
    assert blk["review"][0]["symbol"] == s and blk["review"][0]["ratio"] > 50


def test_every_report_carries_the_band(tmp_path):
    eng, _ = make_engine(tmp_path, name="rep")
    rep, _ = bt.run(eng.d.root, tmp_path / "out", grid="default", engine=eng, log=lambda *a: None)
    assert rep["data_review"]["dividends"]["band"]["status"] == "MISSING"                # no index files in this store
    assert "DIVIDEND_BAND_NOT_CHECKED" in rep["flags"]


def test_held_stock_years():
    t = [{"side": "buy", "symbol": "A", "trade_date": "2023-11-01"}, {"side": "sell", "symbol": "A", "trade_date": "2023-12-01", "exit_reason": "trim"},
         {"side": "sell", "symbol": "A", "trade_date": "2025-01-10", "exit_reason": "rank_buffer"}, {"side": "buy", "symbol": "B", "trade_date": "2026-02-01"}]
    assert bt.held_stock_years(t, "2026-12-11") == [("A", 2023), ("A", 2024), ("A", 2025), ("B", 2026)]


# ================================================================ P4-7: random lists and the audit line belong to one report
def test_random_lists_of_another_report_are_refused(tmp_path, capsys):
    rep = {**_report(lambda i: 0.012, lambda i: 0.008 + 0.001 * (i % 3)), "engine_commit": "a" * 40, "inputs": {"store_manifest_sha256": "m"}}
    rp, pf = tmp_path / "r.json", tmp_path / "p.json"
    rp.write_text(json.dumps(rep))
    args = ["--report", str(rp), "--placebo-file", str(pf), "--out", str(tmp_path / "o"), "--verdict-out", str(tmp_path / "v.json")]
    lists = {"n": 3, "values": [0.01, 0.02, 0.9], "cagr_values": [0.1, 0.1, 0.1]}
    for wrong in ({}, {"belongs_to": {**be.placebo_stamp(rep), "report_sha256": "y"}}, {"belongs_to": {**be.placebo_stamp(rep), "engine_commit": "b" * 40}}):
        pf.write_text(json.dumps({**lists, **wrong}))
        assert be.main(args) == 2 and "does not say that it belongs to" in capsys.readouterr().out
        assert not (tmp_path / "v.json").exists()
    pf.write_text(json.dumps({**lists, "belongs_to": be.placebo_stamp(rep)}))
    assert be.main(args) == 0
    assert _json(tmp_path / "o" / "placebo_SYN.json")["belongs_to"] == be.placebo_stamp(rep)


def test_random_lists_on_another_price_store_are_refused(tmp_path, capsys):
    rep = {**_report(lambda i: 0.012, lambda i: 0.008), "inputs": {"store_manifest_sha256": "m"}}
    (tmp_path / "r.json").write_text(json.dumps(rep))
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "manifest.json").write_text("{}")
    assert be.main(["--report", str(tmp_path / "r.json"), "--store", str(tmp_path / "store"), "--out", str(tmp_path / "o")]) == 2
    assert "is not the price store of" in capsys.readouterr().out


@pytest.mark.parametrize("key,value,name", [("placebo_percentile", 30.9, "percentile"), ("deflated_sharpe", 0.1, "deflated Sharpe"),
                                            ("n_trials", 2000, "number of trials"), ("t_stat", 0.176, "t-value")])
def test_the_audit_line_goes_with_every_published_statistic(key, value, name):
    d = _json(PAGE)
    line = be._audit_line("AUDIT_CONFIRMED", d, {**d, key: value}, "2026-12-31")
    assert line.startswith("AUDIT_CONFIRMED. Evidence statistics worked out again on 2026-12-31 (" + name + ")")
    assert be._audit_line("AUDIT_CONFIRMED", d, copy.deepcopy(d), "2026-12-31") == "AUDIT_CONFIRMED"


# ================================================================ P4-8: one share at the price paid that day
def test_a_later_split_does_not_change_whether_a_trim_is_placed():
    """A share at Rs 9,000, the trim worth Rs 3,000: no order, also when a 1:10 split came years later (adjusted close Rs 900)."""
    st = settings()
    for adj in (9_000.0, 900.0):
        v = {"W": _held(entry_open=adj * 0.6, close=adj, value=103_000.0, raw_close=9_000.0)}
        assert [o for o in _decide(v, _rows({"W": 1}), st) if o["kind"] == "trim"] == []
    v = {"W": _held(entry_open=540.0, close=900.0, value=103_000.0, raw_close=900.0)}
    assert len([o for o in _decide(v, _rows({"W": 1}), st) if o["kind"] == "trim"]) == 1


def test_the_day_loop_hands_the_price_of_the_day_over(tmp_path, monkeypatch):
    eng, info = make_engine(tmp_path, name="raw")
    s0 = info["symbols"]
    for s in s0:                                                                         # as if a 1:10 split came after the window
        eng.d.adj_factor[s] = {d: 0.1 for d in eng.d.adj_dates[s]}
    seen, real = [], bt.decide
    monkeypatch.setattr(bt, "decide", lambda **k: seen.extend(k["view"].values()) or real(**k))
    eng.set_window(info["sessions"][253], info["sessions"][300])
    eng.simulate(settings())
    assert seen and all(math.isclose(p["raw_close"], p["close"] / 0.1) for p in seen)


# ================================================================ P4-9: part-years in the cost line
def test_cost_line_marks_part_years_on_the_page_and_in_the_file():
    curve = [["2022-12-16", 1e6], ["2023-12-29", 1e6], ["2024-12-11", 1e6]]
    rows = be.cost_drag([{"trade_date": "2023-05-05", "cost_inr": 10.0}], curve)["rows"]
    assert [(r["year"], r["partial"]) for r in rows] == [(2022, True), (2023, False), (2024, True)]
    d = _json(PAGE)
    assert {r["year"]: r["partial"] for r in d["cost_drag"]["rows"]} == {r["year"]: r["partial"] for r in d["per_year_returns"]["rows"]}
    js = (ROOT / "website/assets/app.js").read_text(encoding="utf-8")
    assert "(x.partial ? ' (part of the year)' : '')" in js and "d.rules_note" in js
