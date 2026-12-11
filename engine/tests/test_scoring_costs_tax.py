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
        self.assertAlmostEqual(r["total_inr"], 118.7406, places=4)
        self.assertEqual(r["flags"], [])

    def test_sell_cost_includes_dp_no_stamp(self):
        r = trade_cost("sell", 100000, "2026-03-02", include_slippage=False)
        self.assertEqual(r["parts_inr"]["stamp_duty"], 0.0)
        self.assertAlmostEqual(r["total_inr"], 119.0806, places=4)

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
        self.assertEqual(harvest_value(0, "STCG"), 0.0)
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


if __name__ == "__main__":
    unittest.main()
