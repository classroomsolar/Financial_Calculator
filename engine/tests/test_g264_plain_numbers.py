"""G264 (D139, PF-2 note; G230): holdings.csv quantity and avg_cost are read as plain decimal numbers only. Before the
fix parseHoldingsCsv used Number(), so '0x10' read as 16 shares and '1e3' as 1,000 - a typo could become a wrong
quantity. Now: digits, an optional leading minus (refused later as not above 0, as before), optional thousands commas
in Indian (1,00,000) or international (1,234.50) grouping and an optional decimal part; anything else is a row error.

Runs website/data/test_vectors.json holdings_csv_quoted HQ4 through wealth_core.js in node (the node runner checks its
ids, names and errors; this test also checks the numbers read)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "website" / "assets" / "wealth_core.js"
VEC = ROOT / "website" / "data" / "test_vectors.json"
V = json.loads(VEC.read_text(encoding="utf-8"))
NODE = shutil.which("node")

_RUN = r"""
const W = require(process.argv[1]);
const V = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const v = V.holdings_csv_quoted.find((x) => x.id === 'HQ4');
process.stdout.write(JSON.stringify(W.parseHoldingsCsv(v.csv)));
"""


def test_hq4_plain_numbers_only():
    if NODE is None:
        pytest.skip("node not available")
    r = subprocess.run([NODE, "-e", _RUN, str(CORE), str(VEC)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    e = next(x for x in V["holdings_csv_quoted"] if x["id"] == "HQ4")["expect"]
    assert [x["id"] for x in got["rows"]] == e["ids"]
    assert [x["name"] for x in got["rows"]] == e["names"]
    assert [x["quantity"] for x in got["rows"]] == e["quantities"]
    assert [x["avg_cost"] for x in got["rows"]] == e["avg_costs"]
    assert got["errors"] == e["errors"]


def test_hq4_covers_the_audit_inputs():
    csv = next(x for x in V["holdings_csv_quoted"] if x["id"] == "HQ4")["csv"]
    for bad in ("0x10", "1e3", "Infinity", " 12abc"):
        assert "," + bad + "," in csv, bad
