"""Tests for scoring.py and costs_tax.py. Synthetic numbers only - never market evidence."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from costs_tax import (add_months, financial_year, fy_tax, harvest_value, is_long_term,  # noqa: E402
                       load_constants, rate_on, trade_cost)
from scoring import WEIGHT_VARIANTS, rank_universe, regime_state  # noqa: E402


def closes(drift, n=300, wiggle=0.01, start=100.0):
    return [start * math.exp(drift * i + wiggle * math.sin(i)) for i in range(n)]


GOOD_FUND = {"roe_pct": 22, "roce_pct": 25, "ocf_to_pat": 1.1, "debt_to_equity": 0.1,
             "promoter_pledge_pct": 0, "pe": 20, "pe_5y_median": 25}
WEAK_FUND = {"roe_pct": 9, "roce_pct": 10, "ocf_to_pat": 0.5, "debt_to_equity": 1.4,
             "promoter_pledge_pct": 0, "pe": 40, "pe_5y_median": 30}
NEWS_OK = {"feed_available": True, "events": []}
RISK_ON = {"state": "RISK_ON"}


def stock(sym, fund=GOOD_FUND, drift=0.002, news=NEWS_OK, **kw):
    return {"symbol": sym, "fundamentals": dict(fund), "closes": closes(drift), "news": news, **kw}


class CostsTests(unittest.TestCase):
    def test_buy_cost_worked_example(self):
        r = trade_cost("buy", 100000, "2026-03-02", include_slippage=False)
        self.assertAlmostEqual(r["total_inr"], 142.3406, places=4)      # Groww's Rs 20 + 18% GST in it (P4-3)
        self.assertEqual({f.split(":")[0] for f in r["flags"]}, {"ASSUMED_RATE"})   # its charge of today, used for March

    def test_sell_cost_includes_dp_no_stamp(self):
        r = trade_cost("sell", 100000, "2026-03-02", include_slippage=False)
        self.assertEqual(r["parts_inr"]["stamp_duty"], 0.0)
        self.assertAlmostEqual(r["total_inr"], 150.9406, places=4)      # brokerage 23.60, DP 23.60

    def test_rate_change_date(self):
        old = trade_cost("buy", 100000, "2026-02-27", include_slippage=False)
        self.assertAlmostEqual(old["parts_inr"]["exchange_txn"], 2.97, places=4)

    def test_pre_history_is_flagged_approximate(self):
        # Audit A (AUD-A-12): NSE's own circular NSE/FA/56129 gives the rates from 1 Jan 2021, so only earlier dates
        # fall before the earliest entry (2023 now uses the sourced Rs 3.45 per lakh, not the 2024 rate)
        r = trade_cost("buy", 100000, "2020-12-31", include_slippage=False)
        self.assertIn("APPROXIMATE_RATE:exchange_txn_rate", r["flags"])
        r = trade_cost("buy", 100000, "2023-01-02", include_slippage=False)
        self.assertNotIn("APPROXIMATE_RATE:exchange_txn_rate", r["flags"])
        self.assertAlmostEqual(r["parts_inr"]["exchange_txn"], 3.45, places=4)

    def test_slippage_is_flagged_assumption(self):
        r = trade_cost("buy", 100000, "2026-03-02", liquidity_bucket="rank_101_200")
        self.assertAlmostEqual(r["parts_inr"]["slippage"], 150.0, places=4)
        self.assertIn("SLIPPAGE_IS_ASSUMPTION", r["flags"])

    def test_rejects_bad_input(self):
        for bad in (0, -5, float("nan"), True):
            with self.assertRaises(ValueError):
                trade_cost("buy", bad, "2026-03-02")
        with self.assertRaises(ValueError):
            trade_cost("hold", 100, "2026-03-02")

    def test_every_constant_has_source_and_date(self):
        k = load_constants()
        for group, items in k.items():
            if group.startswith("_") or group == "section_map_1961_to_2025":
                continue
            if group == "index_fund_tax_shadow":       # batch 6A.8: {"funds": {index: {field: entry}}}
                items = {f"{ix}.{f}": [e] for ix, fields in items["funds"].items() for f, e in fields.items()}
            for name, entries in items.items():
                if name.startswith("_"):
                    continue
                for e in entries:
                    self.assertIn("source", e, name)
                    self.assertIn("effective_from", e, name)
                    self.assertIn("status", e, name)

    def test_ppf_rate_expiry_is_detected(self):
        import frozen_config  # AUD-B-01: the config as on 11 Dec 2026 (a new live PPF entry must not break this)
        k = load_constants(frozen_config.FROZEN / "costs_tax.json")["other_instruments"]["ppf_rate"]
        self.assertFalse(rate_on(k, "2026-12-06")[1]["expired"])
        self.assertTrue(rate_on(k, "2027-01-05")[1]["expired"])


class HoldingPeriodTests(unittest.TestCase):
    def test_exactly_twelve_months_is_short_term(self):
        self.assertFalse(is_long_term("2025-01-31", "2026-01-31"))
        self.assertTrue(is_long_term("2025-01-31", "2026-02-01"))

    def test_leap_day(self):
        self.assertEqual(str(add_months(__import__("datetime").date(2024, 2, 29), 12)), "2025-02-28")
        self.assertTrue(is_long_term("2024-02-29", "2025-03-01"))

    def test_sell_before_buy_rejected(self):
        with self.assertRaises(ValueError):
            is_long_term("2026-01-02", "2026-01-01")

    def test_financial_year(self):
        self.assertEqual(financial_year("2026-03-31"), "FY2025-26")
        self.assertEqual(financial_year("2026-04-01"), "FY2026-27")


class TaxTests(unittest.TestCase):
    def test_basic_stcg_and_ltcg(self):
        r = fy_tax([{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 100000},
                    {"buy_date": "2024-06-01", "sell_date": "2025-12-01", "gain_inr": 200000}])
        # 1,00,000 x 20% + (2,00,000 - 1,25,000) x 12.5% = 29,375; x 1.04 = 30,550
        self.assertEqual(r["tax_inr"], 30550.0)
        self.assertEqual(r["fy"], "FY2025-26")

    def test_stcl_offsets_stcg_then_ltcg(self):
        r = fy_tax([{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 30000},
                    {"buy_date": "2025-07-01", "sell_date": "2025-12-02", "gain_inr": -50000},
                    {"buy_date": "2024-06-01", "sell_date": "2025-12-01", "gain_inr": 200000}])
        # ST: 30k - 30k = 0; remaining 20k STCL cuts LTCG to 1,80,000; minus 1,25,000 = 55,000
        self.assertEqual(r["stcg_taxable"], 0.0)
        self.assertEqual(r["ltcg_taxable"], 55000.0)
        self.assertEqual(r["tax_inr"], round(55000 * 0.125 * 1.04, 2))

    def test_ltcl_cannot_offset_stcg(self):
        r = fy_tax([{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 100000},
                    {"buy_date": "2024-06-01", "sell_date": "2025-12-01", "gain_inr": -50000}])
        self.assertEqual(r["tax_inr"], 20800.0)
        self.assertEqual(r["carry_forward_ltcl"], 50000.0)

    def test_rate_change_23_july_2024(self):
        r = fy_tax([{"buy_date": "2024-03-01", "sell_date": "2024-07-22", "gain_inr": 10000},
                    {"buy_date": "2024-03-01", "sell_date": "2024-07-23", "gain_inr": 10000}])
        self.assertEqual(r["tax_inr"], round((1500 + 2000) * 1.04, 2))

    def test_this_years_loss_is_used_before_the_carried_one(self):
        """06-9: LTCG 1,00,000, this year's LTCL 1,00,000, STCL 1,00,000 brought forward -> the carried STCL is kept."""
        def lt(gain, sell):
            return {"buy_date": "2025-01-06", "sell_date": sell, "gain_inr": gain}
        r = fy_tax([lt(100000, "2026-06-10"), lt(-100000, "2026-06-11")], carried_stcl=100000)
        self.assertEqual((r["carry_forward_stcl"], r["carry_forward_ltcl"], r["tax_inr"]), (100000.0, 0.0, 0.0))
        # brought-forward losses: the long-term one first; what is over goes on
        r = fy_tax([lt(100000, "2026-06-10")], carried_stcl=80000, carried_ltcl=70000)
        self.assertEqual((r["carry_forward_stcl"], r["carry_forward_ltcl"]), (50000.0, 0.0))

    def test_carried_loss_used(self):
        r = fy_tax([{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 100000}],
                   carried_stcl=40000)
        self.assertEqual(r["stcg_taxable"], 60000.0)

    def test_surcharge_capped_at_15pct(self):
        r = fy_tax([{"buy_date": "2025-06-01", "sell_date": "2025-12-01", "gain_inr": 100000}],
                   surcharge_rate=0.37)
        self.assertEqual(r["tax_inr"], round(20000 * 1.15 * 1.04, 2))

    def test_sales_across_years_rejected(self):
        with self.assertRaises(ValueError):
            fy_tax([{"buy_date": "2025-01-01", "sell_date": "2025-03-31", "gain_inr": 1},
                    {"buy_date": "2025-01-01", "sell_date": "2025-04-01", "gain_inr": 1}])

    def test_harvest_value(self):
        self.assertEqual(harvest_value(100000, "STCG", on="2026-12-06"), 20800.0)
        self.assertEqual(harvest_value(100000, "LTCG_ABOVE_EXEMPTION", on="2026-12-06"), 13000.0)
        self.assertEqual(harvest_value(0, "STCG", on="2026-12-06"), 0.0)
        self.assertEqual(harvest_value(100000, "STCG", loss_term="LT", on="2026-12-06"), 0.0)


class ScoringTests(unittest.TestCase):
    def universe(self):
        return [stock("A", drift=0.003), stock("B", drift=0.002), stock("C", WEAK_FUND, drift=0.0005),
                stock("D", WEAK_FUND, drift=-0.001)]

    def test_strong_quality_and_momentum_ranks_first(self):
        out = rank_universe(self.universe(), regime=RISK_ON, cfg={"top_n": 2, "hold_rank": 3})
        self.assertEqual([r["symbol"] for r in out], ["A", "B", "C", "D"])
        self.assertEqual([r["decision"] for r in out], ["BUY", "BUY", "HOLD", "AVOID"])
        self.assertTrue(all(r["real_trading_authorized"] is False for r in out))

    def test_regime_risk_off_blocks_new_buys(self):
        out = rank_universe(self.universe(), regime={"state": "RISK_OFF"}, cfg={"top_n": 2})
        self.assertNotIn("BUY", [r["decision"] for r in out])
        self.assertIn("REGIME_NO_NEW_BUYS", out[0]["reasons"])

    def test_unknown_regime_blocks_new_buys(self):
        out = rank_universe(self.universe(), regime=None, cfg={"top_n": 2})
        self.assertNotIn("BUY", [r["decision"] for r in out])

    def test_missing_data_never_buy(self):
        f = dict(GOOD_FUND); f.pop("roce_pct"); f.pop("pe")
        u = self.universe() + [stock("E", f, drift=0.004)]
        e = [r for r in rank_universe(u, regime=RISK_ON) if r["symbol"] == "E"][0]
        self.assertEqual(e["decision"], "INSUFFICIENT_DATA")
        self.assertIn("COMPLETENESS_GATE", e["reasons"])

    def test_one_missing_quality_input_still_scored(self):
        f = dict(GOOD_FUND); f.pop("pe")
        out = rank_universe([stock("A", f), stock("B", WEAK_FUND)], regime=RISK_ON)
        self.assertEqual(out[0]["symbol"], "A")
        self.assertEqual(out[0]["decision"], "BUY")

    def test_short_price_history_is_insufficient(self):
        s = stock("E"); s["closes"] = s["closes"][:200]
        e = [r for r in rank_universe(self.universe() + [s], regime=RISK_ON) if r["symbol"] == "E"][0]
        self.assertEqual(e["decision"], "INSUFFICIENT_DATA")

    def test_pledge_gate(self):
        f = dict(GOOD_FUND); f["promoter_pledge_pct"] = 5
        e = [r for r in rank_universe(self.universe() + [stock("E", f, drift=0.004)], regime=RISK_ON)
             if r["symbol"] == "E"][0]
        self.assertEqual(e["decision"], "AVOID")
        self.assertIn("PLEDGE_GATE", e["reasons"])

    def test_news_veto_blocks_buy(self):
        bad = {"feed_available": True, "events": [{"type": "auditor_resignation"}]}
        out = rank_universe([stock("A", news=bad, drift=0.003), stock("B", WEAK_FUND)], regime=RISK_ON)
        a = [r for r in out if r["symbol"] == "A"][0]
        self.assertEqual(a["decision"], "HOLD")
        self.assertIn("NEWS_VETO_REVIEW_REQUIRED", a["reasons"])

    def test_below_own_ema_blocks_buy(self):
        s = stock("A", drift=0.003)
        s["closes"] = s["closes"][:-1] + [s["closes"][-1] * 0.5]
        a = [r for r in rank_universe([s, stock("B", WEAK_FUND)], regime=RISK_ON) if r["symbol"] == "A"][0]
        self.assertNotEqual(a["decision"], "BUY")

    def test_financials_need_sector_model(self):
        out = rank_universe(self.universe() + [stock("BANK", is_financial=True)], regime=RISK_ON)
        b = [r for r in out if r["symbol"] == "BANK"][0]
        self.assertEqual(b["reasons"], ["SECTOR_MODEL_MISSING"])

    def test_weight_variants_valid_and_bad_weights_rejected(self):
        for w in WEIGHT_VARIANTS.values():
            rank_universe(self.universe(), regime=RISK_ON, weights=w)
        with self.assertRaises(ValueError):
            rank_universe(self.universe(), weights={"quality": 0.7, "momentum": 0.5, "low_vol": 0, "news": 0})

    def test_duplicate_symbol_rejected(self):
        with self.assertRaises(ValueError):
            rank_universe([stock("A"), stock("A")])

    def test_regime_state(self):
        self.assertEqual(regime_state(closes(0.001))["state"], "RISK_ON")
        self.assertEqual(regime_state(closes(-0.001))["state"], "RISK_OFF")
        self.assertEqual(regime_state(closes(0.001, n=100))["state"], "UNKNOWN")


class NseTickSizeTests(unittest.TestCase):
    """DH-2b (G150): the dated, sourced NSE tick table (NSE/CMTR/67133, 13 Mar 2025) and its band rule."""

    def setUp(self):
        import costs_tax
        self.ct = costs_tax
        self.live = load_constants()
        self.entries = self.live["trading_costs_equity_delivery_nse"]["nse_tick_size"]
        # the circular these tests check, by its date: a later table comes after it (audit 11-2)
        self.entry = next(e for e in self.entries if e["effective_from"] == "2025-04-15")
        self.value = self.entry["value"]

    def test_entry_is_dated_and_sourced_from_nse(self):
        e = self.entry
        self.assertEqual(e["effective_from"], "2025-04-15")
        self.assertTrue(e["source"].startswith("https://nsearchives.nseindia.com/content/circulars/CMTR67133.pdf"))
        self.assertIn("NSE/CMTR/67133", e["source_title"])
        self.assertEqual(e["status"], "VERIFIED")
        self.assertTrue(e["review_by"] and e["expiry_basis"] and e["read_on"] == "2026-12-17")
        self.assertEqual(self.value["basis"], "previous month's last trading day close")
        self.assertEqual([b["up_to"] for b in self.value["bands"]], [250, 1000, 5000, 10000, 20000, None])
        self.assertEqual([b["tick"] for b in self.value["bands"]], [0.01, 0.05, 0.1, 0.5, 1.0, 5.0])
        self.assertEqual([b.get("upper_inclusive") for b in self.value["bands"]],
                         [False, True, True, True, True, None])
        self.assertEqual(self.ct.tick_table_errors(self.value), [])

    def test_band_edges_follow_the_circular(self):
        cases = [(0.05, 0.01), (249.99, 0.01), (250, 0.05), (250.05, 0.05), (999.95, 0.05), (1000, 0.05),
                 (1000.05, 0.1), (5000, 0.1), (5000.1, 0.5), (10000, 0.5), (10000.5, 1.0), (20000, 1.0),
                 (20000.01, 5.0), (125000, 5.0)]
        for price, tick in cases:
            self.assertEqual(self.ct.nse_tick_for(price, self.value), tick, price)
        for bad in (None, 0, -5, float("nan"), "100", True):
            self.assertIsNone(self.ct.nse_tick_for(bad, self.value), bad)

    def test_malformed_tables_are_refused(self):
        import copy
        def broken(fn):
            v = copy.deepcopy(self.value)
            fn(v)
            return self.ct.tick_table_errors(v)
        self.assertTrue(broken(lambda v: v["bands"].pop()))                               # no open top band
        self.assertTrue(broken(lambda v: v["bands"][1].update(up_to=200)))                # not ascending
        self.assertTrue(broken(lambda v: v["bands"][2].update(tick=0)))                   # tick not positive
        self.assertTrue(broken(lambda v: v["bands"][0].update(upper_inclusive="no")))     # flag not a boolean
        self.assertTrue(broken(lambda v: v.pop("basis")))
        self.assertTrue(self.ct.tick_table_errors(None))
        self.assertIsNone(self.ct.nse_tick_for(100, {"bands": []}))

    def test_table_in_force_is_never_guessed(self):
        v, info = self.ct.nse_tick_table_on("2026-12-17", self.live)
        self.assertEqual(v, self.value)
        self.assertIsNone(info["reason"])
        self.assertEqual(info["effective_from"], "2025-04-15")
        v, info = self.ct.nse_tick_table_on("2025-04-14", self.live)        # before the circular: no table
        self.assertIsNone(v)
        self.assertIn("before", info["reason"])
        v, info = self.ct.nse_tick_table_on("2099-01-01", self.live)        # past review_by: expired, not used
        self.assertIsNone(v)
        self.assertIn("review", info["reason"])
        v, info = self.ct.nse_tick_table_on("2026-12-17", {"trading_costs_equity_delivery_nse": {}})
        self.assertIsNone(v)
        self.assertIn("no nse_tick_size", info["reason"])


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- MB-1 (G058, G059, G060)
def test_2024_rate_from_fa61137():
    """G059: 1 Apr - 30 Sep 2024 has its own sourced entry (NSE/FA/61137, Rs 3.22 per lakh, first slab), no flag."""
    r = trade_cost("buy", 1e7, "2024-06-03", include_slippage=False)
    assert abs(r["parts_inr"]["exchange_txn"] - 322.0) < 1e-6
    assert not [f for f in r["flags"] if f.startswith("APPROXIMATE_RATE:exchange")]


def test_rate_on_flags_beyond_verified_until():
    """G059: the verified_until rule lives in rate_on, so every caller gets APPROXIMATE_RATE."""
    from costs_tax import rate_on
    ents = [{"value": 1.0, "effective_from": "2023-04-01", "verified_until": "2024-03-31", "status": "VERIFIED"}]
    assert rate_on(ents, "2024-03-31")[1]["approximate"] is False
    assert rate_on(ents, "2024-04-01")[1]["approximate"] is True
    c = load_constants()
    c["trading_costs_equity_delivery_nse"]["exchange_txn_rate"] = [
        e for e in c["trading_costs_equity_delivery_nse"]["exchange_txn_rate"] if e["effective_from"] != "2024-04-01"]
    r = trade_cost("buy", 1e5, "2024-06-03", include_slippage=False, constants=c)
    assert "APPROXIMATE_RATE:exchange_txn_rate" in r["flags"]


def test_ipft_in_cost():
    """G060: buy Rs 10 lakh on 2025-06-02 -> exchange Rs 29.70 + IPFT Rs 1.00 = Rs 30.70; inside the GST base."""
    r = trade_cost("buy", 1e6, "2025-06-02", include_slippage=False)
    p = r["parts_inr"]
    assert abs(p["exchange_txn"] + p["ipft"] - 30.70) < 1e-6 and abs(p["ipft"] - 1.0) < 1e-9
    assert abs(p["gst"] - 0.18 * (p["brokerage"] + p["exchange_txn"] + p["ipft"] + p["sebi_fee"])) < 1e-4
    before = trade_cost("buy", 1e7, "2023-03-31", include_slippage=False)["parts_inr"]["ipft"]
    assert abs(before - 0.01) < 1e-9                                   # Rs 0.01 per crore before 1 Apr 2023


STATUTORY = {"trading_costs_equity_delivery_nse": ("stt_buy_rate", "stt_sell_rate", "exchange_txn_rate",
                                                   "ipft_contribution_rate", "sebi_fee_rate", "stamp_duty_buy_rate",
                                                   "gst_rate"),
             "capital_gains_listed_equity_and_equity_mf": ("long_term_if_held_more_than_months", "stcg_rate",
                                                           "ltcg_rate", "ltcg_annual_exemption_inr",
                                                           "health_education_cess", "surcharge_cap_on_these_gains",
                                                           "rebate_87a_applies_to_special_rate_gains")}
BROKER_OR_NEWS = ("zerodha.com", "freefincal.com", "taxguru.in", "business-standard.com", "taxgarden.in",
                  "economictimes", "livemint.com", "cleartax.in", "groww.in")


def test_no_broker_or_news_domain_in_source_for_statutory_keys():
    """G058: statutory rates cite the law or the regulator, never a broker or news page (brokerage and the DP charge
    are broker-specific and stay on the broker's page)."""
    c = load_constants()
    bad = []
    for sec, keys in STATUTORY.items():
        for k in keys:
            for e in c[sec][k]:
                if any(d in str(e.get("source")) for d in BROKER_OR_NEWS):
                    bad.append((k, e["effective_from"], e["source"]))
    assert not bad, bad


def test_rebate_and_loss_years_come_from_the_income_tax_department():
    """G058 (27 Dec 2026): both Acts' entries cite the department's own pages; the values did not change."""
    cg = load_constants()["capital_gains_listed_equity_and_equity_mf"]
    for key, value in (("rebate_87a_applies_to_special_rate_gains", False), ("loss_carry_forward_years", 8)):
        rows = [e for e in cg[key] if e["effective_from"] <= "2026-04-01"]
        assert len(rows) == 2 and rows[-1]["effective_from"] == "2026-04-01", key
        for e in rows:
            assert e["value"] == value and e["status"] == "VERIFIED", key
            assert e["source"].startswith("https://www.incometaxindia.gov.in/w/") and e["law"] and e["read_on"], key
