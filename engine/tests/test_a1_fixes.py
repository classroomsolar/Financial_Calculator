"""Audit A1 fixes (D86 step 2): G157 / AR-E16 - an engine row that an earlier gate excludes (liquidity, price gaps)
still carries the demerger flag the browser's holding verdict reads. SYNTHETIC data only."""
import json

import pytest

from decision_helpers import ASOF, ENGINE, MODEL, env, run
from decision import pipeline, prices
from universe import store

VEC = json.loads((ENGINE.parent / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
HR = {v["id"]: v for v in VEC.get("holding_rows") or []}


def _illiquid(store_dir, sym, volume=10):
    """Rewrite one symbol's RAW bars with a tiny volume / traded value (the liquidity screen reads only raw/), so the
    stock falls into the bottom 10% band; the adjusted series is not touched."""
    path = store.raw_path(store_dir, sym)
    bars = store.read_bars(path)
    for b in bars:
        b["volume"] = volume
        b["traded_value"] = round(b["close"] * volume, 2)
    store.write_gz(path, store.to_csv_bytes(bars, store.RAW_COLUMNS))


@pytest.fixture(scope="module")
def liquidity_case(tmp_path_factory):
    e = env(tmp_path_factory.mktemp("a1_liq"))
    _illiquid(e["store"], "SYNDEMRG")
    res = run(e)
    rows = {r["symbol"]: r for r in res["doc"]["watchlist"]}
    ex = prices.PriceStore(e["store"]).entry("SYNDEMRG")["flags"][0].split()[1]
    return rows["SYNDEMRG"], ex


def test_liquidity_avoid_row_keeps_the_demerger_flag(liquidity_case):
    """G157 (AR-E16): SYNDEMRG (unadjusted demerger inside the lookback) pushed into the bottom-10% liquidity band ->
    its row is AVOID / LIQUIDITY_BOTTOM_10PCT with LIQUIDITY_RANK_<n> AND 'DEMERGER_UNADJUSTED_REVIEW <ex>'.
    main: the liquidity row was built without the price flags (the browser then gave RANK_EXIT on it)."""
    r, ex = liquidity_case
    assert r["decision"] == "AVOID" and r["reasons"] == ["LIQUIDITY_BOTTOM_10PCT"] and r["rank"] is None
    assert any(f.startswith("LIQUIDITY_RANK_") for f in r["flags"])
    assert f"DEMERGER_UNADJUSTED_REVIEW {ex}" in r["flags"]


def _names(flags):
    """Flag names without their dates / counts ('PRICE_GAPS_7_OF_253' -> 'PRICE_GAPS', 'X 2026-01-01' -> 'X')."""
    out = set()
    for f in flags:
        head = str(f).split()[0]
        for stem in ("PRICE_GAPS_", "LIQUIDITY_RANK_"):
            if head.startswith(stem):
                head = stem.rstrip("_")
        out.add(head)
    return out


def test_vector_liquidity_row_matches_the_engine_row(liquidity_case):
    """The browser vector holding_verdict_demerger_liquidity_avoid is the row the engine now publishes: every flag
    name and reason of the vector row is on the engine row (dates / counts aside). main: the flag was missing."""
    r, _ = liquidity_case
    v = HR["holding_verdict_demerger_liquidity_avoid"]["row"]
    assert r["decision"] == v["decision"] and set(v["reasons"]) <= set(r["reasons"])
    assert _names(v["flags"]) <= _names(r["flags"]), (v["flags"], r["flags"])


def test_vector_price_gaps_row_matches_the_engine_row(tmp_path):
    """Same for holding_verdict_demerger_price_gaps: SYNDEMRG with 7 lost sessions (limit 5), the row built exactly
    as the pipeline builds an excluded price row."""
    from test_decision_prices import _GapStore
    e = env(tmp_path)
    ps0 = prices.PriceStore(e["store"])
    syms = [u["symbol"] for u in prices.load_universe(e["universe"])]
    calendar = ps0.calendar(syms)
    asof = ASOF.isoformat()
    upto = [d for d in calendar if d <= asof]
    ps = _GapStore(e["store"], "SYNDEMRG", upto[-120:-113])
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    r = pipeline._excluded("SYNDEMRG", {}, p["reasons"], p["missing"], "SYNTHETIC", p["last"], flags=p["flags"],
                           close=p["last_close"])
    v = HR["holding_verdict_demerger_price_gaps"]["row"]
    assert r["decision"] == v["decision"] and set(v["reasons"]) <= set(r["reasons"])
    assert set(v["missing"]) <= set(r["missing"])
    assert _names(v["flags"]) <= _names(r["flags"]), (v["flags"], r["flags"])


def test_vector_old_lot_row_matches_the_engine_row(tmp_path):
    """G159 (AR-W17): the browser vector holding_verdict_demerger_old_lot_unchecked is the row the engine publishes for
    a demerger adjusted 300 sessions back: the DEMERGER_ADJUSTED flag is on it (main: it lapsed after 253 sessions)."""
    e = env(tmp_path)
    ps = prices.PriceStore(e["store"])
    syms = [u["symbol"] for u in prices.load_universe(e["universe"])]
    calendar = ps.calendar(syms)
    asof = ASOF.isoformat()
    old = [d for d in calendar if d <= asof][-300]
    ps.manifest["symbols"]["SYNDEMRG"] = {**ps.manifest["symbols"]["SYNDEMRG"], "flags": [f"DEMERGER_ADJUSTED {old}"]}
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    v = HR["holding_verdict_demerger_old_lot_unchecked"]
    assert p["ok"] and v["row"]["reasons"] == p["reasons"] == []
    assert _names(v["row"]["flags"]) <= _names(p["flags"]), (v["row"]["flags"], p["flags"])
    assert v["holding"]["buy_date"] < old and v["row"]["flags"][0].split()[1] < v["row"]["asof"]


def test_validator_fails_a_duplicated_action_row(tmp_path):
    """G160 (AR-E18): two actions rows with the same symbol, action and rule (e.g. WATCH / DATA twice) are a state the
    engine must never write: the validator FAILs. main: no duplicate check (only BUY was checked)."""
    import validate_latest_json as vlj
    doc = run(env(tmp_path))["doc"]
    assert not [e for e in vlj.validate(doc, "2.1") if e.startswith("FAIL")]
    watch = [a for a in doc["actions"] if a["action"] == "WATCH"]
    assert watch
    bad = json.loads(json.dumps(doc))
    bad["actions"].append(json.loads(json.dumps(watch[0])))
    errs = vlj.validate(bad, "2.1")
    assert any("more than one actions row" in e and watch[0]["symbol"] in e for e in errs), errs
    ok = json.loads(json.dumps(doc))                          # the same symbol with a different rule is fine
    other = json.loads(json.dumps(watch[0]))
    other["rule"] = "D20" if other["rule"] != "D20" else "DATA"
    ok["actions"].append(other)
    assert not any("more than one actions row" in e for e in vlj.validate(ok, "2.1"))
