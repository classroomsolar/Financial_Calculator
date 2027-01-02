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
    # control: the same store with a lookback that ends before the ex-date -> ranked as before; G159 (AR-W17,
    # changed on purpose in D86 step 2): the row flag stays while the ex-date is in the 260-session price history
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, {**MODEL, "lookback_sessions": 30})
    assert p["ok"] and f"DEMERGER_UNADJUSTED_REVIEW {ex}" in p["flags"]
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, {**MODEL, "lookback_sessions": 30,
                                                             "price_history_sessions": 30})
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
    assert m["paused"] in (False, True) and "PAUSED" in m["paused_note"]
    sr = m["sell_rules"]
    assert (sr["buy_top_n"], sr["hold_rank"], sr["positions"], sr["position_weight_pct"], sr["sector_cap_pct"]) == \
        (20, 40, 20, 5, 25)
    assert (sr["stop_loss_from_entry_pct"], sr["stop_loss_from_high_pct"], sr["trim_above_weight_pct"],
            sr["trim_to_weight_pct"], sr["ltcg_delay_rank_band"], sr["ltcg_delay_days"]) == (18, 20, 10, 10, [41, 50], 30)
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


def test_unexplained_move_gates_like_a_residual_until_cleared(syn, monkeypatch):
    """07-2: the store's UNEXPLAINED_MOVE <date> (a jump no corporate action explains) inside the lookback -> no rank, no
    BUY, the series is cut there; a CLEARED row in series_review.json (a real fall) puts the stock back."""
    from universe import ca_overrides
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ex = [d for d in calendar if d <= asof][-40]

    def add(ent):
        ent.setdefault("flags", []).append(f"UNEXPLAINED_MOVE {ex}")
    p = prices.symbol_prices(ps := _store_with(e, "SYN050", add), "SYN050", asof, calendar, MODEL)
    assert not p["ok"] and p["reasons"] == ["CA_RESIDUAL_REVIEW"] and f"CA_RESIDUAL_REVIEW {ex}" in p["flags"]
    assert p["last_close"] == ps.adj("SYN050")[-1]["close"]
    assert prices.series_cut(ps.entry("SYN050"), asof) == ex and prices.unexplained_dates(ps.entry("SYN050")) == [ex]
    man = json.loads((prices.Path(e["store"]) / "manifest.json").read_text())
    monkeypatch.setattr(prices.store, "load_json", lambda path, default: add(man["symbols"]["SYN050"]) or man)
    monkeypatch.setattr(ca_overrides, "cleared_moves", lambda *a: {("SYN050", ex)})
    ps = prices.PriceStore(e["store"])
    assert prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)["ok"] and prices.unexplained_dates(ps.entry("SYN050")) == []


def test_residual_flag_in_window_blocks_buy(syn):
    """G034: the store's CA_RESIDUAL_ABOVE_12PCT <date> flag inside the 253-session lookback -> flag
    'CA_RESIDUAL_REVIEW <date>', INSUFFICIENT_DATA reason CA_RESIDUAL_REVIEW (so never BUY), close still shown;
    a residual date outside the lookback does not touch the ranking, but stays on the row (07-2): the browser needs it for
    a lot Jay bought before that date."""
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
    assert p["ok"] and p["reasons"] == [] and [f for f in p["flags"] if f.startswith("CA_RESIDUAL")] == [f"CA_RESIDUAL_REVIEW {old}"]


def test_an_old_jump_clears_only_when_the_lot_is_marked_checked():
    from decision import todays_list as tl
    row = {"asof": "2026-12-21", "flags": ["CA_RESIDUAL_REVIEW 2024-01-10"]}
    lot = {"type": "STOCK", "buy_date": "2023-06-01"}
    assert tl.price_jump_alert(lot, row)["dates"] == ["2024-01-10"]
    assert tl.price_jump_alert({**lot, "cost_basis_checked": True}, row) is None
    assert tl.price_jump_alert({**lot, "buy_date": "2024-06-01"}, row) is None
    new = {**row, "flags": ["CA_RESIDUAL_REVIEW 2026-03-09"]}            # still inside the look-back of the trailing stop
    assert tl.price_jump_alert({**lot, "cost_basis_checked": True}, new)["dates"] == ["2026-03-09"]


def test_cleared_series_review_row_reopens_the_live_gate(syn, tmp_path, monkeypatch):
    """03-5: a residual date the D15 series review CLEARED (CUPID 2026-03-09: a real 13.9% rise) no longer blocks the
    stock in the live list, as in the backtest. EXCLUDE, no row for that date / symbol, or an unreadable file: blocked."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ex, other = [d for d in calendar if d <= asof][-40], [d for d in calendar if d <= asof][-41]
    review = tmp_path / "series_review.json"
    monkeypatch.setattr(prices, "SERIES_REVIEW", review)
    flag = {"flag": "CA_RESIDUAL_ABOVE_12PCT"}

    def check(rows):
        review.write_text(rows if isinstance(rows, str) else json.dumps({"rows": rows}), encoding="utf-8")
        ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("flags", []).append(f"CA_RESIDUAL_ABOVE_12PCT {ex}"))
        return prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL), ps

    p, ps = check([{"symbol": "SYN050", "date": ex, "decision": "CLEARED", **flag}])
    assert p["ok"] and p["reasons"] == [] and not any(f.startswith("CA_RESIDUAL") for f in p["flags"])
    assert prices.residual_dates(ps.entry("SYN050")) == [] and prices.series_cut(ps.entry("SYN050"), asof) is None
    for rows in ([{"symbol": "SYN050", "date": ex, "decision": "EXCLUDE", **flag}],
                 [{"symbol": "SYN050", "date": other, "decision": "CLEARED", **flag}],
                 [{"symbol": "SYN051", "date": ex, "decision": "CLEARED", **flag}],
                 [{"symbol": "SYN050", "date": ex, "decision": "CLEARED", "flag": "DEMERGER_UNADJUSTED"}],
                 [{"symbol": "SYN050", "date": ex, "decision": "CLEARED", **flag},
                  {"symbol": "SYN050", "date": ex, "decision": "EXCLUDE", **flag}],
                 [], "not json", "[1]"):
        p, ps = check(rows)
        assert not p["ok"] and p["reasons"] == ["CA_RESIDUAL_REVIEW"], rows
        assert prices.residual_dates(ps.entry("SYN050")) == [ex]


def test_the_committed_series_review_clears_cupid_and_keeps_the_excluded_rows_blocked():
    done = prices.cleared_residuals()
    assert ("CUPID", "2026-03-09") in done
    assert ("PNBHOUSING", "2023-04-05") not in done and ("MAHLOG", "2025-07-23") not in done


def test_large_dividend_in_window_is_flagged_but_still_ranked(syn):
    """G140 -> G158 (AR-E17; changed on purpose in D86 step 2): a 3% dividend whose amount NSE's text gives is ADJUSTED,
    not gated: the row carries 'CASH_EVENT_FACTOR <date> DIVIDEND <1 - D / T-1 close, 6 dp>' (the browser adjusts the
    entry and the peak with it) and no UNADJUSTED_CASH_EVENT; momentum stays price-only, so the stock is ranked."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    assert MODEL["cash_event_unread_watch_sessions"] == 20 and "unadjusted_cash_event_min_share" not in MODEL
    ps0 = prices.PriceStore(e["store"])
    raw = [b for b in ps0.raw("SYN050") if b["date"] <= asof]
    ex = raw[-30]["date"]
    amt = round(raw[-31]["close"] * 0.03, 2)
    div = {"exDate": ex, "actionType": "DIVIDEND", "purpose": f"Special Dividend - Rs {amt} Per Share"}
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("corporate_actions", {}).update(dividend_events=[div]))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    f = 1 - round(amt / raw[-31]["close"], 6)
    assert p["ok"] and f"CASH_EVENT_FACTOR {ex} DIVIDEND {f:.6f}" in p["flags"]
    assert not any(x.startswith("UNADJUSTED_CASH_EVENT") for x in p["flags"])


def test_cash_event_flags_read_factor_window_and_unread_for_20_sessions(syn):
    """G158: CASH_EVENT_FACTOR for every read event the store knows on or before the data date (lead ruling, D86 step 2:
    no 260-session limit - changed on purpose - so the browser adjusts the entry of a lot older than price_history,
    as the engine does); UNADJUSTED_CASH_EVENT only for an unread amount inside the last
    cash_event_unread_watch_sessions (20) sessions. The stock stays ranked."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    upto = [d for d in calendar if d <= asof]
    ps0 = prices.PriceStore(e["store"])
    rawd = {b["date"]: b for b in ps0.raw("SYN050")}
    prev = {d: upto[i - 1] for i, d in enumerate(upto) if i}
    rd = lambda d: f"Dividend - Rs {round(rawd[prev[d]]['close'] * 0.01, 2)} Per Share"   # noqa: E731
    divs = [{"exDate": upto[-258], "actionType": "DIVIDEND", "purpose": rd(upto[-258])},      # read, beyond 253
            {"exDate": upto[-262], "actionType": "DIVIDEND", "purpose": rd(upto[-262])},      # read, beyond 260 too
            {"exDate": upto[-10], "actionType": "DIVIDEND", "purpose": "Interim Dividend"},   # unread, inside 20
            {"exDate": upto[-25], "actionType": "DIVIDEND", "purpose": "Interim Dividend"}]   # unread, older
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("corporate_actions", {}).update(dividend_events=divs))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    assert p["ok"]
    fac = [x for x in p["flags"] if x.startswith("CASH_EVENT_FACTOR")]
    assert [x.split()[1] for x in fac] == [upto[-262], upto[-258]] and {x.split()[2] for x in fac} == {"DIVIDEND"}
    assert all(0.98 < float(x.split()[3]) < 1.0 for x in fac)
    assert [x for x in p["flags"] if x.startswith("UNADJUSTED_CASH_EVENT")] == \
        [f"UNADJUSTED_CASH_EVENT {upto[-10]} DIVIDEND"]


class _CAPs:
    """SYNTHETIC minimal store: one symbol, close 100 every session, the given corporate-action rows."""

    def __init__(self, divs=(), others=(), factors=()):
        days = ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09"]
        self.bars = [{"date": d, "close": 100.0} for d in days]
        self.ca = {"status": "ok", "dividend_events": list(divs), "other_events": list(others),
                   "price_factors": list(factors)}

    def entry(self, sym):
        return {"status": "ok", "flags": [], "corporate_actions": self.ca}

    def raw(self, sym):
        return self.bars


def test_cash_adjustments_reads_dividends_and_exact_rights_only():
    """G158: read = a dividend with an amount (factor 1 - D / T-1 close) or a rights issue whose text gives the ratio
    and the exact price (factor TERP / P); unread = no amount, a premium-only rights price, or a factor outside (0, 1];
    a date a reviewed price-factor row adjusted is left out."""
    ps = _CAPs(divs=[{"exDate": "2026-03-03", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 2.5 Per Share"},
                     {"exDate": "2026-03-04", "actionType": "DIVIDEND", "purpose": "Interim Dividend"},
                     {"exDate": "2026-03-05", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 150 Per Share"}],
               others=[{"exDate": "2026-03-06", "actionType": "RIGHTS", "purpose": "Rights 1:4 @ Rs 20/-"},
                       {"exDate": "2026-03-09", "actionType": "RIGHTS", "purpose": "Rights 1:4 @ Premium Rs 20/-"}])
    ca = prices.cash_adjustments(ps, "AAA")
    read = {(r["ex_date"], r["kind"]): r for r in ca["read"]}
    assert set(read) == {("2026-03-03", "DIVIDEND"), ("2026-03-06", "RIGHTS")}
    assert read[("2026-03-03", "DIVIDEND")]["factor"] == pytest.approx(0.975)
    assert read[("2026-03-06", "RIGHTS")]["factor"] == pytest.approx(0.84)      # TERP (4 x 100 + 20) / 5 = 84
    unread = {(u["ex_date"], u["kind"]) for u in ca["unread"]}
    assert unread == {("2026-03-04", "DIVIDEND"), ("2026-03-05", "DIVIDEND"), ("2026-03-09", "RIGHTS")}
    ps = _CAPs(divs=[{"exDate": "2026-03-03", "actionType": "DIVIDEND", "purpose": "Dividend - Rs 2.5 Per Share"}],
               factors=[{"exDate": "2026-03-03"}])
    assert prices.cash_adjustments(ps, "AAA") == {"read": [], "unread": []}


def test_cash_adjustments_sees_rights_listed_as_other():
    """G235 (ST13-B2-6): NSE's MCP lists rights as actionType OTHER (every rights row in the market-data store,
    18 Dec 2026); the live stop-loss reads them: an exact-price text is read (factor TERP / P), a premium-only text
    is unread (WATCH DATA), an OTHER row that is not a rights text is not a cash event."""
    ps = _CAPs(others=[{"exDate": "2026-03-06", "actionType": "OTHER", "purpose": "Rights 1:4 @ Rs 20/-"},
                       {"exDate": "2026-03-09", "actionType": "OTHER", "purpose": "Rights 3:25 @ Premium Rs 20/-"},
                       {"exDate": "2026-03-05", "actionType": "OTHER", "purpose": "Scheme Of Arrangement"}])
    ca = prices.cash_adjustments(ps, "AAA")
    assert [(r["ex_date"], r["kind"]) for r in ca["read"]] == [("2026-03-06", "RIGHTS")]
    assert ca["read"][0]["factor"] == pytest.approx(0.84)
    assert [(u["ex_date"], u["kind"]) for u in ca["unread"]] == [("2026-03-09", "RIGHTS")]


def test_adjusted_demerger_keeps_a_row_flag_and_is_ranked(syn):
    """G134 (B2-3): once a reviewed price-factor row has adjusted the series the store writes 'DEMERGER_ADJUSTED
    <ex-date>' in place of DEMERGER_UNADJUSTED: the stock is ranked normally (B1's gate honours the row) and the row
    keeps the flag 'DEMERGER_ADJUSTED <ex-date>' (the browser checks old lots). G159 (AR-W17, changed on purpose in
    D86 step 2): the flag has no window any more - it stays when the lookback ends before the date."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    ps0 = prices.PriceStore(e["store"])
    ex = ps0.entry("SYNDEMRG")["flags"][0].split()[1]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f"DEMERGER_ADJUSTED {ex}"]))
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert p["ok"] and f"DEMERGER_ADJUSTED {ex}" in p["flags"]
    assert not any(f.startswith("DEMERGER_UNADJUSTED") for f in p["flags"])
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, {**MODEL, "lookback_sessions": 30})
    assert p["ok"] and f"DEMERGER_ADJUSTED {ex}" in p["flags"]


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


# ---------------- G159 (AR-W17): the browser guards do not lapse after the lookback ----------------
def test_adjusted_demerger_flag_has_no_window(syn):
    """G159 (AR-W17): 'DEMERGER_ADJUSTED <ex>' is published for every adjusted-demerger ex-date on or before the data
    date (here 300 sessions back, outside the 253-session lookback and the 260-session history), so the browser's
    G134 rule (stop-loss and trim off for a lot bought before it) lasts until holdings.csv says cost_basis_checked=yes.
    main: the flag lapsed with the lookback. A date after the data date is not published."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    upto = [d for d in calendar if d <= asof]
    old = upto[-300]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f"DEMERGER_ADJUSTED {old}", "DEMERGER_ADJUSTED 2026-12-07"]))
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert p["ok"] and f"DEMERGER_ADJUSTED {old}" in p["flags"]
    assert "DEMERGER_ADJUSTED 2026-12-07" not in p["flags"]


def test_unadjusted_demerger_flag_covers_the_price_history_span(syn):
    """G159 (AR-W17): 'DEMERGER_UNADJUSTED_REVIEW <ex>' is published while ex is inside the last
    max(lookback_sessions, price_history_sessions) sessions (253 vs 260), so the browser's 260-session trailing peak
    never holds the unadjusted pre-ex closes without a DEMERGER_CHECK. Ranking is still tied to the 253-session lookback:
    256 sessions back -> flag present AND the stock ranked (ok); 262 back -> no flag. main: no flag after 253."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    upto = [d for d in calendar if d <= asof]
    assert MODEL["lookback_sessions"] == 253 and MODEL["price_history_sessions"] == 260
    ex = upto[-256]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f"DEMERGER_UNADJUSTED {ex}"]))
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert p["ok"] and p["reasons"] == [] and f"DEMERGER_UNADJUSTED_REVIEW {ex}" in p["flags"]
    ex2 = upto[-262]
    ps = _store_with(e, "SYNDEMRG", lambda ent: ent.update(flags=[f"DEMERGER_UNADJUSTED {ex2}"]))
    p = prices.symbol_prices(ps, "SYNDEMRG", asof, calendar, MODEL)
    assert p["ok"] and not any(f.startswith("DEMERGER_UNADJUSTED_REVIEW") for f in p["flags"])


def test_old_read_dividend_factor_is_published_for_old_lots(syn):
    """G158 (lead ruling on concern 1): a read dividend about 300 sessions back - outside the 260-session price
    history - is still published as CASH_EVENT_FACTOR, so sellAlerts adjusts the entry of a lot bought before it
    exactly as rules.decide does (browser and engine agree). A date after the data date is not published."""
    e, _, syms, calendar = syn
    asof = ASOF.isoformat()
    upto = [d for d in calendar if d <= asof]
    ps0 = prices.PriceStore(e["store"])
    rawd = {b["date"]: b for b in ps0.raw("SYN050")}
    old = upto[-300]
    t1 = rawd[upto[-301]]["close"]
    amt = round(t1 * 0.04, 2)
    divs = [{"exDate": old, "actionType": "DIVIDEND", "purpose": f"Final Dividend - Rs {amt} Per Share"}]
    ps = _store_with(e, "SYN050", lambda ent: ent.setdefault("corporate_actions", {}).update(dividend_events=divs))
    p = prices.symbol_prices(ps, "SYN050", asof, calendar, MODEL)
    assert p["ok"] and f"CASH_EVENT_FACTOR {old} DIVIDEND {1 - round(amt / t1, 6):.6f}" in p["flags"]
