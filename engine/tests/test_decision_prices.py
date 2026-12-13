"""Step 3 stage 1: Nifty 500 universe + market-data store -> prices, gates, liquidity, regime, calendar.
SYNTHETIC store only (engine/decision/synthetic.py); never market evidence."""
import datetime as dt
import json

import pytest

from decision_helpers import ASOF, ENGINE, HOLIDAYS, MODEL, env
from decision import calendar as cal
from decision import prices


@pytest.fixture(scope="module")
def syn(tmp_path_factory):
    e = env(tmp_path_factory.mktemp("prices"))
    ps = prices.PriceStore(e["store"])
    syms = [u["symbol"] for u in prices.load_universe(e["universe"])]
    return e, ps, syms, ps.calendar(syms)


def test_real_universe_file_loads_with_financial_types():
    u = prices.load_universe(ENGINE / "config" / "universe" / "nifty500.csv")
    assert len(u) == 500 and len({x["symbol"] for x in u}) == 500
    fin = [x for x in u if x["is_financial"]]
    assert len(fin) == 98
    assert sum(1 for x in fin if x["financial_type"] == "") == 0           # 3A resolved the 23 lender types (PR #10)
    assert all(x["financial_type"] == "none" for x in u if not x["is_financial"])
    assert all(x["sector"] for x in u)


def test_missing_store_is_a_store_error(tmp_path):
    with pytest.raises(prices.StoreError):
        prices.PriceStore(tmp_path / "nothing")
    with pytest.raises(prices.StoreError):
        prices.load_universe(tmp_path / "none.csv")


def test_normal_symbol_uses_adjusted_closes_up_to_asof(syn):
    e, ps, syms, calendar = syn
    p = prices.symbol_prices(ps, "SYN050", ASOF.isoformat(), calendar, MODEL)
    assert p["ok"] and p["last"] == "2026-12-04" and p["gaps"] == 0
    assert p["closes"] == [b["close"] for b in ps.adj("SYN050")]


@pytest.mark.parametrize("sym,reason,missing", [
    ("SYNCAUNV", "CORPORATE_ACTIONS_UNVERIFIED", "corporate_actions"),
    ("SYNSTALE", "STALE_PRICES", "price_history_current"),
    ("SYNGAPPY", "PRICE_GAPS_IN_LOOKBACK", "price_history_gaps"),
    ("NOSUCH", "PRICE_SOURCE_FAILED", "price_history")])
def test_price_gates(syn, sym, reason, missing):
    e, ps, syms, calendar = syn
    p = prices.symbol_prices(ps, sym, ASOF.isoformat(), calendar, MODEL)
    assert not p["ok"] and p["reasons"] == [reason] and p["missing"] == [missing]


def test_gap_threshold_comes_from_model_json(syn):
    e, ps, syms, calendar = syn
    assert MODEL["max_price_gap_sessions_12m"] == 5 and "PRICE_GAPS_IN_LOOKBACK" in MODEL["max_price_gap_note"]
    p = prices.symbol_prices(ps, "SYNGAPPY", ASOF.isoformat(), calendar, {**MODEL, "max_price_gap_sessions_12m": 12})
    assert p["ok"] and "PRICE_GAPS_12_OF_253" in p["flags"]                 # 12 gaps allowed -> ranked, flagged
    p = prices.symbol_prices(ps, "SYNGAPPY", ASOF.isoformat(), calendar, {**MODEL, "max_price_gap_sessions_12m": 11})
    assert not p["ok"]


def test_demerger_in_lookback_is_insufficient_data(syn):
    """G001 phase 1 (B1-1): an unadjusted demerger ex-date inside the 253-session lookback (SYNTHETIC store: 330
    sessions, ex-date 40 sessions ago) takes the stock out of the percentile pool - INSUFFICIENT_DATA with reason
    DEMERGER_UNADJUSTED_REVIEW - so its false momentum can neither rank it nor shift other stocks' percentiles."""
    e, ps, syms, calendar = syn
    asof = ASOF.isoformat()
    ex = ps.entry("SYNDEMRG")["flags"][0].split()[1]
    assert len([d for d in calendar if d <= asof]) >= 253 and ex in calendar[-253:]
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert not p["ok"] and p["reasons"] == ["DEMERGER_UNADJUSTED_REVIEW"] and p["missing"] == ["demerger_price_factor"]
    assert f"DEMERGER_UNADJUSTED_REVIEW {ex}" in p["flags"] and p["closes"] == []
    assert p["last_close"] == ps.adj("SYNDEMRG")[-1]["close"]              # the close is still shown (held stock)
    # control: the same store with a lookback that ends before the ex-date -> ranked as before
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, {**MODEL, "lookback_sessions": 30})
    assert p["ok"] and not any(f.startswith("DEMERGER_UNADJUSTED_REVIEW") for f in p["flags"])


def test_liquidity_drops_bottom_10pct_from_raw_traded_value(syn):
    e, ps, syms, calendar = syn
    liq = prices.liquidity_screen(ps, syms, ASOF.isoformat())
    dropped = sorted(s for s, r in liq["by_symbol"].items() if r["status"] == "DROP_BOTTOM_10PCT")
    assert dropped == [f"SYNILQ{i:02d}" for i in range(1, 16)]
    assert liq["summary"]["dropped"] == 15 and liq["summary"]["ranked"] == len(syms)


def test_corporate_actions_block_for_the_browser(syn):
    e, ps, syms, calendar = syn
    ca = prices.corporate_actions_block(ps.entry("SYN010"))
    assert ca["checked_to"] == "2026-12-04" and ca["events"][0]["kind"] == "BONUS" and ca["events"][0]["factor"] == 0.5
    assert prices.corporate_actions_block(ps.entry("SYNCAUNV")) is None       # unverified -> browser: check cost basis
    assert prices.corporate_actions_block({"corporate_actions": {"status": "ok", "checked_from": "2025-01-01",
                                                                 "checked_to": "2026-01-01", "split_bonus_events": [
        {"exDate": "2025-06-01", "actionType": "SPLIT", "adjustmentFactor": None},
        {"exDate": "2024-06-01", "actionType": "SPLIT", "adjustmentFactor": 0.2}]}})["events"] == \
        [{"ex_date": "2025-06-01", "kind": "SPLIT", "factor": None}]          # null factor kept, outside window dropped


def test_regime_and_price_history_from_store(syn):
    e, ps, syms, calendar = syn
    r = prices.regime(ps, ASOF.isoformat(), 200, "SYNTHETIC_TEST_ONLY")
    assert r["state"] in ("RISK_ON", "RISK_OFF") and r["asof"] == "2026-12-04" and r["sessions"] == 330
    ph = prices.price_history(ps, ["SYN001", "SYNSTALE"], calendar, ASOF.isoformat(), 260)
    assert len(ph["dates"]) == 260 and ph["dates"][-1] == "2026-12-04"
    assert len(ph["closes"]["SYN001"]) == 260 and ph["closes"]["SYNSTALE"][-1] is None
    assert all(v == round(v, 2) for v in ph["closes"]["SYN001"])


def test_calendar_next_open_week_end_and_edition():
    assert cal.next_session("2026-12-04", HOLIDAYS) == dt.date(2026, 12, 7)          # Fri -> Mon
    assert cal.next_session("2026-12-24", HOLIDAYS) == dt.date(2026, 12, 28)         # 25 Dec holiday (NSE circular)
    assert cal.is_week_end_session("2026-12-04", HOLIDAYS)
    assert cal.is_week_end_session("2026-12-24", HOLIDAYS)                           # Thursday before a Friday holiday
    assert not cal.is_week_end_session("2026-12-03", HOLIDAYS)
    assert cal.week_end_on_or_before("2026-12-06", HOLIDAYS) == dt.date(2026, 12, 4)
    assert cal.edition_date("2026-12-05") == dt.date(2026, 12, 4)                    # Saturday -> Friday's papers
    assert cal.edition_date("2026-12-07") == dt.date(2026, 12, 7)


def test_model_json_step3_keys_documented():
    m = json.loads((ENGINE / "config" / "model.json").read_text())
    assert m["paused"] is False and "PAUSED" in m["paused_note"]
    sr = m["sell_rules"]
    assert (sr["buy_top_n"], sr["hold_rank"], sr["positions"], sr["position_weight_pct"], sr["sector_cap_pct"]) == \
        (20, 40, 20, 5, 25)
    assert (sr["stop_loss_from_entry_pct"], sr["stop_loss_from_high_pct"], sr["trim_above_weight_pct"],
            sr["trim_to_weight_pct"], sr["ltcg_delay_rank_band"], sr["ltcg_delay_days"]) == (18, 20, 10, 5, [41, 50], 30)
    sc = m["scorecard"]
    assert (sc["min_resolved_calls"], sc["cost_pct"], sc["prior_alpha"], sc["prior_beta"], sc["max_rank_move"],
            sc["eligible_rank_band"], sc["expiry_trading_days"]) == (30, 0.22, 10, 10, 5, [1, 60], 30)


# ---------------- G034 / G140 (B2-3): the shared unadjusted-event gate ----------------
def _store_with(e, sym, change):
    ps = prices.PriceStore(e["store"])
    ent = json.loads(json.dumps(ps.manifest["symbols"][sym]))
    change(ent)
    ps.manifest["symbols"][sym] = ent
    return ps


def test_residual_flag_in_window_blocks_buy(syn):
    """G034: the store's CA_RESIDUAL_ABOVE_12PCT <date> flag inside the 253-session lookback -> flag
    'CA_RESIDUAL_REVIEW <date>', INSUFFICIENT_DATA reason CA_RESIDUAL_REVIEW (so never BUY), close still shown;
    a residual date outside the lookback is ignored. main: nothing reads the flag (ranked, can be BUY)."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ex = [d for d in calendar if d <= asof][-40]
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("flags", []).append(f"CA_RESIDUAL_ABOVE_12PCT {ex}"))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    assert f"CA_RESIDUAL_REVIEW {ex}" in p["flags"]
    assert not p["ok"] and p["reasons"] == ["CA_RESIDUAL_REVIEW"] and p["missing"] == ["reviewed_corporate_action_row"]
    assert p["last_close"] == ps.adj("SYN050")[-1]["close"]
    old = [d for d in calendar if d <= asof][-300]
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("flags", []).append(f"CA_RESIDUAL_ABOVE_12PCT {old}"))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    assert p["ok"] and not any(f.startswith("CA_RESIDUAL") for f in p["flags"])


def test_large_dividend_in_window_is_flagged_but_still_ranked(syn):
    """G140: a dividend of at least model.json unadjusted_cash_event_min_share (2%) of the T-1 raw close inside the
    lookback -> flag 'UNADJUSTED_CASH_EVENT <date> DIVIDEND'; momentum stays price-only, so the stock is ranked."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    assert MODEL["unadjusted_cash_event_min_share"] == 0.02
    ps0 = prices.PriceStore(e["store"])
    raw = [b for b in ps0.raw("SYN050") if b["date"] <= asof]
    ex = raw[-30]["date"]
    amt = round(raw[-31]["close"] * 0.03, 2)
    div = {"exDate": ex, "actionType": "DIVIDEND", "purpose": f"Special Dividend - Rs {amt} Per Share"}
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("corporate_actions", {}).update(dividend_events=[div]))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    assert p["ok"] and f"UNADJUSTED_CASH_EVENT {ex} DIVIDEND" in p["flags"]


def test_adjusted_demerger_keeps_a_row_flag_and_is_ranked(syn):
    """G134 (B2-3): once a reviewed price-factor row has adjusted the series the store writes 'DEMERGER_ADJUSTED
    <ex-date>' in place of DEMERGER_UNADJUSTED: the stock is ranked normally (B1's gate honours the row) and the row
    keeps the flag 'DEMERGER_ADJUSTED <ex-date>' while the date is in the lookback (the browser checks old lots)."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ps0 = prices.PriceStore(e["store"])
    ex = ps0.entry("SYNDEMRG")["flags"][0].split()[1]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f"DEMERGER_ADJUSTED {ex}"]))
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert p["ok"] and f"DEMERGER_ADJUSTED {ex}" in p["flags"]
    assert not any(f.startswith("DEMERGER_UNADJUSTED") for f in p["flags"])
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, {**MODEL, "lookback_sessions": 30})
    assert p["ok"] and not any(f.startswith("DEMERGER_ADJUSTED") for f in p["flags"])


# ---------------- G157 (AR-E16): the event flags are built before every early return ----------------
class _GapStore(prices.PriceStore):
    """SYNTHETIC: the store with `drop` sessions of one symbol removed from BOTH its raw and adjusted series (lost
    bars: the next raw bar's previous close is the dropped bar's close, so the not-traded rule cannot excuse them)."""

    def __init__(self, root, sym, drop):
        super().__init__(root)
        self._sym, self._drop = sym, set(drop)

    def raw(self, sym):
        bars = super().raw(sym)
        return [b for b in bars if b["date"] not in self._drop] if sym == self._sym else bars

    def adj(self, sym):
        bars = super().adj(sym)
        return [b for b in bars if b["date"] not in self._drop] if sym == self._sym else bars


def test_demerger_flag_survives_price_gaps_gate(syn):
    """G157 (AR-E16): a stock with an unadjusted demerger inside the lookback AND more price gaps than
    max_price_gap_sessions_12m keeps reason PRICE_GAPS_IN_LOOKBACK, and its row now also carries the demerger flag
    (the browser reads only the row). main: the PRICE_GAPS return came before the flag was added."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ps0 = prices.PriceStore(e["store"])
    ex = ps0.entry("SYNDEMRG")["flags"][0].split()[1]
    upto = [d for d in calendar if d <= asof]
    drop = upto[-120:-113]                                   # 7 lost sessions (limit 5), well away from the ex-date
    assert len(drop) == 7 and MODEL["max_price_gap_sessions_12m"] == 5 and ex not in drop
    ps = _GapStore(e["store"], "SYNDEMRG", drop)
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert not p["ok"] and p["reasons"] == ["PRICE_GAPS_IN_LOOKBACK"] and p["missing"] == ["price_history_gaps"]
    assert "PRICE_GAPS_7_OF_253" in p["flags"]
    assert f"DEMERGER_UNADJUSTED_REVIEW {ex}" in p["flags"]


def test_demerger_flag_survives_stale_prices_gate(syn):
    """G157 (AR-E16): the same stock read one session after its last bar -> reason STALE_PRICES (unchanged) AND the
    demerger flag. main: the STALE_PRICES return came before the flag was added."""
    e, ps, syms, calendar = syn
    last = ps.adj("SYNDEMRG")[-1]["date"]
    asof = "2026-12-07"                                      # the next NSE session after Fri 4 Dec (no bar yet)
    assert last == "2026-12-04"
    ex = ps.entry("SYNDEMRG")["flags"][0].split()[1]
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert not p["ok"] and p["reasons"] == ["STALE_PRICES"] and p["missing"] == ["price_history_current"]
    assert p["last"] == last and p["last_close"] == ps.adj("SYNDEMRG")[-1]["close"]
    assert f"DEMERGER_UNADJUSTED_REVIEW {ex}" in p["flags"]
