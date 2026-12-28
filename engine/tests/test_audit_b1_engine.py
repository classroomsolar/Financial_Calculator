"""Audit of 9 Dec 2026, batch 1 "stop wrong signals" - engine fail-open paths (CODE-01 to CODE-06, CODE-13).

Every test here reproduces a case from the audit (scripts t2, t3, t4, t9, t12, t13 and the surviving mutations
M01, M12, M22). SYNTHETIC store and news (engine/decision/synthetic.py) unless a test says RECORDED: the demerger
test reads engine/tests/fixtures/demergers_2026_12_09 (real NSE closes of VEDL and SIEMENS around their ex-dates).

Fail closed: when in doubt the engine blocks new buys and says why; it never invents a BUY or a SELL.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import shutil
import statistics
from pathlib import Path

import pytest

import decision_helpers as H
import scoring
import validate_latest_json as V
from decision import prices, redfeed, rules
from universe import store

IST = H.IST
FIX = Path(__file__).resolve().parent / "fixtures" / "demergers_2026_12_09" / "RECORDED_demerger_bars.json"
COLUMNS = {"raw": store.RAW_COLUMNS, "adj": store.ADJ_COLUMNS, "index": store.INDEX_COLUMNS}


# ---------------------------------------------------------------- helpers
@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return H.env(tmp_path_factory.mktemp("b1_env"))


@pytest.fixture(scope="module")
def base(env):
    """A normal SYNTHETIC weekly-check run: fresh data, RISK_ON, BUY actions."""
    res = H.run(env)
    doc = res["doc"]
    assert V.validate(doc, "2.1") == []
    assert [a for a in doc["actions"] if a["action"] == "BUY"], "the baseline needs BUY actions"
    return res


def copy_env(env, tmp_path, name="store"):
    dst = tmp_path / name
    shutil.copytree(env["store"], dst)
    return dict(env, store=dst)


def rewrite(path: Path, fn):
    sub = path.parent.name
    store.write_gz(path, store.to_csv_bytes(fn(store.read_bars(path)), COLUMNS[sub]))


def drop_last_bar(e, symbols, day):
    for sym in symbols:
        for p in (store.raw_path(Path(e["store"]), sym), store.adj_path(Path(e["store"]), sym)):
            if p.exists():
                rewrite(p, lambda bars: [b for b in bars if b["date"] != day])


def buys(doc):
    return sorted(a["symbol"] for a in doc["actions"] if a["action"] == "BUY")


def buy_labels(doc):
    return sorted(w["symbol"] for w in doc["watchlist"] if w["decision"] == "BUY")


def symbols_of(e):
    return [u["symbol"] for u in prices.load_universe(e["universe"])]


# ================================================================ CODE-01: half-updated price store
def test_code01_model_json_has_the_documented_coverage_threshold():
    raw = json.loads((H.ENGINE / "config" / "model.json").read_text(encoding="utf-8"))
    assert raw["min_store_coverage"] == 0.97
    assert "STORE_INCOMPLETE" in raw["min_store_coverage_note"] and "pending" in raw["min_store_coverage_note"]


def test_code01_store_coverage_counts_raw_bars_on_the_data_date(env, tmp_path):
    e = copy_env(env, tmp_path)
    ps = prices.PriceStore(e["store"])
    syms = symbols_of(e)
    asof = H.ASOF.isoformat()
    cov = prices.store_coverage(ps, syms, asof)
    assert cov == {"with_bar": len(syms) - 1, "universe": len(syms), "share": (len(syms) - 1) / len(syms)}   # SYNSTALE
    # a symbol with no file at all counts in the universe, not in the bars
    cov2 = prices.store_coverage(ps, syms + ["NOFILE1", "NOFILE2"], asof)
    assert cov2["with_bar"] == cov["with_bar"] and cov2["universe"] == len(syms) + 2
    # bars after the data date are not looked at (a run for an earlier day)
    earlier = sorted({b["date"] for b in ps.raw(syms[0])})[-3]
    assert prices.store_coverage(ps, syms, earlier)["with_bar"] >= len(syms) - 1


def test_code01_forty_percent_of_last_bars_missing_gives_no_buy_and_says_why(env, base, tmp_path):
    e = copy_env(env, tmp_path)
    syms = sorted(symbols_of(e))
    asof = H.ASOF.isoformat()
    cut = syms[::5] + syms[1::5]                               # 40% of the symbols lose the last bar
    assert 0.38 < len(cut) / len(syms) < 0.42
    drop_last_bar(e, cut, asof)
    doc = H.run(e)["doc"]
    assert doc["data_asof"] == asof                            # the store calendar still calls it a session (50% rule)
    fr = doc["freshness"]
    assert fr["is_stale"] is True and fr["no_new_buys"] is True
    n = doc["pipeline_status"]["sources"]["market_data_store"]["coverage_symbols"]
    assert fr["stale_reasons"] == [f"STORE_INCOMPLETE: {n} of {len(syms)} symbols have the {asof} bar"]
    assert "STORE_INCOMPLETE" in fr["no_new_buys_reasons"] and "STALE_DATA" in fr["no_new_buys_reasons"]
    assert buys(doc) == [] and buy_labels(doc) == []           # was: exit 0, PASS, 8 wrong stocks labelled BUY
    st = doc["pipeline_status"]["sources"]["market_data_store"]
    assert st["status"] == "stale" and "STORE_INCOMPLETE" in st["error"]
    assert st["coverage_universe"] == len(syms) and st["coverage_share"] < st["min_coverage_share"] == 0.97
    assert V.validate(doc, "2.1") == []
    # sells are not invented either: nothing new is sold only because half the bars are missing
    base_sells = {(a["symbol"], a["rule"]) for a in base["doc"]["actions"] if a["action"] == "SELL"}
    assert {(a["symbol"], a["rule"]) for a in doc["actions"] if a["action"] == "SELL"} <= base_sells


def test_code01_two_percent_missing_behaves_as_before(env, base, tmp_path):
    e = copy_env(env, tmp_path)
    asof = H.ASOF.isoformat()
    b = base["doc"]
    bought, held = set(buys(b)), set()
    for a in b["actions"]:
        held.add(a["symbol"])
    quiet = [w["symbol"] for w in b["watchlist"] if w["decision"] == "AVOID" and w["rank"] and w["symbol"] not in held][-2:]
    assert len(quiet) == 2
    drop_last_bar(e, quiet, asof)                              # 139 of 142 = 97.9%, above the 97% threshold
    doc = H.run(e)["doc"]
    st = doc["pipeline_status"]["sources"]["market_data_store"]
    assert st["status"] == "ok" and st["error"] is None and st["coverage_share"] >= 0.97
    assert doc["freshness"]["is_stale"] is False and doc["freshness"]["no_new_buys_reasons"] == []
    assert buys(doc) == sorted(bought) and V.validate(doc, "2.1") == []
    for s in quiet:
        w = next(x for x in doc["watchlist"] if x["symbol"] == s)
        assert w["decision"] == "INSUFFICIENT_DATA" and w["reasons"] == ["STALE_PRICES"]


def test_code01_a_pending_symbol_alone_does_not_block(env, base, tmp_path):
    e = copy_env(env, tmp_path)
    mf = Path(e["store"]) / "manifest.json"
    m = json.loads(mf.read_text(encoding="utf-8"))
    m["pending"] = ["SYNSTALE"]                                # one suspended stock stays pending by design
    mf.write_text(json.dumps(m), encoding="utf-8")
    doc = H.run(e)["doc"]
    st = doc["pipeline_status"]["sources"]["market_data_store"]
    assert st["pending"] == 1 and st["status"] == "ok"
    assert doc["freshness"]["is_stale"] is False and buys(doc) == buys(base["doc"])


@pytest.mark.parametrize("change,needle", [
    (dict(status="stale"), "status 'stale'"), (dict(status="failed"), "status 'failed'"),
    (dict(coverage_symbols=85), "coverage 85 of"), (dict(coverage_share=0.6), "coverage share 0.6"),
    (dict(coverage_symbols=85, min_coverage_share=0.1), "coverage 85 of"),     # the file cannot lower the threshold
])
def test_code01_validator_refuses_a_buy_on_an_incomplete_store(base, change, needle):
    d = copy.deepcopy(base["doc"])
    d["pipeline_status"]["sources"]["market_data_store"].update(change)
    errs = V.validate(d, "2.1")
    assert any("price store is not complete" in e and needle in e for e in errs), errs
    # the same store state with no BUY anywhere is a valid "hold" file
    d["actions"] = [a for a in d["actions"] if a["action"] != "BUY"]
    for w in d["watchlist"]:
        if w["decision"] == "BUY":
            w["decision"] = "HOLD"
    # audit batch 5: the BUY rows of Today's list are BUYs too - while they are there the file is still refused
    assert d["todays_list"]["buy"] and any("price store is not complete" in e and "Today's-list BUY row" in e
                                           for e in V.validate(d, "2.1"))
    d.pop("todays_list")
    assert not any("price store" in e for e in V.validate(d, "2.1"))


def test_code01_validator_reads_the_threshold_from_model_json(monkeypatch):
    assert V.store_problem({"status": "ok", "coverage_symbols": 485, "coverage_universe": 500}) is None
    assert V.store_problem({"status": "ok", "coverage_symbols": 484, "coverage_universe": 500}) is not None
    assert V.store_problem({"status": "ok"}) is None           # a file written before the audit: status alone
    monkeypatch.setattr(V, "MODEL_FILE", Path("/nonexistent/model.json"))
    assert V.store_problem({"status": "ok", "coverage_symbols": 484, "coverage_universe": 500}) is not None   # default 0.97


# ================================================================ CODE-02: stale or holed NIFTY 50 series
def _index(e):
    return store.index_path(Path(e["store"]), prices.REGIME_INDEX_FILE)


@pytest.mark.parametrize("drop", [1, 30])
def test_code02_index_series_that_ends_before_the_data_date_is_unknown(env, tmp_path, drop):
    e = copy_env(env, tmp_path)
    rewrite(_index(e), lambda bars: bars[:-drop])
    doc = H.run(e)["doc"]
    reg = doc["regime"]
    assert reg["state"] == "UNKNOWN" and reg["asof"] != doc["data_asof"]       # was RISK_ON with 17 BUY actions
    assert f"before the data date {doc['data_asof']}" in reg["reason"]
    assert doc["freshness"]["no_new_buys_reasons"] == ["REGIME_UNKNOWN"]
    assert buys(doc) == [] and buy_labels(doc) == []
    idx = doc["pipeline_status"]["sources"]["nse_mcp_index"]
    assert idx["status"] == "failed" and "NIFTY 50 series ends" in idx["error"]
    assert V.validate(doc, "2.1") == []


def test_code02_index_series_with_a_long_hole_is_unknown(env, tmp_path):
    e = copy_env(env, tmp_path)
    rewrite(_index(e), lambda bars: bars[:-120] + bars[-1:])    # 119 sessions missing before the last bar
    doc = H.run(e)["doc"]
    reg = doc["regime"]
    assert reg["state"] == "UNKNOWN" and reg["asof"] == doc["data_asof"] and reg["gaps"] == 119
    assert "misses 119 of the store's last 253 sessions (limit 5)" in reg["reason"]
    assert buys(doc) == [] and buy_labels(doc) == [] and V.validate(doc, "2.1") == []


def test_code02_the_gap_limit_is_the_s4_limit_from_config(env, tmp_path):
    limit = H.MODEL["max_price_gap_sessions_12m"]
    assert limit == 5 and H.MODEL["lookback_sessions"] == 253
    for missing, state in ((limit, "RISK_ON"), (limit + 1, "UNKNOWN")):
        e = copy_env(env, tmp_path, f"store_{missing}")
        rewrite(_index(e), lambda bars: bars[:-(missing + 10)] + bars[-10:])
        ps = prices.PriceStore(e["store"])
        cal = ps.calendar(symbols_of(e))
        reg = prices.regime(ps, cal[-1], 200, "T", calendar=cal, cfg=H.MODEL)
        assert (reg["state"], reg["gaps"]) == (state, missing)
        # the limit is read from config, not written in the code
        tight = prices.regime(ps, cal[-1], 200, "T", calendar=cal, cfg={**H.MODEL, "max_price_gap_sessions_12m": 0})
        assert tight["state"] == "UNKNOWN"


def test_code02_validator_refuses_risk_on_with_an_older_regime_date(base):
    d = copy.deepcopy(base["doc"])
    assert d["regime"]["state"] == "RISK_ON" and d["regime"]["asof"] == d["data_asof"]
    d["regime"]["asof"] = "2026-10-21"
    assert any("regime RISK_ON with regime.asof 2026-10-21" in e for e in V.validate(d, "2.1"))


# ================================================================ CODE-03: demerger ex-date is not a crash
class _Store:
    """The RECORDED bars as a price store (adj + manifest flags), for rules.decide."""

    def __init__(self, flags=True):
        doc = json.loads(FIX.read_text(encoding="utf-8"))["symbols"]
        self.bars = {s: [{"date": d, "open": o, "close": c, "adj_factor": 1.0} for d, o, c in v["bars"]]
                     for s, v in doc.items()}
        self.flags = {s: (v["manifest_flags"] if flags else []) for s, v in doc.items()}

    def adj(self, sym):
        return self.bars.get(sym, [])

    raw = adj

    def entry(self, sym):
        return {"status": "ok", "flags": self.flags.get(sym, [])}


def _decide(ps, sym, entry_date, asof, *, flags=None, weekly=False, rank=10):
    state = {"cash": 950000.0, "pending": [], "closed": [],
             "positions": {sym: {"entry_date": entry_date, "invested_inr": 50000.0, "fraction": 1.0, "sector": "X"}}}
    row = {"symbol": sym, "rank": rank, "decision": "HOLD" if rank and rank <= 40 else "AVOID", "sector": "X"}
    return rules.decide({"asof": asof, "execute_at": "2099-01-01", "weekly": weekly, "paused": False,
                         "no_new_buys": False, "rows": {sym: row}, "flags": flags or {}, "state": state, "ps": ps,
                         "sell_rules": H.MODEL["sell_rules"], "start_value": 1e6, "costs": H.COSTS, "label": "T",
                         "sector_views": [], "calls": {}})


DEMERGERS = [("VEDL", "2026-04-01", "2026-04-30", 773.6, 271.55), ("SIEMENS", "2025-03-03", "2025-04-07", 4928.15, 2812.45)]


@pytest.mark.parametrize("sym,entry,ex,prev_close,ex_close", DEMERGERS, ids=[d[0] for d in DEMERGERS])
def test_code03_recorded_demerger_day_is_a_watch_not_a_stop_loss_sell(sym, entry, ex, prev_close, ex_close):
    ps = _Store()
    by = {b["date"]: b for b in ps.adj(sym)}
    prev = max(d for d in by if d < ex)
    assert (by[prev]["close"], by[ex]["close"]) == (prev_close, ex_close)      # the recorded fall: -64.9% / -42.9%
    assert ps.entry(sym)["flags"] == [f"DEMERGER_UNADJUSTED {ex}"]
    for asof in (ex, max(by)):                                  # on the ex-date and on every later day
        acts, orders = _decide(ps, sym, entry, asof)
        assert orders == [] and len(acts) == 1                  # was: SELL D22b at the next open
        a = acts[0]
        assert (a["action"], a["rule"]) == ("WATCH", "DATA")
        assert a["reason"].startswith(f"Demerger on {ex}: the stop-loss cannot be checked across it; check the cost basis")
        assert len(a["reason"]) <= 240 and a["evidence"][0]["kind"] == "DATA" and ex in a["evidence"][0]["text"]
    # the day before the ex-date nothing is special
    acts, orders = _decide(ps, sym, entry, prev)
    assert acts == [] and orders == []


@pytest.mark.parametrize("sym,entry,ex,prev_close,ex_close", DEMERGERS, ids=[d[0] for d in DEMERGERS])
def test_code03_without_the_store_flag_the_same_prices_are_a_stop_loss(sym, entry, ex, prev_close, ex_close):
    """Control: it is the manifest flag, not the size of the fall, that switches the stop-loss off."""
    acts, orders = _decide(_Store(flags=False), sym, entry, ex)
    assert [(a["action"], a["rule"]) for a in acts] == [("SELL", "D22b")] and len(orders) == 1


def test_code03_a_position_bought_on_or_after_the_ex_date_keeps_its_stop_loss():
    ps = _Store()
    # bought at the ex-date open: nothing is compared across the demerger -> the normal rules run
    acts, _ = _decide(ps, "VEDL", "2026-04-30", "2026-05-06")
    assert acts == []                                           # 310.0 -> 316.4: no stop, no watch
    ps.bars["VEDL"].append({"date": "2026-05-07", "open": 250.0, "close": 220.0, "adj_factor": 1.0})   # SYNTHETIC bar
    acts, orders = _decide(ps, "VEDL", "2026-04-30", "2026-05-07")
    assert [(a["action"], a["rule"]) for a in acts] == [("SELL", "D22b")] and len(orders) == 1


def test_code03_confirmed_flag_still_sells_but_weekly_rank_exit_is_watch_data_across_a_demerger():
    """G001 phase 1 (B1-1) flipped the D22a half of this lock-in test: the weekly rank exit read the false fall of
    the unadjusted series (main gave SELL D22a), so it is now ONE WATCH DATA row and no order. The D22c half stays:
    a CONFIRMED red flag still sells across a demerger."""
    ps = _Store()
    conf = {"VEDL": [{"symbol": "VEDL", "type": "auditor_resignation", "level": "CONFIRMED", "evidence": []}]}
    acts, orders = _decide(ps, "VEDL", "2026-04-01", "2026-04-30", flags=conf)
    assert [(a["action"], a["rule"]) for a in acts] == [("SELL", "D22c")] and len(orders) == 1
    acts, orders = _decide(ps, "VEDL", "2026-04-01", "2026-04-30", flags=conf, weekly=True, rank=55)
    assert [(a["action"], a["rule"]) for a in acts] == [("SELL", "D22c")] and len(orders) == 1
    acts, orders = _decide(ps, "VEDL", "2026-04-01", "2026-04-30", weekly=True, rank=55)
    assert [(a["action"], a["rule"]) for a in acts] == [("WATCH", "DATA")] and orders == []
    assert acts[0]["reason"].startswith("Rank exit not checked: unadjusted demerger 2026-04-30")
    susp = {"VEDL": [{"symbol": "VEDL", "type": "pledge_increase", "level": "SUSPECTED", "evidence": []}]}
    acts, orders = _decide(ps, "VEDL", "2026-04-01", "2026-04-30", flags=susp)
    assert [(a["action"], a["rule"], a["blocked_by"]) for a in acts] == [("WATCH", "DATA", ["SUSPECTED_RED_FLAG"])]
    assert orders == []


def test_code03_watch_data_is_a_contract_rule_code():
    contract = json.loads(V.CONTRACT.read_text(encoding="utf-8"))
    assert "DATA" in contract["properties"]["actions"]["items"]["properties"]["rule"]["enum"]


# ================================================================ CODE-04 / CODE-05: red-flag rows
def _headline_flag(symbol, **over):
    item = {"symbol": symbol, "type": "fraud_or_forensic", "level": "SUSPECTED", "hard_event": False,
            "reasons": ["one headline"], "summary": f"{symbol}: fraud, SUSPECTED - no new buys.",
            "title": f"{symbol} fraud probe widens", "source": "Headlines (X)",
            "published_ist": "2026-12-05T10:00:00+05:30", "link": "https://example.com/a",
            "evidence": [{"source_kind": "headline", "source": "X", "title": f"{symbol} fraud probe widens",
                          "link": "https://example.com/a", "published_ist": "2026-12-05T10:00:00+05:30"}]}
    item.update(over)
    return item


def _run_with_flag(env, base, tmp_path, item):
    rf = copy.deepcopy(base["red_flags_doc"])
    rf["items"] = rf["items"] + [item]
    p = tmp_path / "rf.json"
    p.write_text(json.dumps(rf), encoding="utf-8")
    return H.run(env, red_flags_file=str(p))["doc"]


def _top_buy(base):
    return buys(base["doc"])[0]


def test_code04_control_a_well_formed_flag_blocks_the_buy(env, base, tmp_path):
    top = _top_buy(base)
    doc = _run_with_flag(env, base, tmp_path, _headline_flag(top))
    assert top not in buys(doc) and top not in buy_labels(doc) and V.validate(doc, "2.1") == []


def test_code04_case_b_flag_with_an_http_link_still_blocks_the_buy(env, base, tmp_path):
    top = _top_buy(base)
    bad = _headline_flag(top, link="http://example.com/a")
    bad["evidence"][0]["link"] = "http://example.com/a"
    doc = _run_with_flag(env, base, tmp_path, bad)
    assert top not in buys(doc)                                  # was: BUY action on a flagged stock
    w = next(x for x in doc["watchlist"] if x["symbol"] == top)
    assert w["decision"] == "HOLD" and "NEWS_VETO_REVIEW_REQUIRED" in w["reasons"]
    assert "ADVERSE_EVENT:fraud_or_forensic" in w["flags"] and "fraud_or_forensic" in w["triage_inputs"]["red_flags"]
    row = next(r for r in doc["red_flags"] if r["symbol"] == top)
    assert row["link"] == "https://example.com/a" and row["evidence"][0]["link"] == "https://example.com/a"
    assert any(a["symbol"] == top and (a["action"], a["rule"]) == ("WATCH", "D20") for a in doc["actions"])
    assert V.validate(doc, "2.1") == []                          # was: the whole file refused


def test_code04_case_c_flag_without_a_timezone_still_blocks_the_buy(env, base, tmp_path):
    top = _top_buy(base)
    doc = _run_with_flag(env, base, tmp_path, _headline_flag(top, published_ist="2026-12-05T10:00:00"))
    assert top not in buys(doc) and top not in buy_labels(doc)
    row = next(r for r in doc["red_flags"] if r["symbol"] == top)
    assert row["published_ist"] == "2026-12-05T10:00:00+05:30"   # the field is published_ist: read as IST
    assert V.validate(doc, "2.1") == []


def test_code04_flag_with_an_unusable_link_and_time_is_kept_without_them(env, base, tmp_path):
    top = _top_buy(base)
    doc = _run_with_flag(env, base, tmp_path, _headline_flag(top, link="ftp://example.com/a", published_ist="yesterday"))
    row = next(r for r in doc["red_flags"] if r["symbol"] == top)
    assert row["link"] is None and row["published_ist"] is None  # never a made-up link or time
    assert top not in buys(doc) and top not in buy_labels(doc) and V.validate(doc, "2.1") == []


def test_code04_decide_never_buys_a_flagged_symbol_even_if_its_row_says_buy():
    """The BUY loop itself checks the run's red-flag rows (it no longer relies on the row label alone)."""
    days = [f"2026-11-{d:02d}" for d in range(2, 28) if dt.date(2026, 11, d).weekday() < 5]

    class Flat:
        def adj(self, sym):
            return [{"date": d, "open": 100.0, "close": 100.0} for d in days]
        raw = adj

    def row(sym, rank):
        return {"symbol": sym, "name": sym, "rank": rank, "prev_rank": None, "decision": "BUY", "sector": f"S{rank}",
                "industry": None, "reasons": [], "flags": [],
                "components": {"price": {"close": 100.0, "ema200": 90.0, "above_ema200": True}}}
    rows = {"AAA": row("AAA", 1), "BBB": row("BBB", 2), "CCC": row("CCC", 3)}
    flags = {"AAA": [{"symbol": "AAA", "type": "pledge_increase", "level": "SUSPECTED", "evidence": []}],
             "CCC": [{"symbol": "CCC", "type": "fraud_or_forensic", "level": "CONFIRMED", "evidence": []}]}
    acts, orders = rules.decide({"asof": days[-1], "execute_at": "2026-11-30", "weekly": True, "paused": False,
                                 "no_new_buys": False, "rows": rows, "flags": flags,
                                 "state": {"cash": 1e6, "positions": {}, "pending": [], "closed": []}, "ps": Flat(),
                                 "sell_rules": H.MODEL["sell_rules"], "start_value": 1e6, "costs": H.COSTS, "label": "T",
                                 "sector_views": [], "calls": {}})
    assert [(a["symbol"], a["action"]) for a in acts if a["action"] == "BUY"] == [("BBB", "BUY")]
    assert [o["symbol"] for o in orders] == ["BBB"]
    assert {(a["symbol"], a["rule"]) for a in acts if a["action"] == "WATCH"} == {("AAA", "D20"), ("CCC", "D20")}


@pytest.mark.parametrize("extra,private", [(" ref 123456789012", "123456789012"),
                                           (" contact grievance@sebi.gov.in", "grievance@sebi.gov.in"),
                                           (" PAN abcde1234f", "abcde1234f"), (" call 98765 43210", "98765 43210")])
def test_code05_private_looking_text_in_a_red_flag_title_is_redacted_not_fatal(env, base, tmp_path, extra, private):
    it = _headline_flag("SYNSUSP")
    it["title"] += extra
    it["evidence"][0].update(source_kind="official", title=it["title"])
    doc = _run_with_flag(env, base, tmp_path, it)
    assert V.validate(doc, "2.1") == []                          # was: the whole file refused, no list that day
    text = json.dumps(doc)
    assert private not in text
    row = next(r for r in doc["red_flags"] if r["symbol"] == "SYNSUSP" and r["type"] == "fraud_or_forensic")
    assert row["title"].startswith("SYNSUSP fraud probe widens") and row["title"].endswith("[removed]")
    assert any("[removed]" in e["text"] for a in doc["actions"] for e in a["evidence"])
    assert any("[removed]" in n["title"] for n in doc["news"])


def test_code05_clean_doc_is_a_copy_and_counts_what_it_fixed():
    doc = {"generated_at_ist": "2026-12-07T07:30:00+05:30", "counts": {},
           "items": [_headline_flag("AAA", link="http://example.com/a", published_ist="2026-12-05T04:30:00Z",
                                    title="AAA order ref 123456789012")], "newspaper_only": []}
    before = copy.deepcopy(doc)
    out, counts = redfeed.clean_doc(doc)
    assert doc == before
    row = out["items"][0]
    assert row["link"] == "https://example.com/a" and row["published_ist"] == "2026-12-05T10:00:00+05:30"
    assert row["title"] == "AAA order ref [removed]"
    assert counts == {"links_fixed": 1, "links_removed": 0, "times_fixed": 1, "times_removed": 0, "rows": 1}


# ================================================================ CODE-06: validator cross-checks
def _avoid(doc):
    flagged = {r["symbol"] for r in doc["red_flags"]}
    return next(w for w in doc["watchlist"] if w["decision"] == "AVOID" and w["rank"] and w["symbol"] not in flagged)


def _m_buy_for(target):
    def m(d):
        w = target(d)
        a = next(a for a in d["actions"] if a["action"] == "BUY")
        a["symbol"], a["rank"] = (w["symbol"], w["rank"]) if w else ("NOTINLIST", None)
    return m


def _m_dup(d):
    b = [a for a in d["actions"] if a["action"] == "BUY"]
    d["actions"] += copy.deepcopy(b) + copy.deepcopy(b)


def _m_many(d):
    b = next(a for a in d["actions"] if a["action"] == "BUY")
    held = {a["symbol"] for a in d["actions"]}
    top = d["model"]["top_n"]
    for w in d["watchlist"]:
        if w["symbol"] not in held and w["rank"] and len([a for a in d["actions"] if a["action"] == "BUY"]) <= 20:
            w["decision"], w["missing"], w["rank"] = "BUY", [], min(w["rank"], top)
            d["actions"].append({**copy.deepcopy(b), "symbol": w["symbol"]})


GAPS = [
    ("BUY action whose watchlist row is AVOID", _m_buy_for(_avoid), "its watchlist row is AVOID"),
    ("BUY action whose watchlist row is INSUFFICIENT_DATA",
     _m_buy_for(lambda d: next(w for w in d["watchlist"] if w["decision"] == "INSUFFICIENT_DATA")),
     "its watchlist row is INSUFFICIENT_DATA"),
    ("BUY action for a symbol that is not in the watchlist", _m_buy_for(lambda d: None), "its watchlist row is absent"),
    ("BUY actions on a day that is not the weekly check",
     lambda d: d["pipeline_status"]["sources"]["engine_mode"].update(weekly_check=False), "not the weekly check"),
    ("the same BUY three times", _m_dup, "appears more than once"),
    ("more BUY actions than the model's positions", _m_many, "more than the model's 20 positions"),
    ("two watchlist rows share a rank", lambda d: d["watchlist"][1].update(rank=d["watchlist"][0]["rank"]),
     "is shared by 2 watchlist rows"),
    ("data_asof older than the expected session, not marked stale",
     lambda d: d["freshness"].update(expected_session="2026-12-11"), "is older than the expected session 2026-12-11"),
    ("freshness.data_asof differs from data_asof", lambda d: d["freshness"].update(data_asof="2026-12-01"),
     "freshness.data_asof 2026-12-01 != data_asof"),
    ("ranked_count below min_universe_for_buy with BUYs", lambda d: d["model"].update(ranked_count=30),
     "ranked_count 30 below min_universe_for_buy 100"),
]


@pytest.mark.parametrize("name,mutate,needle", GAPS, ids=[g[0] for g in GAPS])
def test_code06_validator_catches_decision_gaps(base, name, mutate, needle):
    d = copy.deepcopy(base["doc"])
    mutate(d)
    errs = V.validate(d, "2.1")
    assert any(needle in e for e in errs), errs


PRIVACY = [
    ("my_portfolio with shares, buy_value_inr, owner",
     lambda d: d.update(my_portfolio=[{"symbol": "TCS", "shares": 120, "buy_value_inr": 350000, "owner": "Jay"}]),
     ["private key 'my_portfolio'", "private key 'shares'", "private key 'buy_value_inr'", "private key 'owner'"]),
    ("Holdings (capital letter)", lambda d: d.update(Holdings=[1]), ["private key 'Holdings'"]),
    ("net_worth_inr and bank_balance", lambda d: d.update(net_worth_inr=1, bank_balance=2),
     ["private key 'net_worth_inr'", "private key 'bank_balance'"]),
    ("camelCase and dashed keys", lambda d: d["watchlist"][0].update({"avgCost": 1, "phone-number": "x", "ownerName": "y"}),
     ["private key 'avgCost'", "private key 'phone-number'", "private key 'ownerName'"]),
    ("quantity, account, aadhaar, mobile, email, pan as key words",
     lambda d: d["actions"][0].update(order_quantity=5, demat_account_id="x", aadhaar_no="x", mobile_no="x",
                                      email_id="x", pan_number="x"),
     ["'order_quantity'", "'demat_account_id'", "'aadhaar_no'", "'mobile_no'", "'email_id'", "'pan_number'"]),
    ("spaced mobile number", lambda d: d.update(disclaimer=d["disclaimer"] + " call +91 98765 43210"),
     ["Indian mobile number (spaced) value at .disclaimer"]),
    ("spaced mobile number, no country code", lambda d: d.update(disclaimer=d["disclaimer"] + " call 98765 43210"),
     ["Indian mobile number (spaced) value at .disclaimer"]),
    ("hyphenated mobile number with country code", lambda d: d.update(disclaimer=d["disclaimer"] + " +91-98765-43210"),
     ["Indian mobile number (spaced) value at .disclaimer"]),
    ("spaced Aadhaar-style number", lambda d: d.update(disclaimer=d["disclaimer"] + " id 1234 5678 9012"),
     ["Aadhaar-like 12-digit number (spaced) value at .disclaimer"]),
    ("lower-case PAN", lambda d: d.update(disclaimer=d["disclaimer"] + " abcde1234f"),
     ["PAN-like (any letter case) value at .disclaimer"]),
    ("mixed-case PAN", lambda d: d.update(disclaimer=d["disclaimer"] + " Abcde1234F"),
     ["PAN-like (any letter case) value at .disclaimer"]),
]


@pytest.mark.parametrize("name,mutate,needles", PRIVACY, ids=[p[0] for p in PRIVACY])
def test_code06_privacy_hardening(base, name, mutate, needles):
    d = copy.deepcopy(base["doc"])
    mutate(d)
    errs = V.validate(d, "2.1")
    for n in needles:
        assert any(n in e for e in errs), (n, errs)


def test_code06_public_fields_are_not_false_positives(base):
    """Legitimate public names that contain a private-looking word, and plain numbers, still pass."""
    d = copy.deepcopy(base["doc"])
    d["performance"] = {"status": "AVAILABLE", "asof": d["data_asof"], "verdict": "NOT_AVAILABLE",
                        "model_portfolio": {"label": "Model", "return_pct_post_tax": 1.0},
                        "index_fund": {"label": "Index", "return_pct_post_tax": 1.0}}
    d["watchlist"][0].setdefault("components", {})["risk_per_share"] = 12.5      # singular "share": a price, public
    d["tax_constants"]["note_test"] = "Held more than 12 months; years 2024 2025 2026; Rs 85000 crore; 98765 crore"
    d["disclaimer"] += (" Sensex 85,000.50, Nifty 25,900; turnover 123456 shares-free text; ISIN INE002A01018; Sensex "
                        "seen at 82000-85000; supports at 1200-1300-1400; FY 2024-2025-2026; Q2 FY2026.")
    assert V.validate(d, "2.1") == []
    for key in ("share_below_universe_pct", "long_term_if_held_more_than_months", "coverage_share", "sharpe"):
        assert V._private_key(key, "") is False, key
    assert V._private_key("model_portfolio", ".performance") is False            # the MODEL portfolio is public
    assert V._private_key("model_portfolio", ".watchlist[3]") is True            # ... only at that exact path
    assert V._private_key("portfolio", "") is True


def test_code06_committed_public_files_still_validate():
    site = H.ENGINE.parent / "website" / "data"
    for name in ("latest.json", "sample_latest_2_1.json"):
        doc = json.loads((site / name).read_text(encoding="utf-8"))
        t = doc.get("todays_list")
        if name == "latest.json" and isinstance(t, dict) and ("weekly_check" not in t or "previous_list" not in t):
            # written by the engine before batch 6A (batch 5 list shape) or before BL-2 (D195, the weekly list); the first run
            # after the merge rewrites it (live_prices is read against the list, so it goes too)
            doc.pop("todays_list")
            doc.pop("live_prices", None)
        elif name == "latest.json" and isinstance(t, dict):
            # G297: a reviewed audit result comes before the next run writes its line, as the publish gate does on every run
            from decision import todays_list as tl
            t["honesty"] = tl.honesty_block(tl.load_verdict())
        V.scrub_absolute_paths(doc)       # OH-4 A: written before the path rule; the first run after the merge rewrites it
        if name == "latest.json":
            H.refresh_resourced_tax_rows(doc)                            # G058: a new source, the same value
        assert V.validate(doc, "2.1") == [], name


def test_code06_exact_forbidden_keys_still_match_the_contract():
    contract = json.loads(V.CONTRACT.read_text(encoding="utf-8"))
    assert set(contract["x-privacy"]["forbidden_keys_any_depth"]) == V.FORBIDDEN_KEYS


# ================================================================ CODE-13: no look-ahead; momentum pinned
def _truncated(env, tmp_path, cut):
    e = copy_env(env, tmp_path, f"store_upto_{cut}")
    for sub in ("raw", "adj", "index"):
        for p in sorted((Path(e["store"]) / sub).glob("*.csv.gz")):
            rewrite(p, lambda bars: [b for b in bars if b["date"] <= cut])
    return e


@pytest.mark.parametrize("now,asof,weekly", [
    (dt.datetime(2026, 12, 3, 7, 30, tzinfo=IST), "2026-12-02", False),     # two sessions before the last bar (4 Dec)
    (dt.datetime(2026, 11, 30, 7, 30, tzinfo=IST), "2026-11-27", True),     # the weekly check a week earlier (BUYs)
])
def test_code13_no_look_ahead_a_run_for_an_earlier_day_ignores_later_bars(env, tmp_path, now, asof, weekly):
    """The same run on (a) the full store, which holds later bars, and (b) a store cut at the data date must give
    the identical file: ranks, scores, labels, regime, actions, algo signals, scorecard, price history."""
    ps = prices.PriceStore(env["store"])
    last = ps.calendar(symbols_of(env))[-1]
    assert last == H.ASOF.isoformat() and asof < last
    full = H.run(env, now=now)["doc"]
    cut = H.run(_truncated(env, tmp_path, asof), now=now)["doc"]
    assert full["data_asof"] == cut["data_asof"] == asof
    assert full["pipeline_status"]["sources"]["engine_mode"]["weekly_check"] is weekly
    assert bool(buys(full)) is weekly
    assert full["regime"] == cut["regime"] and full["regime"]["asof"] == asof and full["regime"]["state"] == "RISK_ON"
    assert [(w["symbol"], w["rank"], w["score"], w["decision"]) for w in full["watchlist"]] == \
           [(w["symbol"], w["rank"], w["score"], w["decision"]) for w in cut["watchlist"]]
    for key in full:
        assert full[key] == cut[key], f"section {key} differs: later bars leaked into an earlier run"
    assert all(d <= asof for d in full["price_history"]["dates"])


def _hand_series():
    """253 closes: sessions 1-126 alternate +1.0% / -0.5%, sessions 127-252 alternate +0.2% / -0.1%."""
    closes = [100.0]
    for i in range(1, 253):
        up, down = (1.010, 0.995) if i <= 126 else (1.002, 0.999)
        closes.append(closes[-1] * (up if i % 2 else down))
    return closes


def test_code13_twelve_month_momentum_is_pinned_on_a_hand_made_series():
    closes = _hand_series()
    assert len(closes) == 253 and scoring.DEFAULTS["window_12m"] == 252 and scoring.DEFAULTS["window_6m"] == 126
    # worked out here, not with the engine's helper: return over the window / (st.dev of daily log returns x sqrt(252))
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    m12 = (closes[-1] / closes[0] - 1) / (statistics.pstdev(rets) * math.sqrt(252))
    m6 = (closes[-1] / closes[126] - 1) / (statistics.pstdev(rets[126:]) * math.sqrt(252))
    # closed form: 63 pairs of (1.010 x 0.995) then 63 pairs of (1.002 x 0.999)
    total = (1.010 * 0.995) ** 63 * (1.002 * 0.999) ** 63
    assert closes[-1] / closes[0] == pytest.approx(total, rel=1e-12)
    # by hand: 12M return = 1.00495^63 x 1.000998^63 - 1 = 45.34%; daily log returns +0.995% / -0.501% then
    # +0.200% / -0.100% -> st.dev 0.5485% a day = 8.707% a year -> 0.4534 / 0.08707 = 5.208.
    # 6M: return 6.486%; st.dev 0.1499% a day = 2.380% a year -> 0.06486 / 0.02380 = 2.725
    assert closes[-1] / closes[0] - 1 == pytest.approx(0.4534, abs=5e-4)
    assert m12 == pytest.approx(5.2079, abs=5e-4) and m6 == pytest.approx(2.7252, abs=5e-4)
    feats, missing = scoring.price_features(closes, {**scoring.DEFAULTS})
    assert missing == []
    assert feats["mom_12m"] == pytest.approx(m12, rel=1e-12)     # mutation M01 (12M computed on the 6M window) fails here
    assert feats["mom_6m"] == pytest.approx(m6, rel=1e-12)
    assert abs(feats["mom_12m"] - feats["mom_6m"]) > 1.0         # the two windows really differ on this series
    assert feats["vol_12m"] == pytest.approx(statistics.pstdev(rets) * math.sqrt(252), rel=1e-12)
    assert scoring.vol_adjusted_return(closes, 252) == pytest.approx(m12, rel=1e-12)
    assert scoring.vol_adjusted_return(closes[:200], 252) is None            # not enough history: no number


def test_code13_symbol_prices_and_regime_cut_at_the_data_date(env):
    ps = prices.PriceStore(env["store"])
    syms = symbols_of(env)
    cal = ps.calendar(syms)
    asof = cal[-3]                                               # two sessions before the last bar
    sym = next(s for s in syms if ps.adj(s) and ps.adj(s)[-1]["date"] == cal[-1])
    p = prices.symbol_prices(ps, sym, asof, cal, H.MODEL)
    upto = [b["close"] for b in ps.adj(sym) if b["date"] <= asof]
    assert p["last"] == asof and p["closes"] == upto and len(upto) == len(ps.adj(sym)) - 2      # mutation M12
    reg = prices.regime(ps, asof, 200, "T", calendar=cal, cfg=H.MODEL)
    idx = [b for b in ps.index(prices.REGIME_INDEX_FILE) if b["date"] <= asof]
    assert reg["asof"] == asof and reg["sessions"] == len(idx) and reg["close"] == idx[-1]["close"]   # mutation M22
    assert reg["ema200"] == scoring.regime_state([b["close"] for b in idx], 200)["ema200"]
