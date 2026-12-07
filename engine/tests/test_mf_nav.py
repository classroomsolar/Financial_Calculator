"""Offline tests for sources/mf_nav.py on AMFI/MFapi responses recorded 7 Dec 2026."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.mf_nav import (AMFI_URLS, MFAPI_BASE, NavError, fetch_navs, mfapi_history,  # noqa: E402
                            parse_mfapi, parse_navall)

REC = Path(__file__).resolve().parent / "fixtures" / "recorded_2026_12_07"
AMFI = (REC / "amfi_navall_head.txt").read_text(encoding="utf-8")
LATEST = (REC / "mfapi_latest_120716.json").read_text(encoding="utf-8")
HIST = (REC / "mfapi_history_120716.json").read_text(encoding="utf-8")


class ParseTests(unittest.TestCase):
    def test_real_amfi_rows(self):
        rows = parse_navall(AMFI)
        r = rows["135762"]
        self.assertEqual(r["scheme_name"], "Axis Children's Fund")
        self.assertEqual((r["plan"], r["option"]), ("Direct Plan", "Growth Option"))
        self.assertEqual(r["nav"], 31.6725)
        self.assertEqual(r["nav_date"], "2026-12-04")
        self.assertEqual(r["amc"], "Axis Mutual Fund")
        self.assertIn("Children", r["category"])
        self.assertEqual(rows["141545"]["nav"], 284.9553)          # ETF row with empty plan/option

    def test_na_nav_is_missing_not_zero(self):
        text = AMFI + "\n999999;INF000000000;-;Test Fund;Direct Plan;Growth;N.A.;04-Dec-2026\n"
        self.assertIsNone(parse_navall(text)["999999"]["nav"])

    def test_old_six_column_layout(self):
        text = ("Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date\n"
                "Some AMC\n100001;INF1;-;Old Layout Fund;12.5;03-Dec-2026\n")
        r = parse_navall(text)["100001"]
        self.assertEqual((r["nav"], r["nav_date"], r["plan"]), (12.5, "2026-12-03", None))

    def test_garbage_rejected(self):
        with self.assertRaises(NavError):
            parse_navall("<html>Access Denied</html>")

    def test_real_mfapi_latest_and_history(self):
        rows, meta = parse_mfapi(LATEST, "120716")
        self.assertEqual(rows[0], {"date": "2026-12-04", "nav": 181.0474})
        self.assertEqual(meta["scheme_name"], "UTI Nifty 50 Index Fund - Direct Plan - Growth")
        hist = mfapi_history("120716", get=lambda url: HIST)
        self.assertEqual([h["date"] for h in hist][:2], ["2026-12-04", "2026-12-03"])

    def test_mfapi_wrong_scheme_rejected(self):
        with self.assertRaises(NavError):
            parse_mfapi(LATEST, "999999")


class FetchTests(unittest.TestCase):
    def test_amfi_primary(self):
        rows, st = fetch_navs(["135762"], get=lambda url: AMFI)
        self.assertEqual(rows[0]["source"], "amfi_navall")
        self.assertEqual(st["amfi_nav"]["status"], "ok")

    def test_mfapi_fallback_when_amfi_down(self):
        def get(url):
            if url in AMFI_URLS:
                raise OSError("blocked")
            if url == f"{MFAPI_BASE}120716/latest":
                return LATEST
            raise AssertionError(url)
        rows, st = fetch_navs(["120716"], get=get)
        self.assertEqual((rows[0]["nav"], rows[0]["source"]), (181.0474, "mfapi"))
        self.assertEqual(st["amfi_nav"]["status"], "failed")
        self.assertEqual(st["mfapi"]["status"], "ok")

    def test_code_found_nowhere_is_reported(self):
        def get(url):
            if url in AMFI_URLS:
                return AMFI
            raise OSError("404")
        rows, st = fetch_navs(["135762", "555555"], get=get)
        self.assertEqual([r["scheme_code"] for r in rows], ["135762"])
        self.assertIn("555555", st["nav_missing"]["error"])


if __name__ == "__main__":
    unittest.main()
