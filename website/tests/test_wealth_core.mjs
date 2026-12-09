// node --test website/tests/test_wealth_core.mjs   (Node 18+; no dependencies)
// Runs the shared vectors (website/data/test_vectors.json) against website/assets/wealth_core.js.
// The same vectors run in the browser during the Playwright check and, for the Python side,
// in engine/tests/test_website_v4.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const W = require(join(here, '..', 'assets', 'wealth_core.js'));
const V = JSON.parse(readFileSync(join(here, '..', 'data', 'test_vectors.json'), 'utf8'));
const close = (a, b, tol = 0.01) => Math.abs(a - b) <= tol;

for (const v of V.triage) {
  test(`${v.id}: ${v.note}`, () => {
    const a = v.args;
    const r = W.triage(a.holding, a.price, a.row, a.today, a.portfolio_value, a.opts);
    const e = v.expect;
    assert.equal(r.decision, e.decision);
    if ('step' in e) assert.equal(r.step, e.step);
    if ('harvest_value' in e) assert.ok(close(r.harvest_value, e.harvest_value), `harvest ${r.harvest_value}`);
    for (const x of e.reasons_include || []) assert.ok(r.reasons.includes(x), `missing reason ${x}`);
    if ('flag_note' in e) assert.equal(r.flag_note === undefined ? null : r.flag_note, e.flag_note, 'flag_note');
    if (e.reasons_include_text) assert.match(r.reasons.join(' '), new RegExp(e.reasons_include_text));
    if (e.harvest_math_includes) assert.match(r.harvest_math, new RegExp(e.harvest_math_includes));
    assert.equal(r.real_trading_authorized, false);
  });
}

test('tax term (long-term only AFTER buy + 12 calendar months, Python month arithmetic)', () => {
  for (const v of V.tax_term) {
    const t = W.taxTerm(v.buy, v.sell, 12);
    assert.equal(t.term === 'LONG_TERM', v.long_term, `${v.buy} -> ${v.sell}`);
  }
});

test('trade costs match engine/costs_tax.trade_cost', () => {
  for (const v of V.trade_cost) {
    const r = W.tradeCost(v.side, v.value, V.constants[v.on], { includeSlippage: v.include_slippage, bucket: v.bucket });
    assert.ok(r.ok, JSON.stringify(r));
    assert.ok(close(r.total_inr, v.expected_total_inr), `${r.total_inr} vs ${v.expected_total_inr}`);
  }
});

test('trade cost refuses to guess when constants are missing', () => {
  const r = W.tradeCost('sell', 1000, null);
  assert.equal(r.ok, false); assert.equal(r.reason, 'CONSTANTS_NOT_AVAILABLE');
});

test('0.033%/day goal: simple and compound', () => {
  for (const v of V.goal) {
    const g = W.goalForDays(v.days, v.daily_pct);
    assert.ok(close(g.simple_pct, v.simple_pct, 1e-6)); assert.ok(close(g.compound_pct, v.compound_pct, 1e-6));
  }
});

test('stop-loss distances (D22b)', () => {
  for (const v of V.stop_distance) {
    const s = W.stopDistance(v.entry, v.close, v.highest, v.rules);
    for (const [k, x] of Object.entries(v.expect)) {
      if (typeof x === 'boolean') assert.equal(s[k], x, k); else assert.ok(close(s[k], x), `${k} ${s[k]} vs ${x}`);
    }
  }
});

test('after-cost goal check', () => {
  for (const v of V.after_cost) {
    const r = W.afterCostCheck(v.holding, v.close, v.today, V.constants[v.constants_date]);
    assert.ok(r.ok, JSON.stringify(r));
    for (const [k, x] of Object.entries(v.expect)) {
      if (typeof x === 'number') assert.ok(close(r[k], x), `${k} ${r[k]} vs ${x}`); else assert.equal(r[k], x, k);
    }
  }
});

test('CSV: valid rows parse, bad rows reported with line numbers', () => {
  const csv = 'type,id,name,quantity,avg_cost,buy_date\nSTOCK,synth_a,Synthetic A,10,1200,2025-01-15\n' +
    'MF,120503,"Index Fund, Direct",50.5,100,2026-06-01\nSTOCK,XYZ,Bad,-1,10,2026-01-01\n';
  const r = W.parseHoldingsCsv(csv);
  assert.equal(r.rows.length, 2); assert.equal(r.rows[0].id, 'SYNTH_A');
  assert.equal(r.rows[1].name, 'Index Fund, Direct');
  assert.deepEqual(r.errors, ['LINE_4_INVALID:quantity']);
});

test('Planner: FD post-tax 7 x (1 - 30% x 1.04) = 4.82; missing inputs never become zero', () => {
  const TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ltcgExemptionRemaining: 0, ppfAnnualCap: 150000, source: 'T', asof: '2026-12-06' };
  assert.equal(W.postTaxYield('FD', 7, TAX).postTaxPct, 4.82);
  assert.equal(W.postTaxYield('FD', null, TAX).reason, 'RATE_MISSING');
  assert.equal(W.postTaxYield('ARBITRAGE', 7, TAX, { holdingMonths: 6, amount: 100000 }).postTaxPct, 5.52);
  assert.equal(W.postTaxYield('ARBITRAGE', 7, TAX, { holdingMonths: 12, amount: 100000 }).longTerm, false);
});

test('Planner waterfall: emergency -> short-term -> PPF room -> NPS -> equity split', () => {
  const SRC = { source: 'TEST', asof: '2026-12-01' };
  const RATES = { FD: { value: 7, ...SRC }, LIQUID: { value: 6.5, ...SRC }, ARBITRAGE: { value: 7, ...SRC }, PPF: { value: 7.1, ...SRC } };
  const TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ppfAnnualCap: 150000, ...SRC };
  const profile = { investable_cash: 1000000, monthly_expenses: 50000, emergency_months: 6, emergency_fund_existing: 100000,
    short_term_need: { amount: 200000, months: 9 }, ppf_planned_this_fy: 150000, ppf_contributed_this_fy: 50000,
    nps_planned_this_fy: 50000, equity_split: { index_pct: 70, flexi_pct: 30 }, tax_regime: 'new' };
  const r = W.allocate(profile, RATES, TAX, { today: '2026-12-07' });
  const by = Object.fromEntries(r.buckets.map(b => [b.bucket, b.amount]));
  assert.equal(by.EMERGENCY_SWEEP_FD, 200000); assert.equal(by.PPF, 100000); assert.equal(by.NPS_TIER1, 50000);
  assert.equal(by.EQUITY_INDEX_SIP, 315000); assert.equal(by.EQUITY_FLEXI_SIP, 135000); assert.equal(r.remaining, 0);
  const later = W.allocate(profile, RATES, TAX, { today: '2027-01-02' });
  assert.ok(later.warnings.some(w => w.startsWith('PPF_RATE_EXPIRED')), 'PPF rate must expire after its quarter');
});

test('Sell alerts: stop-loss, rank exit, LTCG delay, trim', () => {
  const rules = { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 5, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 };
  const h = { id: 'S', type: 'STOCK', quantity: 1, avg_cost: 100, buy_date: '2025-12-27' };
  const ca = { checked_from: '2021-12-01', checked_to: '2026-12-04', events: [] };
  const row = r => ({ symbol: 'S', rank: r, decision: r > 40 ? 'AVOID' : 'HOLD', asof: '2026-12-04', corporate_actions: ca, triage_inputs: { red_flags: [] } });
  const codes = (rk, close, w, hi) => W.sellAlerts(h, row(rk), close, { today: '2026-12-07', weightPct: w, highest: { value: hi }, rules, tax: { longTermMonths: 12 } }).map(a => a.code);
  assert.deepEqual(codes(45, 95, 3, 100), ['RANK_EXIT_DELAYED_FOR_LTCG']);
  assert.deepEqual(codes(52, 95, 3, 100), ['RANK_EXIT']);
  assert.ok(codes(45, 80, 3, 100).includes('STOP_LOSS_ENTRY'));
  assert.ok(codes(45, 80, 3, 100).includes('RANK_EXIT'), 'no LTCG delay when a stop-loss fired');
  assert.deepEqual(codes(5, 120, 11, 120), ['TRIM']);
});

// Review fixes (PR #8): red-flag levels (D20 / D22c / D22f) and stop-loss vs split/bonus (D22b).
for (const v of V.sell_alerts) {
  test(`${v.id}: ${v.note}`, () => {
    const alerts = W.sellAlerts(v.holding, v.row, v.close, v.ctx);
    const codes = alerts.map(a => a.code), by = Object.fromEntries(alerts.map(a => [a.code, a]));
    const e = v.expect;
    for (const c of e.codes_include || []) assert.ok(codes.includes(c), `missing ${c} in ${codes}`);
    for (const c of e.codes_exclude || []) assert.ok(!codes.includes(c), `unexpected ${c} in ${codes}`);
    if (e.no_sell) assert.ok(!alerts.some(a => a.severity === 'SELL'), `a SELL fired: ${codes}`);
    for (const [c, sev] of Object.entries(e.severity || {})) assert.equal(by[c].severity, sev, c);
    for (const [c, rule] of Object.entries(e.rule || {})) assert.equal(by[c].rule, rule, c);
    for (const [c, txt] of Object.entries(e.text_includes || {})) assert.ok(by[c].text.includes(txt), `${c}: ${by[c].text}`);
  });
}

for (const v of V.cost_basis) {
  test(`${v.id}: cost basis - ${v.note}`, () => {
    const r = W.costBasis(v.holding, v.row);
    assert.equal(r.status, v.expect.status);
    if ('factor' in v.expect) assert.ok(close(r.factor, v.expect.factor, 1e-12), `factor ${r.factor}`);
    if (v.expect.entry === null) assert.equal(r.entry, null); else assert.ok(close(r.entry, v.expect.entry, 1e-9), `entry ${r.entry}`);
  });
}

// Step 3C (PR #11 website follow-up 7): a CONFIRMED flag on a stock nobody holds is not a bare SELL.
test('red-flag effect: CONFIRMED on a stock neither the model nor Sir holds -> avoid new buys', () => {
  const f = { symbol: 'SMPL_PHI', type: 'sebi_or_regulator_order', level: 'CONFIRMED', effect: 'SELL at the next open (D20, D22c)' };
  assert.equal(W.redFlagEffect(f, { actions: [], holdings: [] }), 'Avoid new buys; if you hold it: sell at the next open (D22c)');
  assert.equal(W.redFlagEffect(f, { actions: [{ symbol: 'SMPL_PHI', action: 'WATCH', rule: 'D20' }], holdings: [] }), W.AVOID_NEW_BUYS_EFFECT, 'a WATCH is not a model holding');
  assert.equal(W.redFlagEffect(f, { actions: [{ symbol: 'SMPL_PHI', action: 'SELL', rule: 'D22c' }] }), 'SELL at the next open (D20, D22c) - the model portfolio holds it');
  assert.equal(W.redFlagEffect(f, { holdings: [{ type: 'STOCK', id: 'SMPL_PHI' }] }), 'SELL at the next open (D20, D22c) - you hold it');
  assert.equal(W.redFlagEffect(f, { holdings: [{ type: 'MF', id: 'SMPL_PHI' }] }), W.AVOID_NEW_BUYS_EFFECT, 'a fund code is not a stock holding');
  const s = { symbol: 'SMPL_THETA', type: 'pledge_increase', level: 'SUSPECTED', effect: 'No new buys until confirmed or cleared (D20)' };
  assert.equal(W.redFlagEffect(s, {}), 'No new buys until confirmed or cleared (D20)');
  assert.equal(W.redFlagEffect({ symbol: 'X', level: 'SUSPECTED' }, {}), 'No new buys until confirmed or cleared (D20)');
});

test('rank exit on a liquidity-dropped row (rank null, AVOID) says why it has no rank', () => {
  const row = { rank: null, decision: 'AVOID', reasons: ['LIQUIDITY_BOTTOM_10PCT'], flags: ['LIQUIDITY_RANK_455'], triage_inputs: { red_flags: [] } };
  const a = W.sellAlerts({ type: 'STOCK', id: 'SMPL_CHI', quantity: 1, avg_cost: 100, buy_date: '2025-01-01' }, row, 100, { today: '2026-12-07', rules: { hold_rank: 40 } });
  const ex = a.find(x => x.code === 'RANK_EXIT');
  assert.ok(ex && ex.severity === 'SELL' && ex.text.includes('dropped by the liquidity screen, LIQUIDITY_BOTTOM_10PCT'), JSON.stringify(a));
});

test('liquidity-dropped row with a published close (Step 4A): P&L basis and stop-loss still work', () => {
  // latest.json 2.1 now gives an unranked AVOID row components.price.close, asof and corporate_actions
  const row = { rank: null, decision: 'AVOID', reasons: ['LIQUIDITY_BOTTOM_10PCT'], flags: ['LIQUIDITY_RANK_470'],
    asof: '2026-12-08', components: { price: { close: 70 } }, triage_inputs: { red_flags: [] },
    corporate_actions: { checked_from: '2021-12-08', checked_to: '2026-12-08', events: [] } };
  const h = { type: 'STOCK', id: 'SMPL_ILQ', quantity: 10, avg_cost: 100, buy_date: '2026-03-02' };
  const close = row.components.price.close;
  const cb = W.costBasis(h, row);
  assert.equal(cb.status, 'NONE');
  const hist = { dates: ['2026-03-02', '2026-06-01', '2026-12-08'], closes: { SMPL_ILQ: [100, 120, 70] } };
  const high = W.highestCloseSince(hist, 'SMPL_ILQ', h.buy_date);
  assert.equal(high.value, 120);
  const a = W.sellAlerts(h, row, close, { today: '2026-12-09', highest: high, rules: { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20 } });
  const codes = a.map(x => x.code);
  assert.ok(codes.includes('STOP_LOSS_ENTRY') && codes.includes('STOP_LOSS_TRAIL') && codes.includes('RANK_EXIT'), JSON.stringify(codes));
  assert.ok(!codes.includes('COST_BASIS_CHECK'), 'corporate actions were checked over the holding');
});

// actions_valid_from display (latest.json 2.1, Step 4A; timing decided 9 Dec 2026). SYNTHETIC values only.
const VF = {
  PRE_OPEN: { session_date: '2026-12-07', open_ist: '2026-12-07T09:15:00+05:30', reason: 'PRE_OPEN', planned_session: '2026-12-07',
    run_finished_ist: '2026-12-04T20:05:00+05:30', signal_close: '2026-12-04', paper_orders_session: '2026-12-07',
    note: 'Signals use the close of 2026-12-04; published 2026-12-04 20:05 IST, before the 2026-12-07 09:15 open; valid from that open.' },
  MARKET_HOURS: { session_date: '2026-12-07', open_ist: '2026-12-07T09:15:00+05:30', reason: 'MARKET_HOURS', planned_session: '2026-12-07',
    run_finished_ist: '2026-12-07T10:36:00+05:30', signal_close: '2026-12-04', paper_orders_session: null,
    note: 'Signals use the close of 2026-12-04; published 10:36 IST while the market is open; prices have moved since - check the live price before ordering.' },
  AFTER_CLOSE: { session_date: '2026-12-28', open_ist: '2026-12-28T09:15:00+05:30', reason: 'AFTER_CLOSE', planned_session: '2026-12-24',
    run_finished_ist: '2026-12-25T10:00:00+05:30', signal_close: '2026-12-23', paper_orders_session: '2026-12-28',
    note: 'Signals use the close of 2026-12-23; published 2026-12-25 10:00 IST, after the 2026-12-24 session had closed; valid from the next open, 2026-12-28 09:15 IST.' },
};

test('valid-from PRE_OPEN shows nothing special', () => {
  const v = W.validFromView(VF.PRE_OPEN);
  assert.equal(v.kind, 'none'); assert.equal(v.text, '');
});

test('valid-from MARKET_HOURS (normal morning run) is a calm info line with the decided note', () => {
  const v = W.validFromView(VF.MARKET_HOURS);
  assert.equal(v.kind, 'info');
  assert.equal(v.text, 'Signals use the close of 2026-12-04; published 10:36 IST while the market is open; prices have moved since - check the live price before ordering.');
  // without the engine's note the page builds the same sentence from the fields
  const { note, ...bare } = VF.MARKET_HOURS;
  assert.equal(W.validFromView(bare).text, v.text);
});

test('valid-from AFTER_CLOSE is the only amber banner and names the next open', () => {
  const v = W.validFromView(VF.AFTER_CLOSE);
  assert.equal(v.kind, 'banner'); assert.equal(v.session_date, '2026-12-28');
  assert.ok(v.title.includes('valid from the next open, 2026-12-28'), v.title);
  assert.ok(v.text.includes('after the 2026-12-24 session had closed'), v.text);
  for (const r of ['PRE_OPEN', 'MARKET_HOURS']) assert.notEqual(W.validFromView(VF[r]).kind, 'banner', r);
});

test('valid-from missing, old or unknown codes show nothing', () => {
  for (const x of [null, undefined, {}, { reason: 'LATE_RUN', session_date: '2026-12-08' }, { reason: 'ON_TIME', session_date: '2026-12-07' },
    { ...VF.MARKET_HOURS, session_date: 'soon' }]) {
    assert.equal(W.validFromView(x).kind, 'none', JSON.stringify(x));
  }
});

// W5 algo order-ticket quantity: the same vectors run in Python (engine/tests/test_algo.py, engine/algo/sizing.py).
for (const v of V.algo_sizing) {
  test(`${v.id}: algo sizing - ${v.note}`, () => {
    const q = W.algoQuantity(v.capital, v.risk_pct, v.risk_per_share, v.max_weight_pct, v.price);
    if (v.expect === null) { assert.equal(q, null); return; }
    for (const [k, x] of Object.entries(v.expect)) assert.equal(q[k], x, k);
  });
}

test('algo capital comes only from the private profile (algo.capital_inr), never latest.json', () => {
  const sizing = { risk_per_trade_pct: 1, max_position_weight_pct: 10 };
  assert.equal(W.algoCapital(null, sizing), null);
  assert.equal(W.algoCapital({ allocation: { investable_cash: 1000000 } }, sizing), null);
  assert.deepEqual(W.algoCapital({ algo: { capital_inr: 500000 } }, sizing), { capital: 500000, risk_pct: 1, max_weight_pct: 10 });
  assert.deepEqual(W.algoCapital({ algo: { capital_inr: 500000, risk_per_trade_pct: 0.5 } }, sizing), { capital: 500000, risk_pct: 0.5, max_weight_pct: 10 });
});
