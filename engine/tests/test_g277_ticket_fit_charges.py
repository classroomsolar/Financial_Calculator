"""G277 (AR-W23, D128 (9), G205 / G180): when Jay's free cash is the limit, the BUY tickets are fitted to it
INCLUDING the buy charges (the statutory charges the order ticket shows: wealth_core.tradeCost without slippage, rates
only from latest.json tax_constants = engine/config/costs_tax.json). Before the fix the fit used quantity x limit
only, so free cash Rs 1,00,000 and two 60-share tickets at Rs 1,000 gave A 60 + B 40 = exactly Rs 1,00,000 and the
charges (about Rs 119 per lakh) went over the cash.

Runs the shared vectors (website/data/test_vectors.json tickets_budget_charges) through wealth_core.js in node, and
re-checks each counted fit with the Python engine (costs_tax.trade_cost on the same day): charges equal, quantity x
limit + charges never above the free cash, and one more share on the cut ticket would go over it."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import costs_tax

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "website" / "assets" / "wealth_core.js"
V = json.loads((ROOT / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
NODE = shutil.which("node")

_RUN = r"""
const W = require(process.argv[1]);
const V = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = V.tickets_budget_charges.map((v) => {
  const i = v.input, tc = i.tc_on ? V.constants[i.tc_on] : undefined;
  return W.buyTicketsBudget(i.rows, i.capital, i.free_cash, undefined, tc);
});
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def results():
    if NODE is None:
        pytest.skip("node not available")
    r = subprocess.run([NODE, "-e", _RUN, str(CORE), str(ROOT / "website" / "data" / "test_vectors.json")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_vector_group_present():
    ids = [v["id"] for v in V["tickets_budget_charges"]]
    assert ids == ["TC1", "TC2", "TC3", "TC4", "TC5"]


@pytest.mark.parametrize("k", range(4))
def test_js_fit_matches_the_vector(results, k):
    v, r = V["tickets_budget_charges"][k], results[k]
    e = v["expect"]
    for key, want in e.items():
        if key == "rows":
            for j, row in want.items():
                for f, x in row.items():
                    assert r["rows"][int(j)][f] == x, (v["id"], j, f, r["rows"][int(j)])
        elif key == "text_includes":
            assert want in r["text"], (v["id"], r["text"])
        else:
            assert r[key] == want, (v["id"], key, r.get(key))
    assert isinstance(r["text"], str) and r["text"]
    if r["ok"]:
        assert r["total_inr"] <= r["budget"] + 1e-6


def _buy_charges(value, day):
    return costs_tax.trade_cost("buy", value, day, include_slippage=False)["total_inr"]


@pytest.mark.parametrize("k", range(4))
def test_counted_fit_never_passes_the_free_cash_with_the_engine_charges(results, k):
    v, r = V["tickets_budget_charges"][k], results[k]
    i = v["input"]
    if not r.get("charges_counted"):
        return
    cash, day = i["free_cash"]["value"], i["tc_on"]
    spent = 0.0
    for row_in, row in zip(i["rows"], r["rows"]):
        q, b = row["quantity"], row_in["buy_limit"]
        if q:
            c = _buy_charges(q * b, day)
            assert abs(row["charges_inr"] - round(c, 2)) < 0.006, (v["id"], row, c)
            spent += q * b + c
    assert spent <= cash + 1e-6, (v["id"], spent, cash)
    assert abs(r["total_with_charges_inr"] - round(spent, 2)) < 0.006
    cut = [(row_in, row) for row_in, row in zip(i["rows"], r["rows"]) if row["cut"] and row["reason"] == "SUM_OVER_FREE_CASH"]
    for row_in, row in cut:            # one more share on the cut ticket would pass the free cash
        b = row_in["buy_limit"]
        more = spent + (row["quantity"] + 1) * b + _buy_charges((row["quantity"] + 1) * b, day) \
            - (row["quantity"] * b + (_buy_charges(row["quantity"] * b, day) if row["quantity"] else 0))
        assert more > cash, (v["id"], more, cash)


def test_tc1_is_the_audit_case(results):
    """AR-W23's own numbers: A 60 and B 39 (was 40); total with charges <= Rs 1,00,000."""
    r = results[0]
    assert [x["quantity"] for x in r["rows"]] == [60, 39]
    assert r["total_with_charges_inr"] <= 100000
