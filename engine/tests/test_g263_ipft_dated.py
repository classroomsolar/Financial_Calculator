"""G263 (D139 MB-1 note, D145 Batch H): the dated IPFT periods reach the browser cost basis.

Before: latest.json tax_constants carried only today's resolved values and no ipft_contribution_rate at all, so the
browser priced a buy of Apr 2023 - Feb 2026 without NSE's IPFT contribution (Rs 10 per crore each side). Now
tax_constants.dated_periods lists every dated period of ipft_contribution_rate AND exchange_txn_rate exactly as
engine/config/costs_tax.json holds them (value, effective_from, effective_to = the day before the next period, status,
source), and wealth_core.tradeCost prices both at the period covering the trade date.

Why the pair: since 1 Mar 2026 the exchange entry (Rs 307 per crore) already holds the IPFT, and NSE prints the two
together (Rs 297 + IPFT Rs 10 = Rs 307 before). Adding the old IPFT on top of TODAY's exchange rate would overcount every
lot of Oct 2024 - Feb 2026 (where the browser was exact) and still miss most of the Apr 2023 - Sep 2024 gap.

Checks here: the block is a copy of costs_tax.json (no typed number), the engine and the SAMPLE generator build the
same block, an older costs file without the key gives no block, and the shared vectors trade_cost_ipft_dated agree
with the Python engine (costs_tax.trade_cost) - in Python and through wealth_core.js in node."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import costs_tax
from decision import latest21

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "website"
CORE = SITE / "assets" / "wealth_core.js"
LIVE = json.loads((ROOT / "engine" / "config" / "costs_tax.json").read_text(encoding="utf-8"))
V = json.loads((SITE / "data" / "test_vectors.json").read_text(encoding="utf-8"))
NODE = shutil.which("node")
SECTION = "trading_costs_equity_delivery_nse"


def _sample_module():
    spec = importlib.util.spec_from_file_location("make_sample_data", SITE / "tests" / "make_sample_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("key", ["ipft_contribution_rate", "exchange_txn_rate"])
def test_dated_periods_are_an_exact_copy_of_costs_tax_json(key):
    tc = latest21.tax_constants_for("2026-12-04", LIVE)
    got = tc["dated_periods"][key]
    entries = sorted(LIVE[SECTION][key], key=lambda e: e["effective_from"])
    assert len(got) == len(entries) >= 3
    for i, (p, e) in enumerate(zip(got, entries)):
        assert p["value"] == e["value"] and p["effective_from"] == e["effective_from"]
        assert p["status"] == e.get("status") and p["source"] == e.get("source")
        nxt = entries[i + 1]["effective_from"] if i + 1 < len(entries) else None
        want_to = (dt.date.fromisoformat(nxt) - dt.timedelta(days=1)).isoformat() if nxt else None
        assert p["effective_to"] == want_to, p
        for end_key in ("valid_until", "review_by", "verified_until"):
            assert p.get(end_key) == e.get(end_key)
    # the period in force on the data day is the one tax_constants.values resolves (one rule)
    if key in tc["values"]:
        today = [p for p in got if p["effective_from"] <= "2026-12-04"][-1]
        assert today["value"] == tc["values"][key]["value"]


def test_only_the_paired_keys_are_dated():
    assert latest21.DATED_TAX_KEYS == {SECTION: ["exchange_txn_rate", "ipft_contribution_rate"]}


def test_ipft_period_of_apr_2023():
    got = latest21.tax_constants_for("2026-12-04", LIVE)["dated_periods"]["ipft_contribution_rate"]
    apr23 = next(p for p in got if p["effective_from"] == "2023-04-01")
    assert apr23["effective_to"] == "2026-02-28"
    assert apr23["value"] == costs_tax.rate_on(LIVE[SECTION]["ipft_contribution_rate"], "2023-04-10")[0]


def test_dated_periods_do_not_depend_on_the_data_day():
    a = latest21.tax_constants_for("2026-12-04", LIVE)["dated_periods"]
    b = latest21.tax_constants_for("2024-01-02", LIVE)["dated_periods"]
    assert a == b


def test_no_block_when_costs_file_has_no_ipft_key():
    old = json.loads(json.dumps(LIVE))
    del old[SECTION]["ipft_contribution_rate"]
    # without the IPFT key the pair is incomplete: no block at all (the browser then keeps today's behaviour)
    assert "dated_periods" not in latest21.tax_constants_for("2026-12-04", old)


def test_engine_and_sample_generator_build_the_same_block():
    mod = _sample_module()
    assert latest21.DATED_TAX_KEYS == mod.DATED_TAX_KEYS
    for day in ("2023-04-10", "2026-03-10", "2026-12-04"):
        assert latest21.tax_constants_for(day, LIVE) == mod.tax_constants_for(day), day
    s = json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))
    assert set(s["tax_constants"]["dated_periods"]) == {"exchange_txn_rate", "ipft_contribution_rate"}
    for day in V["constants"]:
        assert set(V["constants"][day]["dated_periods"]) == {"exchange_txn_rate", "ipft_contribution_rate"}, day


def _gst(day):
    return costs_tax.rate_on(LIVE[SECTION]["gst_rate"], day)[0]


def test_ipft_dated_vectors_match_python_engine():
    vs = V["trade_cost_ipft_dated"]
    assert {v["on"] for v in vs} >= {"2023-04-10", "2026-03-10"}
    for v in vs:
        e = v["expect"]
        today = costs_tax.trade_cost(v["side"], v["value"], v["tc_on"], include_slippage=False)
        assert today["parts_inr"]["ipft"] == 0.0
        if v.get("dated") is False:          # an older latest.json: today's behaviour
            assert abs(e["total_inr"] - today["total_inr"]) < 0.0001 and e["ipft_inr"] == 0
            continue
        at_trade = costs_tax.trade_cost(v["side"], v["value"], v["on"], include_slippage=False)
        assert abs(at_trade["parts_inr"]["ipft"] - e["ipft_inr"]) < 1e-6, v["id"]
        assert abs(at_trade["parts_inr"]["exchange_txn"] - e["exchange_inr"]) < 1e-6, v["id"]
        # the browser: exchange and IPFT at the trade date's periods, every other charge at the tax_constants day's rates
        extra = at_trade["parts_inr"]["exchange_txn"] - today["parts_inr"]["exchange_txn"] + at_trade["parts_inr"]["ipft"]
        want = today["total_inr"] + extra * (1 + _gst(v["tc_on"]))
        assert abs(want - e["total_inr"]) < 0.0001, (v["id"], want, e["total_inr"])
        for f in e.get("flags_include", []):
            assert f in at_trade["flags"], (v["id"], f)
    # the other charges did not change between these trade dates and the data day, so the browser equals the engine
    for vid in ("TI1", "TI2", "TI3", "TI6"):
        v = next(x for x in vs if x["id"] == vid)
        assert abs(costs_tax.trade_cost(v["side"], v["value"], v["on"], include_slippage=False)["total_inr"]
                   - v["expect"]["total_inr"]) < 0.0001, vid


@pytest.fixture(scope="module")
def node_results():
    if NODE is None:
        pytest.skip("node not available")
    run = r"""
const W = require(process.argv[1]);
const V = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = V.trade_cost_ipft_dated.map((v) => {
  let tc = V.constants[v.tc_on];
  if (v.dated === false) { tc = JSON.parse(JSON.stringify(tc)); delete tc.dated_periods; }
  return W.tradeCost(v.side, v.value, tc, { includeSlippage: false, on: v.on });
});
process.stdout.write(JSON.stringify(out));
"""
    p = subprocess.run([NODE, "-e", run, str(CORE), str(SITE / "data" / "test_vectors.json")],
                       capture_output=True, text=True, timeout=60, check=True)
    return json.loads(p.stdout)


def test_ipft_dated_vectors_through_wealth_core(node_results):
    for v, r in zip(V["trade_cost_ipft_dated"], node_results):
        e = v["expect"]
        assert r["ok"] is True, (v["id"], r)
        assert abs(r["parts_inr"]["ipft"] - e["ipft_inr"]) < 1e-4, (v["id"], r["parts_inr"])
        assert abs(r["parts_inr"]["exchange_txn"] - e["exchange_inr"]) < 1e-4, (v["id"], r["parts_inr"])
        assert abs(r["total_inr"] - e["total_inr"]) < 5e-4, (v["id"], r["total_inr"], e["total_inr"])
        assert r["dated_rates"]["state"] == e["state"], (v["id"], r["dated_rates"])
        for f in e.get("flags_include", []):
            assert f in r["flags"], (v["id"], f, r["flags"])
