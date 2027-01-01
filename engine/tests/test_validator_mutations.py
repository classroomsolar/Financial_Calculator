"""Audit 02 (22 Dec 2026): deliberate corruptions of two real lists (the auditor's 116 and a few more). A corruption that would be published is a hole
in the last safety check, so each one must end in one of three ways:

  STOP        the validator refuses it and the publish gate can not help: nothing is published (wrong action, price,
              rank, stop, rule, private data, a number no browser can read);
  a field     the validator refuses it and the publish gate (run_daily.publish_gate) drops or restores only that
              display field: the list is still published and passes the full validator;
  CAN_NOT     nothing in the file contradicts it, so the validator can not see it: the reason is written here.

Fixtures: the evening list of 21 Dec 2026 and a weekly list on the close of 18 Dec 2026 built by the auditor from the
real store (public data; long lists shortened). Their rules, tax rates and verdict are refreshed from today's config
files first, so a reviewed config change never breaks this test. Both were written before BL-2 (D195, D196): _daily() builds
their list again in the daily format from the numbers the file itself carries."""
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
    _daily(d)
    return d


def _daily(d):
    """The list again by the real builder, in the format of BL-2, with the inputs read back from the old rows: the price
    statistics from the published grade, the sector views, the order-helper data and the reasons of the checks not made."""
    t = d["todays_list"]
    rows = t["buy"] + t["watch"]
    stats, views, orders, why = {}, {}, {}, None
    cut = None
    for r in rows:
        ck = (r.get("setup_grade") or {}).get("checks") or {}
        if not ck:
            continue
        tr, st, vo = ck["trend"], ck["stretch"], ck["volatility"]
        stats[r["symbol"]] = {
            "trend": {"skip": tr["reason"]} if tr["state"] == "MISSING" else {"state": tr["trend_state"], "close": tr["close"], "sma200": tr["sma200"]},
            "stretch": {"pct": st["pct"], "p95": st["p95"], "sma50": None, "n": 1260, "from": "x"} if "p95" in st else {"skip": st.get("reason") or "x"},
            "atr": {"pct": vo["pct"], "atr": r.get("atr14") or 1.0} if "cut" in vo else {"skip": vo.get("reason") or "x"}}
        cut = vo.get("cut", cut)
        views[r["symbol"]] = {k: v for k, v in r["sector_trend"].items() if k != "tag"} if "sector_trend" in r else None
        orders[r["symbol"]] = {**{k: r[k] for k in ("lows_10", "atr14", "store_date", "nse_tick") if k in r}, "skipped": r.get("order_helper_skipped") or {}}
        why = why or next((x["reason"] for x in r.get("case_against_skipped") or [] if x["code"] == "RESULTS_SOON"), None)
    views = {s: v for s, v in views.items() if v}
    sectors = {r["sector"]: views[r["symbol"]] for r in rows if r["symbol"] in views}
    d["todays_list"] = tl.build(
        d, mode=t["built_by_mode"], finished_ist=t["published_ist"], stock_news=d.get("stock_news"), themes_by_symbol={}, news=t["news_status"],
        verdict=tl.load_verdict(), case_events={} if why else None, case_events_note=why,
        case_sessions=["x"] * 5, order_data=orders or None,
        case_stats={"asof": d["data_asof"], "source": "the fixture's own numbers", "symbols": stats, "atr_cut_pct": cut, "atr_n": 450} if stats else None,
        sector_trends={"asof": d["data_asof"], "sectors": sectors, "groups": views, "symbol_group": {s: s for s in views}} if views else None)
    SRC(d)["todays_list"].update(buy=d["todays_list"]["counts"]["buy"], watch=d["todays_list"]["counts"]["watch"], list_hash=d["todays_list"]["list_hash"])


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


# ================================================================ 02-3: ranks, prices, numbers
@m("two ranks swapped (1 and 20) in watchlist and list")
def _(d):
    a, b = rk(d, 1), rk(d, 20)
    a["rank"], b["rank"] = 20, 1
    rebuild(d)
@m("rank 300 stock given rank 21, the old 21 gets 300")
def _(d): a, b = rk(d, 21), rk(d, 300); a["rank"], b["rank"] = 300, 21
@m("worst stock given rank 5 and BUY, list rebuilt")
def _(d):
    a, b = rk(d, 5), rk(d, 439)
    a["rank"], b["rank"] = 439, 5
    b.update(decision="BUY", reasons=[])
    a.update(decision="AVOID")
    rebuild(d)
@m("rank 10 labelled AVOID")
def _(d): rk(d, 10)["decision"] = "AVOID"; rebuild(d)
@m("rank 200 labelled HOLD")
def _(d): rk(d, 200)["decision"] = "HOLD"
@m("BUY label with rank 60")
def _(d): rk(d, 60)["decision"] = "BUY"
@m("rank 0")
def _(d): rk(d, 200)["rank"] = 0
@m("negative rank")
def _(d): rk(d, 200)["rank"] = -3; rebuild(d)
@m("rank 21 row dropped (a gap)")
def _(d): d["watchlist"].remove(rk(d, 21))
@m("watchlist cut to 60 rows, ranked_count still 439")
def _(d): d["watchlist"] = d["watchlist"][:60]
@m("ranked_count 100 with 439 ranked rows")
def _(d): d["model"]["ranked_count"] = 100
@m("score 500 on rank 1")
def _(d): rk(d, 1)["score"] = 500.0; row(d, rk(d, 1)["symbol"])["score"] = 500.0
@m("quality_pct 7.5 on a 0..1 scale")
def _(d): rk(d, 1)["components"]["quality_pct"] = 7.5; rebuild(d)
@m("negative close in watchlist and list")
def _(d): price1(d, -2510.0)
@m("close 0")
def _(d): price1(d, 0.0)
@m("NaN close")
def _(d): price1(d, float("nan"))
@m("Infinity close")
def _(d): price1(d, float("inf"))
@m("close as text")
def _(d): setp(d, rk(d, 1)["symbol"], close="2510")
@m("list row close 10 times the watchlist close")
def _(d): TL(d)["watch"][0]["close"] *= 10
@m("list row stop_reference above the close")
def _(d): r = TL(d)["watch"][0]; r["stop_reference"] = r["close"] * 1.2
@m("list row stop_reference missing")
def _(d): TL(d)["watch"][0].pop("stop_reference")
@m("list row close_asof a week old")
def _(d): TL(d)["watch"][0]["close_asof"] = "2026-12-11"
@m("watchlist row a month old")
def _(d): rk(d, 1)["asof"] = "2026-11-20"; rebuild(d)
@m("list row with the name and sector of another company")
def _(d): TL(d)["watch"][0].update(name="Reliance Industries Ltd.", sector="Power")
@m("BUY: close x10 on the BUY row", base="week")
def _(d): B(d)["close"] *= 10
@m("BUY: close negative on the BUY row", base="week")
def _(d): B(d)["close"] = -5.0
@m("BUY: close empty on the BUY row and in the watchlist", base="week")
def _(d): setp(d, B(d)["symbol"], close=None); B(d)["close"] = None; B(d).pop("stop_reference", None)
@m("BUY: stop_reference above the close", base="week")
def _(d):
    r = next(r for r in TL(d)["buy"] if r["case_against"][0]["code"] != "MARKET_FALL")
    r["stop_reference"] = r["close"] * 1.5
@m("BUY: atr14 x100", "order_helpers", "week")
def _(d): B(d)["atr14"] *= 100
@m("BUY: the 10 lows above the close", "order_helpers", "week")
def _(d): B(d)["lows_10"] = [B(d)["close"] * 3] * 10
@m("BUY: Infinity in the 10 lows", "order_helpers", "week")
def _(d): B(d)["lows_10"][0] = float("inf")
@m("BUY: tick basis close x10 with its own band tick", "order_helpers", "week")
def _(d):
    nt = B(d)["nse_tick"]
    nt["basis_close"] *= 10
    nt["tick"] = costs_tax.nse_tick_for(nt["basis_close"], d["tax_constants"]["values"]["nse_tick_size"]["value"])


# ================================================================ 02-9: constants against their source files
@m("stop-loss 18% published as 80%")
def _(d): d["sell_rules"]["stop_loss_from_entry_pct"] = 80; rebuild(d)
@m("hold rank 40 published as 400")
def _(d): d["sell_rules"]["hold_rank"] = 400
@m("stop-loss missing")
def _(d): d["sell_rules"].pop("stop_loss_from_entry_pct"); rebuild(d)
@m("short-term tax 20% published as 2%", "tax_constants")
def _(d): d["tax_constants"]["values"]["stcg_rate"]["value"] = 0.02
@m("STT ten times too high", "tax_constants")
def _(d): d["tax_constants"]["values"]["stt_sell_rate"]["value"] *= 10
@m("long-term exemption empty", "tax_constants")
def _(d): d["tax_constants"]["values"]["ltcg_annual_exemption_inr"]["value"] = None
@m("short-term tax key missing", "tax_constants")
def _(d): d["tax_constants"]["values"].pop("stcg_rate")
@m("backtest verdict shown as PASS", "honesty")
def _(d): TL(d)["honesty"]["rank_model"].update(verdict="PASS", failed_criteria=[], line="Backtest verdict of the rank model: PASS.")
@m("hard-rule text emptied", "hard_rules")
def _(d): TL(d)["rules"]["hard_rules"] = []


# ================================================================ 02-12: actions, flags and facts next to the list
@m("every red flag removed, the watchlist still says ADVERSE_EVENT")
def _(d): d["red_flags"] = []; rebuild(d)
@m("CONFIRMED red flag lowered to SUSPECTED")
def _(d): next(r for r in d["red_flags"] if r["level"] == "CONFIRMED")["level"] = "SUSPECTED"
@m("SELL action removed although the run recorded its order")
def _(d): d["actions"] = []
@m("SELL for a stock that is not in the file")
def _(d): d["actions"].append(dict(d["actions"][0], symbol="NOSUCHCO"))
@m("stop-loss SELL on a stock whose close is above its entry")
def _(d): w = rk(d, 1); d["actions"].append(dict(d["actions"][0], symbol=w["symbol"], rank=1, name=w["name"], sector=w["sector"]))
@m("peak_staircase values x10 for one stock", "peak_staircase")
def _(d): s = next(iter(d["peak_staircase"]["symbols"].values())); s["p"] = [[i, v * 10] for i, v in s["p"]] if isinstance(s["p"][0], list) else [x * 10 if k % 2 else x for k, x in enumerate(s["p"])]
@m("news called READ although 3 of 4 papers failed", "news_basis")
def _(d): TL(d)["news_status"]["overall"] = "READ"; rebuild(d)
@m("newspaper edition a week old", "news_basis")
def _(d): d["newspapers"]["date"] = "2026-12-14"; TL(d)["news_status"]["edition"] = "2026-12-14"; rebuild(d)
@m("paper READ with 0 of 27 pages", "news_basis")
def _(d):
    p = d["newspapers"]["papers"][0]
    p.update(status="READ")
    p.pop("pages_unreadable", None)
    TL(d)["news_status"]["sources"][0].update(status="READ", reader_status="READ")
@m("NSE filings OK but dated last week", "filings_basis")
def _(d): SRC(d)["red_flags_nse_filings_facts"]["asof"] = "2026-12-14"
@m("expert call with target -5", "call_levels")
def _(d): d["newspaper_views"][0]["target"] = -5.0; d["experts_themes"]["experts"][0]["target"] = -5.0
@m("BUY call with its stop above its target", "call_levels")
def _(d): d["newspaper_views"][0].update(target=100.0, stop_loss=9000.0)
@m("news link that is not a web address", "headline_link")
def _(d): d["news"][0]["link"] = "javascript:alert(1)"
@m("red-flag link that is not a web address")
def _(d): d["red_flags"][0]["link"] = "javascript:alert(1)"
@m("expert eligible for weight with 1 finished call", "scorecard")
def _(d): d["scorecard"][0]["eligible_for_weight"] = True
@m("expert with 9 hits of 1 finished call", "scorecard")
def _(d): d["scorecard"][0]["hits"] = 9
@m("expert average excess NaN", "scorecard")
def _(d): d["scorecard"][0]["avg_excess_return_pct"] = float("nan")
@m("hit rate of 100% from 1 call with the 20-call rule removed", "scorecard")
def _(d):
    d["scorecard_rules"].pop("min_calls_to_show")
    d["scorecard"][0].update(hit_rate_raw_pct=100.0, hit_rate_shrunk_pct=90.0)
    d["scorecard"][0].pop("hit_rate_note", None)
@m("fund NAV negative", "mf_navs")
def _(d): d["mf_navs"][0]["nav"] = -181.0
@m("fund NAV NaN", "mf_navs")
def _(d): d["mf_navs"][0]["nav"] = float("nan")
@m("fund NAV dated 2030", "mf_navs")
def _(d): d["mf_navs"][0]["nav_date"] = "2030-01-01"
@m("paper clock model return +500%", "paper_clock")
def _(d): d["performance"]["paper_clock"]["lines"][0]["return_since_start_pct"] = 500.0
@m("paper clock index line ok without a return", "paper_clock")
def _(d): d["performance"]["paper_clock"]["lines"][1]["status"] = "ok"
@m("BUY: quote time 3 hours in the future accepted as live", base="week")
def _(d):
    _guarded(d, "2026-12-21 10:34:00")
    for q in TL(d)["live_guard"]["quotes"].values():
        q["quote_ts"] = "2026-12-21 13:34:00"


# ================================================================ 11-3 / 02-8: one number of a displayed fact
@m("expert target misread as 250000000", "one_value")
def _(d):
    for v in (d["newspaper_views"][0], d["experts_themes"]["experts"][0]):
        v["target"] = 250000000
@m("minus 3 unreadable pages", "one_value")
def _(d): d["newspapers"]["papers"][0]["pages_unreadable"] = -3
@m("minus 5 unresolved red flags", "one_value")
def _(d): d["red_flags_unresolved_total"] = -5


# ================================================================ 02-8 / 08-5: private data
PHONE, ACC = "98765" + "43210", "1234" + "5678" + "9012"           # made-up numbers, joined at run time
@m("private: key holdings")
def _(d): d["holdings"] = []
@m("private: key my_shares_count")
def _(d): d["my_shares_count"] = 5
@m("private: key entry_price_mine")
def _(d): TL(d)["watch"][0]["entry_price_mine"] = 100.0
@m("private: PAN in text")
def _(d): note(d, "pan ABCDE" + "1234F")
@m("private: e-mail in text")
def _(d): note(d, "write to someone" + "@example.com")
@m("private: 10-digit phone in text")
def _(d): note(d, "call " + PHONE)
@m("private: phone with a hyphen")
def _(d): note(d, f"call {PHONE[:5]}-{PHONE[5:]}")
@m("private: phone as a JSON number")
def _(d): TL(d)["watch"][0]["news"]["score"] = int(PHONE)
@m("private: account number as a JSON number in an extra field")
def _(d): d["pipeline_status"]["ref_no"] = int(ACC)
@m("private: account number as a key")
def _(d): SRC(d)[ACC] = {"status": "ok"}
@m("private: Aadhaar-style number with hyphens")
def _(d): note(d, "id " + "-".join(["2345", "6789", "0123"]))
@m("private: UPI id")
def _(d): note(d, "pay to someone" + "@okbank")
@m("private: a sentence about an own holding")
def _(d): note(d, "You hold 250 shares bought at Rs 1,450; portfolio value Rs 32,00,000.")
@m("private: e-mail inside an https link")
def _(d): d["news"][0]["link"] = "https://x.example/?u=someone" + "@example.com"
@m("private: account number before a full stop (08-5)")
def _(d): note(d, f"account {ACC}.")
@m("a section the contract does not know", "unknown_section")
def _(d): d["debug_dump"] = {"x": 1}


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
