"""G252 (b) (lead's choice for Jay, 19 Dec 2026; register row D144): the family 8 history replay keeps a buy whose
check (2) sector reading is MISSING as weak (grade4 unchanged, never INCOMPLETE), and ALSO shows the same A+ / B /
WATCH split for only the buys that had a real sector check (check (2) PASS or WEAK). Research and display only - never
a rule, a rank or a quantity input. SYNTHETIC fixtures only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import backtest as bt
from research import backtest_evidence as be
from research import grade_replay as gr
from tests import test_backtest as tb
from tests.test_website_v4 import DATA, _perf_html

P, W, M = "PASS", "WEAK", "MISSING"


def _rec(grade, sector):
    return {"grade": grade, "grade_price_only": grade, "sector_outage": False,
            "checks": {"trend": P, "sector": sector, "stretch": P, "volatility": P}}


TRADES = [
    {"symbol": "A", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
    {"symbol": "A", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-03-01", "value_inr": 1210.0, "cost_inr": 10.0},
    {"symbol": "B", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
    {"symbol": "B", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-02-01", "value_inr": 500.0, "cost_inr": 5.0},
    {"symbol": "B", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-02-09", "value_inr": 400.0, "cost_inr": 5.0},
    {"symbol": "C", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
    {"symbol": "E", "side": "buy", "signal_date": "2024-01-05", "trade_date": "2024-01-08", "value_inr": 1000.0, "cost_inr": 10.0},
    {"symbol": "E", "side": "sell", "buy_date": "2024-01-08", "trade_date": "2024-03-01", "value_inr": 1100.0, "cost_inr": 10.0},
]
# A: A+ with a real sector PASS; B: B only because check (2) is MISSING; C: B with a real sector WEAK (open);
# E: no grade record (UNGRADED)
GRADES = {("A", "2024-01-05"): _rec("A+", P), ("B", "2024-01-05"): _rec("B", M), ("C", "2024-01-05"): _rec("B", W)}
# the unfiltered split of this fixture, recorded from main 1f19b46 before the G252 change
UNFILTERED = {
    "A+": {"trades": 1, "open": 0, "dust_excluded": 0, "win_rate": 1.0, "avg_net_return_pct": 18.811881,
           "profit_factor": None, "too_few_trades": True},
    "B": {"trades": 1, "open": 1, "dust_excluded": 0, "win_rate": 0.0, "avg_net_return_pct": -11.881188,
          "profit_factor": 0.0, "too_few_trades": True},
    "WATCH": {"trades": 0, "open": 0, "dust_excluded": 0, "win_rate": None, "avg_net_return_pct": None,
              "profit_factor": None, "too_few_trades": True},
    "INCOMPLETE": {"trades": 0, "open": 0, "dust_excluded": 0, "win_rate": None, "avg_net_return_pct": None,
                   "profit_factor": None, "too_few_trades": True},
    "UNGRADED": {"trades": 1, "open": 0, "dust_excluded": 0, "win_rate": 1.0, "avg_net_return_pct": 7.920792,
                 "profit_factor": None, "too_few_trades": True}}


# ------------------------------------------------------------------ 1. grade_replay.split with a filter
def test_split_without_a_filter_is_unchanged():
    """Parity: no filter (and include=None) gives exactly the split recorded from main before the change."""
    assert gr.split(TRADES, GRADES) == UNFILTERED
    assert json.dumps(gr.split(TRADES, GRADES, include=None)) == json.dumps(gr.split(TRADES, GRADES))
    assert gr.grade4({"trend": P, "sector": M, "stretch": P, "volatility": P}) == "B"      # (b): MISSING stays weak


def test_split_with_the_sector_filter_keeps_only_a_real_sector_check():
    sc = gr.split(TRADES, GRADES, include=gr.sector_checked)
    assert set(sc) == set(UNFILTERED)                                   # same keys, same shape
    assert sc["A+"] == UNFILTERED["A+"]                                  # A: real PASS -> kept
    assert sc["B"]["trades"] == 0 and sc["B"]["open"] == 1               # B (MISSING) left out; C (WEAK, open) kept
    assert sc["UNGRADED"]["trades"] == 0 and sc["UNGRADED"]["open"] == 0  # no grade record -> left out
    assert gr.sector_checked(_rec("B", W)) and gr.sector_checked(_rec("A+", P))
    assert not gr.sector_checked(_rec("B", M)) and not gr.sector_checked("A+") and not gr.sector_checked(None)
    # works with the price-only key too (same filter on the same records)
    po = gr.split(TRADES, GRADES, key="grade_price_only", include=gr.sector_checked)
    assert po["B"]["open"] == 1 and po["B"]["trades"] == 0


def test_split_parity_on_the_synthetic_engine_fixture(tmp_path):
    """Parity on the synthetic engine fixture of the grade-replay tests: the unfiltered split is byte-identical to the
    recorded one (sha256 of the sorted JSON) and include=None changes nothing. "grade" recorded again on 22 Dec 2026:
    the sector line is a chained average now (audit 02-2), so some sector checks changed; "grade_price_only" did not.
    Both recorded again on 26 Dec 2026 (G374): the volatility cut is taken over every index member, as live, so one buy's
    volatility check changed (SYN002, 2024-05-31: WEAK -> PASS); with the cut over the ranked stocks the old ones come back.
    Both recorded again on 30 Dec 2026 (P4-3): Groww's charges; with Zerodha's two entries alone the old ones come back."""
    eng, info = tb.make_engine(tmp_path, name="g4")
    st = tb.settings()
    eng.set_window(eng.weekly_days[60], info["sessions"][-1])
    res = eng.simulate(st, pay_tax=True)
    grades = gr.replay(eng, st, res["trades"])
    pin = {"grade": "f7a95ab179be58dbbf20c7a82d3c5fc918527f9628da6791a10ab9847c21da4c",
           "grade_price_only": "da5addfce0a6e2f7576d7c8510deefef65d68591e43d45c4113564948a093a8b"}
    for k, h in pin.items():
        a = gr.split(res["trades"], grades, key=k)
        assert hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest() == h, k
        assert gr.split(res["trades"], grades, key=k, include=None) == a


# ------------------------------------------------------------------ 2. backtest.research_extras
def test_research_extras_adds_the_sector_checked_split(tmp_path, monkeypatch):
    from research import circuit_hits
    monkeypatch.setattr(bt, "walk_forward", lambda *a, **k: {"stub": "walk-forward not under test"})
    monkeypatch.setattr(circuit_hits, "hit_list", lambda raw, end: {"stub": True})
    eng, info = tb.make_engine(tmp_path, name="g252")
    st = tb.settings()
    start, end = eng.weekly_days[60], info["sessions"][-1]
    eng.set_window(start, end)
    trades = eng.simulate(st, pay_tax=True)["trades"]
    bought = sorted({t["symbol"] for t in trades if t["side"] == "buy"})
    eng.d.sector[bought[0]] = None            # this stock has no sector reading -> check (2) MISSING (not an outage)
    rx = bt.research_extras(eng, tb.settings, start, end, trades)
    g = rx["grade_replay"]
    grades = gr.replay(eng, st, trades)
    # every existing key unchanged
    assert g["split"] == gr.split(trades, grades) and g["split_price_only"] == gr.split(trades, grades,
                                                                                        key="grade_price_only")
    assert g["graded_buys"] == len(grades) and g["sector_outage_buys"] == 0
    assert g["grade_counts"] == {x: sum(1 for v in grades.values() if v["grade"] == x)
                                 for x in ("A+", "B", "WATCH", "INCOMPLETE")}
    # the new keys
    assert g["split_sector_checked"] == gr.split(trades, grades, include=gr.sector_checked)
    missing = [v for v in grades.values() if v["checks"]["sector"] == "MISSING"]
    assert g["sector_missing_buys"] == len(missing) > 0
    assert all(v["grade"] in ("B", "WATCH") for v in missing)          # (b): a missing reading still counts as weak
    assert g["grade_counts_sector_checked"] == {
        x: sum(1 for v in grades.values() if v["grade"] == x and v["checks"]["sector"] != "MISSING")
        for x in ("A+", "B", "WATCH", "INCOMPLETE")}
    assert sum(g["grade_counts_sector_checked"].values()) + g["sector_missing_buys"] == g["graded_buys"]
    assert "PASS or WEAK" in g["sector_checked_label"] and "left out" in g["sector_checked_label"]


# ------------------------------------------------------------------ 3. backtest_evidence.grade_split_block
def _gr_block(**extra):
    split = {"A+": {"trades": 34, "open": 1, "win_rate": 0.5, "avg_net_return_pct": 2.75, "profit_factor": 1.56,
                    "too_few_trades": False},
             "B": {"trades": 78, "open": 0, "win_rate": 0.4, "avg_net_return_pct": 4.83, "profit_factor": 1.39,
                   "too_few_trades": False},
             "WATCH": {"trades": 12, "open": 0, "win_rate": 0.3, "avg_net_return_pct": 3.74, "profit_factor": 1.39,
                       "too_few_trades": True}}
    return {"research_rn2": {"grade_replay": {"split": split, "label": "L", "not_replayed": {"results": "r"},
                                              "split_price_only": split, "min_trades_per_grade": 30,
                                              "adopt_min_closed_trades_per_grade": 60, **extra}}}


def test_grade_split_block_of_an_old_report_says_missing_and_keeps_the_main_block():
    old = _gr_block()
    blk = be.grade_split_block(old)
    assert blk["sector_checked"] == {"status": "MISSING",
                                     "reason": "this report predates G252 (b); re-run backtest.py --families"}
    main = {k: v for k, v in blk.items() if k != "sector_checked"}
    assert set(main) == {"status", "label", "basis", "not_replayed", "grades", "price_only", "min_trades_per_grade",
                         "adopt_min_closed_trades_per_grade", "halving_line", "proposal_ready"}
    assert main["grades"]["B"]["evidence"] == "enough trades to propose" and main["grades"]["A+"]["evidence"] == \
        "information only" and main["grades"]["WATCH"]["evidence"] == "too few trades"


def test_grade_split_block_builds_the_sector_checked_sub_block_like_the_main_grades():
    sc = {"A+": {"trades": 29, "open": 0, "dust_excluded": 0, "win_rate": 0.4, "avg_net_return_pct": 1.0,
                 "profit_factor": 1.2, "too_few_trades": True},
          "B": {"trades": 61, "open": 2, "dust_excluded": 0, "win_rate": 0.3, "avg_net_return_pct": 0.5,
                "profit_factor": 1.1, "too_few_trades": False},
          "WATCH": {"trades": 30, "open": 0, "dust_excluded": 0, "win_rate": 0.2, "avg_net_return_pct": -1.0,
                    "profit_factor": 0.8, "too_few_trades": False},
          "INCOMPLETE": {"trades": 0, "open": 0, "dust_excluded": 0, "win_rate": None, "avg_net_return_pct": None,
                         "profit_factor": None, "too_few_trades": True}}
    rep = _gr_block(split_sector_checked=sc, grade_counts_sector_checked={"A+": 30, "B": 63, "WATCH": 30,
                                                                          "INCOMPLETE": 0},
                    sector_missing_buys=77, sector_checked_label="X")
    blk = be.grade_split_block(rep)
    old = be.grade_split_block(_gr_block())
    assert {k: v for k, v in blk.items() if k != "sector_checked"} == \
        {k: v for k, v in old.items() if k != "sector_checked"}             # the main block never moves
    s = blk["sector_checked"]
    assert s["status"] == "ok"
    assert s["basis"] == ("only buys whose sector check (2) had a real reading - PASS or WEAK; buys with no sector "
                          "reading left out")
    assert set(s["grades"]) == set(sc)
    assert set(s["grades"]["B"]) == set(blk["grades"]["B"])                  # same keys as the main grades
    assert s["grades"]["A+"]["evidence"] == "too few trades"
    assert s["grades"]["B"]["evidence"] == "enough trades to propose"
    assert s["grades"]["WATCH"]["evidence"] == "information only"
    assert s["grade_counts"] == {"A+": 30, "B": 63, "WATCH": 30, "INCOMPLETE": 0} and s["sector_missing_buys"] == 77
    assert s["min_trades_per_grade"] == 30 and s["adopt_min_closed_trades_per_grade"] == 60


def test_site_copy_passes_the_sub_block_through_and_keeps_the_committed_keys():
    """The page file keeps every key of the committed setup_grade_split when it is regenerated from an old-style
    report rebuilt from the committed file itself, and adds sector_checked (MISSING for that report)."""
    d = json.loads((DATA / "performance_evidence.json").read_text(encoding="utf-8"))
    gs = d["setup_grade_split"]
    split = {g: {k: v for k, v in x.items() if k != "evidence"} for g, x in gs["grades"].items()}
    old = {"research_rn2": {"grade_replay": {"split": split, "label": gs["label"], "not_replayed": gs["not_replayed"],
                                             "split_price_only": {}, "min_trades_per_grade": gs["min_trades_per_grade"],
                                             "adopt_min_closed_trades_per_grade":
                                                 gs["adopt_min_closed_trades_per_grade"]}}}
    site = be.site_grade_split({"setup_grade_split": be.grade_split_block(old)})
    assert {k: v for k, v in site.items() if k != "sector_checked"} == {k: v for k, v in gs.items()
                                                                        if k != "sector_checked"}
    assert site["sector_checked"]["status"] == "MISSING" and "predates G252 (b)" in site["sector_checked"]["reason"]
    assert be.site_grade_split({})["status"] == "MISSING"


def test_the_real_g250_numbers_need_a_re_run_not_a_guess():
    """The committed page file has no sub-block yet (the lead regenerates it with a real evidence re-run); until then
    nothing is filled in by hand."""
    d = json.loads((DATA / "performance_evidence.json").read_text(encoding="utf-8"))
    sc = d["setup_grade_split"].get("sector_checked")
    assert sc is None or sc["status"] in ("ok", "MISSING")


# ------------------------------------------------------------------ 4. the Performance page
def test_page_shows_the_missing_reason_for_the_committed_file(tmp_path):
    d = json.loads((DATA / "performance_evidence.json").read_text(encoding="utf-8"))
    d["setup_grade_split"].pop("sector_checked", None)
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert 'id="perfGradeSplitSectorChecked"' in h
    part = h.split('id="perfGradeSplitSectorChecked"')[1][:600]
    assert "Setup grade split - buys with a real sector check only" in part
    assert "predates G252 (b)" in part and "SAMPLE" not in part
    assert h.index('id="perfGradeSplitReplay"') < h.index('id="perfGradeSplitSectorChecked"') < h.index(
        'id="perfFamily8"')
    # an explicit MISSING sub-block shows its own reason
    d["setup_grade_split"]["sector_checked"] = {"status": "MISSING", "reason": "reason text Z"}
    h2 = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert "reason text Z" in h2.split('id="perfGradeSplitSectorChecked"')[1][:600]


def test_page_shows_the_sector_checked_table_and_the_left_out_line(tmp_path):
    d = json.loads((DATA / "performance_evidence.json").read_text(encoding="utf-8"))
    rep = _gr_block(split_sector_checked={"A+": {"trades": 42, "open": 0, "win_rate": 0.5, "avg_net_return_pct": 2.5,
                                                 "profit_factor": 1.5, "too_few_trades": False},
                                          "B": {"trades": 59, "open": 0, "win_rate": 0.4, "avg_net_return_pct": 1.25,
                                                "profit_factor": 1.25, "too_few_trades": False},
                                          "WATCH": {"trades": 27, "open": 0, "win_rate": 0.3,
                                                    "avg_net_return_pct": -0.5, "profit_factor": 0.9,
                                                    "too_few_trades": True}},
                    grade_counts_sector_checked={"A+": 42, "B": 59, "WATCH": 27, "INCOMPLETE": 0},
                    sector_missing_buys=77)
    d["setup_grade_split"] = be.site_grade_split({"setup_grade_split": be.grade_split_block(rep)})
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    part = h.split('id="perfGradeSplitSectorChecked"')[1].split('id="perfFamily8"')[0]
    for g, n in (("A+", 42), ("B", 59), ("WATCH", 27)):
        assert f"<b>{g}</b>" in part and f">{n}<" in part
    assert "too few trades" in part and "information only" in part
    assert "77 buys left out" in part and "no sector reading" in part
    assert "PASS or WEAK" in part
    assert "undefined" not in h and "NaN" not in h and "[object Object]" not in h


def test_glossary_says_what_the_second_table_is():
    g = json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))
    text = g["terms"]["setup_grade_split"]["definition"]
    assert "real sector check" in text and "left out" in text


def test_sector_checked_block_carries_the_sector_mix_caveat():
    """Independent audit of 19 Dec 2026 (important 1): the left-out buys come mostly from sectors whose index history
    starts late, so the sub-block must say the table also has a different sector mix."""
    from research import backtest_evidence as be
    rep = {"research_rn2": {"grade_replay": {
        "split": {"A+": {"trades": 1, "open": 0}}, "split_sector_checked": {"A+": {"trades": 1, "open": 0}},
        "grade_counts_sector_checked": {"A+": 1, "B": 0, "WATCH": 0, "INCOMPLETE": 0}, "sector_missing_buys": 0,
        "min_trades_per_grade": 30, "adopt_min_closed_trades_per_grade": 60}}}
    sc = be.grade_split_block(rep)["sector_checked"]
    assert sc["status"] == "ok" and "sector mix" in sc["caveat"] and "not show the effect" in sc["caveat"]
    js = (Path(__file__).resolve().parents[2] / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "sc.caveat" in js
