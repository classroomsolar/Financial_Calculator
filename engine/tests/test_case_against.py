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
    assert codes(full) == ["RED_FLAG", "STRETCHED", "HIGH_VOLATILITY", "REGIME_NEAR", "SECTOR_CROWDED",
                           "MOMENTUM_ONLY", "NEGATIVE_NEWS"]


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


def test_case_against_never_changes_a_label_a_block_or_the_order(base):
    t = base["todays_list"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    kw = dict(mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
              themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict())
    plain = tl.build(base, **kw)
    loud = tl.build(base, case_stats=stats(sym=t["buy"][0]["symbol"], stretch=STRETCHED, atr=VOLATILE), **kw)

    def view(x):
        return [(r["symbol"], r["label"], r["blocked_by"], r.get("position"), r["reason"]) for r in x["buy"] + x["watch"]]
    assert view(plain) == view(loud)
    assert plain["counts"] == loud["counts"] and plain["buy_status"] == loud["buy_status"]
    assert codes(loud["buy"][0]["case_against"])[0] == "STRETCHED"


def test_build_attaches_the_price_lines_when_statistics_are_passed(base):
    t = base["todays_list"]
    sym = t["buy"][0]["symbol"]
    themes = {r["symbol"]: [] for r in t["buy"] + t["watch"]}
    new = tl.build(base, mode="morning", finished_ist=t["published_ist"], stock_news=base.get("stock_news"),
                   themes_by_symbol=themes, news=t["news_status"], verdict=tl.load_verdict(),
                   case_stats=stats(sym=sym, atr=VOLATILE, cut=4.0))
    r = next(x for x in new["buy"] if x["symbol"] == sym)
    assert "HIGH_VOLATILITY" in codes(r["case_against"])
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
    assert "case_against" in gl and "never" in gl["case_against"]["plain"]
    sample = json.loads((site / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    buy = sample["todays_list"]["buy"]
    assert buy and all(1 <= len(r["case_against"]) <= 2 for r in buy)


def test_a_fault_in_case_against_never_stops_the_list(base, monkeypatch, capsys):
    """Lead review (DH-1): the case against is display only - an exception inside it publishes the row without the
    optional field and a warning, never a failed list."""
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
