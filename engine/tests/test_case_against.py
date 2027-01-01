"""DH-1 (plan item 5; gap G145, S2 of register D85): the case against each BUY - one or two lines on why the pick
could go wrong. Display only: the lines never block, size or change a BUY. A check whose data is missing is
skipped (never guessed) and says why. Every line carries code, text, number and source. SYNTHETIC data only.
"""
from __future__ import annotations

import copy

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import case_against as ca
from decision import todays_list as tl

ASOF = "2026-12-04"


# ---------------------------------------------------------------- helpers
def row(sym="SYNA", sector="Capital Goods", close=1000.0, stop=820.0):
    return {"symbol": sym, "sector": sector, "close": close, "close_asof": ASOF, "stop_reference": stop,
            "label": "BUY"}


def wl(sym="SYNA", q=1.0):
    return {sym: {"symbol": sym, "components": {"quality_score": q, "momentum_pct": 0.97,
                                                "quality_source": "NSE Indices quality lists snapshot 2026-12-08",
                                                "quality_asof": "2026-12-08"}}}


def news_row(calls=(), news=()):
    return {"expert_calls": [dict(c) for c in calls], "company_news": [dict(n) for n in news]}


SELL_CALL = {"call": "SELL", "expert": "A Analyst", "firm": "Synth Sec", "paper": "FE", "page_label": "p.5",
             "date": "2026-12-04"}
NEG_NEWS = {"category": "RESULTS", "polarity": "NEGATIVE", "paper": "ET", "page_label": "p.8", "date": "2026-12-04",
            "summary": "Quarterly profit fell on higher input costs, the paper reports."}


def ctx(**kw):
    base = {"asof": ASOF, "red_flags": {}, "stock_news": {}, "news_overall": "READ", "edition": ASOF,
            "events": None, "next_sessions": None,
            "regime": {"state": "RISK_ON", "close": 25900.0, "ema200": 24000.0, "source": "NSE MCP index", "asof": ASOF},
            "sector_counts": {"Capital Goods": 1}, "watchlist": wl(), "stats": None, "stop_pct": 18.0}
    base.update(kw)
    return base


def stats(sym="SYNA", stretch=None, atr=None, cut=4.0, n=40):
    s = {}
    if stretch is not None:
        s["stretch"] = stretch
    if atr is not None:
        s["atr"] = atr
    return {"asof": ASOF, "source": "market-data store (adjusted bars)", "symbols": {sym: s},
            "atr_cut_pct": cut, "atr_n": n, "atr_reason": None}


STRETCHED = {"pct": 14.2, "p95": 11.0, "sma50": 875.6, "n": 1200, "from": "2022-01-03"}
VOLATILE = {"atr": 52.0, "pct": 5.2, "close": 1000.0}


def codes(lines):
    return [x["code"] for x in lines]


# ---------------------------------------------------------------- the spec's five tests (G145)
def test_red_flag_line_comes_first():
    c = ctx(red_flags={"SYNA": [{"type": "auditor_resignation", "level": "SUSPECTED"}]},
            stock_news={"SYNA": news_row(news=[NEG_NEWS])},
            regime={"state": "RISK_ON", "close": 24300.0, "ema200": 24000.0, "source": "x", "asof": ASOF})
    lines = ca.case_against(row(), c)
    assert lines[0]["code"] == "RED_FLAG"
    assert lines[0]["check"] == 1
    # an expert SELL call is the other half of check 1
    c2 = ctx(stock_news={"SYNA": news_row(calls=[SELL_CALL], news=[NEG_NEWS])})
    assert ca.case_against(row(), c2)[0]["code"] == "EXPERT_SELL"


def test_at_most_two_lines():
    c = ctx(red_flags={"SYNA": [{"type": "pledge_increase", "level": "SUSPECTED"}]},
            stats=stats(stretch=STRETCHED, atr=VOLATILE),
            regime={"state": "RISK_ON", "close": 24300.0, "ema200": 24000.0, "source": "x", "asof": ASOF},
            sector_counts={"Capital Goods": 4}, watchlist=wl(q=0.0),
            stock_news={"SYNA": news_row(news=[NEG_NEWS])})
    lines = ca.case_against(row(), c)
    assert codes(lines) == ["RED_FLAG", "STRETCHED"]           # the fixed order, first two that apply
    assert len(ca.case_against(row(), c, max_lines=1)) == 1
    full = ca.evaluate(row(), c)[0]
    assert [x["check"] for x in full] == sorted(x["check"] for x in full)
    assert codes(full) == ["RED_FLAG", "STRETCHED", "HIGH_VOLATILITY", "REGIME_NEAR", "NEGATIVE_NEWS",
                           "SECTOR_CROWDED", "MOMENTUM_ONLY"]


def test_missing_filings_never_guessed():
    # no results / board-meeting dates in the filings facts: check 2 is skipped with its reason, never assumed clear
    # or assumed near
    d = ca.case_against_detail(row(), ctx())
    sk = {x["code"]: x for x in d["skipped"]}
    assert "RESULTS_SOON" in sk and sk["RESULTS_SOON"]["check"] == 2 and sk["RESULTS_SOON"]["reason"]
    assert "RESULTS_SOON" not in codes(d["lines"])
    # with dated events and the session calendar it is checked: a board meeting 3 sessions ahead applies
    nxt = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
    ev = {"SYNA": [{"kind": "BOARD_MEETING", "date": "2026-12-09", "source": "NSE Board Meetings feed"}]}
    d2 = ca.case_against_detail(row(), ctx(events=ev, next_sessions=nxt))
    assert codes(d2["lines"])[0] == "RESULTS_SOON" and d2["lines"][0]["number"] == 3
    # a meeting after the 5th session does not apply; the events are there, so the check is not skipped
    ev_far = {"SYNA": [{"kind": "RESULTS", "date": "2026-12-14", "source": "NSE"}]}
    d3 = ca.case_against_detail(row(), ctx(events=ev_far, next_sessions=nxt))
    assert "RESULTS_SOON" not in codes(d3["lines"]) + [x["code"] for x in d3["skipped"]]
    # events given but no session calendar: skipped again (the 5-session window cannot be counted)
    d4 = ca.case_against_detail(row(), ctx(events=ev, next_sessions=None))
    assert "RESULTS_SOON" in [x["code"] for x in d4["skipped"]]


def test_fallback_line_always_present():
    lines = ca.case_against(row(stop=820.0), ctx())
    assert codes(lines) == ["MARKET_FALL"]
    assert lines[0]["number"] == 820.0 and "820.00" in lines[0]["text"] and "D22b" in lines[0]["text"]
    assert lines[0]["text"].startswith("Main risk: a broad market fall")
    # one check applies -> that line only, no fallback next to it
    one = ca.case_against(row(), ctx(watchlist=wl(q=0.0)))
    assert codes(one) == ["MOMENTUM_ONLY"]
    # no close -> the fallback still comes, and says the stop is not available (never a made-up number)
    nc = ca.case_against(row(close=None, stop=None), ctx())
    assert codes(nc) == ["MARKET_FALL"] and nc[0]["number"] is None and "not available" in nc[0]["text"]


def test_every_line_has_number_and_source():
    c = ctx(stats=stats(stretch=STRETCHED, atr=VOLATILE),
            regime={"state": "RISK_ON", "close": 24300.0, "ema200": 24000.0, "source": "NSE MCP index", "asof": ASOF},
            sector_counts={"Capital Goods": 3}, watchlist=wl(q=0.0),
            stock_news={"SYNA": news_row(calls=[SELL_CALL], news=[NEG_NEWS])},
            events={"SYNA": [{"kind": "RESULTS", "date": "2026-12-07", "source": "NSE"}]},
            next_sessions=["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"])
    lines = ca.evaluate(row(), c)[0] + ca.case_against(row(), ctx())
    assert len(lines) == 9
    for x in lines:
        assert set(x) >= {"code", "check", "text", "number", "source", "asof"}, x
        assert x["code"] in ca.CODES
        assert isinstance(x["number"], (int, float)) and not isinstance(x["number"], bool), x
        assert x["source"] and x["text"] and x["asof"], x


# ---------------------------------------------------------------- each check, known answers
def test_each_check_known_answer():
    near = ca.case_against(row(), ctx(regime={"state": "RISK_ON", "close": 24300.0, "ema200": 24000.0,
                                              "source": "NSE MCP index", "asof": ASOF}))
    assert codes(near) == ["REGIME_NEAR"] and near[0]["number"] == 1.25          # (24300 / 24000 - 1) x 100
    far = ca.case_against(row(), ctx())                                             # 25900 vs 24000 = 7.9% above
    assert codes(far) == ["MARKET_FALL"]
    crowd = ca.case_against(row(), ctx(sector_counts={"Capital Goods": 3}))
    assert codes(crowd) == ["SECTOR_CROWDED"] and crowd[0]["number"] == 3
    assert codes(ca.case_against(row(), ctx(sector_counts={"Capital Goods": 2}))) == ["MARKET_FALL"]
    st = ca.case_against(row(), ctx(stats=stats(stretch=STRETCHED)))
    assert codes(st) == ["STRETCHED"] and st[0]["number"] == 14.2 and "11.00%" in st[0]["text"]
    notst = dict(STRETCHED, pct=9.0)
    assert codes(ca.case_against(row(), ctx(stats=stats(stretch=notst)))) == ["MARKET_FALL"]
    vol = ca.case_against(row(), ctx(stats=stats(atr=VOLATILE, cut=4.0)))
    assert codes(vol) == ["HIGH_VOLATILITY"] and vol[0]["number"] == 5.2
    assert "180.00" in vol[0]["text"]                     # rupee distance close 1,000 - D22b stop 820 = Rs 180
    assert codes(ca.case_against(row(), ctx(stats=stats(atr=VOLATILE, cut=6.0)))) == ["MARKET_FALL"]
    neg = ca.case_against(row(), ctx(stock_news={"SYNA": news_row(news=[NEG_NEWS])}))
    assert codes(neg) == ["NEGATIVE_NEWS"] and "ET p.8 2026-12-04" in neg[0]["source"]


def test_missing_data_is_skipped_with_its_reason_never_guessed():
    d = ca.case_against_detail(row(sector=None), ctx(stock_news=None, stats=None, watchlist={},
                                                     regime={"state": "UNKNOWN", "close": None, "ema200": None}))
    sk = {x["code"] for x in d["skipped"]}
    assert sk >= {"EXPERT_SELL", "RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY", "REGIME_NEAR", "SECTOR_CROWDED",
                  "MOMENTUM_ONLY", "NEGATIVE_NEWS"}
    assert all(x["reason"] for x in d["skipped"])
    assert codes(d["lines"]) == ["MARKET_FALL"]
    # papers not read today and no item in the window: the news checks are skipped, not "clear"
    d2 = ca.case_against_detail(row(), ctx(news_overall="MISSING", stock_news={}))
    assert {"EXPERT_SELL", "NEGATIVE_NEWS"} <= {x["code"] for x in d2["skipped"]}
    # an earlier edition's negative item still counts, with its own date
    d3 = ca.case_against_detail(row(), ctx(news_overall="MISSING", stock_news={"SYNA": news_row(news=[NEG_NEWS])}))
    assert "NEGATIVE_NEWS" in codes(d3["lines"])
    # a stock whose statistics say "short history" is skipped with that reason
    d4 = ca.case_against_detail(row(), ctx(stats=stats(stretch={"skip": "short history (100 of 250 sessions)"})))
    assert any(x["code"] == "STRETCHED" and "short history" in x["reason"] for x in d4["skipped"])


# ---------------------------------------------------------------- price statistics from the store's bars
def _bars(closes, start="2021-12-06", spread=0.01):
    import datetime as dt
    d0 = dt.date.fromisoformat(start)
    out, d = [], d0
    for c in closes:
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        out.append({"date": d.isoformat(), "open": c, "high": c * (1 + spread), "low": c * (1 - spread), "close": c})
        d += dt.timedelta(days=1)
    return out


def test_price_stats_stretch_and_atr_known_answer():
    flat = [100.0] * 400
    jump = flat[:-1] + [120.0]                 # last close 20% above a flat 50-day average
    bars = {"JUMP": _bars(jump)}
    for i in range(24):                        # a universe of calm stocks (1% daily range)
        bars[f"CALM{i:02d}"] = _bars([100.0 + (j % 3) * 0.1 for j in range(400)])
    asof = bars["JUMP"][-1]["date"]
    s = ca.price_stats(bars, asof, source="SYNTHETIC store")
    j = s["symbols"]["JUMP"]
    # distance of the last close above its 50-day average: 120 / ((49 x 100 + 120) / 50) - 1 = 19.52%
    assert j["stretch"]["pct"] == pytest.approx(19.52, abs=0.01)
    assert j["stretch"]["p95"] < j["stretch"]["pct"]
    assert j["stretch"]["n"] == 351                       # 400 closes - 49 warm-up sessions
    assert s["atr_n"] == 25 and s["atr_cut_pct"] is not None
    assert j["atr"]["pct"] >= s["atr_cut_pct"]            # the jump day widens JUMP's true range
    # audit 1 (P2-4): with a trading limit the line comes from the stocks above it; the others are measured all the same
    base = ca.price_stats(bars, asof, source="SYNTHETIC store", cut_base=set(bars) - {"JUMP"})
    assert base["atr_n"] == 24 and base["atr_cut_pct"] == s["symbols"]["CALM00"]["atr"]["pct"] <= s["atr_cut_pct"]
    assert base["symbols"] == s["symbols"]
    # short history and a stale last bar are skipped with a reason, never filled in
    s2 = ca.price_stats({"NEW": _bars([100.0] * 120)}, _bars([100.0] * 120)[-1]["date"], source="x")
    assert "short history" in s2["symbols"]["NEW"]["stretch"]["skip"]
    assert s2["atr_cut_pct"] is None and s2["atr_reason"]
    s3 = ca.price_stats({"OLD": _bars([100.0] * 400)}, "2030-01-01", source="x")
    assert "no bar on 2030-01-01" in s3["symbols"]["OLD"]["stretch"]["skip"]


# ---------------------------------------------------------------- wiring in Today's list (display only)
@pytest.fixture(scope="module")
def base(tmp_path_factory):
    import datetime as dt
    now = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)
    e = H.env(tmp_path_factory.mktemp("dh1_env"), now=now)
    doc = H.run(e, now=now, mode="morning", clock=lambda: now)["doc"]
    assert doc["todays_list"]["buy"], "the fixture needs BUY rows"
    return doc


def test_every_buy_row_carries_its_case_against_and_watch_rows_do_not(base):
    t = base["todays_list"]
    for r in t["buy"]:
        assert 1 <= len(r["case_against"]) <= 2, r["symbol"]
    for r in t["watch"]:
        assert "case_against" not in r
    assert "G145" in t["rules"]["case_against"]
    assert V.validate(base, "2.1") == []


def test_only_the_six_points_change_the_list_and_only_for_the_stock_they_are_on(base):
    """D111 (display only) until BL-2; since D196 STRETCHED and HIGH_VOLATILITY take the Buy away from exactly one stock here."""
    t = base["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    kw = dict(mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
              themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict())
    plain = tl.build(base, **kw)
    loud = tl.build(base, case_stats=stats(sym=t["buy"][0]["symbol"], stretch=STRETCHED, atr=VOLATILE), **kw)

    sym = t["buy"][0]["symbol"]

    def view(x):
        return [(r["symbol"], r["label"], r["blocked_by"], r["reason"]) for r in x["buy"] + x["watch"] if r["symbol"] != sym]
    assert sorted(view(plain)) == sorted(view(loud)) and plain["buy_status"] == loud["buy_status"]
    assert sym in [r["symbol"] for r in plain["buy"]] and sym not in [r["symbol"] for r in loud["buy"]]
    off = next(r for r in loud["watch"] if r["symbol"] == sym)
    assert off["blocked_by"] == codes(off["not_good_enough"]) == ["STRETCHED", "HIGH_VOLATILITY"]


def test_build_attaches_the_price_lines_when_statistics_are_passed(base):
    t = base["todays_list"]
    sym = t["buy"][0]["symbol"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    new = tl.build(base, mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
                   themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict(),
                   case_stats=stats(sym=sym, atr=VOLATILE, cut=4.0))
    r = next(x for x in new["watch"] if x["symbol"] == sym)
    assert codes(r["not_good_enough"]) == ["HIGH_VOLATILITY"] and "D22b stop" in r["not_good_enough"][0]["text"]
    d = copy.deepcopy(base)
    d["todays_list"] = new
    assert V.validate(d, "2.1") == []


# ---------------------------------------------------------------- website (Today BUY row) and SAMPLE file
def test_today_row_renders_the_case_against_with_its_help_entry_and_the_sample_shows_it():
    import json
    site = H.ENGINE.parent / "website"
    js = (site / "assets" / "app.js").read_text(encoding="utf-8")
    assert "function tlCaseAgainst(r)" in js and "tlCaseAgainst(r)" in js.split("function tlWhyCell(r)")[1][:400]
    assert "r.case_against_skipped" in js and "tm('case_against')" in js
    gl = json.loads((site / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    assert "case_against" in gl and "take the Buy away" in gl["case_against"]["plain"]
    sample = json.loads((site / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    buy = sample["todays_list"]["buy"]
    assert buy and all(1 <= len(r["case_against"]) <= 2 for r in buy)


def test_a_fault_in_case_against_never_stops_the_list(base, monkeypatch, capsys):
    """Lead review (DH-1), D198 (3): an exception inside the case against publishes the row as a BUY without the optional
    field and a warning, never a failed list and never a blocked Buy."""
    t = base["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    kw = dict(mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
              themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict())
    plain = tl.build(base, **kw)

    def boom(*a, **k):
        raise RuntimeError("bad input")
    monkeypatch.setattr(tl.case_against, "case_against_detail", boom)
    broken = tl.build(base, **kw)
    assert [r["symbol"] for r in broken["buy"]] == [r["symbol"] for r in plain["buy"]]
    assert all("case_against" not in r for r in broken["buy"])
    assert "case_against failed" in capsys.readouterr().out
    monkeypatch.setattr(tl.case_against, "context", boom)
    assert [r["symbol"] for r in tl.build(base, **kw)["buy"]] == [r["symbol"] for r in plain["buy"]]


def _g212_doc(base, monkeypatch, fault):
    """G212: build the list (optionally with a case-against fault) and wrap it as a full doc."""
    import copy
    t = base["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    kw = dict(mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
              themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict())
    if fault:
        def boom(*a, **k):
            raise RuntimeError("bad input")
        monkeypatch.setattr(tl.case_against, fault, boom)
    return tl.build(base, **kw)


@pytest.mark.parametrize("fault", ["context", "case_against_detail"])
def test_g212_a_case_against_fault_writes_no_rule_line_and_the_gate_drops_nothing(base, monkeypatch, fault):
    """G212 (D111, D123): when the case against fails (context, or one row) the engine writes no rules.case_against
    and no BUY row field, so the validator passes the RAW doc and publish_gate has nothing to drop."""
    from run_daily import publish_gate
    new = _g212_doc(base, monkeypatch, fault)
    assert new["buy"], "the fixture needs BUY rows"
    assert "case_against" not in new["rules"]
    assert all("case_against" not in r for r in new["buy"])
    doc = copy.deepcopy(base)
    doc["todays_list"] = new
    st = (doc.get("pipeline_status") or {}).get("sources", {}).get("todays_list")
    if isinstance(st, dict) and "list_hash" in st:
        st["list_hash"] = new["list_hash"]
    assert V.validate(copy.deepcopy(doc), require_version="2.1") == []      # the RAW doc passes
    errors, lines = publish_gate(doc)                                        # second line: nothing to drop
    assert errors == [] and lines == []


def test_g212_the_normal_path_still_has_the_rule_line(base, monkeypatch):
    new = _g212_doc(base, monkeypatch, None)
    assert new["rules"]["case_against"] == tl.case_against.RULE
    assert new["buy"] and all("case_against" in r for r in new["buy"])


def test_pipeline_passes_the_store_price_statistics(tmp_path):
    """DH-1 wiring (after MB-3): the pipeline hands the store's price statistics to the list - the status says ok and
    no BUY row skips checks 3-4 for want of them. SYNTHETIC data only."""
    doc = H.run(H.env(tmp_path))["doc"]
    assert V.validate(doc, require_version="2.1") == []
    st = doc["pipeline_status"]["sources"]["case_against_stats"]
    assert st["status"] == "ok", st
    for r in (doc.get("todays_list") or {}).get("buy") or []:
        assert not any("were not passed" in k["reason"] for k in r.get("case_against_skipped") or []), r["symbol"]


def test_pipeline_price_statistics_fault_is_a_status_never_a_crash():
    from decision import pipeline

    class PS:
        def adj(self, sym):
            raise OSError("store unreadable")
    status = {}
    assert pipeline._case_stats(PS(), [{"symbol": "AAA"}], "2026-12-15", status) is None
    assert status["case_against_stats"]["status"] == "failed"


# ---------------------------------------------------------------- NR-2 / G173: check 2 with the dated filings events
NXT = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
BM_LINK = "https://nsearchives.nseindia.in/corporate/SYNA_02122026_bm.pdf"


def test_undated_board_meeting_notice_skips_check_2_with_its_reason():
    ev = {"SYNA": [{"kind": "BOARD_MEETING", "date": None, "reason": "NO_DATE_IN_TEXT", "feed_date": "2026-12-03",
                    "link": BM_LINK, "source": "NSE-RSS Board Meetings"}]}
    d = ca.case_against_detail(row(), ctx(events=ev, next_sessions=NXT))
    sk = {x["code"]: x for x in d["skipped"]}
    assert "RESULTS_SOON" in sk and "2026-12-03" in sk["RESULTS_SOON"]["reason"]
    assert "no meeting date" in sk["RESULTS_SOON"]["reason"] and "NO_DATE_IN_TEXT" in sk["RESULTS_SOON"]["reason"]
    # a dated notice of the same stock inside the window still gives the line (and then it is not skipped)
    ev["SYNA"].append({"kind": "RESULTS", "date": "2026-12-08", "source": "NSE-RSS Board Meetings"})
    d2 = ca.case_against_detail(row(), ctx(events=ev, next_sessions=NXT))
    assert codes(d2["lines"])[0] == "RESULTS_SOON" and d2["lines"][0]["number"] == 2
    assert "RESULTS_SOON" not in [x["code"] for x in d2["skipped"]]


def test_an_undated_twin_of_a_dated_notice_does_not_block_check_2():
    # NSE lists one notice twice (a PDF and an XBRL item, probe 11 Dec 2026): when a same-day notice of the stock gave
    # the date, the undated twin is that notice - check 2 is decided by the dated one
    ev = {"SYNA": [{"kind": "RESULTS", "date": "2026-12-21", "feed_date": "2026-12-03", "source": "NSE"},
                   {"kind": "BOARD_MEETING", "date": None, "reason": "NO_DATE_IN_TEXT", "feed_date": "2026-12-03",
                    "link": BM_LINK, "source": "NSE-RSS Board Meetings"}]}
    d = ca.case_against_detail(row(), ctx(events=ev, next_sessions=NXT))
    assert "RESULTS_SOON" not in codes(d["lines"]) + [x["code"] for x in d["skipped"]]


def test_a_short_events_record_is_never_read_as_clear():
    note = "the NSE board-meeting record covers 2026-12-04 only (needs 60 days); an earlier notice could be missing"
    # no notice for the stock and a record shorter than 60 days: skipped with the record's own reason
    d = ca.case_against_detail(row(), ctx(events={}, next_sessions=NXT, events_note=note))
    assert {x["code"]: x["reason"] for x in d["skipped"]}["RESULTS_SOON"] == note
    # a notice inside the window is shown even then
    ev = {"SYNA": [{"kind": "RESULTS", "date": "2026-12-09", "source": "NSE-RSS Board Meetings"}]}
    d2 = ca.case_against_detail(row(), ctx(events=ev, next_sessions=NXT, events_note=note))
    assert codes(d2["lines"])[0] == "RESULTS_SOON" and d2["lines"][0]["number"] == 3
    # no events at all (None): the reason given by the run is used
    d3 = ca.case_against_detail(row(), ctx(events=None, events_note="no runner file in the last 30 days"))
    assert {x["code"]: x["reason"] for x in d3["skipped"]}["RESULTS_SOON"] == "no runner file in the last 30 days"
    # a full record and no notice: checked and clear (neither a line nor a skip)
    d4 = ca.case_against_detail(row(), ctx(events={}, next_sessions=NXT, events_note=None))
    assert "RESULTS_SOON" not in codes(d4["lines"]) + [x["code"] for x in d4["skipped"]]


# ---- the loader (engine/decision/redfeed.py load_events) and the pipeline wiring
import datetime as _dt  # noqa: E402
import json as _json  # noqa: E402

from decision import redfeed  # noqa: E402


def _events_file(root, day, events=(), skipped=(), *, route="runner", bm_state="ok", status="OK"):
    base = root / route if route else root
    p = base / day / f"filings_{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema_version": "filings-facts-1.0", "kind": "nse_filing_facts", "date": day,
           "generated_at_ist": f"{day}T10:30:00+05:30", "mode": "runner_rss", "synthetic": False, "status": status,
           "feeds": {"Board Meetings": bm_state}, "items": [], "events": list(events),
           "events_skipped": list(skipped), "note": "SYNTHETIC test file"}
    p.write_text(_json.dumps(doc), encoding="utf-8")
    return p


def _ev(sym, meeting, feed_day, kind="RESULTS", n=1):
    return {"symbol": sym, "company": f"{sym} Limited", "kind": kind, "meeting_date": meeting, "date_text": meeting,
            "link": f"https://nsearchives.nseindia.in/corporate/{sym}_{n}_bm.pdf",
            "feed_date": f"{feed_day}T17:00:00+05:30", "source": "NSE-RSS Board Meetings",
            "summary": "Built by code from NSE's Board Meetings feed (SYNTHETIC test row)."}


NOW_EV = _dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)


def test_load_events_reads_the_runner_route_in_proof_mode_and_the_edition_in_source_mode(tmp_path):
    _events_file(tmp_path, "2026-12-07", [_ev("SYNA", "2026-12-09", "2026-12-04")])
    _events_file(tmp_path, "2026-12-07", [_ev("SYNB", "2026-12-10", "2026-12-04")], route=None)
    ev, info = redfeed.load_events(tmp_path, NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert set(ev) == {"SYNA"} and ev["SYNA"][0]["date"] == "2026-12-09" and ev["SYNA"][0]["kind"] == "RESULTS"
    assert "2026-12-04" in ev["SYNA"][0]["source"] and info["route"] == "runner/" and info["status"] == "ok"
    ev2, info2 = redfeed.load_events(tmp_path, NOW_EV, mode="source", holidays=H.HOLIDAYS)
    assert set(ev2) == {"SYNB"} and info2["route"] == "top-level"
    # no checkout, or no file in the window: None with the reason (check 2 skipped, never "clear")
    assert redfeed.load_events(None, NOW_EV, mode="proof", holidays=H.HOLIDAYS)[0] is None
    none_ev, why = redfeed.load_events(tmp_path / "nothing", NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert none_ev is None and why["note"] and why["status"] == "disabled"


def test_load_events_coverage_and_undated_notices(tmp_path):
    # 60 days of runner files (every session 2026-10-08 .. 2026-12-07; audit 1, P2-2) with one gap-free run: complete
    d = _dt.date(2026, 10, 8)
    while d <= NOW_EV.date():
        if d.weekday() < 5 and d not in H.HOLIDAYS["dates"]:
            _events_file(tmp_path, d.isoformat())
        d += _dt.timedelta(days=1)
    _events_file(tmp_path, "2026-12-04", [_ev("SYNA", "2026-12-09", "2026-12-04")],
                 [{"symbol": "SYNC", "company": "SYNC Limited", "link": "https://nsearchives.nseindia.in/corporate/c.pdf",
                   "feed_date": "2026-12-04T18:00:00+05:30", "reason": "NO_DATE_IN_TEXT"},
                  {"symbol": None, "company": "Unlisted Co", "link": "https://nsearchives.nseindia.in/corporate/u.pdf",
                   "feed_date": "2026-12-04T18:00:00+05:30", "reason": "UNRESOLVED"}])
    ev, info = redfeed.load_events(tmp_path, NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert info["complete"] is True and info["note"] is None
    assert ev["SYNC"] == [{"kind": "BOARD_MEETING", "date": None, "reason": "NO_DATE_IN_TEXT",
                           "feed_date": "2026-12-04", "link": "https://nsearchives.nseindia.in/corporate/c.pdf",
                           "source": "NSE-RSS Board Meetings"}]
    assert all(e.get("date") or e.get("reason") for es in ev.values() for e in es)
    # a session whose file has the Board Meetings feed failed breaks the record: incomplete, with the reason
    _events_file(tmp_path, "2026-12-02", bm_state="failed")
    ev2, info2 = redfeed.load_events(tmp_path, NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert info2["complete"] is False and "2026-12-03" in info2["note"] and "60 days" in info2["note"]
    # today's file missing: incomplete too
    (tmp_path / "runner" / "2026-12-07" / "filings_2026-12-07.json").unlink()
    _ev3, info3 = redfeed.load_events(tmp_path, NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert info3["complete"] is False and "2026-12-07" in info3["note"]
    # a file with a bad event row is not used (named in bad), never half-read
    _events_file(tmp_path, "2026-12-04", [dict(_ev("SYNA", "2026-12-09", "2026-12-04"), kind="AGM")])
    ev4, info4 = redfeed.load_events(tmp_path, NOW_EV, mode="proof", holidays=H.HOLIDAYS)
    assert "SYNA" not in ev4 and any("2026-12-04" in b for b in info4["bad"])


def test_case_sessions_are_the_next_five_listed_sessions():
    from decision import pipeline
    assert pipeline._case_sessions("2026-12-04", H.HOLIDAYS) == NXT
    # 24 Dec 2026 + 5 sessions runs into 2027, a year with no NSE holiday list: unknown, never guessed
    assert pipeline._case_sessions("2026-12-24", H.HOLIDAYS) is None
    assert pipeline._case_sessions("2026-12-04", {"status": "disabled", "dates": {}, "years": set()}) is None


def test_pipeline_board_meeting_3_sessions_ahead_gives_results_soon(tmp_path):
    """G173 acceptance: a Board Meetings event with a meeting date 3 sessions after the signal
    close takes the Buy away with a RESULTS_SOON line (D196); a notice without a date gives a skip with its reason."""
    base_doc = H.run(H.env(tmp_path / "a", now=NOW_EV), now=NOW_EV, clock=lambda: NOW_EV)["doc"]
    buys = [r["symbol"] for r in base_doc["todays_list"]["buy"]]
    assert len(buys) >= 2
    fdir = tmp_path / "filings"
    _events_file(fdir, "2026-12-07", [_ev(buys[0], "2026-12-09", "2026-12-04")],
                 [{"symbol": buys[1], "company": f"{buys[1]} Limited", "reason": "NO_DATE_IN_TEXT",
                   "link": "https://nsearchives.nseindia.in/corporate/x.pdf", "feed_date": "2026-12-04T18:00:00+05:30"}])
    doc = H.run(H.env(tmp_path / "b", now=NOW_EV), now=NOW_EV, clock=lambda: NOW_EV, filings_dir=fdir)["doc"]
    assert V.validate(doc, require_version="2.1") == []
    rows = {r["symbol"]: r for r in doc["todays_list"]["buy"]}
    off = next(r for r in doc["todays_list"]["watch"] if r["symbol"] == buys[0])
    line = next(x for x in off["not_good_enough"] if x["code"] == "RESULTS_SOON")
    assert line["number"] == 3 and "2026-12-09" in line["text"] and line["text"].startswith("Results")
    sk = {x["code"]: x["reason"] for x in rows[buys[1]].get("case_against_skipped") or []}
    assert "no meeting date" in sk["RESULTS_SOON"]
    st = doc["pipeline_status"]["sources"]["case_against_events"]
    assert st["status"] == "ok" and st["route"] == "top-level" and st["complete"] is False      # source mode since RU-3
    # the validator re-checks the line's number: a session count inside the 5-session window
    import copy as _copy
    bad = _copy.deepcopy(doc)
    b = next(r for r in bad["todays_list"]["watch"] if r["symbol"] == buys[0])
    next(x for x in b["not_good_enough"] if x["code"] == "RESULTS_SOON")["number"] = 9
    assert any("RESULTS_SOON 9" in e for e in V.validate(bad, require_version="2.1"))
    # every other stock: same order, labels and blocks as without the events
    assert [r["symbol"] for r in doc["todays_list"]["buy"]] == buys[1:]


def test_pipeline_events_fault_is_a_status_never_a_crash(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("checkout unreadable")
    monkeypatch.setattr(redfeed, "load_events", boom)
    doc = H.run(H.env(tmp_path, now=NOW_EV), now=NOW_EV, clock=lambda: NOW_EV, filings_dir=tmp_path / "f")["doc"]
    assert doc["todays_list"]["buy"]
    st = doc["pipeline_status"]["sources"]["case_against_events"]
    assert st["status"] == "failed" and "OSError" in st["error"]
    for r in doc["todays_list"]["buy"]:
        assert "RESULTS_SOON" in [x["code"] for x in r.get("case_against_skipped") or []]


# ---------------------------------------------------------------- DH-3 / G166: the "sector against" line (check 9)
def _trends(state="FALLING", sector="Capital Goods"):
    from decision import sector_trend as st_
    d = {"FALLING": (90.0, 99.8, 108.0), "UP": (110.0, 100.2, 92.0)}.get(state)
    v = {"state": state, "kind": "INDEX", "index": "Nifty Capital Goods", "basis": "b", "members": None,
         "close": d[0] if d else None, "average": d[1] if d else None, "average_prev": d[2] if d else None,
         "sessions": 70 if d else 12, "date": ASOF, "source": "market-data store index/ (NSE MCP get_index_history)",
         "reason": None if d else "short history (12 of 70 sessions)"}
    return {"asof": ASOF, "settings": dict(st_.SETTINGS), "sectors": {sector: v}}


def test_sector_against_line():
    lines = ca.case_against(row(), ctx(sector_trends=_trends()))
    assert codes(lines) == ["SECTOR_AGAINST"]
    x = lines[0]
    assert x["check"] == 7 and x["number"] == -9.82                     # (90 / 99.8 - 1) x 100
    assert x["text"].startswith("Sector against: Nifty Capital Goods below a falling 50-day average")
    assert "99.80" in x["text"] and "108.00" in x["text"] and x["asof"] == ASOF and x["source"]
    # DH-3b (Jay, 16 Dec 2026): check 7, after NEGATIVE_NEWS and before the concentration / model-structure notes
    two = ca.case_against(row(), ctx(sector_trends=_trends(), watchlist=wl(q=0.0),
                                     stock_news={"SYNA": news_row(news=[NEG_NEWS])}))
    assert codes(two) == ["NEGATIVE_NEWS", "SECTOR_AGAINST"]
    # an UP sector gives no line; short history / no trends -> skipped with the reason, never "clear"
    assert codes(ca.case_against(row(), ctx(sector_trends=_trends("UP")))) == ["MARKET_FALL"]
    d = ca.case_against_detail(row(), ctx(sector_trends=_trends("SHORT_HISTORY")))
    sk = {k["code"]: k for k in d["skipped"]}
    assert "short history" in sk["SECTOR_AGAINST"]["reason"] and sk["SECTOR_AGAINST"]["check"] == 7
    d2 = ca.case_against_detail(row(), ctx())
    assert any(k["code"] == "SECTOR_AGAINST" and k["reason"] for k in d2["skipped"])
    d3 = ca.case_against_detail(row(sector="Unknown"), ctx(sector_trends=_trends()))
    assert any(k["code"] == "SECTOR_AGAINST" and "Unknown" in k["reason"] for k in d3["skipped"])


# ---------------------------------------------------------------- DH-3b: the new fixed order of checks 6-9 (Jay, 16 Dec 2026)
def test_checks_6_to_9_new_order_stock_and_sector_facts_before_concentration_notes():
    """Checks 6-9 all fire on one BUY row: the two lines shown are NEGATIVE_NEWS then SECTOR_AGAINST (on main before
    DH-3b they were SECTOR_CROWDED then MOMENTUM_ONLY). Display only: the order of lines, nothing else."""
    c = ctx(sector_trends=_trends(), sector_counts={"Capital Goods": 3}, watchlist=wl(q=0.0),
            stock_news={"SYNA": news_row(news=[NEG_NEWS])})
    lines = ca.case_against(row(), c)
    assert codes(lines) == ["NEGATIVE_NEWS", "SECTOR_AGAINST"]
    assert [x["check"] for x in lines] == [6, 7]
    full = ca.evaluate(row(), c)[0]
    assert [(x["code"], x["check"]) for x in full] == [("NEGATIVE_NEWS", 6), ("SECTOR_AGAINST", 7),
                                                       ("SECTOR_CROWDED", 8), ("MOMENTUM_ONLY", 9)]
    # checks 1-5 keep their numbers; the fallback stays 0
    assert {k: ca.CHECK_OF[k] for k in ("RED_FLAG", "EXPERT_SELL", "RESULTS_SOON", "STRETCHED", "HIGH_VOLATILITY",
                                        "REGIME_NEAR", "MARKET_FALL")} == {
        "RED_FLAG": 1, "EXPERT_SELL": 1, "RESULTS_SOON": 2, "STRETCHED": 3, "HIGH_VOLATILITY": 4, "REGIME_NEAR": 5,
        "MARKET_FALL": 0}
    # the skipped entries carry the new numbers too
    sk = {k["code"]: k["check"] for k in ca.case_against_detail(row(), ctx(stock_news=None, watchlist={},
                                                                           news_overall="MISSING"))["skipped"]}
    assert sk["NEGATIVE_NEWS"] == 6 and sk["SECTOR_AGAINST"] == 7 and sk["MOMENTUM_ONLY"] == 9


def test_rule_glossary_and_contract_describe_nine_checks_in_the_new_order():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for text in (ca.RULE, json.loads((root / "website/data/glossary.json").read_text(encoding="utf-8"))
                 ["terms"]["case_against"]["definition"]):
        assert "nine checks" in text, text[:80]
        i = [text.index(f"({n})") for n in range(1, 10)]
        assert i == sorted(i)
        assert text.index("negative news") < text.index("sector against") < text.index("one sector") \
            < text.index("momentum")
    con = json.loads((root / "website/data/contract_latest_2_1.json").read_text(encoding="utf-8"))
    assert "6 = NEGATIVE_NEWS" in json.dumps(con)


def test_sector_against_follows_the_bank_sub_map_and_the_rows_own_sector_trend():
    """DH-3b (G181): check 7 reads the stock's own view (bank sub-map by symbol), and the row's published sector_trend
    when present, so the line and the row's tag can never disagree."""
    from decision import sector_trend as st_
    fs = _trends("UP", sector="Financial Services")
    psu = dict(_trends("FALLING")["sectors"]["Capital Goods"], index="Nifty PSU Bank")
    tr = dict(fs, groups={"Financial Services / Public Sector Bank": psu},
              symbol_group={"SBIN": "Financial Services / Public Sector Bank"})
    lines = ca.case_against(row("SBIN", "Financial Services"), ctx(sector_trends=tr, watchlist=wl("SBIN")))
    assert codes(lines) == ["SECTOR_AGAINST"] and "Nifty PSU Bank" in lines[0]["text"]
    # a non-bank Financial Services row reads the Financial Services index (UP: no line)
    assert codes(ca.case_against(row("BAJFINANCE", "Financial Services"),
                                 ctx(sector_trends=tr, watchlist=wl("BAJFINANCE")))) == ["MARKET_FALL"]
    # the row's own published view wins (todays_list attaches it before the case against is built)
    r = dict(row("SBIN", "Financial Services"), sector_trend=st_.row_view("Financial Services", fs))
    assert codes(ca.case_against(r, ctx(sector_trends=tr, watchlist=wl("SBIN")))) == ["MARKET_FALL"]


# ---------------------------------------------------------------- Q1 audit (17 Dec 2026): the G001 cut and the ATR window
def test_atr_check_starts_after_an_unadjusted_demerger():
    """Check 4's ATR(14) never spans an unadjusted demerger / CA residual (G001): it starts on prices.series_cut, with
    fewer than 15 bars after the cut it is skipped ({"skip": reason}, the module's convention -> HIGH_VOLATILITY in
    skipped) with a SERIES_REVIEW reason naming the date; and only the last prices.ATR_WINDOW bars are checked (one
    helper with order_helper_data, never a second copy of the rule)."""
    import inspect
    from decision import prices
    calm = [100.0 + (j % 3) * 0.1 for j in range(400)]
    fell = calm[:395] + [x * 0.6 for x in calm[395:]]         # the demerger 5 sessions before the signal close
    bars = {"DEM": _bars(fell)}
    for i in range(24):
        bars[f"CALM{i:02d}"] = _bars(calm)
    asof = bars["DEM"][-1]["date"]
    cut = bars["DEM"][395]["date"]
    before = ca.price_stats(bars, asof, source="x")
    assert "atr" in before["symbols"]["DEM"]["atr"]                      # without the cut: the 40% ex-date range counts
    s = ca.price_stats(bars, asof, source="x", cuts={"DEM": cut})
    sk = s["symbols"]["DEM"]["atr"]["skip"]
    assert "SERIES_REVIEW" in sk and cut in sk, sk
    assert s["atr_n"] == 24                                   # the other stocks are unchanged
    skipped = []
    ca._check4("DEM", row("DEM"), ctx(stats=s), [], skipped)
    assert skipped and skipped[0]["code"] == "HIGH_VOLATILITY" and cut in skipped[0]["reason"]
    # enough bars after the cut: the ATR is worked out from them only (no 40-point ex-date range)
    fell2 = calm[:200] + [x * 0.6 for x in calm[200:]]
    b2 = _bars(fell2)
    s2 = ca.price_stats({"DEM": b2}, b2[-1]["date"], source="x", cuts={"DEM": b2[200]["date"]})
    whole = ca.price_stats({"DEM": b2[200:]}, b2[-1]["date"], source="x")
    assert s2["symbols"]["DEM"]["atr"] == whole["symbols"]["DEM"]["atr"]
    # a bad high older than the ATR window no longer removes the ATR; one inside it still does
    old = _bars(calm)
    old[5]["high"] = None
    assert "atr" in ca.price_stats({"X": old}, old[-1]["date"], source="x")["symbols"]["X"]["atr"]
    new = _bars(calm)
    new[-prices.ATR_WINDOW]["high"] = None
    assert "skip" in ca.price_stats({"X": new}, new[-1]["date"], source="x")["symbols"]["X"]["atr"]
    assert "prices.atr_window(" in inspect.getsource(ca.price_stats)


def test_pipeline_passes_the_series_cut_to_the_price_statistics():
    import inspect
    from decision import pipeline
    src = inspect.getsource(pipeline._case_stats)
    assert "series_cut(" in src and "cuts=" in src


@pytest.mark.parametrize("fault,reason", [("context", "CONTEXT_FAILED"), ("case_against_detail", "ROW_FAILED")])
def test_g221_a_fault_writes_the_skip_note_and_the_validator_passes(base, monkeypatch, fault, reason):
    """G221 (Jay's yes, 17 Dec 2026): a faulted case-against step names itself in todays_list.case_against_fault
    (reason, class name only, the rows not checked, the fixed note); the raw doc still passes the validator."""
    import copy
    new = _g212_doc(base, monkeypatch, fault)
    f = new["case_against_fault"]
    assert f["reason"] == reason and f["error"] == "RuntimeError" and "bad input" not in str(f)
    assert sorted(f["symbols"]) == sorted(r["symbol"] for r in new["buy"])
    assert f["note"] == tl.CASE_AGAINST_FAULT_NOTE[reason] and "not checked today" in f["note"]
    doc = copy.deepcopy(base)
    doc["todays_list"] = new
    st = (doc.get("pipeline_status") or {}).get("sources", {}).get("todays_list")
    if isinstance(st, dict) and "list_hash" in st:
        st["list_hash"] = new["list_hash"]
    assert V.validate(copy.deepcopy(doc), require_version="2.1") == []
    bad = copy.deepcopy(doc)
    bad["todays_list"]["case_against_fault"]["error"] = "RuntimeError: /home/runner/work/x"
    assert any("case_against_fault" in e for e in V.validate(bad, require_version="2.1"))
    bad = copy.deepcopy(doc)
    bad["todays_list"]["case_against_fault"]["reason"] = "OTHER"
    assert any("case_against_fault" in e for e in V.validate(bad, require_version="2.1"))


def test_g221_the_normal_path_has_no_skip_note(base, monkeypatch):
    assert "case_against_fault" not in _g212_doc(base, monkeypatch, None)


def test_g221_a_note_on_a_checked_row_fails(base, monkeypatch):
    import copy
    new = _g212_doc(base, monkeypatch, None)
    assert new["buy"]
    new["case_against_fault"] = tl.case_against_fault("ROW_FAILED", "RuntimeError", [new["buy"][0]["symbol"]])
    doc = copy.deepcopy(base)
    doc["todays_list"] = new
    assert any("has case_against lines" in e for e in V.validate(doc, require_version="2.1"))


# ---------------------------------------------------------------- G225 (DH-4): check 3 starts after the series cut
def test_stretch_check_starts_after_an_unadjusted_demerger_and_says_so_when_short():
    """Check 3 (STRETCHED) reads the 50-day average and its history only after prices.series_cut, exactly as check 4
    does (#152): with enough bars after the cut its numbers equal a series that starts on the cut; with too few it is
    skipped with a SERIES_REVIEW reason naming the date - never read across the demerger."""
    calm = [100.0 + (j % 3) * 0.1 for j in range(700)]
    fell = calm[:300] + [x * 0.6 for x in calm[300:]]
    b = _bars(fell)
    cut, asof = b[300]["date"], b[-1]["date"]
    with_cut = ca.price_stats({"DEM": b}, asof, source="x", cuts={"DEM": cut})["symbols"]["DEM"]
    alone = ca.price_stats({"DEM": b[300:]}, asof, source="x")["symbols"]["DEM"]
    assert with_cut["stretch"] == alone["stretch"] and with_cut["stretch"]["from"] >= cut
    across = ca.price_stats({"DEM": b}, asof, source="x")["symbols"]["DEM"]["stretch"]
    assert across["from"] < cut                                   # without the cut the history spans the demerger
    short = ca.price_stats({"DEM": b[:400]}, b[399]["date"], source="x", cuts={"DEM": cut})["symbols"]["DEM"]
    assert "SERIES_REVIEW" in short["stretch"]["skip"] and cut in short["stretch"]["skip"]
    skipped = []
    ca._check3("DEM", ctx(stats={"asof": asof, "source": "x", "symbols": {"DEM": short}, "atr_cut_pct": None}), [],
               skipped)
    assert skipped and skipped[0]["code"] == "STRETCHED" and cut in skipped[0]["reason"]
    # the grade's trend check (1) starts there too
    assert "SERIES_REVIEW" in short["trend"]["skip"]
