"""DH-4 (plan item 2; gap G167, S17 of register D85): the setup grade of each BUY - five fixed checks, A+ / B / WATCH,
INCOMPLETE on a list-wide data outage; display only (it never changes a label, block, order, count or the paper
ledger); the paper ledger's BUY orders and fills carry the grade tag; the ticket-halving mirror. SYNTHETIC data only.
"""
from __future__ import annotations

import copy
import json

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import case_against as ca
from decision import ledger as led
from decision import setup_grade as sg
from decision import todays_list as tl

ASOF = "2026-12-04"
TREND_OK = {"state": "NEUTRAL", "close": 120.0, "sma200": 100.0, "months": 30, "n": 700}
SECTOR = {"UP": {"state": "UP"}, "FLAT": {"state": "FLAT"}, "FALLING": {"state": "FALLING"},
          "SHORT": {"state": "SHORT_HISTORY", "reason": "short history (40 of 70)"}}


def checks(applied=(), skipped=(), trend=TREND_OK, outages=None, numbers=None):
    return {"trend": trend, "case_against": {"applied": list(applied),
                                             "skipped": [{"code": c, "check": ca.CHECK_OF[c], "reason": "r"}
                                                         for c in skipped]},
            "numbers": numbers or {}, "outages": outages or {}}


def row(sector="UP"):
    return {"symbol": "SYNA", "sector": "Capital Goods", "sector_trend": SECTOR[sector] if sector else None}


# ---------------------------------------------------------------- the spec's named tests (plan 13.5, G167)
def test_all_pass_is_a_plus():
    g = sg.grade(row("UP"), checks())
    assert g["grade"] == "A+" and g["weak"] == [] and g["missing"] == [] and g["display_only"] is True
    assert list(g["checks"]) == list(sg.CHECKS) and [c["check"] for c in g["checks"].values()] == [1, 2, 3, 4, 5]
    assert sg.grade(row("FLAT"), checks())["grade"] == "A+"          # FLAT is never 'against'


def test_one_weak_is_b():
    assert sg.grade(row("FALLING"), checks())["grade"] == "B"                    # (2) sector against
    g = sg.grade(row("UP"), checks(applied=["STRETCHED"]))                       # (3) stretched
    assert g["grade"] == "B" and g["weak"] == ["stretch"]
    assert sg.grade(row("UP"), checks(applied=["RESULTS_SOON"]))["weak"] == ["results"]
    assert sg.grade(row("UP"), checks(applied=["HIGH_VOLATILITY"]))["weak"] == ["volatility"]
    down = dict(TREND_OK, state="LONG_DOWNTREND")
    assert sg.grade(row("UP"), checks(trend=down))["weak"] == ["trend"]
    below = dict(TREND_OK, close=99.0)                                           # close below the 200-day average
    assert sg.grade(row("UP"), checks(trend=below))["weak"] == ["trend"]
    # lines that are not grade checks (red flag, regime, news, crowding, momentum-only) change nothing
    assert sg.grade(row("UP"), checks(applied=["EXPERT_SELL", "REGIME_NEAR", "NEGATIVE_NEWS",
                                               "SECTOR_CROWDED", "MOMENTUM_ONLY"]))["grade"] == "A+"


def test_two_weak_is_watch():
    g = sg.grade(row("FALLING"), checks(applied=["HIGH_VOLATILITY"]))
    assert g["grade"] == "WATCH" and g["weak"] == ["sector", "volatility"]
    assert "WATCH" in g["text"] and "no quantity" in g["text"]


def test_missing_counts_as_weak():
    g = sg.grade(row("SHORT"), checks())                         # a stock-level missing sector trend, no outage
    assert g["grade"] == "B" and g["missing"] == ["sector"] and g["incomplete"] == []
    assert g["checks"]["sector"]["reason"] == "short history (40 of 70)"
    g2 = sg.grade(row("UP"), checks(skipped=["STRETCHED"], trend={"skip": "short history"}))
    assert g2["grade"] == "WATCH" and g2["missing"] == ["trend", "stretch"]
    assert sg.grade(row(None), checks())["missing"] == ["sector"]


def test_outage_gives_incomplete_not_watch():
    """D85 choice 2: a check MISSING because its source is down for the WHOLE list -> INCOMPLETE, never WATCH."""
    out = sg.outages(ctx={"stats": {"atr_cut_pct": 4.0}, "events": None, "events_note": "no record",
                          "next_sessions": ["d"] * 5}, sector_trends=None)
    assert set(out) == {"sector", "results"}
    g = sg.grade(row("SHORT"), checks(skipped=["RESULTS_SOON"], outages=out))
    assert g["grade"] == "INCOMPLETE" and g["incomplete"] == ["sector", "results"]
    assert g["text"] == "INCOMPLETE - sector, results date data missing"
    # the same two MISSING checks without an outage would be WATCH
    assert sg.grade(row("SHORT"), checks(skipped=["RESULTS_SOON"]))["grade"] == "WATCH"
    # every sector without a usable trend is an outage too; one usable sector is not
    tr = {"sectors": {"A": {"state": "NO_DATA"}, "B": {"state": "SHORT_HISTORY"}}}
    assert "sector" in sg.outages(ctx={"stats": {"atr_cut_pct": 1.0}, "events": {}, "next_sessions": ["d"] * 5},
                                  sector_trends=tr)
    tr["sectors"]["C"] = {"state": "FLAT"}
    assert sg.outages(ctx={"stats": {"atr_cut_pct": 1.0}, "events": {}, "next_sessions": ["d"] * 5},
                      sector_trends=tr) == {}
    # a case-against context fault: checks 1, 3, 4, 5 are an outage for every row
    assert set(sg.outages(ctx=None, sector_trends=tr, ctx_fault=True)) == {"trend", "stretch", "results", "volatility"}
    # no universe ATR cut-off -> the volatility check is out for the list
    assert sg.outages(ctx={"stats": {"atr_cut_pct": None, "atr_reason": "too few"}, "events": {},
                           "next_sessions": ["d"] * 5}, sector_trends=tr) == {"volatility": "too few"}


def test_grade_reads_each_checks_own_result_not_the_two_line_display_list():
    r = {"symbol": "SYNA", "sector": "Capital Goods", "close": 1000.0, "close_asof": ASOF, "stop_reference": 820.0,
         "label": "BUY", "sector_trend": {"state": "UP"}}
    st = {"asof": ASOF, "source": "s", "atr_cut_pct": 4.0, "atr_n": 40, "atr_reason": None,
          "symbols": {"SYNA": {"stretch": {"pct": 14.2, "p95": 11.0, "sma50": 875.6, "n": 1200, "from": "2022-01-03"},
                               "atr": {"atr": 60.0, "pct": 6.0, "close": 1000.0}, "trend": TREND_OK}}}
    c = {"asof": ASOF, "red_flags": {"SYNA": [{"type": "AUDITOR_RESIGNED", "level": "SUSPECTED"}]}, "stock_news": {},
         "news_overall": "READ", "edition": ASOF, "events": {}, "next_sessions": ["d1", "d2", "d3", "d4", "d5"],
         "regime": {}, "sector_counts": {}, "watchlist": {}, "stats": st, "stop_pct": 18.0}
    d = ca.case_against_detail(r, c)
    assert [x["code"] for x in d["lines"]] == ["RED_FLAG", "STRETCHED"]        # HIGH_VOLATILITY cut by the cap
    assert "HIGH_VOLATILITY" in d["applied"]
    g = sg.grade(r, sg.inputs(r, d, c, sg.outages(ctx=c, sector_trends={"sectors": {"x": {"state": "UP"}}})))
    assert g["grade"] == "WATCH" and g["weak"] == ["stretch", "volatility"]
    assert g["checks"]["volatility"]["pct"] == 6.0 and g["checks"]["volatility"]["cut"] == 4.0


# ---------------------------------------------------------------- Today's list: display only
@pytest.fixture(scope="module")
def base(tmp_path_factory):
    import datetime as dt
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e = H.env(tmp_path_factory.mktemp("dh4_env"), now=now)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert doc["todays_list"]["buy"], "the fixture needs BUY rows"
    return doc


def _kw(base):
    t = base["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    return dict(mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
                themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict())


def test_every_buy_row_is_graded_and_the_doc_passes(base):
    t = base["todays_list"]
    assert all(r["setup_grade"]["grade"] in sg.GRADES for r in t["buy"])
    # D198 (7): a stock that only a point against took off keeps its grade (its paper order carries it); no other WATCH row has one
    assert all(("setup_grade" in r) == bool(r.get("not_good_enough")) for r in t["watch"]) and any("setup_grade" in r for r in t["watch"])
    assert t["rules"]["setup_grade"] == sg.RULE and t["setup_grade_config"]["halve_b_on_tickets"] is False
    assert V.validate(base, "2.1") == []


def test_grade_changes_nothing_else(base, monkeypatch):
    """The grade never removes, reorders or resizes a BUY row and never changes a count, a label or a block: the list
    built with every row forced to WATCH equals the normal list apart from the grade itself."""
    kw = _kw(base)
    plain = tl.build(base, **kw)
    monkeypatch.setattr(tl.setup_grade, "grade", lambda r, c: dict(sg.fault("x"), grade="WATCH", fault=False))
    forced = tl.build(base, **kw)

    def view(x):
        return [{k: v for k, v in r.items() if k != "setup_grade"} for r in x["buy"] + x["watch"]]
    assert view(plain) == view(forced)
    assert plain["counts"] == forced["counts"] and plain["buy_status"] == forced["buy_status"]
    assert all(r["label"] == "BUY" for r in forced["buy"])
    assert not any(k in json.dumps(plain["buy"]) for k in ('"quantity"', '"qty"'))


def test_a_fault_in_grading_gives_incomplete_and_never_stops_the_list(base, monkeypatch, capsys):
    kw = _kw(base)

    def boom(*a, **k):
        raise RuntimeError("bad input")
    monkeypatch.setattr(tl.setup_grade, "grade", boom)
    new = tl.build(base, **kw)
    assert new["buy"] and all(r["setup_grade"]["grade"] == "INCOMPLETE" and r["setup_grade"]["fault"] is True
                              for r in new["buy"])
    assert "setup grade failed" in capsys.readouterr().out
    doc = copy.deepcopy(base)
    doc["todays_list"] = new
    assert V.validate(doc, "2.1") == []


def test_a_case_against_context_fault_gives_incomplete_on_every_row(base, monkeypatch):
    kw = _kw(base)

    def boom(*a, **k):
        raise RuntimeError("bad input")
    monkeypatch.setattr(tl.case_against, "context", boom)
    new = tl.build(base, **kw)
    assert all(r["setup_grade"]["grade"] == "INCOMPLETE" and "stretch" in r["setup_grade"]["incomplete"]
               for r in new["buy"])
    doc = copy.deepcopy(base)
    doc["todays_list"] = new
    assert V.validate(doc, "2.1") == []


def test_validator_re_derives_the_grade(base):
    def tamper(fn):
        d = copy.deepcopy(base)
        fn(d["todays_list"]["buy"][0])
        d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
        st = d["pipeline_status"]["sources"].get("todays_list")
        if isinstance(st, dict) and "list_hash" in st:
            st["list_hash"] = d["todays_list"]["list_hash"]
        return " ".join(V.validate(d, "2.1"))

    def other_grade(r):
        g = r["setup_grade"]
        g["grade"] = "A+" if g["grade"] != "A+" else "WATCH"
    assert "setup_grade" in tamper(other_grade)

    def sector_flip(r):
        r["setup_grade"]["checks"]["sector"]["state"] = "WEAK" if r["setup_grade"]["checks"]["sector"]["state"] != "WEAK" \
            else "PASS"
    assert "setup_grade" in tamper(sector_flip)
    assert "setup_grade" in tamper(lambda r: r["setup_grade"].__setitem__("quantity", 10))
    assert "setup_grade" in tamper(lambda r: r["setup_grade"]["checks"].pop("results"))
    assert "setup_grade" in tamper(lambda r: r.pop("setup_grade"))            # rules.setup_grade -> every row


def test_sample_rows_show_every_grade():
    s = json.loads((H.ENGINE.parent / "website" / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    grades = {r["setup_grade"]["grade"] for r in s["todays_list"]["buy"] + s["todays_list"]["watch"] if "setup_grade" in r}
    assert grades == {"A+", "B", "WATCH", "INCOMPLETE"}
    assert V.validate(s) == []


# ---------------------------------------------------------------- paper ledger: the grade tag (additive)
def test_ledger_tag_on_orders_and_fills_and_old_rows_stay_valid(tmp_path):
    from decision import pipeline
    L = led.Ledger(tmp_path)
    old = {"event": "ORDER", "order_id": "2026-11-27:BUY:SYNA", "side": "BUY", "symbol": "SYNA", "rule": "D21",
           "reason": "r", "signal_date": "2026-11-27", "execute_date": "2026-11-30", "value_inr": 50000.0,
           "fraction": None, "sector": "S"}
    L.append([old])                                       # a line written before DH-4: no tag
    new = {**old, "order_id": "2026-12-04:BUY:SYNB", "symbol": "SYNB", "signal_date": "2026-12-04",
           "execute_date": "2026-12-07"}
    sell = {**old, "order_id": "2026-12-04:SELL:SYNA", "side": "SELL", "signal_date": "2026-12-04"}
    events = [new, sell]
    doc = {"todays_list": {"buy": [{"symbol": "SYNB", "setup_grade": sg.grade(row("FALLING"), checks())}]}}
    status = {"paper_ledger": {"events": 3, "head_sha": "x"}}
    side = {led.ANCHOR: {"events": 3, "head_sha": "x"}}
    pipeline._tag_grade_orders(doc, events, L, side, status)
    assert new["setup_grade"] == {"grade": "B", "weak": ["sector"], "missing": [], "incomplete": []}
    assert "setup_grade" not in sell                      # only BUY orders
    assert {k: v for k, v in new.items() if k != "setup_grade"} == {**old, "order_id": "2026-12-04:BUY:SYNB",
                                                                      "symbol": "SYNB", "signal_date": "2026-12-04",
                                                                      "execute_date": "2026-12-07"}
    after = L.anchor_after(events)
    assert side[led.ANCHOR]["head_sha"] == after["head_sha"] and status["paper_ledger"]["events"] == 3
    L.append(events)
    again = led.Ledger(tmp_path)                          # the old untagged line and the tagged one both load
    assert len(again.events) == 3 and "setup_grade" not in again.events[0]
    # the FILL copies the tag; the replay keeps it on the position and the closed lot
    fill = {"event": "FILL", "order_id": new["order_id"], "symbol": "SYNB", "side": "BUY", "date": "2026-12-07",
            "raw_open": 100.0, "adj_open": 100.0, "value_inr": 50000.0, "cost_inr": 60.0, "fraction": 1.0,
            "setup_grade": new["setup_grade"]}
    out = {"event": "FILL", "order_id": "2026-12-11:SELL:SYNB", "symbol": "SYNB", "side": "SELL",
           "date": "2026-12-14", "raw_open": 110.0, "adj_open": 110.0, "value_inr": 55000.0, "cost_inr": 80.0,
           "fraction": 1.0}
    st = led.replay([fill, out], 1_000_000.0)
    assert st["closed"][0]["setup_grade"]["grade"] == "B"
    split = sg.ledger_split(st)
    b = split["grades"]["B"]
    assert b["trades"] == 1 and b["too_few_trades"] is True and b["win_rate"] == 1.0
    assert b["avg_net_return_pct"] == pytest.approx(100 * ((55000 - 80) / (50000 + 60) - 1), abs=1e-4)


def test_process_fills_copies_the_order_tag_onto_the_buy_fill():
    import inspect
    from decision import rules
    src = inspect.getsource(rules.process_fills)
    assert '"setup_grade": o["setup_grade"]' in src and 'o["side"] == "BUY"' in src


def test_a_fault_while_tagging_takes_every_tag_off(tmp_path):
    from decision import pipeline

    class Broken:
        def anchor_after(self, ev):
            raise RuntimeError("x")
    ev = [{"event": "ORDER", "side": "BUY", "symbol": "SYNB", "order_id": "o"}]
    doc = {"todays_list": {"buy": [{"symbol": "SYNB", "setup_grade": sg.grade(row("UP"), checks())}]}}
    pipeline._tag_grade_orders(doc, ev, Broken(), {}, {"paper_ledger": {}})
    assert "setup_grade" not in ev[0]


# ---------------------------------------------------------------- the published switch and the ticket mirror
def test_switch_is_off_and_published_from_model_json(tmp_path):
    cfg = sg.load_config()
    assert cfg["halve_b_on_tickets"] is False and cfg["adopt_min_closed_trades_per_grade"] == 60
    m = json.loads((H.ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    assert m["setup_grade"]["halve_b_on_tickets"] is False and "D85" in m["setup_grade"]["note"]
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"setup_grade": {"halve_b_on_tickets": "yes"}}))
    assert sg.load_config(p)["halve_b_on_tickets"] is False          # only exactly true switches it on
    assert sg.load_config(tmp_path / "missing.json")["halve_b_on_tickets"] is False


def test_ticket_quantity_mirrors_the_js_vectors():
    vec = json.loads((H.ENGINE.parent / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
    rows = [v for v in vec["risk_sizing"] if v["id"].startswith(("b_grade", "watch_grade", "incomplete_grade"))]
    assert {v["id"] for v in rows} >= {"b_grade_quantity_halved_once", "b_grade_switch_off_information_only",
                                       "watch_grade_no_quantity_when_switch_on"}
    for v in rows:
        base_q = v["expect"].get("quantity_before_grade", v["expect"]["quantity"])
        got = sg.ticket_quantity(base_q, v["input"]["setup_grade"], v["input"]["halve_b_on_tickets"])
        assert got["quantity"] == v["expect"]["quantity"] and got["grade_effect"] == v["expect"]["grade_effect"], v["id"]


def test_evidence_line_says_too_few_below_30_and_never_adopts():
    e = sg.evidence_line({"A+": {"trades": 29}, "B": {"trades": 75}, "WATCH": {"trades": 3}})
    assert e["per_grade"] == {"A+": "too few trades", "B": "enough trades to propose", "WATCH": "too few trades"}
    assert e["proposal_ready"] is False and "60+" in e["halving_line"]
    e2 = sg.evidence_line({"A+": {"trades": 60}, "B": {"trades": 61}})
    assert e2["proposal_ready"] is True and "Not adopted" in e2["halving_line"]
