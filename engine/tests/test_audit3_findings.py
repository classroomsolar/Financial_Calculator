"""AI Studio audit #3 of 27 Dec 2026 (parts A to D, checked by Claude): one test per fixed finding. A1 = part A, no 1.
All data is SYNTHETIC. The findings that were no fault: plan/Audit_report.md section 16."""
import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt  # noqa: E402
import benchmarks  # noqa: E402
import costs_tax  # noqa: E402
import quality_lists  # noqa: E402
import test_audit2_findings as t2  # noqa: E402
import test_backtest as tb  # noqa: E402
import test_decision_rules as td  # noqa: E402
import validate_latest_json as v  # noqa: E402
from algo import algo_backtest as ab  # noqa: E402
from decision import case_against, latest21, prices, redfeed, rules, sector_trend  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import todays_list as tl  # noqa: E402
from news import feeds, filings_build, number_checks, stock_layer  # noqa: E402
from ops import secret_scan, weekly_chain  # noqa: E402
from redflags import archive  # noqa: E402
from redflags import rules as rf  # noqa: E402
from research import backtest_evidence as be  # noqa: E402
from research import grade_replay  # noqa: E402
from sources import mf_tracking, nse_mcp  # noqa: E402
from universe import backfill, past_members  # noqa: E402

DEBT, ORDER, NCLT = t2.DEBT, t2.ORDER, t2.NCLT
COSTS = costs_tax.load_constants()
PAN = "abcde" + "1234f"
MATTER = "Final Order in the matter of Synthex Limited"


# ---------------------------------------------------------------- A: red flags
@pytest.mark.parametrize("words", ["Synthex Limited files petition for liquidation of Synthex Limited",
                                   "Synthex Limited moves NCLT seeking liquidation of the company"])
def test_a1_a_company_that_asks_for_its_own_liquidation(words):
    assert t2._filing(NCLT, words) == "SUSPECTED"                     # was: ignored as another firm's insolvency
    assert not t2._paper(NCLT, "Synthex Limited moves NCLT seeking liquidation of vendor ABC Ltd")[0]


@pytest.mark.parametrize("title,raw", [
    (MATTER, "Debarring Mr. John Doe from the securities market."), (MATTER, "Restraining Mr. John Doe from accessing the market."),
    (MATTER, "Directions issued against Mr. X."), ("SEBI order against Mr. John Doe", "Update posted on Synthex Limited website.")])
def test_a2_an_order_on_a_named_person_is_not_one_on_the_company(title, raw):
    assert t2._official(title, raw) == "SUSPECTED"


@pytest.mark.parametrize("raw", [
    "Synthex Limited is debarred from accessing the securities market for 2 years",
    "Restraining Synthex Limited and Mr. John Doe from accessing the market", "Restraining Mr. John Doe and Synthex Limited from the market",
    "Directions issued against Synthex Limited and its directors"])
def test_a2_an_order_on_the_company_stays_confirmed(raw):
    assert t2._official(MATTER, raw) == "CONFIRMED"


@pytest.mark.parametrize("raw", ["Debarred from the securities market for one year", "The noticee is restrained from dealing in securities"])
def test_a2_an_order_that_does_not_say_on_whom(raw):
    assert t2._official(MATTER, raw) == "SUSPECTED"                   # last audit 1, LA01-16: CONFIRMED until then


def test_a2_a_paper_that_names_the_person():
    level = lambda s: rf.level_for(t2._paper(ORDER, s)[0])[0]  # noqa: E731
    assert level("SEBI interim order in the matter of Synthex Limited restraining Mr. John Doe from securities market.") == "SUSPECTED"
    assert level("SEBI bars the company's promoters from the securities market in an interim order.") == "CONFIRMED"      # AS-30 stays


@pytest.mark.parametrize("words,level", [
    ("SEBI bars Mr. John Doe, director at Synthex Limited", "SUSPECTED"), ("SEBI debarred Mr. John Doe, disclosure by Synthex Limited", "SUSPECTED"),
    ("SEBI bars Mr. John Doe and Mrs. Jane Doe, notice filed by Synthex Limited", "SUSPECTED"),
    ("Synthex Limited - SEBI bars Synthex Limited from the securities market", "CONFIRMED"),
    ("Synthex Limited - RBI imposes business restrictions on the Company", "CONFIRMED"),
    ("Synthex Limited - SEBI attached the properties of the Company", "CONFIRMED")])
def test_a3_who_sent_the_filing_is_not_whom_the_order_is_on(words, level):
    assert t2._filing(ORDER, words) == level


def test_a3_a_fraud_by_the_company_is_still_confirmed():
    assert t2._filing("fraud_or_forensic", "Synthex Limited - SEBI finds fraud by the Company") == "CONFIRMED"


@pytest.mark.parametrize("words,hard", [
    ("Credit rating revised from CARE BB+ / CARE D to CARE A-", False), ("revised from CARE BB+, CARE D and CARE C to CARE A-", False),
    ("Credit rating revised from CARE A- / CARE BBB to CARE D", True), ("downgraded from CARE BB+ to CARE D", True)])
def test_a14_a_list_of_old_grades_proves_nothing(words, hard):
    assert rf.is_hard(DEBT, words) is hard


# ---------------------------------------------------------------- A: paper portfolio
DAYS = ["2026-12-18", "2026-12-21", "2026-12-22"]


def _order(sym, side, value=None, seq=1):
    return {"event": "ORDER", "order_id": f"{sym}-{side}", "symbol": sym, "side": side, "signal_date": "2026-12-18",
            "execute_date": "2026-12-21", "value_inr": value, "fraction": 1.0, "rank": 1, "sector": "S", "seq": seq}


def _zero_cost(monkeypatch):
    monkeypatch.setattr(costs_tax, "trade_cost", lambda *a, **k: {"total_inr": 0.0, "stt_inr": 0.0, "tax_deductible_inr": 0.0, "flags": []})


def _income(asof, div=None):
    return led.Income(asof=asof, sessions=DAYS, dividends=lambda s: {"status": "OK", "through": "2099-01-01", "events": div or [], "unparsed": []},
                      factor=lambda s, d: 1.0, adj_open=lambda s, d: 100.0, cash_rate=lambda d: None)


def test_a4_mondays_buy_never_spends_tuesdays_sale(monkeypatch):
    _zero_cost(monkeypatch)
    held = [{"event": "ORDER", **{k: x for k, x in _order("INFY", "BUY", 50000.0).items() if k != "event"}, "order_id": "b0"},
            {"event": "FILL", "order_id": "b0", "symbol": "INFY", "side": "BUY", "date": "2026-12-18", "raw_open": 100.0, "adj_open": 100.0,
             "value_inr": 50000.0, "cost_inr": 0.0, "fraction": 1.0, "sector": "T", "seq": 2}]
    ps = td.FakeStore({"INFY": [("2026-12-18", 100.0, 100.0), ("2026-12-22", 100.0, 100.0)],
                       "TCS": [(d, 100.0, 100.0) for d in DAYS]})
    kw = dict(liq_rank={}, costs=COSTS, min_order=0.0, sell_rules=td.SR, calendar=DAYS)
    ev = held + [_order("INFY", "SELL", seq=3), _order("TCS", "BUY", 50000.0, seq=4)]
    got = rules.process_fills(ev, ps, "2026-12-22", None, start_value=50000.0, income=_income("2026-12-22"), **kw)
    assert [(e["event"], e["symbol"], e.get("date")) for e in got] == [("FILL", "INFY", "2026-12-22"), ("CANCEL", "TCS", None)]
    assert got[1]["reason"] == "no cash"
    # the same buy with its own money is filled as before, and only with that money when a dividend comes a day later
    ev = held + [_order("TCS", "BUY", 50000.0, seq=4)]
    ps.s["INFY"].insert(1, {**ps.s["INFY"][0], "date": "2026-12-21"})
    got = rules.process_fills(ev, ps, "2026-12-22", None, start_value=95000.0,
                              income=_income("2026-12-22", [("2026-12-22", 10.0, "Dividend - Rs 10")]), **kw)
    assert [(e["event"], e["symbol"], e["date"], e["value_inr"]) for e in got] == [("FILL", "TCS", "2026-12-21", 45000.0)]


def test_a10_a_waiting_buy_without_a_row_counts_in_its_sector():
    pend = [{**_order(f"P{i}", "BUY", 1000.0, seq=i), "sector": "IT"} for i in range(5)]
    st = {"cash": 500000.0, "positions": {}, "pending": pend}
    acts, orders = rules.decide(td.ctx(state=st, rows={"NEWIT": td.row("NEWIT", 1, sector="IT")}))
    assert orders == [] and [(a["symbol"], a["blocked_by"]) for a in acts] == [("NEWIT", ["SECTOR_CAP"])]


def test_a8_a_morning_run_that_did_no_weekly_check_does_not_hide_the_missed_one():
    runs = [{"data_asof": "2026-12-17", "mode": "evening", "weekly_check": False}, {"data_asof": "2026-12-18", "mode": "morning", "weekly_check": False}]
    assert "weekly check of 2026-12-18 was missed" in tl.weekly_check_text("2026-12-21", "2026-12-22", runs)
    src = (ENGINE / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert '{} if weekly and (mode != "morning" or catch_up) else {"weekly_check": False}' in src
    assert '{"catch_up": True} if catch_up or any(' in src


# ---------------------------------------------------------------- A: Buy list, sectors
def test_a5_bad_news_is_never_cut_off_the_list():
    item = lambda i, pol, day: {"id": f"n{i}", "category": "OTHER", "polarity": pol, "paper": "FE", "page": 2, "date": day, "summary": "x"}  # noqa: E731
    rows = [item(i, "NEUTRAL", "2026-12-24") for i in range(6)] + [item(9, "NEGATIVE", "2026-12-22")]
    layer = {"symbols": {"ABC": {"in_universe": True, "company_news": rows, "news_balance": {"NEGATIVE": 1, "NEUTRAL": 6}}}}
    got = tl.stock_news_section(layer, status="OK", mode="morning", edition=None)["symbols"]["ABC"]["company_news"]
    assert len(got) == tl.LIMITS["per_symbol"] and [x["id"] for x in got] == ["n0", "n1", "n2", "n3", "n4", "n9"]
    out, skipped = [], []
    case_against._check_negative_news("ABC", {"stock_news": {"ABC": {"company_news": got}}}, out, skipped)
    assert [x["code"] for x in out] == ["NEGATIVE_NEWS"]


def _days(n):
    d, out = dt.date(2026, 11, 9), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out[::-1]


def _sector(bars, asof, breaks=None):
    m = {"schema": "sector-index-map-1.0", "map": {"Textiles": {"index": None, "basis": "SYNTHETIC"}}}
    return sector_trend.build({}, {"Textiles": sorted(bars)}, bars, asof, m, breaks=breaks)["sectors"]["Textiles"]


def test_a6_one_unadjusted_demerger_never_makes_a_sector_fall():
    d = _days(71)
    bars = {s: [{"date": x, "close": (100.0 + i * 0.5) * (0.2 if s == "S1" and i >= 55 else 1.0)} for i, x in enumerate(d)]
            for s in ("S1", "S2", "S3")}
    assert _sector(bars, d[-1])["state"] == "FALLING"                 # without the dates: the fault
    entry = {"flags": [f"DEMERGER_UNADJUSTED {d[55]}"]}
    assert _sector(bars, d[-1], {"S1": prices.break_dates(entry)})["state"] == "UP"
    assert prices.break_dates({"flags": ["CA_RESIDUAL_ABOVE_12PCT 2026-01-02", "UNEXPLAINED_MOVE 2026-01-05"]}) == ["2026-01-02", "2026-01-05"]


def test_a7_a_day_with_one_member_has_no_sector_value():
    d = _days(71)
    bars = {s: [{"date": x, "close": 150.0 - i * 0.5} for i, x in enumerate(d[:-1])] for s in ("S1", "S2", "S3")}
    bars["S1"].append({"date": d[-1], "close": 114.0})
    assert _sector(bars, d[-2])["state"] == "FALLING"
    v_ = _sector(bars, d[-1])
    assert v_["state"] == "NO_DATA" and d[-2] in v_["reason"]
    # a hole in the middle: the next step starts from the last day with enough members, nothing is lost
    gap = {s: [b for b in rows if s == "S1" or b["date"] != d[40]] for s, rows in bars.items()}
    lv, full = dict(sector_trend.proxy_levels(gap, d[-2])), dict(sector_trend.proxy_levels(bars, d[-2]))
    assert d[40] not in lv and lv[d[-2]] == pytest.approx(full[d[-2]], rel=1e-6)


# ---------------------------------------------------------------- A: privacy, tax
def test_a9_only_a_regulators_link_is_searched_in_small_letters():
    doc = {k: [] for k in ("items", "newspaper_only", "ignored", "newspaper_unresolved")}
    link = lambda x: redfeed.clean_doc({**doc, "unresolved": [{"link": x, "title": "x"}]})[0]["unresolved"][0]["link"]  # noqa: E731
    for ok in ("https://nsearchives.nseindia.com/corporate/bonds1234a.pdf", "https://example.com/news/india2026a-report.html"):
        assert link(ok) == ok
    for bad in (f"https://www.sebi.gov.in/x/{PAN}.pdf", f"https://www.sebi.gov.in/x/%2561{PAN[1:]}.pdf", f"https://WWW.SEBI.GOV.IN./x/{PAN}.pdf",
                "https://www.sebi.gov.in/x/panremoved.pdf"):
        assert link(bad) is None, bad


def test_a11_a_coded_pan_inside_a_text_is_refused():
    for s in (f"Ref %61{PAN[1:]} in notice", f"See https://www.sebi.gov.in/enforcement/%61{PAN[1:]}.pdf"):
        errs = []
        v._walk(s, ".title", errs)
        assert errs and latest21.refused_text(s), s
    errs = []
    v._walk({"link": f"https://news.example/story-%61{PAN[1:]}"}, "", errs)
    assert errs == []                                                 # a news link of that shape by chance stays (D188 (2))


def test_a12_the_archive_takes_a_coded_pan_out():
    base = "https://www.sebi.gov.in/enforcement/recovery-proceedings/"
    for x in (f"{base}%61%62%63%64%651234%66.pdf", f"{base}%2561{PAN[1:]}.pdf", f"{base}{PAN}.pdf"):
        assert archive.without_pan(x) == f"{base}panremoved.pdf"
    assert archive.without_pan("https://a.example/up%205%25") == "https://a.example/up%205%25"


def test_a13_b11_the_surcharge_of_jays_setting_reaches_every_tax():
    c = copy.deepcopy(COSTS)
    c["investor_income_tax_assumption"]["surcharge_rate"][-1]["value"] = 0.10
    assert bt.investor_surcharge("2026-12-24", COSTS) == 0.0 and bt.investor_surcharge("2026-12-24", c) == 0.10
    for f, word in (("decision/paper_clock.py", "costs_tax.fy_tax(gains, surcharge_rate="), ("backtest.py", "surcharge_rate=investor_surcharge(day, costs)"),
                    ("algo/algo_backtest.py", "surcharge_rate=bt.investor_surcharge(day, costs)")):
        assert word in (ENGINE / f).read_text(encoding="utf-8"), f
    flags = set()
    bt.slab_tax_rate("2099-01-01", COSTS, flags)
    assert any(x.startswith("EXPIRED_RATE:health_education_cess") for x in flags)


# ---------------------------------------------------------------- B: funds, tax, backtest, algo
def test_b1_a_block_deal_row_never_hides_the_share_price():
    class C(nse_mcp.NseMcpClient):
        def __init__(self):
            pass

        def call(self, tool, args):
            return {"data": [{"date": "2026-12-09", "series": "EQ", "close": 100.0}, {"date": "2026-12-10", "series": "BL", "close": 990.0},
                             {"date": "2026-12-10", "series": "EQ", "close": 102.0}]}
    assert [r["close"] for r in C().stock_history("TEST", 1, "2026-12-10")] == [100.0, 102.0]


def test_b2_benchmark_files_past_their_date_are_refused_everywhere():
    bench = ENGINE / "config" / "benchmarks"
    end = dt.date.fromisoformat(json.loads((bench / "manifest.json").read_text(encoding="utf-8"))["review_by"][:10])
    assert mf_tracking._joined_tri(bench, end) and mf_tracking._joined_tri(bench, end + dt.timedelta(days=1)) == {}


def test_b12_old_index_values_make_the_fund_check_stale():
    today = dt.date(2026, 12, 27)
    block = lambda to: mf_tracking.review_block([{"scheme_code": "1", "tracks": "NIFTY 50"}], {"funds": {"1": {  # noqa: E731
        "computed_on": "2026-12-27", "fund_check": {"fall_capture": {"to": to}, "rolling_3y": {"last_end": to}}}}}, today=today)["stale"]
    assert block("2026-11-01") is True and block("2026-12-18") is False


def test_b4_a_cleared_jump_cuts_nothing_in_the_replay(monkeypatch):
    monkeypatch.setattr(prices, "cleared_residuals", lambda *a: {("S", "2025-06-02")})

    class D:
        entry = {"S": {"flags": ["CA_RESIDUAL_ABOVE_12PCT 2025-06-02", "CA_RESIDUAL_ABOVE_12PCT 2025-01-02"]}}
    u = grade_replay.Universe(D())
    assert u.cut("S", "2026-01-15") == "2025-01-02"                   # the reviewed one is left out, the open one still cuts
    assert len(D.entry["S"]["flags"]) == 2                            # the backtest's own list of cleared rows is untouched


def test_b5_a_year_without_a_sale_reads_no_rate(monkeypatch):
    monkeypatch.setattr(costs_tax, "rate_on", lambda *a: pytest.fail("a rate was read"))
    r = costs_tax.fy_tax([], carried_stcl=50000, carried_ltcl=7.0, constants=COSTS)
    assert (r["tax_inr"], r["carry_forward_stcl"], r["carry_forward_ltcl"], r["out_of_date"]) == (0.0, 50000.0, 7.0, False)
    assert not [f for f in r["flags"] if f.startswith("EXPIRED_RATE")]


def test_b6_the_placebo_key_follows_every_input(tmp_path):
    key = lambda end, inp: ab.placebo_cache_key("c", end, "m", 100, COSTS, None, inp)  # noqa: E731
    a = ab.run_input_hashes(tmp_path, COSTS)
    assert set(a) >= {"cash_yield_history", "past_members_manifest", "index_membership_history"} and a["cash_yield_history"] and a["past_members_manifest"] is None
    (tmp_path / "past_members").mkdir()
    (tmp_path / "past_members" / "manifest.json").write_text("{}", encoding="utf-8")
    b = ab.run_input_hashes(tmp_path, COSTS)
    assert len({key("2026-12-01", a), key("2026-12-24", a), key("2026-12-24", b)}) == 3 and key("2026-12-24", b) == key("2026-12-24", dict(b))


def test_b7_a_waiting_trim_gives_way_to_the_full_exit():
    src = (ENGINE / "backtest.py").read_text(encoding="utf-8")
    assert 'pend_sell = {o["symbol"] for o in pending if o["kind"] == "sell"}' in src
    assert 'o["kind"] in ("sell", "trim")}\n            for sym in sorted(pos)' not in src


def test_b8_each_kind_of_membership_has_its_own_sector_replay(tmp_path, monkeypatch):
    eng, info = tb.make_engine(tmp_path, name="b8")
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    asked = []
    monkeypatch.setattr(grade_replay.SectorReplay, "from_data",
                        classmethod(lambda cls, d, members_on=None, **k: (asked.append(members_on), tb._Against(()))[1]))
    monkeypatch.setattr(type(eng), "members", lambda self, day, past=True, _m=type(eng).members: (seen.append(past), _m(self, day, past))[1])
    seen = []
    for past in (True, False, True):
        eng.simulate(tb.settings(sector_against="half", past_members=past), pay_tax=False)
    assert len(asked) == 2
    seen.clear()
    [f(info["sessions"][-1]) for f in asked]
    assert seen == [True, False]


def test_b9_a_halved_order_is_counted_when_it_is_bought():
    hits, kw = [], dict(against_of=lambda s, d: True)
    half = [o for o in tb._decide({}, tb._rows({"W": 1}), tb.settings(sector_against="half"), against_hits=hits, **kw) if o["kind"] == "buy"]
    assert half and all(o["halved"] for o in half) and hits == []
    assert not [o for o in tb._decide({}, tb._rows({"W": 1}), tb.settings(sector_against="skip"), against_hits=hits, **kw) if o["kind"] == "buy"]
    assert hits == [("W", "2025-06-02")]                              # skip counts the candidate it leaves out
    assert 'if o.get("halved"):\n                        against_hits.append((s, o["signal"]))' in (ENGINE / "backtest.py").read_text(encoding="utf-8")


def test_b13_an_exit_rule_names_its_own_placebo_statistic():
    xs = [(f"2025-{m:02d}", 0.01 * (m % 3)) for m in range(1, 13)]
    e = lambda **k: ab.strategy_evidence(xs, ("2025-01-01", "2025-12-31"), n_trials=5, var_trial_sr=0.01, placebo_values=[0.0, 0.1],  # noqa: E731
                                         n50_curve=[], basis="b", **k)["placebo_statistic"]
    assert "post-tax" in e() and e(placebo_statistic="monthly edge, no costs") == "monthly edge, no costs"
    assert 'placebo_statistic="annualised mean monthly edge' in (ENGINE / "algo" / "algo_backtest.py").read_text(encoding="utf-8")


def test_b14_a_file_with_only_its_header_is_a_problem():
    assert benchmarks.check_series([], "tri", "2021-12-01") == (["no rows"], [])


def test_b15_a_newer_algo_file_replaces_the_recorded_algo_runs(monkeypatch):
    rec = {"runs": [{"source": "this_report", "label": "m", "sharpe_excess_per_month": 0.1}, {"source": "algo_stats", "label": "old", "sharpe_excess_per_month": 0.9},
                    {"source": "history", "label": "h", "sharpe_excess_per_month": None}], "n_trials": 131, "n_trials_algo": 18,
           "earlier": [{"id": be.EARLIER_TRIALS[0]["id"], "runs": 111}, {"id": be.EARLIER_TRIALS[1]["id"], "runs": 17}]}
    monkeypatch.setattr(be, "algo_runs", lambda s: ([{"label": "new", "monthly": {}}], 30, "note") if s else None)
    monkeypatch.setattr(be, "excess_sharpe_per_month", lambda *a: 0.3)
    monkeypatch.setattr(be, "scale_out_compare_runs", lambda s: 0)
    assert be.with_algo_runs(rec, {}, None) == rec
    got = be.with_algo_runs(rec, {}, {"x": 1})
    assert [r["label"] for r in got["runs"]] == ["m", "h", "new"]
    assert (got["n_trials"], got["n_trials_algo"], got["runs_in_variance"]) == (3 + 111 + 30, 31, 2)
    assert got["var_trial_sharpe_per_month"] == pytest.approx(0.01) and rec["earlier"][1]["runs"] == 17


# ---------------------------------------------------------------- C: workflows
BRANCH_STATE = REPO / ".github" / "scripts" / "branch_state.sh"


def _state(remote, branch, **env):
    r = subprocess.run(["bash", str(BRANCH_STATE), str(remote), branch], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "BRANCH_SLEEP_S": "0", **env})
    return r.returncode, r.stdout.strip(), r.stderr


def test_c1_an_unreadable_branch_is_never_a_missing_one(tmp_path):
    repo = tmp_path / "r"
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    repo.mkdir()
    g("init", "-q", "-b", "market-data")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
    assert _state(repo, "market-data")[:2] == (0, g("rev-parse", "HEAD"))
    assert _state(repo, "news-facts")[0] == 2 and _state(repo, "data")[0] == 2            # "data" never matches "market-data"
    rc, out, err = _state(tmp_path / "secret-token", "market-data", BRANCH_TRIES="2")
    assert rc == 1 and out == "" and "try 2 of 2" in err and "secret-token" not in err


def test_c1_a_short_fault_is_tried_again(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text(f'#!/usr/bin/env bash\nn=$(cat {tmp_path}/n 2>/dev/null || echo 0); echo $((n+1)) > {tmp_path}/n\n'
                              'if [ "$n" -lt 2 ]; then exit 128; fi\nprintf "abc123\\trefs/heads/x\\n"\n', encoding="utf-8")
    (fake / "git").chmod(0o755)
    assert _state("r", "x", PATH=f"{fake}:{os.environ['PATH']}")[:2] == (0, "abc123")


def test_c1_c2_c6_every_workflow_uses_the_safe_check():
    for p in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        src = p.read_text(encoding="utf-8")
        assert "if git ls-remote" not in src and "&& git ls-remote --exit-code" not in src, p.name
        for i in [k for k in range(len(src)) if src.startswith("branch_state.sh", k)]:
            line = src[src.rfind("\n", 0, i) + 1:src.find("\n", i)]
            after = src[i:i + 330]
            assert line.lstrip().startswith(("#", "run: cp", "if bash")) or '[ "$st" = 0 ] || [ "$st" = 2 ] || exit 1' in after, (p.name, line)
    probe = (REPO / ".github" / "workflows" / "redflag_probe.yml").read_text(encoding="utf-8")
    assert "|| echo '{\"runs\": []}'" not in probe and "cp /tmp/prev_reader_checks.txt" in probe


def test_c3_c9_c10_the_benchmark_probe():
    src = (REPO / ".github" / "workflows" / "benchmarks_probe.yml").read_text(encoding="utf-8")
    keep = src.index("cp -r engine /tmp/engine_now")
    assert src.count("cp -r engine /tmp/engine_now") == 1 and keep < src.index("git checkout -q -B")                     # C3
    assert "python engine/sources/amfi_ter.py" not in src and src.count("/tmp/engine_now/sources/amfi_ter.py") == 2
    assert src.count("|web-facts|index-lists-refresh|") == 2                                                            # C10
    res = src.split("- name: Result")[1]
    assert res.index('"${CONSTITUENTS_RC:-1}" != 0') < res.index('inputs.skip_tri')                                     # C9


def _snap(root, day, members):
    import hashlib
    d = root / day
    d.mkdir(parents=True)
    body = "Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(f"{s},X,{s},EQ,{i}\n" for s, i in members)
    (d / "nifty50.csv").write_bytes(body.encode())
    (d / "manifest.json").write_text(json.dumps({"snapshot_date": day, "lists": {"nifty50": {
        "file": "nifty50.csv", "sha256": hashlib.sha256(body.encode()).hexdigest()}}}), encoding="utf-8")


def test_c4_a_failed_index_list_fetch_is_heard(tmp_path, capsys):
    _snap(tmp_path / "com", "2026-12-18", [("AAA", "I1")])
    run = lambda rc, today, f="none": weekly_chain.main(["index-lists-decide", "--fetched", str(tmp_path / f), "--committed", str(tmp_path / "com"),  # noqa: E731
                                                         "--rc", str(rc), "--today", today, "--github-output", ""])
    assert run(1, "2027-01-02") == 0 and "::warning::index lists" in capsys.readouterr().out          # one bad week: a warning
    assert run(1, "2027-04-24") == 1 and "::error::index lists" in capsys.readouterr().out            # a refresh is due: red
    _snap(tmp_path / "new", "2027-01-02", [("AAA", "I1")])
    assert run(0, "2027-01-02", "new") == 0 and "::" not in capsys.readouterr().out


@pytest.mark.parametrize("host,hit", [("https://WWW.SEBI.GOV.IN/", True), ("https://RBI.ORG.IN/", True), ("https://IBBI.gov.in/", True),
                                      ("https://www.sebi.gov.in./", True), ("https:\\/\\/www.sebi.gov.in\\/", True), ("https:\\/\\/news.example\\/", False),
                                      ("https://news.example/", False), ("HTTPS://NEWS.EXAMPLE/", False)])
def test_c5_the_secret_scan_reads_a_regulators_link_however_it_is_written(host, hit):
    got = secret_scan.scan_text("website/data/latest.json", '{"link": "' + host + PAN + '.pdf"}')
    assert [x["rule"] for x in got] == (["PAN_ANY_CASE"] if hit else [])


def test_c8_a_changed_isin_is_shown_beside_other_changes():
    got = weekly_chain._changes({"n": [("CCC", "INE3"), ("BBB", "INE9")]}, {"n": [("AAA", "INE1"), ("BBB", "INE2")]})
    assert got == {"n": {"added": ["BBB (INE9)", "CCC"], "removed": ["AAA", "BBB (INE2)"]}}


def test_c7_the_status_of_a_past_member_follows_its_new_check():
    bad = {"status": "OK", "problems": [], "corporate_actions": {"status": "CORPORATE_ACTIONS_UNVERIFIED"}}
    past_members._ca_status_kept(bad)
    assert bad["status"] == "PARTIAL" and past_members._rewalk({**bad, "walk_rev": 99})
    bad["corporate_actions"]["status"] = "ok"
    past_members._ca_status_kept(bad)
    assert (bad["status"], bad["problems"]) == ("OK", [])
    other = {"status": "PARTIAL", "problems": [{"covered": False}], "corporate_actions": {"status": "ok"}}
    past_members._ca_status_kept(other)
    assert (other["status"], other["problems"]) == ("PARTIAL", [{"covered": False}])
    assert (ENGINE / "universe" / "past_members.py").read_text(encoding="utf-8").count("    _ca_status_kept(e)\n") == 2


def test_c11_a_lost_row_from_before_a_rename_is_asked_under_the_old_symbol():
    asked = []

    class F:
        rows = backfill.Fetcher.rows

        def call(self, tool, args):
            asked.append((args["symbol"], args["endDate"]))
            day = {"TATAMOTORS": "2024-08-26", "TMPV": "2025-10-20"}[args["symbol"]]
            return {"data": [{"date": day, "series": "EQ", "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1, "value": 1.0}]}
    bl = lambda d: {"date": d, "series": "BL", "close": 9.0}  # noqa: E731
    entry = {"stitched_from": {"old": "TATAMOTORS", "last_old_session": "2025-10-13"}}
    keep, info = backfill._repair_series(F(), "TMPV", [bl("2024-08-26"), bl("2025-10-20")], entry)
    assert asked == [("TMPV", "2025-10-20"), ("TATAMOTORS", "2024-08-26")]
    assert info["series_dates_repaired"] == ["2024-08-26", "2025-10-20"] and [b["date"] for b in keep] == ["2024-08-26", "2025-10-20"]


def test_c12_a_muhurat_session_on_a_weekday_is_no_gap(tmp_path):
    p = tmp_path / "nifty50_price.csv"
    p.write_text("date,close\n2027-10-28,1\n2027-10-29,1\n2027-11-01,1\n", encoding="utf-8")
    assert past_members.load_calendar(p) == ["2027-10-28", "2027-11-01"]


def test_c13_the_review_week_reads_the_holiday_list():
    """No fault: a review on the last weekday of March 2026 (a holiday) moves to the session before."""
    assert quality_lists.in_review_week(dt.date(2026, 3, 30)) and not quality_lists.in_review_week(dt.date(2026, 3, 29))


# ---------------------------------------------------------------- D: news
def test_d2_no_damaged_headline_file_passes():
    base = {"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "status": "ok"}
    for bad in (False, 0, {}, "", None, 123):
        assert feeds.validate_doc({**base, "feeds": [], "items": bad}) and feeds.validate_doc({**base, "feeds": bad, "items": []}), bad


def test_d2_a_number_in_place_of_the_items_is_refused_not_a_crash(tmp_path):
    (tmp_path / "news_feeds_2026-12-26.json").write_text(json.dumps({"schema_version": feeds.SCHEMA, "kind": feeds.KIND, "status": "ok",
                                                                    "feeds": [], "items": 123}), encoding="utf-8")
    doc, err = feeds.load_day(tmp_path, "2026-12-26")
    assert doc is None and "not a list" in err


@pytest.mark.parametrize("text,date,why", [
    ("The meeting scheduled on 29-12-2026 is postponed to 05-01-2027.", "2027-01-05", None),
    ("The board meeting scheduled on 29-12-2026 has been cancelled.", None, "MEETING_CANCELLED"),
    ("Cancellation of board meeting scheduled on 29-12-2026", None, "MEETING_CANCELLED"),
    ("Meeting of the Board postponed from 29-12-2026 to 05-01-2027", "2027-01-05", None),
    ("Board meeting to be held on 29-12-2026 is postponed; the new date will be intimated", None, "MEETING_POSTPONED"),
    ("Postponement of Board Meeting scheduled for 29-12-2026 to Tuesday, 05-01-2027", "2027-01-05", None),
    ("Rescheduled board meeting will be held on 05-Jan-2027 instead of 29-Dec-2026", "2027-01-05", None),
    ("Board Meeting to be held on 29-12-2026 to consider cancellation of forfeited shares", "2026-12-29", None),
    ("Board Meeting to be held on 29-12-2026 to consider rescheduling of debt", "2026-12-29", None)])
def test_d3_a_moved_or_cancelled_meeting_never_keeps_its_old_date(text, date, why):
    assert filings_build.meeting_date(text, dt.date(2026, 12, 24))[:2] == (date, why)
    assert why is None or why in filings_build.SKIP_REASONS


@pytest.mark.parametrize("action,target,stop,bad", [
    ("BUY", 120.0, (95.0, 105.0), True), ("SELL", 80.0, (95.0, 105.0), True), ("BUY", 120.0, (90.0, 95.0), False), ("SELL", 80.0, (105.0, 110.0), False)])
def test_d4_both_ends_of_a_stop_range_are_on_the_right_side(action, target, stop, bad):
    d = {"entry": t2.ONE(100.0), "target": t2.ONE(target), "stop_loss": {"parse": "RANGE", "low": stop[0], "high": stop[1]}}
    assert bool(number_checks.check_call({"action": action}, d, None)) is bad


@pytest.mark.parametrize("period,day", [("Q3FY26", False), ("1HFY27", False), ("9MFY26", False), ("H1FY27", False), ("Dec 24", True), ("24 Dec 2026", True)])
def test_d6_a_joined_quarter_label_is_not_the_days_quote(period, day):
    assert (number_checks.figure_key({"name": "Brent", "period_text": period}) == "brent") is day


@pytest.mark.parametrize("text,only", [
    ("Stock slipped 3%, snapped its three-day winning streak.", True), ("Shares fell 3% snapped a 3-day winning streak.", True),
    ("Stock fell 2.5% to Rs 100.25 (NSE).", True), ("Stock fell 2.5%...", False), ("Shares fell 3%, ...", False),
    ("Shares fell 3% (results).", False)])
def test_d7_a_closing_mark_before_the_full_stop(text, only):
    assert stock_layer.price_move_only(text) is only


def test_d8_a_feed_keeps_its_ids_in_every_state():
    n = "Reason For Encumbrance"
    s = {"seen": {n: ["x"]}}
    for state in ("ok", "stale_source", "quiet", "failed", "undated"):
        assert filings_build.next_state({"feeds": {n: state}, "items": [], "seen": {n: ["x"]}, "fetched_at_ist": "a"}, s, "late")["seen"] == {n: ["x"]}
    assert filings_build.next_state({"feeds": {n: "ok"}, "items": [], "seen": {n: ["x"]}, "fetched_at_ist": "a"}, None, "late")["seen"] == {}


def test_d11_a_full_stop_after_rs_is_no_decimal_point():
    f = lambda a, b: number_checks._far({"text": a, "value": 24800.0}, {"text": b, "value": 24800.4}, "points")  # noqa: E731
    assert f("Rs. 24,800", "24800.40") is False and f("24,800.00", "24800.40") is True


def test_d12_the_title_shows_the_flag_also_without_a_company():
    a = t2._head("Shares drop in afternoon trade", None, None, 0, "https://a.example/1")
    b = t2._head("Company hit by penalty order", None, ORDER, 5, "https://a.example/1")
    x = feeds.merge([a, b])
    assert len(x) == 1 and (x[0]["title"], x[0]["redflag_type"], x[0]["symbol"]) == (b["title"], ORDER, None)


def test_d1_d9_the_reader_script_is_r10_or_newer():
    gs = (REPO / "tools" / "apps_script" / "gemini_reader.gs").read_text(encoding="utf-8")
    assert int(re.search(r"var SCRIPT_VERSION = 'R(\d+) ", gs).group(1)) >= 10
    assert gs.count("schemaRefused_(s, r, useSchema, ") == 5          # its definition, the block (twice) and both second looks
