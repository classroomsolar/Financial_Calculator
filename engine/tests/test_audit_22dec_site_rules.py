"""Audit 22 Dec 2026, finding 11-6: borders of the browser's money rules (website/assets/wealth_core.js) that no test
held. Each test was seen to fail with its rule broken. One Node run for the file; fictional holdings."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[2] / "website"
NODE = shutil.which("node")
_RUN = r"""
const W = require(process.argv[1]), V = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const rules = { hold_rank: 40, trim_above_weight_pct: 10, trim_to_weight_pct: 5, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 };
const h = { type: 'STOCK', id: 'SYN', quantity: 100, avg_cost: 100, buy_date: '2025-12-22' };
const codes = ctx => W.sellAlerts(h, { rank: 45, decision: 'AVOID', flags: [] }, 100, Object.assign({ rules, weeklyCheck: true, tax: { longTermMonths: 12 } }, ctx)).map(a => a.code);
const day = V.rn6_tc_extra.day, tc = Object.assign({}, V.constants[day], { values: Object.assign({}, V.constants[day].values, V.rn6_tc_extra.values) });
const hv = (today, prices) => W.harvestPreview(W.taxLots([{ type: 'STOCK', id: 'SYN', quantity: 10, avg_cost: 100, buy_date: '2024-01-05' }], prices, today, tc), tc, today, { includeCosts: false });
const tri = pv => W.triage(h, { value: 100, source: 'test', asof: '2026-06-01' }, { triage_inputs: {} }, '2026-06-01', pv, {}).reasons;
const src = v => ({ value: v, source: 'test', asof: '2026-12-01' });
const st = (fd, arb) => W.allocate({ investable_cash: 100000, short_term_need: { amount: 50000, months: 6 } }, { FD: src(fd), ARBITRAGE: src(arb) },
  { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, source: 'test', asof: '2026-12-01' }).buckets.map(b => b.bucket).filter(b => b.startsWith('SHORT_TERM'));
process.stdout.write(JSON.stringify({
  wait30: codes({ today: '2026-11-23' }), wait31: codes({ today: '2026-11-22' }),
  at10: codes({ today: '2026-06-01', weightPct: 10 }), over10: codes({ today: '2026-06-01', weightPct: 10.01 }),
  noPrice: hv('2027-02-15', {}).excluded.map(x => x.reason), priced: hv('2027-02-15', { SYN: 90 }).losses.length,
  win: ['2027-01-31', '2027-02-01', '2027-03-31', '2027-04-01'].map(d => hv(d, { SYN: 90 }).window),
  conc25: tri(40000), conc26: tri(38400), fdBetter: st(9, 6), arbBetter: st(7, 7) }));
"""


@pytest.fixture(scope="module")
def r():
    if NODE is None:
        pytest.skip("node not available")
    p = subprocess.run([NODE, "-e", _RUN, str(SITE / "assets" / "wealth_core.js"), str(SITE / "data" / "test_vectors.json")],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_rank_exit_waits_for_long_term_at_most_30_days(r):                                                  # JS5
    assert "RANK_EXIT_DELAYED_FOR_LTCG" in r["wait30"] and "RANK_EXIT" not in r["wait30"]
    assert "RANK_EXIT" in r["wait31"] and "RANK_EXIT_DELAYED_FOR_LTCG" not in r["wait31"]


def test_trim_starts_above_ten_percent_not_at_ten(r):                                                       # JS2
    assert "TRIM" not in r["at10"] and "TRIM" in r["over10"]


def test_harvest_preview_leaves_out_a_holding_without_a_price(r):                                           # JS8
    assert r["noPrice"] == ["NO_PRICE"] and r["priced"] == 1


def test_harvest_window_is_february_and_march(r):                                                           # JS10
    assert r["win"] == ["PREVIEW", "OPEN", "OPEN", "PREVIEW"]


def test_concentration_note_starts_above_25_percent(r):                                                     # JS13
    assert "CONCENTRATION_OVER_25PCT" not in r["conc25"] and "CONCENTRATION_OVER_25PCT" in r["conc26"]


def test_short_term_money_goes_to_the_better_product_after_tax(r):                                          # JS21
    assert r["fdBetter"] == ["SHORT_TERM_FD"] and r["arbBetter"] == ["SHORT_TERM_ARBITRAGE"]
