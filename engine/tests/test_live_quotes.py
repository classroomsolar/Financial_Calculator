"""SW-2 (B4-2, G074): one live-price snapshot of the universe for Jay's SELL / TRIM tickets (latest.json live_prices),
taken by the morning run in market hours from the NSE cm-market MCP bulk tool cm_get_equity_stocks (paged by symbol
prefix), with cm_get_stock_quote as the fallback for the list's BUY rows and the model's SELL / TRIM rows. A failed,
slow or stale reply = 'price not checked'; it never stops or blocks the list. No network here: the parser runs on
REAL recorded replies (engine/tests/fixtures/recorded_2026_12_16, see README_SOURCES.txt); the paging tests use a
fake client whose rows are SYNTHETIC copies of a recorded row (only the symbol and prices changed)."""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import live_quotes
from decision import todays_list as tl

REC = H.ENGINE / "tests" / "fixtures" / "recorded_2026_12_16"
NOON = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)          # Monday 10:35 IST, a weekly-check morning list
CHECKED = NOON.isoformat(timespec="seconds")
TS = "2026-12-07 10:33:10"                                      # 2 minutes before the check
CFG = live_quotes.load_cfg()


def recorded(name):
    return json.loads((REC / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the parser, on real replies
def test_bulk_reply_parsed():
    reply = recorded("cm_get_equity_stocks_RELI_limit2.txt")
    out = live_quotes.parse_bulk(reply, prefix="RELI", limit=2)
    assert out["returned"] == 2 and out["full"] is True and out["bad"] == []
    assert out["updated_at"] == "2026-12-16T13:22:27.011921263Z"
    assert out["rows"]["RELIABLE"] == {"ltp": 117.0, "prev_close_quote": 118.74, "quote_ts": "2026-12-16 16:00:27",
                                       "upper_band": None, "series": "EQ", "error": None,
                                       "tool": "cm_get_equity_stocks"}
    assert out["rows"]["RELINFRA"]["series"] == "BE" and out["rows"]["RELINFRA"]["ltp"] == 60.51
    one = live_quotes.parse_bulk(recorded("cm_get_equity_stocks_RELIANCE_limit5.txt"), prefix="RELIANCE", limit=5)
    assert one["full"] is False and set(one["rows"]) == {"RELIANCE"}
    r = one["rows"]["RELIANCE"]
    assert (r["ltp"], r["prev_close_quote"]) == (1240.0, 1271.0)
    # the bulk row has the same price keys as the cm_get_stock_quote reply the guard already reads
    assert live_quotes.parse_quote({"stock": reply["stocks"][0]})["ltp"] == 117.0
    # a row outside the asked prefix is never used (fail closed, as symbol_master)
    bad = live_quotes.parse_bulk(reply, prefix="RELIA", limit=2)
    assert set(bad["rows"]) == {"RELIABLE"} and bad["bad"] == ["RELINFRA"]


def test_quote_time_of_the_bulk_reply_is_read_by_the_guard():
    r = live_quotes.parse_bulk(recorded("cm_get_equity_stocks_RELIANCE_limit5.txt"))["rows"]["RELIANCE"]
    ok, why = tl.quote_fresh(r["quote_ts"], CFG, "2026-12-16T16:05:00+05:30")
    assert ok and why is None
    ok, why = tl.quote_fresh(r["quote_ts"], CFG, "2026-12-17T10:00:00+05:30")
    assert not ok and "not from today" in why


# ---------------------------------------------------------------- paging (fake client, SYNTHETIC rows)
ROW = recorded("cm_get_equity_stocks_RELIANCE_limit5.txt")["stocks"][0]


def syn_row(sym, ltp=101.0, prev=100.0, ts=TS):
    return {**ROW, "symbol": sym, "lastTradedPrice": ltp, "preClosePrice": prev, "latestTimestamp": ts}


class FakeBulk:
    """cm_get_equity_stocks: prefix filter, at most `limit` rows sorted (as the server's cache gives them)."""

    def __init__(self, symbols, fail_prefix=None, init_error=None, stray=None):
        self.symbols, self.fail_prefix, self.init_error, self.stray = sorted(symbols), fail_prefix, init_error, stray
        self.calls = []

    def initialize(self):
        if self.init_error:
            raise self.init_error
        return {}

    def call(self, tool, args):
        self.calls.append((tool, dict(args)))
        assert tool == "cm_get_equity_stocks"
        p, lim = args["symbolFilter"], args["limit"]
        if self.fail_prefix is not None and p == self.fail_prefix:
            from sources import net
            raise net.HttpError("SYNTHETIC 503")
        rows = [syn_row(s) for s in self.symbols if s.startswith(p)][:lim]
        if self.stray and p == self.stray:
            rows.append(syn_row("ZZZSTRAY"))
        return {"segment": "EQUITY", "updatedAt": "2026-12-07T05:03:10Z", "returned": len(rows), "stocks": rows}


def test_bulk_paging_splits_full_pages():
    market = ["AA1", "AA2", "AA3", "AA4", "AB1", "B1", "B2", "C1"]       # SYNTHETIC listing
    cfg = dict(CFG, bulk_page_limit=3)
    c = FakeBulk(market, stray="C")
    out = live_quotes.fetch_bulk(["AA3", "AA4", "AB1", "B2", "C1", "D9"], cfg, client=c)
    assert set(out["quotes"]) == {"AA3", "AA4", "AB1", "B2", "C1"}
    assert out["missing"]["D9"].startswith("not in the reply")
    assert out["quotes"]["AA3"]["tool"] == "cm_get_equity_stocks" and out["error"] is None
    asked = [a["symbolFilter"] for _, a in c.calls]
    assert asked[:4] == ["A", "B", "C", "D"] and "AA" in asked and "AB" in asked
    assert all(a["limit"] == 3 for _, a in c.calls) and out["calls"] == len(c.calls)
    assert "ZZZSTRAY" not in out["quotes"]


def test_bulk_calls_are_capped_and_never_raise():
    syms = [f"{ch}X" for ch in "ABCDEFGHIJ"]
    c = FakeBulk(syms)
    capped = live_quotes.fetch_bulk(syms, dict(CFG, bulk_max_calls=4), client=c)
    assert len(c.calls) == 4 and len(capped["quotes"]) == 4
    assert all(v == "call cap used up (bulk_max_calls 4)" for v in capped["missing"].values())
    ticks = iter([0, 0, 0, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000])
    late = live_quotes.fetch_bulk(syms, CFG, client=FakeBulk(syms), clock=lambda: next(ticks))
    assert any("time budget" in v for v in late["missing"].values()) and late["quotes"]
    down = live_quotes.fetch_bulk(syms, CFG, client=FakeBulk(syms, init_error=OSError("no route")))
    assert down["quotes"] == {} and down["error"].startswith("cm-market MCP not reachable")
    part = live_quotes.fetch_bulk(["AX", "BX"], CFG, client=FakeBulk(syms, fail_prefix="B"))
    assert set(part["quotes"]) == {"AX"} and part["missing"]["BX"].startswith("cm_get_equity_stocks failed")


def test_config_names_the_bulk_tool_and_its_caps():
    assert CFG["bulk_tool"] == "cm_get_equity_stocks"
    assert CFG["bulk_page_limit"] == 500                   # the tool's own maximum (tool description, 16 Dec 2026)
    assert 0 < CFG["bulk_max_calls"] <= 100 and 0 < CFG["bulk_budget_s"] <= 120
    assert CFG["limit_price"]["sell_live_factor"] == 0.995


# ---------------------------------------------------------------- the live_prices block
@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    """The frozen 11 Dec 2026 costs file plus the live nse_tick_size entry (G245: so the BUY rows and the universe
    get their DH-2b tick; everything else unchanged)."""
    import costs_tax
    env = H.env(tmp_path_factory.mktemp("sw2_lp"), now=NOON)
    c = copy.deepcopy(H.COSTS)
    c["trading_costs_equity_delivery_nse"]["nse_tick_size"] = copy.deepcopy(
        costs_tax.load_constants()["trading_costs_equity_delivery_nse"]["nse_tick_size"])
    mp = pytest.MonkeyPatch()
    mp.setattr(H, "COSTS", c)
    try:
        res = H.run(env, now=NOON, mode="morning", clock=lambda: NOON)
    finally:
        mp.undo()
    assert res["doc"]["todays_list"]["valid_reason"] == "MARKET_HOURS" and res["doc"]["todays_list"]["buy"]
    return res


@pytest.fixture(scope="module")
def base(base_run):
    return base_run["doc"]


def universe(doc):
    return [w["symbol"] for w in doc["watchlist"]]


def bulk_all(doc, ts=TS, skip=()):
    def fb(symbols, cfg):
        return {"quotes": {s: {"ltp": 101.0, "prev_close_quote": 100.0, "quote_ts": ts, "upper_band": None,
                               "series": "EQ", "error": None, "tool": "cm_get_equity_stocks"}
                           for s in symbols if s not in skip},
                "missing": {s: "not in the reply" for s in symbols if s in skip}, "calls": 3, "error": None}
    return fb


def no_fetch(symbols, cfg):
    raise AssertionError("cm_get_stock_quote must not be asked")


def with_block(doc, block):
    d = copy.deepcopy(doc)
    d["live_prices"] = block
    return d


def test_live_prices_for_the_whole_universe(base):
    block, raw = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base), fetch=no_fetch)
    assert block["status"] == "CHECKED" and set(block["prices"]) == set(universe(base))
    assert block["asked"] == len(universe(base)) and block["not_checked_count"] == 0
    p = next(iter(block["prices"].values()))
    assert p == {"ltp": 101.0, "prev_close": 100.0, "quote_ts": TS, "series": "EQ", "tool": "cm_get_equity_stocks"}
    assert block["sell_limit"]["sell_live_factor"] == 0.995 and block["sell_limit"]["basis"] == "judgement"
    assert set(raw) == set(universe(base))
    assert V.validate(with_block(base, block), "2.1") == []


def test_a_stale_quote_is_never_published_as_live(base):
    syms = universe(base)
    old = "2026-12-04 15:29:59"                                       # Friday's last quote, Monday 10:35 check

    def fb(symbols, cfg):
        q = bulk_all(base)(symbols, cfg)
        q["quotes"][syms[0]]["quote_ts"] = old
        return q
    block, _ = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=fb, fetch=lambda s, c: {})
    assert syms[0] not in block["prices"] and block["status"] == "PARTIAL" and block["not_checked_count"] == 1
    assert "not from today" in block["not_checked_examples"][syms[0]]
    assert V.validate(with_block(base, block), "2.1") == []


def test_outside_market_hours_and_dry_run_ask_nothing(base):
    pre = copy.deepcopy(base)
    pre["todays_list"]["valid_reason"] = "PRE_OPEN"
    late = copy.deepcopy(base)
    late["todays_list"]["valid_reason"] = "AFTER_CLOSE"
    for doc, when, kw in ((pre, "2026-12-07T08:40:00+05:30", {}), (late, CHECKED, {}), (base, CHECKED, {"dry_run": True})):
        block, raw = live_quotes.live_prices(doc, CFG, when, fetch_bulk=no_fetch, fetch=no_fetch, **kw)
        assert block["status"] == "NOT_APPLICABLE" and block["prices"] == {} and raw == {} and block["calls"] == 0
        assert V._check_live_prices(with_block(doc, block)) == []      # (pre: the edited list itself is not valid)
    assert V.validate(with_block(base, block), "2.1") == []


def test_fallback_quotes_buy_and_model_sell_trim_rows_when_the_bulk_call_fails(base):
    asked = []

    def fb(symbols, cfg):
        return {"quotes": {}, "missing": {s: "cm-market MCP not reachable: OSError" for s in symbols}, "calls": 0,
                "error": "cm-market MCP not reachable: OSError"}

    def one(symbols, cfg):
        asked.append(list(symbols))
        return {s: {"ltp": 101.0, "prev_close_quote": 100.0, "quote_ts": TS, "upper_band": None, "series": "EQ",
                    "error": None} for s in symbols}
    block, raw = live_quotes.live_prices(base, dict(CFG, max_symbols=5), CHECKED, fetch_bulk=fb, fetch=one)
    want = [r["symbol"] for r in base["todays_list"]["buy"]] + [a["symbol"] for a in base["actions"]
                                                               if a["action"] in ("SELL", "TRIM")]
    want = list(dict.fromkeys(want))[:5]
    assert asked == [want]
    assert set(block["prices"]) == set(want) and all(p["tool"] == "cm_get_stock_quote" for p in block["prices"].values())
    assert block["status"] == "PARTIAL" and "fallback" in block["reason"]
    assert V.validate(with_block(base, block), "2.1") == []


def test_a_fault_anywhere_gives_not_checked_never_a_crash(base):
    def boom(symbols, cfg):
        raise RuntimeError("SYNTHETIC fault")
    block, raw = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=boom, fetch=boom)
    assert block["status"] == "NOT_CHECKED" and block["prices"] == {} and raw == {}
    assert "check the live price yourself" in block["reason"]
    assert V.validate(with_block(base, block), "2.1") == []
    # even a broken document gives a block
    block, _ = live_quotes.live_prices({"todays_list": None}, CFG, CHECKED, fetch_bulk=boom, fetch=boom)
    assert block["status"] in ("NOT_CHECKED", "NOT_APPLICABLE")


def test_validator_catches_tampered_live_prices(base):
    block, _ = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base), fetch=no_fetch)
    sym = next(iter(block["prices"]))
    pre = with_block(base, block)
    pre["todays_list"]["valid_reason"] = "AFTER_CLOSE"
    assert any("market hours only" in e for e in V.validate(pre, "2.1"))
    bad = copy.deepcopy(block)
    bad["prices"][sym]["quote_ts"] = "2026-12-04 15:29:59"
    assert any("stale price" in e for e in V.validate(with_block(base, bad), "2.1"))
    bad = copy.deepcopy(block)
    bad["status"] = "PARTIAL"
    assert any("from its counts" in e for e in V.validate(with_block(base, bad), "2.1"))
    bad = copy.deepcopy(block)
    bad["sell_limit"]["sell_live_factor"] = 1.2
    assert any("sell_live_factor" in e for e in V.validate(with_block(base, bad), "2.1"))


def test_live_prices_carry_the_stock_tick_g245(base, base_run):
    """G245 (D129 (3)): the pipeline works out the DH-2b tick for every universe symbol; a published live price
    carries it (the browser rounds the SELL / TRIM limit DOWN on it) and the validator re-derives it."""
    ticks = base_run["live_ticks"]
    assert ticks and set(ticks) <= set(universe(base))
    buy_ticks = {r["symbol"]: r["nse_tick"] for r in base["todays_list"]["buy"] if "nse_tick" in r}
    assert buy_ticks
    for sym, nt in buy_ticks.items():                                  # the same rule as the BUY rows' tick
        assert ticks[sym] == nt
    block, _ = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base), fetch=no_fetch, ticks=ticks)
    sym = next(s for s in block["prices"] if s in ticks)
    assert block["prices"][sym]["nse_tick"] == ticks[sym]
    assert V.validate(with_block(base, block), "2.1") == []
    bad = copy.deepcopy(block)
    bad["prices"][sym]["nse_tick"]["tick"] = 0.37
    assert any("nse_tick.tick" in e for e in V.validate(with_block(base, bad), "2.1"))
    bad = copy.deepcopy(block)
    del bad["prices"][sym]["nse_tick"]["for_month"]
    assert any("nse_tick needs" in e for e in V.validate(with_block(base, bad), "2.1"))
    # no tick map (a fault upstream) -> no nse_tick, the block still valid
    block2, _ = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base), fetch=no_fetch, ticks=None)
    assert not any("nse_tick" in q for q in block2["prices"].values())


# ---------------------------------------------------------------- the BUY guard reuses the snapshot
def test_guard_takes_buy_quotes_from_the_snapshot(base):
    _, raw = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base), fetch=no_fetch)
    t = tl.publish_guard(base, cfg=CFG, checked_ist=CHECKED, fetch=no_fetch, prefetched=raw)
    assert t["live_guard"]["status"] == "CHECKED"
    assert all(q["tool"] == "cm_get_equity_stocks" for q in t["live_guard"]["quotes"].values())
    d = copy.deepcopy(base)
    d["todays_list"] = t
    assert V.validate(d, "2.1") == []
    # a BUY row the snapshot missed is asked one by one, as before
    first = base["todays_list"]["buy"][0]["symbol"]
    _, raw2 = live_quotes.live_prices(base, CFG, CHECKED, fetch_bulk=bulk_all(base, skip=(first,)),
                                      fetch=lambda s, c: {})
    asked = []

    def one(symbols, cfg):
        asked.append(list(symbols))
        return {s: {"ltp": 101.0, "prev_close_quote": 100.0, "quote_ts": TS, "error": None} for s in symbols}
    t2 = tl.publish_guard(base, cfg=CFG, checked_ist=CHECKED, fetch=one, prefetched=raw2)
    assert asked == [[first]] and t2["live_guard"]["quotes"][first]["tool"] == "cm_get_stock_quote"


def test_run_daily_dry_run_writes_live_prices_not_applicable(tmp_path, capsys):
    import run_daily
    out = tmp_path / "l.json"
    assert run_daily.main(["--dry-run", "--mode", "morning", "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["live_prices"]["status"] == "NOT_APPLICABLE" and doc["live_prices"]["prices"] == {}
    assert doc["pipeline_status"]["sources"]["live_prices"]["status"] == "disabled"
    assert "live prices NOT_APPLICABLE" in capsys.readouterr().out


def test_run_daily_survives_a_live_prices_crash(tmp_path, monkeypatch, capsys):
    import run_daily

    def boom(*a, **k):
        raise RuntimeError("SYNTHETIC crash")
    monkeypatch.setattr(live_quotes, "live_prices", boom)
    out = tmp_path / "l.json"
    assert run_daily.main(["--dry-run", "--mode", "morning", "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert "live_prices" not in doc and doc["pipeline_status"]["sources"]["live_prices"]["status"] == "failed"
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("PASS ")
