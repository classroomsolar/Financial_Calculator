"""Tests for engine/sources/mf_nav.py. No network: a fake fetch serves fixture files."""
import datetime as dt
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources.mf_nav import (AMFI_URLS, MFAPI_LATEST, NavSourceError, fetch_navs,  # noqa: E402
                            parse_mfapi_latest, parse_navall)

FIX = Path(__file__).resolve().parent / "fixtures" / "mf_nav"
TODAY = dt.date(2026, 12, 7)


def text(name):
    return (FIX / name).read_text(encoding="utf-8")


class FakeFetch:
    def __init__(self, routes):
        self.routes = routes
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        r = self.routes.get(url)
        if r is None:
            raise urllib.error.URLError("unreachable")
        if isinstance(r, Exception):
            raise r
        return r


NAVALL = {AMFI_URLS[0]: text("navall_2026_header.txt")}
MFAPI_120716 = MFAPI_LATEST.format(code="120716")
MFAPI_118347 = MFAPI_LATEST.format(code="118347")


class ParseTests(unittest.TestCase):
    def test_2026_header_with_plan_option_columns(self):
        rows = parse_navall(text("navall_2026_header.txt"))
        self.assertEqual(rows["120716"]["nav"], 181.0474)
        self.assertEqual(rows["120716"]["nav_date"], "2026-12-04")
        self.assertEqual(rows["153529"]["scheme_name"],
                         "ANGEL ONE NIFTY 50 INDEX FUND - Direct Plan - Growth")

    def test_legacy_header(self):
        rows = parse_navall(text("navall_legacy_header.txt"))
        self.assertEqual(rows["120716"]["nav"], 181.0474)

    def test_na_nav_is_skipped_not_zero(self):
        self.assertNotIn("999991", parse_navall(text("navall_2026_header.txt")))

    def test_no_header_raises(self):
        with self.assertRaises(NavSourceError):
            parse_navall("<html>Access Denied</html>")

    def test_mfapi_latest(self):
        r = parse_mfapi_latest(text("mfapi_120716_latest.json"), "120716")
        self.assertEqual((r["nav"], r["nav_date"]), (181.0474, "2026-12-04"))

    def test_mfapi_wrong_scheme_rejected(self):
        with self.assertRaises(NavSourceError):
            parse_mfapi_latest(text("mfapi_120716_latest.json"), "153529")


class FetchTests(unittest.TestCase):
    def test_amfi_primary(self):
        f = FakeFetch(NAVALL)
        rows, st = fetch_navs(["120716", "153529"], today=TODAY, fetch=f, sleep=lambda s: None)
        self.assertEqual([r["source"] for r in rows], ["amfi_navall", "amfi_navall"])
        self.assertEqual(st["amfi_nav"]["status"], "ok")
        self.assertEqual(st["mfapi"]["status"], "disabled")
        self.assertFalse(any("mfapi" in u for u in f.urls))

    def test_amfi_down_falls_back_to_mfapi(self):
        f = FakeFetch({MFAPI_120716: text("mfapi_120716_latest.json")})
        rows, st = fetch_navs(["120716"], today=TODAY, fetch=f, sleep=lambda s: None)
        self.assertEqual(rows[0]["source"], "mfapi.in")
        self.assertEqual(rows[0]["nav"], 181.0474)
        self.assertEqual(st["amfi_nav"]["status"], "failed")
        self.assertEqual(st["mfapi"]["status"], "ok")
        self.assertEqual(sum(1 for u in f.urls if u == AMFI_URLS[0]), 3)  # retried

    def test_second_amfi_host_used(self):
        f = FakeFetch({AMFI_URLS[1]: text("navall_legacy_header.txt")})
        rows, st = fetch_navs(["120716"], today=TODAY, fetch=f, sleep=lambda s: None)
        self.assertEqual(st["amfi_nav"]["url"], AMFI_URLS[1])
        self.assertEqual(rows[0]["source"], "amfi_navall")

    def test_scheme_missing_from_amfi_uses_mfapi(self):
        f = FakeFetch({**NAVALL, MFAPI_118347: text("mfapi_118347_latest.json")})
        rows, st = fetch_navs(["120716", "118347"], today=TODAY, fetch=f, sleep=lambda s: None)
        by = {r["scheme_code"]: r for r in rows}
        self.assertEqual(by["118347"]["source"], "mfapi.in")
        self.assertTrue(by["118347"]["stale"])          # last NAV 27 Jul 2023
        self.assertFalse(by["120716"]["stale"])
        self.assertEqual(st["amfi_nav"]["status"], "stale")
        self.assertEqual(st["amfi_nav"]["stale_schemes"], ["118347"])

    def test_everything_down_returns_no_rows_and_failed(self):
        rows, st = fetch_navs(["120716"], today=TODAY, fetch=FakeFetch({}), sleep=lambda s: None)
        self.assertEqual(rows, [])
        self.assertEqual(st["amfi_nav"]["status"], "failed")
        self.assertEqual(st["mfapi"]["status"], "failed")
        self.assertEqual(st["mfapi"]["missing_schemes"], ["120716"])

    def test_http_404_not_retried(self):
        err = urllib.error.HTTPError(AMFI_URLS[0], 404, "nf", None, None)
        f = FakeFetch({AMFI_URLS[0]: err, AMFI_URLS[1]: err,
                       MFAPI_120716: text("mfapi_120716_latest.json")})
        fetch_navs(["120716"], today=TODAY, fetch=f, sleep=lambda s: None)
        self.assertEqual(f.urls.count(AMFI_URLS[0]), 1)

    def test_no_codes(self):
        rows, st = fetch_navs([], today=TODAY, fetch=FakeFetch({}))
        self.assertEqual(rows, [])
        self.assertEqual(st["amfi_nav"]["status"], "disabled")


if __name__ == "__main__":
    unittest.main()
