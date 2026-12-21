"""04-6 (audit 22 Dec 2026): an algo EXIT is a warning for a stock Jay may hold, so it is worked out for every universe
stock with clean data, also outside the rank model's liquidity screen; where the data gate fails the stock is named
'not checked'. BUY signals stay inside the screen. SYNTHETIC data."""
import datetime as dt
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import IST, env, run  # noqa: E402

import validate_latest_json as vlj  # noqa: E402
from universe import store  # noqa: E402

FRIDAY = dt.datetime(2026, 12, 4, 19, 30, tzinfo=IST)
CLEAN_OUTSIDE = {"LIQUIDITY_BOTTOM_10PCT", "LENDER_TYPE_UNRESOLVED"}         # unranked, but the prices are clean
NOT_CLEAN = {"CORPORATE_ACTIONS_UNVERIFIED", "DEMERGER_UNADJUSTED_REVIEW", "PRICE_GAPS_IN_LOOKBACK", "STALE_PRICES"}


def having(doc, codes):
    return {w["symbol"] for w in doc["watchlist"] if not w["rank"] and codes & set(w["reasons"])}


def crash(e, sym):
    """The last close falls far below every earlier one (a 52-week low) on normal volume."""
    root = Path(e["store"])
    for p, cols in ((store.raw_path(root, sym), store.RAW_COLUMNS), (store.adj_path(root, sym), store.ADJ_COLUMNS)):
        bars = store.read_bars(p)
        low = min(b["low"] for b in bars) * 0.8
        bars[-1].update(open=low * 1.01, high=low * 1.02, low=low * 0.99, close=low)
        store.write_gz(p, store.to_csv_bytes(bars, cols))


def test_exit_signal_published_for_stock_dropped_by_the_liquidity_screen(tmp_path):
    e = env(tmp_path, now=FRIDAY)
    first = run(e, now=FRIDAY, mode="evening")["doc"]
    dropped = sorted(w["symbol"] for w in first["watchlist"] if "LIQUIDITY_BOTTOM_10PCT" in w["reasons"])
    assert dropped
    crash(e, dropped[0])
    doc = run(e, now=FRIDAY, mode="evening")["doc"]
    assert not vlj.validate(doc, require_version="2.1")
    a = doc["algo"]
    assert "LIQUIDITY_BOTTOM_10PCT" in next(w["reasons"] for w in doc["watchlist"] if w["symbol"] == dropped[0])
    mine = [s for s in a["signals"] if s["symbol"] == dropped[0]]
    assert "low52_breakdown" in {s["strategy"] for s in mine}
    assert all(s["side"] == "EXIT" and s["outside_screen"] is True and s["signal_at"] == "2026-12-04" for s in mine)
    # the rank model's own stocks keep their rows without the mark, and no BUY comes from outside the screen
    inside = {w["symbol"] for w in doc["watchlist"]} - having(doc, CLEAN_OUTSIDE | NOT_CLEAN)
    assert all(("outside_screen" in s) == (s["symbol"] not in inside) for s in a["signals"])
    assert all(s["symbol"] in inside for s in a["signals"] if s["side"] == "BUY")
    assert a["counts"]["signals"] == len(a["signals"]) and \
        a["counts"]["exit"] == sum(1 for s in a["signals"] if s["side"] == "EXIT")
    # a stock whose data gate failed is named, never silent
    gated = having(doc, NOT_CLEAN)
    named = {x["symbol"]: x["reasons"] for x in a["exit_not_checked"]}
    assert gated and gated == set(named) and all(named.values())
    assert set(named).isdisjoint(s["symbol"] for s in a["signals"])


def test_a_fault_outside_the_screen_never_stops_the_algo_section(tmp_path, monkeypatch):
    from decision import pipeline
    e = env(tmp_path, now=FRIDAY)
    monkeypatch.setattr(pipeline, "_outside_signals", lambda **kw: 1 / 0)
    doc = run(e, now=FRIDAY, mode="evening")["doc"]
    assert not vlj.validate(doc, require_version="2.1")
    a = doc["algo"]
    out = having(doc, CLEAN_OUTSIDE | NOT_CLEAN)
    assert a["strategies"] and {x["symbol"] for x in a["exit_not_checked"]} == out
    assert "ZeroDivisionError" in doc["pipeline_status"]["sources"]["algo_engine"]["outside_screen_error"]
