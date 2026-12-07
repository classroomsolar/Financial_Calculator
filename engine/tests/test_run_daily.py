"""End-to-end tests for run_daily.py / build_latest.py / validator / manual inputs.
SYNTHETIC inputs only (dry_run_fixtures.py); no network."""
import datetime as dt
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import dry_run_fixtures as fx  # noqa: E402
import run_daily  # noqa: E402
import validate_latest_json as V  # noqa: E402
from build_latest import build_document  # noqa: E402
from sources.manual_inputs import load_fundamentals, load_red_flags  # noqa: E402
from sources.nse_mcp import NseMcpClient  # noqa: E402

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MON_0730 = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)   # expected session: Fri 4 Dec


def quiet(*a, **k):
    pass


class Tmp(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.dir = Path(self._d.name)

    def tearDown(self):
        self._d.cleanup()


class DryRunTests(Tmp):
    def run_dry(self, now=MON_0730):
        out = self.dir / "latest.json"
        rc = run_daily.run(out=out, dry_run=True, live=False, red_flags_path=None, fundamentals_path=None,
                           config_path=None, now_ist=now, log=quiet)
        return rc, json.loads(out.read_text(encoding="utf-8"))

    def test_dry_run_passes_validator_and_is_synthetic(self):
        rc, doc = self.run_dry()
        self.assertEqual(rc, 0)
        self.assertEqual(V.validate(doc), [])
        self.assertTrue(doc["synthetic"])
        self.assertEqual(doc["schema_version"], "2.0")
        self.assertEqual(doc["data_asof"], "2026-12-04")
        self.assertTrue(doc["pipeline_status"]["market_open"])
        self.assertTrue(doc["generated_at_ist"].endswith("+05:30"))

    def test_gates_in_dry_run(self):
        _, doc = self.run_dry()
        by = {w["symbol"]: w for w in doc["watchlist"]}
        self.assertEqual(by["SYNTH_SPLIT"]["decision"], "INSUFFICIENT_DATA")
        self.assertIn("corporate_action_adjustment", by["SYNTH_SPLIT"]["missing"])
        self.assertTrue(any(f.startswith("UNADJUSTED_SPLIT:") for f in by["SYNTH_SPLIT"]["flags"]))
        self.assertNotEqual(by["SYNTH_ADVERSE"]["decision"], "BUY")
        self.assertEqual(by["SYNTH_ADVERSE"]["triage_inputs"]["red_flags"], ["auditor_resignation"])
        self.assertEqual(by["SYNTH_BANK"]["reasons"], ["SECTOR_MODEL_MISSING"])
        self.assertEqual(by["SYNTH_PLEDGED"]["reasons"], ["PLEDGE_GATE"])
        self.assertIn("COMPLETENESS_GATE", by["SYNTH_NOFUND"]["reasons"])
        for w in doc["watchlist"]:
            self.assertIs(w["real_trading_authorized"], False)
            if w["decision"] == "BUY":
                self.assertEqual(w["missing"], [])
                self.assertLessEqual(w["rank"], doc["model"]["top_n"])
        self.assertIsNotNone(by["SYNTH_A"]["triage_inputs"]["return_12m_pct"])
        self.assertEqual(doc["pipeline_status"]["sources"]["red_flags_digest"]["active"], 1)

    def test_dry_run_never_writes_website(self):
        rc = run_daily.run(out=run_daily.WEBSITE_OUT, dry_run=True, live=False, red_flags_path=None,
                           fundamentals_path=None, config_path=None, now_ist=MON_0730, log=quiet)
        self.assertEqual(rc, 2)

    def test_no_private_keys_in_output(self):
        _, doc = self.run_dry()
        text = json.dumps(doc).lower()
        for k in ('"holdings"', '"quantity"', '"folio"', '"pan"', '"avg_cost"', '"pnl"'):
            self.assertNotIn(k, text)

    def test_expected_session(self):
        self.assertEqual(run_daily.expected_session(MON_0730), "2026-12-04")
        self.assertEqual(run_daily.expected_session(dt.datetime(2026, 12, 7, 23, 30, tzinfo=IST)), "2026-12-07")
        self.assertEqual(run_daily.expected_session(dt.datetime(2026, 12, 5, 23, 30, tzinfo=IST)), "2026-12-04")


class LiveModeFaultTests(Tmp):
    CFG = {"universe_label": "test", "index": "Nifty 50", "stocks": [{"symbol": "SYNTH_A"}],
           "mf_schemes": ["000001"]}

    def go(self, transport, fetch, now=MON_0730):
        cfg = self.dir / "cfg.json"
        cfg.write_text(json.dumps(self.CFG), encoding="utf-8")
        out = self.dir / "latest.json"
        rc = run_daily.run(out=out, dry_run=True, live=True, red_flags_path=self.dir / "none.json",
                           fundamentals_path=self.dir / "none.csv", config_path=cfg, now_ist=now, log=quiet,
                           client=NseMcpClient(transport, retries=2, sleep=lambda s: None), fetch=fetch,
                           sleep=lambda s: None)
        return rc, json.loads(out.read_text(encoding="utf-8"))

    def test_everything_down_still_valid_and_fails_closed(self):
        def down(*a, **k):
            raise urllib.error.URLError("connection reset")
        rc, doc = self.go(down, down)
        self.assertEqual(rc, 0)
        self.assertEqual(doc["regime"]["state"], "UNKNOWN")
        self.assertIsNone(doc["data_asof"])
        self.assertEqual(doc["watchlist"][0]["decision"], "INSUFFICIENT_DATA")
        src = doc["pipeline_status"]["sources"]
        for k in ("nse_mcp_index", "nse_mcp_quotes", "amfi_nav", "mfapi"):
            self.assertEqual(src[k]["status"], "failed", k)
        self.assertEqual(src["red_flags_digest"]["status"], "disabled")
        self.assertEqual(src["fundamentals"]["status"], "disabled")
        self.assertFalse(doc["synthetic"])

    def test_holiday_session_is_reported_not_hidden(self):
        # NSE still serves Thu 3 Dec when Fri 4 Dec is expected (e.g. a Friday holiday)
        rc, doc = self.go(fx.SyntheticMcp(dt.date(2026, 12, 3)), fx.synthetic_fetch(dt.date(2026, 12, 3)))
        self.assertEqual(rc, 0)
        self.assertFalse(doc["pipeline_status"]["market_open"])
        self.assertEqual(doc["data_asof"], "2026-12-03")
        s = doc["pipeline_status"]["sources"]["nse_mcp_session"]
        self.assertEqual(s["status"], "stale")
        self.assertIn("expected 2026-12-04", s["error"])

    def test_quote_mismatch_blocks_ranking(self):
        mcp = fx.SyntheticMcp(dt.date(2026, 12, 4))
        orig = mcp._tool

        def tool(name, a):
            d = orig(name, a)
            if name == "get_bulk_quote":
                for q in d["quotes"]:
                    q["close"] += 1.0
            return d
        mcp._tool = tool
        _, doc = self.go(mcp, fx.synthetic_fetch(dt.date(2026, 12, 4)))
        w = doc["watchlist"][0]
        self.assertEqual(w["decision"], "INSUFFICIENT_DATA")
        self.assertIn("QUOTE_HISTORY_MISMATCH", w["flags"])


class BuildGateTests(unittest.TestCase):
    def test_universe_too_small_blocks_buy(self):
        mcp = fx.SyntheticMcp(dt.date(2026, 12, 4))
        stocks = [{"symbol": s, "closes": mcp.bars[s], "fundamentals": fx.GOOD, "red_flags": []}
                  for s in ("SYNTH_A", "SYNTH_B", "SYNTH_C")]
        doc = build_document(generated_at=MON_0730, data_asof="2026-12-04", universe_label="t",
                             regime={"state": "RISK_ON", "close": 1, "ema200": 1, "source": "x",
                                     "asof": "2026-12-04"},
                             stocks=stocks, mf_navs=[], news=[], sources={}, market_open=True,
                             synthetic=True, min_universe=100)
        self.assertNotIn("BUY", [w["decision"] for w in doc["watchlist"]])
        self.assertIn("UNIVERSE_TOO_SMALL_3_LT_100", doc["watchlist"][0]["reasons"])
        self.assertEqual(V.validate(doc), [])


class ManualInputTests(Tmp):
    def write(self, name, obj):
        p = self.dir / name
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return p

    def test_red_flags_valid_expired_rejected(self):
        now = MON_0730
        p = self.write("rf.json", {"generated_at_ist": now.isoformat(), "items": [
            {"symbol": "abc", "type": "sebi_or_regulator_order", "title": "t", "link": "https://x.in/1",
             "published_ist": (now - dt.timedelta(days=2)).isoformat()},
            {"symbol": "OLD", "type": "guidance_cut", "title": "t", "link": "https://x.in/2",
             "published_ist": (now - dt.timedelta(days=45)).isoformat()},
            {"symbol": "BAD", "type": "rumour", "title": "t", "link": "https://x.in/3",
             "published_ist": now.isoformat()}]})
        by, news, st = load_red_flags(p, now=now)
        self.assertEqual(list(by), ["ABC"])
        self.assertEqual(st["expired"], 1)
        self.assertEqual(st["status"], "stale")
        self.assertIn("[2]", st["error"])
        self.assertEqual(news[0]["tickers"], ["ABC"])

    def test_red_flags_missing_and_broken(self):
        self.assertEqual(load_red_flags(self.dir / "nope.json", now=MON_0730)[2]["status"], "disabled")
        p = self.write("bad.json", "{not json")
        self.assertEqual(load_red_flags(p, now=MON_0730)[2]["status"], "failed")

    def test_red_flags_old_file_is_stale(self):
        p = self.write("rf.json", {"generated_at_ist": (MON_0730 - dt.timedelta(days=3)).isoformat(),
                                   "items": []})
        self.assertEqual(load_red_flags(p, now=MON_0730)[2]["status"], "stale")

    def test_fundamentals_need_source_and_blank_is_none(self):
        p = self.write("f.csv", "symbol,roe_pct,roce_pct,ocf_to_pat,debt_to_equity,promoter_pledge_pct,pe,"
                       "pe_5y_median,source_url,asof\nAAA,20,,1.1,0.2,0,18,20,https://x.in/ar,2026-03-31\n"
                       "BBB,20,20,1,0,0,1,1,,2026-03-31\n")
        funds, st = load_fundamentals(p)
        self.assertEqual(list(funds), ["AAA"])
        self.assertIsNone(funds["AAA"]["roce_pct"])
        self.assertEqual(funds["AAA"]["roe_pct"], 20.0)
        self.assertIn("1 row", st["error"])


class ValidatorExtraTests(Tmp):
    def doc(self):
        out = self.dir / "d.json"
        run_daily.run(out=out, dry_run=True, live=False, red_flags_path=None, fundamentals_path=None,
                      config_path=None, now_ist=MON_0730, log=quiet)
        return json.loads(out.read_text(encoding="utf-8"))

    def test_synthetic_refused_at_website_path(self):
        d = self.dir / "website" / "data"
        d.mkdir(parents=True)
        (d / "latest.json").write_text(json.dumps(self.doc()), encoding="utf-8")
        self.assertEqual(V.main([str(d / "latest.json")]), 1)

    def test_buy_in_risk_off_fails(self):
        doc = self.doc()
        doc["regime"]["state"] = "RISK_OFF"
        self.assertTrue(any("BUY while regime" in e for e in V.validate(doc)))

    def test_private_key_and_trading_flag_fail(self):
        doc = self.doc()
        doc["watchlist"][0]["quantity"] = 10
        doc["watchlist"][1]["real_trading_authorized"] = True
        errs = V.validate(doc)
        self.assertTrue(any("private key 'quantity'" in e for e in errs))
        self.assertTrue(any("real_trading_authorized" in e for e in errs))

    def test_schema_version_checked(self):
        doc = self.doc()
        doc["schema_version"] = "1.0"
        self.assertTrue(any("schema_version" in e for e in V.validate(doc)))


if __name__ == "__main__":
    unittest.main()
