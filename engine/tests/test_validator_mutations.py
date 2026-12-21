"""Audit 02 (22 Dec 2026): 116 deliberate corruptions of two real lists. A corruption that would be published is a hole
in the last safety check, so each one must end in one of three ways:

  STOP        the validator refuses it and the publish gate can not help: nothing is published (wrong action, price,
              rank, stop, rule, private data, a number no browser can read);
  a field     the validator refuses it and the publish gate (run_daily.publish_gate) drops or restores only that
              display field: the list is still published and passes the full validator;
  CAN_NOT     nothing in the file contradicts it, so the validator can not see it: the reason is written here.

Fixtures: the evening list of 21 Dec 2026 and a weekly list on the close of 18 Dec 2026 built by the auditor from the
real store (public data; long lists shortened). Their rules, tax rates and verdict are refreshed from today's config
files first, so a reviewed config change never breaks this test."""
from __future__ import annotations

import copy
import gzip
import json
from pathlib import Path

import pytest

import decision_helpers as H
import costs_tax
import run_daily
import validate_latest_json as V
from decision import latest21, live_quotes
from decision import todays_list as tl

FIX = Path(__file__).resolve().parent / "fixtures" / "validator_mutations"
STOP, CAN_NOT = "STOP", "CAN_NOT"


def _load(name):
    d = json.loads(gzip.decompress((FIX / f"{name}.json.gz").read_bytes()))
    d["sell_rules"] = latest21.sell_rules(H.MODEL)
    nxt = d["tax_constants"]["values"]["nse_tick_size"].get("resolved_for")
    d["tax_constants"] = latest21.tax_constants_for(d["data_asof"], costs_tax.load_constants(), order_day=nxt)
    t = d["todays_list"]
    t["honesty"] = tl.honesty_block(tl.load_verdict())
    t["list_hash"] = tl.recompute_hash(t)
    return d


@pytest.fixture(scope="module")
def docs():
    return {k: _load(n) for k, n in (("live", "evening_2026-12-21"), ("week", "weekly_2026-12-18"))}


def W(d, s): return next(w for w in d["watchlist"] if w["symbol"] == s)
def rk(d, n): return next(w for w in d["watchlist"] if w["rank"] == n)
def TL(d): return d["todays_list"]
def B(d): return TL(d)["buy"][0]
def row(d, s): return next(r for r in TL(d)["buy"] + TL(d)["watch"] if r["symbol"] == s)
def SRC(d): return d["pipeline_status"]["sources"]
def setp(d, sym, **kw): W(d, sym)["components"]["price"].update(kw)
def price1(d, v): setp(d, rk(d, 1)["symbol"], close=v); rebuild(d)
def note(d, s): TL(d)["note"] = s


def rebuild(d):
    """The list built again on the corrupted sections by the real builder (a wrong engine is consistent with itself)."""
    t = TL(d)
    d["todays_list"] = tl.build(d, mode=t["built_by_mode"], finished_ist=t["published_ist"], stock_news=d.get("stock_news"),
                                themes_by_symbol={}, news=t["news_status"], verdict=tl.load_verdict())


M = []                      # (name, base, corruption, outcome, why it can not be seen)


def m(name, outcome=STOP, base="live", why=None):
    assert (outcome == CAN_NOT) == bool(why)

    def deco(f):
        M.append((name, base, f, outcome, why))
        return f
    return deco


# ================================================================ 02-1: the hard rules, derived again
@m("BUY label on a stock below its own 200-EMA")
def _(d): W(d, "BAJAJ-AUTO").update(decision="BUY", reasons=[]); rebuild(d)
@m("top_n raised to 200 (list not rebuilt)")
def _(d): d["model"]["top_n"] = 200
@m("regime RISK_ON with the NIFTY close below its 200-EMA")
def _(d): d["regime"]["close"] = 20000.0; rebuild(d)
@m("regime one session old")
def _(d): d["regime"]["asof"] = "2026-12-18"
@m("regime state missing")
def _(d): d["regime"].pop("state")
@m("regime from 3 sessions (a 200-EMA is not possible)")
def _(d): d["regime"]["sessions"] = 3
@m("is_stale false while the data is older than expected")
def _(d): d["freshness"].update(expected_session="2026-12-22")
@m("is_stale deleted")
def _(d): d["freshness"].pop("is_stale")
@m("whole file three weeks old under a new publish time")
def _(d):
    s = json.dumps({k: v for k, v in d.items() if k != "generated_at_ist"}).replace("2026-12-21", "2026-11-30")
    g = d["generated_at_ist"]
    d.clear()
    d.update(json.loads(s), generated_at_ist=g)
    d["actions_valid_from"].update(session_date="2026-12-01", planned_session="2026-12-01",
                                   open_ist="2026-12-01T09:15:00+05:30", run_finished_ist="2026-11-30T19:23:02+05:30")
    TL(d).update(valid_from="2026-12-01")
@m("generated_at_ist in 2020")
def _(d): d["generated_at_ist"] = "2020-01-01T10:00:00+05:30"
@m("market_data_store status entry missing")
def _(d): SRC(d).pop("market_data_store")
@m("coverage 100 of 500 with status ok")
def _(d): SRC(d)["market_data_store"].update(coverage_symbols=100, coverage_share=0.2); rebuild(d)
@m("paused without its reason")
def _(d): d["paused"] = True
@m("red flag without level")
def _(d): d["red_flags"][0].pop("level")
@m("red flag on the rank-1 stock, BUY label kept")
def _(d): d["red_flags"].append(dict(d["red_flags"][0], symbol=rk(d, 1)["symbol"]))
@m("red flag with no evidence")
def _(d): d["red_flags"][0]["evidence"] = []
@m("action TRIM with rule D99")
def _(d): d["actions"].append(dict(d["actions"][0], action="TRIM", rule="D99"))
@m("action BUY on a day that is not the weekly check")
def _(d): d["actions"].append(dict(d["actions"][0], action="BUY", rule="D21", symbol=rk(d, 1)["symbol"]))
@m("real_trading_authorized true")
def _(d): d["actions"][0]["real_trading_authorized"] = True
@m('real_trading_authorized "true" as text')
def _(d): TL(d)["watch"][0]["real_trading_authorized"] = "true"
@m("real_trading_authorized missing on a list row")
def _(d): TL(d)["watch"][0].pop("real_trading_authorized")
@m("switch_on MET with a test NOT_MET")
def _(d): d["switch_on"]["status"] = "MET"
@m("BUY rows on a Monday close called a weekly check")
def _(d): SRC(d)["engine_mode"]["weekly_check"] = True; rebuild(d)
@m("BUY: red flag added, list kept", base="week")
def _(d): d["red_flags"].append({"symbol": B(d)["symbol"], "type": "fraud_or_forensic", "level": "SUSPECTED", "evidence": [{"source_kind": "official", "source": "x"}]})
@m("BUY: stock below its own 200-EMA", base="week")
def _(d): setp(d, B(d)["symbol"], above_ema200=False, ema200=999999.0)
@m("BUY: watchlist reason CA_RESIDUAL_REVIEW", base="week")
def _(d): W(d, B(d)["symbol"])["reasons"] = ["CA_RESIDUAL_REVIEW"]
@m("BUY: UNIVERSE_REMOVED_PENDING_REVIEW", base="week")
def _(d):
    w = W(d, B(d)["symbol"])
    w["reasons"] = ["UNIVERSE_REMOVED_PENDING_REVIEW"]
    w["flags"] = w["flags"] + ["UNIVERSE_REMOVED_PENDING_REVIEW"]
@m("BUY: quality lists stale, no_new_buys false", base="week")
def _(d): SRC(d)["quality_lists"]["status"] = "stale"
@m("BUY: paper ledger failed, no_new_buys false", base="week")
def _(d): SRC(d)["paper_ledger"]["status"] = "failed"
@m("BUY: session check blocking, no_new_buys false", base="week")
def _(d): SRC(d)["session_check"].update(status="failed", blocking=True)
@m("BUY: no official feed and no paper read (S7), no_new_buys false", base="week")
def _(d):
    SRC(d)["red_flags_official"]["status"] = "failed"
    for p in d["newspapers"]["papers"]:
        p["status"] = "FAILED"
    ns = TL(d)["news_status"]
    ns["overall"] = "MISSING"
    for s in ns["sources"]:
        if s["kind"] in ("paper", "official"):
            s.update(status="MISSING", reader_status="FAILED")
    rebuild(d)
@m("BUY: market_data_store entry missing", base="week")
def _(d): SRC(d).pop("market_data_store")
@m("BUY: regime RISK_ON but the close is below the 200-EMA", base="week")
def _(d): d["regime"]["close"] = 20000.0
@m("BUY: 20 rows in one sector", CAN_NOT, "week", "not an error: D21's 25% sector cap limits the positions bought, not the "
   "candidates shown; the list warns with SECTOR_CROWDED, and a sector name wrong in the universe file itself has "
   "nothing in latest.json to compare it with")
def _(d):
    for r in TL(d)["buy"]:
        W(d, r["symbol"])["sector"] = "Power"
    for x in d["actions"]:
        x["sector"] = W(d, x["symbol"])["sector"]
    rebuild(d)
@m("BUY: 20 rows in one sector, the actions still name the old ones", base="week")
def _(d):
    for r in TL(d)["buy"]:
        W(d, r["symbol"])["sector"] = "Power"
    rebuild(d)


def _market_hours(d):
    t = TL(d)
    t.update(status="FINAL", built_by_mode="morning", valid_reason="MARKET_HOURS", valid_from="2026-12-21")
    SRC(d)["engine_mode"]["mode"] = "morning"
    d["actions_valid_from"].update(
        reason="MARKET_HOURS", session_date="2026-12-21", planned_session="2026-12-21", open_ist="2026-12-21T09:15:00+05:30",
        run_finished_ist="2026-12-21T10:35:00+05:30", paper_orders_session=None,
        note="Signals use the close of 2026-12-18; prices have moved since - check the live price before ordering")
    for o in d["actions"]:
        o["execute_at"] = "today 2026-12-21 at live prices"


def _guarded(d, quote_ts, factor=1.0, **limits):
    _market_hours(d)
    q = {r["symbol"]: {"ltp": r["close"] * factor, "prev_close_quote": r["close"], "quote_ts": quote_ts} for r in TL(d)["buy"]}
    d["todays_list"] = tl.apply_live_guard(d, q, {**live_quotes.load_cfg(), **limits}, "2026-12-21T10:35:00+05:30",
                                           applies=True)


@m("BUY: morning list in market hours without a live_guard block", base="week")
def _(d): _market_hours(d)
@m("BUY: live guard limits loosened to 50%, stock +12%", base="week")
def _(d): _guarded(d, "2026-12-21 10:34:00", 1.12, up_move_pct=50.0, down_move_pct=50.0)


def _corrupt(docs, base, fn):
    d = copy.deepcopy(docs[base])
    fn(d)
    if isinstance(d.get("todays_list"), dict):
        TL(d)["list_hash"] = tl.recompute_hash(TL(d))              # a wrong builder writes a matching hash
    return json.loads(json.dumps(d))                               # as the command line reads it back


def test_the_two_real_lists_pass_untouched(docs):
    for k, d in docs.items():
        assert V.validate(copy.deepcopy(d), "2.1") == [], k
        assert run_daily.publish_gate(copy.deepcopy(d)) == ([], []), k


@pytest.mark.parametrize("name,base,fn,outcome,why", M, ids=[x[0] for x in M])
def test_a_corruption_is_never_published(docs, name, base, fn, outcome, why):
    d = _corrupt(docs, base, fn)
    if outcome == CAN_NOT:
        assert V.validate(d, "2.1") == []                          # the day it can be seen, move it to STOP
        return
    left, lines = run_daily.publish_gate(d)                        # [] = the full validator passed at the end
    if outcome == STOP:
        assert left, f"it would be published; dropped: {lines}"
    else:
        assert left == [], left[:3]
        assert any(f"optional display field {outcome} dropped" in ln for ln in lines), lines or "it would be published"
        assert TL(d)["watch"]                                      # the list itself is still there
